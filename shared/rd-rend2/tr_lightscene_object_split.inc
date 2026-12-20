// Shared by the renderer and its offline conformance fixture.
struct ObjectResidual {
	float sh[9][3];
};
struct SplitRecord {
	ObjectResidual residual, direct;
};
static_assert(sizeof(SplitRecord) == 216, "object direct pair stride");

static constexpr size_t ObjectSplitBudget = 128*1024*1024;
static constexpr size_t CampaignSplitBudget = 192*1024*1024;
static constexpr size_t AdaptiveSplitHeader = 272;

static const std::string *splitSource(const LightScene::Snapshot &scene, int source, bool campaign = false)
{
	static const std::string sun("sun"), moon("moon");
	if (source == -1 && campaign && scene.directionalKind == "moon") return &moon;
	if (source == -1) return scene.directionalKind == "sun" ? &sun : nullptr;
	if (unsigned(source) >= scene.sources.size()) return nullptr;
	const auto &s = scene.sources[source];
	if (campaign && s.kind == "rect" && s.channels[LightScene::Direct] && s.channels[LightScene::Objects]) return &s.id;
	return s.kind == "spot" && s.channels[LightScene::Objects] &&
		s.channels[LightScene::Direct] && s.channels[LightScene::Shadows] ? &s.id : nullptr;
}

template<class Base>
static std::vector<ObjectResidual> splitRecords(const std::vector<char> &raw, size_t offset,
	const std::vector<Base> &base, const std::vector<Extra> &extra)
{
	checkLayer(raw.size() == offset+sizeof(SplitRecord)*(base.size()+extra.size()), "object split stride or count");
	std::vector<ObjectResidual> residuals(base.size()+extra.size());
	for (size_t i = 0; i < residuals.size(); ++i) {
		SplitRecord pair;
		memcpy(&pair, raw.data()+offset+i*sizeof(pair), sizeof(pair));
		const auto &full = i < base.size() ? base[i].sh : extra[i-base.size()].sh;
		for (int k = 0; k < 9; ++k)
			for (int c = 0; c < 3; ++c) {
				const float a = LittleFloat(pair.residual.sh[k][c]);
				const float b = LittleFloat(pair.direct.sh[k][c]);
				checkLayer(std::isfinite(a) && std::isfinite(b) && fabs(a) <= 1e10 && fabs(b) <= 1e10 &&
					fabs(a+b-full[k][c]) <= 2e-5*(1+fabs(a)+fabs(b)), "object split coefficient or closure");
				residuals[i].sh[k][c] = a;
			}
	}
	return residuals;
}

template<class Base>
static std::vector<ObjectResidual> parseAdaptiveSplit(const std::vector<char> &raw,
	const std::string &baseHash, const Layer &layer, const LightScene::Snapshot &scene,
	const std::vector<Base> &base, int &source, bool campaign = false)
{
	const size_t size = AdaptiveSplitHeader+sizeof(SplitRecord)*(base.size()+layer.nodes.size());
	checkLayer(size <= (campaign ? CampaignSplitBudget : ObjectSplitBudget) && raw.size() == size, "OD02 size or missing data");
	checkLayer(memcmp(raw.data(), "OD02", 4) == 0 &&
		std::string(raw.data()+4, 64) == baseHash && std::string(raw.data()+68, 64) == layer.payloadHash &&
		std::string(raw.data()+132, 64) == LightScene::Hash(raw.data()+196, size-196), "OD02 dependency or checksum");
	int32_t fields[3];
	memcpy(fields, raw.data()+196, sizeof(fields));
	const int index = LittleLong(fields[0]);
	const auto *id = splitSource(scene, index, campaign);
	checkLayer(LittleLong(fields[1]) == int(base.size()) && LittleLong(fields[2]) == int(layer.nodes.size()) &&
		id && std::string(raw.data()+208, 64) == LightScene::Hash(id->data(), id->size()), "OD02 node counts or source");
	// The base is in grid.bin order. The extra nodes use the loader's XYZ sort.
	auto result = splitRecords(raw, AdaptiveSplitHeader, base, layer.nodes);
	source = index;
	return result;
}

