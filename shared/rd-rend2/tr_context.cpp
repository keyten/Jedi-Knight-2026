// Context negotiation belongs to the renderer so older engines can load it.
#include "tr_local.h"
#include <SDL.h>

bool GLimp_ResizableWindow()
{
	SDL_Window *window = SDL_GL_GetCurrentWindow();
	return window && (SDL_GetWindowFlags(window) & SDL_WINDOW_RESIZABLE);
}

// Keep the scene, UI and temporal history in render pixels. Only the final
// copy follows the drawable, including monitor changes and high-DPI windows.
void GLimp_PresentFrame()
{
	if (!tr.presentFbo)
		return;

	int width, height;
	SDL_GL_GetDrawableSize(SDL_GL_GetCurrentWindow(), &width, &height);
	if (width <= 0 || height <= 0)
		return;

	const int w = tr.presentFbo->width, h = tr.presentFbo->height;
	const double scale = Q_min(double(width) / w, double(height) / h);
	const int outW = Q_max(1, int(w * scale + 0.5));
	const int outH = Q_max(1, int(h * scale + 0.5));
	const int x = (width - outW) / 2, y = (height - outH) / 2;

	const GLboolean scissor = qglIsEnabled(GL_SCISSOR_TEST);
	qglDisable(GL_SCISSOR_TEST);
	qglBindFramebuffer(GL_READ_FRAMEBUFFER, tr.presentFbo->frameBuffer);
	qglBindFramebuffer(GL_DRAW_FRAMEBUFFER, 0);
	if (outW != width || outH != height)
	{
		const GLfloat black[] = { 0, 0, 0, 1 };
		qglClearBufferfv(GL_COLOR, 0, black);
	}
	qglBlitFramebuffer(0, 0, w, h, x, y, x + outW, y + outH, GL_COLOR_BUFFER_BIT,
		outW == w && outH == h ? GL_NEAREST : GL_LINEAR);
	qglBindFramebuffer(GL_FRAMEBUFFER,
		glState.currentFBO ? glState.currentFBO->frameBuffer : tr.presentFbo->frameBuffer);
	if (scissor)
		qglEnable(GL_SCISSOR_TEST);
}

// Called from the window thread between loading tasks, including shader
// helper waits where no frame is presented. Leave input and quit events
// queued for IN_ProcessEvents so game code cannot re-enter the loader.
void GLimp_PumpLoadingEvents()
{
	static Uint32 lastPump;
	const Uint32 now = SDL_GetTicks();
	if (now - lastPump < 16)
		return;
	lastPump = now;

	SDL_Window *window = SDL_GL_GetCurrentWindow();
	if (!window)
		return;

	const Uint32 before = SDL_GetWindowFlags(window);
	SDL_PumpEvents();
	// SDL usually minimizes exclusive fullscreen on focus loss itself.
	// Only intervene on the transition, never while restoring the window.
	if ((before & SDL_WINDOW_INPUT_FOCUS) &&
		(before & SDL_WINDOW_FULLSCREEN_DESKTOP) == SDL_WINDOW_FULLSCREEN &&
		!(SDL_GetWindowFlags(window) & (SDL_WINDOW_INPUT_FOCUS | SDL_WINDOW_MINIMIZED)) &&
		SDL_GetHintBoolean(SDL_HINT_VIDEO_MINIMIZE_ON_FOCUS_LOSS, SDL_TRUE))
		SDL_MinimizeWindow(window);
}

void GLimp_ConfigureContext(windowDesc_t *desc)
{
	if (desc->gl.majorVersion != 4 || desc->gl.minorVersion != 3)
		return;

	// WIN_Init in older engines fails fatally, so probe before calling it.
	// No probe GL objects or function pointers survive into the real context.
	SDL_Window *previousWindow = SDL_GL_GetCurrentWindow();
	SDL_GLContext previousContext = SDL_GL_GetCurrentContext();
	const bool ownsVideo = !SDL_WasInit(SDL_INIT_VIDEO);
	bool supported = false;
	if (!ownsVideo || SDL_InitSubSystem(SDL_INIT_VIDEO) == 0)
	{
		SDL_GL_ResetAttributes();
		SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 4);
		SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 3);
		SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_CORE);
		SDL_GL_SetAttribute(SDL_GL_CONTEXT_FLAGS,
			(desc->gl.contextFlags & GLCONTEXT_DEBUG) ? SDL_GL_CONTEXT_DEBUG_FLAG : 0);
		SDL_GL_SetAttribute(SDL_GL_SHARE_WITH_CURRENT_CONTEXT, 0);
		SDL_Window *probeWindow = SDL_CreateWindow("Rend2 OpenGL probe",
			SDL_WINDOWPOS_UNDEFINED, SDL_WINDOWPOS_UNDEFINED, 32, 32,
			SDL_WINDOW_OPENGL | SDL_WINDOW_HIDDEN);
		if (probeWindow)
		{
			SDL_GLContext probeContext = SDL_GL_CreateContext(probeWindow);
			if (probeContext)
			{
				// A successful request should already guarantee this. Verify the
				// actual context in case a driver silently supplies an older one.
				typedef void (APIENTRY *GetIntegerProc)(GLenum, GLint *);
				GetIntegerProc getInteger = (GetIntegerProc)SDL_GL_GetProcAddress("glGetIntegerv");
				GLint major = 0, minor = 0, profile = 0;
				if (getInteger)
				{
					getInteger(GL_MAJOR_VERSION, &major);
					getInteger(GL_MINOR_VERSION, &minor);
					getInteger(GL_CONTEXT_PROFILE_MASK, &profile);
					supported = (major > 4 || (major == 4 && minor >= 3)) &&
						(profile & GL_CONTEXT_CORE_PROFILE_BIT);
				}
				SDL_GL_DeleteContext(probeContext);
			}
			else
				ri.Printf(PRINT_ALL, "OpenGL 4.3 probe failed: %s\n", SDL_GetError());
			SDL_DestroyWindow(probeWindow);
		}
		else
			ri.Printf(PRINT_ALL, "OpenGL 4.3 probe window failed: %s\n", SDL_GetError());

		if (previousContext && SDL_GL_MakeCurrent(previousWindow, previousContext) != 0)
			ri.Printf(PRINT_WARNING, "Could not restore OpenGL context after probe: %s\n", SDL_GetError());
		SDL_GL_ResetAttributes();
		if (ownsVideo)
			SDL_QuitSubSystem(SDL_INIT_VIDEO);
	}
	else
		ri.Printf(PRINT_ALL, "OpenGL 4.3 probe video initialization failed: %s\n", SDL_GetError());

	if (supported)
		ri.Printf(PRINT_ALL, "Renderer probe: OpenGL 4.3 Core available.\n");
	else
	{
		desc->gl.majorVersion = 3;
		desc->gl.minorVersion = 2;
		ri.Printf(PRINT_ALL, "Renderer probe: falling back to OpenGL 3.2 Core.\n");
	}
}
