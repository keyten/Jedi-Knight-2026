/*
 * SP map atmosphere. Included by tr_fogvolume.cpp to share the volume
 * conversion, limits and debug state with the existing local media.
 */

static bool FogIdValid(const char *s)
{
	if (!*s || strlen(s) >= sizeof(FogAtmosphereZone::id))
		return false;
	for (; *s; ++s)
		if (!(*s >= 'a' && *s <= 'z') && !(*s >= '0' && *s <= '9') && *s != '-' && *s != '_')
			return false;
	return true;
}

static void FogMapPath(const world_t &world, char (&path)[MAX_QPATH])
{
	Com_sprintf(path, sizeof(path), "lighting/atmosphere/%s.json", world.baseName);
}

static void FogRequire(bool valid, const char *field)
{
	if (!valid)
		throw std::runtime_error(field);
}

static bool FogNumber(const char *text, float lo, float hi, double &value)
{
	char *end;
	const double parsed = strtod(text, &end);
	if (end == text || *end || !(parsed >= lo && parsed <= hi))
		return false;
	value = parsed;
	return true;
}

static bool FogNumber(const char *text, float lo, float hi, float &value)
{
	double parsed;
	if (!FogNumber(text, lo, hi, parsed))
		return false;
	value = float(parsed);
	return true;
}

class FogJson
{
	const char *end;

public:
	explicit FogJson(const char *limit) : end(limit) {}

	const char *field(const char *obj, const char *key) const
	{
		return JSON_ObjectGetNamedValue(obj, end, key);
	}

	void object(const char *obj, const char *key) const
	{
		FogRequire(obj && JSON_ValueGetType(obj, end) == JSONTYPE_OBJECT, key);
	}

	template <size_t N>
	bool string(const char *obj, const char *key, char (&out)[N]) const
	{
		const char *v = field(obj, key);
		if (!v) return false;
		FogRequire(JSON_ValueGetType(v, end) == JSONTYPE_STRING &&
			JSON_ValueGetString(v, end, out, N) < N, key);
		return true;
	}

	double number(const char *v, const char *key, float lo, float hi) const
	{
		char text[64];
		double result;
		FogRequire(v && JSON_ValueGetType(v, end) == JSONTYPE_VALUE &&
			JSON_ValueGetString(v, end, text, sizeof(text)) < sizeof(text) &&
			FogNumber(text, lo, hi, result), key);
		return result;
	}

	bool scalar(const char *obj, const char *key, float lo, float hi, float &result) const
	{
		const char *v = field(obj, key);
		if (!v) return false;
		result = number(v, key, lo, hi);
		return true;
	}

	template <size_t N>
	bool vector(const char *obj, const char *key, float lo, float hi, float (&out)[N]) const
	{
		const char *v = field(obj, key);
		if (!v) return false;
		const char *items[N];
		FogRequire(JSON_ValueGetType(v, end) == JSONTYPE_ARRAY &&
			JSON_ArrayGetIndex(v, end, nullptr, 0) == N &&
			JSON_ArrayGetIndex(v, end, items, N) == N, key);
		for (size_t i = 0; i < N; ++i)
			out[i] = number(items[i], key, lo, hi);
		return true;
	}

	std::vector<const char *> array(const char *obj, const char *key, int limit, bool objects = true) const
	{
		const char *v = field(obj, key);
		if (!v) return {};
		FogRequire(JSON_ValueGetType(v, end) == JSONTYPE_ARRAY, key);
		const auto size = JSON_ArrayGetIndex(v, end, nullptr, 0);
		FogRequire(size <= unsigned(limit), key);
		std::vector<const char *> items(size);
		JSON_ArrayGetIndex(v, end, items.data(), size);
		if (objects)
			for (const char *item : items) object(item, key);
		return items;
	}
};

static void FogReadShape(const FogJson &json, const char *obj, FogAtmosphereZone &zone)
{
	auto &v = zone.volume;
	char shape[16];
	if (json.string(obj, "Shape", shape))
	{
		FogRequire(!strcmp(shape, "box") || !strcmp(shape, "ellipsoid") || !strcmp(shape, "sphere"), "Shape");
		v.shape = !strcmp(shape, "box") ? FOGVOLUME_BOX : FOGVOLUME_ELLIPSOID;
	}
	json.vector(obj, "Origin", -131072.0f, 131072.0f, v.origin);
	const bool size = json.vector(obj, "Size", 1.0f, 32768.0f, v.extents);
	float radius;
	if (json.scalar(obj, "Radius", 1.0f, 32768.0f, radius))
	{
		FogRequire(!size && v.shape != FOGVOLUME_BOX, "Radius");
		VectorSet(v.extents, radius, radius, radius);
	}
	if (json.vector(obj, "Angles", -360.0f, 360.0f, zone.angles))
		AnglesToAxis(zone.angles, v.axis);
	json.scalar(obj, "Softness", 0.0f, 1.0f, v.softness);
}

// Appearance keys are the existing FogVolumes keys. Class-specific
// coefficients are resolved field by field, first profile then zone.
static void FogReadAppearance(const FogJson &json, const char *obj, FogAtmosphereZone &zone)
{
	auto &v = zone.volume;
	if (zone.grade)
	{
		json.scalar(obj, "densityScale", 0.0f, 8.0f, zone.density);
		json.scalar(obj, "scatterScale", 0.0f, 8.0f, zone.scatter);
		json.vector(obj, "tint", 0.0f, 8.0f, zone.tint);
		if (json.scalar(obj, "g", -0.9f, 0.9f, v.anisotropy))
			v.flags |= FOGVOLUME_ANISOTROPY;
		return;
	}

	json.scalar(obj, "Opaque", 0.0f, 1000000.0f, v.depthForOpaque);
	json.vector(obj, "Color", 0.0f, 1.0f, v.color);
	float noise;
	if (json.scalar(obj, "Noise", 0.0f, 1.0f, noise))
	{
		FogRequire(noise == 0.0f || noise == 1.0f, "Noise");
		v.flags = (v.flags & ~FOGVOLUME_NOISE) | (noise > 0.0f ? FOGVOLUME_NOISE : 0);
	}
	json.vector(obj, "Emissive", 0.0f, 65536.0f, v.emissive);
	json.scalar(obj, "EmissiveDensity", 0.0f, 16.0f, v.emissiveDensity);
	if (json.scalar(obj, "Anisotropy", -0.9f, 0.9f, v.anisotropy))
		v.flags |= FOGVOLUME_ANISOTROPY;
	if (json.vector(obj, "Extinction", 0.0f, 16.0f, v.extinctionColor))
		v.flags |= FOGVOLUME_EXTINCTION;
}