struct SparseObjectNode
{
	uint32_t index;
	ObjectResidual direct;
};
static_assert(sizeof(SparseObjectNode) == 112, "sparse object spot stride");

struct SparseObjectSpot
{
	int source = -1;
	std::vector<SparseObjectNode> nodes;
};
using SparseObjectPair = std::array<SparseObjectSpot, 2>;

static constexpr size_t SparseObjectBudget = 8*1024*1024;
static constexpr size_t SparseObjectHeader = 348;

static uint32_t splitWord(const char *data)
{
	int32_t word;
	memcpy(&word, data, sizeof(word));
	return LittleLong(word);
}

static SparseObjectPair parseSparseObjectPair(const std::vector<char> &raw, const std::string &baseHash,
	const Layer &layer, const LightScene::Snapshot &scene, size_t baseCount)
{
	checkLayer(raw.size() >= SparseObjectHeader && raw.size() <= SparseObjectBudget, "OD03 file size");
	checkLayer(!memcmp(raw.data(), "OD03", 4) &&
		std::string(raw.data()+4, 64) == baseHash && std::string(raw.data()+68, 64) == layer.payloadHash &&
		std::string(raw.data()+132, 64) == LightScene::Hash(raw.data()+196, raw.size()-196),
		"OD03 dependency or checksum");
	const size_t extraCount = layer.nodes.size();
	checkLayer(splitWord(raw.data()+196) == baseCount && splitWord(raw.data()+200) == extraCount,
		"OD03 node counts");
	SparseObjectPair result;
	size_t offset = SparseObjectHeader;
	for (size_t i = 0; i < result.size(); ++i) {
		const char *meta = raw.data()+204+i*72;
		const uint32_t index = splitWord(meta);
		const size_t count = splitWord(meta+4);
		checkLayer(index < scene.sources.size(), "OD03 expected a spot source");
		const auto *id = splitSource(scene, int(index));
		checkLayer(id && std::string(meta+8, 64) == LightScene::Hash(id->data(), id->size()) &&
			(!i || result[0].source != int(index)), "OD03 source identity");
		checkLayer(count && count <= baseCount+extraCount && count <= (raw.size()-offset)/sizeof(SparseObjectNode),
			"OD03 sparse count");
		auto &spot = result[i];
		spot.source = int(index);
		spot.nodes.resize(count);
		for (size_t j = 0; j < count; ++j, offset += sizeof(SparseObjectNode)) {
			auto &node = spot.nodes[j];
			memcpy(&node, raw.data()+offset, sizeof(node));
			node.index = LittleLong(node.index);
			checkLayer(node.index < baseCount+extraCount && (!j || node.index > spot.nodes[j-1].index),
				"OD03 node order or bounds");
			bool nonzero = false;
			for (auto &rgb : node.direct.sh)
				for (auto &value : rgb) {
					value = LittleFloat(value);
					checkLayer(std::isfinite(value) && fabs(value) <= 1e10f, "OD03 invalid coefficient");
					nonzero |= value != 0;
				}
			checkLayer(nonzero, "OD03 zero node");
		}
	}
	checkLayer(offset == raw.size(), "OD03 trailing data");
	return result;
}

struct SparseObjectSample
{
	const SparseObjectSpot *spots[2]{};
	ObjectResidual direct[2];

	void add(uint32_t index, float weight, ObjectResidual *sums) const
	{
		for (int i = 0; i < 2; ++i) {
			if (!spots[i]) continue;
			const auto &nodes = spots[i]->nodes;
			const auto found = std::lower_bound(nodes.begin(), nodes.end(), index,
				[](const SparseObjectNode &node, uint32_t key) { return node.index < key; });
			if (found != nodes.end() && found->index == index)
				for (int k = 0; k < 9; ++k)
					VectorMA(sums[i].sh[k], weight, found->direct.sh[k], sums[i].sh[k]);
		}
	}

	void blend(float coarse, float fine, const ObjectResidual *sums)
	{
		for (int i = 0; i < 2; ++i)
			if (spots[i])
				for (int k = 0; k < 9; ++k)
					for (int c = 0; c < 3; ++c)
						direct[i].sh[k][c] = coarse*direct[i].sh[k][c]+fine*sums[i].sh[k][c];
	}
};
