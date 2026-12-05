#!/usr/bin/env python3
"""r_g2DualQuat: Ghoul2 dual quaternion skinning, CPU packing + GPU blend.

  1. R_G2BoneToDualQuat / R_G2BlendDualQuat (tr_ghoul2.cpp), built from the
     production source into a DLL: one bone reproduces its matrix (rotation,
     translation, non-uniform scale, mirror), q and -q blend the same, and a
     160 degree twist split 50/50 stays rigid where the linear blend collapses.
  2. G2_DualQuatMatrix (GLSL header text in tr_glsl.cpp) on the GPU against
     the CPU blend for random 4 bone vertices.
  3. Every skinned production program compiles and links with and without
     USE_G2_DUAL_QUAT.

NVIDIA: set SHIM_MCCOMPAT=0x800000001 before running.
"""
import ctypes as C
import json
import os
import re
import subprocess
import sys
import tempfile

import numpy as np

from lightrecon_regression import ROOT, read, stage, common_header, cpp_path
from test_watersurface_gl import context, compile_program, gl, U, I, F, P, tex2d, fbo, read_color, uloc

FAILS = []


def check(name, ok, detail=''):
    print(('PASS ' if ok else 'FAIL ') + name + (': ' + detail if detail else ''), flush=True)
    if not ok:
        FAILS.append(name)


# ------------------------------------------------------------------ CPU side
def build_cpu():
    text = read('shared/rd-rend2/tr_ghoul2.cpp')
    start = text.index('void R_G2BoneToDualQuat(')
    end = text.index('int RB_GetBoneUboOffset(')
    src = '#include <math.h>\nextern "C" {\n__declspec(dllexport) ' + text[start:end].replace(
        'void R_G2BlendDualQuat(', '__declspec(dllexport) void R_G2BlendDualQuat(') + '\n}\n'
    tmp = tempfile.mkdtemp(prefix='g2dq_')
    cpp = os.path.join(tmp, 'dq.cpp')
    dll = os.path.join(tmp, 'dq.dll')
    open(cpp, 'w').write(src)
    gxx = cpp_path().replace('gcc.exe', 'g++.exe')
    env = dict(os.environ, PATH=os.path.dirname(gxx) + os.pathsep + os.environ.get('PATH', ''))
    subprocess.run([gxx, '-O2', '-shared', '-static', '-o', dll, cpp], check=True, env=env)
    lib = C.CDLL(dll)
    FP = C.POINTER(C.c_float)
    lib.R_G2BoneToDualQuat.argtypes = [FP, FP]
    lib.R_G2BlendDualQuat.argtypes = [C.POINTER(FP), FP, FP]
    return lib


def fptr(a):
    return a.ctypes.data_as(C.POINTER(C.c_float))


def to_slot(lib, m):
    m = np.ascontiguousarray(m, np.float32).ravel()
    out = np.zeros(12, np.float32)
    lib.R_G2BoneToDualQuat(fptr(m), fptr(out))
    return out


def blend(lib, slots, weights):
    keep = [np.ascontiguousarray(s, np.float32) for s in slots]
    arr = (C.POINTER(C.c_float) * 4)(*[fptr(s) for s in keep])
    w = np.ascontiguousarray(weights, np.float32)
    out = np.zeros(12, np.float32)
    lib.R_G2BlendDualQuat(arr, fptr(w), fptr(out))
    return out.reshape(3, 4)


def quat_matrix(q):
    x, y, z, w = q / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def bone(rng, scale=True, mirror=False):
    r = quat_matrix(rng.normal(size=4))
    s = rng.uniform(0.6, 1.6, 3) if scale else np.ones(3)
    if mirror:
        s[rng.integers(3)] *= -1
    m = np.zeros((3, 4))
    m[:, :3] = r * s
    m[:, 3] = rng.uniform(-60, 60, 3)
    return m


