/*
===========================================================================
Copyright (C) 2026 OpenJK contributors

This file is part of the OpenJK source code.

OpenJK is free software; you can redistribute it and/or modify it
under the terms of the GNU General Public License version 2 as
published by the Free Software Foundation.
===========================================================================
*/
// Authored EFX layers submitted by the optional renderer API. Fill lights are
// added before the world takes its dynamic-light list. Distortion and secondary
// particles run after scene transparency in the main view.

#include "tr_local.h"
#include "tr_loadprofile.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <vector>

static cvar_t *r_fxLights;
static cvar_t *r_fxLightsMax;
static cvar_t *r_fxFillLightFastSelect;
static cvar_t *r_fxFillLightSelectStats;
static cvar_t *r_fxDistortion;
static cvar_t *r_fxDistortionStrength;
static cvar_t *r_fxDistortionMax;
static cvar_t *r_fxGpuParticles;
static cvar_t *r_fxGpuParticlesDensity;
static cvar_t *r_fxMotionBlur;
static cvar_t *r_fxMotionBlurShutter;
static cvar_t *r_fxMotionBlurMax;
static cvar_t *r_fxGpuParticleRange;

namespace {

const int FX_MAX_EVENTS = 256;
const int FX_MAX_FILL_LIGHTS = 64;
const int FX_MAX_BURSTS = 256;
const int FX_MAX_DISTORTION = 256;
const int FX_POOL = 8192;
const int FX_MAX_SPAWN = 1024;
const float FX_GRAVITY = 800.0f;

struct FxParticle { float p0[4], p1[4], p2[4], p3[4]; };
struct FxDistortionSource { vec3_t origin; float radius, strength, kind, age, seed; };
struct FxBurst { refFxLayer_t layer; int birth, end; float seed; };

// Front end: separate limits keep repeated light submissions from consuming
// the queue for one-shot bursts.
refFxLayer_t s_events[FX_MAX_EVENTS];
refFxLayer_t s_fillLights[FX_MAX_EVENTS];
int s_numEvents;
int s_numFillLights;
FxBurst s_bursts[FX_MAX_BURSTS];
int s_lastBurstEnd;
int s_lastSceneTime = -1;
unsigned s_layerCounts[FX_LAYER_COUNT];
unsigned s_shadowedFillCount;
unsigned s_seed = 0x9e3779b9u;

// handed to the back end (single threaded: filled by the world scene, read
// by the main view of the same frame)
std::vector<FxParticle> s_spawn;
FxDistortionSource s_distortion[FX_MAX_DISTORTION];
int s_numDistortion;
int s_aliveUntil;		// scene time (ms) the last spawned particle dies

// back end resources (created on first use)
GLuint s_stateBuffer, s_spawnBuffer;
image_t *s_particleImage;
image_t *s_depthImage;
FBO_t *s_depthFbo;
image_t *s_offsetImage;
FBO_t *s_offsetFbo;
image_t *s_sceneCopyImage;
FBO_t *s_sceneCopyFbo;
image_t *s_instanceImage;
int s_ringHead;
constexpr int FxParticleGroup = 64;
constexpr int FxParticleGroups = FX_POOL / FxParticleGroup;
float s_groupExpiry[FxParticleGroups];
float s_simTime = 0.0f;
bool s_poolFailed;
bool s_resetPool;

float Random01()
{
	s_seed = s_seed * 1664525u + 1013904223u;
	return (float)(s_seed >> 8) * (1.0f / 16777216.0f);
}

float RandomRange(float a, float b) { return a + (b - a) * Random01(); }

void RandomUnit(vec3_t out)
{
	for (;;)
	{
		VectorSet(out, RandomRange(-1, 1), RandomRange(-1, 1), RandomRange(-1, 1));
		const float l = VectorLength(out);
		if (l > 0.05f && l <= 1.0f)
		{
			VectorScale(out, 1.0f / l, out);
			return;
		}
	}
}

bool PoolProgramsReady()
{
	return tr.fxParticleSimShader.program && tr.fxParticleShader.program && !s_poolFailed &&
		R_HasModernFeatures(MODERN_COMPUTE | MODERN_SSBO | MODERN_IMAGE_LOAD_STORE);
}

bool GpuParticlesActive() { return r_fxGpuParticles->integer && !R_CompareOff(RC_FXGPUPARTICLES); }
bool DistortionActive() { return r_fxDistortion->integer && !R_CompareOff(RC_FXDISTORTION); }
bool FillLightsActive() { return r_fxLights->integer && !R_CompareOff(RC_FXLIGHTS); }

bool FiniteVector(const vec3_t v)
{
	return std::isfinite(v[0]) && std::isfinite(v[1]) && std::isfinite(v[2]);
}

void AddFillLights(const refdef_t &view)
{
	const auto &viewOrigin = view.vieworg;
	const int budget = r_fxLightsMax->integer;
	if (!budget || !s_numFillLights)
		return;

	const int selected = MIN(budget, s_numFillLights);
	const bool stats = r_fxFillLightSelectStats->integer != 0;
	using Clock = std::chrono::steady_clock;
	const auto start = stats ? Clock::now() : Clock::time_point{};
	const auto priority = [&](const refFxLayer_t &layer) {
		const float weight = layer.radius * MAX(layer.color[0], MAX(layer.color[1], layer.color[2]));
		return weight / MAX(16.0f, Distance(layer.origin, viewOrigin));
	};
	struct RankedLight
	{
		float score;
		int index;
	};
	RankedLight ranked[FX_MAX_EVENTS];
	const bool fast = r_fxFillLightFastSelect->integer != 0;
	if (fast)
	{
		for (int i = 0; i < s_numFillLights; ++i)
		{
			const float score = priority(s_fillLights[i]);
			ranked[i] = {std::isnan(score) ? 0.0f : score, i};
		}
		std::partial_sort(ranked, ranked + selected, ranked + s_numFillLights,
			[](const RankedLight &a, const RankedLight &b) {
				return a.score == b.score ? a.index < b.index : a.score > b.score;
			});
	}
	else
	{
		std::sort(s_fillLights, s_fillLights + s_numFillLights,
			[&](const refFxLayer_t &a, const refFxLayer_t &b) { return priority(a) > priority(b); });
	}
	if (stats)
	{
		const double us = std::chrono::duration<double, std::micro>(Clock::now() - start).count();
		ri.Printf(PRINT_ALL, "FX_FILL_SELECT|fast=%d candidates=%d selected=%d us=%.3f\n",
			int(fast), s_numFillLights, selected, us);
	}
#ifdef REND2_SP
	if (r_lightSceneFxGrid->integer && r_lightSceneGridTrace->integer)
	{
		ri.Printf(PRINT_ALL, "FXGrid live frame=%d candidates=%d budget=%d\n",
			tr.frameCount, s_numFillLights, budget);
		for (int i = 0; i < s_numFillLights; ++i)
		{
			const auto &light = s_fillLights[fast ? ranked[i].index : i];
			ri.Printf(PRINT_ALL, "FXGrid live %s runner=%d grid=%d origin=%.2f,%.2f,%.2f score=%.5f\n",
				i < selected ? "selected" : "dropped", light.age, int(R_StationaryFxGridOwns(light)),
				light.origin[0], light.origin[1], light.origin[2], fast ? ranked[i].score : priority(light));
		}
	}
#endif
	for (int i = 0; i < selected; ++i)
	{
		const refFxLayer_t &light = s_fillLights[fast ? ranked[i].index : i];
		dlight_t *dl = R_AddSceneDynamicLight(light.origin, light.radius,
			light.color[0], light.color[1], light.color[2], qfalse);
		if (!dl)
			continue;
#ifdef FX_FILL_SKIP_WORLD_DIFFUSE
		if (light.count == FX_FILL_SKIP_WORLD_DIFFUSE)
			dl->areaFlags |= FX_SKIP_WORLD_DIFFUSE;
#endif
		dl->areaFlags |= FX_FILL_LIGHT;
		dl->noShadow = light.shadows ? qfalse : qtrue;
#ifdef REND2_SP
		dl->areaFlags |= R_LiveFxGridOwner(light, view) << FX_LIVE_GRID_SHIFT;
		if (R_StationaryFxGridOwns(light))
			dl->areaFlags |= FX_GRID_DIFFUSE;
#endif
		++s_layerCounts[FX_LAYER_FILL_LIGHT];
		if (R_DlightCastsShadow(dl))
			++s_shadowedFillCount;
	}
}

bool AddBurst(const refFxLayer_t &layer, int now)
{
	const int end = now + layer.life - layer.age;
	FxBurst *freeSlot = nullptr;
	for (FxBurst &b : s_bursts)
	{
		if (b.end <= now)
		{
			if (!freeSlot)
				freeSlot = &b;
			continue;
		}
		// Map runners repeat stationary heat. Refresh that field's envelope
		// while keeping its noise phase. Expanding shockwaves stay independent.
		if (layer.type == FX_LAYER_HAZE && b.layer.type == layer.type &&
			b.layer.radius == layer.radius && b.layer.strength == layer.strength &&
			DistanceSquared(b.layer.origin, layer.origin) < 0.01f)
		{
			b.end = MAX(b.end, end);
			s_lastBurstEnd = MAX(s_lastBurstEnd, b.end);
			return true;
		}
	}
	if (!freeSlot)
		return false;
	*freeSlot = { layer, now - layer.age, end, Random01() * 10.0f };
	s_lastBurstEnd = MAX(s_lastBurstEnd, end);
	return true;
}

void CollectDistortion(const vec3_t viewOrigin, int now)
{
	struct Ranked { FxDistortionSource source; float score; };
	Ranked ranked[FX_MAX_BURSTS];
	int count = 0;
	for (const FxBurst &b : s_bursts)
	{
		if (b.end <= now)
			continue;
		const refFxLayer_t &layer = b.layer;
		const bool shock = layer.type == FX_LAYER_SHOCKWAVE;
		const float t = float(now - b.birth) / layer.life;
		const float strength = layer.strength * (shock ? 1.0f :
			Com_Clamp(0.0f, 1.0f, 4.0f * (b.end - now) / layer.life));
		Ranked &r = ranked[count++];
		VectorCopy(layer.origin, r.source.origin);
		r.source.radius = layer.radius;
		r.source.strength = strength;
		r.source.kind = shock ? 1.0f : 0.0f;
		r.source.age = shock ? sqrtf(t) : 0.0f;
		r.source.seed = b.seed;
		r.score = strength * layer.radius / MAX(16.0f, Distance(layer.origin, viewOrigin));
	}
	s_numDistortion = MIN(count, r_fxDistortionMax->integer);
	if (count > s_numDistortion)
		std::partial_sort(ranked, ranked + s_numDistortion, ranked + count,
			[](const Ranked &a, const Ranked &b) { return a.score > b.score; });
	for (int i = 0; i < s_numDistortion; ++i)
		s_distortion[i] = ranked[i].source;
}

// GPU secondary particles with authored counts and emission origins.
void SpawnParticle(const vec3_t origin, const vec3_t velocity, const vec3_t color, int type,
	float life, float size, float opacity, float bounce)
{
	if ((int)s_spawn.size() >= FX_MAX_SPAWN)
		return;
	FxParticle p;
	VectorCopy(origin, p.p0);
	p.p0[3] = life;
	VectorCopy(velocity, p.p1);
	p.p1[3] = life;
	VectorCopy(color, p.p2);
	p.p2[3] = (float)type;
	p.p3[0] = size;
	p.p3[1] = opacity;
	p.p3[2] = bounce;
	p.p3[3] = Random01();
	s_spawn.push_back(p);
	s_aliveUntil = MAX(s_aliveUntil, tr.refdef.time + (int)(life * 1000.0f) + 50);
}

void EventDirection(const refFxLayer_t &ev, vec3_t dir)
{
	VectorCopy(ev.dir, dir);
	if (VectorNormalize(dir) < 0.5f)
		VectorSet(dir, 0.0f, 0.0f, 1.0f);
}

void SpawnSparks(const refFxLayer_t &ev, int count, float speed, float heat)
{
	vec3_t dir;
	EventDirection(ev, dir);
	for (int i = 0; i < count; ++i)
	{
		vec3_t v, r;
		RandomUnit(r);
		// a cone around the normal, wider for explosions
		VectorMA(r, 1.3f, dir, v);
		VectorNormalize(v);
		VectorScale(v, RandomRange(0.35f, 1.0f) * speed, v);
		const float t = RandomRange(0.6f, 1.0f) * heat;
		const vec3_t color = { 6.0f * t, 2.8f * t * t, 0.9f * t * t * t };
		SpawnParticle(ev.origin, v, color, 0, RandomRange(0.35f, 1.1f), RandomRange(0.5f, 1.0f), 1.0f, 0.45f);
	}
}

void SpawnEmbers(const refFxLayer_t &ev, int count)
{
	for (int i = 0; i < count; ++i)
	{
		vec3_t o, v, r;
		RandomUnit(r);
		VectorMA(ev.origin, 6.0f, r, o);
		VectorSet(v, r[0] * 25.0f, r[1] * 25.0f, RandomRange(30.0f, 90.0f));
		const float t = RandomRange(0.5f, 1.0f);
		const vec3_t color = { 3.0f * t, 1.1f * t * t, 0.25f * t * t };
		SpawnParticle(o, v, color, 1, RandomRange(1.2f, 2.8f), RandomRange(0.5f, 0.9f), 1.0f, 0.3f);
	}
}

void SpawnDust(const refFxLayer_t &ev, int count)
{
	vec3_t dir;
	EventDirection(ev, dir);
	vec3_t ambient, directed, lightDir;
	vec3_t probe;
	VectorMA(ev.origin, 4.0f, dir, probe);
	vec3_t albedo = { 0.42f, 0.38f, 0.33f };
	if (tr.world && R_LightForPoint(probe, ambient, directed, lightDir))
	{
		// lit once at the event: ambient plus half the directed light, 0..255
		for (int c = 0; c < 3; ++c)
			albedo[c] *= Com_Clamp(0.05f, 2.0f, (ambient[c] + 0.5f * directed[c]) / 160.0f);
	}
	for (int i = 0; i < count; ++i)
	{
		vec3_t v, r;
		RandomUnit(r);
		VectorMA(r, 1.6f, dir, v);
		VectorNormalize(v);
		VectorScale(v, RandomRange(30.0f, 120.0f), v);
		SpawnParticle(ev.origin, v, albedo, 2, RandomRange(1.0f, 2.4f), RandomRange(4.0f, 9.0f),
			RandomRange(0.25f, 0.5f), 0.1f);
	}
}

void ProcessEvents(int now)
{
	const bool gpu = GpuParticlesActive() && PoolProgramsReady();
	const bool distortion = DistortionActive();
	const float density = r_fxGpuParticlesDensity->value;
	for (int i = 0; i < s_numEvents; ++i)
	{
		const refFxLayer_t &layer = s_events[i];
		if (layer.type == FX_LAYER_HAZE || layer.type == FX_LAYER_SHOCKWAVE)
		{
			if (distortion && AddBurst(layer, now))
				++s_layerCounts[layer.type];
			continue;
		}
		if (!gpu || (int)s_spawn.size() >= FX_MAX_SPAWN)
			continue;
		const int before = (int)s_spawn.size();
		const int count = MIN((int)(layer.count * density + 0.5f), FX_MAX_SPAWN - before);
		switch (layer.type)
		{
		case FX_LAYER_SPARKS: SpawnSparks(layer, count, 380.0f, layer.strength); break;
		case FX_LAYER_EMBERS: SpawnEmbers(layer, count); break;
		case FX_LAYER_DUST: SpawnDust(layer, count); break;
		default: break;
		}
		s_layerCounts[layer.type] += (int)s_spawn.size() - before;
	}
	s_numEvents = 0;
}

void PrintLayerCounts()
{
	ri.Printf(PRINT_ALL, "EFX layers since renderer start: fill %u, haze %u, shockwave %u, sparks %u, embers %u, dust %u, shadow-enabled fill %u\n",
		s_layerCounts[FX_LAYER_FILL_LIGHT], s_layerCounts[FX_LAYER_HAZE], s_layerCounts[FX_LAYER_SHOCKWAVE],
		s_layerCounts[FX_LAYER_SPARKS], s_layerCounts[FX_LAYER_EMBERS], s_layerCounts[FX_LAYER_DUST], s_shadowedFillCount);
}

} // namespace

