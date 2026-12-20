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