static int FogReadShaft(const FogJson &json, const char *obj, FogAtmosphereZone &zone)
{
	const char *shaft = json.field(obj, "Shaft");
	if (!shaft) return 0;
	json.object(shaft, "Shaft");
	FogRequire(!zone.grade && zone.legacyIndex < 0 && zone.volume.shape == FOGVOLUME_BOX &&
		json.field(obj, "Size") && VectorCompare(zone.angles, vec3_origin) && zone.volume.depthForOpaque == 0.0f &&
		!(zone.volume.flags & FOGVOLUME_NOISE) && R_FogVolumeEmitsAlone(&zone.volume),
		"Shaft needs an axis-aligned bound and emission only");

	auto &data = zone.shaft;
	json.scalar(shaft, "edgeWidth", 0.25f, 64.0f, data.edgeWidth);
	data.baseGain = 1.0f;
	if (json.scalar(shaft, "baseGain", 1.0f, 16.0f, data.baseGain))
		FogRequire(data.edgeWidth > 0.0f, "Shaft baseGain requires edgeWidth");
	FogRequire(json.vector(shaft, "gradient", -131072.0f, 131072.0f, data.gradient), "Shaft gradient");
	const auto planes = json.array(shaft, "planes", MAX_FOG_SHAFT_PLANES);
	FogRequire(planes.size() >= 4, "Shaft planes");
	for (const char *plane : planes)
	{
		auto &p = data.planes[data.count++];
		FogRequire(json.vector(plane, "p", -131072.0f, 131072.0f, p) &&
			fabsf(DotProduct(p, p) - 1.0f) < 0.002f, "Shaft unit plane");
	}
	return data.count + 1;
}

static void FogCheckAdd(const FogAtmosphereZone &zone)
{
	const auto &v = zone.volume;
	FogRequire(zone.grade || v.depthForOpaque > 0.0f || R_FogVolumeEmitsAlone(&v),
		"add needs positive Opaque or explicit emission");
}

static std::vector<int> FogReadBspShaftSurfaces(const FogJson &json, const char *obj,
	FogShaftGroup &group, const world_t *world)
{
	FogRequire(json.string(obj, "material", group.material) && group.material[0], "material");
	std::vector<int> indices;
	for (const char *item : json.array(obj, "surfaces", 1024, false))
	{
		const auto &model = world->bmodels[group.inlineModel];
		const int first = group.inlineModel ? model.firstSurface : 0;
		const int count = group.inlineModel ? model.numSurfaces : world->numWorldSurfaces;
		const double value = json.number(item, "surface", first, first + count - 1);
		FogRequire(floor(value) == value, "surface index");
		const auto &surface = world->surfaces[int(value)];
		FogRequire(surface.shader && surface.data && *surface.data == (group.patch ? SF_GRID : SF_FACE) &&
			!Q_stricmp(surface.shader->name, group.material) && surface.shader->sort > SS_OPAQUE,
			"surface material or type");
		indices.push_back(int(value));
	}
	std::sort(indices.begin(), indices.end());
	FogRequire(!indices.empty() && std::adjacent_find(indices.begin(), indices.end()) == indices.end(),
		"empty surface list or duplicate surface");
	return indices;
}

