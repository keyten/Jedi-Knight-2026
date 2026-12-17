"""Hidden-GL regressions for froxel reconstruction and sub-froxel sun shafts.

Run on Windows: python tools/rend2/test_volumetric_reconstruction.py
Uses the production shader library and injection kernel with bundled SDL2.
"""
import ctypes as C
import math

import test_volumetric_compute as V
from test_volumetric_compute import F, I, P, U, gl


def filtered_texture(w, h, d, values):
    tex = V.texture(w, h, d, values)
    for parameter in [0x2800, 0x2801]:
        gl('glTexParameteri', None, U, U, I)(0x806F, parameter, 0x2601)
    for parameter in [0x2802, 0x2803, 0x8072]:
        gl('glTexParameteri', None, U, U, I)(0x806F, parameter, 0x812F)
    return tex


def reconstruction():
    # Magnify an isolated bright cell, a linear ramp, constant fog, and a
    # depth ramp in different channels. Include screen edges and two Z planes.
    probe = '''
layout(rgba32f, binding = 0) uniform writeonly image3D u_TestOutput;
uniform sampler3D u_TestVolume;
void main() {
    ivec3 cell = ivec3(gl_GlobalInvocationID);
    if (any(greaterThanEqual(cell, ivec3(65, 33, 3)))) return;
    vec3 uvw = vec3(vec2(cell.xy) / vec2(64.0, 32.0),
        mix(0.25, 0.75, float(cell.z) / 2.0));
    imageStore(u_TestOutput, cell, FroxelSampleVolume(u_TestVolume, uvw));
}
'''
    prog = V.program('volumetric_inject', True, False, True, probe=probe)
    w, h, d = 7, 5, 2
    values = [v for z in range(d) for y in range(h) for x in range(w)
              for v in [float(x == 3 and y == 2), x / 8.0, .375, z / 2.0]]
    gl('glActiveTexture', None, U)(0x84C0)
    source = filtered_texture(w, h, d, values)
    output = V.texture(65, 33, 3, internal=0x8814)
    gl('glUseProgram', None, U)(prog)
    gl('glBindTexture', None, U, U)(0x806F, source)
    gl('glUniform1i', None, I, I)(gl('glGetUniformLocation', I, U, C.c_char_p)(prog, b'u_TestVolume'), 0)
    gl('glBindImageTexture', None, U, U, I, U, I, U, U)(0, output, 0, 1, 0, 0x88B9, 0x8814)
    gl('glDispatchCompute', None, U, U, U)(9, 5, 3)
    result = V.read(output, 65 * 33 * 3 * 4)

    def cubic(t):
        t = abs(t)
        return (4 - 6*t*t + 3*t*t*t) / 6 if t < 1 else ((2-t)**3 / 6 if t < 2 else 0)

    for z in range(3):
        for y in range(33):
            for x in range(65):
                px, py = x / 64 * w - .5, y / 32 * h - .5
                reference = [0., 0., .375, z / 4.]
                for iy in range(math.floor(py)-1, math.floor(py)+3):
                    for ix in range(math.floor(px)-1, math.floor(px)+3):
                        cx, cy = min(max(ix, 0), w-1), min(max(iy, 0), h-1)
                        weight = cubic(px-ix) * cubic(py-iy)
                        reference[0] += weight * (cx == 3 and cy == 2)
                        reference[1] += weight * cx / 8
                offset = ((z * 33 + y) * 65 + x) * 4
                for channel, expected in enumerate(reference):
                    actual = result[offset + channel]
                    assert abs(actual - expected) < .003, (x, y, z, channel, actual, expected)
                    assert 0 <= actual <= 1, (x, y, z, channel, actual)
    # A linear reconstruction has a slope discontinuity at the bright cell's
    # center. The cubic result stays smooth through that point.
    row = [result[(16 * 65 + x) * 4] for x in range(65)]
    # Trilinear gives ~0.146 here; allow hardware interpolation precision.
    assert abs(row[33] - 2 * row[32] + row[31]) < .04, row[31:34]
    gl('glDeleteProgram', None, U)(prog)
    gl('glDeleteTextures', None, I, C.POINTER(U))(2, (U * 2)(source, output))
    print('PASS: cubic volume reconstruction, smooth impulse, constant/ramp preservation, edges, linear Z')


