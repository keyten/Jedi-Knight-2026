// Relative preview and scene-referred direct sky for verified, unbaked BSPs.
#include "tr_local.h"
#include "tr_lightscene.h"
#include "tr_pbr_contract.h"
#include "tr_rtbvh.h"
#include "json.h"
#include "lightrecon/disk.h"

#include <algorithm>
#include <cmath>
#include <cstdlib>

cvar_t *r_skyDiffuse, *r_skyDiffuseMode, *r_skyDiffuseSamples, *r_skyDiffuseSun;

// The same BSP triangle extraction as the static ray-traced shadow scene.
void R_RtAppendBspSurface(const msurface_t *surface, std::vector<float> &xyz);

namespace {
constexpr int SKY_TRIANGLE_PREFILTER_LIMIT = 32;

struct SkyDiffuse {
	image_t image{};
	GLuint buffer = 0;
	char source[MAX_QPATH]{};
	char bspHash[65]{}, loadedHash[65]{};
	const char *status = "no world profile";
	const char *state = "unknown";
	int shape = 0; // 1 overcast, 2 sunny
	bool provisional = false;
	bool scene = false;
	bool published = false;
	vec4_t dome{}, bounds{}, sun{}, sunRgb{};
	int skyTriangles = 0;
	int prefilterTexel = 0, prefilterCount = 0;
	std::vector<rtNode_t> nodes;
	std::vector<rtTri_t> triangles;
} sky;

bool JsonLiteral(const char *p, const char *end, const char *word)
{
	const size_t size = strlen(word);
	return p && size <= size_t(end - p) && !strncmp(p, word, size) &&
		(p + size == end || strchr(" \r\n\t,]}", p[size]));
}

bool JsonString(const char *obj, const char *end, const char *key, char *out, size_t size)
{
	const char *p = JSON_ObjectGetNamedValue(obj, end, key);
	return p && JSON_ValueGetType(p, end) == JSONTYPE_STRING &&
		JSON_ValueGetString(p, end, out, size) > 1;
}

bool HashString(const char *obj, const char *end, const char *key, char *out)
{
	return JsonString(obj, end, key, out, 65) && strlen(out) == 64 &&
		strspn(out, "0123456789abcdef") == 64;
}

bool JsonNumber(const char *p, const char *end, float &out, float lo, float hi)
{
	if (!p || p >= end || (*p != '-' && (*p < '0' || *p > '9')))
		return false;
	char *stop = nullptr;
	const float value = std::strtof(p, &stop);
	if (stop == p || stop > end || (stop < end && !strchr(" \r\n\t,]}", *stop)) ||
		!std::isfinite(value) || value < lo || value > hi)
		return false;
	out = value;
	return true;
}

bool JsonVector(const char *obj, const char *end, const char *key, float *out, float lo, float hi)
{
	const char *value = JSON_ObjectGetNamedValue(obj, end, key);
	const char *values[4];
	if (!value || JSON_ArrayGetIndex(value, end, values, 4) != 3)
		return false;
	for (int i = 0; i < 3; ++i)
		if (!JsonNumber(values[i], end, out[i], lo, hi))
			return false;
	return true;
}

bool ReadProfile(const char *map, const char *data, int length)
{
	if (length <= 0 || length > 16384)
		return false;
	const char *end = data + length;
	char name[MAX_QPATH], state[16];
	if (JSON_ValueGetType(data, end) != JSONTYPE_OBJECT ||
		!JsonString(data, end, "map", name, sizeof(name)) || strcmp(map, name) ||
		!HashString(data, end, "bspHash", sky.bspHash) ||
		!HashString(data, end, "loadedBspHash", sky.loadedHash) ||
		!JsonLiteral(JSON_ObjectGetNamedValue(data, end, "unbakedPreview"), end, "true"))
		return false;
	const char *profile = JSON_ObjectGetNamedValue(data, end, "sky");
	if (!profile || JSON_ValueGetType(profile, end) != JSONTYPE_OBJECT ||
		!JsonString(profile, end, "state", state, sizeof(state)) ||
		!JsonVector(profile, end, "dome", sky.dome, 0.0f, 64.0f))
		return false;
	const char *provisional = JSON_ObjectGetNamedValue(profile, end, "provisional");
	sky.provisional = JsonLiteral(provisional, end, "true");
	if (!sky.provisional && !JsonLiteral(provisional, end, "false"))
		return false;

	if (!strcmp(state, "overcast"))
		sky.shape = 1, sky.state = "overcast";
	else if (!strcmp(state, "sunny"))
		sky.shape = 2, sky.state = "sunny";
	else if (!strcmp(state, "absent"))
		sky.state = "absent";
	else if (strcmp(state, "unknown"))
		return false;
	if (!sky.shape && VectorLengthSquared(sky.dome) != 0.0f)
		return false;

	const char *sun = JSON_ObjectGetNamedValue(profile, end, "sun");
	if (JsonLiteral(sun, end, "null"))
		return true;
	float diameter = 0.0f;
	if (sky.shape != 2 || !sun || JSON_ValueGetType(sun, end) != JSONTYPE_OBJECT ||
		!JsonVector(sun, end, "direction", sky.sun, -1.0f, 1.0f) ||
		!JsonVector(sun, end, "color", sky.sunRgb, 0.0f, 64.0f) ||
		!JsonNumber(JSON_ObjectGetNamedValue(sun, end, "diameter"), end, diameter, 0.001f, 179.0f) ||
		sky.sun[2] <= 0.0f || fabsf(VectorNormalize(sky.sun) - 1.0f) > 0.001f)
		return false;
	sky.sun[3] = 1.0f - cosf(DEG2RAD(diameter * 0.5f));
	return true;
}

bool IsBlack(const byte *data, size_t bytes)
{
	return std::all_of(data, data + bytes, [](byte value) { return value == 0; });
}

bool UnbakedBsp(const dheader_t *header, size_t length)
{
	const byte *raw = reinterpret_cast<const byte *>(header);
	for (int index : {LUMP_LIGHTMAPS, LUMP_LIGHTGRID, LUMP_DRAWVERTS})
	{
		const lump_t &lump = header->lumps[index];
		if (lump.fileofs < 0 || lump.filelen < 0 || size_t(lump.fileofs) > length ||
			size_t(lump.filelen) > length - size_t(lump.fileofs))
			return false;
		const byte *data = raw + lump.fileofs;
		if (index == LUMP_LIGHTMAPS && !IsBlack(data, lump.filelen))
			return false;
		if (index == LUMP_LIGHTGRID)
		{
			if (lump.filelen % sizeof(dgrid_t))
				return false;
			for (size_t i = 0; i < size_t(lump.filelen); i += sizeof(dgrid_t))
				if (!IsBlack(data + i, 6 * MAXLIGHTMAPS))
					return false;
		}
		if (index == LUMP_DRAWVERTS)
		{
			if (lump.filelen % sizeof(drawVert_t))
				return false;
			for (size_t i = 0; i < size_t(lump.filelen); i += sizeof(drawVert_t))
				for (int style = 0; style < MAXLIGHTMAPS; ++style)
					if (!IsBlack(data + i + offsetof(drawVert_t, color) + 4 * style, 3))
						return false;
		}
	}
	return true;
}

const char *ModeRestriction()
{
	if (!R_SkyDiffuseSupported())
		return "renderer disabled or missing buffer textures / sampler capacity";
	if (!tr.linearLight || !r_hdr->integer || r_pbrPhysical->integer)
		return "needs relative linear HDR (r_linearLighting 1, r_hdr 1, r_pbrPhysical 0)";
	if (r_diffuseIBL->integer || r_lightReconUse->integer || r_ssgi->integer)
		return "disable diffuse IBL, reconstructed lighting and SSGI for this diagnostic";
	if (r_sunlightMode->integer || r_forceSun->integer)
		return "use r_sunlightMode 0 and r_forceSun 0 with the explicit profile sun";
	return nullptr;
}

void BuildVisibility(const world_t *world, const dsurface_t *sourceSurfaces)
{
	const int start = ri.Milliseconds();
	std::vector<float> xyz;
	std::vector<byte> classes;
	vec3_t mins, maxs;
	ClearBounds(mins, maxs);
	for (int i = 0; i < world->numWorldSurfaces; ++i)
	{
		const msurface_t &surface = world->surfaces[i];
		const dshader_t &material = world->shaders[LittleLong(sourceSurfaces[i].shaderNum)];
		if (!surface.data || !surface.shader || (material.surfaceFlags & SURF_NODRAW))
			continue;
		const bool isSky = (material.surfaceFlags & SURF_SKY) != 0;
		const shader_t &shader = *surface.shader;
		if (!isSky && shader.sort != SS_OPAQUE &&
			shader.depthPrepass != DEPTHPREPASS_ALPHATESTED && !(material.contentFlags & CONTENTS_SOLID))
			continue;
		const size_t first = xyz.size();
		R_RtAppendBspSurface(&surface, xyz);
		classes.resize(xyz.size() / 9, isSky ? 1 : 0);
		if (isSky)
		{
			sky.skyTriangles += (xyz.size() - first) / 9;
			for (size_t j = first; j < xyz.size(); j += 3)
				AddPointToBounds(&xyz[j], mins, maxs);
		}
	}
	if (!sky.skyTriangles)
	{
		sky.status = "BSP has no drawable SURF_SKY triangles";
		return;
	}
	rtBvh_t bvh;
	if (!RtBvh_Build(xyz.data(), int(classes.size()), &bvh))
	{
		sky.status = "world BVH exceeds format limits";
		return;
	}
	const size_t nodesBytes = bvh.nodes.size() * sizeof(rtNode_t);
	const size_t trianglesBytes = classes.size() * sizeof(rtTri_t);
	const bool prefilterFits = (nodesBytes + trianglesBytes) / 16 < (1u << 24);
	const int prefilterCount = prefilterFits && sky.skyTriangles <= SKY_TRIANGLE_PREFILTER_LIMIT ? sky.skyTriangles : 0;
	const size_t prefilterBytes = prefilterCount * sizeof(rtTri_t);
	const size_t bytes = nodesBytes + trianglesBytes + prefilterBytes;
	if (bytes / 16 > size_t(glRefConfig.maxTextureBufferSize))
	{
		sky.status = "world BVH exceeds the GPU texture buffer limit";
		return;
	}
	VectorAdd(mins, maxs, sky.bounds);
	VectorScale(sky.bounds, 0.5f, sky.bounds);
	sky.bounds[3] = Distance(sky.bounds, maxs) + 1.0f;
	sky.triangles.resize(classes.size());
	RtBvh_PackTriangles(&bvh, xyz.data(), sky.triangles.data());
	for (size_t i = 0; i < classes.size(); ++i)
		sky.triangles[i].f0 = classes[bvh.order[i]];
	sky.nodes.swap(bvh.nodes);
	std::vector<rtTri_t> prefilter;
	if (prefilterCount)
	{
		prefilter.reserve(prefilterCount);
		for (const rtTri_t &triangle : sky.triangles)
			if (triangle.f0)
				prefilter.push_back(triangle);
	}
	sky.prefilterTexel = int((nodesBytes + trianglesBytes) / 16);
	sky.prefilterCount = prefilterCount;
	qglGenBuffers(1, &sky.buffer);
	qglBindBuffer(GL_TEXTURE_BUFFER, sky.buffer);
	qglBufferData(GL_TEXTURE_BUFFER, bytes, nullptr, GL_STATIC_DRAW);
	qglBufferSubData(GL_TEXTURE_BUFFER, 0, nodesBytes, sky.nodes.data());
	qglBufferSubData(GL_TEXTURE_BUFFER, nodesBytes, trianglesBytes, sky.triangles.data());
	if (prefilterBytes)
		qglBufferSubData(GL_TEXTURE_BUFFER, nodesBytes + trianglesBytes, prefilterBytes, prefilter.data());
	qglBindBuffer(GL_TEXTURE_BUFFER, 0);
	sky.image.flags = IMGFLAG_TEXBUFFER;
	Q_strncpyz(sky.image.imgName, "*skyDiffuseVisibility", sizeof(sky.image.imgName));
	qglGenTextures(1, &sky.image.texnum);
	GL_BindToTMU(&sky.image, TB_SKYDIFFUSE);
	qglTexBuffer(GL_TEXTURE_BUFFER, GL_RGBA32F, sky.buffer);
	GL_SelectTexture(0);
	sky.status = "ready";
	ri.Printf(PRINT_ALL, "sky diffuse BVH: %d triangles (%d sky, %d prefiltered), %d nodes, %d CPU bytes, %d GPU bytes, build/upload %d ms\n",
		int(classes.size()), sky.skyTriangles, prefilterCount, int(sky.nodes.size()),
		int(nodesBytes + trianglesBytes), int(bytes), ri.Milliseconds() - start);
}
} // namespace

