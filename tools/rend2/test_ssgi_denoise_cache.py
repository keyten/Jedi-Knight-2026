"""Compare the production FP32 guide cache with the original SSGI filter on a hidden GPU context."""
import ctypes as C
import math
import random
import subprocess

from test_volumetric_compute import SDL, gl, ROOT, U, I, F, P


def program(defines='', reference=False):
    path = 'shared/rd-rend2/glsl/ssgi_denoise.glsl'
    source = (subprocess.check_output(['git', 'show', '438ae1c12:' + path], cwd=ROOT).decode()
              if reference else (ROOT / path).read_text())
    common = (ROOT / 'shared/rd-rend2/glsl/ssr_common.glsl').read_text().split('/*[Fragment]*/')[1]
    stages = [(0x8B31, source.split('/*[Vertex]*/')[1].split('/*[Fragment]*/')[0]),
              (0x8B30, common + source.split('/*[Fragment]*/')[1])]
    prog = gl('glCreateProgram', U)()
    for kind, body in stages:
        shader = gl('glCreateShader', U, U)(kind)
        raw = C.c_char_p(('#version 150 core\n' + defines + body).encode())
        gl('glShaderSource', None, U, I, C.POINTER(C.c_char_p), P)(shader, 1, C.byref(raw), None)
        gl('glCompileShader', None, U)(shader)
        ok, log = I(), C.create_string_buffer(16384)
        gl('glGetShaderiv', None, U, U, C.POINTER(I))(shader, 0x8B81, C.byref(ok))
        gl('glGetShaderInfoLog', None, U, I, P, P)(shader, len(log), None, log)
        assert ok.value, log.value.decode()
        gl('glAttachShader', None, U, U)(prog, shader)
        gl('glDeleteShader', None, U)(shader)
    gl('glBindFragDataLocation', None, U, U, C.c_char_p)(prog, 0, b'out_Color')
    gl('glLinkProgram', None, U)(prog)
    ok = I()
    gl('glGetProgramiv', None, U, U, C.POINTER(I))(prog, 0x8B82, C.byref(ok))
    assert ok.value, 'link failed'
    return prog


def tex(w, h, values=None, fmt=0x8814):  # RGBA32F guide, no lossy normal/depth storage
    result = U()
    gl('glGenTextures', None, I, C.POINTER(U))(1, C.byref(result))
    gl('glBindTexture', None, U, U)(0x0DE1, result)
    raw = (F * len(values))(*values) if values is not None else None
    gl('glTexImage2D', None, U, I, I, I, I, I, U, U, P)(
        0x0DE1, 0, fmt, w, h, 0, 0x1908, 0x1406, raw)
    for key in [0x2800, 0x2801]:
        gl('glTexParameteri', None, U, U, I)(0x0DE1, key, 0x2600)
    return result.value


def render(prog, output, inputs, w, h, full_w, full_h, grid, spacing):
    gl('glUseProgram', None, U)(prog)
    for unit, (name, texture) in enumerate(inputs.items()):
        gl('glActiveTexture', None, U)(0x84C0 + unit)
        gl('glBindTexture', None, U, U)(0x0DE1, texture)
        loc = gl('glGetUniformLocation', I, U, C.c_char_p)(prog, name.encode())
        gl('glUniform1i', None, I, I)(loc, unit)
    for name, values in {
        'u_SSRSettings': [spacing, float(spacing > 1), grid, 0],
        'u_SSRTexelSize': [1 / full_w, 1 / full_h, 1 / w, 1 / h],
        'u_SSRViewport': [.03, .07, .90, .86],
        'u_SSRProjection': [1.3, 1.8, .05, -.04],
        'u_SSRDepthParams': [0, 0, 65536, .002],
    }.items():
        loc = gl('glGetUniformLocation', I, U, C.c_char_p)(prog, name.encode())
        gl('glUniform4fv', None, I, I, P)(loc, 1, (F * 4)(*values))
    # Nontrivial view rotation: cached normals remain in world space.
    angle = .7
    matrix = [math.cos(angle), 0, math.sin(angle), 0, 0, 1, 0, 0,
              -math.sin(angle), 0, math.cos(angle), 0, 0, 0, 0, 1]
    loc = gl('glGetUniformLocation', I, U, C.c_char_p)(prog, b'u_SSRWorldToView')
    gl('glUniformMatrix4fv', None, I, I, U, P)(loc, 1, 0, (F * 16)(*matrix))
    gl('glFramebufferTexture2D', None, U, U, U, U, I)(0x8D40, 0x8CE0, 0x0DE1, output, 0)
    assert gl('glCheckFramebufferStatus', U, U)(0x8D40) == 0x8CD5
    gl('glViewport', None, I, I, I, I)(0, 0, w, h)
    gl('glDrawArrays', None, U, I, I)(4, 0, 3)
    data = (F * (w * h * 4))()
    gl('glReadPixels', None, I, I, I, I, U, U, P)(0, 0, w, h, 0x1908, 0x1406, data)
    assert gl('glGetError', U)() == 0
    return list(data)