// ------------------------------------------------------------------------
// public: front end

void R_FxUpgradesRegister(void)
{
#ifdef REND2_SP
	ri.Cmd_AddCommand("r_fxLayers", PrintLayerCounts);
#else
	ri.Cmd_AddCommand("r_fxLayers", PrintLayerCounts, "Show counts of authored EFX layers submitted to Rend2");
#endif
	r_fxLights = R_Cvar("r_fxLights", "1", CVAR_ARCHIVE,
		"Draw budgeted FillLight point lights from EFX files");
	R_CvarRange(r_fxLights, 0, 1, qtrue);
	r_fxLightsMax = R_Cvar("r_fxLightsMax", "16", CVAR_ARCHIVE,
		"Maximum authored EFX fill lights per scene");
	R_CvarRange(r_fxLightsMax, 0, FX_MAX_FILL_LIGHTS, qtrue);
	R_CvarInt("r_shadowPointCull", "1", CVAR_ARCHIVE, 0, 1,
		"Do not draw the shadow cubes of point lights that reach nothing in view");
	r_fxFillLightFastSelect = R_CvarInt("r_fxFillLightFastSelect", "0", CVAR_CHEAT, 0, 1,
		"Rank FillLights once and sort only the selected budget");
	r_fxFillLightSelectStats = R_CvarInt("r_fxFillLightSelectStats", "0", CVAR_CHEAT, 0, 1,
		"Log CPU selection time and candidate counts for FillLights");
	r_fxDistortion = R_Cvar("r_fxDistortion", "1", CVAR_ARCHIVE | CVAR_LATCH,
		"Draw authored EFX Haze and Shockwave primitives; vid_restart");
	R_CvarRange(r_fxDistortion, 0, 1, qtrue);
	r_fxDistortionStrength = R_Cvar("r_fxDistortionStrength", "1", CVAR_ARCHIVE,
		"Global strength of authored EFX haze and shockwave distortion");
	R_CvarRange(r_fxDistortionStrength, 0, 4, qfalse);
	r_fxDistortionMax = R_Cvar("r_fxDistortionMax", "96", CVAR_ARCHIVE,
		"Maximum authored EFX distortion fields drawn per scene");
	R_CvarRange(r_fxDistortionMax, 0, FX_MAX_DISTORTION, qtrue);
	r_fxGpuParticles = R_Cvar("r_fxGpuParticles", "1", CVAR_ARCHIVE | CVAR_LATCH,
		"Draw authored EFX GpuSparks, GpuEmbers and GpuDust (GL 4.3 and r_gl43 1); vid_restart");
	R_CvarRange(r_fxGpuParticles, 0, 1, qtrue);
	r_fxGpuParticlesDensity = R_Cvar("r_fxGpuParticlesDensity", "1", CVAR_ARCHIVE,
		"Particle count multiplier for authored EFX GPU bursts");
	R_CvarRange(r_fxGpuParticlesDensity, 0, 4, qfalse);
	r_fxMotionBlur = R_Cvar("r_fxMotionBlur", "0", CVAR_ARCHIVE,
		"Fast FX particles (efx sprites, GPU sparks) stretched along their screen motion of the last frame, particle and camera motion, energy conserved. 0 off, 1 on");
	R_CvarRange(r_fxMotionBlur, 0, 1, qtrue);
	r_fxMotionBlurShutter = R_Cvar("r_fxMotionBlurShutter", "0.5", CVAR_ARCHIVE,
		"r_fxMotionBlur: fraction of the frame the shutter is open (streak length = screen motion x shutter)");
	R_CvarRange(r_fxMotionBlurShutter, 0, 1, qfalse);
	r_fxMotionBlurMax = R_Cvar("r_fxMotionBlurMax", "64", CVAR_ARCHIVE,
		"r_fxMotionBlur: longest streak in pixels of the view");
	R_CvarRange(r_fxMotionBlurMax, 1, 512, qfalse);
    r_fxGpuParticleRange = R_Cvar("r_fxGpuParticleRange", "0", CVAR_ARCHIVE,
        "Skip inactive work groups when updating and drawing GPU FX particles");
}

