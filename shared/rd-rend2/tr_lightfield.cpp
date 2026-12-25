/*
===========================================================================
Light field: precomputed light of the fixed lamps of a map.

r_lightFieldBake writes lightfield/<map>/index.rlf and one file per region of
4x4x4 bricks (tr_lightfield_format.h). In the game only the regions around the
camera are read, on worker threads, into a window of the map on the GPU.

The lamps come from a provider (R_LightFieldCollect) and the light is read by
consumers: lightfield_common.glsl. The first consumer is the froxel fog.

A lamp near its surface is not in the field, the consumer evaluates it there
(R_LightFieldLiveRange, LightField::FieldShare). Lamps that blink with the shader
clock and lamps of entities that can be turned off are layers of their own with
a live brightness. An entity away from its baked place has no light in the
field and its lamps are fully live.
===========================================================================
*/
#include "tr_local.h"
#include "tr_lightfield_format.h"
#include "tr_rtbvh.h"
#include "tr_fogmix.h"
#ifndef REND2_SP
#include "ghoul2/g2_local.h"
#endif

#include <array>
#include <chrono>
#include <map>
#include <memory>
#include <string>
#include <unordered_map>
#include <unordered_set>

using namespace LightField;

void R_RtAppendBspSurface( const msurface_t *surf, std::vector<float> &positions );	// tr_rtscene.cpp

static cvar_t *r_volumetricFogLightField;

namespace
{
constexpr int WindowBricks[3] = {16, 16, 8};
constexpr int WindowSlots = 16 * 16 * 8;
// The lobes are slabs above each other in one texture, with a copy of the opposite layer at both
// ends for the filter
constexpr int SlabNodes = 8 * BrickNodes + 2;
constexpr int UploadsPerFrame = 64;
constexpr int RefreshesPerFrame = 24;	// blinking lamps
constexpr int DefaultStep = 48;

using Coord = std::array<int, 3>;

struct Region
{
	Coord coord;
	std::vector<uint8_t> file;
	std::vector<Brick> bricks;
	std::array<const Brick *, RegionBricks * RegionBricks * RegionBricks> lookup{};
	int numGroups = 0;
	bool failed = false;
	R_Job *job = nullptr;

