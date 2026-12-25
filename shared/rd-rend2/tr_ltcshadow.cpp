/*
===========================================================================
Copyright (C) 2026 OpenJK contributors

This file is part of the OpenJK source code.
OpenJK is free software under the GNU General Public License version 2.
===========================================================================
*/

#include "tr_local.h"

#include <algorithm>
#include <cstdint>
#include <array>
#include <vector>

extern void R_LocalShadowNote(int areaId, const char *state);

struct ltcShadowCacheEntry_t
{
	int areaId;
	uint64_t lastUsedFrame;
	qboolean complete;
	uint64_t bakeKey;
	uint64_t projectionKey;
};

static ltcShadowCacheEntry_t s_cache[LTC_STATIC_CACHE_SLOTS];
static uint64_t s_generation;
static int s_buildFrame = -1;
static int s_hits, s_misses, s_evictions, s_builds, s_dynamicViews;
static int s_buildsThisFrame, s_dynamicLightsThisFrame, s_saberProxyCubes, s_saberReferenceViews;
static int s_statsFrame = -1;
static int s_bakedHits;
static bool s_bakedMode;
static constexpr uint32_t LTC_BAKED_VERSION = 1;
static constexpr int LTC_BAKED_TEXELS = LTC_STATIC_SHADOW_SIZE * LTC_STATIC_SHADOW_SIZE * LTC_SHADOW_LAYERS_PER_LIGHT;

struct ltcBakedDepthHeader_t
{
	uint64_t key;
	uint32_t version;
	uint32_t checksum;
};

static uint64_t R_LtcBakeHash(uint64_t key, const void *data, size_t size)
{
	const auto *bytes = static_cast<const uint8_t *>(data);
	for (size_t i = 0; i < size; ++i)
		key = (key ^ bytes[i]) * UINT64_C(1099511628211);
	return key;
}

static void R_LtcBakedPath(char *path, int size, uint64_t key)
{
	Com_sprintf(path, size, "shadowcache/%s/%016llx.ltc", tr.world->baseName,
		(unsigned long long)key);
}

struct ltcUnstableCaster_t { vec3_t mins, maxs; };
static std::vector<ltcUnstableCaster_t> s_unstableCasters;
static const world_t *s_bakeWorld;
static unsigned int s_bakeWorldGeneration;
static bool s_unboundedCaster;

static bool R_LtcCanBake(const trRefdef_t *refdef, const dlight_t *light)
{
	if (!s_bakedMode || (refdef->rdflags & RDF_ForceSightOn) || !r_drawworld->integer)
		return 0;

	if (s_bakeWorld != tr.world || s_bakeWorldGeneration != tr.sunShadowCasterGeneration)
	{
		s_bakeWorld = tr.world;
		s_bakeWorldGeneration = tr.sunShadowCasterGeneration;
		s_unboundedCaster = false;
		s_unstableCasters.clear();
		const bmodel_t &world = tr.world->bmodels[0];
		for (int i = 0; i < world.numSurfaces; ++i)
		{
			const msurface_t &surface = tr.world->surfaces[world.firstSurface + i];
			if (!surface.data || !surface.shader)
				continue;
			const shader_t *shader = surface.shader->remappedShader ?
				surface.shader->remappedShader : surface.shader;
			if (shader->isSky || (shader->surfaceFlags & (SURF_SKY | SURF_NODRAW)) ||
				R_IsStaticSunShadowCaster(surface.data, REFENTITYNUM_WORLD, shader, {}, surface.waterKey))
				continue;
			if (shader->numDeforms || !(surface.cullinfo.type & CULLINFO_BOX))
			{
				s_unboundedCaster = true;
				break;
			}
			ltcUnstableCaster_t bounds;
			VectorCopy(surface.cullinfo.bounds[0], bounds.mins);
			VectorCopy(surface.cullinfo.bounds[1], bounds.maxs);
			s_unstableCasters.push_back(bounds);
		}
	}
	if (s_unboundedCaster)
		return 0;

	// Cover the far plane corners of all four cubemaps, not just the
	// attenuation radius. Unstable world depth must stay on the live path.
	const float reach = 1.733f * Q_max(2.0f, light->radius + light->areaHalfDiagonal) +
		light->areaHalfDiagonal;
	for (const auto &bounds : s_unstableCasters)
	{
		vec3_t closest;
		for (int axis = 0; axis < 3; ++axis)
			closest[axis] = Com_Clamp(bounds.mins[axis], bounds.maxs[axis], light->origin[axis]);
		if (DistanceSquared(light->origin, closest) <= reach * reach)
			return 0;
	}

	return true;
}