qboolean R_FxDistortionProgramsWanted(void) { return (qboolean)(r_fxDistortion->integer != 0); }
#ifdef REND2_SP
bool R_FillLightsActive() { return FillLightsActive(); }
#endif

qboolean R_FxParticleProgramsWanted(void) { return (qboolean)(r_fxGpuParticles->integer != 0); }

void RE_AddFxLayer(const refFxLayer_t *input)
{
	if (!input || !tr.registered || !tr.world || !FiniteVector(input->origin))
		return;
	refFxLayer_t layer = *input;
	switch (layer.type)
	{
#ifdef REND2_SP
	case FX_LAYER_LIVE_GRID_RESET:
	case FX_LAYER_LIVE_GRID_BEGIN:
	case FX_LAYER_LIVE_GRID_LIGHT:
		R_LiveFxGridCommand(layer);
		return;
	case FX_LAYER_LIVE_GRID_END:
		// Collect the ordinary main-view primitive submissions before camera
		// ranking. The authoritative runner records were submitted separately.
		if (!layer.count && r_lightSceneLiveFxGrid->integer)
			for (int i = 0; i < s_numFillLights; ++i)
				if (s_fillLights[i].age < 0)
				{
					auto live = s_fillLights[i];
					live.type = FX_LAYER_LIVE_GRID_LIGHT;
					R_LiveFxGridCommand(live);
				}
		R_LiveFxGridCommand(layer);
		return;
	case FX_LAYER_STATIONARY_BEGIN:
	case FX_LAYER_STATIONARY_LIGHT:
	case FX_LAYER_STATIONARY_END:
		R_StationaryFxGridCommand(layer);
		return;
#endif
	case FX_LAYER_FILL_LIGHT:
		if (!FillLightsActive() || !std::isfinite(layer.radius) || layer.radius <= 0.0f ||
			!FiniteVector(layer.color) || MAX(layer.color[0], MAX(layer.color[1], layer.color[2])) <= 0.0f)
			return;
		// Successive plays of a stock map's fire runner can overlap. Budget
		// identical stationary submissions as a single light.
		for (int i = 0; i < s_numFillLights; ++i)
		{
			refFxLayer_t &prev = s_fillLights[i];
			if (DistanceSquared(prev.origin, layer.origin) < 0.01f &&
				DistanceSquared(prev.color, layer.color) < 0.0001f)
			{
#ifdef REND2_SP
				if (prev.age != layer.age && !(prev.age < 0 && layer.age < 0))
					prev.age = 0;
#endif
				prev.radius = MAX(prev.radius, layer.radius);
#ifdef FX_FILL_SKIP_WORLD_DIFFUSE
				// A coincident unfiltered owner keeps its world contribution.
				if (layer.count != FX_FILL_SKIP_WORLD_DIFFUSE)
					prev.count = layer.count;
#endif
				if (layer.shadows)
					prev.shadows = qtrue;
				return;
			}
		}
		if (s_numFillLights < FX_MAX_EVENTS)
			s_fillLights[s_numFillLights++] = layer;
		return;
	case FX_LAYER_HAZE:
	case FX_LAYER_SHOCKWAVE:
		if (!DistortionActive() || !std::isfinite(layer.radius) || layer.radius <= 0.0f ||
			!std::isfinite(layer.strength) || layer.strength <= 0.0f)
			return;
		layer.life = Com_Clampi(0, 10000, layer.life);
		layer.age = MAX(0, layer.age);
		if (layer.age >= layer.life)
			return;
		layer.radius = MIN(layer.radius, 4096.0f);
		layer.strength = MIN(layer.strength, 4.0f);
		break;
	case FX_LAYER_SPARKS:
	case FX_LAYER_EMBERS:
	case FX_LAYER_DUST:
		if (!GpuParticlesActive() || !PoolProgramsReady() || layer.count <= 0 || layer.age >= 350 ||
			!FiniteVector(layer.dir) || !std::isfinite(layer.strength))
			return;
		layer.count = MIN(layer.count, 128);
		layer.strength = Com_Clamp(0.0f, 4.0f, layer.strength);
		break;
	default:
		return;
	}
	if (s_numEvents < FX_MAX_EVENTS)
		s_events[s_numEvents++] = layer;
}