namespace {
// These switches are latched just like the shader variant. Reject them
// before generating permutations, including the default sunlight mode.
const char *SceneVariantConflict()
{
	if (r_sunlightMode->integer) return "requires r_sunlightMode 0";
	if (r_diffuseIBL->integer) return "requires r_diffuseIBL 0";
	if (r_ssgi->integer) return "requires r_ssgi 0";
	if (r_characterLighting->integer) return "requires r_characterLighting 0";
	if (r_emitterLightProbes->integer) return "requires r_emitterLightProbes 0";
	if (r_entityLightGrid->integer) return "requires r_entityLightGrid 0";
	return nullptr;
}
}

bool R_SkyDiffuseSupported()
{
	if (!r_skyDiffuse->integer && (!R_LightSceneSkyRequested() || SceneVariantConflict()))
		return false;
	if (!qglTexBuffer || !glRefConfig.maxTextureBufferSize)
		return false;
	GLint fragmentUnits = 0, combinedUnits = 0;
	qglGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &fragmentUnits);
	qglGetIntegerv(GL_MAX_COMBINED_TEXTURE_IMAGE_UNITS, &combinedUnits);
	return fragmentUnits > TB_SKYDIFFUSE && combinedUnits > TB_SKYDIFFUSE;
}

void R_SkyDiffuseShutdown()
{
	if (sky.image.texnum)
		qglDeleteTextures(1, &sky.image.texnum);
	if (sky.buffer)
		qglDeleteBuffers(1, &sky.buffer);
	sky = {};
}