static uint64_t R_LtcProjectionKey(const dlight_t *light, uint64_t sceneKey)
{
	uint64_t key = R_LtcBakeHash(sceneKey, &LTC_BAKED_VERSION, sizeof(LTC_BAKED_VERSION));
	key = R_LtcBakeHash(key, light->origin, sizeof(light->origin));
	key = R_LtcBakeHash(key, light->areaRight, sizeof(light->areaRight));
	key = R_LtcBakeHash(key, light->areaUp, sizeof(light->areaUp));
	const float projection[] = {light->radius, light->areaHalfDiagonal, light->halfWidth,
		light->halfHeight, r_shadowOffsetFactor->value, r_shadowOffsetUnits->value};
	return R_LtcBakeHash(key, projection, sizeof(projection));
}

static void R_LtcUploadBakedDepth(int slot, const uint16_t *depth)
{
	const int previousUnit = glState.currenttmu;
	GL_BindToTMU(tr.ltcShadowArrayImage, TB_LTC_SHADOW);
	GL_SelectTexture(TB_LTC_SHADOW);
	GLint unpackBuffer, unpackAlignment;
	qglGetIntegerv(GL_PIXEL_UNPACK_BUFFER_BINDING, &unpackBuffer);
	qglGetIntegerv(GL_UNPACK_ALIGNMENT, &unpackAlignment);
	qglBindBuffer(GL_PIXEL_UNPACK_BUFFER, 0);
	qglPixelStorei(GL_UNPACK_ALIGNMENT, 2);
	qglTexSubImage3D(GL_TEXTURE_2D_ARRAY, 0, 0, 0, slot * LTC_SHADOW_LAYERS_PER_LIGHT,
		LTC_STATIC_SHADOW_SIZE, LTC_STATIC_SHADOW_SIZE, LTC_SHADOW_LAYERS_PER_LIGHT,
		GL_DEPTH_COMPONENT, GL_UNSIGNED_SHORT, depth);
	qglPixelStorei(GL_UNPACK_ALIGNMENT, unpackAlignment);
	qglBindBuffer(GL_PIXEL_UNPACK_BUFFER, unpackBuffer);
	GL_SelectTexture(previousUnit);
}

static bool R_LtcLoadBakedDepth(int slot, uint64_t key)
{
	char path[MAX_OSPATH];
	R_LtcBakedPath(path, sizeof(path), key);
	void *file = nullptr;
	const int length = ri.FS_ReadFile(path, &file);
	constexpr int depthBytes = LTC_BAKED_TEXELS * sizeof(uint16_t);
	bool loaded = false;
	if (file && length == sizeof(ltcBakedDepthHeader_t) + depthBytes)
	{
		const auto *header = static_cast<const ltcBakedDepthHeader_t *>(file);
		const auto *depth = reinterpret_cast<const uint16_t *>(header + 1);
		if (header->key == key && header->version == LTC_BAKED_VERSION &&
			header->checksum == (uint32_t)R_LtcBakeHash(key, depth, depthBytes))
		{
			R_LtcUploadBakedDepth(slot, depth);
			loaded = true;
		}
	}
	if (file)
		ri.FS_FreeFile(file);
	return loaded;
}

