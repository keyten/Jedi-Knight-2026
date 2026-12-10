"""Compile foliage paths and exercise production thin-leaf GLSL on real OpenGL."""
import ctypes as C
import re
import test_foliage_gl as t
from lightrecon_regression import common_header


def check_pixels(fragment, uniforms, configure=None):
    vertex = '''#version 150 core
out vec2 var_TexCoords;
out vec3 var_Color;
out float var_Alpha;
out vec3 var_WSPosition;
out vec3 var_FoliageLightDir;
out vec3 var_FoliageViewDir;
out float var_TransmissionDepth;
uniform float testDepth;
uniform vec3 testLight;
uniform vec3 testColor;
uniform vec3 testView;
void main() {
    vec2 p = vec2((gl_VertexID == 1) ? 3.0 : -1.0, (gl_VertexID == 2) ? 3.0 : -1.0);
    gl_Position = vec4(p, 0.0, 1.0);
    var_WSPosition = vec3(p, 0.0);
    var_TexCoords = vec2(0.5);
    var_Color = testColor;
    var_Alpha = 1.0;
    var_FoliageLightDir = testLight;
    var_FoliageViewDir = testView;
    var_TransmissionDepth = testDepth;
}'''
    prog = t.compile_program([(t.GL_VERTEX, vertex), (t.GL_FRAGMENT, fragment)], 'SSS pixels', ('out_Color', 'out_Glow'))
    t.gl('glUseProgram', None, t.U)(prog)
    shadow_loc = t.gl('glGetUniformLocation', t.I, t.U, C.c_char_p)(prog, b'u_TransmissionShadowMap')
    if shadow_loc >= 0:
        t.gl('glUniform1i', None, t.I, t.I)(shadow_loc, 1)
    view_loc = t.gl('glGetUniformLocation', t.I, t.U, C.c_char_p)(prog, b'testView')
    if view_loc >= 0:
        t.gl('glUniform3f', None, t.I, t.F, t.F, t.F)(view_loc, 0, 0, 1)
    for name, values in uniforms.items():
        loc = t.gl('glGetUniformLocation', t.I, t.U, C.c_char_p)(prog, name.encode())
        assert loc >= 0, name
        if len(values) == 1:
            t.gl('glUniform1f', None, t.I, t.F)(loc, *values)
        elif len(values) == 4:
            t.gl('glUniform4f', None, t.I, t.F, t.F, t.F, t.F)(loc, *values)
        else:
            t.gl('glUniform3f', None, t.I, t.F, t.F, t.F)(loc, *values)
    if configure:
        configure(prog)
    t.gl('glDrawArrays', None, t.U, t.I, t.I)(4, 0, 3)
    pixel = (t.F * 4)()
    t.gl('glReadPixels', None, t.I, t.I, t.I, t.I, t.U, t.U, t.P)(0, 0, 1, 1, t.RGBA, t.FLOAT, pixel)
    t.gl('glDeleteProgram', None, t.U)(prog)
    return tuple(pixel)