	~Region() { if (job) R_JobWait(job); }
	void Unpack()
	{
		failed = !UnpackRegion(file.data(), file.size(), coord.data(), numGroups, bricks);
		if (failed) bricks.clear();
		std::vector<uint8_t>().swap(file);
		for (const auto &brick : bricks)
			lookup[Index(brick.coord[0], brick.coord[1], brick.coord[2])] = &brick;
	}
	static int Index(int x, int y, int z)
	{
		const auto local = [](int v) { return v - FloorDiv(v, RegionBricks) * RegionBricks; };
		return (local(z) * RegionBricks + local(y)) * RegionBricks + local(x);
	}
	bool Ready()
	{
		if (!job) return true;
		if (!R_JobDone(job)) return false;
		R_JobWait(job);
		job = nullptr;
		return true;
	}
};

struct Slot
{
	Coord brick;
	bool resident = false, empty = false, animated = false, stale = false;
	const Brick *data = nullptr;
};

struct Field
{
	bool loaded = false, active = false, warned = false;
	std::string path;
	int step = 0;
	lightFieldSources_t sources;
	std::vector<float> settings;
	std::unordered_set<int> surfaces;
	std::unordered_set<std::string> materials;
	std::map<Coord, uint32_t> files;	// region -> bytes
	std::map<Coord, std::unique_ptr<Region>> regions;
	std::vector<Slot> slots;
	std::vector<float> factors, uploaded;	// rgb per group
	std::vector<char> instanceOn;
	std::vector<const refEntity_t *> instanceEntity;
	int viewArea = -1;
	byte areamask[MAX_MAP_AREA_BYTES] = {};
	int moved = 0;	// entities of the scene with a baked model away from its places
	std::unordered_set<int> ownedEntities;
	std::unordered_map<qhandle_t, std::vector<int>> instancesByModel;
	Coord center{};
	int refreshFrom = 0;
	int lastFrame = -1;
	cplane_t frustum[5];
	int numPlanes = 0;
	image_t *color = nullptr, *lobes = nullptr;
	// r_lightFieldStats
	double updateMs = 0, worstMs = 0;
	int uploads = 0, worstUploads = 0;
};
Field s_field;
unsigned s_generation = 1;

float BrickSize() { return float(s_field.step * BrickNodes); }

const mnode_t *LeafAt(const vec3_t p)
{
	const mnode_t *node = tr.world->nodes;
	while (node->contents == -1)
		node = node->children[DotProduct(p, node->plane->normal) - node->plane->dist >= 0 ? 0 : 1];
	return node;
}

bool InSolid(const vec3_t p) { return LeafAt(p)->cluster < 0; }

uint32_t WorldHash()
{
	uint32_t hash = 2166136261u;
	const auto mix = [&](const void *data, size_t size) {
		for (size_t i = 0; i < size; ++i) hash = (hash ^ static_cast<const byte *>(data)[i]) * 16777619u;
	};
	const world_t &world = *tr.world;
	if (world.entityString) mix(world.entityString, strlen(world.entityString));
	mix(&world.numsurfaces, sizeof(world.numsurfaces));
	mix(&world.numClusters, sizeof(world.numClusters));
	mix(world.nodes[0].mins, sizeof(vec3_t));
	mix(world.nodes[0].maxs, sizeof(vec3_t));
	return hash;
}

// index.rlf
struct Writer
{
	std::vector<uint8_t> data;
	template<typename T> void Put(const T &value)
	{
		const auto *bytes = reinterpret_cast<const uint8_t *>(&value);
		data.insert(data.end(), bytes, bytes + sizeof(T));
	}
	void Text(const std::string &text)
	{
		Put(uint16_t(text.size()));
		data.insert(data.end(), text.begin(), text.end());
	}
};
struct Reader
{
	const uint8_t *data;
	size_t size, at = 0;
	bool ok = true;
	template<typename T> T Get()
	{
		T value{};
		if (at + sizeof(T) > size) ok = false;
		else memcpy(&value, data + at, sizeof(T));
		at += sizeof(T);
		return ok ? value : T{};
	}
	std::string Text()
	{
		const size_t length = Get<uint16_t>();
		if (!ok || at + length > size) { ok = false; return {}; }
		at += length;
		return std::string(reinterpret_cast<const char *>(data + at - length), length);
	}
	int Count(int limit)
	{
		const int count = Get<int>();
		if (count < 0 || count > limit) ok = false;
		return ok ? count : 0;
	}
};

void WriteIndex(const std::string &path, int step, const lightFieldSources_t &sources, const std::map<Coord, uint32_t> &files)
{
	Writer w;
	w.Put(FileMagic);
	w.Put(FileVersion);
	w.Put(WorldHash());
	w.Put(step);
	const auto settings = R_LightFieldSourceSettings();
	w.Put(int(settings.size()));
	for (float value : settings) w.Put(value);
	w.Put(int(sources.groups.size()));
	for (const auto &group : sources.groups)
	{
		w.Text(group.shader);
		w.Put(group.refTime);
		w.Put(group.instance);
		w.Put(group.area);
		w.Text(group.model);
		w.Put(group.surface);
	}
	w.Put(int(sources.instances.size()));
	for (const auto &instance : sources.instances)
	{
		w.Put(instance.bmodel);
		w.Text(instance.model);
		for (float v : instance.origin) w.Put(v);
		for (const auto &axis : instance.axis) for (float v : axis) w.Put(v);
		w.Put(uint8_t((instance.switchable ? 1 : 0) | (instance.startsOff ? 2 : 0)));
		for (float v : instance.probe) w.Put(v);
	}
	w.Put(int(sources.surfaces.size()));
	for (int surface : sources.surfaces) w.Put(surface);
	w.Put(int(files.size()));
	for (const auto &file : files)
	{
		for (int v : file.first) w.Put(v);
		w.Put(file.second);
	}
	ri.FS_WriteFile((path + "index.rlf").c_str(), w.data.data(), int(w.data.size()));
}

std::string RegionPath(const std::string &path, const Coord &c)
{
	return path + va("%d_%d_%d.rlf", c[0], c[1], c[2]);
}

bool ReadIndex(const std::string &path)
{
	void *buffer = nullptr;
	const long length = ri.FS_ReadFile((path + "index.rlf").c_str(), &buffer);
	if (length <= 0 || !buffer) return false;
	Reader r{static_cast<const uint8_t *>(buffer), size_t(length)};
	Field &f = s_field;
	const char *reason = nullptr;
	if (r.Get<uint32_t>() != FileMagic || r.Get<uint32_t>() != FileVersion) reason = "another format version";
	else if (r.Get<uint32_t>() != WorldHash()) reason = "computed for another version of the map";
	if (!reason)
	{
		f.step = r.Get<int>();
		if (f.step < 8 || f.step > 200) r.ok = false;
		f.settings.resize(r.Count(64));
		for (float &value : f.settings) value = r.Get<float>();
		f.sources = {};
		f.sources.groups.resize(r.Count(65535));
		for (auto &group : f.sources.groups)
		{
			group.shader = r.Text();
			group.refTime = r.Get<float>();
			group.instance = r.Get<int>();
			group.area = r.Get<int>();
			group.model = r.Text();
			group.surface = r.Get<int>();
		}
		f.sources.instances.resize(r.Count(65535));
		for (auto &instance : f.sources.instances)
		{
			instance.bmodel = r.Get<int>();
			instance.model = r.Text();
			for (float &v : instance.origin) v = r.Get<float>();
			for (auto &axis : instance.axis) for (float &v : axis) v = r.Get<float>();
			const int flags = r.Get<uint8_t>();
			instance.switchable = flags & 1;
			instance.startsOff = flags & 2;
			for (float &v : instance.probe) v = r.Get<float>();
		}
		f.sources.surfaces.resize(r.Count(1 << 24));
		for (int &surface : f.sources.surfaces) surface = r.Get<int>();
		const int files = r.Count(1 << 20);
		for (int i = 0; i < files && r.ok; ++i)
		{
			Coord c;
			for (int &v : c) v = r.Get<int>();
			f.files[c] = r.Get<uint32_t>();
		}
		if (!r.ok || f.sources.groups.empty()) reason = "damaged";
		for (const auto &group : f.sources.groups)
			if (group.instance >= int(f.sources.instances.size())) reason = "damaged";
	}
	ri.FS_FreeFile(buffer);
	if (!reason)
		for (auto &group : f.sources.groups)
			if (group.model.empty() && !R_LightFieldResolve(group, nullptr)) reason = "the materials of the lamps have changed";
	if (reason)
		ri.Printf(PRINT_WARNING, "Light field: %sindex.rlf ignored, %s\n", path.c_str(), reason);
	return !reason;
}

void Unload()
{
	image_t *color = s_field.color, *lobes = s_field.lobes;
	s_field = {};
	s_field.color = color;
	s_field.lobes = lobes;
	++s_generation;
}

void EnsureLoaded()
{
	Field &f = s_field;
	if (f.loaded) return;
	f.loaded = true;
	if (!tr.world || !tr.world->nodes) return;
	f.path = std::string("lightfield/") + tr.world->baseName + "/";
	if (!ReadIndex(f.path))
	{
		f.files.clear();
		f.step = 0;
		return;
	}
	f.surfaces.insert(f.sources.surfaces.begin(), f.sources.surfaces.end());
	R_LightFieldAreaMaterials(f.materials);
	f.slots.assign(WindowSlots, {});
	f.factors.assign(3 * f.sources.groups.size(), 1.0f);
	f.uploaded.assign(3 * f.sources.groups.size(), 1.0f);
	for (const auto &instance : f.sources.instances)
	{
		f.instanceOn.push_back(!instance.startsOff);
	}
	f.instanceEntity.assign(f.sources.instances.size(), nullptr);
	uint64_t bytes = 0;
	for (const auto &file : f.files) bytes += file.second;
	ri.Printf(PRINT_ALL, "Light field: %s, %d regions, %.1f MB on disk, node distance %d, %d lamp groups, %d lamp entities\n",
		tr.world->baseName, int(f.files.size()), bytes / 1048576.0, f.step, int(f.sources.groups.size()),
		int(f.sources.instances.size()));
}

/*
============================================================

Live state of the lamps

============================================================
*/

// Entities outside of the PVS are not sent to the client: only an entity that
// has to be in the scene and is not tells that its lamp is off.
bool MustBeInScene(const lightFieldInstance_t &instance, const vec3_t view, const byte *areamask)
{
	const mnode_t *from = LeafAt(view), *to = LeafAt(instance.probe);
	if (from->cluster < 0 || to->cluster < 0 || to->area < 0) return false;
	if (areamask[to->area >> 3] & (1 << (to->area & 7))) return false;
	const byte *pvs = ri.CM_ClusterPVS(from->cluster);
	return pvs && (pvs[to->cluster >> 3] & (1 << (to->cluster & 7)));
}

bool AtRest(const lightFieldInstance_t &instance, const refEntity_t &entity)
{
	if (DistanceSquared(entity.origin, instance.origin) > 0.25f) return false;
	for (int j = 0; j < 3; ++j)
		if (DistanceSquared(entity.axis[j], instance.axis[j]) > 1e-4f) return false;
	return true;
}

// The entities of a model, found by its name when it is first drawn
const std::vector<int> *PropInstances(qhandle_t handle, const model_t *model)
{
	Field &f = s_field;
	const auto known = f.instancesByModel.find(handle);
	if (known != f.instancesByModel.end()) return &known->second;
	auto &list = f.instancesByModel[handle];
	for (size_t i = 0; i < f.sources.instances.size(); ++i)
		if (!f.sources.instances[i].bmodel && !Q_stricmp(f.sources.instances[i].model.c_str(), model->name))
			list.push_back(int(i));
	if (!list.empty())
		for (auto &group : f.sources.groups)
			if (!Q_stricmp(group.model.c_str(), model->name)) R_LightFieldResolve(group, model);
	return &list;
}

// closed doors between the view and an area of the map
bool CutOff(int area)
{
	const Field &f = s_field;
	return f.viewArea >= 0 && area >= 0 && area != f.viewArea && area < MAX_MAP_AREA_BYTES * 8 &&
		(f.areamask[area >> 3] & (1 << (area & 7)));
}

void UpdateLamps(const trRefdef_t *refdef, const vec3_t view)
{
	Field &f = s_field;
	const auto &instances = f.sources.instances;
	f.ownedEntities.clear();
	f.moved = 0;
	std::fill(f.instanceEntity.begin(), f.instanceEntity.end(), nullptr);
	if (!instances.empty())
	{
		std::vector<char> seen(instances.size(), 0);
		std::unordered_map<int, std::vector<int>> byBrush;
		for (size_t i = 0; i < instances.size(); ++i)
			if (instances[i].bmodel) byBrush[instances[i].bmodel].push_back(int(i));
		for (int n = 0; n < refdef->num_entities; ++n)
		{
			const refEntity_t &entity = refdef->entities[n].e;
			if (entity.reType != RT_MODEL || (entity.renderfx & (RF_FIRST_PERSON | RF_DEPTHHACK))) continue;
			// ordinary entities may carry an empty container
			if (entity.ghoul2 && G2API_HaveWeGhoul2Models(*static_cast<CGhoul2Info_v *>(entity.ghoul2))) continue;
			const std::vector<int> *candidates = nullptr;
			const model_t *model = R_GetModelByHandle(entity.hModel);
			if (!model) continue;
			if (model->type == MOD_MESH) candidates = PropInstances(entity.hModel, model);
			else
			{
				if (model->type != MOD_BRUSH || model->data.bmodel < tr.world->bmodels ||
					model->data.bmodel >= tr.world->bmodels + tr.world->numBModels) continue;
				const auto brush = byBrush.find(int(model->data.bmodel - tr.world->bmodels));
				if (brush == byBrush.end()) continue;
				candidates = &brush->second;
			}
			if (candidates->empty()) continue;
			++f.moved;
			for (int i : *candidates)
			{
				if (seen[i] == 1) continue;
				// a brush model is one entity: elsewhere means moved
				if (!AtRest(instances[i], entity)) { if (instances[i].bmodel) seen[i] = 2; continue; }
				seen[i] = 1;
				f.instanceEntity[i] = &entity;
				f.ownedEntities.insert(n);
				--f.moved;
				break;
			}
		}
		for (size_t i = 0; i < instances.size(); ++i)
			if (instances[i].switchable && (seen[i] || MustBeInScene(instances[i], view, refdef->areamask)))
				f.instanceOn[i] = seen[i] == 1;
	}
	f.viewArea = LeafAt(view)->area;
	memcpy(f.areamask, refdef->areamask, sizeof(f.areamask));
	for (size_t i = 1; i < f.sources.groups.size(); ++i)
	{
		const auto &group = f.sources.groups[i];
		vec3_t factor = {};
		if (!CutOff(group.area) && (group.instance < 0 || f.instanceOn[group.instance]))
			R_LightFieldGroupFactor(group, refdef->floatTime,
				group.instance < 0 ? nullptr : f.instanceEntity[group.instance], factor);
		VectorCopy(factor, &f.factors[3 * i]);
	}
}

/*
============================================================

Window around the camera

============================================================
*/

int SlotIndex(const Coord &brick)
{
	int index = 0;
	for (int j = 2; j >= 0; --j)
		index = index * WindowBricks[j] + brick[j] - FloorDiv(brick[j], WindowBricks[j]) * WindowBricks[j];
	return index;
}

void Upload(int index, const Brick *brick)
{
	uint32_t color[BrickCells];
	uint16_t lobes[4 * Lobes * BrickCells];
	if (brick) ComposeBrick(*brick, s_field.uploaded.data(), color, lobes);
	else
	{
		memset(color, 0, sizeof(color));
		memset(lobes, 0, sizeof(lobes));
	}
	const int x = index % WindowBricks[0], y = index / WindowBricks[0] % WindowBricks[1],
		z = index / (WindowBricks[0] * WindowBricks[1]);
	GL_Bind(s_field.color);
	qglTexSubImage3D(GL_TEXTURE_3D, 0, x * BrickNodes, y * BrickNodes, z * BrickNodes, BrickNodes, BrickNodes, BrickNodes,
		GL_RGB, GL_UNSIGNED_INT_5_9_9_9_REV, color);
	GL_Bind(s_field.lobes);
	for (int i = 0; i < Lobes; ++i)
	{
		const uint16_t *texels = lobes + 4 * BrickCells * i;
		const int slab = SlabNodes * i;
		const auto put = [&](int layer, int depth, const uint16_t *from) {
			qglTexSubImage3D(GL_TEXTURE_3D, 0, x * BrickNodes, y * BrickNodes, slab + layer, BrickNodes, BrickNodes, depth,
				GL_RGBA, GL_HALF_FLOAT, from);
		};
		put(1 + z * BrickNodes, BrickNodes, texels);
		if (z == 0) put(SlabNodes - 1, 1, texels);
		if (z == WindowBricks[2] - 1) put(0, 1, texels + 4 * BrickNodes * BrickNodes * (BrickNodes - 1));
	}
	++s_field.uploads;
}

// Null while the region is on its way
Region *FindRegion(const Coord &brick, bool &missing)
{
	const Coord c = {FloorDiv(brick[0], RegionBricks), FloorDiv(brick[1], RegionBricks), FloorDiv(brick[2], RegionBricks)};
	missing = !s_field.files.count(c);
	const auto found = s_field.regions.find(c);
	return found == s_field.regions.end() || !found->second->Ready() ? nullptr : found->second.get();
}

void RequestRegions(bool all)
{
	Field &f = s_field;
	Coord first, last;
	for (int j = 0; j < 3; ++j)
	{
		first[j] = FloorDiv(f.center[j] - WindowBricks[j] / 2, RegionBricks);
		last[j] = FloorDiv(f.center[j] + WindowBricks[j] / 2 - 1, RegionBricks);
	}
	// forget what is more than a region away from the window
	for (auto i = f.regions.begin(); i != f.regions.end();)
	{
		bool drop = false;
		if (i->second->Ready())
			for (int j = 0; j < 3; ++j) drop |= i->first[j] < first[j] - 1 || i->first[j] > last[j] + 1;
		if (!drop) { ++i; continue; }
		for (auto &slot : f.slots)
			if (slot.data && FloorDiv(slot.brick[0], RegionBricks) == i->first[0] &&
				FloorDiv(slot.brick[1], RegionBricks) == i->first[1] && FloorDiv(slot.brick[2], RegionBricks) == i->first[2])
				slot = {};
		i = f.regions.erase(i);
	}
	for (int z = first[2]; z <= last[2]; ++z)
		for (int y = first[1]; y <= last[1]; ++y)
			for (int x = first[0]; x <= last[0]; ++x)
			{
				const Coord c = {x, y, z};
				if (!f.files.count(c) || f.regions.count(c)) continue;
				void *buffer = nullptr;
				const long length = ri.FS_ReadFile(RegionPath(f.path, c).c_str(), &buffer);
				auto region = std::unique_ptr<Region>(new Region);
				region->coord = c;
				region->numGroups = int(f.sources.groups.size());
				if (length > 0 && buffer)
					region->file.assign(static_cast<uint8_t *>(buffer), static_cast<uint8_t *>(buffer) + length);
				else
					ri.Printf(PRINT_WARNING, "Light field: no file %s\n", RegionPath(f.path, c).c_str());
				if (buffer) ri.FS_FreeFile(buffer);
				Region *work = region.get();
				f.regions[c] = std::move(region);
				work->job = R_JobSubmit([](void *user) { static_cast<Region *>(user)->Unpack(); }, work);
				if (!all) return;	// one file per frame
			}
}

void UpdateWindow(const vec3_t view)
{
	Field &f = s_field;
	Coord center;
	int distance = 0;
	for (int j = 0; j < 3; ++j)
	{
		const float at = view[j] / BrickSize();
		// a camera that shakes at a border must not move the window back and forth
		center[j] = f.active && fabsf(at - f.center[j]) < 0.75f ? f.center[j] : int(floorf(at + 0.5f));
		distance = Q_max(distance, abs(center[j] - f.center[j]));
	}
	// a new map or a teleport waits for its light
	const bool wait = !f.active || distance > 2;
	f.center = center;
	RequestRegions(wait);
	if (wait)
		for (auto &region : f.regions)
			if (region.second->job)
			{
				R_JobWait(region.second->job);
				region.second->job = nullptr;
			}

	// Blinking lamps: steps below 1/64 are not worth an upload
	std::vector<char> changed(f.sources.groups.size(), 0);
	bool anyChanged = false;
	for (size_t i = 3; i < f.factors.size(); ++i)
	{
		const float now = f.factors[i], old = f.uploaded[i];
		if (fabsf(now - old) > 1.0f / 64.0f || (now == 0.0f && old != 0.0f)) anyChanged = changed[i / 3] = 1;
	}
	for (size_t i = 0; i < changed.size(); ++i)
		if (changed[i]) VectorCopy(&f.factors[3 * i], &f.uploaded[3 * i]);

	int budget = wait ? WindowSlots : UploadsPerFrame;
	for (int z = 0; z < WindowBricks[2]; ++z)
		for (int y = 0; y < WindowBricks[1]; ++y)
			for (int x = 0; x < WindowBricks[0]; ++x)
			{
				const Coord brick = {center[0] - WindowBricks[0] / 2 + x, center[1] - WindowBricks[1] / 2 + y,
					center[2] - WindowBricks[2] / 2 + z};
				const int index = SlotIndex(brick);
				Slot &slot = f.slots[index];
				if (slot.resident && slot.brick == brick)
				{
					if (anyChanged && slot.animated)
						for (const auto &layer : slot.data->layers) slot.stale |= changed[layer.group] != 0;
					continue;
				}
				bool missing;
				Region *region = FindRegion(brick, missing);
				if (!region && !missing)
				{
					// the old brick must not show at the new place
					if (slot.empty || budget <= 0) continue;
					Upload(index, nullptr);
					slot = {};
					slot.empty = true;
					--budget;
					continue;
				}
				const Brick *data = region ? region->lookup[Region::Index(brick[0], brick[1], brick[2])] : nullptr;
				if (data || !slot.empty)
				{
					if (budget <= 0) continue;
					--budget;
					Upload(index, data);
				}
				slot.brick = brick;
				slot.resident = true;
				slot.empty = !data;
				slot.data = data;
				slot.animated = slot.stale = false;
				if (data) for (const auto &layer : data->layers) slot.animated |= layer.group != 0;
			}
	// the oldest first, a brick that waits shows its lamps a few frames late
	int refreshes = RefreshesPerFrame;
	for (int i = 0; i < WindowSlots && refreshes > 0; ++i)
	{
		const int index = (f.refreshFrom + i) % WindowSlots;
		Slot &slot = f.slots[index];
		if (!slot.stale) continue;
		slot.stale = false;
		if (!slot.data) continue;
		Upload(index, slot.data);
		if (--refreshes == 0) f.refreshFrom = index + 1;
	}
}

/*
============================================================

Bake

============================================================
*/

struct BakeLamp
{
	vec3_t origin, right, up, normal, color;	// right and up with their half sizes
	float halfWidth, halfHeight, halfDiagonal, reach, nearReach;
	bool twoSided;
	int group;
	std::vector<int> clusters;	// of the panel, empty = unknown
};

// Far lamps of one group that face the same way are baked as one: cells of 64, 128, ... units
const int MergeLevels = 4;
const float MergeCell = 64.0f;
const float MergeDistance = 10.0f;	// in cells

// Beyond this distance 2x2x2 nodes in one cluster share the shadow ray to a small lamp
const float FarShadowDistance = 640.0f;

struct FarShadow
{
	int cluster = -1;	// of the node that was traced, -1 = none
	bool lit = false;
};

struct BakeScene
{
	rtBvh_t bvh;
	std::vector<rtTri_t> triangles;
	std::vector<BakeLamp> lamps;	// the real ones, then the merged ones
	std::vector<std::array<int, MergeLevels>> merged;	// of the real ones, itself = alone in its cell
	float step, cutoff;