void R_LoadFogAtmosphere(world_t *world, const char *knownHash)
{
	// The main world can reuse its address across map loads.
	s_fv.numPrevious = 0;
	s_fogMaskInput.valid = false;
	fogBoundsId[0] = '\0';
	std::fill_n(fogShaftFrame, MAX_FOG_SHAFT_GROUPS + 1, FogShaftFrame{});
	std::fill_n(fogPreviousShaftPose, MAX_FOG_SHAFT_GROUPS + 1, FogShaftPose{});
	char path[MAX_QPATH];
	FogMapPath(*world, path);
	void *buffer = nullptr;
	const long len = ri.FS_ReadFile(path, &buffer);
	if (!buffer) return;

	try
	{
		FogRequire(len > 0 && len <= 512 * 1024, "file size");
		const char *root = static_cast<const char *>(buffer);
		const FogJson json(root + len);
		json.object(root, "root");
		const double version = json.number(json.field(root, "version"), "version", 1, 3);
		FogRequire(version == 1 || version == 2 || version == 3, "version");
		FogRequire(version >= 3 || len <= 256 * 1024, "file size");
		char map[MAX_QPATH];
		FogRequire(json.string(root, "map", map) && !strcmp(map, world->baseName), "map mismatch");
		FogAtmosphere parsed = {};
		parsed.version = int(version);
		FogRequire(json.string(root, "bspSha256", parsed.bspHash) && strlen(parsed.bspHash) == 64, "bspSha256");
		if (*knownHash)
			FogRequire(!strcmp(parsed.bspHash, knownHash), "BSP hash mismatch");
		else
		{
			const auto bsp = R_LightSceneReadBsp(world->name);
			FogRequire(parsed.bspHash == LightScene::BspHash(bsp.data(), long(bsp.size())), "BSP hash mismatch");
		}
		if (const char *height = json.field(root, "HeightFog"))
		{
			json.object(height, "HeightFog");
			const char *keys[] = { "base", "opaqueDistance", "falloff", "top" };
			const float lo[] = { -1e20f, 0.0f, 1.0f, 0.0f }, hi[] = { 1e20f, 1000000.0f, 65536.0f, 65536.0f };
			for (int i = 0; i < 4; ++i)
				if (json.scalar(height, keys[i], lo[i], hi[i], parsed.height[i]))
					parsed.heightMask |= 1 << i;
		}

		struct Profile { char id[48]; const char *data; };
		std::vector<Profile> profiles;
		for (const char *obj : json.array(root, "profiles", MAX_ATMOSPHERE_ZONES))
		{
			Profile profile = {};
			FogRequire(json.string(obj, "id", profile.id) && FogIdValid(profile.id), "profile id");
			for (const auto &other : profiles)
				FogRequire(strcmp(other.id, profile.id) != 0, "duplicate profile id");
			profile.data = obj;
			profiles.push_back(profile);
		}

		std::vector<std::vector<int>> groupSurfaces;
		std::vector<FogShaftGroup> groups;
		std::vector<int> surfaceGroups(world->numsurfaces);
		const auto *legacyGroup = json.field(root, "BspShafts");
		const auto *newGroups = json.field(root, "BspShaftGroups");
		FogRequire(!(version == 1 ? newGroups : legacyGroup), "BSP shaft groups require version 2");
		auto readGroup = [&](const char *obj, const char *legacyId) {
			FogShaftGroup group{};
			if (legacyId)
				Q_strncpyz(group.id, legacyId, sizeof(group.id));
			else
				FogRequire(json.string(obj, "id", group.id) && FogIdValid(group.id), "BspShaftGroups id");

			try
			{
				char surfaceType[16];
				if (json.field(obj, "surfaceType"))
				{
					FogRequire(version >= 3 && json.string(obj, "surfaceType", surfaceType) &&
						!strcmp(surfaceType, "grid"), "surfaceType requires a version 3 grid binding");
					group.patch = true;
				}
				if (const char *field = json.field(obj, "inlineModel"))
				{
					const double index = json.number(field, "inlineModel", 1, world->numBModels - 1);
					FogRequire(version >= 3 && floor(index) == index, "inlineModel requires a version 3 BSP submodel index");
					group.inlineModel = int(index);
				}
				auto indices = FogReadBspShaftSurfaces(json, obj, group, world);
				for (const auto &other : groups)
					FogRequire(strcmp(other.id, group.id) != 0, "duplicate group id");
				for (int index : indices)
				{
					FogRequire(!surfaceGroups[index], "surface shared by groups");
					surfaceGroups[index] = int(groups.size()) + 1;
				}
				groups.push_back(group);
				groupSurfaces.push_back(std::move(indices));
			}
			catch (const std::exception &e)
			{
				throw std::runtime_error(std::string("BSP shaft group ") + group.id + ": " + e.what());
			}
		};
		if (legacyGroup)
		{
			json.object(legacyGroup, "BspShafts");
			readGroup(legacyGroup, "legacy");
		}
		if (newGroups)
			for (const char *obj : json.array(root, "BspShaftGroups", version >= 3 ? MAX_FOG_SHAFT_GROUPS : 8))
				readGroup(obj, nullptr);

		parsed.shaftGroupCount = int(groups.size());
		std::vector<FogAtmosphereZone> zones;
		int shaftVectors = 0, ordinaryZones = 0;
		for (const char *obj : json.array(root, "zones", version >= 3 ? MAX_AUTHORED_SHAFT_ZONES : MAX_ATMOSPHERE_ZONES))
		{
			FogAtmosphereZone zone = {};
			FogRequire(json.string(obj, "id", zone.id) && FogIdValid(zone.id), "zone id");
			char action[12];
			FogRequire(json.string(obj, "action", action) &&
				(!strcmp(action, "add") || !strcmp(action, "grade")), "action");
			zone.grade = !strcmp(action, "grade");
			zone.legacyIndex = -1;
			zone.density = zone.scatter = 1.0f;
			VectorSet(zone.tint, 1.0f, 1.0f, 1.0f);
			float legacy;
			if (json.scalar(obj, "legacyIndex", 0, MAX_REF_FOG_VOLUMES - 1, legacy))
			{
				FogRequire(!zone.grade && floorf(legacy) == legacy && legacy < world->numFogVolumes, "legacyIndex");
				zone.legacyIndex = int(legacy);
				FogRequire(!parsed.replaces[zone.legacyIndex], "duplicate legacyIndex");
				parsed.replaces[zone.legacyIndex] = true;
				zone.volume = world->fogVolumes[zone.legacyIndex];
				vectoangles(zone.volume.axis[0], zone.angles);
				vec3_t basis[3];
				AnglesToAxis(zone.angles, basis);
				zone.angles[2] = RAD2DEG(atan2f(DotProduct(zone.volume.axis[1], basis[2]),
					DotProduct(zone.volume.axis[1], basis[1])));
			}
			else
			{
				auto &v = zone.volume;
				v.shape = FOGVOLUME_ELLIPSOID;
				v.depthForOpaque = zone.grade ? 0.0f : FOGVOLUME_DEFAULT_OPAQUE;
				v.softness = FOGVOLUME_DEFAULT_SOFTNESS;
				VectorSet(v.extents, 64.0f, 64.0f, 64.0f);
				VectorCopy(fogVolumeDefaultColor, v.color);
				AxisClear(v.axis);
				FogRequire(json.field(obj, "Origin") != nullptr, "Origin");
			}
			char profileId[48];
			const char *profile = nullptr;
			if (json.string(obj, "profile", profileId))
			{
				for (const auto &p : profiles)
					if (!strcmp(profileId, p.id)) profile = p.data;
				FogRequire(profile != nullptr, "unknown profile");
				FogReadAppearance(json, profile, zone);
				json.scalar(profile, "Softness", 0.0f, 1.0f, zone.volume.softness);
			}
			if (zone.grade)
			{
				char layer[20] = "";
				if (profile) json.string(profile, "layer", layer);
				json.string(obj, "layer", layer);
				FogRequire(!strcmp(layer, "height"), "grade needs layer height");
				float priority;
				if (json.scalar(obj, "priority", -32768, 32767, priority))
				{
					FogRequire(floorf(priority) == priority, "priority");
					zone.priority = int(priority);
				}
			}
			FogReadShape(json, obj, zone);
			FogReadAppearance(json, obj, zone);
			FogCheckAdd(zone);
			shaftVectors += FogReadShaft(json, obj, zone);
			FogRequire(version >= 2 || shaftVectors <= MAX_FOG_SHAFT_VECTORS, "Shaft vector budget");
			char groupId[48];
			if (json.string(obj, "shaftGroup", groupId))
			{
				FogRequire(version >= 2 && zone.shaft.count, "shaftGroup requires a version 2 or 3 Shaft");
				for (int i = 0; i < parsed.shaftGroupCount; ++i)
					if (!strcmp(groupId, groups[i].id))
						zone.shaft.group = i + 1;
				FogRequire(zone.shaft.group != 0, "unknown shaftGroup");
			}
			else if (legacyGroup && zone.shaft.count)
				zone.shaft.group = 1;
			if (zone.shaft.group)
				++groups[zone.shaft.group - 1].hullCount;
			else
				FogRequire(++ordinaryZones <= MAX_ATMOSPHERE_ZONES, "ordinary zone limit");

			unsigned key = 2166136261u;
			for (const char *s = zone.id; *s; ++s) key = (key ^ byte(*s)) * 16777619u;
			zone.volume.id = int(FOGVOLUME_ID_ATMOSPHERE | (key & 0x0fffffffu));
			for (const auto &other : zones)
				FogRequire(zone.volume.id != other.volume.id, "duplicate or colliding zone id");
			zones.push_back(zone);
		}
		for (int i = 0; i < parsed.shaftGroupCount; ++i)
		{
			const auto &group = groups[i];
			FogRequire(group.hullCount > 0, va("BSP shaft group %s has no zones", group.id));
		}
		for (int i = 0; i < parsed.shaftGroupCount; ++i)
		{
			auto &group = groups[i];
			const auto &indices = groupSurfaces[i];
			group.surfaceCount = int(indices.size());
			int *surfaces = static_cast<int *>(Hunk_Alloc(indices.size() * sizeof(int), h_low));
			std::copy(indices.begin(), indices.end(), surfaces);
			group.surfaces = surfaces;
			// Keep both the original identity and any identity produced by leaf merging.
			group.draws = static_cast<const surfaceType_t **>(
				Hunk_Alloc(indices.size() * sizeof(*group.draws), h_low));
		}
		if (!groups.empty())
		{
			parsed.shaftGroups = static_cast<FogShaftGroup *>(Hunk_Alloc(groups.size() * sizeof(FogShaftGroup), h_low));
			std::copy(groups.begin(), groups.end(), parsed.shaftGroups);
			parsed.surfaceGroups = static_cast<int *>(Hunk_Alloc(surfaceGroups.size() * sizeof(int), h_low));
			std::copy(surfaceGroups.begin(), surfaceGroups.end(), parsed.surfaceGroups);
		}
		parsed.count = int(zones.size());
		if (parsed.count)
		{
			parsed.zones = static_cast<FogAtmosphereZone *>(Hunk_Alloc(parsed.count * sizeof(FogAtmosphereZone), h_low));
			std::copy(zones.begin(), zones.end(), parsed.zones);
		}
		world->fogAtmosphere = static_cast<FogAtmosphere *>(Hunk_Alloc(sizeof(FogAtmosphere), h_low));
		*world->fogAtmosphere = parsed;
		ri.Printf(PRINT_ALL, "%s: %d atmosphere zones (BSP verified)\n", path, parsed.count);
	}
	catch (const std::exception &e)
	{
		ri.Printf(PRINT_WARNING, "%s: ignored atmosphere file (%s)\n", path, e.what());
	}
	ri.FS_FreeFile(buffer);
}

