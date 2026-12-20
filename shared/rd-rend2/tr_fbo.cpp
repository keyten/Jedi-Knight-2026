/*
===========================================================================
Copyright (C) 2006 Kirk Barnes
Copyright (C) 2006-2008 Robert Beckebans <trebor_7@users.sourceforge.net>

This file is part of XreaL source code.

XreaL source code is free software; you can redistribute it
and/or modify it under the terms of the GNU General Public License as
published by the Free Software Foundation; either version 2 of the License,
or (at your option) any later version.

XreaL source code is distributed in the hope that it will be
useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with XreaL source code; if not, write to the Free Software
Foundation, Inc., 51 Franklin St, Fifth Floor, Boston, MA  02110-1301  USA
===========================================================================
*/
// tr_fbo.c
#include "tr_local.h"

/*
=============
R_CheckFBO
=============
*/
qboolean R_CheckFBO(const FBO_t * fbo)
{
	int             code;
	int             id;

	qglGetIntegerv(GL_FRAMEBUFFER_BINDING, &id);
	qglBindFramebuffer(GL_FRAMEBUFFER, fbo->frameBuffer);

	code = qglCheckFramebufferStatus(GL_FRAMEBUFFER);

	qglBindFramebuffer(GL_FRAMEBUFFER, id);

	if(code == GL_FRAMEBUFFER_COMPLETE)
	{
		return qtrue;
	}

	// an error occured
	switch (code)
	{
		case GL_FRAMEBUFFER_COMPLETE:
			break;

		case GL_FRAMEBUFFER_UNSUPPORTED:
			ri.Printf(PRINT_WARNING, "R_CheckFBO: (%s) Unsupported framebuffer format\n", fbo->name);
			break;

		case GL_FRAMEBUFFER_UNDEFINED:
			ri.Printf(PRINT_WARNING, "R_CheckFBO: (%s) Default framebuffer was checked, but does not exist\n", fbo->name);
			break;

		case GL_FRAMEBUFFER_INCOMPLETE_ATTACHMENT:
			ri.Printf(PRINT_WARNING, "R_CheckFBO: (%s) Framebuffer incomplete attachment\n", fbo->name);
			break;

		case GL_FRAMEBUFFER_INCOMPLETE_MISSING_ATTACHMENT:
			ri.Printf(PRINT_WARNING, "R_CheckFBO: (%s) Framebuffer incomplete, no attachments attached\n", fbo->name);
			break;

		case GL_FRAMEBUFFER_INCOMPLETE_MULTISAMPLE:
			ri.Printf(PRINT_WARNING, "R_CheckFBO: (%s) Framebuffer incomplete, mismatched multisampling values\n", fbo->name);
			break;

		case GL_FRAMEBUFFER_INCOMPLETE_LAYER_TARGETS:
			ri.Printf(PRINT_WARNING, "R_CheckFBO: (%s) Framebuffer incomplete, mismatched layer targets\n",
					  fbo->name);
			break;

		case GL_FRAMEBUFFER_INCOMPLETE_DRAW_BUFFER:
			ri.Printf(PRINT_WARNING, "R_CheckFBO: (%s) Framebuffer incomplete, missing draw buffer\n", fbo->name);
			break;

		case GL_FRAMEBUFFER_INCOMPLETE_READ_BUFFER:
			ri.Printf(PRINT_WARNING, "R_CheckFBO: (%s) Framebuffer incomplete, missing read buffer\n", fbo->name);
			break;

		default:
			ri.Printf(PRINT_WARNING, "R_CheckFBO: (%s) unknown error 0x%X\n", fbo->name, code);
			//ri.Error(ERR_FATAL, "R_CheckFBO: (%s) unknown error 0x%X", fbo->name, code);
			//assert(0);
			break;
	}

	return qfalse;
}

/*
============
FBO_Create
============
*/
FBO_t          *FBO_Create(const char *name, int width, int height)
{
	FBO_t          *fbo;

	if(strlen(name) >= MAX_QPATH)
	{
		ri.Error(ERR_DROP, "FBO_Create: \"%s\" is too long", name);
	}

	if(width <= 0 || width > glRefConfig.maxRenderbufferSize)
	{
		ri.Error(ERR_DROP, "FBO_Create: bad width %i", width);
	}

	if(height <= 0 || height > glRefConfig.maxRenderbufferSize)
	{
		ri.Error(ERR_DROP, "FBO_Create: bad height %i", height);
	}

	if(tr.numFBOs == MAX_FBOS)
	{
		ri.Error(ERR_DROP, "FBO_Create: MAX_FBOS hit");
	}

	fbo = tr.fbos[tr.numFBOs] = (FBO_t *)Hunk_Alloc(sizeof(*fbo), h_low);
	Q_strncpyz(fbo->name, name, sizeof(fbo->name));
	fbo->index = tr.numFBOs++;
	fbo->width = width;
	fbo->height = height;

	qglGenFramebuffers(1, &fbo->frameBuffer);

	FBO_Bind(fbo);
	if (glRefConfig.annotateResources) qglObjectLabel(GL_FRAMEBUFFER, fbo->frameBuffer, -1, name);

	return fbo;
}

void FBO_CreateBuffer(FBO_t *fbo, int format, int index, int multisample)
{
	uint32_t *pRenderBuffer;
	GLenum attachment;
	qboolean absent;

	switch(format)
	{
		case GL_RG16F:
		case GL_RGB10_A2:
		case GL_RGB:
		case GL_RGBA:
		case GL_RGB8:
		case GL_RGBA8:
		case GL_RGB16F:
		case GL_RGBA16F:
		case GL_RGB32F:
		case GL_RGBA32F:
			fbo->colorFormat = format;
			pRenderBuffer = &fbo->colorBuffers[index];
			attachment = GL_COLOR_ATTACHMENT0 + index;
			break;

		case GL_DEPTH_COMPONENT:
		case GL_DEPTH_COMPONENT16:
		case GL_DEPTH_COMPONENT24:
		case GL_DEPTH_COMPONENT32:
			fbo->depthFormat = format;
			pRenderBuffer = &fbo->depthBuffer;
			attachment = GL_DEPTH_ATTACHMENT;
			break;

		case GL_STENCIL_INDEX:
		case GL_STENCIL_INDEX1:
		case GL_STENCIL_INDEX4:
		case GL_STENCIL_INDEX8:
		case GL_STENCIL_INDEX16:
			fbo->stencilFormat = format;
			pRenderBuffer = &fbo->stencilBuffer;
			attachment = GL_STENCIL_ATTACHMENT;
			break;

		case GL_DEPTH_STENCIL:
		case GL_DEPTH24_STENCIL8:
			fbo->packedDepthStencilFormat = format;
			pRenderBuffer = &fbo->packedDepthStencilBuffer;
			attachment = 0; // special for stencil and depth
			break;

		default:
			ri.Printf(PRINT_WARNING, "FBO_CreateBuffer: invalid format %d\n", format);
			return;
	}

	absent = (qboolean)(*pRenderBuffer == 0);
	if (absent)
		qglGenRenderbuffers(1, pRenderBuffer);

	qglBindRenderbuffer(GL_RENDERBUFFER, *pRenderBuffer);
	if (multisample)
	{
		qglRenderbufferStorageMultisample(GL_RENDERBUFFER, multisample, format, fbo->width, fbo->height);
	}
	else
	{
		qglRenderbufferStorage(GL_RENDERBUFFER, format, fbo->width, fbo->height);
	}

	if(absent)
	{
		if (attachment == 0)
		{
			qglFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,   GL_RENDERBUFFER, *pRenderBuffer);
			qglFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_STENCIL_ATTACHMENT, GL_RENDERBUFFER, *pRenderBuffer);
		}
		else
			qglFramebufferRenderbuffer(GL_FRAMEBUFFER, attachment, GL_RENDERBUFFER, *pRenderBuffer);
	}

	if (glRefConfig.annotateResources) qglObjectLabel(GL_RENDERBUFFER, *pRenderBuffer, -1, va("%s_%i_MS%i", fbo->name, index, multisample));
}


