// Additional, direct material/area irradiance at moving receiver probes.
// Included by tr_arealights.cpp; independent of the immutable C04 reflected field.
#include "tr_allocator.h"
#include "tr_emitter_probe_math.h"
#include "tr_rtbvh.h"
namespace
{
struct emitterCaster_t
{
	int entity = -1;
	rtBvh_t bvh;
	std::vector<rtTri_t> triangles;
};
static emitterCaster_t s_probeWorld;
static bool s_probeWorldBuilt = false;
static std::vector<emitterCaster_t> s_probeCasters;
static struct
{
	int characters = 0, pointSamples = 0, areaSamples = 0;
	int lights = 0, receivers = 0, shadowLights = 0, rays = 0, rayDrops = 0, casters = 0,
		triangles = 0;
} s_probeStats;
static bool ProbeLightWanted()
{
	return (r_emitterLightProbes->integer || (r_characterLighting->integer &&
		(r_characterLightSources->integer & CHAR_MATERIAL)) || r_characterLighting->integer == 2) &&
		!R_CompareOff(RC_EMITTER_PROBES);
}
static bool ProbeShadowsWanted()
{
	return r_emitterShadows->integer && !R_CompareOff(RC_EMITTER_SHADOWS);
}
static float ProbeArea(const dlight_t &l)
{
	return l.areaType == DLIGHT_LINE ? 4 * EmitterProbe::Pi * l.halfWidth * l.halfHeight
									 : 4 * l.halfWidth * l.halfHeight;
}
static float ProbeLuma(const dlight_t &l)
{
	return .2126f * l.color[0] + .7152f * l.color[1] + .0722f * l.color[2];
}
static bool ProbeBuild(emitterCaster_t &caster, const std::vector<float> &p)
{
	if (p.empty() || !RtBvh_Build(p.data(), (int)p.size() / 9, &caster.bvh))
		return false;
	caster.triangles.resize(p.size() / 9);
	RtBvh_PackTriangles(&caster.bvh, p.data(), caster.triangles.data());
	return true;
}
static void ProbeTransform(const refEntity_t *e, const float *local, float *world)
{
	VectorCopy(e->origin, world);
	for (int k = 0; k < 3; ++k)
		VectorMA(world, local[k], e->axis[k], world);
}
static void ProbeBspPositions(const msurface_t &surface, const refEntity_t *e, int limit,
							  std::vector<float> &p)
{
	if (!surface.data || !R_RtShaderTraced(surface.shader))
		return;
	const surfaceType_t type = *surface.data;
	if (type != SF_FACE && type != SF_GRID && type != SF_TRIANGLES)
		return;
	const srfBspSurface_t *b = (const srfBspSurface_t *)surface.data;
	for (int i = 0; i + 2 < b->numIndexes && (int)p.size() / 9 < limit; i += 3)
	{
		bool valid = true;
		for (int k = 0; k < 3; ++k)
			valid &= b->indexes[i + k] < (unsigned)b->numVerts;
		if (!valid)
			continue;
		for (int k = 0; k < 3; ++k)
		{
			vec3_t v;
			if (e)
				ProbeTransform(e, b->verts[b->indexes[i + k]].xyz, v);
			else
				VectorCopy(b->verts[b->indexes[i + k]].xyz, v);
			p.insert(p.end(), v, v + 3);
		}
	}
}
static void ProbeWorldBuild()
{
	if (s_probeWorldBuilt)
		return;
	s_probeWorldBuilt = true;
	if (!tr.world || !tr.world->bmodels)
		return;
	std::vector<float> p;
	const bmodel_t &b = tr.world->bmodels[0];
	for (int i = 0; i < b.numSurfaces; ++i)
		ProbeBspPositions(tr.world->surfaces[b.firstSurface + i], nullptr, RTBVH_MAX_TRIS, p);
	ProbeBuild(s_probeWorld, p);
}
static void ProbeAnchor(const trRefEntity_t &ent, vec3_t anchor, float &halfHeight)
{
	const refEntity_t &e = ent.e;
	VectorCopy((e.renderfx & RF_LIGHTING_ORIGIN) ? e.lightingOrigin : e.origin, anchor);
	vec3_t mn, mx;
	R_ModelBounds(e.hModel, mn, mx);
	const model_t *m = R_GetModelByHandle(e.hModel);
	if (m && m->type == MOD_MESH && m->data.mdv[0] && m->data.mdv[0]->frames)
	{
		const mdvModel_t *mesh = m->data.mdv[0];
		const int frame = Com_Clampi(0, mesh->numFrames - 1, e.frame);
		const int oldFrame = Com_Clampi(0, mesh->numFrames - 1, e.oldframe);
		const float backlerp = Com_Clamp(0, 1, e.backlerp);
		for (int k = 0; k < 3; ++k)
		{
			mn[k] = mesh->frames[frame].bounds[0][k] * (1 - backlerp) + mesh->frames[oldFrame].bounds[0][k] * backlerp;
			mx[k] = mesh->frames[frame].bounds[1][k] * (1 - backlerp) + mesh->frames[oldFrame].bounds[1][k] * backlerp;
		}
	}
	if (m && (m->type == MOD_BRUSH || m->type == MOD_MESH) && !(e.renderfx & RF_LIGHTING_ORIGIN))
	{
		vec3_t center;
		for (int k = 0; k < 3; ++k)
			center[k] = .5f * (mn[k] + mx[k]);
		ProbeTransform(&e, center, anchor);
	}
	float extent = 0;
	for (int k = 0; k < 3; ++k)
		extent += fabsf(e.axis[k][2]) * (mx[k] - mn[k]) * .5f;
	halfHeight = Com_Clamp(4, 512, Q_max(extent, e.radius * .5f));
}
static void ProbeMovingCasters(const trRefdef_t *scene)
{
	s_probeCasters.clear();
	int total = 0;
	for (int i = 0;
		 i < scene->num_entities && (int)s_probeCasters.size() < r_emitterShadowMaxCasters->integer;
		 ++i)
	{
		trRefEntity_t *ent = scene->entities + i;
		const refEntity_t &e = ent->e;
		if (e.reType != RT_MODEL || (e.renderfx & (RF_FIRST_PERSON | RF_DEPTHHACK | RF_VOLUMETRIC)))
			continue;
		const int remain = r_emitterShadowMaxTriangles->integer - total;
		if (remain <= 0)
			break;
		std::vector<float> p;
		const model_t *m = R_GetModelByHandle(e.hModel);
		if (m && m->type == MOD_BRUSH && m->data.bmodel)
		{
			const bmodel_t *b = m->data.bmodel;
			world_t *w = R_GetWorld(b->worldIndex);
			if (w)
				for (int j = 0; j < b->numSurfaces; ++j)
					ProbeBspPositions(w->surfaces[b->firstSurface + j], &e, remain, p);
		}
		else if (e.ghoul2)
			R_GhoulProbeCaster(ent, i, remain, p);
		if (p.empty() && m && m->type == MOD_MESH && m->data.mdv[0])
		{
			const mdvModel_t *model = m->data.mdv[0];
			const int f = Com_Clampi(0, model->numFrames - 1, e.frame),
					  of = Com_Clampi(0, model->numFrames - 1, e.oldframe);
			const float lerp = Com_Clamp(0, 1, e.backlerp);
			for (int j = 0; j < model->numSurfaces; ++j)
			{
				const mdvSurface_t &s = model->surfaces[j];
				if (!R_RtShaderTraced(FogModelShader(e, s)))
					continue;
				for (int t = 0; t + 2 < s.numIndexes && (int)p.size() / 9 < remain; t += 3)
					for (int k = 0; k < 3; ++k)
					{
						const int v = s.indexes[t + k];
						vec3_t local, world;
						for (int c = 0; c < 3; ++c)
							local[c] = s.verts[f * s.numVerts + v].xyz[c] * (1 - lerp) +
									   s.verts[of * s.numVerts + v].xyz[c] * lerp;
						ProbeTransform(&e, local, world);
						p.insert(p.end(), world, world + 3);
					}
			}
		}
		emitterCaster_t c;
		c.entity = i;
		if (ProbeBuild(c, p))
		{
			total += (int)p.size() / 9;
			s_probeCasters.push_back(std::move(c));
		}
	}
	s_probeStats.casters = (int)s_probeCasters.size();
	s_probeStats.triangles = total;
}
static bool ProbeVisible(const float *origin, const float *end, int receiver)
{
	if (s_probeStats.rays >= r_emitterShadowMaxRays->integer)
	{
		++s_probeStats.rayDrops;
		return true;
	}
	++s_probeStats.rays;
	vec3_t d;
	VectorSubtract(end, origin, d);
	const float length = VectorNormalize(d);
	if (length <= 1)
		return true;
	auto hit = [&](const emitterCaster_t &c) {
		return !c.bvh.nodes.empty() &&
			   RtBvh_AnyHit(c.bvh.nodes.data(), (int)c.bvh.nodes.size(), c.triangles.data(), origin,
							d, .5f, length - .5f, nullptr);
	};
	if (hit(s_probeWorld))
		return false;
	for (const auto &c : s_probeCasters)
		if (c.entity != receiver && hit(c))
			return false;
	return true;
}
static float ProbeScore(const dlight_t &l, const float *point)
{
	return ProbeArea(l) * ProbeLuma(l) / Q_max(64.0f, DistanceSquared(l.origin, point));
}
static bool ProbeSameGeometry(const dlight_t &a, const dlight_t &b)
{
	return a.areaType == b.areaType && DistanceSquared(a.origin, b.origin) < .01f &&
		   fabsf(a.halfWidth - b.halfWidth) < .01f && fabsf(a.halfHeight - b.halfHeight) < .01f &&
		   DistanceSquared(a.areaRight, b.areaRight) < .0001f &&
		   DistanceSquared(a.areaUp, b.areaUp) < .0001f;
}
} // namespace
bool R_EmitterShadowEligible(const dlight_t &l)
{
	return EmitterProbe::Eligible(ProbeArea(l), ProbeLuma(l), r_emitterShadowMinArea->value,
								  r_emitterShadowMinIntensity->value,
								  r_emitterShadowMinPower->value);
}
int R_EmitterShadowLayers()
{
	return r_emitterShadows && r_emitterShadows->integer
			   ? EMITTER_SHADOW_MAX_LIGHTS * LTC_SHADOW_LAYERS_PER_LIGHT
			   : 0;
}
void R_EmitterProbeClear()
{
	s_probeWorld = emitterCaster_t();
	s_probeWorldBuilt = false;
	s_probeCasters.clear();
	s_probeStats = {};
}
void R_EmitterPrepareScene(trRefdef_t *scene)
{
	scene->emitterScene = nullptr;
	s_probeStats = {};
	s_probeCasters.clear();
	for (int i = 0; i < scene->num_dlights; ++i)
		scene->dlights[i].areaFlags &= ~AREALIGHT_PROBE_DIFFUSE;
	if ((!ProbeLightWanted() && !ProbeShadowsWanted()) || !tr.world ||
		(scene->rdflags & RDF_NOWORLDMODEL))
		return;
	const bool allFamilies = ProbeLightWanted();
	std::vector<dlight_t> gathered(256);
	s_probeEmitterCollection = allFamilies;
	s_probeReplaced.clear();
	const bool materials = !allFamilies || r_emitterLightProbes->integer || ProbeShadowsWanted() ||
		(r_characterLightSources->integer & CHAR_MATERIAL);
	const int count = materials ? R_VolumetricEmitterLights(scene, scene->vieworg, gathered.data(), 256) : 0;
	s_probeEmitterCollection = false;
	gathered.resize(count);
	struct source_t
	{
		dlight_t light;
		int original;
		const char *material;
	};
	std::vector<source_t> sources;
	for (int i = 0; i < count; ++i)
		sources.push_back({gathered[i], -1, s_probeMaterials[i]});
	for (int i = 0; i < scene->num_dlights; ++i)
	{
		const dlight_t &l = scene->dlights[i];
		if ((l.areaFlags & LS_LOCAL) || (l.areaType != DLIGHT_RECT && l.areaType != DLIGHT_LINE))
			continue;
		if (!r_emitterLightProbes->integer && !ProbeShadowsWanted() &&
			(r_characterLighting->integer == 1 || !(r_characterLightSources->integer & CHAR_AREA)))
			continue;
		if ((!allFamilies || r_emitterLightProbes->integer) && l.areaId >= 0 && l.areaId < (int)s_al.lights.size() &&
			s_al.lights[l.areaId].automatic &&
			(allFamilies ? s_probeReplaced : s_fogReplaced).count(s_al.lights[l.areaId].name))
			continue;
		sources.push_back({l, i, nullptr});
	}
	std::stable_sort(sources.begin(), sources.end(), [&](const source_t &a, const source_t &b) {
		return ProbeScore(a.light, scene->vieworg) > ProbeScore(b.light, scene->vieworg);
	});
	const int n = Q_min((int)sources.size(), r_emitterProbeMaxLights->integer);
	// A point-only frame needs the receiver list, but an empty scene must
	// never allocate one (including shadow-only compare views).
	const bool pointScene = allFamilies && r_characterLighting->integer == 2 &&
		(r_characterLightSources->integer & CHAR_POINT) && R_ForwardPlusActive() &&
		r_dlightMode->integer != 3 && scene->num_dlights > 0;
	if (!n && !pointScene)
		return;
	emitterScene_s *data = ojkAlloc<emitterScene_s>(*backEndData->perFrameMemory);
	if (!data)
		return;
	Com_Memset(data, 0, sizeof(*data));
	scene->emitterScene = data;
	data->numLights = n;
	for (int i = 0; i < n; ++i)
	{
		data->lights[i] = sources[i].light;
		data->sceneLightIndices[i] = sources[i].original;
		if (ProbeLightWanted() && sources[i].original >= 0)
			scene->dlights[sources[i].original].areaFlags |= AREALIGHT_PROBE_DIFFUSE;
		data->lights[i].areaShadowSlot = -1;
		data->lights[i].areaDynamicShadowSlot = -1;
	}
	// Prefer the actual automatic LTC (including its shadow map) over
	// material SH for the same lamp. Only suppress a nearby matching panel:
	// the same shader can occur in several rooms. Keep the legacy SH list
	// and world flags untouched for every other receiver.
	if (r_characterLighting->integer && (r_characterLightSources->integer & CHAR_AREA))
	{
		for (int i = 0; i < scene->num_dlights; ++i)
		{
			const dlight_t &l = scene->dlights[i];
			if (l.areaType != DLIGHT_RECT || l.areaId < 0 || l.areaId >= (int)s_al.lights.size() ||
				!s_al.lights[l.areaId].automatic)
				continue;
			for (int j = 0; j < n; ++j)
			{
				dlight_t &panel = data->lights[j];
				const float reach = l.areaHalfDiagonal + panel.areaHalfDiagonal + 2;
				if (sources[j].material && DistanceSquared(l.origin, panel.origin) <= reach * reach &&
					!Q_stricmp(s_al.lights[l.areaId].name, sources[j].material))
					panel.areaFlags |= AREALIGHT_CHARACTER_MATERIAL;
			}
		}
	}
	if (ProbeShadowsWanted())
		for (int i = 0; i < n && data->shadowCount < r_emitterShadowMaxLights->integer; ++i)
			if (R_EmitterShadowEligible(data->lights[i]))
				data->shadowLights[data->shadowCount++] = i;
	struct receiver_t
	{
		int entity;
		float distance;
	};
	std::vector<receiver_t> receivers;
	for (int i = 0; i < scene->num_entities && i < MAX_REFENTITIES; ++i)
	{
		const trRefEntity_t &e = scene->entities[i];
		if (e.e.reType != RT_MODEL || (e.e.renderfx & RF_VOLUMETRIC) ||
			(!r_emitterLightProbes->integer && !R_CharacterReceiver(scene, &e)))
			continue;
		vec3_t anchor;
		float height;
		ProbeAnchor(e, anchor, height);
		float distance = DistanceSquared(anchor, scene->vieworg);
		if (distance <= r_emitterProbeDistance->value * r_emitterProbeDistance->value)
			receivers.push_back({i, distance});
	}
	std::stable_sort(
		receivers.begin(), receivers.end(),
		[](const receiver_t &a, const receiver_t &b) { return a.distance < b.distance; });
	if (ProbeLightWanted())
		for (int i = 0; i < Q_min((int)receivers.size(), r_emitterProbeMaxEntities->integer); ++i)
			data->receivers[receivers[i].entity] = 1;
	s_probeStats.lights = n;
	s_probeStats.shadowLights = data->shadowCount;
	if (ProbeLightWanted() && data->shadowCount)
	{
		ProbeWorldBuild();
		ProbeMovingCasters(scene);
	}
}
int R_EmitterShadowCube(const trRefdef_t *scene, const dlight_t *light, float *farPlane)
{
	if (!ProbeShadowsWanted() || !scene->emitterScene)
		return -1;
	const emitterScene_s &data = *scene->emitterScene;
	for (int i = 0; i < data.shadowCount; ++i)
	{
		const dlight_t &l = data.lights[data.shadowLights[i]];
		if (ProbeSameGeometry(*light, l))
		{
			if (farPlane)
				*farPlane = l.radius;
			return l.areaDynamicShadowSlot;
		}
	}
	return -1;
}
// The diffuse of a plain unshadowed point has the same finite source and
// range window as CalcPointLightAttenuation. Shadowed lights, spots, cookies
// and traced views stay in the fragment loop. No per-camera light ranking.
// Match CharacterPointAttenuation in lightall.glsl before projecting to SH.
static float CharacterPointAttenuation(float attenuation, const vec3_t color, float limit)
{
	const float peak = attenuation * Q_max(color[0], Q_max(color[1], color[2]));
	const float knee = .25f * limit;
	if (limit <= 0 || peak <= knee)
		return attenuation;
	const float excess = peak - knee;
	const float span = limit - knee;
	return attenuation * ((knee + span * (excess / (span + excess))) / peak);
}