// Use the exact BSP already hashed by LightScene before endian conversion.
// The local diagnostic and sky share the same black-lump proof. Keep the
// result for reloads of this BSP only. Reject external lighting overrides.
static bool localUnbaked;
bool R_LocalSceneUnbaked() { return localUnbaked; }
void R_LocalSceneCheckBsp(const world_t *world, const void *bsp, long bytes)
{
	char vertex[MAX_QPATH];
	Com_sprintf(vertex, sizeof(vertex), "maps/%s/vertlight.raw", world->baseName);
	localUnbaked = bytes >= long(sizeof(dheader_t)) &&
		UnbakedBsp(static_cast<const dheader_t *>(bsp), bytes) &&
		!(tr.numLightmaps > 0 && !tr.worldInternalLightmapping) && !world->hdrLightGrid &&
		ri.FS_ReadFile(vertex, nullptr) < 0;
}

// Scene files for masked captures are reissued by the diagnostic packer.
void R_LightSceneSkyLoad(const world_t *world, const void *bsp, long bytes, const LightScene::View &view)
{
	R_SkyDiffuseShutdown();
	sky.scene = true;
	const auto *header = static_cast<const dheader_t *>(bsp);
	char vertex[MAX_QPATH];
	Com_sprintf(vertex, sizeof(vertex), "maps/%s/vertlight.raw", world->baseName);
	if (!view)
		sky.status = "no validated scene (reload map after repair)";
	else if (r_skyDiffuse->integer)
		sky.status = "conflicting r_skyDiffuse profile; disable it";
	else if (bytes < long(sizeof(*header)) || !UnbakedBsp(header, bytes))
		sky.status = "full bake: independent disk/dome require separated layers or verified unbaked BSP";
	else if (const char *reason = SceneVariantConflict())
		sky.status = reason;
	else if (!tr.linearLight || !r_hdr->integer || !R_SkyDiffuseSupported())
		sky.status = "requires linear HDR and buffer texture capacity";
	else if (r_ltcAreaLights->integer && r_ltcAutoAreaLights->integer)
		sky.status = "disable automatic LTC reconstruction (r_ltcAutoAreaLights 0)";
	else if (r_lightReconUse->integer || r_forceSun->integer || r_atmosphere->integer)
		sky.status = "disable r_lightReconUse, r_forceSun and r_atmosphere";
	else if ((tr.numLightmaps > 0 && !tr.worldInternalLightmapping) || world->hdrLightGrid ||
		ri.FS_ReadFile(vertex, nullptr) >= 0)
		sky.status = "external lightmap, vertex or grid energy";
	else if (!(r_lightSceneDome->integer && view->diffuseHorizontalLux > 0) &&
		!(r_lightSceneDirectional->integer && view->directNormalLux > 0))
		sky.status = "requested emitters absent or zero (reload map after changes)";
	else
		BuildVisibility(world, reinterpret_cast<const dsurface_t *>(
			static_cast<const byte *>(bsp) + header->lumps[LUMP_SURFACES].fileofs));
}