/*
=================
R_AttachFBOTexture1D
=================
*/
void R_AttachFBOTexture1D(int texId, int index)
{
	if(index < 0 || index >= glRefConfig.maxColorAttachments)
	{
		ri.Printf(PRINT_WARNING, "R_AttachFBOTexture1D: invalid attachment index %i\n", index);
		return;
	}

	qglFramebufferTexture1D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0 + index, GL_TEXTURE_1D, texId, 0);
}

/*
=================
R_AttachFBOTexture2D
=================
*/
void R_AttachFBOTexture2D(int target, int texId, int index)
{
	if (target != GL_TEXTURE_2D &&
		(target < GL_TEXTURE_CUBE_MAP_POSITIVE_X ||
		 target > GL_TEXTURE_CUBE_MAP_NEGATIVE_Z))
	{
		ri.Printf(PRINT_WARNING, "R_AttachFBOTexture2D: invalid target %i\n", target);
		return;
	}

	if (index < 0 || index >= glRefConfig.maxColorAttachments)
	{
		ri.Printf(PRINT_WARNING, "R_AttachFBOTexture2D: invalid attachment index %i\n", index);
		return;
	}

	qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0 + index, target, texId, 0);
}

/*
=================
R_AttachFBOTexture3D
=================
*/
void R_AttachFBOTexture3D(int texId, int index, int zOffset)
{
	if(index < 0 || index >= glRefConfig.maxColorAttachments)
	{
		ri.Printf(PRINT_WARNING, "R_AttachFBOTexture3D: invalid attachment index %i\n", index);
		return;
	}

	qglFramebufferTexture3D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0 + index, GL_TEXTURE_3D, texId, 0, zOffset);
}

/*
=================
R_AttachFBOTextureDepth
=================
*/
void R_AttachFBOTextureDepth(int texId)
{
	qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, texId, 0);
}

/*
=================
R_AttachFBOTexturePackedDepthStencil
=================
*/
void R_AttachFBOTexturePackedDepthStencil(int texId)
{
	qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_STENCIL_ATTACHMENT, GL_TEXTURE_2D, texId, 0);
}

void FBO_AttachTextureImage(image_t *img, int index)
{
	if (!glState.currentFBO)
	{
		ri.Printf(PRINT_WARNING, "FBO: attempted to attach a texture image with no FBO bound!\n");
		return;
	}

	R_AttachFBOTexture2D(GL_TEXTURE_2D, img->texnum, index);

	glState.currentFBO->colorImage[index] = img;
	glState.currentFBO->colorBuffers[index] = img->texnum;
}

static void FBO_SetupDrawBuffers()
{
	if (!glState.currentFBO)
	{
		ri.Printf(PRINT_WARNING, "FBO: attempted to attach a texture image with no FBO bound!\n");
		return;
	}

	FBO_t *currentFBO = glState.currentFBO;
	int numBuffers = 0;
	GLenum bufs[8];

	// attachments may leave gaps (renderFbo without the SSR attachments of
	// the screen-space passes, see SCREEN_ATTACHMENT_*): GL_NONE there
	for ( int i = 0; i < 8; i++ )
	{
		if ( currentFBO->colorBuffers[i] != 0 )
			numBuffers = i + 1;
	}

	if ( numBuffers == 0 )
	{
		qglDrawBuffer (GL_NONE);
	}
	else
	{
		for ( int i = 0; i < numBuffers; i++ )
		{
			bufs[i] = currentFBO->colorBuffers[i] != 0 ? GL_COLOR_ATTACHMENT0 + i : GL_NONE;
		}

		qglDrawBuffers (numBuffers, bufs);
	}
}

// the GL name of the "window" framebuffer: tr.presentFbo with r_offscreenPresent
static GLuint FBO_WindowFramebuffer(void)
{
	return tr.presentFbo ? tr.presentFbo->frameBuffer : 0;
}

/*
============
FBO_Bind
============
*/
void FBO_Bind(FBO_t * fbo)
{
	if (glState.currentFBO == fbo)
		return;

	if (r_logFile->integer)
	{
		// don't just call LogComment, or we will get a call to va() every frame!
		if (fbo)
			GLimp_LogComment(va("--- FBO_Bind( %s ) ---\n", fbo->name));
		else
			GLimp_LogComment("--- FBO_Bind ( NULL ) ---\n");
	}

	if (!fbo)
	{
		qglBindFramebuffer(GL_FRAMEBUFFER, FBO_WindowFramebuffer());
		glState.currentFBO = NULL;
	}
	else
	{
		qglBindFramebuffer(GL_FRAMEBUFFER, fbo->frameBuffer);
		glState.currentFBO = fbo;
	}
}