def cpu_tests(lib):
    rng = np.random.default_rng(7)
    worst = 0.0
    for case in range(400):
        m = bone(rng, scale=case % 2 == 0, mirror=case % 7 == 0)
        slot = to_slot(lib, m)
        worst = max(worst, np.max(np.abs(blend(lib, [slot] * 4, [1, 0, 0, 0]) - m)))
        worst = max(worst, np.max(np.abs(blend(lib, [slot] * 4, [.25] * 4) - m)))
    check('single bone reproduces its matrix (rotation, translation, scale, mirror)', worst < 2e-4, 'max %.2e' % worst)

    m0, m1 = bone(rng, False), bone(rng, False)
    s0, s1 = to_slot(lib, m0), to_slot(lib, m1)
    neg = s1.copy()
    neg[:8] = -neg[:8]
    d = np.max(np.abs(blend(lib, [s0, s1, s0, s0], [.6, .4, 0, 0]) - blend(lib, [s0, neg, s0, s0], [.6, .4, 0, 0])))
    check('q and -q blend the same (antipodal alignment)', d < 1e-5, '%.2e' % d)

    # forearm twist: two bones about x, +-80 degrees, weights 50/50
    def twist(a):
        c, s = np.cos(a), np.sin(a)
        m = np.zeros((3, 4))
        m[:, :3] = [[1, 0, 0], [0, c, -s], [0, s, c]]
        return m
    a, b = twist(np.radians(80)), twist(np.radians(-80))
    dq = blend(lib, [to_slot(lib, a), to_slot(lib, b), to_slot(lib, a), to_slot(lib, a)], [.5, .5, 0, 0])
    lbs = .5 * a + .5 * b
    det_dq = np.linalg.det(dq[:, :3])
    det_lbs = np.linalg.det(lbs[:, :3])
    check('160 degree twist stays rigid with dual quaternions', abs(det_dq - 1) < 1e-4 and det_lbs < .1,
          'det dq %.4f, linear %.4f' % (det_dq, det_lbs))
    return rng


# ------------------------------------------------------------------ GPU side
def dq_header():
    text = read('shared/rd-rend2/tr_glsl.cpp')
    m = re.search(r'GLSL_HeaderCat\(dest, size,\s*("#define USE_G2_DUAL_QUAT.*?"\}\\n")\);', text, re.S)
    assert m, 'r_g2DualQuat header text not found in tr_glsl.cpp'
    return ''.join(json.loads('"' + s + '"') for s in re.findall(r'"((?:\\.|[^"\\])*)"', m[1]))


N, K = 64, 8


