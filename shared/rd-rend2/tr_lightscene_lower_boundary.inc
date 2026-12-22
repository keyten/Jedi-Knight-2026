// Optional baked lower-Z slab. The stock lattice and other five faces are unchanged.
struct LowerBoundary {
	static constexpr int Step = 8, Layers = 8;
	int width = 0, height = 0;
	struct Record {
		uint32_t index;
		float full[9][3], residual[9][3];
	};
	static_assert(sizeof(Record) == 220, "LB01 record stride");
	std::vector<uint32_t> cells;
	std::vector<Record> nodes;
};
static cvar_t *lowerBoundaryEnabled;
std::string digest(const std::vector<char> &data);

static LowerBoundary loadLowerBoundary(const std::string &root, const world_t &w, bool split, const std::string &pilot = "")
{
	constexpr size_t header = 4+5*64, counts = 2*4;
	constexpr int budget = 32*1024*1024;
	auto raw = readFile(root+pilot+"grid.lb1", budget, true);
	if (raw.empty()) return {};
	auto field = [&](unsigned i) { return std::string(raw.data()+4+i*64,64); };
	checkLayer(raw.size() >= header+counts && !memcmp(raw.data(), "LB01", 4), "bad LB01 header");
	checkLayer(field(0) == digest(readFile(root+"grid.json",4096)) &&
		field(1) == digest(readFile(root+pilot+"grid.sh1",64*1024*1024)) &&
		field(2) == digest(readFile(root+"grid.oc1",32*1024*1024)) &&
		field(4) == LightScene::Hash(raw.data()+header,raw.size()-header), "LB01 dependency hash mismatch");
	if (split)
		checkLayer(field(3) == digest(readFile(root+pilot+"grid.od2",192*1024*1024)), "LB01 OD02 hash mismatch");

	LowerBoundary layer;
	for (int a=0; a<3; ++a)
		checkLayer(fmod(w.lightGridSize[a],LowerBoundary::Step)==0, "LB01 incompatible stock step");
	const int64_t width = int64_t(w.lightGridBounds[0]-1)*int(w.lightGridSize[0])/LowerBoundary::Step+1;
	const int64_t height = int64_t(w.lightGridBounds[1]-1)*int(w.lightGridSize[1])/LowerBoundary::Step+1;
	checkLayer(width >= 2 && width <= 65536 && height >= 2 && height <= 65536 &&
		width*height*(LowerBoundary::Layers+1) <= INT_MAX, "LB01 dimensions");
	layer.width = int(width);
	layer.height = int(height);
	auto count = [&](size_t pos) {
		uint32_t x;
		memcpy(&x,raw.data()+pos,4);
		return uint32_t(LittleLong(x));
	};
	const auto ncell = count(header), nnode = count(header+4);
	const uint64_t offset = header+counts+uint64_t(ncell)*4;
	checkLayer(ncell && nnode && offset+uint64_t(nnode)*sizeof(LowerBoundary::Record)==raw.size(), "LB01 size");
	layer.cells.reserve(ncell);
	const auto cells = uint32_t((width-1)*(height-1)*LowerBoundary::Layers);
	for (uint32_t i=0; i<ncell; ++i) {
		const auto x = count(header+counts+i*4);
		checkLayer(x<cells && (layer.cells.empty() || layer.cells.back()<x), "LB01 cell order");
		layer.cells.push_back(x);
	}
	layer.nodes.resize(nnode);
	memcpy(layer.nodes.data(),raw.data()+offset,nnode*sizeof(LowerBoundary::Record));
	const auto nodes = uint32_t(width*height*(LowerBoundary::Layers+1));
	for (size_t i=0; i<nnode; ++i) {
		auto &node = layer.nodes[i];
		node.index = LittleLong(node.index);
		checkLayer(node.index<nodes && (!i || layer.nodes[i-1].index<node.index), "LB01 node order");
		for (auto sh : {node.full, node.residual})
			for (int j=0; j<9; ++j)
				for (int c=0; c<3; ++c) {
					sh[j][c] = LittleFloat(sh[j][c]);
					checkLayer(std::isfinite(sh[j][c]) && fabsf(sh[j][c])<=1e10f,"LB01 coefficient");
				}
	}
	return layer;
}
