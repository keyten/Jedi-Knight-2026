// Copyright (C) 2026 OpenJK contributors
// SPDX-License-Identifier: GPL-2.0-or-later
#ifndef TR_LTC_CULLING_H
#define TR_LTC_CULLING_H

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <utility>
#include <vector>

namespace Rend2Ltc
{
using Vec3 = std::array<float, 3>;
constexpr float HistoryWeight = 1.15f;
using Rank = std::pair<float, int>; // negative importance, stable light ID

inline void KeepBest(std::vector<Rank>& ranked, Rank candidate, std::size_t budget)
{
	if (ranked.size() < budget)
	{
		ranked.push_back(candidate);
		std::push_heap(ranked.begin(), ranked.end());
	}
	else if (candidate < ranked.front())
	{
		std::pop_heap(ranked.begin(), ranked.end());
		ranked.back() = candidate;
		std::push_heap(ranked.begin(), ranked.end());
	}
}

inline float Dot(const Vec3& a, const Vec3& b)
{
	return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

struct Plane
{
	Vec3 normal;
	float distance;
};

struct Bounds
{
	Vec3 mins, maxs;
};

struct View
{
	Vec3 origin;
	std::array<Plane, 6> planes;
	int numPlanes;
	float distance;
};

// A rectangle or segment expanded by the radius of its falloff. The segment
// includes the tube thickness in reach, matching the Forward+ cluster bound.
struct Influence
{
	Vec3 center, right, up;
	float halfWidth, halfHeight, reach, power, area;

	Bounds GetBounds(float padding) const
	{
		Bounds bounds;
		for (int axis = 0; axis < 3; ++axis)
		{
			const float extent = padding + halfWidth * std::abs(right[axis]) +
				halfHeight * std::abs(up[axis]);
			bounds.mins[axis] = center[axis] - extent;
			bounds.maxs[axis] = center[axis] + extent;
		}
		return bounds;
	}

	float DistanceSqToEmitter(const Vec3& point) const
	{
		Vec3 delta = {point[0] - center[0], point[1] - center[1], point[2] - center[2]};
		const float x = std::max(-halfWidth, std::min(halfWidth, Dot(delta, right)));
		const float y = std::max(-halfHeight, std::min(halfHeight, Dot(delta, up)));
		for (int axis = 0; axis < 3; ++axis)
			delta[axis] -= x * right[axis] + y * up[axis];
		return Dot(delta, delta);
	}

	float Importance(float distanceSq, bool selectedLastFrame) const
	{
		return power / std::max(distanceSq, area) * (selectedLastFrame ? HistoryWeight : 1.0f);
	}

	bool Touches(const View& view, float distanceSq) const
	{
		const float limit = view.distance + reach;
		if (distanceSq > limit * limit)
			return false;
		for (int i = 0; i < view.numPlanes; ++i)
		{
			const Plane& plane = view.planes[i];
			const float support = reach + halfWidth * std::abs(Dot(right, plane.normal)) +
				halfHeight * std::abs(Dot(up, plane.normal));
			if (Dot(center, plane.normal) + support < plane.distance)
				return false;
		}
		return true;
	}
};

inline float DistanceSq(const Bounds& bounds, const Vec3& point)
{
	float distanceSq = 0.0f;
	for (int axis = 0; axis < 3; ++axis)
	{
		const float nearest = std::max(bounds.mins[axis], std::min(bounds.maxs[axis], point[axis]));
		const float delta = nearest - point[axis];
		distanceSq += delta * delta;
	}
	return distanceSq;
}

inline bool Touches(const Bounds& bounds, const View& view)
{
	if (DistanceSq(bounds, view.origin) > view.distance * view.distance)
		return false;
	for (int i = 0; i < view.numPlanes; ++i)
	{
		const Plane& plane = view.planes[i];
		const Vec3 corner = {
			plane.normal[0] < 0.0f ? bounds.mins[0] : bounds.maxs[0],
			plane.normal[1] < 0.0f ? bounds.mins[1] : bounds.maxs[1],
			plane.normal[2] < 0.0f ? bounds.mins[2] : bounds.maxs[2],
		};
		if (Dot(corner, plane.normal) < plane.distance)
			return false;
	}
	return true;
}

class LightTree
{
public:
	void Build(const std::vector<Influence>& lights)
	{
		nodes.clear();
		order.clear();
		if (lights.empty())
			return;
		order.reserve(lights.size());
		std::vector<Bounds> bounds, emitters;
		bounds.reserve(lights.size());
		emitters.reserve(lights.size());
		for (int i = 0; i < static_cast<int>(lights.size()); ++i)
		{
			const Influence& light = lights[i];
			if (light.power > 0.0f && std::isfinite(light.power) && light.area > 0.0f)
				order.push_back(i);
			bounds.push_back(light.GetBounds(light.reach + 0.03125f));
			// Round outward to cover float subtraction in DistanceSqToEmitter.
			emitters.push_back(light.GetBounds(0.03125f));
		}
		if (!order.empty())
			BuildNode(lights, bounds, emitters, 0, static_cast<int>(order.size()));
	}

	void Clear()
	{
		nodes.clear();
		order.clear();
	}

	// The upper bound remains valid when a light was selected last frame.
	// Visit the stronger child first so the bounded ranking fills early.
	template <typename Visitor, typename Threshold>
	int Query(const View& view, Visitor visit, Threshold threshold) const
	{
		return nodes.empty() ? 0 : QueryNode(0, view, UpperScore(nodes[0], view), visit, threshold);
	}

private:
	struct Node
	{
		Bounds bounds, emitters;
		float maxPower, maxRadiance;
		int rightChild, first, count;
	};
	std::vector<Node> nodes;
	std::vector<int> order;

	static float UpperScore(const Node& node, const View& view)
	{
		const float d2 = DistanceSq(node.emitters, view.origin);
		return std::min(node.maxRadiance, node.maxPower / std::max(d2, 1e-20f)) *
			(HistoryWeight + 0.00001f);
	}

	template <typename Visitor, typename Threshold>
	int QueryNode(int index, const View& view, float score, Visitor& visit, Threshold& threshold) const
	{
		const Node& node = nodes[index];
		if (score < threshold() || !Touches(node.bounds, view))
			return 1;
		if (node.count)
		{
			for (int i = node.first; i < node.first + node.count; ++i)
				visit(order[i]);
			return 1;
		}

		int first = index + 1;
		int second = node.rightChild;
		float firstScore = UpperScore(nodes[first], view);
		float secondScore = UpperScore(nodes[second], view);
		if (secondScore > firstScore)
		{
			std::swap(first, second);
			std::swap(firstScore, secondScore);
		}
		const int firstNodes = QueryNode(first, view, firstScore, visit, threshold);
		return 1 + firstNodes + QueryNode(second, view, secondScore, visit, threshold);
	}

	void BuildNode(const std::vector<Influence>& lights, const std::vector<Bounds>& bounds,
		const std::vector<Bounds>& emitters, int first, int count)
	{
		const int index = static_cast<int>(nodes.size());
		Bounds joined = bounds[order[first]];
		Bounds source = emitters[order[first]];
		Bounds centers = {lights[order[first]].center, lights[order[first]].center};
		float maxPower = 0.0f, maxRadiance = 0.0f;
		for (int i = first; i < first + count; ++i)
		{
			const int id = order[i];
			maxPower = std::max(maxPower, lights[id].power);
			maxRadiance = std::max(maxRadiance, lights[id].power / lights[id].area);
			for (int axis = 0; axis < 3; ++axis)
			{
				joined.mins[axis] = std::min(joined.mins[axis], bounds[id].mins[axis]);
				joined.maxs[axis] = std::max(joined.maxs[axis], bounds[id].maxs[axis]);
				source.mins[axis] = std::min(source.mins[axis], emitters[id].mins[axis]);
				source.maxs[axis] = std::max(source.maxs[axis], emitters[id].maxs[axis]);
				centers.mins[axis] = std::min(centers.mins[axis], lights[id].center[axis]);
				centers.maxs[axis] = std::max(centers.maxs[axis], lights[id].center[axis]);
			}
		}

		constexpr int leafCapacity = 8;
		nodes.push_back({joined, source, maxPower, maxRadiance, 0, first, count <= leafCapacity ? count : 0});
		if (count <= leafCapacity)
			return;

		int axis = 0;
		for (int i = 1; i < 3; ++i)
			if (centers.maxs[i] - centers.mins[i] > centers.maxs[axis] - centers.mins[axis])
				axis = i;
		const int left = count / 2;
		std::nth_element(order.begin() + first, order.begin() + first + left, order.begin() + first + count,
			[&](int a, int b) {
				const float ca = lights[a].center[axis], cb = lights[b].center[axis];
				return ca != cb ? ca < cb : a < b;
			});
		BuildNode(lights, bounds, emitters, first, left);
		nodes[index].rightChild = static_cast<int>(nodes.size());
		BuildNode(lights, bounds, emitters, first + left, count - left);
	}
};
}

#endif