	bool Visible(const vec3_t from, const vec3_t to) const
	{
		vec3_t dir;
		VectorSubtract(to, from, dir);
		const float length = VectorNormalize(dir);
		// the last units belong to the fixture around the lamp
		const float tMax = length - Q_min(8.0f, 0.5f * length);
		return triangles.empty() || !RtBvh_AnyHit(bvh.nodes.data(), int(bvh.nodes.size()), triangles.data(), from, dir, 0.5f, tMax, nullptr);
	}

	static float TriangleSolidAngle(const vec3_t a, const vec3_t b, const vec3_t c)
	{
		vec3_t cross;
		CrossProduct(b, c, cross);
		return 2.0f * atan2f(fabsf(DotProduct(a, cross)), 1.0f + DotProduct(a, b) + DotProduct(b, c) + DotProduct(c, a));
	}

	// the rectangle light of DynamicLights (volumetric_inject.glsl) without its phase
	void Add(const BakeLamp &lamp, const vec3_t p, FarShadow &shadow, Node &sum) const
	{
		vec3_t delta;
		VectorSubtract(p, lamp.origin, delta);
		const float side = DotProduct(delta, lamp.normal);
		if (fabsf(side) < 1e-4f || (!lamp.twoSided && side <= 0.0f)) return;
		vec3_t closest;
		VectorCopy(delta, closest);
		const float along = Com_Clamp(-lamp.halfWidth, lamp.halfWidth, DotProduct(delta, lamp.right) / lamp.halfWidth);
		const float across = Com_Clamp(-lamp.halfHeight, lamp.halfHeight, DotProduct(delta, lamp.up) / lamp.halfHeight);
		VectorMA(closest, -along / lamp.halfWidth, lamp.right, closest);
		VectorMA(closest, -across / lamp.halfHeight, lamp.up, closest);
		const float distanceSq = DotProduct(closest, closest), rangeSq = distanceSq / (lamp.reach * lamp.reach);
		if (rangeSq >= 1.0f) return;
		const float share = FieldShare(sqrtf(distanceSq), lamp.nearReach);
		if (share <= 0.0f) return;

		const float centerSq = DotProduct(delta, delta);
		const bool tiny = lamp.halfDiagonal * lamp.halfDiagonal < 0.0025f * centerSq;
		float solidAngle;
		if (tiny)
			solidAngle = 4.0f * lamp.halfWidth * lamp.halfHeight * fabsf(side) / (centerSq * sqrtf(centerSq));
		else
		{
			vec3_t corner[4];
			for (int i = 0; i < 4; ++i)
			{
				VectorScale(delta, -1.0f, corner[i]);
				VectorMA(corner[i], i == 1 || i == 2 ? 1.0f : -1.0f, lamp.right, corner[i]);
				VectorMA(corner[i], i >= 2 ? 1.0f : -1.0f, lamp.up, corner[i]);
				VectorNormalize(corner[i]);
			}
			solidAngle = TriangleSolidAngle(corner[0], corner[1], corner[2]) + TriangleSolidAngle(corner[0], corner[2], corner[3]);
		}
		const float fade = 1.0f - rangeSq * rangeSq;
		const float amount = share * fade * fade / (4.0f * float(M_PI)) * solidAngle;
		const float peak = amount * Q_max(lamp.color[0], Q_max(lamp.color[1], lamp.color[2]));
		if (!(peak > 0.05f * cutoff)) return;

		const int taps = tiny ? 1 : 4;
		float total = 0, seen = 0;
		vec4_t rays[4];
		int numRays = 0;
		for (int k = 0; k < taps; ++k)
		{
			vec3_t target, ray;
			VectorCopy(lamp.origin, target);
			if (!tiny)
			{
				VectorMA(target, k & 1 ? 0.57735027f : -0.57735027f, lamp.right, target);
				VectorMA(target, k & 2 ? 0.57735027f : -0.57735027f, lamp.up, target);
			}
			VectorSubtract(target, p, ray);
			const float length = VectorNormalize(ray);
			const float weight = fabsf(DotProduct(lamp.normal, ray)) / Q_max(length * length, 1e-4f);
			total += weight;
			if (tiny && centerSq > FarShadowDistance * FarShadowDistance)
			{
				const int cluster = LeafAt(p)->cluster;
				if (shadow.cluster != cluster)
				{
					shadow.cluster = cluster;
					shadow.lit = Visible(p, target);
				}
				if (!shadow.lit) continue;
			}
			else if (!Visible(p, target)) continue;
			seen += weight;
			VectorCopy(ray, rays[numRays]);
			rays[numRays++][3] = weight;
		}
		if (seen <= 0.0f) return;
		const float luminance = Luminance(lamp.color) * amount;
		for (int c = 0; c < 3; ++c) sum.rgb[c] += lamp.color[c] * amount * seen / total;
		for (int i = 0; i < numRays; ++i) sum.AddDirection(rays[i], luminance * rays[i][3] / total);
	}

