#pragma once

#include <algorithm>
#include <cmath>
#include "tr_pbr_contract.h"

namespace LightScene {
inline float Cone(float cosine, float outer, float inner, bool linear)
{
	const float t = std::max(0.f, std::min(1.f, (cosine - outer) / (inner - outer)));
	return linear ? t : t * t * (3.f - 2.f * t);
}

inline float LocalScale(float value, bool preview, float physicalScale)
{
	return Rend2PBR::PhysicalToScene(value, preview ? Rend2PBR::kDefaultPhysicalToScene : physicalScale);
}

inline float PointNumerator(float sceneCandela, float units)
{
	return sceneCandela * units * units;
}

// Stable light-space coordinates from R_SpotShadowAxis, then cookie roll.
// Both the renderer and offline callers can use the same projection.
inline bool CookieUV(float forward, float x, float y, float cosOuter, float roll, float *uv)
{
	if (forward <= 1e-4f) return false;
	const float c = cosf(roll), s = sinf(roll);
	const float left = c * x + s * y;
	const float up = -s * x + c * y;
	const float tanOuter = sqrtf(std::max(1.f - cosOuter * cosOuter, 1e-6f)) / cosOuter;
	uv[0] = .5f - .5f * left / (forward * tanOuter);
	uv[1] = .5f - .5f * up / (forward * tanOuter);
	return true;
}
}