void R_LtcBakeStaticShadows_f(void)
{
	if (!s_bakedMode || !tr.world || !tr.ltcShadowScratchFbo || !tr.ltcShadowArrayImage)
	{
		ri.Printf(PRINT_ALL, "Enable r_ltcShadowBaked and render a scene with static LTC lights first.\n");
		return;
	}
	R_IssuePendingRenderCommands();
	FBO_t *previousFbo = glState.currentFBO;
	FBO_Bind(tr.ltcShadowScratchFbo);
	GLint previousLayer = 0;
	GLint previousTexture = 0;
	GLint packBuffer, packAlignment;
	qglGetFramebufferAttachmentParameteriv(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
		GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME, &previousTexture);
	if (previousTexture)
		qglGetFramebufferAttachmentParameteriv(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
			GL_FRAMEBUFFER_ATTACHMENT_TEXTURE_LAYER, &previousLayer);
	qglGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING, &packBuffer);
	qglGetIntegerv(GL_PACK_ALIGNMENT, &packAlignment);
	qglBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
	qglPixelStorei(GL_PACK_ALIGNMENT, 2);

	constexpr int layerPixels = LTC_STATIC_SHADOW_SIZE * LTC_STATIC_SHADOW_SIZE;
	constexpr int depthBytes = LTC_BAKED_TEXELS * sizeof(uint16_t);
	std::vector<byte> bytes(sizeof(ltcBakedDepthHeader_t) + depthBytes);
	std::vector<uint16_t> depth(LTC_BAKED_TEXELS);
	int saved = 0;
	for (int slot = 0; slot < R_LtcShadowCacheSlots(); ++slot)
	{
		const auto &entry = s_cache[slot];
		if (!entry.complete || !entry.bakeKey)
			continue;
		for (int layer = 0; layer < LTC_SHADOW_LAYERS_PER_LIGHT; ++layer)
		{
			qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
				tr.ltcShadowArrayImage->texnum, 0, slot * LTC_SHADOW_LAYERS_PER_LIGHT + layer);
			qglReadPixels(0, 0, LTC_STATIC_SHADOW_SIZE, LTC_STATIC_SHADOW_SIZE,
				GL_DEPTH_COMPONENT, GL_UNSIGNED_SHORT, depth.data() + layer * layerPixels);
		}
		const ltcBakedDepthHeader_t header = {entry.bakeKey, LTC_BAKED_VERSION,
			(uint32_t)R_LtcBakeHash(entry.bakeKey, depth.data(), depthBytes)};
		memcpy(bytes.data(), &header, sizeof(header));
		memcpy(bytes.data() + sizeof(header), depth.data(), depthBytes);
		char path[MAX_OSPATH];
		R_LtcBakedPath(path, sizeof(path), entry.bakeKey);
		ri.FS_WriteFile(path, bytes.data(), sizeof(ltcBakedDepthHeader_t) + depthBytes);
		void *written = nullptr;
		const int length = ri.FS_ReadFile(path, &written);
		if (written && length == sizeof(ltcBakedDepthHeader_t) + depthBytes &&
			!memcmp(written, bytes.data(), length))
			++saved;
		if (written)
			ri.FS_FreeFile(written);
	}
	qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
		previousTexture, 0, previousLayer);
	qglPixelStorei(GL_PACK_ALIGNMENT, packAlignment);
	qglBindBuffer(GL_PIXEL_PACK_BUFFER, packBuffer);
	FBO_Bind(previousFbo);
	ri.Printf(PRINT_ALL, "LTC baked static shadows: wrote %d entries.\n", saved);
}

int R_LtcShadowCacheSlots(void)
{
	if (!tr.ltcShadowArrayImage)
		return 0;
	return Q_min(LTC_STATIC_CACHE_SLOTS,
		(tr.ltcShadowArrayImage->layers - LTC_EXTRA_SHADOW_LAYERS - R_EmitterShadowLayers()) /
		LTC_SHADOW_LAYERS_PER_LIGHT);
}

void R_LtcShadowInvalidate(void)
{
	R_LtcSaberScreenInvalidate();
	for (int i = 0; i < LTC_STATIC_CACHE_SLOTS; ++i)
	{
		s_cache[i].areaId = -1;
		s_cache[i].lastUsedFrame = 0;
		s_cache[i].complete = qfalse;
		s_cache[i].bakeKey = 0;
		s_cache[i].projectionKey = 0;
	}
	s_bakeWorld = nullptr;
	s_bakedHits = 0;
	++s_generation;
	s_buildFrame = -1;
	s_hits = s_misses = s_evictions = s_builds = s_dynamicViews = 0;
	s_buildsThisFrame = s_dynamicLightsThisFrame = 0;
	s_saberProxyCubes = s_saberReferenceViews = 0;
	s_statsFrame = -1;
}

