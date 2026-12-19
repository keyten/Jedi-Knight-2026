"""Check the smoke shadow compute pass and the lightall lookup on a hidden GL 4.3 context."""
import ctypes as C
import math
import re

from test_volumetric_compute import F, I, P, ROOT, SDL, U, gl, read, texture, uniform4


def compute(body):
    shader = gl('glCreateShader', U, U)(0x91B9)
    source = C.c_char_p(('#version 430 core\n' + body).encode())
    gl('glShaderSource', None, U, I, C.POINTER(C.c_char_p), P)(shader, 1, C.byref(source), None)
    gl('glCompileShader', None, U)(shader)
    program = gl('glCreateProgram', U)()
    gl('glAttachShader', None, U, U)(program, shader)
    gl('glLinkProgram', None, U)(program)
    for obj, kind, status in ((shader, 'Shader', 0x8B81), (program, 'Program', 0x8B82)):
        ok, log = I(), C.create_string_buffer(8192)
        gl(f'glGet{kind}iv', None, U, U, C.POINTER(I))(obj, status, C.byref(ok))
        gl(f'glGet{kind}InfoLog', None, U, I, P, P)(obj, len(log), None, log)
        assert ok.value, log.value.decode()
    gl('glDeleteShader', None, U)(shader)
    return program


def dispatch(program, target, groups):
    gl('glBindImageTexture', None, U, U, I, C.c_ubyte, I, U, U)(0, target, 0, True, 0, 0x88B9, 0x822D)
    gl('glDispatchCompute', None, U, U, U)(groups, groups if groups > 1 else 1, 1)
    gl('glMemoryBarrier', None, U)(0x8 | 0x20)


def check():
    src = ROOT / 'shared/rd-rend2'
    constants = re.findall(r'^#define (MAX_SMOKE_SHADOW_CASTERS|SMOKE_SHADOW_LAYERS) (\d+)',
                           (src / 'tr_local.h').read_text(), re.M)
    defines = ''.join(f'#define {name} {value}\n' for name, value in constants)
    shadow = compute(defines + (src / 'glsl/smoke_shadow.glsl').read_text())
    lightall = (src / 'glsl/lightall.glsl').read_text().split('uniform sampler3D u_SmokeShadowMap;', 1)[1]
    lookup = lightall.split('#endif', 1)[0]
    probe = compute(defines + '''
const mat4 u_SpotShadowVP[1] = mat4[](mat4(
    1, 0, 0, 0,  0, 1, 0, 0,  0, 0, 0, 1,  0, 0, 0, 0));
uniform sampler3D u_SmokeShadowMap;''' + lookup + '''
layout(local_size_x = 6) in;
layout(r16f, binding = 0) writeonly uniform image3D result;

void main()
{
    int x = int(gl_GlobalInvocationID.x);
    const float depths[6] = float[](10, 45, 50, 65, 100, 140);
    float z = depths[x];
    vec3 p = vec3(z / 32.0, z / 32.0, z);
    if (x == 0)
        p = vec3(120, 0, 65); // outside the spotlight projection
    imageStore(result, ivec3(x, 0, 0), vec4(SmokeShadow(p, 0)));
}
''')
    size = 32
    layers = int(dict(constants)['SMOKE_SHADOW_LAYERS'])
    shadow_map = texture(size, size, layers, internal=0x822D)
    for parameter in (0x2800, 0x2801):
        gl('glTexParameteri', None, U, U, I)(0x806F, parameter, 0x2601)
    output = texture(6, 1, 1, internal=0x822D)
    location = gl('glGetUniformLocation', I, U, C.c_char_p)
    use = gl('glUseProgram', None, U)
    depth = gl('glUniform2f', None, I, F, F)
    uniform1 = gl('glUniform1i', None, I, I)
    bind_texture = gl('glBindTexture', None, U, U)

    def samples(casters):
        use(shadow)
        depth(location(shadow, b'u_SmokeShadowDepth'), 44, 60)
        uniform4(shadow, 'u_SmokeShadowRay[0]', 1, 0, 0, 0)
        uniform4(shadow, 'u_SmokeShadowRay[1]', 0, 1, 0, 0)
        uniform4(shadow, 'u_SmokeShadowRay[2]', 0, 0, 1, 0)
        uniform1(location(shadow, b'u_SmokeShadowCount'), len(casters))
        for i, (z, extinction) in enumerate(casters):
            uniform4(shadow, f'u_SmokeShadowCenter[{i}]', z / 32, z / 32, z, extinction)
            uniform4(shadow, f'u_SmokeShadowExtent[{i}]', 1/8, 1/8, 1/8, 0.6)
        dispatch(shadow, shadow_map, size // 8)
        use(probe)
        depth(location(probe, b'u_SmokeShadowDepth'), 44, 60)
        bind_texture(0x806F, shadow_map)
        dispatch(probe, output, 1)
        return read(output, 24)[::4]

    clear = samples([])
    one = samples([(62, 0.15)])
    two = samples([(62, 0.15), (86, 0.15)])
    assert clear == [1.0] * 6, clear
    assert one[:3] == two[:3] == [1.0] * 3, (one, two)
    assert 1 > one[3] == two[3] > one[4] == one[5], (one, two)
    expected = math.exp(-0.15 * 16 * 0.8)
    assert abs(one[5] - expected) < 0.004, (one, expected)
    assert two[4] == two[5] and abs(two[5] - expected ** 2) < 0.004, two
    assert samples([]) == clear  # no smoke from the previous dispatch
    print('PASS: clear, before/inside/behind smoke, overlapping optical depths and projection bounds')


if __name__ == '__main__':
    assert SDL.SDL_Init(32) == 0, SDL.SDL_GetError()
    SDL.SDL_GL_SetAttribute(17, 4)
    SDL.SDL_GL_SetAttribute(18, 3)
    SDL.SDL_GL_SetAttribute(21, 1)
    window = SDL.SDL_CreateWindow(b'Smoke shadow test', 0, 0, 32, 32, 10)
    assert window, SDL.SDL_GetError()
    context = SDL.SDL_GL_CreateContext(window)
    assert context, SDL.SDL_GetError()
    try:
        check()
    finally:
        SDL.SDL_GL_DeleteContext(context)
        SDL.SDL_DestroyWindow(window)
        SDL.SDL_Quit()
