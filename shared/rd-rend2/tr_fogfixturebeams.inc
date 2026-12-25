#ifdef REND2_SP
namespace {
constexpr int FixtureBeamLimit = 8;
constexpr int FixtureBeamTexels = 2;
constexpr int FixtureDustBoundsTexels = 2;
constexpr float FixtureBeamTag = -16384.f;

enum FixtureBeamShape { FixturePanel, FixtureCurtain, FixtureSpot, FixtureTube };

struct FixtureBeam
{
	int source, surface;
	int report = -1;
	float modelRadius;
	FixtureBeamShape shape;
	float start, reach, strength, edge, spread, density;
	bool approved;
};

struct FixtureBeamReport
{
	std::string id;
	const char *reason;
	int entity;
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

static cvar_t *fixtureBeamsMode, *fixtureBeamScale, *fixtureBeamMix;
static FixtureBeams fixtureBeams;
static unsigned fixtureReportFrame;
static std::vector<FixtureBeamDecision> fixtureDecisions;
static std::vector<FixtureBeamCandidate> fixtureRanked;
static struct
{
	FixtureBeamCandidate candidates[FixtureBeamLimit];
	int count, matched, shadowRejected, outside, duplicates, uploaded, dust, dustBounds, eligible;
	int budget, noChannel, merged, local;
	bool mix;
	unsigned history;
	double msec;
	const char *status;
} fixtureBeamFrame;

void FixtureBeamRegister(cvar_t *(*get)(const char *, const char *, int, const char *))
{
	fixtureBeamsMode = get("r_vfogFixtureBeams", "0", CVAR_ARCHIVE,
		"Fixture scattering: 0 off, 1 approved, 2 include reviewed candidate families");
	fixtureBeamScale = get("r_vfogFixtureBeamScale", "1", CVAR_ARCHIVE,
		"Global scale of the fixture scattering increment");
	fixtureBeamMix = get("r_vfogFixtureBeamMix", "0", CVAR_ARCHIVE,
		"Combine fixture shapes with Scene or 27F and allow shadowed shape-only scattering in fog mix");
	R_CvarRange(fixtureBeamsMode, 0, 2, qtrue);
	R_CvarRange(fixtureBeamScale, 0, 4, qfalse);
	R_CvarRange(fixtureBeamMix, 0, 1, qtrue);
}

void FixtureBeamShutdown()
{
	fixtureBeams = {};
	fixtureBeamFrame = {};
	fixtureReportFrame = 0;
	fixtureDecisions.clear();
	fixtureRanked.clear();
}

bool FixtureBeamNumber(yyjson_val *obj, const char *key, float min, float max, float &out)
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

struct FixtureModelAsset
{
	std::string hash;
	bool shell = false;
};

const char *FixtureBeamModelBinding(yyjson_val *binding, const LightScene::Source &source,
	int entity, const std::vector<FixturePlacement> &placements, const std::vector<int> &emitters,
	std::map<std::string, FixtureModelAsset> &modelAssets)
{
	const char *model = yyjson_get_str(yyjson_obj_get(binding, "path"));
	const char *hash = yyjson_get_str(yyjson_obj_get(binding, "sha256"));
	if (source.kind != "rect" || source.origin.kind != "model" || source.origin.entity != entity ||
		source.origin.surface > 0 || !source.origin.surfaces.empty() || !model || source.origin.model != model ||
		!hash || strlen(hash) != 64 || strspn(hash, "0123456789abcdef") != 64)
		return "source binding mismatch";
	if (entity < 0 || size_t(entity) >= placements.size() || !placements[entity].immutable ||
		placements[entity].model != model)
		return "not a static BSP instance";
	if (emitters[entity] != 1)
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
	if (beamAssets.count(model) || !yyjson_is_true(yyjson_obj_get(binding, "shellFree")))
		return "existing or unverified shell";

	auto inserted = modelAssets.emplace(model, FixtureModelAsset{});
	auto &asset = inserted.first->second;
	if (inserted.second)
	{
		asset.shell = FixtureBeamOriginalModelShell(model);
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
		if (asset.shell)
		return "existing MD3 shell";
	return asset.hash == hash ? nullptr : "MD3 SHA-256 mismatch";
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
			lo[i] = center[i] - beam.modelRadius;
			hi[i] = center[i] + beam.modelRadius;
		}
		AddPointToBounds(lo, bounds.mins, bounds.maxs);
		AddPointToBounds(hi, bounds.mins, bounds.maxs);
	}
}

bool FixtureBeamRead(FixtureBeams &library, yyjson_val *root)
{
	const auto &scene = *library.scene;
	const auto *version = yyjson_obj_get(root, "version");
	const char *sceneHash = yyjson_get_str(yyjson_obj_get(root, "sceneSha256"));
	const char *bspHash = yyjson_get_str(yyjson_obj_get(root, "bspSha256"));
	const char *map = yyjson_get_str(yyjson_obj_get(root, "map"));
	auto *entries = yyjson_obj_get(root, "fixtures");
	if (!yyjson_is_uint(version) || yyjson_get_uint(version) != 1 ||
		!sceneHash || scene.sha256 != sceneHash || !bspHash || scene.world.bspSha256 != bspHash ||
		!map || scene.world.map != map || !yyjson_is_arr(entries) || yyjson_arr_size(entries) > 256)
		return false;

	library.bySource.assign(scene.sources.size(), -1);
	std::vector<FixturePlacement> placements;
	std::vector<int> emitters;
	std::vector<const cullinfo_t *> bspShells;
	std::map<std::string, FixtureModelAsset> modelAssets;
	bool modelIndexReady = false;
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
		const auto *ordinal = yyjson_obj_get(binding, "entity");
		const int entity = yyjson_is_uint(ordinal) && yyjson_get_uint(ordinal) <= INT_MAX ?
			int(yyjson_get_uint(ordinal)) : -1;
		int report = -1;
		if (binding)
		{
			report = int(library.reports.size());
			library.reports.push_back({id ? id : "-", "invalid record", entity});
		}
		if (!id || !shape || !family || !yyjson_is_bool(approved) ||
			(!binding && (!yyjson_is_uint(surface) || !yyjson_is_int(shell) ||
				yyjson_get_uint(surface) >= unsigned(tr.world->numWorldSurfaces))) ||
			(binding && (surface || shell || entity < 0)))
		{
			if (binding)
				continue;
			return false;
		}
		const auto found = scene.byId.find(id);
		if (found == scene.byId.end() || library.bySource[found->second] != -1)
		{
			if (binding)
			{
				library.reports[report].reason = found == scene.byId.end() ? "unknown source ID" : "duplicate source ID";
				continue;
			}
			return false;
		}
		const auto &source = scene.sources[found->second];
		FixtureBeam beam{};
		beam.source = int(found->second);
		beam.surface = binding ? -1 : int(yyjson_get_uint(surface));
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
			if (binding)
				continue;
			return false;
		}
		beam.spread = beam.shape == FixturePanel || beam.shape == FixtureCurtain ? 0.105f : 0.f;
		if (!FixtureBeamNumber(item, "startWorld", 0.f, 32.f, beam.start) ||
			!FixtureBeamNumber(item, "reachWorld", 12.f, Q_min(256.f, source.rangeWorld), beam.reach) ||
			!FixtureBeamNumber(item, "strength", 0.f, 3.f, beam.strength) ||
			!FixtureBeamNumber(item, "edgeWorld", 1.f, 32.f, beam.edge) ||
			(yyjson_obj_get(item, "spread") && !FixtureBeamNumber(item, "spread", 0.f, 0.5f, beam.spread)) ||
			(yyjson_obj_get(item, "density") && !FixtureBeamNumber(item, "density", 0.f, .0001f, beam.density)) ||
			beam.start + beam.edge >= beam.reach ||
			(!binding && (source.origin.surface != beam.surface || source.origin.shader != family)))
		{
			if (binding)
				continue;
			return false;
		}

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
				for (int surface = 0; surface < tr.world->numWorldSurfaces; ++surface)
				{
					const auto &draw = tr.world->surfaces[surface];
					if ((draw.cullinfo.type & CULLINFO_BOX) &&
						(R_FogAtmosphereBspGroup(tr.world, surface) || R_FogBeamUniqueSurface(tr.world, surface)))
						bspShells.push_back(&draw.cullinfo);
				}
				for (const auto &emitter : scene.sources)
				{
					const auto &owner = emitter.origin;
					if (owner.kind == "model" && owner.entity >= 0 && size_t(owner.entity) < emitters.size())
						++emitters[owner.entity];
				}
			}
			const char *reason = FixtureBeamModelBinding(binding, source, entity, placements, emitters, modelAssets);
			if (!reason && FixtureBeamBspShell(bspShells, source, beam))
				reason = "existing BSP shell";
			if (!reason && !lightEligible)
				reason = "FX, proxy or missing fog/shadow contribution";
			library.reports[report].reason = reason ? reason : "accepted";
			if (reason)
				continue;
			const float flare = beam.reach * beam.spread;
			beam.modelRadius = hypotf(beam.reach * .5f,
				hypotf(source.size[0] * .5f + flare, source.size[1] * .5f + flare));
			FixtureBeamAddMediumBounds(library, source, beam);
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
		// The experimental selection is opt-in per fixture family in the
		// verified library. A source omitted from it never reaches this path.
		library.bySource[beam.source] = int(library.entries.size());
		library.entries.push_back(beam);
	}
	return true;
}