int R_FogAtmosphereBspGroup(const world_t *world, int index)
{
	const auto *map = world->fogAtmosphere;
	return map && map->surfaceGroups && index >= 0 && index < world->numWorldSurfaces
		? map->surfaceGroups[index] : 0;
}

void R_FogAtmosphereAddMergedShaftSurface(world_t *world, int source, const surfaceType_t *surface)
{
	if (const int index = R_FogAtmosphereBspGroup(world, source))
	{
		auto &group = world->fogAtmosphere->shaftGroups[index - 1];
		group.draws[group.drawCount++] = surface;
	}
}

void R_FogAtmosphereFinalizeShaftSurfaces(world_t *world)
{
	auto *map = world->fogAtmosphere;
	if (!map || !map->shaftGroupCount) return;
	int count = 0;
	for (int i = 0; i < map->shaftGroupCount; ++i)
		count += map->shaftGroups[i].drawCount + map->shaftGroups[i].surfaceCount;
	map->shaftDraws = static_cast<FogShaftDraw *>(Hunk_Alloc(count * sizeof(FogShaftDraw), h_low));
	for (int i = 0; i < map->shaftGroupCount; ++i)
	{
		auto &group = map->shaftGroups[i];
		for (int j = 0; j < group.drawCount; ++j)
			map->shaftDraws[map->shaftDrawCount++] = {group.draws[j], i};
		for (int j = 0; j < group.surfaceCount; ++j)
			map->shaftDraws[map->shaftDrawCount++] = {world->surfaces[group.surfaces[j]].data, i};
	}
	std::sort(map->shaftDraws, map->shaftDraws + map->shaftDrawCount,
		[](const FogShaftDraw &a, const FogShaftDraw &b) {
			return std::less<const surfaceType_t *>()(a.surface, b.surface);
		});
}

