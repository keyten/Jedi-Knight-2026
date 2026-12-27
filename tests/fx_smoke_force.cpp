// SPDX-License-Identifier: GPL-2.0-or-later
// Build with -Ishared and link shared/qcommon/q_math.c.
#include <cassert>
#include <cmath>
#include <cstring>
#include "qcommon/q_math.h"
typedef int qhandle_t;
struct polyVert_t { vec3_t xyz; vec2_t st; byte modulate[4]; };
#define Q_stricmp strcmp
#include "fx/FxModern.h"

static int traces;
static bool clear = true;
bool FxFire::Visible(const vec3_t, const vec3_t) {
    ++traces;
    return clear;
}

int main() {
    FxModern::Settings s;
    s.smokeShader = 12;
    assert(!s.CurlSmoke(12));
    FxModern::Parse(s, "flow", ".68 97 51 .42");
    assert(s.CurlSmoke(12) && !s.CurlSmoke(13));
    s.fire = FxFire::Role::Spark;
    assert(!s.CurlSmoke(12));
    s.fire = FxFire::Role::Smoke;
    assert(s.CurlSmoke(13));

    const vec3_t origin = {}, axis = {1,0,0}, front = {100,0,0};
    const vec3_t side = {0,100,0}, back = {-100,0,0}, far = {400,0,0};
    const vec3_t up = {50,0,86.60254f}, left = {50,86.60254f,0};
    for (bool pull : {false, true}) {
        FxFire::Field field = {};
        field.Cast(0, origin, axis, 400, 1, pull);
        vec3_t v = {};
        traces = 0;
        for (auto p : {side, back, far})
            field.Sample(p, p, 230, 180, v, 240);
        assert(!traces && !VectorLengthSquared(v));
        for (int t = 60; t <= 230; t += 10)
            field.Sample(front, front, t, 10, v, 240);
        assert(traces == 1 && std::fabs(v[0] - (pull ? -180 : 180)) < 0.001f);
        for (auto p : {up, left}) {
            vec3_t off = {};
            field.Sample(p, p, 230, 180, off, 240);
            assert(std::fabs(off[0] - v[0] * .25f) < .001f);
            const auto fire = field.Sample(p, p, 140);
            assert(std::fabs(fire.bend[0] - (pull ? -.1875f : .1875f)) < .001f);
        }
        field.Advance(400, 16);
        assert(!field.count);
    }
    FxModern::PulseField pulses = {};
    pulses.Add(origin, axis, 0, 400, 200, true);
    vec3_t legacy = {};
    pulses.Apply(front, 100, .016f, 1, legacy, true);
    assert(!VectorLengthSquared(legacy));
    pulses.Add(origin, axis, 0, 400, 200);
    pulses.Apply(front, 100, .016f, 1, legacy, true);
    assert(legacy[0] > 0);

    FxFire::Field blocked = {};
    blocked.Cast(0, origin, axis, 400, 1, false);
    clear = false;
    traces = 0;
    vec3_t v = {};
    unsigned char hint = 255;
    for (int i = 0; i < 20; ++i) {
        vec3_t p = {100, float(i * 17), 0};
        blocked.Sample(p, p, 220, 16, v, 240, &hint);
    }
    assert(!VectorLengthSquared(v) && traces == FxFire::Field::MaxTraces);
    blocked.Advance(230, 16);
    blocked.Sample(front, front, 220, 16, v, 240, &hint);
    assert(hint == 0 && traces == FxFire::Field::MaxTraces);
    clear = true;
    blocked.Sample(up, up, 220, 16, v, 240, &hint);
    assert(v[2] > 0 && traces == FxFire::Field::MaxTraces + 1);
    return 0;
}
