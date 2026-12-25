"""GPU regression checks using a hidden SDL GL context (Windows, bundled SDL2).

Run from any directory: python tools/rend2/test_volumetric_compute.py
Compiles actual raster/compute sources (and the compute media kernel), checks column
integration against Beer-Lambert on a grid with partial workgroups, including zero
extinction, and compares raster and compute injection with history, jitter and
reprojection.
"""
import ctypes as C
import math
from pathlib import Path
import re
import struct

ROOT = Path(__file__).resolve().parents[2]
U, I, F, P = C.c_uint, C.c_int, C.c_float, C.c_void_p
SDL = C.CDLL(str(ROOT / 'lib/SDL2/bin/x64/SDL2.dll'))
for name, args, result in [
    ('SDL_CreateWindow', [C.c_char_p, I, I, I, I, U], P),
    ('SDL_GL_CreateContext', [P], P),
    ('SDL_GL_GetProcAddress', [C.c_char_p], P),
    ('SDL_GL_DeleteContext', [P], None),
    ('SDL_DestroyWindow', [P], None),
    ('SDL_GetError', [], C.c_char_p),
]:
    fn = getattr(SDL, name)
    fn.argtypes, fn.restype = args, result


def gl(name, result, *args):
    address = SDL.SDL_GL_GetProcAddress(name.encode())
    assert address, name
    return C.WINFUNCTYPE(result, *args)(address)


def fragment(name):
    return (ROOT / f'shared/rd-rend2/glsl/{name}.glsl').read_text().split('/*[Fragment]*/')[1]


def program(name, compute, rgb, shadows, media=False, probe=None, legacy_bits=False, liquids=False,
            physical=False, normal_view=False, local=False):
    constants = (ROOT / 'shared/rd-rend2/tr_local.h').read_text()
    defines = ''.join(f'#define {key} {value}\n' for key, value in re.findall(
        r'^#define\s+(MAX_GPU_\w+|MAX_FOG_\w+|FROXEL_\w+|VOL_PARTICLE_POOL)\s+(\d+)\b', constants, re.M))
    defines += '#define MAX_DLIGHTS 32\n#define M_PI 3.14159265358979323846\n#define USE_FROXEL_FOG\n'
    compare_ids = re.findall(r'^COMPARE_FEATURE\(\s*(RC_\w+)',
        (ROOT / 'shared/rd-rend2/tr_compare.inc').read_text(), re.M)
    defines += ''.join(f'#define {name} {i}\n' for i, name in enumerate(compare_ids))

    defines += '#define r_FBufScale vec2(1.0 / 7.0, 1.0 / 5.0)\n'
    if name in ['volumetric_inject', 'volumetric_debug']:
        defines += '#define USE_FROXEL_NOISE\n#define USE_FROXEL_PARTICLES\n'
    defines += '#define USE_LIGHTSCENE_LOCAL\n' if local else ''
    defines += '#define USE_FROXEL_RGB\n' if rgb else ''
    defines += '#define USE_SHADOWS2\n' if shadows else ''
    defines += '#define USE_FROXEL_COMPUTE\n' if compute else ''
    defines += '#define USE_FROXEL_MEDIA_PASS\n' if media else ''
    defines += '#define FROXEL_NORMAL_VIEW\n' if normal_view else ''
    # the liquid library follows the froxel functions (GLSL_InitVolumetricShaders, r_volumetricWater)
    defines += '#define USE_LIQUIDS\n' if liquids else ''
    defines += ('#define USE_PHYSICAL_PBR\n'
                '#define PBR_METERS_PER_WORLD_UNIT_SQUARED 0.0009\n') if physical else ''
    body = fragment('pbr_common') + fragment('volumetric_common') + fragment('lightfield_common') + ((fragment('water_surface_common') + fragment('liquid_common')) if liquids else '') + fragment(name)
    if legacy_bits:
        body = body.replace('#if defined(USE_FROXEL_COMPUTE)\n\tint bit = findLSB(bits);',
                            '#if 0\n\tint bit = findLSB(bits);')
    if probe is not None:
        assert compute
        body = body.replace('void main()', 'void unusedMain()') + probe
    sources = [(0x91B9, '#version 430 core\n' + defines + body)] if compute else [
        (0x8B31, '#version 150 core\n' + defines + (ROOT / f'shared/rd-rend2/glsl/{name}.glsl').read_text().split('/*[Vertex]*/')[1].split('/*[')[0]),
        (0x8B30, '#version 150 core\n' + defines + body),
    ]
    if not compute and name == 'volumetric_inject':
        sources.append((0x8DD9, '#version 150 core\n' + defines + (ROOT / 'shared/rd-rend2/glsl/volumetric_inject.glsl').read_text().split('/*[Geometry]*/')[1].split('/*[')[0]))
    result = gl('glCreateProgram', U)()
    for kind, text in sources:
        shader = gl('glCreateShader', U, U)(kind)
        source = C.c_char_p(text.encode())
        gl('glShaderSource', None, U, I, C.POINTER(C.c_char_p), P)(shader, 1, C.byref(source), None)
        gl('glCompileShader', None, U)(shader)
        ok, log = I(), C.create_string_buffer(16384)
        gl('glGetShaderiv', None, U, U, C.POINTER(I))(shader, 0x8B81, C.byref(ok))
        gl('glGetShaderInfoLog', None, U, I, P, P)(shader, len(log), None, log)
        assert ok.value, (name, compute, rgb, shadows, media, liquids, log.value.decode())
        gl('glAttachShader', None, U, U)(result, shader)
        gl('glDeleteShader', None, U)(shader)
    for index, output in enumerate(['out_Color', 'out_Glow', 'out_SSRNormal', 'out_SSRSpecular']):
        if not compute:
            gl('glBindFragDataLocation', None, U, U, C.c_char_p)(result, index, output.encode())
    gl('glLinkProgram', None, U)(result)
    ok, log = I(), C.create_string_buffer(16384)
    gl('glGetProgramiv', None, U, U, C.POINTER(I))(result, 0x8B82, C.byref(ok))
    gl('glGetProgramInfoLog', None, U, I, P, P)(result, len(log), None, log)
    assert ok.value, log.value.decode()
    return result