def sun_history(rgb, forced=False):
    # One of every eight shadow samples sees the sun through a small leaf
    # opening. Its temporal mean must converge to the opening's area, retain
    # lit history on the dark samples, and decay when the sun is fully occluded.
    prog = V.program('volumetric_inject', True, rgb, True)
    gl('glActiveTexture', None, U)(0x84C0)
    black = V.texture(1, 1, 1, [0] * 4)
    baked = V.texture(1, 1, 1, [0, 0, 0, 0 if forced else 1])
    history = [V.texture(V.W, V.H, V.D, [0, 0, 0, .01] * (V.W * V.H * V.D)) for _ in range(2)]
    dynamic, particle = [V.texture(V.W, V.H, V.D, internal=0x8C3A) for _ in range(2)]
    extinction = [V.texture(V.W, V.H, V.D, [.01] * (V.W * V.H * V.D * 4)) for _ in range(2)]
    tail = V.tail_texture()
    shadow = U()
    gl('glGenTextures', None, I, C.POINTER(U))(1, C.byref(shadow))
    gl('glBindTexture', None, U, U)(0x8C1A, shadow)
    gl('glTexImage3D', None, U, I, I, I, I, I, I, U, U, P)(0x8C1A, 0, 0x822E, 1, 1, 3, 0, 0x1903, 0x1406, (F * 3)(0, 0, 0))
    for p in [0x2800, 0x2801]:
        gl('glTexParameteri', None, U, U, I)(0x8C1A, p, 0x2600)
    projection = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0]
    shadow_projection = [0] * 15 + [1]
    overrides = dict(u_FroxelJitter=[0, 0, 0, 1], u_FroxelTemporalParams=[.9, 1, 0, 4],
        u_FroxelPrevViewProjection=projection, u_FroxelSunDirection=[0, 0, 1, 1],
        u_FroxelSunColor=[2, 2, 2, 2 if forced else 1], u_FroxelShadowParams=[30000, 1, 0, 0],
        u_FroxelHeightFogTop=[0, 1, 1, 1])
    lights = dict(u_ShadowMvp=shadow_projection, u_ShadowMvp2=shadow_projection,
        u_ShadowMvp3=shadow_projection, u_ShadowSplits=[10000, 20000, 30000, 29999])
    values, expected = [], 0.
    for frame in range(128):
        visible = float(frame < 96 and frame % 8 == 0)
        previous, current = history[frame % 2], history[(frame + 1) % 2]
        buffers = V.bind_program(prog, dict(black=black, u_VolumetricStaticGrid=baked,
            u_FroxelHistory=previous, u_FroxelExtinction=extinction[frame % 2]), True, overrides)
        buffers.append(V.uniform_buffer(prog, 'Lights', lights, 1))
        gl('glActiveTexture', None, U)(0x84C0 + V.SAMPLERS.index('u_ShadowMap'))
        gl('glBindTexture', None, U, U)(0x8C1A, shadow)
        gl('glTexSubImage3D', None, U, I, I, I, I, I, I, I, U, U, P)(0x8C1A, 0, 0, 0, 0, 1, 1, 3, 0x1903, 0x1406, (F * 3)(*[visible] * 3))
        for slot, tex in enumerate([current, dynamic, particle, extinction[(frame + 1) % 2]]):
            gl('glBindImageTexture', None, U, U, I, U, I, U, U)(slot, tex, 0, 1, 0, 0x88B9, V.OUTPUT_FORMATS[slot])
        gl('glBindImageTexture', None, U, U, I, U, I, U, U)(4, tail, 0, 0, 0, 0x88B9, 0x881A)
        V.uniform4(prog, 'u_ParticleLight', 0, 0, 0, 0)
        gl('glDispatchCompute', None, U, U, U)(2, 2, 5)
        gl('glMemoryBarrier', None, U)(0x28)
        value = V.read(current, V.W * V.H * V.D * 4)[0]
        expected = .9 * expected + .1 * visible * .01
        assert abs(value - expected) < 2e-5, (rgb, frame, value, expected)
        values.append(value)
        V.delete_buffers(buffers)
    assert abs(sum(values[64:96]) / 32 - .01 / 8) < 2e-5
    assert values[-1] < values[95] * .04
    assert gl('glGetError', U)() == 0
    gl('glDeleteProgram', None, U)(prog)
    textures = [black, baked, *history, dynamic, particle, *extinction, tail, shadow.value]
    gl('glDeleteTextures', None, I, C.POINTER(U))(len(textures), (U * len(textures))(*textures))
    print(f'PASS: {"RGB" if rgb else "scalar"} thin sun shaft converges without history clipping, occlusion decays, forced={forced}')


def main():
    assert V.SDL.SDL_Init(32) == 0, V.SDL.SDL_GetError()
    V.SDL.SDL_GL_SetAttribute(17, 4)
    V.SDL.SDL_GL_SetAttribute(18, 3)
    V.SDL.SDL_GL_SetAttribute(21, 1)
    window = V.SDL.SDL_CreateWindow(b'Volumetric reconstruction test', 0, 0, 32, 32, 10)
    assert window, V.SDL.SDL_GetError()
    context = V.SDL.SDL_GL_CreateContext(window)
    assert context, V.SDL.SDL_GetError()
    try:
        reconstruction()
        for rgb in [False, True]:
            sun_history(rgb)
            sun_history(rgb, forced=True)
    finally:
        V.SDL.SDL_GL_DeleteContext(context)
        V.SDL.SDL_DestroyWindow(window)
        V.SDL.SDL_Quit()


if __name__ == '__main__':
    main()
