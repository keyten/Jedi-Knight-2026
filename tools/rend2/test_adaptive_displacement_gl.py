"""Check production adaptive displacement against the legacy shell trace on GL 3.2."""
import argparse
import ctypes as C
from pathlib import Path
from statistics import median

import numpy as np

from test_watersurface_gl import (
    F, I, P, SDL, U, compile_program, context, fbo, gl, read_color, tex2d, uloc,
)

GLSL = Path(__file__).resolve().parents[2] / 'shared/rd-rend2/glsl'
VERTEX = """#version 150 core
out vec2 uv;
void main() {
    uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(uv * 2.0 - 1.0, 0.0, 1.0);
}
"""
FRAGMENT = """
uniform sampler2D u_Height;
uniform vec4 u_Case; // UV ray span, entry depth, world units per pixel, unused
in vec2 uv;
out vec4 out_Color;
void main() {
    vec2 source = uv * 2.0 - 0.5;
    float span = u_Case.x * (0.02 + uv.x);
    vec3 ray = normalize(vec3(span / 0.10, 0.0, -1.0));
    PomHit hit = PomSilhouetteTrace(u_Height, vec2(1.0), 0.10,
        vec3(0.0), ray, source, u_Case.y, 1.0, 0,
        vec3(1,0,0), vec3(0,1,0), vec3(0,0,1), dFdx(source), dFdy(source), u_Case.z);
    out_Color = vec4(hit.depth, float(hit.hit), float(hit.path), hit.samples);
}
"""


def bind(texture, unit, target=0x0DE1):
    gl('glActiveTexture', None, U)(0x84C0 + unit)
    gl('glBindTexture', None, U, U)(target, texture)


def groups(rectangle):
    """UV quad with a ray direction parallel to one pair of edges."""
    buffer, texture = U(), U()
    gl('glGenBuffers', None, I, P)(1, C.byref(buffer))
    gl('glGenTextures', None, I, P)(1, C.byref(texture))
    target = 0x8C2A  # GL_TEXTURE_BUFFER
    data = (F * 28)(3, -4 if rectangle else 4, 0, 0, 1, 0, 0, 1, 0, 0, 1, 1,
                    0, 0, 1, 0, 1, 0, 1, 1, 1, 1, 0, 1, 0, 1, 0, 0)
    gl('glBindBuffer', None, U, U)(target, buffer)
    gl('glBufferData', None, U, C.c_size_t, P, U)(target, C.sizeof(data), data, 0x88E4)
    bind(texture, 1, target)
    gl('glTexBuffer', None, U, U, U)(target, 0x8814, buffer)
    return texture


def sample_times(draw, count=48):
    queries = (U * count)()
    gl('glGenQueries', None, I, P)(count, queries)
    for _ in range(12):
        draw(4, 0, 3)
    for query in queries:
        gl('glBeginQuery', None, U, U)(0x88BF, query)
        draw(4, 0, 3)
        gl('glEndQuery', None, U)(0x88BF)
    times = []
    for query in queries:
        duration = C.c_uint64()
        gl('glGetQueryObjectui64v', None, U, U, P)(query, 0x8866, C.byref(duration))
        times.append(duration.value / 1e6)
    gl('glDeleteQueries', None, I, P)(count, queries)
    return median(times)