void R_LtcShadowStats_f(void)
{
	int resident = 0;
	for (int i = 0; i < R_LtcShadowCacheSlots(); ++i)
		resident += s_cache[i].complete ? 1 : 0;
	ri.Printf(PRINT_ALL, "LTC shadow cache: %d/%d resident, %d hits, %d misses, %d builds (%d this frame), %d evictions (generation %llu)\n",
		resident, R_LtcShadowCacheSlots(), s_hits, s_misses, s_builds,
		s_buildsThisFrame, s_evictions,
		(unsigned long long)s_generation);
	ri.Printf(PRINT_ALL, "LTC dynamic: %d lights, %d views this frame (%d lifetime)\n",
		s_dynamicLightsThisFrame, s_dynamicLightsThisFrame * LTC_SHADOW_LAYERS_PER_LIGHT,
		s_dynamicViews);
	ri.Printf(PRINT_ALL, "LTC saber: %d proxy cubes, %d reference views this frame\n",
		s_saberProxyCubes, s_saberReferenceViews);
	ri.Printf(PRINT_ALL, "LTC baked static shadows: %d disk hits\n", s_bakedHits);
	R_LtcSelectionStats_f();
	R_LtcSaberScreenStats_f();
}

static qboolean R_LtcShadowSlotNeeded(const trRefdef_t *refdef, int areaId)
{
	for (int i = 0; i < refdef->num_dlights; ++i)
		if (refdef->dlights[i].areaType == DLIGHT_RECT &&
			refdef->dlights[i].areaId == areaId &&
			refdef->dlights[i].areaShadowSlot >= 0)
			return qtrue;
	return qfalse;
}

static int R_LtcShadowReserve(const trRefdef_t *refdef, const dlight_t *light,
	uint64_t sceneKey, qboolean *build, const char *&status)
{
	*build = qfalse;
	const int slots = R_LtcShadowCacheSlots();
	const bool local = (light->areaFlags & LS_LOCAL) != 0;
	uint64_t projectionKey = (s_bakedMode || local) ? R_LtcProjectionKey(light, sceneKey) : 0;
	if (local)
	{
		const uint64_t identity = R_LocalShadowIdentity(light->areaId);
		if (!identity)
		{
			status = "invalid shadow owner";
			return -1;
		}
		const unsigned visibility[] = {unsigned(tr.sunShadowCasterGeneration), unsigned(r_drawworld->integer),
			unsigned(refdef->rdflags & RDF_ForceSightOn), unsigned(r_ltcStaticShadows->integer)};
		projectionKey = R_LtcBakeHash(projectionKey, &identity, sizeof(identity));
		projectionKey = R_LtcBakeHash(projectionKey, visibility, sizeof(visibility));
	}
	for (int i = 0; i < slots; ++i)
	{
		if (s_cache[i].areaId != light->areaId)
			continue;
		if (s_cache[i].projectionKey != projectionKey)
		{
			s_cache[i].areaId = -1;
			s_cache[i].complete = qfalse;
			break;
		}
		s_cache[i].lastUsedFrame = (uint64_t)tr.frameCount;
		if (s_cache[i].complete)
			++s_hits;
		status = s_cache[i].complete ? "resident" : "incomplete shadow";
		return s_cache[i].complete ? i : -1;
	}
	++s_misses;
	if (s_buildFrame == tr.frameCount)
	{
		status = "per-frame shadow build budget";
		return -1;
	}
	if (tr.numCachedViewParms + LTC_SHADOW_LAYERS_PER_LIGHT > MAX_CACHED_VIEW_PARMS)
	{
		status = "shadow view budget";
		return -1;
	}

	int candidate = -1;
	uint64_t oldest = UINT64_MAX;
	for (int i = 0; i < slots; ++i)
	{
		if (s_cache[i].areaId < 0)
		{
			candidate = i;
			break;
		}
		if (s_cache[i].lastUsedFrame < oldest &&
			!R_LtcShadowSlotNeeded(refdef, s_cache[i].areaId))
		{
			oldest = s_cache[i].lastUsedFrame;
			candidate = i;
		}
	}
	if (candidate < 0)
	{
		status = "shadow atlas full";
		return -1;
	}
	if (s_cache[candidate].areaId >= 0)
		++s_evictions;
	s_cache[candidate].areaId = light->areaId;
	s_cache[candidate].lastUsedFrame = (uint64_t)tr.frameCount;
	s_cache[candidate].complete = qtrue;
	s_buildFrame = tr.frameCount;
	s_cache[candidate].projectionKey = projectionKey;
	s_cache[candidate].bakeKey = R_LtcCanBake(refdef, light) ? projectionKey : 0;
	if (s_cache[candidate].bakeKey)
	{
		if (R_LtcLoadBakedDepth(candidate, s_cache[candidate].bakeKey))
		{
			++s_bakedHits;
			status = "resident from disk";
			return candidate;
		}
		// Some cubemap faces have no draw command. Initialize their far depth
		// before baking so an evicted light cannot leave stale texels behind.
		const std::vector<uint16_t> empty(LTC_BAKED_TEXELS, UINT16_MAX);
		R_LtcUploadBakedDepth(candidate, empty.data());
	}
	++s_builds;
	++s_buildsThisFrame;
	*build = qtrue;
	status = "building shadow";
	return candidate;
}