const FixtureBeams *FixtureBeamLibraryForView(const viewParms_t *view, const trRefdef_t *refdef)
{
	if (!fixtureBeamsMode->integer || !(fixtureBeamScale->value > 0.f) ||
		view->isPortal || view->isSkyPortal || (refdef->rdflags & RDF_NOWORLDMODEL) ||
		!tr.world || !r_lightSceneFog->integer || !R_LocalSceneRequested())
		return nullptr;
	const auto scene = R_LightSceneSnapshot();
	if (!scene)
		return nullptr;
	if (scene != fixtureBeams.scene)
	{
		fixtureBeams = {};
		fixtureBeams.scene = scene;
		const std::string path = "lighting/fixture-beams/" + scene->world.map + ".json";
		const long size = ri.FS_ReadFile(path.c_str(), nullptr);
		fixtureBeams.status = size < 0 ? "file missing" : "invalid library";
		if (size > 0 && size <= 128 * 1024)
		{
			void *bytes = nullptr;
			const long read = ri.FS_ReadFile(path.c_str(), &bytes);
			std::unique_ptr<yyjson_doc, decltype(&yyjson_doc_free)> doc(
				read == size && bytes ? yyjson_read(static_cast<const char *>(bytes), size, 0) : nullptr,
				yyjson_doc_free);
			if (bytes)
				ri.FS_FreeFile(bytes);
			if (doc && FixtureBeamRead(fixtureBeams, yyjson_doc_get_root(doc.get())))
				fixtureBeams.status = "loaded";
			else
			{
				fixtureBeams.entries.clear();
				fixtureBeams.bySource.clear();
				fixtureBeams.reports.clear();
				for (auto &bounds : fixtureBeams.modelMedium)
					bounds = {};
			}
		}
		ri.Printf(PRINT_ALL, "Fixture beams %s: %s (%d eligible)\n", path.c_str(),
			fixtureBeams.status, int(fixtureBeams.entries.size()));
	}
	return &fixtureBeams;
}

