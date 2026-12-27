// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <cmath>

namespace FxFire {

enum class Role : unsigned char { None, Base, Flame, Smoke, Spark, Light };

inline Role Parse(const char* value)
{
    if (!Q_stricmp(value, "base")) return Role::Base;
    if (!Q_stricmp(value, "flame")) return Role::Flame;
    if (!Q_stricmp(value, "smoke")) return Role::Smoke;
    if (!Q_stricmp(value, "spark")) return Role::Spark;
    if (!Q_stricmp(value, "light")) return Role::Light;
    return Role::None;
}

inline float Smooth(float x)
{
    x = std::max(0.0f, std::min(1.0f, x));
    return x * x * (3.0f - 2.0f * x);
}

struct Response {
    vec3_t bend = {};
    float brightness = 1.0f;

    void Deform(Role role, float age, const vec3_t left, vec3_t position,
                float& radius, float& rotation) const
    {
        // Rotate around the foot. Older tongues travel further than fresh fuel.
        const float lever = role == Role::Base ? 0.13f : 0.48f + 0.52f * age;
        const float tilt = DotProduct(left, bend) * lever;
        const float scale = 0.30f + 0.70f * brightness;
        VectorMA(position, radius * scale * lever * 0.76f, bend, position);
        position[2] -= radius * (0.64f * (1.0f - scale) + 0.30f * tilt * tilt * scale);
        radius *= scale;
        rotation += 54.0f * tilt;
    }
};

// Implemented by the SP / MP trace adapters. Cache nearby samples per cast,
// including blocked rays, so a whole torch usually costs one trace.
bool Visible(const vec3_t from, const vec3_t to);
struct Wave {
    vec3_t origin, axis;
    float radius, power;
    int start;
    // One ray per nearby group of emitters. Search newest first since a
    // runner normally submits its flame, smoke and light together.
    struct Ray {
        vec3_t point;
        bool clear;

        bool Near(const vec3_t p) const {
            const float x = point[0] - p[0], y = point[1] - p[1], z = point[2] - p[2];
            return x*x + y*y + z*z < 16.0f * 16.0f;
        }
    };
    Ray rays[64];
    unsigned rayCount;

    bool Reaches(const vec3_t emitter, int& budget, unsigned char* hint)
    {
        // A drifting puff usually stays near its previous ray. Validate the
        // index and distance even when another cast has reused this slot.
        if (hint && *hint < rayCount && rays[*hint].Near(emitter))
            return rays[*hint].clear;
        for (unsigned i = rayCount; i > 0; --i) {
            const Ray& ray = rays[i - 1];
            if (ray.Near(emitter)) {
                if (hint) *hint = static_cast<unsigned char>(i - 1);
                return ray.clear;
            }
        }
        if (!budget) return false;
        --budget;
        const bool clear = Visible(origin, emitter);
        if (rayCount < 64) {
            if (hint) *hint = static_cast<unsigned char>(rayCount);
            Ray& ray = rays[rayCount++];
            VectorCopy(emitter, ray.point);
            ray.clear = clear;
        }
        return clear;
    }
};

struct Field {
    Wave waves[8];
    static constexpr int MaxTraces = 8;
    int traceBudget = MaxTraces;
    unsigned first = 0, count = 0;

    void Advance(int now, int looseStep = -1)
    {
        traceBudget = MaxTraces;
        while (count) {
            const int age = now - waves[first].start;
            if (age < 0) {
                count = 0;
                return;
            }
            // Smoke only needs the travelling impulse, not the flame recovery.
            if (age < (looseStep < 0 ? 1100.0f : 180.0f + looseStep + 0.5f * waves[first].radius)) break;
            first = (first + 1) % 8;
            --count;
        }
    }

    void Cast(int now, const vec3_t origin, const vec3_t axis, float radius,
              float strength, bool pull)
    {
        if (count == 8) {
            first = (first + 1) % 8;
            --count;
        }
        Wave& wave = waves[(first + count++) % 8];
        VectorCopy(origin, wave.origin);
        VectorCopy(axis, wave.axis);
        wave.radius = radius;
        wave.power = pull ? -strength : strength;
        wave.start = now;
        wave.rayCount = 0;
    }

    // Loose particles integrate a short gust once. Attached layers sample the
    // full envelope by world position, including particles born during relight.
    Response Sample(const vec3_t point, const vec3_t emitter, int now,
                    int step = 0, float* velocity = nullptr, float speed = 0,
                    unsigned char* hint = nullptr)
    {
        Response result;
        for (unsigned i = 0; i < count; ++i) {
            Wave& wave = waves[(first + i) % 8];
            const int elapsed = now - wave.start;
            if (velocity && elapsed >= 180 + step + 0.5f * wave.radius) continue;
            vec3_t delta;
            VectorSubtract(point, wave.origin, delta);
            const float d2 = VectorLengthSquared(delta);
            if (d2 < 0.01f || d2 >= wave.radius * wave.radius) continue;
            const float distance = std::sqrt(d2);
            const float age = elapsed - distance * 0.5f;
            if (age <= 0 || age >= (velocity ? 180.0f + step : 820.0f)) continue;
            const float aim = DotProduct(delta, wave.axis) / distance;
            // Visual gusts cover the forward hemisphere independently of gameplay rank.
            if (aim <= 0.0f || !wave.Reaches(emitter, traceBudget, hint)) continue;
            const float edge = Smooth(aim);
            const float force = wave.power * edge * (1.0f - distance / wave.radius);
            if (velocity) {
                const float impulse = Smooth(age / 180.0f) - Smooth((age - step) / 180.0f);
                VectorMA(velocity, speed * force * impulse / distance, delta, velocity);
                continue;
            }
            const float gust = Smooth(age / 85.0f) * (1.0f - Smooth((age - 95.0f) / 370.0f));
            VectorMA(result.bend, gust * force / distance, delta, result.bend);
            const float blowout = Smooth((std::fabs(force) - 0.74f) / 0.24f);
            const float recovery = Smooth((age - 180.0f - 116.0f * blowout) / (270.0f + 254.0f * blowout));
            const float dim = 0.28f * std::fabs(force) + 0.80f * blowout;
            result.brightness *= 1.0f - std::min(1.0f, dim) * Smooth((age - 45.0f) / 105.0f) * (1.0f - recovery);
        }
        const float length2 = VectorLengthSquared(result.bend);
        if (length2 > 1.0f) VectorScale(result.bend, 1.0f / std::sqrt(length2), result.bend);
        return result;
    }
};

} // namespace FxFire