/*
============
FBO_Init
============
*/
void FBO_Init(void)
{
	int             i;
	int             hdrFormat, multisample;

	ri.Printf(PRINT_ALL, "------- FBO_Init -------\n");

	tr.numFBOs = 0;

	GL_CheckErrors();

	R_IssuePendingRenderCommands();
	// All cached point/spot depth resides in FBO-owned texture storage.
	R_ShadowCacheInvalidate();

/*	if(glRefConfig.textureNonPowerOfTwo)
	{
		width = glConfig.vidWidth;
		height = glConfig.vidHeight;
	}
	else
	{
		width = NextPowerOfTwo(glConfig.vidWidth);
		height = NextPowerOfTwo(glConfig.vidHeight);
	} */

	hdrFormat = GL_RGBA8;
	if (r_hdr->integer)
	{
		hdrFormat = GL_RGBA16F;
	}

	qglGetIntegerv(GL_MAX_SAMPLES, &multisample);

	if (r_ext_framebuffer_multisample->integer < multisample)
	{
		multisample = r_ext_framebuffer_multisample->integer;
	}

	if (multisample < 2)
		multisample = 0;

	if (multisample != r_ext_framebuffer_multisample->integer)
	{
		ri.Cvar_SetValue("r_ext_framebuffer_multisample", (float)multisample);
	}

	// r_<feature>Compare split screens copy renderFbo color (tr_compare.cpp)
	tr.compareFbo = NULL;
	tr.compareFboFormat = hdrFormat;
	tr.compareFboSamples = multisample;

	// only create a render FBO if we need to resolve MSAA or do HDR
	// otherwise just render straight to the screen (tr.renderFbo = NULL)
	if (multisample)
	{
		tr.renderFbo = FBO_Create(
			"_render", tr.renderDepthImage->width,
			tr.renderDepthImage->height);

		FBO_Bind(tr.renderFbo);
		FBO_CreateBuffer(tr.renderFbo, hdrFormat, 0, multisample);
		FBO_CreateBuffer(tr.renderFbo, hdrFormat, 1, multisample);
		R_AttachScreenSpaceRenderTargets(tr.renderFbo, multisample);
		FBO_CreateBuffer(tr.renderFbo, GL_DEPTH24_STENCIL8, 0, multisample);
		FBO_SetupDrawBuffers();

		R_CheckFBO(tr.renderFbo);

		tr.msaaResolveFbo = FBO_Create(
			"_msaaResolve", tr.renderDepthImage->width,
			tr.renderDepthImage->height);

		FBO_Bind(tr.msaaResolveFbo);
		FBO_AttachTextureImage(tr.renderImage, 0);
		FBO_AttachTextureImage(tr.glowImage, 1);
		R_AttachScreenSpaceRenderTargets(tr.msaaResolveFbo, 0);
		R_AttachFBOTexturePackedDepthStencil(tr.renderDepthImage->texnum);
		FBO_SetupDrawBuffers();

		R_CheckFBO(tr.msaaResolveFbo);
	}
	else
	{
		tr.renderFbo = FBO_Create(
			"_render", tr.renderDepthImage->width,
			tr.renderDepthImage->height);

		FBO_Bind(tr.renderFbo);
		FBO_AttachTextureImage(tr.renderImage, 0);
		FBO_AttachTextureImage(tr.glowImage, 1);
		R_AttachScreenSpaceRenderTargets(tr.renderFbo, 0);
		R_AttachFBOTexturePackedDepthStencil(tr.renderDepthImage->texnum);
		FBO_SetupDrawBuffers();

		R_CheckFBO(tr.renderFbo);
	}

	// clear render buffer
	// this fixes the corrupt screen bug with r_hdr 1 on older hardware
	FBO_Bind(tr.renderFbo);
	qglClearColor( 0.f, 0.f, 0.f, 1 );
	qglClear( GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT );

	// glow buffers
	{
		for ( size_t i = 0; i < ARRAY_LEN(tr.glowImageScaled); i++ )
		{
			tr.glowFboScaled[i] = FBO_Create(
				va("_glowScaled%d", i), tr.glowImageScaled[i]->width,
				tr.glowImageScaled[i]->height);

			FBO_Bind (tr.glowFboScaled[i]);
			FBO_AttachTextureImage (tr.glowImageScaled[i], 0);
			FBO_SetupDrawBuffers();

			R_CheckFBO (tr.glowFboScaled[i]);
		}
	}

	if (tr.velocityImage != nullptr)
	{
		if (multisample)
		{
			tr.depthVelocityFbo = FBO_Create(
				"_velocity", tr.renderDepthImage->width,
				tr.renderDepthImage->height);

			FBO_Bind(tr.depthVelocityFbo);
			FBO_CreateBuffer(tr.depthVelocityFbo, GL_RG16F, 0, multisample);
			qglFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, tr.renderFbo->packedDepthStencilBuffer);
			qglFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_STENCIL_ATTACHMENT, GL_RENDERBUFFER, tr.renderFbo->packedDepthStencilBuffer);
			FBO_SetupDrawBuffers();

			R_CheckFBO(tr.depthVelocityFbo);

			tr.msaaResolveVelocityFbo = FBO_Create(
				"_msaaVelocityResolve", tr.renderDepthImage->width,
				tr.renderDepthImage->height);

			FBO_Bind(tr.msaaResolveVelocityFbo);
			FBO_AttachTextureImage(tr.velocityImage, 0);
			FBO_SetupDrawBuffers();

			R_CheckFBO(tr.msaaResolveVelocityFbo);
		}
		else
		{
			tr.depthVelocityFbo = FBO_Create(
				"_velocity", tr.renderDepthImage->width,
				tr.renderDepthImage->height);

			FBO_Bind(tr.depthVelocityFbo);
			FBO_AttachTextureImage(tr.velocityImage, 0);
			R_AttachFBOTexturePackedDepthStencil(tr.renderDepthImage->texnum);
			FBO_SetupDrawBuffers();

			R_CheckFBO(tr.depthVelocityFbo);
		}
	}

	if (r_smaa->integer)
	{
		tr.smaaEdgeFbo = FBO_Create(
			"_smaaEdge", tr.smaaEdgeImage->width,
			tr.smaaEdgeImage->height);
		FBO_Bind(tr.smaaEdgeFbo);
		FBO_AttachTextureImage(tr.smaaEdgeImage, 0);
		FBO_SetupDrawBuffers();
		R_CheckFBO(tr.smaaEdgeFbo);

		tr.smaaBlendFbo = FBO_Create(
			"_smaaBlend", tr.smaaBlendImage->width,
			tr.smaaBlendImage->height);
		FBO_Bind(tr.smaaBlendFbo);
		FBO_AttachTextureImage(tr.smaaBlendImage, 0);
		FBO_SetupDrawBuffers();
		R_CheckFBO(tr.smaaBlendFbo);
	}

	if (r_smaa->integer == 2)
	{
		tr.smaaResolveFbo = FBO_Create(
			"_smaaResolve", tr.smaaResolveImage->width,
			tr.smaaResolveImage->height);
		FBO_Bind(tr.smaaResolveFbo);
		FBO_AttachTextureImage(tr.smaaResolveImage, 0);
		FBO_SetupDrawBuffers();
		R_CheckFBO(tr.smaaResolveFbo);

		tr.temporalResolveFbo = FBO_Create(
			"_temporalResolve", tr.temporalResolveImage->width,
			tr.temporalResolveImage->height);
		FBO_Bind(tr.temporalResolveFbo);
		FBO_AttachTextureImage(tr.temporalResolveImage, 0);
		FBO_SetupDrawBuffers();
		R_CheckFBO(tr.temporalResolveFbo);

		tr.historyFbo = FBO_Create(
			"_history", tr.historyImage->width,
			tr.historyImage->height);
		FBO_Bind(tr.historyFbo);
		FBO_AttachTextureImage(tr.historyImage, 0);
		FBO_SetupDrawBuffers();
		R_CheckFBO(tr.historyFbo);
	}

	// screen-space reflection / GI targets (tr_screenspace.cpp)
	R_CreateScreenSpaceFBOs();
	R_CreateSSDMFBOs();
	R_CreateRockEdgeFBOs();

	// modern water surface: copy of the scene under the water (tr_watersurface.cpp)
	R_CreateWaterSurfaceFBOs();
	R_CreateParticleFBOs();

	// froxel volumetric fog (tr_volumetric.cpp)
	R_CreateVolumetricFBOs();

	// long range atmosphere: LUT passes and composite (tr_atmosphere.cpp)
	R_CreateAtmosphereFBOs();

	// volumetric clouds: march, history, shadow map (tr_clouds.cpp)
	R_CreateCloudFBOs();

	// persistent foliage bend field (tr_foliagefield.cpp)
	R_CreateFoliageFieldFBOs();

	// low-frequency persistent world wetness (tr_weather.cpp)
	R_CreateWeatherWetnessFBOs();
	// rain-impact driven puddle wave field (tr_weather.cpp)
	R_CreateWeatherRippleFBOs();

	// motion blur output (tr_motionblur.cpp)
	tr.motionBlurFbo = NULL;
	if (tr.motionBlurImage != NULL)
	{
		tr.motionBlurFbo = FBO_Create(
			"_motionBlur", tr.motionBlurImage->width,
			tr.motionBlurImage->height);
		FBO_Bind(tr.motionBlurFbo);
		FBO_AttachTextureImage(tr.motionBlurImage, 0);
		FBO_SetupDrawBuffers();
		R_CheckFBO(tr.motionBlurFbo);
	}

	// lens rain output (tr_rainlens.cpp)
	tr.rainLensFbo = NULL;
	if (tr.rainLensImage != NULL)
	{
		tr.rainLensFbo = FBO_Create(
			"_rainLens", tr.rainLensImage->width,
			tr.rainLensImage->height);
		FBO_Bind(tr.rainLensFbo);
		FBO_AttachTextureImage(tr.rainLensImage, 0);
		FBO_SetupDrawBuffers();
		R_CheckFBO(tr.rainLensFbo);
	}
	tr.rainLensFieldFbo = NULL;
	if (tr.rainLensFieldImage != NULL)
	{
		tr.rainLensFieldFbo = FBO_Create(
			"_rainLensField", tr.rainLensFieldImage->width,
			tr.rainLensFieldImage->height);
		FBO_Bind(tr.rainLensFieldFbo);
		FBO_AttachTextureImage(tr.rainLensFieldImage, 0);
		FBO_SetupDrawBuffers();
		R_CheckFBO(tr.rainLensFieldFbo);
	}
	tr.rainLensFilmFieldFbo = NULL;
	if (tr.rainLensFilmFieldImage != NULL)
	{
		tr.rainLensFilmFieldFbo = FBO_Create(
			"_rainLensFilmField", tr.rainLensFilmFieldImage->width,
			tr.rainLensFilmFieldImage->height);
		FBO_Bind(tr.rainLensFilmFieldFbo);
		FBO_AttachTextureImage(tr.rainLensFilmFieldImage, 0);
		FBO_SetupDrawBuffers();
		R_CheckFBO(tr.rainLensFilmFieldFbo);
	}
	tr.rainLensMipFbo = NULL;
	if (tr.rainLensMipImage != NULL)
	{
		tr.rainLensMipFbo = FBO_Create(
			"_rainLensMip", tr.rainLensMipImage->width,
			tr.rainLensMipImage->height);
		FBO_Bind(tr.rainLensMipFbo);
		FBO_AttachTextureImage(tr.rainLensMipImage, 0);
		FBO_SetupDrawBuffers();
		R_CheckFBO(tr.rainLensMipFbo);
	}

	if (r_drawSunRays->integer)
	{
		tr.sunRaysFbo = FBO_Create(
			"_sunRays", tr.renderDepthImage->width,
			tr.renderDepthImage->height);

		FBO_Bind(tr.sunRaysFbo);
		FBO_AttachTextureImage(tr.sunRaysImage, 0);
		R_AttachFBOTextureDepth(tr.renderDepthImage->texnum);
		FBO_SetupDrawBuffers();

		R_CheckFBO(tr.sunRaysFbo);
	}

