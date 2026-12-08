"""Real-driver SH receiver shader and std140 regression; no game or NumPy required."""
import ctypes as C
import json
from lightrecon_regression import BASELINE, sources, stage
from test_liquids_gl import context, close_context
from test_volumetric_compute import gl, U, I, F, P

def compile_program(stages):
    program = gl('glCreateProgram', U)()
    shaders = []
    for (kind, source) in stages:
        shader = gl('glCreateShader', U, U)(kind)
        raw = source.encode()
        ptr = C.c_char_p(raw)
        gl('glShaderSource', None, U, I, C.POINTER(C.c_char_p), P)(shader, 1, C.byref(ptr), None)
        gl('glCompileShader', None, U)(shader)
        ok = I()
        gl('glGetShaderiv', None, U, U, P)(shader, 35713, C.byref(ok))
        if not ok.value:
            log = C.create_string_buffer(32768)
            gl('glGetShaderInfoLog', None, U, I, P, P)(shader, len(log), None, log)
            raise AssertionError(log.value.decode())
        gl('glAttachShader', None, U, U)(program, shader)
        shaders.append(shader)
    for (i, name) in enumerate(['out_Color', 'out_Glow', 'out_SSRNormal', 'out_SSRSpecular']):
        gl('glBindFragDataLocation', None, U, U, C.c_char_p)(program, i, name.encode())
    gl('glLinkProgram', None, U)(program)
    ok = I()
    gl('glGetProgramiv', None, U, U, P)(program, 35714, C.byref(ok))
    if not ok.value:
        log = C.create_string_buffer(32768)
        gl('glGetProgramInfoLog', None, U, I, P, P)(program, len(log), None, log)
        raise AssertionError(log.value.decode())
    for shader in shaders:
        gl('glDeleteShader', None, U)(shader)
    return program

def variants():
    cases = [c for c in json.loads((BASELINE / 'matrix.json').read_text()) if c['program'] == 'lightall']
    cases += [dict(name='md3-instance-fast', program='lightall', defines=['USE_LIGHT', 'USE_LIGHT_VECTOR', 'USE_FAST_LIGHT', 'USE_MD3_INSTANCING']), dict(name='md3-instance-pixel', program='lightall', defines=['USE_LIGHT', 'USE_LIGHT_VECTOR', 'USE_NORMALMAP', 'USE_SPECULARMAP', 'USE_MD3_INSTANCING']), dict(name='c04-with-l1-grid', program='lightall', defines=['USE_LIGHT', 'USE_LIGHT_VECTOR', 'USE_NORMALMAP', 'USE_SPECULARMAP', 'USE_ENTITY_GRID', 'USE_ENTITY_GPU_GRID', 'USE_ENTITY_GRID_L1', 'USE_RECON_ENTITY_IRRADIANCE', 'ENTITY_GRID_LDR_RANGE 4.0'])]
    types = dict(vertex=35633, fragment=35632)
    for c in cases:
        c = dict(c, defines=c['defines'] + ['USE_EMITTER_PROBES'])
        text = sources(c)
        if 'USE_MD3_INSTANCING' in c['defines']:
            for name in text:
                lib = stage('md3_instance', 'Vertex' if name == 'vertex' else 'Fragment')
                header_end = text[name].index('#define USE_EMITTER_PROBES') + len('#define USE_EMITTER_PROBES')
                header_end = text[name].index('\n', header_end) + 1
                text[name] = text[name][:header_end] + lib + text[name][header_end:]
        p = compile_program([(types[k], v) for (k, v) in text.items()])
        block = b'Md3Instances' if 'USE_MD3_INSTANCING' in c['defines'] else b'Entity'
        idx = gl('glGetUniformBlockIndex', U, U, C.c_char_p)(p, block)
        size = I()
        gl('glGetActiveUniformBlockiv', None, U, U, U, P)(p, idx, 35392, C.byref(size))
        expected = 496 * 32 if block == b'Md3Instances' else 496
        assert size.value == expected, (c['name'], size.value, expected)
        gl('glDeleteProgram', None, U)(p)
        print('PASS', c['name'], size.value, flush=True)
    return len(cases)

