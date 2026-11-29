#ifndef TR_LIQUID_SPATIAL_H
#define TR_LIQUID_SPATIAL_H

#include <algorithm>
#include <cstdint>

// Small conservative broad phase for the selected, static convex brushes.
// Preorder nodes have escape links, so GLSL needs no stack or local arrays.
static const int LIQUID_SPATIAL_BRUSHES = 32;
static const int LIQUID_SPATIAL_NODES = LIQUID_SPATIAL_BRUSHES * 2 - 1;
struct liquidSpatialNode_t
{
	float mins[4], maxs[4];
	std::uint32_t info[4]; // escape, leaf flag, descendant brush bits, reserved
};
static_assert(sizeof(liquidSpatialNode_t) == 48, "Liquid spatial std140 stride");

namespace liquidSpatialDetail
{
struct Builder
{
	const float (*mins)[4], (*maxs)[4];
	liquidSpatialNode_t *nodes;
	int order[LIQUID_SPATIAL_BRUSHES];
	int used;
	Builder(const float (*lo)[4], const float (*hi)[4], int count, liquidSpatialNode_t *out)
		: mins(lo), maxs(hi), nodes(out), used(0)
	{
		for (int i = 0; i < count; ++i) order[i] = i;
	}
	void build(int first, int n)
	{
		const int index = used++;
		liquidSpatialNode_t& node = nodes[index];
		for (int c = 0; c < 3; ++c)
		{
			node.mins[c] = mins[order[first]][c];
			node.maxs[c] = maxs[order[first]][c];
		}
		node.mins[3] = node.maxs[3] = 0.0f;
		node.info[1] = n <= 2 ? 1u : 0u;
		node.info[2] = node.info[3] = 0;
		for (int i = first; i < first + n; ++i)
		{
			const int id = order[i];
			node.info[2] |= std::uint32_t(1) << id;
			for (int c = 0; c < 3; ++c)
			{
				if (mins[id][c] < node.mins[c]) node.mins[c] = mins[id][c];
				if (maxs[id][c] > node.maxs[c]) node.maxs[c] = maxs[id][c];
			}
		}
		if (n > 2)
		{
			int axis = 0;
			for (int c = 1; c < 3; ++c)
				if (node.maxs[c] - node.mins[c] > node.maxs[axis] - node.mins[axis]) axis = c;
			std::sort(order + first, order + first + n, [&](int a, int b)
			{
				const float ca = mins[a][axis] + maxs[a][axis], cb = mins[b][axis] + maxs[b][axis];
				return ca < cb || (ca == cb && a < b);
			});
			build(first, n / 2);
			build(first + n / 2, n - n / 2);
		}
		node.info[0] = (std::uint32_t)used;
	}
};
}

inline int R_BuildLiquidSpatial(const float (*mins)[4], const float (*maxs)[4],
	int count, liquidSpatialNode_t *nodes)
{
	if (count <= 0 || count > LIQUID_SPATIAL_BRUSHES) return 0;
	liquidSpatialDetail::Builder builder(mins, maxs, count, nodes);
	builder.build(0, count);
	return builder.used;
}
#endif
