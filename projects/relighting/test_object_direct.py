"""Regression tests for the opt-in split and projected visibility."""
from pathlib import Path
import copy
import struct
import unittest

import numpy as np

from .object_direct import bg, encode, partition
from .object_direct_adaptive import HEADER_BYTES, encode_adaptive


def scene():
    spot = dict(kind="spot", center=[0, 0, 10], direction=[0, 0, -1], cosOuter=.7,
                cosInner=.9, falloff="smoothstep", peakCandela=10, radius=1)
    lamp = dict(id="key", emitter=spot, rangeWorld=40, colorY1=[1, .8, .6],
                channels=dict(direct=True, objects=True, indirect=True, shadows=True))
    sun = dict(kind="sun", toEmitter=[0, 0, 1], diameterDegrees=.53,
               directNormalLux=300, colorY1=[1, 1, 1])
    return dict(environment=dict(directional=sun, dome=None), sources=[lamp, dict(lamp, id="other")],
                worldUnitsPerMeter=33)


class Floor:
    sky = np.array([False, True])
    normal = np.array([[0., 0., 1.]])
    rho = np.array([[.3, .2, .1]])

    def trace(self, p, d):
        below = d[:, 2] < 0
        return np.where(below, 0, -1), np.where(below, -p[:, 2]/np.minimum(-1e-9, d[:, 2]), np.inf)


def object_spot_shader(source):
    projection = source.index("struct ObjectProjection")
    spot = source.index("// A failed slot")
    return (source[projection:source.index("\n#endif", projection)] + "\n" +
            source[spot:source.index("#if defined(USE_OBJECT_SPOT_PAIR)", spot)])


