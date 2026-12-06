#!/usr/bin/env python3
"""r_g2DualQuat: Ghoul2 dual quaternion skinning, CPU packing + GPU blend.

  1. R_G2BoneToDualQuat / R_G2BlendDualQuat (tr_ghoul2.cpp), built from the
     production source into a DLL: one bone reproduces its matrix (rotation,
     translation, non-uniform scale, mirror), q and -q blend the same, and a
     160 degree twist split 50/50 stays rigid where the linear blend collapses.
  2. G2_DualQuatMatrix (GLSL header text in tr_glsl.cpp) on the GPU against
     the CPU blend for random 4 bone vertices.
  3. Every skinned production program compiles and links with and without
     USE_G2_DUAL_QUAT, and with USE_G2_ROTATION_CENTERS (r_g2DualQuat 2).
  4. r_g2DualQuat 2, optimized centers of rotation: R_G2BoneToRotationSlot /
     R_G2BlendRotationCenter / R_G2ComputeRotationCenters on the CPU (one
     bone exact for any center, center = vertex gives the linear blend, a
     bent cylinder: centers on the joint axis, no collapse, no outward bulge
     past dual quaternions), and the GLSL blend with attr_G2Center against it.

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
    body = text[start:end].replace('\r\n', '\n')
    for name in ('R_G2BlendDualQuat', 'R_G2BoneToRotationSlot', 'R_G2BlendRotationCenter'):
        body = body.replace('\nvoid %s(' % name, '\n__declspec(dllexport) void %s(' % name)
    body = body.replace('\nint R_G2ComputeRotationCenters(', '\n__declspec(dllexport) int R_G2ComputeRotationCenters(')
    src = ('#include <math.h>\n#include <vector>\n#include <algorithm>\n#include <utility>\n'
           'extern "C" {\n__declspec(dllexport) ' + body + '\n}\n')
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
    lib.R_G2BoneToRotationSlot.argtypes = [FP, FP]
    lib.R_G2BlendRotationCenter.argtypes = [C.POINTER(FP), FP, FP, FP]
    BP = C.POINTER(C.c_ubyte)
    lib.R_G2ComputeRotationCenters.argtypes = [C.c_int, FP, BP, BP, C.c_int, C.POINTER(C.c_int), FP, C.c_void_p]
    lib.R_G2ComputeRotationCenters.restype = C.c_int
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


def to_rot_slot(lib, m):
    m = np.ascontiguousarray(m, np.float32).ravel()
    out = np.zeros(12, np.float32)
    lib.R_G2BoneToRotationSlot(fptr(m), fptr(out))
    return out


def blend_center(lib, slots, weights, center):
    keep = [np.ascontiguousarray(s, np.float32) for s in slots]
    arr = (C.POINTER(C.c_float) * 4)(*[fptr(s) for s in keep])
    w = np.ascontiguousarray(weights, np.float32)
    c = np.ascontiguousarray(center, np.float32)
    out = np.zeros(12, np.float32)
    lib.R_G2BlendRotationCenter(arr, fptr(w), fptr(c), fptr(out))
    return out.reshape(3, 4)


def compute_centers(lib, xyz, bones, weights, tris):
    xyz = np.ascontiguousarray(xyz, np.float32)
    bones = np.ascontiguousarray(bones, np.uint8)
    weights = np.ascontiguousarray(weights, np.uint8)
    tris = np.ascontiguousarray(tris, np.int32)
    out = np.zeros_like(xyz)
    BP = C.POINTER(C.c_ubyte)
    sets = lib.R_G2ComputeRotationCenters(len(xyz), fptr(xyz), bones.ctypes.data_as(BP), weights.ctypes.data_as(BP),
                                          len(tris), tris.ctypes.data_as(C.POINTER(C.c_int)), fptr(out), None)
    return out, sets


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


def rot_z(a, origin=(0, 0, 0)):
    c, s = np.cos(a), np.sin(a)
    m = np.zeros((3, 4))
    m[:, :3] = [[c, -s, 0], [s, c, 0], [0, 0, 1]]
    m[:, 3] = np.asarray(origin) - m[:, :3] @ np.asarray(origin)
    return m


def cylinder(radius=6.0, around=16, half=30.0, step=1.5, fade=6.0, joint=(0.0, 0.0, 0.0)):
    """a limb along x through the joint, bone 3 before it, bone 9 after it,
    weights fading over +-fade (quantized like the vertex buffer)"""
    xs = np.arange(-half, half + 1e-3, step)
    xyz, bones, weights = [], [], []
    for x in xs:
        w1 = int(round(np.clip(x / (2 * fade) + 0.5, 0, 1) * 255))
        for k in range(around):
            a = 2 * np.pi * k / around
            xyz.append([x + joint[0], radius * np.cos(a) + joint[1], radius * np.sin(a) + joint[2]])
            bones.append([3, 9, 0, 0])
            weights.append([255 - w1, w1, 0, 0])
    tris = []
    for i in range(len(xs) - 1):
        for k in range(around):
            a, b = i * around + k, i * around + (k + 1) % around
            tris += [(a, b, a + around), (b, b + around, a + around)]
    return np.array(xyz), np.array(bones), np.array(weights), np.array(tris), xs


def rotation_center_tests(lib):
    rng = np.random.default_rng(11)
    worst = 0.0
    for case in range(300):
        m = bone(rng, scale=case % 2 == 0, mirror=case % 7 == 0)
        slot = to_rot_slot(lib, m)
        c = rng.uniform(-40, 40, 3)
        worst = max(worst, np.max(np.abs(blend_center(lib, [slot] * 4, [1, 0, 0, 0], c) - m)))
        worst = max(worst, np.max(np.abs(blend_center(lib, [slot] * 4, [.25] * 4, c) - m)))
    check('rotation centers: one bone reproduces its matrix for any center', worst < 5e-4, 'max %.2e' % worst)

    worst = 0.0
    for case in range(200):
        mats = [bone(rng, scale=False) for _ in range(4)]
        w = rng.dirichlet([1, 1, 1, 1])
        p = rng.uniform(-20, 20, 3)
        got = blend_center(lib, [to_rot_slot(lib, m) for m in mats], w, p) @ np.append(p, 1)
        lbs = sum(w[k] * mats[k] for k in range(4)) @ np.append(p, 1)
        worst = max(worst, np.max(np.abs(got - lbs)))
    check('rotation centers: center = vertex gives the linear blend', worst < 2e-3, 'max %.2e' % worst)

    m0, m1 = bone(rng, False), bone(rng, False)
    s0, s1 = to_rot_slot(lib, m0), to_rot_slot(lib, m1)
    neg = s1.copy()
    neg[:4] = -neg[:4]
    c = rng.uniform(-10, 10, 3)
    d = np.max(np.abs(blend_center(lib, [s0, s1, s0, s0], [.6, .4, 0, 0], c) -
                      blend_center(lib, [s0, neg, s0, s0], [.6, .4, 0, 0], c)))
    check('rotation centers: q and -q blend the same', d < 1e-4, '%.2e' % d)

    # a limb bent 120 degrees about z at a joint off the origin
    joint = np.array([12.0, -5.0, 3.0])
    fade = 15.0   # a wide blend, where dual quaternions bulge
    xyz, bones, weights, tris, xs = cylinder(joint=joint, fade=fade)
    import time
    t0 = time.perf_counter()
    centers, sets = compute_centers(lib, xyz, bones, weights, tris)
    ms = (time.perf_counter() - t0) * 1000
    ring = len(xs) // 2 * 16          # the ring at the joint, weights 50/50
    rc = centers[ring:ring + 16]
    off_axis = np.max(np.hypot(rc[:, 0] - joint[0], rc[:, 1] - joint[1]))
    check('rotation centers: the joint ring\'s centers lie on the joint axis', off_axis < 0.1,
          '%.3f units off; %d weight sets, %.2f ms' % (off_axis, sets, ms))
    single = (weights[:, 0] == 0) | (weights[:, 1] == 0)
    check('rotation centers: one bone vertices keep their own position',
          np.max(np.abs(centers[single] - xyz[single])) < 1e-4)

    a = np.radians(120)
    mats = {3: np.hstack([np.eye(3), np.zeros((3, 1))]), 9: rot_z(a, joint)}
    rot_slots = {k: to_rot_slot(lib, m) for k, m in mats.items()}
    dq_slots = {k: to_slot(lib, m) for k, m in mats.items()}

    def skin(mode):
        out = []
        for v in range(len(xyz)):
            ws = weights[v] / 255.0
            b0, b1 = bones[v][0], bones[v][1]
            if mode == 'lbs':
                m = ws[0] * mats[b0] + ws[1] * mats[b1]
            elif mode == 'dq':
                m = blend(lib, [dq_slots[b0], dq_slots[b1], dq_slots[3], dq_slots[3]], [ws[0], ws[1], 0, 0])
            else:
                m = blend_center(lib, [rot_slots[b0], rot_slots[b1], rot_slots[3], rot_slots[3]],
                                 [ws[0], ws[1], 0, 0], centers[v])
            out.append(m @ np.append(xyz[v], 1))
        return np.array(out)
    radius, bulge, skinned = {}, {}, {}
    for mode in ('lbs', 'dq', 'cor'):
        p = skin(mode)
        r = p[ring:ring + 16] - joint
        radius[mode] = float(np.mean(np.linalg.norm(r, axis=1)))
        # the outer line of the bend (bind pose y = -radius, the bend turns
        # toward +y): its area out past the joint, against the
        # rigid pieces' straight lines (summed distance from the joint)
        outer = p[8::16] - joint
        bulge[mode] = float(np.sum(np.hypot(outer[:, 0], outer[:, 1])[np.abs(xs) <= fade]))
        skinned[mode] = p
    check('rotation centers: the bent joint keeps its volume (ring radius 6)',
          abs(radius['cor'] - 6.0) < 0.3 and radius['lbs'] < 5.0,
          'ring radius linear %.2f, dual quat %.2f, centers %.2f' % (radius['lbs'], radius['dq'], radius['cor']))
    check('rotation centers: no outward bulge past dual quaternions',
          bulge['cor'] < bulge['dq'] and radius['cor'] > radius['lbs'],
          'outer line distance from the joint, summed: linear %.1f, dual quat %.1f, centers %.1f; centers move up to %.2f from dual quat'
          % (bulge['lbs'], bulge['dq'], bulge['cor'], np.max(np.linalg.norm(skinned['cor'] - skinned['dq'], axis=1))))


# ------------------------------------------------------------------ GPU side
def header_text(centers):
    """the r_g2DualQuat 1 (dual quaternion) or 2 (rotation centers) header"""
    text = read('shared/rd-rend2/tr_glsl.cpp')
    for m in re.finditer(r'GLSL_HeaderCat\(dest, size,\s*("#define USE_G2_DUAL_QUAT.*?"\}\\n")\);', text, re.S):
        h = ''.join(json.loads('"' + s + '"') for s in re.findall(r'"((?:\\.|[^"\\])*)"', m[1]))
        if ('USE_G2_ROTATION_CENTERS' in h) == centers:
            return h
    raise AssertionError('r_g2DualQuat header text not found in tr_glsl.cpp')


def dq_header():
    return header_text(False)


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


def gpu_center_test(lib, rng, header):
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
    prog = compile_program([(0x8B31, vs), (0x8B30, fs)], 'rotation center blend', attributes=('attr_G2Center',),
                           outputs=('out_Color',))
    mats = [bone(rng, scale=i % 3 != 0, mirror=i == 5) for i in range(K)]
    slots = np.array([to_rot_slot(lib, m) for m in mats], np.float32)
    idx = rng.integers(0, K, (N, 4)).astype(np.uint32)
    w = rng.dirichlet([1, 1, 1, 1], N).astype(np.float32)
    w[::5, 2:] = 0
    w[::5] /= w[::5].sum(1, keepdims=True)
    pts = rng.uniform(-20, 20, (N, 3)).astype(np.float32)
    cen = (pts + rng.uniform(-8, 8, (N, 3))).astype(np.float32)
    ref = np.array([blend_center(lib, [slots[j] for j in idx[v]], w[v], cen[v]) @ np.append(pts[v], 1.0)
                    for v in range(N)])

    vao = U()
    gl('glGenVertexArrays', None, I, P)(1, C.byref(vao))
    gl('glBindVertexArray', None, U)(vao)
    buf = U()
    gl('glGenBuffers', None, I, P)(1, C.byref(buf))
    gl('glBindBuffer', None, U, U)(0x8892, buf)
    gl('glBufferData', None, U, C.c_ssize_t, P, U)(0x8892, cen.nbytes, cen.ctypes.data_as(P), 0x88E4)
    gl('glEnableVertexAttribArray', None, U)(0)
    gl('glVertexAttribPointer', None, U, I, U, C.c_ubyte, I, P)(0, 3, 0x1406, 0, 0, None)
    gl('glUseProgram', None, U)(prog)
    gl('glUniform4fv', None, I, I, P)(uloc(prog, 'u_Slots'), K * 3, fptr(slots))
    gl('glUniform4uiv', None, I, I, P)(uloc(prog, 'u_Index'), N, idx.ctypes.data_as(P))
    gl('glUniform4fv', None, I, I, P)(uloc(prog, 'u_Weight'), N, fptr(w))
    gl('glUniform3fv', None, I, I, P)(uloc(prog, 'u_Point'), N, fptr(pts))
    target = tex2d(N, 1)
    fb = fbo([target])
    gl('glViewport', None, I, I, I, I)(0, 0, N, 1)
    gl('glClearColor', None, F, F, F, F)(0, 0, 0, 0)
    gl('glClear', None, U)(0x4000)
    gl('glDrawArrays', None, U, I, I)(0x0000, 0, N)
    got = np.asarray(read_color(fb, N, 1)).reshape(N, -1)[:, :3]
    err = float(np.max(np.abs(got - ref)))
    check('GLSL rotation center blend (attr_G2Center) matches the CPU (%d random 4 bone vertices)' % N, err < 3e-3,
          'max %.2e' % err)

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
    check('rotation centers header: r_g2SkinLinear 1 is the linear blend (live compare)', err < 2e-3, 'max %.2e' % err)
    gl('glDisableVertexAttribArray', None, U)(0)


def compile_production(headers):
    programs = [
        ('lightall', ['USE_LIGHT', 'USE_LIGHT_VECTOR', 'USE_NORMALMAP', 'PER_PIXEL_LIGHTING', 'USE_PHYSICAL_PBR']),
        ('generic', []), ('fogpass', ['USE_DEFORM_VERTEXES']), ('refraction', []),
        ('velocity', []), ('velocity', ['USE_DEPTH_ONLY']), ('shadowvolume', []),
    ]
    for name, extra in programs:
        for variant, header in headers:
            defines = ['USE_SKELETAL_ANIMATION'] + extra
            h = common_header(defines)
            vh = h + header
            vertex_lib = stage('leaf_flutter', 'Vertex') + stage('plant_skin', 'Vertex') \
                if name in ('lightall', 'generic', 'fogpass', 'velocity') else ''
            fragment_lib = stage('pbr_common', 'Fragment') if name == 'lightall' else ''
            src = [(0x8B31, vh + vertex_lib + stage(name, 'Vertex'))]
            if '/*[Geometry]*/' in read('shared/rd-rend2/glsl/%s.glsl' % name):
                src.append((0x8DD9, h + stage(name, 'Geometry')))
            src.append((0x8B30, h + fragment_lib + stage(name, 'Fragment')))
            label = '%s %s%s' % (name, ' '.join(extra), variant)
            try:
                compile_program(src, label)
                check('compile/link ' + label, True)
            except AssertionError as e:
                check('compile/link ' + label, False, str(e)[:1500])


def main():
    lib = build_cpu()
    rng = cpu_tests(lib)
    rotation_center_tests(lib)
    header = dq_header()
    center_header = header_text(True)
    window, ctx = context(b'r_g2DualQuat')
    print('driver:', gl('glGetString', C.c_char_p, U)(0x1F01).decode(), flush=True)
    gpu_blend_test(lib, rng, header)
    gpu_center_test(lib, rng, center_header)
    compile_production([('', ''), (' dual quat', header), (' rotation centers', center_header)])
    print('FAILED: %d' % len(FAILS) if FAILS else 'ALL PASS')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