void R_LightSceneSkyPublish(const LightScene::View &view)
{
	if (!sky.scene || !sky.image.texnum || !view) return;
	const auto &s = *view;
	const float scale = Rend2PBR::PhysicalToScene(1.0f, r_pbrPhysicalToScene->value) / float(M_PI);
	const float dhi = r_lightSceneDome->integer ? s.diffuseHorizontalLux : 0;
	const float dni = r_lightSceneDirectional->integer ? s.directNormalLux : 0;
	sky.shape = dhi > 0 ? (s.domeProfile == "overcast" ? 1 : 2) : 0;
	VectorSet(sky.dome, s.domeColorY1.x, s.domeColorY1.y, s.domeColorY1.z);
	VectorScale(sky.dome, (scale * dhi), sky.dome);
	VectorSet(sky.sun, s.toEmitter.x, s.toEmitter.y, s.toEmitter.z);
	// Uniform solid angle cap. Mean projected cosine = (1 + cos(radius))/2.
	const float sine = sinf(DEG2RAD(s.diameterDegrees * 0.25f));
	sky.sun[3] = 2 * sine * sine;
	VectorSet(sky.sunRgb, s.directionalColorY1.x, s.directionalColorY1.y, s.directionalColorY1.z);
	VectorScale(sky.sunRgb, (scale * dni / (1 - sine * sine)), sky.sunRgb);
	sky.published = true;
}

