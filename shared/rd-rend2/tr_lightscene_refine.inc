// Included inside SceneGrid. Only publication allocates or reads the VFS.
using Point = std::array<int, 3>;
struct Extra {
	Point q;
	vec3_t end;
	float sh[9][3];
};
struct SunTriangle {
	float v[3][3];
	bool sky;
};
struct SunEdge {
	bool area = false;
	double basis[3][3]{}; // disk center and two tangent radius vectors
	float rays[4][30]{}; // direction, 9 RGB coefficients for an unobstructed ray
	std::vector<SunTriangle> triangles;
	std::vector<unsigned> offsets, refs;
	std::vector<unsigned char> masks; // base followed by sorted extra nodes
	size_t bytes() const {
		return triangles.capacity()*sizeof(SunTriangle)+masks.capacity()+
			(offsets.capacity()+refs.capacity())*sizeof(unsigned);
	}
};
struct Cell {
	Point lo;
	unsigned cores = 0; // 3x3x3 core offsets, x fastest
	int corner[8]{};    // 0 absent, positive extra+1, negative base-1
};
struct SearchStencil {
	Point lo{};
	int refs[64]{};
	bool valid = false;
};
struct Layer {
	std::vector<SearchStencil> search; // Last recovery cell per scale, owned by this immutable layer.
	SunEdge sun;
	std::vector<Extra> nodes;
	std::vector<Cell> cells[9];
	int depth = 4;
	int scale = 1; // integer ticks per world unit, including all parent keys
	bool detail = false;
	bool field = false;
	bool reserveOnly = false;
	std::string status, payloadHash;
	size_t bytes() const {
		size_t n = sun.bytes()+nodes.capacity()*sizeof(Extra)+search.capacity()*sizeof(SearchStencil);
		for (const auto &v : cells) n += v.capacity()*sizeof(Cell);
		return n;
	}
};

static void checkLayer(bool ok, const char *why = "malformed grid.sh1")
{
	if (!ok) throw std::runtime_error(why);
}

static int whole(yyjson_val *v, int low, int high)
{
	checkLayer(yyjson_is_int(v));
	const int64_t n = yyjson_get_sint(v);
	checkLayer(n >= low && n <= high);
	return int(n);
}

static float scalar(yyjson_val *v)
{
	const double f = yyjson_get_num(v);
	checkLayer(yyjson_is_num(v) && std::isfinite(f) && fabs(f) <= 1e10);
	return float(f);
}

static Point location(yyjson_val *row, const world_t &w, int step, bool cell, int scale)
{
	Point p;
	for (int i = 0; i < 3; ++i) {
		auto value = yyjson_arr_get(row, i);
		if (scale == 1) p[i] = whole(value, -16777216, 16777216);
		else {
			const double ticks = yyjson_get_num(value)*scale;
			checkLayer(yyjson_is_num(value) && fabs(ticks) <= 16777216 && int(ticks) == ticks);
			p[i] = int(ticks);
		}
		int d = p[i]-scale*int(w.lightGridOrigin[i]);
		checkLayer(d >= 0 && d%step == 0 &&
			d+(cell ? step : 0) <= (w.lightGridBounds[i]-1)*double(w.lightGridSize[i])*scale);
	}
	return p;
}

static void field(yyjson_val *obj, const char *name, const std::string &expected)
{
	auto v = yyjson_obj_get(obj, name);
	checkLayer(yyjson_is_str(v) && yyjson_get_len(v) == expected.size() &&
		!memcmp(yyjson_get_str(v), expected.data(), expected.size()), "grid.sh1 dependency or policy mismatch");
}

static constexpr const char *stripRule = "0a3c671b618e22c74bc62ddcf39f08fb0b3246b20fbef15e470601892947595f";