void R_FxUpgradesBeginScene(const refdef_t *fd)
{
	if ((fd->rdflags & (RDF_NOWORLDMODEL | RDF_SKYBOXPORTAL)) || !tr.world)
		return;
	const int now = tr.refdef.time;
	if (now < s_lastSceneTime)
	{
		memset(s_bursts, 0, sizeof(s_bursts));
		s_lastBurstEnd = 0;
		s_aliveUntil = 0;
		s_resetPool = true;
	}
	s_lastSceneTime = now;
	s_spawn.clear();
	s_numDistortion = 0;
	AddFillLights(*fd);
	s_numFillLights = 0;
	if (s_numEvents)
		ProcessEvents(now);
	if (now < s_lastBurstEnd && DistortionActive())
		CollectDistortion(fd->vieworg, now);
}

void R_FxUpgradesShutdown(void)
{
	ri.Cmd_RemoveCommand("r_fxLayers");
	memset(s_layerCounts, 0, sizeof(s_layerCounts));
	s_shadowedFillCount = 0;
	if (s_stateBuffer)
		qglDeleteBuffers(1, &s_stateBuffer);
	if (s_spawnBuffer)
		qglDeleteBuffers(1, &s_spawnBuffer);
	s_stateBuffer = s_spawnBuffer = 0;
	// images and FBOs belong to the renderer's lists
	s_particleImage = s_depthImage = s_offsetImage = s_sceneCopyImage = s_instanceImage = NULL;
	s_depthFbo = s_offsetFbo = s_sceneCopyFbo = NULL;
	s_ringHead = 0;
    s_simTime = 0.0f;
    memset(s_groupExpiry, 0, sizeof(s_groupExpiry));
	s_poolFailed = false;
	s_numEvents = 0;
	s_numDistortion = 0;
	s_numFillLights = 0;
	s_lastBurstEnd = 0;
	s_lastSceneTime = -1;
	s_aliveUntil = 0;
	s_resetPool = false;
	s_spawn.clear();
	memset(s_bursts, 0, sizeof(s_bursts));
}

// ------------------------------------------------------------------------
// back end

static FBO_t *CreateColorFbo(const char *name, image_t *image)
{
	FBO_t *fbo = FBO_Create(name, image->width, image->height);
	FBO_Bind(fbo);
	FBO_AttachTextureImage(image, 0);
	qglDrawBuffer(GL_COLOR_ATTACHMENT0);
	R_CheckFBO(fbo);
	return fbo;
}