static void R_LtcShadowSampleOrigin(const dlight_t *light, int sample, vec3_t origin)
{
	const float gauss = 0.5773502691896258f;
	const float u = (sample & 1) ? gauss : -gauss;
	const float v = (sample & 2) ? gauss : -gauss;
	VectorMA(light->origin, u * light->halfWidth, light->areaRight, origin);
	VectorMA(origin, v * light->halfHeight, light->areaUp, origin);
}

static void R_LtcShadowAppendCube(const dlight_t *light, const vec3_t origin,
	float farPlane, int layerBase, int flags)
{
	static const vec3_t axes[6][3] = {
		{{-1,0,0},{0,0,-1},{0,1,0}},
		{{ 1,0,0},{0,0, 1},{0,1,0}},
		{{0,-1,0},{1,0,0},{0,0,-1}},
		{{0, 1,0},{1,0,0},{0,0, 1}},
		{{0,0,-1},{1,0,0},{0,1,0}},
		{{0,0, 1},{-1,0,0},{0,1,0}}
	};
	for (int face = 0; face < 6; ++face)
	{
		if (tr.numCachedViewParms >= (int)ARRAY_LEN(tr.cachedViewParms))
			return;
		viewParms_t parms;
		Com_Memset(&parms, 0, sizeof(parms));
		parms.viewportWidth = parms.viewportHeight = LTC_STATIC_SHADOW_SIZE;
		parms.fovX = parms.fovY = 90.0f;
		parms.flags = VPF_DEPTHSHADOW | VPF_NOVIEWMODEL | VPF_POINTSHADOW | flags;
		parms.zNear = 1.0f;
		parms.zFar = Q_max(farPlane, 2.0f);
		VectorCopy(origin, parms.ori.origin);
		for (int axis = 0; axis < 3; ++axis)
			VectorCopy(axes[face][axis], parms.ori.axis[axis]);
		parms.targetFbo = tr.ltcShadowScratchFbo;
		parms.targetFboLayer = layerBase + face;
		parms.localBrushCasters = (light->areaFlags & LS_LOCAL) != 0;
		parms.currentViewParm = tr.numCachedViewParms;
		parms.viewParmType = VPT_LTC_SHADOWS;
		R_RotateForViewer(&parms.world, &parms);
		R_SetupProjection(&parms, parms.zNear, parms.zFar, qtrue);
		R_SetupProjectionZ(&parms);
		tr.cachedViewParms[tr.numCachedViewParms++] = parms;
	}
}

static float R_LtcBrushDistance(const refEntity_t &ent, const dlight_t &light, const model_t &model)
{
	// Inline doors can have a world-space pivot far outside their bounds.
	vec3_t delta, closest;
	VectorSubtract(light.origin, ent.origin, delta);
	VectorCopy(ent.origin, closest);
	const auto &bounds = model.data.bmodel->bounds;
	for (int axis = 0; axis < 3; ++axis)
	{
		const float d = Com_Clamp(bounds[0][axis], bounds[1][axis], DotProduct(delta, ent.axis[axis]));
		VectorMA(closest, d, ent.axis[axis], closest);
	}
	return DistanceSquared(closest, light.origin);
}

