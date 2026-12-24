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
	FixtureBeamShape shape;
	float start, reach, strength, edge, spread, density;
	bool approved;
};

struct FixtureBeams
{
	LightScene::View scene;
	std::vector<FixtureBeam> entries;
	std::vector<int> bySource;
	const char *status = "not loaded";
};

struct FixtureBeamCandidate
{
	const FixtureBeam *beam;
	int light;
	float score, fade;
	vec3_t center;
	float radius;
};

static cvar_t *fixtureBeamsMode, *fixtureBeamScale;
static FixtureBeams fixtureBeams;
static struct
{
	FixtureBeamCandidate candidates[FixtureBeamLimit];
	int count, matched, shadowRejected, outside, duplicates, uploaded, dust, dustBounds, eligible;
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
	R_CvarRange(fixtureBeamsMode, 0, 2, qtrue);
	R_CvarRange(fixtureBeamScale, 0, 4, qfalse);
}

void FixtureBeamShutdown()
{
	fixtureBeams = {};
	fixtureBeamFrame = {};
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
		if (!id || !shape || !family || !yyjson_is_uint(surface) || !yyjson_is_int(shell) ||
			!yyjson_is_bool(approved) || yyjson_get_uint(surface) >= unsigned(tr.world->numWorldSurfaces))
			return false;
		const auto found = scene.byId.find(id);
		if (found == scene.byId.end() || library.bySource[found->second] != -1)
			return false;
		const auto &source = scene.sources[found->second];
		FixtureBeam beam{};
		beam.source = int(found->second);
		beam.surface = int(yyjson_get_uint(surface));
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
			return false;
		beam.spread = beam.shape == FixturePanel || beam.shape == FixtureCurtain ? 0.105f : 0.f;
		if (!FixtureBeamNumber(item, "startWorld", 0.f, 32.f, beam.start) ||
			!FixtureBeamNumber(item, "reachWorld", 12.f, Q_min(256.f, source.rangeWorld), beam.reach) ||
			!FixtureBeamNumber(item, "strength", 0.f, 3.f, beam.strength) ||
			!FixtureBeamNumber(item, "edgeWorld", 1.f, 32.f, beam.edge) ||
			(yyjson_obj_get(item, "spread") && !FixtureBeamNumber(item, "spread", 0.f, 0.5f, beam.spread)) ||
			(yyjson_obj_get(item, "density") && !FixtureBeamNumber(item, "density", 0.f, .0001f, beam.density)) ||
			beam.start + beam.edge >= beam.reach || source.origin.surface != beam.surface ||
			source.origin.shader != family)
			return false;

		// A library entry attests the physical fixture-to-shell relationship.
		// Model and moving emitters need a verified instance binding first.
		library.bySource[beam.source] = -2;
		const auto &origin = source.origin;
		const auto *shader = tr.world->surfaces[beam.surface].shader;
		if (yyjson_get_sint(shell) != -1 || origin.kind != "shader" ||
			!origin.model.empty() || !origin.effect.empty() || origin.fxEntity >= 0 ||
			!source.fxBounceEntities.empty() || source.fogProxy || !source.channels[LightScene::Fog] ||
			!source.channels[LightScene::Shadows] || source.fogScale <= 0 ||
			!shader || Q_stricmp(shader->name, family) ||
			R_FogAtmosphereBspGroup(tr.world, beam.surface) ||
			R_FogBeamUniqueSurface(tr.world, beam.surface) ||
			BeamBspLens(scene.world, beam.surface - 1, source) ||
			BeamBspLens(scene.world, beam.surface + 1, source))
			continue;
		// The experimental selection is opt-in per fixture family in the
		// verified library. A source omitted from it never reaches this path.
		library.bySource[beam.source] = int(library.entries.size());
		library.entries.push_back(beam);
	}
	return true;
}

const FixtureBeams *FixtureBeamsForView(const viewParms_t *view, const trRefdef_t *refdef)
{
	if (!fixtureBeamsMode->integer || !(fixtureBeamScale->value > 0.f) ||
		view->isPortal || view->isSkyPortal || (refdef->rdflags & RDF_NOWORLDMODEL) ||
		!tr.world || !r_lightSceneFog->integer || !R_LocalSceneRequested())
		return nullptr;
	fixtureBeamFrame.status = "no LightScene";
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
				fixtureBeams.entries.clear();
		}
		ri.Printf(PRINT_ALL, "Fixture beams %s: %s (%d eligible)\n", path.c_str(),
			fixtureBeams.status, int(fixtureBeams.entries.size()));
	}
	fixtureBeamFrame.status = fixtureBeams.status;
	fixtureBeamFrame.eligible = int(fixtureBeams.entries.size());
	return fixtureBeams.entries.empty() ? nullptr : &fixtureBeams;
}