static void CharacterPointSH(float coeff[3][4], const vec3_t point, const trRefdef_t *scene)
{
	const float meters = R_PBRMetersPerWorldUnit();
	for (int i = 0; i < scene->num_dlights; ++i)
	{
		const dlight_t &l = scene->dlights[i];
		if ((l.areaFlags & LS_LOCAL) || l.areaType != DLIGHT_POINT || l.spot || l.radius <= 0 || R_ForwardPlusLightShadowSlot(i) >= 0)
			continue;
		vec3_t dir;
		VectorSubtract(l.origin, point, dir);
		const float d2 = DotProduct(dir, dir);
		if (d2 >= l.radius * l.radius)
			continue;
		const float d = VectorNormalize(dir);
		float attenuation = Com_Clamp(0, 1, .5f * l.radius * l.radius / Q_max(d2, 1e-6f) - .5f);
		if (r_pbrPhysical->integer)
		{
			const float edge = Com_Clamp(0, 1, (d / Q_max(l.radius, .0001f) - .8f) * 5);
			attenuation = (1 - edge * edge * (3 - 2 * edge)) /
				(Q_max(1e-8f, Q_max(d2, l.emitterRadius * l.emitterRadius)) * meters * meters);
		}
		attenuation = CharacterPointAttenuation(attenuation, l.color, r_characterPointLimit->value);
		EmitterProbe::Add(coeff, l.color, dir, EmitterProbe::Pi, attenuation);
		++s_probeStats.pointSamples;
	}
}

