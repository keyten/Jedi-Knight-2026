// SP-only private froxel input. Included by tr_volumetric.cpp.
#ifdef REND2_SP
namespace {
constexpr int BeamLimit = 12;
constexpr int BeamShadowSize = 8;
constexpr int BeamShadowTexels = BeamShadowSize * BeamShadowSize / 4;
constexpr int BeamPlanes = 10;
constexpr int BeamFaces = 12;
constexpr int BeamTetrahedra = BeamPlanes + 6 + BeamShadowTexels;
constexpr int BeamTexels = BeamTetrahedra + BeamFaces * 3;
constexpr float BeamTag = -8192.f;
constexpr int WedgeFirstShell = 94, WedgeLensCount = 12;
constexpr char BeamLensMissing[] = "lens package missing";
constexpr char WedgeLensShader[] = "models/map_objects/taspir/lamp_bulb";
using BeamPoint = std::array<float, 3>;
using BeamPlane = std::array<float, 4>;
using BeamRayDepths = std::array<float, BeamShadowSize * BeamShadowSize>;
using BeamShadowMask = std::array<BeamPlane, BeamShadowTexels>;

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
	int lensRays = -1;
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
struct BeamLens {
	int surface = -1, mountClip = -1;
	std::string id;
	const char *status = BeamLensMissing;
	BeamHull hull;
	BeamPlane outer;
	float area = 0.f;
	float maxStart = 0.f;
};
struct BeamLensPhotometry {
	BeamPoint color;
	float nits, units;
	bool preview;
};
struct BeamChoice {
	const BeamShape *shape;
	const void *surface;
	int slot, entity;
	size_t report;
	float score, shadowStart;
	BeamHull hull;
	const LightScene::Source *source;
	const BeamLens *lens;
};
struct BeamShadow {
	std::array<BeamPlane, 6> rim;
	BeamShadowMask mask{};
	uint64_t occluders = 0;
	float start = 0.f, mountExit = 0.f;
	int mountBrush = -1;
	const char *mountResult = nullptr;
	BeamRayStats original{}, visibleStats{};
	bool visible = false;
};
struct BeamBrush {
	BeamPoint center;
	float radius;
	uint64_t revision;
};

cvar_t *beamDust, *beamDustFill, *beamHideOnly, *beamLensGain, *beamMountExit;
refBeamMountImport_t beamMountImports{};
int beamMountModeRevision = -1;
std::array<BeamLens, WedgeLensCount> beamLenses;
BeamLensPhotometry beamLensPhotometry;
RefBeamLensTrace beamLensTrace;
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

BeamLens *BeamWedgeLens(int surface)
{
	const int index = surface - WedgeFirstShell;
	if (index < 0 || index >= WedgeLensCount * 3 || index % 3)
		return nullptr;
	return &beamLenses[index / 3];
}

bool BeamMaterial(const msurface_t &surface, const char *name)
{
	const auto *shader = surface.shader;
	if (shader && shader->remappedShader)
		shader = shader->remappedShader;
	return shader && !shader->defaultShader && !Q_stricmp(shader->name, name);
}

// Intersect the original rim-to-rim ray with the verified emitting plane.
float BeamLensStart(const BeamPlane &plane, const vec3_t mouth, const vec3_t tip)
{
	const float from = plane[3] - DotProduct(plane.data(), mouth);
	const float to = DotProduct(plane.data(), tip) - plane[3];
	return from >= 0.f && to > 0.f ? from / (from + to) : -1.f;
}

bool BeamLensGeometry(BeamLens &lens, const BeamShape &shape, const drawVert_t *vertices)
{
	auto &hull = lens.hull;
	if (!BeamMakeHull(shape, nullptr, hull))
		return false;
	vec3_t axis;
	VectorSubtract(hull.tip.data(), hull.mouth.data(), axis);
	if (VectorNormalize(axis) <= 1.f)
		return false;

	float distance[2];
	BeamPlane planes[2];
	float areas[2];
	for (int side = 0; side < 2; ++side)
	{
		BeamPoint p[4], center{};
		for (int i = 0; i < 4; ++i)
			for (int j = 0; j < 3; ++j)
			{
				p[i][j] = LittleFloat(vertices[side * 4 + i].xyz[j]);
				if (!std::isfinite(p[i][j]))
					return false;
				center[j] += .25f * p[i][j];
			}
		// BSP vertex order need not follow the perimeter. The two diagonals
		// give the largest cross product of disjoint edges for these quads.
		float area = 0.f;
		for (int i = 1; i < 4; ++i)
		{
			vec3_t a, b, normal;
			VectorSubtract(p[i].data(), p[0].data(), a);
			VectorSubtract(p[1 + i % 3].data(), p[1 + (i + 1) % 3].data(), b);
			CrossProduct(a, b, normal);
			const float twiceArea = VectorNormalize(normal);
			if (.5f * twiceArea > area)
			{
				area = .5f * twiceArea;
				VectorCopy(normal, planes[side].data());
			}
		}
		if (area < .01f || DistanceSquared(center.data(), hull.mouth.data()) > 100.f)
			return false;
		for (const auto &point : p)
		{
			vec3_t delta;
			VectorSubtract(point.data(), center.data(), delta);
			if (fabsf(DotProduct(planes[side].data(), delta)) > .025f)
				return false;
		}
		if (DotProduct(planes[side].data(), axis) < 0.f)
			VectorNegate(planes[side].data(), planes[side].data());
		const float alignment = DotProduct(planes[side].data(), axis);
		if (alignment < .98f)
			return false;
		planes[side][3] = DotProduct(planes[side].data(), center.data());
		distance[side] = (planes[side][3] - DotProduct(planes[side].data(), hull.mouth.data())) / alignment;
		areas[side] = area;
	}
	const int outer = distance[0] > distance[1] ? 0 : 1;
	if (distance[1 - outer] >= 0.f || distance[outer] <= 0.f || distance[outer] > 8.f)
		return false;
	lens.outer = planes[outer];
	lens.area = areas[outer];

	// The four corner rays bound the fractional advance across the whole grid.
	const auto *rim = hull.texels.data() + BeamPlanes;
	for (int v = 0; v <= 1; ++v)
		for (int u = 0; u <= 1; ++u)
		{
			vec3_t mouth, tip;
			BeamVertex(rim, float(u), float(v), mouth);
			BeamVertex(rim + 3, float(u), float(v), tip);
			const float fraction = BeamLensStart(lens.outer, mouth, tip);
			if (fraction < 0.f || fraction > .15f || fraction * Distance(mouth, tip) > 8.f)
				return false;
			lens.maxStart = Q_max(lens.maxStart, fraction);
		}
	return true;
}

template<typename Record>
const Record *BeamBspLump(const void *bytes, long size, int lump, int &count)
{
	const auto &range = static_cast<const dheader_t *>(bytes)->lumps[lump];
	if (range.fileofs < 0 || range.fileofs > size || range.filelen < 0 ||
		range.filelen > size - range.fileofs || range.filelen % sizeof(Record))
		return nullptr;
	count = range.filelen / sizeof(Record);
	return reinterpret_cast<const Record *>(static_cast<const byte *>(bytes) + range.fileofs);
}

bool BeamValidateMount(const BeamLens &lens, const void *bsp, long bspSize)
{
	int brushCount, sideCount, shaderCount, planeCount, modelCount;
	const auto *brushes = BeamBspLump<dbrush_t>(bsp, bspSize, LUMP_BRUSHES, brushCount);
	const auto *sides = BeamBspLump<dbrushside_t>(bsp, bspSize, LUMP_BRUSHSIDES, sideCount);
	const auto *shaders = BeamBspLump<dshader_t>(bsp, bspSize, LUMP_SHADERS, shaderCount);
	const auto *planes = BeamBspLump<dplane_t>(bsp, bspSize, LUMP_PLANES, planeCount);
	const auto *models = BeamBspLump<dmodel_t>(bsp, bspSize, LUMP_MODELS, modelCount);
	if (!brushes || !sides || !shaders || !planes || !models || !modelCount ||
		lens.mountClip >= brushCount || lens.mountClip < LittleLong(models[0].firstBrush) ||
		lens.mountClip - LittleLong(models[0].firstBrush) >= LittleLong(models[0].numBrushes))
		return false;
	const auto &brush = brushes[lens.mountClip];
	const int shader = LittleLong(brush.shaderNum);
	const int first = LittleLong(brush.firstSide), count = LittleLong(brush.numSides);
	constexpr char clip[] = "textures/system/physics_clip";
	if (shader < 0 || shader >= shaderCount || Q_stricmp(shaders[shader].shader, clip) ||
		!(LittleLong(shaders[shader].contentFlags) & CONTENTS_SOLID) ||
		first < 0 || count < 4 || count > 64 || first > sideCount - count)
		return false;

	// Confirm this is the short sleeve around the lens, with no authored
	// material on its faces. Its forward exit must be near this fixture.
	const auto &hull = lens.hull;
	vec3_t axis, start, nearby;
	VectorSubtract(hull.tip.data(), hull.mouth.data(), axis);
	VectorNormalize(axis);
	VectorMA(hull.mouth.data(), lens.maxStart * Distance(hull.mouth.data(), hull.tip.data()), axis, start);
	VectorMA(start, 24.f, axis, nearby);
	bool hasExit = false;
	for (int i = first; i < first + count; ++i)
	{
		const int material = LittleLong(sides[i].shaderNum), plane = LittleLong(sides[i].planeNum);
		if (material < 0 || material >= shaderCount || plane < 0 || plane >= planeCount ||
			(Q_stricmp(shaders[material].shader, clip) && Q_stricmp(shaders[material].shader, "noshader")))
			return false;
		const auto &source = planes[plane];
		const vec3_t normal = {LittleFloat(source.normal[0]), LittleFloat(source.normal[1]), LittleFloat(source.normal[2])};
		const float dist = LittleFloat(source.dist);
		if (DotProduct(start, normal) > dist + .025f)
			return false;
		hasExit |= DotProduct(nearby, normal) > dist;
	}
	return hasExit;
}

void BeamLoadWedgeLenses(const world_t *world, const void *bsp, long bspSize)
{
	beamLenses = {};
	if (Q_stricmp(world->baseName, "t2_wedge"))
		return;
	for (int i = 0; i < WedgeLensCount; ++i)
		beamLenses[i].id = "wedge-corner-" + std::to_string(WedgeFirstShell + 3 * i);
	const auto setStatus = [](const char *status) {
		for (auto &lens : beamLenses)
			lens.status = status;
	};
	if (!beamWorldAsset)
	{
		setStatus("no verified BSP beam shapes");
		return;
	}
	void *bytes = nullptr;
	const long size = ri.FS_ReadFile("lighting/beam-lenses/t2_wedge.json", &bytes);
	if (!bytes)
		return;
	setStatus("invalid lens package");
	std::unique_ptr<yyjson_doc, decltype(&yyjson_doc_free)> doc(
		size > 0 && size <= 16384 ? yyjson_read(static_cast<char *>(bytes), size, 0) : nullptr,
		yyjson_doc_free);
	ri.FS_FreeFile(bytes);
	if (!doc)
		return;

	auto *root = yyjson_doc_get_root(doc.get());
	auto *version = yyjson_obj_get(root, "version");
	auto *bindings = yyjson_obj_get(root, "bindings");
	const char *hash = yyjson_get_str(yyjson_obj_get(root, "bspSha256"));
	auto *color = yyjson_obj_get(root, "colorY1");
	const char *calibration = yyjson_get_str(yyjson_obj_get(root, "calibration"));
	if (!yyjson_is_uint(version) || yyjson_get_uint(version) != 1 ||
		yyjson_arr_size(bindings) != WedgeLensCount || yyjson_arr_size(color) != 3 ||
		!calibration || (strcmp(calibration, "previewEquivalent") && strcmp(calibration, "physical")))
		return;
	if (!hash || beamWorldAsset->hash != hash)
	{
		setStatus("lens package BSP SHA-256 mismatch");
		return;
	}
	const auto number = [](yyjson_val *v, float limit) {
		const double n = yyjson_get_num(v);
		return yyjson_is_num(v) && n > 0. && n <= limit ? float(n) : 0.f;
	};
	auto &photo = beamLensPhotometry;
	for (int i = 0; i < 3; ++i)
		if (!(photo.color[i] = number(yyjson_arr_get(color, i), 16.f)))
			return;
	photo.nits = number(yyjson_obj_get(root, "luminanceNits"), 1e6f);
	photo.units = number(yyjson_obj_get(root, "worldUnitsPerMeter"), 4096.f);
	photo.preview = !strcmp(calibration, "previewEquivalent");
	if (!photo.nits || !photo.units)
		return;

	std::array<int, WedgeLensCount> companion{}, clips{};
	size_t index, count;
	yyjson_val *binding;
	yyjson_arr_foreach(bindings, index, count, binding)
	{
		auto *shell = yyjson_obj_get(binding, "shell");
		auto *lens = yyjson_obj_get(binding, "lens");
		auto *clip = yyjson_obj_get(binding, "mountClip");
		if (!yyjson_is_uint(shell) || !yyjson_is_uint(lens) || !yyjson_is_uint(clip) ||
			yyjson_get_uint(shell) >= 128 || !yyjson_get_uint(clip) || yyjson_get_uint(clip) >= (1u << 24))
			return;
		const int i = int(yyjson_get_uint(shell)) - WedgeFirstShell;
		if (i < 0 || i % 3 || companion[i / 3] || yyjson_get_uint(lens) != WedgeFirstShell + i - 1)
			return;
		const int brush = int(yyjson_get_uint(clip));
		if (std::find(clips.begin(), clips.end(), brush) != clips.end())
			return;
		companion[i / 3] = int(yyjson_get_uint(lens));
		clips[i / 3] = brush;
	}

	int numSurfaces, numVertices;
	if (!bsp || bspSize < sizeof(dheader_t))
		return;
	const auto *surfaces = BeamBspLump<dsurface_t>(bsp, bspSize, LUMP_SURFACES, numSurfaces);
	const auto *vertices = BeamBspLump<drawVert_t>(bsp, bspSize, LUMP_DRAWVERTS, numVertices);
	if (!surfaces || !vertices)
		return;
	for (const auto &shape : beamWorldAsset->shapes)
	{
		auto *lens = BeamWedgeLens(shape.surface);
		if (!lens)
			continue;
		const auto index = lens - beamLenses.data();
		lens->surface = companion[index];
		lens->mountClip = clips[index];
		lens->status = "lens, housing or shell material differs";
		if (shape.surface >= world->numWorldSurfaces || lens->surface >= numSurfaces ||
			!BeamMaterial(world->surfaces[lens->surface], WedgeLensShader) ||
			!BeamMaterial(world->surfaces[lens->surface - 1], "models/map_objects/taspir/lamp") ||
			!BeamShader(world->surfaces[shape.surface].shader, shape))
			continue;
		const auto &record = surfaces[lens->surface];
		const int first = LittleLong(record.firstVert);
		lens->status = "lens planes or beam axis do not match";
		if (LittleLong(record.numVerts) != 8 || first < 0 || first > numVertices - 8 ||
			!BeamLensGeometry(*lens, shape, vertices + first))
			continue;
		lens->status = "mount clip does not match";
		if (BeamValidateMount(*lens, bsp, bspSize))
			lens->status = nullptr;
	}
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
		!scene || !choice.source || choice.slot == REFENTITYNUM_WORLD || scene->world.map != "hoth2" ||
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

bool BeamBuildShadowMask(const BeamRayDepths &depths, float threshold, BeamShadowMask &mask)
{
	// Store the minimum at the upper-left ray's index. The shader addresses
	// the 7x7 footprints with the original eight-sample row stride.
	bool visible = false;
	for (int y = 0; y + 1 < BeamShadowSize; ++y)
		for (int x = 0; x + 1 < BeamShadowSize; ++x)
		{
			const int i = y * BeamShadowSize + x;
			const float blocked = Q_min(Q_min(depths[i], depths[i + 1]),
				Q_min(depths[i + BeamShadowSize], depths[i + BeamShadowSize + 1]));
			mask[i / 4][i % 4] = blocked;
			visible |= blocked > threshold;
		}
	return visible;
}

void BeamCountRay(BeamRayStats &stats, const trace_t &trace, float depth, float threshold = .05f)
{
	stats.startSolid += trace.startsolid != qfalse;
	stats.open += depth > threshold;
	stats.clear += !trace.startsolid && trace.fraction == 1.f;
}

void BeamTryMountExit(BeamShadow &shadow, const BeamPlane *rim)
{
	if (shadow.mountBrush < 0 || shadow.visible || shadow.original.startSolid != BeamShadowSize * BeamShadowSize)
		return;
	BeamRayDepths corrected;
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
			corrected[i] = trace.fraction;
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
	shadow.visibleStats = stats;
	shadow.visible = BeamBuildShadowMask(corrected, Q_max(.05f, exit), shadow.mask);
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
		std::copy_n(rim, 6, shadow.rim.begin());
		const float threshold = choice.lens ? Q_max(.05f, choice.shadowStart + .035f) : .05f;
		shadow.mountBrush = mountBrush;
		shadow.mountExit = 0.f;
		shadow.mountResult = nullptr;
		shadow.original = {};
		BeamRayDepths depths;
		for (int y = 0; y < BeamShadowSize; ++y)
			for (int x = 0; x < BeamShadowSize; ++x)
			{
				const float u = float(x) / (BeamShadowSize-1), v = float(y) / (BeamShadowSize-1);
				vec3_t mouth, tip, start;
				BeamVertex(rim, u, v, mouth);
				BeamVertex(rim + 3, u, v, tip);
				// Start at the open mouth or at the verified external lens.
				vec3_t delta;
				VectorSubtract(tip, mouth, delta);
				const float fraction = choice.lens ? BeamLensStart(choice.lens->outer, mouth, tip) : choice.shadowStart;
				VectorMA(mouth, fraction, delta, start);
				trace_t trace{};
				if (choice.lens && beamLensTrace)
					beamLensTrace(&trace, start, tip, choice.lens->mountClip);
				else
					ri.SV_Trace(&trace, start, vec3_origin, vec3_origin, tip, ENTITYNUM_NONE,
						CONTENTS_SOLID, G2_NOCOLLIDE, 0);
				const int i = y * BeamShadowSize + x;
				const float limit = trace.startsolid ? 0.f : fraction + (1.f - fraction) * trace.fraction;
				depths[i] = limit;
				BeamCountRay(shadow.original, trace, limit, threshold);
			}
		shadow.visible = BeamBuildShadowMask(depths, threshold, shadow.mask);
		shadow.visibleStats = shadow.original;
		BeamTryMountExit(shadow, rim);
	}
	if (choice.lens)
		report.lensRays = shadow.original.open;
	else
	{
		report.sampled = true;
		report.original = shadow.original;
		report.visible = shadow.visibleStats;
		report.mountBrush = mountBrush;
		report.mountExit = shadow.mountExit;
		report.mountResult = shadow.mountResult;
		if (!shadow.visible && !shadow.original.startSolid)
			report.reason = "no open beam footprint";
	}
	if (shadow.visible)
	{
		choice.shadowStart = Q_max(choice.shadowStart, shadow.mountExit);
		std::copy(shadow.mask.begin(), shadow.mask.end(), choice.hull.texels.begin() + BeamPlanes + 6);
	}
	return shadow.visible;
}

bool BeamMatchRC(BeamChoice &choice, BeamReport &report, const refEntity_t *entity,
	const std::string &model, const LightScene::View &scene, const vec3_t axis, float length)
{
	const auto &hull = choice.hull;
	report.reason = "no matching RC head";
	float best = 1e30f, second = 1e30f;
	const auto &index = entity ? beamEntitySources : beamSurfaceSources;
	const auto heads = index.find(entity ? choice.entity : choice.shape->surface);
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
		return false;
	report.id = choice.source->id;
	report.reason = "ambiguous RC head";
	if (second <= best + 4.f)
		return false;
	report.reason = "RC Fog or Shadows channel disabled";
	const bool lens = !entity && BeamBspLens(scene->world, choice.shape->surface, *choice.source);
	// A BSP companion lens supplies photometry to the explicit 27K input.
	// Its ordinary RC Fog/Shadows flags still apply to the independent RC input.
	if ((!lens && (!choice.source->channels[LightScene::Fog] || !choice.source->channels[LightScene::Shadows])) ||
		choice.source->fogScale <= 0 || choice.source->fogProxy)
		return false;
	report.reason = "cookie mask not available for beam";
	if (!choice.source->cookiePath.empty())
		return false;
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
	return true;
}

void BeamAddCandidate(const BeamShape &shape, const void *surface, const shader_t *shader,
	const refEntity_t *entity, int slot, int mapEntity, const std::string &model,
	const LightScene::View &scene, const viewParms_t *view, const vec4_t heightFog, float heightTop)
{
	const auto *corner = !entity && !beamLenses[0].id.empty() ? BeamWedgeLens(shape.surface) : nullptr;
	const auto *lens = corner && (beamLensGain->value <= 0.f ||
		corner->status == BeamLensMissing) ? nullptr : corner;
	BeamChoice choice{&shape, surface, slot, mapEntity, beamReports.size(), 0, .005f, {}, nullptr, lens};
	beamReports.push_back({&shape, mapEntity, corner ? corner->id : std::string{}, "shader or blend differs"});
	auto &report = beamReports.back();
	if (!BeamShader(shader, shape))
		return;
	report.reason = "no unique BSP entity";
	if (entity && mapEntity < 0)
		return;
	if (lens)
	{
		report.reason = lens->status;
		if (report.reason)
			return;
		report.reason = "lens or housing material differs";
		if (!BeamMaterial(beamWorld->surfaces[lens->surface], WedgeLensShader) ||
			!BeamMaterial(beamWorld->surfaces[lens->surface - 1], "models/map_objects/taspir/lamp"))
			return;
		choice.hull = lens->hull;
		choice.shadowStart = lens->maxStart;
	}
	else
	{
		report.reason = "degenerate or non-convex hull";
		if (!BeamMakeHull(shape, entity, choice.hull))
			return;
		BeamPoint axis;
		VectorSubtract(choice.hull.tip.data(), choice.hull.mouth.data(), axis.data());
		const float length = VectorNormalize(axis.data());
		if (!BeamMatchRC(choice, report, entity, model, scene, axis.data(), length))
		{
			if (corner && !choice.source)
				report.reason = beamLensGain->value <= 0.f ? "lens gain is off" : corner->status;
			return;
		}
	}
	const auto &hull = choice.hull;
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

extern "C" Q_EXPORT void QDECL SetRefBeamLensTraceV1(RefBeamLensTrace trace)
{
	beamLensTrace = trace;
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
	BeamLoadWedgeLenses(world, bytes, size);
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
		// Keep the legacy 27K selection when optional lenses compete for the same budget.
		if (!!a.lens != !!b.lens)
			return !a.lens;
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
		if (choice.source && std::count_if(beamCandidates.begin(), beamCandidates.end(), [&](const BeamChoice &other) {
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
		report.reason = "solid at beam mouth";
		if (!choice.lens)
			BeamClearTaspir2Mount(choice, refdef, scene);
		else if (!beamLensTrace)
			report.reason = "optical mount trace unavailable in this SP engine";
		if (!BeamVisibility(choice, BeamMountBrush(choice, refdef, scene), report))
			continue;
		choice.hull.texels[BeamPlanes][3] = beamDust->value;
		choice.hull.texels[BeamPlanes + 1][3] = choice.lens ? beamLensPhotometry.units : scene->worldUnitsPerMeter;
		choice.hull.texels[BeamPlanes + 2][3] = choice.lens ? choice.lens->area : choice.source->kind == "rect" ?
			choice.source->size[0] * choice.source->size[1] : 0.f;
		choice.hull.texels[BeamPlanes + 3][3] = choice.lens ? 0.f : choice.source->radius;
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
		unsigned(beamHideOnly->modificationCount) * 31337u ^
		unsigned(beamLensGain->modificationCount) * 7919u ^
		unsigned(beamMountModeRevision)) * 16777619u;
	if (beamDust->value > 0.f && beamDustFill->integer)
		beamHistory = (beamHistory ^ 1u) * 16777619u;
	beamMsec = std::chrono::duration<double, std::milli>(
		std::chrono::steady_clock::now() - start).count();
}

int BeamPackLights(vec4_t *data, froxelLightRange_t *ranges, FogLightSource *sources)
{
	if (beamHideOnly->integer)
		return 0;
	const float inputGain = R_FogMixGain(FogInputModelBeams);
	const float sceneScale = R_PBRPhysicalToScene();
	for (size_t i = 0; i < beamChosen.size(); ++i)
	{
		const auto &choice = beamChosen[i];
		const auto *source = choice.source;
		const auto &lens = beamLensPhotometry;
		const float value = source ? (source->kind == "rect" ? source->luminanceNits : source->peakCandela) : lens.nits;
		const bool preview = source ? beamScene->calibration == "previewEquivalent" : lens.preview;
		const float physical = LightScene::LocalScale(value, preview, sceneScale);
		const float gain = inputGain * (source ? source->fogScale : beamLensGain->value) * physical;
		const BeamPoint color = source ? BeamPoint{source->colorY1.x, source->colorY1.y, source->colorY1.z} : lens.color;
		auto *record = data + i * FROXEL_LIGHT_TEXELS;
		VectorSet4(record[0], choice.hull.mouth[0], choice.hull.mouth[1], choice.hull.mouth[2], choice.hull.radius);
		VectorSet4(record[1], color[0] * gain, color[1] * gain, color[2] * gain,
			32768.f * (FogInputModelBeams + 1) - 1.f);
		VectorSet4(record[2], choice.hull.center[0], choice.hull.center[1], choice.hull.center[2], 0.f);
		VectorSet4(record[3], 0.f, 0.f, 0.f, BeamTag);
		// x is the shape offset, patched by BeamPackShapes.
		VectorSet4(record[4], 0.f, beamDust->value > 0.f && beamDustFill->integer ? 1.f : 0.f, 0.f, 0.f);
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
	for (const auto &lens : beamLenses)
		if (!lens.id.empty() && lens.status && (!beamWorldAsset ||
			std::none_of(beamWorldAsset->shapes.begin(), beamWorldAsset->shapes.end(),
				[&](const BeamShape &shape) { return BeamWedgeLens(shape.surface) == &lens; })))
			ri.Printf(PRINT_ALL, "Fog beam fallback id=%s: %s\n", lens.id.c_str(), lens.status);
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
		if (report.lensRays >= 0)
			ri.Printf(PRINT_ALL, "Fog lens id=%s openRays=%d/%d\n",
				report.id.c_str(), report.lensRays, BeamShadowSize * BeamShadowSize);
	}
}

void BeamRegister(cvar_t *(*get)(const char *, const char *, int, const char *))
{
	beamLensGain = get("r_vfogModelBeamLensGain", "1", CVAR_ARCHIVE,
		"Photometry multiplier for the optional verified BSP beam lenses (SP, 0 off)");
	R_CvarRange(beamLensGain, 0.f, 1.f, qfalse);
	beamDust = get("r_vfogModelBeamDust", "0", CVAR_ARCHIVE, "Local beam dust extinction per world unit (SP, 0 off)");
	R_CvarRange(beamDust, 0.f, .01f, qfalse);
	beamDustFill = get("r_vfogModelBeamDustFill", "0", CVAR_ARCHIVE,
		"Blend local beam dust into sparse fog (SP, 0 legacy, 1 fill missing extinction)");
	R_CvarRange(beamDustFill, 0, 1, qtrue);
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
	beamLenses = {};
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