	void FindClusters(BakeLamp &lamp) const
	{
		for (int k = 0; k < 5; ++k)
			for (float side : {4.0f, -4.0f})
			{
				if (side < 0 && !lamp.twoSided) continue;
				vec3_t p;
				VectorMA(lamp.origin, side, lamp.normal, p);
				if (k < 4)
				{
					VectorMA(p, k & 1 ? 0.57735027f : -0.57735027f, lamp.right, p);
					VectorMA(p, k & 2 ? 0.57735027f : -0.57735027f, lamp.up, p);
				}
				const int cluster = LeafAt(p)->cluster;
				// a sample in a wall may still see over its edge
				if (cluster < 0) { lamp.clusters.clear(); return; }
				if (std::find(lamp.clusters.begin(), lamp.clusters.end(), cluster) == lamp.clusters.end())
					lamp.clusters.push_back(cluster);
			}
	}

	static int MergeCoord(float value, int level)
	{
		return int(floorf(value / (MergeCell * float(1 << level))));
	}

	void MergeLamps()
	{
		const int count = int(lamps.size());
		merged.resize(count);
		for (int level = 0; level < MergeLevels; ++level)
		{
			std::map<std::vector<int>, std::vector<int>> cells;
			for (int n = 0; n < count; ++n)
			{
				const auto &lamp = lamps[n];
				std::vector<int> key = {lamp.group, lamp.twoSided, int(floorf(log2f(lamp.reach) * 4.0f))};
				for (int j = 0; j < 3; ++j) key.push_back(MergeCoord(lamp.origin[j], level));
				for (int j = 0; j < 3; ++j) key.push_back(int(floorf(lamp.normal[j] * 8.0f + 0.5f)));
				key.insert(key.end(), lamp.clusters.begin(), lamp.clusters.end());
				cells[key].push_back(n);
			}
			for (const auto &cell : cells)
			{
				if (cell.second.size() == 1) { merged[cell.second[0]][level] = cell.second[0]; continue; }
				BakeLamp sum = lamps[cell.second[0]];
				VectorClear(sum.origin);
				VectorClear(sum.normal);
				VectorClear(sum.color);
				float area = 0, weights = 0, reach = 0, nearReach = 0;
				for (int n : cell.second)
				{
					const auto &lamp = lamps[n];
					const float size = lamp.halfWidth * lamp.halfHeight * 4.0f, weight = size * Q_max(Luminance(lamp.color), 1e-9f);
					area += size;
					weights += weight;
					reach += weight * lamp.reach;
					nearReach = Q_max(nearReach, lamp.nearReach);
					VectorMA(sum.origin, weight, lamp.origin, sum.origin);
					VectorMA(sum.normal, weight, lamp.normal, sum.normal);
					VectorMA(sum.color, size, lamp.color, sum.color);
				}
				VectorScale(sum.origin, 1.0f / weights, sum.origin);
				VectorScale(sum.color, 1.0f / area, sum.color);
				VectorNormalize(sum.normal);
				sum.reach = reach / weights;
				sum.nearReach = nearReach;
				// the middle may lie in a wall, a lamp does not
				int middle = cell.second[0];
				for (int n : cell.second)
					if (DistanceSquared(lamps[n].origin, sum.origin) < DistanceSquared(lamps[middle].origin, sum.origin)) middle = n;
				VectorCopy(lamps[middle].origin, sum.origin);
				sum.halfWidth = sum.halfHeight = 0.5f * sqrtf(area);
				sum.halfDiagonal = sum.halfWidth * 1.41421356f;
				PerpendicularVector(sum.right, sum.normal);
				CrossProduct(sum.normal, sum.right, sum.up);
				VectorScale(sum.right, sum.halfWidth, sum.right);
				VectorScale(sum.up, sum.halfHeight, sum.up);
				for (int n : cell.second) merged[n][level] = int(lamps.size());
				lamps.push_back(sum);
			}
		}
	}