static Layer loadLayer(const std::string &root, const std::string &base, const LightScene::Snapshot &s,
	const world_t &w, const std::vector<int> &lookup, size_t baseCount, bool sunEdge = false, bool sunArea = false, bool sparseLevels = false, bool detail = false, bool half = false, bool strips = false)
{
	auto bytes = readFile(root+"grid.sh1", 64*1024*1024, true);
	Layer layer;
	if (bytes.empty()) { layer.status = "missing"; return layer; }
	std::string raw(bytes.begin(), bytes.end());
	std::unique_ptr<yyjson_doc, decltype(&yyjson_doc_free)> doc(
		yyjson_read(bytes.data(), bytes.size(), 0), yyjson_doc_free);
	checkLayer(bool(doc));
	auto obj = yyjson_doc_get_root(doc.get());
	auto edge = yyjson_obj_get(obj, "edge");
	checkLayer(yyjson_obj_size(obj) == (edge ? 8 : 7));
	if (!sunEdge) edge = nullptr;
	whole(yyjson_obj_get(obj, "version"), 1, 1);
	// 08A emits sorted compact JSON. Remove the checksum member without
	// formatting any floating-point token a second time.
	const std::string mark = ",\"sha256\":\"";
	const size_t at = raw.find(mark);
	checkLayer(at != std::string::npos && raw.compare(at+mark.size()+64, 13, "\",\"version\":1") == 0);
	raw.erase(at, mark.size()+65);
	layer.payloadHash = LightScene::Hash(raw.data(), raw.size());
	field(obj, "sha256", layer.payloadHash);
	auto inputs = yyjson_obj_get(obj, "inputs");
	checkLayer(yyjson_obj_size(inputs) == 3);
	field(inputs, "base", base);
	field(inputs, "scene", s.sha256);
	field(inputs, "bsp", s.world.bspSha256);
	auto cfg = yyjson_obj_get(obj, "settings");
	if (strips) field(cfg, "rectIntegral", stripRule);
	else checkLayer(!yyjson_equals_str(yyjson_obj_get(cfg, "rectIntegral"), stripRule));
	// The minimal 08A conformance fixture has no generator tag.
	if (yyjson_obj_get(cfg, "generator")) field(cfg, "generator", "rooms4-adaptive-1");
	const int depth = whole(yyjson_obj_get(cfg, "depth"), 1, detail ? (half ? 9 : 7) : 4);
	layer.depth = depth;
	layer.search.resize(depth);
	layer.detail = detail && depth > 4;
	layer.reserveOnly = (depth == 5 || (depth == 6 && yyjson_get_int(yyjson_obj_get(cfg, "reserveParent")) == 1))
		&& yyjson_is_int(yyjson_obj_get(cfg, "interiors"));
	if (layer.detail) whole(yyjson_obj_get(cfg, "detail"), 1, 1);
	const int scale = layer.scale = depth > 7 ? 1 << (depth-7) : 1;
	if (scale > 1) whole(yyjson_obj_get(cfg, "half"), 1, 1);
	const int spacing = layer.detail ? (128*scale) >> depth : 8;
	const int budget = whole(yyjson_obj_get(cfg, "memory"), 8192, 64*1024*1024);
	const int limit = whole(yyjson_obj_get(cfg, "nodes"), 0, INT_MAX);
	auto levels = yyjson_obj_get(obj, "levels");
	auto nodes = yyjson_obj_get(obj, "nodes");
	auto disk = yyjson_obj_get(obj, "disk");
	checkLayer(bytes.size() <= size_t(budget) && yyjson_arr_size(levels) == size_t(depth) &&
		yyjson_is_arr(nodes) && yyjson_arr_size(nodes) <= size_t(limit) &&
		yyjson_arr_size(nodes) <= size_t(budget)/sizeof(Extra) && yyjson_arr_size(disk) == baseCount);
	size_t i, n;
	yyjson_val *row;
	yyjson_arr_foreach(disk, i, n, row) {
		int mask = whole(row, 0, 15);
		if (edge) layer.sun.masks.push_back(static_cast<unsigned char>(mask));
	}
	layer.nodes.reserve(yyjson_arr_size(nodes));
	yyjson_arr_foreach(nodes, i, n, row) {
		checkLayer(yyjson_arr_size(row) == 37);
		Extra node{};
		node.q = location(row, w, spacing, false, scale);
		vec3_t delta;
		for (int j = 0; j < 3; ++j) {
			delta[j] = scalar(yyjson_arr_get(row, j+3));
			node.end[j] = float(node.q[j])/scale+delta[j];
		}
		checkLayer(VectorLength(delta) <= 1.001f);
		for (int j = 0; j < 27; ++j)
			node.sh[j/3][j%3] = scalar(yyjson_arr_get(row, j+6));
		for (int j = 33; j < 37; ++j) {
			double bit = yyjson_get_num(yyjson_arr_get(row, j));
			checkLayer(yyjson_is_num(yyjson_arr_get(row, j)) && (bit == 0 || bit == 1));
		}
		layer.nodes.push_back(node);
	}
	auto &extra = layer.nodes;
	std::sort(extra.begin(), extra.end(), [](const Extra &a, const Extra &b) { return a.q < b.q; });
	if (edge) {
		// Recover masks after sorting nodes. The file can use any node order.
		layer.sun.masks.resize(baseCount+extra.size());
		yyjson_arr_foreach(nodes, i, n, row) {
			Point q = location(row, w, spacing, false, scale);
			auto it = std::lower_bound(extra.begin(), extra.end(), q,
				[](const Extra &a, const Point &b) { return a.q < b; });
			for (int j = 0; j < 4; ++j)
				if (yyjson_get_num(yyjson_arr_get(row, 33+j)) == 1)
					layer.sun.masks[baseCount+(it-extra.begin())] |= 1u<<j;
		}
	}
	std::vector<bool> used(extra.size());
	size_t charged = extra.size()*160;
	for (int level = 0; level < depth; ++level) {
		auto entry = yyjson_arr_get(levels, level);
		auto cores = yyjson_arr_get(entry, 1);
		const int h = (64*scale) >> level;
		charged += yyjson_arr_size(cores)*2048;
		checkLayer(yyjson_arr_size(entry) == 2 && yyjson_is_arr(cores) && charged <= size_t(budget));
		if (level >= 7) {
			auto step = yyjson_arr_get(entry, 0);
			checkLayer(yyjson_is_num(step) && yyjson_get_num(step) == double(h)/scale);
		} else whole(yyjson_arr_get(entry, 0), h/scale, h/scale);
		// An empty level does not interpolate or allocate a ring. Occupied
		// levels still tile every original BSP cell exactly.
		if (!sparseLevels || yyjson_arr_size(cores))
			for (int j = 0; j < 3; ++j) checkLayer((scale*int(w.lightGridSize[j]))%h == 0);
		std::map<Point, unsigned> ring;
		Point prev{};
		yyjson_arr_foreach(cores, i, n, row) {
			checkLayer(yyjson_arr_size(row) == 3);
			Point q = location(row, w, h, true, scale);
			checkLayer(!i || prev < q);
			prev = q;
			for (int k = 0; k < 27; ++k) {
				Point p = q;
				bool inside = true;
				for (int j = 0, t = k; j < 3; ++j, t /= 3) {
					p[j] -= (t%3-1)*h;
					inside &= p[j] >= scale*w.lightGridOrigin[j] &&
						p[j]+h <= scale*(w.lightGridOrigin[j]+(w.lightGridBounds[j]-1)*w.lightGridSize[j]);
				}
				if (inside) ring[p] |= 1u<<k;
			}
		}
		auto &cells = layer.cells[level];
		cells.reserve(ring.size());
		for (const auto &item : ring) {
			Cell c{};
			c.lo = item.first;
			if (level > 3) {
				// Every child, including its fade ring, needs the complete parent cone.
				Point parent = c.lo;
				for (int j = 0; j < 3; ++j)
					parent[j] -= (parent[j]-scale*int(w.lightGridOrigin[j]))%(8*scale);
				const auto &parents = layer.cells[3];
				auto it = std::lower_bound(parents.begin(), parents.end(), parent,
					[](const Cell &a, const Point &b) { return a.lo < b; });
				checkLayer(it != parents.end() && it->lo == parent, "missing SH1 detail parent");
			}
			c.cores = item.second;
			for (int k = 0; k < 8; ++k) {
				Point q = c.lo;
				bool regular = true;
				int index = 0;
				for (int j = 2; j >= 0; --j) {
					if (k & (1<<j)) q[j] += h;
					int d = q[j]-scale*int(w.lightGridOrigin[j]), step = scale*int(w.lightGridSize[j]);
					regular &= d%step == 0;
					index = index*w.lightGridBounds[j]+d/step;
				}
				if (regular) c.corner[k] = -1-lookup[index];
				else {
					auto it = std::lower_bound(extra.begin(), extra.end(), q,
						[](const Extra &a, const Point &b) { return a.q < b; });
					if (it != extra.end() && it->q == q) {
						used[it-extra.begin()] = true;
						c.corner[k] = int(it-extra.begin())+1;
					}
				}
			}
			cells.push_back(c);
		}
	}
	checkLayer(std::find(used.begin(), used.end(), false) == used.end() && layer.bytes() <= size_t(budget),
		"duplicate, orphan or oversized grid.sh1");
	if (edge) {
		auto &sun = layer.sun;
		whole(yyjson_obj_get(edge, "version"), 1, 1);
		auto rays = yyjson_obj_get(edge, "rays");
		auto tris = yyjson_obj_get(edge, "triangles");
		auto cells = yyjson_obj_get(edge, "cells");
		checkLayer(depth >= 4 && yyjson_arr_size(rays) == 4 && yyjson_is_arr(tris) &&
			yyjson_arr_size(tris) <= size_t(budget)/sizeof(SunTriangle) &&
			yyjson_is_arr(cells) && yyjson_arr_size(cells) == layer.cells[3].size());
		yyjson_arr_foreach(rays, i, n, row) {
			checkLayer(yyjson_arr_size(row) == 30);
			for (int j = 0; j < 30; ++j) sun.rays[i][j] = scalar(yyjson_arr_get(row, j));
			checkLayer(fabs(VectorLength(sun.rays[i])-1) < 1e-5f);
		}
		// Legacy lists bound only the original four rays. Require the full cone marker.
		auto cone = yyjson_obj_get(edge, "cone");
		if (sunArea && cone) {
			checkLayer(yyjson_arr_size(cone) == 9);
			for (int j = 0; j < 9; ++j) {
				const double value = scalar(yyjson_arr_get(cone, j));
				checkLayer(fabs(value) <= 1);
				sun.basis[j/3][j%3] = value;
			}
			for (int r = 0; r < 4; ++r) {
				vec3_t d;
				for (int j = 0; j < 3; ++j)
					d[j] = float(sun.basis[0][j]+(r%2 ? -1 : 1)*sun.basis[1+r/2][j]/sqrt(2.0));
				float len = VectorLength(d);
				checkLayer(len >= 0.999f);
				for (int j = 0; j < 3; ++j)
					checkLayer(fabs(d[j]/len-sun.rays[r][j]) < 1e-5);
			}
			sun.area = true;
		}
		sun.triangles.reserve(yyjson_arr_size(tris));
		yyjson_arr_foreach(tris, i, n, row) {
			checkLayer(yyjson_arr_size(row) == 10);
			SunTriangle t{};
			for (int j = 0; j < 9; ++j) {
				float v = scalar(yyjson_arr_get(row, j));
				checkLayer(fabs(v) <= 16777216);
				t.v[j/3][j%3] = v;
			}
			t.sky = whole(yyjson_arr_get(row, 9), 0, 1) != 0;
			sun.triangles.push_back(t);
		}
		sun.offsets.push_back(0);
		yyjson_arr_foreach(cells, i, n, row) {
			const size_t count = yyjson_arr_size(row);
			checkLayer(count >= 3 && count <= 515 && location(row,w,8*scale,true,scale) == layer.cells[3][i].lo);
			for (size_t j = 3; j < count; ++j)
				sun.refs.push_back(whole(yyjson_arr_get(row, j), 0, int(sun.triangles.size())-1));
			sun.offsets.push_back(unsigned(sun.refs.size()));
			checkLayer(layer.bytes() <= size_t(budget));
		}
		checkLayer(layer.bytes() <= size_t(budget));
	}
	layer.status = "ready";
	return layer;
}
