#ifdef REND2_SP
bool GLSL_FogFixtureDirectionalSupported();

namespace {
constexpr int FixtureBeamLimit = 8;
constexpr int FixtureLegacyBytes = 128 * 1024;
constexpr int FixtureExtendedBytes = 2 * 1024 * 1024;
constexpr int FixtureLegacyEntries = 256;
constexpr int FixtureExtendedEntries = 4096;
constexpr int FixtureBeamTexels = 2;
constexpr int FixtureDirectionalTexels = 2;
constexpr double FixtureMaxDensity = 0.0001;
constexpr int FixtureDirectionalTag = 4;

enum FixtureContribution { FixtureScatter = 1, FixtureDust = 2, FixtureDirectional = 4, FixtureHalo = 8 };
constexpr int FixtureDustBoundsTexels = 2;
constexpr float FixtureBeamTag = -16384.f;

enum FixtureBeamShape { FixturePanel, FixtureCurtain, FixtureSpot, FixtureTube, FixtureShapeCount };

struct FixtureDirectionalProfile
{
	float halfWidth, halfHeight, spreadU, spreadV, start, fadeStart, intensity, halo;
	bool lens;
};

struct FixtureBeam
{
	int source, surface;
	int report = -1, surfaceGroup = -1;
	bool model = false;
	float rectangleRadius, directionalRadius;
	FixtureDirectionalProfile directional;
	FixtureBeamShape shape;
	float start, reach, strength, edge, spread, density;
	bool approved;
};

struct FixtureBeamReport
{
	std::string id;
	const char *reason;
	int entity;
	bool surface = false;
	unsigned frame = 0;
	const char *candidate = "not selected";
	const char *gpu = "-";
};

struct FixtureBeamMediumBounds
{
	vec3_t mins, maxs;
	bool valid = false;
};

struct FixtureBeams
{
	LightScene::View scene;
	std::vector<FixtureBeam> entries;
	std::vector<int> bySource;
	std::vector<FixtureBeamReport> reports;
	FixtureBeamMediumBounds modelMedium[2];
	// Origin, shape, approval, then contribution mask.
	int eligible[2][FixtureShapeCount][2][16]{};
	int version = 0;
	bool bspBindings = false, modelApertures = false, compactBulbs = false;
	const char *status = "not loaded";
};

struct FixtureBeamCandidate
{
	const FixtureBeam *beam;
	int light;
	float score, fade;
	vec3_t center;
	float radius;
	const dlight_t *localLight;
};

struct FixtureBeamDecision
{
	const char *reason = "no submitted lamp";
	const char *owner = "none";
	int gpu = -1;
	bool queued = false;
	int rank = 0;
	float fade = 0.f;
};

static cvar_t *fixtureBspBindings, *fixtureModelApertures, *fixtureCompactBulbs;
static cvar_t *fixtureBeamsMode, *fixtureBeamScale, *fixtureBeamMix;
static cvar_t *fixtureDirectional, *fixtureHalo;
static cvar_t *fixtureShape[FixtureShapeCount], *fixtureModels, *fixtureSurfaces;
static cvar_t *fixtureAttached, *fixtureStandalone, *fixtureMedium, *fixtureBudget;
static FixtureBeams fixtureBeams;
static unsigned fixtureReportFrame;
struct FixtureBeamDecisionSlot
{
	FixtureBeamDecision decision;
	unsigned frame = 0;
};
static std::vector<FixtureBeamDecisionSlot> fixtureDecisions;
static std::vector<FixtureBeamCandidate> fixtureRanked;
static struct
{
	FixtureBeamCandidate candidates[FixtureBeamLimit];
	int count, matched, shadowRejected, outside, duplicates, uploaded, dust, directional, localBounds, eligible;
	int budget, noChannel, merged, local, limit;
	bool mix, ambient;
	unsigned history;
	double msec, listMsec;
	const char *status;
} fixtureBeamFrame;

void FixtureBeamRegister(cvar_t *(*get)(const char *, const char *, int, const char *))
{
	fixtureBeamsMode = get("r_vfogFixtureBeams", "0", CVAR_ARCHIVE,
		"Fixture scattering: 0 off, 1 approved, 2 include reviewed candidate families");
	fixtureBeamScale = get("r_vfogFixtureBeamScale", "1", CVAR_ARCHIVE,
		"Global scale of the fixture scattering increment");
	fixtureBeamMix = get("r_vfogFixtureBeamMix", "0", CVAR_ARCHIVE,
		"Fixture mixing: 0 compatibility, 1 shared Scene/Accent, 2 independent shadowed shapes and dust");
	R_CvarRange(fixtureBeamsMode, 0, 2, qtrue);
	R_CvarRange(fixtureBeamScale, 0, 4, qfalse);
	R_CvarRange(fixtureBeamMix, 0, 2, qtrue);
	const auto toggle = [get](const char *name, const char *help) {
		auto *cv = get(name, "1", CVAR_ARCHIVE, help);
		R_CvarRange(cv, 0, 1, qtrue);
		return cv;
	};
	fixtureShape[FixturePanel] = toggle("r_vfogFixturePanels", "Allow panel fixture shapes");
	fixtureShape[FixtureCurtain] = toggle("r_vfogFixtureCurtains", "Allow curtain fixture shapes");
	fixtureShape[FixtureSpot] = toggle("r_vfogFixtureSpots", "Allow spot fixture shapes");
	fixtureShape[FixtureTube] = toggle("r_vfogFixtureTubes", "Allow tube fixture shapes");
	fixtureBspBindings = get("r_vfogFixtureBspBindings", "0", CVAR_ARCHIVE,
		"Allow geometry-verified BSP apertures for shader sources without a surface");
	fixtureModelApertures = get("r_vfogFixtureModelApertures", "0", CVAR_ARCHIVE,
		"Allow geometry-verified apertures on static MD3s with several lamps");
	fixtureCompactBulbs = get("r_vfogFixtureCompactBulbs", "0", CVAR_ARCHIVE,
		"Allow explicitly reviewed compact additive MD3 bulbs to own fog shapes");
	R_CvarRange(fixtureCompactBulbs, 0, 1, qtrue);
	R_CvarRange(fixtureBspBindings, 0, 1, qtrue);
	R_CvarRange(fixtureModelApertures, 0, 1, qtrue);
	fixtureModels = toggle("r_vfogFixtureModels", "Allow verified static model fixture shapes");
	fixtureSurfaces = toggle("r_vfogFixtureSurfaces", "Allow BSP surface fixture shapes");
	fixtureAttached = toggle("r_vfogFixtureAttached", "Allow fixture shapes on an existing fog light record");
	fixtureStandalone = toggle("r_vfogFixtureStandalone", "Allow independent fog light records for fixture shapes");
	fixtureMedium = toggle("r_vfogFixtureMedium", "Allow authored local dust and extinction on fixture shapes");
	fixtureDirectional = get("r_vfogFixtureDirectional", "0", CVAR_ARCHIVE,
		"Allow authored directional fixture scattering in independent mix mode");
	fixtureHalo = get("r_vfogFixtureHalo", "0", CVAR_ARCHIVE,
		"Allow authored fixture aperture halos in independent mix mode");
	R_CvarRange(fixtureDirectional, 0, 1, qtrue);
	R_CvarRange(fixtureHalo, 0, 1, qtrue);
	fixtureBudget = get("r_vfogFixtureBudget", "8", CVAR_ARCHIVE, "Maximum number of active fixture shapes");
	R_CvarRange(fixtureBudget, 0, FixtureBeamLimit, qtrue);
}

void FixtureBeamShutdown()
{
	fixtureBeams = {};
	fixtureBeamFrame = {};
	fixtureReportFrame = 0;
	fixtureDecisions.clear();
	fixtureRanked.clear();
}

bool FixtureBeamNumber(yyjson_val *obj, const char *key, double min, double max, float &out)
{
	const auto *value = yyjson_obj_get(obj, key);
	if (!yyjson_is_num(value))
		return false;
	const double n = yyjson_get_num(value);
	if (!(n >= min && n <= max))
		return false;
	out = float(n);
	return true;
}

bool FixtureBeamReadDirectional(yyjson_val *item, const LightScene::Source &source, FixtureBeam &beam)
{
	auto *object = yyjson_obj_get(item, "directional");
	if (!object)
		return true;
	const auto *version = yyjson_obj_get(object, "version");
	const char *shape = yyjson_get_str(yyjson_obj_get(object, "shape"));
	if (source.kind != "rect" || !yyjson_is_uint(version) || yyjson_get_uint(version) != 1 ||
		!shape || (strcmp(shape, "lens") && strcmp(shape, "fan")))
		return false;
	auto &d = beam.directional;
	d.lens = !strcmp(shape, "lens");
	if (!FixtureBeamNumber(object, "halfWidth", 1.0, source.size[0] * .5, d.halfWidth) ||
		!FixtureBeamNumber(object, "halfHeight", 1.0, source.size[1] * .5, d.halfHeight) ||
		!FixtureBeamNumber(object, "spreadU", 0.0, 1.0, d.spreadU) ||
		!FixtureBeamNumber(object, "spreadV", 0.0, 1.0, d.spreadV) ||
		!FixtureBeamNumber(object, "startWorld", 0.0, beam.start, d.start) ||
		!FixtureBeamNumber(object, "fadeStart", 0.1, 0.85, d.fadeStart) ||
		!FixtureBeamNumber(object, "intensity", 0.0, 1.0, d.intensity) ||
		!FixtureBeamNumber(object, "halo", 0.0, 1.0, d.halo))
		return false;
	const float path = beam.reach - d.start;
	const float width = Q_max(d.halfWidth + path * d.spreadU, d.halfWidth * 1.5f);
	const float height = Q_max(d.halfHeight + path * d.spreadV, d.halfHeight * 1.5f);
	beam.directionalRadius = hypotf(beam.reach * .5f, hypotf(width, height));
	return true;
}

struct FixturePlacement
{
	std::string model;
	vec3_t origin{}, angles{}, scale{1.f, 1.f, 1.f};
	bool immutable = false;
};

std::vector<FixturePlacement> FixturePlacements(const char *text)
{
	std::vector<FixturePlacement> placements;
	COM_BeginParseSession();
	while (text && !strcmp(COM_Parse(&text), "{"))
	{
		FixturePlacement placement;
		bool valid = true, isStatic = false;
		float uniform = 0.f;
		for (;;)
		{
			const std::string key = COM_Parse(&text);
			if (key == "}")
				break;
			if (key.empty())
			{
				text = nullptr;
				valid = false;
				break;
			}
			const char *value = COM_Parse(&text);
			if (!text)
			{
				valid = false;
				break;
			}
			if (!Q_stricmp(key.c_str(), "classname"))
				isStatic = !Q_stricmp(value, "misc_model_static");
			else if (!Q_stricmp(key.c_str(), "model"))
				placement.model = BeamPath(value);
			else if (!Q_stricmp(key.c_str(), "angle"))
			{
				VectorClear(placement.angles);
				valid &= sscanf(value, "%f", &placement.angles[YAW]) == 1;
			}
			else if (!Q_stricmp(key.c_str(), "modelscale"))
				valid &= sscanf(value, "%f", &uniform) == 1;
			else
			{
				float *vector = nullptr;
				if (!Q_stricmp(key.c_str(), "origin"))
					vector = placement.origin;
				else if (!Q_stricmp(key.c_str(), "angles"))
					vector = placement.angles;
				else if (!Q_stricmp(key.c_str(), "modelscale_vec"))
					vector = placement.scale;
				else if (!Q_stricmp(key.c_str(), "parent") || !Q_stricmp(key.c_str(), "targetname") ||
					!Q_stricmp(key.c_str(), "model2") || !Q_stricmp(key.c_str(), "_frame"))
					valid = false;
				if (vector)
					valid &= sscanf(value, "%f %f %f", &vector[0], &vector[1], &vector[2]) == 3;
			}
		}
		for (int i = 0; i < 3; ++i)
		{
			if (uniform)
				placement.scale[i] = uniform;
			else if (!placement.scale[i])
				placement.scale[i] = 1.f;
			valid &= std::isfinite(placement.origin[i]) && std::isfinite(placement.angles[i]) &&
				std::isfinite(placement.scale[i]) && placement.scale[i] > 0.f;
		}
		placement.immutable = valid && isStatic;
		placements.push_back(std::move(placement));
	}
	COM_EndParseSession();
	return placements;
}

bool FixtureBeamVector(yyjson_val *obj, const char *key, vec3_t out)
{
	auto *array = yyjson_obj_get(obj, key);
	if (yyjson_arr_size(array) != 3)
		return false;
	for (int i = 0; i < 3; ++i)
	{
		const auto *value = yyjson_arr_get(array, i);
		const double n = yyjson_get_num(value);
		if (!yyjson_is_num(value) || !(fabs(n) <= 32768.))
			return false;
		out[i] = float(n);
	}
	return true;
}

bool FixtureBeamAperture(const FixturePlacement &placement, yyjson_val *binding, const LightScene::Source &source)
{
	vec3_t localCenter, localRight, localUp;
	if (!FixtureBeamVector(binding, "localCenter", localCenter) ||
		!FixtureBeamVector(binding, "localRightHalf", localRight) ||
		!FixtureBeamVector(binding, "localUpHalf", localUp))
		return false;

	// The local aperture is an offline measurement of the hashed MD3. Check it
	// against the SP placement, then render using the original LightScene frame.
	vec3_t axis[3], center, right{}, up{}, normal;
	AnglesToAxis(placement.angles, axis);
	VectorCopy(placement.origin, center);
	for (int i = 0; i < 3; ++i)
	{
		VectorMA(center, localCenter[i] * placement.scale[i], axis[i], center);
		VectorMA(right, localRight[i] * placement.scale[i], axis[i], right);
		VectorMA(up, localUp[i] * placement.scale[i], axis[i], up);
	}
	const float width = 2.f * VectorNormalize(right), height = 2.f * VectorNormalize(up);
	CrossProduct(right, up, normal);
	const vec3_t targetCenter{source.center.x, source.center.y, source.center.z};
	const vec3_t targetNormal{source.direction.x, source.direction.y, source.direction.z};
	const vec3_t targetRight{source.right.x, source.right.y, source.right.z};
	return DistanceSquared(center, targetCenter) <= .25f &&
		fabsf(width - source.size[0]) <= .5f && fabsf(height - source.size[1]) <= .5f &&
		fabsf(DotProduct(right, up)) <= .01f && DotProduct(normal, targetNormal) >= .999f &&
		DotProduct(right, targetRight) >= .999f;
}

bool FixtureBeamShellShader(const shader_t *shader)
{
	if (shader && shader->remappedShader)
		shader = shader->remappedShader;
	if (!shader || shader->defaultShader || !shader->numUnfoggedPasses)
		return false;
	for (int stage = 0; stage < shader->numUnfoggedPasses; ++stage)
	{
		const auto *pass = shader->stages[stage];
		if (!pass || (pass->stateBits & (GLS_SRCBLEND_BITS | GLS_DSTBLEND_BITS | GLS_DEPTHMASK_TRUE)) !=
			(GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE))
			return false;
	}
	return true;
}

bool FixtureBeamOriginalModelShell(const char *path)
{
	for (int i = 1; i < tr.numModels; ++i)
	{
		const auto *model = tr.models[i];
		if (model->type != MOD_MESH || Q_stricmp(model->name, path))
			continue;
		for (const auto *lod : model->data.mdv)
		{
			if (!lod)
				continue;
			for (int j = 0; j < lod->numSurfaces; ++j)
			{
				const auto &surface = lod->surfaces[j];
				for (int k = 0; k < surface.numShaderIndexes; ++k)
					if (FixtureBeamShellShader(R_GetShaderByHandle(surface.shaderIndexes[k])))
						return true;
			}
		}
		break;
	}
	return false;
}

bool FixtureBeamBspShell(const std::vector<const cullinfo_t *> &shells,
	const LightScene::Source &source, const FixtureBeam &beam)
{
	const vec3_t center{source.center.x, source.center.y, source.center.z};
	const vec3_t forward{source.direction.x, source.direction.y, source.direction.z};
	const vec3_t right{source.right.x, source.right.y, source.right.z};
	vec3_t up;
	CrossProduct(forward, right, up);
	const float flare = beam.reach * beam.spread;
	const float halfSize[3]{source.size[0] * .5f + flare, source.size[1] * .5f + flare, beam.reach * .5f};
	const float *axes[3]{right, up, forward};
	vec3_t middle;
	VectorMA(center, beam.reach * .5f, forward, middle);
	for (const auto *shell : shells)
	{
		vec3_t delta, half;
		for (int i = 0; i < 3; ++i)
		{
			delta[i] = (shell->bounds[0][i] + shell->bounds[1][i]) * .5f - middle[i];
			half[i] = (shell->bounds[1][i] - shell->bounds[0][i]) * .5f;
		}
		bool overlaps = true;
		for (int i = 0; i < 3; ++i)
		{
			const float *axis = axes[i];
			const float projected = fabsf(axis[0]) * half[0] + fabsf(axis[1]) * half[1] +
				fabsf(axis[2]) * half[2];
			if (fabsf(DotProduct(delta, axis)) > halfSize[i] + projected)
			{
				overlaps = false;
				break;
			}
		}
		if (overlaps)
			return true;
	}
	return false;
}

#include "tr_fogfixturebinding.inc"

struct FixtureModelAsset
{
	const model_t *model = nullptr;
	std::string hash;
	bool shell = false;
};

const char *FixtureBeamModelBinding(yyjson_val *binding, const LightScene::Source &source,
	int entity, const std::vector<FixturePlacement> &placements, const std::vector<std::vector<const LightScene::Source *>> &emitters,
	yyjson_val *part, yyjson_val *bulb, const FixtureBeam &beam,
	std::map<std::string, FixtureModelAsset> &modelAssets)
{
	const char *model = yyjson_get_str(yyjson_obj_get(binding, "path"));
	const char *hash = yyjson_get_str(yyjson_obj_get(binding, "sha256"));
	if (source.kind != "rect" || source.origin.kind != "model" || source.origin.entity != entity ||
		source.origin.surface >= ((part || bulb) ? 0 : 1) || !source.origin.surfaces.empty() || !model || source.origin.model != model ||
		!hash || strlen(hash) != 64 || strspn(hash, "0123456789abcdef") != 64)
		return "source binding mismatch";
	if (entity < 0 || size_t(entity) >= placements.size() || !placements[entity].immutable ||
		placements[entity].model != model)
		return "not a static BSP instance";
	if (emitters[entity].size() != 1 && !part)
		return "multiple emitters";
	const auto &placement = placements[entity];
	for (const auto &other : placements)
		if (&other != &placement && other.model == model &&
			DistanceSquared(other.origin, placement.origin) < .01f)
			return "overlapping BSP instances";
	if (!FixtureBeamAperture(placement, binding, source))
		return "aperture mismatch";

	// Use the library even when 27K replacements are disabled. Its MD3 still
	// has the original visible shell in that configuration.
	BeamReadLibrary();
	if (beamAssets.count(model) || (!bulb && !yyjson_is_true(yyjson_obj_get(binding, "shellFree"))))
		return "existing or unverified shell";

	if (bulb && (part || strcmp(model, FixtureRancorModel) || strcmp(hash, FixtureRancorHash)))
		return "unreviewed compact bulb asset";

	auto inserted = modelAssets.emplace(model, FixtureModelAsset{});
	auto &asset = inserted.first->second;
	if (inserted.second)
	{
		asset.shell = FixtureBeamOriginalModelShell(model);
		for (int i = 1; i < tr.numModels; ++i)
		{
			const auto *registered = tr.models[i];
			if (registered->type == MOD_MESH && !Q_stricmp(registered->name, model))
			{
				asset.model = registered;
				break;
			}
		}
		const long size = ri.FS_ReadFile(model, nullptr);
		if (size > 0 && size <= 64 * 1024 * 1024)
		{
			void *bytes = nullptr;
			const long read = ri.FS_ReadFile(model, &bytes);
			if (bytes && size == read)
				asset.hash = LightScene::Hash(bytes, size);
			if (bytes)
				ri.FS_FreeFile(bytes);
		}
	}
	if (!bulb && asset.shell)
		return "existing MD3 shell";
	if (asset.hash != hash)
		return "MD3 SHA-256 mismatch";
	if (bulb)
		return FixtureCompactBulb(asset.model, bulb, binding, placement, source, beam);
	return part ? FixtureModelAperture(asset.model ? asset.model->data.mdv[0] : nullptr,
		part, placement, source, emitters[entity]) : nullptr;
}

void FixtureBeamAddMediumBounds(FixtureBeams &library, const LightScene::Source &source, const FixtureBeam &beam)
{
	if (beam.density <= 0.f)
		return;
	for (int mode = beam.approved ? 0 : 1; mode < 2; ++mode)
	{
		auto &bounds = library.modelMedium[mode];
		if (!bounds.valid)
		{
			ClearBounds(bounds.mins, bounds.maxs);
			bounds.valid = true;
		}
		const float halfReach = beam.reach * .5f;
		const vec3_t center{source.center.x + source.direction.x * halfReach,
			source.center.y + source.direction.y * halfReach, source.center.z + source.direction.z * halfReach};
		vec3_t lo, hi;
		for (int i = 0; i < 3; ++i)
		{
			lo[i] = center[i] - beam.rectangleRadius;
			hi[i] = center[i] + beam.rectangleRadius;
		}
		AddPointToBounds(lo, bounds.mins, bounds.maxs);
		AddPointToBounds(hi, bounds.mins, bounds.maxs);
	}
}

void FixtureBeamGroupSurfaces(FixtureBeams &library)
{
	if (library.version != 2 || library.entries.empty())
		return;
	std::vector<int> firstBySurface(tr.world->numWorldSurfaces, -1);
	// Link every known fragment, including chains across several source records.
	const auto root = [&](int index) {
		while (index != library.entries[index].surfaceGroup)
		{
			int &parent = library.entries[index].surfaceGroup;
			parent = library.entries[parent].surfaceGroup;
			index = parent;
		}
		return index;
	};
	for (size_t i = 0; i < library.entries.size(); ++i)
	{
		auto &beam = library.entries[i];
		if (beam.surface < 0)
			continue;
		const int index = int(i);
		beam.surfaceGroup = index;
		const auto join = [&](int face) {
			if (face < 0 || face >= tr.world->numWorldSurfaces)
				return;
			int &first = firstBySurface[face];
			if (first < 0)
				first = index;
			else
			{
				const int group = root(index);
				library.entries[group].surfaceGroup = root(first);
			}
		};
		join(beam.surface);
		for (int face : library.scene->sources[beam.source].origin.surfaces)
			join(face);
	}
	for (auto &beam : library.entries)
		if (beam.surfaceGroup >= 0)
			beam.surfaceGroup = root(beam.surfaceGroup);
}

bool FixtureBeamRead(FixtureBeams &library, yyjson_val *root, long bytes)
{
	const auto &scene = *library.scene;
	const auto *version = yyjson_obj_get(root, "version");
	const char *sceneHash = yyjson_get_str(yyjson_obj_get(root, "sceneSha256"));
	const char *bspHash = yyjson_get_str(yyjson_obj_get(root, "bspSha256"));
	const char *map = yyjson_get_str(yyjson_obj_get(root, "map"));
	auto *entries = yyjson_obj_get(root, "fixtures");
	const auto format = yyjson_get_uint(version);
	if (!yyjson_is_uint(version) || (format != 1 && format != 2) ||
		!map || scene.world.map != map || !yyjson_is_arr(entries) || yyjson_arr_size(entries) > (format == 1 ? FixtureLegacyEntries : FixtureExtendedEntries) ||
		bytes > (format == 1 ? FixtureLegacyBytes : FixtureExtendedBytes))
		return false;

	if (!bspHash || scene.world.bspSha256 != bspHash)
	{
		library.status = "BSP SHA-256 mismatch";
		return false;
	}
	if (!sceneHash || scene.sha256 != sceneHash)
	{
		library.status = "LightScene SHA-256 mismatch";
		return false;
	}
	library.version = int(format);
	library.bySource.assign(scene.sources.size(), -1);
	library.entries.reserve(yyjson_arr_size(entries));
	std::vector<FixturePlacement> placements;
	std::vector<std::vector<const LightScene::Source *>> emitters;
	std::vector<const cullinfo_t *> bspShells, additiveBspShells;
	std::map<std::string, FixtureModelAsset> modelAssets;
	std::map<std::string, std::vector<int>> bspMaterials;
	bool modelIndexReady = false, shellIndexReady = false, additiveIndexReady = false;
	const auto indexShells = [&] {
		if (shellIndexReady)
			return;
		shellIndexReady = true;
		for (int face = 0; face < tr.world->numWorldSurfaces; ++face)
		{
			const auto &draw = tr.world->surfaces[face];
			if ((draw.cullinfo.type & CULLINFO_BOX) &&
				(R_FogAtmosphereBspGroup(tr.world, face) || R_FogBeamUniqueSurface(tr.world, face)))
				bspShells.push_back(&draw.cullinfo);
		}
	};
	const auto indexAdditiveShells = [&] {
		if (additiveIndexReady)
			return;
		additiveIndexReady = true;
		for (int face = 0; face < tr.world->numWorldSurfaces; ++face)
		{
			const auto &draw = tr.world->surfaces[face];
			if ((draw.cullinfo.type & CULLINFO_BOX) && FixtureBeamShellShader(draw.shader))
				additiveBspShells.push_back(&draw.cullinfo);
		}
	};
	size_t i, count;
	yyjson_val *item;
	yyjson_arr_foreach(entries, i, count, item)
	{
		const char *id = yyjson_get_str(yyjson_obj_get(item, "id"));
		const char *shape = yyjson_get_str(yyjson_obj_get(item, "shape"));
		const char *family = yyjson_get_str(yyjson_obj_get(item, "family"));
		const auto *surface = yyjson_obj_get(item, "surface");
		const auto *shell = yyjson_obj_get(item, "shellSurface");
		const auto *approved = yyjson_obj_get(item, "approved");
		auto *binding = yyjson_obj_get(item, "modelBinding");
		auto *bsp = format == 2 ? yyjson_obj_get(item, "surfaceBinding") : nullptr;
		auto *part = format == 2 ? yyjson_obj_get(binding, "aperture") : nullptr;
		auto *bulb = format == 2 ? yyjson_obj_get(binding, "compactBulb") : nullptr;
		if ((bsp && !library.bspBindings) || (part && !library.modelApertures) || (bulb && !library.compactBulbs))
			continue;
		const auto *boundFace = bsp ? yyjson_obj_get(bsp, "surface") : surface;
		const auto *ordinal = yyjson_obj_get(binding, "entity");
		const int entity = yyjson_is_uint(ordinal) && yyjson_get_uint(ordinal) <= INT_MAX ?
			int(yyjson_get_uint(ordinal)) : -1;
		int report = -1, surfaceGroup = -1;
		if (binding || bsp)
		{
			report = int(library.reports.size());
			library.reports.push_back({id ? id : "-", "invalid record", entity, bsp != nullptr});
		}
		if (!id || !shape || !family || !yyjson_is_bool(approved) ||
			(!binding && (!yyjson_is_uint(boundFace) ||
				yyjson_get_uint(boundFace) >= unsigned(tr.world->numWorldSurfaces))) ||
			(!binding && !bsp && !yyjson_is_int(shell)) ||
			(bsp && (binding || surface || shell)) || (binding && (surface || shell || entity < 0)))
		{
			if (report >= 0 || format == 2)
				continue;
			return false;
		}
		const auto found = scene.byId.find(id);
		if (found == scene.byId.end() || (format == 1 ? library.bySource[found->second] != -1 : library.bySource[found->second] >= 0))
		{
			if (report >= 0)
			{
				library.reports[report].reason = found == scene.byId.end() ? "unknown source ID" : "duplicate source ID";
				continue;
			}
			if (format == 2)
				continue;
			return false;
		}
		const auto &source = scene.sources[found->second];
		FixtureBeam beam{};
		beam.source = int(found->second);
		beam.surface = binding ? -1 : int(yyjson_get_uint(boundFace));
		beam.model = binding != nullptr;
		beam.report = report;
		beam.approved = yyjson_is_true(approved);
		if (source.kind == "rect" && !strcmp(shape, "panel"))
			beam.shape = FixturePanel;
		else if (source.kind == "rect" && !strcmp(shape, "curtain"))
			beam.shape = FixtureCurtain;
		else if (source.kind == "spot" && !strcmp(shape, "spot"))
			beam.shape = FixtureSpot;
		else if (source.kind == "tube" && !strcmp(shape, "tube"))
			beam.shape = FixtureTube;
		else
		{
			if (report >= 0 || format == 2)
				continue;
			return false;
		}
		beam.spread = beam.shape == FixturePanel || beam.shape == FixtureCurtain ? 0.105f : 0.f;
		if (!FixtureBeamNumber(item, "startWorld", 0.f, 32.f, beam.start) ||
			!FixtureBeamNumber(item, "reachWorld", 12.f, Q_min(256.f, source.rangeWorld), beam.reach) ||
			!FixtureBeamNumber(item, "strength", 0.f, 3.f, beam.strength) ||
			!FixtureBeamNumber(item, "edgeWorld", 1.f, 32.f, beam.edge) ||
			(yyjson_obj_get(item, "spread") && !FixtureBeamNumber(item, "spread", 0.f, 0.5f, beam.spread)) ||
			(yyjson_obj_get(item, "density") && !FixtureBeamNumber(item, "density", 0.0, FixtureMaxDensity, beam.density)) ||
			beam.start + beam.edge >= beam.reach ||
			(!binding && !bsp && (source.origin.surface != beam.surface || source.origin.shader != family)))
		{
			if (report >= 0 || format == 2)
				continue;
			return false;
		}

		if (!bsp && !part && !bulb)
			library.bySource[beam.source] = -2;
		const auto &origin = source.origin;
		const bool lightEligible = origin.effect.empty() && origin.fxEntity < 0 &&
			source.fxBounceEntities.empty() && !source.fogProxy && source.channels[LightScene::Fog] &&
			source.channels[LightScene::Shadows] && source.fogScale > 0;
		if (binding)
		{
			if (!modelIndexReady)
			{
				modelIndexReady = true;
				placements = FixturePlacements(tr.world->entityString);
				emitters.resize(placements.size());
				for (const auto &emitter : scene.sources)
				{
					const auto &owner = emitter.origin;
					if (owner.kind == "model" && owner.entity >= 0 && size_t(owner.entity) < emitters.size())
						emitters[owner.entity].push_back(&emitter);
				}
			}
			indexShells();
			const char *reason = FixtureBeamModelBinding(binding, source, entity, placements, emitters,
				part, bulb, beam, modelAssets);
			if (!reason && FixtureBeamBspShell(bspShells, source, beam))
				reason = "existing BSP shell";
			if (!reason && bulb)
			{
				indexAdditiveShells();
				if (FixtureBeamBspShell(additiveBspShells, source, beam))
					reason = "nearby additive BSP shell";
			}
			if (!reason && !lightEligible)
				reason = "FX, proxy or missing fog/shadow contribution";
			library.reports[report].reason = reason ? reason : "accepted";
			if (reason)
				continue;
		}
		else if (bsp)
		{
			const char *reason = FixtureBspBinding(beam.surface, family, source, bspMaterials);
			if (!reason && !lightEligible)
				reason = "FX, proxy or missing fog/shadow contribution";
			if (!reason)
			{
				indexShells();
				if (R_FogAtmosphereBspGroup(tr.world, beam.surface) || R_FogBeamUniqueSurface(tr.world, beam.surface) ||
					FixtureBeamBspShell(bspShells, source, beam) ||
					BeamBspLens(scene.world, beam.surface - 1, source) || BeamBspLens(scene.world, beam.surface + 1, source))
					reason = "existing BSP shell";
			}
			library.reports[report].reason = reason ? reason : "accepted";
			if (reason)
				continue;
		}
		else
		{
			const auto *shader = tr.world->surfaces[beam.surface].shader;
			if (!lightEligible || yyjson_get_sint(shell) != -1 || origin.kind != "shader" || !origin.model.empty() ||
				!shader || Q_stricmp(shader->name, family) ||
				R_FogAtmosphereBspGroup(tr.world, beam.surface) ||
				R_FogBeamUniqueSurface(tr.world, beam.surface) ||
				BeamBspLens(scene.world, beam.surface - 1, source) ||
				BeamBspLens(scene.world, beam.surface + 1, source))
				continue;
		}
		// Unknown or invalid optional profiles fall back to the verified legacy shape.
		if (format == 2 && !FixtureBeamReadDirectional(item, source, beam))
			beam.directional = {};
		// The experimental selection is opt-in per fixture family in the
		// verified library. A source omitted from it never reaches this path.
		if (beam.shape == FixturePanel || beam.shape == FixtureCurtain)
		{
			const float flare = beam.reach * beam.spread;
			beam.rectangleRadius = hypotf(beam.reach * .5f,
				hypotf(source.size[0] * .5f + flare, source.size[1] * .5f + flare));
		}
		if (binding)
			FixtureBeamAddMediumBounds(library, source, beam);
		library.bySource[beam.source] = int(library.entries.size());
		library.entries.push_back(beam);
		const int mask = (beam.strength > 0.f ? FixtureScatter : 0) |
			(beam.density > 0.f ? FixtureDust : 0) |
			(beam.directional.intensity > 0.f ? FixtureDirectional : 0) |
			(beam.directional.halo > 0.f ? FixtureHalo : 0);
		++library.eligible[beam.model][beam.shape][!beam.approved][mask];
	}
	return true;
}

bool FixtureBeamIndependent()
{
	return R_FogMixActive() && fixtureBeamMix->integer == 2;
}

bool FixtureBeamHasArt(const FixtureBeam &beam)
{
	return ((fixtureDirectional->integer && beam.directional.intensity > 0.f) ||
		(fixtureHalo->integer && beam.directional.halo > 0.f)) &&
		FixtureBeamIndependent() && GLSL_FogFixtureDirectionalSupported();
}

bool FixtureBeamHasLocalScatter(const FixtureBeam &beam)
{
	return (fixtureMedium->integer && beam.density > 0.f) || FixtureBeamHasArt(beam);
}

float FixtureBeamRectangleRadius(const FixtureBeam &beam)
{
	return FixtureBeamHasArt(beam) ? Q_max(beam.rectangleRadius, beam.directionalRadius) : beam.rectangleRadius;
}

const char *FixtureBeamDisabled()
{
	if (!fixtureBeamsMode->integer) return "disabled";
	if (!R_FogLocalLightsEnabled()) return "local lights master disabled";
	if (!(fixtureBeamScale->value > 0.f)) return "zero scale";
	if (!fixtureBudget->integer) return "zero shape budget";
	const bool mixing = R_FogMixActive() && fixtureBeamMix->integer;
	if (!fixtureAttached->integer && (!mixing || !fixtureStandalone->integer)) return "record paths disabled";
	if (!fixtureModels->integer && !fixtureSurfaces->integer) return "origins disabled";
	if (std::none_of(std::begin(fixtureShape), std::end(fixtureShape), [](const cvar_t *cv) { return cv->integer; }))
		return "shapes disabled";
	if (!r_lightSceneFog->integer) return "LightScene fog disabled";
	if (!R_LocalSceneRequested()) return "LightScene local adapter disabled";
	return nullptr;
}

const char *FixtureBeamFilter(const FixtureBeam &beam)
{
	if (!(beam.model ? fixtureModels : fixtureSurfaces)->integer) return "origin disabled";
	if (!fixtureShape[beam.shape]->integer) return "shape disabled";
	if (!beam.approved && fixtureBeamsMode->integer != 2) return "not approved";
	if (!(beam.strength > 0.f || FixtureBeamHasLocalScatter(beam))) return "zero shape";
	return nullptr;
}

bool FixtureBeamEnabled(const FixtureBeam &beam)
{
	return FixtureBeamFilter(beam) == nullptr;
}

const FixtureBeams *FixtureBeamLibraryForView(const viewParms_t *view, const trRefdef_t *refdef)
{
	if (FixtureBeamDisabled() || view->isPortal || view->isSkyPortal ||
		(refdef->rdflags & RDF_NOWORLDMODEL) || !tr.world)
		return nullptr;
	const auto scene = R_LightSceneSnapshot();
	if (!scene)
		return nullptr;
	if (scene != fixtureBeams.scene || (fixtureBeams.version == 2 &&
		(fixtureBeams.bspBindings != bool(fixtureBspBindings->integer) ||
		 fixtureBeams.modelApertures != bool(fixtureModelApertures->integer) ||
		 fixtureBeams.compactBulbs != bool(fixtureCompactBulbs->integer))))
	{
		const auto start = std::chrono::steady_clock::now();
		fixtureBeams = {};
		fixtureBeams.bspBindings = fixtureBspBindings->integer;
		fixtureBeams.modelApertures = fixtureModelApertures->integer;
		fixtureBeams.compactBulbs = fixtureCompactBulbs->integer;
		fixtureBeams.scene = scene;
		const std::string path = "lighting/fixture-beams/" + scene->world.map + ".json";
		const long size = ri.FS_ReadFile(path.c_str(), nullptr);
		fixtureBeams.status = size < 0 ? "file missing" : "invalid library";
		if (size > 0 && size <= FixtureExtendedBytes)
		{
			void *bytes = nullptr;
			const long read = ri.FS_ReadFile(path.c_str(), &bytes);
			std::unique_ptr<yyjson_doc, decltype(&yyjson_doc_free)> doc(
				read == size && bytes ? yyjson_read(static_cast<const char *>(bytes), size, 0) : nullptr,
				yyjson_doc_free);
			if (bytes)
				ri.FS_FreeFile(bytes);
			if (doc && FixtureBeamRead(fixtureBeams, yyjson_doc_get_root(doc.get()), size))
			{
				FixtureBeamGroupSurfaces(fixtureBeams);
				fixtureBeams.status = "loaded";
			}
			else
			{
				fixtureBeams.entries.clear();
				fixtureBeams.bySource.clear();
				fixtureBeams.reports.clear();
				for (auto &bounds : fixtureBeams.modelMedium)
					bounds = {};
			}
		}
		const double loadMs = std::chrono::duration<double, std::milli>(
			std::chrono::steady_clock::now() - start).count();
		ri.Printf(PRINT_ALL, "Fixture beams %s: %s (%d eligible) format=%d bytes=%ld loadMs=%.3f\n", path.c_str(),
			fixtureBeams.status, int(fixtureBeams.entries.size()), fixtureBeams.version, size, loadMs);
	}
	return &fixtureBeams;
}

const char *FixtureBeamViewFilter(const FixtureBeam &beam)
{
	if (const char *reason = FixtureBeamFilter(beam))
		return reason;
	if (FixtureBeamIndependent() && !fixtureBeamFrame.ambient && !FixtureBeamHasLocalScatter(beam))
		return "no scattering medium";
	return nullptr;
}

const FixtureBeams *FixtureBeamsForView(const viewParms_t *view, const trRefdef_t *refdef)
{
	const auto *library = FixtureBeamLibraryForView(view, refdef);
	if (!library)
		return nullptr;
	if (++fixtureReportFrame == 0)
	{
		fixtureDecisions.clear();
		for (auto &report : fixtureBeams.reports)
			report.frame = 0;
		++fixtureReportFrame;
	}
	fixtureBeamFrame.status = library->status;
	fixtureBeamFrame.limit = fixtureBudget->integer;
	const bool independent = FixtureBeamIndependent();
	const bool art = independent && GLSL_FogFixtureDirectionalSupported();
	const int enabled = ((!independent || fixtureBeamFrame.ambient) ? FixtureScatter : 0) |
		(fixtureMedium->integer ? FixtureDust : 0) |
		(art && fixtureDirectional->integer ? FixtureDirectional : 0) |
		(art && fixtureHalo->integer ? FixtureHalo : 0);
	for (int model = 0; model < 2; ++model)
		if ((model ? fixtureModels : fixtureSurfaces)->integer)
			for (int shape = 0; shape < FixtureShapeCount; ++shape)
				if (fixtureShape[shape]->integer)
					for (int mode = 0; mode < fixtureBeamsMode->integer; ++mode)
					{
						const auto &counts = library->eligible[model][shape][mode];
						for (int mask = 1; mask < 16; ++mask)
							if (mask & enabled)
								fixtureBeamFrame.eligible += counts[mask];
					}
	if (!fixtureBeamFrame.eligible && !fixtureBeamFrame.ambient && !library->entries.empty())
		fixtureBeamFrame.status = "no enabled fixture with local medium";
	return fixtureBeamFrame.eligible ? library : nullptr;
}

bool FixtureBeamNeedsMedium(const viewParms_t *view, const trRefdef_t *refdef, float farZ)
{
	const bool independent = FixtureBeamIndependent();
	if (!fixtureMedium->integer && !(independent && (fixtureDirectional->integer || fixtureHalo->integer)))
		return false;
	const bool sceneAttached = fixtureAttached->integer && R_FogMixGain(FogInputScene) > 0.f;
	const bool accentAttached = fixtureAttached->integer && R_FogMixGain(FogInputAccent) > 0.f;
	if ((!independent && R_FogMixActive() && !sceneAttached) ||
		(independent && !sceneAttached && !accentAttached && !fixtureStandalone->integer))
		return false;
	const auto *library = FixtureBeamLibraryForView(view, refdef);
	// a missing or rejected library has no per source table either
	if (!library || library->entries.empty())
		return false;
	if (independent)
	{
		if (!r_volumetricFogDlightShadows->integer || r_dlightMode->integer < 2 || !tr.ltcShadowArrayImage)
			return false;
		for (int i = 0; i < refdef->num_dlights; ++i)
		{
			const auto &light = refdef->dlights[i];
			if (light.areaType != DLIGHT_RECT || light.noShadow || light.areaShadowSlot < 0)
				continue;
			const auto *source = R_LocalFogSource(library->scene, light);
			if (!source)
				continue;
			const int index = library->bySource[source - library->scene->sources.data()];
			if (index < 0)
				continue;
			const auto &beam = library->entries[index];
			if (!FixtureBeamHasLocalScatter(beam) || !FixtureBeamEnabled(beam))
				continue;
			const float halfReach = beam.reach * .5f;
			const vec3_t center{light.origin[0] + source->direction.x * halfReach,
				light.origin[1] + source->direction.y * halfReach, light.origin[2] + source->direction.z * halfReach};
			const float radius = FixtureBeamRectangleRadius(beam);
			if (DistanceSquared(center, view->ori.origin) > (farZ + radius) * (farZ + radius))
				continue;
			bool visible = true;
			for (int p = 0; p < 4; ++p)
				if (DotProduct(center, view->frustum[p].normal) + radius < view->frustum[p].dist)
					visible = false;
			if (visible)
				return true;
		}
		return false;
	}
	if (!fixtureModels->integer || !fixtureShape[FixturePanel]->integer)
		return false;
	const auto &bounds = library->modelMedium[fixtureBeamsMode->integer == 2 ? 1 : 0];
	if (!bounds.valid)
		return false;
	for (int i = 0; i < 4; ++i)
	{
		const auto &plane = view->frustum[i];
		const vec3_t furthest{plane.normal[0] >= 0.f ? bounds.maxs[0] : bounds.mins[0],
			plane.normal[1] >= 0.f ? bounds.maxs[1] : bounds.mins[1],
			plane.normal[2] >= 0.f ? bounds.maxs[2] : bounds.mins[2]};
		if (DotProduct(furthest, plane.normal) < plane.dist)
			return false;
	}
	float distanceSq = 0.f;
	for (int i = 0; i < 3; ++i)
	{
		const float origin = view->ori.origin[i];
		const float offset = origin - Com_Clamp(bounds.mins[i], bounds.maxs[i], origin);
		distanceSq += offset * offset;
	}
	return distanceSq <= farZ * farZ;
}

int FixtureBeamIndex(const FixtureBeams &library, const LightScene::Source *source)
{
	return source ? library.bySource[source - library.scene->sources.data()] : -1;
}

FixtureBeamDecision &FixtureBeamDecide(int index)
{
	auto &slot = fixtureDecisions[index];
	if (slot.frame != fixtureReportFrame)
	{
		slot.frame = fixtureReportFrame;
		slot.decision = {};
	}
	return slot.decision;
}

bool FixtureBeamBeginMix(const FixtureBeams &fixtures)
{
	fixtureDecisions.resize(fixtures.entries.size());
	fixtureRanked.clear();
	if (FixtureBeamIndependent())
		return true;
	for (int input = 0; input < FogInputCount; ++input)
		if (R_FogMixGain(FogInput(input)) > 0.f)
			return true;
	fixtureBeamFrame.noChannel = int(fixtures.entries.size());
	return false;
}

FixtureBeamReport *FixtureBeamMark(const FixtureBeam &beam, const char *candidate)
{
	if (beam.report < 0)
		return nullptr;
	auto &report = fixtureBeams.reports[beam.report];
	if (report.frame != fixtureReportFrame)
		report.gpu = "-";
	report.frame = fixtureReportFrame;
	report.candidate = candidate;
	return &report;
}

bool FixtureSameSurface(const FixtureBeam &a, const FixtureBeam &b)
{
	return a.surfaceGroup >= 0 && a.surfaceGroup == b.surfaceGroup;
}

bool FixtureHigherPriority(const FixtureBeamCandidate &a, const FixtureBeamCandidate &b)
{
	return a.score != b.score ? a.score > b.score : a.beam->source < b.beam->source;
}

void FixtureBeamConsider(const FixtureBeams &library, const LightScene::Source *source,
	const dlight_t &light, const trRefdef_t *refdef, const viewParms_t *view, bool fogShadows, int shadowLayer, float score, int lightIndex,
	const dlight_t *localLight = nullptr)
{
	if (!source || !(light.localFogScale > 0.f))
		return;
	const int index = FixtureBeamIndex(library, source);
	if (index < 0)
		return;
	const auto &beam = library.entries[index];
	FixtureBeamDecision *decision = fixtureBeamFrame.mix ? &FixtureBeamDecide(index) : nullptr;
	if (!localLight && !fixtureAttached->integer)
	{
		if (decision) decision->reason = "attachment disabled";
		return;
	}
	if (const auto *reason = FixtureBeamViewFilter(beam))
	{
		if (decision) decision->reason = reason;
		return;
	}
	++fixtureBeamFrame.matched;
	const auto start = decision ? std::chrono::steady_clock::time_point{} : std::chrono::steady_clock::now();
	const auto select = [&] {
		if (!fogShadows || light.noShadow || shadowLayer < 0 ||
			(light.areaType == DLIGHT_RECT ? !tr.ltcShadowArrayImage : !tr.pointShadowArrayImage))
		{
			++fixtureBeamFrame.shadowRejected;
			FixtureBeamMark(beam, "shadowRejected");
			if (decision) decision->reason = "no shadow";
			return;
		}
		const float halfReach = beam.reach * .5f;
		const float radius = beam.shape == FixtureSpot ? light.radius + halfReach :
			beam.shape == FixtureTube ? beam.reach + light.halfWidth : FixtureBeamRectangleRadius(beam);
		const vec3_t center = {light.origin[0] + source->direction.x * beam.reach * .5f,
			light.origin[1] + source->direction.y * beam.reach * .5f,
			light.origin[2] + source->direction.z * beam.reach * .5f};
		for (int p = 0; p < 4; ++p)
			if (DotProduct(center, view->frustum[p].normal) + radius < view->frustum[p].dist)
			{
				++fixtureBeamFrame.outside;
				FixtureBeamMark(beam, "outside frustum");
				if (decision) decision->reason = "outside frustum";
				return;
			}
		const float distanceSq = DistanceSquared(center, view->ori.origin);
		const float distance = sqrtf(distanceSq);
		const float farDepth = s_vf.farZ;
		const float fade = Com_Clamp(0.f, 1.f, (farDepth - distance + radius) / Q_max(radius, .18f * farDepth));
		if (fade <= 0.f)
		{
			++fixtureBeamFrame.outside;
			FixtureBeamMark(beam, "outside range");
			if (decision) decision->reason = "outside range";
			return;
		}
		if (FixtureBeamIndependent() && light.areaType == DLIGHT_RECT && light.areaDynamicShadowSlot < 0 &&
			(!r_emitterShadows->integer || R_CompareOff(RC_EMITTER_SHADOWS)) && R_LtcLightHasBrushCaster(refdef, light))
		{
			++fixtureBeamFrame.shadowRejected;
			if (decision) decision->reason = "moving brush shadow unavailable";
			return;
		}
		const float priority = score * fade * Q_min(1.f, radius * radius /
			Q_max(1.f, decision ? distanceSq : distance * distance));
		const FixtureBeamCandidate candidate{&beam, lightIndex, priority,
			fade * fade * (3.f - 2.f * fade), {center[0], center[1], center[2]}, radius, localLight};
		if (decision)
		{
			decision->queued = true;
			FixtureBeamMark(beam, "candidate");
			fixtureRanked.push_back(candidate);
			return;
		}
		for (int i = 0; i < fixtureBeamFrame.count; ++i)
		{
			const auto &previous = fixtureBeamFrame.candidates[i];
			if (previous.beam == &beam)
				return;
			if (!FixtureSameSurface(beam, *previous.beam))
				continue;
			++fixtureBeamFrame.duplicates;
			if (!FixtureHigherPriority(candidate, previous))
			{
				FixtureBeamMark(beam, "shared BSP aperture");
				return;
			}
			FixtureBeamMark(*previous.beam, "shared BSP aperture");
			--fixtureBeamFrame.count;
			for (int j = i; j < fixtureBeamFrame.count; ++j)
				fixtureBeamFrame.candidates[j] = fixtureBeamFrame.candidates[j + 1];
			break;
		}
		int slot = fixtureBeamFrame.count;
		for (int i = 0; i < fixtureBeamFrame.count; ++i)
		{
			const auto &previous = fixtureBeamFrame.candidates[i];
			if (FixtureHigherPriority(candidate, previous))
			{
				slot = i;
				break;
			}
		}
		if (slot >= fixtureBeamFrame.limit)
		{
			FixtureBeamMark(beam, "budget");
			return;
		}
		if (fixtureBeamFrame.count == fixtureBeamFrame.limit)
			FixtureBeamMark(*fixtureBeamFrame.candidates[fixtureBeamFrame.limit - 1].beam, "budget");
		FixtureBeamMark(beam, "selected");
		fixtureBeamFrame.count = Q_min(fixtureBeamFrame.limit, fixtureBeamFrame.count + 1);
		for (int j = fixtureBeamFrame.count - 1; j > slot; --j)
			fixtureBeamFrame.candidates[j] = fixtureBeamFrame.candidates[j - 1];
		fixtureBeamFrame.candidates[slot] = candidate;
	};
	select();
	if (!decision)
		fixtureBeamFrame.msec += std::chrono::duration<double, std::milli>(
			std::chrono::steady_clock::now() - start).count();
}

bool FixtureBeamSceneOwns(const LightScene::View &scene, int source)
{
	if (!fixtureBeamFrame.mix || scene != fixtureBeams.scene)
		return false;
	const int index = fixtureBeams.bySource[source];
	return fixtureAttached->integer && !FixtureBeamIndependent() &&
		index >= 0 && fixtureDecisions[index].frame == fixtureReportFrame &&
		fixtureDecisions[index].decision.gpu >= 0 && FixtureBeamEnabled(fixtureBeams.entries[index]);
}

float FixtureBeamAccentOptical(const LightScene::View &scene, int source, float path)
{
	if (!fixtureBeamFrame.mix || !FixtureBeamIndependent() || !fixtureAttached->integer ||
		!fixtureMedium->integer || scene != fixtureBeams.scene)
		return 0.f;
	const int index = fixtureBeams.bySource[source];
	if (index < 0 || !FixtureBeamEnabled(fixtureBeams.entries[index]))
		return 0.f;
	const auto &beam = fixtureBeams.entries[index];
	return Q_min(path, beam.reach - beam.start) * Q_min(.0001f, beam.density * fixtureBeamScale->value);
}

void FixtureBeamResolve(const FixtureBeams &fixtures, const LightScene::FogAccentLibrary *accents,
	const trRefdef_t *refdef, const viewParms_t *view, bool fogShadows,
	const float *projection, int tileSize, int tilesX, int tilesY,
	froxelLightRange_t *ranges, vec4_t *data, int &numLights)
{
	const bool sceneEnabled = R_FogMixGain(FogInputScene) > 0;
	const bool independent = FixtureBeamIndependent();

	const bool emitterAtlas = r_emitterShadows->integer && !R_CompareOff(RC_EMITTER_SHADOWS);
	const int submitted = fixtureStandalone->integer || accents || numFogAccentReports ?
		Q_min(refdef->num_dlights, MAX_RENDER_DLIGHTS) : 0;
	for (int n = 0; n < submitted; ++n)
	{
		const auto &light = refdef->dlights[n];
		const auto *source = R_LocalFogSource(fixtures.scene, light);
		const int index = FixtureBeamIndex(fixtures, source);
		if (index < 0) continue;
		auto &decision = FixtureBeamDecide(index);
		if (decision.gpu >= 0 || decision.queued) continue;
		const auto &beam = fixtures.entries[index];
		if (FixtureBeamViewFilter(beam))
			continue;
		decision.owner = "LightScene";

		const int accent = accents ? accents->bySource[beam.source] : -1;
		int accentGpu = -1;
		const char *owner = "27F";
		if (accent >= 0 && fogLibraryReports[accent].stamp == fogLibraryStamp)
		{
			const auto &report = fogLibraryReports[accent];
			if (report.gpu >= 0 && strcmp(report.reason, "uploaded"))
			{
				decision = {report.reason, owner, report.gpu};
				continue;
			}
			accentGpu = report.gpu;
		}
		for (int i = 0; accentGpu < 0 && i < numFogAccentReports; ++i)
			if (fogAccentReports[i].gpu >= 0 && source->id == fogAccentReports[i].pilot->id)
			{
				owner = "27E";
				accentGpu = fogAccentReports[i].gpu;
			}
		const float luminance = 0.2126f * light.color[0] + 0.7152f * light.color[1] + 0.0722f * light.color[2];
		if (accentGpu >= 0)
		{
			decision = {"accent without shape", owner, accentGpu};
			if (beam.strength <= 0.f && !(independent && FixtureBeamHasLocalScatter(beam)))
				continue;
			const float *record = data[accentGpu * FROXEL_LIGHT_TEXELS];
			const int shadow = int(record[7]) - 32768 * (FogInputAccent + 1);
			FixtureBeamConsider(fixtures, source, light, refdef, view, fogShadows, shadow, luminance, accentGpu);
			continue;
		}
		if (!independent && (sceneEnabled || beam.model))
		{
			if (!strcmp(decision.reason, "no submitted lamp"))
				decision.reason = "no existing Scene or Accent record";
			continue;
		}
		if (!fixtureStandalone->integer)
		{
			decision.reason = "standalone disabled";
			continue;
		}
		if (light.areaType != DLIGHT_RECT || !fogShadows || light.noShadow ||
			!tr.ltcShadowArrayImage || light.areaShadowSlot < 0)
		{
			decision.reason = light.areaType != DLIGHT_RECT ? "no supported standalone shadow shape" :
				!fogShadows || !tr.ltcShadowArrayImage ? "shadow resources disabled" :
				light.noShadow ? "owner cannot cast shadow" : "owner has no allocated shadow slot";
			++fixtureBeamFrame.shadowRejected;
			continue;
		}
		if (!(luminance > 0.f) || (!(beam.strength > 0.f) &&
			!(independent && FixtureBeamHasLocalScatter(beam))))
			continue;
		FixtureBeamConsider(fixtures, source, light, refdef, view, true, light.areaShadowSlot,
			luminance * light.localFogScale, -1, &light);
	}

	std::sort(fixtureRanked.begin(), fixtureRanked.end(), FixtureHigherPriority);
	for (auto &choice : fixtureRanked)
	{
		auto &decision = FixtureBeamDecide(fixtures.bySource[choice.beam->source]);
		decision.reason = "shape budget";
		if (fixtureBeamFrame.count == fixtureBeamFrame.limit)
		{
			FixtureBeamMark(*choice.beam, "budget");
			++fixtureBeamFrame.budget;
			continue;
		}
		if (std::any_of(fixtureBeamFrame.candidates, fixtureBeamFrame.candidates + fixtureBeamFrame.count,
			[&](const FixtureBeamCandidate &selected) { return FixtureSameSurface(*choice.beam, *selected.beam); }))
		{
			decision.reason = "shared BSP aperture";
			FixtureBeamMark(*choice.beam, decision.reason);
			++fixtureBeamFrame.duplicates;
			continue;
		}
		if (choice.localLight)
		{
			if (numLights == MAX_RENDER_DLIGHTS)
			{
				decision.reason = "froxel record budget";
				++fixtureBeamFrame.budget;
				continue;
			}
			const auto &light = *choice.localLight;
			dlight_t bounds = light;
			VectorCopy(choice.center, bounds.origin);
			bounds.radius = choice.radius;
			const bool art = FixtureBeamHasArt(*choice.beam);
			if (art)
			{
				// This sphere is centered in the beam, not at the aperture.
				// Rectangle cluster culling would move the one-sided plane to the
				// sphere center and drop the near half of the authored shape.
				bounds.areaType = DLIGHT_POINT;
			}
			if (!R_VolumetricLightRange(view, projection, &bounds, qfalse, tileSize, tilesX, tilesY, &ranges[numLights]))
			{
				decision.reason = "outside froxel bounds";
				++fixtureBeamFrame.outside;
				continue;
			}
			if (art)
			{
				auto &plane = ranges[numLights].frontPlane;
				vec3_t normal, eye;
				CrossProduct(light.areaRight, light.areaUp, normal);
				const float *mv = view->world.modelViewMatrix;
				for (int axis = 0; axis < 3; ++axis)
				{
					plane[axis] = mv[axis] * normal[0] + mv[4 + axis] * normal[1] + mv[8 + axis] * normal[2];
					eye[axis] = mv[axis] * light.origin[0] + mv[4 + axis] * light.origin[1] +
						mv[8 + axis] * light.origin[2] + mv[12 + axis];
				}
				if (VectorNormalize(plane) > 0.0f)
					plane[3] = DotProduct(plane, eye);
			}
			float shadowFar = light.radius + light.areaHalfDiagonal;
			const int cube = emitterAtlas ? R_EmitterShadowCube(refdef, &light, &shadowFar) : -1;
			if (emitterAtlas && (cube < 0 || cube / LTC_STATIC_SHADOW_SAMPLES != light.areaShadowSlot))
			{
				decision.reason = "no live emitter shadow";
				++fixtureBeamFrame.shadowRejected;
				continue;
			}
			float *record = data[numLights * FROXEL_LIGHT_TEXELS];
			FogPackRectangle(record, light, -2000.f, cube, shadowFar);
			VectorScale(record + 4, light.localFogScale, record + 4);
			// The independent fixture contribution is visible in the combined probe only.
			record[7] += 32768.f * (FogInputCount + 1);
			ranges[numLights].light = numLights;
			choice.light = numLights++;
			decision = {"shape only", "fixture", choice.light};
			++fixtureBeamFrame.local;
		}
		else
		{
			decision.reason = "shape attached";
			++fixtureBeamFrame.merged;
		}
		decision.rank = fixtureBeamFrame.count + 1;
		decision.fade = choice.fade;
		fixtureBeamFrame.candidates[fixtureBeamFrame.count++] = choice;
	}
}

int FixtureBeamPack(vec4_t *data, int offset, const FixtureBeams *fixtures,
	const LightScene::FogAccentLibrary *accents)
{
	unsigned hash = 0;
	vec3_t lo, hi;
	ClearBounds(lo, hi);
	for (int i = 0; i < fixtureBeamFrame.count; ++i)
	{
		const auto &candidate = fixtureBeamFrame.candidates[i];
		const auto &beam = *candidate.beam;
		auto *report = FixtureBeamMark(beam, "selected");
		// Keep the already selected 27F record if it lights the same source.
		const int accent = !fixtureBeamFrame.mix && accents && size_t(beam.source) < accents->bySource.size() ?
			accents->bySource[beam.source] : -1;
		if (accent >= 0 && fogLibraryReports[accent].stamp == fogLibraryStamp &&
			fogLibraryReports[accent].gpu >= 0 &&
			!strcmp(fogLibraryReports[accent].reason, "uploaded"))
		{
			++fixtureBeamFrame.duplicates;
			if (report)
				report->gpu = "duplicate";
			continue;
		}
		auto &tag = data[candidate.light * FROXEL_LIGHT_TEXELS + 3][3];
		const float strength = beam.strength * fixtureBeamScale->value * candidate.fade;
		const bool accentRecord = tag < -4000.f;
		const bool dustAllowed = fixtureMedium->integer &&
			(FixtureBeamIndependent() || !fixtureBeamFrame.mix || (!accentRecord && !candidate.localLight));
		const float density = dustAllowed ? Q_min(.0001f, beam.density * fixtureBeamScale->value * candidate.fade) : 0.f;
		const bool art = FixtureBeamHasArt(beam);
		if (!(strength > 0.f || density > 0.f || art))
		{
			if (report)
				report->gpu = "zero contribution";
			continue;
		}
		const auto &d = beam.directional;
		const int shape = int(beam.shape) + (art ? FixtureDirectionalTag + (d.lens ? 2 : 0) : 0);
		VectorSet4(data[offset], tag, float(shape), beam.start, candidate.localLight ? -beam.reach : beam.reach);
		VectorSet4(data[offset + 1], beam.edge, beam.spread, strength, density);
		if (art)
		{
			const float scale = Q_min(1.f, fixtureBeamScale->value * candidate.fade);
			VectorSet4(data[offset + 2], d.halfWidth, d.halfHeight, d.spreadU, d.spreadV);
			VectorSet4(data[offset + 3], d.fadeStart, fixtureDirectional->integer ? d.intensity * scale : 0.f,
				fixtureHalo->integer ? d.halo * scale : 0.f, d.start);
			++fixtureBeamFrame.directional;
			hash ^= (unsigned(beam.source) + 1u) *
				((fixtureDirectional->integer ? 3266489917u : 0u) ^ (fixtureHalo->integer ? 2246822519u : 0u));
		}
		if (density > 0.f || art)
		{
			fixtureBeamFrame.dust += density > 0.f;
			// Empty froxels outside the dust bounds skip the entire light loop.
			// The near-axis medium is narrower than the scattering aperture.
			vec3_t mins, maxs;
			if (beam.shape == FixturePanel || beam.shape == FixtureCurtain)
			{
				const auto *record = data + candidate.light * FROXEL_LIGHT_TEXELS;
				vec3_t normal;
				CrossProduct(record[2], record[3], normal);
				const float spread = beam.reach * beam.spread * .5f;
				float width = record[2][3] * .55f + spread;
				float height = record[4][0] * .55f + spread;
				if (art)
				{
					const float path = beam.reach - d.start;
					width = Q_max(width, Q_max(d.halfWidth * 1.5f, d.halfWidth + path * d.spreadU));
					height = Q_max(height, Q_max(d.halfHeight * 1.5f, d.halfHeight + path * d.spreadV));
				}
				for (int axis = 0; axis < 3; ++axis)
				{
					const float a = normal[axis] * (art ? d.start : beam.start);
					const float b = normal[axis] * beam.reach;
					const float extent = fabsf(record[2][axis]) * width + fabsf(record[3][axis]) * height + .125f;
					mins[axis] = record[0][axis] + Q_min(a, b) - extent;
					maxs[axis] = record[0][axis] + Q_max(a, b) + extent;
				}
			}
			else
				for (int axis = 0; axis < 3; ++axis)
				{
					mins[axis] = candidate.center[axis] - candidate.radius;
					maxs[axis] = candidate.center[axis] + candidate.radius;
				}
			AddPointToBounds(mins, lo, hi);
			AddPointToBounds(maxs, lo, hi);
		}
		tag = FixtureBeamTag - float(offset);
		offset += FixtureBeamTexels + (art ? FixtureDirectionalTexels : 0);
		++fixtureBeamFrame.uploaded;
		if (report)
			report->gpu = "uploaded";
		const unsigned ownerSalt = candidate.localLight ? 2246822519u : accentRecord ? 3266489917u : 2654435761u;
		hash ^= unsigned(beam.source + 1) * (fixtureBeamFrame.mix ? ownerSalt : 2654435761u);
	}
	if (fixtureBeamFrame.dust || fixtureBeamFrame.directional)
	{
		fixtureBeamFrame.localBounds = offset;
		VectorSet4(data[offset], lo[0], lo[1], lo[2], 0.f);
		VectorSet4(data[offset + 1], hi[0], hi[1], hi[2], 0.f);
		offset += FixtureDustBoundsTexels;
	}
	if (fixtureBeamFrame.uploaded)
	{
		fixtureBeamFrame.history = (hash ^ unsigned(fixtures->scene->generation) ^
			unsigned(fixtureBeamScale->modificationCount) ^ (fixtureBeamFrame.mix ? 0x27b11u : 0u)) * 16777619u;
		for (const auto *cv : {fixtureBeamMix, fixtureMedium, fixtureAttached, fixtureStandalone, fixtureBudget})
			fixtureBeamFrame.history = (fixtureBeamFrame.history ^ unsigned(cv->modificationCount)) * 16777619u;
	}
	return offset;
}

void FixtureBeamStatus()
{
	const auto *disabled = FixtureBeamDisabled();
	const bool live = !disabled && FogUploadCurrent() && fixtureBeamFrame.status;
	ri.Printf(PRINT_ALL, "Fixture beam mode=%d scale=%.3f status=%s eligible=%d matched=%d "
		"shadowRejected=%d outside=%d duplicates=%d uploaded=%d densityRecords=%d selectionMs=%.6f directional=%d\n",
		fixtureBeamsMode->integer, fixtureBeamScale->value, live ? fixtureBeamFrame.status : disabled ? disabled : "no current fixture view",
		live ? fixtureBeamFrame.eligible : 0, live ? fixtureBeamFrame.matched : 0,
		live ? fixtureBeamFrame.shadowRejected : 0, live ? fixtureBeamFrame.outside : 0,
		live ? fixtureBeamFrame.duplicates : 0, live ? fixtureBeamFrame.uploaded : 0,
		live ? fixtureBeamFrame.dust : 0, live ? fixtureBeamFrame.msec : 0.0,
		live ? fixtureBeamFrame.directional : 0);
	ri.Printf(PRINT_ALL, "Fixture controls requestedMix=%d effectiveMix=%d attached=%d standalone=%d medium=%d limit=%d "
		"models=%d surfaces=%d panels=%d curtains=%d spots=%d tubes=%d listMs=%.6f\n",
		fixtureBeamMix->integer, live && fixtureBeamFrame.mix ? fixtureBeamMix->integer : 0,
		fixtureAttached->integer, fixtureStandalone->integer, fixtureMedium->integer, fixtureBudget->integer,
		fixtureModels->integer, fixtureSurfaces->integer, fixtureShape[FixturePanel]->integer,
		fixtureShape[FixtureCurtain]->integer, fixtureShape[FixtureSpot]->integer, fixtureShape[FixtureTube]->integer,
		live ? fixtureBeamFrame.listMsec : 0.0);
	if (!live)
		return;
	for (const auto &report : fixtureBeams.reports)
		ri.Printf(PRINT_ALL, "Fixture %s %s entity=%d record=%s candidate=%s gpu=%s\n",
			report.surface ? "surface" : "model", report.id.c_str(), report.entity, report.reason,
			report.frame == fixtureReportFrame ? report.candidate : "not considered",
			report.frame == fixtureReportFrame ? report.gpu : "-");
	if (fixtureBeamFrame.mix)
	{
		ri.Printf(PRINT_ALL, "Fixture beam mix=%d attached=%d local=%d budget=%d allInputsOff=%d\n",
			fixtureBeamMix->integer, fixtureBeamFrame.merged, fixtureBeamFrame.local, fixtureBeamFrame.budget, fixtureBeamFrame.noChannel);
		for (size_t index = 0; index < fixtureBeams.entries.size(); ++index)
		{
			const auto &beam = fixtureBeams.entries[index];
			FixtureBeamDecision decision;
			if (index < fixtureDecisions.size() && fixtureDecisions[index].frame == fixtureReportFrame)
				decision = fixtureDecisions[index].decision;
			else if (fixtureBeamFrame.noChannel)
				decision.reason = "all fog inputs disabled";
			const auto *filtered = FixtureBeamViewFilter(beam);
			ri.Printf(PRINT_ALL, "Fixture beam result %s gpu=%d light=%s shape=%s rank=%d fade=%.3f reason=%s visibility=%s\n",
				fixtureBeams.scene->sources[beam.source].id.c_str(), decision.gpu, decision.owner,
				decision.rank ? "fixture" : "none", decision.rank, decision.fade, filtered ? filtered : decision.reason,
				R_LocalSceneVisibilityStatus(fixtureBeams.scene, beam.source));
		}
		for (size_t source = 0; source < fixtureBeams.bySource.size(); ++source)
			if (fixtureBeams.bySource[source] == -2)
			{
				const auto &lamp = fixtureBeams.scene->sources[source];
				const char *reason = !lamp.channels[LightScene::Fog] || lamp.fogScale <= 0.f ? "no Fog channel" :
					!lamp.channels[LightScene::Shadows] ? "no Shadows channel" : "ineligible fixture binding";
				ri.Printf(PRINT_ALL, "Fixture beam result %s gpu=-1 light=none shape=none reason=%s\n", lamp.id.c_str(), reason);
			}
		return;
	}
	for (int i = 0; i < fixtureBeamFrame.count; ++i)
	{
		const auto &choice = fixtureBeamFrame.candidates[i];
		const auto &beam = *choice.beam;
		ri.Printf(PRINT_ALL, "Fixture beam candidate %s surface=%d reach=%.1f fade=%.3f\n",
			fixtureBeams.scene->sources[beam.source].id.c_str(), beam.surface, beam.reach, choice.fade);
	}
}
} // namespace
#endif