#if MAX_DRAWN_PSHADOWS > 0
	if (tr.pshadowArrayImage != NULL)
	{
		for( i = 0; i < MAX_DRAWN_PSHADOWS; i++)
		{
			tr.pshadowFbos[i] = FBO_Create(
				va("_shadowmap%i", i), tr.pshadowArrayImage->width,
				tr.pshadowArrayImage->height);

			FBO_Bind(tr.pshadowFbos[i]);
			qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, tr.pshadowArrayImage->texnum, 0, i);
			qglDrawBuffer(GL_NONE);
			qglReadBuffer(GL_NONE);
			R_CheckFBO(tr.pshadowFbos[i]);
		}

	}
#endif

	if (r_dlightMode->integer >= 2)
	{
		for (i = 0; i < MAX_DLIGHTS * 6; i++)
		{
			tr.shadowCubeFbo[i] = FBO_Create(va("_shadowCubeFbo_%i", i), DSHADOW_MAP_SIZE, DSHADOW_MAP_SIZE);
			FBO_Bind(tr.shadowCubeFbo[i]);
			qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, tr.pointShadowArrayImage->texnum, 0, i);
			qglDrawBuffer(GL_NONE);
			qglReadBuffer(GL_NONE);
			R_CheckFBO(tr.shadowCubeFbo[i]);
		}

		// r_shadowLayered: per cube slot a layered FBO on a view of its 6
		// layers, so one glClear and one bind serve the whole cube
		GLint immutable = GL_FALSE;
		if (R_HasModernFeatures(MODERN_VS_LAYER))
		{
			GL_Bind(tr.pointShadowArrayImage);
			qglGetTexParameteriv(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_IMMUTABLE_FORMAT, &immutable);
		}
		// Only LIGHT_VECTOR shaders use the raw view. The normal comparison
		// sampler remains intact for all other receivers.
		if (immutable && R_SceneGridRequested() && r_lightSceneObjectDirect->integer &&
			r_lightSceneObjectSpotPCSS->integer == 2 && r_dlightMode->integer == 2)
		{
			auto &raw = tr.objectSpotDepth;
			raw.flags = IMGFLAG_2D_ARRAY;
			qglGenTextures(1, &raw.texnum);
			qglTextureView(raw.texnum, GL_TEXTURE_2D_ARRAY, tr.pointShadowArrayImage->texnum,
				tr.pointShadowArrayImage->internalFormat, 0, 1, 0, MAX_DLIGHTS*6);
			if (qglIsTexture(raw.texnum))
			{
				GL_BindToTMU(&raw, 0);
				qglTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
				qglTexParameteri(GL_TEXTURE_2D_ARRAY, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
				ri.Printf(PRINT_ALL, "Object spot PCSS: shared depth view, quality %d\n",
					r_lightSceneObjectSpotPCSS->integer);
			}
			else
			{
				qglDeleteTextures(1, &raw.texnum);
				raw.texnum = 0;
			}
		}
		if (immutable && tr.numFBOs + MAX_DLIGHTS <= MAX_FBOS)
		{
			for (i = 0; i < MAX_DLIGHTS; i++)
			{
				qglGenTextures(1, &tr.shadowCubeViewTex[i]);
				qglTextureView(tr.shadowCubeViewTex[i], GL_TEXTURE_2D_ARRAY, tr.pointShadowArrayImage->texnum,
					tr.pointShadowArrayImage->internalFormat, 0, 1, i * 6, 6);
				tr.shadowCubeLayerFbo[i] = FBO_Create(va("_shadowCubeLayerFbo_%i", i), DSHADOW_MAP_SIZE, DSHADOW_MAP_SIZE);
				FBO_Bind(tr.shadowCubeLayerFbo[i]);
				qglFramebufferTexture(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, tr.shadowCubeViewTex[i], 0);
				qglDrawBuffer(GL_NONE);
				qglReadBuffer(GL_NONE);
				R_CheckFBO(tr.shadowCubeLayerFbo[i]);
			}
		}
	}
	if (tr.ltcShadowArrayImage)
	{
		tr.ltcShadowScratchFbo = FBO_Create("_ltcShadowScratch",
			LTC_STATIC_SHADOW_SIZE, LTC_STATIC_SHADOW_SIZE);
		FBO_Bind(tr.ltcShadowScratchFbo);
		qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
			tr.ltcShadowArrayImage->texnum, 0, 0);
		qglDrawBuffer(GL_NONE);
		qglReadBuffer(GL_NONE);
		R_CheckFBO(tr.ltcShadowScratchFbo);
	}

	if (tr.foliageOpaqueShadowImage)
    {
        for (i = 0; i < 3; ++i)
        {
            image_t *image = tr.foliageOpaqueShadowImage;
            tr.foliageOpaqueShadowFbo[i] = FBO_Create(va("_foliageOpaqueSun%d", i), image->width, image->height);
            FBO_Bind(tr.foliageOpaqueShadowFbo[i]);
            qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, image->texnum, 0, i);
            qglDrawBuffer(GL_NONE); qglReadBuffer(GL_NONE);
            R_CheckFBO(tr.foliageOpaqueShadowFbo[i]);
        }
    }
    if (tr.sunShadowArrayImage != NULL)
	{
		for ( i = 0; i < 3; i++)
		{
			tr.sunShadowFbo[i] = FBO_Create(
				va("_sunshadowmap%i", i),
				tr.sunShadowArrayImage->width,
				tr.sunShadowArrayImage->height);

			FBO_Bind(tr.sunShadowFbo[i]);
			qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, tr.sunShadowArrayImage->texnum, 0, i);
			qglDrawBuffer(GL_NONE);
			qglReadBuffer(GL_NONE);

			R_CheckFBO(tr.sunShadowFbo[i]);
		}
		for ( i = 0; i < 3 && tr.sunShadowArrayImage->layers >= 6; i++)
		{
			tr.sunShadowHardFbo[i] = FBO_Create(
				va("_sunshadowhard%i", i),
				tr.sunShadowArrayImage->width,
				tr.sunShadowArrayImage->height);

			FBO_Bind(tr.sunShadowHardFbo[i]);
			qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, tr.sunShadowArrayImage->texnum, 0, 3 + i);
			qglDrawBuffer(GL_NONE);
			qglReadBuffer(GL_NONE);

			R_CheckFBO(tr.sunShadowHardFbo[i]);
		}
	}
	for (int bank = 0; bank < 2; ++bank)
	{
		if (tr.sunShadowStaticArrayImage[bank] == NULL)
			continue;
		for ( i = 0; i < 3; i++)
		{
			tr.sunShadowStaticFbo[bank][i] = FBO_Create(
				va("_sunshadowstatic%i_%i", bank, i),
				tr.sunShadowStaticArrayImage[bank]->width,
				tr.sunShadowStaticArrayImage[bank]->height);

			FBO_Bind(tr.sunShadowStaticFbo[bank][i]);
			qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
				tr.sunShadowStaticArrayImage[bank]->texnum, 0, i);
			qglDrawBuffer(GL_NONE);
			qglReadBuffer(GL_NONE);

			R_CheckFBO(tr.sunShadowStaticFbo[bank][i]);
		}
	}
	if (tr.sunShadowPageImage != NULL)
	{
		tr.sunShadowPageFbo = FBO_Create(
			"_sunshadowpage", SUN_SHADOW_DISK_SCRATCH_SIZE, SUN_SHADOW_DISK_SCRATCH_SIZE);
		FBO_Bind(tr.sunShadowPageFbo);
		qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D,
			tr.sunShadowPageImage->texnum, 0);
		qglDrawBuffer(GL_NONE);
		qglReadBuffer(GL_NONE);
		R_CheckFBO(tr.sunShadowPageFbo);
	}

	for (i = 0; i < 2; i++)
	{
		tr.textureScratchFbo[i] = FBO_Create(
			va("_texturescratch%d", i), tr.textureScratchImage[i]->width,
			tr.textureScratchImage[i]->height);

		FBO_Bind(tr.textureScratchFbo[i]);
		FBO_AttachTextureImage(tr.textureScratchImage[i], 0);
		FBO_SetupDrawBuffers();

		R_CheckFBO(tr.textureScratchFbo[i]);
	}

	{
		tr.calcLevelsFbo = FBO_Create(
			"_calclevels", tr.calcLevelsImage->width,
			tr.calcLevelsImage->height);

		FBO_Bind(tr.calcLevelsFbo);
		FBO_AttachTextureImage(tr.calcLevelsImage, 0);
		FBO_SetupDrawBuffers();

		R_CheckFBO(tr.calcLevelsFbo);
	}

	{
		tr.targetLevelsFbo = FBO_Create(
			"_targetlevels", tr.targetLevelsImage->width,
			tr.targetLevelsImage->height);

		FBO_Bind(tr.targetLevelsFbo);
		FBO_AttachTextureImage(tr.targetLevelsImage, 0);
		FBO_SetupDrawBuffers();

		R_CheckFBO(tr.targetLevelsFbo);
	}

	if (tr.exposureHistogramImage)
	{
		image_t *images[] = {tr.exposureHistogramImage, tr.exposureTargetImage,
			tr.exposureHistoryImages[0], tr.exposureHistoryImages[1]};
		FBO_t **fbos[] = {&tr.exposureHistogramFbo, &tr.exposureTargetFbo,
			&tr.exposureHistoryFbos[0], &tr.exposureHistoryFbos[1]};
		for (int pass = 0; pass < 4; ++pass)
		{
			image_t *image = images[pass];
			FBO_t *fbo = FBO_Create(va("_gameplayExposure%d", pass), image->width, image->height);
			*fbos[pass] = fbo;
			FBO_Bind(fbo);
			FBO_AttachTextureImage(image, 0);
			FBO_SetupDrawBuffers();
			R_CheckFBO(fbo);
		}
	}

	for (i = 0; i < 2; i++)
	{
		tr.quarterFbo[i] = FBO_Create(
			va("_quarter%d", i), tr.quarterImage[i]->width,
			tr.quarterImage[i]->height);

		FBO_Bind(tr.quarterFbo[i]);
		FBO_AttachTextureImage(tr.quarterImage[i], 0);
		FBO_SetupDrawBuffers();

		R_CheckFBO(tr.quarterFbo[i]);
	}

	if (R_AOResourcesEnabled())
	{
		tr.hdrDepthFbo = FBO_Create(
			"_hdrDepth", tr.hdrDepthImage->width, tr.hdrDepthImage->height);

		FBO_Bind(tr.hdrDepthFbo);
		FBO_AttachTextureImage(tr.hdrDepthImage, 0);
		FBO_SetupDrawBuffers();

		R_CheckFBO(tr.hdrDepthFbo);

		tr.screenSsaoFbo = FBO_Create(
			"_screenssao", tr.screenSsaoImage->width,
			tr.screenSsaoImage->height);

		FBO_Bind(tr.screenSsaoFbo);
		FBO_AttachTextureImage(tr.screenSsaoImage, 0);
		FBO_SetupDrawBuffers();

		R_CheckFBO(tr.screenSsaoFbo);

		// GTAO linear depth chain, one FBO per mip level
		for (i = 0; i < AO_DEPTH_MIPS; i++)
		{
			const int w = Q_max(1, tr.aoDepthImage->width >> i);
			const int h = Q_max(1, tr.aoDepthImage->height >> i);
			tr.aoDepthFbo[i] = FBO_Create(va("_aoDepth%d", i), w, h);

			FBO_Bind(tr.aoDepthFbo[i]);
			qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
				GL_TEXTURE_2D, tr.aoDepthImage->texnum, i);
			glState.currentFBO->colorImage[0] = tr.aoDepthImage;
			glState.currentFBO->colorBuffers[0] = tr.aoDepthImage->texnum;
			FBO_SetupDrawBuffers();

			R_CheckFBO(tr.aoDepthFbo[i]);
		}

		for (i = 0; i < 2; i++)
		{
			tr.gtaoFbo[i] = FBO_Create(
				va("_gtao%d", i), tr.gtaoImage[i]->width, tr.gtaoImage[i]->height);

			// color 1: bent normals, only written by the BENT_NORMAL programs
			FBO_Bind(tr.gtaoFbo[i]);
			FBO_AttachTextureImage(tr.gtaoImage[i], 0);
			FBO_AttachTextureImage(tr.gtaoBentImage[i], 1);
			FBO_SetupDrawBuffers();

			R_CheckFBO(tr.gtaoFbo[i]);
		}

		tr.screenAoFbo = FBO_Create(
			"_screenAo", tr.screenAoImage->width, tr.screenAoImage->height);

		FBO_Bind(tr.screenAoFbo);
		FBO_AttachTextureImage(tr.screenAoImage, 0);
		FBO_SetupDrawBuffers();

		R_CheckFBO(tr.screenAoFbo);
	}

	if (tr.renderCubeImage != NULL)
	{
		for (i = 0; i < 6; i++)
		{
			tr.renderCubeFbo[i] = FBO_Create(
				"_renderCubeFbo", tr.renderCubeImage->width,
				tr.renderCubeImage->height);
			FBO_Bind(tr.renderCubeFbo[i]);
			R_AttachFBOTexture2D(GL_TEXTURE_CUBE_MAP_POSITIVE_X + i, tr.renderCubeImage->texnum, 0);
			glState.currentFBO->colorImage[0] = tr.renderCubeImage;
			glState.currentFBO->colorBuffers[0] = tr.renderCubeImage->texnum;
			R_AttachFBOTextureDepth(tr.renderCubeDepthImage->texnum);

			FBO_SetupDrawBuffers();
			R_CheckFBO(tr.renderCubeFbo[i]);
		}

		tr.filterCubeFbo = FBO_Create(
			"_filterCubeFbo", tr.renderCubeImage->width,
			tr.renderCubeImage->height);
		FBO_Bind(tr.filterCubeFbo);
		qglFramebufferTexture(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, tr.renderCubeImage->texnum, 0);
		glState.currentFBO->colorImage[0] = tr.renderCubeImage;
		glState.currentFBO->colorBuffers[0] = tr.renderCubeImage->texnum;
		FBO_SetupDrawBuffers();
		R_CheckFBO(tr.filterCubeFbo);
	}

	if (tr.weatherDepthImage != nullptr)
	{
		tr.weatherDepthFbo = FBO_Create(
			"_weatherDepthFbo",
			tr.weatherDepthImage->width,
			tr.weatherDepthImage->height);

		FBO_Bind(tr.weatherDepthFbo);
		R_AttachFBOTextureDepth(tr.weatherDepthImage->texnum);
		if (tr.weatherImpactClassImage)
			FBO_AttachTextureImage(tr.weatherImpactClassImage, 0);
		FBO_SetupDrawBuffers();

		R_CheckFBO(tr.weatherDepthFbo);
	}

	if (tr.weatherSurfaceImage != nullptr)
	{
		tr.weatherSurfaceFbo = FBO_Create(
			"_weatherSurfaceFbo",
			tr.weatherSurfaceImage->width,
			tr.weatherSurfaceImage->height);

		FBO_Bind(tr.weatherSurfaceFbo);
		R_AttachFBOTextureDepth(tr.weatherSurfaceImage->texnum);
		FBO_SetupDrawBuffers();

		R_CheckFBO(tr.weatherSurfaceFbo);
	}

	// r_offscreenPresent: the window's stand-in, created last so FBO_Bind(NULL)
	// below already selects it. Same size and format as the window, with depth
	// and stencil because 2D and some passes draw "to the screen" with them.
	tr.presentFbo = NULL;
	if (GLimp_ResizableWindow() || (r_offscreenPresent && r_offscreenPresent->integer))
	{
		FBO_t *present = FBO_Create("_present", glConfig.vidWidth, glConfig.vidHeight);
		FBO_Bind(present);
		FBO_CreateBuffer(present, GL_RGBA8, 0, 0);
		FBO_CreateBuffer(present, GL_DEPTH24_STENCIL8, 0, 0);
		FBO_SetupDrawBuffers();
		if (R_CheckFBO(present))
			tr.presentFbo = present;
		if (!tr.presentFbo && GLimp_ResizableWindow())
			ri.Error(ERR_FATAL, "Cannot create the resizable window framebuffer");
		glState.currentFBO = present;	// FBO_Bind(NULL) below rebinds
		ri.Printf(PRINT_ALL, "...offscreen present buffer: %s\n", tr.presentFbo ? "on" : "failed");
	}

	GL_CheckErrors();

	FBO_Bind(NULL);
}

