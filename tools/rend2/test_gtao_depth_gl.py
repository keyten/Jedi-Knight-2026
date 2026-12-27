"""Check the production GTAO half-resolution depth pass on a hidden GL context."""
import ctypes as C
from pathlib import Path

import numpy as np

from test_watersurface_gl import (context, compile_program, tex2d, fbo, read_color,
    bind, gl, uloc, SDL, U, I, F, GL_VERTEX, GL_FRAGMENT, R32F, RED)


def main():
    window, ctx = context(b'GTAO depth')
    try:
        vao = U()
        gl('glGenVertexArrays', None, I, C.POINTER(U))(1, C.byref(vao))
        gl('glBindVertexArray', None, U)(vao)
        path = Path(__file__).resolve().parents[2] / 'shared/rd-rend2/glsl/gtao_depth.glsl'
        vs, fs = path.read_text().split('/*[Fragment]*/')
        header = '#version 150 core\n#define LINEARIZE\n'
        prog = compile_program([(GL_VERTEX, header + vs), (GL_FRAGMENT, header + fs)], 'GTAO depth')
        gl('glUseProgram', None, U)(prog)
        uniform = gl('glUniform4f', None, I, F, F, F, F)
        uniform(uloc(prog, 'u_AODepthParams'), -2, -1.00048828125, 4096, 4095)
        uniform(uloc(prog, 'u_AOSettings'), 1, 0, 0, 0)

        # Hardware depth varies linearly across an inclined plane. The
        # bottom row straddles a silhouette, a weapon and the sky.
        y, x = np.indices((6, 8))
        d = (0.9 + x * 0.0004 + y * 0.0002).astype(np.float32)
        d[4:] = [0.9, 0.99, 0.9, 0.99, 0.2, 0.9, 0.9, 1.0]
        target = fbo([tex2d(4, 3)])
        bind(0, tex2d(8, 6, R32F, RED, data=d))
        gl('glViewport', None, I, I, I, I)(0, 0, 4, 3)
        gl('glDrawArrays', None, U, I, I)(4, 0, 3)
        z = read_color(target, 4, 3)[:, :, 0]
        center = d[:4].reshape(2, 2, 4, 2).mean(axis=(1, 3))
        np.testing.assert_allclose(z[:2], 1 / (1 + 1 / 4096 - center), rtol=2e-6)
        np.testing.assert_allclose(z[2, :3], [1 / (0.1 + 1 / 4096), 1 / (0.01 + 1 / 4096), -1], rtol=2e-6)
        assert z[2, 3] >= 4095
        assert gl('glGetError', U)() == 0
    finally:
        SDL.SDL_GL_DeleteContext(ctx)
        SDL.SDL_DestroyWindow(window)
        SDL.SDL_Quit()


if __name__ == '__main__':
    main()
