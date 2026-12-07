"""GPU regression for rectangle scattering: real injection, analytic solid angle."""
import ctypes as C
import math
from test_liquids_gl import context, close_context
from test_volumetric_compute import gl, program, uniform_buffer, SAMPLERS, U, I, F, P

PROBE = r"""
layout(std430, binding = 0) writeonly buffer Results { vec4 results[]; };
uniform vec4 u_TestPoint;
void main()
{
    if (gl_LocalInvocationIndex != 0u) return;
    g_froxelCompare = ivec4(0);
    if (u_TestPoint.w > 0.5)
        g_froxelCompare[RC_VOLUMETRICAREALIGHTS >> 5] = 1 << (RC_VOLUMETRICAREALIGHTS & 31);
    vec3 a, b, c, d;
    DynamicLights(1u << 24, u_TestPoint.xyz, vec3(0, 0, 1), vec4(0), 0.0, vec2(0), a, b, c, d);
    results[0] = vec4(a, 1);
}
"""


def main():
    window, ctx = context(b'Volumetric rectangle regression')
    try:
        shader = program('volumetric_inject', True, False, False, probe=PROBE)
        gl('glUseProgram', None, U)(shader)
        buffers = [uniform_buffer(shader, 'VolumetricFog', {}, 0),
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
        result = (F * 4)()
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
        assert gl('glGetError', U)() == 0
        gl('glDeleteBuffers', None, I, C.POINTER(U))(len(buffers), (U * len(buffers))(*[b.value for b in buffers]))
        gl('glDeleteTextures', None, I, C.POINTER(U))(len(textures), (U * len(textures))(*[t.value for t in textures]))
        gl('glDeleteProgram', None, U)(shader)
        print('PASS: GPU rectangle scattering matches analytic solid angle, near/far, backface/two-sided, coplanar, cutoff, compare')
    finally:
        close_context(window, ctx)


if __name__ == '__main__':
    main()
