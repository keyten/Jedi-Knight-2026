"""Numerical transfer tests, plus an optional headless OpenGL check of lightall."""
from pathlib import Path
import unittest
from types import SimpleNamespace

import numpy as np

from .bake_grid import AXES, PI, Geometry, bake, basis, cone, illuminate, kernel, sphere


class GridTests(unittest.TestCase):
    def test_constant(self):
        c = kernel(sphere(8192)).mean(0)[:9]*4*PI
        np.testing.assert_allclose(basis(AXES)@c, 1, atol=1e-5)

    def test_six_beams(self):
        paths = kernel(AXES)
        ref = paths[:, 9:]
        errors = []
        for k in (4, 9):
            pred = np.maximum(paths[:, :k]@basis(AXES)[:, :k].T, 0)
            np.testing.assert_array_equal(pred.argmax(1), np.arange(6))
            errors.append(np.linalg.norm(pred-ref))
        self.assertLess(errors[1], errors[0])
        np.testing.assert_allclose(np.diag(pred)*PI, 1.0625, atol=1e-7)

    def test_wall_and_channels(self):
        w = SimpleNamespace(world_first=0, world_surface_count=1, surfs=[dict(shader=0, type=1)],
                            shader_sflags=[0], shader_cflags=[0], surface_triangles=lambda i: [[0, 1, 2]],
                            verts=dict(xyz=np.array([[0, -10, -10], [0, 10, -10], [0, 0, 10]])))
        g = Geometry(w, np.full((32, 3), .3))
        p = np.array([[-1., 0, 0], [1., 0, 0]])
        hit, t = g.trace(p, np.array([[1., 0, 0], [1., 0, 0]]))
        self.assertEqual(list(hit), [0, -1])
        self.assertAlmostEqual(t[0], 1)
        channels = dict(objects=True, direct=True, indirect=False)
        s = dict(channels=channels, rangeWorld=10, colorY1=[1, 1, 1],
                 emitter=dict(kind="point", peakCandela=100, center=[2, 0, 0], radius=1))
        scene = dict(sources=[s], worldUnitsPerMeter=1, environment=dict(dome=None, directional=None))
        result = illuminate(g, scene, {}, p)
        self.assertFalse(result[0].any())
        self.assertGreater(result[1, 0, 0], 0)
        self.assertFalse(illuminate(g, scene, {}, p, AXES[:2]).any())
        channels["objects"] = False
        self.assertFalse(illuminate(g, scene, {}, p).any())

    def test_sky_visibility_and_bounce(self):
        class Plane:
            sky = np.array([False, True])
            normal = np.array([[0., 0., 1.]])
            rho = np.array([[.5, .5, .5]])

            def trace(self, p, d):
                down = d[:, 2] < 0
                return (~down).astype(int), np.where(down, p[:, 2]/-d[:, 2], 100.)

        disk = dict(toEmitter=[0., 0., 1.], diameterDegrees=.5,
                    directNormalLux=100, colorY1=[1, 1, 1])
        scene = dict(sources=[], environment=dict(dome=None, directional=disk))
        p = np.array([[0., 0., 1.]])
        g = Plane()
        direct = illuminate(g, scene, {}, p)
        np.testing.assert_allclose(direct[0, 11], 100/PI)
        np.testing.assert_allclose(direct[0, 14], 0)
        result = bake(g, scene, {}, p)
        np.testing.assert_allclose(result[0, 14], 50/PI)
        scene["environment"] = dict(dome=dict(profile="sunny", colorY1=[1, 1, 1],
                                               diffuseHorizontalLux=40), directional=None)
        np.testing.assert_allclose(illuminate(g, scene, {}, p)[0, 11], 40/PI, rtol=.001)
        g.sky = np.array([False, False])
        self.assertFalse(illuminate(g, scene, {}, p).any())

    def test_cookie(self):
        e = dict(direction=[0, 0, 1], cosOuter=.5, cosInner=.9, falloff="linearCosine",
                 cookie=dict(path="c", mode="mask", up=[0, 1, 0]))
        result = cone(e, AXES, {"c": np.full((3, 3, 3), .4)})
        np.testing.assert_allclose(result[:, 0], [0, 0, .4, 0, 0, 0])

    def test_gpu(self):
        try:
            import moderngl
        except ImportError:
            self.skipTest("optional moderngl not installed")
        ctx = moderngl.create_standalone_context(require=430)
        text = Path("shared/rd-rend2/glsl/lightall.glsl").read_text(encoding="utf8")
        fn = text.split("vec3 ReflectedEntityLight(", 1)[1].split("\n}", 1)[0]
        shader = ctx.compute_shader("""#version 430
layout(local_size_x=1) in;
layout(std430,binding=0) buffer Inputs { vec4 inputData[]; };
layout(std430,binding=1) buffer Outputs { vec4 result[]; };
vec4 u_GridAmbient[3],u_GridDirected[3],u_GridDirection[3],u_GridParams;
vec4 u_GridMinimum=vec4(-0.5);
vec3 ReflectedEntityLight("""+fn+"""
}
void main(){
    uint i=gl_GlobalInvocationID.x;
    for(int j=0;j<3;++j){
        u_GridAmbient[j]=inputData[i*10+j];
        u_GridDirected[j]=inputData[i*10+j+3];
        u_GridDirection[j]=inputData[i*10+j+6];
    }
    result[i]=vec4(ReflectedEntityLight(inputData[i*10+9].xyz,0.),1.);
}""")
        normals = np.vstack([AXES, sphere(4096)])
        coeff = np.random.default_rng(1705).normal(size=(len(normals), 9, 3))
        cpu = np.maximum(0, np.einsum("ij,ijk->ik", basis(normals), coeff))
        data = np.zeros((len(normals), 10, 4), "f")
        order = np.array([0, -2, 3, -1, 4, -5, 6, -7, 8])
        data[:, :9, :3] = coeff[:, abs(order)]*np.where(order < 0, -1, 1)[:, None]
        data[:, 9, :3] = normals
        src = ctx.buffer(data)
        dst = ctx.buffer(reserve=len(normals)*16)
        src.bind_to_storage_buffer(0)
        dst.bind_to_storage_buffer(1)
        shader.run(len(normals))
        gpu = np.frombuffer(dst.read(), "f").reshape(-1, 4)[:, :3]
        print(ctx.info["GL_RENDERER"], "max CPU/GPU", np.max(abs(cpu-gpu)))
        np.testing.assert_allclose(gpu, cpu, atol=2e-6)
        ctx.release()


if __name__ == "__main__":
    unittest.main()