bool R_LtcLightHasBrushCaster(const trRefdef_t *refdef, const dlight_t &light)
{
	for (int i = 0; i < refdef->num_entities; ++i)
	{
		const auto &ent = refdef->entities[i].e;
		if (ent.reType != RT_MODEL || ent.ghoul2)
			continue;
		const auto *model = R_GetModelByHandle(ent.hModel);
		if (model && model->type == MOD_BRUSH && R_LtcBrushDistance(ent, light, *model) < light.radius * light.radius)
			return true;
	}
	return false;
}

static qboolean R_LtcShadowHasCharacter(const trRefdef_t *refdef, const dlight_t *light,
	float *score)
{
	float nearest = 1e30f;
	float nearestCamera = 1e30f;
	for (int i = 0; i < refdef->num_entities; ++i)
	{
		const refEntity_t *ent = &refdef->entities[i].e;
		if (ent->reType != RT_MODEL) continue;
		float distanceSq = DistanceSquared(ent->origin, light->origin);
		if (!ent->ghoul2)
		{
			if (!(light->areaFlags & LS_LOCAL)) continue;
			const model_t *model = R_GetModelByHandle(ent->hModel);
			if (!model || model->type != MOD_BRUSH) continue;
			distanceSq = R_LtcBrushDistance(*ent, *light, *model);
		}
		const float influence = light->radius + 64.0f;
		if (distanceSq < influence * influence)
		{
			nearest = Q_min(nearest, distanceSq);
			nearestCamera = Q_min(nearestCamera,
				DistanceSquared(ent->origin, refdef->vieworg));
		}
	}
	if (nearest == 1e30f)
		return qfalse;
	const float luminance = 0.2126f * light->color[0] +
		0.7152f * light->color[1] + 0.0722f * light->color[2];
	*score = luminance * 4.0f * light->halfWidth * light->halfHeight /
		Q_max(nearest, 64.0f) /
		(1.0f + nearestCamera / Q_max(light->radius * light->radius, 64.0f));
	return qtrue;
}

