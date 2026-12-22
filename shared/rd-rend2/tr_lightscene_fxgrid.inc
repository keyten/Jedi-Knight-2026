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

	void add(size_t index, float weight, float (*sum)[3]) const
	{
		const unsigned page = pages[index/PageNodes];
		if (!page) return;
		const unsigned slot = slots[(page-1)*PageNodes + index%PageNodes];
		if (!slot) return;
		const auto &sh = values[slot-1].sh;
		for (int k = 0; k < 9; ++k) VectorMA(sum[k], weight, sh[k], sum[k]);
	}
};

