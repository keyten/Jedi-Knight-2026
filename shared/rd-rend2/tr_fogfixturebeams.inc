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
			{
				fixtureBeams.entries.clear();
				fixtureBeams.bySource.clear();
			}
		}
		ri.Printf(PRINT_ALL, "Fixture beams %s: %s (%d eligible)\n", path.c_str(),
			fixtureBeams.status, int(fixtureBeams.entries.size()));
	}
	fixtureBeamFrame.status = fixtureBeams.status;
	fixtureBeamFrame.eligible = int(fixtureBeams.entries.size());
	return fixtureBeams.entries.empty() ? nullptr : &fixtureBeams;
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
			if (decision) decision->reason = "no shadow";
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
			return;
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
		if (sceneEnabled) continue;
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
		// Keep the already selected 27F record if it lights the same source.
		const int accent = accents && size_t(beam.source) < accents->bySource.size() ?
			accents->bySource[beam.source] : -1;
		if (!fixtureBeamFrame.mix && accent >= 0 && fogLibraryReports[accent].stamp == fogLibraryStamp &&
			fogLibraryReports[accent].gpu >= 0 &&
			!strcmp(fogLibraryReports[accent].reason, "uploaded"))
		{
			++fixtureBeamFrame.duplicates;
			continue;
		}
		auto &tag = data[candidate.light * FROXEL_LIGHT_TEXELS + 3][3];
		const float strength = beam.strength * fixtureBeamScale->value * candidate.fade;
		const bool accentRecord = tag < -4000.f;
		const float density = fixtureBeamFrame.mix && (accentRecord || candidate.localLight) ? 0.f :
			Q_min(.0001f, beam.density * fixtureBeamScale->value * candidate.fade);
		if (!(strength > 0.f || density > 0.f))
			continue;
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
