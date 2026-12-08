// Renderer-independent area integration and L1 receiver-probe math.
#pragma once
#include <algorithm>
#include <cmath>
namespace EmitterProbe
{
constexpr float Pi = 3.14159265358979323846f;
inline float Dot(const float *a, const float *b)
{
	return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}
inline void Cross(const float *a, const float *b, float *c)
{
	c[0] = a[1] * b[2] - a[2] * b[1];
	c[1] = a[2] * b[0] - a[0] * b[2];
	c[2] = a[0] * b[1] - a[1] * b[0];
}
inline float Normalize(float *a)
{
	float len = std::sqrt(Dot(a, a));
	if (len > 1e-8f)
		for (int c = 0; c < 3; ++c)
			a[c] /= len;
	return len;
}
inline bool Eligible(float area, float intensity, float minArea, float minIntensity, float minPower)
{
	return std::isfinite(area) && std::isfinite(intensity) && area > 0 && intensity > 0 &&
		   area >= minArea && intensity >= minIntensity && area * intensity >= minPower;
}
inline float TriangleAngle(const float *a0, const float *b0, const float *c0)
{
	float a[3], b[3], c[3], bc[3];
	for (int k = 0; k < 3; ++k)
	{
		a[k] = a0[k];
		b[k] = b0[k];
		c[k] = c0[k];
	}
	if (Normalize(a) < 1e-8f || Normalize(b) < 1e-8f || Normalize(c) < 1e-8f)
		return 0;
	Cross(b, c, bc);
	return 2 * std::atan2(std::fabs(Dot(a, bc)), 1 + Dot(a, b) + Dot(b, c) + Dot(c, a));
}
struct Sample
{
	float point[3], direction[3], solidAngle;
};
inline bool RectangleSample(const float *center, const float *right, const float *up, float hw,
							float hh, bool twoSided, const float *receiver, int x, int y, int side,
							Sample &s)
{
	float normal[3], delta[3];
	Cross(right, up, normal);
	for (int k = 0; k < 3; ++k)
		delta[k] = receiver[k] - center[k];
	float plane = Dot(normal, delta);
	if (std::fabs(plane) < 1e-5f || (!twoSided && plane <= 0))
		return false;
	float u = -1 + (2 * x + 1.0f) / side, v = -1 + (2 * y + 1.0f) / side;
	float corners[4][3];
	const int sx[4] = {-1, 1, 1, -1}, sy[4] = {-1, -1, 1, 1};
	for (int k = 0; k < 3; ++k)
	{
		s.point[k] = center[k] + u * hw * right[k] + v * hh * up[k];
		s.direction[k] = s.point[k] - receiver[k];
		for (int i = 0; i < 4; ++i)
			corners[i][k] =
				s.direction[k] + sx[i] * hw / side * right[k] + sy[i] * hh / side * up[k];
	}
	if (Normalize(s.direction) < 1e-6f)
		return false;
	s.solidAngle = TriangleAngle(corners[0], corners[1], corners[2]) +
				   TriangleAngle(corners[0], corners[2], corners[3]);
	return std::isfinite(s.solidAngle) && s.solidAngle > 0;
}
inline float RangeFade(float distance, float range)
{
	if (range <= 0)
		return 0;
	float f = distance / range;
	f = std::max(0.0f, 1 - f * f * f * f);
	return f * f;
}
// Projection of the cosine kernel onto L1, divided by pi for Lambertian diffuse.
// Stored as C1.xyz,C0 per RGB channel. Angular evaluation is clamped by the shader.
inline void Add(float out[3][4], const float *rgb, const float *direction, float solidAngle,
				float gain)
{
	float weight = solidAngle * gain / Pi;
	for (int c = 0; c < 3; ++c)
	{
		float energy = std::max(0.0f, rgb[c]) * weight;
		out[c][3] += .25f * energy;
		for (int k = 0; k < 3; ++k)
			out[c][k] += .5f * energy * direction[k];
	}
}
inline float Evaluate(const float *coeff, const float *normal)
{
	return std::max(0.0f, coeff[3] + Dot(coeff, normal));
}
} // namespace EmitterProbe