def evaluate():
    text = stage('lightall', 'Fragment')
    start = text.index('vec3 MaterialEmitterLight(')
    end = text.index('\n#endif', start)
    helper = text[start:end]
    src = '#version 430 core\nlayout(local_size_x=1) in;\nlayout(std140,binding=0) uniform Probes {vec4 u_EmitterSH[9];vec4 u_EmitterProbeParams;};\nlayout(std430,binding=0) buffer Results {vec4 value;};\nuniform vec4 u_Test;\n' + helper + '\nvoid main(){value=vec4(MaterialEmitterLight(u_Test.xyz,u_Test.w),1);}'
    p = compile_program([(37305, src)])
    gl('glUseProgram', None, U)(p)
    buffers = (U * 2)()
    gl('glGenBuffers', None, I, P)(2, buffers)
    data = [0.0] * 40
    for (probe, base) in enumerate([0.2, 0.4, 0.8]):
        for (c, scale) in enumerate([1, 0.5, 0.25]):
            data[(probe * 3 + c) * 4] = base * 0.5 * scale
            data[(probe * 3 + c) * 4 + 3] = base * scale
    data[36:40] = [0, 0.1, 1, 0]
    gl('glBindBuffer', None, U, U)(35345, buffers[0])
    gl('glBufferData', None, U, C.c_ssize_t, P, U)(35345, 160, (F * 40)(*data), 35048)
    gl('glBindBufferBase', None, U, U, U)(35345, 0, buffers[0])
    gl('glBindBuffer', None, U, U)(37074, buffers[1])
    gl('glBufferData', None, U, C.c_ssize_t, P, U)(37074, 16, None, 35048)
    gl('glBindBufferBase', None, U, U, U)(37074, 0, buffers[1])
    loc = gl('glGetUniformLocation', I, U, C.c_char_p)(p, b'u_Test')
    checks = 0
    for (normal, z, expected) in [(1, -10, 0.3), (1, 0, 0.6), (1, 10, 1.2), (1, 5, 0.9), (-1, 0, 0.2)]:
        gl('glUniform4f', None, I, F, F, F, F)(loc, normal, 0, 0, z)
        gl('glDispatchCompute', None, U, U, U)(1, 1, 1)
        gl('glMemoryBarrier', None, U)(4294967295)
        result = (F * 4)()
        gl('glBindBuffer', None, U, U)(37074, buffers[1])
        gl('glGetBufferSubData', None, U, C.c_ssize_t, C.c_ssize_t, P)(37074, 0, 16, result)
        for (c, scale) in enumerate([1, 0.5, 0.25]):
            assert abs(result[c] - expected * scale) < 1e-05, (normal, z, list(result), expected)
        checks += 1
    gl('glBindBuffer', None, U, U)(35345, buffers[0])
    gl('glBufferSubData', None, U, C.c_ssize_t, C.c_ssize_t, P)(35345, 152, 4, (F * 1)(0))
    gl('glDispatchCompute', None, U, U, U)(1, 1, 1)
    gl('glMemoryBarrier', None, U)(4294967295)
    result = (F * 4)()
    gl('glBindBuffer', None, U, U)(37074, buffers[1])
    gl('glGetBufferSubData', None, U, C.c_ssize_t, C.c_ssize_t, P)(37074, 0, 16, result)
    assert list(result)[:3] == [0, 0, 0]
    checks += 1
    gl('glDeleteBuffers', None, I, P)(2, buffers)
    gl('glDeleteProgram', None, U)(p)
    return checks