	// The coarsest lamp that is still small from everywhere in the brick
	int MergedLamp(int n, const vec3_t mins, const vec3_t maxs) const
	{
		for (int level = MergeLevels - 1; level >= 0; --level)
		{
			const float size = MergeCell * float(1 << level);
			float distanceSq = 0;
			for (int j = 0; j < 3; ++j)
			{
				const float lo = size * float(MergeCoord(lamps[n].origin[j], level));
				const float d = Q_max(0.0f, Q_max(lo - maxs[j], mins[j] - lo - size));
				distanceSq += d * d;
			}
			if (distanceSq > MergeDistance * size * MergeDistance * size) return merged[n][level];
		}
		return n;
	}

	// Clusters that any of these can see, empty = no visibility data
	static std::vector<byte> VisibleFrom(const std::vector<int> &clusters)
	{
		std::vector<byte> visible(tr.world->clusterBytes);
		for (int from : clusters)
		{
			const byte *pvs = ri.CM_ClusterPVS(from);
			if (!pvs || !tr.world->vis) return {};
			for (size_t i = 0; i < visible.size(); ++i) visible[i] |= pvs[i];
		}
		return visible;
	}

	static bool MaySee(const BakeLamp &lamp, const std::vector<byte> &visible)
	{
		if (lamp.clusters.empty() || visible.empty()) return true;
		for (int cluster : lamp.clusters)
			if (visible[cluster >> 3] & (1 << (cluster & 7))) return true;
		return false;
	}