void R_LtcShadowGatherViews(trRefdef_t *refdef)
{
	const bool baked = r_ltcShadowBaked->integer != 0;
	if (s_bakedMode != baked)
	{
		R_LtcShadowInvalidate();
		s_bakedMode = baked;
	}
	if (s_statsFrame != tr.frameCount)
	{
		s_statsFrame = tr.frameCount;
		s_buildsThisFrame = s_dynamicLightsThisFrame = 0;
		s_saberProxyCubes = s_saberReferenceViews = 0;
	}
	for (int i = 0; i < refdef->num_dlights; ++i)
	{
		refdef->dlights[i].areaShadowSlot = -1;
		refdef->dlights[i].areaDynamicShadowSlot = -1;
		if (refdef->dlights[i].areaType == DLIGHT_LINE &&
			R_ForwardPlusLightShadowSlot(i) >= 0)
			++s_saberProxyCubes;
	}
	if (!tr.ltcShadowArrayImage || !tr.ltcShadowScratchFbo || !tr.world ||
		!R_AreaLightsActive() ||
		(refdef->rdflags & RDF_NOWORLDMODEL))
		return;

	// LTC depth views skip the camera PVS and area mask. Opening a portal
	// changes neither the static world nor the emitter. Rebuilding every
	// local cube here would blank fog lights for one frame per queued lamp.
	// Moving brushes are rendered separately in the dynamic overlay.
	const uint64_t worldKey = s_bakedMode ? R_StaticShadowDiskKey() : 0;
	uint64_t legacyKey = 0;
	if (s_bakedMode)
	{
		const uint32_t flags = refdef->rdflags & RDF_ForceSightOn;
		legacyKey = R_LtcBakeHash(worldKey, refdef->areamask, sizeof(refdef->areamask));
		legacyKey = R_LtcBakeHash(legacyKey, &flags, sizeof(flags));
	}
	const bool emitterPolicy = r_emitterShadows->integer && !R_CompareOff(RC_EMITTER_SHADOWS);
	if (r_ltcStaticShadows->integer > 0 && !emitterPolicy)
	{
		for (int i = 0; i < refdef->num_dlights; ++i)
		{
			dlight_t *light = &refdef->dlights[i];
			if (light->areaType != DLIGHT_RECT || light->areaId < 0 || ((light->areaFlags & LS_LOCAL) && light->noShadow) ||
				(light->areaFlags & AREALIGHT_DYNAMIC))
				continue;
			qboolean build;
			const char *status = nullptr;
			const int slot = R_LtcShadowReserve(refdef, light,
				(light->areaFlags & LS_LOCAL) ? worldKey : legacyKey, &build, status);
			light->areaShadowSlot = slot;
			if (light->areaFlags & LS_LOCAL)
				R_LocalShadowNote(light->areaId, status);
			if (!build)
				continue;
			for (int sample = 0; sample < LTC_STATIC_SHADOW_SAMPLES; ++sample)
			{
				vec3_t origin;
				R_LtcShadowSampleOrigin(light, sample, origin);
				R_LtcShadowAppendCube(light, origin, light->radius + light->areaHalfDiagonal,
					(slot * LTC_STATIC_SHADOW_SAMPLES + sample) * 6,
					VPF_LTC_STATIC_SHADOW);
			}
		}
	}

	if (r_ltcStaticShadows->integer >= 2 && !emitterPolicy)
	{
	struct candidate_t { int light; float score; } candidates[MAX_RENDER_DLIGHTS];
	int count = 0;
	for (int i = 0; i < refdef->num_dlights && count < MAX_RENDER_DLIGHTS; ++i)
	{
		float score;
		if (refdef->dlights[i].areaShadowSlot < 0 ||
			!R_LtcShadowHasCharacter(refdef, &refdef->dlights[i], &score))
			continue;
		candidates[count++] = { i, score };
	}
	const int selected = Q_min(count, LTC_DYNAMIC_SHADOW_LIGHTS);
	std::partial_sort(candidates, candidates + selected, candidates + count,
		[](const candidate_t& a, const candidate_t& b) {
			return a.score != b.score ? a.score > b.score : a.light < b.light;
		});
	const int dynamicBase = R_LtcShadowCacheSlots() * LTC_SHADOW_LAYERS_PER_LIGHT;
	for (int slot = 0; slot < selected; ++slot)
	{
		dlight_t *light = &refdef->dlights[candidates[slot].light];
		if ((light->areaFlags & LS_LOCAL) &&
			tr.numCachedViewParms + LTC_SHADOW_LAYERS_PER_LIGHT > MAX_CACHED_VIEW_PARMS) continue;
		light->areaDynamicShadowSlot = slot;
		if (light->areaFlags & LS_LOCAL) R_LocalShadowNote(light->areaId, "resident + dynamic");
		++s_dynamicLightsThisFrame;
		for (int sample = 0; sample < LTC_STATIC_SHADOW_SAMPLES; ++sample)
		{
			vec3_t origin;
			R_LtcShadowSampleOrigin(light, sample, origin);
			R_LtcShadowAppendCube(light, origin, light->radius + light->areaHalfDiagonal,
				dynamicBase + (slot * LTC_STATIC_SHADOW_SAMPLES + sample) * 6,
				VPF_LTC_DYNAMIC_SHADOW);
			s_dynamicViews += 6;
		}
	}
	}

	if (r_ltcSaberShadows->integer == 3 && r_dlightMode->integer >= 2)
	{
		const int saberBaseCube = R_LtcShadowCacheSlots() * LTC_STATIC_SHADOW_SAMPLES +
			LTC_DYNAMIC_SHADOW_LIGHTS * LTC_STATIC_SHADOW_SAMPLES;
		int saberSlot = 0;
		const float gauss = 0.7745966692414834f;
		for (int i = 0; i < refdef->num_dlights && saberSlot < LTC_SCREEN_SABERS; ++i)
		{
			dlight_t *light = &refdef->dlights[i];
			if (light->areaType != DLIGHT_LINE ||
				R_ForwardPlusLightShadowSlot(i) < 0)
				continue;
			light->areaDynamicShadowSlot = saberBaseCube + 2 * saberSlot;
			for (int sample = 0; sample < 2; ++sample)
			{
				vec3_t origin;
				VectorMA(light->origin, (sample ? gauss : -gauss) * light->halfWidth,
					light->areaRight, origin);
				R_LtcShadowAppendCube(light, origin, light->radius + light->halfWidth,
					(light->areaDynamicShadowSlot + sample) * 6,
					VPF_LTC_SABER_SHADOW);
				s_saberReferenceViews += 6;
			}
			++saberSlot;
		}
	}
	else if (r_ltcSaberShadows->integer == 2 && R_LtcSaberScreenResourcesEnabled())
	{
		struct saberCandidate_t { int light; float score; } candidates[MAX_RENDER_DLIGHTS];
		int count = 0;
		for (int i = 0; i < refdef->num_dlights && count < MAX_RENDER_DLIGHTS; ++i)
		{
			dlight_t *light = &refdef->dlights[i];
			if (light->areaType != DLIGHT_LINE ||
				R_ForwardPlusLightShadowSlot(i) < 0)
				continue;
			vec3_t toLight;
			VectorSubtract(light->origin, refdef->vieworg, toLight);
			const float distanceSq = Q_max(DotProduct(toLight, toLight), 64.0f);
			const float invDistance = 1.0f / sqrtf(distanceSq);
			const float axial = DotProduct(toLight, light->areaRight) * invDistance;
			const float projectedLength = light->halfWidth *
				sqrtf(Q_max(0.0f, 1.0f - axial * axial));
			const float luminance = 0.2126f * light->color[0] +
				0.7152f * light->color[1] + 0.0722f * light->color[2];
			const float influence = Q_min(1.0f,
				light->radius * light->radius / distanceSq);
			candidates[count++] = { i, luminance * projectedLength * influence * invDistance };
		}
		const int selected = Q_min(count, LTC_SCREEN_SABERS);
		std::partial_sort(candidates, candidates + selected, candidates + count,
			[](const saberCandidate_t& a, const saberCandidate_t& b) {
				return a.score != b.score ? a.score > b.score : a.light < b.light;
			});
		for (int channel = 0; channel < selected; ++channel)
			refdef->dlights[candidates[channel].light].areaDynamicShadowSlot = channel;
	}
}

