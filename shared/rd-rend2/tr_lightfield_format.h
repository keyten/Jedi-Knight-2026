// Light field files (tr_lightfield.cpp): nodes, bricks and their encoding. No GL, no renderer.
//
// A node stores the light that arrives at a point from the fixed lamps: rgb and six lobes,
// one per axis direction, each with its share of the light and a mean direction m (towards
// the lamps, |m| <= 1). One lobe for all lamps would cancel lamps that face each other. A
// Henyey-Greenstein medium convolved with a Henyey-Greenstein light distribution of mean
// cosine |m| is Henyey-Greenstein again, with g * |m|, so share * phase(g * |m|, m) is
// positive and keeps the peak of a single lamp.
//
// 8x8x8 nodes are a brick. A brick has a layer per lamp group that reaches it: group 0
// never changes, every other group has a live brightness (blinking or switchable lamps, and
// the area of the map: a closed door hides the lamps behind it). 4x4x4 bricks are a file.
#pragma once

#include <algorithm>
#include <math.h>
#include <stdint.h>
#include <string.h>
#include <vector>
#include <zlib.h>

namespace LightField
{
constexpr uint32_t FileMagic = 0x31464c52;	// RLF1
constexpr uint32_t FileVersion = 4;
constexpr int BrickNodes = 8;
constexpr int BrickCells = BrickNodes * BrickNodes * BrickNodes;
constexpr int RegionBricks = 4;
constexpr int Lobes = 6;		// +x -x +y -y +z -z
constexpr int NodeBytes = 5 + 4 * Lobes;	// log2 brightness (2), rgb share (3), lobes: share, mean direction (3)
constexpr int LayerBytes = BrickCells * NodeBytes;
constexpr int LogLevels = 2048;
constexpr float LogSteps = 64.0f, LogMin = -20.0f;

// Light arriving at a point. A lobe takes the squared component of the direction to the lamp along its
// axis, so the lobes add up to the whole light, change smoothly and keep opposite lamps apart.
// lobe: luminance times the direction to the lamps (3), luminance
struct Node
{
	float rgb[3], lobe[Lobes][4];
	void AddDirection(const float *direction, float luminance)
	{
		for (int j = 0; j < 3; ++j)
		{
			const float part = luminance * direction[j] * direction[j];
			float *out = lobe[2 * j + (direction[j] < 0.0f)];
			for (int c = 0; c < 3; ++c) out[c] += part * direction[c];
			out[3] += part;
		}
	}
};
struct Layer { uint16_t group; std::vector<uint8_t> data; };	// planes of BrickCells bytes
struct Brick { int coord[3]; std::vector<Layer> layers; };

// Lamps this close to their surface stay analytic: the field takes over between Near / 2 and Near.
// Only lamps with a long reach are bright enough at two steps for the shape of their halo to show.
// The reach of a blinking lamp follows its brightness, the distance must not.
inline float NearDistance(float step, float reach, bool blinks)
{
	return step * (blinks ? 2.0f : std::min(4.0f, std::max(2.0f, reach / (4.0f * step))));
}
inline float FieldShare(float distance, float nearReach)
{
	const float t = std::min(1.0f, std::max(0.0f, (distance - 0.5f * nearReach) / (0.5f * nearReach)));
	return t * t * (3.0f - 2.0f * t);
}

inline int FloorDiv(int a, int b) { return a >= 0 ? a / b : -((b - 1 - a) / b); }
inline float Luminance(const float *c) { return 0.2126f * c[0] + 0.7152f * c[1] + 0.0722f * c[2]; }

inline void EncodeNode(const Node &node, uint8_t *data, int cell)
{
	const float peak = std::max(node.rgb[0], std::max(node.rgb[1], node.rgb[2]));
	const int level = peak > 0.0f ? int(floorf((log2f(peak) - LogMin) * LogSteps + 0.5f)) : 0;
	if (level <= 0)
	{
		for (int plane = 0; plane < NodeBytes; ++plane) data[plane * BrickCells + cell] = 0;
		return;
	}
	const int clamped = std::min(level, LogLevels - 1);
	data[cell] = uint8_t(clamped >> 8);
	data[BrickCells + cell] = uint8_t(clamped);
	for (int c = 0; c < 3; ++c)
		data[(2 + c) * BrickCells + cell] = uint8_t(255.0f * node.rgb[c] / peak + 0.5f);
	const float luminance = Luminance(node.rgb);
	for (int i = 0; i < Lobes; ++i)
	{
		const float *lobe = node.lobe[i];
		const int share = std::min(255, int(255.0f * lobe[3] / luminance + 0.5f));
		data[(5 + 4 * i) * BrickCells + cell] = uint8_t(share);
		for (int c = 0; c < 3; ++c)
		{
			const float m = share ? std::min(1.0f, std::max(-1.0f, lobe[c] / lobe[3])) : 0.0f;
			data[(6 + 4 * i + c) * BrickCells + cell] = uint8_t(int8_t(floorf(127.0f * m + 0.5f)));
		}
	}
}

inline const float *LevelTable()
{
	static const std::vector<float> table = [] {
		std::vector<float> levels(LogLevels, 0.0f);
		for (int i = 1; i < LogLevels; ++i) levels[i] = exp2f(LogMin + i / LogSteps) / 255.0f;
		return levels;
	}();
	return table.data();
}

inline uint16_t PackHalf(float value)
{
	uint32_t bits;
	memcpy(&bits, &value, 4);
	const uint32_t sign = bits >> 16 & 0x8000u;
	const int exponent = int(bits >> 23 & 255u) - 112;
	const uint32_t mantissa = bits & 0x7fffffu;
	if (exponent >= 31) return uint16_t(sign | 0x7bffu);
	if (exponent <= 0) return uint16_t(exponent < -10 ? sign : sign | (mantissa | 0x800000u) >> (14 - exponent));
	return uint16_t(sign | exponent << 10 | mantissa >> 13);
}

inline uint32_t PackRgb9e5(const float *rgb)
{
	const float top = std::min(65408.0f, std::max(rgb[0], std::max(rgb[1], rgb[2])));
	if (!(top > 0.0f)) return 0;
	int exponent = std::max(-16, int(floorf(log2f(top)))) + 16;
	float scale = ldexpf(1.0f, 24 - exponent);
	if (int(top * scale + 0.5f) == 512) scale = ldexpf(1.0f, 24 - ++exponent);
	uint32_t packed = uint32_t(exponent) << 27;
	for (int c = 0; c < 3; ++c)
		packed |= uint32_t(std::min(511, int(std::min(std::max(rgb[c], 0.0f), 65408.0f) * scale + 0.5f))) << (9 * c);
	return packed;
}

// Sum of the layers, each times the rgb factor of its group. factors: 3 floats per group.
// lobes: Lobes blocks of BrickCells half float texels, LobeScale times the values of Node::lobe
constexpr float LobeScale = 256.0f;
inline void ComposeBrick(const Brick &brick, const float *factors, uint32_t *color, uint16_t *lobes)
{
	const float *levels = LevelTable();
	static const float zero[3] = {};
	float sum[4 * Lobes];
	for (int cell = 0; cell < BrickCells; ++cell)
	{
		float rgb[3] = {};
		bool lit = false;
		for (const auto &layer : brick.layers)
		{
			const uint8_t *data = layer.data.data() + cell;
			const int level = (data[0] << 8 | data[BrickCells]) & (LogLevels - 1);
			const float *factor = factors + 3 * layer.group;
			if (!level || !memcmp(factor, zero, sizeof(zero))) continue;
			if (!lit) memset(sum, 0, sizeof(sum));
			lit = true;
			float light[3];
			for (int c = 0; c < 3; ++c)
			{
				light[c] = levels[level] * data[(2 + c) * BrickCells] * factor[c];
				rgb[c] += light[c];
			}
			const float scale = Luminance(light) * LobeScale / 255.0f;
			for (int i = 0; i < Lobes; ++i)
			{
				const uint8_t *lobe = data + (5 + 4 * i) * BrickCells;
				if (!*lobe) continue;
				const float weight = scale * *lobe;
				for (int c = 0; c < 3; ++c) sum[4 * i + c] += weight / 127.0f * int8_t(lobe[(1 + c) * BrickCells]);
				sum[4 * i + 3] += weight;
			}
		}
		color[cell] = lit ? PackRgb9e5(rgb) : 0;
		for (int i = 0; i < Lobes; ++i)
			for (int c = 0; c < 4; ++c) lobes[4 * (i * BrickCells + cell) + c] = lit ? PackHalf(sum[4 * i + c]) : 0;
	}
}

// Bricks of one region -> file bytes: raw size, zlib( count, per brick: index, layers, per layer: group, delta coded planes )
inline std::vector<uint8_t> PackRegion(const std::vector<const Brick *> &bricks)
{
	std::vector<uint8_t> raw(4);
	const uint32_t count = uint32_t(bricks.size());
	memcpy(raw.data(), &count, 4);
	for (const Brick *brick : bricks)
	{
		int index = 0;
		for (int j = 2; j >= 0; --j)
			index = index * RegionBricks + brick->coord[j] - FloorDiv(brick->coord[j], RegionBricks) * RegionBricks;
		raw.push_back(uint8_t(index));
		raw.push_back(uint8_t(brick->layers.size()));
		for (const auto &layer : brick->layers)
		{
			raw.push_back(uint8_t(layer.group));
			raw.push_back(uint8_t(layer.group >> 8));
			uint8_t previous = 0;
			for (uint8_t value : layer.data)
			{
				raw.push_back(uint8_t(value - previous));
				previous = value;
			}
		}
	}
	uLongf bytes = compressBound(uLong(raw.size()));
	std::vector<uint8_t> file(4 + bytes);
	const uint32_t rawSize = uint32_t(raw.size());
	memcpy(file.data(), &rawSize, 4);
	if (compress2(file.data() + 4, &bytes, raw.data(), uLong(raw.size()), 9) != Z_OK) return {};
	file.resize(4 + bytes);
	return file;
}

inline bool UnpackRegion(const uint8_t *file, size_t size, const int region[3], int numGroups, std::vector<Brick> &bricks)
{
	bricks.clear();
	constexpr int regionCells = RegionBricks * RegionBricks * RegionBricks;
	uint32_t rawSize = 0, count = 0;
	if (size < 4) return false;
	memcpy(&rawSize, file, 4);
	if (rawSize < 4 || rawSize > 64u << 20) return false;
	std::vector<uint8_t> raw(rawSize);
	uLongf bytes = rawSize;
	if (uncompress(raw.data(), &bytes, file + 4, uLong(size - 4)) != Z_OK || bytes != rawSize) return false;
	memcpy(&count, raw.data(), 4);
	if (count > uint32_t(regionCells)) return false;
	size_t at = 4;
	for (uint32_t i = 0; i < count; ++i)
	{
		if (at + 2 > raw.size() || raw[at] >= regionCells) return false;
		Brick brick;
		const int index = raw[at++], layers = raw[at++];
		brick.coord[0] = region[0] * RegionBricks + index % RegionBricks;
		brick.coord[1] = region[1] * RegionBricks + index / RegionBricks % RegionBricks;
		brick.coord[2] = region[2] * RegionBricks + index / (RegionBricks * RegionBricks);
		if (at + size_t(layers) * (2 + LayerBytes) > raw.size()) return false;
		for (int k = 0; k < layers; ++k)
		{
			Layer layer;
			layer.group = uint16_t(raw[at] | raw[at + 1] << 8);
			at += 2;
			if (layer.group >= numGroups) return false;
			layer.data.resize(LayerBytes);
			uint8_t previous = 0;
			for (auto &value : layer.data) value = previous = uint8_t(previous + raw[at++]);
			brick.layers.push_back(std::move(layer));
		}
		bricks.push_back(std::move(brick));
	}
	return true;
}
} // namespace LightField