/*
============
FBO_Shutdown
============
*/
void FBO_Shutdown(void)
{
	int             i, j;
	FBO_t          *fbo;

	ri.Printf(PRINT_ALL, "------- FBO_Shutdown -------\n");

	tr.presentFbo = NULL;
	glState.currentFBO = (FBO_t *)-1;	// force the bind of the real window
	FBO_Bind(NULL);

	for(i = 0; i < tr.numFBOs; i++)
	{
		fbo = tr.fbos[i];

		for(j = 0; j < glRefConfig.maxColorAttachments; j++)
		{
			if(fbo->colorBuffers[j])
				qglDeleteRenderbuffers(1, &fbo->colorBuffers[j]);
		}

		if(fbo->depthBuffer)
			qglDeleteRenderbuffers(1, &fbo->depthBuffer);

		if(fbo->stencilBuffer)
			qglDeleteRenderbuffers(1, &fbo->stencilBuffer);

		if(fbo->frameBuffer)
			qglDeleteFramebuffers(1, &fbo->frameBuffer);
	}

	if (tr.objectSpotDepth.texnum)
	{
		qglDeleteTextures(1, &tr.objectSpotDepth.texnum);
		tr.objectSpotDepth.texnum = 0;
	}
	for (i = 0; i < MAX_DLIGHTS; i++)
	{
		if (tr.shadowCubeViewTex[i])
			qglDeleteTextures(1, &tr.shadowCubeViewTex[i]);
		tr.shadowCubeViewTex[i] = 0;
		tr.shadowCubeLayerFbo[i] = nullptr;
	}
}