static bool EnsureDepthCopy()
{
	if (s_depthFbo && s_depthImage->width == tr.renderFbo->width && s_depthImage->height == tr.renderFbo->height)
		return true;
	FBO_t *old = glState.currentFBO;
	s_depthImage = R_ScreenCreateImage("*fxDepth", tr.renderFbo->width, tr.renderFbo->height, GL_DEPTH24_STENCIL8, qfalse);
	if (!s_depthImage)
		return false;
	s_depthFbo = FBO_Create("_fxDepth", s_depthImage->width, s_depthImage->height);
	FBO_Bind(s_depthFbo);
	qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_STENCIL_ATTACHMENT, GL_TEXTURE_2D, s_depthImage->texnum, 0);
	qglDrawBuffer(GL_NONE);
	qglReadBuffer(GL_NONE);
	R_CheckFBO(s_depthFbo);
	FBO_Bind(old);
	return true;
}

static void SetProjectionParams(vec4_t out)
{
	const float *p = backEnd.viewParms.projectionMatrix;
	out[2] = p[10];
	out[3] = p[14];
}

static void WorldToClip(matrix_t out)
{
	Matrix16Multiply(backEnd.viewParms.projectionMatrix, backEnd.viewParms.world.modelViewMatrix, out);
}

static bool EnsurePool()
{
	if (s_stateBuffer)
		return true;
	if (s_poolFailed)
		return false;
	// only errors of the pool creation count, not older ones
	for (int i = 0; i < 16 && qglGetError() != GL_NO_ERROR; ++i) {}
	std::vector<FxParticle> zero(FX_POOL);
	memset(zero.data(), 0, zero.size() * sizeof(FxParticle));
	qglGenBuffers(1, &s_stateBuffer);
	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, s_stateBuffer);
	qglBufferData(GL_SHADER_STORAGE_BUFFER, FX_POOL * sizeof(FxParticle), zero.data(), GL_DYNAMIC_COPY);
	qglGenBuffers(1, &s_spawnBuffer);
	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, s_spawnBuffer);
	qglBufferData(GL_SHADER_STORAGE_BUFFER, FX_MAX_SPAWN * sizeof(FxParticle), NULL, GL_STREAM_DRAW);
	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, 0);
	s_particleImage = R_CreateImage("*fxParticles", NULL, FX_POOL, 4, IMGTYPE_COLORALPHA,
		IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE, GL_RGBA32F);
	if (qglGetError() != GL_NO_ERROR || !s_particleImage)
	{
		ri.Printf(PRINT_WARNING, "r_fxGpuParticles: could not create the particle pool; disabled.\n");
		s_poolFailed = true;
		return false;
	}
	s_ringHead = 0;
	return true;
}

// ------------------------------------------------------------------------
// r_fxMotionBlur: camera history of the main view (own copy: the velocity
// buffer history only exists with r_motionBlur / r_smaa 2)

static struct
{
	matrix_t cur, prev;
	vec3_t origin;
	int frame;
	bool have;
} s_mb;

static bool MotionBlurActive()
{
	return r_fxMotionBlur->integer && !R_CompareOff(RC_FXMOTIONBLUR) &&
		backEnd.viewParms.viewParmType == VPT_MAIN && !backEnd.viewParms.isSkyPortal &&
		!backEnd.viewParms.isMirror &&
		!(backEnd.viewParms.flags & (VPF_DEPTHSHADOW | VPF_ORTHOGRAPHIC)) &&
		!(backEnd.refdef.rdflags & RDF_NOWORLDMODEL);
}

// once per frame on the first use in the main view: last frame's world to
// clip; a cut (frame skipped, teleport) restarts without blur
static void MotionBlurHistory()
{
	if (s_mb.have && s_mb.frame == tr.frameCount)
		return;
	matrix_t vp;
	WorldToClip(vp);
	const bool cont = s_mb.have && s_mb.frame == tr.frameCount - 1 &&
		Distance(s_mb.origin, backEnd.viewParms.ori.origin) < 256.0f;
	memcpy(s_mb.prev, cont ? s_mb.cur : vp, sizeof(matrix_t));
	memcpy(s_mb.cur, vp, sizeof(matrix_t));
	VectorCopy(backEnd.viewParms.ori.origin, s_mb.origin);
	s_mb.frame = tr.frameCount;
	s_mb.have = true;
}

static void TransformPoint4(const matrix_t m, const vec3_t p, vec4_t out)
{
	for (int i = 0; i < 4; ++i)
		out[i] = m[i] * p[0] + m[4 + i] * p[1] + m[8 + i] * p[2] + m[12 + i];
}

// CPU efx sprite (RT_SPRITE with RF_FX_PREVPOS, oldorigin = last frame's
// position): a quad from the last frame's apparent position to the current
// one. Returns false when the sprite stays as it is.
qboolean RB_FxMotionBlurSprite(const refEntity_t *e, const shader_t *shader, vec3_t centre, vec3_t left, vec3_t up, float color[4])
{
	if (!(e->renderfx & RF_FX_PREVPOS) || e->reType != RT_SPRITE || !R_ParticleEntity(*e) ||
		e->radius <= 0.0f || !MotionBlurActive())
		return qfalse;
	MotionBlurHistory();

	vec4_t cur, prev;
	TransformPoint4(s_mb.cur, e->origin, cur);
	TransformPoint4(s_mb.prev, e->oldorigin, prev);
	if (cur[3] < 1.0f || prev[3] < 1.0f)
		return qfalse;
	const float vw = (float)backEnd.viewParms.viewportWidth, vh = (float)backEnd.viewParms.viewportHeight;
	const float split = R_CompareSplitX(RC_FXMOTIONBLUR);
	if (split >= 0.0f &&
		backEnd.viewParms.viewportX + (cur[0] / cur[3] * 0.5f + 0.5f) * vw < split)
		return qfalse;

	const float shutter = Com_Clamp(0.0f, 1.0f, r_fxMotionBlurShutter->value);
	float dx = (cur[0] / cur[3] - prev[0] / prev[3]) * shutter;
	float dy = (cur[1] / cur[3] - prev[1] / prev[3]) * shutter;
	const float px = sqrtf(dx * dx * vw * vw + dy * dy * vh * vh) * 0.5f;
	if (px < 1.0f)
		return qfalse;
	const float maxPx = r_fxMotionBlurMax->value;
	if (px > maxPx)
	{
		dx *= maxPx / px;
		dy *= maxPx / px;
	}

	// screen delta back to a world vector at the sprite's depth: rows 0 / 1
	// of the view projection scaled to unit response (r . T / w = d ndc)
	const float *m = s_mb.cur;
	const vec3_t r0 = { m[0], m[4], m[8] }, r1 = { m[1], m[5], m[9] };
	const float l0 = DotProduct(r0, r0), l1 = DotProduct(r1, r1);
	if (l0 <= 0.0f || l1 <= 0.0f)
		return qfalse;
	vec3_t tail;
	VectorScale(r0, dx * cur[3] / l0, tail);
	VectorMA(tail, dy * cur[3] / l1, r1, tail);
	const float *fwd = backEnd.viewParms.ori.axis[0];
	VectorMA(tail, -DotProduct(tail, fwd), fwd, tail);
	const float length = VectorLength(tail);
	const float radius = e->radius;
	// short streaks keep the round (rotated) sprite: no pop on slow particles
	if (length < radius * 0.2f)
		return qfalse;

	vec3_t dir, side;
	VectorScale(tail, 1.0f / length, dir);
	CrossProduct(fwd, dir, side);
	VectorNormalize(side);
	const float halfLength = radius + length * 0.5f;
	VectorMA(e->origin, -0.5f, tail, centre);
	VectorScale(dir, halfLength, left);
	VectorScale(side, radius, up);

	// the streak covers halfLength / radius times the area: same total energy
	const float k = radius / halfLength;
	const uint32_t bits = (shader && shader->stages[0]) ? shader->stages[0]->stateBits : 0;
	const uint32_t src = bits & GLS_SRCBLEND_BITS, dst = bits & GLS_DSTBLEND_BITS;
	if (src == GLS_SRCBLEND_SRC_ALPHA || dst == GLS_DSTBLEND_ONE_MINUS_SRC_ALPHA)
		color[3] *= k;
	else
		VectorScale(color, k, color);
	return qtrue;
}

