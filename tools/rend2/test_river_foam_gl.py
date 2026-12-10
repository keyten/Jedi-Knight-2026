"""Exercise the production river-foam shader in a hidden GL 3.2 context."""
import ctypes as C
import numpy as np
import test_watersurface_gl as g


def check_directional_pattern():
    # Run the actual surface helper, not a Python copy of its UV math.
    surface = g.read("watersurface")
    helpers = surface[surface.index("vec2 WaterRiverFoamCell("):surface.index("float WaterFoamCoverage(")]
    vertex = """#version 150
out vec2 uv;
void main() { uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
 gl_Position = vec4(uv * 2.0 - 1.0, 0.0, 1.0); }
"""
    fragment = """#version 150
#define WATER_U_BODY_MAPPING 0
#define WATER_U_FRAME 1
uniform vec4 u_Water[2];
uniform vec4 u_WaterFlowParams[2];
uniform sampler2D u_WaterFlowField, u_WaterFoamPattern;
in vec2 uv; out vec4 out_Color;
""" + helpers + """
void main() { vec2 v = WaterRiverFoamPattern(uv * 768.0, vec2(0.0));
 out_Color = vec4(v, WaterRiverFoamCoverage(1.0, 1.0, 0.0, 1.0), 1.0); }
"""
    prog = g.compile_program([(g.GL_VERTEX, vertex), (g.GL_FRAGMENT, fragment)],
                             "local directional foam", outputs=("out_Color",))
    g.gl("glUseProgram", None, g.U)(prog)
    def uniform(name, *values):
        g.gl("glUniform4f", None, g.I, g.F, g.F, g.F, g.F)(g.uloc(prog, name), *values)
    uniform("u_Water[0]", 0, 0, 1/768, 1/768)
    uniform("u_Water[1]", 0, 0, 1.7, 0)
    uniform("u_WaterFlowParams[0]", 1, 32, 0, 0)
    for unit, name in enumerate(("u_WaterFlowField", "u_WaterFoamPattern")):
        g.gl("glUniform1i", None, g.I, g.I)(g.uloc(prog, name), unit)
    n = 256
    texel = (np.arange(n) + .5) / n
    pattern = np.ones((n,n,4), dtype=np.float32) * .5
    pattern[:,:,2] += .3 * np.cos(texel[:,None]*8*np.pi) + .1*np.cos(texel[None,:]*4*np.pi)
    pattern[:,:,3] = pattern[:,:,2]
    g.bind(1, g.tex2d(n,n,data=pattern,linear=True,repeat=True))
    framebuffer = g.fbo([g.tex2d(n,n)])
    g.gl("glBindFramebuffer", None, g.U, g.U)(g.FB, framebuffer)
    g.gl("glViewport", None, g.I, g.I, g.I, g.I)(0,0,n,n)
    def draw(x,y):
        flow = np.zeros((8,8,4),dtype=np.float32)
        flow[:,:,0] = x; flow[:,:,1] = y
        g.bind(0,g.tex2d(8,8,data=flow,linear=True))
        g.gl("glDrawArrays", None, g.U, g.I, g.I)(4,0,3)
        result = g.read_color(framebuffer,n,n)
        assert np.isfinite(result).all()
        assert result[:,:,2].max() == 0, "white pattern created foam with zero concentration"
        return result[:,:,0]
    east, north = draw(1,0), draw(0,1)
    ex, ey = np.abs(np.diff(east,axis=1)).mean(), np.abs(np.diff(east,axis=0)).mean()
    nx, ny = np.abs(np.diff(north,axis=1)).mean(), np.abs(np.diff(north,axis=0)).mean()
    assert ey > 3*ex and nx > 3*ny, (ex,ey,nx,ny)
    draw(0,0) # Dry tile centers and zero fallback must also be finite.
    print("PASS: production foam streaks rotate with local flow; zero velocity remains finite")


