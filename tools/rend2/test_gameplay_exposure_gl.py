"""Exercise the production gameplay-exposure passes in a hidden GL context."""
import ctypes as C
import math

import numpy as np

from test_watersurface_gl import (
    FB, F, GLSL, GL_VERTEX, GL_FRAGMENT, I, P, RGBA16F, SDL, U,
    compile_program, context, fbo, gl, read_color, tex2d, uloc,
)


def uniform(program, name, values):
    gl(f'glUniform{len(values)}f', None, I, *([F] * len(values)))(
        uloc(program, name), *values
    )


def bind(texture, unit):
    gl('glActiveTexture', None, U)(0x84C0 + unit)
    gl('glBindTexture', None, U, U)(0x0DE1, texture)


class Meter:
    def __init__(self):
        shader = (GLSL / 'gameplay_exposure.glsl').read_text(encoding='utf-8-sig')
        vertex, fragment = shader.split('/*[Fragment]*/')
        self.programs = []
        for definition in ('#define HISTOGRAM_PASS', '#define TARGET_PASS', ''):
            header = '#version 150 core\n' + definition + '\n'
            program = compile_program(
                [(GL_VERTEX, header + vertex.replace('/*[Vertex]*/', '')),
                 (GL_FRAGMENT, header + fragment)],
                definition or 'adapt'
            )
            self.programs.append(program)
            gl('glUseProgram', None, U)(program)
            for name, unit in (('u_TextureMap', 0), ('u_LevelsMap', 1)):
                gl('glUniform1i', None, I, I)(uloc(program, name), unit)

        vao = U()
        gl('glGenVertexArrays', None, I, P)(1, C.byref(vao))
        gl('glBindVertexArray', None, U)(vao)
        self.hdr = tex2d(64, 64)
        self.histogram = tex2d(8, 64, internal=RGBA16F)
        self.target = tex2d(1, 1)
        self.history = [tex2d(1, 1), tex2d(1, 1)]
        self.histogram_fbo = fbo([self.histogram])
        self.target_fbo = fbo([self.target])
        self.history_fbos = [fbo([image]) for image in self.history]
        self.index = 0

    def draw(self, stage, framebuffer, size, source, color):
        program = self.programs[stage]
        gl('glUseProgram', None, U)(program)
        gl('glBindFramebuffer', None, U, U)(FB, framebuffer)
        gl('glViewport', None, I, I, I, I)(0, 0, *size)
        bind(source, 0)
        uniform(program, 'u_Color', color)
        return program

    def measure(self, pixels, gamma=1.0, headroom=3.0, viewport=(0, 0, 1, 1)):
        bind(self.hdr, 0)
        gl('glTexSubImage2D', None, U, I, I, I, I, I, U, U, P)(
            0x0DE1, 0, 0, 0, 64, 64, 0x1908, 0x1406, pixels.ctypes.data_as(P)
        )
        program = self.draw(0, self.histogram_fbo, (8, 64), self.hdr, (gamma, 0, 0, 0))
        uniform(program, 'u_ViewInfo', viewport)
        gl('glDrawArrays', None, U, I, I)(4, 0, 3)
        self.draw(1, self.target_fbo, (1, 1), self.histogram, (headroom, 0, 0, -1))
        gl('glDrawArrays', None, U, I, I)(4, 0, 3)
        return read_color(self.target_fbo, 1, 1)[0, 0]

    def adapt(self, seconds=0, reset=False, bounds=(-2, 3), encoding=10):
        next_index = self.index ^ 1
        program = self.draw(
            2, self.history_fbos[next_index], (1, 1), self.target,
            (seconds, encoding, float(reset), 0)
        )
        bind(self.history[self.index], 1)
        uniform(program, 'u_AutoExposureMinMax', bounds)
        gl('glDrawArrays', None, U, I, I)(4, 0, 3)
        self.index = next_index

    def level(self, encoding=10):
        return float(read_color(self.history_fbos[self.index], 1, 1)[0, 0, 1] * 2 - 1) * encoding


def field(stops):
    return np.full((64, 64, 4), 2.0 ** stops, dtype=np.float32)


def near(actual, expected, tolerance=0.002):
    assert math.isfinite(actual) and abs(actual - expected) < tolerance, (actual, expected)


def run():
    meter = Meter()
    for gamma, encoding in ((1, 10), (2.2, 22), (2.2, 52.8)):
        near(meter.measure(field(-1 / gamma), gamma)[0], -1)
        meter.adapt(reset=True, encoding=encoding)
        near(meter.level(encoding), -1)
        meter.measure(field(-8 / gamma), gamma)
        meter.adapt(reset=True, encoding=encoding)
        near(meter.level(encoding), -2)
        meter.measure(field(7 / gamma), gamma)
        meter.adapt(reset=True, encoding=encoding)
        near(meter.level(encoding), 3)

    dark = field(-5)
    point = dark.copy()
    point[31:33, 31:33] = 2 ** 10
    near(meter.measure(point)[1], -5)
    near(meter.measure(point, viewport=(0, 0, 0.4, 0.4))[1], -5)
    bright = dark.copy()
    bright[:16] = 2 ** 4
    raw, target, upper, black = meter.measure(bright)
    assert raw < -3 and upper == 4 and target == 1 and black == 0, (raw, target, upper, black)
    meter.measure(field(3))
    meter.adapt(reset=True)
    black = np.zeros_like(dark)
    black[31:33, 31:33] = 2 ** 10
    assert meter.measure(black)[3] == 1
    meter.adapt(seconds=1)
    near(meter.level(), 3)
    meter.adapt(reset=True)
    near(meter.level(), -1)

    print('PASS GPU meter, both bounds, near-black guard, point source, large highlight and viewport')
    for start, end, tau in ((-2, 2, 0.20), (2, -2, 0.85)):
        curves = []
        for fps in (30, 60, 144):
            meter.measure(field(start))
            meter.adapt(reset=True)
            curve = [start]
            for frame in range(1, fps + 1):
                if frame == 1 or (frame - 1) % max(1, round(fps * 0.05)) == 0:
                    meter.measure(field(end))
                meter.adapt(seconds=1 / fps)
                if frame == 1:
                    assert abs(meter.level() - start) <= 8 / fps + 0.001
                if frame == fps // 2 or frame == fps:
                    curve.append(meter.level())
            curves.append(curve)
            print(f'{start:+g} to {end:+g}, {fps:3} FPS: {curve}')
        if tau == 0.85:
            near(curves[1][-1], end + (start - end) * math.exp(-1 / tau))
        assert max(c[-1] for c in curves) - min(c[-1] for c in curves) < 0.023, curves

    # A single bright sample and one frame of adaptation cannot cause a large step.
    meter.measure(field(-2))
    meter.adapt(reset=True)
    meter.measure(field(4))
    meter.adapt(seconds=1 / 60)
    assert -2 < meter.level() < -1.86
    paused = meter.level()
    meter.adapt(seconds=0)
    near(meter.level(), paused)
    # A re-enable/cut ignores the previous gain and the stale previous target.
    meter.measure(field(0))
    meter.adapt(reset=True)
    near(meter.level(), 0)
    near(0.25 * 2 ** -meter.level(), 0.25)
    assert gl('glGetError', U)() == 0
    print('PASS GPU adaptation at 30/60/144 FPS, flash, pause and clean reset')


if __name__ == '__main__':
    window, ctx = context(b'Rend2 gameplay exposure')
    try:
        run()
    finally:
        SDL.SDL_GL_DeleteContext(ctx)
        SDL.SDL_DestroyWindow(window)
        SDL.SDL_Quit()