def uniform_buffer(prog, block, values, slot=0):
    index = gl('glGetUniformBlockIndex', U, U, C.c_char_p)(prog, block.encode())
    assert index != 0xFFFFFFFF
    size = I()
    gl('glGetActiveUniformBlockiv', None, U, U, U, C.POINTER(I))(prog, index, 0x8A40, C.byref(size))
    data = bytearray(size.value)
    for name, value in values.items():
        array = re.search(r'\[(\d+)\]$', name)
        query = re.sub(r'\[\d+\]$', '[0]', name) if array else name
        names = (C.c_char_p * 1)(query.encode())
        member, offset = U(), I()
        gl('glGetUniformIndices', None, U, I, C.POINTER(C.c_char_p), C.POINTER(U))(prog, 1, names, C.byref(member))
        assert member.value != 0xFFFFFFFF, name
        gl('glGetActiveUniformsiv', None, U, I, C.POINTER(U), U, C.POINTER(I))(prog, 1, C.byref(member), 0x8A3B, C.byref(offset))
        if array:
            stride = I()
            gl('glGetActiveUniformsiv', None, U, I, C.POINTER(U), U, C.POINTER(I))(prog, 1, C.byref(member), 0x8A3C, C.byref(stride))
            offset.value += int(array[1]) * stride.value
        if isinstance(value, bytes):
            data[offset.value:offset.value + len(value)] = value
        else:
            struct.pack_into('f' * len(value), data, offset.value, *value)
    buffer = U()
    gl('glGenBuffers', None, I, C.POINTER(U))(1, C.byref(buffer))
    gl('glBindBuffer', None, U, U)(0x8A11, buffer)
    raw = C.create_string_buffer(bytes(data))
    gl('glBufferData', None, U, C.c_ssize_t, P, U)(0x8A11, len(data), raw, 0x88E4)
    gl('glUniformBlockBinding', None, U, U, U)(prog, index, slot)
    gl('glBindBufferBase', None, U, U, U)(0x8A11, slot, buffer)
    return buffer


def texture(width, height, depth, values=None, internal=0x881A):
    tex = U()
    gl('glGenTextures', None, I, C.POINTER(U))(1, C.byref(tex))
    gl('glBindTexture', None, U, U)(0x806F, tex)
    raw = (F * len(values))(*values) if values is not None else None
    gl('glTexImage3D', None, U, I, I, I, I, I, I, U, U, P)(0x806F, 0, internal, width, height, depth, 0, 0x1908, 0x1406, raw)
    for parameter in [0x2800, 0x2801]:
        gl('glTexParameteri', None, U, U, I)(0x806F, parameter, 0x2600)
    return tex


def read(tex, count):
    gl('glMemoryBarrier', None, U)(0x100)  # texture update/readback
    gl('glBindTexture', None, U, U)(0x806F, tex)
    data = (F * count)()
    gl('glGetTexImage', None, U, I, U, U, P)(0x806F, 0, 0x1908, 0x1406, data)
    return list(data)


def integration(prog, rgb, depth=17, far_depth=128):
    width, height = 7, 5
    near_depth = 8
    log_ratio = math.log2(far_depth / near_depth)
    values, dynamic, sigma = [], [], []
    for z in range(depth):
        for y in range(height):
            for x in range(width):
                density = 0 if x == 0 else 0.001 * (1 + z % 3)
                values.extend([0.003, 0.005, 0.007, density])
                dynamic.extend([0.001, 0.002, 0.003, 0])
                sigma.extend([density * 0.5, density, density * 1.5, density])
    inputs = [texture(width, height, depth, v) for v in [values, dynamic, sigma]]
    outputs = [texture(width, height, depth) for _ in range(2)]
    gl('glUseProgram', None, U)(prog)
    buffer = uniform_buffer(prog, 'VolumetricFog', {
        'u_FroxelGridSize': [width, height, depth, 0],
        'u_FroxelSliceParams': [near_depth, far_depth, log_ratio, far_depth],
        'u_FroxelRayForward': [0, 0, 1, 0],
        'u_FroxelRayRight': [1, 0, 0, 0],
        'u_FroxelRayUp': [0, 1, 0, 0],
    })
    for unit, (tex, name) in enumerate(zip(inputs, ['u_FroxelSource', 'u_FroxelDynamic', 'u_FroxelExtinction'])):
        gl('glActiveTexture', None, U)(0x84C0 + unit)
        gl('glBindTexture', None, U, U)(0x806F, tex)
        loc = gl('glGetUniformLocation', I, U, C.c_char_p)(prog, name.encode())
        gl('glUniform1i', None, I, I)(loc, unit)
    for unit, tex in enumerate(outputs[:2 if rgb else 1]):
        gl('glBindImageTexture', None, U, U, I, U, I, U, U)(unit, tex, 0, 1, 0, 0x88B9, 0x881A)
    gl('glDispatchCompute', None, U, U, U)(1, 1, 1)
    gl('glMemoryBarrier', None, U)(0x28)
    actual = read(outputs[0], width * height * depth * 4)
    trans = read(outputs[1], len(actual)) if rgb else None
    # Read uploaded half-float inputs, so reference includes source quantization.
    source, light, extinction = [read(tex, len(actual)) for tex in inputs]
    for y in range(height):
        for x in range(width):
            S, T, scalar = [0.0] * 3, [1.0] * 3, 1.0
            ray = math.sqrt(1 + ((x + .5) / width * 2 - 1) ** 2 + ((y + .5) / height * 2 - 1) ** 2)
            for z in range(depth):
                base = ((z * height + y) * width + x) * 4
                near = near_depth * 2 ** (log_ratio * z / depth) if z else 0
                far = near_depth * 2 ** (log_ratio * (z + 1) / depth)
                length = (far - near) * ray
                for channel in range(3):
                    density = extinction[base + channel] if rgb else source[base + 3]
                    tau = density * length
                    phi = -math.expm1(-tau) / tau if tau else 1
                    S[channel] += T[channel] * (source[base + channel] + light[base + channel]) * length * phi
                    T[channel] *= math.exp(-tau)
                scalar *= math.exp(-source[base + 3] * length)
                for a, e in zip(actual[base:base + 4], S + [scalar]):
                    assert abs(a - e) <= max(0.00002, abs(e) * 0.0011), (rgb, x, y, z, a, e)
                if rgb:
                    for a, e in zip(trans[base:base + 4], T + [scalar]):
                        assert abs(a - e) <= max(0.00002, abs(e) * 0.0011), (rgb, x, y, z, a, e)
    assert gl('glGetError', U)() == 0
    gl('glDeleteBuffers', None, I, C.POINTER(U))(1, C.byref(buffer))
    print(f'PASS: {"RGB" if rgb else "scalar"} integration, zero extinction, partial workgroups, '
          f'all {depth} slices, far={far_depth}')