/*
============
R_FBOList_f
============
*/
void R_FBOList_f(void)
{
	int             i;
	FBO_t          *fbo;

	ri.Printf(PRINT_ALL, "             size       name\n");
	ri.Printf(PRINT_ALL, "----------------------------------------------------------\n");

	for(i = 0; i < tr.numFBOs; i++)
	{
		fbo = tr.fbos[i];

		ri.Printf(PRINT_ALL, "  %4i: %4i %4i %s\n", i, fbo->width, fbo->height, fbo->name);
	}

	ri.Printf(PRINT_ALL, " %i FBOs\n", tr.numFBOs);
}

void FBO_FastBlitFromTexture(struct image_s *src, FBO_t *dst, vec4i_t dstBox, vec4_t inColor, int blend)
{
	if (!src)
		return;

	FBO_Bind(dst);
	if (dstBox)
		GL_SetViewportAndScissor(dstBox[0], dstBox[1], dstBox[2], dstBox[3]);
	else
		GL_SetViewportAndScissor(0, 0, dst->width, dst->height);
	GL_Cull(CT_TWO_SIDED);
	GL_State(GLS_DEPTHTEST_DISABLE | blend);
	GLSL_BindProgram(&tr.textureColorShader[TEXCOLORDEF_SCREEN_TRIANGLE]);
	GL_BindToTMU(src, TB_COLORMAP);
	if (inColor)
		GLSL_SetUniformVec4(&tr.textureColorShader[TEXCOLORDEF_SCREEN_TRIANGLE], UNIFORM_COLOR, inColor);
	else
		GLSL_SetUniformVec4(&tr.textureColorShader[TEXCOLORDEF_SCREEN_TRIANGLE], UNIFORM_COLOR, colorWhite);
	RB_InstantTriangle();
}