class Direct(unittest.TestCase):
    def test_closure_and_bounce(self):
        world = Floor()
        p = np.array([[0., 0., 1.], [9., 0., 1.], [3., 5., 2.]])
        original = scene()
        s = copy.deepcopy(original)
        for key in ("key", "sun"):
            index, rest, source = partition(s, key)
            a = bg.bake(world, s, {}, p, direct_scene=rest)
            b = bg.illuminate(world, source, {}, p)
            np.testing.assert_allclose(a+b, bg.bake(world, s, {}, p), atol=1e-11)
            self.assertGreater(np.max(abs(a-bg.bake(world, rest, {}, p))), .01)
            self.assertEqual(s, original)
            pairs = np.stack([a[:, :9], b[:, :9]], axis=1)
            blob = encode("a"*64, index, pairs)
            self.assertEqual(len(blob), 136+216*len(p))
            self.assertEqual(blob[:68], b"OD01"+b"a"*64)
            self.assertEqual(blob[68:132], bg.sha(blob[132:]).encode())
            self.assertEqual(struct.unpack_from("<i", blob, 132)[0], index)
            np.testing.assert_array_equal(np.frombuffer(blob[136:], "<f4"), pairs.astype("f").ravel())

    def test_adaptive_order_and_source_binding(self):
        pairs = np.arange(162, dtype=np.float32).reshape(3,2,9,3)
        blob = encode_adaptive("a"*64, "b"*64, "gate-task-2943", 150, 1, pairs)
        self.assertEqual(len(blob), HEADER_BYTES+216*3)
        self.assertEqual(blob[:132], b"OD02"+b"a"*64+b"b"*64)
        self.assertEqual(blob[132:196], bg.sha(blob[196:]).encode())
        self.assertEqual(struct.unpack_from("<iII", blob, 196), (150,1,2))
        self.assertEqual(blob[208:272], bg.sha(b"gate-task-2943").encode())
        np.testing.assert_array_equal(np.frombuffer(blob[272:], "<f4"), pairs.ravel())
        with self.assertRaises(ValueError):
            encode_adaptive("a"*64, "b"*64, "sun", -1, 4, pairs)

    def test_cookie_and_cone(self):
        e = scene()["sources"][0]["emitter"]
        e["cookie"] = dict(up=[0, 1, 0], path="test", mode="mask")
        d = bg.unit(np.array([[0., 0., -1.], [1., 0., 0.], [.75, 0., -1.]]))
        cookies = {"test": np.array([[[.5, .25, .125]]])}
        np.testing.assert_allclose(bg.cone(e, d, cookies).ravel(), [.5, 0, .25])
        e["cookie"]["mode"] = "rgb"
        np.testing.assert_allclose(bg.cone(e, d, cookies)[0], [.21404114, .05087609, .01434987], atol=1e-7)

    def test_reject_ineligible(self):
        for flag in ("objects", "direct", "shadows"):
            s = scene()
            s["sources"][0]["channels"][flag] = False
            with self.assertRaises(ValueError):
                partition(s, "key")

    def test_shader_ownership(self):
        # Compile the actual replacement block with deterministic visibility.
        import moderngl
        ctx = moderngl.create_standalone_context()
        source = (Path(__file__).resolve().parents[2]/"shared/rd-rend2/glsl/lightall.glsl").read_text()
        start = source.index("// Full SH remains the fallback.")
        project = object_spot_shader(source)
        end = source.index("\n#endif\n#if defined(USE_OBJECT_SPOT_PAIR)", start)
        frag = """#version 330
#define USE_SHADOWMAP
#define USE_SHADOWS2
#define USE_DSHADOWS
#define M_PI 3.14159265
#define RC_SPOTCOOKIES 0
#define DSHADOW_MAP_SIZE 512
uniform float mode, coverage, shadow, shift, tag, height;
out vec3 color;
uniform float directLayer;
vec4 u_ShadowBlend = vec4(0.0), out_Color, out_Glow;
vec3 ReflectedEntityLightRaw(vec3 normal, float height) { return vec3(7.0); }
int u_ShadowMap2=0;
vec4 u_LightCookieParams=vec4(1);
struct Sun { float visibility; float objectCoverage; };
bool R_CompareOriginal(int id){return false;}
vec3 SpotCookie(vec3 d,vec4 a,vec4 b,float dist){return vec3(.5);}
float SpotShadow(int id,vec3 p,int slot,float f){return shadow;}
""" + project + """
void main(){
    vec4 u_EmitterSH[9], u_GridMinimum=vec4(.25,-height,.5,tag), u_ShadowDebug=vec4(0);
    vec4 u_GridScale=vec4(0,-1,0,0);
    vec4 u_EmitterProbeParams=vec4(0,0,1,mode), var_Color=vec4(1);
    vec3 N=vec3(0,0,1), vertexNormal=N, primaryLightDir=N, viewDir=N, u_ViewOrigin=N;
    float AO=1;
    vec3 diffuseAmbientColor=vec3(7);
    Sun sunInfo=Sun(shadow,coverage);
    float layerMode = directLayer;
    mat4 u_SpotShadowVP[1];
    u_SpotShadowVP[0]=mat4(1);
    u_SpotShadowVP[0][2].w=-1;
    u_SpotShadowVP[0][3].x=shift;
    for(int i=0;i<9;i++) u_EmitterSH[i]=vec4(0);
    u_EmitterSH[0].rgb=vec3(2.0/.282094792);
    for(int j=0;j<3;j++) u_EmitterSH[j].w=3.0*M_PI;
    u_EmitterSH[5].w=3;
    u_EmitterSH[6].w=.7;
    u_EmitterSH[7].w=.9;
    u_EmitterSH[8].w=1;
""" + source[source.index("float heightGain ="):source.index("diffuseAmbientColor = ReflectedEntityLight(")] + source[start:end] + """
    color=diffuseAmbientColor;
}"""
        prog = ctx.program(vertex_shader="""#version 330
            void main(){gl_Position=vec4(gl_VertexID==1?3:-1,gl_VertexID==2?3:-1,0,1);}
        """, fragment_shader=frag)
        target = ctx.simple_framebuffer((1, 1), components=3, dtype="f4")
        target.use()
        vao = ctx.vertex_array(prog, [])

        def check(expected, mode, coverage=1, shadow=1, shift=0, tag=-.5, height=0):
            for k, v in dict(mode=mode, coverage=coverage, shadow=shadow, shift=shift, tag=tag, height=height).items():
                prog[k] = float(v)
            vao.render(vertices=3)
            np.testing.assert_allclose(np.frombuffer(target.read(components=3, dtype="f4"), "f"),
                                       expected, atol=1e-5)

        check(7, 0)                     # absent / evicted
        check(7, -1, coverage=0)        # outside cascade
        check(7, -2, shift=2)           # outside spot projection
        check(7, -2, tag=0)             # BSP / legacy
        check(2, -1, shadow=0)
        check(5, -1)
        check(4, -1, height=1)          # halve residual only, keep full direct sun
        check(3.5, -1, height=-1)
        check(4.5, -1, height=.5)
        check(2, -2, shadow=0)
        check(2.75, -2)                 # 2 + 3 * cookie(.5) / (1+1)

        prog["directLayer"].value = 1.0
        check(5, -1)
        check(7, -2, shift=2)
        prog["directLayer"].value = 3.0
        check(7, -1, shadow=0)
        prog["directLayer"].value = 4.0
        check(7, -1)

    def test_sparse_pair_projection_ownership(self):
        import moderngl
        ctx = moderngl.create_standalone_context()
        source = (Path(__file__).resolve().parents[2]/"shared/rd-rend2/glsl/lightall.glsl").read_text()
        project = object_spot_shader(source)
        start = source.index("struct ObjectSpot\n")
        sparse = source[start:source.index("\n#endif", start)]
        frag = """#version 330
#define M_PI 3.14159265
#define RC_SPOTCOOKIES 0
#define DSHADOW_MAP_SIZE 512
uniform float shadow;
uniform mat4 u_SpotShadowVP[2];
uniform float directLayer;
vec4 u_GridAmbient[1];
int u_ShadowMap2=0;
vec4 u_LightCookieParams=vec4(1);
out vec3 color;
bool R_CompareOriginal(int id){return false;}
vec3 SpotCookie(vec3 d,vec4 a,vec4 b,float dist){return vec3(.5);}
float SpotShadow(int id,vec3 p,int slot,float f){return shadow;}
""" + project + sparse + """
void main() {
    vec3 n=vec3(0,0,1);
    u_GridAmbient[0].w = directLayer;
    color=vec3(7);
    for (int i=0;i<2;i++) color += ObjectSpotDelta(u_ObjectSpots[i],vec3(0),n,n,1.);
    color=max(color,0.);
}"""
        prog = ctx.program(vertex_shader="""#version 330
            void main(){gl_Position=vec4(gl_VertexID==1?3:-1,gl_VertexID==2?3:-1,0,1);}
            """, fragment_shader=frag)
        target=ctx.simple_framebuffer((1,1), components=3, dtype="f4")
        target.use()
        draw=ctx.vertex_array(prog,[])
        ubo=ctx.buffer(reserve=320)
        ubo.bind_to_uniform_block(0)
        data=np.zeros((2,10,4), "f")
        for i in range(2):
            data[i,0,2]=1
            data[i,1,:3]=(2.+i)/.282094792
            data[i,1:4,3]=(4.+4.*i)*np.pi
            data[i,6:10,3]=(3.,.7,.9,1.)

        def check(expected, slots, shift=0, shadow=1.):
            data[:,0,3]=slots
            matrices=np.repeat(np.eye(4,dtype="f")[None],2,axis=0)
            matrices[:,3,2]=-1
            matrices[1,0,3]=shift
            prog["u_SpotShadowVP"].write(matrices.transpose(0,2,1).copy().tobytes())
            prog["shadow"].value=shadow
            ubo.write(data.tobytes())
            draw.render(vertices=3)
            np.testing.assert_allclose(np.frombuffer(target.read(components=3,dtype="f4"),"f"),
                                       expected,atol=2e-5)

        check(7,(0,0),shadow=0.)
        check(5,(-2,0),shadow=0.)
        check(4,(0,-3),shadow=0.)
        check(2,(-2,-3),shadow=0.)
        check(5,(-2,-3),shift=2.,shadow=0.)
        check(5,(-2,-3))

        prog["directLayer"].value = 1.0
        check(5,(-2,-3))
        check(5,(-2,-3),shift=2.,shadow=0.)
        prog["directLayer"].value = 3.0
        check(7,(-2,-3),shadow=0.)

    def test_spot_contact_and_source_radius(self):
        # Compile the shipped GLSL. Replace the comparison texture only with
        # an analytic edge matching the D16 half-plane below.
        import moderngl
        ctx = moderngl.create_standalone_context()
        source = (Path(__file__).resolve().parents[2]/"shared/rd-rend2/glsl/lightall.glsl").read_text()
        a = source.index("#if defined(OBJECT_SPOT_PCSS) && defined(USE_DSHADOWS)")
        b = source.index("float SpotShadow(in sampler2DArrayShadow", a)
        code = source[a:b].replace("texture(u_ShadowMap2,", "compare(")
        for quality in (1, 2):
            frag = """#version 330
#define USE_DSHADOWS
#define OBJECT_STABLE
#define DSHADOW_MAP_SIZE 512
#define OBJECT_SPOT_PCSS QUALITY
uniform float depth, radius;
out float value;
float compare(vec4 q){return q.x >= .5 || q.w <= depth ? 1. : 0.;}
""".replace("QUALITY", str(quality)) + code + """
void main() {
    float x=(gl_FragCoord.x-64.)/4./512.;
    float d=500./499.*(1.-1./200.);
    value=ObjectSpotVisibility(vec4(2.*x,0.,2.*d-1.,1.)*200., mat4(1.),
        0, radius,500.,vec3(0,0,200),vec3(0,0,1));
}"""
            prog = ctx.program(vertex_shader="""#version 330
                void main(){gl_Position=vec4(gl_VertexID==1?3:-1,gl_VertexID==2?3:-1,0,1);}
            """, fragment_shader=frag)
            target = ctx.simple_framebuffer((128, 1), components=1, dtype="f4")
            target.use()
            vao = ctx.vertex_array(prog, [])
            raw = ctx.texture_array((512, 512, 1), 1, dtype="f4")
            raw.use(0)
            raw.filter = (moderngl.NEAREST, moderngl.NEAREST)

            def edge(distance, radius):
                d = round(65535*500/499*(1-1/distance))/65535
                image = np.ones((512, 512), "f")
                image[:, :256] = d
                raw.write(image.tobytes())
                prog["depth"] = d
                prog["radius"] = radius
                vao.render(vertices=3)
                samples = np.frombuffer(target.read(components=1, dtype="f4"), "f")
                self.assertEqual(samples[0], 0)
                self.assertEqual(samples[-1], 1)
                self.assertTrue(np.all((samples >= 0) & (samples <= 1)))
                return int(np.count_nonzero((samples > 0) & (samples < 1)))

            self.assertEqual(edge(199, 8), 0)
            self.assertGreater(edge(100, 8), edge(100, 2))
            self.assertGreater(edge(100, 8), edge(180, 8))

    def test_cascade_ownership(self):
        # Execute the real cascade selection and blending code. Mock only
        # the depth lookup so a missing cascade and disk mismatch are exact.
        import moderngl
        ctx = moderngl.create_standalone_context()
        source = (Path(__file__).resolve().parents[2]/"shared/rd-rend2/glsl/lightall.glsl").read_text()
        fields = source[source.index("struct SunCascadeResult"):source.index("float ShadowCascadeValue")]
        start = source.index("SunCascadeResult MixSunCascadeResults")
        functions = source[start:source.index("\n#else\n\n// Input:", start)]
        frag = """#version 330
#define USE_OBJECT_DIRECT
#define OBJECT_STABLE_SUN
#define OBJECT_SUN_DISK
uniform float distanceZ, coverage, diskRadius;
out vec4 color;
vec3 u_ViewOrigin=vec3(0), u_ViewForward=vec3(0,0,1);
vec4 u_ShadowSplits=vec4(10,20,40,30), u_ShadowBlend=vec4(2);
vec4 u_GridMinimum=vec4(-.5), u_EmitterProbeParams=vec4(-1), u_EmitterSH[9];
vec4 u_ShadowPcss=vec4(1);
mat4 u_ShadowMvp, u_ShadowMvp2, u_ShadowMvp3;
int calls=0;
vec2 ShadowReceiverGradient(mat4 m,vec3 dx,vec3 dy){return vec2(0);}
""" + fields + """
SunCascadeResult EvaluateSunCascade(mat4 m,int i,vec3 p,vec3 n,float nl,vec2 grad,float radius){
    SunCascadeResult r;
    r.visibility=radius*(i==0 ? .2 : .8);
    r.objectCoverage=i==0 ? coverage : 1.;
    calls++;
    return r;
}
""" + functions + """
void main(){
    u_EmitterSH[3].w=diskRadius;
    SunCascadeResult r=sunShadowModern(vec3(0,0,-distanceZ),u_ViewForward,1.,.5);
    color=vec4(r.visibility,r.objectVisibility,r.objectCoverage,float(calls));
}"""
        prog = ctx.program(vertex_shader="""#version 330
            void main(){gl_Position=vec4(gl_VertexID==1?3:-1,gl_VertexID==2?3:-1,0,1);}
        """, fragment_shader=frag)
        target = ctx.simple_framebuffer((1, 1), components=4, dtype="f4")
        target.use()
        vao = ctx.vertex_array(prog, [])

        def check(z, coverage, radius, expected):
            prog["distanceZ"] = float(z)
            prog["coverage"] = float(coverage)
            prog["diskRadius"] = radius
            vao.render(vertices=3)
            result = np.frombuffer(target.read(components=4, dtype="f4"), "f")
            np.testing.assert_allclose(result, expected, atol=1e-5)

        check(5, 1, .5, [.1, .1, 1, 1])
        check(10, 1, .5, [.25, .25, 1, 2])
        check(10, 1, .25, [.25, .125, 1, 4])
        check(10, 0, .5, [.25, .4, .5, 2])
        check(35, 1, .5, [.7, .4, .5, 1])
        check(42, 1, .5, [1, .4, 0, 1])

    def test_projections(self):
        from .object_direct_gpu import projection
        eye, axis = np.zeros(3), np.array([0., 0., 1.])
        points = np.array([[1, 1, 1, 1], [1, 1, 100, 1]])
        for camera in (None, eye):
            q = points @ projection(eye, axis, 2, 100, camera).T
            uv = q[:, :3]/q[:, 3:]
            if camera is None:
                np.testing.assert_allclose(uv[0, :2], uv[1, :2])
            else:
                np.testing.assert_allclose(uv[0, :2], 100*uv[1, :2])
                np.testing.assert_allclose(uv[:, 2], [-1, 1])


if __name__ == "__main__":
    unittest.main()