void R_EmitterProbeEntity(EntityBlock &block, const trRefdef_t *scene, const trRefEntity_t *entity,
						  int entityIndex)
{
	const bool character = block.emitterProbeParams[3] > 0;
	if (character)
		++s_probeStats.characters;
	if ((!character && !r_emitterLightProbes->integer) ||
		!ProbeLightWanted() || !scene->emitterScene || entityIndex < 0 ||
		entityIndex >= MAX_REFENTITIES || !scene->emitterScene->receivers[entityIndex] ||
		r_fullbright->integer)
		return;
	const emitterScene_s &data = *scene->emitterScene;
	vec3_t anchor;
	float height;
	ProbeAnchor(*entity, anchor, height);
	const bool project = character && r_characterLighting->integer == 2 && R_ForwardPlusActive();
	const bool points = project && r_dlightMode->integer != 3 &&
		(r_characterLightSources->integer & CHAR_POINT);
	if (character)
		height = Com_Clamp(8, 24, .35f * entity->e.radius * R_MaxEntityAxisScale(entity));
	++s_probeStats.receivers;
	const int side = Com_Clampi(2, 8, (int)floorf(sqrtf((float)r_emitterProbeSamples->integer)));
	const float gain = r_emitterProbeScale->value;
	for (int probe = 0; probe < 3; ++probe)
	{
		vec3_t point;
		VectorCopy(anchor, point);
		point[2] += (probe - 1) * height;
		float(*coeff)[4] = &block.emitterSH[probe * 3];
		if (points)
			CharacterPointSH(coeff, point, scene);
		for (int i = 0; i < data.numLights; ++i)
		{
			const dlight_t &l = data.lights[i];
			if (character)
			{
				if (data.sceneLightIndices[i] < 0)
				{
					if (!(r_characterLightSources->integer & CHAR_MATERIAL) || (l.areaFlags & AREALIGHT_CHARACTER_MATERIAL))
						continue;
				}
				else if (!project || !(r_characterLightSources->integer & CHAR_AREA) ||
					(l.areaType == DLIGHT_LINE && r_ltcSaberShadows->integer) ||
					(l.areaType == DLIGHT_RECT && scene->dlights[data.sceneLightIndices[i]].areaShadowSlot >= 0))
					continue;
				++s_probeStats.areaSamples;
			}
			bool shadow = false;
			for (int j = 0; j < data.shadowCount; ++j)
				shadow |= data.shadowLights[j] == i;
			const float range = Q_max(1.0f, l.radius - l.areaHalfDiagonal);
			vec3_t delta;
			VectorSubtract(point, l.origin, delta);
			float fade;
			if (l.areaType == DLIGHT_RECT)
			{
				vec3_t nearest;
				VectorMA(l.origin,
						 Com_Clamp(-l.halfWidth, l.halfWidth, DotProduct(delta, l.areaRight)),
						 l.areaRight, nearest);
				VectorMA(nearest,
						 Com_Clamp(-l.halfHeight, l.halfHeight, DotProduct(delta, l.areaUp)),
						 l.areaUp, nearest);
				fade = EmitterProbe::RangeFade(Distance(point, nearest), range);
				if (fade <= 0)
					continue;
				for (int y = 0; y < side; ++y)
					for (int x = 0; x < side; ++x)
					{
						EmitterProbe::Sample s;
						if (!EmitterProbe::RectangleSample(
								l.origin, l.areaRight, l.areaUp, l.halfWidth, l.halfHeight,
								(l.areaFlags & AREALIGHT_TWO_SIDED) != 0, point, x, y, side, s))
							continue;
						if (shadow && !ProbeVisible(point, s.point, entityIndex))
							continue;
						EmitterProbe::Add(coeff, l.color, s.direction, s.solidAngle, gain * fade);
					}
			}
			else
			{
				vec3_t nearest;
				VectorMA(l.origin,
						 Com_Clamp(-l.halfWidth, l.halfWidth, DotProduct(delta, l.areaRight)),
						 l.areaRight, nearest);
				fade = EmitterProbe::RangeFade(Q_max(0.0f, Distance(point, nearest) - l.halfHeight),
											   range);
				if (fade <= 0)
					continue;
				vec3_t radial, up;
				PerpendicularVector(radial, l.areaRight);
				CrossProduct(l.areaRight, radial, up);
				const int samples = side * side;
				for (int j = 0; j < samples; ++j)
				{
					const float angle = (j % side + .5f) * (2 * EmitterProbe::Pi / side);
					vec3_t normal, sample, dir;
					for (int c = 0; c < 3; ++c)
					{
						normal[c] = cosf(angle) * radial[c] + sinf(angle) * up[c];
						sample[c] =
							l.origin[c] +
							(-1 + 2 * (j / side + .5f) / side) * l.halfWidth * l.areaRight[c] +
							l.halfHeight * normal[c];
						dir[c] = sample[c] - point[c];
					}
					const float distance = VectorNormalize(dir);
					const float projected = Q_max(0.0f, -DotProduct(normal, dir));
					if (projected <= 0 || distance <= 1e-4f)
						continue;
					if (shadow && !ProbeVisible(point, sample, entityIndex))
						continue;
					EmitterProbe::Add(
						coeff, l.color, dir,
						Q_min(2 * EmitterProbe::Pi,
							  ProbeArea(l) * projected / (samples * distance * distance)),
						gain * fade);
				}
			}
		}
	}
	VectorSet4(block.emitterProbeParams, anchor[2], 1.0f / height,
		points ? 3 : project ? 2 : 1, character ? 1 : 0);
}
void R_EmitterProbeInfo_f()
{
	if (r_characterLighting->integer)
		ri.Printf(PRINT_ALL, "Character lighting: mode %d mask %d characters %d point samples %d area candidates %d\n",
			r_characterLighting->integer, r_characterLightSources->integer, s_probeStats.characters,
			s_probeStats.pointSamples, s_probeStats.areaSamples);
	ri.Printf(PRINT_ALL,
			  "Emitter probes: %d lights, %d receivers, %d shadow sources; %d moving casters / %d "
			  "triangles; %d visibility rays, %d unshadowed budget fallbacks\n",
			  s_probeStats.lights, s_probeStats.receivers, s_probeStats.shadowLights,
			  s_probeStats.casters, s_probeStats.triangles, s_probeStats.rays,
			  s_probeStats.rayDrops);
}