bool R_LightSceneSkyActive()
{
	return sky.published && (sky.shape || VectorLengthSquared(sky.sunRgb) > 0) &&
		!r_forceSun->integer && !r_atmosphere->integer;
}

void R_LightSceneSkyInfo()
{
	const bool active = R_LightSceneSkyActive();
	ri.Printf(PRINT_ALL, "LightScene sky: %s; world/objects direct dome=%s disk=%s; local=see local plan if enabled, indirect=legacy; background=unchanged\n",
		sky.published && !active ? "inactive (forceSun, atmosphere or no enabled energy)" : sky.status,
		active && sky.shape ? "scene" : "legacy/off",
		active && VectorLengthSquared(sky.sunRgb) > 0 ? "scene" : "legacy/off");
}

void R_SkyDiffuseWorldLoaded(const world_t *world, const void *bsp, long bytes)
{
	const auto *header = static_cast<const dheader_t *>(bsp);
	R_SkyDiffuseShutdown();
	Com_sprintf(sky.source, sizeof(sky.source), "maps/%s.skydiffuse.json", world->baseName);
	void *file = nullptr;
	const int length = ri.FS_ReadFile(sky.source, &file);
	const bool parsed = file && ReadProfile(world->baseName, static_cast<const char *>(file), length);
	if (file)
		ri.FS_FreeFile(file);
	if (!parsed)
		sky.status = length < 0 ? "no explicit preview profile" : "invalid preview profile";
	else
	{
		// SP can receive the already loaded BSP from collision without its size.
		if (bytes < 0)
			bytes = ri.FS_ReadFile(world->name, nullptr);
		char vertexSidecar[MAX_QPATH];
		Com_sprintf(vertexSidecar, sizeof(vertexSidecar), "maps/%s/vertlight.raw", world->baseName);
		using namespace Rend2LightRecon::Disk;
		if (bytes < long(sizeof(*header)) || Hex(Hash(header, bytes)) != sky.loadedHash)
			sky.status = "loaded BSP SHA-256 mismatch";
		else if (!UnbakedBsp(header, bytes))
			sky.status = "BSP has baked lightmap, vertex or grid energy";
		else if ((tr.numLightmaps > 0 && !tr.worldInternalLightmapping) || world->hdrLightGrid ||
			ri.FS_ReadFile(vertexSidecar, nullptr) >= 0)
			sky.status = "BSP uses external lightmap, vertex or grid data";
		else if (!sky.shape)
			sky.status = !strcmp(sky.state, "absent") ? "profile declares no sky" : "profile has no measured sky";
		else if (const char *restriction = ModeRestriction())
			sky.status = restriction;
		else
		{
			const byte *base = reinterpret_cast<const byte *>(header);
			BuildVisibility(world, reinterpret_cast<const dsurface_t *>(base + header->lumps[LUMP_SURFACES].fileofs));
		}
	}
	R_SkyDiffuseInfo_f();
}

