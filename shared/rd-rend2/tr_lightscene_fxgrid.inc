// Stationary FillLight is published with the grid, in scene irradiance units.
// Index entries point into a pool that contains only nonzero probe additions.
struct StationaryFxGrid {
#ifdef REND2_SP
	std::vector<refFxLayer_t> lights;
#endif
	static constexpr size_t PageNodes = 64;

	std::vector<unsigned> pages;
	std::vector<unsigned> slots;
	std::vector<ObjectResidual> values;
	std::vector<int> owners;

	void insert(size_t index, const ObjectResidual &sample)
	{
		auto &page = pages[index/PageNodes];
		if (!page)
		{
			page = unsigned(slots.size()/PageNodes)+1;
			slots.resize(slots.size()+PageNodes);
		}
		values.push_back(sample);
		slots[(page-1)*PageNodes + index%PageNodes] = unsigned(values.size());
	}

	bool add(size_t index, float weight, float (*sum)[3]) const
	{
		if (pages.empty()) return false;
		const unsigned page = pages[index/PageNodes];
		if (!page) return false;
		const unsigned slot = slots[(page-1)*PageNodes + index%PageNodes];
		if (!slot) return false;
		const auto &sh = values[slot-1].sh;
		for (int k = 0; k < 9; ++k) VectorMA(sum[k], weight, sh[k], sum[k]);
		return true;
	}
};


struct FxGridLiveNode {
	double sh[9][3]{};
	uint32_t owners = 0;
};
using FxGridLiveNodes = std::unordered_map<uint32_t, FxGridLiveNode>;

struct FxGridBlend {
	float sh[9][3]{};
	const FxGridLiveNodes *live;
	uint32_t owners = 0;
	bool stationary = false;

	explicit FxGridBlend(const FxGridLiveNodes *nodes = nullptr) : live(nodes) {}

	void add(const StationaryFxGrid &fixed, uint32_t index, float weight)
	{
		stationary |= fixed.add(index, weight, sh);
		if (!live) return;
		const auto it = live->find(index);
		if (it == live->end()) return;
		owners |= it->second.owners;
		for (int k = 0; k < 9; ++k)
			for (int c = 0; c < 3; ++c)
				sh[k][c] += weight*float(it->second.sh[k][c]);
	}

	void mix(float factor, float alpha, const FxGridBlend &child)
	{
		for (int k = 0; k < 9; ++k)
			for (int c = 0; c < 3; ++c)
				sh[k][c] = factor*sh[k][c]+alpha*child.sh[k][c];
		owners = (factor > 0.f ? owners : 0) | child.owners;
		stationary = (factor > 0.f && stationary) || child.stationary;
	}
};
