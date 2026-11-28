"""Check GPU phase mixtures against a double-precision CPU reference, hidden GL."""
import ctypes as C
import random

from test_liquids_gl import context, close_context
from test_volumetric_compute import gl, program, U, I, F, P

PROBE = '''
layout(std430, binding = 0) readonly buffer Inputs { vec4 inputs[]; };
layout(std430, binding = 1) writeonly buffer Outputs { vec4 outputs[]; };
uniform int u_Count;
void main()
{
    int index = int(gl_WorkGroupID.x * 64u + gl_LocalInvocationIndex);
    if (index >= u_Count) return;
    FroxelLobes lobes;
    lobes.scatter0 = lobes.scatter1 = lobes.scatter2 = vec4(0.0);
    lobes.weight = lobes.key = vec3(0.0);
    lobes.count = 0; lobes.merged = false;
    for (int j = 0; j < 8; ++j)
    {
        vec4 contribution = inputs[index * 8 + j];
        FroxelAddScattering(lobes, 1.0, contribution.rgb, contribution.a);
    }
    outputs[index * 5] = lobes.scatter0;
    outputs[index * 5 + 1] = lobes.scatter1;
    outputs[index * 5 + 2] = lobes.scatter2;
    outputs[index * 5 + 3] = vec4(lobes.weight, float(lobes.count));
    outputs[index * 5 + 4] = vec4(lobes.key, lobes.merged ? 1.0 : 0.0);
}
'''


def reference(contributions):
    scatter = [[0.0] * 4 for _ in range(3)]
    weight, keys = [0.0] * 3, [0.0] * 3
    count, merged = 0, False
    for red, green, blue, phase in contributions:
        w = .2126 * red + .7152 * green + .0722 * blue
        if w <= 0:
            continue
        matches = [i for i in range(count) if abs(keys[i] - phase) < .001]
        if matches:
            slot = matches[-1]
        elif count < 3:
            slot = count
            count += 1
            keys[slot] = phase
        else:
            merged = True
            slot = min(range(3), key=lambda i: abs(scatter[i][3] / max(weight[i], 1e-20) - phase))
        for channel, value in enumerate((red, green, blue, w * phase)):
            scatter[slot][channel] += value
        weight[slot] += w
    return sum(scatter, []) + weight + [float(count)] + keys + [float(merged)]


def main():
    rng = random.Random(6241)
    cases = [[(0., 0., 0., 0.)] * 8]
    for phases in ((.75,), (-.2, .75), (-.5, .2, .8), (-.8, -.1, .3, .9), (.2, .2005)):
        for _ in range(40):
            cases.append([tuple(rng.random() for _ in range(3)) + (rng.choice(phases),) for _ in range(8)])
    # Match the single-precision inputs actually sent to the GPU.
    inputs = (F * (len(cases) * 32))(*(x for case in cases for term in case for x in term))
    rounded = [[tuple(inputs[i * 32 + j * 4:i * 32 + j * 4 + 4]) for j in range(8)] for i in range(len(cases))]
    window, ctx = context(b'Froxel phase mixture regression')
    try:
        shader = program('volumetric_inject', True, False, False, probe=PROBE)
        buffers = (U * 2)()
        gl('glGenBuffers', None, I, C.POINTER(U))(2, buffers)
        output = (F * (len(cases) * 20))()
        for binding, data in enumerate((inputs, output)):
            gl('glBindBuffer', None, U, U)(0x90D2, buffers[binding])
            gl('glBufferData', None, U, C.c_ssize_t, P, U)(0x90D2, C.sizeof(data), data, 0x88E4)
            gl('glBindBufferBase', None, U, U, U)(0x90D2, binding, buffers[binding])
        gl('glUseProgram', None, U)(shader)
        location = gl('glGetUniformLocation', I, U, C.c_char_p)(shader, b'u_Count')
        gl('glUniform1i', None, I, I)(location, len(cases))
        gl('glDispatchCompute', None, U, U, U)((len(cases) + 63) // 64, 1, 1)
        gl('glMemoryBarrier', None, U)(0x2000)
        gl('glBindBuffer', None, U, U)(0x90D2, buffers[1])
        gl('glGetBufferSubData', None, U, C.c_ssize_t, C.c_ssize_t, P)(0x90D2, 0, C.sizeof(output), output)
        error = 0.0
        for i, case in enumerate(rounded):
            expected = reference(case)
            for got, want in zip(output[i * 20:i * 20 + 20], expected):
                error = max(error, abs(got - want))
                assert abs(got - want) < 3e-5, (i, got, want)
        gl('glDeleteBuffers', None, I, C.POINTER(U))(2, buffers)
        gl('glDeleteProgram', None, U)(shader)
        print(f'PASS: {len(cases)} GPU mixtures (absorption, shared/distinct phases, weighted merging), max error {error:.3g}')
    finally:
        close_context(window, ctx)


if __name__ == '__main__':
    main()
