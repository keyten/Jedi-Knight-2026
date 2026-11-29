"""GPU equivalence of the shared liquid broad phase against the original exact queries.

Build test_liquid_spatial_native.cpp as a shared library, then pass --native PATH.
Uses the production CPU builder, production GLSL, and pre-change shader oracle.
"""
import argparse
import ctypes as C
import math
import random
import struct
import subprocess
from pathlib import Path

import test_liquids_gl as liquid
from test_volumetric_compute import ROOT, SDL, gl, U, I, F, P


class Node(C.Structure):
    _fields_ = [('mins', F * 4), ('maxs', F * 4), ('info', U * 4)]


def member_offset(prog, name):
    names = (C.c_char_p * 1)(name.encode())
    index, offset = U(), I()
    gl('glGetUniformIndices', None, U, I, C.POINTER(C.c_char_p), C.POINTER(U))(prog, 1, names, C.byref(index))
    assert index.value != 0xffffffff, name
    gl('glGetActiveUniformsiv', None, U, I, C.POINTER(U), U, C.POINTER(I))(prog, 1, C.byref(index), 0x8A3B, C.byref(offset))
    return offset.value


def enable_spatial(scene, native):
    n = len(scene.brushes)
    lo, hi, nodes = (F * 4 * 32)(), (F * 4 * 32)(), (Node * 63)()
    for i, b in enumerate(scene.brushes):
        lo[i][:3], hi[i][:3] = b.mins, b.maxs
    used = native.BuildLiquidSpatial(lo, hi, n, nodes)
    assert (used == 0) == (n == 0)
    if used:
        assert nodes[0].info[0] == used
        assert nodes[0].info[2] == ((1 << n) - 1)
    gl('glBindBuffer', None, U, U)(0x8A11, scene.ubo)
    put = gl('glBufferSubData', None, U, C.c_ssize_t, C.c_ssize_t, P)
    put(0x8A11, member_offset(scene.prog, 'u_LiquidView') + 12, 4, C.byref(F(used)))
    if used:
        put(0x8A11, member_offset(scene.prog, 'u_LiquidSpatial[0].mins'), used * C.sizeof(Node), nodes)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--native', type=Path, required=True)
    args = ap.parse_args()
    native = C.CDLL(str(args.native.resolve()))
    native.BuildLiquidSpatial.argtypes = [P, P, I, P]
    native.BuildLiquidSpatial.restype = I
    window, context = liquid.context(b'Liquid spatial regression')
    try:
        print(gl('glGetString', C.c_char_p, U)(0x1F01).decode(), flush=True)
        old = subprocess.check_output(['git', 'show', '543e363e4:shared/rd-rend2/glsl/liquid_common.glsl'], cwd=ROOT).decode().split('/*[Fragment]*/')[1]
        oracle = liquid.compile_probe(liquid.PROBE, old)
        cached = liquid.compile_probe(liquid.PROBE)
        small = liquid.compile_probe(liquid.PROBE, '#define LIQUID_QUERY_LIMIT 2\n' + liquid.fragment('liquid_common'))
        rng = random.Random(74119)
        checks, bounded_checks, maximum = 0, 0, 0.0
        for count in [0, 1, 2, 3, 4, 8, 17, 31, 32]:
            brushes = []
            for i in range(count):
                # Separate regions, overlap/touching layers, sloped planes,
                # original-order ties and differing physical/optical classes.
                x = (i % 4) * 180.0
                z = -240.0 + (i // 4) * 30.0
                extra = [((1, 0, 1), x + z + 100)] if i % 3 == 0 else []
                brushes.append(liquid.Brush([x, -80, z], [x + 200, 80, z + 60],
                    extra=extra, cls=i % 3, medium=(i // 3) % 3))
            cases = []
            for _ in range(512):
                o = [rng.uniform(-400, 1000), rng.uniform(-250, 250), rng.uniform(-400, 200)]
                d = liquid.normalize([rng.uniform(-1, 1) for _ in range(3)])
                a = rng.uniform(0, 300)
                mask = rng.getrandbits(32)
                signed = mask if mask < 0x80000000 else mask - 0x100000000
                cases += [(0, o, d, a, a + rng.uniform(1, 1500), signed),
                          (1, o, liquid.normalize([d[0], d[1], abs(d[2]) + .1]), 0, 0, -1),
                          (2, o, d, 0, 0, -1), (3, o, [0, 0, 500], 0, 1, -1),
                          (4, o, [0, 0, 500], 0, 1, -1)]
            for b in brushes:
                for eps in [-1e-4, 0, 1e-4, .9999, 1.0001]:
                    o = [b.mins[0] - eps, 0, (b.mins[2] + b.maxs[2]) * .5]
                    for d in [[1, 0, 0], [0, 1, 0], [0, 0, 1], [-1e-9, 0, 1]]:
                        cases += [(0, o, d, 0, 1000, -1), (2, o, d, 0, 0, -1), (4, o, [0, 0, 500], 0, 1, -1)]
            ref = liquid.Scene(oracle, brushes, liquid.MATERIALS)
            expected = ref.run(cases)
            ref.delete()
            scene = liquid.Scene(cached, brushes, liquid.MATERIALS)
            enable_spatial(scene, native)
            actual = scene.run(cases)
            for i, (a, b) in enumerate(zip(expected, actual)):
                for x, y in zip(a, b):
                    assert math.isfinite(y) and abs(x - y) <= max(1e-5, abs(x) * 1e-6), (count, i, cases[i], a, b)
                    maximum = max(maximum, abs(x - y))
            if count <= 2:
                limited = liquid.Scene(small, brushes, liquid.MATERIALS)
                bounded = limited.run(cases)
                for i, (a, b) in enumerate(zip(expected, bounded)):
                    for x, y in zip(a, b):
                        assert math.isfinite(y) and abs(x - y) <= max(1e-5, abs(x) * 1e-6), ('bounded', count, i, a, b)
                        maximum = max(maximum, abs(x - y))
                bounded_checks += len(cases)
                limited.delete()
            checks += len(cases)
            scene.delete()
            print('PASS:', count, 'brushes,', len(cases), 'point/ray/optical queries', flush=True)
        # Caustics reuse these queries too: exercise animated surface terms,
        # interaction texture and sun/local/baked source paths.
        probe = liquid.PROBE.replace('\n\telse\n\t\tresults[i] = vec4(float(LiquidPointClass',
            '\n\telse if (mode == 5)\n\t\tresults[i] = vec4(LiquidBakedLightTransmittance(a.xyz, b.xyz, true, 1.0), 0.0);\n\telse\n\t\tresults[i] = vec4(float(LiquidPointClass')
        caustic_ref = liquid.compile_probe(probe, old)
        caustic_cached = liquid.compile_probe(probe)
        caustic_small = liquid.compile_probe(probe, '#define LIQUID_QUERY_LIMIT 2\n' + liquid.fragment('liquid_common'))
        caustic_checks = 0
        for count in [1, 2]:
            brushes = [liquid.Brush([-256, -256, -128], [256, 256, 0]),
                       liquid.Brush([128, -256, -128], [512, 256, 0])][:count]
            for waves in [False, True]:
                for interaction in [False, True]:
                    cases = []
                    for _ in range(64):
                        p = [rng.uniform(-64, 180), rng.uniform(-64, 64), rng.uniform(-110, -10)]
                        sun = liquid.normalize([.2, .1, 1])
                        cases += [(1, p, sun, 0, 0, -1), (3, p, [32, 64, 400], 0, 1, -1),
                                  (4, p, [32, 64, 400], 0, 1, -1), (5, p, sun, 0, 0, -1)]
                    ref = liquid.Scene(caustic_ref, brushes, liquid.MATERIALS,
                        surface_caustics=interaction, ambient_waves=waves, light_mask=7, baked_mode=2)
                    expected = ref.run(cases)
                    ref.delete()
                    for prog in [caustic_cached, caustic_small]:
                        scene = liquid.Scene(prog, brushes, liquid.MATERIALS,
                            surface_caustics=interaction, ambient_waves=waves, light_mask=7, baked_mode=2)
                        if prog == caustic_cached: enable_spatial(scene, native)
                        for a, b in zip(expected, scene.run(cases)):
                            for x, y in zip(a, b):
                                assert math.isfinite(y) and abs(x-y) <= max(1e-5, abs(x)*1e-6), ('caustic', count, waves, interaction, a, b)
                                maximum = max(maximum, abs(x-y))
                        caustic_checks += len(cases)
                        scene.delete()
        print('PASS:', checks, 'general +', bounded_checks, 'bounded +', caustic_checks,
              'caustic comparisons; maximum difference', maximum, flush=True)
        assert gl('glGetError', U)() == 0
    finally:
        liquid.close_context(window, context)


if __name__ == '__main__':
    main()
