// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstring>

#include "FxTrailExport.h"
#include "FxFire.h"

// q_math.c has a separate RNG per executable / game module.
extern "C" uint32_t Rand_ExchangeState(uint32_t seed);

namespace FxModern {

class ScopedRandom {
public:
    explicit ScopedRandom(uint32_t seed) : active(seed != 0), previous(active ? Rand_ExchangeState(seed) : 0) {}
    ~ScopedRandom() { if (active) Rand_ExchangeState(previous); }
    ScopedRandom(const ScopedRandom&) = delete;
    void operator=(const ScopedRandom&) = delete;
private:
    bool active;
    uint32_t previous;
};

inline bool ReadValues(const char* text, float* values, int count, float lo, float hi)
{
    if (!text) return false;
    for (int i = 0; i < count; ++i) {
        char* end;
        const float value = std::strtof(text, &end);
        if (end == text || !std::isfinite(value) || value < lo || value > hi) return false;
        values[i] = value;
        text = end;
    }
    return text[std::strspn(text, " \r\n\t")] == '\0';
}

struct Curve {
    static constexpr int MaxKeys = 8;
    float time[MaxKeys] = {};
    float value[MaxKeys] = {};
    int count = 0;

    bool Parse(const char* text)
    {
        Curve curve;
        if (!text) return false;
        while (*text) {
            text += std::strspn(text, " \r\n\t");
            if (!*text) break;
            if (curve.count == MaxKeys) return false;
            char* end;
            const float t = std::strtof(text, &end);
            if (end == text || !std::isfinite(t) || t < 0.0f || t > 1.0f ||
                (curve.count && t <= curve.time[curve.count - 1])) return false;
            text = end;
            const float v = std::strtof(text, &end);
            if (end == text || !std::isfinite(v) || v < 0.0f || v > 8.0f) return false;
            curve.time[curve.count] = t;
            curve.value[curve.count++] = v;
            text = end;
        }
        if (!curve.count) return false;
        *this = curve;
        return true;
    }

    float Sample(float age) const
    {
        if (!count) return 1.0f;
        if (age <= time[0]) return value[0];
        for (int i = 1; i < count; ++i) {
            if (age <= time[i]) {
                const float fraction = (age - time[i-1]) / (time[i] - time[i-1]);
                return value[i-1] + fraction * (value[i] - value[i-1]);
            }
        }
        return value[count-1];
    }
};

struct Settings {
    FxFire::Role fire = FxFire::Role::None;
    unsigned char smokeRay = 0;
    // Remember the material handle at load time, including mixed shader lists.
    int smokeShader = 0;
    bool CurlSmoke(int shader) const {
        return turbulence > 0 && (fire == FxFire::Role::Smoke ||
            (fire == FxFire::Role::None && smokeShader && shader == smokeShader));
    }
    Curve size, alpha, intensity;
    float trailWidth = 0, trailLife = 0, worldResponse = 0;
    float atlasRate = 0, atlasJitter = 0;
    float drag = 0, turbulence = 0, buoyancy = 0, wind = 0;

    bool HasMotion() const { return drag || turbulence || buoyancy || wind; }
    bool Active() const { return trailWidth > 0.0f || worldResponse > 0.0f || atlasRate > 0.0f || HasMotion() || size.count || alpha.count || intensity.count; }
};

inline bool Parse(Settings& settings, const char* key, const char* value)
{
    if (!Q_stricmp(key, "fireResponse")) {
        settings.fire = FxFire::Parse(value);
        return true;
    }
    if (!Q_stricmp(key, "trailHistory")) {
        float fields[2];
        if (ReadValues(value, fields, 2, 1.0f, 1000.0f)) {
            settings.trailWidth = std::min(32.0f, fields[0]);
            settings.trailLife = fields[1];
        }
        return true;
    }
    if (!Q_stricmp(key, "worldResponse")) {
        ReadValues(value, &settings.worldResponse, 1, 0.0f, 4.0f);
        return true;
    }
    if (!Q_stricmp(key, "atlasRate")) {
        float fields[2];
        if (ReadValues(value, fields, 2, 0.0f, 8.0f)) {
            settings.atlasRate = fields[0];
            settings.atlasJitter = std::min(1.0f, fields[1]);
        }
        return true;
    }
    if (!Q_stricmp(key, "flow")) {
        float fields[4];
        if (ReadValues(value, fields, 4, -1024.0f, 1024.0f) && fields[0] >= 0.0f &&
            fields[0] <= 32.0f && fields[1] >= 0.0f && fields[3] >= 0.0f && fields[3] <= 8.0f) {
            settings.drag = fields[0];
            settings.turbulence = fields[1];
            settings.buoyancy = fields[2];
            settings.wind = fields[3];
        }
        return true;
    }
    if (!Q_stricmp(key, "lifeSize")) { settings.size.Parse(value); return true; }
    if (!Q_stricmp(key, "lifeAlpha")) { settings.alpha.Parse(value); return true; }
    if (!Q_stricmp(key, "lifeIntensity")) { settings.intensity.Parse(value); return true; }
    return false;
}

inline float Age(int elapsed, int life)
{
    return life > 0 ? std::max(0.0f, std::min(1.0f, float(elapsed) / life)) : 0.0f;
}

inline void Integrate(const Settings& s, const float* position, const float* acceleration,
    const float* wind, float time, float dt, float* velocity)
{
    if (!(dt > 0.0f)) return;
    float force[3] = {acceleration[0], acceleration[1], acceleration[2] + s.buoyancy};
    if (s.turbulence > 0.0f) {
        // Curl of a separable vector potential. Its components have zero
        // derivative along their own axis, so nearby puffs follow a coherent field.
        const float x = position[0] * 0.028f + time * 0.71f;
        const float y = position[1] * 0.028f - time * 0.53f;
        const float z = position[2] * 0.028f + time * 0.31f;
        force[0] += s.turbulence * (std::cos(y) - std::cos(z * 1.83f + 1.2f) * 0.55f);
        force[1] += s.turbulence * (std::cos(z) - std::cos(x * 1.83f + 2.5f) * 0.55f);
        force[2] += s.turbulence * (std::cos(x) - std::cos(y * 1.83f + 3.8f) * 0.55f);
    }
    const float decay = s.drag > 0.0f ? std::exp(-s.drag * dt) : 1.0f;
    const float step = s.drag > 0.001f ? (1.0f - decay) / s.drag : dt;
    for (int axis = 0; axis < 3; ++axis)
        velocity[axis] = velocity[axis] * decay + (force[axis] + wind[axis] * s.wind) * step;
}

struct PulseField {
    struct Pulse {
        vec3_t origin = {}, axis = {};
        int start = 0;
        float radius = 0, strength = 0;
        bool forcePush = false;
    };
    Pulse pulses[8];
    unsigned next = 0;
    int last = -1000;