def gpu_blend_test(lib, rng, header):
    vs = ('#version 150 core\n' + header +
          'uniform vec4 u_Slots[%d];\nuniform uvec4 u_Index[%d];\nuniform vec4 u_Weight[%d];\nuniform vec3 u_Point[%d];\n'
          'flat out vec3 var_Skinned;\n'
          'mat3x4 Slot(uint i) { return mat3x4(u_Slots[i * 3u], u_Slots[i * 3u + 1u], u_Slots[i * 3u + 2u]); }\n'
          'void main() {\n'
          '\tuvec4 b = u_Index[gl_VertexID];\n'
          '\tmat4x3 m = G2_DualQuatMatrix(Slot(b.x), Slot(b.y), Slot(b.z), Slot(b.w), u_Weight[gl_VertexID]);\n'
          '\tvar_Skinned = m * vec4(u_Point[gl_VertexID], 1.0);\n'
          '\tgl_Position = vec4((float(gl_VertexID) + 0.5) * %f - 1.0, 0.0, 0.0, 1.0);\n'
          '\tgl_PointSize = 1.0;\n}\n') % (K * 3, N, N, N, 2.0 / N)
    fs = '#version 150 core\nflat in vec3 var_Skinned;\nout vec4 out_Color;\nvoid main() { out_Color = vec4(var_Skinned, 1.0); }\n'
    prog = compile_program([(0x8B31, vs), (0x8B30, fs)], 'dq blend', outputs=('out_Color',))
    mats = [bone(rng, scale=i % 3 != 0) for i in range(K)]
    slots = np.array([to_slot(lib, m) for m in mats], np.float32)
    idx = rng.integers(0, K, (N, 4)).astype(np.uint32)
    w = rng.dirichlet([1, 1, 1, 1], N).astype(np.float32)
    w[::5, 2:] = 0  # 2 bone vertices
    w[::5] /= w[::5].sum(1, keepdims=True)
    pts = rng.uniform(-20, 20, (N, 3)).astype(np.float32)
    ref = np.array([blend(lib, [slots[j] for j in idx[v]], w[v]) @ np.append(pts[v], 1.0) for v in range(N)])

    gl('glUseProgram', None, U)(prog)
    gl('glUniform4fv', None, I, I, P)(uloc(prog, 'u_Slots'), K * 3, fptr(slots))
    gl('glUniform4uiv', None, I, I, P)(uloc(prog, 'u_Index'), N, idx.ctypes.data_as(P))
    gl('glUniform4fv', None, I, I, P)(uloc(prog, 'u_Weight'), N, fptr(w))
    gl('glUniform3fv', None, I, I, P)(uloc(prog, 'u_Point'), N, fptr(pts))
    target = tex2d(N, 1)
    fb = fbo([target])
    vao = U()
    gl('glGenVertexArrays', None, I, P)(1, C.byref(vao))
    gl('glBindVertexArray', None, U)(vao)
    gl('glViewport', None, I, I, I, I)(0, 0, N, 1)
    gl('glClearColor', None, F, F, F, F)(0, 0, 0, 0)
    gl('glClear', None, U)(0x4000)
    gl('glDrawArrays', None, U, I, I)(0x0000, 0, N)
    got = np.asarray(read_color(fb, N, 1)).reshape(N, -1)[:, :3]
    err = float(np.max(np.abs(got - ref)))
    check('GLSL G2_DualQuatMatrix matches the CPU blend (%d random 4 bone vertices)' % N, err < 2e-3, 'max %.2e' % err)

    # r_g2DualQuatCompare 2: same program, r_g2SkinLinear 1, slots = matrices
    rows = np.array([np.asarray(m, np.float32).ravel() for m in mats], np.float32)
    lbs = np.array([sum(w[v][k] * np.asarray(mats[idx[v][k]]) for k in range(4)) @ np.append(pts[v], 1.0)
                    for v in range(N)])
    gl('glUseProgram', None, U)(prog)
    gl('glUniform4fv', None, I, I, P)(uloc(prog, 'u_Slots'), K * 3, fptr(rows))
    gl('glUniform1i', None, I, I)(uloc(prog, 'r_g2SkinLinear'), 1)
    gl('glBindFramebuffer', None, U, U)(0x8D40, fb)
    gl('glClear', None, U)(0x4000)
    gl('glDrawArrays', None, U, I, I)(0x0000, 0, N)
    got = np.asarray(read_color(fb, N, 1)).reshape(N, -1)[:, :3]
    err = float(np.max(np.abs(got - lbs)))
    check('r_g2SkinLinear 1 is the linear blend of the matrices (live compare)', err < 2e-3, 'max %.2e' % err)


def compile_production(header):
    programs = [
        ('lightall', ['USE_LIGHT', 'USE_LIGHT_VECTOR', 'USE_NORMALMAP', 'PER_PIXEL_LIGHTING', 'USE_PHYSICAL_PBR']),
        ('generic', []), ('fogpass', ['USE_DEFORM_VERTEXES']), ('refraction', []),
        ('velocity', []), ('velocity', ['USE_DEPTH_ONLY']), ('shadowvolume', []),
    ]
    for name, extra in programs:
        for dual in (False, True):
            defines = ['USE_SKELETAL_ANIMATION'] + extra
            h = common_header(defines)
            vh = h + (header if dual else '')
            vertex_lib = stage('leaf_flutter', 'Vertex') + stage('plant_skin', 'Vertex') \
                if name in ('lightall', 'generic', 'fogpass', 'velocity') else ''
            fragment_lib = stage('pbr_common', 'Fragment') if name == 'lightall' else ''
            src = [(0x8B31, vh + vertex_lib + stage(name, 'Vertex'))]
            if '/*[Geometry]*/' in read('shared/rd-rend2/glsl/%s.glsl' % name):
                src.append((0x8DD9, h + stage(name, 'Geometry')))
            src.append((0x8B30, h + fragment_lib + stage(name, 'Fragment')))
            label = '%s %s%s' % (name, ' '.join(extra), ' dual quat' if dual else '')
            try:
                compile_program(src, label)
                check('compile/link ' + label, True)
            except AssertionError as e:
                check('compile/link ' + label, False, str(e)[:1500])


def main():
    lib = build_cpu()
    rng = cpu_tests(lib)
    header = dq_header()
    window, ctx = context(b'r_g2DualQuat')
    print('driver:', gl('glGetString', C.c_char_p, U)(0x1F01).decode(), flush=True)
    gpu_blend_test(lib, rng, header)
    compile_production(header)
    print('FAILED: %d' % len(FAILS) if FAILS else 'ALL PASS')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