bool R_FogAtmosphereIsShaftSurface(const surfaceType_t *surface, const shader_t *shader, int entity, const FogShaftGroups &admitted)
{
	const auto *map = R_ActiveFogAtmosphere();
	if (!map || !map->shaftDrawCount)
		return false;
	const FogShaftDraw *begin = map->shaftDraws;
	const auto *end = begin + map->shaftDrawCount;
	const auto *draw = std::lower_bound(begin, end, surface,
		[](const FogShaftDraw &entry, const surfaceType_t *key) {
			return std::less<const surfaceType_t *>()(entry.surface, key);
		});
	return draw != end && draw->surface == surface && admitted.test(draw->group) &&
		fogShaftFrame[draw->group + 1].entity == entity &&
		!Q_stricmp(shader->name, map->shaftGroups[draw->group].material);
}

bool R_FogAtmosphereHeightSetting(int component, float *value, const char **source)
{
	if (const auto *map = R_ActiveFogAtmosphere())
		if (map->heightMask & (1 << component))
		{
			*value = map->height[component];
			if (source) *source = "atmosphere PK3";
			return true;
		}
	if (R_FogMapMode() != 2 && tr.world && (tr.world->heightFogSettingsMask & (1 << component)))
	{
		*value = tr.world->heightFogSettings[component];
		if (source) *source = "env.json";
		return true;
	}
	return false;
}

unsigned R_FogAtmosphereHistory(unsigned key)
{
	if (const auto *map = R_ActiveFogAtmosphere())
	{
		const float controls[] = {R_FogArtGain(fogArtDensity), R_FogArtGain(fogArtScatter)};
		key = (key ^ (0x27f00u + map->revision)) * 16777619u;
		for (float value : controls)
		{
			unsigned bits;
			memcpy(&bits, &value, sizeof(bits));
			key = (key ^ bits) * 16777619u;
		}
	}
	else if (R_FogMapMode() == 2 && tr.world && (tr.world->heightFogSettingsMask || tr.world->numFogVolumes))
		key = (key ^ 0x27f02u) * 16777619u;
	return key;
}

static float FogZoneCoverage(const fogVolumeEval_t &eval, const vec3_t point)
{
	if (const auto *shaft = eval.shaft)
	{
		float distance = 12.0f;
		for (int i = 0; i < shaft->count; ++i)
			distance = MIN(distance, DotProduct(shaft->planes[i], point) + shaft->planes[i][3]);
		const float t = Com_Clamp(0.0f, 1.0f, distance / 12.0f);
		const float ramp = Com_Clamp(0.0f, 1.0f, DotProduct(shaft->gradient, point) + shaft->gradient[3]);
		return t * t * (3.0f - 2.0f * t) * (1.0f - 0.8f * ramp);
	}
	vec3_t q;
	for (int i = 0; i < 3; ++i) q[i] = DotProduct(eval.rows[i], point) + eval.rows[i][3];
	auto edge = [&](float radius) {
		const float t = Com_Clamp(0.0f, 1.0f, (radius - eval.inner) * eval.invWidth);
		return 1.0f - t * t * (3.0f - 2.0f * t);
	};
	return eval.shape == FOGVOLUME_BOX ? edge(fabsf(q[0])) * edge(fabsf(q[1])) * edge(fabsf(q[2])) :
		edge(VectorLength(q));
}