    void Add(const vec3_t origin, const vec3_t axis, int now, float radius, float strength, bool forcePush = false)
    {
        if (!std::isfinite(radius) || !std::isfinite(strength) || radius <= 0 || strength <= 0) return;
        Pulse& p = pulses[next++ % 8];
        VectorCopy(origin, p.origin);
        VectorCopy(axis, p.axis);
        VectorNormalize(p.axis);
        p.start = last = now;
        p.forcePush = forcePush;
        p.radius = std::min(640.0f, radius);
        p.strength = std::min(1200.0f, strength);
    }

    void Apply(const vec3_t position, int now, float dt, float response, vec3_t velocity, bool skipPush = false) const
    {
        if (now - last >= 240 || dt <= 0.0f) return;
        vec3_t impulse = {};
        for (const Pulse& p : pulses) {
            const int age = now - p.start;
            if ((skipPush && p.forcePush) || age < 0 || age >= 240 || p.radius <= 0.0f) continue;
            vec3_t offset;
            VectorSubtract(position, p.origin, offset);
            const float d2 = VectorLengthSquared(offset);
            if (d2 < 0.001f || d2 >= p.radius*p.radius) continue;
            const float distance = sqrtf(d2);
            VectorScale(offset, 1.0f / distance, offset);
            const float angle = DotProduct(offset, p.axis);
            if (angle < 0.22f) continue;
            const float falloff = (1.0f - distance / p.radius) * (1.0f - age / 240.0f);
            VectorMA(impulse, p.strength * falloff * angle, offset, impulse);
        }
        VectorMA(velocity, dt * response, impulse, velocity);
    }
};

struct Trail {
    static constexpr int MaxPoints = FX_TRAIL_MAX_POINTS;
    struct Point {
        vec3_t position;
        int time;
        float distance;
    };
    Point points[MaxPoints] = {};
    int head = 0, count = 0;

    const Point& At(int i) const { return points[(head + MaxPoints - count + i) % MaxPoints]; }

    void Add(const vec3_t position, int now)
    {
        float distance = 0.0f;
        if (count) {
            const Point& last = At(count - 1);
            vec3_t delta;
            VectorSubtract(position, last.position, delta);
            distance = VectorLength(delta);
            if (distance > 160.0f || now - last.time > 120 || now < last.time) {
                count = 0;
                distance = 0.0f;
            } else {
                if (now == last.time || distance < 1.0f) return;
                distance += last.distance;
            }
        }
        Point& p = points[head];
        VectorCopy(position, p.position);
        p.time = now;
        p.distance = distance;
        head = (head + 1) % MaxPoints;
        count = std::min(count + 1, MaxPoints);
    }

    int Build(const vec3_t eye, int now, float life, float width, const byte* rgba,
        int maxSegments, polyVert_t* edges) const
    {
        if (count < 2 || maxSegments < 1 || !rgba[3]) return 0;
        // When the older points have faded, keep the point immediately before
        // the first visible one so the first segment still tapers to zero.
        int first = 1;
        for (; first < count; ++first) {
            const float fade = std::max(0.0f, 1.0f - (now - At(first).time) / life);
            if (byte(rgba[3] * fade)) break;
        }
        if (first == count) return 0;
        --first;
        const int end = std::min(count, first + maxSegments + 1);
        for (int i = first; i < end; ++i) {
            const Point& p = At(i);
            vec3_t tangent, view, side;
            VectorSubtract(At(std::min(i+1, count-1)).position, At(std::max(i-1, 0)).position, tangent);
            VectorSubtract(eye, p.position, view);
            CrossProduct(tangent, view, side);
            if (VectorNormalize(side) == 0.0f) VectorClear(side);
            const float fade = std::max(0.0f, 1.0f - (now - p.time) / life);
            for (int j = 0; j < 2; ++j) {
                auto& v = edges[2 * (i - first) + j];
                VectorMA(p.position, (j ? -1.0f : 1.0f) * width * fade, side, v.xyz);
                v.st[0] = (p.distance - At(0).distance) * 0.03125f;
                v.st[1] = float(j);
                for (int k = 0; k < 3; ++k) v.modulate[k] = rgba[k];
                v.modulate[3] = byte(rgba[3] * fade);
            }
        }
        return end - first;
    }
};

} // namespace FxModern
