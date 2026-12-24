// SP-only private froxel input. Included by tr_volumetric.cpp.
#ifdef REND2_SP
namespace {
constexpr int BeamLimit = 12;
constexpr int BeamShadowSize = 8;
constexpr int BeamPlanes = 10;
constexpr int BeamFaces = 12;
constexpr int BeamTetrahedra = BeamPlanes + 6 + BeamShadowSize * BeamShadowSize / 4;
constexpr int BeamTexels = BeamTetrahedra + BeamFaces * 3;
constexpr float BeamTag = -8192.f;
using BeamPoint = std::array<float, 3>;
using BeamPlane = std::array<float, 4>;

struct BeamShape {
	int surface;
	std::string shader;
	std::array<BeamPoint, 8> vertices;
	std::array<int, 4> mouth, tip;
	std::array<int, 24> triangles;
};
struct BeamAsset {
	std::string hash;
	std::string status = "not loaded";
	std::vector<BeamShape> shapes;
};
struct BeamPlacement {
	int entity;
	std::string model;
	BeamPoint origin;
};
struct BeamRayStats {
	int startSolid = 0, open = 0, clear = 0;
};
struct BeamReport {
	const BeamShape *shape;
	int entity;
	std::string id;
	const char *reason;
	BeamRayStats original{}, visible{};
	int mountBrush = -1;
	float mountExit = 0.f;
	const char *mountResult = nullptr;
	bool sampled = false;
};
struct BeamHull {
	std::array<BeamPlane, BeamTexels> texels;
	std::array<BeamPoint, 8> vertices;
	BeamPoint center, mouth, tip;
	float radius, top;
};
struct BeamChoice {
	const BeamShape *shape;
	const void *surface;
	int slot, entity;
	size_t report;
	float score, shadowStart;
	BeamHull hull;
	const LightScene::Source *source;
};
struct BeamShadow {
	std::array<BeamPlane, 6> rim;
	std::array<BeamPlane, BeamShadowSize * BeamShadowSize / 4> depth;
	uint64_t occluders = 0;
	float start = 0.f, mountExit = 0.f;
	int mountBrush = -1;
	const char *mountResult = nullptr;
	BeamRayStats original{}, visible{};
	bool usable = false;
};
struct BeamBrush {
	BeamPoint center;
	float radius;
	uint64_t revision;
};

cvar_t *beamDust, *beamHideOnly, *beamMountExit;
refBeamMountImport_t beamMountImports{};
int beamMountModeRevision = -1;
bool beamLibraryRead;
const char *beamLibraryStatus = "not loaded";
std::map<std::string, BeamAsset> beamAssets;
std::unordered_map<const mdvModel_t *, const BeamAsset *> beamModels;
const world_t *beamWorld;
const BeamAsset *beamWorldAsset;
std::vector<BeamPlacement> beamPlacements;
LightScene::View beamScene;
std::map<int, std::vector<const LightScene::Source *>> beamEntitySources, beamSurfaceSources;
std::vector<BeamReport> beamReports;
std::vector<BeamChoice> beamCandidates, beamChosen;
std::map<std::pair<int, int>, BeamShadow> beamShadows;
std::vector<BeamBrush> beamBrushes;
std::vector<std::pair<int, const void *>> beamHidden;
int beamFrame = -1;
const trRefEntity_t *beamViewEntities;
unsigned beamHistory;
double beamMsec;
int beamShadowBuilds;
const char *beamViewStatus = "waiting for view";

std::string BeamPath(const char *text)
{
	std::string path = text ? text : "";
	for (char &c : path)
		c = c == '\\' ? '/' : c >= 'A' && c <= 'Z' ? char(c - 'A' + 'a') : c;
	return path;
}

bool BeamShader(const shader_t *shader, const BeamShape &shape)
{
	if (!shader)
		return false;
	if (shader->remappedShader)
		shader = shader->remappedShader;
	if (shader->defaultShader || Q_stricmp(shader->name, shape.shader.c_str()))
		return false;
	bool additive = false;
	for (int i = 0; i < shader->numUnfoggedPasses; ++i)
	{
		const auto *stage = shader->stages[i];
		if (!stage)
			continue;
		const unsigned blend = stage->stateBits & (GLS_SRCBLEND_BITS | GLS_DSTBLEND_BITS);
		if (blend != (GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE) || (stage->stateBits & GLS_DEPTHMASK_TRUE))
			return false;
		additive = true;
	}
	return additive;
}

template<size_t N>
bool BeamIndices(yyjson_val *array, std::array<int, N> &out)
{
	if (yyjson_arr_size(array) != N)
		return false;
	for (size_t i = 0; i < N; ++i)
	{
		auto *value = yyjson_arr_get(array, i);
		if (!yyjson_is_uint(value) || yyjson_get_uint(value) >= 8)
			return false;
		out[i] = int(yyjson_get_uint(value));
	}
	return true;
}

bool BeamDecodeShape(yyjson_val *value, BeamShape &shape)
{
	auto *index = yyjson_obj_get(value, "surface");
	const char *shader = yyjson_get_str(yyjson_obj_get(value, "shader"));
	if (!yyjson_is_uint(index) || yyjson_get_uint(index) >= 1u << 24 || !shader)
		return false;
	shape.surface = int(yyjson_get_uint(index));
	shape.shader = BeamPath(shader);
	if (shape.shader != "models/map_objects/imp_mine/minelamp_on" &&
		shape.shader != "models/map_objects/wedge/minelamp_on2")
		return false;
	if (!BeamIndices(yyjson_obj_get(value, "near"), shape.mouth) ||
		!BeamIndices(yyjson_obj_get(value, "far"), shape.tip) ||
		!BeamIndices(yyjson_obj_get(value, "triangles"), shape.triangles))
		return false;
	int rings = 0;
	for (int i = 0; i < 4; ++i)
		rings |= (1 << shape.mouth[i]) | (1 << shape.tip[i]);
	if (rings != 255)
		return false;
	auto *vertices = yyjson_obj_get(value, "vertices");
	if (yyjson_arr_size(vertices) != shape.vertices.size())
		return false;
	for (size_t i = 0; i < shape.vertices.size(); ++i)
	{
		auto *point = yyjson_arr_get(vertices, i);
		if (yyjson_arr_size(point) != 3)
			return false;
		for (int j = 0; j < 3; ++j)
		{
			auto *coordinate = yyjson_arr_get(point, j);
			const double n = yyjson_get_num(coordinate);
			if (!yyjson_is_num(coordinate) || !std::isfinite(n) || fabs(n) > 1048576.)
				return false;
			shape.vertices[i][j] = float(n);
		}
	}
	return true;
}

void BeamReadLibrary()
{
	if (beamLibraryRead)
		return;
	beamLibraryRead = true;
	void *bytes = nullptr;
	const long size = ri.FS_ReadFile("lighting/beam-shapes.json", &bytes);
	beamLibraryStatus = size < 0 ? "package missing" : "invalid library";
	if (!bytes)
		return;
	std::unique_ptr<yyjson_doc, decltype(&yyjson_doc_free)> doc(
		size > 0 && size <= 1024 * 1024 ? yyjson_read(static_cast<char *>(bytes), size, 0) : nullptr,
		yyjson_doc_free);
	ri.FS_FreeFile(bytes);
	if (!doc)
		return;
	auto *root = yyjson_doc_get_root(doc.get());
	auto *version = yyjson_obj_get(root, "version");
	auto *assets = yyjson_obj_get(root, "assets");
	if (!yyjson_is_uint(version) || yyjson_get_uint(version) != 1 ||
		!yyjson_is_obj(assets) || yyjson_obj_size(assets) > 256)
		return;

	size_t index, count;
	yyjson_val *key, *value;
	yyjson_obj_foreach(assets, index, count, key, value)
	{
		const std::string path = BeamPath(yyjson_get_str(key));
		const char *hash = yyjson_get_str(yyjson_obj_get(value, "sha256"));
		const char *space = yyjson_get_str(yyjson_obj_get(value, "space"));
		const bool model = path.size() > 4 && path.compare(path.size()-4, 4, ".md3") == 0;
		const bool world = path.size() > 4 && path.compare(path.size()-4, 4, ".bsp") == 0;
		auto *shapes = yyjson_obj_get(value, "beams");
		if ((!model && !world) || !space || strcmp(space, model ? "model" : "world") ||
			!hash || strlen(hash) != 64 || strspn(hash, "0123456789abcdef") != 64 ||
			!yyjson_arr_size(shapes) || yyjson_arr_size(shapes) > 128)
			continue;
		BeamAsset asset;
		asset.hash = hash;
		size_t row, rows;
		yyjson_val *record;
		yyjson_arr_foreach(shapes, row, rows, record)
		{
			BeamShape shape{};
			if (!BeamDecodeShape(record, shape) ||
				std::any_of(asset.shapes.begin(), asset.shapes.end(), [&](const BeamShape &other) {
					return shape.surface == other.surface;
				}))
				break;
			asset.shapes.push_back(std::move(shape));
		}
		if (asset.shapes.size() == yyjson_arr_size(shapes))
			beamAssets.emplace(path, std::move(asset));
	}
	if (!beamAssets.empty())
		beamLibraryStatus = "version 1";
}

BeamAsset *BeamVerify(const char *path, const void *bytes, long size)
{
	BeamReadLibrary();
	const auto found = beamAssets.find(BeamPath(path));
	if (found == beamAssets.end())
		return nullptr;
	void *file = nullptr;
	if (!bytes || size <= 0)
	{
		size = ri.FS_ReadFile(path, &file);
		bytes = file;
	}
	const bool matches = bytes && size > 0 && LightScene::Hash(bytes, size) == found->second.hash;
	if (file)
		ri.FS_FreeFile(file);
	found->second.status = matches ? "verified" : "resource SHA-256 mismatch";
	return matches ? &found->second : nullptr;
}

void BeamReadPlacements(const char *text)
{
	COM_BeginParseSession();
	for (int entity = 0; text && !strcmp(COM_Parse(&text), "{"); ++entity)
	{
		BeamPlacement placement{entity, {}, {}};
		while (text)
		{
			const std::string key = COM_Parse(&text);
			if (key.empty() || key == "}")
				break;
			const char *value = COM_Parse(&text);
			if (key == "model")
				placement.model = BeamPath(value);
			else if (key == "origin")
				sscanf(value, "%f %f %f", &placement.origin[0], &placement.origin[1], &placement.origin[2]);
		}
		if (beamAssets.count(placement.model))
			beamPlacements.push_back(std::move(placement));
	}
	COM_EndParseSession();
}

void BeamTransform(const BeamPoint &p, const refEntity_t *entity, BeamPoint &out)
{
	out = p;
	if (!entity)
		return;
	VectorCopy(entity->origin, out.data());
	for (int i = 0; i < 3; ++i)
		VectorMA(out.data(), p[i], entity->axis[i], out.data());
}

bool BeamMakeHull(const BeamShape &shape, const refEntity_t *entity, BeamHull &hull)
{
	hull = {};
	auto &p = hull.vertices;
	for (size_t i = 0; i < p.size(); ++i)
	{
		BeamTransform(shape.vertices[i], entity, p[i]);
		for (float component : p[i])
			if (!std::isfinite(component))
				return false;
		VectorMA(hull.center.data(), .125f, p[i].data(), hull.center.data());
	}
	hull.top = p[0][2];
	for (const auto &point : p)
	{
		hull.top = Q_max(hull.top, point[2]);
		hull.radius = Q_max(hull.radius, Distance(point.data(), hull.center.data()));
	}
	auto plane = [&](int index, int a, int b, int c) {
		vec3_t x, y;
		VectorSubtract(p[b].data(), p[a].data(), x);
		VectorSubtract(p[c].data(), p[a].data(), y);
		auto &v = hull.texels[index];
		CrossProduct(x, y, v.data());
		if (VectorNormalize(v.data()) < 1e-6f)
			return false;
		v[3] = DotProduct(v.data(), p[a].data());
		if (DotProduct(v.data(), hull.center.data()) > v[3])
		{
			VectorNegate(v.data(), v.data());
			v[3] = -v[3];
		}
		// A warped quad can protrude through one of its own triangle planes.
		// These are broad rejection planes. The tetrahedra below use the exact
		// original triangles, including their diagonals.
		for (const auto &point : p)
			v[3] = Q_max(v[3], DotProduct(v.data(), point.data()));
		return v[3] - DotProduct(v.data(), hull.center.data()) > 1e-3f;
	};
	auto tetrahedron = [&](int index, int a, int b, int c) {
		vec3_t x, y, z;
		VectorSubtract(p[a].data(), hull.center.data(), x);
		VectorSubtract(p[b].data(), hull.center.data(), y);
		VectorSubtract(p[c].data(), hull.center.data(), z);
		auto *rows = hull.texels.data() + BeamTetrahedra + 3 * index;
		CrossProduct(y, z, rows[0].data());
		const float determinant = DotProduct(x, rows[0].data());
		if (fabsf(determinant) < 1e-5f)
			return false;
		CrossProduct(z, x, rows[1].data());
		CrossProduct(x, y, rows[2].data());
		for (int r = 0; r < 3; ++r)
			VectorScale(rows[r].data(), 1.f / determinant, rows[r].data());
		vec3_t gradient;
		VectorAdd(rows[0].data(), rows[1].data(), gradient);
		VectorAdd(gradient, rows[2].data(), gradient);
		rows[0][3] = 1.f / Q_max(VectorLength(gradient), 1e-6f);
		return true;
	};
	for (int i = 0; i < 8; ++i)
		if (!plane(i, shape.triangles[3*i], shape.triangles[3*i+1], shape.triangles[3*i+2]) ||
			!tetrahedron(i, shape.triangles[3*i], shape.triangles[3*i+1], shape.triangles[3*i+2]))
			return false;
	if (!plane(8, shape.mouth[0], shape.mouth[1], shape.mouth[3]) ||
		!plane(9, shape.tip[0], shape.tip[1], shape.tip[3]))
		return false;
	for (int end = 0; end < 2; ++end)
	{
		const auto &ring = end ? shape.tip : shape.mouth;
		if (!tetrahedron(8 + 2*end, ring[0], ring[1], ring[2]) ||
			!tetrahedron(9 + 2*end, ring[0], ring[2], ring[3]))
			return false;
		auto &center = end ? hull.tip : hull.mouth;
		for (int i = 0; i < 4; ++i)
			VectorMA(center.data(), .25f, p[ring[i]].data(), center.data());
		float *origin = hull.texels[BeamPlanes + 3*end].data();
		VectorCopy(p[ring[0]].data(), origin);
		VectorSubtract(p[ring[1]].data(), origin, hull.texels[BeamPlanes + 3*end+1].data());
		VectorSubtract(p[ring[3]].data(), origin, hull.texels[BeamPlanes + 3*end+2].data());
	}
	return true;
}

const shader_t *BeamModelShader(const refEntity_t &entity, const mdvSurface_t &surface)
{
	if (entity.customShader)
		return R_GetShaderByHandle(entity.customShader);
	if (entity.customSkin > 0 && entity.customSkin < tr.numSkins)
	{
		const auto *skin = R_GetSkinByHandle(entity.customSkin);
		for (int i = 0; i < skin->numSurfaces; ++i)
			if (!strcmp(skin->surfaces[i]->name, surface.name))
				return skin->surfaces[i]->shader;
		return nullptr;
	}
	return surface.numShaderIndexes == 1 ? tr.shaders[surface.shaderIndexes[0]] : nullptr;
}

void BeamVertex(const BeamPlane *rim, float u, float v, vec3_t p)
{
	VectorMA(rim[0].data(), u, rim[1].data(), p);
	VectorMA(p, v, rim[2].data(), p);
}

// The RC records for these BSP lamps reference the lens next to the shell.
// The shell ordinal selects a single related lens; spatial proximity alone
// never assigns a light (in particular for the upper Wedge corner shells).
bool BeamBspLens(const LightScene::World &world, int surface, const LightScene::Source &source)
{
	const auto &origin = source.origin;
	if (world.map == "taspir1" && surface >= 31 && surface <= 40 && (surface - 31) % 3 == 0)
		return origin.surface == surface + 1 && origin.shader == "models/map_objects/taspir/lamp_bulb"
			&& source.id == "ore-" + std::to_string(surface + 1) + "-0";
	if (world.map == "t2_wedge" && surface >= 61 && surface <= 91 && (surface - 61) % 2 == 0)
		return origin.surface == surface - 1 && origin.shader == "models/map_objects/wedge/tank_lamp"
			&& source.id == "tank-neck-" + std::to_string(surface - 1);
	return false;
}

void BeamIndexSources(const LightScene::View &scene)
{
	if (scene == beamScene)
		return;
	beamScene = scene;
	beamEntitySources.clear();
	beamSurfaceSources.clear();
	if (!scene)
		return;
	for (const auto &source : scene->sources)
	{
		if (source.kind != "rect" && source.kind != "spot")
			continue;
		const auto &origin = source.origin;
		if (origin.entity >= 0)
			beamEntitySources[origin.entity].push_back(&source);
		if (origin.surface >= 0)
			beamSurfaceSources[origin.surface].push_back(&source);
		for (int surface : origin.surfaces)
			if (surface != origin.surface)
				beamSurfaceSources[surface].push_back(&source);
		const int companion = origin.surface + (scene->world.map == "taspir1" ? -1 : 1);
		if (BeamBspLens(scene->world, companion, source))
			beamSurfaceSources[companion].push_back(&source);
	}
}

void BeamCollectBrushes(const trRefdef_t *refdef)
{
	for (int i = 0; i < refdef->num_entities; ++i)
	{
		const auto &entity = refdef->entities[i].e;
		if (entity.reType != RT_MODEL)
			continue;
		const auto *model = R_GetModelByHandle(entity.hModel);
		if (!model || model->type != MOD_BRUSH)
			continue;
		const auto *brush = model->data.bmodel;
		BeamPoint center;
		VectorAdd(brush->bounds[0], brush->bounds[1], center.data());
		VectorScale(center.data(), .5f, center.data());
		BeamBrush bounds{};
		BeamTransform(center, &entity, bounds.center);
		const float scale = Q_max(VectorLength(entity.axis[0]),
			Q_max(VectorLength(entity.axis[1]), VectorLength(entity.axis[2])));
		bounds.radius = .5f * scale * Distance(brush->bounds[0], brush->bounds[1]);
		bounds.revision = uint64_t(entity.hModel);
		auto add = [&](const float *v) {
			for (int component = 0; component < 3; ++component)
			{
				uint32_t bits;
				Com_Memcpy(&bits, v + component, sizeof(bits));
				bounds.revision = (bounds.revision ^ bits) * 1099511628211ull;
			}
		};
		add(entity.origin);
		for (const auto &axis : entity.axis)
			add(axis);
		beamBrushes.push_back(bounds);
	}
}

void BeamClearTaspir2Mount(BeamChoice &choice, const trRefdef_t *refdef, const LightScene::View &scene)
{
	const int entity = choice.entity;
	const bool checkedFixture = (entity >= 1024 && entity <= 1027) || entity == 176 ||
		entity == 788 || entity == 789;
	if (!checkedFixture || choice.slot == REFENTITYNUM_WORLD || choice.shape->surface != 1 ||
		!(refdef->entities[choice.slot].e.renderfx & RF_STATIC_MODEL) ||
		scene->world.map != "taspir2" ||
		scene->world.bspSha256 != "11c2a02368faf274dbcd6cdad30201ecf868564829cb162e1809641c609075ca" ||
		choice.source->origin.model != "models/map_objects/taspir/lamp_rotated.md3")
		return;

	const auto asset = beamAssets.find(choice.source->origin.model);
	if (asset == beamAssets.end() ||
		asset->second.hash != "5e0f6e98a616dfaf694c3665dfa2f7c8dad55ab6c8a505d1e03c77b0a2cb3d40")
		return;

	const auto &hull = choice.hull;
	const vec3_t lens = {choice.source->center.x, choice.source->center.y, choice.source->center.z};
	const vec3_t direction = {choice.source->direction.x, choice.source->direction.y, choice.source->direction.z};
	vec3_t axis;
	VectorSubtract(hull.tip.data(), hull.mouth.data(), axis);
	const float length = VectorNormalize(axis);
	if (length < 60.f || length > 66.f || DistanceSquared(lens, hull.mouth.data()) > 1.f ||
		DotProduct(direction, axis) < .99f)
		return;

	// For these mounts the first 5.5 units cover only the audited physics_clip
	// sleeve. Keep tracing all solids from the exposed part of the same hull.
	constexpr float mountClearance = 5.5f;
	vec3_t exit;
	VectorMA(hull.mouth.data(), mountClearance, axis, exit);
	if (ri.CM_PointContents(exit, 0) & CONTENTS_SOLID)
		return;
	float radius = mountClearance;
	for (int corner : choice.shape->mouth)
		radius = Q_max(radius, mountClearance + Distance(hull.vertices[corner].data(), hull.mouth.data()));
	for (const auto &brush : beamBrushes)
	{
		const float limit = radius + brush.radius;
		if (DistanceSquared(brush.center.data(), hull.mouth.data()) <= limit * limit)
			return;
	}
	choice.shadowStart = mountClearance / length;
}

int BeamMountBrush(const BeamChoice &choice, const trRefdef_t *refdef, const LightScene::View &scene)
{
	if (!beamMountExit->integer || !beamMountImports.trace || !beamMountImports.solidRevision ||
		choice.slot == REFENTITYNUM_WORLD || scene->world.map != "hoth2" ||
		scene->world.bspSha256 != "3fc5d0a469c7246d09cb9d0be4500fc0f9a5923ca9a23fdee51aba9eceb3f71d" ||
		choice.source->origin.model != "models/map_objects/cairn/floorlight.md3" ||
		(choice.shape->surface != 5 && choice.shape->surface != 6))
		return -1;
	struct Mount { int entity, brush; vec3_t origin; float yaw; };
	static constexpr Mount mounts[] = {
		{1233, 11336, {-3752, -3408, 1000}, 135},
		{1234, 11339, {-5370, -3564, 1000}, 225},
		{1235, 11341, {-4704, 8, 956}, 315},
		{432, 11345, {5664, -2020, 928}, 180},
	};
	for (const auto &mount : mounts)
	{
		if (choice.entity != mount.entity)
			continue;
		const auto &entity = refdef->entities[choice.slot].e;
		if (!(entity.renderfx & RF_STATIC_MODEL) || DistanceSquared(entity.origin, mount.origin) > .0001f)
			return -1;
		vec3_t angles = {0, mount.yaw, 0}, axes[3];
		AnglesToAxis(angles, axes);
		for (int i = 0; i < 3; ++i)
			if (DistanceSquared(entity.axis[i], axes[i]) > .000001f)
				return -1;
		const auto asset = beamAssets.find(choice.source->origin.model);
		if (asset == beamAssets.end() ||
			asset->second.hash != "d110c6f9019f24c41cd647a81eb0b1fda7b7a1cfc5cf879931ad8a4809f7be7f" ||
			choice.source->id != "model-" + std::to_string(mount.entity) +
				(choice.shape->surface == 5 ? "-0" : "-1"))
			return -1;
		return mount.brush;
	}
	return -1;
}

using BeamDepths = decltype(BeamShadow::depth);

bool BeamUsable(const BeamDepths &depths, float start)
{
	auto depth = [&](int x, int y) {
		const int i = y * BeamShadowSize + x;
		return depths[i/4][i%4];
	};
	for (int y = 0; y + 1 < BeamShadowSize; ++y)
		for (int x = 0; x + 1 < BeamShadowSize; ++x)
			if (Q_min(Q_min(depth(x, y), depth(x+1, y)),
				Q_min(depth(x, y+1), depth(x+1, y+1))) > Q_max(.05f, start))
				return true;
	return false;
}

void BeamCountRay(BeamRayStats &stats, const trace_t &trace, float depth)
{
	stats.startSolid += trace.startsolid != qfalse;
	stats.open += depth > .05f;
	stats.clear += !trace.startsolid && trace.fraction == 1.f;
}

void BeamTryMountExit(BeamShadow &shadow, const BeamPlane *rim)
{
	if (shadow.mountBrush < 0 || shadow.usable || shadow.original.startSolid != BeamShadowSize * BeamShadowSize)
		return;
	BeamDepths corrected;
	BeamRayStats stats{};
	float exit = 0.f, firstHit = 1.f;
	for (int y = 0; y < BeamShadowSize; ++y)
		for (int x = 0; x < BeamShadowSize; ++x)
		{
			const float u = float(x) / (BeamShadowSize-1), v = float(y) / (BeamShadowSize-1);
			vec3_t mouth, tip;
			BeamVertex(rim, u, v, mouth);
			BeamVertex(rim + 3, u, v, tip);
			trace_t trace{};
			float rayExit;
			shadow.mountResult = "mouth or exit differs from audited mount";
			if (!beamMountImports.trace(&trace, mouth, tip, shadow.mountBrush, &rayExit))
				return;
			shadow.mountResult = "another solid overlaps mount exit";
			if (trace.startsolid)
				return;
			const int i = y * BeamShadowSize + x;
			corrected[i/4][i%4] = trace.fraction;
			BeamCountRay(stats, trace, trace.fraction);
			exit = Q_max(exit, rayExit);
			firstHit = Q_min(firstHit, trace.fraction);
		}
	// Start after every exit. Keep the original shell if the new start
	// would cross any other hit, even on a single sample.
	if (firstHit <= exit)
		return;
	shadow.mountResult = "cleared verified mount";
	shadow.mountExit = exit;
	shadow.visible = stats;
	shadow.depth = corrected;
	shadow.usable = BeamUsable(shadow.depth, exit);
}

bool BeamVisibility(BeamChoice &choice, int mountBrush, BeamReport &report)
{
	const auto key = std::make_pair(choice.entity, choice.shape->surface);
	const auto *rim = choice.hull.texels.data() + BeamPlanes;
	auto &shadow = beamShadows[key];
	uint64_t occluders = 0;
	if (mountBrush >= 0)
	{
		vec3_t mins, maxs;
		ClearBounds(mins, maxs);
		// The shadow grid uses parallelograms even for warped authored rims.
		// Bound its actual rays, including the reconstructed fourth corners.
		for (int end = 0; end < 2; ++end)
			for (int corner = 0; corner < 4; ++corner)
			{
				vec3_t point;
				BeamVertex(rim + 3 * end, float(corner & 1), float(corner >> 1), point);
				AddPointToBounds(point, mins, maxs);
			}
		occluders = beamMountImports.solidRevision(mins, maxs);
	}
	else
		for (const auto &brush : beamBrushes)
		{
			const float radius = brush.radius + choice.hull.radius;
			if (DistanceSquared(brush.center.data(), choice.hull.center.data()) < radius * radius)
				occluders = (occluders ^ brush.revision) * 1099511628211ull;
		}
	if (shadow.start != choice.shadowStart || shadow.occluders != occluders ||
		shadow.mountBrush != mountBrush || !std::equal(rim, rim + 6, shadow.rim.begin()))
	{
		++beamShadowBuilds;
		shadow.occluders = occluders;
		shadow.start = choice.shadowStart;
		shadow.mountBrush = mountBrush;
		shadow.mountExit = 0.f;
		shadow.mountResult = nullptr;
		shadow.original = {};
		std::copy_n(rim, 6, shadow.rim.begin());
		for (int y = 0; y < BeamShadowSize; ++y)
			for (int x = 0; x < BeamShadowSize; ++x)
			{
				const float u = float(x) / (BeamShadowSize-1), v = float(y) / (BeamShadowSize-1);
				vec3_t mouth, tip, start, delta;
				BeamVertex(rim, u, v, mouth);
				BeamVertex(rim + 3, u, v, tip);
				VectorSubtract(tip, mouth, delta);
				VectorMA(mouth, choice.shadowStart, delta, start);
				trace_t trace{};
				ri.SV_Trace(&trace, start, vec3_origin, vec3_origin, tip, ENTITYNUM_NONE,
					CONTENTS_SOLID, G2_NOCOLLIDE, 0);
				const int i = y * BeamShadowSize + x;
				const float depth = trace.startsolid ? 0.f :
					choice.shadowStart + (1.f - choice.shadowStart) * trace.fraction;
				shadow.depth[i/4][i%4] = depth;
				BeamCountRay(shadow.original, trace, depth);
			}
		shadow.visible = shadow.original;
		shadow.usable = BeamUsable(shadow.depth, 0.f);
		BeamTryMountExit(shadow, rim);
	}
	report.sampled = true;
	report.original = shadow.original;
	report.visible = shadow.visible;
	report.mountBrush = mountBrush;
	report.mountExit = shadow.mountExit;
	report.mountResult = shadow.mountResult;
	if (!shadow.usable)
	{
		report.reason = shadow.original.startSolid ? "solid at beam mouth" : "no open beam footprint";
		return false;
	}
	choice.shadowStart = Q_max(choice.shadowStart, shadow.mountExit);
	std::copy(shadow.depth.begin(), shadow.depth.end(), choice.hull.texels.begin() + BeamPlanes + 6);
	return true;
}

void BeamAddCandidate(const BeamShape &shape, const void *surface, const shader_t *shader,
	const refEntity_t *entity, int slot, int mapEntity, const std::string &model,
	const LightScene::View &scene, const viewParms_t *view, const vec4_t heightFog, float heightTop)
{
	BeamChoice choice{&shape, surface, slot, mapEntity, beamReports.size(), 0, .005f, {}, nullptr};
	beamReports.push_back({&shape, mapEntity, {}, "shader or blend differs"});
	auto &report = beamReports.back();
	if (!BeamShader(shader, shape))
		return;
	report.reason = "no unique BSP entity";
	if (entity && mapEntity < 0)
		return;
	report.reason = "degenerate or non-convex hull";
	if (!BeamMakeHull(shape, entity, choice.hull))
		return;
	const auto &hull = choice.hull;
	vec3_t axis;
	VectorSubtract(hull.tip.data(), hull.mouth.data(), axis);
	const float length = VectorNormalize(axis);

	report.reason = "no matching RC head";
	float best = 1e30f, second = 1e30f;
	const auto &index = entity ? beamEntitySources : beamSurfaceSources;
	const auto heads = index.find(entity ? mapEntity : shape.surface);
	if (heads != index.end())
		for (const auto *head : heads->second)
		{
			const auto &source = *head;
			const auto &origin = source.origin;
			if (entity && origin.model != model)
				continue;
			const vec3_t center = {source.center.x, source.center.y, source.center.z};
			const vec3_t direction = {source.direction.x, source.direction.y, source.direction.z};
			const float cosAxis = DotProduct(axis, direction);
			const float distanceSq = DistanceSquared(center, hull.mouth.data());
			const float limit = 24.f + .15f * hull.radius;
			if (cosAxis < .55f || distanceSq > limit * limit)
				continue;
			const float angularError = 1.f - cosAxis;
			const float cost = distanceSq + 1024.f * angularError * angularError;
			if (cost < best)
			{
				second = best;
				best = cost;
				choice.source = &source;
			}
			else
				second = Q_min(second, cost);
		}
	if (!choice.source)
		return;
	report.id = choice.source->id;
	report.reason = "ambiguous RC head";
	if (second <= best + 4.f)
		return;
	report.reason = "RC Fog or Shadows channel disabled";
	const bool lens = !entity && BeamBspLens(scene->world, shape.surface, *choice.source);
	// A BSP companion lens supplies photometry to the explicit 27K input.
	// Its ordinary RC Fog/Shadows flags still apply to the independent RC input.
	if ((!lens && (!choice.source->channels[LightScene::Fog] || !choice.source->channels[LightScene::Shadows])) ||
		choice.source->fogScale <= 0 || choice.source->fogProxy)
		return;
	report.reason = "cookie mask not available for beam";
	if (!choice.source->cookiePath.empty())
		return;
	// On the Ore fixtures the original mouth overlaps its solid mounting
	// bracket. The linked, visible lens provides the actual emitting plane.
	// Use it only when it is just in front of the mouth and outside BSP solid.
	if (lens && scene->world.map == "taspir1" && length > 1.f)
	{
		const vec3_t center = {choice.source->center.x, choice.source->center.y, choice.source->center.z};
		vec3_t offset;
		VectorSubtract(center, hull.mouth.data(), offset);
		const float advance = DotProduct(axis, offset);
		if (advance > 0.f && advance <= 8.f && advance < .15f * length &&
			!(ri.CM_PointContents(center, 0) & CONTENTS_SOLID))
			choice.shadowStart = Q_max(choice.shadowStart, advance / length);
	}
	report.reason = "medium unavailable (local dust is off)";
	if ((!beamDust || beamDust->value <= 0.f) && (heightFog[0] <= 0.f ||
		(heightTop > 0.f && hull.top >= heightTop) ||
		heightFog[0] * expf(Q_min(heightFog[3], (heightFog[1] - hull.top) * heightFog[2])) < 1e-6f))
		return;

	report.reason = "outside view";
	for (int i = 0; i < 4; ++i)
		if (DotProduct(hull.center.data(), view->frustum[i].normal) - view->frustum[i].dist < -hull.radius)
			return;
	const float d2 = DistanceSquared(hull.center.data(), view->ori.origin);
	choice.score = hull.radius * hull.radius / Q_max(1.f, d2);
	report.reason = "candidate";
	beamCandidates.push_back(std::move(choice));
}
}