def main():
    window, ctx = g.context(b"River foam regression")
    try:
        source = g.read("water_foam_field")
        vs, fs = source.split("/*[Fragment]*/")
        prog = g.compile_program([(g.GL_VERTEX, "#version 150\n" + vs.split("/*[Vertex]*/")[1]),
                                  (g.GL_FRAGMENT, "#version 150\n" + fs)], "river foam", outputs=("out_Color",))
        g.gl("glUseProgram", None, g.U)(prog)
        for unit, name in enumerate(("u_WaterFoamMap", "u_WaterFoamSourceMap", "u_WaterFlowField",
                                     "u_WaterFoamInteraction", "u_WaterFoamIntersectionMap", "u_WaterFoamPlantMap")):
            g.gl("glUniform1i", None, g.I, g.I)(g.uloc(prog, name), unit)
        def uniform(name, *values):
            g.gl("glUniform4f", None, g.I, g.F, g.F, g.F, g.F)(g.uloc(prog, name), *values)
        n = 64
        state = np.zeros((n, n, 4), dtype=np.float32)
        state[:, :, 1] = 1
        state[:3, :, 1] = 0
        flow = np.zeros_like(state)
        flow[:, :, 0] = 1
        flow[:, :, 2] = .2
        zero = g.tex2d(n, n, data=np.zeros_like(state))
        output = g.tex2d(n, n)
        framebuffer = g.fbo([output])
        vao = g.U()
        g.gl("glGenVertexArrays", None, g.I, C.POINTER(g.U))(1, C.byref(vao))
        g.gl("glBindVertexArray", None, g.U)(vao)
        g.gl("glViewport", None, g.I, g.I, g.I, g.I)(0, 0, n, n)
        uniform("u_WaterFoamParams", .1, .55, .12, 1)
        uniform("u_WaterFoamFlow", .1, 0, 0, 0)
        uniform("u_WaterWhitewaterParams", .45, 1.1, 0, 0)
        uniform("u_WaterFoamSources", 0, 0, 0, 0)
        uniform("u_WaterFoamInteractionRect", 0, 0, 0, 0)
        uniform("u_WaterFlowFieldParams", 1, 64, 1/640, 1/640)
        uniform("u_WaterFoamIntersectionParams", 0, 1, 0, 0)
        def draw(current, field, plants=None):
            textures = [g.tex2d(n, n, data=current, linear=True), zero,
                        g.tex2d(n, n, data=field, linear=True), zero, zero, zero if plants is None else plants]
            for unit, tex in enumerate(textures):
                g.bind(unit, tex)
            g.gl("glBindFramebuffer", None, g.U, g.U)(g.FB, framebuffer)
            g.gl("glDrawArrays", None, g.U, g.I, g.I)(4, 0, 3)
            result = g.read_color(framebuffer, n, n)
            owned = (g.U * 2)(textures[0], textures[2])
            g.gl("glDeleteTextures", None, g.I, C.POINTER(g.U))(2, owned)
            assert np.isfinite(result).all()
            assert result[:3, :, 0].max() == 0, "dry cells received foam"
            return result
        quiet = draw(state, flow)
        assert quiet[:, :, 0].max() == 0, "parallel quiet bank became a white rim"
        assert quiet[:, :, 2].max() == 0, "quiet banks became a milky haze"
        rock = flow.copy()
        rock[20:44, 20:24, 3] = .85
        uniform("u_WaterFoamIntersectionParams", 0, 0, 0, 0)
        assert draw(state, rock)[:, :, 0].max() == 0, "disabled source emitted foam"
        uniform("u_WaterFoamIntersectionParams", 0, 1, 0, 0)
        uniform("u_WaterFlowFieldParams", 1, 0, 1/640, 1/640)
        assert draw(state, rock)[:, :, 0].max() == 0, "still water emitted river foam"
        uniform("u_WaterFlowFieldParams", 1, 64, 1/640, 1/640)
        foam = draw(state, rock)
        assert foam[:, :, 0].max() > .1, "energetic rock contact did not emit"
        assert foam[:, :, 2].max() > .01, "energetic river impact did not entrain local air"
        initial_mass = foam[:, :, 0].sum()
        xs = np.arange(n)[None, :]
        initial_center = (foam[:, :, 0] * xs).sum() / initial_mass
        for _ in range(10):
            foam = draw(foam, flow)
        mass = foam[:, :, 0].sum()
        center = (foam[:, :, 0] * xs).sum() / mass
        assert mass < initial_mass and center > initial_center + 4, (mass, center, initial_center)
        plants = np.zeros_like(state)
        plants[20:44, 20:24, 0] = .1
        plant_tex = g.tex2d(n, n, data=plants)
        uniform("u_WaterFoamIntersectionParams", 0, 1, 1, 0)
        vegetation = draw(state, flow, plant_tex)
        assert vegetation[:, :, 0].max() > .005, "submerged vegetation did not emit"
        assert vegetation[:, :, 2].max() == 0, "weak vegetation created a dense aerated cloud"
        uniform("u_WaterFlowFieldParams", 1, 0, 1/640, 1/640)
        assert draw(state, flow, plant_tex)[:, :, 0].max() == 0, "vegetation foamed in still water"
        uniform("u_WaterFlowFieldParams", 1, 64, 1/640, 1/640)
        uniform("u_WaterFoamIntersectionParams", 0, 1, 0, 0)
        bend = flow.copy()
        angles = (.8 * np.tanh((np.arange(n) - n/2) / 4))[None, :]
        bend[:, :, 0] = np.cos(angles)
        bend[:, :, 1] = np.sin(angles)
        assert draw(state, bend)[:, :, 0].max() > .001, "sharp bend did not emit"
        for options in ({}, dict(ssr=True, hiz=True, snell=True), dict(froxel=2),
                        dict(physical=True, shadows2=True)):
            g.water_program(**options)
        check_directional_pattern()
        print("PASS: fine river surface compiles with baseline, SSR/Snell, RGB fog and physical/shadow paths")
        assert g.gl("glGetError", g.U)() == 0
        print("PASS: shader compilation, opt-out, quiet bank, still water, rock contact, bend, vegetation, dry mask, downstream transport and decay")
    finally:
        g.SDL.SDL_GL_DeleteContext(ctx)
        g.SDL.SDL_DestroyWindow(window)
        g.SDL.SDL_Quit()


if __name__ == "__main__":
    main()
