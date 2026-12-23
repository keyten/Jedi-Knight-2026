"""GPU regression for rectangle scattering: real injection, analytic solid angle."""
import ctypes as C
import math
from test_liquids_gl import context, close_context
from test_volumetric_compute import gl, program, uniform_buffer, SAMPLERS, U, I, F, P

PROBE = r"""
layout(std430, binding = 0) writeonly buffer Results { vec4 results[]; };
uniform vec4 u_TestPoint;
uniform float u_TestG;
uniform bool u_TestSuppressStatic;
void main()
{
    if (gl_LocalInvocationIndex != 0u) return;
    g_froxelCompare = ivec4(0);
    if (u_TestPoint.w > 0.5)
        g_froxelCompare[RC_VOLUMETRICAREALIGHTS >> 5] = 1 << (RC_VOLUMETRICAREALIGHTS & 31);
    vec3 a, b, c, d;
    DynamicLights(1u << 24, u_TestPoint.xyz, vec3(0, 0, 1), vec4(u_TestG), 0.0, vec2(0), u_TestSuppressStatic, a, b, c, d);
    FroxelStaticLight lamp = FroxelStaticLight(vec3(2.0), vec3(0), vec3(0), vec4(1));
    FroxelMediumSample medium = FroxelMediumSample(vec3(0.002), vec3(0), vec3(0),
        vec3(u_TestG), 0.004, 1.0, 0.0);
    results[0] = vec4(a, FroxelStaticLobe(lamp, 3).r);
    results[1] = vec4(FroxelScatter(medium, a, b, c), medium.extinction);
}
"""