W, H, D = 7, 5, 17
SAMPLERS = ['u_FroxelHistory', 'u_VolumetricStaticGrid', 'u_VolumetricSunGrid',
            'u_VolumetricLegacyGrid',
            'u_ShadowMap', 'u_ShadowMap2', 'u_FroxelNoise', 'u_FroxelMedia',
            'u_FroxelExtinction', 'u_FPlusLights', 'u_FPlusGridMap', 'u_LightCookieMap',
            'u_FPlusIndexMap', 'u_LtcShadowMap', 'u_FogL2Field']
# world = (ndc.x * d, ndc.y * d, d); clip = (x + .1 z, y - .05 z, 0, z): the history
# lookup lands between froxel centers, as after a small camera turn
REPROJECT = [1, 0, 0, 0, 0, 1, 0, 0, .1, -.05, 0, 1, 0, 0, 0, 0]
OUTPUT_FORMATS = [0x881A, 0x8C3A, 0x8C3A, 0x881A]  # inject, dynamic, particle light, sigma_t.rgb


def block_values(temporal):
    values = {
        'u_FroxelGridSize': [W, H, D, 0],
        'u_FroxelSliceParams': [8, 128, 4, 128],
        'u_FroxelRayForward': [0, 0, 1, 0],
        'u_FroxelRayRight': [1, 0, 0, 0],
        'u_FroxelRayUp': [0, 1, 0, 0],
        'u_FroxelLightParams': [0, 1, 1, 1],
        # Production sets w=1 outside physical PBR. Zero-initialized UBO data
        # would incorrectly black out all legacy baked-light test fixtures.
        'u_FroxelDebugParams': [0, 0, 0, 1],
        'u_FroxelHeightFog': [.01, 0, 0, 0],
        'u_FroxelHeightFogColor': [.5, .5, .5, 0],
        'u_FroxelHeightFogTop': [0, .5, 1, 1.5],
    }
    if temporal:
        values.update({
            'u_FroxelViewProjection': REPROJECT,
            'u_FroxelPrevViewProjection': REPROJECT,
            'u_FroxelJitter': [.25, -.25, .4, 1],
            'u_FroxelTemporalParams': [.75, 1, 0, 4],
            'u_FroxelGridScale': [1 / 64, 1 / 64, 1 / 128, 0],
        })
    return values


def bind_program(prog, textures, temporal, overrides=None):
    """Blocks and one texture unit per sampler, as the renderer does."""
    gl('glUseProgram', None, U)(prog)
    values = block_values(temporal)
    values.update(overrides or {})
    buffers = [uniform_buffer(prog, 'VolumetricFog', values)]
    for slot, block in enumerate(['Lights', 'VolumetricParticles'], 1):
        buffers.append(uniform_buffer(prog, block, {}, slot))
    for unit, name in enumerate(SAMPLERS):
        loc = gl('glGetUniformLocation', I, U, C.c_char_p)(prog, name.encode())
        gl('glUniform1i', None, I, I)(loc, unit)
        gl('glActiveTexture', None, U)(0x84C0 + unit)
        gl('glBindTexture', None, U, U)(0x806F, textures.get(name, textures['black']))
    return buffers


def uniform4(prog, name, *values):
    loc = gl('glGetUniformLocation', I, U, C.c_char_p)(prog, name.encode())
    gl('glUniform4f', None, I, F, F, F, F)(loc, *values)


def tail_texture():
    tail = U()
    gl('glGenTextures', None, I, C.POINTER(U))(1, C.byref(tail))
    gl('glBindTexture', None, U, U)(0x0DE1, tail)
    gl('glTexImage2D', None, U, I, I, I, I, I, U, U, P)(0x0DE1, 0, 0x881A, W, H, 0, 0x1908, 0x1406, None)
    gl('glTexParameteri', None, U, U, I)(0x0DE1, 0x2801, 0x2600)
    return tail


def read2d(tex):
    gl('glMemoryBarrier', None, U)(0x100)
    gl('glBindTexture', None, U, U)(0x0DE1, tex)
    data = (F * (W * H * 4))()
    gl('glGetTexImage', None, U, I, U, U, P)(0x0DE1, 0, 0x1908, 0x1406, data)
    return list(data)


def delete_buffers(buffers):
    for buffer in buffers:
        gl('glDeleteBuffers', None, I, C.POINTER(U))(1, C.byref(buffer))