extern "C" Q_EXPORT void SetRefBeamMountImportsV1(const refBeamMountImport_t &imports)
{
	beamMountImports = imports;
}

void R_FogBeamLoadMD3(const char *path, const mdvModel_t *model)
{
	if (auto *asset = BeamVerify(path, nullptr, -1))
		beamModels[model] = asset;
	else
		beamModels.erase(model);
}

void R_FogBeamLoadWorld(const world_t *world, const void *bytes, long size)
{
	beamWorld = world;
	beamWorldAsset = BeamVerify(world->name, bytes, size);
	beamPlacements.clear();
	beamReports.clear();
	beamShadows.clear();
	beamHidden.clear();
	beamFrame = -1;
	beamViewStatus = "waiting for view";
	if (!beamAssets.empty())
		BeamReadPlacements(world->entityString);
}

bool R_FogBeamUniqueSurface(const world_t *world, int surface)
{
	return beamWorld == world && beamWorldAsset &&
		std::any_of(beamWorldAsset->shapes.begin(), beamWorldAsset->shapes.end(),
			[&](const BeamShape &shape) { return shape.surface == surface; });
}

bool R_FogBeamReplaced(const void *surface, int entity)
{
	return std::any_of(beamHidden.begin(), beamHidden.end(), [&](const auto &key) {
		return key.first == entity && key.second == surface;
	});
}

