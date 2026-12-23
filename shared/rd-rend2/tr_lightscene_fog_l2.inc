// Included inside SceneGrid. Build once from the published static coefficients.
constexpr int FogFieldWidth = 65;
constexpr int FogFieldHeight = 65;
constexpr int FogFieldDepth = 49;
constexpr int FogFieldBands = 9;
constexpr float FogFieldEncoding = .0001f;

struct FogField {
	unsigned supportedNodes = 0;
	image_t *image = nullptr;
	vec3_t origin{};
	float step = 0;
	unsigned generation = 0;
	bool ready = false;
};
static FogField fogField;

// The linear texture footprint extends one lattice step on either side of
// a node. Reject the node if that footprint can straddle an opaque triangle.
static bool fogOccluderNear(const GridOcclusion::Mesh &mesh, const float *point, float step)
{
	const auto overlaps = [&](const GridOcclusion::Box &box) {
		for (int j = 0; j < 3; ++j)
			if (point[j] + step < box.lo[j] || point[j] - step > box.hi[j]) return false;
		return true;
	};
	for (size_t i = 0; i < mesh.boxes.size();) {
		const auto &box = mesh.boxes[i++];
		if (!overlaps(box)) { i = box.skip; continue; }
		for (size_t j = 0; j < box.count; ++j) {
			const auto &tri = mesh.triangles[box.first + j];
			if (!overlaps(GridOcclusion::Mesh::bounds(tri))) continue;
			const auto normal = sunCross(sunSub(tri.data() + 3, tri.data()), sunSub(tri.data() + 6, tri.data()));
			const double radius = step * (fabs(normal[0]) + fabs(normal[1]) + fabs(normal[2]));
			if (fabs(sunDot(normal, sunSub(point, tri.data()))) <= radius) return true;
		}
	}
	return false;
}

static int fogCoefficients(Grid &grid, const world_t &world, const float *p, float sum[9][3])
{
	int cell[3];
	vec3_t fraction;
	for (int j = 0; j < 3; ++j) {
		const float q = (p[j] - world.lightGridOrigin[j]) * world.lightGridInverseSize[j];
		if (q < 0 || q > world.lightGridBounds[j] - 1) return 0;
		cell[j] = std::min(int(q), world.lightGridBounds[j] - 2);
		fraction[j] = q - cell[j];
	}
	float total = 0;
	for (int corner = 0; corner < 8; ++corner) {
		int index = 0;
		float weight = 1;
		vec3_t end;
		for (int j = 2; j >= 0; --j) {
			const bool high = (corner & (1 << j)) != 0;
			const int q = cell[j] + high;
			index = index * world.lightGridBounds[j] + q;
			weight *= high ? fraction[j] : 1 - fraction[j];
			end[j] = world.lightGridOrigin[j] + q * world.lightGridSize[j];
		}
		const int ref = grid.lookup[index];
		if (ref < 0 || weight <= 0) continue;
		if (!grid.positions.empty()) VectorAdd(end, grid.positions[ref].delta, end);
		if (!fogProbeVisible(p, end)) continue;
		for (int k = 0; k < FogFieldBands; ++k) VectorMA(sum[k], weight, grid.nodes[ref].sh[k], sum[k]);
		total += weight;
	}
	const float fine = refine(grid, world, p, sum, total, false, nullptr, false, nullptr,
		false, false, nullptr, nullptr, nullptr, true);
	if (total < .25f) return 0;
	for (int k = 0; k < FogFieldBands; ++k)
		for (float &value : sum[k]) {
			value *= FogFieldEncoding / total;
			if (!std::isfinite(value) || fabsf(value) > 65504.f) return 0;
		}
	return fine > 0 ? 2 : 1;
}