	// A node inside a wall takes the light next to it: the filter reads it from the open side
	int SamplePoints(const vec3_t node, std::array<float, 3> *points) const
	{
		if (!InSolid(node)) { VectorCopy(node, points[0].data()); return 1; }
		int count = 0;
		for (int i = 0; i < 6 && count < 2; ++i)
		{
			VectorCopy(node, points[count].data());
			points[count][i >> 1] += i & 1 ? -step : step;
			if (!InSolid(points[count].data())) ++count;
		}
		return count;
	}
};

void BakeBrick(const BakeScene &scene, const Coord &coord, const std::vector<int> &reaching, Brick &brick)
{
	for (int j = 0; j < 3; ++j) brick.coord[j] = coord[j];
	std::vector<std::array<float, 3>> points(2 * BrickCells);
	int counts[BrickCells];
	std::vector<int> clusters;
	for (int cell = 0; cell < BrickCells; ++cell)
	{
		const int local[3] = {cell % BrickNodes, cell / BrickNodes % BrickNodes, cell / (BrickNodes * BrickNodes)};
		vec3_t node;
		for (int j = 0; j < 3; ++j) node[j] = (coord[j] * BrickNodes + local[j]) * scene.step;
		counts[cell] = scene.SamplePoints(node, &points[2 * cell]);
		for (int i = 0; i < counts[cell]; ++i) clusters.push_back(LeafAt(points[2 * cell + i].data())->cluster);
	}
	if (clusters.empty()) return;
	std::sort(clusters.begin(), clusters.end());
	clusters.erase(std::unique(clusters.begin(), clusters.end()), clusters.end());
	vec3_t mins, maxs;
	for (int j = 0; j < 3; ++j)
	{
		mins[j] = float(coord[j] * BrickNodes - 1) * scene.step;
		maxs[j] = float((coord[j] + 1) * BrickNodes) * scene.step;
	}
	const std::vector<byte> visible = BakeScene::VisibleFrom(clusters);
	std::vector<int> lamps;
	for (int n : reaching)
		if (scene.MaySee(scene.lamps[n], visible)) lamps.push_back(scene.MergedLamp(n, mins, maxs));
	std::sort(lamps.begin(), lamps.end());
	lamps.erase(std::unique(lamps.begin(), lamps.end()), lamps.end());
	std::vector<int> groups;
	for (int lamp : lamps)
		if (std::find(groups.begin(), groups.end(), scene.lamps[lamp].group) == groups.end())
			groups.push_back(scene.lamps[lamp].group);
	std::sort(groups.begin(), groups.end());
	std::vector<std::vector<Node>> nodes(groups.size(), std::vector<Node>(BrickCells));
	for (int n : lamps)
	{
		const auto &lamp = scene.lamps[n];
		auto &layer = nodes[std::lower_bound(groups.begin(), groups.end(), lamp.group) - groups.begin()];
		FarShadow shadows[BrickCells / 8];
		for (int cell = 0; cell < BrickCells; ++cell)
		{
			const int x = cell % BrickNodes / 2, y = cell / BrickNodes % BrickNodes / 2, z = cell / (BrickNodes * BrickNodes) / 2;
			auto &shadow = shadows[(z * BrickNodes / 2 + y) * BrickNodes / 2 + x];
			for (int i = 0; i < counts[cell]; ++i) scene.Add(lamp, points[2 * cell + i].data(), shadow, layer[cell]);
		}
	}
	for (int cell = 0; cell < BrickCells; ++cell)
		if (counts[cell] > 1)
			for (auto &layer : nodes)
			{
				for (float &value : layer[cell].rgb) value /= counts[cell];
				for (auto &lobe : layer[cell].lobe) for (float &value : lobe) value /= counts[cell];
			}
	for (size_t i = 0; i < groups.size(); ++i)
	{
		float peak = 0;
		for (const auto &node : nodes[i]) peak = Q_max(peak, Q_max(node.rgb[0], Q_max(node.rgb[1], node.rgb[2])));
		if (peak < scene.cutoff) continue;
		Layer layer;
		layer.group = uint16_t(groups[i]);
		layer.data.resize(LayerBytes);
		for (int cell = 0; cell < BrickCells; ++cell) EncodeNode(nodes[i][cell], layer.data.data(), cell);
		brick.layers.push_back(std::move(layer));
	}
	if (brick.layers.size() > 255) brick.layers.resize(255);
}

void Bake_f()
{
	if (!tr.world || !tr.world->nodes)
	{
		ri.Printf(PRINT_ALL, "Light field: no map\n");
		return;
	}
	const int step = ri.Cmd_Argc() > 1 ? atoi(ri.Cmd_Argv(1)) : DefaultStep;
	const float cutoff = ri.Cmd_Argc() > 2 ? atof(ri.Cmd_Argv(2)) : 0.00005f;
	if (step < 16 || step > 200 || !(cutoff > 0))
	{
		ri.Printf(PRINT_ALL, "usage: r_lightFieldBake [node distance 16-200] [darkest brick peak]\n");
		return;
	}
	R_IssuePendingRenderCommands();
	const auto start = std::chrono::steady_clock::now();
	const auto seconds = [&] { return std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count(); };

	lightFieldSources_t sources;
	R_LightFieldCollect(sources);
	BakeScene scene;
	scene.step = float(step);
	scene.cutoff = cutoff;
	for (const auto &emitter : sources.emitters)
	{
		const dlight_t &light = emitter.light;
		BakeLamp lamp;
		lamp.reach = Q_max(light.radius - light.areaHalfDiagonal, 1.0f);
		const bool blinks = !sources.groups[emitter.group].shader.empty();
		lamp.nearReach = NearDistance(scene.step, lamp.reach, blinks);
		if (!blinks && lamp.reach <= lamp.nearReach) continue;	// stays live
		VectorCopy(light.origin, lamp.origin);
		VectorCopy(light.color, lamp.color);
		CrossProduct(light.areaRight, light.areaUp, lamp.normal);
		VectorNormalize(lamp.normal);
		VectorScale(light.areaRight, light.halfWidth, lamp.right);
		VectorScale(light.areaUp, light.halfHeight, lamp.up);
		lamp.halfWidth = light.halfWidth;
		lamp.halfHeight = light.halfHeight;
		lamp.halfDiagonal = light.areaHalfDiagonal;
		lamp.twoSided = (light.areaFlags & AREALIGHT_TWO_SIDED) != 0;
		lamp.group = emitter.group;
		scene.FindClusters(lamp);
		scene.lamps.push_back(lamp);
	}

	const int numLamps = int(scene.lamps.size());
	scene.MergeLamps();

	std::vector<float> positions;
	for (int i = 0; i < tr.world->numWorldSurfaces; ++i)
	{
		const msurface_t &surface = tr.world->surfaces[i];
		if (!surface.data || !surface.shader || surface.waterKey) continue;
		const shader_t *shader = surface.shader->remappedShader ? surface.shader->remappedShader : surface.shader;
		// cutouts let the light through, a lamp must not hide itself
		if (shader->sort != SS_OPAQUE || shader->isSky || shader->depthPrepass != DEPTHPREPASS_SIMPLE || shader->numDeforms ||
			shader->foliageHint != FOLIAGE_NONE || R_LightFieldEmissive(shader)) continue;
		R_RtAppendBspSurface(&surface, positions);
	}
	const int numTriangles = int(positions.size() / 9);
	if (numTriangles && !RtBvh_Build(positions.data(), numTriangles, &scene.bvh))
	{
		ri.Printf(PRINT_WARNING, "Light field: the map has too many triangles (%d)\n", numTriangles);
		return;
	}
	scene.triangles.resize(numTriangles);
	if (numTriangles) RtBvh_PackTriangles(&scene.bvh, positions.data(), scene.triangles.data());

	std::map<Coord, std::vector<int>> work;
	const float size = scene.step * BrickNodes;
	for (int n = 0; n < numLamps; ++n)
	{
		const auto &lamp = scene.lamps[n];
		int lo[3], hi[3];
		for (int j = 0; j < 3; ++j)
		{
			const float extent = lamp.reach + fabsf(lamp.right[j]) + fabsf(lamp.up[j]);
			lo[j] = int(floorf(Q_max(lamp.origin[j] - extent, tr.world->nodes[0].mins[j]) / size));
			hi[j] = int(floorf(Q_min(lamp.origin[j] + extent, tr.world->nodes[0].maxs[j]) / size));
		}
		for (int z = lo[2]; z <= hi[2]; ++z)
			for (int y = lo[1]; y <= hi[1]; ++y)
				for (int x = lo[0]; x <= hi[0]; ++x)
				{
					// nearest point of the brick
					const int c[3] = {x, y, z};
					float distanceSq = 0;
					for (int j = 0; j < 3; ++j)
					{
						const float d = lamp.origin[j] - Com_Clamp(c[j] * size, (c[j] + 1) * size, lamp.origin[j]);
						distanceSq += d * d;
					}
					const float reach = lamp.reach + lamp.halfDiagonal;
					if (distanceSq < reach * reach) work[{x, y, z}].push_back(n);
				}
	}
	std::vector<std::pair<Coord, std::vector<int>>> jobs(work.begin(), work.end());
	std::vector<Brick> bricks(jobs.size());
	ri.Printf(PRINT_ALL, "Light field: %s, %d lamps of %d, %d groups, %d entities, %d triangles, %d bricks\n", tr.world->baseName,
		numLamps, int(sources.emitters.size()), int(sources.groups.size()), int(sources.instances.size()),
		numTriangles, int(jobs.size()));
	R_ParallelForEach(int(jobs.size()), 1, [&](int begin, int end) {
		for (int i = begin; i < end; ++i) BakeBrick(scene, jobs[i].first, jobs[i].second, bricks[i]);
	});

	std::map<Coord, std::vector<const Brick *>> regions;
	int kept = 0, layers = 0;
	for (const auto &brick : bricks)
	{
		if (brick.layers.empty()) continue;
		++kept;
		layers += int(brick.layers.size());
		regions[{FloorDiv(brick.coord[0], RegionBricks), FloorDiv(brick.coord[1], RegionBricks),
			FloorDiv(brick.coord[2], RegionBricks)}].push_back(&brick);
	}
	std::vector<std::pair<Coord, std::vector<const Brick *>>> packing(regions.begin(), regions.end());
	std::vector<std::vector<uint8_t>> packed(packing.size());
	R_ParallelForEach(int(packing.size()), 1, [&](int begin, int end) {
		for (int i = begin; i < end; ++i) packed[i] = PackRegion(packing[i].second);
	});
	const std::string path = std::string("lightfield/") + tr.world->baseName + "/";
	std::map<Coord, uint32_t> files;
	uint64_t bytes = 0;
	for (size_t i = 0; i < packed.size(); ++i)
	{
		ri.FS_WriteFile(RegionPath(path, packing[i].first).c_str(), packed[i].data(), int(packed[i].size()));
		files[packing[i].first] = uint32_t(packed[i].size());
		bytes += packed[i].size();
	}
	WriteIndex(path, step, sources, files);
	ri.Printf(PRINT_ALL, "LIGHTFIELD map=%s step=%d lamps=%d groups=%d entities=%d bricks=%d layers=%d files=%d bytes=%.0f seconds=%.1f\n",
		tr.world->baseName, step, numLamps, int(sources.groups.size()), int(sources.instances.size()), kept,
		layers, int(files.size()), double(bytes), seconds());
	Unload();
}

void Stats_f()
{
	Field &f = s_field;
	int resident = 0, animated = 0, layers = 0;
	for (const auto &slot : f.slots)
	{
		resident += slot.data != nullptr;
		animated += slot.data && slot.animated;
		if (slot.data) layers += int(slot.data->layers.size());
	}
	int on = 0;
	for (char state : f.instanceOn) on += state != 0;
	ri.Printf(PRINT_ALL, "LIGHTFIELDSTATS active=%d step=%d regions=%d/%d bricks=%d animated=%d layers=%d groups=%d entities=%d on=%d "
		"here=%d moved=%d updateMs=%.3f worstMs=%.3f uploads=%d worstUploads=%d\n", f.active, f.step, int(f.regions.size()),
		int(f.files.size()), resident, animated, layers, int(f.sources.groups.size()), int(f.instanceOn.size()), on,
		int(f.ownedEntities.size()), f.moved, f.updateMs, f.worstMs, f.uploads, f.worstUploads);
	for (size_t i = 1; i < f.sources.groups.size(); ++i)
		if (f.sources.groups[i].instance < 0 || f.instanceEntity[f.sources.groups[i].instance])
			ri.Printf(PRINT_ALL, "  %s%s %.2f %.2f %.2f\n", f.sources.groups[i].shader.empty() ? "constant" : f.sources.groups[i].shader.c_str(),
				f.sources.groups[i].instance < 0 ? "" : " (entity)", f.factors[3 * i], f.factors[3 * i + 1], f.factors[3 * i + 2]);
	f.worstMs = 0;
	f.worstUploads = 0;
}
} // namespace

