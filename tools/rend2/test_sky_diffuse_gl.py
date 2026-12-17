"""Check the production sky integrator in a hidden GL context, before tone mapping."""
import argparse
import ctypes as C

import numpy as np

from test_rt_shadows_gl import (
    GL_FRAGMENT, GL_VERTEX, I, SDL, U, bind_buffer, box, build_capi, bvh,
    compile_program, context43, draw, gl, ray_tris, source, tbo, uloc, v4,
)


def quad(half, z):
    a, b, c, d = [(-half, -half, z), (half, -half, z), (half, half, z), (-half, half, z)]
    return np.array([(a, b, c), (a, c, d)])


def cpu_reference(triangles, sky_count, normal, shape, origin):
    count = 65536
    i = np.arange(count)
    z = (i + 0.5) / count
    azimuth = 2 * np.pi * np.mod(i * 0.7548776662466927, 1)
    r = np.sqrt(1 - z * z)
    dirs = np.array([r * np.cos(azimuth), r * np.sin(azimuth), z]).T
    origins = np.broadcast_to(origin, dirs.shape)
    # All fixture sky lies on a plane. Use the exact distance to the plane
    # as the opaque test's far limit, independently of the renderer BVH.
    t_sky = (triangles[0, 0, 2] - origin[2]) / z
    visible = ray_tris(origins, dirs, triangles[:sky_count], 0.02, 1e9)
    visible &= ~ray_tris(origins, dirs, triangles[sky_count:], 0.02, t_sky)
    radiance = 3 * (1 + 2 * z) / 7 if shape == 1 else 1.4 - 0.6 * z
    return 2 * np.mean(radiance * visible * np.maximum(dirs @ normal, 0)), np.mean(visible)


def program():
    text = source("lightall")
    marker = "#if defined(USE_SKY_DIFFUSE)\nuniform samplerBuffer"
    functions = text[text.index(marker):text.index("out vec4 out_Color;", text.index(marker))]
    header = "#version 150 core\n#define USE_SKY_DIFFUSE\n"
    vs = source("rt_shadows").split("/*[Vertex]*/")[1].split("/*[Fragment]*/")[0]
    fs = functions + """
uniform vec4 receiverPosition, receiverNormal;
out vec4 out_Color;
void main()
{
    int mode = int(u_SkyDiffuseParams.x);
    vec2 response = mode > 0 ? SkyDiffuseIntegral(receiverPosition.xyz, receiverNormal.xyz, true) : vec2(0.0);
    float sun = u_SkyDiffuseSunRgb.x > 0.0 ? SkyDiffuseSun(receiverPosition.xyz, receiverNormal.xyz) : 0.0;
    out_Color = vec4(response, sun, 1.0);
}
"""
    return compile_program([(GL_VERTEX, header + vs), (GL_FRAGMENT, header + fs)], "sky diffuse")