static void RunParticles(bool depthValid)
{
	if (!EnsurePool())
		return;
	if (s_resetPool)
	{
		const std::vector<FxParticle> zero(FX_POOL);
		qglBindBuffer(GL_SHADER_STORAGE_BUFFER, s_stateBuffer);
		qglBufferSubData(GL_SHADER_STORAGE_BUFFER, 0, FX_POOL * sizeof(FxParticle), zero.data());
		qglBindBuffer(GL_SHADER_STORAGE_BUFFER, 0);
		s_ringHead = 0;
		s_resetPool = false;
	}
	const int numSpawn = MIN((int)s_spawn.size(), FX_MAX_SPAWN);
	if (numSpawn)
	{
		qglBindBuffer(GL_SHADER_STORAGE_BUFFER, s_spawnBuffer);
		qglBufferSubData(GL_SHADER_STORAGE_BUFFER, 0, numSpawn * sizeof(FxParticle), s_spawn.data());
		qglBindBuffer(GL_SHADER_STORAGE_BUFFER, 0);
	}

	matrix_t m[2];
	WorldToClip(m[0]);
	// general inverse, done once here rather than per thread
	{
		matrix_t &out = m[1];
		const float *a = m[0];
		float inv[16];
		inv[0] = a[5]*a[10]*a[15] - a[5]*a[11]*a[14] - a[9]*a[6]*a[15] + a[9]*a[7]*a[14] + a[13]*a[6]*a[11] - a[13]*a[7]*a[10];
		inv[4] = -a[4]*a[10]*a[15] + a[4]*a[11]*a[14] + a[8]*a[6]*a[15] - a[8]*a[7]*a[14] - a[12]*a[6]*a[11] + a[12]*a[7]*a[10];
		inv[8] = a[4]*a[9]*a[15] - a[4]*a[11]*a[13] - a[8]*a[5]*a[15] + a[8]*a[7]*a[13] + a[12]*a[5]*a[11] - a[12]*a[7]*a[9];
		inv[12] = -a[4]*a[9]*a[14] + a[4]*a[10]*a[13] + a[8]*a[5]*a[14] - a[8]*a[6]*a[13] - a[12]*a[5]*a[10] + a[12]*a[6]*a[9];
		inv[1] = -a[1]*a[10]*a[15] + a[1]*a[11]*a[14] + a[9]*a[2]*a[15] - a[9]*a[3]*a[14] - a[13]*a[2]*a[11] + a[13]*a[3]*a[10];
		inv[5] = a[0]*a[10]*a[15] - a[0]*a[11]*a[14] - a[8]*a[2]*a[15] + a[8]*a[3]*a[14] + a[12]*a[2]*a[11] - a[12]*a[3]*a[10];
		inv[9] = -a[0]*a[9]*a[15] + a[0]*a[11]*a[13] + a[8]*a[1]*a[15] - a[8]*a[3]*a[13] - a[12]*a[1]*a[11] + a[12]*a[3]*a[9];
		inv[13] = a[0]*a[9]*a[14] - a[0]*a[10]*a[13] - a[8]*a[1]*a[14] + a[8]*a[2]*a[13] + a[12]*a[1]*a[10] - a[12]*a[2]*a[9];
		inv[2] = a[1]*a[6]*a[15] - a[1]*a[7]*a[14] - a[5]*a[2]*a[15] + a[5]*a[3]*a[14] + a[13]*a[2]*a[7] - a[13]*a[3]*a[6];
		inv[6] = -a[0]*a[6]*a[15] + a[0]*a[7]*a[14] + a[4]*a[2]*a[15] - a[4]*a[3]*a[14] - a[12]*a[2]*a[7] + a[12]*a[3]*a[6];
		inv[10] = a[0]*a[5]*a[15] - a[0]*a[7]*a[13] - a[4]*a[1]*a[15] + a[4]*a[3]*a[13] + a[12]*a[1]*a[7] - a[12]*a[3]*a[5];
		inv[14] = -a[0]*a[5]*a[14] + a[0]*a[6]*a[13] + a[4]*a[1]*a[14] - a[4]*a[2]*a[13] - a[12]*a[1]*a[6] + a[12]*a[2]*a[5];
		inv[3] = -a[1]*a[6]*a[11] + a[1]*a[7]*a[10] + a[5]*a[2]*a[11] - a[5]*a[3]*a[10] - a[9]*a[2]*a[7] + a[9]*a[3]*a[6];
		inv[7] = a[0]*a[6]*a[11] - a[0]*a[7]*a[10] - a[4]*a[2]*a[11] + a[4]*a[3]*a[10] + a[8]*a[2]*a[7] - a[8]*a[3]*a[6];
		inv[11] = -a[0]*a[5]*a[11] + a[0]*a[7]*a[9] + a[4]*a[1]*a[11] - a[4]*a[3]*a[9] - a[8]*a[1]*a[7] + a[8]*a[3]*a[5];
		inv[15] = a[0]*a[5]*a[10] - a[0]*a[6]*a[9] - a[4]*a[1]*a[10] + a[4]*a[2]*a[9] + a[8]*a[1]*a[6] - a[8]*a[2]*a[5];
		float det = a[0]*inv[0] + a[1]*inv[4] + a[2]*inv[8] + a[3]*inv[12];
		det = fabsf(det) > 1.0e-20f ? 1.0f / det : 0.0f;
		for (int i = 0; i < 16; ++i)
			out[i] = inv[i] * det;
	}

	const float dt = Com_Clamp(0.0f, 0.05f, backEnd.refdef.frameTime * 0.001f);
    for (int i = 0; i < numSpawn; ++i) {
        const int group = ((s_ringHead + i) % FX_POOL) / FxParticleGroup;
        // Spawned slots are first aged on the following dispatch.
        s_groupExpiry[group] = MAX(s_groupExpiry[group], s_simTime + dt + s_spawn[i].p0[3] + 0.05f);
    }
    int firstGroup = 0, groups = FxParticleGroups;
    if (r_fxGpuParticleRange->integer) {
        // Keep the old slot order for premultiplied dust around a ring wrap.
        int end = FxParticleGroups;
        while (firstGroup < end && s_groupExpiry[firstGroup] <= s_simTime) ++firstGroup;
        while (end > firstGroup && s_groupExpiry[end - 1] <= s_simTime) --end;
        groups = end - firstGroup;
    }
    s_simTime += dt;
    const int firstSlot = firstGroup * FxParticleGroup;
    const int activeSlots = groups * FxParticleGroup;
    if (!activeSlots) return;
	vec4_t params[4] = {};
    params[2][0] = float(firstSlot);
	VectorSet4(params[0], (float)s_ringHead, (float)numSpawn, (float)FX_POOL, dt);
	VectorSet4(params[1], backEnd.refdef.floatTime, 60.0f, depthValid ? 1.0f : 0.0f, FX_GRAVITY);
	SetProjectionParams(params[2]);
	VectorCopy(backEnd.viewParms.ori.origin, params[3]);

	shaderProgram_t *sim = &tr.fxParticleSimShader;
	GLSL_BindProgram(sim);
	GLSL_SetUniformMatrix4x4(sim, UNIFORM_FXMATRIX, m[0], 2);
	GLSL_SetUniformVec4N(sim, UNIFORM_FXPARAMS, params[0], 4);
	GL_BindToTMU(depthValid ? s_depthImage : tr.whiteImage, TB_LIGHTMAP);
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, 0, s_stateBuffer);
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, 1, s_spawnBuffer);
	qglBindImageTexture(0, s_particleImage->texnum, 0, GL_FALSE, 0, GL_WRITE_ONLY, GL_RGBA32F);
	qglDispatchCompute(groups, 1, 1);
	qglMemoryBarrier(GL_TEXTURE_FETCH_BARRIER_BIT | GL_SHADER_STORAGE_BARRIER_BIT | GL_SHADER_IMAGE_ACCESS_BARRIER_BIT);
	qglBindImageTexture(0, 0, 0, GL_FALSE, 0, GL_WRITE_ONLY, GL_RGBA32F);
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, 0, 0);
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, 1, 0);
	s_ringHead = (s_ringHead + numSpawn) % FX_POOL;
	s_spawn.clear();

	// Draw emissive particles additively, then dust with premultiplied alpha.
	if (R_CompareOff(RC_FXGPUPARTICLES))
		return;
	shaderProgram_t *draw = &tr.fxParticleShader;
	GLSL_BindProgram(draw);
	// r_fxMotionBlur: [1] = last frame's world to clip (the draw does not use the inverse)
	const bool motionBlur = MotionBlurActive();
	if (motionBlur)
	{
		MotionBlurHistory();
		memcpy(m[1], s_mb.prev, sizeof(matrix_t));
	}
	GLSL_SetUniformMatrix4x4(draw, UNIFORM_FXMATRIX, m[0], 2);
	GL_BindToTMU(s_particleImage, TB_COLORMAP);
	GL_BindToTMU(depthValid ? s_depthImage : tr.whiteImage, TB_LIGHTMAP);
	const float split = R_CompareSplitX(RC_FXGPUPARTICLES);
	qglColorMaski(1, GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE);
	for (int group = 0; group < 2; ++group)
	{
		VectorCopy(backEnd.viewParms.ori.origin, params[0]);
		params[0][3] = (float)group;
		VectorSet4(params[1], 0.012f, float(firstSlot), 0.0f, 0.0f);
		VectorSet4(params[2], 1.0f / tr.renderFbo->width, 1.0f / tr.renderFbo->height, 0.0f, 0.0f);
		SetProjectionParams(params[2]);
		VectorSet4(params[3], split, 0.0f, 0.0f, 0.0f);
		if (motionBlur)
		{
			const float vw = (float)backEnd.viewParms.viewportWidth, vh = (float)backEnd.viewParms.viewportHeight;
			const float mbSplit = R_CompareSplitX(RC_FXMOTIONBLUR);
			params[1][2] = MAX(1.0e-4f, Com_Clamp(0.0f, 1.0f, r_fxMotionBlurShutter->value));
			params[1][3] = r_fxMotionBlurMax->value / (0.5f * vw);	// in ndc x units
			params[3][1] = vw / MAX(1.0f, vh);
			params[3][2] = mbSplit >= 0.0f ? (mbSplit - backEnd.viewParms.viewportX) / vw * 2.0f - 1.0f : -2.0f;
			params[3][3] = dt;
		}
		GLSL_SetUniformVec4N(draw, UNIFORM_FXPARAMS, params[0], 4);
		GL_State(group == 0 ? (GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE)
			: (GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE_MINUS_SRC_ALPHA));
		qglDrawArraysInstanced(GL_TRIANGLE_STRIP, 0, 4, activeSlots);
	}
	qglColorMaski(1, GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
}