void R_LightFieldUpdate(const trRefdef_t *refdef, const viewParms_t *view, bool enabled)
{
	Field &f = s_field;
	const bool wanted = enabled && r_volumetricFogLightField && r_volumetricFogLightField->integer && tr.world && !R_FogMixActive();
	if (wanted) EnsureLoaded();
	if (!wanted || !f.step)
	{
		if (f.active) { f.active = false; ++s_generation; }
		return;
	}
	const float *origin = view->ori.origin;
	f.numPlanes = (view->flags & VPF_FARPLANEFRUSTUM) ? 5 : 4;
	std::copy_n(view->frustum, f.numPlanes, f.frustum);
	const bool main = !view->isPortal && !view->isSkyPortal;
	if (main && f.lastFrame != backEndData->realFrameNumber)
	{
		const auto start = std::chrono::steady_clock::now();
		f.lastFrame = backEndData->realFrameNumber;
		if (f.settings != R_LightFieldSourceSettings())
		{
			if (!f.warned)
				ri.Printf(PRINT_WARNING, "Light field: computed with other fog lamp settings, all lamps are live\n");
			f.warned = true;
			if (f.active) { f.active = false; ++s_generation; }
			return;
		}
		f.uploads = 0;
		if (!f.color)
		{
			f.color = R_CreateImage3D("*lightFieldColor", nullptr, WindowBricks[0] * BrickNodes, WindowBricks[1] * BrickNodes,
				WindowBricks[2] * BrickNodes, GL_RGB9_E5, IMGFLAG_NONE);
			f.lobes = R_CreateImage3D("*lightFieldLobes", nullptr, WindowBricks[0] * BrickNodes, WindowBricks[1] * BrickNodes,
				SlabNodes * Lobes, GL_RGBA16F, IMGFLAG_NONE);
		}
		UpdateLamps(refdef, origin);
		UpdateWindow(origin);
		if (!f.active) { f.active = true; ++s_generation; }
		f.updateMs = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count();
		f.worstMs = Q_max(f.worstMs, f.updateMs);
		f.worstUploads = Q_max(f.worstUploads, f.uploads);
	}
}