def check(bench):
    library = (GLSL / 'pom_silhouette.glsl').read_text().split('/*[Fragment]*/')[1]
    header = '#version 150 core\n#define USE_SILHOUETTE_POM\n'
    programs = [
        compile_program([(0x8B31, VERTEX), (0x8B30, header + defines + library + FRAGMENT)], label)
        for label, defines in [('SPOM', ''), ('adaptive', '#define USE_ADAPTIVE_DISPLACEMENT\n')]
    ]
    width, height = (1600, 900) if bench else (320, 192)
    target = fbo([tex2d(width, height)])
    edge_textures = [groups(False), groups(True)]
    gl('glBindFramebuffer', None, U, U)(0x8D40, target)
    gl('glViewport', None, I, I, I, I)(0, 0, width, height)
    vao = U()
    gl('glGenVertexArrays', None, I, P)(1, C.byref(vao))
    gl('glBindVertexArray', None, U)(vao)
    draw = gl('glDrawArrays', None, U, I, I)
    u = (np.arange(256, dtype=np.float32) + 0.5) / 256
    block_axis = np.abs((u * 5) % 1 - 0.5)
    blocks = 0.12 + 0.65 * np.clip((np.maximum(block_axis[:, None], block_axis) - 0.38) * 16, 0, 1)
    ridges = np.broadcast_to(np.where(np.arange(256) % 8 == 2, 0.05, 0.7), (256, 256))
    smooth = 0.52 + 0.04 * np.sin(u * 2 * np.pi)[None, :] * np.cos(u * 2 * np.pi)[:, None]
    raised_ridges = 0.5 + 0.6 * ridges
    cases = [('near normal', 0.02, 0, 0.06), ('oblique', 0.1, 0, 0.06),
             ('grazing', 0.3, 0, 0.06), ('subpixel', 0.02, 0, 10),
             ('side wall', 0.1, 0.2, 0.06)]
    for pattern, samples in [('blocks', blocks), ('ridges', ridges),
                             ('smooth', smooth), ('raised ridges', raised_ridges)]:
        slope_u = np.max(np.abs(np.roll(samples, 1, axis=1) - samples)) * 256
        slope_v = np.max(np.abs(np.roll(samples, 1, axis=0) - samples)) * 256
        actual_slope = (slope_u, slope_v)
        bind(0, 0)
        texture = tex2d(256, 256, data=np.repeat(samples.astype(np.float32)[:, :, None], 4, 2), linear=True)
        for label, span, entry, footprint in cases:
            def setup(mode, rectangle, measured=True):
                program = programs[mode]
                gl('glUseProgram', None, U)(program)
                for uniform, unit in [('u_Height', 0), ('u_PomGroups', 1)]:
                    gl('glUniform1i', None, I, I)(uloc(program, uniform), unit)
                for uniform, values in [('u_PomParams', (12, 48, 6, 1)),
                                        ('u_PomParams2', (1, 0, -1.5, 0)),
                                        ('u_Case', (span, entry, footprint, 0))]:
                    gl('glUniform4fv', None, I, I, P)(uloc(program, uniform), 1, (F * 4)(*values))
                slope = actual_slope if measured else (256, 256)
                gl('glUniform2fv', None, I, I, P)(uloc(program, 'u_PomHeightSlope'), 1, (F * 2)(*slope))
                bind(texture, 0)
                bind(edge_textures[rectangle], 1, 0x8C2A)

            results = []
            for mode, rectangle, measured in [(0, False, False), (1, False, True),
                                                (1, True, True), (1, True, False)]:
                setup(mode, rectangle, measured)
                draw(4, 0, 3)
                results.append(read_color(target, width, height))
            baseline, adaptive, rectangle, unit_bound = results
            hits = baseline[:, :, 1] == 1
            assert np.all(np.isfinite(rectangle))
            assert np.array_equal(hits, rectangle[:, :, 1] == 1), (pattern, label, 'coverage')
            assert np.array_equal(hits, adaptive[:, :, 1] == 1), (pattern, label, 'general polygon')
            paths = rectangle[:, :, 2]
            flat = hits & (paths == 2)
            local = hits & (paths == 1)
            assert np.max(np.abs(rectangle[~flat, 0] - baseline[~flat, 0])) < 0.005, (pattern, label)
            assert np.max(np.abs(rectangle[:, :, 0] - adaptive[:, :, 0])) < 0.005, (pattern, label)
            if label == 'subpixel':
                assert flat.sum() > 0.9 * hits.sum()
                assert np.max(np.abs(rectangle[flat, 0] - baseline[flat, 0])) / footprint < 0.125
            else:
                assert not np.any(flat)
            if label == 'near normal':
                assert np.any(local) and np.all(rectangle[local, 3] <= 4)
            if label == 'side wall':
                assert not np.any(local)
            if label == 'oblique' and pattern == 'smooth':
                assert local.sum() > 3 * np.count_nonzero(unit_bound[:, :, 2] == 1)
                assert np.mean(rectangle[hits, 3]) < np.mean(unit_bound[hits, 3])
            if bench:
                measurements = []
                for mode in [0, 1, 1, 0]:
                    setup(mode, mode == 1)
                    measurements.append(sample_times(draw))
                print(pattern, label, 'SPOM/adaptive/adaptive/SPOM ms',
                      ', '.join(f'{value:.3f}' for value in measurements))
            print('PASS', pattern, label, int(local.sum()), 'local', int(flat.sum()), 'subpixel')
    assert gl('glGetError', U)() == 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bench', action='store_true', help='Run repeated GPU queries at 1600x900')
    args = parser.parse_args()
    window, ctx = context(b'Adaptive displacement')
    try:
        check(args.bench)
    finally:
        SDL.SDL_GL_DeleteContext(ctx)
        SDL.SDL_DestroyWindow(window)