def dispatch_volume(prog, width, height, depth):
    if gl('glGetProgramResourceIndex', U, U, U, C.c_char_p)(prog, 0x92E6, b'FroxelBlockList') != 0xFFFFFFFF:
        # the injection takes its 8x8x1 blocks from a list: every block with all flags, and the tail (slice 255)
        entries = [x | y << 10 | (z if z < depth else 255) << 20 | 3 << 28 for z in range(depth + 1)
                   for y in range((height + 7) // 8) for x in range((width + 7) // 8)]
        data = (U * (4 + len(entries)))(len(entries), 1, 1, 0, *entries)
        blocks = U()
        gl('glGenBuffers', None, I, C.POINTER(U))(1, C.byref(blocks))
        gl('glBindBuffer', None, U, U)(0x90D2, blocks)
        gl('glBufferData', None, U, C.c_ssize_t, P, U)(0x90D2, C.sizeof(data), data, 0x88E4)
        gl('glBindBufferBase', None, U, U, U)(0x90D2, 5, blocks)
        gl('glDispatchCompute', None, U, U, U)(len(entries), 1, 1)
        delete_buffers([blocks])
        return
    group = (I * 3)()
    gl('glGetProgramiv', None, U, U, C.POINTER(I))(prog, 0x8267, group)
    gl('glDispatchCompute', None, U, U, U)(
        (width + group[0] - 1) // group[0],
        (height + group[1] - 1) // group[1],
        (depth + group[2] - 1) // group[2])


def run_compute(inject, media, textures, temporal, overrides=None, particle_light=True):
    """Media kernel, then the injection kernel, as RB_VolumetricBuild dispatches them."""
    outputs = [texture(W, H, D,
        [.25, .5, .75, 1.0] * (W * H * D) if index == 2 and not particle_light else None,
        internal=fmt) for index, fmt in enumerate(OUTPUT_FORMATS)]
    media_tex, tail = texture(W, H, D, internal=0x822D), tail_texture()
    bind_image = gl('glBindImageTexture', None, U, U, I, U, I, U, U)
    buffers = bind_program(media, textures, temporal, overrides)
    bind_image(5, media_tex, 0, 1, 0, 0x88B9, 0x822D)
    dispatch_volume(media, W, H, D)
    gl('glMemoryBarrier', None, U)(0x08)  # texture fetch
    delete_buffers(buffers)
    buffers = bind_program(inject, dict(textures, u_FroxelMedia=media_tex), temporal, overrides)
    for unit, (tex, fmt) in enumerate(zip(outputs, OUTPUT_FORMATS)):
        bind_image(unit, tex, 0, 1, 0, 0x88B9, fmt)
    bind_image(4, tail, 0, 0, 0, 0x88B9, 0x881A)
    uniform4(inject, 'u_ParticleLight', float(particle_light), 0, 0, 0)
    dispatch_volume(inject, W, H, D)
    gl('glMemoryBarrier', None, U)(0x28)
    for unit in range(6):
        bind_image(unit, 0, 0, 0, 0, 0x88B9, 0x881A)
    delete_buffers(buffers)
    return media_tex, outputs, tail


def run_raster(prog, textures, temporal, rgb, overrides=None):
    """The raster path: layered media draw, layered injection, tail draw."""
    outputs = [texture(W, H, D, internal=fmt) for fmt in OUTPUT_FORMATS]
    media_tex, tail = texture(W, H, D, internal=0x822D), tail_texture()
    vao, fbo = U(), U()
    gl('glGenVertexArrays', None, I, C.POINTER(U))(1, C.byref(vao))
    gl('glBindVertexArray', None, U)(vao)
    gl('glGenFramebuffers', None, I, C.POINTER(U))(1, C.byref(fbo))
    gl('glBindFramebuffer', None, U, U)(0x8D40, fbo)
    gl('glViewport', None, I, I, I, I)(0, 0, W, H)
    attach = gl('glFramebufferTexture', None, U, U, U, I)
    draw_buffers = gl('glDrawBuffers', None, I, C.POINTER(U))
    draw = gl('glDrawArraysInstanced', None, U, I, I, I)
    slice_loc = gl('glGetUniformLocation', I, U, C.c_char_p)(prog, b'u_FroxelSlice')

    buffers = bind_program(prog, textures, temporal, overrides)
    gl('glUniform1i', None, I, I)(slice_loc, 0)
    attach(0x8D40, 0x8CE0, media_tex, 0)
    draw_buffers(1, (U * 1)(0x8CE0))
    uniform4(prog, 'u_ParticleLight', 0, 0, 1, 0)
    draw(4, 0, 3, D)
    delete_buffers(buffers)

    buffers = bind_program(prog, dict(textures, u_FroxelMedia=media_tex), temporal, overrides)
    count = 4 if rgb else 3
    for index in range(count):
        attach(0x8D40, 0x8CE0 + index, outputs[index], 0)
    draw_buffers(count, (U * count)(*[0x8CE0 + i for i in range(count)]))
    assert gl('glCheckFramebufferStatus', U, U)(0x8D40) == 0x8CD5
    uniform4(prog, 'u_ParticleLight', 1, 0, 0, 0)
    draw(4, 0, 3, D)

    # tail: the 2D tail alone (a layered attachment next to it is incomplete)
    for index in range(1, count):
        attach(0x8D40, 0x8CE0 + index, 0, 0)
    gl('glFramebufferTexture2D', None, U, U, U, U, I)(0x8D40, 0x8CE0, 0x0DE1, tail, 0)
    draw_buffers(1, (U * 1)(0x8CE0))
    gl('glUniform1i', None, I, I)(slice_loc, -1)
    draw(4, 0, 3, 1)
    delete_buffers(buffers)

    gl('glBindFramebuffer', None, U, U)(0x8D40, 0)
    gl('glDeleteFramebuffers', None, I, C.POINTER(U))(1, C.byref(fbo))
    gl('glDeleteVertexArrays', None, I, C.POINTER(U))(1, C.byref(vao))
    return media_tex, outputs, tail


def injection(inject, media, rgb):
    count = W * H * D * 4
    black, baked = texture(1, 1, 1, [0] * 4), texture(1, 1, 1, [2, 3, 4, 0])
    media_tex, outputs, tail = run_compute(inject, media, {'black': black, 'u_VolumetricStaticGrid': baked}, False)
    medium = read(media_tex, count)
    assert all(abs(medium[i] - .01) < .00001 for i in range(0, len(medium), 4))
    expected = [.005, .015, .03, .01] if rgb else [.01, .015, .02, .01]
    for i, value in enumerate(read(outputs[0], count)):
        assert abs(value - expected[i % 4]) < .00003, (rgb, i, value, expected[i % 4])
    for i, value in enumerate(read(outputs[2], count)):
        assert abs(value - [2, 3, 4, 1][i % 4]) < .00003, (i, value)
    data = read2d(tail)
    assert gl('glGetError', U)() == 0, 'tail readback GL error'
    assert all(abs(value - [2, 3, 4, 1][i % 4]) < .00003 for i, value in enumerate(data)), data[:28]
    if rgb:
        for i, value in enumerate(read(outputs[3], count)):
            assert abs(value - [.005, .01, .015, .01][i % 4]) < .00003
    _, idle_outputs, idle_tail = run_compute(inject, media,
        {'black': black, 'u_VolumetricStaticGrid': baked}, False, particle_light=False)
    for index in ([0, 1, 3] if rgb else [0, 1]):
        assert read(outputs[index], count) == read(idle_outputs[index], count), ('idle particle field changed fog', rgb, index)
    assert read2d(tail) == read2d(idle_tail), 'idle particle field changed analytic tail'
    assert all(v == [.25, .5, .75, 1.0][i % 4]
               for i, v in enumerate(read(idle_outputs[2], count))), 'idle field was written'
    print(f'PASS: {"RGB" if rgb else "scalar"} idle particle field preserves fog/tail and leaves its target untouched')
    assert gl('glGetError', U)() == 0
    print(f'PASS: {"RGB" if rgb else "scalar"} injection, media kernel, tail, particle lighting, partial workgroups')


def pseudo_random(count, seed, low, high):
    values, state = [], seed
    for _ in range(count):
        state = (state * 1103515245 + 12345) & 0x7FFFFFFF
        values.append(low + (high - low) * state / 0x7FFFFFFF)
    return values


def raster_compute_match(inject, media, raster, rgb, extra_textures=None, overrides=None, label=''):
    """Same inputs through both paths: temporal history, jitter, reprojection, a varying light grid."""
    count = W * H * D * 4
    history = pseudo_random(count, 7, .001, .05)
    textures = {
        'black': texture(1, 1, 1, [0] * 4),
        'u_VolumetricStaticGrid': texture(3, 3, 3, pseudo_random(27 * 4, 3, .5, 4)),
        'u_FroxelHistory': texture(W, H, D, history),
        'u_FroxelExtinction': texture(W, H, D, pseudo_random(count, 11, .002, .02)),
    }
    textures.update(extra_textures or {})
    names = ['media', 'inject', 'dynamic', 'particle light', 'sigma_t'][:5 if rgb else 4] + ['tail']
    results = []
    for media_tex, outputs, tail in [run_compute(inject, media, textures, True, overrides),
                                     run_raster(raster, textures, True, rgb, overrides)]:
        results.append([read(media_tex, count)] + [read(tex, count) for tex in outputs[:len(names) - 2]] +
                       [read2d(tail)])
    assert gl('glGetError', U)() == 0
    changed = sum(abs(a - b) > 1e-3 for a, b in zip(results[0][1], read(textures['u_FroxelHistory'], count)))
    assert changed > count // 4, ('the history had no effect', changed)
    for name, computed, rastered in zip(names, results[0], results[1]):
        for i, (a, b) in enumerate(zip(computed, rastered)):
            assert math.isfinite(a) and abs(a - b) <= 1e-5 + 2e-3 * abs(b), (name, rgb, i, a, b)
    print(f'PASS: {"RGB" if rgb else "scalar"} raster and compute injection match (history, jitter, reprojection){label}')


def height_fog(inject, media, raster, rgb):
    """Compare actual GPU slice means against independent numerical integration."""
    textures = {'black': texture(1, 1, 1, [0] * 4)}
    # base, falloff, cap, top, camera Z, ray Z: ascending, descending,
    # cap crossing, a thin ceiling, horizontal on fade, and a negligible medium.
    cases = [(0, 8, 1, 0, 0, 1), (64, 8, 4, 0, 128, -1),
             (48, 8, 4, 0, 0, 1), (0, 2, 1, 3, 0, 1),
             (0, 8, 1, 16, 8, 0), (0, 8, 1, 16, 16, 0),
             (0, 8, 1, 0, 80, 0), (0, 8, 1, 0, 96, 0), (0, 8, 1, 0, 200, 0)]
    for base, falloff, cap, top, camera, ray_z in cases:
        overrides = {
            'u_FroxelHeightFog': [.01, base, 1 / falloff, math.log(cap)],
            'u_FroxelHeightFogTop': [top, .5, 1, 1.5],
            'u_FroxelHeightFogColor': [.5, .5, .5, max(0, top - falloff)],
            'u_FroxelViewOrigin': [0, 0, camera, 0],
            'u_FroxelRayForward': [1, 0, ray_z, 0],
            'u_FroxelRayRight': [0, 1, 0, 0],
            'u_FroxelRayUp': [0, 0, 0, 0],
            'u_FroxelDebugParams': [35, 0, 0, 0],
        }
        outputs = run_compute(inject, media, textures, False, overrides)[1]
        actual = read(outputs[0], W * H * D * 4)
        rastered = read(run_raster(raster, textures, False, rgb, overrides)[1][0], len(actual))
        # Set temporal jitter without history. Z jitter must not alter slice means.
        jittered = dict(overrides, u_FroxelJitter=[0, 0, .4, 1])
        shifted = read(run_compute(inject, media, textures, False, jittered)[1][0], len(actual))
        for z in range(D):
            near = 8 * 2 ** (4 * z / D) if z else 0
            far = 8 * 2 ** (4 * (z + 1) / D)

            def density(t):
                h = camera + ray_z * (near + (far - near) * t) - base
                scale = min(math.exp(min(80, -h / falloff)), cap)
                if top:
                    fade = max(0, top - falloff)
                    u = max(0, min(1, (h - fade) / (top - fade)))
                    scale *= 1 - u * u * (3 - 2 * u)
                return .01 * scale

            steps = 4096
            mean = (density(0) + density(1) + sum(
                density(i / steps) * (4 if i % 2 else 2) for i in range(1, steps))) / (3 * steps)
            for y in range(H):
                for x in range(W):
                    ray_length = math.sqrt(1 + ray_z ** 2 + ((x + .5) / W * 2 - 1) ** 2)
                    expected = mean if mean * (1.5 if rgb else 1) * 128 * ray_length >= 1e-5 else 0
                    i = ((z * H + y) * W + x) * 4 + 3
                    assert abs(actual[i] - expected) <= max(6e-8, expected * .0015), (
                        'height mean', rgb, base, top, camera, ray_z, z, actual[i], expected)
                    if expected == 0:
                        assert actual[i] == 0, ('height culling', rgb, camera, x, y, z, actual[i])
                    elif camera in (80, 96):
                        assert actual[i] > 0, ('height must survive near-slice / RGB culling', rgb, camera)
                    assert abs(actual[i] - rastered[i]) <= max(6e-8, expected * .0011), (
                        'height raster/compute', i, actual[i], rastered[i])
                    assert abs(actual[i] - shifted[i]) < 1e-7, ('height Z jitter', i)
        if camera == 200:
            assert all(value == 0 for value in actual), 'negligible height fog must be empty'
    print(f'PASS: {"RGB" if rgb else "scalar"} height means, cap, thin top, fade boundary, '
          'descending/horizontal rays, culling, Z jitter, raster/compute')


def density_noise(rgb):
    """Execute actual medium/noise functions with known RG8 mip values."""
    prog = program('volumetric_inject', True, rgb, False, probe=r'''
void main()
{
    ivec3 cell = ivec3(gl_GlobalInvocationID);
    if (cell.y != 0 || cell.z != 0 || cell.x >= 2) return;
    var_Slice = 0;
    vec3 p = vec3(float(cell.x) * 100.0, 0.0, 100.0);
    float noisy, local, change, particle, particleChange;
    FroxelMediumSample medium = FroxelMedium(p, u_FroxelHeightFog.xy, 0, false,
        noisy, local, change, particle, particleChange);
    float m = FroxelNoiseModulation(p, 100.0);
    imageStore(u_InjectOutput, cell, vec4(medium.extinction, noisy, m, mix(0.9, 0.5, noisy)));
}
''')
    noise = U()
    gl('glGenTextures', None, I, C.POINTER(U))(1, C.byref(noise))
    output = texture(2, 1, 1)
    gl('glUseProgram', None, U)(prog)
    gl('glUniform1i', None, I, I)(gl('glGetUniformLocation', I, U, C.c_char_p)(prog, b'u_FroxelNoise'), 0)
    gl('glBindImageTexture', None, U, U, I, U, I, U, U)(0, output, 0, 1, 0, 0x88B9, 0x881A)
    values = {
        'u_FroxelNoiseParams': [1, 1, 1, 0],
        'u_FroxelViewForward': [0, 0, 1, 0],
        'u_FroxelNoiseLod': [0, 0, .01, 1],
        'u_FroxelNoiseNormMacro[0]': [1] * 4,
        'u_FroxelNoiseNormMacro[1]': [1] * 4,
        'u_FroxelNoiseNormMacro[2]': [1] * 4,
        'u_FroxelNoiseNormMacro[3]': [1] * 4,
        'u_FroxelNumFogs': struct.pack('i', 2),
        'u_FroxelFogSlices[0]': struct.pack('4i', 3, 0, 0, 0),
        'u_FroxelFogMins[0]': [-1000, -1000, -1000, 0],
        'u_FroxelFogMins[1]': [-1000, -1000, -1000, 0],
        'u_FroxelFogMaxs[0]': [1000, 1000, 1000, 0],
        'u_FroxelFogMaxs[1]': [1000, 1000, 1000, 1],
        'u_FroxelFogColor[0]': [.5, .5, .5, 1],
        'u_FroxelFogColor[1]': [.5, .5, .5, 1],
    }
    # Each mip has a constant value: off-axis ray length alone changes its LOD.
    for levels, height, homogeneous in [([13, 64, 128], False, 1), ([255] * 3, False, 1),
                                        ([0] * 3, True, 1), ([13] * 3, False, 0)]:
        gl('glActiveTexture', None, U)(0x84C0)
        gl('glBindTexture', None, U, U)(0x806F, noise)
        gl('glPixelStorei', None, U, I)(0x0CF5, 1)
        for lod, value in enumerate(levels):
            size = 4 >> lod
            data = (C.c_ubyte * (size ** 3 * 2))(*([value, 0] * size ** 3))
            gl('glTexImage3D', None, U, I, I, I, I, I, I, U, U, P)(
                0x806F, lod, 0x822B, size, size, size, 0, 0x8227, 0x1401, data)
            actual = (C.c_ubyte * len(data))()
            gl('glGetTexImage', None, U, I, U, U, P)(0x806F, lod, 0x8227, 0x1401, actual)
            assert bytes(actual) == bytes(data), ('RG8 mip upload', lod)
        gl('glPixelStorei', None, U, I)(0x0CF5, 4)
        for parameter, value in [(0x2801, 0x2703), (0x2800, 0x2601), (0x813D, 2)]:
            gl('glTexParameteri', None, U, U, I)(0x806F, parameter, value)
        case = dict(values)
        case['u_FroxelFogColor[0]'] = [.5, .5, .5, homogeneous]
        if height:
            case['u_FroxelFogColor[1]'] = [.5, .5, .5, 0]
            case['u_FroxelHeightFog'] = [1, .001, 0, 0]
            case['u_FroxelNoiseMacroOffset'] = [0, 0, 0, 1]
        buffer = uniform_buffer(prog, 'VolumetricFog', case)
        gl('glDispatchCompute', None, U, U, U)(1, 1, 1)
        gl('glMemoryBarrier', None, U)(0x28)
        result = read(output, 8)
        for x in range(2):
            lod = .5 if x else 0
            m = 2 * max((levels[0] * (1 - lod) + levels[1] * lod) / 255, 1e-4)
            e = 0 if height else m
            fraction = max(1 / (homogeneous + 1), e / (homogeneous + e))
            expected = [homogeneous + e, fraction, m, .9 - .4 * fraction]
            for a, b in zip(result[x * 4:x * 4 + 4], expected):
                # RG8 hardware filtering may quantize the fractional-mip blend.
                assert abs(a - b) < .003, (rgb, levels, height, x, result, expected)
        gl('glDeleteBuffers', None, I, C.POINTER(U))(1, C.byref(buffer))
    assert gl('glGetError', U)() == 0
    for tex in [noise, output]:
        gl('glDeleteTextures', None, I, C.POINTER(U))(1, C.byref(tex))
    gl('glDeleteProgram', None, U)(prog)
    print(f'PASS: {"RGB" if rgb else "scalar"} noise void/clump fractions, height cutoff, '
          'pure noisy medium, off-axis LOD, explicit RG8 mips')


def local_volumes(rgb, legacy_bits=False):
    """Real GPU shape/cluster/history evaluation, including bits 31 and 63."""
    prog = program('volumetric_inject', True, rgb, False, legacy_bits=legacy_bits, probe=r'''
void main()
{
    int x = int(gl_GlobalInvocationID.x);
    if (x >= 4 || gl_GlobalInvocationID.y != 0u || gl_GlobalInvocationID.z != 0u) return;
    var_Slice = 0;
    vec3 p = vec3(x == 0 ? 0.0 : x == 1 ? 0.85 : x == 2 ? 1.1 : -0.85, 0.0, 0.0);
    float noisy, local, change, particle, particleChange;
    FroxelMediumSample m = FroxelMedium(p, vec2(0.0), 0, true,
        noisy, local, change, particle, particleChange);
    float red = m.extinction;
#if defined(USE_FROXEL_RGB)
    red = m.extinctionRGB.r;
#endif
    imageStore(u_InjectOutput, ivec3(x, 0, 0), vec4(m.extinction, change, FroxelEmission(p, 0).r, red));
}
''')
    gl('glUseProgram', None, U)(prog)
    identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    values = {
        'u_FroxelViewProjection': identity,
        'u_FroxelPrevViewProjection': identity,
        'u_FroxelGridSize': [16, 8, 1, 0],
        'u_FroxelViewForward': [0, 0, 1, 0],
        'u_FroxelLocalParams': [64, 1000, 1, 1],
        'u_FroxelLocalClusters': [8, 2, 1, 2],
        'u_FroxelTemporalParams': [0, 0, 1, 4],
    }
    for i, shape, sigma in [(31, 0, 1), (63, 1, 2)]:
        for row, axis in [('X', 0), ('Y', 1), ('Z', 2)]:
            v = [0, 0, 0, 0]
            v[axis] = 1
            values[f'u_FroxelLocal{row}[{i}]'] = v
        values[f'u_FroxelLocalColor[{i}]'] = [1, 1, 1, sigma]
        values[f'u_FroxelLocalShape[{i}]'] = [shape, .5, 2, 34 if i == 31 else 0]
        values[f'u_FroxelLocalEmission[{i}]'] = [.25, 0, 0, 0]
    if rgb:
        values.update({'u_FroxelExtinctionPalette[0]': [1, 1, 1, 0],
                       'u_FroxelExtinctionPalette[1]': [.5, 1, 1.5, 0]})
    buffers = [uniform_buffer(prog, 'VolumetricFog', values),
               uniform_buffer(prog, 'VolumetricParticles', {}, 2)]
    mask_buffer, mask_texture = U(), U()
    gl('glGenBuffers', None, I, C.POINTER(U))(1, C.byref(mask_buffer))
    gl('glGenTextures', None, I, C.POINTER(U))(1, C.byref(mask_texture))
    gl('glBindBuffer', None, U, U)(0x8C2A, mask_buffer)
    # Left tile is empty. Right tile contains both high bits, no low bits.
    bits = (U * 4)(0, 0, 0x80000000, 0x80000000)
    gl('glBufferData', None, U, C.c_ssize_t, P, U)(0x8C2A, C.sizeof(bits), bits, 0x88E4)
    gl('glActiveTexture', None, U)(0x84C0)
    gl('glBindTexture', None, U, U)(0x8C2A, mask_texture)
    gl('glTexBuffer', None, U, U, U)(0x8C2A, 0x8236, mask_buffer)
    gl('glUniform1i', None, I, I)(gl('glGetUniformLocation', I, U, C.c_char_p)(prog, b'u_FPlusIndexMap'), 0)
    output = texture(4, 1, 1)
    gl('glBindImageTexture', None, U, U, I, U, I, U, U)(0, output, 0, 1, 0, 0x88B9, 0x881A)
    gl('glDispatchCompute', None, U, U, U)(1, 1, 1)
    gl('glMemoryBarrier', None, U)(0x28)
    actual = read(output, 16)
    skin = 1 - .7 * .7 * (3 - 2 * .7)
    for x, rho in enumerate([1, skin, 0, 0]):
        expected = [3 * rho, 1 / 3 if rho else 0, .5 * rho, (2.5 if rgb else 3) * rho]
        for a, e in zip(actual[x*4:x*4+4], expected):
            assert abs(a-e) < .002, ('local cluster/shape/history', rgb, x, a, e)
    # Pure glow: extinction is zero, emission still uses the cluster list.
    for i in [31, 63]:
        values[f'u_FroxelLocalColor[{i}]'] = [1, 1, 1, 0]
    buffers.append(uniform_buffer(prog, 'VolumetricFog', values))
    gl('glDispatchCompute', None, U, U, U)(1, 1, 1)
    gl('glMemoryBarrier', None, U)(0x28)
    actual = read(output, 16)
    assert actual[0] == 0 and abs(actual[2] - .5) < .001, ('pure local emission', actual[:4])
    # Static geometry, moving camera: history density used the old far fade.
    values['u_FroxelLocalParams'] = [64, 0, 1, 1]
    previous_projection = identity[:]
    previous_projection[15] = .5
    values['u_FroxelPrevViewProjection'] = previous_projection
    values['u_FroxelLocalShape[31]'] = [0, .5, 2, 2]
    values['u_FroxelLocalColor[31]'] = [1, 1, 1, 1]
    values['u_FroxelLocalColor[63]'] = [1, 1, 1, 2]
    buffers.append(uniform_buffer(prog, 'VolumetricFog', values))
    gl('glDispatchCompute', None, U, U, U)(1, 1, 1)
    gl('glMemoryBarrier', None, U)(0x28)
    actual = read(output, 16)
    assert abs(actual[1] - .5) < .001, ('previous camera fade', actual[:4])
    assert gl('glGetError', U)() == 0
    buffers.append(mask_buffer)
    ids = (U * len(buffers))(*[b.value for b in buffers])
    gl('glDeleteBuffers', None, I, C.POINTER(U))(len(ids), ids)
    textures = (U * 2)(mask_texture.value, output.value)
    gl('glDeleteTextures', None, I, C.POINTER(U))(2, textures)
    gl('glDeleteProgram', None, U)(prog)
    print(f'PASS: {"RGB" if rgb else "scalar"} local cluster culling, bits 31/63, soft shapes, '
          f'appearance history break, palette decoding, pure emission, legacy bits={legacy_bits}')



def lightscene_fog_field():
    probe = '''
uniform float u_TestG;
void main()
{
    int x = int(gl_GlobalInvocationID.x);
    if (x > 3 || gl_GlobalInvocationID.y != 0u || gl_GlobalInvocationID.z != 0u) return;
    vec3 p = vec3(x == 0 ? 1.0 : x == 1 ? 1.5 : x == 2 ? 3.5 : 5.0, 0.0, 0.0);
    FogL2Light value;
    bool covered = u_FogL2Settings.x > 0.0 && FogL2Sample(p, value);
    imageStore(u_InjectOutput, ivec3(x, 0, 0),
        covered ? vec4(FogL2Evaluate(value, u_TestG), 1.0) : vec4(0.0));
}
'''
    prog = program('volumetric_inject', True, False, False, probe=probe)
    output = texture(4, 1, 1)
    gl('glUseProgram', None, U)(prog)
    gl('glBindImageTexture', None, U, U, I, U, I, U, U)(0, output, 0, 1, 0, 0x88B9, 0x881A)
    uniform4(prog, 'u_FogL2Origin', 0, 0, 0, 1)

    # Two spaces separated by a wall with no valid coefficients. On the
    # bright side model +X incident light projected and convolved by Lambert.
    pi4 = 4 * math.pi
    y0, y1 = .2820947918, .4886025119
    y20, y22 = -.3153915653, .5462742153
    lambert = [y0, (2/3)*y1, 0, 0, 0, 0, .25*y20, 0, .25*y22]
    colors = [(.7, .4, .2), (.7, .4, .2), (0, 0, 0), (.1, .2, .3), (.1, .2, .3)]
    payload = []
    for band in range(9):
        for i, color in enumerate(colors):
            if i < 2:
                coeff = lambert[band]
            else:
                coeff = 1/y0 if band == 0 else 0
            payload.extend([*(c*coeff for c in color), float(band == 0 and i != 2)])
    atlas = texture(5, 1, 9, payload, internal=0x8814)
    for param in (0x2800, 0x2801):
        gl('glTexParameteri', None, U, U, I)(0x806F, param, 0x2601)
    for param in (0x2802, 0x2803, 0x8072):
        gl('glTexParameteri', None, U, U, I)(0x806F, param, 0x812F)

    def evaluate(mode, eye, g=.35):
        uniform4(prog, 'u_FogL2Settings', mode, 1, 0, 0)
        gl('glUniform1f', None, I, F)(gl('glGetUniformLocation', I, U, C.c_char_p)(prog, b'u_TestG'), g)
        constants = uniform_buffer(prog, 'VolumetricFog', {
            'u_FroxelViewOrigin': [*eye, 1], 'u_FroxelLightParams': [0, 0, 0, 1],
        })
        gl('glBindTexture', None, U, U)(0x806F, atlas)
        gl('glDispatchCompute', None, U, U, U)(1, 1, 1)
        result = read(output, 16)
        gl('glDeleteBuffers', None, I, P)(1, C.byref(constants))
        return result

    assert evaluate(0, (0, 0, 0)) == [0]*16
    for mode, eye, mu in ((1, 0, 1), (2, 0, 1), (2, 1.49, -1)):
        got = evaluate(mode, (eye, 0, 0))
        g = .35
        expected = (1 if mode == 1 else 1 + 3*g*mu + 5*g*g*(3*mu*mu-1)/2) / pi4
        for actual, color in zip(got[:3], colors[0]):
            assert math.isclose(actual, color*expected, rel_tol=.001), (actual, color*expected)
        assert got[3] == 1 and got[4:8] == [0]*4 and got[12:] == [0]*4
        assert got[11] == 1
        assert all(math.isclose(actual, expected, rel_tol=.001) for actual, expected in zip(got[8:11], colors[3]))
    # The three available moments of a narrow disk can go negative at
    # intermediate angles. Clamp its final radiance, not its SH coefficients.
    assert evaluate(2, (1.4, math.sqrt(.84), 0), .9)[:4] == [0, 0, 0, 1]
    assert gl('glGetError', U)() == 0
    gl('glDeleteProgram', None, U)(prog)
    for tex in [output, atlas]:
        gl('glDeleteTextures', None, I, P)(1, C.byref(tex))
    print('PASS: Fog L2 uniform radiance, signed disk phase moments, DC, negative ringing, wall footprint and bounds')


def main():
    assert SDL.SDL_Init(32) == 0, SDL.SDL_GetError()
    SDL.SDL_GL_SetAttribute(17, 4)
    SDL.SDL_GL_SetAttribute(18, 3)
    SDL.SDL_GL_SetAttribute(21, 1)
    window = SDL.SDL_CreateWindow(b'Volumetric compute test', 0, 0, 32, 32, 10)
    assert window, SDL.SDL_GetError()
    context = SDL.SDL_GL_CreateContext(window)
    assert context, SDL.SDL_GetError()
    try:
        print(gl('glGetString', C.c_char_p, U)(0x1F02).decode())
        lightscene_fog_field()
        permutations = 0
        for rgb in [False, True]:
            local_volumes(rgb)
            local_volumes(rgb, True)
            debug_program = program('volumetric_debug', False, rgb, True)
            gl('glDeleteProgram', None, U)(debug_program)
            density_noise(rgb)
            permutations += 1
            for shadows in [False, True]:
                programs = {(name, compute): program(name, compute, rgb, shadows)
                            for name in ['volumetric_inject', 'volumetric_integrate'] for compute in [False, True]}
                media = program('volumetric_inject', True, rgb, shadows, media=True)
                permutations += len(programs) + 1
                if not shadows:
                    for depth, far_depth in [(17, 128), (16, 32), (32, 4096), (48, 4096),
                                             (64, 4096), (128, 65536)]:
                        integration(programs['volumetric_integrate', True], rgb, depth, far_depth)
                    injection(programs['volumetric_inject', True], media, rgb)
                    raster_compute_match(programs['volumetric_inject', True], media,
                                         programs['volumetric_inject', False], rgb)
                    specialized = program('volumetric_inject', True, rgb, shadows, normal_view=True)
                    specialized_media = program('volumetric_inject', True, rgb, shadows, media=True, normal_view=True)
                    specialized_raster = program('volumetric_inject', False, rgb, shadows, normal_view=True)
                    raster_compute_match(specialized, specialized_media,
                        programs['volumetric_inject', False], rgb, label=' specialized normal vs general raster')
                    raster_compute_match(specialized, specialized_media,
                        specialized_raster, rgb, label=' specialized compute vs specialized raster')
                    gl('glDeleteProgram', None, U)(specialized)
                    gl('glDeleteProgram', None, U)(specialized_media)
                    gl('glDeleteProgram', None, U)(specialized_raster)
                    permutations += 3
                    height_fog(programs['volumetric_inject', True], media,
                               programs['volumetric_inject', False], rgb)
                for prog in list(programs.values()) + [media]:
                    gl('glDeleteProgram', None, U)(prog)
        print(f'PASS: {permutations} raster/compute/media shader permutations compiled and linked')
    finally:
        SDL.SDL_GL_DeleteContext(context)
        SDL.SDL_DestroyWindow(window)
        SDL.SDL_Quit()


if __name__ == '__main__':
    main()