float R_LightFieldLiveRange(const dlight_t &light)
{
	if (!s_field.active || light.areaType != DLIGHT_RECT) return 0;
	if (!(light.areaFlags & LIGHTFIELD_LAMP) && (light.areaId < 0 || !R_LightFieldAreaLight(light.areaId))) return 0;
	const bool blinks = (light.areaFlags & LIGHTFIELD_BLINKS) != 0;
	const float reach = light.radius - light.areaHalfDiagonal;
	const float nearReach = NearDistance(float(s_field.step), reach, blinks);
	return blinks || reach > nearReach ? nearReach : 0;
}

int R_LightFieldBspArea(const dlight_t &light)
{
	vec3_t normal;
	CrossProduct(light.areaRight, light.areaUp, normal);
	for (float distance : {4.0f, 16.0f, -4.0f, -16.0f})	// the panel may lie in a wall
	{
		vec3_t p;
		VectorMA(light.origin, distance, normal, p);
		const mnode_t *leaf = LeafAt(p);
		if (leaf->cluster >= 0 && leaf->area >= 0 && leaf->area < MAX_MAP_AREA_BYTES * 8) return leaf->area;
	}
	return -1;
}

bool R_LightFieldLampCutOff(const dlight_t &light)
{
	return s_field.active && ((light.areaFlags & LIGHTFIELD_LAMP) || (light.areaId >= 0 && R_LightFieldAreaLight(light.areaId))) &&
		CutOff(R_LightFieldBspArea(light));
}

bool R_LightFieldOwnsMaterial(const char *shader) { return s_field.active && s_field.materials.count(shader); }
bool R_LightFieldLampHidden(const dlight_t &light)
{
	const float nearReach = R_LightFieldLiveRange(light);
	return nearReach > 0 && (R_LightFieldLampCutOff(light) ||
		R_CullPointAndRadiusEx(light.origin, nearReach + light.areaHalfDiagonal, s_field.frustum, s_field.numPlanes) == CULL_OUT);
}
bool R_LightFieldOwnsSurface(int worldSurface) { return s_field.active && s_field.surfaces.count(worldSurface); }
bool R_LightFieldOwnsEntity(int entityNum) { return s_field.active && s_field.ownedEntities.count(entityNum); }
unsigned R_LightFieldGeneration() { return s_generation; }

void RB_LightFieldBind(shaderProgram_t *program)
{
	const Field &f = s_field;
	vec4_t origin = {}, extent = {0, 0, 0, 1};
	if (f.active)
	{
		for (int j = 0; j < 3; ++j)
		{
			origin[j] = f.center[j] * BrickSize();
			// the outermost bricks change when the camera moves on
			extent[j] = (WindowBricks[j] / 2 - 1) * BrickSize();
		}
		origin[3] = 1.0f / f.step;
		extent[3] = BrickSize();
		GL_BindToTMU(f.color, TB_LIGHTFIELD_COLOR);
		GL_BindToTMU(f.lobes, TB_LIGHTFIELD_LOBES);
	}
	GLSL_SetUniformVec4(program, UNIFORM_LIGHTFIELDORIGIN, origin);
	GLSL_SetUniformVec4(program, UNIFORM_LIGHTFIELDEXTENT, extent);
}

void R_LightFieldSetSamplers(shaderProgram_t *program)
{
	GLSL_SetUniformInt(program, UNIFORM_LIGHTFIELDCOLOR, TB_LIGHTFIELD_COLOR);
	GLSL_SetUniformInt(program, UNIFORM_LIGHTFIELDLOBES, TB_LIGHTFIELD_LOBES);
}

void R_LightFieldRegister()
{
	r_volumetricFogLightField = R_CvarInt("r_volumetricFogLightField", "1", CVAR_ARCHIVE, 0, 1,
		"Froxel fog: fixed lamps from the precomputed light field of the map (r_lightFieldBake), live only close to them");
#ifdef REND2_SP
	ri.Cmd_AddCommand("r_lightFieldBake", Bake_f);
	ri.Cmd_AddCommand("r_lightFieldStats", Stats_f);
#else
	ri.Cmd_AddCommand("r_lightFieldBake", Bake_f, "Compute the light field of the loaded map: [node distance] [darkest brick peak]");
	ri.Cmd_AddCommand("r_lightFieldStats", Stats_f, "State of the light field around the camera");
#endif
}

void R_LightFieldWorldLoaded()
{
	Unload();
}

void R_LightFieldShutdown()
{
	if (r_volumetricFogLightField)
	{
		ri.Cmd_RemoveCommand("r_lightFieldBake");
		ri.Cmd_RemoveCommand("r_lightFieldStats");
	}
	Unload();
	s_field.color = s_field.lobes = nullptr;
}