void R_FogAtmosphereStatus()
{
	if (!tr.world)
	{
		ri.Printf(PRINT_ALL, "Fog atmosphere: mode=%d no world\n", R_FogMapMode());
		return;
	}

	char path[MAX_QPATH];
	FogMapPath(*tr.world, path);
	const auto *map = R_ActiveFogAtmosphere();
	ri.Printf(PRINT_ALL, "Fog atmosphere: map=%s file=%s data=%s mode=%d zones=%d artDensity=%g artScatter=%g\n",
		tr.world->baseName, path, tr.world->fogAtmosphere ? "verified" : "absent-or-invalid", R_FogMapMode(),
		map ? map->count : 0, R_FogArtGain(fogArtDensity), R_FogArtGain(fogArtScatter));
	if (!map) return;
	const auto &admitted = RB_FogAtmosphereShaftsAdmitted();
	const char *reasons[] = { "no froxel build", "replacement disabled", "view or debug mode",
		"missing or disabled emission", "outside working range", "outside view", "volume slots",
		"shaft vector budget", "cluster upload unavailable", "ready", "entity missing or ambiguous", "material remapped" };
	for (int i = 0; i < map->shaftGroupCount; ++i)
	{
		const auto &group = map->shaftGroups[i];
		const auto &frame = fogShaftFrame[i + 1];
		const bool ready = admitted.test(i);
		const auto reason = (!fogReplaceBspBeams->integer || !R_FogLocalLightsEnabled()) ? FogShaftAdmission::Disabled :
			!ready && (frame.reason == FogShaftAdmission::Ready || frame.reason == FogShaftAdmission::Disabled ||
				backEndData->realFrameNumber - s_fv.statFrame > 1) ? FogShaftAdmission::Unchecked : frame.reason;
		ri.Printf(PRINT_ALL, "Fog BSP shafts: group=%s material=%s hulls=%d faces=%d drawIdentities=%d replace=%d admitted=%d visible=%d vectors=%d reason=%s\n",
			group.id, group.material, group.hullCount, group.surfaceCount, group.drawCount + group.surfaceCount,
			fogReplaceBspBeams->integer, ready, frame.visible, frame.vectors, reasons[int(reason)]);
	}
	ri.Printf(PRINT_ALL, "Fog atmosphere cost: add=%d grade=%d zoneClusterRefs=%d maskBytes=%d localBuildMs=%.4f dropped=%d\n",
		s_fv.statArtAdd, s_fv.statArtGrade, s_fv.statArtRefs, s_fv.statArtMaskBytes,
		s_fv.statArtBuildMsec, s_fv.statDropped);
	ri.Printf(PRINT_ALL, "Fog cluster masks: cpuMs=%.4f reused=%d uploaded=%d\n",
		s_fv.statMaskBuildMsec, s_fv.statMaskReused, s_fv.statMaskUploaded);

	vec3_t point;
	VectorCopy(s_fv.cameraOrigin, point);
	if (ri.Cmd_Argc() == 4)
	{
		for (int i = 0; i < 3; ++i)
			if (!FogNumber(ri.Cmd_Argv(i + 1), -131072.0f, 131072.0f, point[i]))
			{
				ri.Printf(PRINT_WARNING, "usage: r_vfogStatus [x y z]\n");
				return;
			}
	}
	ri.Printf(PRINT_ALL, "Fog atmosphere point %.3f %.3f %.3f (world coverage, before view fade)\n", point[0], point[1], point[2]);

	const FogAtmosphereZone *grades[MAX_ATMOSPHERE_ZONES];
	int count = 0;
	for (int i = 0; i < map->count; ++i)
	{
		const auto &zone = map->zones[i];
		fogVolumeEval_t eval;
		if (zone.grade)
			grades[count++] = &zone;
		else if (R_FogVolumeEvaluate(&zone.volume, qtrue, &eval))
		{
			eval.shaft = zone.shaft.count ? &zone.shaft : nullptr;
			const float weight = FogZoneCoverage(eval, point);
			if (eval.shaft)
			{
				ri.Printf(PRINT_ALL, "  %s shaft coverage=%.6f planes=%d emissionGain=%g\n",
					zone.id, weight, eval.shaft->count, R_FogArtGain(fogArtDensity));
				continue;
			}
			ri.Printf(PRINT_ALL, "  %s add coverage=%.6f sigma=%g scatterGain=%g g=%g\n",
				zone.id, weight, eval.extinction * R_FogArtGain(fogArtDensity) * weight,
				R_FogArtGain(fogArtScatter), eval.anisotropy);
		}
	}
	std::sort(grades, grades + count, [](const auto *a, const auto *b) {
		return a->priority != b->priority ? a->priority > b->priority : strcmp(a->id, b->id) < 0;
	});
	float remaining = 1.0f, density = 1.0f, g = r_volumetricFogAnisotropy->value;
	vec3_t scatter = {1.0f, 1.0f, 1.0f};
	for (int i = 0; i < count; ++i)
	{
		fogVolumeEval_t eval;
		R_FogAtmosphereEvaluate(*grades[i], qfalse, &eval);
		const float coverage = FogZoneCoverage(eval, point);
		const float weight = remaining * coverage;
		remaining *= 1.0f - coverage;
		density += weight * (eval.densityScale - 1.0f);
		g += weight * (eval.anisotropy - r_volumetricFogAnisotropy->value);
		for (int c = 0; c < 3; ++c) scatter[c] += weight * (eval.albedo[c] - 1.0f);
		ri.Printf(PRINT_ALL, "  %s grade height priority=%d coverage=%.6f weight=%.6f\n",
			grades[i]->id, grades[i]->priority, coverage, weight);
	}
	if (count)
		ri.Printf(PRINT_ALL, "  effective height density=%g scatter=(%g %g %g) g=%g heightCvar=%d\n",
			MAX(0.0f, density), scatter[0], scatter[1], scatter[2], g, r_volumetricFogHeight->integer);
}

static void FogExport(const world_t &world, const FogAtmosphere &map)
{
	std::ostringstream json;
	json.imbue(std::locale::classic());
	json << std::setprecision(9) << "{\n  \"version\": " << map.version << ",\n  \"map\": \"" << world.baseName <<
		"\",\n  \"bspSha256\": \"" << map.bspHash << '"';
	if (map.heightMask)
	{
		const char *keys[] = {"base", "opaqueDistance", "falloff", "top"};
		json << ",\n  \"HeightFog\": {";
		bool first = true;
		for (int i = 0; i < 4; ++i)
			if (map.heightMask & (1 << i))
			{
				json << (first ? "" : ", ") << '"' << keys[i] << "\": " << map.height[i];
				first = false;
			}
		json << '}';
	}
	if (map.shaftGroupCount)
	{
		json << (map.version == 1 ? ",\n  \"BspShafts\": " : ",\n  \"BspShaftGroups\": [");
		for (int i = 0; i < map.shaftGroupCount; ++i)
		{
			const auto &group = map.shaftGroups[i];
			json << (i ? ", {" : "{");
			if (map.version >= 2)
				json << "\"id\": \"" << group.id << "\", ";
			if (group.inlineModel)
				json << "\"inlineModel\": " << group.inlineModel << ", ";
			if (group.patch)
				json << "\"surfaceType\": \"grid\", ";
			json << "\"material\": \"" << group.material << "\", \"surfaces\": [";
			for (int j = 0; j < group.surfaceCount; ++j)
				json << (j ? ", " : "") << group.surfaces[j];
			json << "]}";
		}
		if (map.version >= 2)
			json << ']';
	}
	json << ",\n  \"zones\": [";
	auto vector = [&](const char *key, const vec3_t v) {
		json << ", \"" << key << "\": [" << v[0] << ", " << v[1] << ", " << v[2] << ']';
	};
	for (int i = 0; i < map.count; ++i)
	{
		const auto &z = map.zones[i];
		const auto &v = z.volume;
		json << (i ? "," : "") << "\n    {\"id\": \"" << z.id << "\", \"action\": \"" <<
			(z.grade ? "grade" : "add") << "\", \"Shape\": \"" <<
			(v.shape == FOGVOLUME_BOX ? "box" : "ellipsoid") << "\", \"Softness\": " << v.softness;
		vector("Origin", v.origin);
		vector("Size", v.extents);
		vector("Angles", z.angles);
		if (z.shaft.count)
		{
			if (map.version >= 2 && z.shaft.group)
				json << ", \"shaftGroup\": \"" << map.shaftGroups[z.shaft.group - 1].id << '"';
			auto vec4 = [&](const vec4_t value) {
				json << '[' << value[0] << ", " << value[1] << ", " << value[2] << ", " << value[3] << ']';
			};
			json << ", \"Shaft\": {\"gradient\": ";
			vec4(z.shaft.gradient);
			if (z.shaft.edgeWidth > 0.0f)
				json << ", \"edgeWidth\": " << z.shaft.edgeWidth << ", \"baseGain\": " << z.shaft.baseGain;
			json << ", \"planes\": [";
			for (int plane = 0; plane < z.shaft.count; ++plane)
			{
				json << (plane ? ", {\"p\": " : "{\"p\": ");
				vec4(z.shaft.planes[plane]);
				json << '}';
			}
			json << "]}";
		}
		if (z.grade)
		{
			json << ", \"layer\": \"height\", \"priority\": " << z.priority <<
				", \"densityScale\": " << z.density << ", \"scatterScale\": " << z.scatter;
			vector("tint", z.tint);
			if (v.flags & FOGVOLUME_ANISOTROPY) json << ", \"g\": " << v.anisotropy;
		}
		else
		{
			if (z.legacyIndex >= 0) json << ", \"legacyIndex\": " << z.legacyIndex;
			json << ", \"Opaque\": " << v.depthForOpaque << ", \"Noise\": " <<
				int((v.flags & FOGVOLUME_NOISE) != 0) << ", \"EmissiveDensity\": " << v.emissiveDensity;
			vector("Color", v.color);
			vector("Emissive", v.emissive);
			if (v.flags & FOGVOLUME_EXTINCTION) vector("Extinction", v.extinctionColor);
			if (v.flags & FOGVOLUME_ANISOTROPY) json << ", \"Anisotropy\": " << v.anisotropy;
		}
		json << '}';
	}
	json << "\n  ]\n}\n";
	char path[MAX_QPATH];
	Com_sprintf(path, sizeof(path), "lighting/atmosphere-export/%s.json", world.baseName);
	const auto data = json.str();
	ri.FS_WriteFile(path, data.data(), int(data.size()));
	ri.Printf(PRINT_ALL, "Fog atmosphere export: home game directory / %s\n", path);
}