static bool EnsureDistortionTargets()
{
	FBO_t *target = glState.currentFBO;
	const int halfW = MAX(1, tr.renderFbo->width / 2), halfH = MAX(1, tr.renderFbo->height / 2);
	if (!s_offsetFbo || !s_sceneCopyFbo ||
		s_sceneCopyImage->width != tr.renderFbo->width || s_sceneCopyImage->height != tr.renderFbo->height)
	{
		s_offsetImage = R_CreateImage("*fxDistortionOffset", NULL, halfW, halfH, IMGTYPE_COLORALPHA,
			IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE, GL_RGBA16F);
		s_sceneCopyImage = R_CreateImage("*fxDistortionScene", NULL, tr.renderFbo->width, tr.renderFbo->height,
			IMGTYPE_COLORALPHA, IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE, GL_RGBA16F);
		if (!s_offsetImage || !s_sceneCopyImage)
		{
			s_offsetFbo = s_sceneCopyFbo = nullptr;
			return false;
		}
		s_offsetFbo = CreateColorFbo("_fxDistortionOffset", s_offsetImage);
		s_sceneCopyFbo = CreateColorFbo("_fxDistortionScene", s_sceneCopyImage);
		FBO_Bind(target);
	}
	if (!s_instanceImage)
		s_instanceImage = R_CreateImage("*fxDistortionSources", NULL, FX_MAX_DISTORTION, 2, IMGTYPE_COLORALPHA,
			IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE, GL_RGBA32F);
	return s_instanceImage != nullptr;
}