// Dedicated, refreshed source slots. Never borrow the persistent static LTC
// cache for moving emitters: it has no source-pose key and omits moving brushes.
void R_EmitterShadowGatherViews(trRefdef_t *scene)
{
	if (!scene->emitterScene || !r_emitterShadows->integer || R_CompareOff(RC_EMITTER_SHADOWS) ||
		!tr.ltcShadowArrayImage || !tr.ltcShadowScratchFbo)
		return;
	emitterScene_s &data = *scene->emitterScene;
	const int baseCube =
		R_LtcShadowCacheSlots() * LTC_STATIC_SHADOW_SAMPLES + LTC_EXTRA_SHADOW_LAYERS / 6;
	for (int slot = 0; slot < data.shadowCount; ++slot)
	{
		dlight_t &l = data.lights[data.shadowLights[slot]];
		if (l.areaType != DLIGHT_RECT)
			continue; // line sources use probe visibility; their fog proxy keeps its original
					  // shadow path
		if (tr.numCachedViewParms + LTC_SHADOW_LAYERS_PER_LIGHT > MAX_CACHED_VIEW_PARMS)
			break;
		l.areaDynamicShadowSlot = baseCube + slot * LTC_STATIC_SHADOW_SAMPLES;
		for (int sample = 0; sample < LTC_STATIC_SHADOW_SAMPLES; ++sample)
		{
			vec3_t origin;
			R_LtcShadowSampleOrigin(&l, sample, origin);
			R_LtcShadowAppendCube(&l, origin, l.radius, (l.areaDynamicShadowSlot + sample) * 6,
								  VPF_EMITTER_SHADOW);
		}
		const int original = data.sceneLightIndices[data.shadowLights[slot]];
		if (original >= 0 && original < scene->num_dlights)
		{
			scene->dlights[original].areaShadowSlot =
				l.areaDynamicShadowSlot / LTC_STATIC_SHADOW_SAMPLES;
			scene->dlights[original].areaDynamicShadowSlot = -1;
		}
	}
}