def main():
    window, ctx = t.context(b'Foliage SSS')
    try:
        # Reuse the vegetation suite with the current production comparison IDs
        # and froxel constants (its historical header predates those changes).
        t.header = lambda ds: common_header([d.replace('=', ' ', 1) for d in ds])
        t.FROXEL = ['USE_FROXEL_FOG']
        print('compiled and linked', t.check_permutations(), 'foliage permutations')
        pbr = t.stage('pbr_common', 'fragment')
        variants = [
            ['USE_LIGHT', 'USE_LIGHT_VERTEX', 'USE_SHADOWMAP', 'SHADOWMAP_MODULATE', 'r_shadowMapSize 512', 'r_shadowCascadeZFar 4096.0'],
            ['USE_LIGHT', 'USE_LIGHT_VECTOR', 'USE_SPECULARMAP', 'USE_SKIN_SSS'],
            ['USE_LIGHT', 'USE_LIGHT_VECTOR', 'USE_SPECULARMAP', 'USE_PHYSICAL_PBR', 'USE_PRIMARY_LIGHT', 'USE_ENTITY_SUN_SPLIT', 'USE_SHADOWMAP', 'USE_SHADOWS2', 'r_shadowMapSize 512', 'r_shadowCascadeZFar 4096.0'],
            ['USE_LIGHT', 'USE_LIGHTMAP', 'USE_SPECULARMAP', 'USE_PRIMARY_LIGHT', 'USE_SKIN_SSS'],
            ['USE_LIGHT', 'USE_LIGHT_VECTOR', 'USE_SPECULARMAP', 'USE_LIGHTALL_DEBUG'],
            ['USE_LIGHT', 'USE_LIGHT_VECTOR', 'USE_SPECULARMAP', 'USE_SHADOWMAP', 'USE_SHADOWS2', 'USE_FOLIAGE_SHADOW_TRANSMISSION', 'USE_DIFFUSE_IBL', 'r_shadowMapSize 512', 'r_shadowCascadeZFar 4096.0'],
            ['USE_LIGHT', 'USE_LIGHT_VERTEX', 'USE_SHADOWMAP', 'USE_SHADOWS2', 'USE_FOLIAGE_SHADOW_TRANSMISSION', 'USE_PHYSICAL_PBR', 'r_shadowMapSize 512', 'r_shadowCascadeZFar 4096.0'],
        ]
        for defines in variants:
            prog = t.build('lightall', defines, t.foliage_vertex_library(), pbr)
            t.gl('glDeleteProgram', None, t.U)(prog)
        print('compiled and linked', len(variants), 'additional model lighting permutations')
        vao = t.U()
        t.gl('glGenVertexArrays', None, t.I, t.P)(1, C.byref(vao))
        t.gl('glBindVertexArray', None, t.U)(vao)
        target = t.U()
        t.gl('glGenTextures', None, t.I, t.P)(1, C.byref(target))
        t.gl('glBindTexture', None, t.U, t.U)(t.TEX2D, target)
        t.gl('glTexImage2D', None, t.U, t.I, t.I, t.I, t.I, t.I, t.U, t.U, t.P)(t.TEX2D, 0, t.RGBA32F, 1, 1, 0, t.RGBA, t.FLOAT, None)
        fb = t.U()
        t.gl('glGenFramebuffers', None, t.I, t.P)(1, C.byref(fb))
        t.gl('glBindFramebuffer', None, t.U, t.U)(t.FB, fb)
        t.gl('glFramebufferTexture2D', None, t.U, t.U, t.U, t.U, t.I)(t.FB, 0x8CE0, t.TEX2D, target, 0)
        assert t.gl('glCheckFramebufferStatus', t.U, t.U)(t.FB) == 0x8CD5
        t.gl('glViewport', None, t.I, t.I, t.I, t.I)(0, 0, 1, 1)
        diffuse = t.U()
        t.gl('glGenTextures', None, t.I, t.P)(1, C.byref(diffuse))
        t.gl('glBindTexture', None, t.U, t.U)(t.TEX2D, diffuse)
        rgba = (t.F * 4)(0.2, 0.8, 0.1, 1.0)
        t.gl('glTexImage2D', None, t.U, t.I, t.I, t.I, t.I, t.I, t.U, t.U, t.P)(t.TEX2D, 0, t.RGBA32F, 1, 1, 0, t.RGBA, t.FLOAT, rgba)
        t.gl('glTexParameteri', None, t.U, t.U, t.I)(t.TEX2D, 0x2801, 0x2600)
        t.gl('glTexParameteri', None, t.U, t.U, t.I)(t.TEX2D, 0x2800, 0x2600)
        sprite = t.header([]) + t.stage('foliage_transmission', 'fragment') + t.stage('surface_sprites', 'fragment')
        def draw(mode, light, color=(0.5,0.5,0.5)):
            return check_pixels(sprite, dict(u_FoliageSSS=(mode,), testLight=light, testColor=color))
        off = draw(0, (0,0,-1))
        assert max(abs(a-b) for a,b in zip(off, (0.1,0.4,0.05,1))) < 1e-6, off
        front, back = draw(1,(0,0,1)), draw(1,(0,0,-1))
        assert front == off, (front, off)
        assert all(back[i] > off[i] for i in range(3)) and back[1] > back[0], back
        assert back[3] == off[3] == 1
        assert draw(1,(0,0,-1),(0,0,0))[:3] == (0,0,0)
        assert draw(1,(0,0,0)) == off
        print('sprite pixels: off exact, front unchanged, tinted backlight, alpha unchanged, dark remains dark')
        helper = re.search(r'uniform float u_FoliageSSS;.*?\n#endif', t.stage('lightall','fragment'), re.S)[0].rsplit('#endif',1)[0]
        model = '#version 150 core\n' + helper + '''
uniform vec3 testLight;
uniform vec3 testColor;
uniform vec3 testView;
out vec4 out_Color;
void main() { out_Color = vec4(FoliageScattering(testColor, vec3(0,0,1), testLight, vec3(0.2,0.8,0.1)),1); }
'''
        def model_draw(mode, normal, light):
            return check_pixels(model, dict(u_FoliageSSS=(mode,),testColor=normal,testLight=light))
        assert model_draw(0,(0,0,1),(0,0,-1))[:3] == (0,0,0)
        assert model_draw(1,(0,0,1),(0,0,1))[:3] == (0,0,0)
        back = model_draw(1,(0,0,1),(0,0,-1))
        assert back[1] > back[0] > 0 and back == model_draw(1,(0,0,-1),(0,0,-1))
        oblique = model_draw(1,(0,0,1),(0.9701425,0,-0.2425356))
        assert 0 < oblique[1] < back[1], oblique
        print('model pixels: off zero, front unchanged, tinted backlight, both card sides agree')
        assert t.gl('glGetError',t.U)() == 0
        print('PASS')
    finally:
        t.SDL.SDL_GL_DeleteContext(ctx)
        t.SDL.SDL_DestroyWindow(window)
        t.SDL.SDL_Quit()


if __name__ == '__main__':
    main()
