// Copyright (C) 2026 OpenJK contributors. GPL-2.0-or-later.
#pragma once

#include <algorithm>
#include <cmath>
#include <vector>

// Bake a channel guide once, on the exposed-water mask. A harmonic travel
// coordinate has reflecting banks/obstacles; its gradient follows the whole
// channel, rather than only deflecting a uniform vector in a narrow shore band.
// The resolved material direction chooses upstream/downstream terminal slabs.
// This is a bounded geometric routing heuristic, not a time-stepped fluid sim.
static void R_WaterChannelGuide(const std::vector<unsigned char>& mask, int w, int h,
    float dx, float dy, const float direction[2], std::vector<float>& guide)
{
    const int count = w * h;
    guide.assign(count * 2, 0.0f);
    std::vector<unsigned char> visited(count, 0), fixed(count, 0);
    std::vector<float> potential(count, 0.0f);
    std::vector<int> cells;
    const float wx = 1.0f / (dx * dx), wy = 1.0f / (dy * dy);
    const int offsets[4] = { -1, 1, -w, w };
    auto neighbor = [&](int i, int k) -> int {
        const int j = i + offsets[k];
        if (j < 0 || j >= count || (k < 2 && i / w != j / w) || !mask[j]) return -1;
        return j;
    };
    auto projection = [&](int i) -> float {
        return (i % w + 0.5f) * dx * direction[0] + (i / w + 0.5f) * dy * direction[1];
    };
    for (int start = 0; start < count; ++start)
    {
        if (!mask[start] || visited[start]) continue;
        cells.clear(); cells.push_back(start); visited[start] = 1;
        float lo = projection(start), hi = lo;
        for (size_t c = 0; c < cells.size(); ++c)
        {
            const int i = cells[c];
            lo = std::min(lo, projection(i)); hi = std::max(hi, projection(i));
            for (int k = 0; k < 4; ++k)
            {
                const int j = neighbor(i, k);
                if (j >= 0 && !visited[j]) { visited[j] = 1; cells.push_back(j); }
            }
        }
        const float span = hi - lo;
        for (int i : cells)
        {
            const float t = span > 0.001f ? (projection(i) - lo) / span : 0.5f;
            potential[i] = t;
            fixed[i] = t <= 0.08f || t >= 0.92f;
            guide[i * 2] = direction[0]; guide[i * 2 + 1] = direction[1];
        }
        if (cells.size() < 16 || span < 4.0f * std::max(dx, dy)) continue;
        // Red/black SOR: fixed work bound, deterministic, no allocations inside
        // relaxation. Closed neighbors contribute zero flux, including islands.
        for (int pass = 0; pass < 768; ++pass)
        {
            float change = 0.0f;
            for (int parity = 0; parity < 2; ++parity) for (int i : cells)
            {
                if (fixed[i] || ((i % w + i / w) & 1) != parity) continue;
                float sum = 0.0f, weight = 0.0f;
                for (int k = 0; k < 4; ++k)
                {
                    const int j = neighbor(i, k);
                    if (j < 0) continue;
                    const float a = k < 2 ? wx : wy;
                    sum += potential[j] * a; weight += a;
                }
                if (weight <= 0.0f) continue;
                const float delta = 1.7f * (sum / weight - potential[i]);
                potential[i] += delta;
                change = std::max(change, std::fabs(delta));
            }
            if (pass >= 32 && change < 0.00001f) break;
        }
        for (int i : cells)
        {
            float slope[2] = {};
            for (int axis = 0; axis < 2; ++axis)
            {
                const int a = neighbor(i, axis * 2), b = neighbor(i, axis * 2 + 1);
                // Reflect at dry boundaries; halve the normal gradient there.
                slope[axis] = ((b >= 0 ? potential[b] : potential[i]) -
                    (a >= 0 ? potential[a] : potential[i])) / (2.0f * (axis ? dy : dx));
            }
            const float length = std::sqrt(slope[0] * slope[0] + slope[1] * slope[1]);
            if (length > 0.000001f / std::max(dx, dy))
            { guide[i * 2] = slope[0] / length; guide[i * 2 + 1] = slope[1] / length; }
        }
    }
}