def main():
    window, ctx = context(b'Volumetric rectangle regression')
    try:
        for physical in (False, True):
            for compute in (False, True):
                variant = program('volumetric_inject', compute, False, False, physical=physical, local=True)
                gl('glDeleteProgram', None, U)(variant)
        shader = program('volumetric_inject', True, False, False, probe=PROBE, local=True)
        gl('glUseProgram', None, U)(shader)
        buffers = [uniform_buffer(shader, 'VolumetricFog', {'u_FroxelShadowParams': (0, 0, 1, 0)}, 0),
                   uniform_buffer(shader, 'Lights', {}, 1)]
        for unit, name in enumerate(SAMPLERS):
            loc = gl('glGetUniformLocation', I, U, C.c_char_p)(shader, name.encode())
            gl('glUniform1i', None, I, I)(loc, unit)
        # One cluster index and one five-texel rectangle, no geometry shadow.
        textures = []
        for name, fmt, data in [
                ('u_FPlusGridMap', 0x8236, (U * 1)(0)),
                ('u_FPlusLights', 0x8814, (F * 20)(
                    0, 0, 0, 100, 2, 1, .5, -1,
                    1, 0, 0, 2, 0, 1, 0, -2000, 1, 0, -1, 105))]:
            buf, tex = U(), U()
            gl('glGenBuffers', None, I, C.POINTER(U))(1, C.byref(buf))
            buffers.append(buf)
            gl('glBindBuffer', None, U, U)(0x8C2A, buf)
            gl('glBufferData', None, U, C.c_ssize_t, P, U)(0x8C2A, C.sizeof(data), data, 0x88E4)
            gl('glGenTextures', None, I, C.POINTER(U))(1, C.byref(tex))
            textures.append(tex)
            gl('glActiveTexture', None, U)(0x84C0 + SAMPLERS.index(name))
            gl('glBindTexture', None, U, U)(0x8C2A, tex)
            gl('glTexBuffer', None, U, U, U)(0x8C2A, fmt, buf)
        result = (F * 8)()
        out = U()
        gl('glGenBuffers', None, I, C.POINTER(U))(1, C.byref(out))
        buffers.append(out)
        gl('glBindBuffer', None, U, U)(0x90D2, out)
        gl('glBufferData', None, U, C.c_ssize_t, P, U)(0x90D2, C.sizeof(result), None, 0x88E4)
        gl('glBindBufferBase', None, U, U, U)(0x90D2, 0, out)
        loc = gl('glGetUniformLocation', I, U, C.c_char_p)(shader, b'u_TestPoint')
        cases = [(3, 0, 0), (.01, 0, 0), (30, 0, 0), (101, 0, 0),
                 (-3, 0, 0), (0, 0, 0), (3, 1, 0), (-3, 0, 1)]
        cases = [(*case, False) for case in cases] + [(3, 1, 0, True)]
        for z, compare, two_sided, fog_only in cases:
            gl('glBindBuffer', None, U, U)(0x8C2A, buffers[3])
            marker = (F * 1)(-3000 if fog_only else -2000)
            gl('glBufferSubData', None, U, C.c_ssize_t, C.c_ssize_t, P)(0x8C2A, 15 * 4, 4, marker)
            sided = (F * 1)(two_sided)
            gl('glBufferSubData', None, U, C.c_ssize_t, C.c_ssize_t, P)(0x8C2A, 17 * 4, 4, sided)
            gl('glBindBuffer', None, U, U)(0x90D2, out)
            gl('glUniform4f', None, I, F, F, F, F)(loc, 0, 0, z, compare)
            gl('glDispatchCompute', None, U, U, U)(1, 1, 1)
            gl('glMemoryBarrier', None, U)(0x2000)
            gl('glGetBufferSubData', None, U, C.c_ssize_t, C.c_ssize_t, P)(0x90D2, 0, C.sizeof(result), result)
            expected = 0.0
            z_abs = abs(z)
            if z_abs > 0 and z_abs < 100 and (z > 0 or two_sided) and (not compare or fog_only):
                omega = 4 * math.atan(2 / (z_abs * math.sqrt(z*z + 5)))
                expected = omega / (4 * math.pi) * (1 - (z / 100)**4)**2
            for got, colour in zip(result[:3], (2, 1, .5)):
                assert math.isfinite(got) and abs(got - expected * colour) < 2e-5, (z, compare, list(result), expected)
        def array_texture(name, width, layers, data, depth=False):
            tex = U()
            gl('glGenTextures', None, I, C.POINTER(U))(1, C.byref(tex))
            textures.append(tex)
            gl('glActiveTexture', None, U)(0x84C0 + SAMPLERS.index(name))
            gl('glBindTexture', None, U, U)(0x8C1A, tex)
            for param in (0x2800, 0x2801):
                gl('glTexParameteri', None, U, U, I)(0x8C1A, param, 0x2600)
            if depth:
                gl('glTexParameteri', None, U, U, I)(0x8C1A, 0x884C, 0x884E)
            gl('glTexImage3D', None, U, I, I, I, I, I, I, U, U, P)(
                0x8C1A, 0, 0x81A5 if depth else 0x8814, width, 1, layers, 0,
                0x1902 if depth else 0x1908, 0x1406, (F * len(data))(*data))

        def sample(light, x, z):
            gl('glBindBuffer', None, U, U)(0x8C2A, buffers[3])
            gl('glBufferSubData', None, U, C.c_ssize_t, C.c_ssize_t, P)(0x8C2A, 0, 80, (F * 20)(*light))
            gl('glUniform4f', None, I, F, F, F, F)(loc, x, 0, z, 0)
            gl('glDispatchCompute', None, U, U, U)(1, 1, 1)
            gl('glMemoryBarrier', None, U)(0x2000)
            gl('glGetBufferSubData', None, U, C.c_ssize_t, C.c_ssize_t, P)(0x90D2, 0, C.sizeof(result), result)
            return result[0]

        # Static wall, clear slot, and a dynamic four-cube door overlay.
        array_texture('u_LtcShadowMap', 1, 72, [0]*24 + [1]*24 + [0]*24, True)
        rect = [0, 0, 0, 100, 2, 1, .5, 0, 1, 0, 0, 2, 0, 1, 0, -2000, 1, 0, -1, 105]
        assert sample(rect, 0, 10) == 0
        rect[7] = 1
        lit = sample(rect, 0, 10)
        assert lit > 0
        rect[18] = 8
        assert sample(rect, 0, 10) == 0
        rect[18] = -1
        assert sample(rect, 0, 10) == lit
        # Opposite sides of a real asymmetric cookie at equal cone angles.
        array_texture('u_LightCookieMap', 2, 1, [0]*4 + [1]*4)
        params = gl('glGetUniformLocation', I, U, C.c_char_p)(shader, b'u_LightCookieParams')
        gl('glUniform4f', None, I, F, F, F, F)(params, 1, 0, 0, 0)
        spot = [0, 0, 0, 100, 100, 100, 100, -1, 0, 0, 1, .7, .99, -3, 0, math.pi/2, 8, 0, 0, 0]
        sides = sorted(sample(spot, x, 10) for x in (-5, 5))
        assert sides[0] == 0 and sides[1] > 0, sides
        assert sample(spot, 20, 10) == 0
        # Hybrid spot: black stays black and the record cannot become
        # a full cone if the texture binding is unavailable.
        hybrid = spot[:]
        hybrid[13] = 0
        hybrid[17] = 1
        lit_side = max((-5, 5), key=lambda x: sample(hybrid, x, 10))
        assert sample(hybrid, lit_side, 10) > 0
        assert sample(hybrid, -lit_side, 10) == 0
        gl('glUniform4f', None, I, F, F, F, F)(params, 0, 0, 0, 0)
        assert sample(hybrid, lit_side, 10) == 0
        gl('glUniform4f', None, I, F, F, F, F)(params, 1, 0, 0, 0)
        tube = [0, 0, 0, 100, 1, 1, 1, -1, 1, 0, 0, 105, 3, -1, -1, -1000, 1, 1, 0, 0]
        expected = (12 + math.pi) / (400 * math.pi) * (1 - .1**4)**2
        assert abs(sample(tube, 0, 10) - expected) < 1e-5
        assert sample(tube, 0, 101) == 0
        # Probe private GPU records after compaction: scaling their colour must
        # change linear scatter once, with the same cone, cookie and support.
        point = [0, 0, 0, 100, 1, 1, 1, -1, 0, 0, 0, -2, -1, 0, -1, 0, 1, 0, 0, 0]
        spot_x = max((-5, 5), key=lambda x: sample(spot, x, 10))
        for light, x in [(rect, 0), (spot, spot_x), (tube, 0), (point, 0)]:
            full = sample(light, x, 10)
            assert full > 0
            for strength in (0, .05, .15, .3, 1):
                scaled = list(light)
                scaled[4:7] = [v * strength for v in light[4:7]]
                assert math.isclose(sample(scaled, x, 10), full * strength, rel_tol=2e-5, abs_tol=1e-8)
        # Owner switch removes only the static medium lobe. The private RGB
        # record, including a moving light using the same shape, stays live.
        assert result[3] == 2
        buffers.append(uniform_buffer(shader, 'VolumetricFog',
                                      {'u_FroxelCompareSplit': (0, 1, 0, 0)}, 0))
        assert math.isclose(sample(point, 0, 10), full, rel_tol=2e-5)
        assert result[3] == 0

        # Absolute physical calibration, with a renderer conversion of 1e-4
        # scene units per photometric unit. The homogeneous sample has sigma_t
        # .004 and albedo .5, hence sigma_s .002 per BSP unit.
        units_per_meter = 32
        conversion = 0.0001
        candela = 800
        nits = 4000
        distance = 64
        emitter = 8
        g = .45
        phase = (1 - g * g) / (1 + g * g + 2 * g) ** 1.5  # cosTheta=-1, GPU's 4*pi HG
        point[4:7] = [candela * conversion * units_per_meter ** 2] * 3
        point[13] = -2  # authored point (negative LightScene metadata)
        point[16] = emitter
        g_loc = gl('glGetUniformLocation', I, U, C.c_char_p)(shader, b'u_TestG')
        gl('glUniform1f', None, I, F)(g_loc, g)
        expected_physical = candela * conversion / ((distance / units_per_meter) ** 2 +
                                                    (emitter / units_per_meter) ** 2)
        expected_physical *= phase / (4 * math.pi)
        old = sample(point, 0, distance)
        assert math.isclose(old, expected_physical * 4 * math.pi, rel_tol=2e-5)
        buffers.append(uniform_buffer(shader, 'VolumetricFog', {
            'u_FroxelCompareSplit': (0, 0, 1, 0), 'u_FroxelShadowParams': (0, 0, 1, 0),
        }, 0))
        measured = sample(point, 0, distance)
        assert math.isclose(measured, expected_physical, rel_tol=2e-5)
        assert math.isclose(result[4], expected_physical * .002, rel_tol=2e-5)

        # Spotlight: use a nonzero cone angle, a white half of the same cookie,
        # and a normalized HG phase evaluated at the actual camera/light angle.
        spot[4:7] = point[4:7]
        spot[16] = emitter
        x, z = spot_x * 3, 30
        d2 = x*x + z*z
        t = (z / math.sqrt(d2) - spot[11]) / (spot[12] - spot[11])
        cone = t if int(-spot[13]) & 1 else t*t*(3-2*t)
        hg = (1 - g*g) / (1 + g*g + 2*g*z/math.sqrt(d2)) ** 1.5
        expected_spot = point[4] * cone * hg / (4 * math.pi * (d2 + emitter*emitter))
        measured_spot = sample(spot, x, z)
        assert math.isclose(measured_spot, expected_spot, rel_tol=2e-5), (measured_spot, expected_spot)
        assert math.isclose(result[4], expected_spot * .002, rel_tol=2e-5)

        # The rectangle already uses the normalized phase convention. Test its
        # absolute solid angle at ISO phase with the normalization switch on.
        gl('glUniform1f', None, I, F)(g_loc, 0)
        panel = [0, 0, 0, 128, *([nits * conversion] * 3), -1,
                 1, 0, 0, 16, 0, 1, 0, -2000, 8, 0, -1, 128]
        angle = 4 * math.atan(16*8 / (distance * math.sqrt(distance**2 + 16**2 + 8**2)))
        expected_panel = nits * conversion * angle / (4*math.pi) * (1-.5**4)**2
        for light, probe_x, probe_z, expected in (
                (point, 0, distance, expected_physical / phase),
                (panel, 0, distance, expected_panel)):
            for scale in (0, .05, .3, 1):
                scaled = list(light)
                scaled[4:7] = [v * scale for v in light[4:7]]
                got = sample(scaled, probe_x, probe_z)
                assert math.isclose(got, expected * scale, rel_tol=2e-5, abs_tol=1e-9)
                assert math.isclose(result[4], expected * scale * .002, rel_tol=2e-5, abs_tol=1e-10)
        print(f'PASS: physical point {expected_physical:.8g}, spot {expected_spot:.8g}, '
              f'panel {expected_panel:.8g}; homogeneous scatter and 0/.05/.3/1')
        suppress = gl('glGetUniformLocation', I, U, C.c_char_p)(shader, b'u_TestSuppressStatic')
        normal = sample(point, 0, distance)
        point[7] -= 65536.0
        assert math.isclose(sample(point, 0, distance), normal, rel_tol=2e-5)
        gl('glUniform1i', None, I, I)(suppress, 1)
        assert sample(point, 0, distance) == 0
        point[7] += 65536.0
        assert math.isclose(sample(point, 0, distance), normal, rel_tol=2e-5)
        gl('glUniform1i', None, I, I)(suppress, 0)
        print('PASS: covered SH cells suppress static records and retain runtime lights')
        print('PASS: static owner and linear source scale, four shapes')
        print('PASS: wall, moving door overlay, asymmetric cookie, tube range, four local shader variants')
        assert gl('glGetError', U)() == 0
        gl('glDeleteBuffers', None, I, C.POINTER(U))(len(buffers), (U * len(buffers))(*[b.value for b in buffers]))
        gl('glDeleteTextures', None, I, C.POINTER(U))(len(textures), (U * len(textures))(*[t.value for t in textures]))
        gl('glDeleteProgram', None, U)(shader)
        print('PASS: GPU rectangle scattering matches analytic solid angle, near/far, backface/two-sided, coplanar, cutoff, compare')
    finally:
        close_context(window, ctx)


if __name__ == '__main__':
    main()