void FBO_BlitFromTexture(struct image_s *src, vec4i_t inSrcBox, vec2_t inSrcTexScale, FBO_t *dst, vec4i_t inDstBox, struct shaderProgram_s *shaderProgram, vec4_t inColor, int blend)
{
	vec4i_t dstBox, srcBox;
	vec2_t srcTexScale;
	vec4_t color;
	vec4_t quadVerts[4];
	vec2_t texCoords[4];
	vec2_t invTexRes;
	FBO_t *oldFbo = glState.currentFBO;
	matrix_t projection;
	int width, height;

	if (!src)
		return;

	if (inSrcBox)
	{
		VectorSet4(srcBox, inSrcBox[0], inSrcBox[1], inSrcBox[0] + inSrcBox[2],  inSrcBox[1] + inSrcBox[3]);
	}
	else
	{
		VectorSet4(srcBox, 0, 0, src->width, src->height);
	}

	// framebuffers are 0 bottom, Y up.
	if (inDstBox)
	{
		if (dst)
		{
			dstBox[0] = inDstBox[0];
			dstBox[1] = dst->height - inDstBox[1] - inDstBox[3];
			dstBox[2] = inDstBox[0] + inDstBox[2];
			dstBox[3] = dst->height - inDstBox[1];
		}
		else
		{
			dstBox[0] = inDstBox[0];
			dstBox[1] = glConfig.vidHeight - inDstBox[1] - inDstBox[3];
			dstBox[2] = inDstBox[0] + inDstBox[2];
			dstBox[3] = glConfig.vidHeight - inDstBox[1];
		}
	}
	else if (dst)
	{
		VectorSet4(dstBox, 0, dst->height, dst->width, 0);
	}
	else
	{
		VectorSet4(dstBox, 0, glConfig.vidHeight, glConfig.vidWidth, 0);
	}

	if (inSrcTexScale)
	{
		VectorCopy2(inSrcTexScale, srcTexScale);
	}
	else
	{
		srcTexScale[0] = srcTexScale[1] = 1.0f;
	}

	if (inColor)
	{
		VectorCopy4(inColor, color);
	}
	else
	{
		VectorCopy4(colorWhite, color);
	}

	if (!shaderProgram)
	{
		shaderProgram = &tr.textureColorShader[TEXCOLORDEF_USE_VERTICES];
	}

	FBO_Bind(dst);

	if (glState.currentFBO)
	{
		width = glState.currentFBO->width;
		height = glState.currentFBO->height;
	}
	else
	{
		width = glConfig.vidWidth;
		height = glConfig.vidHeight;
	}

	GL_SetViewportAndScissor(0, 0, width, height);

	Matrix16Ortho(0, width, height, 0, 0, 1, projection);

	GL_Cull(CT_TWO_SIDED);

	GL_BindToTMU(src, TB_COLORMAP);

	VectorSet4(quadVerts[0], dstBox[0], dstBox[1], 0, 1);
	VectorSet4(quadVerts[1], dstBox[2], dstBox[1], 0, 1);
	VectorSet4(quadVerts[2], dstBox[2], dstBox[3], 0, 1);
	VectorSet4(quadVerts[3], dstBox[0], dstBox[3], 0, 1);

	texCoords[0][0] = srcBox[0] / (float)src->width; texCoords[0][1] = 1.0f - srcBox[1] / (float)src->height;
	texCoords[1][0] = srcBox[2] / (float)src->width; texCoords[1][1] = 1.0f - srcBox[1] / (float)src->height;
	texCoords[2][0] = srcBox[2] / (float)src->width; texCoords[2][1] = 1.0f - srcBox[3] / (float)src->height;
	texCoords[3][0] = srcBox[0] / (float)src->width; texCoords[3][1] = 1.0f - srcBox[3] / (float)src->height;

	invTexRes[0] = 1.0f / src->width  * srcTexScale[0];
	invTexRes[1] = 1.0f / src->height * srcTexScale[1];

	GL_State( blend );

	GLSL_BindProgram(shaderProgram);

	GLSL_SetUniformMatrix4x4(shaderProgram, UNIFORM_MODELVIEWPROJECTIONMATRIX, projection);
	GLSL_SetUniformVec4(shaderProgram, UNIFORM_COLOR, color);
	GLSL_SetUniformVec2(shaderProgram, UNIFORM_INVTEXRES, invTexRes);
	GLSL_SetUniformVec2(shaderProgram, UNIFORM_AUTOEXPOSUREMINMAX, tr.refdef.autoExposureMinMax);
	GLSL_SetUniformVec3(shaderProgram, UNIFORM_TONEMINAVGMAXLINEAR, tr.refdef.toneMinAvgMaxLinear);

	RB_InstantQuad2(quadVerts, texCoords); //, color, shaderProgram, invTexRes);

	FBO_Bind(oldFbo);
}