bool RB_FogBeamViewActive()
{
	return !beamHidden.empty() && beamFrame == backEndData->realFrameNumber &&
		beamViewEntities == backEnd.refdef.entities && backEnd.viewParms.viewParmType == VPT_MAIN &&
		!backEnd.viewParms.isPortal && (beamHideOnly->integer || s_vfl.hasLights) &&
		RB_VolumetricCompositeActive();
}

bool RB_FogBeamHide(const surfaceType_t *surface, const shader_t *shader, int entity)
{
	const void *identity = surface;
	if (*surface == SF_VBO_MDVMESH)
		identity = reinterpret_cast<const srfVBOMDVMesh_t *>(surface)->mdvSurface;
	for (const auto &choice : beamChosen)
		if (entity == choice.slot && identity == choice.surface)
			return BeamShader(shader, *choice.shape);
	return false;
}

namespace {
std::array<froxelLightRange_t, BeamLimit> beamRanges;

bool BeamTightenRange(const BeamHull &hull, const viewParms_t *view, const float *project,
	int tile, int tilesX, int tilesY, froxelLightRange_t &range)
{
	const float *matrix = view->world.modelViewMatrix;
	vec3_t mins, maxs;
	ClearBounds(mins, maxs);
	float loX = 1e30f, hiX = -1e30f, loY = 1e30f, hiY = -1e30f;
	bool crossesEye = false;
	for (const auto &vertex : hull.vertices)
	{
		vec3_t eye;
		for (int i = 0; i < 3; ++i)
			eye[i] = matrix[i] * vertex[0] + matrix[4+i] * vertex[1] +
				matrix[8+i] * vertex[2] + matrix[12+i];
		AddPointToBounds(eye, mins, maxs);
		const float w = project[3] * eye[0] + project[7] * eye[1] + project[11] * eye[2] + project[15];
		if (w <= 1.f)
		{
			crossesEye = true;
			continue;
		}
		const float x = (project[0] * eye[0] + project[4] * eye[1] + project[8] * eye[2] + project[12]) / w;
		const float y = (project[1] * eye[0] + project[5] * eye[1] + project[9] * eye[2] + project[13]) / w;
		loX = Q_min(loX, x);
		hiX = Q_max(hiX, x);
		loY = Q_min(loY, y);
		hiY = Q_max(hiY, y);
	}
	if (-mins[2] <= 0.f || -maxs[2] >= s_vf.farZ)
		return false;
	range.z0 = R_VolumetricDepthSlice(-maxs[2] - .05f);
	range.z1 = R_VolumetricDepthSlice(-mins[2] + .05f);
	VectorSet4(range.shapeMinReach, mins[0], mins[1], mins[2], .05f);
	VectorCopy(maxs, range.shapeMax);
	if (crossesEye)
		return true;

	// A half-froxel guard agrees with the cluster builder's jittered sample box.
	loX -= 1.f / s_vf.width;
	hiX += 1.f / s_vf.width;
	loY -= 1.f / s_vf.height;
	hiY += 1.f / s_vf.height;
	if (hiX < -1.f || loX > 1.f || hiY < -1.f || loY > 1.f)
		return false;
	const float xScale = float(s_vf.width) / tile, yScale = float(s_vf.height) / tile;
	range.x0 = Com_Clampi(0, tilesX-1, int(floorf((loX * .5f + .5f) * xScale)));
	range.x1 = Com_Clampi(0, tilesX-1, int(floorf((hiX * .5f + .5f) * xScale)));
	range.y0 = Com_Clampi(0, tilesY-1, int(floorf((loY * .5f + .5f) * yScale)));
	range.y1 = Com_Clampi(0, tilesY-1, int(floorf((hiY * .5f + .5f) * yScale)));
	return true;
}

void BeamResetView()
{
	beamHidden.clear();
	beamCandidates.clear();
	beamChosen.clear();
	beamBrushes.clear();
	beamReports.clear();
	beamHistory = 0;
	beamMsec = 0;
	beamShadowBuilds = 0;
	beamViewStatus = "disabled or unavailable for view";
}

void BeamSelect(const trRefdef_t *refdef, const viewParms_t *view, const float *projection,
	const vec4_t heightFog, float heightTop)
{
	BeamResetView();
	if (beamMountModeRevision != beamMountExit->modificationCount)
	{
		beamMountModeRevision = beamMountExit->modificationCount;
		beamShadows.clear();
	}
	if (R_FogMixGain(FogInputModelBeams) <= 0.f || beamWorld != tr.world ||
		view->isPortal || R_CompareSplit(RC_VOLUMETRICFOG) || r_spotLightDebug->integer >= 3 ||
		r_volumetricFogDebug->integer != 0)
		return;
	beamViewStatus = beamLibraryStatus;
	if (beamAssets.empty())
		return;
	const auto start = std::chrono::steady_clock::now();
	const auto scene = R_LightSceneSnapshot();
	BeamIndexSources(scene);
	beamViewStatus = scene ? "evaluated" : "LightScene snapshot unavailable";
	if (beamWorldAsset && r_drawworld->integer)
		for (const auto &shape : beamWorldAsset->shapes)
		{
			if (shape.surface >= beamWorld->numWorldSurfaces)
			{
				beamReports.push_back({&shape, -1, {}, "not a fixed world surface"});
				continue;
			}
			const auto &surface = beamWorld->surfaces[shape.surface];
			BeamAddCandidate(shape, surface.data, surface.shader, nullptr, REFENTITYNUM_WORLD,
				-1, {}, scene, view, heightFog, heightTop);
		}

	for (int i = 0; r_drawentities->integer && i < refdef->num_entities; ++i)
	{
		const auto &entity = refdef->entities[i].e;
		if (entity.reType != RT_MODEL || entity.renderfx & (RF_FIRST_PERSON | RF_THIRD_PERSON | RF_DEPTHHACK))
			continue;
		const auto *model = R_GetModelByHandle(entity.hModel);
		if (!model || model->type != MOD_MESH)
			continue;
		const auto *mdv = model->data.mdv[0];
		const auto verified = beamModels.find(mdv);
		if (verified == beamModels.end() || mdv->numFrames != 1)
			continue;
		// A different LOD may have different authored triangles and no verified record.
		if (std::any_of(model->data.mdv, model->data.mdv + model->numLods,
			[&](const mdvModel_t *lod) { return lod && lod != mdv; }))
			continue;
		const std::string path = BeamPath(model->name);
		int entityIndex = -1;
		for (const auto &placement : beamPlacements)
			if (placement.model == path && DistanceSquared(placement.origin.data(), entity.origin) < 1.f)
			{
				if (entityIndex >= 0)
				{
					entityIndex = -1;
					break;
				}
				entityIndex = placement.entity;
			}
		for (const auto &shape : verified->second->shapes)
		{
			if (shape.surface >= mdv->numSurfaces)
				continue;
			const auto &surface = mdv->surfaces[shape.surface];
			BeamAddCandidate(shape, &surface, BeamModelShader(entity, surface), &entity,
				i, entityIndex, path, scene, view, heightFog, heightTop);
		}
	}

	std::stable_sort(beamCandidates.begin(), beamCandidates.end(), [](const BeamChoice &a, const BeamChoice &b) {
		if (a.score != b.score)
			return a.score > b.score;
		return std::make_pair(a.entity, a.shape->surface) < std::make_pair(b.entity, b.shape->surface);
	});
	if (!beamCandidates.empty())
		BeamCollectBrushes(refdef);
	const int tile = R_VolumetricLightTileSize();
	const int x = (s_vf.width + tile - 1) / tile, y = (s_vf.height + tile - 1) / tile;
	for (auto &choice : beamCandidates)
	{
		auto &report = beamReports[choice.report];
		report.reason = "RC head claimed by another shell";
		if (std::count_if(beamCandidates.begin(), beamCandidates.end(), [&](const BeamChoice &other) {
			return choice.source == other.source;
		}) != 1)
			continue;
		++fogMixCounts[FogInputModelBeams].candidates;
		report.reason = "view budget";
		if (beamChosen.size() == BeamLimit)
		{
			++fogMixCounts[FogInputModelBeams].budget;
			continue;
		}
		auto &range = beamRanges[beamChosen.size()];
		dlight_t bounds{};
		VectorCopy(choice.hull.center.data(), bounds.origin);
		bounds.radius = choice.hull.radius;
		report.reason = "outside froxel range";
		if (!R_VolumetricLightRange(view, projection, &bounds, qfalse, tile, x, y, &range) ||
			!BeamTightenRange(choice.hull, view, projection, tile, x, y, range))
			continue;
		BeamClearTaspir2Mount(choice, refdef, scene);
		if (!BeamVisibility(choice, BeamMountBrush(choice, refdef, scene), report))
			continue;
		choice.hull.texels[BeamPlanes][3] = beamDust->value;
		choice.hull.texels[BeamPlanes + 1][3] = scene->worldUnitsPerMeter;
		choice.hull.texels[BeamPlanes + 2][3] = choice.source->kind == "rect" ?
			choice.source->size[0] * choice.source->size[1] : 0.f;
		choice.hull.texels[BeamPlanes + 3][3] = choice.source->radius;
		choice.hull.texels[BeamPlanes + 4][3] = choice.shadowStart == .005f ? 0.f : choice.shadowStart;
		report.reason = beamHideOnly->integer ? "hidden control" : "waiting for light list";
		beamHidden.emplace_back(choice.slot, choice.surface);
		beamChosen.push_back(std::move(choice));
	}
	beamViewEntities = refdef->entities;
	beamFrame = backEndData->realFrameNumber;
	beamHistory = scene ? unsigned(scene->generation) : 0;
	for (const auto &choice : beamChosen)
	{
		beamHistory = (beamHistory ^ unsigned(choice.entity + 2) ^
			unsigned(choice.shape->surface + 1) * 31337u) * 16777619u;
		const auto &report = beamReports[choice.report];
		if (report.mountExit > 0.f)
		{
			uint32_t exitBits;
			Com_Memcpy(&exitBits, &report.mountExit, sizeof(exitBits));
			beamHistory = (beamHistory ^ exitBits) * 16777619u;
		}
	}
	beamHistory = (beamHistory ^ unsigned(beamDust->modificationCount) ^
		unsigned(beamHideOnly->modificationCount) * 31337u) * 16777619u;
	beamHistory = (beamHistory ^ unsigned(beamMountModeRevision)) * 16777619u;
	beamMsec = std::chrono::duration<double, std::milli>(
		std::chrono::steady_clock::now() - start).count();
}

int BeamPackLights(vec4_t *data, froxelLightRange_t *ranges, FogLightSource *sources)
{
	if (beamHideOnly->integer)
		return 0;
	for (size_t i = 0; i < beamChosen.size(); ++i)
	{
		const auto &choice = beamChosen[i];
		const auto &source = *choice.source;
		const float physical = LightScene::LocalScale(source.kind == "rect" ? source.luminanceNits : source.peakCandela,
			beamScene->calibration == "previewEquivalent", R_PBRPhysicalToScene());
		const float gain = R_FogMixGain(FogInputModelBeams) * source.fogScale * physical;
		auto *record = data + i * FROXEL_LIGHT_TEXELS;
		VectorSet4(record[0], choice.hull.mouth[0], choice.hull.mouth[1], choice.hull.mouth[2], choice.hull.radius);
		VectorSet4(record[1], source.colorY1.x * gain, source.colorY1.y * gain, source.colorY1.z * gain,
			32768.f * (FogInputModelBeams + 1) - 1.f);
		VectorSet4(record[2], choice.hull.center[0], choice.hull.center[1], choice.hull.center[2], 0.f);
		VectorSet4(record[3], 0.f, 0.f, 0.f, BeamTag);
		VectorClear4(record[4]);
		ranges[i] = beamRanges[i];
		ranges[i].light = int(i);
		sources[i] = FogAuthored;
		beamReports[choice.report].reason = "uploaded";
	}
	fogMixCounts[FogInputModelBeams].uploaded = int(beamChosen.size());
	return int(beamChosen.size());
}

int BeamPackShapes(vec4_t *data, int lights, int beams)
{
	int offset = lights * FROXEL_LIGHT_TEXELS;
	for (int i = 0; i < beams; ++i)
	{
		data[i * FROXEL_LIGHT_TEXELS + 4][0] = float(offset);
		Com_Memcpy(data + offset, beamChosen[i].hull.texels.data(), BeamTexels * sizeof(vec4_t));
		offset += BeamTexels;
	}
	return offset;
}

void BeamStatus()
{
	const bool live = beamFrame == localFogFrame && FogUploadCurrent();
	ri.Printf(PRINT_ALL, "Fog beams map=%s library=%s view=%s selected=%d cpu=%.3fms shadowBuilds=%d\n",
		tr.world ? tr.world->baseName : "-", beamLibraryStatus, live ? beamViewStatus : "inactive",
		live ? int(beamChosen.size()) : 0, live ? beamMsec : 0., live ? beamShadowBuilds : 0);
	if (beamWorldAsset)
		ri.Printf(PRINT_ALL, "Fog beams BSP verified surfaces=%d\n", int(beamWorldAsset->shapes.size()));
	for (const auto &asset : beamAssets)
		if (strcmp(asset.second.status.c_str(), "verified") && asset.second.status != "not loaded")
			ri.Printf(PRINT_ALL, "Fog beam fallback %s: %s\n", asset.first.c_str(), asset.second.status.c_str());
	if (!live)
		return;
	for (const auto &report : beamReports)
	{
		ri.Printf(PRINT_ALL, "Fog beam %s entity=%d surface=%d id=%s: %s\n",
			!strcmp(report.reason, "uploaded") ? "replaced" :
			!strcmp(report.reason, "hidden control") ? "matched" : "fallback",
			report.entity, report.shape->surface, report.id.empty() ? "-" : report.id.c_str(), report.reason);
		if (report.sampled)
			ri.Printf(PRINT_ALL, "Fog beam rays id=%s original(solid/open/clear)=%d/%d/%d "
				"visible=%d/%d/%d mount=%d exit=%.5f %s\n",
				report.id.c_str(), report.original.startSolid, report.original.open, report.original.clear,
				report.visible.startSolid, report.visible.open, report.visible.clear, report.mountBrush,
				report.mountExit, report.mountResult ? report.mountResult : "-");
	}
}

void BeamRegister(cvar_t *(*get)(const char *, const char *, int, const char *))
{
	beamDust = get("r_vfogModelBeamDust", "0", CVAR_ARCHIVE, "Local beam dust extinction per world unit (SP, 0 off)");
	R_CvarRange(beamDust, 0.f, .01f, qfalse);
	beamHideOnly = get("r_vfogModelBeamHideOnly", "0", CVAR_CHEAT,
		"Diagnostic: hide eligible beam shells without injecting their replacement");
	R_CvarRange(beamHideOnly, 0, 1, qtrue);
	beamMountExit = get("r_vfogModelBeamMountExit", "0", 0,
		"Allow beams to exit their audited Hoth2 fixture clips (SP, 0 off)");
	R_CvarRange(beamMountExit, 0, 1, qtrue);
	ri.Cmd_AddCommand("r_vfogBeamStatus", BeamStatus);
}

void BeamShutdown()
{
	if (beamDust)
		ri.Cmd_RemoveCommand("r_vfogBeamStatus");
	BeamResetView();
	beamLibraryRead = false;
	beamLibraryStatus = "not loaded";
	beamWorld = nullptr;
	beamWorldAsset = nullptr;
	BeamIndexSources({});
	beamFrame = -1;
	beamModels.clear();
	beamPlacements.clear();
	beamShadows.clear();
	beamAssets.clear();
}
}
#else
void R_FogBeamLoadMD3(const char *, const mdvModel_t *) {}
void R_FogBeamLoadWorld(const world_t *, const void *, long) {}
bool R_FogBeamUniqueSurface(const world_t *, int) { return false; }
bool R_FogBeamReplaced(const void *, int) { return false; }
bool RB_FogBeamViewActive() { return false; }
bool RB_FogBeamHide(const surfaceType_t *, const shader_t *, int) { return false; }
#endif