static void R_FogAtmosphereCommand()
{
	const char *command = ri.Cmd_Argv(1);
	if (ri.Cmd_Argc() < 2 || !Q_stricmp(command, "help"))
	{
		ri.Printf(PRINT_ALL, "r_vfogZone bounds <id|off> | export | set <id> <field> <value...>\n"
			"  common: Origin x y z, Size x y z, Angles pitch yaw roll, Softness\n"
			"  add: Opaque, Color r g b, Noise, Extinction r g b, Anisotropy, Emissive r g b, EmissiveDensity\n"
			"  grade: densityScale, scatterScale, tint r g b, g, priority\n"
			"  r_vfogStatus [x y z] shows world coverage (defaults to camera)\n");
		return;
	}
	auto *map = tr.world ? tr.world->fogAtmosphere : nullptr;
	if (!map)
	{
		ri.Printf(PRINT_WARNING, "r_vfogZone: load a BSP with a verified atmosphere file\n");
		return;
	}
	if (!Q_stricmp(command, "export"))
	{
		FogExport(*tr.world, *map);
		return;
	}

	const char *id = ri.Cmd_Argv(2);
	const bool bounds = !Q_stricmp(command, "bounds");
	if (bounds && !strcmp(id, "off"))
	{
		fogBoundsId[0] = '\0';
		return;
	}

	for (int i = 0; i < map->count; ++i)
	{
		auto &zone = map->zones[i];
		if (strcmp(id, zone.id)) continue;
		if (bounds)
		{
			Q_strncpyz(fogBoundsId, id, sizeof(fogBoundsId));
			return;
		}
		if (Q_stricmp(command, "set")) break;
		// Feed the edit through the same validation as a profile. The field
		// whitelist also ensures that console tokens cannot change other fields.
		const char *field = ri.Cmd_Argv(3);
		const char *common[] = {"Origin", "Size", "Angles", "Softness"};
		const char *add[] = {"Opaque", "Color", "Noise", "Extinction", "Anisotropy", "Emissive", "EmissiveDensity"};
		const char *grade[] = {"densityScale", "scatterScale", "tint", "g", "priority"};
		auto contains = [field](const char *const *fields, int count) {
			for (int n = 0; n < count; ++n) if (!strcmp(fields[n], field)) return true;
			return false;
		};
		try
		{
			FogRequire(!zone.shaft.count || !strcmp(field, "Emissive") ||
				!strcmp(field, "EmissiveDensity"), "shaft geometry is fixed to the BSP");
			FogRequire(contains(common, ARRAY_LEN(common)) ||
				(zone.grade ? contains(grade, ARRAY_LEN(grade)) : contains(add, ARRAY_LEN(add))), "unknown field");
			const bool vector = !strcmp(field, "Origin") || !strcmp(field, "Size") || !strcmp(field, "Angles") ||
				!strcmp(field, "Color") || !strcmp(field, "Extinction") || !strcmp(field, "Emissive") || !strcmp(field, "tint");
			const int components = vector ? 3 : 1;
			FogRequire(ri.Cmd_Argc() == 4 + components, "wrong number of values");
			std::ostringstream edit;
			edit.imbue(std::locale::classic());
			edit << std::setprecision(9) << "{\"" << field << "\":" << (vector ? "[" : "");
			for (int n = 0; n < components; ++n)
			{
				float value;
				FogRequire(FogNumber(ri.Cmd_Argv(4 + n), -1e20f, 1e20f, value), field);
				if (n) edit << ',';
				edit << value;
			}
			edit << (vector ? "]}" : "}");
			const auto data = edit.str();
			const FogJson json(data.data() + data.size());
			FogAtmosphereZone changed = zone;
			FogReadShape(json, data.c_str(), changed);
			FogReadAppearance(json, data.c_str(), changed);
			if (!strcmp(field, "priority"))
			{
				const float value = json.number(json.field(data.c_str(), field), field, -32768, 32767);
				FogRequire(floorf(value) == value, field);
				changed.priority = int(value);
			}
			FogCheckAdd(changed);
			zone = changed;
			++map->revision;
			ri.Printf(PRINT_ALL, "Fog atmosphere: edited %s.%s\n", id, field);
		}
		catch (const std::exception &e)
		{
			ri.Printf(PRINT_WARNING, "r_vfogZone set: %s\n", e.what());
		}
		return;
	}
	ri.Printf(PRINT_WARNING, "r_vfogZone: unknown command or id (see r_vfogZone help)\n");
}

