// SP live FillLight data. Slots are copied to the receiver as a 32-bit mask;
// a live light can claim diffuse only if that receiver used one of its probes.
static constexpr unsigned LiveFxSlots = 32;
static constexpr size_t LiveFxMaxHits = 16384;
static constexpr unsigned LiveFxMaxRays = 2048;

struct LiveFxHit {
	uint32_t node;
	std::array<float, 9> sh;
};

struct LiveFxSource {
	refFxLayer_t light{};
	vec3_t power{};
	std::vector<LiveFxHit> hits;
};

struct LiveFxStats {
	unsigned frames = 0, rebuilt = 0, relit = 0, reused = 0, removed = 0, fallback = 0, cached = 0;
	uint64_t candidates = 0, rays = 0;
	double us = 0;
};

struct LiveFxMiss {
	refFxLayer_t light;
	unsigned visits, rays;
};

struct LiveFxGrid {
	std::vector<LightScene::Vec3> bakedBounce;
	std::map<Point, std::vector<uint32_t>> fineBins;
	vec3_t placement{};
	std::array<LiveFxSource, LiveFxSlots> sources;
	std::unordered_map<int, LiveFxMiss> misses;
	FxGridLiveNodes nodes;
	std::vector<refFxLayer_t> incoming;
	std::vector<LiveFxHit> scratch;
	LiveFxStats stats;
	size_t hits = 0;
	int time = -1;
	int pending = -1;
	bool ready = false;
};