void FixtureBeamConsider(const FixtureBeams &library, const dlight_t &light, const viewParms_t *view,
	bool fogShadows, int shadowLayer, float score, int lightIndex)
{
	const auto *source = R_LocalFogSource(library.scene, light);
	if (!source || !(light.localFogScale > 0.f))
		return;
	const int index = library.bySource[source - library.scene->sources.data()];
	if (index < 0)
		return;
	const auto &beam = library.entries[index];
	if (!beam.approved && fixtureBeamsMode->integer != 2)
		return;
	const auto start = std::chrono::steady_clock::now();
	++fixtureBeamFrame.matched;
	const auto select = [&] {
		if (!fogShadows || light.noShadow || shadowLayer < 0 ||
			(light.areaType == DLIGHT_RECT ? !tr.ltcShadowArrayImage : !tr.pointShadowArrayImage))
		{
			++fixtureBeamFrame.shadowRejected;
			return;
		}
		const float halfReach = beam.reach * .5f;
		const float spread = beam.reach * beam.spread;
		const float radius = beam.shape == FixtureSpot ? light.radius + halfReach :
			beam.shape == FixtureTube ? beam.reach + light.halfWidth :
			hypotf(halfReach, hypotf(light.halfWidth + spread, light.halfHeight + spread));
		const vec3_t center = {light.origin[0] + source->direction.x * beam.reach * .5f,
			light.origin[1] + source->direction.y * beam.reach * .5f,
			light.origin[2] + source->direction.z * beam.reach * .5f};
		for (int p = 0; p < 4; ++p)
			if (DotProduct(center, view->frustum[p].normal) + radius < view->frustum[p].dist)
			{
				++fixtureBeamFrame.outside;
				return;
			}
		const float distance = sqrtf(DistanceSquared(center, view->ori.origin));
		const float farDepth = s_vf.farZ;
		const float fade = Com_Clamp(0.f, 1.f, (farDepth - distance + radius) / Q_max(radius, .18f * farDepth));
		if (fade <= 0.f)
		{
			++fixtureBeamFrame.outside;
			return;
		}
		const float priority = score * fade * Q_min(1.f, radius * radius / Q_max(1.f, distance * distance));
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
			return;
		fixtureBeamFrame.count = Q_min(FixtureBeamLimit, fixtureBeamFrame.count + 1);
		for (int j = fixtureBeamFrame.count - 1; j > slot; --j)
			fixtureBeamFrame.candidates[j] = fixtureBeamFrame.candidates[j - 1];
		fixtureBeamFrame.candidates[slot] = {&beam, lightIndex, priority,
			fade * fade * (3.f - 2.f * fade), {center[0], center[1], center[2]}, radius};
	};
	select();
	fixtureBeamFrame.msec += std::chrono::duration<double, std::milli>(
		std::chrono::steady_clock::now() - start).count();
}

int FixtureBeamPack(vec4_t *data, int offset, const FixtureBeams *fixtures,
	const LightScene::FogAccentLibrary *accents)
{
	const auto start = std::chrono::steady_clock::now();
	unsigned hash = 0;
	vec3_t lo, hi;
	ClearBounds(lo, hi);
	for (int i = 0; i < fixtureBeamFrame.count; ++i)
	{
		const auto &candidate = fixtureBeamFrame.candidates[i];
		const auto &beam = *candidate.beam;
		// Keep the already selected 27F record if it lights the same source.
		const int accent = accents && size_t(beam.source) < accents->bySource.size() ?
			accents->bySource[beam.source] : -1;
		if (accent >= 0 && fogLibraryReports[accent].stamp == fogLibraryStamp &&
			fogLibraryReports[accent].gpu >= 0 &&
			!strcmp(fogLibraryReports[accent].reason, "uploaded"))
		{
			++fixtureBeamFrame.duplicates;
			continue;
		}
		auto &tag = data[candidate.light * FROXEL_LIGHT_TEXELS + 3][3];
		const float strength = beam.strength * fixtureBeamScale->value * candidate.fade;
		const float density = Q_min(.0001f, beam.density * fixtureBeamScale->value * candidate.fade);
		if (!(strength > 0.f || density > 0.f))
			continue;
		VectorSet4(data[offset], tag, float(beam.shape), beam.start, beam.reach);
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
		hash ^= unsigned(beam.source + 1) * 2654435761u;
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
			unsigned(fixtureBeamScale->modificationCount)) * 16777619u;
	fixtureBeamFrame.msec += std::chrono::duration<double, std::milli>(
		std::chrono::steady_clock::now() - start).count();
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