void R_RegisterFogAtmosphere(cvar_t *(*get)(const char *, const char *, int, const char *))
{
	fogMapMode = get("r_vfogMapMode", "0", CVAR_ARCHIVE,
		"SP froxel art fog: 0 legacy env.json; 1 atmosphere PK3 over env.json/cvars; "
		"2 height from cvars, suppress atmosphere zones and env.json FogVolumes/HeightFog. "
		"All modes keep BSP fog brushes, liquids, live FX, waterfall mist and r_fogvol.");
	fogReplaceBspBeams = get("r_vfogReplaceBspBeams", "0", CVAR_ARCHIVE,
		"Replace verified BSP shaft faces in the main view when the full atmosphere group is admitted");
	R_CvarRange(fogReplaceBspBeams, 0, 1, qtrue);
	fogShaftClusterCull = get("r_vfogShaftClusterCull", "1", CVAR_CHEAT,
		"Clip grouped BSP shaft cluster masks against the shaft planes (0 for comparison)");
	R_CvarRange(fogShaftClusterCull, 0, 1, qtrue);
	fogShaftMaskReuse = get("r_vfogShaftMaskReuse", "1", CVAR_CHEAT,
		"Reuse unchanged version 2 shaft cluster masks (0 to rebuild each frame)");
	R_CvarRange(fogShaftMaskReuse, 0, 1, qtrue);
	fogShaftIntegration = get("r_vfogShaftIntegration", "0", CVAR_ARCHIVE,
		"SP shaft sampling for volumes with authored edgeWidth: 0 legacy, 1 slice coverage and authored shaft profile, 2 coverage with legacy edge, 3 point sample with authored edge");
	R_CvarRange(fogShaftIntegration, 0, 3, qtrue);
	fogArtDensity = get("r_vfogArtDensity", "1", CVAR_ARCHIVE, "Atmosphere PK3 density gain (mode 1), 1 neutral");
	fogArtScatter = get("r_vfogArtScatter", "1", CVAR_ARCHIVE, "Atmosphere PK3 scattering gain (mode 1), 1 neutral");
	R_CvarRange(fogMapMode, 0, 2, qtrue);
	R_CvarRange(fogArtDensity, 0, 8, qfalse);
	R_CvarRange(fogArtScatter, 0, 8, qfalse);
	ri.Cmd_AddCommand("r_vfogZone", R_FogAtmosphereCommand);
}

void R_UnregisterFogAtmosphere()
{
	if (fogMapMode) ri.Cmd_RemoveCommand("r_vfogZone");
	fogMapMode = fogArtDensity = fogArtScatter = fogReplaceBspBeams = fogShaftIntegration = fogShaftClusterCull = fogShaftMaskReuse = nullptr;
	fogBoundsId[0] = '\0';
	fogBoundsShader = 0;
}

qhandle_t RE_RegisterShaderFromImage(const char *, const int *, const byte *, image_t *, qboolean);

static void R_FogAtmosphereBounds(const refdef_t *fd, const FogAtmosphere &map)
{
	if (!*fogBoundsId) return;
	for (int i = 0; i < map.count; ++i)
	{
		const auto &zone = map.zones[i];
		if (strcmp(fogBoundsId, zone.id)) continue;
		if (!fogBoundsShader)
			fogBoundsShader = RE_RegisterShaderFromImage("*fogAtmosphereBounds", lightmaps2d, stylesDefault, tr.whiteImage, qfalse);

		const auto &v = zone.volume;
		auto worldPoint = [&](const vec3_t local, vec3_t point) {
			VectorCopy(v.origin, point);
			for (int n = 0; n < 3; ++n) VectorMA(point, local[n] * v.extents[n], v.axis[n], point);
		};
		auto segment = [&](const vec3_t a, const vec3_t b) {
			const byte cyan[] = {40, 230, 255, 230}, yellow[] = {255, 220, 40, 230};
			R_AddDebugSegment(fd, fogBoundsShader, a, b, zone.grade ? cyan : yellow, 1.25f);
		};
		if (v.shape == FOGVOLUME_BOX)
		{
			vec3_t corners[8];
			for (int c = 0; c < 8; ++c)
			{
				vec3_t local = {c & 1 ? 1.0f : -1.0f, c & 2 ? 1.0f : -1.0f, c & 4 ? 1.0f : -1.0f};
				worldPoint(local, corners[c]);
			}
			for (int c = 0; c < 8; ++c)
				for (int d = 1; d < 8; d <<= 1)
					if (!(c & d)) segment(corners[c], corners[c | d]);
		}
		else
		{
			for (int axis = 0; axis < 3; ++axis)
				for (int step = 0; step < 24; ++step)
				{
					vec3_t p[2];
					for (int e = 0; e < 2; ++e)
					{
						const float angle = float(2.0 * M_PI * (step + e) / 24.0);
						vec3_t local = {};
						local[(axis + 1) % 3] = cosf(angle);
						local[(axis + 2) % 3] = sinf(angle);
						worldPoint(local, p[e]);
					}
					segment(p[0], p[1]);
				}
		}
		return;
	}
}
