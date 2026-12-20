// Included inside SceneGrid. Only publication allocates or reads the VFS.
using Point = std::array<int, 3>;
struct Extra {
	Point q;
	vec3_t end;
	float sh[9][3];
};
struct Cell {
	Point lo;
	unsigned cores = 0; // 3x3x3 core offsets, x fastest
	int corner[8]{};    // 0 absent, positive extra+1, negative base-1
};
struct Layer {
	std::vector<Extra> nodes;
	std::vector<Cell> cells[4];
	std::string status;
	size_t bytes() const {
		size_t n = nodes.capacity()*sizeof(Extra);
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

static Point location(yyjson_val *row, const world_t &w, int step, bool cell)
{
	Point p;
	for (int i = 0; i < 3; ++i) {
		p[i] = whole(yyjson_arr_get(row, i), -16777216, 16777216);
		int d = p[i]-int(w.lightGridOrigin[i]);
		checkLayer(d >= 0 && d%step == 0 &&
			d+(cell ? step : 0) <= (w.lightGridBounds[i]-1)*double(w.lightGridSize[i]));
	}
	return p;
}

static void field(yyjson_val *obj, const char *name, const std::string &expected)
{
	auto v = yyjson_obj_get(obj, name);
	checkLayer(yyjson_is_str(v) && yyjson_get_len(v) == expected.size() &&
		!memcmp(yyjson_get_str(v), expected.data(), expected.size()), "grid.sh1 dependency or policy mismatch");
}

static Layer loadLayer(const std::string &root, const std::string &base, const LightScene::Snapshot &s,
	const world_t &w, const std::vector<int> &lookup, size_t baseCount)
{
	auto bytes = readFile(root+"grid.sh1", 64*1024*1024, true);
	Layer layer;
	if (bytes.empty()) { layer.status = "missing"; return layer; }
	std::string raw(bytes.begin(), bytes.end());
	std::unique_ptr<yyjson_doc, decltype(&yyjson_doc_free)> doc(
		yyjson_read(bytes.data(), bytes.size(), 0), yyjson_doc_free);
	checkLayer(bool(doc));
	auto obj = yyjson_doc_get_root(doc.get());
	checkLayer(yyjson_obj_size(obj) == 7);
	whole(yyjson_obj_get(obj, "version"), 1, 1);
	// 08A emits sorted compact JSON. Remove the checksum member without
	// formatting any floating-point token a second time.
	const std::string mark = ",\"sha256\":\"";
	const size_t at = raw.find(mark);
	checkLayer(at != std::string::npos && raw.compare(at+mark.size()+64, 13, "\",\"version\":1") == 0);
	raw.erase(at, mark.size()+65);
	field(obj, "sha256", LightScene::Hash(raw.data(), raw.size()));
	auto inputs = yyjson_obj_get(obj, "inputs");
	checkLayer(yyjson_obj_size(inputs) == 3);
	field(inputs, "base", base);
	field(inputs, "scene", s.sha256);
	field(inputs, "bsp", s.world.bspSha256);
	auto cfg = yyjson_obj_get(obj, "settings");
	// The minimal 08A conformance fixture has no generator tag.
	if (yyjson_obj_get(cfg, "generator")) field(cfg, "generator", "rooms4-adaptive-1");
	const int depth = whole(yyjson_obj_get(cfg, "depth"), 1, 4);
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
	yyjson_arr_foreach(disk, i, n, row) { whole(row, 0, 15); }
	layer.nodes.reserve(yyjson_arr_size(nodes));
	yyjson_arr_foreach(nodes, i, n, row) {
		checkLayer(yyjson_arr_size(row) == 37);
		Extra node{};
		node.q = location(row, w, 8, false);
		vec3_t delta;
		for (int j = 0; j < 3; ++j) {
			delta[j] = scalar(yyjson_arr_get(row, j+3));
			node.end[j] = node.q[j]+delta[j];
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
	std::vector<bool> used(extra.size());
	size_t charged = extra.size()*160;
	for (int level = 0; level < depth; ++level) {
		auto entry = yyjson_arr_get(levels, level);
		auto cores = yyjson_arr_get(entry, 1);
		const int h = 64 >> level;
		charged += yyjson_arr_size(cores)*2048;
		checkLayer(yyjson_arr_size(entry) == 2 && yyjson_is_arr(cores) && charged <= size_t(budget));
		whole(yyjson_arr_get(entry, 0), h, h);
		for (int j = 0; j < 3; ++j) checkLayer(int(w.lightGridSize[j])%h == 0);
		std::map<Point, unsigned> ring;
		Point prev{};
		yyjson_arr_foreach(cores, i, n, row) {
			checkLayer(yyjson_arr_size(row) == 3);
			Point q = location(row, w, h, true);
			checkLayer(!i || prev < q);
			prev = q;
			for (int k = 0; k < 27; ++k) {
				Point p = q;
				bool inside = true;
				for (int j = 0, t = k; j < 3; ++j, t /= 3) {
					p[j] -= (t%3-1)*h;
					inside &= p[j] >= w.lightGridOrigin[j] &&
						p[j]+h <= w.lightGridOrigin[j]+(w.lightGridBounds[j]-1)*w.lightGridSize[j];
				}
				if (inside) ring[p] |= 1u<<k;
			}
		}
		auto &cells = layer.cells[level];
		cells.reserve(ring.size());
		for (const auto &item : ring) {
			Cell c{};
			c.lo = item.first;
			c.cores = item.second;
			for (int k = 0; k < 8; ++k) {
				Point q = c.lo;
				bool regular = true;
				int index = 0;
				for (int j = 2; j >= 0; --j) {
					if (k & (1<<j)) q[j] += h;
					int d = q[j]-int(w.lightGridOrigin[j]), step = int(w.lightGridSize[j]);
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
	layer.status = "ready";
	return layer;
}