void R_FxUpgradesPrepare()
{
	if (!tr.world || !tr.renderFbo)
		return;
	const bool particles = R_FxParticleProgramsWanted() && PoolProgramsReady();
	const bool distortion = R_FxDistortionProgramsWanted() &&
		tr.fxDistortionShader[0].program && tr.fxDistortionShader[1].program;
	if (!particles && !distortion)
		return;
	const int start = ri.Milliseconds();
	EnsureDepthCopy();
	if (particles)
		EnsurePool();
	if (distortion)
		EnsureDistortionTargets();
	R_LoadProfilePrint("renderer FX resources", start);
}

static void RunDistortion(bool depthValid)
{
	if (!tr.fxDistortionShader[0].program || !tr.fxDistortionShader[1].program ||
		!s_numDistortion || !EnsureDistortionTargets())
		return;
	FBO_t *target = glState.currentFBO;
	const int halfW = s_offsetFbo->width, halfH = s_offsetFbo->height;

	static float rows[2][FX_MAX_DISTORTION][4];
	for (int i = 0; i < s_numDistortion; ++i)
	{
		const FxDistortionSource &s = s_distortion[i];
		VectorSet4(rows[0][i], s.origin[0], s.origin[1], s.origin[2], s.radius);
		VectorSet4(rows[1][i], s.strength, s.kind, s.age, s.seed);
	}
	GL_BindToTMU(s_instanceImage, TB_COLORMAP);
	qglPixelStorei(GL_UNPACK_ALIGNMENT, 4);
	qglTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, s_numDistortion, 1, GL_RGBA, GL_FLOAT, rows[0]);
	qglTexSubImage2D(GL_TEXTURE_2D, 0, 0, 1, s_numDistortion, 1, GL_RGBA, GL_FLOAT, rows[1]);

	matrix_t m[2];
	WorldToClip(m[0]);
	Matrix16Identity(m[1]);
	vec4_t params[4] = {};

	// offsets
	const int vx = backEnd.viewParms.viewportX, vy = backEnd.viewParms.viewportY;
	const int vw = backEnd.viewParms.viewportWidth, vh = backEnd.viewParms.viewportHeight;
	FBO_Bind(s_offsetFbo);
	GL_SetViewportAndScissor(vx / 2, vy / 2, MAX(1, vw / 2), MAX(1, vh / 2));
	const vec4_t black = { 0.0f, 0.0f, 0.0f, 0.0f };
	qglClearBufferfv(GL_COLOR, 0, black);
	GL_State(GLS_DEPTHTEST_DISABLE | GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE);
	shaderProgram_t *offset = &tr.fxDistortionShader[0];
	GLSL_BindProgram(offset);
	GLSL_SetUniformMatrix4x4(offset, UNIFORM_FXMATRIX, m[0], 2);
	VectorScale(backEnd.viewParms.ori.axis[1], -1.0f, params[0]);	// right
	params[0][3] = backEnd.refdef.floatTime;
	VectorCopy(backEnd.viewParms.ori.axis[2], params[1]);
	VectorSet4(params[2], 1.0f / halfW, 1.0f / halfH, 0.0f, 0.0f);
	SetProjectionParams(params[2]);
	VectorSet4(params[3], 0.06f * r_fxDistortionStrength->value, 0.03f, 0.0f, 0.0f);
	GLSL_SetUniformVec4N(offset, UNIFORM_FXPARAMS, params[0], 4);
	GL_BindToTMU(s_instanceImage, TB_COLORMAP);
	GL_BindToTMU(depthValid ? s_depthImage : tr.whiteImage, TB_LIGHTMAP);
	qglDrawArraysInstanced(GL_TRIANGLE_STRIP, 0, 4, s_numDistortion);

	// composite: refract a resolved copy of the scene back into the target
	GL_SetViewportAndScissor(0, 0, tr.renderFbo->width, tr.renderFbo->height);
	FBO_FastBlit(target, NULL, s_sceneCopyFbo, NULL, GL_COLOR_BUFFER_BIT, GL_NEAREST);
	FBO_Bind(target);
	GL_SetViewportAndScissor(vx, vy, vw, vh);
	GL_State(GLS_DEPTHTEST_DISABLE);
	shaderProgram_t *composite = &tr.fxDistortionShader[1];
	GLSL_BindProgram(composite);
	VectorSet4(params[2], 1.0f / tr.renderFbo->width, 1.0f / tr.renderFbo->height,
		R_CompareSplitX(RC_FXDISTORTION), 0.03f);
	GLSL_SetUniformVec4N(composite, UNIFORM_FXPARAMS, params[0], 4);
	GL_BindToTMU(s_sceneCopyImage, TB_COLORMAP);
	GL_BindToTMU(s_offsetImage, TB_LIGHTMAP);
	qglColorMaski(1, GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE);
	RB_InstantTriangle();
	qglColorMaski(1, GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
	s_numDistortion = 0;
}

void RB_FxUpgradesView(void)
{
	if (backEnd.viewParms.viewParmType != VPT_MAIN || backEnd.viewParms.isSkyPortal ||
		(backEnd.viewParms.flags & (VPF_DEPTHSHADOW | VPF_ORTHOGRAPHIC)) ||
		(backEnd.refdef.rdflags & RDF_NOWORLDMODEL) || !tr.renderFbo ||
		(backEnd.viewParms.targetFbo && backEnd.viewParms.targetFbo != tr.renderFbo))
		return;
	const bool particles = r_fxGpuParticles->integer && PoolProgramsReady() &&
		(!s_spawn.empty() || backEnd.refdef.time < s_aliveUntil);
	const bool distortion = s_numDistortion > 0 && tr.fxDistortionShader[0].program;
	if (!particles && !distortion)
	{
		s_spawn.clear();
		return;
	}
	if (tess.numIndexes)
		RB_EndSurface();
	FBO_t *target = glState.currentFBO;
	if (!target)
		return;
	const int timer = RB_ScreenBeginTimer("FX upgrades");
	const bool depthValid = EnsureDepthCopy();
	if (depthValid)
	{
		FBO_FastBlit(target, NULL, s_depthFbo, NULL, GL_DEPTH_BUFFER_BIT, GL_NEAREST);
		FBO_Bind(target);
	}
	GL_SetViewportAndScissor(backEnd.viewParms.viewportX, backEnd.viewParms.viewportY,
		backEnd.viewParms.viewportWidth, backEnd.viewParms.viewportHeight);
	if (particles)
		RunParticles(depthValid);
	else
		s_spawn.clear();
	if (distortion)
		RunDistortion(depthValid);
	FBO_Bind(target);
	GL_SetViewportAndScissor(backEnd.viewParms.viewportX, backEnd.viewParms.viewportY,
		backEnd.viewParms.viewportWidth, backEnd.viewParms.viewportHeight);
	GL_State(GLS_DEFAULT);
	RB_ScreenEndTimer(timer);
}