void R_SkyDiffuseInfo_f()
{
	if (sky.scene) { R_LightSceneInfo_f(); return; }
	ri.Printf(PRINT_ALL, "sky diffuse: %s; %s; source %s; mode %d, samples %d, provisional %d\n",
		r_skyDiffuse->integer ? sky.status : "r_skyDiffuse 0", sky.state, sky.source[0] ? sky.source : "(none)",
		r_skyDiffuseMode->integer, r_skyDiffuseSamples->integer, sky.provisional);
	if (sky.loadedHash[0])
		ri.Printf(PRINT_ALL, "  original BSP %s; diagnostic BSP %s\n", sky.bspHash, sky.loadedHash);
	if (!sky.source[0])
		return;
	ri.Printf(PRINT_ALL, "  dome %.6g %.6g %.6g in relative linear E/pi per RGB (range [0,64]); sun %s",
		sky.dome[0], sky.dome[1], sky.dome[2], VectorLengthSquared(sky.sun) > 0 ? "explicit" : "absent");
	if (VectorLengthSquared(sky.sun) > 0)
		ri.Printf(PRINT_ALL, ", enabled %d, direction %.6g %.6g %.6g, diameter %.6g deg, RGB %.6g %.6g %.6g",
			r_skyDiffuseSun->integer, sky.sun[0], sky.sun[1], sky.sun[2], RAD2DEG(2.0f * acosf(1.0f - sky.sun[3])),
			sky.sunRgb[0], sky.sunRgb[1], sky.sunRgb[2]);
	ri.Printf(PRINT_ALL, "\n");
}

void RB_SkyDiffuseBind(bool receiver, UniformDataWriter &uniforms, SamplerBindingsWriter &samplers)
{
	const int mode = sky.scene ? int(sky.shape != 0) : r_skyDiffuseMode->integer;
	const bool valid = receiver && (sky.scene ? R_LightSceneSkyActive() :
		sky.image.texnum && !r_forceSun->integer);
	const bool sunEnabled = valid && (sky.scene || r_skyDiffuseSun->integer) && VectorLengthSquared(sky.sunRgb) > 0.0f;
	vec4_t params{};
	if (valid && (mode || sunEnabled))
	{
		VectorSet4(params, mode, r_skyDiffuseSamples->integer, sky.nodes.size(), sky.shape);
		vec4_t dome, sunRgb{};
		VectorCopy(sky.dome, dome);
		dome[3] = sky.prefilterTexel;
		if (sunEnabled)
			VectorCopy(sky.sunRgb, sunRgb);
		sunRgb[3] = sky.prefilterCount;
		uniforms.SetUniformVec4(UNIFORM_SKYDIFFUSEDOME, dome);
		uniforms.SetUniformVec4(UNIFORM_SKYDIFFUSEBOUNDS, sky.bounds);
		uniforms.SetUniformVec4(UNIFORM_SKYDIFFUSESUN, sky.sun);
		uniforms.SetUniformVec4(UNIFORM_SKYDIFFUSESUNRGB, sunRgb);
		samplers.AddStaticImage(&sky.image, TB_SKYDIFFUSE);
	}
	uniforms.SetUniformVec4(UNIFORM_SKYDIFFUSEPARAMS, params);
}