def fog_shadow():
    from test_volumetric_compute import program, uniform_buffer, SAMPLERS
    from test_volumetric_area_lights import PROBE
    import math
    shader = program('volumetric_inject', True, False, False, probe=PROBE)
    gl('glUseProgram', None, U)(shader)
    buffers = [uniform_buffer(shader, 'VolumetricFog', {'u_FroxelShadowParams': [0, 128, 1, 0]}, 0), uniform_buffer(shader, 'Lights', {}, 1)]
    textures = []
    for (unit, name) in enumerate(SAMPLERS):
        gl('glUniform1i', None, I, I)(gl('glGetUniformLocation', I, U, C.c_char_p)(shader, name.encode()), unit)
    for (name, fmt, data) in [('u_FPlusGridMap', 33334, (U * 1)(0)), ('u_FPlusLights', 34836, (F * 20)(0, 0, 0, 100, 2, 1, 0.5, 0, 1, 0, 0, 2, 0, 1, 0, -3000, 1, 0, -1, 105))]:
        (buf, tex) = (U(), U())
        gl('glGenBuffers', None, I, P)(1, C.byref(buf))
        buffers.append(buf)
        gl('glBindBuffer', None, U, U)(35882, buf)
        gl('glBufferData', None, U, C.c_ssize_t, P, U)(35882, C.sizeof(data), data, 35044)
        gl('glGenTextures', None, I, P)(1, C.byref(tex))
        textures.append(tex)
        gl('glActiveTexture', None, U)(33984 + SAMPLERS.index(name))
        gl('glBindTexture', None, U, U)(35882, tex)
        gl('glTexBuffer', None, U, U, U)(35882, fmt, buf)
    depth = U()
    gl('glGenTextures', None, I, P)(1, C.byref(depth))
    textures.append(depth)
    unit = SAMPLERS.index('u_LtcShadowMap')
    gl('glActiveTexture', None, U)(33984 + unit)
    gl('glBindTexture', None, U, U)(35866, depth)
    for (pname, value) in [(10241, 9728), (10240, 9728), (10242, 33071), (10243, 33071), (34892, 34894), (34893, 515)]:
        gl('glTexParameteri', None, U, U, I)(35866, pname, value)
    out = U()
    gl('glGenBuffers', None, I, P)(1, C.byref(out))
    buffers.append(out)
    gl('glBindBuffer', None, U, U)(37074, out)
    gl('glBufferData', None, U, C.c_ssize_t, P, U)(37074, 16, None, 35044)
    gl('glBindBufferBase', None, U, U, U)(37074, 0, out)
    loc = gl('glGetUniformLocation', I, U, C.c_char_p)(shader, b'u_TestPoint')
    gl('glUniform4f', None, I, F, F, F, F)(loc, 0, 0, 3, 1)
    omega = 4 * math.atan(2 / (3 * math.sqrt(14)))
    expected = omega / (4 * math.pi) * (1 - (3 / 100) ** 4) ** 2
    cases = [([1] * 24, 0, 1.0), ([0] * 24, 0, 0.0), ([0] * 6 + [1] * 18, 0, 0.75), ([0] * 24, -1, 1.0)]
    for (depths, slot, fraction) in cases:
        gl('glActiveTexture', None, U)(33984 + unit)
        gl('glBindTexture', None, U, U)(35866, depth)
        gl('glTexImage3D', None, U, I, I, I, I, I, I, U, U, P)(35866, 0, 33190, 1, 1, 24, 0, 6402, 5126, (F * 24)(*depths))
        gl('glBindBuffer', None, U, U)(35882, buffers[3])
        gl('glBufferSubData', None, U, C.c_ssize_t, C.c_ssize_t, P)(35882, 7 * 4, 4, (F * 1)(slot))
        gl('glDispatchCompute', None, U, U, U)(1, 1, 1)
        gl('glMemoryBarrier', None, U)(4294967295)
        gl('glBindBuffer', None, U, U)(37074, out)
        result = (F * 4)()
        gl('glGetBufferSubData', None, U, C.c_ssize_t, C.c_ssize_t, P)(37074, 0, 16, result)
        for (got, color) in zip(result[:3], [2, 1, 0.5]):
            assert abs(got - expected * color * fraction) < 2e-05, (list(result), fraction, expected)
    gl('glDeleteBuffers', None, I, P)(len(buffers), (U * len(buffers))(*[b.value for b in buffers]))
    gl('glDeleteTextures', None, I, P)(len(textures), (U * len(textures))(*[t.value for t in textures]))
    gl('glDeleteProgram', None, U)(shader)
    print('PASS selected fog shadow cubes: lit, blocked, partial area and rejected-source fallback')
    return len(cases)

def main():
    (w, c) = context(b'Emitter receiver probes')
    try:
        count = variants()
        checks = evaluate()
        shadows = fog_shadow()
        print('Emitter GPU:', count, 'production variants;', checks, 'numeric SH checks;', shadows, 'fog-shadow checks passed')
    finally:
        close_context(w, c)
if __name__ == '__main__':
    main()