def main():
    assert SDL.SDL_Init(32) == 0
    SDL.SDL_GL_SetAttribute(17, 3)
    SDL.SDL_GL_SetAttribute(18, 2)
    SDL.SDL_GL_SetAttribute(21, 1)
    window = SDL.SDL_CreateWindow(b'SSGI guide regression', 0, 0, 32, 32, 10)
    context = SDL.SDL_GL_CreateContext(window)
    assert context, SDL.SDL_GetError()
    try:
        print(gl('glGetString', C.c_char_p, U)(0x1F01).decode(), flush=True)
        reference = program(reference=True)
        cached = program('#define SSGI_DENOISE_CACHED\n')
        guide = program('#define SSGI_DENOISE_GUIDE\n')
        vao, fbo = U(), U()
        gl('glGenVertexArrays', None, I, C.POINTER(U))(1, C.byref(vao))
        gl('glBindVertexArray', None, U)(vao)
        gl('glGenFramebuffers', None, I, C.POINTER(U))(1, C.byref(fbo))
        gl('glBindFramebuffer', None, U, U)(0x8D40, fbo)
        gl('glDrawBuffers', None, I, C.POINTER(U))(1, (U * 1)(0x8CE0))
        rng = random.Random(5981)
        maximum = 0.0
        for grid, fw, fh in [(1, 19, 15), (2, 33, 25)]:
            w, h = (fw + grid - 1) // grid, (fh + grid - 1) // grid
            for case in ['flat', 'edges', 'sky']:
                depth, albedo, radiance, normals = [], [], [], []
                for y in range(fh):
                    for x in range(fw):
                        z = 32.0 if case == 'flat' else (64.0 if x < fw // 2 else 10000.0)
                        if case == 'sky' or (case == 'edges' and x % 11 == 0): z = 1e20
                        if case == 'edges' and y == 3: z = -1.0  # viewmodel
                        depth += [z, 0, 0, 0]
                        albedo += [.5, .4, .3, float(case != 'edges' or x % 7 != 0)]
                        radiance += [0, 0, 0, z + (10 if case == 'edges' and y % 5 == 0 else 0)]
                        normals += ([.5, .5, .4, 1] if case == 'flat' else [rng.random(), rng.random(), .4, 1])
                textures = {'u_SSRHiZMap': tex(fw, fh, depth),
                            'u_SSGIAlbedoMap': tex(fw, fh, albedo, 0x8058),
                            'u_SSGIRadianceMap': tex(fw, fh, radiance, 0x881A),
                            'u_SSRNormalMap': tex(fw, fh, normals, 0x8059)}
                initial = tex(w, h, [rng.random() * 4 for _ in range(w * h * 4)], 0x881A)
                guide_tex = tex(w, h)
                render(guide, guide_tex, textures, w, h, fw, fh, grid, 1)
                a = b = initial
                allocated = list(textures.values()) + [initial, guide_tex]
                for spacing in [1, 2, 4, 8]:
                    oa, ob = tex(w, h, fmt=0x881A), tex(w, h, fmt=0x881A)
                    ra = render(reference, oa, dict(textures, u_SSRTraceMap=a), w, h, fw, fh, grid, spacing)
                    rb = render(cached, ob, dict(textures, u_SSRTraceMap=b, u_SSRHistoryGeomMap=guide_tex), w, h, fw, fh, grid, spacing)
                    for x, y in zip(ra, rb):
                        maximum = max(maximum, abs(x - y))
                        assert math.isfinite(y) and abs(x - y) <= max(.001, abs(x) * .0012), (case, grid, spacing, x, y)
                    a, b = oa, ob
                    allocated += [oa, ob]
                gl('glDeleteTextures', None, I, C.POINTER(U))(len(allocated), (U * len(allocated))(*allocated))
                print('PASS:', case, 'grid', grid, '4 passes, odd dimensions / boundaries', flush=True)
        print('PASS: 24 filter comparisons against original GLSL, max error', maximum)
    finally:
        SDL.SDL_GL_DeleteContext(context)
        SDL.SDL_DestroyWindow(window)
        SDL.SDL_Quit()


if __name__ == '__main__':
    main()