def sample(prog, texture, node_count, bounds, origin, normal, shape, mode=1, sun=0, prefilter=(0, 0),
           direction=(0, 0, 1), diameter=0.53):
    gl("glUseProgram", None, U)(prog)
    gl("glUniform1i", None, I, I)(uloc(prog, "u_SkyDiffuseBuffer"), 0)
    bind_buffer(0, texture)
    v4(prog, "u_SkyDiffuseParams", (mode, 64, node_count, shape))
    v4(prog, "u_SkyDiffuseDome", (0, 0, 0, prefilter[0]))
    v4(prog, "u_SkyDiffuseBounds", bounds)
    v4(prog, "u_SkyDiffuseSun", (*direction, 1 - np.cos(np.deg2rad(diameter / 2))))
    v4(prog, "u_SkyDiffuseSunRgb", (sun, sun, sun, prefilter[1]))
    v4(prog, "receiverPosition", (*origin, 0))
    v4(prog, "receiverNormal", (*normal, 0))
    return draw(prog, 1, 1, fmt=0x8814).reshape(-1)[:3]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gxx", default="g++")
    args = parser.parse_args()
    lib = build_capi(args.gxx)
    window, ctx, _ = context43(b"Sky diffuse")
    vao = U()
    gl("glGenVertexArrays", None, I, C.POINTER(U))(1, C.byref(vao))
    gl("glBindVertexArray", None, U)(vao)
    up, wall, diagonal = (0, 0, 1), (1, 0, 0), (2 ** -0.5, 2 ** -0.5, 0)
    origin = (0, 0, 0.35)
    open_sky = quad(10000, 100)
    # A one-unit opening in an opaque roof. The opening is a tagged SKY
    # polygon rather than a miss. The opaque blocks also exercise subtrees.
    window_sky = quad(0.5, 5)
    roof = np.concatenate([box((-30, -30, 4), (-0.5, 30, 5)),
                           box((0.5, -30, 4), (30, 30, 5)),
                           box((-0.5, -30, 4), (0.5, -0.5, 5)),
                           box((-0.5, 0.5, 4), (0.5, 30, 5))])
    cases = [
        ("open overcast", open_sky, 2, up, 1, 0.002),
        ("open sunny", open_sky, 2, up, 2, 0.002),
        ("tilted white", open_sky, 2, (0.6, 0, 0.8), 2, 0.025),
        ("vertical wall", open_sky, 2, wall, 1, 0.025),
        ("rotated wall", open_sky, 2, diagonal, 1, 0.025),
        ("sealed box", np.concatenate([open_sky, box((-5, -5, -5), (5, 5, 5))]), 2, up, 1, 1e-7),
        ("small window", np.concatenate([window_sky, roof]), 2, up, 1, 0.003),
        ("no tagged sky", quad(100, 5), 0, up, 1, 1e-7),
        ("ray misses", quad(0.1, -5), 2, up, 1, 1e-7),
    ]
    try:
        prog = program()
        for label, triangles, sky_count, normal, shape, tolerance in cases:
            texels, nodes, order = bvh(lib, triangles)
            texels[nodes * 2::3, 3] = order < sky_count
            points = triangles[:max(1, sky_count)].reshape(-1, 3)
            center = (points.min(axis=0) + points.max(axis=0)) / 2
            bounds = (*center, np.linalg.norm(points.max(axis=0) - center) + 1)
            texture = tbo(texels)
            expected = cpu_reference(triangles, sky_count, normal, shape, origin)
            got = sample(prog, texture, nodes, bounds, origin, normal, shape)
            print(f"{label:15} GPU dome/visibility {got[:2]}, CPU reference {expected}")
            assert abs(got[0] - expected[0]) <= tolerance, label
            assert abs(got[1] - expected[1]) <= max(tolerance, 0.02), label
            if sky_count:
                sky_texels = texels[nodes * 2:].reshape(-1, 3, 4)[order < sky_count].reshape(-1, 4)
                optimized = tbo(np.concatenate([texels, sky_texels]))
                using_prefilter = sample(prog, optimized, nodes, bounds, origin, normal, shape,
                                         prefilter=(len(texels), sky_count))
                assert np.array_equal(got, using_prefilter), (label, got, using_prefilter)
            if label == "open overcast":
                assert abs(got[0] - 1) < 0.002 and got[2] == 0
                assert np.array_equal(sample(prog, texture, nodes, bounds, origin, normal, shape, mode=0), [0, 0, 0])
                on = sample(prog, texture, nodes, bounds, origin, normal, shape, mode=0, sun=1)
                assert np.allclose(on, [0, 0, 1], atol=0.0001)
                assert np.array_equal(got, sample(prog, texture, nodes, bounds, origin, normal, shape))
            if label in ("open sunny", "sealed box", "small window"):
                # A moon above a sloping receiver. The narrow skylight admits
                # dome energy but the beam misses the opening altogether.
                direction = (0.6, 0, 0.8)
                for n, projection in ((up, 0.8), (direction, 1), ((-0.6, 0, -0.8), 0)):
                    disk = sample(prog, texture, nodes, bounds, origin, n, shape,
                                  mode=0, sun=1, direction=direction)
                    assert disk[0] == disk[1] == 0
                    normalized = disk[2] / np.cos(np.deg2rad(0.53 / 4)) ** 2
                    expected = projection if label == "open sunny" else 0
                    assert abs(normalized - expected) < 0.001, (label, normalized)
            if label == "small window":
                assert got[0] > 0 and got[1] > 0
        assert gl("glGetError", U)() == 0
    finally:
        SDL.SDL_GL_DeleteContext(ctx)
        SDL.SDL_DestroyWindow(window)
        SDL.SDL_Quit()


if __name__ == "__main__":
    main()
