"""Exercise the object receiver with LTC shadows and no dynamic shadow sampler."""
from pathlib import Path
import struct
import unittest

import moderngl


class ObjectSpotGuard(unittest.TestCase):
    def test_full_rgb_without_dynamic_shadows(self):
        source = (Path(__file__).resolve().parents[2] /
                  "shared/rd-rend2/glsl/lightall.glsl").read_text()
        start = source.rindex("#if", 0, source.index("// A failed slot"))
        projection = source.index("struct ObjectProjection")
        projection_start = source.rindex("#if", 0, projection)
        projection_end = source.index("\n#endif", projection) + len("\n#endif")
        helpers = (source[projection_start:projection_end] + "\n" +
                   source[start:source.index("float getLightDepth", start)])
        start = source.rindex("#if", 0, source.index("// Full SH remains the fallback."))
        receiver = source[start:source.index("#ifdef USE_LIGHTSCENE_GRID", start)]
        ctx = moderngl.create_standalone_context()
        target = ctx.simple_framebuffer((1, 1), components=3, dtype="f4")
        target.use()
        for pair in (False, True):
            # Also exercise a stale pair define: both the helper and its caller
            # must be legal without a dynamic shadow sampler.
            with self.subTest(pair=pair):
                fragment = ("#version 330\n#define USE_OBJECT_DIRECT\n"
                            "#define USE_LTC_SHADOWS\n#define M_PI 3.14159265\n")
                if pair:
                    fragment += "#define USE_OBJECT_SPOT_PAIR\n"
                fragment += """
#define RC_SPOTCOOKIES 0
vec4 u_LightCookieParams = vec4(1);
const vec4 u_GridAmbient[1] = vec4[1](vec4(0.0));
vec4 u_ShadowBlend = vec4(0.0), out_Color, out_Glow;
vec3 ReflectedEntityLightRaw(vec3 normal, float height) { return vec3(0.125, 0.5, 0.875); }
bool R_CompareOriginal(int feature) { return false; }
vec3 SpotCookie(vec3 d, vec4 cone, vec4 cookie, float distance) { return vec3(1); }
""" + helpers + """
uniform float slotTag;
out vec3 color;
void main() {
    vec3 viewDir = vec3(0,0,1), u_ViewOrigin = viewDir, N = viewDir;
    vec4 u_EmitterSH[9], u_EmitterProbeParams = vec4(N, slotTag);
    vec4 u_GridMinimum = vec4(-0.5), var_Color = vec4(1);
    for (int i = 0; i < 9; ++i) u_EmitterSH[i] = vec4(0);
    float AO = 1.0, heightGain = 1.0;
    vec3 diffuseAmbientColor = vec3(0.125, 0.5, 0.875);
""" + receiver + """
    color = diffuseAmbientColor;
}
"""
                program = ctx.program(vertex_shader="""#version 330
void main() {
    gl_Position = vec4(gl_VertexID == 1 ? 3 : -1, gl_VertexID == 2 ? 3 : -1, 0, 1);
}
""", fragment_shader=fragment)
                vao = ctx.vertex_array(program, [])
                for tag, expected in [(0, (0.125, 0.5, 0.875)), (-2, (0.125, 0.5, 0.875)),
                                      (-1.5, (0, 0, 0))]:
                    program["slotTag"].value = float(tag)
                    vao.render(vertices=3)
                    rgb = struct.unpack("3f", target.read(components=3, dtype="f4"))
                    self.assertEqual(rgb, expected)