const FixtureBeams *FixtureBeamsForView(const viewParms_t *view, const trRefdef_t *refdef)
{
	const auto *library = FixtureBeamLibraryForView(view, refdef);
	if (!library)
		return nullptr;
	++fixtureReportFrame;
	fixtureBeamFrame.status = library->status;
	fixtureBeamFrame.eligible = int(library->entries.size());
	return library->entries.empty() ? nullptr : library;
}

bool FixtureBeamNeedsMedium(const viewParms_t *view, const trRefdef_t *refdef, float farZ)
{
	if (R_FogMixActive() && R_FogMixGain(FogInputScene) <= 0.f)
		return false;
	const auto *library = FixtureBeamLibraryForView(view, refdef);
	if (!library)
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

bool FixtureBeamEnabled(const FixtureBeam &beam)
{
	return (beam.approved || fixtureBeamsMode->integer == 2) && (beam.strength > 0.f || beam.density > 0.f);
}

bool FixtureBeamBeginMix(const FixtureBeams &fixtures)
{
	fixtureDecisions.assign(fixtures.entries.size(), {});
	fixtureRanked.clear();
	for (int input = 0; input < FogInputCount; ++input)
		if (R_FogMixGain(FogInput(input)) > 0.f)
			return true;
	for (auto &decision : fixtureDecisions)
		decision.reason = "all fog inputs disabled";
	fixtureBeamFrame.noChannel = int(fixtureDecisions.size());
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

void FixtureBeamConsider(const FixtureBeams &library, const LightScene::Source *source,
	const dlight_t &light, const viewParms_t *view, bool fogShadows, int shadowLayer, float score, int lightIndex,
	const dlight_t *localLight = nullptr)
{
	if (!source || !(light.localFogScale > 0.f))
		return;
	const int index = FixtureBeamIndex(library, source);
	if (index < 0)
		return;
	const auto &beam = library.entries[index];
	FixtureBeamDecision *decision = fixtureBeamFrame.mix ? &fixtureDecisions[index] : nullptr;
	if (!beam.approved && fixtureBeamsMode->integer != 2)
	{
		FixtureBeamMark(beam, "unapproved");
		if (decision) decision->reason = "not approved";
		return;
	}
	if (decision && !FixtureBeamEnabled(beam))
	{
		decision->reason = "zero shape";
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
		const float spread = beam.reach * beam.spread;
		const float radius = beam.modelRadius > 0.f ? beam.modelRadius :
			beam.shape == FixtureSpot ? light.radius + halfReach :
			beam.shape == FixtureTube ? beam.reach + light.halfWidth :
			hypotf(halfReach, hypotf(light.halfWidth + spread, light.halfHeight + spread));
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
		int slot = fixtureBeamFrame.count;
		for (int i = 0; i < fixtureBeamFrame.count; ++i)
		{
			const auto &previous = fixtureBeamFrame.candidates[i];
			if (previous.beam == &beam)
				return;
			if (slot == fixtureBeamFrame.count && (priority > previous.score ||
				(priority == previous.score && beam.source < previous.beam->source)))
				slot = i;
		}
		if (slot >= FixtureBeamLimit)
		{
			FixtureBeamMark(beam, "budget");
			return;
		}
		if (fixtureBeamFrame.count == FixtureBeamLimit)
			FixtureBeamMark(*fixtureBeamFrame.candidates[FixtureBeamLimit - 1].beam, "budget");
		FixtureBeamMark(beam, "selected");
		fixtureBeamFrame.count = Q_min(FixtureBeamLimit, fixtureBeamFrame.count + 1);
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
	return index >= 0 && fixtureDecisions[index].gpu >= 0 && FixtureBeamEnabled(fixtureBeams.entries[index]);
}

void FixtureBeamResolve(const FixtureBeams &fixtures, const LightScene::FogAccentLibrary *accents,
	const trRefdef_t *refdef, const viewParms_t *view, bool fogShadows,
	const float *projection, int tileSize, int tilesX, int tilesY,
	froxelLightRange_t *ranges, vec4_t *data, int &numLights)
{
	const bool sceneEnabled = R_FogMixGain(FogInputScene) > 0;

	const bool emitterAtlas = r_emitterShadows->integer && !R_CompareOff(RC_EMITTER_SHADOWS);
	for (int n = 0; n < Q_min(refdef->num_dlights, MAX_RENDER_DLIGHTS); ++n)
	{
		const auto &light = refdef->dlights[n];
		const auto *source = R_LocalFogSource(fixtures.scene, light);
		const int index = FixtureBeamIndex(fixtures, source);
		if (index < 0) continue;
		auto &decision = fixtureDecisions[index];
		if (decision.gpu >= 0 || decision.queued) continue;
		const auto &beam = fixtures.entries[index];
		if (!FixtureBeamEnabled(beam))
		{
			decision.reason = beam.approved || fixtureBeamsMode->integer == 2 ? "zero shape" : "not approved";
			continue;
		}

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
			if (beam.strength <= 0.f) continue;
			const float *record = data[accentGpu * FROXEL_LIGHT_TEXELS];
			const int shadow = int(record[7]) - 32768 * (FogInputAccent + 1);
			FixtureBeamConsider(fixtures, source, light, view, fogShadows, shadow, luminance, accentGpu);
			continue;
		}
		// Model shapes can only attach to an already submitted source.
		if (sceneEnabled || beam.report >= 0) continue;
		if (light.areaType != DLIGHT_RECT || !fogShadows || light.noShadow ||
			!tr.ltcShadowArrayImage || light.areaShadowSlot < 0)
		{
			decision.reason = "no shadow";
			++fixtureBeamFrame.shadowRejected;
			continue;
		}
		if (beam.strength <= 0.f || luminance <= 0.f) continue;
		FixtureBeamConsider(fixtures, source, light, view, true, light.areaShadowSlot,
			luminance * light.localFogScale, -1, &light);
	}

	std::sort(fixtureRanked.begin(), fixtureRanked.end(), [](const auto &a, const auto &b) {
		return a.score != b.score ? a.score > b.score : a.beam->source < b.beam->source;
	});
	for (auto &choice : fixtureRanked)
	{
		auto &decision = fixtureDecisions[fixtures.bySource[choice.beam->source]];
		decision.reason = "shape budget";
		if (fixtureBeamFrame.count == FixtureBeamLimit)
		{
			FixtureBeamMark(*choice.beam, "budget");
			++fixtureBeamFrame.budget;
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
			if (!R_VolumetricLightRange(view, projection, &bounds, qfalse, tileSize, tilesX, tilesY, &ranges[numLights]))
			{
				decision.reason = "outside froxel bounds";
				++fixtureBeamFrame.outside;
				continue;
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
			decision = {"shape only", "27K9", choice.light};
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
		const float density = fixtureBeamFrame.mix && (accentRecord || candidate.localLight) ? 0.f :
			Q_min(.0001f, beam.density * fixtureBeamScale->value * candidate.fade);
		if (!(strength > 0.f || density > 0.f))
		{
			if (report)
				report->gpu = "zero contribution";
			continue;
		}
		VectorSet4(data[offset], tag, float(beam.shape), beam.start, candidate.localLight ? -beam.reach : beam.reach);
		VectorSet4(data[offset + 1], beam.edge, beam.spread, strength, density);
		if (density > 0.f)
		{
			++fixtureBeamFrame.dust;
			// Empty froxels outside the dust bounds skip the entire light loop.
			// The near-axis medium is narrower than the scattering aperture.
			vec3_t mins, maxs;
			if (beam.shape == FixturePanel || beam.shape == FixtureCurtain)
			{
				const auto *record = data + candidate.light * FROXEL_LIGHT_TEXELS;
				vec3_t normal;
				CrossProduct(record[2], record[3], normal);
				const float spread = beam.reach * beam.spread * .5f;
				const float width = record[2][3] * .55f + spread;
				const float height = record[4][0] * .55f + spread;
				for (int axis = 0; axis < 3; ++axis)
				{
					const float a = normal[axis] * beam.start;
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
		offset += FixtureBeamTexels;
		++fixtureBeamFrame.uploaded;
		if (report)
			report->gpu = "uploaded";
		const unsigned ownerSalt = candidate.localLight ? 2246822519u : accentRecord ? 3266489917u : 2654435761u;
		hash ^= unsigned(beam.source + 1) * (fixtureBeamFrame.mix ? ownerSalt : 2654435761u);
	}
	if (fixtureBeamFrame.dust)
	{
		fixtureBeamFrame.dustBounds = offset;
		VectorSet4(data[offset], lo[0], lo[1], lo[2], 0.f);
		VectorSet4(data[offset + 1], hi[0], hi[1], hi[2], 0.f);
		offset += FixtureDustBoundsTexels;
	}
	if (fixtureBeamFrame.uploaded)
		fixtureBeamFrame.history = (hash ^ unsigned(fixtures->scene->generation) ^
			unsigned(fixtureBeamScale->modificationCount) ^ (fixtureBeamFrame.mix ? 0x27b11u : 0u)) * 16777619u;
	return offset;
}

void FixtureBeamStatus()
{
	const bool live = FogUploadCurrent() && fixtureBeamsMode->integer &&
		fixtureBeamScale->value > 0.f && fixtureBeamFrame.status;
	ri.Printf(PRINT_ALL, "Fixture beam mode=%d scale=%.3f status=%s eligible=%d matched=%d "
		"shadowRejected=%d outside=%d duplicates=%d uploaded=%d densityRecords=%d selectionMs=%.6f\n",
		fixtureBeamsMode->integer, fixtureBeamScale->value, live ? fixtureBeamFrame.status : "inactive",
		live ? fixtureBeamFrame.eligible : 0, live ? fixtureBeamFrame.matched : 0,
		live ? fixtureBeamFrame.shadowRejected : 0, live ? fixtureBeamFrame.outside : 0,
		live ? fixtureBeamFrame.duplicates : 0, live ? fixtureBeamFrame.uploaded : 0,
		live ? fixtureBeamFrame.dust : 0, live ? fixtureBeamFrame.msec : 0.0);
	if (!live)
		return;
	for (const auto &report : fixtureBeams.reports)
		ri.Printf(PRINT_ALL, "Fixture model %s entity=%d record=%s candidate=%s gpu=%s\n",
			report.id.c_str(), report.entity, report.reason,
			report.frame == fixtureReportFrame ? report.candidate : "not considered",
			report.frame == fixtureReportFrame ? report.gpu : "-");
	if (fixtureBeamFrame.mix)
	{
		ri.Printf(PRINT_ALL, "Fixture beam mix=1 attached=%d local=%d budget=%d allInputsOff=%d\n",
			fixtureBeamFrame.merged, fixtureBeamFrame.local, fixtureBeamFrame.budget, fixtureBeamFrame.noChannel);
		for (size_t index = 0; index < fixtureBeams.entries.size(); ++index)
		{
			const auto &beam = fixtureBeams.entries[index];
			const auto &decision = fixtureDecisions[index];
			ri.Printf(PRINT_ALL, "Fixture beam result %s gpu=%d light=%s shape=%s rank=%d fade=%.3f reason=%s\n",
				fixtureBeams.scene->sources[beam.source].id.c_str(), decision.gpu, decision.owner,
				decision.rank ? "27K9" : "none", decision.rank, decision.fade, decision.reason);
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