namespace {
bool ProbeVisible(const vec3_t origin, const vec3_t direction, int maxSteps)
{
	const int hit = RtBvh_ClosestHit(sky.nodes.data(), int(sky.nodes.size()), sky.triangles.data(),
		origin, direction, 0.02f, 1.0e9f, maxSteps);
	return hit >= 0 && sky.triangles[hit].f0 > 0.5f;
}

float ProbeDome(const vec3_t origin, const vec3_t normal, int samples, bool reference, float &visibility)
{
	vec3_t axis = {0, 0, 1};
	float span = 1.0f;
	if (!reference)
	{
		vec3_t offset;
		VectorSubtract(sky.bounds, origin, offset);
		const float distanceSquared = VectorLengthSquared(offset);
		const float radiusSquared = sky.bounds[3] * sky.bounds[3];
		if (distanceSquared > radiusSquared)
		{
			const float ratio = radiusSquared / distanceSquared;
			span = ratio / (1.0f + sqrtf(1.0f - ratio));
			VectorNormalize2(offset, axis);
		}
	}
	const vec3_t up = {0, 0, 1}, north = {0, 1, 0};
	vec3_t x, y;
	CrossProduct(fabsf(axis[2]) < 0.99f ? up : north, axis, x);
	VectorNormalize(x);
	CrossProduct(axis, x, y);
	double irradiance = 0.0;
	int visible = 0;
	for (int i = 0; i < samples; ++i)
	{
		const float d = span * (float(i) + 0.5f) / samples;
		const float r = sqrtf(d * (2.0f - d));
		const double phase = reference ? i * 0.7548776662466927 : float(i) * 0.61803398875f;
		const float angle = 2.0 * M_PI * (phase - floor(phase));
		vec3_t dir;
		for (int k = 0; k < 3; ++k)
			dir[k] = x[k] * r * cosf(angle) + y[k] * r * sinf(angle) + axis[k] * (1.0f - d);
		if (dir[2] <= 0.0f || !ProbeVisible(origin, dir, reference ? RTBVH_MAX_NODES : 768))
			continue;
		++visible;
		const float distribution = sky.shape == 1 ? 3.0f * (1.0f + 2.0f * dir[2]) / 7.0f :
			1.4f - 0.6f * dir[2];
		irradiance += distribution * std::max(DotProduct(normal, dir), 0.0f);
	}
	visibility = visible * span / samples;
	return float(2.0 * span * irradiance / samples);
}
} // namespace

void R_SkyDiffuseProbe_f()
{
	if (sky.scene && !R_LightSceneDiagnosticsAllowed()) return;
	if (sky.scene && !R_LightSceneSkyActive()) { R_LightSceneSkyInfo(); return; }
	if (!sky.image.texnum)
	{
		R_SkyDiffuseInfo_f();
		return;
	}
	if (ri.Cmd_Argc() != 7)
	{
		ri.Printf(PRINT_ALL, "usage: r_skyDiffuseProbe x y z nx ny nz\n");
		return;
	}
	vec3_t xyz, normal;
	for (int i = 0; i < 3; ++i)
	{
		xyz[i] = atof(ri.Cmd_Argv(1 + i));
		normal[i] = atof(ri.Cmd_Argv(4 + i));
	}
	if (!std::isfinite(VectorLengthSquared(xyz)) || !std::isfinite(VectorLengthSquared(normal)) ||
		VectorNormalize(normal) < 0.01f)
		return;
	vec3_t origin;
	VectorMA(xyz, 0.35f, normal, origin);
	float visibility, referenceVisibility;
	const int start = ri.Milliseconds();
	const float preview = ProbeDome(origin, normal, r_skyDiffuseSamples->integer, false, visibility);
	if (sky.scene && R_LightSceneSkyActive() && VectorLengthSquared(sky.sunRgb) > 0)
	{
		const float projection = std::max(0.0f, DotProduct(normal, sky.sun));
		ri.Printf(PRINT_ALL, "LightScene disk center visible=%d NdotL=%g\n",
			int(ProbeVisible(origin, sky.sun, RTBVH_MAX_NODES)), projection);
	}
	const float reference = ProbeDome(origin, normal, 65536, true, referenceVisibility);
	ri.Printf(PRINT_ALL,
		"SKY_DIFFUSE_PROBE| %.3f %.3f %.3f | n %.3f %.3f %.3f | visibility %.6f %.6f | "
		"unit-white RGB %.6f %.6f %.6f | reference %.6f %.6f %.6f | %d ms\n",
		xyz[0], xyz[1], xyz[2], normal[0], normal[1], normal[2], visibility, referenceVisibility,
		preview * sky.dome[0], preview * sky.dome[1], preview * sky.dome[2],
		reference * sky.dome[0], reference * sky.dome[1], reference * sky.dome[2], ri.Milliseconds() - start);
}