void FBO_Blit(FBO_t *src, vec4i_t inSrcBox, vec2_t srcTexScale, FBO_t *dst, vec4i_t dstBox, struct shaderProgram_s *shaderProgram, vec4_t color, int blend)
{
	vec4i_t srcBox;

	if (!src)
	{
		ri.Printf(PRINT_WARNING, "Tried to blit from a NULL FBO!\n");
		return;
	}

	// framebuffers are 0 bottom, Y up.
	if (inSrcBox)
	{
		srcBox[0] = inSrcBox[0];
		srcBox[1] = src->height - inSrcBox[1] - inSrcBox[3];
		srcBox[2] = inSrcBox[2];
		srcBox[3] = inSrcBox[3];
	}
	else
	{
		VectorSet4(srcBox, 0, src->height, src->width, -src->height);
	}

	FBO_BlitFromTexture(src->colorImage[0], srcBox, srcTexScale, dst, dstBox, shaderProgram, color, blend | GLS_DEPTHTEST_DISABLE);
}

void FBO_FastBlit(FBO_t *src, vec4i_t srcBox, FBO_t *dst, vec4i_t dstBox, int buffers, int filter)
{
	vec4i_t srcBoxFinal, dstBoxFinal;
	GLuint srcFb, dstFb;

	// get to a neutral state first
	//FBO_Bind(NULL);

	srcFb = src ? src->frameBuffer : FBO_WindowFramebuffer();
	dstFb = dst ? dst->frameBuffer : FBO_WindowFramebuffer();

	if (!srcBox)
	{
		if (src)
		{
			VectorSet4(srcBoxFinal, 0, 0, src->width, src->height);
		}
		else
		{
			VectorSet4(srcBoxFinal, 0, 0, glConfig.vidWidth, glConfig.vidHeight);
		}
	}
	else
	{
		VectorSet4(srcBoxFinal, srcBox[0], srcBox[1], srcBox[0] + srcBox[2], srcBox[1] + srcBox[3]);
	}

	if (!dstBox)
	{
		if (dst)
		{
			VectorSet4(dstBoxFinal, 0, 0, dst->width, dst->height);
		}
		else
		{
			VectorSet4(dstBoxFinal, 0, 0, glConfig.vidWidth, glConfig.vidHeight);
		}
	}
	else
	{
		VectorSet4(dstBoxFinal, dstBox[0], dstBox[1], dstBox[0] + dstBox[2], dstBox[1] + dstBox[3]);
	}

	qglBindFramebuffer(GL_READ_FRAMEBUFFER, srcFb);
	qglBindFramebuffer(GL_DRAW_FRAMEBUFFER, dstFb);

	qglBlitFramebuffer(srcBoxFinal[0], srcBoxFinal[1], srcBoxFinal[2], srcBoxFinal[3],
	                      dstBoxFinal[0], dstBoxFinal[1], dstBoxFinal[2], dstBoxFinal[3],
						  buffers, filter);

	qglBindFramebuffer(GL_FRAMEBUFFER, FBO_WindowFramebuffer());
	glState.currentFBO = NULL;
}

/*
============
FBO_BlitColorRect

Copies a rectangle (x, y, width, height) of one color attachment of src to
the same place of one attachment of dst (same sample count), then rebinds
the FBO bound before. r_<feature>Compare split screens (tr_compare.cpp).
============
*/
void FBO_BlitColorRect(FBO_t *src, int srcReadBuffer, FBO_t *dst, int dstDrawBuffer, const int box[4])
{
	FBO_t *oldFbo = glState.currentFBO;

	qglBindFramebuffer(GL_READ_FRAMEBUFFER, src->frameBuffer);
	qglReadBuffer(GL_COLOR_ATTACHMENT0 + srcReadBuffer);
	qglBindFramebuffer(GL_DRAW_FRAMEBUFFER, dst->frameBuffer);
	qglDrawBuffer(GL_COLOR_ATTACHMENT0 + dstDrawBuffer);
	qglBlitFramebuffer(box[0], box[1], box[0] + box[2], box[1] + box[3],
		box[0], box[1], box[0] + box[2], box[1] + box[3],
		GL_COLOR_BUFFER_BIT, GL_NEAREST);
	qglReadBuffer(GL_COLOR_ATTACHMENT0);

	glState.currentFBO = dst;
	FBO_SetupDrawBuffers();
	qglBindFramebuffer(GL_FRAMEBUFFER, FBO_WindowFramebuffer());
	glState.currentFBO = NULL;
	FBO_Bind(oldFbo);
}

/*
============
FBO_CompareScratch

The scene color copy of r_<feature>Compare split screens, created on first
use with the format and samples of renderFbo (FBO_Init).
============
*/
FBO_t *FBO_CompareScratch(void)
{
	if (!tr.compareFbo && tr.renderFbo)
	{
		FBO_t *oldFbo = glState.currentFBO;
		tr.compareFbo = FBO_Create("_compare", tr.renderFbo->width, tr.renderFbo->height);
		FBO_Bind(tr.compareFbo);
		FBO_CreateBuffer(tr.compareFbo, tr.compareFboFormat, 0, tr.compareFboSamples);
		FBO_SetupDrawBuffers();
		R_CheckFBO(tr.compareFbo);
		FBO_Bind(oldFbo);
	}
	return tr.compareFbo;
}

void FBO_FastBlitIndexed(FBO_t *src, FBO_t *dst, int srcReadBuffer, int dstDrawBuffer, int buffers, int filter)
{
	assert (src != NULL);
	assert (dst != NULL);

	qglBindFramebuffer(GL_READ_FRAMEBUFFER, src->frameBuffer);
	qglReadBuffer (GL_COLOR_ATTACHMENT0 + srcReadBuffer);

	qglBindFramebuffer(GL_DRAW_FRAMEBUFFER, dst->frameBuffer);
	qglDrawBuffer (GL_COLOR_ATTACHMENT0 + dstDrawBuffer);

	qglBlitFramebuffer(0, 0, src->width, src->height,
	                      0, 0, dst->width, dst->height,
						  buffers, filter);

	qglReadBuffer (GL_COLOR_ATTACHMENT0);

	glState.currentFBO = dst;
	FBO_SetupDrawBuffers();

	qglBindFramebuffer(GL_FRAMEBUFFER, FBO_WindowFramebuffer());
	glState.currentFBO = NULL;
}
