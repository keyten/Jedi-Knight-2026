// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "tr_ltc_culling.h"

namespace Rend2Ltc
{
// Each colour pass owns one slot. Only the unbiased top K enters history,
// otherwise near-equal sources could keep their bonus indefinitely.
template<int Capacity>
struct SelectionHistory
{
	int ids[Capacity], count = 0, frame, profile;
	Vec3 eye, forward;
	float fovX, fovY;

	bool continuous(int now, int key, const Vec3 &position, const Vec3 &axis, float x, float y) const
	{
		if (!count || frame != now - 1 || profile != key || fovX != x || fovY != y)
			return false;
		const Vec3 delta = {eye[0]-position[0], eye[1]-position[1], eye[2]-position[2]};
		return Dot(delta, delta) < 128 * 128 && Dot(forward, axis) > .8f;
	}

	float bonus(int id) const
	{
		return std::binary_search(ids, ids + count, id) ? 1.08f : 1.f;
	}

	void save(int now, int key, const Vec3 &position, const Vec3 &axis, float x, float y,
		const std::vector<Rank> &unbiased)
	{
		count = 0;
		for (auto entry : unbiased)
		{
			if (count == Capacity) break;
			ids[count++] = entry.second;
		}
		std::sort(ids, ids + count);
		frame = now;
		profile = key;
		eye = position;
		forward = axis;
		fovX = x;
		fovY = y;
	}
};
}
