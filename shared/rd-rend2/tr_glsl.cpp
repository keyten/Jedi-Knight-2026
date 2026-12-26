/*
===========================================================================
Copyright (C) 2006-2009 Robert Beckebans <trebor_7@users.sourceforge.net>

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
// tr_glsl.c
#include "tr_local.h"
#include "tr_weather.h"
#include "tr_lightscene.h"
#include "tr_volparticle_storage.h"
#include "tr_volumetric_blocks.h"
#include "tr_bevel.h"
#include "tr_allocator.h"
#include "glsl_shaders.h"
#include "tr_glslhelper.h"
#include "tr_loadprofile.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <thread>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

void GLSL_BindNullProgram(void);

static int s_startupProgramsTotal;
static int s_startupProgramsDone;
static int s_startupLastPresent;
static image_t *s_startupSplashImage;
static GLint s_startupProgressUniform = -1;
static GLint s_levelProgressUniform = -1;
static bool s_parallelShaderCompile;

// Progress of the programs a level still has to compile, drawn over a copy of
// the last loading screen (the client does not draw during RE_EndRegistration)
enum levelProgressMode_t { LEVEL_PROGRESS_OFF, LEVEL_PROGRESS_SHADERS, LEVEL_PROGRESS_DRIVER };
static struct
{
	bool capture;		// media is being registered, keep a copy of every presented frame
	bool active;		// the world loads or GLSL_EndRegistration is running
	int done;
	int total;			// 0 when the helpers did not count the programs in advance
	int start;			// first program of this level that is not cached
	GLuint image;
} s_level;

static void GLSL_DrawLevelProgress( levelProgressMode_t mode );
// every program loaded since GLSL_LoadGPUShaders (glslusage)
static std::vector<shaderProgram_t *> s_glslPrograms;

// Neither the startup nor the level preparation can use the ordinary UI
// renderer and fonts: both draw with the splash program.
static void GLSL_DrawProgress(GLuint image, int percent, levelProgressMode_t mode)
{
	if (!tr.splashScreenShader.program || s_startupProgressUniform < 0)
		return;

	GLint program, activeTexture, texture, viewport[4], scissor[4];
	qglGetIntegerv(GL_CURRENT_PROGRAM, &program);
	qglGetIntegerv(GL_ACTIVE_TEXTURE, &activeTexture);
	qglActiveTexture(GL_TEXTURE0);
	qglGetIntegerv(GL_TEXTURE_BINDING_2D, &texture);
	qglGetIntegerv(GL_VIEWPORT, viewport);
	qglGetIntegerv(GL_SCISSOR_BOX, scissor);
	FBO_t *fbo = glState.currentFBO;
	const uint32_t stateBits = glState.glStateBits;
	const int culling = glState.faceCulling;

	FBO_Bind(nullptr);
	qglViewport(0, 0, glConfig.vidWidth, glConfig.vidHeight);
	qglScissor(0, 0, glConfig.vidWidth, glConfig.vidHeight);
	GL_State(GLS_DEPTHTEST_DISABLE);
	GL_Cull(CT_TWO_SIDED);
	// Use raw bindings and restore them: shader loaders also use raw glUseProgram.
	qglBindTexture(GL_TEXTURE_2D, image);
	qglUseProgram(tr.splashScreenShader.program);
	qglUniform1i(s_startupProgressUniform, percent);
	qglUniform4i(s_levelProgressUniform, mode, s_level.done, s_level.total, ri.Milliseconds() - s_level.start);
	RB_InstantTriangle();
	GLimp_PresentFrame();
	ri.WIN_Present(&window);
	qglUseProgram(program);
	qglBindTexture(GL_TEXTURE_2D, texture);
	qglActiveTexture(activeTexture);
	GL_State(stateBits);
	GL_Cull(culling);
	FBO_Bind(fbo);
	qglViewport(viewport[0], viewport[1], viewport[2], viewport[3]);
	qglScissor(scissor[0], scissor[1], scissor[2], scissor[3]);
}

static void GLSL_DrawStartupProgress(int percent)
{
	GLSL_DrawProgress(s_startupSplashImage->texnum, percent, LEVEL_PROGRESS_OFF);
}

static void GLSL_DrawLevelProgress( levelProgressMode_t mode )
{
	// a short batch is over before anybody could read the counter
	const int now = ri.Milliseconds();
	if ( !s_level.active || !s_level.start || now - s_level.start < 300 )
		return;
	if ( mode == LEVEL_PROGRESS_SHADERS && now - s_startupLastPresent < 100 )
		return;
	s_startupLastPresent = now;
	GLSL_DrawProgress(s_level.image, -1, mode);
}

// programs handed to the helpers
static void GLSL_LevelProgramsQueued( int count )
{
	if ( !s_level.active )
		return;
	if ( !s_level.start )
		s_level.start = ri.Milliseconds();
	s_level.total = Q_max(s_level.total, s_level.done) + count;
}

// a program compiled during the level preparation, in a helper or here
static void GLSL_LevelProgramDone()
{
	if ( !s_level.active )
		return;
	s_level.done++;
	if ( s_level.total )
		s_level.total = Q_max(s_level.total, s_level.done);
	GLSL_DrawLevelProgress(LEVEL_PROGRESS_SHADERS);
}

// RE_BeginRegistration: from now on the presented frames are the loading screen
void GLSL_LevelProgressCaptureBegin( void )
{
	s_level.capture = true;
	s_level.active = false;
}

// RE_LoadWorldMap: the world load itself prepares some programs already
void GLSL_LevelProgressBegin( void )
{
	s_level.active = true;
	s_level.done = s_level.total = s_level.start = 0;
}

// RB_SwapBuffers, before the finished frame leaves the back buffer
void GLSL_LevelProgressCapture( void )
{
	if ( !s_level.capture )
		return;
	GLint activeTexture, texture;
	qglGetIntegerv(GL_ACTIVE_TEXTURE, &activeTexture);
	qglActiveTexture(GL_TEXTURE0);
	qglGetIntegerv(GL_TEXTURE_BINDING_2D, &texture);
	if ( !s_level.image )
		qglGenTextures(1, &s_level.image);
	qglBindTexture(GL_TEXTURE_2D, s_level.image);
	qglTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
	qglTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
	FBO_t *fbo = glState.currentFBO;
	FBO_Bind(nullptr);
	qglCopyTexImage2D(GL_TEXTURE_2D, 0, GL_RGB8, 0, 0, glConfig.vidWidth, glConfig.vidHeight, 0);
	FBO_Bind(fbo);
	qglBindTexture(GL_TEXTURE_2D, texture);
	qglActiveTexture(activeTexture);
}

// the driver compiles the draw states of new programs, nothing to count there
void GLSL_LevelProgressDriver( void )
{
	GLSL_DrawLevelProgress(LEVEL_PROGRESS_DRIVER);
	s_level.active = false;		// a frame is being drawn next
}

void GLSL_LevelProgressEnd( void )
{
	if ( s_level.image )
		qglDeleteTextures(1, &s_level.image);
	s_level = {};
}

static void GLSL_StartupProgramReady()
{
	if (!s_startupProgramsTotal)
		return;
	++s_startupProgramsDone;
	const int now = ri.Milliseconds();
	if (now - s_startupLastPresent < 100)
		return;
	s_startupLastPresent = now;
	// Reserve 100% until the cache has also been written.
	GLSL_DrawStartupProgress(std::min(99, s_startupProgramsDone * 100 / s_startupProgramsTotal));
}

static void GLSL_PresentStartupIfDue()
{
	GLimp_PumpLoadingEvents();
	if (!s_startupProgramsTotal)
	{
		GLSL_DrawLevelProgress(LEVEL_PROGRESS_SHADERS);
		return;
	}
	const int now = ri.Milliseconds();
	if (now - s_startupLastPresent < 100)
		return;
	s_startupLastPresent = now;
	GLSL_DrawStartupProgress(std::min(99, s_startupProgramsDone * 100 / s_startupProgramsTotal));
}

// With parallel shader compilation, status queries other than COMPLETION_STATUS
// may wait for the driver. Present the splash while the driver is still working
// so the window thread continues to service messages during a cold start.
static void GLSL_WaitForShader(GLuint shader)
{
	if (!s_parallelShaderCompile)
		return;
	GLint complete = GL_FALSE;
	while (!complete)
	{
		qglGetShaderiv(shader, GL_COMPLETION_STATUS_ARB, &complete);
		if (complete)
			break;
		GLSL_PresentStartupIfDue();
		std::this_thread::sleep_for(std::chrono::milliseconds(1));
	}
}

static void GLSL_WaitForProgram(GLuint program)
{
	if (!s_parallelShaderCompile)
		return;
	GLint complete = GL_FALSE;
	while (!complete)
	{
		qglGetProgramiv(program, GL_COMPLETION_STATUS_ARB, &complete);
		if (complete)
			break;
		GLSL_PresentStartupIfDue();
		std::this_thread::sleep_for(std::chrono::milliseconds(1));
	}
}

const uniformBlockInfo_t uniformBlocksInfo[UNIFORM_BLOCK_COUNT] = {
	{ 0, "Camera", sizeof(CameraBlock) },
	{ 1, "Scene", sizeof(SceneBlock) },
	{ 2, "Lights", sizeof(LightsBlock) },
	{ 3, "Fogs", sizeof(FogsBlock) },
	{ 4, "Entity", sizeof(EntityBlock) },
	{ 5, "PreviousEntity", sizeof(EntityBlock) },
	{ 6, "ShaderInstance", sizeof(ShaderInstanceBlock) },
	{ 7, "Bones", sizeof(SkeletonBoneMatricesBlock) },
	{ 8, "PreviousBones", sizeof(SkeletonBoneMatricesBlock) },
	{ 9, "TemporalInfo", sizeof(TemporalBlock) },
	{ 10, "SurfaceSprite", sizeof(SurfaceSpriteBlock) },
	{ 11, "VolumetricFog", sizeof(VolumetricFogBlock) },
	{ 12, "FoliageInteraction", sizeof(FoliageInteractionBlock) },
	{ 13, "VolumetricParticles", sizeof(VolumetricParticlesBlock) },
	{ 14, "Liquids", sizeof(LiquidsBlock) },
	{ 15, "Md3Instances", sizeof(Md3InstancesBlock) },
	{ 16, "ObjectSpotPair", sizeof(ObjectSpotPairBlock) },
};

typedef struct uniformInfo_s
{
	const char *name;
	int type;
	int size;
}
uniformInfo_t;

// These must be in the same order as in uniform_t in tr_local.h.
static uniformInfo_t uniformsInfo[] =
{
	{ "u_DiffuseMap",  GLSL_INT, 1 },
	{ "u_LightMap",    GLSL_INT, 1 },
	{ "u_NormalMap",   GLSL_INT, 1 },
	{ "u_DeluxeMap",   GLSL_INT, 1 },
	{ "u_SpecularMap", GLSL_INT, 1 },
	{ "u_SSAOMap",     GLSL_INT, 1 },
	{ "u_EmissiveMap", GLSL_INT, 1 },
	{ "u_BevelNormalMap", GLSL_INT, 1 },
	{ "u_BevelStrength", GLSL_FLOAT, 1 },

	{ "u_TextureMap", GLSL_INT, 1 },
	{ "u_LevelsMap",  GLSL_INT, 1 },
	{ "u_CubeMap",    GLSL_INT, 1 },
	{ "u_EnvBrdfMap", GLSL_INT, 1 },
	{ "u_DiffuseIrradianceMap", GLSL_INT, 1 },
	{ "u_ProbeAverageMap", GLSL_INT, 1 },

	{ "u_ScreenImageMap", GLSL_INT, 1 },
	{ "u_ScreenDepthMap", GLSL_INT, 1 },
	{ "u_ParticleFade", GLSL_VEC4, 1 },
	{ "u_ParticleDepth", GLSL_VEC4, 1 },

	{ "u_EdgeMap", GLSL_INT, 1 },
	{ "u_AreaMap", GLSL_INT, 1 },
	{ "u_SearchMap", GLSL_INT, 1 },
	{ "u_BlendMap", GLSL_INT, 1 },
	{ "u_VelocityMap", GLSL_INT, 1 },

	{ "u_VolumetricLightMap", GLSL_INT, 1 },

	{ "u_LightGridOrigin", GLSL_VEC3, 1 },
	{ "u_LightGridCellInverseSize", GLSL_VEC3, 1 },
	{ "u_EntityGridAmbient", GLSL_INT, 1 },
	{ "u_EntityGridDirected", GLSL_INT, 1 },
	{ "u_EntityGridDirection", GLSL_INT, 1 },

	{ "u_ShadowMap",  GLSL_INT, 1 },
	{ "u_ShadowMap2", GLSL_INT, 1 },

	{ "u_ShadowMvp",  GLSL_MAT4x4, 1 },
	{ "u_ShadowMvp2", GLSL_MAT4x4, 1 },
	{ "u_ShadowMvp3", GLSL_MAT4x4, 1 },

	{ "u_EnableTextures", GLSL_VEC4, 1 },
	{ "u_EmissiveParams", GLSL_VEC4, 1 },
	{ "u_DecalMaterial", GLSL_VEC2, 1 },
	{ "u_PBRMaterial", GLSL_VEC4, 1 },

	{ "u_DiffuseTexMatrix",  GLSL_VEC4, 1 },
	{ "u_DiffuseTexOffTurb", GLSL_VEC4, 1 },

	{ "u_TCGen0",        GLSL_INT, 1 },
	{ "u_TCGen0Vector0", GLSL_VEC3, 1 },
	{ "u_TCGen0Vector1", GLSL_VEC3, 1 },
	{ "u_TCGen1",        GLSL_INT, 1 },

	{ "u_ColorGen",  GLSL_INT, 1 },
	{ "u_AlphaGen",  GLSL_INT, 1 },
	{ "u_Color",     GLSL_VEC4, 1 },
	{ "u_BaseColor", GLSL_VEC4, 1 },
	{ "u_VertColor", GLSL_VEC4, 1 },
	{ "u_chromaticAberrationDelta", GLSL_FLOAT, 1 },

	{ "u_LightForward",   GLSL_VEC3, 1 },
	{ "u_LightUp",        GLSL_VEC3, 1 },
	{ "u_LightRight",     GLSL_VEC3, 1 },
	{ "u_LightOrigin",    GLSL_VEC4, 1 },
	{ "u_LightRadius",    GLSL_FLOAT, 1 },
	{ "u_Disintegration", GLSL_VEC4, 1 },
	{ "u_LightMask",    GLSL_INT, 1 },
	{ "u_FogIndex",    GLSL_INT, 1 },

	{ "u_FogColorMask", GLSL_VEC4, 1 },

	{ "u_ModelViewProjectionMatrix", GLSL_MAT4x4, 1 },
	{ "u_SpriteViewOrigin", GLSL_VEC3, 1 },
	{ "u_SpriteViewLeft",   GLSL_VEC3, 1 },
	{ "u_SpriteViewUp",     GLSL_VEC3, 1 },

	{ "u_VertexLerp" ,   GLSL_FLOAT, 1 },
	{ "u_NormalScale",   GLSL_VEC4, 1 },
	{ "u_SpecularScale", GLSL_VEC4, 1 },
	{ "u_MaterialDebug",  GLSL_VEC4, 1 },
	{ "u_DetailTextureMap", GLSL_INT, 1 },
	{ "u_DetailTextureParams", GLSL_VEC4, 1 },
	{ "u_DetailTextureColor", GLSL_FLOAT, 1 },
	{ "u_DetailTextureMicroParams", GLSL_VEC4, 1 },
	{ "u_MaterialModel",  GLSL_VEC4, 1 },
	{ "u_FoliageDebug",   GLSL_VEC4, 1 },
	{ "u_SnowMaterial",   GLSL_INT, 1 },
	{ "u_FoliageSSS",     GLSL_FLOAT, 1 },
	{ "u_FoliageTransmission", GLSL_VEC4, 1 },
	{ "u_FoliageTransmissionSun", GLSL_VEC4, 1 },
	{ "u_FoliageShadowTransmission", GLSL_FLOAT, 1 },
	{ "u_FoliageOpaqueShadowMap", GLSL_INT, 1 },
	{ "u_FoliageTransmissionMap", GLSL_INT, 1 },
	{ "u_TransmissionShadowMap", GLSL_INT, 1 },
	{ "u_AutoGrass",      GLSL_VEC4, 1 },
	{ "u_FoliageWind",    GLSL_VEC4, 1 },
	{ "u_FoliageWindParams", GLSL_VEC4, 1 },
	{ "u_LeafFlutter",       GLSL_VEC4, 1 },
	{ "u_LeafFlutterParams", GLSL_VEC4, 1 },
	{ "u_LeafFlutterDebug",  GLSL_FLOAT, 1 },
	{ "u_LeafForceWave",     GLSL_VEC4, 1 },
	{ "u_LeafForceWaves",    GLSL_VEC4, FOLIAGE_FORCEWAVE_GPU * 3 },
	{ "u_PlantSkin",         GLSL_VEC4, 1 },
	{ "u_PlantBones",        GLSL_INT,  1 },
	{ "u_FoliageInteract",   GLSL_VEC4, 1 },
	{ "u_SpriteData", GLSL_INT, 1 },
	{ "u_SpriteCullPlanes", GLSL_VEC4, 6 },
	{ "u_SpriteCullRange", GLSL_VEC4, 1 },
	{ "u_SpriteCullLod", GLSL_VEC4, 1 },
	{ "u_SpriteCullShape", GLSL_VEC4, 1 },
	{ "u_GrassStrip",        GLSL_VEC4, 1 },
	{ "u_DiffuseBRDF",    GLSL_INT,  1 },
	{ "u_SpecularAAParams", GLSL_VEC4, 1 },
	{ "u_ParallaxBias",  GLSL_FLOAT, 1 },
	{ "u_SSDMParams", GLSL_VEC4, 1 },
	{ "u_SSDMControl", GLSL_VEC4, 1 },
	{ "u_SSDMViewport", GLSL_VEC4, 1 },
	{ "u_SSDMHitMap", GLSL_INT, 1 },
	{ "u_SSDMCoordMap", GLSL_INT, 1 },
	{ "u_SSDMFieldMap", GLSL_INT, 1 },
	{ "u_SSDMDepthMap", GLSL_INT, 1 },

	{ "u_ViewInfo",				GLSL_VEC4, 1 },

	{ "u_InvTexRes",           GLSL_VEC2, 1 },
	{ "u_AutoExposureMinMax",  GLSL_VEC2, 1 },
	{ "u_ToneMinAvgMaxLinear", GLSL_VEC3, 1 },
	{ "u_ToneMapParams",       GLSL_VEC4, 1 },
	{ "u_CameraParams",        GLSL_VEC4, 1 },
	{ "u_CameraAutoParams",    GLSL_VEC4, 1 },
	{ "u_ColorGradingLut",     GLSL_INT,  1 },
	{ "u_ColorGradingParams",  GLSL_VEC4, 1 },
	{ "u_CompareParams",       GLSL_VEC4, 1 },
	{ "u_CompareSpecularScale", GLSL_VEC4, 1 },

	{ "u_CubeMapInfo", GLSL_VEC4, 1 },
	{ "u_RoomCube", GLSL_INT, 1 },
	{ "u_RoomInfo", GLSL_VEC4, 1 },
	{ "u_GlassParams", GLSL_VEC4, 1 },
	{ "u_GlassViewport", GLSL_VEC4, 1 },
	{ "u_GlassLightOrigins", GLSL_VEC4, 4 },
	{ "u_GlassLightColors", GLSL_VEC4, 4 },
	{ "u_DiffuseIBLParams", GLSL_VEC4, 1 },

	{ "u_AlphaTestType",		GLSL_INT, 1 },

	{ "u_MapZExtents",			GLSL_VEC2, 1 },
	{ "u_ZoneOffset",			GLSL_VEC2, 9 },
	{ "u_EnvForce",				GLSL_VEC3, 1 },
	{ "u_RandomOffset",			GLSL_VEC4, 1 },
	{ "u_ChunkParticles",		GLSL_INT, 1 },
	{ "u_BloomStrength",		GLSL_FLOAT, 1 },
	{ "u_BloomMap",			GLSL_INT, 1 },
	{ "u_BloomParams",			GLSL_VEC4, 1 },
	{ "u_BloomSceneMap",		GLSL_INT, 1 },

	{ "u_AODepthMap",			GLSL_INT, 1 },
	{ "u_AOMap",				GLSL_INT, 1 },
	{ "u_LegacyAOMap",			GLSL_INT, 1 },
	{ "u_AOProjection",			GLSL_VEC4, 1 },
	{ "u_AODepthParams",		GLSL_VEC4, 1 },
	{ "u_AOViewport",			GLSL_VEC4, 1 },
	{ "u_AOTexelSize",			GLSL_VEC4, 1 },
	{ "u_AOSettings",			GLSL_VEC4, 1 },
	{ "u_AOSettings2",			GLSL_VEC4, 1 },
	{ "u_AOSettings3",			GLSL_VEC4, 1 },
	{ "u_AOLightDir",			GLSL_VEC3, 1 },
	{ "u_AOBentMap",			GLSL_INT, 1 },
	{ "u_AOViewToWorld",		GLSL_MAT4x4, 1 },

	{ "u_MBInvViewProjection",	GLSL_MAT4x4, 1 },
	{ "u_MBPrevViewProjection",	GLSL_MAT4x4, 1 },
	{ "u_MBParams",				GLSL_VEC4, 1 },
	{ "u_MBParams2",			GLSL_VEC4, 1 },
	{ "u_MBParams3",			GLSL_VEC4, 1 },

	{ "u_RainLensParams",		GLSL_VEC4, 1 },
	{ "u_RainLensParams2",		GLSL_VEC4, 1 },
	{ "u_RainLensOptics",		GLSL_VEC4, 10 },
	{ "u_RainLensDebug",		GLSL_VEC4, 4 },

	{ "u_SSRNormalMap",			GLSL_INT, 1 },
	{ "u_SSRSpecularMap",		GLSL_INT, 1 },
	{ "u_SSRCubemapMap",		GLSL_INT, 1 },
	{ "u_SSRSceneMap",			GLSL_INT, 1 },
	{ "u_SSRTraceMap",			GLSL_INT, 1 },
	{ "u_SSRHistoryMap",		GLSL_INT, 1 },
	{ "u_SSRHistoryGeomMap",	GLSL_INT, 1 },
	{ "u_SSRHiZMap",			GLSL_INT, 1 },
	{ "u_SSRProjection",		GLSL_VEC4, 1 },
	{ "u_SSRDepthParams",		GLSL_VEC4, 1 },
	{ "u_SSRPrevProjection",	GLSL_VEC4, 1 },
	{ "u_SSRPrevDepthParams",	GLSL_VEC4, 1 },
	{ "u_SSRViewport",			GLSL_VEC4, 1 },
	{ "u_SSRTexelSize",			GLSL_VEC4, 1 },
	{ "u_SSRSettings",			GLSL_VEC4, 1 },
	{ "u_SSRSettings2",			GLSL_VEC4, 1 },
	{ "u_SSRSettings3",			GLSL_VEC4, 1 },
	{ "u_SSRSettings4",			GLSL_VEC4, 1 },
	{ "u_SSRSettings5",			GLSL_VEC4, 1 },
	{ "u_SSRWorldToView",		GLSL_MAT4x4, 1 },
	{ "u_SSRReproject",			GLSL_MAT4x4, 1 },
	{ "u_SSRPrevViewToView",	GLSL_MAT4x4, 1 },
	{ "u_SSRHitMap",			GLSL_INT, 1 },
	{ "u_SSRPrevHitMap",		GLSL_INT, 1 },
	{ "u_SSREmitters",			GLSL_VEC4, SSR_MAX_EMITTERS * 3 },
	{ "u_SSREmitterParams",		GLSL_VEC4, 1 },
	{ "u_SSGIAlbedoMap",		GLSL_INT, 1 },
	{ "u_SSGIRadianceMap",		GLSL_INT, 1 },
	{ "u_SSGISourceMap",		GLSL_INT, 1 },

    { "u_FxAtlasParams", GLSL_VEC4, 1 },
    { "u_FxAtlasFrame", GLSL_FLOAT, 1 },
    { "u_FxAtlasMap", GLSL_INT, 1 },
    { "u_FxLightPosMap", GLSL_INT, 1 },
    { "u_FxLightNegMap", GLSL_INT, 1 },
    { "u_FxLightDirection", GLSL_VEC4, 1 },
	{ "u_ParticleLight",		GLSL_VEC4, 1 },
	{ "u_ParticleLightSplit",	GLSL_FLOAT, 1 },
	{ "u_ParticleLightVolume",	GLSL_INT, 1 },

	{ "u_FroxelFogMode",		GLSL_INT, 1 },
	{ "u_FroxelVolume",			GLSL_INT, 1 },
	{ "u_FroxelTail",			GLSL_INT, 1 },
	{ "u_FroxelSource",			GLSL_INT, 1 },
	{ "u_FroxelHistory",		GLSL_INT, 1 },
	{ "u_FroxelDynamic",		GLSL_INT, 1 },
	{ "u_FroxelCarry",			GLSL_INT, 1 },
	{ "u_FogL2Field", GLSL_INT, 1 },
	{ "u_FogL2Origin", GLSL_VEC4, 1 },
	{ "u_FogL2Settings", GLSL_VEC4, 1 },
	{ "u_LightFieldColor", GLSL_INT, 1 },
	{ "u_LightFieldLobes", GLSL_INT, 1 },
	{ "u_LightFieldOrigin", GLSL_VEC4, 1 },
	{ "u_LightFieldExtent", GLSL_VEC4, 1 },
	{ "u_VolumetricStaticGrid",	GLSL_INT, 1 },
	{ "u_VolumetricSunGrid",	GLSL_INT, 1 },
	{ "u_VolumetricLegacyGrid",	GLSL_INT, 1 },
	{ "u_FroxelSlice",			GLSL_INT, 1 },
	{ "u_FroxelNoise",			GLSL_INT, 1 },
	{ "u_FroxelMedia",			GLSL_INT, 1 },
	{ "u_FroxelTransmittance",	GLSL_INT, 1 },
	{ "u_FroxelExtinction",		GLSL_INT, 1 },
	{ "u_FroxelCarryT",			GLSL_INT, 1 },
	{ "u_LiquidPlanes",			GLSL_INT, 1 },
	{ "u_WaterReflectionCausticMap", GLSL_INT, 1 },
	{ "u_LiquidCausticMap",		GLSL_INT, 1 },
	{ "u_LiquidSurface",		GLSL_VEC4, 1 },

	{ "u_FPlusLights",			GLSL_INT, 1 },
	{ "u_FPlusGridMap",			GLSL_INT, 1 },
	{ "u_FPlusIndexMap",		GLSL_INT, 1 },

	{ "u_PomGroups",			GLSL_INT, 1 },
	{ "u_PomParams",			GLSL_VEC4, 1 },
	{ "u_PomParams2",			GLSL_VEC4, 1 },
	{ "u_PomHeightSlope",		GLSL_VEC2, 1 },
	{ "u_PomFade",				GLSL_VEC4, 1 },

	{ "u_PomShadow",			GLSL_VEC4, 1 },
	{ "u_PomTraversal",			GLSL_VEC4, 1 },
	{ "u_PomLod",				GLSL_VEC4, 1 },
	{ "u_PomDebug",				GLSL_VEC4, 1 },

	{ "u_LtcMatrixMap",			GLSL_INT, 1 },
	{ "u_LtcAmplitudeMap",		GLSL_INT, 1 },
	{ "u_LtcShadowMap",			GLSL_INT, 1 },
	{ "u_LtcSaberScreenMap",	GLSL_INT, 1 },
	{ "u_LtcScreenParams",		GLSL_VEC4, 1 },
	{ "u_LtcSaber0",			GLSL_VEC4, 1 },
	{ "u_LtcSaberAxis0",		GLSL_VEC4, 1 },
	{ "u_LtcSaber1",			GLSL_VEC4, 1 },
	{ "u_LtcSaberAxis1",		GLSL_VEC4, 1 },

	{ "u_WeatherDepthMap",		GLSL_INT, 1 },
	{ "u_WeatherMvp",			GLSL_MAT4x4, 1 },
	{ "u_WetnessUpdate",		GLSL_VEC4, 1 },
	{ "u_RunoffTrailUpdate",	GLSL_VEC4, 1 },
	{ "u_WetnessParams",		GLSL_VEC4, 1 },
	{ "u_WetnessParams2",		GLSL_VEC4, 1 },
	{ "u_WetnessParams3",		GLSL_VEC4, 1 },
	{ "u_PuddleParams",		GLSL_VEC4, 1 },
	{ "u_PuddleParams2",		GLSL_VEC4, 1 },
	{ "u_PuddleHeight",		GLSL_VEC4, 1 },
	{ "u_PuddleRipple",		GLSL_VEC4, 1 },
	{ "u_PuddleRippleAge",	GLSL_VEC2, 1 },
	{ "u_WaterRippleStep",	GLSL_VEC4, 1 },
	{ "u_RunoffParams",		GLSL_VEC4, 1 },
	{ "u_RunoffParams2",		GLSL_VEC4, 1 },
	{ "u_RunoffFrame",		GLSL_VEC4, 1 },
	{ "u_WeatherMaterial",	GLSL_VEC4, 1 },
	{ "u_PrecipitationOptics", GLSL_VEC4, 3 },
	{ "u_WaterContact",		GLSL_VEC4, WATER_CONTACT_VEC4S },

	{ "u_SkinParams",			GLSL_VEC4, 1 },
	{ "u_SkinWrap",				GLSL_VEC4, 1 },
	{ "u_SkinMaskMap",			GLSL_INT, 1 },
	{ "u_SkinKernel",			GLSL_VEC4, SKIN_SSS_MAX_TAPS },
	{ "u_SkinSettings",			GLSL_VEC4, 1 },
	{ "u_SkinSettings2",		GLSL_VEC4, 1 },

	{ "u_WeatherType",			GLSL_INT, 1 },
	{ "u_RainStreak",			GLSL_VEC4, 1 },
	{ "u_RainShade",			GLSL_VEC4, 1 },
	{ "u_RainFlow",			GLSL_VEC4, 1 },
	{ "u_RainLod",			GLSL_VEC4, 1 },
	{ "u_RainLight",			GLSL_VEC4, 1 },
	{ "u_RainProfileEnabled",	GLSL_INT, 1 },
	{ "u_RainDynamic",			GLSL_VEC4, 1 },
	{ "u_CameraVelocity",		GLSL_VEC3, 1 },

	{ "u_WeatherSurfaceMap",	GLSL_INT, 1 },
	{ "u_WeatherImpactClass",	GLSL_FLOAT, 1 },
	{ "u_WeatherImpactMap",	GLSL_INT, 1 },
	{ "u_SplashParams",			GLSL_VEC4, 1 },
	{ "u_SplashParams2",		GLSL_VEC4, 1 },
	{ "u_SplashClassParams",	GLSL_VEC4, 1 },
	{ "u_SplashClassParams2",	GLSL_VEC4, 1 },

	{ "u_FoliageFieldMap",		GLSL_INT, 1 },
	{ "u_FoliageFieldPrevMap",	GLSL_INT, 1 },
	{ "u_FoliageFieldDebug",	GLSL_VEC4, 1 },

	{ "u_LightCookieMap",		GLSL_INT, 1 },
	{ "u_LightCookieParams",	GLSL_VEC4, 1 },

	{ "u_Atmosphere",			GLSL_VEC4, 8 },
	{ "u_AtmosphereInvViewProjection", GLSL_MAT4x4, 1 },
	{ "u_AtmosphereTransmittanceMap", GLSL_INT, 1 },
	{ "u_AtmosphereMultiScatterMap", GLSL_INT, 1 },
	{ "u_AtmosphereSkyViewMap",	GLSL_INT, 1 },

	{ "u_Cloud",				GLSL_VEC4, CLOUD_UNIFORM_VEC4S },
	{ "u_CloudInvViewProjection", GLSL_MAT4x4, 1 },
	{ "u_CloudPrevViewProjection", GLSL_MAT4x4, 1 },
	{ "u_CloudShapeMap",		GLSL_INT, 1 },
	{ "u_CloudDetailMap",		GLSL_INT, 1 },
	{ "u_CloudWeatherMap",		GLSL_INT, 1 },
	{ "u_CloudCurrentMap",		GLSL_INT, 1 },
	{ "u_CloudCurrentDepthMap",	GLSL_INT, 1 },
	{ "u_CloudHistoryMap",		GLSL_INT, 1 },
	{ "u_CloudHistoryDepthMap",	GLSL_INT, 1 },
	{ "u_CloudShadow",			GLSL_VEC4, 2 },
	{ "u_SmokeShadowMap",         GLSL_INT, 1 },
	{ "u_SmokeShadowSlot",        GLSL_INT, 1 },
	{ "u_SmokeShadowDepth",       GLSL_VEC2, 1 },
	{ "u_SmokeShadowRay",         GLSL_VEC4, 3 },
	{ "u_SmokeShadowParallel",    GLSL_INT, 1 },
	{ "u_SmokeSunShadowMap",      GLSL_INT, 1 },
	{ "u_SmokeSunShadowProjection", GLSL_VEC4, 4 },
	{ "u_SmokeSunShadowDepth",    GLSL_VEC2, 1 },
	{ "u_SmokeShadowCount",       GLSL_INT, 1 },
	{ "u_SmokeShadowCenter",      GLSL_VEC4, MAX_SMOKE_SHADOW_CASTERS },
	{ "u_SmokeShadowExtent",      GLSL_VEC4, MAX_SMOKE_SHADOW_CASTERS },
	{ "u_CloudShadowMap",		GLSL_INT, 1 },

	{ "u_Water",				GLSL_VEC4, WATER_UNIFORM_VEC4S },
	{ "u_WaterSceneMap",		GLSL_INT, 1 },
	{ "u_WaterDepthMap",		GLSL_INT, 1 },
	{ "u_WaterNormalMap",		GLSL_INT, 1 },
	{ "u_WaterInteractionMap",	GLSL_INT, 1 },
	{ "u_WaterPrevInteractionMap", GLSL_INT, 1 },
	{ "u_WaterMotion",			GLSL_VEC4, WATER_MOTION_VEC4S },
	{ "u_WaterInteractionState",	GLSL_INT, 1 },
	{ "u_WaterInteractionSource",	GLSL_INT, 1 },
	{ "u_WaterBathymetryMap",	GLSL_INT, 1 },
	{ "u_WaterInteractionSim0",	GLSL_VEC4, 1 },
	{ "u_WaterInteractionSim1",	GLSL_VEC4, 1 },
	{ "u_WaterInteractionDomain",	GLSL_VEC4, 1 },
	{ "u_WaterBathymetryParams",	GLSL_VEC4, 1 },
	{ "u_WaterRainMap",		GLSL_INT, 1 },
	{ "u_WaterRainParams",	GLSL_VEC4, 1 },
	{ "u_WaterFoamMap",		GLSL_INT, 1 },
	{ "u_WaterFoamSourceMap",	GLSL_INT, 1 },
	{ "u_WaterFoamParams",		GLSL_VEC4, 1 },
	{ "u_WaterFoamFlow",		GLSL_VEC4, 1 },
	{ "u_WaterWhitewaterParams",	GLSL_VEC4, 1 },
	{ "u_WaterFoamSources",	GLSL_VEC4, 1 },
	{ "u_WaterFoamInteraction",	GLSL_INT, 1 },
	{ "u_WaterFoamInteractionRect",	GLSL_VEC4, 1 },
	{ "u_WaterFlowField",		GLSL_INT, 1 },
	{ "u_WaterFlowFieldParams",	GLSL_VEC4, 1 },
	{ "u_WaterFlowParams",	GLSL_VEC4, 2 },
	{ "u_WaterSpillway",		GLSL_VEC4, 3 },
	{ "u_WaterBodyOptics",		GLSL_VEC4, 1 },
	{ "u_WaterBakedLight",		GLSL_VEC4, 1 },
	{ "u_WaterFoamPattern",	GLSL_INT, 1 },
	{ "u_WaterfallCubeMap",	GLSL_INT, 1 },
	{ "u_WaterPass", GLSL_VEC4, 1 },
	{ "u_WaterTess", GLSL_VEC4, 1 },
	{ "u_WaterTessRange", GLSL_VEC4, 1 },
	{ "u_WaterOptics2", GLSL_VEC4, 1 },
	{ "u_GlowMap", GLSL_INT, 1 },

	{ "u_WaterParticles",		GLSL_VEC4, 2 },

	{ "u_WaterIntersection",	GLSL_VEC4, 11 },
	{ "u_WaterIntersectionMap",	GLSL_INT, 1 },
	{ "u_WaterFoamIntersectionMap",	GLSL_INT, 1 },
	{ "u_WaterFoamIntersectionParams",	GLSL_VEC4, 1 },
	{ "u_FPlusCluster",			GLSL_VEC4, 8 },

	{ "u_CubeFaceViewProj",		GLSL_MAT4x4, 6 },
	{ "u_CubeLayer",			GLSL_VEC4, 1 },
	{ "u_PhongParams", GLSL_VEC4, 1 },
	{ "u_PhongViewProjection", GLSL_MAT4x4, 1 },
	{ "u_VoronoiHeight", GLSL_INT, 1 },
	{ "u_VoronoiViewOrigin", GLSL_VEC3, 1 },
	{ "u_RtStaticBuffer",		GLSL_INT, 1 },
	{ "u_RtDynamicBuffer",		GLSL_INT, 1 },
	{ "u_RtScene",				GLSL_VEC4, 1 },
	{ "u_RtParams",				GLSL_VEC4, 4 },
	{ "u_RtLights",				GLSL_VEC4, 8 },
	{ "u_RtHistory",			GLSL_VEC4, 1 },
	{ "u_RtViewToWorld",		GLSL_MAT4x4, 1 },
	{ "u_RtShadowMap",			GLSL_INT, 1 },
	{ "u_RtDepthMap",			GLSL_INT, 1 },
	{ "u_SkyDiffuseBuffer",		GLSL_INT, 1 },
	{ "u_SkyDiffuseParams",		GLSL_VEC4, 1 },
	{ "u_SkyDiffuseDome",		GLSL_VEC4, 1 },
	{ "u_SkyDiffuseBounds",		GLSL_VEC4, 1 },
	{ "u_SkyDiffuseSun",		GLSL_VEC4, 1 },
	{ "u_SkyDiffuseSunRgb",		GLSL_VEC4, 1 },
	{ "u_RtCascadeMap",			GLSL_INT, 1 },
	{ "u_RtCascadeMvp",			GLSL_MAT4x4, 3 },
	{ "u_RtCascadeInfo",			GLSL_VEC4, 3 },
	{ "u_RtHybrid",				GLSL_VEC4, 1 },
	{ "u_FxMatrix",				GLSL_MAT4x4, 2 },
	{ "u_FxParams",				GLSL_VEC4, 4 },
};

static_assert(ARRAY_LEN(uniformsInfo) == UNIFORM_COUNT,
	"uniformsInfo must stay in sync with uniform_t");

static void GLSL_PrintProgramInfoLog(GLuint object, qboolean developerOnly)
{
	char msgPart[1024];
	int maxLength = 0;
	int printLevel = developerOnly ? PRINT_DEVELOPER : PRINT_ALL;

	qglGetProgramiv(object, GL_INFO_LOG_LENGTH, &maxLength);

	if (maxLength <= 0)
	{
		ri.Printf(printLevel, "No compile log.\n");
		return;
	}

	ri.Printf(printLevel, "compile log:\n");

	if (maxLength < 1023)
	{
		qglGetProgramInfoLog(object, maxLength, &maxLength, msgPart);

		msgPart[maxLength + 1] = '\0';

		ri.Printf(printLevel, "%s\n", msgPart);
	}
	else
	{
		char *msg = (char *)R_Malloc(maxLength, TAG_SHADERTEXT);

		qglGetProgramInfoLog(object, maxLength, &maxLength, msg);

		for(int i = 0; i < maxLength; i += 1023)
		{
			Q_strncpyz(msgPart, msg + i, sizeof(msgPart));

			ri.Printf(printLevel, "%s\n", msgPart);
		}

		Z_Free(msg);
	}
}

static void GLSL_PrintShaderInfoLog(GLuint object, qboolean developerOnly)
{
	char           *msg;
	static char     msgPart[1024];
	int             maxLength = 0;
	int             i;
	int             printLevel = developerOnly ? PRINT_DEVELOPER : PRINT_ALL;

	qglGetShaderiv(object, GL_INFO_LOG_LENGTH, &maxLength);

	if (maxLength <= 0)
	{
		ri.Printf(printLevel, "No compile log.\n");
		return;
	}

	ri.Printf(printLevel, "compile log:\n");

	if (maxLength < 1023)
	{
		qglGetShaderInfoLog(object, maxLength, &maxLength, msgPart);

		msgPart[maxLength + 1] = '\0';

		ri.Printf(printLevel, "%s\n", msgPart);
	}
	else
	{
		msg = (char *)R_Malloc(maxLength, TAG_SHADERTEXT);

		qglGetShaderInfoLog(object, maxLength, &maxLength, msg);

		for(i = 0; i < maxLength; i += 1024)
		{
			Q_strncpyz(msgPart, msg + i, sizeof(msgPart));

			ri.Printf(printLevel, "%s\n", msgPart);
		}

		Z_Free(msg);
	}
}

static void GLSL_PrintShaderSource(GLuint shader)
{
	int maxLength = 0;
	qglGetShaderiv(shader, GL_SHADER_SOURCE_LENGTH, &maxLength);

	if ( maxLength == 0 )
	{
		Com_Printf("No shader source available to output\n");
		return;
	}

	char *msg = (char *)R_Malloc(maxLength, TAG_SHADERTEXT);
	qglGetShaderSource(shader, maxLength, nullptr, msg);

	for (int i = 0; i < maxLength; i += 1023)
	{
		char msgPart[1024];
		Q_strncpyz(msgPart, msg + i, sizeof(msgPart));
		ri.Printf(PRINT_ALL, "%s\n", msgPart);
	}

	Z_Free(msg);
}

/*
Q_strcat for the stage source buffer. Q_strcat copies with strncpy, which
fills the whole rest of the destination with zeros on every call: with a
buffer sized for lightall (hundreds of KB) and about 50 calls per header that
was tens of MB of writes per stage, most of the time of a cached start.
*/
static void GLSL_HeaderCat( char *dest, size_t size, const char *src )
{
	const size_t used = strlen(dest);
	if ( used + 1 >= size )
		return;
	const size_t length = std::min(strlen(src), size - used - 1);
	memcpy(dest + used, src, length);
	dest[used + length] = '\0';
}

static size_t GLSL_GetShaderHeader(
	GLenum shaderType,
	const GLcharARB *extra,
	const GPUShaderDesc *library,
	int firstLineNumber,
	char *dest,
	size_t size)
{
	dest[0] = '\0';

	const bool modernStage = shaderType == GL_COMPUTE_SHADER ||
		shaderType == GL_TESS_CONTROL_SHADER || shaderType == GL_TESS_EVALUATION_SHADER ||
		(extra && strstr(extra, "#define USE_RAIN_LIGHTING_STATS"));
	GLSL_HeaderCat(dest, size, modernStage ? "#version 430 core\n" : "#version 150 core\n");

	GLSL_HeaderCat(dest, size,
					"#ifndef M_PI\n"
					"#define M_PI 3.14159265358979323846\n"
					"#endif\n");

	GLSL_HeaderCat(dest, size,
					 va("#ifndef deformGen_t\n"
						"#define deformGen_t\n"
						"#define DEFORM_NONE %i\n"
						"#define DEFORM_WAVE %i\n"
						"#define DEFORM_NORMALS %i\n"
						"#define DEFORM_BULGE %i\n"
						"#define DEFORM_BULGE_UNIFORM %i\n"
						"#define DEFORM_MOVE %i\n"
						"#define DEFORM_PROJECTION_SHADOW %i\n"
						"#define DEFORM_DISINTEGRATION %i\n"
						"#define WF_NONE %i\n"
						"#define WF_SIN %i\n"
						"#define WF_SQUARE %i\n"
						"#define WF_TRIANGLE %i\n"
						"#define WF_SAWTOOTH %i\n"
						"#define WF_INVERSE_SAWTOOTH %i\n"
						"#endif\n",
						DEFORM_NONE,
						DEFORM_WAVE,
						DEFORM_NORMALS,
						DEFORM_BULGE,
						DEFORM_BULGE_UNIFORM,
						DEFORM_MOVE,
						DEFORM_PROJECTION_SHADOW,
						DEFORM_DISINTEGRATION,
						GF_NONE,
						GF_SIN,
						GF_SQUARE,
						GF_TRIANGLE,
						GF_SAWTOOTH,
						GF_INVERSE_SAWTOOTH));

	GLSL_HeaderCat(dest, size,
					 va("#ifndef tcGen_t\n"
						"#define tcGen_t\n"
						"#define TCGEN_LIGHTMAP %i\n"
						"#define TCGEN_LIGHTMAP1 %i\n"
						"#define TCGEN_LIGHTMAP2 %i\n"
						"#define TCGEN_LIGHTMAP3 %i\n"
						"#define TCGEN_TEXTURE %i\n"
						"#define TCGEN_ENVIRONMENT_MAPPED %i\n"
						"#define TCGEN_ENVIRONMENT_MAPPED_SP %i\n"
						"#define TCGEN_ENVIRONMENT_MAPPED_SP_FP %i\n"
						"#define TCGEN_FOG %i\n"
						"#define TCGEN_VECTOR %i\n"
						"#endif\n",
						TCGEN_LIGHTMAP,
						TCGEN_LIGHTMAP1,
						TCGEN_LIGHTMAP2,
						TCGEN_LIGHTMAP3,
						TCGEN_TEXTURE,
						TCGEN_ENVIRONMENT_MAPPED,
						TCGEN_ENVIRONMENT_MAPPED_SP,
						TCGEN_ENVIRONMENT_MAPPED_SP_FP,
						TCGEN_FOG,
						TCGEN_VECTOR));

	GLSL_HeaderCat(dest, size,
					 va("#ifndef colorGen_t\n"
						"#define colorGen_t\n"
						"#define CGEN_LIGHTING_DIFFUSE %i\n"
						"#define CGEN_DISINTEGRATION_1 %i\n"
						"#define CGEN_DISINTEGRATION_2 %i\n"
						"#endif\n",
						CGEN_LIGHTING_DIFFUSE,
						CGEN_DISINTEGRATION_1,
						CGEN_DISINTEGRATION_2));

	GLSL_HeaderCat(dest, size,
					 va("#ifndef alphaGen_t\n"
						"#define alphaGen_t\n"
						"#define AGEN_LIGHTING_SPECULAR %i\n"
						"#define AGEN_LIGHTING_SPECULAR_STATIC %i\n"
						"#define AGEN_PORTAL %i\n"
						"#endif\n",
						AGEN_LIGHTING_SPECULAR,
						AGEN_LIGHTING_SPECULAR_STATIC,
						AGEN_PORTAL));

	GLSL_HeaderCat(dest, size,
					 va("#define ALPHA_TEST_GT0 %i\n"
						"#define ALPHA_TEST_LT128 %i\n"
						"#define ALPHA_TEST_GE128 %i\n"
						"#define ALPHA_TEST_GE192 %i\n"
						"#define ALPHA_TEST_E255 %i\n",
						ALPHA_TEST_GT0,
						ALPHA_TEST_LT128,
						ALPHA_TEST_GE128,
						ALPHA_TEST_GE192,
						ALPHA_TEST_E255));

	GLSL_HeaderCat(dest, size,
		va("#define MAX_G2_BONES %i\n",
			MAX_G2_BONES));

	GLSL_HeaderCat(dest, size,
		va("#define MAX_FOG_SHAFT_VECTORS %i\n", MAX_FOG_SHAFT_VECTORS));
	GLSL_HeaderCat(dest, size,
		va("#define MAX_GPU_FOGS %i\n",
			MAX_GPU_FOGS));

	GLSL_HeaderCat(dest, size,
		va("#define MAX_DLIGHTS %i\n",
			MAX_DLIGHTS));

	GLSL_HeaderCat(dest, size,
		va("#define DSHADOW_MAP_SIZE %i\n",
			DSHADOW_MAP_SIZE));

	// r_<feature>Compare (tr_compare.cpp): the RC_* ids, and the split test of
	// programs that declare u_CompareSplit / u_CompareMask of the Scene block
	{
		static char compareDefines[8192];
		if ( !compareDefines[0] )
		{
#define COMPARE_FEATURE(id, key, group, cvar, master, activeMin, split, title, original, note) \
			Q_strcat(compareDefines, sizeof(compareDefines), va("#define " #id " %i\n", (int)id));
#include "tr_compare.inc"
#undef COMPARE_FEATURE
			Q_strcat(compareDefines, sizeof(compareDefines),
				"#define R_CompareOriginal(feature) (gl_FragCoord.x < u_CompareSplit.x && "
				"(u_CompareMask[(feature) >> 5] & (1 << ((feature) & 31))) != 0)\n");
		}
		GLSL_HeaderCat(dest, size, compareDefines);
	}

	// window size in pixels, set once after linking (GLSL_SetFBufScale): as a
	// uniform the sources, and so the cache keys, do not depend on the resolution
	GLSL_HeaderCat(dest, size, "uniform vec2 r_FBufScale;\n");

	// r_g2DualQuat (latched): the Bones / PreviousBones slots hold dual
	// quaternions (R_G2BoneToDualQuat); the skinned vertex shaders blend them
	// into the same mat4x3 the linear path builds, so everything after the
	// blend is shared. Vertex stage only: the only stage that skins.
	// r_g2SkinLinear (GLSL_BindProgram): r_g2DualQuatCompare 2, the slots
	// hold matrices again and are blended linearly.
	// r_g2DualQuat 2, optimized centers of rotation (Le & Hodgins 2016): the
	// slots hold quaternion, translation and scale (R_G2BoneToRotationSlot),
	// attr_G2Center is the vertex's center of rotation computed at load
	// (R_G2ComputeRotationCenters). Rotation = the blended quaternion, the
	// center moves with the linear blend: x' = R s (x - c) + LBS(c).
	if (shaderType == GL_VERTEX_SHADER && r_g2DualQuat && r_g2DualQuat->integer >= 2)
	{
		GLSL_HeaderCat(dest, size,
			"#define USE_G2_DUAL_QUAT\n"
			"#define USE_G2_ROTATION_CENTERS\n"
			"uniform int r_g2SkinLinear;\n"
			"in vec3 attr_G2Center;\n"
			"vec3 G2_SlotTransform(mat3x4 b, vec3 p)\n"
			"{\n"
			"\tp *= vec3(b[1].w, b[2].xy);\n"
			"\tvec3 u = cross(b[0].xyz, p) + b[0].w * p;\n"
			"\treturn p + 2.0 * cross(b[0].xyz, u) + b[1].xyz;\n"
			"}\n"
			"mat4x3 G2_DualQuatMatrix(mat3x4 b0, mat3x4 b1, mat3x4 b2, mat3x4 b3, vec4 w)\n"
			"{\n"
			"\tif (r_g2SkinLinear != 0)\n"
			"\t\treturn transpose(b0 * w.x + b1 * w.y + b2 * w.z + b3 * w.w);\n"
			"\tvec4 sw = vec4(w.x,\n"
			"\t\tdot(b0[0], b1[0]) < 0.0 ? -w.y : w.y,\n"
			"\t\tdot(b0[0], b2[0]) < 0.0 ? -w.z : w.z,\n"
			"\t\tdot(b0[0], b3[0]) < 0.0 ? -w.w : w.w);\n"
			"\tvec4 r = b0[0] * sw.x + b1[0] * sw.y + b2[0] * sw.z + b3[0] * sw.w;\n"
			"\tr *= inversesqrt(max(dot(r, r), 1e-12));\n"
			"\tvec3 s = vec3(b0[1].w, b0[2].xy) * w.x + vec3(b1[1].w, b1[2].xy) * w.y +\n"
			"\t\tvec3(b2[1].w, b2[2].xy) * w.z + vec3(b3[1].w, b3[2].xy) * w.w;\n"
			"\tvec3 c = attr_G2Center;\n"
			"\tvec3 lc = G2_SlotTransform(b0, c) * w.x + G2_SlotTransform(b1, c) * w.y +\n"
			"\t\tG2_SlotTransform(b2, c) * w.z + G2_SlotTransform(b3, c) * w.w;\n"
			"\tvec3 r2 = r.xyz + r.xyz;\n"
			"\tvec3 sq = r.xyz * r2;\n"
			"\tfloat xy = r.x * r2.y, xz = r.x * r2.z, yz = r.y * r2.z;\n"
			"\tvec3 wr = r.w * r2;\n"
			"\tmat3 m = mat3(\n"
			"\t\tvec3(1.0 - sq.y - sq.z, xy + wr.z, xz - wr.y) * s.x,\n"
			"\t\tvec3(xy - wr.z, 1.0 - sq.x - sq.z, yz + wr.x) * s.y,\n"
			"\t\tvec3(xz + wr.y, yz - wr.x, 1.0 - sq.x - sq.y) * s.z);\n"
			"\treturn mat4x3(m[0], m[1], m[2], lc - m * c);\n"
			"}\n");
	}
	else if (shaderType == GL_VERTEX_SHADER && r_g2DualQuat && r_g2DualQuat->integer)
	{
		GLSL_HeaderCat(dest, size,
			"#define USE_G2_DUAL_QUAT\n"
			"uniform int r_g2SkinLinear;\n"
			"mat4x3 G2_DualQuatMatrix(mat3x4 b0, mat3x4 b1, mat3x4 b2, mat3x4 b3, vec4 w)\n"
			"{\n"
			"\tif (r_g2SkinLinear != 0)\n"
			"\t\treturn transpose(b0 * w.x + b1 * w.y + b2 * w.z + b3 * w.w);\n"
			"\tvec4 sw = vec4(w.x,\n"
			"\t\tdot(b0[0], b1[0]) < 0.0 ? -w.y : w.y,\n"
			"\t\tdot(b0[0], b2[0]) < 0.0 ? -w.z : w.z,\n"
			"\t\tdot(b0[0], b3[0]) < 0.0 ? -w.w : w.w);\n"
			"\tvec4 r = b0[0] * sw.x + b1[0] * sw.y + b2[0] * sw.z + b3[0] * sw.w;\n"
			"\tvec4 d = b0[1] * sw.x + b1[1] * sw.y + b2[1] * sw.z + b3[1] * sw.w;\n"
			"\tvec3 s = b0[2].xyz * w.x + b1[2].xyz * w.y + b2[2].xyz * w.z + b3[2].xyz * w.w;\n"
			"\tfloat inv = inversesqrt(max(dot(r, r), 1e-12));\n"
			"\tr *= inv;\n"
			"\td *= inv;\n"
			"\tvec3 t = 2.0 * (r.w * d.xyz - d.w * r.xyz + cross(r.xyz, d.xyz));\n"
			"\tvec3 r2 = r.xyz + r.xyz;\n"
			"\tvec3 sq = r.xyz * r2;\n"
			"\tfloat xy = r.x * r2.y, xz = r.x * r2.z, yz = r.y * r2.z;\n"
			"\tvec3 wr = r.w * r2;\n"
			"\treturn mat4x3(\n"
			"\t\tvec3(1.0 - sq.y - sq.z, xy + wr.z, xz - wr.y) * s.x,\n"
			"\t\tvec3(xy - wr.z, 1.0 - sq.x - sq.z, yz + wr.x) * s.y,\n"
			"\t\tvec3(xz + wr.y, yz - wr.x, 1.0 - sq.x - sq.y) * s.z,\n"
			"\t\tt);\n"
			"}\n");
	}

	if (r_deluxeSpecular->value > 0.000001f)
		GLSL_HeaderCat(dest, size, va("#define r_deluxeSpecular %f\n", r_deluxeSpecular->value));

	if (r_volumetricFog->integer)
		GLSL_HeaderCat(dest, size, va("#define r_volumetricFogSamples %i\n", r_volumetricFogSamples->integer));

	// froxel volumetric fog (tr_volumetric.cpp): also enables the froxel
	// lookup of the fog pass, generic and surface sprite programs
	if (R_VolumetricFroxelEnabled())
	{
		GLSL_HeaderCat(dest, size, "#define USE_FROXEL_FOG\n");
		// local fog volumes (tr_fogvolume.cpp), sizes of the VolumetricFog block
		GLSL_HeaderCat(dest, size, va("#define MAX_GPU_FOG_VOLUMES %i\n", MAX_GPU_FOG_VOLUMES));
		GLSL_HeaderCat(dest, size, va("#define FROXEL_MAX_SLICES %i\n", FROXEL_MAX_SLICES));
		GLSL_HeaderCat(dest, size, va("#define FROXEL_LOCAL_POOL %i\n", FROXEL_LOCAL_POOL));
		GLSL_HeaderCat(dest, size, va("#define FROXEL_EXTINCTION_PALETTE %i\n", FROXEL_EXTINCTION_PALETTE));
		// RGB extinction (r_volumetricFogRGBExtinction, latched): transmittance per channel
		if (R_VolumetricFroxelRGB())
			GLSL_HeaderCat(dest, size, "#define USE_FROXEL_RGB\n");
		// liquid media (r_volumetricWater, latched): size of the Liquids block
		if (R_LiquidsAvailable())
			GLSL_HeaderCat(dest, size, va("#define MAX_GPU_LIQUIDS %i\n", MAX_GPU_LIQUIDS));
	}

	if (r_cubeMapping->integer || r_glassSurface->integer)
	{
		GLSL_HeaderCat(dest, size, va("#define CUBEMAP_RESOLUTION float(%i)\n", CUBE_MAP_SIZE));
		GLSL_HeaderCat(dest, size, va("#define ROUGHNESS_MIPS float(%i)\n", CUBE_MAP_ROUGHNESS_MIPS));
	}

	GLSL_HeaderCat(dest, size, "#define USE_ALPHA_TEST\n");

	// The modern sun path uses raw depth and manual comparisons. This must be
	// decided with texture creation, so the A/B switch is latched.
	if (r_sunShadowMode->integer)
		GLSL_HeaderCat(dest, size, "#define USE_SHADOWS2\n");
	// a permutation, not a uniform branch: off leaves lightall unchanged
	// r_sunShadowModelLayer: models are not in the soft layers, so the character
	// layers have nothing to separate there
	// r_sunShadowMode 2 (ray traced): layers 3-5 hold the casters the tracer
	// does not have instead, the models are traced
	if (R_RtShadowsSunEnabled())
		GLSL_HeaderCat(dest, size, "#define USE_RT_SHADOWS\n");
	if (r_foliageShadowTransmission->integer && r_sunShadowMode->integer == 1 && r_sunlightMode->integer)
		GLSL_HeaderCat(dest, size, "#define USE_FOLIAGE_SHADOW_TRANSMISSION\n");
	// r_dlightMode 3: traced visibility of up to four dynamic lights
	if (R_RtShadowsLightsEnabled())
		GLSL_HeaderCat(dest, size, "#define USE_RT_DSHADOWS\n");
	if (!R_RtShadowsSunEnabled() && r_sunShadowMode->integer && r_sunShadowModelLayer->integer == 1)
		GLSL_HeaderCat(dest, size, "#define USE_SUN_SHADOW_SPLIT\n");
	else if (!R_RtShadowsSunEnabled() && r_sunShadowMode->integer && r_sunShadowModelLayer->integer == 2)
		GLSL_HeaderCat(dest, size, "#define USE_PCSS_CHARACTER_LAYERS\n");

	// screen-space AO / contact shadow map (u_SSAOMap), tr_ao.cpp
	if (R_AOResourcesEnabled())
		GLSL_HeaderCat(dest, size, "#define USE_SSAO\n");

	// lightall writes the SSR material attachments of renderFbo, tr_ssr.cpp
	if (R_SSROpaqueResourcesEnabled())
	{
		GLSL_HeaderCat(dest, size, "#define USE_SSR\n");
		if (r_ssrRoughOcclusion->integer)
			GLSL_HeaderCat(dest, size, "#define USE_SSR_ROUGH_OCCLUSION\n");
	}

	// lightall writes the SSGI source / receiver attachments, tr_ssgi.cpp
	if (R_SSGIResourcesEnabled())
		GLSL_HeaderCat(dest, size, "#define USE_SSGI\n");

	// skin scattering, tr_skinsss.cpp: wrap / split of the skin diffuse light
	// (r_skinSSS >= 1), and the skin diffuse attachment of renderFbo (2)
	if (R_SkinSSSMode() >= 1)
		GLSL_HeaderCat(dest, size, "#define USE_SKIN_SSS\n");
	if (R_SkinSSSResourcesEnabled())
		GLSL_HeaderCat(dest, size, "#define USE_SKIN_SSS_BUFFER\n");

	// lightall wets rain exposed surfaces, tr_weather.cpp
	if (R_WeatherWetnessEnabled())
	{
		GLSL_HeaderCat(dest, size, "#define USE_WETNESS\n");
		if (R_WeatherWetnessFilmEnabled())
			GLSL_HeaderCat(dest, size, "#define USE_WEATHER_WET_FILM\n");
	}
	if (R_WeatherWetnessPersistenceEnabled())
		GLSL_HeaderCat(dest, size, "#define USE_WETNESS_PERSISTENCE\n");

	if (r_hdr->integer && (r_toneMap->integer || r_forceToneMap->integer))
		GLSL_HeaderCat(dest, size, "#define USE_TONEMAPPING\n");
	if (r_pbrPhysical->integer)
	{
		GLSL_HeaderCat(dest, size, "#define USE_PHYSICAL_PBR\n");
		const float meters = R_PBRMetersPerWorldUnit();
		GLSL_HeaderCat(dest, size, va("#define PBR_METERS_PER_WORLD_UNIT_SQUARED %.12g\n",
			meters * meters));
	}

	// cloud shadow lookup of lightall and the froxel injection (r_clouds is
	// latched, r_cloudShadows switches it per frame), tr_clouds.cpp
	if (R_CloudsEnabled() && R_CloudShadowsAvailable())
		GLSL_HeaderCat(dest, size, "#define USE_CLOUD_SHADOWS\n");

	// r_shadowLayered: generic / lightall vertex shaders write gl_Layer. The
	// directive has to precede the shader code (the library comes after it).
	if (extra && shaderType == GL_VERTEX_SHADER && glRefConfig.vsLayerExtension &&
		strstr(extra, "#define USE_VS_LAYER\n"))
	{
		GLSL_HeaderCat(dest, size, va("#extension %s : enable\n", glRefConfig.vsLayerExtension));
	}

	if (extra)
	{
		GLSL_HeaderCat(dest, size, extra);
	}

	if (library)
	{
		// Shared functions (see GLSL_LoadGPUShader). Errors in them are
		// reported as source string 1 with the line numbers of their file.
		GLSL_HeaderCat(dest, size, va("\n#line %d 1\n", library->firstLineNumber - 1));
		GLSL_HeaderCat(dest, size, library->source);
		GLSL_HeaderCat(dest, size, va("\n#line %d 0\n", firstLineNumber - 1));
	}
	else
	{
		// OK we added a lot of stuff but if we do something bad in the GLSL
		// shaders then we want the proper line so we have to reset the line
		// counting
		GLSL_HeaderCat(dest, size, va("\n#line %d\n", firstLineNumber - 1));
	}

	return strlen(dest);
}

static bool GLSL_IsGPUShaderCompiled (GLuint shader)
{
	GLint compiled;
	qglGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
	return (compiled == GL_TRUE);
}

static GLuint GLSL_CompileGPUShader(
	GLuint program,
	const GLchar *buffer,
	int size,
	GLenum shaderType)
{
	GLuint shader = qglCreateShader(shaderType);
	if ( shader == 0 )
	{
		return 0;
	}

	qglShaderSource(shader, 1, &buffer, &size);
	qglCompileShader(shader);
	GLSL_PresentStartupIfDue();
	GLSL_WaitForShader(shader);

	const bool compiled = GLSL_IsGPUShaderCompiled(shader);
	GLSL_PresentStartupIfDue();
	if ( !compiled )
	{
		GLSL_PrintShaderSource(shader);
		GLSL_PrintShaderInfoLog(shader, qfalse);

		qglDeleteShader(shader);

		ri.Error(ERR_FATAL, "Couldn't compile shader");
		return 0;
	}

	return shader;
}

static const char *GLSL_GetShaderFileSuffix( GLenum shaderType )
{
	static struct
	{
		GLenum shaderType;
		const char *extension;
	} shaderToFileExtensionSuffix[] = {
		{ GL_VERTEX_SHADER, "vp" },
		{ GL_FRAGMENT_SHADER, "fp" },
		{ GL_GEOMETRY_SHADER, "gp" },
		{ GL_TESS_CONTROL_SHADER, "tc" },
		{ GL_TESS_EVALUATION_SHADER, "te" },
	};

	for ( const auto& suffix : shaderToFileExtensionSuffix )
	{
		if ( shaderType == suffix.shaderType )
		{
			return suffix.extension;
		}
	}

	return nullptr;
}

static size_t GLSL_LoadGPUShaderSource(
	const char *name,
	const char *fallback,
	GLenum shaderType,
	char *dest,
	int destSize)
{
	const char *shaderSuffix = GLSL_GetShaderFileSuffix(shaderType);
	assert(shaderSuffix != nullptr);

	char filename[MAX_QPATH];
	Com_sprintf(filename, sizeof(filename), "glsl/%s_%s.glsl", name, shaderSuffix);

	int shaderTextLen = 0;
	GLcharARB *buffer = nullptr;
	if ( r_externalGLSL->integer )
	{
		shaderTextLen = ri.FS_ReadFile(filename, (void **)&buffer);
		if (buffer && shaderTextLen <= 0)
		{
			ri.FS_FreeFile(buffer);
			buffer = nullptr;
		}
		// A per-stage override would bypass local variant selection above.
		if (buffer && R_LocalSceneRequested() && fallback &&
			(strstr(fallback, "LocalPointAttenuation") || strstr(fallback, "LS_LOCAL")))
		{
			ri.Printf(PRINT_WARNING, "Local LightScene ignores incompatible stage override %s\n", filename);
			ri.FS_FreeFile(buffer);
			buffer = nullptr;
		}
	}

	const char *shaderText = nullptr;
	if ( !buffer )
	{
		if ( fallback )
		{
			ri.Printf(PRINT_DEVELOPER, "...loading built-in '%s'\n", filename);
			shaderText = fallback;
			shaderTextLen = strlen(shaderText);
			ri.Printf(PRINT_DEVELOPER, "...loading '%s'\n", filename);
		}
		else
		{
			ri.Printf(PRINT_DEVELOPER, "couldn't load '%s'\n", filename);
			return 0;
		}
	}
	else
	{
		ri.Printf(PRINT_DEVELOPER, "...loading '%s'\n", filename);
		shaderText = buffer;
	}

	int result = 0;
	if ( destSize >= (shaderTextLen + 1) )
	{
		// not Q_strncpyz: no zero fill of the rest of the buffer
		memcpy(dest, shaderText, shaderTextLen);
		dest[shaderTextLen] = '\0';
		result = strlen(dest);
	}

	if ( buffer )
	{
		ri.FS_FreeFile(buffer);
	}

	return result;
}

static void GLSL_LinkProgram(GLuint program)
{
	qglLinkProgram(program);
	GLSL_PresentStartupIfDue();
	GLSL_WaitForProgram(program);

	GLint linked;
	qglGetProgramiv(program, GL_LINK_STATUS, &linked);
	GLSL_PresentStartupIfDue();
	if ( linked != GL_TRUE )
	{
		GLSL_PrintProgramInfoLog(program, qfalse);
		ri.Printf(PRINT_ALL, "\n");
		ri.Error(ERR_FATAL, "shaders failed to link");
	}
}

#if defined(_DEBUG)
static void GLSL_ShowProgramUniforms(GLuint program)
{
	int             i, count, size;
	GLenum			type;
	char            uniformName[1000];

	// install the executables in the program object as part of current state.
	qglUseProgram(program);

	// check for GL Errors

	// query the number of active uniforms
	qglGetProgramiv(program, GL_ACTIVE_UNIFORMS, &count);

	// Loop over each of the active uniforms, and set their value
	for(i = 0; i < count; i++)
	{
		qglGetActiveUniform(program, i, sizeof(uniformName), NULL, &size, &type, uniformName);

		ri.Printf(PRINT_DEVELOPER, "active uniform: '%s'\n", uniformName);
	}

	qglUseProgram(0);
}
#endif

// program interface, bound before linking (here and in rend2_glslc jobs)
static const char *shaderInputNames[] = {
	"attr_Position",  // ATTR_INDEX_POSITION
	"attr_TexCoord0",  // ATTR_INDEX_TEXCOORD0
	"attr_TexCoord1",  // ATTR_INDEX_TEXCOORD1
	"attr_TexCoord2",  // ATTR_INDEX_TEXCOORD2
	"attr_TexCoord3",  // ATTR_INDEX_TEXCOORD3
	"attr_TexCoord4",  // ATTR_INDEX_TEXCOORD4
	"attr_Tangent",  // ATTR_INDEX_TANGENT
	"attr_Normal",  // ATTR_INDEX_NORMAL
	"attr_Color",  // ATTR_INDEX_COLOR
	"attr_LightDirection",  // ATTR_INDEX_LIGHTDIRECTION
	"attr_BoneIndexes",  // ATTR_INDEX_BONE_INDEXES
	"attr_BoneWeights",  // ATTR_INDEX_BONE_WEIGHTS
	"attr_Position2",  // ATTR_INDEX_POSITION2
#ifdef REND2_SP_MD3
	"attr_Tangent2",  // ATTR_INDEX_TANGENT2
	"attr_Normal2",  // ATTR_INDEX_NORMAL2
#endif
	"attr_G2Center",  // ATTR_INDEX_G2_CENTER
};

static const char *xfbVarNames[XFB_VAR_COUNT] = {
	"var_Position",
	"var_Velocity",
	"var_Impact",
};

static const char *shaderOutputNames[] = {
	"out_Color",  // Color output
	"out_Glow",  // Glow output
	// screen-space attachments of renderFbo, tr_screenspace.cpp; the
	// index is the attachment (SCREEN_ATTACHMENT_*)
	"out_SSRNormal",  // shared normal (SSR, SSGI)
	"out_SSRSpecular",  // SSR, tr_ssr.cpp
	"out_SSRCubemap",
	"out_SSGIAlbedo",  // SSGI, tr_ssgi.cpp
	"out_SSGIRadiance",
	"out_SkinDiffuse",  // skin SSS, tr_skinsss.cpp
};

// skinned programs also read attr_G2Center under r_g2DualQuat 2 (glsl header)
static uint32_t GLSL_BoundAttribs( uint32_t attribs )
{
	return (attribs & ATTR_BONE_INDEXES) ? (attribs | ATTR_G2_CENTER) : attribs;
}

static void GLSL_BindShaderInterface( shaderProgram_t *program )
{
	const uint32_t attribs = GLSL_BoundAttribs(program->attribs);
	if (attribs != 0)
	{
		for ( int attribIndex = 0; attribIndex < ATTR_INDEX_MAX; ++attribIndex )
		{
			if ( !(attribs & (1u << attribIndex)) )
			{
				continue;
			}

			qglBindAttribLocation(program->program, attribIndex, shaderInputNames[attribIndex]);
		}
	}

	for ( size_t outputIndex = 0; outputIndex < ARRAY_LEN(shaderOutputNames); ++outputIndex )
	{
		qglBindFragDataLocation(program->program, outputIndex, shaderOutputNames[outputIndex]);
	}

	const uint32_t xfbVars = program->xfbVariables;
	if (xfbVars != 0)
	{
		size_t activeXfbVarsCount = 0;
		const char *activeXfbVarNames[XFB_VAR_COUNT] = {};

		for (uint32_t xfbVarIndex = 0; xfbVarIndex < XFB_VAR_COUNT; ++xfbVarIndex)
		{
			if ((xfbVars & (1u << xfbVarIndex)) != 0)
			{
				activeXfbVarNames[activeXfbVarsCount++] = xfbVarNames[xfbVarIndex];
			}
		}

		qglTransformFeedbackVaryings(
			program->program, activeXfbVarsCount, activeXfbVarNames, GL_INTERLEAVED_ATTRIBS);
	}
}

GLenum ToGLShaderType( GPUShaderType type )
{
	switch ( type )
	{
		case GPUSHADER_VERTEX:
			return GL_VERTEX_SHADER;

		case GPUSHADER_FRAGMENT:
			return GL_FRAGMENT_SHADER;

		case GPUSHADER_GEOMETRY:
			return GL_GEOMETRY_SHADER;

		case GPUSHADER_COMPUTE:
			return GL_COMPUTE_SHADER;

		case GPUSHADER_TESS_CONTROL:
			return GL_TESS_CONTROL_SHADER;

		case GPUSHADER_TESS_EVALUATION:
			return GL_TESS_EVALUATION_SHADER;

		default:
			assert(!"Invalid shader type");
			return 0;
	}

	return 0;
}

/*
=============================================================

GLSL PROGRAM CACHE (r_shaderProgramCache), see docs/rend2-shader-cache.md

Linked program binaries (GL_ARB_get_program_binary), one file per renderer
in the home path. The key is a hash of the complete stage sources, which
already contain every #define derived from latched cvars: each cvar
combination gets its own entries, and the programs of the other combinations
stay in the file. The whole file is ignored after a driver change (vendor /
renderer / version string), a rejected binary is compiled again.

=============================================================
*/

#define GLSL_CACHE_MAGIC	0x43473252u	// "R2GC"
#define GLSL_CACHE_VERSION	2u			// 2: uniform locations per entry
#define GLSL_CACHE_MAX_AGE	16u			// rewrites an unused entry survives

#ifdef REND2_SP
#define GLSL_CACHE_FILE		"glslcache/rend2_sp.bin"
#else
#define GLSL_CACHE_FILE		"glslcache/rend2_mp.bin"
#endif

struct glslCacheFileHeader_t
{
	uint32_t magic;
	uint32_t version;
	uint64_t driverHash;
	uint32_t generation;	// incremented by every rewrite
	uint32_t numEntries;
};

struct glslCacheFileEntry_t
{
	uint64_t key;
	uint32_t format;
	uint32_t length;		// of the binary, followed by numLocations GLints
	uint32_t lastUsed;		// generation of the last rewrite that saw it used
	uint32_t numLocations;
	uint64_t uniformTable;	// GLSL_UniformTableHash the locations belong to
};

struct glslCacheEntry_t
{
	GLenum format;
	uint32_t lastUsed;
	std::vector<uint8_t> data;
	// glGetUniformLocation of every uniformsInfo entry: a program from the
	// binary has the locations of the link that produced it, and querying
	// all of them cost more than loading the binary
	uint64_t uniformTable;
	std::vector<GLint> locations;
	bool fromHelper = false;	// linked by rend2_glslc in this run (GLSL_RunHelpers)
};

static struct
{
	bool enabled;
	bool fetchVariants;
	bool dirty;				// rewrite the file at the end of GLSL_LoadGPUShaders
	uint64_t driverHash;
	uint32_t generation;	// generation written by this run
	std::unordered_map<uint64_t, glslCacheEntry_t> entries;
	int hits;
	int stored;
	int rejected;
	size_t fileSize;
} s_glslCache;

// rend2_glslc binaries while r_shaderProgramCache is off, until the batch
// that asked for them is built
static std::unordered_map<uint64_t, glslCacheEntry_t> s_glslPrebuilt;

// cache keys of the lazy permutations not built at startup
// (r_shaderProgramLazy): their binaries stay in memory after GLSL_CacheEnd
static std::unordered_set<uint64_t> s_glslLazyKeys;

static const uint64_t GLSL_HASH_SEED = 14695981039346656037ull;	// FNV-1a 64

static uint64_t GLSL_HashBytes( uint64_t hash, const void *data, size_t length )
{
	const uint8_t *bytes = (const uint8_t *)data;
	for ( size_t i = 0; i < length; ++i )
	{
		hash ^= bytes[i];
		hash *= 1099511628211ull;
	}
	return hash;
}

// the long shared parts of stage sources: 8 bytes per step
static uint64_t GLSL_HashWords( uint64_t hash, const void *data, size_t length )
{
	const uint8_t *bytes = (const uint8_t *)data;
	size_t i = 0;
	for ( ; i + 8 <= length; i += 8 )
	{
		uint64_t word;
		memcpy(&word, bytes + i, sizeof(word));
		hash = (hash ^ word) * 0x9E3779B97F4A7C15ull;
		hash ^= hash >> 29;
	}
	return GLSL_HashBytes(hash, bytes + i, length - i);
}

static uint64_t GLSL_HashString( uint64_t hash, const char *text )
{
	if ( !text )
		text = "";
	return GLSL_HashBytes(hash, text, strlen(text) + 1);
}

/*
Identifiers of the shared part of a stage source (libraries and the stage
file after the first #line), by its hash: most permutations of a program
share it, so it is scanned once.
*/
static std::unordered_map<uint64_t, std::unordered_set<std::string>> s_glslIdentifierSets;

static bool GLSL_IsIdentifierStart( char c )
{
	return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_';
}

static bool GLSL_IsIdentifierChar( char c )
{
	return GLSL_IsIdentifierStart(c) || (c >= '0' && c <= '9');
}

template<typename Func>
static void GLSL_ForEachIdentifier( const char *text, size_t length, Func&& func )
{
	size_t i = 0;
	while ( i < length )
	{
		const char c = text[i];
		if ( GLSL_IsIdentifierStart(c) )
		{
			const size_t start = i;
			while ( i < length && GLSL_IsIdentifierChar(text[i]) )
				++i;
			func(text + start, i - start);
		}
		else if ( c >= '0' && c <= '9' )
		{
			// a number with its suffix or exponent is not an identifier
			while ( i < length && GLSL_IsIdentifierChar(text[i]) )
				++i;
		}
		else
			++i;
	}
}

/*
Drops the "#define NAME" lines of the header and extra defines (everything
before the first #line) that nothing else in the stage mentions. Such a macro
cannot change the compiled stage, but it is part of the source and so of the
cache key: without this, toggling a latched cvar like r_ssr would make every
program a cache miss, not only those that test USE_SSR. A name used anywhere
else, even in a comment or another macro, keeps its line.

defines receives the kept part of the defines block, restOffset where the
rest of the stage starts in source. Returns the hash of that rest, so the
cache key needs to hash only the kept defines and this hash.
*/
static uint64_t GLSL_PruneUnusedDefines(
	const char *source, size_t length, std::string& defines, size_t& restOffset )
{
	const char *lineDirective = strstr(source, "\n#line ");
	if ( !lineDirective || (size_t)(lineDirective - source) >= length )
	{
		defines.assign(source, length);
		restOffset = length;
		return GLSL_HASH_SEED;
	}

	const size_t definesLength = (size_t)(lineDirective - source) + 1;
	const char *rest = source + definesLength;
	const size_t restLength = length - definesLength;
	restOffset = definesLength;
	const uint64_t restHash = GLSL_HashWords(GLSL_HASH_SEED, rest, restLength);
	auto restIt = s_glslIdentifierSets.find(restHash);
	if ( restIt == s_glslIdentifierSets.end() )
	{
		restIt = s_glslIdentifierSets.emplace(restHash, std::unordered_set<std::string>()).first;
		std::unordered_set<std::string>& identifiers = restIt->second;
		GLSL_ForEachIdentifier(rest, restLength, [&]( const char *name, size_t nameLength ) {
			identifiers.emplace(name, nameLength);
		});
	}
	const std::unordered_set<std::string>& restIdentifiers = restIt->second;

	// uses inside the defines block: #ifndef guards, values of other macros
	std::unordered_map<std::string, int> blockCounts;
	GLSL_ForEachIdentifier(source, definesLength, [&]( const char *name, size_t nameLength ) {
		blockCounts[std::string(name, nameLength)]++;
	});

	defines.clear();
	defines.reserve(definesLength);
	size_t lineStart = 0;
	while ( lineStart < definesLength )
	{
		const char *lineEnd = (const char *)memchr(source + lineStart, '\n', definesLength - lineStart);
		const size_t lineLength = lineEnd ?
			(size_t)(lineEnd - (source + lineStart)) + 1 : definesLength - lineStart;
		const char *line = source + lineStart;

		bool keep = true;
		size_t i = 0;
		while ( i < lineLength && (line[i] == ' ' || line[i] == '\t') )
			++i;
		if ( lineLength - i > 8 && !strncmp(line + i, "#define", 7) &&
			(line[i + 7] == ' ' || line[i + 7] == '\t') )
		{
			i += 7;
			while ( i < lineLength && (line[i] == ' ' || line[i] == '\t') )
				++i;
			const size_t nameStart = i;
			while ( i < lineLength && GLSL_IsIdentifierChar(line[i]) )
				++i;
			// a continued line is kept whole
			const bool continued = lineLength >= 2 &&
				(line[lineLength - 2] == '\\' || (lineLength >= 3 && line[lineLength - 3] == '\\'));
			if ( i > nameStart && !continued )
			{
				const std::string name(line + nameStart, i - nameStart);
				keep = restIdentifiers.count(name) || blockCounts[name] > 1;
			}
		}
		if ( keep )
			defines.append(line, lineLength);
		lineStart += lineLength;
	}
	return restHash;
}

// window size uniform of the shader header (GLSL_GetShaderHeader)
static void GLSL_SetFBufScale( GLuint program )
{
	const GLint location = qglGetUniformLocation(program, "r_FBufScale");
	if ( location < 0 )
		return;
	GLint previousProgram = 0;
	qglGetIntegerv(GL_CURRENT_PROGRAM, &previousProgram);
	qglUseProgram(program);
	qglUniform2f(location, (float)glConfig.vidWidth, (float)glConfig.vidHeight);
	qglUseProgram(previousProgram);
}

/*
Reads the cache file. At startup (merge false) it fills the entries and sets
the generation of this run. A later rewrite (GLSL_CacheFlush, merge true)
only adds the entries this run does not hold in memory, so they are kept.
*/
static void GLSL_CacheReadFile( bool merge )
{
	void *buffer = nullptr;
	const long fileLength = ri.FS_ReadFile(GLSL_CACHE_FILE, &buffer);
	if ( fileLength <= 0 || !buffer )
		return;

	// never trust the file: every size is checked against what is left
	const uint8_t *data = (const uint8_t *)buffer;
	size_t offset = 0;
	glslCacheFileHeader_t header;
	bool valid = (size_t)fileLength >= sizeof(header);
	if ( valid )
	{
		memcpy(&header, data, sizeof(header));
		offset = sizeof(header);
		valid = header.magic == GLSL_CACHE_MAGIC && header.version == GLSL_CACHE_VERSION;
	}

	if ( !valid )
	{
		if ( merge )
			;
		else if ( (size_t)fileLength >= sizeof(header) && header.magic == GLSL_CACHE_MAGIC )
			ri.Printf(PRINT_ALL, "GLSL cache: %s has an older format, rebuilding it\n", GLSL_CACHE_FILE);
		else
			ri.Printf(PRINT_WARNING, "GLSL cache: %s is not a cache file of this renderer, rebuilding it\n", GLSL_CACHE_FILE);
	}
	else if ( header.driverHash != s_glslCache.driverHash )
	{
		if ( !merge )
			ri.Printf(PRINT_ALL, "GLSL cache: graphics driver changed, rebuilding %s\n", GLSL_CACHE_FILE);
		valid = false;
	}

	if ( valid )
	{
		if ( !merge )
			s_glslCache.generation = header.generation + 1;
		uint32_t numRead = 0;
		for ( uint32_t i = 0; i < header.numEntries; ++i )
		{
			GLimp_PumpLoadingEvents();
			glslCacheFileEntry_t fileEntry;
			if ( (size_t)fileLength - offset < sizeof(fileEntry) )
				break;
			memcpy(&fileEntry, data + offset, sizeof(fileEntry));
			offset += sizeof(fileEntry);
			const size_t locationsSize = (size_t)fileEntry.numLocations * sizeof(GLint);
			if ( fileEntry.length == 0 || fileEntry.numLocations > 65536 ||
				(size_t)fileLength - offset < fileEntry.length + locationsSize )
				break;

			++numRead;
			if ( !merge || !s_glslCache.entries.count(fileEntry.key) )
			{
				glslCacheEntry_t& entry = s_glslCache.entries[fileEntry.key];
				entry.format = fileEntry.format;
				entry.lastUsed = fileEntry.lastUsed;
				entry.data.assign(data + offset, data + offset + fileEntry.length);
				entry.uniformTable = fileEntry.uniformTable;
				entry.locations.resize(fileEntry.numLocations);
				if ( locationsSize )
					memcpy(entry.locations.data(), data + offset + fileEntry.length, locationsSize);
			}
			offset += fileEntry.length + locationsSize;
		}

		if ( numRead != header.numEntries && !merge )
		{
			ri.Printf(PRINT_WARNING, "GLSL cache: %s is truncated, keeping %u of %u programs\n",
				GLSL_CACHE_FILE, numRead, header.numEntries);
			s_glslCache.dirty = true;
		}
		if ( !merge )
			s_glslCache.fileSize = (size_t)fileLength;
	}
	else if ( !merge )
	{
		s_glslCache.dirty = true;
	}

	ri.FS_FreeFile(buffer);
}

static void GLSL_CacheBegin( void )
{
	s_glslCache.entries.clear();
	s_glslCache.fetchVariants = false;
	s_glslCache.dirty = false;
	s_glslCache.hits = 0;
	s_glslCache.stored = 0;
	s_glslCache.rejected = 0;
	s_glslCache.fileSize = 0;
	s_glslCache.generation = 1;
	s_glslCache.enabled = r_shaderProgramCache->integer && glRefConfig.programBinary;
	if ( !s_glslCache.enabled )
		return;

	uint64_t driverHash = GLSL_HashString(GLSL_HASH_SEED, glConfig.vendor_string);
	driverHash = GLSL_HashString(driverHash, glConfig.renderer_string);
	driverHash = GLSL_HashString(driverHash, glConfig.version_string);
	s_glslCache.driverHash = driverHash;

	GLSL_CacheReadFile(false);
}

static glslCacheEntry_t *GLSL_CacheFind( uint64_t key )
{
	// Startup keeps only base permutations. Most map changes reuse every
	// draw variant, so restore the other binaries only on the first lookup.
	if (s_glslCache.fetchVariants)
	{
		s_glslCache.fetchVariants = false;
		GLSL_CacheReadFile(true);
	}
	auto& entries = s_glslCache.enabled ? s_glslCache.entries : s_glslPrebuilt;
	auto it = entries.find(key);
	return it != entries.end() ? &it->second : nullptr;
}

static void GLSL_CacheMarkUsed( glslCacheEntry_t *entry )
{
	// refresh entries before they age out, even when nothing else changed
	if ( s_glslCache.generation - entry->lastUsed > GLSL_CACHE_MAX_AGE / 2 )
		s_glslCache.dirty = true;
	entry->lastUsed = s_glslCache.generation;
}

static glslCacheEntry_t *GLSL_CacheStore( uint64_t key, GLuint program )
{
	GLint length = 0;
	qglGetProgramiv(program, GL_PROGRAM_BINARY_LENGTH, &length);
	if ( length <= 0 )
		return nullptr;

	std::vector<uint8_t> data((size_t)length);
	GLsizei written = 0;
	GLenum format = 0;
	qglGetProgramBinary(program, length, &written, &format, data.data());
	if ( written <= 0 )
		return nullptr;
	data.resize((size_t)written);

	glslCacheEntry_t& entry = s_glslCache.entries[key];
	entry.format = format;
	entry.lastUsed = s_glslCache.generation;
	entry.data.swap(data);
	entry.locations.clear();
	entry.uniformTable = 0;
	s_glslCache.stored++;
	s_glslCache.dirty = true;
	return &entry;
}

// the uniform list (names, order) the stored locations refer to
static uint64_t GLSL_UniformTableHash( void )
{
	static uint64_t hash = 0;
	if ( !hash )
	{
		hash = GLSL_HASH_SEED;
		for ( int i = 0; i < UNIFORM_COUNT; i++ )
			hash = GLSL_HashString(hash, uniformsInfo[i].name);
	}
	return hash;
}

/*
Fills program->uniforms (UNIFORM_COUNT locations) for GLSL_InitUniforms.
From the cache entry when it has them for this uniform list and two of them
match the driver, else queried, and then kept in the entry.
*/
static void GLSL_ResolveUniformLocations( shaderProgram_t *program, glslCacheEntry_t *entry )
{
	GLint *uniforms = (GLint *)R_Malloc(UNIFORM_COUNT * sizeof(*uniforms), TAG_GENERAL);
	bool cached = entry && entry->uniformTable == GLSL_UniformTableHash() &&
		entry->locations.size() == UNIFORM_COUNT;
	if ( cached )
	{
		// spot check: the first and the last active uniform
		int first = -1, last = -1;
		for ( int i = 0; i < UNIFORM_COUNT; i++ )
		{
			if ( entry->locations[i] == -1 )
				continue;
			if ( first < 0 )
				first = i;
			last = i;
		}
		const int checks[2] = { first, last };
		for ( int index : checks )
		{
			if ( index >= 0 &&
				qglGetUniformLocation(program->program, uniformsInfo[index].name) != entry->locations[index] )
				cached = false;
		}
	}

	if ( cached )
	{
		memcpy(uniforms, entry->locations.data(), UNIFORM_COUNT * sizeof(*uniforms));
	}
	else
	{
		for ( int i = 0; i < UNIFORM_COUNT; i++ )
			uniforms[i] = qglGetUniformLocation(program->program, uniformsInfo[i].name);
		if ( entry )
		{
			entry->uniformTable = GLSL_UniformTableHash();
			entry->locations.assign(uniforms, uniforms + UNIFORM_COUNT);
			s_glslCache.dirty = true;
		}
	}
	program->uniforms = uniforms;
}

// ages and caps the entries in memory and rewrites the file if anything changed
static void GLSL_CacheWrite( void )
{
	// drop programs of cvar combinations / sources not used for a while
	for ( auto it = s_glslCache.entries.begin(); it != s_glslCache.entries.end(); )
	{
		if ( s_glslCache.generation - it->second.lastUsed > GLSL_CACHE_MAX_AGE )
		{
			it = s_glslCache.entries.erase(it);
			s_glslCache.dirty = true;
		}
		else
			++it;
	}

	// size limit: least recently used first
	size_t total = sizeof(glslCacheFileHeader_t);
	for ( const auto& it : s_glslCache.entries )
		total += sizeof(glslCacheFileEntry_t) + it.second.data.size() + it.second.locations.size() * sizeof(GLint);
	const size_t maxBytes = (size_t)Com_Clampi(16, 4096, r_shaderProgramCacheMaxMB->integer) * 1024 * 1024;
	if ( total > maxBytes )
	{
		std::vector<std::pair<uint32_t, uint64_t>> byAge;
		for ( const auto& it : s_glslCache.entries )
			byAge.emplace_back(it.second.lastUsed, it.first);
		std::sort(byAge.begin(), byAge.end());
		for ( size_t i = 0; i < byAge.size() && total > maxBytes; ++i )
		{
			const glslCacheEntry_t& entry = s_glslCache.entries[byAge[i].second];
			total -= sizeof(glslCacheFileEntry_t) + entry.data.size() + entry.locations.size() * sizeof(GLint);
			s_glslCache.entries.erase(byAge[i].second);
		}
		s_glslCache.dirty = true;
	}

	if ( s_glslCache.dirty )
	{
		std::vector<uint8_t> file;
		file.reserve(total);

		glslCacheFileHeader_t header = {};
		header.magic = GLSL_CACHE_MAGIC;
		header.version = GLSL_CACHE_VERSION;
		header.driverHash = s_glslCache.driverHash;
		header.generation = s_glslCache.generation;
		header.numEntries = (uint32_t)s_glslCache.entries.size();
		file.insert(file.end(), (const uint8_t *)&header, (const uint8_t *)(&header + 1));

		for ( const auto& it : s_glslCache.entries )
		{
			GLSL_PresentStartupIfDue();
			glslCacheFileEntry_t fileEntry = {};
			fileEntry.key = it.first;
			fileEntry.format = it.second.format;
			fileEntry.length = (uint32_t)it.second.data.size();
			fileEntry.lastUsed = it.second.lastUsed;
			fileEntry.numLocations = (uint32_t)it.second.locations.size();
			fileEntry.uniformTable = it.second.uniformTable;
			file.insert(file.end(), (const uint8_t *)&fileEntry, (const uint8_t *)(&fileEntry + 1));
			file.insert(file.end(), it.second.data.begin(), it.second.data.end());
			file.insert(file.end(), (const uint8_t *)it.second.locations.data(),
				(const uint8_t *)(it.second.locations.data() + it.second.locations.size()));
		}

		// parallel game instances read and write the same file
		R_WriteFileAtomic(GLSL_CACHE_FILE, file.data(), (int)file.size());
		s_glslCache.fileSize = file.size();
		s_glslCache.dirty = false;
	}
}

// Only the binaries of permutations built later (r_shaderProgramLazy) stay
// in memory: the file can hold many cvar combinations.
static void GLSL_CacheKeepLazyEntries( void )
{
	for ( auto it = s_glslCache.entries.begin(); it != s_glslCache.entries.end(); )
	{
		if ( s_glslLazyKeys.count(it->first) )
			++it;
		else
			it = s_glslCache.entries.erase(it);
	}
}

static void GLSL_CacheEnd( void )
{
	if ( !s_glslCache.enabled )
		return;
	GLSL_CacheWrite();
	GLSL_CacheKeepLazyEntries();
}

// programs built after startup: merged into the file, which this run no
// longer holds completely
static void GLSL_CacheFlush( void )
{
	if ( !s_glslCache.enabled || !s_glslCache.dirty )
		return;
	GLSL_CacheReadFile(true);
	GLSL_CacheWrite();
	GLSL_CacheKeepLazyEntries();
}

/*
Startup dry run (GLSL_LoadGPUShaders, for rend2_glslc): every loader runs once
with Build and GLSL_InitComputeShader not linking anything. A program that is
not in the cache becomes a helper job; the loader gets a trivial linked program
so its uniform setup is harmless, and the touched programs are cleared again.
*/
static bool s_glslDryRun;
static GLuint s_glslDryRunProgram;
static std::vector<shaderProgram_t *> s_glslDryRunTouched;
static std::vector<glslHelperJob_t> s_glslHelperJobs;	// programs for rend2_glslc

static void GLSL_DryRunStand( shaderProgram_t *program )
{
	if ( !s_glslDryRunProgram )
	{
		const char *vertex = "#version 150 core\nvoid main() { gl_Position = vec4(0.0); }\n";
		const char *fragment = "#version 150 core\nout vec4 out_Color;\nvoid main() { out_Color = vec4(0.0); }\n";
		const GLuint program = qglCreateProgram();
		const GLuint shaders[2] = { qglCreateShader(GL_VERTEX_SHADER), qglCreateShader(GL_FRAGMENT_SHADER) };
		qglShaderSource(shaders[0], 1, &vertex, nullptr);
		qglShaderSource(shaders[1], 1, &fragment, nullptr);
		for ( GLuint shader : shaders )
		{
			qglCompileShader(shader);
			qglAttachShader(program, shader);
		}
		qglLinkProgram(program);
		for ( GLuint shader : shaders )
		{
			qglDetachShader(program, shader);
			qglDeleteShader(shader);
		}
		s_glslDryRunProgram = program;
	}
	program->program = s_glslDryRunProgram;
	s_glslDryRunTouched.push_back(program);
}

static void GLSL_DryRunEnd( void )
{
	std::sort(s_glslDryRunTouched.begin(), s_glslDryRunTouched.end());
	s_glslDryRunTouched.erase(std::unique(s_glslDryRunTouched.begin(), s_glslDryRunTouched.end()),
		s_glslDryRunTouched.end());
	for ( shaderProgram_t *program : s_glslDryRunTouched )
	{
		if ( program->name )
			Z_Free(program->name);
		if ( program->uniforms )
			Z_Free(program->uniforms);
		if ( program->uniformBufferOffsets )
			Z_Free(program->uniformBufferOffsets);
		if ( program->uniformBuffer )
			Z_Free(program->uniformBuffer);
		Com_Memset(program, 0, sizeof(*program));
	}
	std::vector<shaderProgram_t *>().swap(s_glslDryRunTouched);
	if ( s_glslDryRunProgram )
	{
		qglUseProgram(0);
		qglDeleteProgram(s_glslDryRunProgram);
		s_glslDryRunProgram = 0;
	}
	s_glslDryRun = false;
}

static void GLSL_AddHelperJob( glslHelperJob_t&& job )
{
	for ( const glslHelperJob_t& other : s_glslHelperJobs )
	{
		if ( other.key == job.key )
			return;
	}
	s_glslHelperJobs.push_back(std::move(job));
}

class ShaderProgramBuilder
{
	public:
		ShaderProgramBuilder();
		~ShaderProgramBuilder();

		ShaderProgramBuilder(const ShaderProgramBuilder&) = delete;
		ShaderProgramBuilder& operator=(const ShaderProgramBuilder&) = delete;

		void Start(
			const char *name,
			const uint32_t attribs,
			const uint32_t xfbVariables);
		bool AddShader(const GPUShaderDesc& shaderDesc, const char *extra, const GPUShaderDesc *library);
		bool Build(shaderProgram_t *program);
		// only the cache key of the next started program (after AddShader), it
		// cannot be built
		void SetKeysOnly( bool value ) { keysOnly = value; }
		// every stage of the started program gets #version 430 core (a program
		// with tessellation stages; mixed versions do not link reliably)
		void SetModernVersion( bool value ) { modernVersion = value; }
		uint64_t Key() const { return cacheKey; }
		// the started program (after AddShader) as a rend2_glslc job
		void MakeJob( glslHelperJob_t& job ) const;

	private:
		static const size_t MAX_SHADER_SOURCE_LEN = 16384;

		// stage sources are compiled in Build, unless the program cache has them
		struct PendingShader
		{
			GLenum apiShader;
			GPUShaderType type;
			std::string source;
		};

		void ReleaseShaders();

		const char *name;
		uint32_t attribs;
		uint32_t xfbVariables;
		GLuint program;
		GLuint shaderNames[GPUSHADER_TYPE_COUNT];
		size_t numShaderNames;
		std::string shaderSource;
		std::vector<PendingShader> pendingShaders;
		uint64_t cacheKey;
		bool keysOnly;
		bool modernVersion;
};

ShaderProgramBuilder::ShaderProgramBuilder()
	: name(nullptr)
	, attribs(0)
	, program(0)
	, shaderNames()
	, numShaderNames(0)
	, shaderSource(MAX_SHADER_SOURCE_LEN, '\0')
	, cacheKey(GLSL_HASH_SEED)
	, keysOnly(false)
	, modernVersion(false)
{
}

ShaderProgramBuilder::~ShaderProgramBuilder()
{
	if ( program )
	{
		ReleaseShaders();
		qglDeleteProgram(program);
	}
}

void ShaderProgramBuilder::Start(
	const char *name,
	const uint32_t attribs,
	const uint32_t xfbVariables)
{
	this->name = name;
	this->attribs = attribs;
	this->xfbVariables = xfbVariables;
	keysOnly = false;
	modernVersion = false;

	pendingShaders.clear();
	uint32_t keyData[3] = { GLSL_CACHE_VERSION, attribs, xfbVariables };
	cacheKey = GLSL_HashString(GLSL_HASH_SEED, name);
	cacheKey = GLSL_HashBytes(cacheKey, keyData, sizeof(keyData));
}

bool ShaderProgramBuilder::AddShader( const GPUShaderDesc& shaderDesc, const char *extra, const GPUShaderDesc *library )
{
	static const int MAX_ATTEMPTS = 3;
	const GLenum apiShader = ToGLShaderType(shaderDesc.type);

	{
		// A header that doesn't fit is silently truncated, only a failed
		// source load below grows the buffer. Size it from the actual
		// source, library and extra defines up front.
		size_t minSize = MAX_SHADER_SOURCE_LEN;
		if ( shaderDesc.source )
			minSize += strlen(shaderDesc.source);
		if ( library )
			minSize += strlen(library->source);
		if ( extra )
			minSize += strlen(extra);
		if ( shaderSource.size() < minSize )
		{
			shaderSource.resize(minSize);
		}
	}

	size_t sourceLen = 0;
	size_t headerLen = 0;
	int attempts = 0;
	while ( sourceLen == 0 && attempts < MAX_ATTEMPTS )
	{
		headerLen = GLSL_GetShaderHeader(
			apiShader,
			extra,
			library,
			shaderDesc.firstLineNumber,
			&shaderSource[0],
			shaderSource.size());
		// same length: only the version digits change
		if ( modernVersion && strncmp(shaderSource.c_str(), "#version 150 core\n", 18) == 0 )
			memcpy(&shaderSource[9], "430", 3);

		sourceLen = GLSL_LoadGPUShaderSource(
				name,
				shaderDesc.source,
				apiShader,
				&shaderSource[headerLen],
				shaderSource.size() - headerLen);

		if ( sourceLen == 0 )
		{
			shaderSource.resize(shaderSource.size() * 2);
		}

		++attempts;
	}

	if ( sourceLen == 0 )
	{
		ri.Printf(
			PRINT_ALL,
			"ShaderProgramBuilder::AddShader: Failed to allocate enough memory for "
			"shader '%s'\n",
			name);

		return false;
	}

	PendingShader pending;
	pending.apiShader = apiShader;
	pending.type = shaderDesc.type;
	std::string defines;
	size_t restOffset = 0;
	const size_t length = sourceLen + headerLen;
	const uint64_t restHash = GLSL_PruneUnusedDefines(shaderSource.c_str(), length, defines, restOffset);
	cacheKey = GLSL_HashBytes(cacheKey, &apiShader, sizeof(apiShader));
	cacheKey = GLSL_HashBytes(cacheKey, defines.data(), defines.size());
	cacheKey = GLSL_HashBytes(cacheKey, &restHash, sizeof(restHash));
	if ( !keysOnly )
	{
		pending.source.swap(defines);
		pending.source.append(shaderSource.c_str() + restOffset, length - restOffset);
		pendingShaders.push_back(std::move(pending));
	}

	return true;
}

bool ShaderProgramBuilder::Build( shaderProgram_t *shaderProgram )
{
	GLimp_PumpLoadingEvents();
	if ( s_glslDryRun )
	{
		if ( !GLSL_CacheFind(cacheKey) )
		{
			glslHelperJob_t job;
			MakeJob(job);
			GLSL_AddHelperJob(std::move(job));
		}
		shaderProgram->attribs = attribs;
		shaderProgram->xfbVariables = xfbVariables;
		GLSL_DryRunStand(shaderProgram);
		pendingShaders.clear();
		return true;
	}

	const size_t nameBufferSize = strlen(name) + 1;
	shaderProgram->name = (char *)R_Malloc(nameBufferSize, TAG_GENERAL);
	Q_strncpyz(shaderProgram->name, name, nameBufferSize);

	shaderProgram->attribs = attribs;
	shaderProgram->xfbVariables = xfbVariables;
	shaderProgram->used = false;
	shaderProgram->drawAttribs = 0;
	s_glslPrograms.push_back(shaderProgram);
	program = qglCreateProgram();

	// linked binary from the disk cache (attribute, output and transform
	// feedback locations are part of it; block bindings and sampler units are
	// set after loading, as for a compiled program)
	bool loaded = false;
	glslCacheEntry_t *cacheEntry = nullptr;
	if ( glslCacheEntry_t *entry = GLSL_CacheFind(cacheKey) )
	{
		qglProgramBinary(program, entry->format, entry->data.data(), (GLsizei)entry->data.size());
		GLSL_PresentStartupIfDue();
		GLSL_WaitForProgram(program);
		GLint linked = GL_FALSE;
		qglGetProgramiv(program, GL_LINK_STATUS, &linked);
		if ( linked == GL_TRUE )
		{
			GLSL_CacheMarkUsed(entry);
			if ( entry->fromHelper )
				entry->fromHelper = false;	// counted as stored by GLSL_RunHelpers
			else
				s_glslCache.hits++;
			loaded = true;
			cacheEntry = entry;
		}
		else
		{
			// e.g. a driver that rejects its own old binaries: compile it
			while ( qglGetError() != GL_NO_ERROR )
				;
			if ( !s_glslCache.enabled )
				s_glslPrebuilt.erase(cacheKey);
			s_glslCache.entries.erase(cacheKey);
			s_glslCache.rejected++;
			s_glslCache.dirty = true;
			qglDeleteProgram(program);
			program = qglCreateProgram();
		}
	}

	if ( !loaded )
	{
		if ( s_level.active && !s_level.start )
			s_level.start = ri.Milliseconds();
		for ( const PendingShader& pending : pendingShaders )
		{
			ri.Printf(PRINT_DEVELOPER, "Compiling GPU program '%s', stage %d\n", name, pending.type);
			const GLuint shader = GLSL_CompileGPUShader(
				program,
				pending.source.c_str(),
				(int)pending.source.size(),
				pending.apiShader);
			if ( shader == 0 )
			{
				ri.Printf(
					PRINT_ALL,
					"ShaderProgramBuilder::Build: Unable to load \"%s\"\n",
					name);
				return false;
			}

			if (glRefConfig.annotateResources) qglObjectLabel(GL_SHADER, shader, -1, va("%s_%i", name, pending.type));

			qglAttachShader(program, shader);
			shaderNames[numShaderNames++] = shader;
		}

		shaderProgram->program = program;
		GLSL_BindShaderInterface(shaderProgram);
		if ( s_glslCache.enabled )
			qglProgramParameteri(program, GL_PROGRAM_BINARY_RETRIEVABLE_HINT, GL_TRUE);
		ri.Printf(PRINT_DEVELOPER, "Linking GPU program '%s'\n", name);
		GLSL_LinkProgram(program);

		if ( s_glslCache.enabled )
			cacheEntry = GLSL_CacheStore(cacheKey, program);
		GLSL_LevelProgramDone();
	}

	shaderProgram->program = program;
	if (glRefConfig.annotateResources) qglObjectLabel(GL_PROGRAM, program, -1, name);
	GLSL_SetFBufScale(program);
	shaderProgram->g2SkinLinearLocation = qglGetUniformLocation(program, "r_g2SkinLinear") + 1;
	shaderProgram->g2SkinLinear = -1;
	if ( cacheEntry )
		GLSL_ResolveUniformLocations(shaderProgram, cacheEntry);

	ReleaseShaders();
	pendingShaders.clear();
	program = 0;

	GLSL_StartupProgramReady();
	return true;
}

void ShaderProgramBuilder::MakeJob( glslHelperJob_t& job ) const
{
	job = glslHelperJob_t();
	job.key = cacheKey;
	const uint32_t boundAttribs = GLSL_BoundAttribs(attribs);
	for ( int i = 0; i < ATTR_INDEX_MAX; ++i )
	{
		if ( boundAttribs & (1u << i) )
			job.attribs.emplace_back((uint32_t)i, shaderInputNames[i]);
	}
	for ( size_t i = 0; i < ARRAY_LEN(shaderOutputNames); ++i )
		job.outputs.emplace_back((uint32_t)i, shaderOutputNames[i]);
	for ( uint32_t i = 0; i < XFB_VAR_COUNT; ++i )
	{
		if ( xfbVariables & (1u << i) )
			job.varyings.push_back(xfbVarNames[i]);
	}
	job.sourceSize = 0;
	for ( const PendingShader& pending : pendingShaders )
	{
		job.stages.emplace_back((uint32_t)pending.apiShader, pending.source);
		job.sourceSize += pending.source.size();
	}
}

void ShaderProgramBuilder::ReleaseShaders()
{
	for ( size_t i = 0; i < numShaderNames; ++i )
	{
		qglDetachShader(program, shaderNames[i]);
		qglDeleteShader(shaderNames[i]);
	}

	numShaderNames = 0;
}

// Optional blocks of shared GLSL functions inserted into the matching shader
// stage after the defines, so several programs can use the same code.
static bool GLSL_LoadGPUShader(
	ShaderProgramBuilder& builder,
	shaderProgram_t *program,
	const char *name,
	const uint32_t attribs,
	const uint32_t xfbVariables,
	const GLcharARB *extra,
	const GPUProgramDesc& programDesc,
	const GPUShaderDesc *fragmentLibrary = nullptr,
	const GPUShaderDesc *vertexLibrary = nullptr,
	const GPUShaderDesc *geometryLibrary = nullptr)
{
	builder.Start(name, attribs, xfbVariables);
	for ( size_t i = 0; i < programDesc.numShaders; ++i )
	{
		const GPUShaderDesc& shaderDesc = programDesc.shaders[i];
		const GPUShaderDesc *library = nullptr;
		if ( shaderDesc.type == GPUSHADER_FRAGMENT )
			library = fragmentLibrary;
		else if ( shaderDesc.type == GPUSHADER_VERTEX )
			library = vertexLibrary;
		else if ( shaderDesc.type == GPUSHADER_GEOMETRY )
			library = geometryLibrary;
		if ( !builder.AddShader(shaderDesc, extra, library) )
		{
			return false;
		}
	}
	return builder.Build(program);
}

/*
Which permutations a loader of a lazily built family (r_shaderProgramLazy,
see GLSL_EnsureProgram) handles in one call.
*/
static void GLSL_QueueHelperProgram(ShaderProgramBuilder& builder)
{
	if (!GLSL_CacheFind(builder.Key()))
	{
		glslHelperJob_t job;
		builder.MakeJob(job);
		GLSL_AddHelperJob(std::move(job));
	}
}

static bool GLSL_LoadPhongGPUShader(ShaderProgramBuilder& builder, shaderProgram_t *program,
	const char *name, uint32_t attribs, const char *extra, const GPUProgramDesc& desc,
	const GPUShaderDesc *fragmentLibrary, const GPUShaderDesc *vertexLibrary, bool voronoi, bool prepare);

struct GLSL_PermutationFilter
{
	const uint8_t *wanted;	// per permutation index; null = every permutation
	bool keysOnly;			// only the cache keys of the permutations not loaded yet
	bool prepare;			// only rend2_glslc jobs for the wanted ones not in the cache

	shaderProgram_t *variantDestination = nullptr;
	glslVariant_t variant = GLSLV_PHONG;
	int variantIndex = -1;
	shaderProgram_t *Destination(shaderProgram_t *base) const
	{
		return variantDestination ? variantDestination : base;
	}

	bool Want( const shaderProgram_t& program, int index ) const
	{
		if (variantDestination && prepare && wanted)
			return wanted[index] != 0;
		if (variantDestination)
			return index == variantIndex && !variantDestination->program;
		if ( program.program )
			return false;
		return keysOnly || !wanted || wanted[index];
	}
};



static const GLSL_PermutationFilter GLSL_ALL_PERMUTATIONS = { nullptr, false };

enum permutationResult_t
{
	PERMUTATION_BUILT,
	PERMUTATION_KEY,	// keysOnly: the key was collected, nothing built
	PERMUTATION_FAILED,
};

static const GPUProgramDesc *LoadProgramSource(
    const char *programName, Allocator& allocator, const GPUProgramDesc& fallback);

// The ordinary families keep their original preprocessed source and register
// pressure. Only a repeated eligible group requests this lazy variant.
static bool GLSL_LoadMd3InstanceGPUShader(ShaderProgramBuilder& builder,
    shaderProgram_t *program, const char *name, uint32_t attribs,
    const char *extra, const GPUProgramDesc& desc,
    const GPUShaderDesc *fragmentLibrary, const GPUShaderDesc *vertexLibrary, bool prepare)
{
    Allocator allocator(128 * 1024);
    const GPUProgramDesc *instances = LoadProgramSource("md3_instance", allocator,
        fallback_md3_instanceProgram);
    const std::string variantName = std::string(name) + "_MD3_INSTANCED";
    const std::string defines = std::string(extra ? extra : "") + "\n#define USE_MD3_INSTANCING\n";
    builder.Start(variantName.c_str(), attribs, NO_XFB_VARS);
    for (size_t i = 0; i < desc.numShaders; ++i)
    {
        GPUShaderDesc stage = desc.shaders[i];
        const GPUShaderDesc *library = stage.type == GPUSHADER_VERTEX ? vertexLibrary : fragmentLibrary;
        const GPUShaderDesc *instanceStage = nullptr;
        for (size_t j = 0; j < instances->numShaders; ++j)
            if (instances->shaders[j].type == stage.type) instanceStage = &instances->shaders[j];
        if (!instanceStage) return false;
        const std::string source = std::string(instanceStage->source) + "\n" + stage.source;
        stage.source = source.c_str();
        if (!builder.AddShader(stage, defines.c_str(), library)) return false;
    }
    if (prepare)
    {
        GLSL_QueueHelperProgram(builder);
        return true;
    }
    return builder.Build(program);
}

static permutationResult_t GLSL_LoadPermutation(
	const GLSL_PermutationFilter& filter,
	ShaderProgramBuilder& builder,
	shaderProgram_t *program,
	const char *name,
	const uint32_t attribs,
	const uint32_t xfbVariables,
	const GLcharARB *extra,
	const GPUProgramDesc& programDesc,
	const GPUShaderDesc *fragmentLibrary = nullptr,
	const GPUShaderDesc *vertexLibrary = nullptr)
{
	std::string variantName;
	std::string variantDefines;
	if (filter.variantDestination && filter.variant == GLSLV_NO_LOCAL_LIGHTS)
	{
		variantName = std::string(name) + "_NO_LOCAL_LIGHTS";
		variantDefines = std::string(extra ? extra : "") + "\n#define USE_NO_LOCAL_LIGHTS\n";
		name = variantName.c_str();
		extra = variantDefines.c_str();
	}
	else if (filter.variantDestination)
	{
		if (filter.variant == GLSLV_SSDM_MODEL)
			return GLSL_LoadGPUShader(builder, program, name, attribs, xfbVariables,
				extra, programDesc, fragmentLibrary, vertexLibrary) ? PERMUTATION_BUILT : PERMUTATION_FAILED;
		if (filter.variant == GLSLV_MD3_INSTANCING)
		{
			if (!GLSL_LoadMd3InstanceGPUShader(builder, program, name, attribs,
				extra, programDesc, fragmentLibrary, vertexLibrary, filter.prepare))
				return PERMUTATION_FAILED;
			return filter.prepare ? PERMUTATION_KEY : PERMUTATION_BUILT;
		}
		if (filter.variant == GLSLV_STONE_SURFACE)
		{
			const std::string surfaceName = std::string(name) + "_STONE";
			const std::string defines = std::string(extra ? extra : "") + "\n#define USE_VORONOI_FRACTURING\n";
			return GLSL_LoadGPUShader(builder, program, surfaceName.c_str(), attribs, xfbVariables,
				defines.c_str(), programDesc, fragmentLibrary, vertexLibrary) ? PERMUTATION_BUILT : PERMUTATION_FAILED;
		}
		if (!GLSL_LoadPhongGPUShader(builder, program, name, attribs, extra, programDesc,
			fragmentLibrary, vertexLibrary, filter.variant == GLSLV_STONE_GEOMETRY, filter.prepare))
			return PERMUTATION_FAILED;
		return filter.prepare ? PERMUTATION_KEY : PERMUTATION_BUILT;
	}
	if ( !filter.keysOnly && !filter.prepare )
	{
		return GLSL_LoadGPUShader(builder, program, name, attribs, xfbVariables, extra, programDesc,
			fragmentLibrary, vertexLibrary) ? PERMUTATION_BUILT : PERMUTATION_FAILED;
	}

	builder.Start(name, attribs, xfbVariables);
	builder.SetKeysOnly(filter.keysOnly);
	for ( size_t i = 0; i < programDesc.numShaders; ++i )
	{
		const GPUShaderDesc& shaderDesc = programDesc.shaders[i];
		const GPUShaderDesc *library = nullptr;
		if ( shaderDesc.type == GPUSHADER_FRAGMENT )
			library = fragmentLibrary;
		else if ( shaderDesc.type == GPUSHADER_VERTEX )
			library = vertexLibrary;
		if ( !builder.AddShader(shaderDesc, extra, library) )
			return PERMUTATION_FAILED;
	}
	builder.SetKeysOnly(false);
	if ( filter.keysOnly )
		s_glslLazyKeys.insert(builder.Key());
	else
		GLSL_QueueHelperProgram(builder);
	return PERMUTATION_KEY;
}

void GLSL_InitUniforms(shaderProgram_t *program)
{
	// the cached locations of the program binary, GLSL_ResolveUniformLocations
	if (!program->uniforms)
	{
		program->uniforms = (GLint *)R_Malloc(
				UNIFORM_COUNT * sizeof(*program->uniforms), TAG_GENERAL);
		for (int i = 0; i < UNIFORM_COUNT; i++)
			program->uniforms[i] = s_glslDryRun ? -1 :
				qglGetUniformLocation(program->program, uniformsInfo[i].name);
	}
	program->uniformBufferOffsets = (short *)R_Malloc(
			UNIFORM_COUNT * sizeof(*program->uniformBufferOffsets), TAG_GENERAL);

	GLint *uniforms = program->uniforms;
	int size = 0;
	for (int i = 0; i < UNIFORM_COUNT; i++)
	{
		if (uniforms[i] == -1)
			continue;

		program->uniformBufferOffsets[i] = size;
		switch(uniformsInfo[i].type)
		{
			case GLSL_INT:
				size += sizeof(GLint) * uniformsInfo[i].size;
				break;
			case GLSL_FLOAT:
				size += sizeof(GLfloat) * uniformsInfo[i].size;
				break;
			case GLSL_VEC2:
				size += sizeof(float) * 2 * uniformsInfo[i].size;
				break;
			case GLSL_VEC3:
				size += sizeof(float) * 3 * uniformsInfo[i].size;
				break;
			case GLSL_VEC4:
				size += sizeof(float) * 4 * uniformsInfo[i].size;
				break;
			case GLSL_MAT4x3:
				size += sizeof(float) * 12 * uniformsInfo[i].size;
				break;
			case GLSL_MAT4x4:
				size += sizeof(float) * 16 * uniformsInfo[i].size;
				break;
			default:
				break;
		}
	}

	program->uniformBuffer = (char *)R_Malloc(size, TAG_SHADERTEXT, qtrue);

	// grass bend field: every program with the foliage interaction library
	// samples the bend field on its own fixed units (tr_foliagefield.cpp)
	if (uniforms[UNIFORM_FOLIAGEFIELDMAP] != -1 || uniforms[UNIFORM_FOLIAGEFIELDPREVMAP] != -1)
	{
		GLint previousProgram = 0;
		qglGetIntegerv(GL_CURRENT_PROGRAM, &previousProgram);
		qglUseProgram(program->program);
		GLSL_SetUniformInt(program, UNIFORM_FOLIAGEFIELDMAP, TB_FOLIAGEFIELD);
		GLSL_SetUniformInt(program, UNIFORM_FOLIAGEFIELDPREVMAP, TB_FOLIAGEFIELD_PREV);
		qglUseProgram(previousProgram);
	}
	// MD3 plant bones (tr_plantsim.cpp), every program with the foliage library
	if (uniforms[UNIFORM_PLANTBONES] != -1)
	{
		GLint previousProgram = 0;
		qglGetIntegerv(GL_CURRENT_PROGRAM, &previousProgram);
		qglUseProgram(program->program);
		GLSL_SetUniformInt(program, UNIFORM_PLANTBONES, TB_PLANTBONES);
		qglUseProgram(previousProgram);
	}
	if (uniforms[UNIFORM_WATERFOAMMAP] != -1 || uniforms[UNIFORM_WATERFOAMSOURCEMAP] != -1)
	{
		GLint previousProgram = 0;
		qglGetIntegerv(GL_CURRENT_PROGRAM, &previousProgram);
		qglUseProgram(program->program);
		GLSL_SetUniformInt(program, UNIFORM_WATERFOAMMAP, TB_WATERFOAM);
		GLSL_SetUniformInt(program, UNIFORM_WATERFOAMSOURCEMAP, TB_WATERFOAMSOURCE);
		qglUseProgram(previousProgram);
	}

	program->uniformBlocks = 0;
	for ( int i = 0; i < UNIFORM_BLOCK_COUNT; ++i )
	{
		const GLuint blockIndex = qglGetUniformBlockIndex(
			program->program, uniformBlocksInfo[i].name);
		if (blockIndex == GL_INVALID_INDEX)
			continue;
		ri.Printf(
			PRINT_DEVELOPER,
			"Binding block %d (name '%s', size %zu bytes) to slot %d\n",
			blockIndex,
			uniformBlocksInfo[i].name,
			uniformBlocksInfo[i].size,
			uniformBlocksInfo[i].slot);
		qglUniformBlockBinding(
			program->program, blockIndex, uniformBlocksInfo[i].slot);
		program->uniformBlocks |= (1u << i);
	}

	// The remaining reflection is only for developer diagnostics.
	if ( !ri.Cvar_VariableIntegerValue("developer") )
		return;

	GLint numActiveUniformBlocks = 0;
	qglGetProgramiv(program->program, GL_ACTIVE_UNIFORM_BLOCKS, &numActiveUniformBlocks);
	ri.Printf(PRINT_DEVELOPER, "..num uniform blocks: %d\n", numActiveUniformBlocks);
	for (int i = 0; i < numActiveUniformBlocks; ++i)
	{
		char blockName[512];
		qglGetActiveUniformBlockName(
			program->program,
			i,
			sizeof(blockName),
			nullptr,
			blockName);

		GLint blockSize = 0;
		qglGetActiveUniformBlockiv(
			program->program, i, GL_UNIFORM_BLOCK_DATA_SIZE, &blockSize);

		ri.Printf(PRINT_DEVELOPER, "..block %d: %s (%d bytes)\n", i, blockName, blockSize);
		GLint numMembers = 0;
		qglGetActiveUniformBlockiv(
			program->program, i, GL_UNIFORM_BLOCK_ACTIVE_UNIFORMS, &numMembers);
		ri.Printf(PRINT_DEVELOPER, "....active uniforms: %d\n", numMembers);

		if (numMembers > 0)
		{
			// Arrays of structs (notably Lights) can expose more than 128
			// active uniforms. GL writes numMembers entries into these buffers.
			std::vector<GLuint> memberIndices(numMembers);
			qglGetActiveUniformBlockiv(
				program->program,
				i,
				GL_UNIFORM_BLOCK_ACTIVE_UNIFORM_INDICES,
				(GLint *)memberIndices.data());

			std::vector<GLint> memberOffsets(numMembers);
			qglGetActiveUniformsiv(
				program->program,
				numMembers,
				memberIndices.data(),
				GL_UNIFORM_OFFSET,
				memberOffsets.data());

			std::vector<GLint> memberTypes(numMembers);
			qglGetActiveUniformsiv(
				program->program,
				numMembers,
				memberIndices.data(),
				GL_UNIFORM_TYPE,
				memberTypes.data());

			for (int j = 0; j < numMembers; ++j)
			{
				char memberName[512];
				qglGetActiveUniformName(
					program->program,
					memberIndices[j],
					sizeof(memberName),
					nullptr,
					memberName);

				ri.Printf(PRINT_DEVELOPER, "....uniform '%s'\n", memberName);
				ri.Printf(PRINT_DEVELOPER, "......offset: %d\n", memberOffsets[j]);
				switch (memberTypes[j])
				{
				case GL_FLOAT:
					ri.Printf(PRINT_DEVELOPER, "......type: float\n");
					break;
				case GL_FLOAT_VEC2:
					ri.Printf(PRINT_DEVELOPER, "......type: vec2\n");
					break;
				case GL_FLOAT_VEC3:
					ri.Printf(PRINT_DEVELOPER, "......type: vec3\n");
					break;
				case GL_FLOAT_VEC4:
					ri.Printf(PRINT_DEVELOPER, "......type: vec4\n");
					break;
				case GL_INT:
					ri.Printf(PRINT_DEVELOPER, "......type: int\n");
					break;
				default:
					ri.Printf(PRINT_DEVELOPER, "......type: other\n");
					break;
				}
			}
		}
	}
}

void GLSL_FinishGPUShader(shaderProgram_t *program)
{
#if defined(_DEBUG)
	GLSL_ShowProgramUniforms(program->program);
	GL_CheckErrors();
#endif
}

static size_t GLSL_UniformDataBytes(const UniformData *data)
{
    static const size_t components[] = {1, 1, 2, 3, 4, 12, 16};
    return sizeof(float) * components[uniformsInfo[data->index].type] * data->numElements;
}

bool GLSL_UniformDataEqual(const UniformData *a, const UniformData *b)
{
    if (!a || !b) return a == b;
    while (a->index != UNIFORM_COUNT && b->index != UNIFORM_COUNT)
    {
        if (a->index != b->index || a->numElements != b->numElements) return false;
        const size_t bytes = GLSL_UniformDataBytes(a);
        if (memcmp(a + 1, b + 1, bytes)) return false;
        a = reinterpret_cast<const UniformData *>(reinterpret_cast<const char *>(a + 1) + bytes);
        b = reinterpret_cast<const UniformData *>(reinterpret_cast<const char *>(b + 1) + bytes);
    }
    return a->index == b->index;
}

uint64_t GLSL_UniformDataHash(const UniformData *data)
{
    uint64_t hash = 1469598103934665603ull;
    if (!data) return hash;
    while (data->index != UNIFORM_COUNT)
    {
        const size_t bytes = sizeof(*data) + GLSL_UniformDataBytes(data);
        const unsigned char *p = reinterpret_cast<const unsigned char *>(data);
        for (size_t i = 0; i < bytes; ++i) hash = (hash ^ p[i]) * 1099511628211ull;
        data = reinterpret_cast<const UniformData *>(p + bytes);
    }
    return hash;
}

void GLSL_SetUniforms( shaderProgram_t *program, UniformData *uniformData )
{
	if (uniformData == nullptr)
		return;

	UniformData *data = uniformData;
	if (data == nullptr)
		return;

	while ( data->index != UNIFORM_COUNT )
	{
		switch ( uniformsInfo[data->index].type )
		{
			case GLSL_INT:
			{
				assert(data->numElements == 1);
				GLint *value = (GLint *)(data + 1);
				GLSL_SetUniformInt(program, data->index, *value);
				data = reinterpret_cast<UniformData *>(value + data->numElements);
				break;
			}

			case GLSL_FLOAT:
			{
				GLfloat *value = (GLfloat *)(data + 1);
				GLSL_SetUniformFloatN(program, data->index, value, data->numElements);
				data = reinterpret_cast<UniformData *>(value + data->numElements);
				break;
			}

			case GLSL_VEC2:
			{
				GLfloat *value = (GLfloat *)(data + 1);
				GLSL_SetUniformVec2N(program, data->index, value, data->numElements);
				data = reinterpret_cast<UniformData *>(value + data->numElements*2);
				break;
			}

			case GLSL_VEC3:
			{
				assert(data->numElements == 1);
				GLfloat *value = (GLfloat *)(data + 1);
				GLSL_SetUniformVec3(program, data->index, value);
				data = reinterpret_cast<UniformData *>(value + data->numElements*3);
				break;
			}

			case GLSL_VEC4:
			{
				GLfloat *value = (GLfloat *)(data + 1);
				// The command writer supports vec4 arrays (water optics, cloud
				// shadows). Upload every element, just as for vec2/float arrays.
				GLSL_SetUniformVec4N(program, data->index, value, data->numElements);
				data = reinterpret_cast<UniformData *>(value + data->numElements*4);
				break;
			}

			case GLSL_MAT4x3:
			{
				GLfloat *value = (GLfloat *)(data + 1);
				GLSL_SetUniformMatrix4x3(program, data->index, value, data->numElements);
				data = reinterpret_cast<UniformData *>(value + data->numElements*12);
				break;
			}

			case GLSL_MAT4x4:
			{
				GLfloat *value = (GLfloat *)(data + 1);
				GLSL_SetUniformMatrix4x4(program, data->index, value, data->numElements);
				data = reinterpret_cast<UniformData *>(value + data->numElements*16);
				break;
			}

			default:
			{
				assert(!"Invalid uniform data type");
				return;
			}
		}
	}
}

void GLSL_SetUniformInt(shaderProgram_t *program, int uniformNum, GLint value)
{
	GLint *uniforms = program->uniforms;
	GLint *compare = (GLint *)(program->uniformBuffer + program->uniformBufferOffsets[uniformNum]);

	if (uniforms[uniformNum] == -1)
		return;

	if (uniformsInfo[uniformNum].type != GLSL_INT)
	{
		ri.Printf( PRINT_WARNING, "GLSL_SetUniformInt: wrong type for uniform %i in program %s\n", uniformNum, program->name);
		return;
	}

	if (value == *compare)
	{
		return;
	}

	*compare = value;

	qglUniform1i(uniforms[uniformNum], value);
}

void GLSL_SetUniformFloat(shaderProgram_t *program, int uniformNum, GLfloat value)
{
	GLint *uniforms = program->uniforms;
	GLfloat *compare = (GLfloat *)(program->uniformBuffer + program->uniformBufferOffsets[uniformNum]);

	if (uniforms[uniformNum] == -1)
		return;

	if (uniformsInfo[uniformNum].type != GLSL_FLOAT)
	{
		ri.Printf( PRINT_WARNING, "GLSL_SetUniformFloat: wrong type for uniform %i in program %s\n", uniformNum, program->name);
		return;
	}

	if (value == *compare)
	{
		return;
	}

	*compare = value;

	qglUniform1f(uniforms[uniformNum], value);
}

void GLSL_SetUniformVec2(shaderProgram_t *program, int uniformNum, const vec2_t v)
{
	GLint *uniforms = program->uniforms;
	float *compare = (float *)(program->uniformBuffer + program->uniformBufferOffsets[uniformNum]);

	if (uniforms[uniformNum] == -1)
		return;

	if (uniformsInfo[uniformNum].type != GLSL_VEC2)
	{
		ri.Printf( PRINT_WARNING, "GLSL_SetUniformVec2: wrong type for uniform %i in program %s\n", uniformNum, program->name);
		return;
	}

	if (v[0] == compare[0] && v[1] == compare[1])
	{
		return;
	}

	compare[0] = v[0];
	compare[1] = v[1];

	qglUniform2f(uniforms[uniformNum], v[0], v[1]);
}

void GLSL_SetUniformVec2N(shaderProgram_t *program, int uniformNum, const float *v, int numVec2s)
{
	GLint *uniforms = program->uniforms;
	float *compare = (float *)(program->uniformBuffer + program->uniformBufferOffsets[uniformNum]);

	if (uniforms[uniformNum] == -1)
		return;

	if (uniformsInfo[uniformNum].type != GLSL_VEC2)
	{
		ri.Printf(PRINT_WARNING, "GLSL_SetUniformVec2: wrong type for uniform %i in program %s\n", uniformNum, program->name);
		return;
	}

	if (uniformsInfo[uniformNum].size < numVec2s)
	{
		ri.Printf(PRINT_WARNING, "GLSL_SetUniformVec2N: uniform %i only has %d elements! Tried to set %d\n",
			uniformNum,
			uniformsInfo[uniformNum].size,
			numVec2s);
		return;
	}

	if (memcmp(compare, v, sizeof(vec2_t) * numVec2s) == 0)
	{
		return;
	}

	memcpy(compare, v, sizeof(vec2_t) * numVec2s);

	qglUniform2fv(uniforms[uniformNum], numVec2s, v);
}

void GLSL_SetUniformVec4N(shaderProgram_t *program, int uniformNum, const float *v, int numVec4s)
{
	GLint *uniforms = program->uniforms;
	float *compare = (float *)(program->uniformBuffer + program->uniformBufferOffsets[uniformNum]);

	if (uniforms[uniformNum] == -1)
		return;

	if (uniformsInfo[uniformNum].type != GLSL_VEC4)
	{
		ri.Printf(PRINT_WARNING, "GLSL_SetUniformVec4N: wrong type for uniform %i in program %s\n", uniformNum, program->name);
		return;
	}

	if (uniformsInfo[uniformNum].size < numVec4s)
	{
		ri.Printf(PRINT_WARNING, "GLSL_SetUniformVec4N: uniform %i only has %d elements! Tried to set %d\n",
			uniformNum,
			uniformsInfo[uniformNum].size,
			numVec4s);
		return;
	}

	if (memcmp(compare, v, sizeof(vec4_t) * numVec4s) == 0)
	{
		return;
	}

	memcpy(compare, v, sizeof(vec4_t) * numVec4s);

	qglUniform4fv(uniforms[uniformNum], numVec4s, v);
}

void GLSL_SetUniformVec3(shaderProgram_t *program, int uniformNum, const vec3_t v)
{
	GLint *uniforms = program->uniforms;
	float *compare = (float *)(program->uniformBuffer + program->uniformBufferOffsets[uniformNum]);

	if (uniforms[uniformNum] == -1)
		return;

	if (uniformsInfo[uniformNum].type != GLSL_VEC3)
	{
		ri.Printf( PRINT_WARNING, "GLSL_SetUniformVec3: wrong type for uniform %i in program %s\n", uniformNum, program->name);
		return;
	}

	if (VectorCompare(v, compare))
	{
		return;
	}

	VectorCopy(v, compare);

	qglUniform3f(uniforms[uniformNum], v[0], v[1], v[2]);
}

void GLSL_SetUniformVec4(shaderProgram_t *program, int uniformNum, const vec4_t v)
{
	GLint *uniforms = program->uniforms;
	float *compare = (float *)(program->uniformBuffer + program->uniformBufferOffsets[uniformNum]);

	if (uniforms[uniformNum] == -1)
		return;

	if (uniformsInfo[uniformNum].type != GLSL_VEC4)
	{
		ri.Printf( PRINT_WARNING, "GLSL_SetUniformVec4: wrong type for uniform %i in program %s\n", uniformNum, program->name);
		return;
	}

	if (VectorCompare4(v, compare))
	{
		return;
	}

	VectorCopy4(v, compare);

	qglUniform4f(uniforms[uniformNum], v[0], v[1], v[2], v[3]);
}

void GLSL_SetUniformFloatN(shaderProgram_t *program, int uniformNum, const float *v, int numFloats)
{
	GLint *uniforms = program->uniforms;
	float *compare = (float *)(program->uniformBuffer + program->uniformBufferOffsets[uniformNum]);

	if (uniforms[uniformNum] == -1)
		return;

	if (uniformsInfo[uniformNum].type != GLSL_FLOAT)
	{
		ri.Printf( PRINT_WARNING, "GLSL_SetUniformFloatN: wrong type for uniform %i in program %s\n", uniformNum, program->name);
		return;
	}

	if (uniformsInfo[uniformNum].size < numFloats)
	{
		ri.Printf( PRINT_WARNING, "GLSL_SetUniformFloatN: uniform %i only has %d elements! Tried to set %d\n",
					uniformNum,
					uniformsInfo[uniformNum].size,
					numFloats );
		return;
	}

	if ( memcmp( compare, v, sizeof( float ) * numFloats ) == 0 )
	{
		return;
	}

	memcpy( compare, v, sizeof( float ) * numFloats );

	qglUniform1fv(uniforms[uniformNum], numFloats, v);
}

void GLSL_SetUniformMatrix4x3(shaderProgram_t *program, int uniformNum, const float *matrix, int numElements)
{
	GLint *uniforms = program->uniforms;
	float *compare;

	if (uniforms[uniformNum] == -1)
		return;

	if (uniformsInfo[uniformNum].type != GLSL_MAT4x3)
	{
		ri.Printf( PRINT_WARNING, "GLSL_SetUniformMatrix4x3: wrong type for uniform %i in program %s\n", uniformNum, program->name);
		return;
	}

	if (uniformsInfo[uniformNum].size < numElements)
		return;

	compare = (float *)(program->uniformBuffer + program->uniformBufferOffsets[uniformNum]);
	if (memcmp (matrix, compare, sizeof (float) * 12 * numElements) == 0)
	{
		return;
	}

	Com_Memcpy (compare, matrix, sizeof (float) * 12 * numElements);

	qglUniformMatrix4x3fv(uniforms[uniformNum], numElements, GL_FALSE, matrix);
}

void GLSL_SetUniformMatrix4x4(shaderProgram_t *program, int uniformNum, const float *matrix, int numElements)
{
	GLint *uniforms = program->uniforms;
	float *compare;

	if (uniforms[uniformNum] == -1)
		return;

	if (uniformsInfo[uniformNum].type != GLSL_MAT4x4)
	{
		ri.Printf( PRINT_WARNING, "GLSL_SetUniformMatrix4x4: wrong type for uniform %i in program %s\n", uniformNum, program->name);
		return;
	}

	if (uniformsInfo[uniformNum].size < numElements)
		return;

	compare = (float *)(program->uniformBuffer + program->uniformBufferOffsets[uniformNum]);
	if (memcmp (matrix, compare, sizeof (float) * 16 * numElements) == 0)
	{
		return;
	}

	Com_Memcpy (compare, matrix, sizeof (float) * 16 * numElements);

	qglUniformMatrix4fv(uniforms[uniformNum], numElements, GL_FALSE, matrix);
}

static void GLSL_FinishComputeProgram(shaderProgram_t *program, const char *name, GLuint linkedProgram,
	glslCacheEntry_t *cacheEntry);

bool GLSL_InitComputeShader(shaderProgram_t *program, const char *name,
	const char *source, uint32_t requiredFeatures)
{
	assert(program && program->program == 0);
	if ( !R_HasModernFeatures(requiredFeatures | MODERN_COMPUTE) )
		return false;

	const GLchar *sources[] = { "#version 430 core\n", source };

	// linked binary from the disk cache (r_shaderProgramCache), keyed like the
	// raster programs: stage, then the full source
	const GLenum computeStage = GL_COMPUTE_SHADER;
	uint64_t cacheKey = GLSL_HashBytes(GLSL_HASH_SEED, &computeStage, sizeof(computeStage));
	cacheKey = GLSL_HashBytes(cacheKey, sources[0], strlen(sources[0]));
	cacheKey = GLSL_HashBytes(cacheKey, source, strlen(source));
	if ( s_glslDryRun )
	{
		if ( !GLSL_CacheFind(cacheKey) )
		{
			glslHelperJob_t job = glslHelperJob_t();
			job.key = cacheKey;
			job.stages.emplace_back((uint32_t)GL_COMPUTE_SHADER, std::string(sources[0]) + source);
			job.sourceSize = job.stages.back().second.size();
			GLSL_AddHelperJob(std::move(job));
		}
		Com_Memset(program, 0, sizeof(*program));
		GLSL_DryRunStand(program);
		GLSL_InitUniforms(program);
		return true;
	}
	if ( glslCacheEntry_t *entry = GLSL_CacheFind(cacheKey) )
	{
		const GLuint cachedProgram = qglCreateProgram();
		GLint linked = GL_FALSE;
		if ( cachedProgram )
		{
			qglProgramBinary(cachedProgram, entry->format, entry->data.data(), (GLsizei)entry->data.size());
			GLSL_PresentStartupIfDue();
			GLSL_WaitForProgram(cachedProgram);
			qglGetProgramiv(cachedProgram, GL_LINK_STATUS, &linked);
		}
		if ( linked == GL_TRUE )
		{
			GLSL_CacheMarkUsed(entry);
			if ( entry->fromHelper )
				entry->fromHelper = false;	// counted as stored by GLSL_RunHelpers
			else
				s_glslCache.hits++;
			GLSL_FinishComputeProgram(program, name, cachedProgram, entry);
			return true;
		}
		// e.g. a driver that rejects its own old binaries: compile it
		while ( qglGetError() != GL_NO_ERROR )
			;
		if ( cachedProgram )
			qglDeleteProgram(cachedProgram);
		if ( !s_glslCache.enabled )
			s_glslPrebuilt.erase(cacheKey);
		s_glslCache.entries.erase(cacheKey);
		s_glslCache.rejected++;
		s_glslCache.dirty = true;
	}

	const GLuint shader = qglCreateShader(GL_COMPUTE_SHADER);
	if ( !shader )
		return false;
	qglShaderSource(shader, ARRAY_LEN(sources), sources, nullptr);
	qglCompileShader(shader);
	GLSL_PresentStartupIfDue();
	GLSL_WaitForShader(shader);
	const bool compiled = GLSL_IsGPUShaderCompiled(shader);
	GLSL_PresentStartupIfDue();
	if ( !compiled )
	{
		ri.Printf(PRINT_ALL, "Compute shader '%s' failed; using legacy path.\n", name);
		GLSL_PrintShaderInfoLog(shader, qfalse);
		qglDeleteShader(shader);
		return false;
	}

	const GLuint linkedProgram = qglCreateProgram();
	if ( !linkedProgram )
	{
		qglDeleteShader(shader);
		return false;
	}
	qglAttachShader(linkedProgram, shader);
	if ( s_glslCache.enabled )
		qglProgramParameteri(linkedProgram, GL_PROGRAM_BINARY_RETRIEVABLE_HINT, GL_TRUE);
	qglLinkProgram(linkedProgram);
	GLSL_PresentStartupIfDue();
	GLSL_WaitForProgram(linkedProgram);
	GLint linked = GL_FALSE;
	qglGetProgramiv(linkedProgram, GL_LINK_STATUS, &linked);
	GLSL_PresentStartupIfDue();
	qglDetachShader(linkedProgram, shader);
	qglDeleteShader(shader);
	if ( linked != GL_TRUE )
	{
		ri.Printf(PRINT_ALL, "Compute program '%s' failed to link; using legacy path.\n", name);
		GLSL_PrintProgramInfoLog(linkedProgram, qfalse);
		qglDeleteProgram(linkedProgram);
		return false;
	}
	glslCacheEntry_t *cacheEntry = s_glslCache.enabled ? GLSL_CacheStore(cacheKey, linkedProgram) : nullptr;

	GLSL_FinishComputeProgram(program, name, linkedProgram, cacheEntry);
	return true;
}

static void GLSL_FinishComputeProgram(shaderProgram_t *program, const char *name, GLuint linkedProgram,
	glslCacheEntry_t *cacheEntry)
{
	Com_Memset(program, 0, sizeof(*program));
	const size_t nameSize = strlen(name) + 1;
	program->name = (char *)R_Malloc(nameSize, TAG_GENERAL);
	Q_strncpyz(program->name, name, nameSize);
	program->program = linkedProgram;
	s_glslPrograms.push_back(program);
	if ( cacheEntry )
		GLSL_ResolveUniformLocations(program, cacheEntry);
	GLSL_InitUniforms(program);
	if ( glRefConfig.annotateResources )
		qglObjectLabel(GL_PROGRAM, linkedProgram, -1, name);
	GLSL_StartupProgramReady();
}

void GLSL_DeleteGPUShader(shaderProgram_t *program)
{
	if(program->program)
	{
		qglDeleteProgram(program->program);

		Z_Free(program->name);
		Z_Free(program->uniformBuffer);
		Z_Free(program->uniformBufferOffsets);
		Z_Free(program->uniforms);

		Com_Memset(program, 0, sizeof(*program));
	}
}

static bool GLSL_IsValidPermutationForGeneric (int shaderCaps)
{
	if ((shaderCaps & GENERICDEF_USE_PARTICLE_FADE) &&
		(shaderCaps & ~(GENERICDEF_USE_PARTICLE_FADE | GENERICDEF_USE_FOG | GENERICDEF_USE_TCGEN_AND_TCMOD)))
		return false;
#ifdef REND2_SP_MD3
	if ( (shaderCaps & GENERICDEF_USE_VERTEX_ANIMATION) &&
			(shaderCaps & GENERICDEF_USE_SKELETAL_ANIMATION) )
		return false;
#endif // REND2_SP
	return true;
}

static bool GLSL_IsValidPermutationForFog (int shaderCaps)
{
#ifdef REND2_SP_MD3
	if ( (shaderCaps & FOGDEF_USE_VERTEX_ANIMATION) &&
			(shaderCaps & FOGDEF_USE_SKELETAL_ANIMATION) )
		return false;
#endif // REND2_SP
	return true;
}

static bool GLSL_IsValidPermutationForLight (int lightType, int shaderCaps)
{
	if (!lightType && (shaderCaps & LIGHTDEF_USE_PARALLAXMAP))
		return false;

#ifdef REND2_SP_MD3
	if ( (shaderCaps & LIGHTDEF_USE_SKELETAL_ANIMATION) &&
			(shaderCaps & LIGHTDEF_USE_VERTEX_ANIMATION) )
		return false;
#endif // REND2_SP
	return true;
}

Block *FindBlock( const char *name, Block *blocks, size_t numBlocks )
{
	for ( size_t i = 0; i < numBlocks; ++i )
	{
		Block *block = blocks + i;
		if ( Q_stricmpn(block->blockHeaderTitle, name, block->blockHeaderTitleLength) == 0 )
		{
			return block;
		}
	}

	return nullptr;
}

void GLSL_InitSplashScreenShader()
{
	const char *vs =
		"#version 150 core\n"
		"out vec2 var_TexCoords;\n"
		"void main() {\n"
		"  vec2 position = vec2(2.0 * float(gl_VertexID & 2) - 1.0, 4.0 * float(gl_VertexID & 1) - 1.0);\n"
		"  gl_Position = vec4(position, 0.0, 1.0);\n"
		"  var_TexCoords = vec2(position.x * 0.5 + 0.5, 2.0 - (position.y * 0.5 + 0.5));\n"
		"}";

	const char *fs =
		"#version 150 core\n"
		"uniform sampler2D u_SplashTexture;\n"
		"uniform int u_StartupProgress;\n"
		"uniform float u_StartupScale;\n"
		"uniform ivec4 u_LevelProgress;\n"	// levelProgressMode_t, done, total, msec
		"in vec2 var_TexCoords;\n"
		"out vec4 out_Color;\n"
		// Built-in 3x5 glyphs: digits, S H A D E R : % / I V W M U P. No game fonts needed.
		"const int glyphs[25] = int[25](31599,29850,29671,31207,18925,31183,31695,18727,31727,31215,31183,23533,23530,15211,29391,23275,1040,21157,"
		"4772,29847,11117,24557,23549,31597,5103);\n"
		"const int label[8] = int[8](10,11,12,13,14,15,10,16);\n"
		"const int driver[13] = int[13](13,15,19,20,14,15,-1,21,12,15,22,23,24);\n"
		"int digits(int n) { return n >= 1000 ? 4 : n >= 100 ? 3 : n >= 10 ? 2 : 1; }\n"
		"int digit(int n, int place) { for (int i = 0; i < place; ++i) n /= 10; return n % 10; }\n"
		// The level counter: above the loading bar, wide enough for SHADERS: 9999/9999
		"void levelProgress() {\n"
		"  out_Color = vec4(texelFetch(u_SplashTexture, ivec2(gl_FragCoord.xy), 0).rgb, 1.0);\n"
		"  float bottom = ceil(float(textureSize(u_SplashTexture, 0).y) * 0.085 / u_StartupScale);\n"
		"  vec2 p = floor(gl_FragCoord.xy / u_StartupScale) - vec2(4.0, bottom);\n"
		"  if (p.x < 0.0 || p.y < 0.0 || p.x >= 76.0 || p.y >= 17.0) return;\n"
		"  out_Color.rgb *= 0.2;\n"
		"  bool count = u_LevelProgress.x == 1;\n"
		// a moving segment: one program can take many seconds
		"  if (count && p.x >= 2.0 && p.x < 74.0 && p.y >= 2.0 && p.y < 4.0) {\n"
		"    float at = float(u_LevelProgress.w % 2400) / 2400.0 * 72.0;\n"
		"    out_Color.rgb = mod(p.x - 2.0 - at, 72.0) < 18.0 ? vec3(0.3,0.8,1.0) : vec3(0.2);\n"
		"  }\n"
		"  ivec2 t = ivec2(p) - ivec2(2,8);\n"
		"  if (t.x < 0 || t.y < 0 || t.y >= 5 || (t.x % 4) == 3) return;\n"
		"  int c = t.x / 4;\n"
		"  int g = -1;\n"
		"  if (!count) { if (c < 13) g = driver[c]; }\n"
		"  else if (c < 8) g = label[c];\n"
		"  else {\n"
		"    int n = digits(u_LevelProgress.y), m = digits(u_LevelProgress.z);\n"
		"    c -= 9;\n"
		"    if (c >= 0 && c < n) g = digit(u_LevelProgress.y, n - 1 - c);\n"
		"    else if (u_LevelProgress.z > 0 && c == n) g = 18;\n"
		"    else if (u_LevelProgress.z > 0 && c > n && c <= n + m) g = digit(u_LevelProgress.z, n + m - c);\n"
		"  }\n"
		"  if (g >= 0 && ((glyphs[g] >> ((4-t.y)*3 + t.x%4)) & 1) != 0) out_Color = vec4(1.0);\n"
		"}\n"
		"void main() {\n"
		"  if (u_LevelProgress.x != 0) { levelProgress(); return; }\n"
		"  out_Color = texture(u_SplashTexture, var_TexCoords);\n"
		"  vec2 p = floor(gl_FragCoord.xy / u_StartupScale) - vec2(4.0);\n"
		"  if (u_StartupProgress < 0 || p.x < 0.0 || p.y < 0.0 || p.x >= 56.0 || p.y >= 17.0) return;\n"
		"  out_Color = vec4(out_Color.rgb * 0.2, 1.0);\n"
		"  if (p.x >= 2.0 && p.x < 54.0 && p.y >= 2.0 && p.y < 4.0)\n"
		"    out_Color = vec4(p.x - 2.0 < 52.0 * float(u_StartupProgress) / 100.0 ? vec3(0.3,0.8,1.0) : vec3(0.2), 1.0);\n"
		"  ivec2 t = ivec2(p) - ivec2(2,8);\n"
		"  if (t.x < 0 || t.x >= 52 || t.y < 0 || t.y >= 5 || (t.x % 4) == 3) return;\n"
		"  int c = t.x / 4;\n"
		"  int g = -1;\n"
		"  if (c < 8) g = label[c];\n"
		"  if (c == 9 && u_StartupProgress >= 100) g = u_StartupProgress / 100;\n"
		"  if (c == 10 && u_StartupProgress >= 10) g = (u_StartupProgress / 10) % 10;\n"
		"  if (c == 11) g = u_StartupProgress % 10;\n"
		"  if (c == 12) g = 17;\n"
		"  if (g >= 0 && ((glyphs[g] >> ((4-t.y)*3 + t.x%4)) & 1) != 0) out_Color = vec4(1.0);\n"
		"}";

	GLuint vshader = qglCreateShader(GL_VERTEX_SHADER);
	qglShaderSource(vshader, 1, &vs, NULL);
	qglCompileShader(vshader);

	GLuint fshader = qglCreateShader(GL_FRAGMENT_SHADER);
	qglShaderSource(fshader, 1, &fs, NULL);
	qglCompileShader(fshader);

	GLuint program = qglCreateProgram();
	qglAttachShader(program, vshader);
	qglAttachShader(program, fshader);
	if (!GLSL_IsGPUShaderCompiled(vshader) || !GLSL_IsGPUShaderCompiled(fshader))
		ri.Error(ERR_FATAL, "Could not compile splash screen shader!");
	GLSL_LinkProgram(program);
	qglDetachShader(program, vshader);
	qglDetachShader(program, fshader);
	qglDeleteShader(vshader);
	qglDeleteShader(fshader);
	s_startupProgressUniform = qglGetUniformLocation(program, "u_StartupProgress");
	s_levelProgressUniform = qglGetUniformLocation(program, "u_LevelProgress");
	GLint previousProgram;
	qglGetIntegerv(GL_CURRENT_PROGRAM, &previousProgram);
	qglUseProgram(program);
	qglUniform1i(s_startupProgressUniform, -1);
	qglUniform1f(qglGetUniformLocation(program, "u_StartupScale"),
		std::max(2.0f, floorf(glConfig.vidHeight / 270.0f)));
	qglUseProgram(previousProgram);

	size_t splashLen = strlen("splash");
	tr.splashScreenShader.program = program;
	tr.splashScreenShader.name = (char *)R_Malloc(splashLen + 1, TAG_GENERAL);
	GLSL_InitUniforms(&tr.splashScreenShader);
	Q_strncpyz(tr.splashScreenShader.name, "splash", splashLen + 1);
}

static const GPUProgramDesc *LoadProgramSource(
	const char *programName, Allocator& allocator, const GPUProgramDesc& fallback )
{
	const GPUProgramDesc *result = &fallback;

	if ( r_externalGLSL->integer )
	{
		char *buffer = nullptr;
		char programPath[MAX_QPATH];
		Com_sprintf(programPath, sizeof(programPath), "glsl/%s.glsl", programName);

		// FS_ReadFile returns -1 and a null buffer for a missing override.
		// An empty file may still own a buffer that must be released.
		const long size = ri.FS_ReadFile(programPath, (void **)&buffer);
		if (buffer && size > 0)
		{
			// FS reads binary data, while compact_glsl reads in text mode.
			// Give the shared parser the same LF-terminated block markers.
			char *dst = buffer;
			for (const char *src = buffer; *src; ++src)
				if (*src != '\r' || src[1] != '\n')
					*dst++ = *src;
			*dst = 0;

			void *mark = allocator.Mark();
			const GPUProgramDesc parsed = ParseProgramSource(allocator, buffer);
			bool complete = parsed.numShaders == fallback.numShaders && parsed.numShaders != 0;
			for (size_t i = 0; complete && i < parsed.numShaders; ++i)
				complete = parsed.shaders[i].type == fallback.shaders[i].type && parsed.shaders[i].source[0];
			auto *external = complete ? ojkAlloc<GPUProgramDesc>(allocator) : nullptr;
			if (external)
			{
				*external = parsed;
				result = external;
				ri.Printf(PRINT_DEVELOPER, "GLSL: parsed external %s\n", programPath);
			}
			else
			{
				allocator.ResetTo(mark);
				ri.Printf(PRINT_WARNING, "GLSL: incomplete %s, using built-in program\n", programPath);
			}
		}
		if (buffer)
			ri.FS_FreeFile(buffer);
	}

	// Resolve local-light additions before hashing the program. Even the
	// disabled preprocessor text would otherwise invalidate legacy binaries.
	if (!strcmp(programName, "lightall") || !strcmp(programName, "volumetric_inject") ||
		!strcmp(programName, "weather_lighting") || !strcmp(programName, "watersurface"))
	{
		if (result != &fallback && R_SceneGridRequested() && !strcmp(programName, "lightall"))
		{
			bool compatible = false;
			for (size_t i = 0; i < result->numShaders; ++i)
				compatible |= strstr(result->shaders[i].source, "#ifdef USE_LIGHTSCENE_GRID") != nullptr;
			if (!compatible) result = &fallback;
		}
		if (result != &fallback && R_LocalSceneRequested())
		{
			bool compatible = false;
			for (size_t i = 0; i < result->numShaders; ++i)
				compatible |= strstr(result->shaders[i].source, "#ifdef USE_LIGHTSCENE_LOCAL") != nullptr;
			if (!compatible)
			{
				ri.Printf(PRINT_WARNING, "Local LightScene requires updated %s, using built-in shader\n", programName);
				result = &fallback;
			}
		}
		auto *variant = ojkAlloc<GPUProgramDesc>(allocator);
		if (variant)
		{
			variant->numShaders = result->numShaders;
			variant->shaders = ojkAllocArray<GPUShaderDesc>(allocator, result->numShaders);
		}
		if (!variant || !variant->shaders)
			ri.Error(ERR_DROP, "LightScene shader scratch exhausted");
		for (size_t i = 0; i < result->numShaders; ++i)
		{
			auto &stage = variant->shaders[i];
			stage = result->shaders[i];
			if (!strstr(stage.source, "#ifdef USE_LIGHTSCENE_")) continue;
			std::string text(stage.source);
			for (bool grid : {false, true})
			{
				const char *begin = grid ? "#ifdef USE_LIGHTSCENE_GRID" : "#ifdef USE_LIGHTSCENE_LOCAL";
				const char *end = grid ? "#endif // USE_LIGHTSCENE_GRID" : "#endif // USE_LIGHTSCENE_LOCAL";
				size_t pos = 0;
				while ((pos = text.find(begin, pos)) != std::string::npos)
				{
					const size_t close = text.find(end, pos);
					if (close == std::string::npos) break;
					const size_t next = text.find('\n', close);
					const size_t after = next == std::string::npos ? text.size() : next + 1;
					if (grid ? R_SceneGridRequested() : R_LocalSceneRequested())
					{
						text.erase(close, after - close);
						text.erase(pos, text.find('\n', pos) + 1 - pos);
					}
					else text.erase(pos, after - pos);
				}
			}
			char *source = ojkAllocArray<char>(allocator, text.size()+1);
			if (!source) ri.Error(ERR_DROP, "LightScene shader scratch exhausted");
			memcpy(source, text.c_str(), text.size()+1);
			stage.source = source;
		}
		result = variant;
	}
	return result;
}

// A standalone GL 4.3 kernel: the /*[Compute]*/ block of glsl/<name>.glsl with
// the common renderer header and `defines`. False (sp left empty, no error)
// without the modern tier or on a compile / link failure: the caller keeps
// its GL 3.2 path.
static bool GLSL_LoadComputeProgram( shaderProgram_t *sp, const char *name,
	const GPUProgramDesc& fallback, const char *defines, Allocator& scratchAlloc,
	uint32_t requiredFeatures )
{
	if ( sp->program || !R_HasModernFeatures(requiredFeatures | MODERN_COMPUTE) )
		return sp->program != 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());
	const GPUProgramDesc *programDesc = LoadProgramSource(name, allocator, fallback);
	for ( size_t i = 0; i < programDesc->numShaders; ++i )
	{
		const GPUShaderDesc& kernel = programDesc->shaders[i];
		if ( kernel.type != GPUSHADER_COMPUTE )
			continue;
		std::vector<char> source(16384 + strlen(kernel.source) + strlen(defines));
		if ( !GLSL_GetShaderHeader(GL_COMPUTE_SHADER, defines, nullptr,
				kernel.firstLineNumber, source.data(), source.size()) )
			return false;
		Q_strcat(source.data(), source.size(), kernel.source);
		// GLSL_InitComputeShader supplies the version directive itself.
		const char *body = strchr(source.data(), '\n');
		return body && GLSL_InitComputeShader(sp, name, body + 1, requiredFeatures);
	}
	ri.Printf(PRINT_WARNING, "glsl/%s.glsl has no compute block\n", name);
	return false;
}

// Shared exposure/tone mapping functions (glsl/output_transform.glsl) used by
// the tone map and refraction programs
static const GPUShaderDesc *LoadOutputTransformLibrary( Allocator& allocator )
{
	const GPUProgramDesc *programDesc =
		LoadProgramSource("output_transform", allocator, fallback_output_transformProgram);
	for ( size_t i = 0; i < programDesc->numShaders; ++i )
	{
		if ( programDesc->shaders[i].type == GPUSHADER_FRAGMENT )
		{
			return &programDesc->shaders[i];
		}
	}

	ri.Error(ERR_FATAL, "Could not load output_transform shader library!");
	return nullptr;
}

// Thin-leaf BTDF shared by model and surface-sprite fragments.
static const GPUShaderDesc *LoadFoliageTransmissionLibrary( Allocator& allocator )
{
	const GPUProgramDesc *desc = LoadProgramSource("foliage_transmission", allocator, fallback_foliage_transmissionProgram);
	for (size_t i = 0; i < desc->numShaders; ++i)
		if (desc->shaders[i].type == GPUSHADER_FRAGMENT) return &desc->shaders[i];
	ri.Error(ERR_FATAL, "Could not load foliage transmission library!");
	return nullptr;
}

// Unit/color/roughness helpers shared by surface and volumetric lighting.
static const GPUShaderDesc *LoadPBRCommonLibrary( Allocator& allocator )
{
	const GPUProgramDesc *programDesc =
		LoadProgramSource("pbr_common", allocator, fallback_pbr_commonProgram);
	for (size_t i = 0; i < programDesc->numShaders; ++i)
	{
		if (programDesc->shaders[i].type == GPUSHADER_FRAGMENT)
			return &programDesc->shaders[i];
	}
	ri.Error(ERR_FATAL, "Could not load pbr_common shader library!");
	return nullptr;
}

// Froxel volumetric fog functions (glsl/volumetric_common.glsl), inserted into
// the volumetric programs and, with r_volumetricFog 2 only, into the programs
// with a legacy fog path. nullptr otherwise: the other modes keep their source.
static const GPUShaderDesc *LoadVolumetricLibrary( Allocator& allocator )
{
	if ( !R_VolumetricFroxelEnabled() )
		return nullptr;

	const GPUProgramDesc *programDesc =
		LoadProgramSource("volumetric_common", allocator, fallback_volumetric_commonProgram);
	for ( size_t i = 0; i < programDesc->numShaders; ++i )
	{
		if ( programDesc->shaders[i].type == GPUSHADER_FRAGMENT )
		{
			return &programDesc->shaders[i];
		}
	}

	ri.Error(ERR_FATAL, "Could not load volumetric_common shader library!");
	return nullptr;
}

static const GPUShaderDesc *GLSL_CombineLibraries(
	Allocator& allocator, const GPUShaderDesc *a, const GPUShaderDesc *b );

static const GPUShaderDesc *LoadWaterSurfaceCommonLibrary( Allocator& allocator, GPUShaderType type )
{
	const GPUProgramDesc *programDesc = LoadProgramSource("water_surface_common", allocator,
		fallback_water_surface_commonProgram);
	for ( size_t i = 0; i < programDesc->numShaders; ++i )
		if ( programDesc->shaders[i].type == type )
			return &programDesc->shaders[i];
	ri.Error(ERR_FATAL, "Could not load water_surface_common shader library!");
	return nullptr;
}

// Precomputed lamp light (glsl/lightfield_common.glsl, tr_lightfield.cpp)
static const GPUShaderDesc *LoadLightFieldLibrary( Allocator& allocator )
{
	const GPUProgramDesc *programDesc =
		LoadProgramSource("lightfield_common", allocator, fallback_lightfield_commonProgram);
	for ( size_t i = 0; i < programDesc->numShaders; ++i )
		if ( programDesc->shaders[i].type == GPUSHADER_FRAGMENT )
			return &programDesc->shaders[i];
	ri.Error(ERR_FATAL, "Could not load lightfield_common shader library!");
	return nullptr;
}

// Liquid media (glsl/liquid_common.glsl, tr_liquid.cpp): the Liquids block,
// the brush clipping and the underwater sun, for the volumetric programs and
// lightall. nullptr unless r_volumetricWater (latched) is available.
static const GPUShaderDesc *LoadLiquidLibrary( Allocator& allocator )
{
	if ( !R_LiquidsAvailable() )
		return nullptr;

	const GPUProgramDesc *programDesc =
		LoadProgramSource("liquid_common", allocator, fallback_liquid_commonProgram);
	for ( size_t i = 0; i < programDesc->numShaders; ++i )
	{
		if ( programDesc->shaders[i].type == GPUSHADER_FRAGMENT )
		{
			return GLSL_CombineLibraries(allocator,
				LoadWaterSurfaceCommonLibrary(allocator, GPUSHADER_FRAGMENT), &programDesc->shaders[i]);
		}
	}

	ri.Error(ERR_FATAL, "Could not load liquid_common shader library!");
	return nullptr;
}

static const GPUShaderDesc *LoadVertexLibrary(
	Allocator& allocator, const char *name, const GPUProgramDesc& fallback )
{
	const GPUProgramDesc *programDesc = LoadProgramSource(name, allocator, fallback);
	for ( size_t i = 0; i < programDesc->numShaders; ++i )
	{
		if ( programDesc->shaders[i].type == GPUSHADER_VERTEX )
		{
			return &programDesc->shaders[i];
		}
	}

	ri.Error(ERR_FATAL, "Could not load %s shader library!", name);
	return nullptr;
}

static const GPUShaderDesc *LoadGeometryLibrary(
	Allocator& allocator, const char *name, const GPUProgramDesc& fallback )
{
	const GPUProgramDesc *programDesc = LoadProgramSource(name, allocator, fallback);
	for ( size_t i = 0; i < programDesc->numShaders; ++i )
	{
		if ( programDesc->shaders[i].type == GPUSHADER_GEOMETRY )
			return &programDesc->shaders[i];
	}

	ri.Error(ERR_FATAL, "Could not load %s shader library!", name);
	return nullptr;
}

// Foliage character colliders (glsl/foliage_interact.glsl,
// tr_foliageinteract.cpp): the FoliageInteraction block and the bend
// functions, for the surface sprites (grass)
static const GPUShaderDesc *LoadFoliageInteractLibrary( Allocator& allocator )
{
	return LoadVertexLibrary(allocator, "foliage_interact", fallback_foliage_interactProgram);
}

// MD3 foliage motion, vertex functions shared by every program that draws a
// FOLIAGE_LEAF or FOLIAGE_PLANT surface (lightall, generic, fogpass,
// velocity), so all passes move it the same way: leaf flutter
// (glsl/leaf_flutter.glsl, tr_leafflutter.cpp) and the plant frond skinning
// (glsl/plant_skin.glsl, tr_plantsim.cpp). The programs that use it bind
// attr_BoneWeights also without skeletal animation: the plant skin.
static const GPUShaderDesc *LoadLeafFlutterLibrary( Allocator& allocator )
{
	const GPUShaderDesc *leaf =
		LoadVertexLibrary(allocator, "leaf_flutter", fallback_leaf_flutterProgram);
	const GPUShaderDesc *plant =
		LoadVertexLibrary(allocator, "plant_skin", fallback_plant_skinProgram);
	return GLSL_CombineLibraries(allocator, leaf, plant);
}

// texture units of the froxel volume lookup (FroxelFog)
static void GLSL_SetFroxelLookupUnits( shaderProgram_t *program )
{
	GLSL_SetUniformInt(program, UNIFORM_FROXELVOLUME, TB_CUBEMAP);
	GLSL_SetUniformInt(program, UNIFORM_FROXELTAIL, TB_ENVBRDFMAP);
	GLSL_SetUniformInt(program, UNIFORM_FROXELTRANSMITTANCE, TB_FROXELTRANSMITTANCE);
	// sprite particle light field (r_particleLighting), generic programs only
    GLSL_SetUniformInt(program, UNIFORM_FXATLASMAP, TB_DELUXEMAP);
    GLSL_SetUniformInt(program, UNIFORM_FXLIGHTPOSMAP, TB_SPECULARMAP);
    GLSL_SetUniformInt(program, UNIFORM_FXLIGHTNEGMAP, TB_ENVBRDFMAP);
	GLSL_SetUniformInt(program, UNIFORM_PARTICLELIGHTVOLUME, TB_SHADOWMAPARRAY);
}


static bool GLSL_LoadPhongGPUShader(ShaderProgramBuilder& builder, shaderProgram_t *program,
	const char *name, uint32_t attribs, const char *extra, const GPUProgramDesc& desc,
	const GPUShaderDesc *fragmentLibrary, const GPUShaderDesc *vertexLibrary, bool voronoi, bool prepare)
{
	Allocator scratch(128 * 1024);
	const GPUProgramDesc *phong = LoadProgramSource("phong", scratch, fallback_phongProgram);
	const GPUProgramDesc *phongInterface = LoadProgramSource("phong_interface", scratch, fallback_phong_interfaceProgram);
	const GPUShaderDesc *wrapper = nullptr, *control = nullptr, *evaluation = nullptr, *debug = nullptr;
	for (size_t i = 0; i < phong->numShaders; ++i)
	{
		const GPUShaderDesc& stage = phong->shaders[i];
		if (stage.type == GPUSHADER_VERTEX) wrapper = &stage;
		if (stage.type == GPUSHADER_TESS_CONTROL) control = &stage;
		if (stage.type == GPUSHADER_TESS_EVALUATION) evaluation = &stage;
		if (stage.type == GPUSHADER_FRAGMENT) debug = &stage;
	}
	if (!wrapper || !control || !evaluation || phongInterface->numShaders != 1)
		return false;
	std::string defines = extra ? extra : "";
	if (!strncmp(name, "lightall", 8)) defines += "\n#define PHONG_LIGHTALL\n";
	else if (!strncmp(name, "generic", 7)) defines += "\n#define PHONG_GENERIC\n";
	else if (!strncmp(name, "fogpass", 7)) defines += "\n#define PHONG_FOG\n";
	else if (!strncmp(name, "velocity", 8)) defines += "\n#define PHONG_VELOCITY\n";
	else if (!strncmp(name, "refraction", 10)) defines += "\n#define PHONG_REFRACTION\n";
	else return false;
	if (voronoi)
		defines += "#define USE_VORONOI_FRACTURING\n";
	const std::string programName = std::string(name) + (voronoi ? "_VORONOI" : "_PHONG");
	builder.Start(programName.c_str(), attribs | ATTR_NORMAL |
		(voronoi ? ATTR_TEXCOORD0 : ATTR_POSITION2), NO_XFB_VARS);
	builder.SetModernVersion(true);
	for (size_t i = 0; i < desc.numShaders; ++i)
	{
		GPUShaderDesc stage = desc.shaders[i];
		if (stage.type == GPUSHADER_VERTEX)
		{
			std::string vertexDefines = defines + "#define USE_PHONG_TESSELLATION\n";
			const char *varyings[] = { "var_TexCoords", "var_Color", "var_LeafFlutter", "var_Normal",
				"var_Tangent", "var_ViewDir", "var_LightDir", "var_Position", "var_prevPosition",
				"var_DiffuseTex", "var_WSPosition", "var_TangentViewDir",
				"var_RefractPosR", "var_RefractPosG", "var_RefractPosB" };
			for (const char *varying : varyings)
				vertexDefines += std::string("#define ") + varying + " phongVertex_" + varying + "\n";
			const std::string source = std::string(wrapper->source) + "\n" + stage.source;
			stage.source = source.c_str();
			if (!builder.AddShader(stage, vertexDefines.c_str(), vertexLibrary)) return false;
		}
		else if (stage.type == GPUSHADER_FRAGMENT && debug && !voronoi &&
			(!strncmp(name, "lightall", 8) || !strncmp(name, "generic", 7)))
		{
			const std::string fragmentDefines = defines + "#define main PhongOriginalFragment\n";
			const std::string source = std::string(stage.source) + "\n" + debug->source;
			stage.source = source.c_str();
			if (!builder.AddShader(stage, fragmentDefines.c_str(), fragmentLibrary)) return false;
		}
		else if (!builder.AddShader(stage, defines.c_str(), fragmentLibrary)) return false;
	}
	const std::string controlDefines = defines + "#define PHONG_CONTROL\n";
	if (!builder.AddShader(*control, controlDefines.c_str(), &phongInterface->shaders[0]) ||
		!builder.AddShader(*evaluation, defines.c_str(), &phongInterface->shaders[0]))
		return false;
	if (prepare)
	{
		GLSL_QueueHelperProgram(builder);
		return true;
	}
	if (!builder.Build(program))
		return false;
	program->usesPatches = true;
	return true;
}

static int GLSL_LoadGPUProgramGeneric(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc,
	const GLSL_PermutationFilter& filter = GLSL_ALL_PERMUTATIONS )
{
	int numPrograms = 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	char name[64];
	size_t nameLen = strlen("generic\0");

	char extradefines[1200];
	const GPUProgramDesc *programDesc =
		LoadProgramSource("generic", allocator, fallback_genericProgram);
	const GPUShaderDesc *volumetricLibrary = LoadVolumetricLibrary(allocator);
	const GPUShaderDesc *leafFlutterLibrary = LoadLeafFlutterLibrary(allocator);
	for ( int i = 0; i < GENERICDEF_COUNT; i++ )
	{
		if (!GLSL_IsValidPermutationForGeneric(i) || !filter.Want(tr.genericShader[i], i))
		{
			continue;
		}

		uint32_t attribs = ATTR_POSITION | ATTR_TEXCOORD0 | ATTR_NORMAL | ATTR_COLOR;
		Q_strncpyz(name, "generic\0", nameLen + 1);
		extradefines[0] = '\0';
		if (R_HasModernFeatures(MODERN_VS_LAYER))
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_VS_LAYER\n");

		if (i & GENERICDEF_USE_DEFORM_VERTEXES)
		{
			Q_strcat(name, sizeof(name), "_DEFORM");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_DEFORM_VERTEXES\n");
		}

		if (i & GENERICDEF_USE_TCGEN_AND_TCMOD)
		{
			Q_strcat(name, sizeof(name), "_TCGENMOD");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_TCGEN\n");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_TCMOD\n");
		}
#ifdef REND2_SP_MD3
		if (i & GENERICDEF_USE_VERTEX_ANIMATION)
		{
			Q_strcat(name, sizeof(name), "_VA");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_VERTEX_ANIMATION\n");
			attribs |= ATTR_POSITION2 | ATTR_NORMAL2;
		}
#endif // REND2_SP
		if (i & GENERICDEF_USE_SKELETAL_ANIMATION)
		{
			Q_strcat(name, sizeof(name), "_SK");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_SKELETAL_ANIMATION\n");
			attribs |= ATTR_BONE_INDEXES | ATTR_BONE_WEIGHTS;
		}
		// MD3 plant skin (glsl/plant_skin.glsl) in the bone weight slot
		if (!(i & GENERICDEF_USE_SKELETAL_ANIMATION))
			attribs |= ATTR_BONE_WEIGHTS;

		if (i & GENERICDEF_USE_FOG)
		{
			Q_strcat(name, sizeof(name), "_FOG");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_FOG\n");
			if (r_volumetricFog->integer)
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_VOLUMETRIC_FOG\n");
			// r_volumetricWater: froxel fog of every blend (RB_LiquidFogBlendMask)
			if (R_LiquidsAvailable())
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_LIQUID_FOG_BLENDS\n");
		}

		if (i & GENERICDEF_USE_RGBAGEN)
		{
			Q_strcat(name, sizeof(name), "_RGBGEN");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_RGBAGEN\n");
		}

		if (i & GENERICDEF_USE_FLARE_TEST)
		{
			Q_strcat(name, sizeof(name), "_FLARE");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_FLARE_TEST\n");

		}
		if (i & GENERICDEF_USE_PARTICLE_FADE)
		{
			Q_strcat(name, sizeof(name), "_PARTICLE");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_PARTICLE_FADE\n");
			if (R_ParticleShapeData())
			{
				attribs |= ATTR_TEXCOORD1;
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_PARTICLE_SHAPE\n");
			}
		}

		/*if (i & GENERICDEF_USE_ALPHA_TEST)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_ALPHA_TEST\n");*/

		shaderProgram_t *destination = filter.Destination(&tr.genericShader[i]);
		const permutationResult_t result = GLSL_LoadPermutation(filter, builder, destination,
			name, attribs, NO_XFB_VARS, extradefines, *programDesc, volumetricLibrary, leafFlutterLibrary);
		if (result == PERMUTATION_KEY)
			continue;
		if (result == PERMUTATION_FAILED)
		{
            if (filter.variantDestination && filter.variant == GLSLV_MD3_INSTANCING) continue;
			ri.Error(ERR_FATAL, "Could not load generic shader!");
		}

		GLSL_InitUniforms(destination);

		qglUseProgram(destination->program);
		GLSL_SetUniformInt(destination, UNIFORM_DIFFUSEMAP, TB_DIFFUSEMAP);
		GLSL_SetUniformInt(destination, UNIFORM_LIGHTMAP,   TB_LIGHTMAP);
		GLSL_SetUniformInt(destination, UNIFORM_EMISSIVEMAP, TB_EMISSIVEMAP);
		GLSL_SetUniformInt(destination, UNIFORM_VOLUMETRICLIGHTMAP, 2);
		GLSL_SetUniformInt(destination, UNIFORM_SCREENDEPTHMAP, TB_SHADOWMAP);
		GLSL_SetFroxelLookupUnits(destination);
		qglUseProgram(0);

		GLSL_FinishGPUShader(destination);

		++numPrograms;
	}

	return numPrograms;
}

static int GLSL_LoadGPUProgramFogPass(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc,
	const GLSL_PermutationFilter& filter = GLSL_ALL_PERMUTATIONS )
{
	int numPrograms = 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	char name[64];
	size_t nameLen = strlen("fogpass\0");

	char extradefines[1200];
	const GPUProgramDesc *programDesc =
		LoadProgramSource("fogpass", allocator, fallback_fogpassProgram);
	const GPUShaderDesc *volumetricLibrary = LoadVolumetricLibrary(allocator);
	const GPUShaderDesc *leafFlutterLibrary = LoadLeafFlutterLibrary(allocator);
	for (int i = 0; i < FOGDEF_COUNT; i++)
	{
		if (!GLSL_IsValidPermutationForFog(i) || !filter.Want(tr.fogShader[i], i))
		{
			continue;
		}

		uint32_t attribs =
			(ATTR_POSITION | ATTR_NORMAL | ATTR_TEXCOORD0);
		Q_strncpyz(name, "fogpass\0", nameLen + 1);
		extradefines[0] = '\0';

		if (i & FOGDEF_USE_DEFORM_VERTEXES)
		{
			Q_strcat(name, sizeof(name), "_DEFORM");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_DEFORM_VERTEXES\n");
		}

#ifdef REND2_SP_MD3
		if (i & FOGDEF_USE_VERTEX_ANIMATION)
		{
			Q_strcat(name, sizeof(name), "_VA");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_VERTEX_ANIMATION\n");
			attribs |= ATTR_POSITION2 | ATTR_NORMAL2;
		}
#endif // REND2_SP
		if (i & FOGDEF_USE_SKELETAL_ANIMATION)
		{
			Q_strcat(name, sizeof(name), "_SK");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_SKELETAL_ANIMATION\n");
			attribs |= ATTR_BONE_INDEXES | ATTR_BONE_WEIGHTS;
		}
		// MD3 plant skin (glsl/plant_skin.glsl) in the bone weight slot
		if (!(i & FOGDEF_USE_SKELETAL_ANIMATION))
			attribs |= ATTR_BONE_WEIGHTS;

		if (i & FOGDEF_USE_FALLBACK_GLOBAL_FOG)
		{
			Q_strcat(name, sizeof(name), "_FALLBACK");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_FALLBACK_GLOBAL_FOG\n");
		}
		/*if (i & FOGDEF_USE_ALPHA_TEST)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_ALPHA_TEST\n");*/
		if (r_volumetricFog->integer)
		{
			Q_strcat(name, sizeof(name), "_VOLUMETRIC");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_VOLUMETRIC_FOG\n");
		}

		shaderProgram_t *destination = filter.Destination(&tr.fogShader[i]);
		const permutationResult_t result = GLSL_LoadPermutation(filter, builder, destination,
			name, attribs, NO_XFB_VARS, extradefines, *programDesc, volumetricLibrary, leafFlutterLibrary);
		if (result == PERMUTATION_KEY)
			continue;
		if (result == PERMUTATION_FAILED)
		{
			ri.Error(ERR_FATAL, "Could not load fogpass shader!");
		}

		GLSL_InitUniforms(destination);

		qglUseProgram(destination->program);
		//if (i & FOGDEF_USE_ALPHA_TEST)
		GLSL_SetUniformInt(destination, UNIFORM_DIFFUSEMAP, 0);
		GLSL_SetUniformInt(destination, UNIFORM_VOLUMETRICLIGHTMAP, 2);
		GLSL_SetFroxelLookupUnits(destination);

		qglUseProgram(0);

		GLSL_FinishGPUShader(destination);

		++numPrograms;
	}

	return numPrograms;
}

static int GLSL_LoadGPUProgramVelocityPass(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc,
	const GLSL_PermutationFilter& filter = GLSL_ALL_PERMUTATIONS)
{
	int numPrograms = 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	char name[64];
	size_t nameLen = strlen("velocity\0");

	char extradefines[1200];
	const GPUProgramDesc *programDesc =
		LoadProgramSource("velocity", allocator, fallback_velocityProgram);
	const GPUShaderDesc *leafFlutterLibrary = LoadLeafFlutterLibrary(allocator);
	for (int i = 0; i < VELOCITYDEF_COUNT; i++)
	{
		if (!GLSL_IsValidPermutationForFog(i) || !filter.Want(tr.velocityShader[i], i))
		{
			continue;
		}

		uint32_t attribs =
			(ATTR_POSITION | ATTR_NORMAL | ATTR_TEXCOORD0);
		Q_strncpyz(name, "velocity\0", nameLen + 1);
		extradefines[0] = '\0';

		if (i & VELOCITYDEF_USE_DEFORM_VERTEXES)
		{
			Q_strcat(name, sizeof(name), "_DEFORM");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_DEFORM_VERTEXES\n");
		}

		if (i & VELOCITYDEF_USE_TCGEN_AND_TCMOD)
		{
			Q_strcat(name, sizeof(name), "_TCGENMOD");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_TCGEN\n");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_TCMOD\n");
		}

		if (i & VELOCITYDEF_USE_RGBAGEN)
		{
			Q_strcat(name, sizeof(name), "_RGBGEN");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_RGBAGEN\n");
		}

#ifdef REND2_SP_MD3
		if (i & FOGDEF_USE_VERTEX_ANIMATION)
		{
			Q_strcat(name, sizeof(name), "_VA");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_VERTEX_ANIMATION\n");
			attribs |= ATTR_POSITION2 | ATTR_NORMAL2;
		}
#endif // REND2_SP
		if (i & VELOCITYDEF_USE_SKELETAL_ANIMATION)
		{
			Q_strcat(name, sizeof(name), "_SK");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_SKELETAL_ANIMATION\n");
			attribs |= ATTR_BONE_INDEXES | ATTR_BONE_WEIGHTS;
		}
		// MD3 plant skin (glsl/plant_skin.glsl) in the bone weight slot
		if (!(i & VELOCITYDEF_USE_SKELETAL_ANIMATION))
			attribs |= ATTR_BONE_WEIGHTS;

		if (i & VELOCITYDEF_USE_PARALLAXMAP)
		{
			Q_strcat(name, sizeof(name), "_NH");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_PARALLAXMAP\n");
			attribs |= ATTR_TANGENT;
		}

		if (i & VELOCITYDEF_DEPTH_ONLY)
		{
			Q_strcat(name, sizeof(name), "_DEPTH");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_DEPTH_ONLY\n");
		}

		shaderProgram_t *destination = filter.Destination(&tr.velocityShader[i]);
		const permutationResult_t result = GLSL_LoadPermutation(filter, builder, destination,
			name, attribs, NO_XFB_VARS, extradefines, *programDesc, nullptr, leafFlutterLibrary);
		if (result == PERMUTATION_KEY)
			continue;
		if (result == PERMUTATION_FAILED)
		{
			ri.Error(ERR_FATAL, "Could not load velocity shader!");
		}

		GLSL_InitUniforms(destination);

		qglUseProgram(destination->program);
		//if (i & FOGDEF_USE_ALPHA_TEST)
		GLSL_SetUniformInt(destination, UNIFORM_DIFFUSEMAP, TB_DIFFUSEMAP);
		GLSL_SetUniformInt(destination, UNIFORM_NORMALMAP, TB_NORMALMAP);
		qglUseProgram(0);

		GLSL_FinishGPUShader(destination);

		++numPrograms;
	}

	return numPrograms;
}

static int GLSL_LoadGPUProgramRefraction(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc,
	const GLSL_PermutationFilter& filter = GLSL_ALL_PERMUTATIONS)
{
	int numPrograms = 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	char name[64];
	size_t nameLen = strlen("refraction\0");

	char extradefines[1200];
	const GPUProgramDesc *programDesc =
		LoadProgramSource("refraction", allocator, fallback_refractionProgram);
	const GPUShaderDesc *outputTransform = LoadOutputTransformLibrary(allocator);
	for (int i = 0; i < REFRACTIONDEF_COUNT; i++)
	{
		if (!filter.Want(tr.refractionShader[i], i))
			continue;

		uint32_t attribs = ATTR_POSITION | ATTR_TEXCOORD0 | ATTR_NORMAL | ATTR_COLOR;
		Q_strncpyz(name, "refraction\0", nameLen + 1);
		extradefines[0] = '\0';

		if (i & REFRACTIONDEF_USE_DEFORM_VERTEXES)
		{
			Q_strcat(name, sizeof(name), "_DEFORM");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_DEFORM_VERTEXES\n");
		}

		if (i & REFRACTIONDEF_USE_TCGEN_AND_TCMOD)
		{
			Q_strcat(name, sizeof(name), "_TCGENMOD");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_TCGEN\n");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_TCMOD\n");
		}

		if (i & REFRACTIONDEF_USE_RGBAGEN)
		{
			Q_strcat(name, sizeof(name), "_RGBGEN");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_RGBAGEN\n");
		}
#ifdef REND2_SP_MD3
		if (i & REFRACTIONDEF_USE_VERTEX_ANIMATION)
		{
			Q_strcat(name, sizeof(name), "_VA");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_VERTEX_ANIMATION\n");
			attribs |= ATTR_POSITION2 | ATTR_NORMAL2;
		}
#endif // REND2_SP
		if (i & REFRACTIONDEF_USE_SKELETAL_ANIMATION)
		{
			Q_strcat(name, sizeof(name), "_SK");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_SKELETAL_ANIMATION\n");
			attribs |= ATTR_BONE_INDEXES | ATTR_BONE_WEIGHTS;
		}

		/*if (i & REFRACTIONDEF_USE_ALPHA_TEST)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_ALPHA_TEST\n");*/

		if (i & REFRACTIONDEF_USE_SRGB_TRANSFORM)
		{
			Q_strcat(name, sizeof(name), "_SRGB");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_LINEAR_LIGHT\n");
		}

		shaderProgram_t *destination = filter.Destination(&tr.refractionShader[i]);
		const permutationResult_t result = GLSL_LoadPermutation(filter, builder, destination,
			name, attribs, NO_XFB_VARS, extradefines, *programDesc, outputTransform);
		if (result == PERMUTATION_KEY)
			continue;
		if (result == PERMUTATION_FAILED)
		{
			ri.Error(ERR_FATAL, "Could not load refraction shader!");
		}

		GLSL_InitUniforms(destination);

		qglUseProgram(destination->program);
		GLSL_SetUniformInt(destination, UNIFORM_TEXTUREMAP, TB_COLORMAP);
		GLSL_SetUniformInt(destination, UNIFORM_LEVELSMAP, TB_LEVELSMAP);
		GLSL_SetUniformInt(destination, UNIFORM_SCREENDEPTHMAP, TB_SHADOWMAP);
		GLSL_SetUniformInt(destination, UNIFORM_COLORGRADINGLUT, TB_COLORGRADINGLUT);
		GLSL_SetUniformInt(destination, UNIFORM_BLOOMMAP, TB_SPECULARMAP);
		qglUseProgram(0);

		GLSL_FinishGPUShader(destination);

		++numPrograms;
	}

	return numPrograms;
}

// Modern water surface (glsl/watersurface.glsl, tr_watersurface.cpp), only
// with the latched r_waterSurface. The fragment shader gets the froxel lookup
// (volumetric_common.glsl, the medium behind the surface) and the SSR ray
// march (ssr_common.glsl, its reflections) when those exist.
static int GLSL_LoadGPUProgramWaterSurface(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc)
{
	if (!R_WaterSurfaceResourcesEnabled())
		return 0;

	int numPrograms = 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	const GPUProgramDesc *programDesc =
		LoadProgramSource("watersurface", allocator, fallback_watersurfaceProgram);
	const GPUShaderDesc *vertexLibrary = LoadWaterSurfaceCommonLibrary(allocator, GPUSHADER_VERTEX);
	const GPUShaderDesc *waterAndVolumeLibrary = GLSL_CombineLibraries(allocator,
		LoadWaterSurfaceCommonLibrary(allocator, GPUSHADER_FRAGMENT), LoadVolumetricLibrary(allocator));
	const GPUShaderDesc *library = GLSL_CombineLibraries(allocator,
		waterAndVolumeLibrary, LoadPBRCommonLibrary(allocator));
	if (r_waterSnellOptics->integer >= 2)
	{
		const GPUProgramDesc *atmosphereDesc =
			LoadProgramSource("atmosphere_common", allocator, fallback_atmosphere_commonProgram);
		for (size_t atmosphereStage = 0; atmosphereStage < atmosphereDesc->numShaders; ++atmosphereStage)
			if (atmosphereDesc->shaders[atmosphereStage].type == GPUSHADER_FRAGMENT)
				library = GLSL_CombineLibraries(allocator, library, &atmosphereDesc->shaders[atmosphereStage]);
	}
	if (R_SSRResourcesEnabled())
	{
		const GPUProgramDesc *commonDesc =
			LoadProgramSource("ssr_common", allocator, fallback_ssr_commonProgram);
		for ( size_t i = 0; i < commonDesc->numShaders; ++i )
		{
			if ( commonDesc->shaders[i].type == GPUSHADER_FRAGMENT )
				library = GLSL_CombineLibraries(allocator, library, &commonDesc->shaders[i]);
		}
	}

	// once: the scratch allocator does not hold a combined copy per permutation
	const GPUShaderDesc *vertexStage = nullptr;
	const GPUShaderDesc *fragmentStage = nullptr;
	const GPUShaderDesc *controlStage = nullptr;
	for (size_t stage = 0; stage < programDesc->numShaders; ++stage)
	{
		const GPUShaderDesc& desc = programDesc->shaders[stage];
		if (desc.type == GPUSHADER_VERTEX)
			vertexStage = GLSL_CombineLibraries(allocator, vertexLibrary, &desc);
		else if (desc.type == GPUSHADER_FRAGMENT)
			fragmentStage = &desc;
		else if (desc.type == GPUSHADER_TESS_CONTROL)
			controlStage = &desc;
	}

	for (int i = 0; i < WATERDEF_COUNT; i++)
	{
		const uint32_t attribs = ATTR_POSITION | ATTR_TEXCOORD0 | ATTR_TEXCOORD1 | ATTR_TEXCOORD2 | ATTR_NORMAL;
		char name[64];
		char extradefines[4096];
		Q_strncpyz(name, "watersurface", sizeof(name));
		Com_sprintf(extradefines, sizeof(extradefines),
			"#define WATER_UNIFORM_VEC4S %d\n"
			"#define WATER_U_SURFACE %d\n#define WATER_U_OPTICS %d\n#define WATER_U_EXTINCTION %d\n#define WATER_U_SCATTER %d\n"
			"#define WATER_U_PROJECTION %d\n#define WATER_U_FRAME %d\n#define WATER_U_DEBUG %d\n"
			"#define WATER_U_VIEW_RIGHT %d\n#define WATER_U_VIEW_UP %d\n#define WATER_U_ENVIRONMENT %d\n"
			"#define WATER_U_DETAIL %d\n#define WATER_U_DRIFT %d\n#define WATER_U_VIEWPORT %d\n"
			"#define WATER_U_WAVE_CONTROL %d\n#define WATER_U_WAVE_QUALITY %d\n#define WATER_U_BODY_WAVES %d\n"
			"#define WATER_U_BODY_BOUNDS %d\n#define WATER_U_BODY_FLOW_DEPTH %d\n#define WATER_U_WAVE_DEBUG %d\n#define WATER_U_GEOMETRY_FOAM %d\n"
			"#define WATER_U_TARGET_TERMS %d\n#define WATER_U_FLOW %d\n"
			"#define WATER_U_BODY_MAPPING %d\n#define WATER_U_SHORELINE %d\n"
			"#define WATER_U_INTERSECTION_FOAM %d\n#define WATER_U_FOAM %d\n#define WATER_U_WHITEWATER %d\n"
			"#define WATER_U_WATERFALL %d\n#define WATER_U_OLD_TERMS %d\n"
			"#define WATER_U_WIND %d\n#define WATER_U_GEOMETRY %d\n"
			"#define WATER_U_TARGET_OMEGA %d\n#define WATER_U_OLD_OMEGA %d\n",
			WATER_UNIFORM_VEC4S, WATER_U_SURFACE, WATER_U_OPTICS, WATER_U_EXTINCTION,
			WATER_U_SCATTER, WATER_U_PROJECTION, WATER_U_FRAME, WATER_U_DEBUG,
			WATER_U_VIEW_RIGHT, WATER_U_VIEW_UP, WATER_U_ENVIRONMENT, WATER_U_DETAIL,
			WATER_U_DRIFT, WATER_U_VIEWPORT, WATER_U_WAVE_CONTROL, WATER_U_WAVE_QUALITY,
			WATER_U_BODY_WAVES, WATER_U_BODY_BOUNDS, WATER_U_BODY_FLOW_DEPTH,
			WATER_U_WAVE_DEBUG, WATER_U_GEOMETRY_FOAM, WATER_U_TARGET_TERMS, WATER_U_FLOW,
			WATER_U_BODY_MAPPING, WATER_U_SHORELINE, WATER_U_INTERSECTION_FOAM,
			WATER_U_FOAM, WATER_U_WHITEWATER, WATER_U_WATERFALL,
			WATER_U_OLD_TERMS, WATER_U_WIND, WATER_U_GEOMETRY,
			WATER_U_TARGET_OMEGA, WATER_U_OLD_OMEGA);
		if (r_waterSSRWaveReprojection && r_waterSSRWaveReprojection->integer)
			Q_strcat(extradefines, sizeof(extradefines), va(
				"#define WATER_MOTION_VEC4S %d\n"
				"#define WATER_MOTION_FRAME %d\n#define WATER_MOTION_WAVE_CONTROL %d\n#define WATER_MOTION_WAVE_QUALITY %d\n"
				"#define WATER_MOTION_BODY_WAVES %d\n#define WATER_MOTION_FLOW %d\n#define WATER_MOTION_FLOW_DETAIL %d\n"
				"#define WATER_MOTION_BODY_MAPPING %d\n#define WATER_MOTION_INTERACTION %d\n#define WATER_MOTION_INTERACTION_RECT %d\n"
				"#define WATER_MOTION_SHORE %d\n#define WATER_MOTION_WATERFALL %d\n"
				"#define WATER_MOTION_TARGET_TERMS %d\n#define WATER_MOTION_OLD_TERMS %d\n#define WATER_MOTION_WIND_GEOMETRY %d\n"
				"#define WATER_MOTION_TARGET_OMEGA %d\n#define WATER_MOTION_OLD_OMEGA %d\n#define WATER_MOTION_FLOW_IMPACT %d\n",
				WATER_MOTION_VEC4S, WATER_MOTION_FRAME, WATER_MOTION_WAVE_CONTROL, WATER_MOTION_WAVE_QUALITY,
				WATER_MOTION_BODY_WAVES, WATER_MOTION_FLOW, WATER_MOTION_FLOW_DETAIL,
				WATER_MOTION_BODY_MAPPING, WATER_MOTION_INTERACTION, WATER_MOTION_INTERACTION_RECT,
				WATER_MOTION_SHORE, WATER_MOTION_WATERFALL, WATER_MOTION_TARGET_TERMS,
				WATER_MOTION_OLD_TERMS, WATER_MOTION_WIND_GEOMETRY, WATER_MOTION_TARGET_OMEGA,
				WATER_MOTION_OLD_OMEGA, WATER_MOTION_FLOW_IMPACT));
		if (R_SSRResourcesEnabled() && !R_SSROpaqueResourcesEnabled())
            Q_strcat(extradefines, sizeof(extradefines), "#define USE_SSR\n");
		// r_ssrReflectedFog: the main program resolves the fogged reflection of
		// the prepass (it only corrects the liquid path under the surface)
		if (R_WaterSSRReflectedFog())
			Q_strcat(extradefines, sizeof(extradefines), "#define WATER_SSR_FOGGED\n");
		if (i & WATERDEF_USE_HIZ)
		{
			// the Hi-Z walk only exists with the SSR inputs
			if (!R_SSRResourcesEnabled())
				continue;
			Q_strcat(name, sizeof(name), "_HIZ");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_HIZ\n");
		}
		// the reflection prepass with the shading compiled out: the half
		// resolution trace does not pay for the registers of the main pass
		if (i & WATERDEF_REFLECTION_PASS)
		{
			if (!R_SSRResourcesEnabled())
				continue;
			Q_strcat(name, sizeof(name), "_REFL");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_WATER_REFLECTION_PASS\n");
			// r_ssrReflectedFog: the hit radiance of the trace (SSRHitRadiance)
			// marches the froxel fog of the reflected ray, as the opaque SSR.
			// Only here: the main program's trace is dead code at run time (the
			// prepass always runs), its registers cost Intel 1-2.5 ms.
			if (R_WaterSSRReflectedFog())
				Q_strcat(extradefines, sizeof(extradefines), "#define SSR_REFLECTED_FOG\n");
		}
		if (i & WATERDEF_USE_DEFORM_VERTEXES)
		{
			Q_strcat(name, sizeof(name), "_DEFORM");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_DEFORM_VERTEXES\n");
		}
		if (r_waterSSRWaveReprojection && r_waterSSRWaveReprojection->integer)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_WATER_MOTION_REPROJECTION\n");
		// a permutation, not a uniform branch: r_waterSnell 0 runs the prompt-1
		// program unchanged (bit identical) and the cvar still toggles live
		if (i & WATERDEF_USE_SNELL)
		{
			Q_strcat(name, sizeof(name), "_SNELL");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_WATER_SNELL\n");
		}
		if (r_waterSnellOptics->integer >= 2)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_WATER_ATMOSPHERE\n");
		// r_waterTessellation: the render mesh as patches. The vertex block is
		// also the evaluation stage, every stage gets #version 430.
		const bool tessellation = (i & WATERDEF_USE_TESSELLATION) != 0;
		if (tessellation)
		{
			if (!R_WaterTessellationAvailable())
				continue;
			Q_strcat(name, sizeof(name), "_TESS");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_WATER_TESSELLATION\n");
		}

		shaderProgram_t *sp = &tr.waterSurfaceShader[i];
		GLint fragmentUnits = 0;
		qglGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &fragmentUnits);
		if (fragmentUnits > TB_WATER_LIGHTMAP)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_WATER_BAKED_LIGHTMAP\n");
		if (!vertexStage || !fragmentStage || (tessellation && !controlStage))
			ri.Error(ERR_FATAL, "Could not load watersurface shader!");
		builder.Start(name, attribs, NO_XFB_VARS);
		builder.SetModernVersion(tessellation);
		bool added = builder.AddShader(*vertexStage, extradefines, nullptr) &&
			builder.AddShader(*fragmentStage, extradefines, library);
		if (tessellation && added)
		{
			char evaluationDefines[4096 + 64];
			Com_sprintf(evaluationDefines, sizeof(evaluationDefines), "%s#define WATER_TESS_EVALUATION\n", extradefines);
			GPUShaderDesc evaluationStage = *vertexStage;
			evaluationStage.type = GPUSHADER_TESS_EVALUATION;
			added = builder.AddShader(*controlStage, extradefines, nullptr) &&
				builder.AddShader(evaluationStage, evaluationDefines, nullptr);
		}
		if (!added || !builder.Build(sp))
		{
			ri.Error(ERR_FATAL, "Could not load watersurface shader!");
		}

		GLSL_InitUniforms(sp);

		qglUseProgram(sp->program);
		GLSL_SetUniformInt(sp, UNIFORM_WATERSCENEMAP, 0);
		GLSL_SetUniformInt(sp, UNIFORM_WATERDEPTHMAP, 1);
		GLSL_SetUniformInt(sp, UNIFORM_WATERNORMALMAP, 2);
		if (fragmentUnits > TB_WATER_LIGHTMAP)
			GLSL_SetUniformInt(sp, UNIFORM_LIGHTMAP, TB_WATER_LIGHTMAP);
		GLSL_SetUniformInt(sp, UNIFORM_WATERINTERACTIONMAP, 19);
		// Water foam already occupies 18; 24 is free in this program and matches
		// the renderer's existing extended water/atmosphere sampler layout.
		GLSL_SetUniformInt(sp, UNIFORM_WATERPREVINTERACTIONMAP, 24);
		// units 16/17 are free in the water program (entity grid units are lightall only)
		GLSL_SetUniformInt(sp, UNIFORM_WATERFOAMPATTERNMAP, 16);
		GLSL_SetUniformInt(sp, UNIFORM_WATERFALLCUBEMAP, TB_WATERFALL_CUBEMAP);
		GLSL_SetUniformInt(sp, UNIFORM_WATERFLOWFIELDMAP, 17);
		GLSL_SetUniformInt(sp, UNIFORM_WATERRAINMAP, TB_WATERRAIN);
		GLSL_SetUniformInt(sp, UNIFORM_WATERGLOWMAP, 9);
		GLSL_SetUniformInt(sp, UNIFORM_SSRHISTORYMAP, 12);
		GLSL_SetUniformInt(sp, UNIFORM_SSRHISTORYGEOMMAP, 14);
		GLSL_SetUniformInt(sp, UNIFORM_SSRPREVHITMAP, 15);
		GLSL_SetUniformInt(sp, UNIFORM_ENVBRDFMAP, 3);
		GLSL_SetUniformInt(sp, UNIFORM_ATMOSPHERETRANSMITTANCEMAP, 21);
		GLSL_SetUniformInt(sp, UNIFORM_ATMOSPHEREMULTISCATTERMAP, 22);
		GLSL_SetUniformInt(sp, UNIFORM_ATMOSPHERESKYVIEWMAP, 23);
		GLSL_SetUniformInt(sp, UNIFORM_CUBEMAP, 4);
		GLSL_SetUniformInt(sp, UNIFORM_SHADOWMAP, TB_SHADOWMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SSRHIZMAP, 10);
		GLSL_SetUniformInt(sp, UNIFORM_SSRSCENEMAP, 11);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELSOURCE, TB_WATER_FROXELSOURCE);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELDYNAMIC, TB_WATER_FROXELDYNAMIC);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELEXTINCTION, TB_WATER_FROXELEXTINCTION);
		GLSL_SetFroxelLookupUnits(sp);
		qglUseProgram(0);

		GLSL_FinishGPUShader(sp);

		++numPrograms;
	}

	return numPrograms;
}

// Silhouette POM (tr_pom_silhouette.cpp, r_pomSilhouette 1 at load): the
// fragment functions of glsl/pom_silhouette.glsl
static const GPUShaderDesc *LoadPomSilhouetteLibrary( Allocator& allocator )
{
	const GPUProgramDesc *programDesc =
		LoadProgramSource("pom_silhouette", allocator, fallback_pom_silhouetteProgram);
	for ( size_t i = 0; i < programDesc->numShaders; ++i )
	{
		if ( programDesc->shaders[i].type == GPUSHADER_FRAGMENT )
		{
			return &programDesc->shaders[i];
		}
	}

	ri.Error(ERR_FATAL, "Could not load pom_silhouette shader library!");
	return nullptr;
}

// Two libraries of one stage in one (a program takes one): b follows a with its
// own line numbers, errors in b are reported as source string 2
static const GPUShaderDesc *GLSL_CombineLibraries(
	Allocator& allocator, const GPUShaderDesc *a, const GPUShaderDesc *b )
{
	if ( !a )
		return b;
	if ( !b )
		return a;

	const char *lineDirective = va("\n#line %d 2\n", b->firstLineNumber - 1);
	const size_t size = strlen(a->source) + strlen(lineDirective) + strlen(b->source) + 1;
	char *source = ojkAllocArray<char>(allocator, size);
	GPUShaderDesc *combined = ojkAlloc<GPUShaderDesc>(allocator);
	if ( !source || !combined )
	{
		ri.Error(ERR_DROP, "GLSL_CombineLibraries: shader scratch memory exhausted");
		return nullptr;
	}
	Q_strncpyz(source, a->source, size);
	Q_strcat(source, size, lineDirective);
	Q_strcat(source, size, b->source);

	combined->type = a->type;
	combined->source = source;
	combined->firstLineNumber = a->firstLineNumber;
	return combined;
}

static bool GLSL_PomSilhouetteEnabled( void )
{
	if ( !R_PomSilhouetteRequested() || !r_normalMapping->integer )
		return false;

	GLint maxFragmentSamplers = 0;
	qglGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &maxFragmentSamplers);
	if ( maxFragmentSamplers <= TB_POM_GROUPS )
	{
		static bool warned = false;
		if ( !warned )
			ri.Printf(PRINT_WARNING, "r_pomSilhouette: %d fragment texture units, %d needed, disabled\n",
				maxFragmentSamplers, TB_POM_GROUPS + 1);
		warned = true;
		return false;
	}
	return true;
}

static const char *GLSL_PomSilhouetteDefines(void)
{
	return R_ReliefMapping() == RELIEF_ADAPTIVE ?
		"#define USE_SILHOUETTE_POM\n#define USE_ADAPTIVE_DISPLACEMENT\n" :
		"#define USE_SILHOUETTE_POM\n";
}

// POMSDEF_* index of the silhouette variant of lightall permutation i, -1 if
// the permutation has none (world surfaces only, see R_PomSilhouetteShaderReason)
static int GLSL_PomSilhouetteLightallIndex( int i )
{
	const int lightType = i & LIGHTDEF_LIGHTTYPE_MASK;
	if ( !(i & LIGHTDEF_USE_PARALLAXMAP) ||
		(lightType != LIGHTDEF_USE_LIGHTMAP && lightType != LIGHTDEF_USE_LIGHT_VERTEX) ||
		(i & (LIGHTDEF_USE_TCGEN_AND_TCMOD | LIGHTDEF_USE_SKELETAL_ANIMATION)) )
		return -1;
#ifdef REND2_SP_MD3
	if ( i & LIGHTDEF_USE_VERTEX_ANIMATION )
		return -1;
#endif
	int index = 0;
	if ( lightType == LIGHTDEF_USE_LIGHT_VERTEX )
		index |= POMSDEF_LIGHT_VERTEX;
	if ( i & LIGHTDEF_USE_SPEC_GLOSS )
		index |= POMSDEF_SPEC_GLOSS;
	if ( i & LIGHTDEF_USE_CLOTH_BRDF )
		index |= POMSDEF_CLOTH_BRDF;
	return index;
}

static void GLSL_SetPomSilhouetteUnits( shaderProgram_t *program )
{
	GLSL_SetUniformInt(program, UNIFORM_NORMALMAP, TB_NORMALMAP);
	GLSL_SetUniformInt(program, UNIFORM_POMGROUPS, TB_POM_GROUPS);
}

/*
Lightall debug views (USE_LIGHTALL_DEBUG): r_shadowDebug, r_pbrEnergyDebug,
r_materialModelDebug, r_specularAADebug, r_spotLightCookieDebug and the flat
material colors (r_autoPBRDebug and co.) are runtime cheat cvars, so their exits
used to be compiled into every lightall permutation. On the Intel UHD
(27.20.100.8280) those exits alone cost the big permutations nearly 2x per
fragment with every view off, as register pressure, not work
(docs/rend2-gl43-review.md, "lightall per-fragment cost on Intel"). They
are compiled only while one of the cvars is set; GLSL_UpdateLightallDebug
rebuilds the loaded lightall programs when that changes.
*/
static bool s_lightallDebug;	// USE_LIGHTALL_DEBUG of every loaded lightall program

static bool GLSL_LightallDebugWanted( void )
{
	const cvar_t *const views[] = {
		r_shadowDebug, r_pbrEnergyDebug, r_lightSceneModelDebug, r_materialModelDebug, r_specularAADebug,
		r_spotLightCookieDebug, r_autoPBRDebug, r_autoFoliageDebug, r_leafFlutterDebug,
		r_emissiveDebug, r_skinSSSDebug,
		R_SurfaceMaterialDebugActive() ? r_materialClassificationDebug : nullptr,
	};
	for ( const cvar_t *view : views )
	{
		if ( view && view->integer )
			return true;
	}
	// r_volumetricFogDebug 69 colors the draws the liquid medium does not fog
	return r_volumetricFogDebug && r_volumetricFogDebug->integer == 69;
}

static int GLSL_LoadGPUProgramLightAll(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc,
	const GLSL_PermutationFilter& filter = GLSL_ALL_PERMUTATIONS )
{
	int numPrograms = 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	char name[64];
	size_t nameLen = strlen("lightall\0");

	char extradefines[1600];
	const GPUProgramDesc *programDesc =
		LoadProgramSource("lightall", allocator, fallback_lightallProgram);
	const GPUShaderDesc *pomLibrary = nullptr;
 const GPUProgramDesc *ssdmGeometry=R_SSDMResourcesEnabled() ?
  LoadProgramSource("ssdm_geometry",allocator,fallback_ssdm_geometryProgram) : nullptr;
	const GPUShaderDesc *leafFlutterLibrary = LoadLeafFlutterLibrary(allocator);
	// Underwater direct light (r_volumetricWaterSurfaces, latched). Sun, local
	// point/spot and directional baked-light permutations share one liquid
	// library and the exact same resolved water-surface evaluator.
	const GPUShaderDesc *liquidLibrary = R_LiquidSurfacesEnabled() ? LoadLiquidLibrary(allocator) : nullptr;
	const GPUShaderDesc *pbrLibrary = GLSL_CombineLibraries(allocator,
		LoadPBRCommonLibrary(allocator), LoadFoliageTransmissionLibrary(allocator));
	// combined once on first use: a copy per permutation runs the scratch
	// allocator out (GLSL_LazyCollectKeys walks every permutation)
	const GPUShaderDesc *pbrLiquidLibrary = nullptr;
	const GPUShaderDesc *pomPbrLibrary = nullptr;
	const GPUShaderDesc *pomPbrLiquidLibrary = nullptr;
	const bool useFastLight =
		(!r_characterLighting->integer && !r_normalMapping->integer && !r_specularMapping->integer &&
		 !((r_ltcSaberRange->integer || r_ltcSaberGrid->value > 0.0f) && r_ltcAreaLights->integer));
	GLint maxFragmentSamplers = 0;
	qglGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &maxFragmentSamplers);
	tr.roomShader = R_RoomProbeSupported();
	const bool useEntityGpuGrid =
		(r_entityLightGrid->integer == 2 || r_entityLightGridDebug->integer != 0) &&
		maxFragmentSamplers > TB_ENTITYGRID_DIRECTION;
	const bool useEntityGrid = r_entityLightGrid->integer == 1 || useEntityGpuGrid;
	const bool useBevelNormals = R_BevelEnabled();
	const bool useSkyDiffuse = R_SkyDiffuseSupported();
	const bool reflectedCaustics = liquidLibrary && R_WaterReflectionCausticsEnabled();
	const bool smokeShadows = R_SmokeShadowsEnabled();
	const bool smokeSunShadows = R_SmokeSunShadowsEnabled();
	for ( int i = 0; i < LIGHTDEF_COUNT; i++ )
	{
		int lightType = i & LIGHTDEF_LIGHTTYPE_MASK;

		// skip impossible combos
		if (!GLSL_IsValidPermutationForLight (lightType, i) || !filter.Want(tr.lightallShader[i], i))
			continue;

		uint32_t attribs = ATTR_POSITION | ATTR_TEXCOORD0 | ATTR_COLOR | ATTR_NORMAL;

		Q_strncpyz(name, "lightall\0", nameLen + 1);
		extradefines[0] = '\0';
		if (R_HasModernFeatures(MODERN_VS_LAYER))
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_VS_LAYER\n");
		if (useSkyDiffuse && lightType && filter.variant != GLSLV_MD3_INSTANCING)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_SKY_DIFFUSE\n");

		const bool ssdmModel = filter.variantDestination && filter.variant == GLSLV_SSDM_MODEL;
		const bool useSSDM = R_SSDMResourcesEnabled() && !useFastLight && !(i & LIGHTDEF_USE_PARALLAXMAP) &&
			(lightType == LIGHTDEF_USE_LIGHTMAP || lightType == LIGHTDEF_USE_LIGHT_VERTEX || ssdmModel);
		if (useSSDM)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_SSDM\n");
		if (ssdmModel)
			Q_strcat(name, sizeof(name), "_SSDM");

		if (r_hdr->integer && !glRefConfig.floatLightmap)
			Q_strcat(extradefines, sizeof(extradefines), "#define RGBM_LIGHTMAP\n");

		// r_forwardPlusDebug views (latched): only compiled when asked for
		if (r_forwardPlusDebug->integer)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_FPLUS_DEBUG\n");
		if (s_lightallDebug)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_LIGHTALL_DEBUG\n");
		if (r_pbrDecals->integer && lightType && !useFastLight)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_PBR_DECALS\n");

		// Normal-variance specular AA is a latched toggle. With it off the
		// derivative/mip-variance path and its uniform are absent.
		if (r_specularAA->integer)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_SPECULAR_AA\n");

		// LTC area lights (latched, tr_arealights.cpp): the rectangle
		// integration is only compiled in when enabled, off costs nothing
		if (r_ltcAreaLights->integer && maxFragmentSamplers > TB_LTC_AMPLITUDE)
		{
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_LTC\n");
			if (maxFragmentSamplers > TB_LTC_SHADOW)
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_LTC_SHADOWS\n");
			if (maxFragmentSamplers > TB_LTC_SABER_SCREEN && !R_RtShadowsLightsEnabled())
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_LTC_SABER_SCREEN\n");
			if (r_ltcDebug->integer)
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_LTC_DEBUG\n");
		}

		// POM self shadow rays and debug views (latched, tr_pom.cpp): only in
		// the parallax permutations, compiled only when asked for
		if (i & LIGHTDEF_USE_PARALLAXMAP)
		{
			if (r_pomSelfShadow->integer)
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_POM_SELFSHADOW\n");
			if (r_pomDebug->integer)
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_POM_DEBUG\n");
		}

		if (lightType)
		{
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_LIGHT\n");
			if (tr.detailTextureArray)
			{
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_DETAIL_TEXTURE\n");
				if (r_detailTextureMicro->value > 0.0f)
					Q_strcat(extradefines, sizeof(extradefines), "#define USE_DETAIL_TEXTURE_MICRO\n");
			}
			if (liquidLibrary)
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_LIQUIDS\n");
			if (liquidLibrary && (r_waterCausticsLightMask->integer & 2))
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_LIQUID_LOCAL\n");
			if (reflectedCaustics && lightType == LIGHTDEF_USE_LIGHTMAP)
				Q_strcat(extradefines, sizeof(extradefines), va(
					"#define USE_WATER_REFLECTION_CAUSTICS\n#define MAX_GPU_WATER_REFLECTORS %d\n#define WATER_REFLECTION_REACH %.1f\n", MAX_GPU_WATER_REFLECTORS, WATER_REFLECTION_REACH));
			if (liquidLibrary && (r_waterCausticsLightMask->integer & 4))
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_LIQUID_BAKED\n");

			if (useFastLight && !(lightType == LIGHTDEF_USE_LIGHT_VECTOR && useEntityGrid))
			{
				Q_strcat(name, sizeof(name), "_FAST");
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_FAST_LIGHT\n");
			}
			if (r_dlightMode->integer >= 2)
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_DSHADOWS\n");
			if (smokeShadows)
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_SMOKE_SHADOWS\n");
			if (smokeSunShadows)
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_SMOKE_SUN_SHADOWS\n");
			if (smokeShadows || smokeSunShadows)
				Q_strcat(extradefines, sizeof(extradefines), va(
					"#define SMOKE_SHADOW_LAYERS %d\n", SMOKE_SHADOW_LAYERS));

			switch (lightType)
			{
				case LIGHTDEF_USE_LIGHTMAP:
				{
					Q_strcat(name, sizeof(name), "_LMAP");
					Q_strcat(extradefines, sizeof(extradefines), "#define USE_LIGHTMAP\n");
					if (r_emitterLightProbes->integer)
						Q_strcat(extradefines, sizeof(extradefines), "#define USE_EMITTER_PROBES\n");
					if (useBevelNormals)
						Q_strcat(extradefines, sizeof(extradefines), "#define USE_BEVEL_NORMALS\n");

					if (r_deluxeMapping->integer && !useFastLight)
						Q_strcat(extradefines, sizeof(extradefines), "#define USE_DELUXEMAP\n");

					attribs |= ATTR_TEXCOORD1 | ATTR_LIGHTDIRECTION;
					break;
				}

				case LIGHTDEF_USE_LIGHT_VECTOR:
				{
					Q_strcat(name, sizeof(name), "_GRID");
					Q_strcat(extradefines, sizeof(extradefines), "#define USE_LIGHT_VECTOR\n");
					if (r_modelSpecularFit->integer)
						Q_strcat(extradefines, sizeof(extradefines), "#define MODEL_SPECULAR_FIT\n");
					if (r_ltcSaberGrid->value > 0.0f && r_ltcAreaLights->integer)
						Q_strcat(extradefines, sizeof(extradefines), "#define USE_SABER_GRID\n");
					if (r_emitterLightProbes->integer || r_characterLighting->integer)
						Q_strcat(extradefines, sizeof(extradefines), "#define USE_EMITTER_PROBES\n");
					if (r_characterLighting->integer)
						Q_strcat(extradefines, sizeof(extradefines), va("#define CHARACTER_SOURCES %d\n", r_characterLightSources->integer));
					if (R_SceneGridRequested() && r_lightSceneObjectDirect->integer && !r_emitterLightProbes->integer && !r_characterLighting->integer)
					{
						Q_strcat(extradefines, sizeof(extradefines), "#define USE_OBJECT_DIRECT\n");
						if (r_dlightMode->integer >= 2 && r_lightSceneObjectSpotPair->integer && glRefConfig.maxUniformBufferBindings > 16)
							Q_strcat(extradefines, sizeof(extradefines), "#define USE_OBJECT_SPOT_PAIR\n");
						if (r_lightSceneObjectSunProjection->integer && r_sunShadowMode->integer == 1)
						Q_strcat(extradefines, sizeof(extradefines), r_sunlightMode->integer ?
							"#define OBJECT_SHARED_PROJECTION\n" : "#define OBJECT_DISK_PROJECTION\n");
					if (r_lightSceneObjectSunDisk->integer)
							Q_strcat(extradefines, sizeof(extradefines), "#define OBJECT_SUN_DISK\n");
						if (r_lightSceneObjectShadowStabilize->integer)
							Q_strcat(extradefines, sizeof(extradefines), "#define OBJECT_STABLE\n");
						if (tr.objectSpotDepth.texnum || (r_lightSceneObjectSpotPCSS->integer == 1 && r_dlightMode->integer == 2))
							Q_strcat(extradefines, sizeof(extradefines), va("#define OBJECT_SPOT_PCSS %d\n",
								r_lightSceneObjectSpotPCSS->integer));
					}
					if (r_lightReconEntities->integer || R_SceneGridRequested())
						Q_strcat(extradefines, sizeof(extradefines), "#define USE_RECON_ENTITY_IRRADIANCE\n");
					Q_strcat(extradefines, sizeof(extradefines), va("#define ENTITY_GRID_LDR_RANGE %d.0\n", MAXLIGHTMAPS));
					if (useEntityGrid)
						Q_strcat(extradefines, sizeof(extradefines), "#define USE_ENTITY_GRID\n");
					if (useEntityGpuGrid)
						Q_strcat(extradefines, sizeof(extradefines), "#define USE_ENTITY_GPU_GRID\n");
					// r_entityLightProbes: the three volumes are L1 probes (R_BuildEntityLightProbes)
					if (useEntityGpuGrid && R_EntityLightProbesWanted())
						Q_strcat(extradefines, sizeof(extradefines), "#define USE_ENTITY_GRID_L1\n");
					break;
				}

				case LIGHTDEF_USE_LIGHT_VERTEX:
				{
					Q_strcat(name, sizeof(name), "_VERT");
					Q_strcat(extradefines, sizeof(extradefines), "#define USE_LIGHT_VERTEX\n");
					attribs |= ATTR_LIGHTDIRECTION;
					break;
				}

				default:
					break;
			}

			if (r_normalMapping->integer)
			{
				Q_strcat(name, sizeof(name), "_N");
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_NORMALMAP\n");

				if (i & LIGHTDEF_USE_PARALLAXMAP)
				{
					Q_strcat(name, sizeof(name), "H");
					Q_strcat(extradefines, sizeof(extradefines), "#define USE_PARALLAXMAP\n");
				}
				attribs |= ATTR_TANGENT;
			}

			if (r_specularMapping->integer)
			{
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_SPECULARMAP\n");
				if (i & LIGHTDEF_USE_SPEC_GLOSS)
				{
					Q_strcat(name, sizeof(name), "_SG");
					Q_strcat(extradefines, sizeof(extradefines), "#define USE_SPECGLOSS\n");
				}
				else
				{
					Q_strcat(name, sizeof(name), "_MR");
				}
			}

			if (r_cubeMapping->integer)
			{
				Q_strcat(name, sizeof(name), "_ENV");
				if (tr.roomShader)
				{
					Q_strcat(extradefines, sizeof(extradefines), "#define USE_ROOM_CUBE\n");
				}
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_CUBEMAP\n");
			}
			if (r_diffuseIBL->integer)
			{
				Q_strcat(name, sizeof(name), "_DIBL");
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_DIFFUSE_IBL\n");
			}
		}

		if (r_sunlightMode->integer)
		{
			Q_strcat(name, sizeof(name), "_SUN");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_SHADOWMAP\n");

			if (r_sunlightMode->integer == 1)
				Q_strcat(extradefines, sizeof(extradefines), "#define SHADOWMAP_MODULATE\n");
			else if (r_sunlightMode->integer == 2)
			{
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_PRIMARY_LIGHT\n");
				if (r_snowMaterial->integer)
				{
					Q_strcat(name, sizeof(name), "_SNOW");
					Q_strcat(extradefines, sizeof(extradefines), "#define USE_SNOW_MATERIAL\n");
				}
			}

			// r_entitySunLight: models light the sun apart from the grid (tr_light.cpp)
			if (lightType == LIGHTDEF_USE_LIGHT_VECTOR && (R_EntitySunSplitWanted() || (r_characterLighting->integer && r_sunlightMode->integer)))
			{
				Q_strcat(name, sizeof(name), "_ESUN");
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_ENTITY_SUN_SPLIT\n");
			}

			if (r_shadowFilter->integer >= 1)
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_SHADOW_FILTER\n");

			if (r_shadowFilter->integer >= 2)
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_SHADOW_FILTER2\n");

			Q_strcat(
				extradefines, sizeof(extradefines),
				va("#define r_shadowMapSize %d\n", r_shadowMapSize->integer));
			Q_strcat(
				extradefines, sizeof(extradefines),
				va("#define r_shadowCascadeZFar %f\n", r_shadowCascadeZFar->value));

			// Keep the established RGB sun-path attenuation whenever sunlight is
			// present. The source mask is read inside LiquidSunTransmittance and
			// disables only caustic focusing, not absorption by the liquid.
			if (liquidLibrary && lightType)
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_LIQUID_SUN\n");
		}

		if (i & LIGHTDEF_USE_TCGEN_AND_TCMOD)
		{
			Q_strcat(name, sizeof(name), "_TCGENMOD");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_TCGEN\n");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_TCMOD\n");
		}

		if (i & LIGHTDEF_USE_CLOTH_BRDF)
		{
			Q_strcat(name, sizeof(name), "_CLOTH");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_CLOTH_BRDF\n");
		}
#ifdef REND2_SP_MD3
		if (i & LIGHTDEF_USE_VERTEX_ANIMATION)
		{
			Q_strcat(name, sizeof(extradefines), "_VA");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_VERTEX_ANIMATION\n");
			attribs |= ATTR_POSITION2 | ATTR_NORMAL2;

			if (r_normalMapping->integer)
				attribs |= ATTR_TANGENT2;
		}
		else
#endif // REND2_SP
		if (i & LIGHTDEF_USE_SKELETAL_ANIMATION)
		{
			Q_strcat(name, sizeof(name), "_SK");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_SKELETAL_ANIMATION\n");
			attribs |= ATTR_BONE_INDEXES | ATTR_BONE_WEIGHTS;
		}
		// MD3 plant skin (glsl/plant_skin.glsl) in the bone weight slot
		if (!(i & LIGHTDEF_USE_SKELETAL_ANIMATION))
			attribs |= ATTR_BONE_WEIGHTS;

		/*if (i & LIGHTDEF_USE_ALPHA_TEST)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_ALPHA_TEST\n");*/

		/*if (i & LIGHTDEF_USE_GLOW_BUFFER)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_GLOW_BUFFER\n");*/

		// USE_LIQUIDS / USE_LIQUID_LOCAL / USE_LIQUID_BAKED are defined for every lit permutation, not
		// only with the sun (r_sunlightMode 0 keeps the local and baked liquid paths), so link the library
		// whenever they are
		const bool liquidSun = liquidLibrary && lightType;
		if (liquidSun && !pbrLiquidLibrary)
			pbrLiquidLibrary = GLSL_CombineLibraries(allocator, pbrLibrary, liquidLibrary);
		const GPUShaderDesc *lightLibrary = liquidSun ? pbrLiquidLibrary : pbrLibrary;
		shaderProgram_t *destination = filter.Destination(&tr.lightallShader[i]);

  GPUProgramDesc ssdmDesc=*programDesc;
  GPUShaderDesc ssdmStages[3];
  if(useSSDM)
  {
   const GPUProgramDesc *geometry=ssdmGeometry;
   for(size_t j=0;j<programDesc->numShaders;++j) ssdmStages[j]=programDesc->shaders[j];
   for(size_t j=0;j<geometry->numShaders;++j)
    if(geometry->shaders[j].type==GPUSHADER_GEOMETRY) ssdmStages[programDesc->numShaders]=geometry->shaders[j];
   ssdmDesc.shaders=ssdmStages; ssdmDesc.numShaders=programDesc->numShaders+1;
  }
  const permutationResult_t result = GLSL_LoadPermutation(filter, builder, destination,
   name, attribs, NO_XFB_VARS, extradefines, ssdmDesc, lightLibrary, leafFlutterLibrary);
		if (result == PERMUTATION_KEY)
			continue;
		if (result == PERMUTATION_FAILED)
		{
            if (filter.variantDestination && (filter.variant == GLSLV_MD3_INSTANCING ||
                filter.variant == GLSLV_NO_LOCAL_LIGHTS || ssdmModel)) continue;
			ri.Error(ERR_FATAL, "Could not load lightall shader!");
		}

		shaderProgram_t *program = destination;
		for ( int variant = 0; variant < 2; variant++ )
		{
			if ( variant == 1 )
			{
				if (filter.variantDestination)
					break;
			}
			if ( variant == 1 )
			{
				// silhouette POM set (tr_pom_silhouette.cpp): the same permutation
				// with the shell trace, world lightall stages only
				const int pomIndex = GLSL_PomSilhouetteLightallIndex(i);
				if ( pomIndex < 0 || !GLSL_PomSilhouetteEnabled() ||
					tr.lightallSilhouetteShader[pomIndex].program )
					break;
				if ( !pomLibrary )
					pomLibrary = LoadPomSilhouetteLibrary(allocator);
				program = &tr.lightallSilhouetteShader[pomIndex];
				Q_strcat(name, sizeof(name), "_SPOM");
				Q_strcat(extradefines, sizeof(extradefines), GLSL_PomSilhouetteDefines());
				if (!pomPbrLibrary)
					pomPbrLibrary = GLSL_CombineLibraries(allocator, pomLibrary, pbrLibrary);
				if (liquidSun && !pomPbrLiquidLibrary)
					pomPbrLiquidLibrary = GLSL_CombineLibraries(allocator, pomPbrLibrary, liquidLibrary);
				const GPUShaderDesc *fragmentLibrary = liquidSun ? pomPbrLiquidLibrary : pomPbrLibrary;
				if (!GLSL_LoadGPUShader(builder, program, name, attribs | ATTR_POSITION2 | ATTR_TANGENT,
						NO_XFB_VARS, extradefines, *programDesc, fragmentLibrary, leafFlutterLibrary))
				{
					ri.Error(ERR_FATAL, "Could not load lightall silhouette POM shader!");
				}
			}

			GLSL_InitUniforms(program);

			qglUseProgram(program->program);
			GLSL_SetUniformInt(program, UNIFORM_SSDMHITMAP, ssdmModel ? TB_SSDM_MODEL_HIT : TB_SSDM_HIT);
			GLSL_SetUniformInt(program, UNIFORM_SSDMDEPTHMAP, ssdmModel ? TB_SSDM_MODEL_COORD : TB_SSDM_COORD);
			GLSL_SetUniformInt(program, UNIFORM_DIFFUSEMAP,  TB_DIFFUSEMAP);
			GLSL_SetUniformInt(program, UNIFORM_SKYDIFFUSEBUFFER, TB_SKYDIFFUSE);
			GLSL_SetUniformInt(program, UNIFORM_DETAILTEXTUREMAP, TB_DETAILTEXTURE);
			GLSL_SetUniformInt(program, UNIFORM_BEVELNORMALMAP, TB_BEVELNORMAL);
			GLSL_SetUniformInt(program, UNIFORM_LIGHTMAP,    TB_LIGHTMAP);
			GLSL_SetUniformInt(program, UNIFORM_NORMALMAP,   TB_NORMALMAP);
			GLSL_SetUniformInt(program, UNIFORM_DELUXEMAP,   TB_DELUXEMAP);
			GLSL_SetUniformInt(program, UNIFORM_SPECULARMAP, TB_SPECULARMAP);
			GLSL_SetUniformInt(program, UNIFORM_SHADOWMAP,   TB_SHADOWMAP);
			GLSL_SetUniformInt(program, UNIFORM_CUBEMAP,     TB_CUBEMAP);
			if (tr.roomShader)
				GLSL_SetUniformInt(program, UNIFORM_ROOMCUBE, TB_ROOM_CUBE);
			GLSL_SetUniformInt(program, UNIFORM_ENVBRDFMAP,  TB_ENVBRDFMAP);
			GLSL_SetUniformInt(program, UNIFORM_DIFFUSEIRRADIANCEMAP, TB_DIFFUSEIRRADIANCEMAP);
			GLSL_SetUniformInt(program, UNIFORM_PROBEAVERAGEMAP, TB_PROBEAVERAGEMAP);
			GLSL_SetUniformInt(program, UNIFORM_SHADOWMAP2,  TB_SHADOWMAPARRAY);
			GLSL_SetUniformInt(program, UNIFORM_SSAOMAP,     TB_SSAOMAP);
			GLSL_SetUniformInt(program, UNIFORM_RTSHADOWMAP, TB_RT_LIGHTSHADOW);
			GLSL_SetUniformInt(program, UNIFORM_EMISSIVEMAP, TB_EMISSIVEMAP);
			GLSL_SetUniformInt(program, UNIFORM_ENTITYGRIDAMBIENT, TB_ENTITYGRID_AMBIENT);
			GLSL_SetUniformInt(program, UNIFORM_ENTITYGRIDDIRECTED, TB_ENTITYGRID_DIRECTED);
			GLSL_SetUniformInt(program, UNIFORM_ENTITYGRIDDIRECTION, TB_ENTITYGRID_DIRECTION);
			// always set: an unset buffer sampler would alias unit 0 (u_DiffuseMap)
			GLSL_SetUniformInt(program, UNIFORM_FPLUSLIGHTS,  TB_FPLUS_LIGHTS);
			GLSL_SetUniformInt(program, UNIFORM_FPLUSGRID,    TB_FPLUS_GRID);
			GLSL_SetUniformInt(program, UNIFORM_FPLUSINDICES, TB_FPLUS_INDICES);
			GLSL_SetUniformInt(program, UNIFORM_WEATHERDEPTHMAP, TB_WEATHERDEPTH);
			GLSL_SetUniformInt(program, UNIFORM_LTCMATRIXMAP, TB_LTC_MATRIX);
			GLSL_SetUniformInt(program, UNIFORM_LTCAMPLITUDEMAP, TB_LTC_AMPLITUDE);
			GLSL_SetUniformInt(program, UNIFORM_LTCSHADOWMAP, TB_LTC_SHADOW);
			GLSL_SetUniformInt(program, UNIFORM_LTCSABERSCREENMAP, TB_LTC_SABER_SCREEN);
			GLSL_SetUniformInt(program, UNIFORM_SKINMASKMAP, TB_SKINMASK);
			GLSL_SetUniformInt(program, UNIFORM_FOLIAGETRANSMISSIONMAP, TB_SKINMASK);
		GLSL_SetUniformInt(program, UNIFORM_FOLIAGEOPAQUESHADOWMAP, TB_FOLIAGEOPAQUESHADOW);
			GLSL_SetUniformInt(program, UNIFORM_LIGHTCOOKIEMAP, TB_LIGHTCOOKIES);
			GLSL_SetUniformInt(program, UNIFORM_LIQUIDPLANES, TB_LIQUIDPLANES);
			GLSL_SetUniformInt(program, UNIFORM_LIQUIDCAUSTICMAP, TB_LIQUIDCAUSTICS);
			GLSL_SetUniformInt(program, UNIFORM_WATERREFLECTIONCAUSTICMAP, TB_WATERREFLECTIONCAUSTIC);
			GLSL_SetUniformInt(program, UNIFORM_CLOUDSHADOWMAP, TB_CLOUDSHADOW);
			GLSL_SetUniformInt(program, UNIFORM_SMOKESHADOWMAP, TB_SMOKE_SHADOW);
			GLSL_SetUniformInt(program, UNIFORM_SMOKESUNSHADOWMAP, TB_SMOKE_SUN_SHADOW);
			if ( variant == 1 )
				GLSL_SetPomSilhouetteUnits(program);
			qglUseProgram(0);

			GLSL_FinishGPUShader(program);
		}

		++numPrograms;
	}

	return numPrograms;
}

// depth prepass / sun cascade and fog pass programs of silhouette POM shells
static int GLSL_LoadGPUProgramPomSilhouette(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	if ( !GLSL_PomSilhouetteEnabled() )
		return 0;

	int numPrograms = 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());
	const GPUShaderDesc *pomLibrary = LoadPomSilhouetteLibrary(allocator);

	const GPUProgramDesc *depthDesc =
		LoadProgramSource("pom_silhouette_depth", allocator, fallback_pom_silhouette_depthProgram);
	for ( int i = 0; i < POMSDEF_DEPTH_COUNT; i++ )
	{
		const uint32_t attribs =
			ATTR_POSITION | ATTR_NORMAL | ATTR_TANGENT | ATTR_TEXCOORD0 | ATTR_POSITION2;
		const char *name = (i == POMSDEF_DEPTH_VELOCITY) ? "pom_silhouette_velocity" : "pom_silhouette_depth";
		char defines[128];
		Q_strncpyz(defines, GLSL_PomSilhouetteDefines(), sizeof(defines));
		if (i == POMSDEF_DEPTH_VELOCITY)
			Q_strcat(defines, sizeof(defines), "#define USE_VELOCITY\n");

		if (!GLSL_LoadGPUShader(builder, &tr.pomSilhouetteDepthShader[i], name, attribs, NO_XFB_VARS,
				defines, *depthDesc, pomLibrary))
		{
			ri.Error(ERR_FATAL, "Could not load pom_silhouette_depth shader!");
		}

		GLSL_InitUniforms(&tr.pomSilhouetteDepthShader[i]);
		qglUseProgram(tr.pomSilhouetteDepthShader[i].program);
		GLSL_SetPomSilhouetteUnits(&tr.pomSilhouetteDepthShader[i]);
		qglUseProgram(0);
		GLSL_FinishGPUShader(&tr.pomSilhouetteDepthShader[i]);
		++numPrograms;
	}

	// fog pass of shells: FOGDEF permutation 0 / FOGDEF_USE_FALLBACK_GLOBAL_FOG
	const GPUProgramDesc *fogDesc =
		LoadProgramSource("fogpass", allocator, fallback_fogpassProgram);
	const GPUShaderDesc *fogLibrary =
		GLSL_CombineLibraries(allocator, LoadVolumetricLibrary(allocator), pomLibrary);
	for ( int i = 0; i < 2; i++ )
	{
		char name[64];
		char extradefines[512];
		const uint32_t attribs =
			ATTR_POSITION | ATTR_NORMAL | ATTR_TANGENT | ATTR_TEXCOORD0 | ATTR_POSITION2;
		Q_strncpyz(name, "fogpass_SPOM", sizeof(name));
		Q_strncpyz(extradefines, GLSL_PomSilhouetteDefines(), sizeof(extradefines));
		if (i)
		{
			Q_strcat(name, sizeof(name), "_FALLBACK");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_FALLBACK_GLOBAL_FOG\n");
		}
		if (r_volumetricFog->integer)
		{
			Q_strcat(name, sizeof(name), "_VOLUMETRIC");
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_VOLUMETRIC_FOG\n");
		}

		if (!GLSL_LoadGPUShader(builder, &tr.fogSilhouetteShader[i], name, attribs | ATTR_BONE_WEIGHTS, NO_XFB_VARS,
				extradefines, *fogDesc, fogLibrary, LoadLeafFlutterLibrary(allocator)))
		{
			ri.Error(ERR_FATAL, "Could not load fogpass silhouette POM shader!");
		}

		GLSL_InitUniforms(&tr.fogSilhouetteShader[i]);
		qglUseProgram(tr.fogSilhouetteShader[i].program);
		GLSL_SetUniformInt(&tr.fogSilhouetteShader[i], UNIFORM_DIFFUSEMAP, 0);
		GLSL_SetUniformInt(&tr.fogSilhouetteShader[i], UNIFORM_VOLUMETRICLIGHTMAP, 2);
		GLSL_SetFroxelLookupUnits(&tr.fogSilhouetteShader[i]);
		GLSL_SetPomSilhouetteUnits(&tr.fogSilhouetteShader[i]);
		qglUseProgram(0);
		GLSL_FinishGPUShader(&tr.fogSilhouetteShader[i]);
		++numPrograms;
	}

	return numPrograms;
}

static int GLSL_LoadGPUProgramBasicWithDefinitions(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc,
	shaderProgram_t *shaderProgram,
	const char *programName,
	const GPUProgramDesc& programFallback,
	const char *extraDefines,
	const uint32_t attribs = ATTR_POSITION | ATTR_TEXCOORD0,
	const uint32_t xfbVariables = NO_XFB_VARS)
{
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	const GPUProgramDesc *programDesc =
		LoadProgramSource(programName, allocator, programFallback);
	if (!GLSL_LoadGPUShader(
			builder,
			shaderProgram,
			programName,
			attribs,
			xfbVariables,
			extraDefines,
			*programDesc))
	{
		ri.Error(ERR_FATAL, "Could not load %s shader!", programName);
	}

	return 1;
}

static int GLSL_LoadGPUProgramBasic(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc,
	shaderProgram_t *shaderProgram,
	const char *programName,
	const GPUProgramDesc& programFallback,
	const uint32_t attribs = ATTR_POSITION | ATTR_TEXCOORD0,
	const uint32_t xfbVariables = NO_XFB_VARS)
{
	return GLSL_LoadGPUProgramBasicWithDefinitions(
		builder,
		scratchAlloc,
		shaderProgram,
		programName,
		programFallback,
		nullptr,
		attribs,
		xfbVariables);
}

static int GLSL_LoadGPUProgramGlass(ShaderProgramBuilder& builder, Allocator& allocator)
{
	if (!r_glassSurface->integer)
		return 0;

	for (int i = 0; i < 2; ++i)
	{
		shaderProgram_t *program = &tr.glassShader[i];
		GLSL_LoadGPUProgramBasicWithDefinitions(builder, allocator, program, "glass_surface",
			fallback_glass_surfaceProgram, i ? "#define GLASS_TRANSMISSION\n" : nullptr,
			ATTR_POSITION | ATTR_NORMAL | ATTR_TEXCOORD0);
		GLSL_InitUniforms(program);
		GLSL_BindProgram(program);
		GLSL_SetUniformInt(program, UNIFORM_TEXTUREMAP, TB_COLORMAP);
		GLSL_SetUniformInt(program, UNIFORM_SCREENIMAGEMAP, TB_LIGHTMAP);
		GLSL_SetUniformInt(program, UNIFORM_SCREENDEPTHMAP, TB_NORMALMAP);
		GLSL_SetUniformInt(program, UNIFORM_DELUXEMAP, TB_DELUXEMAP);
		GLSL_SetUniformInt(program, UNIFORM_CUBEMAP, TB_CUBEMAP);
		GLSL_SetUniformInt(program, UNIFORM_NORMALMAP, TB_SPECULARMAP);
	}
	return 2;
}

static int GLSL_LoadGPUProgramTextureColor(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	const char *extradefines = "#define USE_VERTICES\n";
	GLSL_LoadGPUProgramBasicWithDefinitions(
		builder,
		scratchAlloc,
		&tr.textureColorShader[TEXCOLORDEF_USE_VERTICES],
		"texturecolor",
		fallback_texturecolorProgram,
		extradefines);

	GLSL_InitUniforms(&tr.textureColorShader[TEXCOLORDEF_USE_VERTICES]);

	qglUseProgram(tr.textureColorShader[TEXCOLORDEF_USE_VERTICES].program);
	GLSL_SetUniformInt(&tr.textureColorShader[TEXCOLORDEF_USE_VERTICES], UNIFORM_TEXTUREMAP, TB_DIFFUSEMAP);
	qglUseProgram(0);

	GLSL_FinishGPUShader(&tr.textureColorShader[TEXCOLORDEF_USE_VERTICES]);

	GLSL_LoadGPUProgramBasicWithDefinitions(
		builder,
		scratchAlloc,
		&tr.textureColorShader[TEXCOLORDEF_SCREEN_TRIANGLE],
		"texturecolor",
		fallback_texturecolorProgram,
		"",
		0);

	GLSL_InitUniforms(&tr.textureColorShader[TEXCOLORDEF_SCREEN_TRIANGLE]);

	qglUseProgram(tr.textureColorShader[TEXCOLORDEF_SCREEN_TRIANGLE].program);
	GLSL_SetUniformInt(&tr.textureColorShader[TEXCOLORDEF_SCREEN_TRIANGLE], UNIFORM_TEXTUREMAP, TB_DIFFUSEMAP);
	qglUseProgram(0);

	GLSL_FinishGPUShader(&tr.textureColorShader[TEXCOLORDEF_SCREEN_TRIANGLE]);

	return 2;
}

static int GLSL_LoadGPUProgramPShadow(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	const char *extradefines = "#define USE_PCF\n#define USE_DISCARD\n";

	GLSL_LoadGPUProgramBasicWithDefinitions(
		builder,
		scratchAlloc,
		&tr.pshadowShader,
		"pshadow",
		fallback_pshadowProgram,
		extradefines,
		ATTR_POSITION | ATTR_NORMAL);

	GLSL_InitUniforms(&tr.pshadowShader);

	qglUseProgram(tr.pshadowShader.program);
	GLSL_SetUniformInt(&tr.pshadowShader, UNIFORM_SHADOWMAP, TB_DIFFUSEMAP);
	qglUseProgram(0);

	GLSL_FinishGPUShader(&tr.pshadowShader);

	return 1;
}

static int GLSL_LoadGPUProgramVShadow(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc)
{
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	char extradefines[1200];
	const GPUProgramDesc *programDesc =
		LoadProgramSource("shadowvolume", allocator, fallback_shadowvolumeProgram);
	const uint32_t attribs = ATTR_POSITION | ATTR_BONE_INDEXES | ATTR_BONE_WEIGHTS;

	extradefines[0] = '\0';
	Q_strcat(extradefines, sizeof(extradefines), "#define USE_SKELETAL_ANIMATION\n");

	if (!GLSL_LoadGPUShader(builder, &tr.volumeShadowShader, "shadowvolume", attribs, NO_XFB_VARS,
		extradefines, *programDesc))
	{
		ri.Error(ERR_FATAL, "Could not load shadowvolume shader!");
	}

	GLSL_InitUniforms(&tr.volumeShadowShader);
	GLSL_FinishGPUShader(&tr.volumeShadowShader);

	return 1;
}

static int GLSL_LoadGPUProgramDownscale4x(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	GLSL_LoadGPUProgramBasic(
		builder,
		scratchAlloc,
		&tr.down4xShader,
		"down4x",
		fallback_down4xProgram);

	GLSL_InitUniforms(&tr.down4xShader);

	qglUseProgram(tr.down4xShader.program);
	GLSL_SetUniformInt(&tr.down4xShader, UNIFORM_TEXTUREMAP, TB_DIFFUSEMAP);
	qglUseProgram(0);

	GLSL_FinishGPUShader(&tr.down4xShader);

	return 1;
}

static int GLSL_LoadGPUProgramBokeh(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	GLSL_LoadGPUProgramBasic(
		builder,
		scratchAlloc,
		&tr.bokehShader,
		"bokeh",
		fallback_bokehProgram);

	GLSL_InitUniforms(&tr.bokehShader);

	qglUseProgram(tr.bokehShader.program);
	GLSL_SetUniformInt(&tr.bokehShader, UNIFORM_TEXTUREMAP, TB_DIFFUSEMAP);
	qglUseProgram(0);

	GLSL_FinishGPUShader(&tr.bokehShader);

	return 1;
}

static int GLSL_LoadGPUProgramTonemap(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());
	char extradefines[1200];
	const GPUProgramDesc *programDesc =
		LoadProgramSource("tonemap", allocator, fallback_tonemapProgram);
	const GPUShaderDesc *outputTransform = LoadOutputTransformLibrary(allocator);
	const uint32_t attribs = ATTR_POSITION | ATTR_TEXCOORD0;

	extradefines[0] = '\0';
	if (r_smaa->integer == 1)
	{
		Q_strcat(extradefines, sizeof(extradefines),
			"#define USE_SMAA\n"
			"#define SMAA_RT_METRICS vec4(1.0 / r_FBufScale, r_FBufScale)\n");

	}

	if (!GLSL_LoadGPUShader(builder, &tr.tonemapShader[0], "tonemap", attribs, NO_XFB_VARS,
		extradefines, *programDesc, outputTransform))
	{
		ri.Error(ERR_FATAL, "Could not load tonemap shader!");
	}

	Q_strcat(extradefines, sizeof(extradefines), "#define USE_LINEAR_LIGHT\n");
	if (!GLSL_LoadGPUShader(builder, &tr.tonemapShader[1], "tonemap_SRGB", attribs, NO_XFB_VARS,
		extradefines, *programDesc, outputTransform))
	{
		ri.Error(ERR_FATAL, "Could not load tonemap shader!");
	}

	for (int i = 0; i < 2; i++)
	{
		GLSL_InitUniforms(&tr.tonemapShader[i]);
		qglUseProgram(tr.tonemapShader[i].program);
		GLSL_SetUniformInt(&tr.tonemapShader[i], UNIFORM_TEXTUREMAP, TB_COLORMAP);
		GLSL_SetUniformInt(&tr.tonemapShader[i], UNIFORM_LEVELSMAP, TB_LEVELSMAP);
		GLSL_SetUniformInt(&tr.tonemapShader[i], UNIFORM_COLORGRADINGLUT, TB_COLORGRADINGLUT);
		GLSL_SetUniformInt(&tr.tonemapShader[i], UNIFORM_BLOOMMAP, TB_SPECULARMAP);
		if (r_smaa->integer == 1)
			GLSL_SetUniformInt(&tr.tonemapShader[i], UNIFORM_BLENDMAP, 2);

		qglUseProgram(0);
		GLSL_FinishGPUShader(&tr.tonemapShader[i]);
	}
	return 2;
}

static int GLSL_LoadGPUProgramCalcLuminanceLevel(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	int numPrograms = 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	char extradefines[1200];
	const GPUProgramDesc *programDesc =
		LoadProgramSource("calclevels4x", allocator, fallback_calclevels4xProgram);
	for ( int i = 0; i < 2; i++ )
	{
		const uint32_t attribs = ATTR_POSITION | ATTR_TEXCOORD0;
		extradefines[0] = '\0';

		if (!i)
			Q_strcat(extradefines, sizeof(extradefines), "#define FIRST_PASS\n");

		if (!GLSL_LoadGPUShader(builder, &tr.calclevels4xShader[i], "calclevels4x", attribs,
				NO_XFB_VARS, extradefines, *programDesc))
		{
			ri.Error(ERR_FATAL, "Could not load calclevels4x shader!");
		}

		GLSL_InitUniforms(&tr.calclevels4xShader[i]);

		qglUseProgram(tr.calclevels4xShader[i].program);
		GLSL_SetUniformInt(&tr.calclevels4xShader[i], UNIFORM_TEXTUREMAP, TB_DIFFUSEMAP);
		qglUseProgram(0);

		GLSL_FinishGPUShader(&tr.calclevels4xShader[i]);

		++numPrograms;
	}

	const bool hdr = r_hdr->integer != 0;
	if (hdr)
	{
		programDesc = LoadProgramSource("gameplay_exposure", allocator,
			fallback_gameplay_exposureProgram);
		const char *defines[] = {"#define HISTOGRAM_PASS\n", "#define TARGET_PASS\n", ""};
		for (int i = 0; i < 3; ++i)
		{
			shaderProgram_t *program = &tr.gameplayExposureShader[i];
			if (!GLSL_LoadGPUShader(builder, program, "gameplay_exposure", 0,
				NO_XFB_VARS, defines[i], *programDesc))
			{
				ri.Error(ERR_FATAL, "Could not load gameplay exposure shader");
			}
			GLSL_InitUniforms(program);
			qglUseProgram(program->program);
			GLSL_SetUniformInt(program, UNIFORM_TEXTUREMAP, TB_COLORMAP);
			GLSL_SetUniformInt(program, UNIFORM_LEVELSMAP, TB_LEVELSMAP);
			qglUseProgram(0);
			GLSL_FinishGPUShader(program);
			++numPrograms;
		}
	}

	return numPrograms;
}

static int GLSL_LoadGPUProgramHighPass(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc)
{
	GLSL_LoadGPUProgramBasic(
		builder,
		scratchAlloc,
		&tr.highpassShader,
		"highpass",
		fallback_highpassProgram);

	GLSL_InitUniforms(&tr.highpassShader);

	qglUseProgram(tr.highpassShader.program);
	GLSL_SetUniformInt(&tr.highpassShader, UNIFORM_SCREENIMAGEMAP, TB_COLORMAP);
	qglUseProgram(0);

	GLSL_FinishGPUShader(&tr.highpassShader);

	return 1;
}

static int GLSL_LoadGPUProgramSSAO(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	GLSL_LoadGPUProgramBasic(
		builder,
		scratchAlloc,
		&tr.ssaoShader,
		"ssao",
		fallback_ssaoProgram);

	GLSL_InitUniforms(&tr.ssaoShader);

	qglUseProgram(tr.ssaoShader.program);
	GLSL_SetUniformInt(&tr.ssaoShader, UNIFORM_SCREENDEPTHMAP, TB_COLORMAP);
	qglUseProgram(0);

	GLSL_FinishGPUShader(&tr.ssaoShader);

	return 1;
}

// GTAO, AO composite / contact shadows and AO debug views (tr_ao.cpp)
static int GLSL_LoadGPUProgramScreenSpaceAO(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	if (!R_AOResourcesEnabled())
		return 0;

	int numPrograms = 0;
	for (int i = 0; i < 2; i++)
	{
		shaderProgram_t *sp = &tr.gtaoDepthShader[i];
		GLSL_LoadGPUProgramBasicWithDefinitions(
			builder,
			scratchAlloc,
			sp,
			"gtao_depth",
			fallback_gtao_depthProgram,
			i == 0 ? "#define LINEARIZE\n" : nullptr);

		GLSL_InitUniforms(sp);
		qglUseProgram(sp->program);
		GLSL_SetUniformInt(sp, UNIFORM_SCREENDEPTHMAP, TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_AODEPTHMAP, TB_COLORMAP);
		qglUseProgram(0);
		GLSL_FinishGPUShader(sp);
		++numPrograms;
	}

	// 1 = with the bent normal output (r_gtaoBentNormals)
	for (int i = 0; i < 2; i++)
	{
		shaderProgram_t *sp = &tr.gtaoShader[i];
		GLSL_LoadGPUProgramBasicWithDefinitions(
			builder,
			scratchAlloc,
			sp,
			"gtao",
			fallback_gtaoProgram,
			i == 1 ? "#define BENT_NORMAL\n" : nullptr);
		GLSL_InitUniforms(sp);
		qglUseProgram(sp->program);
		GLSL_SetUniformInt(sp, UNIFORM_AODEPTHMAP, TB_COLORMAP);
		qglUseProgram(0);
		GLSL_FinishGPUShader(sp);
		++numPrograms;
	}

	for (int i = 0; i < 2; i++)
	{
		shaderProgram_t *sp = &tr.gtaoDenoiseShader[i];
		GLSL_LoadGPUProgramBasicWithDefinitions(
			builder,
			scratchAlloc,
			sp,
			"gtao_denoise",
			fallback_gtao_denoiseProgram,
			i == 1 ? "#define BENT_NORMAL\n" : nullptr);
		GLSL_InitUniforms(sp);
		qglUseProgram(sp->program);
		GLSL_SetUniformInt(sp, UNIFORM_AOMAP, TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_AODEPTHMAP, TB_LIGHTMAP);
		GLSL_SetUniformInt(sp, UNIFORM_AOBENTMAP, TB_NORMALMAP);
		qglUseProgram(0);
		GLSL_FinishGPUShader(sp);
		++numPrograms;
	}

	{
		shaderProgram_t *sp = &tr.aoCompositeShader;
		GLSL_LoadGPUProgramBasic(builder, scratchAlloc, sp, "ao_composite", fallback_ao_compositeProgram);
		GLSL_InitUniforms(sp);
		qglUseProgram(sp->program);
		GLSL_SetUniformInt(sp, UNIFORM_AOMAP, TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SCREENDEPTHMAP, TB_LIGHTMAP);
		GLSL_SetUniformInt(sp, UNIFORM_AODEPTHMAP, TB_NORMALMAP);
		GLSL_SetUniformInt(sp, UNIFORM_LEGACYAOMAP, TB_DELUXEMAP);
		GLSL_SetUniformInt(sp, UNIFORM_AOBENTMAP, TB_SPECULARMAP);
		GLSL_SetUniformInt(sp, UNIFORM_RTSHADOWMAP, TB_SHADOWMAP);
		qglUseProgram(0);
		GLSL_FinishGPUShader(sp);
		++numPrograms;
	}

	{
		shaderProgram_t *sp = &tr.aoDebugShader;
		GLSL_LoadGPUProgramBasic(builder, scratchAlloc, sp, "ao_debug", fallback_ao_debugProgram);
		GLSL_InitUniforms(sp);
		qglUseProgram(sp->program);
		GLSL_SetUniformInt(sp, UNIFORM_SCREENIMAGEMAP, TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_AODEPTHMAP, TB_LIGHTMAP);
		qglUseProgram(0);
		GLSL_FinishGPUShader(sp);
		++numPrograms;
	}

	return numPrograms;
}

// r_fxDistortion / r_fxGpuParticles (tr_fxupgrades.cpp): built
// only while the latched cvars want them, so the default costs no compile time
static int GLSL_LoadGPUProgramFxUpgrades(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	int numPrograms = 0;
	if (R_FxDistortionProgramsWanted())
	{
		static const char *defines[2] = { nullptr, "#define USE_COMPOSITE\n" };
		for (int i = 0; i < 2; i++)
		{
			shaderProgram_t *sp = &tr.fxDistortionShader[i];
			GLSL_LoadGPUProgramBasicWithDefinitions(builder, scratchAlloc, sp,
				"fx_distortion", fallback_fx_distortionProgram, defines[i], 0);
			GLSL_InitUniforms(sp);
			qglUseProgram(sp->program);
			GLSL_SetUniformInt(sp, i ? UNIFORM_SCREENIMAGEMAP : UNIFORM_TEXTUREMAP, TB_COLORMAP);
			GLSL_SetUniformInt(sp, i ? UNIFORM_LIGHTMAP : UNIFORM_SCREENDEPTHMAP, TB_LIGHTMAP);
			qglUseProgram(0);
			GLSL_FinishGPUShader(sp);
			++numPrograms;
		}
	}
	if (R_FxParticleProgramsWanted() &&
		GLSL_LoadComputeProgram(&tr.fxParticleSimShader, "fx_particles_sim",
			fallback_fx_particles_simProgram, "", scratchAlloc, MODERN_SSBO | MODERN_IMAGE_LOAD_STORE))
	{
		qglUseProgram(tr.fxParticleSimShader.program);
		GLSL_SetUniformInt(&tr.fxParticleSimShader, UNIFORM_SCREENDEPTHMAP, TB_LIGHTMAP);
		qglUseProgram(0);
		++numPrograms;

		shaderProgram_t *sp = &tr.fxParticleShader;
		GLSL_LoadGPUProgramBasicWithDefinitions(builder, scratchAlloc, sp,
			"fx_particles", fallback_fx_particlesProgram, nullptr, 0);
		GLSL_InitUniforms(sp);
		qglUseProgram(sp->program);
		GLSL_SetUniformInt(sp, UNIFORM_TEXTUREMAP, TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SCREENDEPTHMAP, TB_LIGHTMAP);
		qglUseProgram(0);
		GLSL_FinishGPUShader(sp);
		++numPrograms;
	}
	else if (R_FxParticleProgramsWanted())
	{
		ri.Printf(PRINT_ALL, "r_fxGpuParticles: needs r_gl43 1 and GL 4.3 compute; secondary particles disabled\n");
	}
	return numPrograms;
}
static int GLSL_LoadGPUProgramRainLens(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	// Always built, like motion blur: r_rainLens is latched
	static const char *defines[RAINLENSDEF_COUNT] =
	{
		"#define USE_FILM\n",
		"#define USE_DROPS\n",
		"#define USE_DROPS\n#define USE_DEBUG_AGENTS\n",
	};

	int numPrograms = 0;
	for (int i = 0; i < RAINLENSDEF_COUNT; i++)
	{
		shaderProgram_t *sp = &tr.rainLensShader[i];
		GLSL_LoadGPUProgramBasicWithDefinitions(
			builder,
			scratchAlloc,
			sp,
			"rainlens",
			fallback_rainlensProgram,
			defines[i]);

		GLSL_InitUniforms(sp);
		qglUseProgram(sp->program);
		// film texture (USE_FILM) or instance records (USE_DROPS)
		GLSL_SetUniformInt(sp, UNIFORM_TEXTUREMAP, TB_COLORMAP);
		qglUseProgram(0);
		GLSL_FinishGPUShader(sp);
		++numPrograms;
	}

	// composite: ambient reflection, or the nearest environment cubemap
	static const char *compositeDefines[RAINLENSCOMPOSITE_COUNT] =
	{
		nullptr,
		"#define USE_CUBEMAP\n",
	};
	for (int i = 0; i < RAINLENSCOMPOSITE_COUNT; i++)
	{
		shaderProgram_t *sp = &tr.rainLensCompositeShader[i];
		GLSL_LoadGPUProgramBasicWithDefinitions(builder, scratchAlloc, sp,
			"rainlens_composite", fallback_rainlens_compositeProgram, compositeDefines[i]);
		GLSL_InitUniforms(sp);
		qglUseProgram(sp->program);
		GLSL_SetUniformInt(sp, UNIFORM_SCREENIMAGEMAP, TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_TEXTUREMAP, TB_LIGHTMAP);
		GLSL_SetUniformInt(sp, UNIFORM_NORMALMAP, TB_NORMALMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SPECULARMAP, TB_SPECULARMAP);
		GLSL_SetUniformInt(sp, UNIFORM_CUBEMAP, TB_CUBEMAP);
		qglUseProgram(0);
		GLSL_FinishGPUShader(sp);
		++numPrograms;
	}

	return numPrograms;
}

static int GLSL_LoadGPUProgramMotionBlur(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	// Always built: GPU shaders survive a map change, r_motionBlur (latched)
	// may be turned on in between
	static const char *defines[MOTIONBLURDEF_COUNT] =
	{
		nullptr,
		"#define USE_LOW_QUALITY\n",
		"#define USE_DEBUG\n",
	};

	int numPrograms = 0;
	for (int i = 0; i < MOTIONBLURDEF_COUNT; i++)
	{
		shaderProgram_t *sp = &tr.motionBlurShader[i];
		GLSL_LoadGPUProgramBasicWithDefinitions(
			builder,
			scratchAlloc,
			sp,
			"motionblur",
			fallback_motionblurProgram,
			defines[i]);

		GLSL_InitUniforms(sp);
		qglUseProgram(sp->program);
		GLSL_SetUniformInt(sp, UNIFORM_SCREENIMAGEMAP, TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_VELOCITYMAP, TB_LIGHTMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SCREENDEPTHMAP, TB_NORMALMAP);
		qglUseProgram(0);
		GLSL_FinishGPUShader(sp);
		++numPrograms;
	}

	return numPrograms;
}


static int GLSL_LoadGPUProgramSSDM(ShaderProgramBuilder& builder, Allocator& scratchAlloc)
{
 if (!R_SSDMResourcesEnabled()) return 0;
 Allocator allocator(scratchAlloc.Base(),scratchAlloc.GetSize());
 const GPUProgramDesc *capture=LoadProgramSource("ssdm_capture",allocator,fallback_ssdm_captureProgram);
 const GPUProgramDesc *lightall=LoadProgramSource("lightall",allocator,fallback_lightallProgram);
 GPUShaderDesc stages[2];
 for(size_t i=0;i<lightall->numShaders;++i)
  if(lightall->shaders[i].type==GPUSHADER_VERTEX) stages[0]=lightall->shaders[i];
 for(size_t i=0;i<capture->numShaders;++i)
  if(capture->shaders[i].type==GPUSHADER_FRAGMENT) stages[1]=capture->shaders[i];
 GPUProgramDesc desc=*capture; desc.shaders=stages; desc.numShaders=2;
 const GPUShaderDesc *captureVertexLibrary=LoadLeafFlutterLibrary(allocator);
 const uint32_t attribs=ATTR_POSITION|ATTR_NORMAL|ATTR_TANGENT|ATTR_TEXCOORD0|ATTR_TEXCOORD1|ATTR_COLOR|ATTR_LIGHTDIRECTION;
 if(!GLSL_LoadGPUShader(builder,&tr.ssdmCaptureShader,"ssdm_capture",attribs,NO_XFB_VARS,
  "#define USE_LIGHT\n#define USE_LIGHTMAP\n#define USE_NORMALMAP\n",desc,nullptr,captureVertexLibrary))
  ri.Error(ERR_FATAL,"Could not load SSDM capture shader!");
 GLSL_InitUniforms(&tr.ssdmCaptureShader);
 qglUseProgram(tr.ssdmCaptureShader.program);
 GLSL_SetUniformInt(&tr.ssdmCaptureShader,UNIFORM_NORMALMAP,TB_NORMALMAP);
 GLSL_SetUniformInt(&tr.ssdmCaptureShader,UNIFORM_SSDMDEPTHMAP,TB_SSDM_COORD);
 qglUseProgram(0);
 GLSL_FinishGPUShader(&tr.ssdmCaptureShader);
 const char *defines[]={"#define SSDM_DOWNSAMPLE\n","","#define SSDM_DEPTH\n","#define SSDM_VELOCITY\n"};
 for(int i=0;i<4;++i)
 {
  shaderProgram_t *sp=&tr.ssdmShader[i];
  GLSL_LoadGPUProgramBasicWithDefinitions(builder,scratchAlloc,sp,"ssdm",fallback_ssdmProgram,defines[i]);
  GLSL_InitUniforms(sp);
  qglUseProgram(sp->program);
  GLSL_SetUniformInt(sp,UNIFORM_SSDMFIELDMAP,0);
  GLSL_SetUniformInt(sp,UNIFORM_SSDMHITMAP,1);
  GLSL_SetUniformInt(sp,UNIFORM_SSDMCOORDMAP,2);
  GLSL_SetUniformInt(sp,UNIFORM_SSDMDEPTHMAP,3);
  qglUseProgram(0);
  GLSL_FinishGPUShader(sp);
 }
 return 5;
}

static int GLSL_LoadGPUProgramRockEdge(ShaderProgramBuilder& builder, Allocator& scratchAlloc)
{
	if (!R_RockEdgeResources())
		return 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());
	const GPUProgramDesc *desc = LoadProgramSource("rockedge", allocator, fallback_rockedgeProgram);
	shaderProgram_t *capture = &tr.rockEdgeCaptureShader;
	if (!GLSL_LoadGPUShader(builder, capture, "rockedge_capture", ATTR_POSITION | ATTR_TEXCOORD0,
		NO_XFB_VARS, "#define ROCK_EDGE_CAPTURE\n", *desc, nullptr))
		ri.Error(ERR_FATAL, "Could not load rock edge capture shader");
	GLSL_InitUniforms(capture);
	qglUseProgram(capture->program);
	GLSL_SetUniformInt(capture, UNIFORM_NORMALMAP, TB_NORMALMAP);
	qglUseProgram(0);
	GLSL_FinishGPUShader(capture);

	shaderProgram_t *composite = &tr.rockEdgeCompositeShader;
	GLSL_LoadGPUProgramBasicWithDefinitions(builder, scratchAlloc, composite, "rockedge",
		fallback_rockedgeProgram, "");
	GLSL_InitUniforms(composite);
	qglUseProgram(composite->program);
	GLSL_SetUniformInt(composite, UNIFORM_SSDMFIELDMAP, 0);
	GLSL_SetUniformInt(composite, UNIFORM_SSDMHITMAP, 1);
	GLSL_SetUniformInt(composite, UNIFORM_SSDMDEPTHMAP, 2);
	qglUseProgram(0);
	GLSL_FinishGPUShader(composite);
	return 2;
}

// Screen-space passes: the shared depth pyramid (tr_screenspace.cpp),
// reflections (tr_ssr.cpp) and diffuse GI (tr_ssgi.cpp). Every program gets
// the fragment block of ssr_common.glsl (encodings, view space
// reconstruction, the ray march).
static int GLSL_LoadGPUProgramScreenSpace(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	if (!R_ScreenSpaceResourcesEnabled())
		return 0;

	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());
	const GPUShaderDesc *common = nullptr;
	{
		const GPUProgramDesc *commonDesc =
			LoadProgramSource("ssr_common", allocator, fallback_ssr_commonProgram);
		for ( size_t i = 0; i < commonDesc->numShaders; ++i )
		{
			if ( commonDesc->shaders[i].type == GPUSHADER_FRAGMENT )
				common = &commonDesc->shaders[i];
		}
		if ( !common )
			ri.Error(ERR_FATAL, "Could not load ssr_common shader library!");
	}

	const uint32_t attribs = ATTR_POSITION | ATTR_TEXCOORD0;
	int numPrograms = 0;

	// the library of the next loads: ssr_common, with the froxel functions in
	// front of it for the programs that fog the reflected ray
	const GPUShaderDesc *library = common;
	auto load = [&]( shaderProgram_t *sp, const char *name, const char *programName,
		const GPUProgramDesc& fallback, const char *defines )
	{
		const GPUProgramDesc *programDesc =
			LoadProgramSource(programName, allocator, fallback);
		if ( !GLSL_LoadGPUShader(builder, sp, name, attribs, NO_XFB_VARS,
				defines ? defines : "", *programDesc, library) )
		{
			ri.Error(ERR_FATAL, "Could not load %s shader!", name);
		}

		GLSL_InitUniforms(sp);
		qglUseProgram(sp->program);
		GLSL_SetUniformInt(sp, UNIFORM_SCREENDEPTHMAP, TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELSOURCE, TB_SSR_FROXELSOURCE);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELDYNAMIC, TB_SSR_FROXELDYNAMIC);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELEXTINCTION, TB_SSR_FROXELEXTINCTION);
		GLSL_SetUniformInt(sp, UNIFORM_SSRNORMALMAP, TB_LIGHTMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SSRSPECULARMAP, TB_NORMALMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SSRCUBEMAPMAP, TB_DELUXEMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SSRSCENEMAP, TB_SPECULARMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SSRTRACEMAP, TB_SHADOWMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SSRHISTORYMAP, TB_CUBEMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SSRHISTORYGEOMMAP, TB_ENVBRDFMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SSRHIZMAP, TB_SHADOWMAPARRAY);
		GLSL_SetUniformInt(sp, UNIFORM_VELOCITYMAP, TB_SSAOMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SSRHITMAP, TB_SSR_HIT);
		GLSL_SetUniformInt(sp, UNIFORM_SSRPREVHITMAP, TB_SSR_PREVHIT);
		GLSL_SetUniformInt(sp, UNIFORM_SSGIALBEDOMAP, TB_SSGI_ALBEDO);
		GLSL_SetUniformInt(sp, UNIFORM_SSGIRADIANCEMAP, TB_SSGI_RADIANCE);
		GLSL_SetUniformInt(sp, UNIFORM_SSGISOURCEMAP, TB_SSGI_SOURCE);
		GLSL_SetUniformInt(sp, UNIFORM_LTCSABERSCREENMAP, TB_LTC_SABER_SCREEN);
		qglUseProgram(0);
		GLSL_FinishGPUShader(sp);
		++numPrograms;
	};

	load(&tr.screenHiZShader[0], "ssr_hiz_linearize", "ssr_hiz", fallback_ssr_hizProgram, "#define LINEARIZE\n");
	load(&tr.screenHiZShader[1], "ssr_hiz", "ssr_hiz", fallback_ssr_hizProgram, nullptr);
	if (R_LtcSaberScreenResourcesEnabled())
	{
		load(&tr.ltcSaberScreenShader[0], "ltc_saber_trace", "ltc_saber_screen",
			fallback_ltc_saber_screenProgram, r_ltcSaberRange->integer ?
				"#define LTC_SABER_TRACE\n#define USE_HIZ\n#define LTC_SABER_MOTION\n" :
				"#define LTC_SABER_TRACE\n#define USE_HIZ\n");
		load(&tr.ltcSaberScreenShader[1], "ltc_saber_temporal", "ltc_saber_screen",
			fallback_ltc_saber_screenProgram, "#define LTC_SABER_TEMPORAL\n");
		load(&tr.ltcSaberScreenShader[2], "ltc_saber_filter", "ltc_saber_screen",
			fallback_ltc_saber_screenProgram, "#define LTC_SABER_FILTER\n");
	}

	if (R_SSRResourcesEnabled())
	{
		load(&tr.ssrDownsampleShader[0], "ssr_downsample", "ssr_downsample", fallback_ssr_downsampleProgram, nullptr);
		load(&tr.ssrDownsampleShader[1], "ssr_color_mask", "ssr_downsample", fallback_ssr_downsampleProgram, "#define MASK_LEVEL\n");
	}
	if (R_SSROpaqueResourcesEnabled())
	{
		// r_ssrStochastic: GGX sampled rays in the trace, resolve and temporal programs
		const std::string stochastic = R_SSRStochastic() ? "#define SSR_STOCHASTIC\n" : "";
		const std::string traceHiZ = stochastic + "#define USE_HIZ\n";
		const std::string traceCulled = stochastic + "#define PRECLASSIFIED\n";
		const std::string traceHiZCulled = stochastic + "#define USE_HIZ\n#define PRECLASSIFIED\n";
		const std::string radiance = stochastic + "#define TRACE_RADIANCE\n";
		const std::string upsample = stochastic + "#define UPSAMPLE_RADIANCE\n";
		load(&tr.ssrTraceShader[SSRDEF_TRACE], "ssr_trace", "ssr_trace", fallback_ssr_traceProgram, stochastic.c_str());
		load(&tr.ssrTraceShader[SSRDEF_TRACE_HIZ], "ssr_trace_hiz", "ssr_trace", fallback_ssr_traceProgram, traceHiZ.c_str());
		load(&tr.ssrTraceShader[SSRDEF_CLASSIFY], "ssr_classify", "ssr_trace", fallback_ssr_traceProgram, "#define CLASSIFY\n");
		load(&tr.ssrTraceShader[SSRDEF_TRACE_CULLED], "ssr_trace_culled", "ssr_trace", fallback_ssr_traceProgram, traceCulled.c_str());
		load(&tr.ssrTraceShader[SSRDEF_TRACE_HIZ_CULLED], "ssr_trace_hiz_culled", "ssr_trace", fallback_ssr_traceProgram, traceHiZCulled.c_str());
		// r_ssrReflectedFog: the programs that look up hit radiance (SSRHitRadiance)
		// march the froxel fog of the reflected ray
		const std::string fog = R_SSRReflectedFog() ? "#define SSR_REFLECTED_FOG\n" : "";
		const std::string resolve = stochastic + fog;
		const std::string radianceFog = radiance + fog;
		const std::string fused = fog + "#define FUSED_RESOLVE\n";
		const GPUShaderDesc *fogLibrary = R_SSRReflectedFog() ?
			GLSL_CombineLibraries(allocator, LoadVolumetricLibrary(allocator), common) : common;
		library = fogLibrary;
		load(&tr.ssrResolveShader, "ssr_resolve", "ssr_resolve", fallback_ssr_resolveProgram, resolve.c_str());
		load(&tr.ssrRadianceShader, "ssr_radiance", "ssr_resolve", fallback_ssr_resolveProgram, radianceFog.c_str());
		library = common;
		load(&tr.ssrUpsampleShader, "ssr_upsample", "ssr_resolve", fallback_ssr_resolveProgram, upsample.c_str());
		load(&tr.ssrTemporalShader, "ssr_temporal", "ssr_temporal", fallback_ssr_temporalProgram, stochastic.c_str());
		load(&tr.ssrCompositeShader, "ssr_composite", "ssr_composite", fallback_ssr_compositeProgram, nullptr);
		library = fogLibrary;
		load(&tr.ssrCompositeFusedShader[0], "ssr_composite_fused", "ssr_composite", fallback_ssr_compositeProgram, fused.c_str());
		library = common;
		load(&tr.ssrCompositeFusedShader[1], "ssr_composite_fused_upsample", "ssr_composite", fallback_ssr_compositeProgram, "#define FUSED_RESOLVE\n#define UPSAMPLE_RADIANCE\n");
		load(&tr.ssrDebugShader, "ssr_debug", "ssr_debug", fallback_ssr_debugProgram, nullptr);
	}

	if (R_SSGIResourcesEnabled())
	{
		load(&tr.ssgiSourceShader, "ssgi_source", "ssgi_source", fallback_ssgi_sourceProgram, nullptr);
		load(&tr.ssgiTraceShader[SSGIDEF_TRACE], "ssgi_trace", "ssgi_trace", fallback_ssgi_traceProgram, nullptr);
		load(&tr.ssgiTraceShader[SSGIDEF_TRACE_HIZ], "ssgi_trace_hiz", "ssgi_trace", fallback_ssgi_traceProgram, "#define USE_HIZ\n");
		load(&tr.ssgiTemporalShader, "ssgi_temporal", "ssgi_temporal", fallback_ssgi_temporalProgram, nullptr);
		load(&tr.ssgiDenoiseShader[0], "ssgi_denoise", "ssgi_denoise", fallback_ssgi_denoiseProgram, nullptr);
		load(&tr.ssgiDenoiseShader[1], "ssgi_denoise_cached", "ssgi_denoise", fallback_ssgi_denoiseProgram, "#define SSGI_DENOISE_CACHED\n");
		load(&tr.ssgiDenoiseGuideShader, "ssgi_denoise_guide", "ssgi_denoise", fallback_ssgi_denoiseProgram, "#define SSGI_DENOISE_GUIDE\n");
		load(&tr.ssgiCompositeShader, "ssgi_composite", "ssgi_composite", fallback_ssgi_compositeProgram, nullptr);
		load(&tr.ssgiDebugShader, "ssgi_debug", "ssgi_debug", fallback_ssgi_debugProgram, nullptr);
	}

	if (R_SkinSSSResourcesEnabled())
	{
		load(&tr.skinSSSShader[SKINSSSDEF_BLUR_H], "skin_sss_h", "skin_sss", fallback_skin_sssProgram, "#define USE_HORIZONTAL\n");
		load(&tr.skinSSSShader[SKINSSSDEF_BLUR_V], "skin_sss_v", "skin_sss", fallback_skin_sssProgram, "#define USE_VERTICAL\n");
		load(&tr.skinSSSShader[SKINSSSDEF_COMPOSITE], "skin_sss_composite", "skin_sss", fallback_skin_sssProgram, "#define USE_COMPOSITE\n");
	}

	return numPrograms;
}

// Froxel volumetric fog (tr_volumetric.cpp). Every program gets the fragment
// block of volumetric_common.glsl.
// Persistent foliage bend field (tr_foliagefield.cpp): the update pass and the
// r_foliageBendFieldDebug 1 overlay, with the collider functions of
// foliage_interact.glsl as fragment library
static const GPUShaderDesc *LoadFoliageInteractLibrary( Allocator& allocator );

static int GLSL_LoadGPUProgramFoliageField(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());
	const GPUShaderDesc *library = LoadFoliageInteractLibrary(allocator);
	const GPUProgramDesc *programDesc =
		LoadProgramSource("foliage_field", allocator, fallback_foliage_fieldProgram);
	const uint32_t attribs = ATTR_POSITION | ATTR_TEXCOORD0;

	struct { shaderProgram_t *sp; const char *name; const char *defines; } programs[] = {
		{ &tr.foliageFieldShader, "foliage_field", "" },
		{ &tr.foliageFieldDebugShader, "foliage_field_debug", "#define DEBUG_VIEW\n" },
	};
	for ( const auto& program : programs )
	{
		if ( !GLSL_LoadGPUShader(builder, program.sp, program.name, attribs, NO_XFB_VARS,
				program.defines, *programDesc, library) )
		{
			ri.Error(ERR_FATAL, "Could not load %s shader!", program.name);
		}
		GLSL_InitUniforms(program.sp);
		GLSL_FinishGPUShader(program.sp);
	}
	return 2;
}

static int GLSL_LoadGPUProgramWeatherWetness(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	if (!R_WeatherWetnessPersistenceEnabled())
		return 0;
	GLSL_LoadGPUProgramBasic(builder, scratchAlloc, &tr.weatherWetnessShader,
		"weather_wetness", fallback_weather_wetnessProgram);
	GLSL_InitUniforms(&tr.weatherWetnessShader);
	qglUseProgram(tr.weatherWetnessShader.program);
	GLSL_SetUniformInt(&tr.weatherWetnessShader, UNIFORM_TEXTUREMAP, TB_COLORMAP);
	GLSL_SetUniformInt(&tr.weatherWetnessShader, UNIFORM_WEATHERDEPTHMAP, TB_WEATHERDEPTH);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.weatherWetnessShader);
	return 1;
}

static int GLSL_LoadGPUProgramWeatherRipple(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	GLSL_LoadGPUProgramBasic(builder, scratchAlloc, &tr.weatherRippleImpulseShader,
		"weatherRippleImpulse", fallback_weatherRippleImpulseProgram, ATTR_TEXCOORD0);
	GLSL_InitUniforms(&tr.weatherRippleImpulseShader);
	qglUseProgram(tr.weatherRippleImpulseShader.program);
	GLSL_SetUniformInt(&tr.weatherRippleImpulseShader, UNIFORM_WEATHERIMPACTMAP, TB_NORMALMAP);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.weatherRippleImpulseShader);

	GLSL_LoadGPUProgramBasic(builder, scratchAlloc, &tr.weatherRippleUpdateShader,
		"weatherRippleUpdate", fallback_weatherRippleUpdateProgram);
	GLSL_InitUniforms(&tr.weatherRippleUpdateShader);
	qglUseProgram(tr.weatherRippleUpdateShader.program);
	GLSL_SetUniformInt(&tr.weatherRippleUpdateShader, UNIFORM_TEXTUREMAP, TB_COLORMAP);
	GLSL_SetUniformInt(&tr.weatherRippleUpdateShader, UNIFORM_NORMALMAP, TB_NORMALMAP);
	GLSL_SetUniformInt(&tr.weatherRippleUpdateShader, UNIFORM_WEATHERDEPTHMAP, TB_WEATHERDEPTH);
	GLSL_SetUniformInt(&tr.weatherRippleUpdateShader, UNIFORM_WEATHERIMPACTMAP, TB_DELUXEMAP);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.weatherRippleUpdateShader);
	return 2;
}

static int GLSL_LoadGPUProgramWaterFoamField(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	if (!R_WaterFoamResourcesEnabled())
		return 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());
	const GPUProgramDesc *programDesc =
		LoadProgramSource("water_foam_field", allocator, fallback_water_foam_fieldProgram);
	if (!GLSL_LoadGPUShader(builder, &tr.waterFoamFieldShader, "water_foam_field",
			ATTR_POSITION | ATTR_TEXCOORD0, NO_XFB_VARS, "", *programDesc))
		ri.Error(ERR_FATAL, "Could not load water foam field shader!");
	GLSL_InitUniforms(&tr.waterFoamFieldShader);
	qglUseProgram(tr.waterFoamFieldShader.program);
	// foam map / source use TB_WATERFOAM / TB_WATERFOAMSOURCE (generic setup)
	GLSL_SetUniformInt(&tr.waterFoamFieldShader, UNIFORM_WATERFOAMINTERACTIONMAP, TB_WATERRAIN);
	GLSL_SetUniformInt(&tr.waterFoamFieldShader, UNIFORM_WATERFLOWFIELDMAP, 21);
	GLSL_SetUniformInt(&tr.waterFoamFieldShader, UNIFORM_WATERFOAMINTERSECTIONMAP, 22);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.waterFoamFieldShader);
	return 1;
}

static int GLSL_LoadGPUProgramWaterInteractionField(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	if (!r_waterInteraction || !r_waterInteraction->integer)
		return 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());
	const GPUProgramDesc *programDesc = LoadProgramSource("water_interaction_field", allocator,
		fallback_water_interaction_fieldProgram);
	if (!GLSL_LoadGPUShader(builder, &tr.waterInteractionFieldShader, "water_interaction_field",
			ATTR_POSITION | ATTR_TEXCOORD0, NO_XFB_VARS, "", *programDesc))
		ri.Error(ERR_FATAL, "Could not load water interaction field shader!");
	GLSL_InitUniforms(&tr.waterInteractionFieldShader);
	qglUseProgram(tr.waterInteractionFieldShader.program);
	GLSL_SetUniformInt(&tr.waterInteractionFieldShader, UNIFORM_WATERINTERACTIONSTATE, TB_COLORMAP);
	GLSL_SetUniformInt(&tr.waterInteractionFieldShader, UNIFORM_WATERINTERACTIONSOURCE, TB_NORMALMAP);
	GLSL_SetUniformInt(&tr.waterInteractionFieldShader, UNIFORM_WATERBATHYMETRYMAP, TB_DELUXEMAP);
	GLSL_SetUniformInt(&tr.waterInteractionFieldShader, UNIFORM_WATERFLOWFIELDMAP, TB_SPECULARMAP);
	GLSL_SetUniformInt(&tr.waterInteractionFieldShader, UNIFORM_WATERINTERSECTIONMAP, TB_SHADOWMAP);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.waterInteractionFieldShader);

	// GL 4.3: depth contacts without the readback of RB_WaterIntersectionInject
	// (r_waterIntersectionFoam is not latched, so whenever the field exists)
	int numPrograms = 1;
	if (GLSL_LoadComputeProgram(&tr.waterIntersectionComputeShader, "water_intersection",
			fallback_water_intersectionProgram, "", scratchAlloc, MODERN_IMAGE_LOAD_STORE | MODERN_SSBO))
	{
		qglUseProgram(tr.waterIntersectionComputeShader.program);
		GLSL_SetUniformInt(&tr.waterIntersectionComputeShader, UNIFORM_WATERINTERACTIONSTATE, TB_COLORMAP);
		GLSL_SetUniformInt(&tr.waterIntersectionComputeShader, UNIFORM_WATERDEPTHMAP, TB_LIGHTMAP);
		qglUseProgram(0);
		numPrograms++;
	}
	return numPrograms;
}

static int GLSL_LoadGPUProgramForwardPlusCluster( Allocator& scratchAlloc )
{
	// r_forwardPlus / r_forwardPlusCompute switch at run time: a small kernel,
	// built whenever the modern tier is available
	int numPrograms = 0;
	if (GLSL_LoadComputeProgram(&tr.forwardPlusClusterShader, "fplus_cluster",
			fallback_fplus_clusterProgram, "", scratchAlloc, MODERN_SSBO))
		numPrograms++;
	if (R_VolumetricFroxelEnabled() &&
		GLSL_LoadComputeProgram(&tr.froxelLightClusterShader, "fplus_cluster",
			fallback_fplus_clusterProgram, "#define FROXEL_LIGHT_LISTS\n", scratchAlloc, MODERN_SSBO))
		numPrograms++;
	return numPrograms;
}

static bool s_volumetricNormalView = false;
#ifdef REND2_SP
// First index selects raster or compute, second the bounded liquid loop.
static shaderProgram_t s_fogFixtureInject[2][2];
static bool s_fogFixtureDirectionalSource;

bool GLSL_FogFixtureDirectionalSupported()
{
	return s_fogFixtureDirectionalSource;
}
static shaderProgram_t s_fogShaftInject[2];

shaderProgram_t *GLSL_FogShaftInject(bool bounded)
{
	auto *program = &s_fogShaftInject[bounded];
	return program->program ? program : nullptr;
}

shaderProgram_t *GLSL_FogFixtureInject(bool compute, bool bounded)
{
	auto *programs = s_fogFixtureInject[compute];
	if (bounded && programs[1].program)
		return &programs[1];
	return programs[0].program ? &programs[0] : nullptr;
}
#endif

static int GLSL_LoadGPUProgramVolumetric(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	if (!R_VolumetricFroxelEnabled())
		return 0;

	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());
	// the liquid media (r_volumetricWater) follow the froxel functions
	const GPUShaderDesc *liquidLibrary = LoadLiquidLibrary(allocator);
	const GPUShaderDesc *volumetricAndPbr = GLSL_CombineLibraries(allocator,
		LoadVolumetricLibrary(allocator), LoadPBRCommonLibrary(allocator));
	const GPUShaderDesc *common = GLSL_CombineLibraries(allocator, GLSL_CombineLibraries(allocator,
		volumetricAndPbr, LoadLightFieldLibrary(allocator)), liquidLibrary);
	const uint32_t attribs = ATTR_POSITION | ATTR_TEXCOORD0;
	int numPrograms = 0;

	auto configure = [&]( shaderProgram_t *sp )
	{
		qglUseProgram(sp->program);
		// every sampler on its own unit, see RB_VolumetricBuild / RB_VolumetricComposite
		GLSL_SetUniformInt(sp, UNIFORM_FROXELHISTORY, TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELSOURCE, sp == &tr.volumetricDebugShader ? TB_LIGHTMAP : TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SCREENDEPTHMAP, TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELCARRY, TB_LIGHTMAP);
		GLSL_SetUniformInt(sp, UNIFORM_FOGL2FIELD, TB_FOG_L2);
		R_LightFieldSetSamplers(sp);
		GLSL_SetUniformInt(sp, UNIFORM_VOLUMETRICSTATICGRID, TB_LIGHTMAP);
		GLSL_SetUniformInt(sp, UNIFORM_VOLUMETRICSUNGRID, TB_NORMALMAP);
		GLSL_SetUniformInt(sp, UNIFORM_VOLUMETRICLEGACYGRID, TB_EMISSIVEMAP);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELDYNAMIC, TB_NORMALMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SHADOWMAP, TB_SHADOWMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SHADOWMAP2, TB_SHADOWMAPARRAY);
		// The usual LTC shadow unit aliases RGB extinction in this pass.
		GLSL_SetUniformInt(sp, UNIFORM_LTCSHADOWMAP, TB_FROXELAREASHADOW);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELNOISE, TB_DELUXEMAP);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELMEDIA, TB_FROXELMEDIA);
		// RGB extinction: the history (inject) or source (integrate, debug) and the carry
		GLSL_SetUniformInt(sp, UNIFORM_FROXELEXTINCTION, TB_FROXELEXTINCTION);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELCARRYT, TB_FROXELCARRYT);
		// dynamic light lists of the injection (R_VolumetricBuildLightLists)
		GLSL_SetUniformInt(sp, UNIFORM_FPLUSLIGHTS, TB_FPLUS_LIGHTS);
		GLSL_SetUniformInt(sp, UNIFORM_FPLUSGRID, TB_FPLUS_GRID);
		GLSL_SetUniformInt(sp, UNIFORM_FPLUSINDICES, TB_FPLUS_INDICES);
		GLSL_SetUniformInt(sp, UNIFORM_LIGHTCOOKIEMAP, TB_LIGHTCOOKIES);
		// liquid media (r_volumetricWater): plane buffer, caustic pattern
		GLSL_SetUniformInt(sp, UNIFORM_LIQUIDPLANES, TB_LIQUIDPLANES);
		GLSL_SetUniformInt(sp, UNIFORM_LIQUIDCAUSTICMAP, TB_LIQUIDCAUSTICS);
		// cloud shadows (r_cloudShadows) of the sun injection
		GLSL_SetUniformInt(sp, UNIFORM_CLOUDSHADOWMAP, TB_CLOUDSHADOW);
		// Top-down rain exposure map used by the optional FroxelMedium term.
		GLSL_SetUniformInt(sp, UNIFORM_WEATHERDEPTHMAP, TB_WEATHERDEPTH);
		GLSL_SetFroxelLookupUnits(sp);
		// the debug view of the particle light field: TB_SHADOWMAPARRAY is u_ShadowMap2 here
		GLSL_SetUniformInt(sp, UNIFORM_PARTICLELIGHTVOLUME, TB_ENTITYGRID_AMBIENT);
		qglUseProgram(0);
		GLSL_FinishGPUShader(sp);
		++numPrograms;
	};

	// the density noise and the FX particle media (VolumetricParticles block)
	// are read by the injection and the debug views only
	// The liquid media (r_volumetricWater, latched) are read by the injection and
	// the debug views.
	GLint rainTextureUnits = 0;
	qglGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &rainTextureUnits);
	const bool rainVolumeShaders = rainTextureUnits > TB_WEATHERDEPTH;
	char particleDefines[440];
	Com_sprintf(particleDefines, sizeof(particleDefines),
		"#define USE_FROXEL_NOISE\n#define USE_FROXEL_PARTICLES\n"
		"#define MAX_GPU_VOL_PARTICLES %i\n#define VOL_PARTICLE_POOL %i\n"
		"#define MAX_GPU_EMISSIVE_PARTICLES %i\n%s%s",
		MAX_GPU_VOL_PARTICLES, VOL_PARTICLE_POOL, MAX_GPU_EMISSIVE_PARTICLES,
		liquidLibrary ? "#define USE_LIQUIDS\n" : "",
		rainVolumeShaders ? "#define USE_RAIN_VOLUME\n" : "");

	// Keep diagnostics out of the normal-view injection's register lifetime.
	// The public debug cvar stays live: crossing normal/debug mode rebuilds the
	// bounded program set at the next frame boundary, using the program cache.
	s_volumetricNormalView = r_volumetricFogSpecialize->integer && !r_volumetricFogDebug->integer;
	char injectDefines[512];
	Q_strncpyz(injectDefines, particleDefines, sizeof(injectDefines));
	if (s_volumetricNormalView)
		Q_strcat(injectDefines, sizeof(injectDefines), "#define FROXEL_NORMAL_VIEW\n");

	auto load = [&]( shaderProgram_t *sp, const char *name, const GPUProgramDesc *programDesc, const char *defines )
	{
		if ( !GLSL_LoadGPUShader(builder, sp, name, attribs, NO_XFB_VARS,
				defines, *programDesc, common) )
			ri.Error(ERR_FATAL, "Could not load %s shader!", name);
		GLSL_InitUniforms(sp);
		configure(sp);
	};

	// Compile the fragment body as compute, with the same library and defines
	// as raster plus USE_FROXEL_COMPUTE and `extra`. False leaves sp empty.
	const bool particleStorage = R_VolParticleStorageRequested();
	auto loadCompute = [&]( shaderProgram_t *sp, const char *programName,
		const GPUProgramDesc *programDesc, const char *defines, const char *extra )
	{
		char computeDefines[640];
		Com_sprintf(computeDefines, sizeof(computeDefines), "%s#define USE_FROXEL_COMPUTE\n%s%s", defines, extra,
			particleStorage && *defines ? va("#define FROXEL_PARTICLE_STORAGE_BINDING %d\n", VOL_PARTICLE_STORAGE_BINDING) : "");
		for ( size_t i = 0; i < programDesc->numShaders; ++i )
		{
			const GPUShaderDesc& fragment = programDesc->shaders[i];
			if ( fragment.type != GPUSHADER_FRAGMENT )
				continue;
			std::vector<char> source(16384 + strlen(common->source) + strlen(fragment.source) + strlen(computeDefines));
			const size_t headerLen = GLSL_GetShaderHeader(GL_COMPUTE_SHADER, computeDefines, common,
				fragment.firstLineNumber, source.data(), source.size());
			if ( !headerLen )
				return false;
			Q_strcat(source.data(), source.size(), fragment.source);
			// GLSL_InitComputeShader supplies the version directive itself.
			const char *body = strchr(source.data(), '\n');
			if ( !body || !GLSL_InitComputeShader(sp, programName, body + 1, MODERN_IMAGE_LOAD_STORE) )
				return false;
			configure(sp);
			return true;
		}
		return false;
	};

	// GL 4.3 fast path first: the raster injection / integration are only
	// compiled when a compute program is unavailable. The media pass
	// (r_volumetricSelfShadow) has its own small kernel.
	const GPUProgramDesc *injectDesc =
		LoadProgramSource("volumetric_inject", allocator, fallback_volumetric_injectProgram);
	const GPUProgramDesc *integrateDesc =
		LoadProgramSource("volumetric_integrate", allocator, fallback_volumetric_integrateProgram);
	bool compute = false;
	if ( R_VolumetricComputeAvailable() )
	{
		compute =
			loadCompute(&tr.volumetricInjectComputeShader, "volumetric_inject_compute",
				injectDesc, injectDefines, "") &&
			(!r_volumetricSelfShadow->integer ||
				loadCompute(&tr.volumetricMediaComputeShader, "volumetric_media_compute",
					injectDesc, injectDefines, "#define USE_FROXEL_MEDIA_PASS\n")) &&
			loadCompute(&froxelDepthTilesShader, "volumetric_depth_tiles_compute",
				injectDesc, injectDefines, "#define USE_FROXEL_DEPTH_TILES\n") &&
			loadCompute(&froxelClassifyShader, "volumetric_classify_compute",
				injectDesc, injectDefines, "#define USE_FROXEL_CLASSIFY\n") &&
			loadCompute(&tr.volumetricIntegrateComputeShader, "volumetric_integrate_compute",
				integrateDesc, "", "");
	}
	R_VolParticleStorageSetActive(compute && particleStorage);
	if ( compute )
		ri.Printf(PRINT_ALL, "Froxel volumetric fog: GL 4.3 compute path\n");
	else
	{
		GLSL_DeleteGPUShader(&tr.volumetricInjectComputeShader);
		GLSL_DeleteGPUShader(&tr.volumetricMediaComputeShader);
		GLSL_DeleteGPUShader(&froxelDepthTilesShader);
		GLSL_DeleteGPUShader(&froxelClassifyShader);
		GLSL_DeleteGPUShader(&tr.volumetricIntegrateComputeShader);
		load(&tr.volumetricInjectShader, "volumetric_inject", injectDesc, injectDefines);
		load(&tr.volumetricIntegrateShader, "volumetric_integrate", integrateDesc, "");
		R_VolumetricEnsureRasterCarry();
		ri.Printf(PRINT_ALL, "Froxel volumetric fog: raster path\n");
	}
	// Same exact math and UBO layout. A bounded loop removes unreachable
	// dynamic hit-list paths when this view contains at most two brushes.
	if (liquidLibrary && s_volumetricNormalView)
	{
		char smallDefines[512];
		Com_sprintf(smallDefines, sizeof(smallDefines), "%s#define LIQUID_QUERY_LIMIT 2\n", injectDefines);
		if (compute)
		{
			if (!loadCompute(&tr.volumetricInjectSmallComputeShader, "volumetric_inject_small_compute",
				injectDesc, smallDefines, "") || (r_volumetricSelfShadow->integer &&
				!loadCompute(&tr.volumetricMediaSmallComputeShader, "volumetric_media_small_compute",
				injectDesc, smallDefines, "#define USE_FROXEL_MEDIA_PASS\n")))
			{
				GLSL_DeleteGPUShader(&tr.volumetricInjectSmallComputeShader);
				GLSL_DeleteGPUShader(&tr.volumetricMediaSmallComputeShader);
			}
		}
		else load(&tr.volumetricInjectSmallShader, "volumetric_inject_small", injectDesc, smallDefines);
	}
#ifdef REND2_SP
	// Keep the general programs for views with no shafts or mixed local media.
	if (compute && s_volumetricNormalView && !r_externalGLSL->integer)
	{
		const int bounded = liquidLibrary ? 1 : 0;
		for (int i = 0; i <= bounded; ++i)
			loadCompute(&s_fogShaftInject[i], i ? "volumetric_shafts_small_compute" : "volumetric_shafts_compute",
				injectDesc, injectDefines, i ? "#define USE_FROXEL_SHAFT_ONLY\n#define LIQUID_QUERY_LIMIT 2\n" :
					"#define USE_FROXEL_SHAFT_ONLY\n");
	}
	// Older custom injection shaders cannot decode fixture records.
	bool fixtureSource = false;
	s_fogFixtureDirectionalSource = false;
	for (size_t i = 0; i < injectDesc->numShaders; ++i)
	{
		const char *source = injectDesc->shaders[i].source;
		fixtureSource |= strstr(source, "USE_FIXTURE_BEAMS") != nullptr;
		s_fogFixtureDirectionalSource |= strstr(source, "FixtureDirectionalScatter") != nullptr;
	}
	if (R_LocalSceneRequested() && fixtureSource)
	{
		const bool bounded = liquidLibrary && s_volumetricNormalView;
		for (int boundedIndex = 0; boundedIndex <= int(bounded); ++boundedIndex)
		{
			char defines[576];
			Com_sprintf(defines, sizeof(defines), "%s#define USE_FIXTURE_BEAMS\n%s",
				injectDefines, boundedIndex ? "#define LIQUID_QUERY_LIMIT 2\n" : "");
			auto *program = &s_fogFixtureInject[compute][boundedIndex];
			if (compute)
				loadCompute(program, boundedIndex ? "volumetric_fixture_small_compute" : "volumetric_fixture_compute",
					injectDesc, defines, "");
			else
				load(program, boundedIndex ? "volumetric_fixture_small" : "volumetric_fixture", injectDesc, defines);
		}
	}
#endif
	load(&tr.volumetricCompositeShader, "volumetric_composite",
		LoadProgramSource("volumetric_composite", allocator, fallback_volumetric_compositeProgram), "");
	load(&tr.volumetricDebugShader, "volumetric_debug",
		LoadProgramSource("volumetric_debug", allocator, fallback_volumetric_debugProgram), particleDefines);

	return numPrograms;
}

// Long range atmosphere (r_atmosphere, tr_atmosphere.cpp): the LUT passes
// and the composite, all with the fragment block of atmosphere_common.glsl.
// Always built (4 small programs): r_atmosphere is not latched. The
// composite also gets the froxel functions with r_volumetricFog 2, for the
// composition debug view.
static int GLSL_LoadGPUProgramAtmosphere(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	const GPUProgramDesc *commonDesc =
		LoadProgramSource("atmosphere_common", allocator, fallback_atmosphere_commonProgram);
	const GPUShaderDesc *common = nullptr;
	for ( size_t i = 0; i < commonDesc->numShaders; ++i )
	{
		if ( commonDesc->shaders[i].type == GPUSHADER_FRAGMENT )
			common = &commonDesc->shaders[i];
	}
	if ( !common )
		ri.Error(ERR_FATAL, "Could not load atmosphere_common shader library!");

	const GPUShaderDesc *froxel = GLSL_CombineLibraries(allocator,
		LoadVolumetricLibrary(allocator), LoadLiquidLibrary(allocator));
	const GPUShaderDesc *compositeLibrary = GLSL_CombineLibraries(allocator, froxel, common);

	struct
	{
		shaderProgram_t *sp;
		const char *name;
		const GPUProgramDesc *fallback;
		const GPUShaderDesc *library;
	} programs[] =
	{
		{ &tr.atmosphereTransmittanceShader, "atmosphere_transmittance", &fallback_atmosphere_transmittanceProgram, common },
		{ &tr.atmosphereMultiScatterShader, "atmosphere_multiscatter", &fallback_atmosphere_multiscatterProgram, common },
		{ &tr.atmosphereSkyViewShader, "atmosphere_skyview", &fallback_atmosphere_skyviewProgram, common },
		{ &tr.atmosphereCompositeShader, "atmosphere_composite", &fallback_atmosphere_compositeProgram, compositeLibrary },
	};

	int numPrograms = 0;
	for ( size_t i = 0; i < ARRAY_LEN(programs); i++ )
	{
		shaderProgram_t *sp = programs[i].sp;
		const GPUProgramDesc *programDesc =
			LoadProgramSource(programs[i].name, allocator, *programs[i].fallback);
		if ( !GLSL_LoadGPUShader(builder, sp, programs[i].name, ATTR_POSITION | ATTR_TEXCOORD0,
				NO_XFB_VARS, nullptr, *programDesc, programs[i].library) )
			ri.Error(ERR_FATAL, "Could not load %s shader!", programs[i].name);
		GLSL_InitUniforms(sp);
		qglUseProgram(sp->program);
		GLSL_SetUniformInt(sp, UNIFORM_SCREENDEPTHMAP, TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_ATMOSPHERETRANSMITTANCEMAP, TB_LIGHTMAP);
		GLSL_SetUniformInt(sp, UNIFORM_ATMOSPHEREMULTISCATTERMAP, TB_NORMALMAP);
		GLSL_SetUniformInt(sp, UNIFORM_ATMOSPHERESKYVIEWMAP, TB_DELUXEMAP);
		if ( sp == &tr.atmosphereCompositeShader && froxel )
			GLSL_SetFroxelLookupUnits(sp);
		qglUseProgram(0);
		GLSL_FinishGPUShader(sp);
		++numPrograms;
	}

	return numPrograms;
}

// Volumetric clouds (r_clouds, tr_clouds.cpp): noise generator, march,
// temporal resolve, composite, shadow map. Only with r_clouds (latched).
// The march and the composite also get the atmosphere functions (sun
// transmittance, sky-view ambient, aerial perspective).
static int GLSL_LoadGPUProgramClouds(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	if ( !R_CloudsEnabled() )
		return 0;

	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	auto fragmentOf = [&]( const char *name, const GPUProgramDesc& fallback ) -> const GPUShaderDesc *
	{
		const GPUProgramDesc *desc = LoadProgramSource(name, allocator, fallback);
		for ( size_t i = 0; i < desc->numShaders; ++i )
		{
			if ( desc->shaders[i].type == GPUSHADER_FRAGMENT )
				return &desc->shaders[i];
		}
		ri.Error(ERR_FATAL, "Could not load %s shader library!", name);
		return nullptr;
	};
	const GPUShaderDesc *atmosphere = fragmentOf("atmosphere_common", fallback_atmosphere_commonProgram);
	const GPUShaderDesc *clouds = fragmentOf("clouds_common", fallback_clouds_commonProgram);
	const GPUShaderDesc *lit = GLSL_CombineLibraries(allocator, atmosphere, clouds);

	struct
	{
		shaderProgram_t *sp;
		const char *name;
		const GPUProgramDesc *fallback;
		const GPUShaderDesc *library;
	} programs[] =
	{
		{ &tr.cloudNoiseShader, "clouds_noise", &fallback_clouds_noiseProgram, nullptr },
		{ &tr.cloudMarchShader, "clouds_march", &fallback_clouds_marchProgram, lit },
		{ &tr.cloudResolveShader, "clouds_resolve", &fallback_clouds_resolveProgram, clouds },
		{ &tr.cloudCompositeShader, "clouds_composite", &fallback_clouds_compositeProgram, lit },
		{ &tr.cloudShadowShader, "clouds_shadow", &fallback_clouds_shadowProgram, clouds },
	};

	int numPrograms = 0;
	for ( size_t i = 0; i < ARRAY_LEN(programs); i++ )
	{
		shaderProgram_t *sp = programs[i].sp;
		const GPUProgramDesc *programDesc =
			LoadProgramSource(programs[i].name, allocator, *programs[i].fallback);
		if ( !GLSL_LoadGPUShader(builder, sp, programs[i].name, ATTR_POSITION | ATTR_TEXCOORD0,
				NO_XFB_VARS, nullptr, *programDesc, programs[i].library) )
			ri.Error(ERR_FATAL, "Could not load %s shader!", programs[i].name);
		GLSL_InitUniforms(sp);
		qglUseProgram(sp->program);
		// units: see RB_CloudsComposite (the atmosphere LUTs on the atmosphere programs' units)
		GLSL_SetUniformInt(sp, UNIFORM_SCREENDEPTHMAP, TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_ATMOSPHERETRANSMITTANCEMAP, TB_LIGHTMAP);
		GLSL_SetUniformInt(sp, UNIFORM_ATMOSPHEREMULTISCATTERMAP, TB_NORMALMAP);
		GLSL_SetUniformInt(sp, UNIFORM_ATMOSPHERESKYVIEWMAP, TB_DELUXEMAP);
		GLSL_SetUniformInt(sp, UNIFORM_CLOUDSHAPEMAP, TB_SPECULARMAP);
		GLSL_SetUniformInt(sp, UNIFORM_CLOUDDETAILMAP, TB_SHADOWMAP);
		GLSL_SetUniformInt(sp, UNIFORM_CLOUDWEATHERMAP, TB_CUBEMAP);
		GLSL_SetUniformInt(sp, UNIFORM_CLOUDCURRENTMAP, TB_ENVBRDFMAP);
		GLSL_SetUniformInt(sp, UNIFORM_CLOUDCURRENTDEPTHMAP, TB_SHADOWMAPARRAY);
		GLSL_SetUniformInt(sp, UNIFORM_CLOUDHISTORYMAP, TB_SSAOMAP);
		GLSL_SetUniformInt(sp, UNIFORM_CLOUDHISTORYDEPTHMAP, TB_EMISSIVEMAP);
		// the composite's debug view of the shadow map
		GLSL_SetUniformInt(sp, UNIFORM_CLOUDSHADOWMAP, TB_SSAOMAP);
		qglUseProgram(0);
		GLSL_FinishGPUShader(sp);
		++numPrograms;
	}

	return numPrograms;
}

static int GLSL_LoadGPUProgramPrefilterEnvMap(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc)
{
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());
	const GPUProgramDesc *programDesc = LoadProgramSource(
		"prefilterEnvMap", allocator, fallback_prefilterEnvMapProgram);
	if (!GLSL_LoadGPUShader(builder, &tr.prefilterEnvMapShader,
		"prefilterEnvMap", ATTR_POSITION | ATTR_TEXCOORD0, NO_XFB_VARS,
		nullptr, *programDesc, LoadPBRCommonLibrary(allocator)))
	{
		ri.Error(ERR_FATAL, "Could not load prefilterEnvMap shader!");
	}

	GLSL_InitUniforms(&tr.prefilterEnvMapShader);

	qglUseProgram(tr.prefilterEnvMapShader.program);
	GLSL_SetUniformInt(&tr.prefilterEnvMapShader, UNIFORM_CUBEMAP, TB_CUBEMAP);
	qglUseProgram(0);

	GLSL_FinishGPUShader(&tr.prefilterEnvMapShader);

	return 1;
}

static int GLSL_LoadGPUProgramDiffuseIrradiance(
	ShaderProgramBuilder& builder, Allocator& scratchAlloc)
{
	GLSL_LoadGPUProgramBasic(builder, scratchAlloc, &tr.probeAverageShader,
		"probeAverage", fallback_probeAverageProgram);
	GLSL_InitUniforms(&tr.probeAverageShader);
	qglUseProgram(tr.probeAverageShader.program);
	GLSL_SetUniformInt(&tr.probeAverageShader, UNIFORM_CUBEMAP, TB_CUBEMAP);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.probeAverageShader);

	GLSL_LoadGPUProgramBasic(builder, scratchAlloc, &tr.diffuseIrradianceShader,
		"diffuseIrradiance", fallback_diffuseIrradianceProgram);
	GLSL_InitUniforms(&tr.diffuseIrradianceShader);
	qglUseProgram(tr.diffuseIrradianceShader.program);
	GLSL_SetUniformInt(&tr.diffuseIrradianceShader, UNIFORM_CUBEMAP, TB_CUBEMAP);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.diffuseIrradianceShader);
	return 2;
}

static int GLSL_LoadGPUProgramDepthBlur(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	int numPrograms = 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	char extradefines[1200];
	const GPUProgramDesc *programDesc =
		LoadProgramSource("depthBlur", allocator, fallback_depthblurProgram);
	for ( int i = 0; i < 2; i++ )
	{
		const uint32_t attribs = ATTR_POSITION | ATTR_TEXCOORD0;
		extradefines[0] = '\0';

		if (i & 1)
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_VERTICAL_BLUR\n");
		else
			Q_strcat(extradefines, sizeof(extradefines), "#define USE_HORIZONTAL_BLUR\n");


		if (!GLSL_LoadGPUShader(builder, &tr.depthBlurShader[i], "depthBlur", attribs, NO_XFB_VARS,
				extradefines, *programDesc))
		{
			ri.Error(ERR_FATAL, "Could not load depthBlur shader!");
		}

		GLSL_InitUniforms(&tr.depthBlurShader[i]);

		qglUseProgram(tr.depthBlurShader[i].program);
		GLSL_SetUniformInt(&tr.depthBlurShader[i], UNIFORM_SCREENIMAGEMAP, TB_COLORMAP);
		GLSL_SetUniformInt(&tr.depthBlurShader[i], UNIFORM_SCREENDEPTHMAP, TB_LIGHTMAP);
		qglUseProgram(0);

		GLSL_FinishGPUShader(&tr.depthBlurShader[i]);

		++numPrograms;
	}

	return numPrograms;
}

static int GLSL_LoadGPUProgramGaussianBlur(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	char extradefines[1200];
	const GPUProgramDesc *programDesc =
		LoadProgramSource("gaussian_blur", allocator, fallback_gaussian_blurProgram);
	const uint32_t attribs = 0;

	extradefines[0] = '\0';
	Q_strcat (extradefines, sizeof (extradefines), "#define BLUR_X");

	if (!GLSL_LoadGPUShader(builder, &tr.gaussianBlurShader[0], "gaussian_blur", attribs,
			NO_XFB_VARS, extradefines, *programDesc))
	{
		ri.Error(ERR_FATAL, "Could not load gaussian_blur (X-direction) shader!");
	}

	if (!GLSL_LoadGPUShader(builder, &tr.gaussianBlurShader[1], "gaussian_blur", attribs,
			NO_XFB_VARS, nullptr, *programDesc))
	{
		ri.Error(ERR_FATAL, "Could not load gaussian_blur (Y-direction) shader!");
	}

	int numPrograms = 0;
	for ( int i = 0; i < 2; i++ )
	{
		GLSL_InitUniforms(&tr.gaussianBlurShader[i]);
		GLSL_FinishGPUShader(&tr.gaussianBlurShader[i]);
		++numPrograms;
	}

	return numPrograms;
}

static int GLSL_LoadGPUProgramDynamicGlowUpsample(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	GLSL_LoadGPUProgramBasic(
		builder,
		scratchAlloc,
		&tr.dglowUpsample,
		"dglow_upsample",
		fallback_dglow_upsampleProgram,
		0);

	GLSL_InitUniforms(&tr.dglowUpsample);
	GLSL_FinishGPUShader(&tr.dglowUpsample);
	return 1;
}

static int GLSL_LoadGPUProgramDynamicGlowDownsample(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	GLSL_LoadGPUProgramBasic(
		builder,
		scratchAlloc,
		&tr.dglowDownsample,
		"dglow_downsample",
		fallback_dglow_downsampleProgram,
		0);

	GLSL_InitUniforms(&tr.dglowDownsample);
	qglUseProgram(tr.dglowDownsample.program);
	GLSL_SetUniformInt(&tr.dglowDownsample, UNIFORM_TEXTUREMAP, TB_COLORMAP);
	GLSL_SetUniformInt(&tr.dglowDownsample, UNIFORM_SCREENIMAGEMAP, TB_LIGHTMAP);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.dglowDownsample);
	return 1;
}

static int GLSL_LoadGPUProgramBloomPrefilter(
	ShaderProgramBuilder& builder, Allocator& scratchAlloc)
{
	GLSL_LoadGPUProgramBasic(builder, scratchAlloc, &tr.bloomPrefilter,
		"bloom_prefilter", fallback_bloom_prefilterProgram, 0);
	GLSL_InitUniforms(&tr.bloomPrefilter);
	qglUseProgram(tr.bloomPrefilter.program);
	GLSL_SetUniformInt(&tr.bloomPrefilter, UNIFORM_TEXTUREMAP, TB_COLORMAP);
	GLSL_SetUniformInt(&tr.bloomPrefilter, UNIFORM_BLOOMSCENEMAP, TB_LIGHTMAP);
	GLSL_SetUniformInt(&tr.bloomPrefilter, UNIFORM_SCREENIMAGEMAP, TB_NORMALMAP);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.bloomPrefilter);
	return 1;
}

static bool GLSL_IsValidPermutationForSprites( int i )
{
	if ( (i & SSDEF_FACE_CAMERA) && (i & SSDEF_FACE_UP) )
		return false;
	// auto grass replaces the vertical/oriented billboard only
	if ((i & SSDEF_AUTO_GRASS) && (i & (SSDEF_FACE_CAMERA | SSDEF_FACE_UP |
			SSDEF_FX_SPRITE | SSDEF_FOG_MODULATE | SSDEF_ADDITIVE | SSDEF_FLATTENED)))
		return false;
	return true;
}

static int GLSL_LoadGPUProgramSurfaceSprites(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc,
	const GLSL_PermutationFilter& filter = GLSL_ALL_PERMUTATIONS )
{
	int numPrograms = GLSL_LoadComputeProgram(&tr.spriteCullShader, "sprite_cull",
		fallback_sprite_cullProgram, "", scratchAlloc, MODERN_SSBO) ? 1 : 0;
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());

	char name[64];
	size_t nameLen = strlen("surface_sprites\0");

	char extradefines[1200];
	const GPUProgramDesc *programDesc =
		LoadProgramSource("surface_sprites", allocator, fallback_surface_spritesProgram);
	const GPUShaderDesc *volumetricLibrary = GLSL_CombineLibraries(allocator,
		LoadVolumetricLibrary(allocator), LoadFoliageTransmissionLibrary(allocator));
	// r_foliageInteraction: the character colliders bend the grass
	const GPUShaderDesc *foliageInteractLibrary = LoadFoliageInteractLibrary(allocator);
	const uint32_t attribs = ATTR_POSITION | ATTR_POSITION2 | ATTR_NORMAL | ATTR_COLOR;
	for ( int i = 0; i < SSDEF_COUNT; ++i )
	{
		Q_strncpyz(name, "surface_sprites\0", nameLen + 1);
		extradefines[0] = '\0';
        if (!r_sunShadowMode->integer)
            Q_strcat(extradefines, sizeof(extradefines), "#define TRANSMISSION_LEGACY_SHADOW\n");

		if ( !GLSL_IsValidPermutationForSprites(i) || !filter.Want(tr.spriteShader[i], i) )
			continue;

		if (i & SSDEF_FACE_CAMERA)
		{
			Q_strcat(name, sizeof(name), "_FACE_CAM");
			Q_strcat(extradefines, sizeof(extradefines),
				"#define FACE_CAMERA\n");
		}
		else if (i & SSDEF_FACE_UP)
		{
			Q_strcat(name, sizeof(name), "_FACE_UP");
			Q_strcat(extradefines, sizeof(extradefines),
				"#define FACE_UP\n");
		}
		else if (i & SSDEF_FLATTENED)
		{
			Q_strcat(name, sizeof(name), "_FLATTENED");
			Q_strcat(extradefines, sizeof(extradefines),
				"#define FACE_FLATTENED\n");
		}
		if (i & SSDEF_FX_SPRITE)
		{
			Q_strcat(name, sizeof(name), "_FX");
			Q_strcat(extradefines, sizeof(extradefines),
				"#define FX_SPRITE\n");
		}
		if ( i & SSDEF_USE_FOG )
		{
			Q_strcat(name, sizeof(name), "_FOG");
			Q_strcat(extradefines, sizeof(extradefines),
				"#define USE_FOG\n");
			if (r_volumetricFog->integer)
				Q_strcat(extradefines, sizeof(extradefines), "#define USE_VOLUMETRIC_FOG\n");
		}

		/*if ( i & SSDEF_ALPHA_TEST )
			Q_strcat(extradefines, sizeof(extradefines),
					"#define USE_ALPHA_TEST\n");*/

		if (i & SSDEF_ADDITIVE)
		{
			Q_strcat(name, sizeof(name), "_ADDITIVE");
			Q_strcat(extradefines, sizeof(extradefines),
				"#define ADDITIVE_BLEND\n");
		}
		if (i & SSDEF_VELOCITY)
		{
			Q_strcat(name, sizeof(name), "_VELOCITY");
			Q_strcat(extradefines, sizeof(extradefines),
				"#define VELOCITY_PASS\n");
		}
		if (i & SSDEF_AUTO_GRASS)
		{
			Q_strcat(name, sizeof(name), "_AUTOGRASS");
			Q_strcat(extradefines, sizeof(extradefines),
				"#define AUTO_GRASS\n");
		}
		shaderProgram_t *program = tr.spriteShader + i;
		const permutationResult_t result = GLSL_LoadPermutation(filter, builder, program,
			name, attribs, NO_XFB_VARS, extradefines, *programDesc, volumetricLibrary, foliageInteractLibrary);
		if (result == PERMUTATION_KEY)
			continue;
		if (result == PERMUTATION_FAILED)
		{
			ri.Error(ERR_FATAL, "Could not load surface sprites shader!");
		}

		GLSL_InitUniforms(program);
		qglUseProgram(program->program);
		GLSL_SetUniformInt(program, UNIFORM_DIFFUSEMAP, TB_DIFFUSEMAP);
		GLSL_SetUniformInt(program, UNIFORM_FOLIAGETRANSMISSIONMAP, TB_SKINMASK);
		GLSL_SetUniformInt(program, UNIFORM_FOLIAGEOPAQUESHADOWMAP, TB_FOLIAGEOPAQUESHADOW);
		GLSL_SetUniformInt(program, UNIFORM_TRANSMISSIONSHADOWMAP, TB_SHADOWMAP);
		GLSL_SetUniformInt(program, UNIFORM_VOLUMETRICLIGHTMAP, 2);
		GLSL_SetUniformInt(program, UNIFORM_SPRITEDATA, TB_FPLUS_LIGHTS);
		GLSL_SetFroxelLookupUnits(program);
		qglUseProgram(0);
		GLSL_FinishGPUShader(program);
		++numPrograms;
	}

	return numPrograms;
}

static int GLSL_LoadGPUProgramWeather(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());
	// r_volumetricWater: rain, snow and splashes are dropped inside liquids
	// (RB_LiquidWeatherSetupDraw); the define only with the liquid programs
	char weatherDefines[128] = {};
	if (R_LiquidsAvailable())
		Q_strcat(weatherDefines, sizeof(weatherDefines), "#define USE_LIQUIDS\n");
#ifdef REND2_SP
	Q_strcat(weatherDefines, sizeof(weatherDefines), "#define USE_RAIN_LIGHTSCENE\n");
	if (R_ConfigureRainLightingStats())
		Q_strcat(weatherDefines, sizeof(weatherDefines), "#define USE_RAIN_LIGHTING_STATS\n");
#endif
	const GPUShaderDesc *weatherLightingLibrary = LoadGeometryLibrary(allocator,
		"weather_lighting", fallback_weather_lightingProgram);

	const GPUProgramDesc *weatherDesc = LoadProgramSource("weather", allocator,
		fallback_weatherProgram);
	if (!GLSL_LoadGPUShader(builder, &tr.weatherShader, "weather",
			ATTR_POSITION | ATTR_COLOR, NO_XFB_VARS, weatherDefines, *weatherDesc,
			nullptr, nullptr, weatherLightingLibrary))
		ri.Error(ERR_FATAL, "Could not load weather shader!");

	GLSL_InitUniforms(&tr.weatherShader);
	qglUseProgram(tr.weatherShader.program);
	GLSL_SetUniformInt(&tr.weatherShader, UNIFORM_SHADOWMAP, TB_SHADOWMAP);
	GLSL_SetUniformInt(&tr.weatherShader, UNIFORM_DIFFUSEMAP, TB_DIFFUSEMAP);
	GLSL_SetUniformInt(&tr.weatherShader, UNIFORM_DELUXEMAP, TB_DELUXEMAP);
	// r_rainStreakLighting: merged light grid, read in the vertex shader
	GLSL_SetUniformInt(&tr.weatherShader, UNIFORM_VOLUMETRICLIGHTMAP, TB_LIGHTMAP);
	GLSL_SetUniformInt(&tr.weatherShader, UNIFORM_FPLUSLIGHTS, TB_FPLUS_LIGHTS);
	GLSL_SetUniformInt(&tr.weatherShader, UNIFORM_FPLUSGRID, TB_FPLUS_GRID);
	GLSL_SetUniformInt(&tr.weatherShader, UNIFORM_FPLUSINDICES, TB_FPLUS_INDICES);
#ifdef REND2_SP
	GLSL_SetUniformInt(&tr.weatherShader, UNIFORM_LTCSHADOWMAP, TB_LTC_SHADOW);
#endif
	if (R_LiquidsAvailable())
		GLSL_SetUniformInt(&tr.weatherShader, UNIFORM_LIQUIDPLANES, TB_LIQUIDPLANES);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.weatherShader);

	GLSL_LoadGPUProgramBasic(
		builder,
		scratchAlloc,
		&tr.weatherUpdateShader,
		"weatherUpdate",
		fallback_weatherUpdateProgram,
		ATTR_POSITION | ATTR_COLOR,
		(1u << XFB_VAR_POSITION) | (1u << XFB_VAR_VELOCITY));

	GLSL_InitUniforms(&tr.weatherUpdateShader);
	GLSL_FinishGPUShader(&tr.weatherUpdateShader);

	// r_rainSplashes: the rain update with impact detection writes a 40 byte
	// record (tr_weather.cpp rainSplashVertex_t), the plain one keeps 24
	GLSL_LoadGPUProgramBasicWithDefinitions(
		builder,
		scratchAlloc,
		&tr.weatherUpdateSplashShader,
		"weatherUpdate",
		fallback_weatherUpdateProgram,
		"#define USE_RAIN_SPLASHES\n",
		ATTR_POSITION | ATTR_COLOR | ATTR_TEXCOORD0,
		(1u << XFB_VAR_POSITION) | (1u << XFB_VAR_VELOCITY) | (1u << XFB_VAR_IMPACT));

	GLSL_InitUniforms(&tr.weatherUpdateSplashShader);
	qglUseProgram(tr.weatherUpdateSplashShader.program);
	GLSL_SetUniformInt(&tr.weatherUpdateSplashShader, UNIFORM_SHADOWMAP, TB_SHADOWMAP);
	GLSL_SetUniformInt(&tr.weatherUpdateSplashShader, UNIFORM_WEATHERSURFACEMAP, TB_NORMALMAP);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.weatherUpdateSplashShader);

	// r_rainSplashes: splashes drawn from the impact state of the rain VBO
	// The basic-program helpers reuse the scratch arena, so reload an external
	// library after compiling the two update programs above.
	allocator.Reset();
	weatherLightingLibrary = LoadGeometryLibrary(allocator,
		"weather_lighting", fallback_weather_lightingProgram);
	const GPUProgramDesc *splashDesc = LoadProgramSource("weatherSplash", allocator,
		fallback_weatherSplashProgram);
	if (!GLSL_LoadGPUShader(builder, &tr.weatherSplashShader, "weatherSplash",
			ATTR_POSITION | ATTR_COLOR | ATTR_TEXCOORD0, NO_XFB_VARS, weatherDefines,
			*splashDesc, nullptr, nullptr, weatherLightingLibrary))
		ri.Error(ERR_FATAL, "Could not load weatherSplash shader!");

	GLSL_InitUniforms(&tr.weatherSplashShader);
	qglUseProgram(tr.weatherSplashShader.program);
	GLSL_SetUniformInt(&tr.weatherSplashShader, UNIFORM_SHADOWMAP, TB_SHADOWMAP);
	GLSL_SetUniformInt(&tr.weatherSplashShader, UNIFORM_VOLUMETRICLIGHTMAP, TB_LIGHTMAP);
	GLSL_SetUniformInt(&tr.weatherSplashShader, UNIFORM_FPLUSLIGHTS, TB_FPLUS_LIGHTS);
	GLSL_SetUniformInt(&tr.weatherSplashShader, UNIFORM_FPLUSGRID, TB_FPLUS_GRID);
	GLSL_SetUniformInt(&tr.weatherSplashShader, UNIFORM_FPLUSINDICES, TB_FPLUS_INDICES);
#ifdef REND2_SP
	GLSL_SetUniformInt(&tr.weatherSplashShader, UNIFORM_LTCSHADOWMAP, TB_LTC_SHADOW);
#endif
	if (R_LiquidsAvailable())
		GLSL_SetUniformInt(&tr.weatherSplashShader, UNIFORM_LIQUIDPLANES, TB_LIQUIDPLANES);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.weatherSplashShader);

	// Kept separate so mode 0 links and executes the original splash shader
	// without a class texture, branch, or changed response.
	Q_strcat(weatherDefines, sizeof(weatherDefines), "#define USE_SURFACE_RESPONSE\n");
	if (!GLSL_LoadGPUShader(builder, &tr.weatherSplashSurfaceShader,
			"weatherSplashSurface", ATTR_POSITION | ATTR_COLOR | ATTR_TEXCOORD0,
			NO_XFB_VARS, weatherDefines,
			*splashDesc, nullptr, nullptr, weatherLightingLibrary))
		ri.Error(ERR_FATAL, "Could not load weatherSplashSurface shader!");

	GLSL_InitUniforms(&tr.weatherSplashSurfaceShader);
	qglUseProgram(tr.weatherSplashSurfaceShader.program);
	GLSL_SetUniformInt(&tr.weatherSplashSurfaceShader, UNIFORM_SHADOWMAP, TB_SHADOWMAP);
	GLSL_SetUniformInt(&tr.weatherSplashSurfaceShader, UNIFORM_VOLUMETRICLIGHTMAP, TB_LIGHTMAP);
	GLSL_SetUniformInt(&tr.weatherSplashSurfaceShader, UNIFORM_FPLUSLIGHTS, TB_FPLUS_LIGHTS);
	GLSL_SetUniformInt(&tr.weatherSplashSurfaceShader, UNIFORM_FPLUSGRID, TB_FPLUS_GRID);
	GLSL_SetUniformInt(&tr.weatherSplashSurfaceShader, UNIFORM_FPLUSINDICES, TB_FPLUS_INDICES);
#ifdef REND2_SP
	GLSL_SetUniformInt(&tr.weatherSplashSurfaceShader, UNIFORM_LTCSHADOWMAP, TB_LTC_SHADOW);
#endif
	GLSL_SetUniformInt(&tr.weatherSplashSurfaceShader, UNIFORM_WEATHERIMPACTMAP, TB_NORMALMAP);
	if (R_LiquidsAvailable())
		GLSL_SetUniformInt(&tr.weatherSplashSurfaceShader, UNIFORM_LIQUIDPLANES, TB_LIQUIDPLANES);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.weatherSplashSurfaceShader);

	return 5;
}

// underwater motes and micro-bubbles (r_waterParticles, tr_waterparticles.cpp):
// small, always built; the froxel lookup of the transparent layers
// (volumetric_common.glsl) when the froxel fog exists
static int GLSL_LoadGPUProgramWaterParticles(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());
	const GPUProgramDesc *programDesc =
		LoadProgramSource("waterparticles", allocator, fallback_waterparticlesProgram);
	if (!GLSL_LoadGPUShader(builder, &tr.waterParticleShader, "waterparticles",
			ATTR_POSITION | ATTR_COLOR, NO_XFB_VARS, nullptr, *programDesc,
			LoadVolumetricLibrary(allocator)))
	{
		ri.Error(ERR_FATAL, "Could not load waterparticles shader!");
	}

	GLSL_InitUniforms(&tr.waterParticleShader);
	qglUseProgram(tr.waterParticleShader.program);
	GLSL_SetUniformInt(&tr.waterParticleShader, UNIFORM_DIFFUSEMAP, TB_DIFFUSEMAP);
	GLSL_SetFroxelLookupUnits(&tr.waterParticleShader);
	qglUseProgram(0);
	GLSL_FinishGPUShader(&tr.waterParticleShader);
	return 1;
}

static int GLSL_LoadGPUProgramSMAA(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc)
{
	char extradefines[1200];
	extradefines[0] = '\0';
	
	Q_strcat(extradefines, sizeof(extradefines),
			"#define SMAA_LOCAL_CONTRAST_ADAPTATION_FACTOR 2.0\n"
			"#define SMAA_REPROJECTION_WEIGHT_SCALE 30.0\n"
			"#define SMAA_RT_METRICS vec4(1.0 / r_FBufScale, r_FBufScale)\n");
	if (r_smaaQuality->integer == 0)
	{
		Q_strcat(extradefines, sizeof(extradefines),
			"#define SMAA_THRESHOLD 0.15\n"
			"#define SMAA_MAX_SEARCH_STEPS 4\n"
			"#define SMAA_DISABLE_DIAG_DETECTION\n"
			"#define SMAA_DISABLE_CORNER_DETECTION\n"
		);
	}
	else if (r_smaaQuality->integer == 1)
	{
		Q_strcat(extradefines, sizeof(extradefines),
			"#define SMAA_THRESHOLD 0.1\n"
			"#define SMAA_MAX_SEARCH_STEPS 8\n"
			"#define SMAA_DISABLE_DIAG_DETECTION\n"
			"#define SMAA_DISABLE_CORNER_DETECTION\n"
		);
	}
	else if (r_smaaQuality->integer == 2)
	{
		Q_strcat(extradefines, sizeof(extradefines),
			"#define SMAA_THRESHOLD 0.1\n"
			"#define SMAA_MAX_SEARCH_STEPS 16\n"
			"#define SMAA_MAX_SEARCH_STEPS_DIAG 8\n"
			"#define SMAA_CORNER_ROUNDING 25\n"
		);
	}
	else
	{
		Q_strcat(extradefines, sizeof(extradefines),
			"#define SMAA_THRESHOLD 0.05\n"
			"#define SMAA_MAX_SEARCH_STEPS 32\n"
			"#define SMAA_MAX_SEARCH_STEPS_DIAG 16\n"
			"#define SMAA_CORNER_ROUNDING 25\n"

		);
	}

	if (r_smaa->integer == 2)
	{
		Q_strcat(extradefines, sizeof(extradefines),
			"#define SMAA_REPROJECTION 1\n"
		);
	}
	
	{
		GLSL_LoadGPUProgramBasicWithDefinitions(
			builder,
			scratchAlloc,
			&tr.smaaEdgeShader,
			"smaaEdge",
			fallback_smaaEdgeProgram,
			extradefines);

		GLSL_InitUniforms(&tr.smaaEdgeShader);

		qglUseProgram(tr.smaaEdgeShader.program);
		GLSL_SetUniformInt(&tr.smaaEdgeShader, UNIFORM_SCREENIMAGEMAP, 0);
		qglUseProgram(0);

		GLSL_FinishGPUShader(&tr.smaaEdgeShader);
	}
	{
		GLSL_LoadGPUProgramBasicWithDefinitions(
			builder,
			scratchAlloc,
			&tr.smaaBlendShader,
			"smaaBlendWeight",
			fallback_smaaBlendWeightProgram,
			extradefines);

		GLSL_InitUniforms(&tr.smaaBlendShader);

		qglUseProgram(tr.smaaBlendShader.program);
		GLSL_SetUniformInt(&tr.smaaBlendShader, UNIFORM_EDGEMAP, 0);
		GLSL_SetUniformInt(&tr.smaaBlendShader, UNIFORM_AREAMAP, 1);
		GLSL_SetUniformInt(&tr.smaaBlendShader, UNIFORM_SEARCHMAP, 2);
		qglUseProgram(0);

		GLSL_FinishGPUShader(&tr.smaaBlendShader);
	}
	{
		GLSL_LoadGPUProgramBasicWithDefinitions(
			builder,
			scratchAlloc,
			&tr.smaaResolveShader,
			"smaaResolve",
			fallback_smaaResolveProgram,
			extradefines);

		GLSL_InitUniforms(&tr.smaaResolveShader);

		qglUseProgram(tr.smaaResolveShader.program);
		GLSL_SetUniformInt(&tr.smaaResolveShader, UNIFORM_TEXTUREMAP, 0);
		GLSL_SetUniformInt(&tr.smaaResolveShader, UNIFORM_BLENDMAP, 1);
		if (r_smaa->integer == 2)
			GLSL_SetUniformInt(&tr.smaaResolveShader, UNIFORM_VELOCITYMAP, 2);
		qglUseProgram(0);

		GLSL_FinishGPUShader(&tr.smaaResolveShader);
	}
	{
		GLSL_LoadGPUProgramBasicWithDefinitions(
			builder,
			scratchAlloc,
			&tr.smaaTemporalResolveShader,
			"smaaTemporalResolve",
			fallback_smaaTemporalResolveProgram,
			extradefines);

		GLSL_InitUniforms(&tr.smaaTemporalResolveShader);

		qglUseProgram(tr.smaaTemporalResolveShader.program);
		GLSL_SetUniformInt(&tr.smaaTemporalResolveShader, UNIFORM_TEXTUREMAP, 0);
		GLSL_SetUniformInt(&tr.smaaTemporalResolveShader, UNIFORM_BLENDMAP, 1);
		GLSL_SetUniformInt(&tr.smaaTemporalResolveShader, UNIFORM_VELOCITYMAP, 2);
		qglUseProgram(0);

		GLSL_FinishGPUShader(&tr.smaaTemporalResolveShader);
	}
	return 4;
}

/*
=============================================================

LAZY PERMUTATIONS (r_shaderProgramLazy), see docs/rend2-shader-cache.md

The families selected per draw (lightall, generic, fog pass, velocity,
refraction, surface sprites) have hundreds of permutations, and a map uses
few of them. With r_shaderProgramLazy 1:
- startup builds the permutations of the usage profile (bound in earlier
  runs), except lightall, whose profile spans every map played;
- the end of a level load builds the lightall permutations the registered
  shader stages can reach (GLSL_EndRegistration);
- any other permutation is built when it is first selected
  (GLSL_EnsureProgram from GLSL_BindProgram / UniformDataWriter::Start).
The cache binaries of the permutations not built at startup stay in memory
(s_glslLazyKeys), so on a warm start each of them loads from the cache.

=============================================================
*/

enum lazyFamilyIndex_t
{
	LAZY_LIGHTALL,
	LAZY_GENERIC,
	LAZY_FOG,
	LAZY_VELOCITY,
	LAZY_REFRACTION,
	LAZY_SPRITES,
	LAZY_FAMILY_COUNT
};

typedef int (*permutationLoader_t)( ShaderProgramBuilder&, Allocator&, const GLSL_PermutationFilter& );

struct lazyFamily_t
{
	const char *name;			// in the usage profile
	shaderProgram_t *programs;
	int count;
	permutationLoader_t load;
	bool (*valid)( int index );
};

static bool GLSL_IsValidLightallPermutation( int i )
{
	return GLSL_IsValidPermutationForLight(i & LIGHTDEF_LIGHTTYPE_MASK, i);
}

static bool GLSL_IsValidRefractionPermutation( int )
{
	return true;
}

static const lazyFamily_t& GLSL_LazyFamily( int family )
{
	static const lazyFamily_t families[LAZY_FAMILY_COUNT] = {
		{ "lightall", tr.lightallShader, LIGHTDEF_COUNT, GLSL_LoadGPUProgramLightAll, GLSL_IsValidLightallPermutation },
		{ "generic", tr.genericShader, GENERICDEF_COUNT, GLSL_LoadGPUProgramGeneric, GLSL_IsValidPermutationForGeneric },
		{ "fogpass", tr.fogShader, FOGDEF_COUNT, GLSL_LoadGPUProgramFogPass, GLSL_IsValidPermutationForFog },
		{ "velocity", tr.velocityShader, VELOCITYDEF_COUNT, GLSL_LoadGPUProgramVelocityPass, GLSL_IsValidPermutationForFog },
		{ "refraction", tr.refractionShader, REFRACTIONDEF_COUNT, GLSL_LoadGPUProgramRefraction, GLSL_IsValidRefractionPermutation },
		{ "sprites", tr.spriteShader, SSDEF_COUNT, GLSL_LoadGPUProgramSurfaceSprites, GLSL_IsValidPermutationForSprites },
	};
	return families[family];
}

#ifdef REND2_SP
#define GLSL_PROFILE_FILE	"glslcache/rend2_sp_used.txt"
#else
#define GLSL_PROFILE_FILE	"glslcache/rend2_mp_used.txt"
#endif

static bool s_glslLazy;		// r_shaderProgramLazy, for the programs loaded now
static std::vector<uint8_t> s_glslProfile[LAZY_FAMILY_COUNT];	// bound in earlier runs
static std::vector<uint8_t> s_glslStartup[LAZY_FAMILY_COUNT];	// built at startup
static bool s_glslProfileDirty;
static int s_glslOnDemand;	// built when first selected (glslusage)

static bool GLSL_StartupWanted( int family, int index )
{
	return !s_glslLazy || s_glslStartup[family][index];
}

static GLSL_PermutationFilter GLSL_StartupFilter( int family )
{
	const GLSL_PermutationFilter filter = { s_glslLazy ? s_glslStartup[family].data() : nullptr, false };
	return filter;
}

// "<family> <permutation>" lines
static void GLSL_ReadProfile( void )
{
	for ( int f = 0; f < LAZY_FAMILY_COUNT; ++f )
		s_glslProfile[f].assign(GLSL_LazyFamily(f).count, 0);
	s_glslProfileDirty = false;

	char *text = nullptr;
	// The offline installer knows the SP usage indices before the first
	// game frame. Compile for this GPU and persist the profile for play.
#ifdef REND2_SP
	const bool offline = ri.Cvar_VariableIntegerValue("cl_prepareSP") != 0;
#else
	const bool offline = false;
#endif
	const char *profile = offline ? "prepare/usage.txt" : GLSL_PROFILE_FILE;
	if ( ri.FS_ReadFile(profile, (void **)&text) <= 0 || !text )
		return;
	s_glslProfileDirty = offline;
	const char *line = text;
	while ( *line )
	{
		const char *end = strchr(line, '\n');
		const size_t length = end ? (size_t)(end - line) : strlen(line);
		char buffer[128];
		Q_strncpyz(buffer, line, (int)std::min(sizeof(buffer), length + 1));
		char name[32];
		int index = 0;
		if ( sscanf(buffer, "%31s %d", name, &index) == 2 )
		{
			for ( int f = 0; f < LAZY_FAMILY_COUNT; ++f )
			{
				const lazyFamily_t& family = GLSL_LazyFamily(f);
				if ( !Q_stricmp(name, family.name) && index >= 0 && index < family.count )
					s_glslProfile[f][index] = 1;
			}
		}
		line += end ? length + 1 : length;
	}
	ri.FS_FreeFile(text);
}

static void GLSL_WriteProfile( void )
{
	for ( int f = 0; f < LAZY_FAMILY_COUNT; ++f )
	{
		const lazyFamily_t& family = GLSL_LazyFamily(f);
		for ( int i = 0; i < family.count; ++i )
		{
			if ( family.programs[i].used && !s_glslProfile[f][i] )
			{
				s_glslProfile[f][i] = 1;
				s_glslProfileDirty = true;
			}
		}
	}
	if ( !s_glslProfileDirty )
		return;

	std::string text = "// rend2 GLSL permutations bound in earlier runs (r_shaderProgramLazy)\n";
	for ( int f = 0; f < LAZY_FAMILY_COUNT; ++f )
	{
		for ( int i = 0; i < GLSL_LazyFamily(f).count; ++i )
		{
			if ( s_glslProfile[f][i] )
				text += va("%s %d\n", GLSL_LazyFamily(f).name, i);
		}
	}
	ri.FS_WriteFile(GLSL_PROFILE_FILE, text.c_str(), (int)text.size());
	s_glslProfileDirty = false;
}

static void GLSL_LazyBegin( void )
{
	s_glslLazy = r_shaderProgramLazy->integer != 0;
	s_glslOnDemand = 0;
	s_glslLazyKeys.clear();
	if ( !s_glslLazy )
		return;

	GLSL_ReadProfile();
	const bool pom = GLSL_PomSilhouetteEnabled();
	for ( int f = 0; f < LAZY_FAMILY_COUNT; ++f )
	{
		const lazyFamily_t& family = GLSL_LazyFamily(f);
		s_glslStartup[f].assign(family.count, 0);
		for ( int i = 0; i < family.count; ++i )
		{
			if ( !family.valid(i) )
				continue;
			if ( f == LAZY_LIGHTALL )
			{
				// the silhouette POM set is built with its lightall permutation
				s_glslStartup[f][i] = pom && GLSL_PomSilhouetteLightallIndex(i) >= 0;
			}
			else
				s_glslStartup[f][i] = s_glslProfile[f][i];
		}
	}
}

// the cache keys of every permutation not built yet, before GLSL_CacheEnd
static void GLSL_LazyCollectKeys( ShaderProgramBuilder& builder, Allocator& allocator )
{
	if ( !s_glslLazy || !s_glslCache.enabled )
		return;
	const GLSL_PermutationFilter keys = { nullptr, true };
	for ( int f = 0; f < LAZY_FAMILY_COUNT; ++f )
		GLSL_LazyFamily(f).load(builder, allocator, keys);
}

// The programs linked so far go to the file while a level is still being
// prepared: a run closed or crashed after minutes of linking goes on from
// there the next time. Every entry stays in memory, Build needs them.
static const int GLSL_CHECKPOINT_MSEC = 30000;
static int s_glslCheckpoint;

static void GLSL_CacheCheckpoint( void )
{
	if ( !s_glslCache.enabled || !s_glslCache.dirty || ri.Milliseconds() - s_glslCheckpoint < GLSL_CHECKPOINT_MSEC )
		return;
	GLSL_CacheReadFile(true);
	GLSL_CacheWrite();
	s_glslCheckpoint = ri.Milliseconds();
}

static void GLSL_HelperLinked( glslHelperJob_t& job )
{
	glslCacheEntry_t& entry = s_glslCache.enabled ? s_glslCache.entries[job.key] : s_glslPrebuilt[job.key];
	entry.format = job.format;
	entry.lastUsed = s_glslCache.generation;
	entry.data.swap(job.binary);
	entry.uniformTable = 0;
	entry.locations.clear();
	entry.fromHelper = true;
	if ( s_glslCache.enabled )
	{
		s_glslCache.stored++;
		s_glslCache.dirty = true;
	}
	GLSL_LevelProgramDone();
	GLSL_CacheCheckpoint();
}

/*
Links the collected s_glslHelperJobs in rend2_glslc processes
(tr_glslhelper.cpp) and makes their binaries cache entries, which Build then
loads. Jobs a helper did not do are compiled by Build as before.
*/
static void GLSL_RunHelpers( void )
{
	if ( s_glslHelperJobs.size() >= 2 )
	{
		int processes = r_shaderCompileProcesses->integer;
		if ( processes < 0 )
			processes = Com_Clampi(1, 8, (int)std::thread::hardware_concurrency() / 2);
		s_glslCheckpoint = ri.Milliseconds();
		GLSL_LevelProgramsQueued((int)s_glslHelperJobs.size());
		GLSL_HelperCompile(s_glslHelperJobs, processes, GLSL_PresentStartupIfDue, GLSL_HelperLinked);
	}
	std::vector<glslHelperJob_t>().swap(s_glslHelperJobs);
}

// the wanted permutations of a family not cached yet, linked in rend2_glslc
static void GLSL_PrepareLazy( ShaderProgramBuilder& builder, Allocator& allocator, int family, const uint8_t *wanted )
{
	if ( !r_shaderCompileProcesses->integer )
		return;
	const GLSL_PermutationFilter prepare = { wanted, false, true };
	GLSL_LazyFamily(family).load(builder, allocator, prepare);
}

// External lightall keeps the parsed stages alongside the LightScene
// variant and its libraries. The two source copies alone exceed 512 KiB.
static size_t GLSL_ProgramScratchSize(size_t builtInBytes)
{
	return r_externalGLSL->integer ? 2 * 1024 * 1024 : builtInBytes;
}

// builds the wanted permutations of a family that are not loaded yet
static int GLSL_BuildLazy( int family, const uint8_t *wanted, bool batchPrepared = false )
{
	// a single program (GLSL_EnsureProgram) is compiled here
	const lazyFamily_t& lazyFamily = GLSL_LazyFamily(family);
	int numWanted = 0;
	for ( int i = 0; i < lazyFamily.count && numWanted < 2; ++i )
		numWanted += wanted[i] && !lazyFamily.programs[i].program;
	if (!numWanted)
		return 0;
	// May run inside a frame. Keep the program the renderer has bound.
	GLint previousProgram = 0;
	qglGetIntegerv(GL_CURRENT_PROGRAM, &previousProgram);
	Allocator allocator(GLSL_ProgramScratchSize(512 * 1024));
	ShaderProgramBuilder builder;
	if (!batchPrepared && numWanted >= 2)
	{
		GLSL_PrepareLazy(builder, allocator, family, wanted);
		GLSL_RunHelpers();
	}
	const GLSL_PermutationFilter filter = { wanted, false };
	const int built = lazyFamily.load(builder, allocator, filter);
	if (!batchPrepared)
		std::unordered_map<uint64_t, glslCacheEntry_t>().swap(s_glslPrebuilt);
	qglUseProgram(previousProgram);
	return built;
}


static std::unordered_map<shaderProgram_t *, shaderProgram_t> s_drawVariants[GLSLV_COUNT];
static std::vector<uint8_t> s_levelGeometryVariants;
static size_t s_numLevelGeometryShaders;	// shaders the level preparation has seen
static std::vector<uint8_t> s_lateGeometryChecked;	// per later shader, variant bits

static bool GLSL_LateGeometryVariantReady(const shader_t *shader, glslVariant_t variant);

bool GLSL_LevelGeometryVariantReady(const shader_t *shader, glslVariant_t variant)
{
	if (!shader)
		return false;
	if ((size_t)shader->index >= s_numLevelGeometryShaders)
		return GLSL_LateGeometryVariantReady(shader, variant);
	return (s_levelGeometryVariants[shader->index] & (1u << variant)) != 0;
}

void GLSL_ClearDrawVariants()
{
	s_levelGeometryVariants.clear();
	s_lateGeometryChecked.clear();
	s_numLevelGeometryShaders = 0;
	for (int i = 0; i < GLSLV_COUNT; ++i)
	{
		auto& variants = s_drawVariants[i];
		if (!variants.empty())
			GLSL_BindNullProgram();
		for (auto& entry : variants)
		{
			shaderProgram_t *program = &entry.second;
			entry.first->variants[i] = nullptr;
			s_glslPrograms.erase(std::remove(s_glslPrograms.begin(), s_glslPrograms.end(), program), s_glslPrograms.end());
			GLSL_DeleteGPUShader(program);
		}
		variants.clear();
	}
}

shaderProgram_t *GLSL_GetDrawVariant(shaderProgram_t *base, glslVariant_t variant)
{
	auto*& cached = base->variants[variant];
	if (cached)
		return cached->program ? cached : base;
	const int lastFamily = variant == GLSLV_MD3_INSTANCING ? LAZY_GENERIC :
        (variant == GLSLV_STONE_SURFACE || variant == GLSLV_NO_LOCAL_LIGHTS || variant == GLSLV_SSDM_MODEL)
		? LAZY_LIGHTALL : LAZY_REFRACTION;
	for (int f = LAZY_LIGHTALL; f <= lastFamily; ++f)
	{
		const lazyFamily_t& family = GLSL_LazyFamily(f);
		const uintptr_t address = reinterpret_cast<uintptr_t>(base);
		const uintptr_t begin = reinterpret_cast<uintptr_t>(family.programs);
		if (address < begin || address >= begin + family.count * sizeof(*base)) continue;
		GLint previousProgram = 0;
		qglGetIntegerv(GL_CURRENT_PROGRAM, &previousProgram);
		Allocator allocator(GLSL_ProgramScratchSize(1024 * 1024));
		ShaderProgramBuilder builder;
		auto& target = s_drawVariants[variant][base];
		GLSL_PermutationFilter filter = {};
		filter.variantDestination = &target;
		filter.variantIndex = (int)(base - family.programs);
		filter.variant = variant;
		family.load(builder, allocator, filter);
		target.voronoiFracturing = variant == GLSLV_STONE_GEOMETRY || variant == GLSLV_STONE_SURFACE;
		if (target.voronoiFracturing && target.program)
		{
			qglUseProgram(target.program);
			GLSL_SetUniformInt(&target, UNIFORM_VORONOIHEIGHT, TB_VORONOIHEIGHT);
		}
		qglUseProgram(previousProgram);
		target.variantBase = base;
		cached = &target;
		return target.program ? &target : base;
	}
	return base;
}

int GLSL_PrewarmMd3Variants(const std::vector<shaderProgram_t *>& bases)
{
	if (bases.size() > 1 && r_shaderCompileProcesses->integer && GLSL_HelperAvailable())
	{
		Allocator allocator(GLSL_ProgramScratchSize(1024 * 1024));
		ShaderProgramBuilder builder;
		shaderProgram_t scratch = {};
		GLSL_PermutationFilter prepare = {};
		prepare.prepare = true;
		prepare.variantDestination = &scratch;
		prepare.variant = GLSLV_MD3_INSTANCING;

		for (shaderProgram_t *base : bases)
		{
			for (int f = LAZY_LIGHTALL; f <= LAZY_GENERIC; ++f)
			{
				const lazyFamily_t& family = GLSL_LazyFamily(f);
				const uintptr_t address = reinterpret_cast<uintptr_t>(base);
				const uintptr_t begin = reinterpret_cast<uintptr_t>(family.programs);
				if (address < begin || address >= begin + family.count * sizeof(*base))
					continue;
				prepare.variantIndex = static_cast<int>(base - family.programs);
				family.load(builder, allocator, prepare);
				break;
			}
		}
		GLSL_RunHelpers();
	}

	int prepared = 0;
	for (shaderProgram_t *base : bases)
		prepared += GLSL_GetDrawVariant(base, GLSLV_MD3_INSTANCING) != base;

	std::unordered_map<uint64_t, glslCacheEntry_t>().swap(s_glslPrebuilt);
	return prepared;
}

bool GLSL_EnsureProgram( shaderProgram_t *program )
{
	if ( program->program )
		return true;
	if ( !s_glslLazy )
		return false;

	for ( int f = 0; f < LAZY_FAMILY_COUNT; ++f )
	{
		const lazyFamily_t& family = GLSL_LazyFamily(f);
		if ( program < family.programs || program >= family.programs + family.count )
			continue;
		const int index = (int)(program - family.programs);
		if ( !family.valid(index) )
			return false;

		const int start = ri.Milliseconds();
		std::vector<uint8_t> wanted(family.count, 0);
		wanted[index] = 1;
		GLSL_BuildLazy(f, wanted.data());
		s_glslOnDemand++;
		const int elapsed = ri.Milliseconds() - start;
		const printParm_t level = r_speeds->integer == 101 && elapsed >= 30 ? PRINT_ALL : PRINT_DEVELOPER;
		ri.Printf(level, "GLSL: built %s on demand in %d ms\n",
			program->name ? program->name : family.name, elapsed);
		return program->program != 0;
	}
	return false;
}

/*
Called once a frame (RE_BeginFrame): when a lightall debug view cvar is set or
cleared, the loaded lightall programs (and their silhouette POM twins) are
rebuilt with / without USE_LIGHTALL_DEBUG. The rest load on demand as before.
*/
void GLSL_UpdateLightallDebug( void )
{
	const bool wanted = GLSL_LightallDebugWanted();
	if ( wanted == s_lightallDebug )
		return;
	s_lightallDebug = wanted;
	R_IssuePendingRenderCommands();
	GLSL_ClearDrawVariants();

	std::vector<uint8_t> loaded(LIGHTDEF_COUNT, 0);
	int numLoaded = 0;
	for ( int i = 0; i < LIGHTDEF_COUNT; ++i )
	{
		if ( !tr.lightallShader[i].program )
			continue;
		loaded[i] = 1;
		numLoaded++;
		GLSL_DeleteGPUShader(&tr.lightallShader[i]);
		const int pomIndex = GLSL_PomSilhouetteLightallIndex(i);
		if ( pomIndex >= 0 )
			GLSL_DeleteGPUShader(&tr.lightallSilhouetteShader[pomIndex]);
	}
	s_glslPrograms.erase(std::remove_if(s_glslPrograms.begin(), s_glslPrograms.end(),
		[]( const shaderProgram_t *program ) { return !program->program; }), s_glslPrograms.end());
	if ( !numLoaded )
		return;

	const int start = ri.Milliseconds();
	GLSL_BuildLazy(LAZY_LIGHTALL, loaded.data());
	ri.Printf(PRINT_ALL, "GLSL: rebuilt %d lightall programs %s the debug views in %d ms\n",
		numLoaded, wanted ? "with" : "without", ri.Milliseconds() - start);
}

// Change the compile-time normal-view choice only between frames. Nonzero
// diagnostic views share the full program, so scrolling them does not rebuild.
void GLSL_UpdateVolumetricDebug( void )
{
	const bool wanted = r_volumetricFogSpecialize->integer && !r_volumetricFogDebug->integer;
	if (!R_VolumetricFroxelEnabled() || wanted == s_volumetricNormalView ||
		(!tr.volumetricInjectShader.program && !tr.volumetricInjectComputeShader.program))
		return;
	R_IssuePendingRenderCommands();
	GLSL_BindNullProgram();
	// Startup releases non-lazy binaries from RAM. Hydrate the bounded disk
	// cache for this rare mode switch, then release it again after rebuilding.
	if (s_glslCache.enabled) GLSL_CacheReadFile(true);
	shaderProgram_t *programs[] = { &tr.volumetricInjectShader, &tr.volumetricIntegrateShader,
		&tr.volumetricInjectSmallShader, &tr.volumetricInjectSmallComputeShader, &tr.volumetricMediaSmallComputeShader,
		&tr.volumetricInjectComputeShader, &tr.volumetricMediaComputeShader,
		&froxelDepthTilesShader, &froxelClassifyShader,
		&tr.volumetricIntegrateComputeShader, &tr.volumetricCompositeShader, &tr.volumetricDebugShader,
#ifdef REND2_SP
		&s_fogFixtureInject[0][0], &s_fogFixtureInject[0][1],
		&s_fogFixtureInject[1][0], &s_fogFixtureInject[1][1],
		&s_fogShaftInject[0], &s_fogShaftInject[1],
#endif
	};
	for (shaderProgram_t *program : programs) GLSL_DeleteGPUShader(program);
	s_glslPrograms.erase(std::remove_if(s_glslPrograms.begin(), s_glslPrograms.end(),
		[](const shaderProgram_t *program) { return !program->program; }), s_glslPrograms.end());
	const int start = ri.Milliseconds();
	Allocator allocator(4 * 1024 * 1024);
	ShaderProgramBuilder builder;
	const int count = GLSL_LoadGPUProgramVolumetric(builder, allocator);
	if (s_glslCache.enabled)
	{
		GLSL_CacheFlush();
		GLSL_CacheKeepLazyEntries();
	}
	ri.Printf(PRINT_ALL, "GLSL: rebuilt %d fog programs (%s) in %d ms\n", count,
		wanted ? "specialized normal view" : "general/debug", ri.Milliseconds() - start);
}

static void GLSL_LazyFlush( void )
{
	if ( !s_glslLazy )
		return;
	GLSL_WriteProfile();
	GLSL_CacheFlush();
}

// lightall permutation index of a draw, and its skeletal / vertex animated
// variants for stages that can be on a model (SelectShaderProgram)
static void GLSL_WantLightall( std::vector<uint8_t>& wanted, int index, bool model )
{
	const lazyFamily_t& family = GLSL_LazyFamily(LAZY_LIGHTALL);
	int variants[3] = { 0 };
	int numVariants = 1;
	if ( model )
	{
		variants[numVariants++] = LIGHTDEF_USE_SKELETAL_ANIMATION;
#ifdef REND2_SP_MD3
		variants[numVariants++] = LIGHTDEF_USE_VERTEX_ANIMATION;
#endif
	}
	for ( int v = 0; v < numVariants; ++v )
	{
		const int i = index | variants[v];
		if ( i < family.count && family.valid(i) )
			wanted[i] = 1;
	}
}

using LevelShaderPrograms = std::array<std::vector<uint8_t>, LAZY_FAMILY_COUNT>;
enum LevelShaderAnimation { LEVEL_STATIC, LEVEL_SKELETAL, LEVEL_VERTEX, LEVEL_ALL_ANIMATIONS };

static void GLSL_WantLevelProgram(LevelShaderPrograms& wanted, int family, int index)
{
	const lazyFamily_t& info = GLSL_LazyFamily(family);
	if (index >= 0 && index < info.count && info.valid(index))
		wanted[family][index] = 1;
}

static void GLSL_WantLevelStage(LevelShaderPrograms& wanted, const shader_t& shader,
	const shaderStage_t& stage, LevelShaderAnimation only = LEVEL_ALL_ANIMATIONS)
{
	const bool lightall = stage.glslShaderGroup == tr.lightallShader;
	const bool model = shader.lightmapIndex[0] < 0;
	const bool deform = shader.numDeforms && !ShaderRequiresCPUDeforms(&shader);
	const bool tcmod = stage.bundle[0].tcGen != TCGEN_TEXTURE || stage.bundle[0].numTexMods;
	const bool rgb = stage.rgbGen == CGEN_LIGHTING_DIFFUSE ||
		stage.alphaGen == AGEN_LIGHTING_SPECULAR || stage.alphaGen == AGEN_PORTAL;
	const bool velocity = tr.depthVelocityFbo || r_depthPrepass->integer;
	const int animations = model ?
#ifdef REND2_SP_MD3
		3 :
#else
		2 :
#endif
		1;
	const int first = only == LEVEL_ALL_ANIMATIONS ? LEVEL_STATIC : only;
	const int end = only == LEVEL_ALL_ANIMATIONS ? animations : only + 1;
	for (int anim = first; anim < end; ++anim)
	{
		if (!lightall)
		{
			int depth = deform ? GENERICDEF_USE_DEFORM_VERTEXES : 0;
			if (anim == LEVEL_SKELETAL)
				depth |= GENERICDEF_USE_SKELETAL_ANIMATION;
#ifdef REND2_SP_MD3
			if (anim == LEVEL_VERTEX)
				depth |= GENERICDEF_USE_VERTEX_ANIMATION;
#endif
			const int color = depth | (tcmod ? GENERICDEF_USE_TCGEN_AND_TCMOD : 0) |
				(rgb ? GENERICDEF_USE_RGBAGEN : 0);
			GLSL_WantLevelProgram(wanted, LAZY_GENERIC, depth);
			GLSL_WantLevelProgram(wanted, LAZY_GENERIC, color);
			GLSL_WantLevelProgram(wanted, LAZY_GENERIC, color | GENERICDEF_USE_FOG);
			if (anim == LEVEL_STATIC && shader.sort > SS_FOG &&
				!(stage.stateBits & (GLS_DEPTHMASK_TRUE | GLS_DEPTHTEST_DISABLE)))
			{
				GLSL_WantLevelProgram(wanted, LAZY_GENERIC, color | GENERICDEF_USE_PARTICLE_FADE);
				GLSL_WantLevelProgram(wanted, LAZY_GENERIC, color | GENERICDEF_USE_PARTICLE_FADE | GENERICDEF_USE_FOG);
			}
		}

		if (shader.fogPass)
		{
			int fog = deform ? FOGDEF_USE_DEFORM_VERTEXES : 0;
			if (anim == LEVEL_SKELETAL)
				fog |= FOGDEF_USE_SKELETAL_ANIMATION;
#ifdef REND2_SP_MD3
			if (anim == LEVEL_VERTEX)
				fog |= FOGDEF_USE_VERTEX_ANIMATION;
#endif
			GLSL_WantLevelProgram(wanted, LAZY_FOG, fog);
			GLSL_WantLevelProgram(wanted, LAZY_FOG, fog | FOGDEF_USE_FALLBACK_GLOBAL_FOG);
		}

		if (velocity && anim != LEVEL_VERTEX)
		{
			int depth = (deform ? VELOCITYDEF_USE_DEFORM_VERTEXES : 0) |
				(tcmod ? VELOCITYDEF_USE_TCGEN_AND_TCMOD : 0);
			if (anim == LEVEL_SKELETAL)
				depth |= VELOCITYDEF_USE_SKELETAL_ANIMATION;
			const int parallax = R_UseParallaxMapping() && lightall &&
				(stage.glslShaderIndex & LIGHTDEF_USE_PARALLAXMAP) &&
				(stage.glslShaderIndex & LIGHTDEF_LIGHTTYPE_MASK) ? VELOCITYDEF_USE_PARALLAXMAP : 0;
			if (tr.depthVelocityFbo)
				GLSL_WantLevelProgram(wanted, LAZY_VELOCITY, depth | parallax);
			if (r_depthPrepass->integer)
				GLSL_WantLevelProgram(wanted, LAZY_VELOCITY, depth | parallax | VELOCITYDEF_DEPTH_ONLY);
		}

		if (shader.useDistortion)
		{
			int refraction = (deform ? REFRACTIONDEF_USE_DEFORM_VERTEXES : 0) |
				(tcmod ? REFRACTIONDEF_USE_TCGEN_AND_TCMOD : 0) |
				(tr.linearLight ? REFRACTIONDEF_USE_SRGB_TRANSFORM : 0);
			if (anim == LEVEL_SKELETAL)
				refraction |= REFRACTIONDEF_USE_SKELETAL_ANIMATION;
#ifdef REND2_SP_MD3
			if (anim == LEVEL_VERTEX)
				refraction |= REFRACTIONDEF_USE_VERTEX_ANIMATION;
#endif
			GLSL_WantLevelProgram(wanted, LAZY_REFRACTION, refraction);
		}
	}

	if (only == LEVEL_ALL_ANIMATIONS && stage.ss)
	{
		const int sprite = R_SurfaceSpriteProgramFlags(shader.stages[0], stage.ss);
		for (int fog : { 0, (int)SSDEF_USE_FOG })
		{
			GLSL_WantLevelProgram(wanted, LAZY_SPRITES, sprite | fog);
			if (tr.depthVelocityFbo)
				GLSL_WantLevelProgram(wanted, LAZY_SPRITES, sprite | fog | SSDEF_VELOCITY);
			const int grass = (sprite & ~SSDEF_FACE_CAMERA) | SSDEF_AUTO_GRASS | fog;
			GLSL_WantLevelProgram(wanted, LAZY_SPRITES, grass);
			if (tr.depthVelocityFbo)
				GLSL_WantLevelProgram(wanted, LAZY_SPRITES, grass | SSDEF_VELOCITY);
		}
	}
}

// Programs one material needs in the variant; false: the variant is not for it.
static bool GLSL_WantGeometryMaterial(LevelShaderPrograms& material, const shader_t *shader, glslVariant_t variant)
{
	const bool relief = variant != GLSLV_PHONG;
	if (relief ? !shader->voronoiRelief :
		shader->lightmapIndex[0] >= 0 || shader->isSky || shader->numDeforms)
		return false;
	const bool geometry = variant != GLSLV_STONE_SURFACE;
	const LevelShaderAnimation animation = relief ? LEVEL_STATIC : LEVEL_SKELETAL;
	for (auto& programs : material)
		std::fill(programs.begin(), programs.end(), 0);

	for (const shaderStage_t *stage : shader->stages)
	{
		if (!stage || !stage->active)
			continue;
		if (geometry)
			GLSL_WantLevelStage(material, *shader, *stage, animation);
		if (stage->glslShaderGroup != tr.lightallShader)
			continue;
		const int index = R_UseParallaxMapping() ? stage->glslShaderIndex :
			stage->glslShaderIndex & ~LIGHTDEF_USE_PARALLAXMAP;
		const int anim = relief ? 0 : LIGHTDEF_USE_SKELETAL_ANIMATION;
		const int color = r_lightmap->integer && (index & LIGHTDEF_USE_LIGHTMAP) &&
			!(index & LIGHTDEF_USE_LIGHT_VERTEX) ? LIGHTDEF_USE_LIGHTMAP : index | anim;
		GLSL_WantLevelProgram(material, LAZY_LIGHTALL, color);
		if (geometry)
		{
			int depth = anim;
			if (stage->bundle[0].tcGen != TCGEN_TEXTURE || stage->bundle[0].numTexMods)
				depth |= LIGHTDEF_USE_TCGEN_AND_TCMOD;
			if ((index & LIGHTDEF_USE_PARALLAXMAP) && (index & LIGHTDEF_LIGHTTYPE_MASK))
				depth |= LIGHTDEF_USE_PARALLAXMAP | LIGHTDEF_USE_LIGHT_VERTEX;
			GLSL_WantLevelProgram(material, LAZY_LIGHTALL, depth);
		}
	}
	return true;
}

// Only use tessellation when depth, fog and color can all use its geometry.
static void GLSL_PrewarmGeometryVariants(glslVariant_t variant, Allocator *prepareAllocator = nullptr)
{
	LevelShaderPrograms material;
	const bool prepare = prepareAllocator != nullptr;
	LevelShaderPrograms queued;
	for (int f = 0; f < LAZY_SPRITES; ++f)
	{
		const int count = GLSL_LazyFamily(f).count;
		material[f].resize(count);
		if (prepare)
			queued[f].resize(count);
	}
	ShaderProgramBuilder builder;
	shaderProgram_t scratch = {};
	GLSL_PermutationFilter filter = {};
	filter.prepare = prepare;
	filter.variantDestination = &scratch;
	filter.variant = variant;
	for (int s = 0; s < tr.numShaders; ++s)
	{
		const shader_t *shader = tr.shaders[s];
		const bool geometry = variant != GLSLV_STONE_SURFACE;
		if (!GLSL_WantGeometryMaterial(material, shader, variant))
			continue;

		bool any = false;
		bool complete = true;
		for (int f = LAZY_LIGHTALL; f < LAZY_SPRITES; ++f)
		{
			const lazyFamily_t& family = GLSL_LazyFamily(f);
			for (int i = 0; i < family.count; ++i)
			{
				if (!material[f][i])
					continue;
				any = true;
				shaderProgram_t *base = &family.programs[i];
				if (prepare)
				{
					if (!queued[f][i] && !base->variants[variant])
					{
						queued[f][i] = 1;
						filter.variantIndex = i;
						family.load(builder, *prepareAllocator, filter);
					}
				}
				else if (GLSL_GetDrawVariant(base, variant) == base)
				{
					complete = false;
					ri.Printf(PRINT_DEVELOPER, "GLSL: %s: no geometry variant %d of %s program %d (%s)\n", shader->name,
						(int)variant, family.name, i, base->program ? base->name : "not built");
				}
			}
		}
		if (!prepare && any && complete && geometry)
			s_levelGeometryVariants[shader->index] |= 1u << variant;
	}
}

// A material registered after the level was prepared (the player's model comes
// with the spawn). Checked once: it uses the variant when other materials have
// already prepared every program it needs, nothing is built during the game.
static bool GLSL_LateGeometryVariantReady(const shader_t *shader, glslVariant_t variant)
{
	const uint8_t bit = 1u << variant;
	const size_t index = shader->index;
	if (s_levelGeometryVariants.size() <= index)
		s_levelGeometryVariants.resize(index + 1);
	if (s_lateGeometryChecked.size() <= index)
		s_lateGeometryChecked.resize(index + 1);
	if (s_lateGeometryChecked[index] & bit)
		return (s_levelGeometryVariants[index] & bit) != 0;
	s_lateGeometryChecked[index] |= bit;

	LevelShaderPrograms material;
	for (int f = 0; f < LAZY_SPRITES; ++f)
		material[f].resize(GLSL_LazyFamily(f).count);
	if (!GLSL_WantGeometryMaterial(material, shader, variant))
		return false;
	bool any = false;
	for (int f = LAZY_LIGHTALL; f < LAZY_SPRITES; ++f)
	{
		const lazyFamily_t& family = GLSL_LazyFamily(f);
		for (int i = 0; i < family.count; ++i)
		{
			if (!material[f][i])
				continue;
			any = true;
			const shaderProgram_t *prepared = family.programs[i].variants[variant];
			if (!prepared || !prepared->program)
			{
				ri.Printf(PRINT_DEVELOPER, "GLSL: %s came late: geometry variant %d of %s program %d is not prepared\n",
					shader->name, (int)variant, family.name, i);
				return false;
			}
		}
	}
	if (any)
		s_levelGeometryVariants[index] |= bit;
	return any;
}

void GLSL_PrewarmCubemapPrograms()
{
	if (!s_glslLazy || !r_shaderCompileProcesses->integer || !GLSL_HelperAvailable())
		return;

	const int start = ri.Milliseconds();
	std::vector<uint8_t> wanted(GLSL_LazyFamily(LAZY_LIGHTALL).count);
	std::vector<uint8_t> seen(tr.numShaders);
	for (int i = 0; i < tr.world->numsurfaces; ++i)
	{
		const shader_t *shader = tr.world->surfaces[i].shader;
		if (!shader || seen[shader->index])
			continue;

		seen[shader->index] = 1;
		for (const shaderStage_t *stage : shader->stages)
		{
			if (!stage || !stage->active || stage->glslShaderGroup != tr.lightallShader)
				continue;

			int color = stage->glslShaderIndex;
			if (!R_UseParallaxMapping())
				color &= ~LIGHTDEF_USE_PARALLAXMAP;

			GLSL_WantLightall(wanted, color, false);
			if (r_lightmap->integer && (color & LIGHTDEF_USE_LIGHTMAP) &&
				!(color & LIGHTDEF_USE_LIGHT_VERTEX))
				GLSL_WantLightall(wanted, LIGHTDEF_USE_LIGHTMAP, false);
		}
	}

	// Probe captures draw the BSP before end-of-registration can batch its links.
	GLSL_BuildLazy(LAZY_LIGHTALL, wanted.data());
	R_LoadProfilePrint("cubemap shader preparation", start);
}

/*
End of a level load: builds the lightall permutations the registered shader
stages can select (SelectShaderProgram), so they are not built while
playing, and saves what was built since the last save.
*/
void GLSL_EndRegistration( void )
{
	s_levelGeometryVariants.assign(tr.numShaders, 0);
	s_lateGeometryChecked.clear();
	s_numLevelGeometryShaders = tr.numShaders;
	const bool specialize = tr.world && r_lightallSpecialize->integer;
	const bool phong = tr.world && r_phongTessellation->integer &&
		r_phongTessMaxCharacters->integer > 0 && R_HasModernFeatures(MODERN_TESSELLATION);
	const bool md3 = tr.world && R_Md3InstancingEnabled();
	const bool stone = tr.world && r_voronoiFracturing->integer;
	if ( !s_glslLazy && !specialize && !phong && !md3 && !stone )
		return;

	s_level.active = tr.world != nullptr;
	const int start = ri.Milliseconds();
	const lazyFamily_t& family = GLSL_LazyFamily(LAZY_LIGHTALL);
	LevelShaderPrograms levelPrograms;
	for (int f = 0; f < LAZY_FAMILY_COUNT; ++f)
		levelPrograms[f].resize(GLSL_LazyFamily(f).count);
	std::vector<uint8_t>& wanted = levelPrograms[LAZY_LIGHTALL];
	for ( int s = 0; s < tr.numShaders; ++s )
	{
		const shader_t *shader = tr.shaders[s];
		for ( int st = 0; st < MAX_SHADER_STAGES; ++st )
		{
			const shaderStage_t *stage = shader->stages[st];
			if ( !stage || !stage->active )
				continue;
#ifdef REND2_CAPTURE_SP_ASSETS
			if (shader->lightmapIndex[0] < 0 && !shader->defaultShader && stage->glslShaderGroup == tr.lightallShader)
				ri.Printf(PRINT_ALL, "RECIPE S lightall %d %d %d %d %s\n", stage->glslShaderIndex, shader->lightmapIndex[0], shader->bspSnow, shader->noMipMaps, shader->name);
#endif
			if (s_glslLazy)
				GLSL_WantLevelStage(levelPrograms, *shader, *stage);
			if ( stage->glslShaderGroup != tr.lightallShader )
				continue;

			const int index = stage->glslShaderIndex;
			const int lightType = index & LIGHTDEF_LIGHTTYPE_MASK;
			// world surfaces are lightmap or vertex lit, models use the grid
			const bool model = lightType == LIGHTDEF_USE_LIGHT_VECTOR || lightType == 0;
			GLSL_WantLightall(wanted,
				R_UseParallaxMapping() ? index : index & ~LIGHTDEF_USE_PARALLAXMAP, model);

			// depth prepass and shadow maps: unlit, tcGen / tcMod, parallax
			// through the LIGHT_VERTEX bit
			int depth = 0;
			if ( stage->bundle[0].tcGen != TCGEN_TEXTURE || stage->bundle[0].numTexMods )
				depth |= LIGHTDEF_USE_TCGEN_AND_TCMOD;
			GLSL_WantLightall(wanted, depth, model);
			if ( R_UseParallaxMapping() && (index & LIGHTDEF_USE_PARALLAXMAP) && lightType )
				GLSL_WantLightall(wanted, depth | LIGHTDEF_USE_PARALLAXMAP | LIGHTDEF_USE_LIGHT_VERTEX, model);
		}
	}

	int numWanted = 0;
	for ( int i = 0; i < family.count; ++i )
		numWanted += wanted[i];
	const int hitsBefore = s_glslCache.hits;
	if ( s_glslLazy )
	{
		// Queue independent families together. This also lets the helper pool
		// link a single missing lightall alongside smaller programs.
		const bool batch = r_shaderCompileProcesses->integer && GLSL_HelperAvailable();
		if (batch)
		{
			Allocator allocator(GLSL_ProgramScratchSize(512 * 1024));
			ShaderProgramBuilder builder;
			for (int f = 0; f < LAZY_FAMILY_COUNT; ++f)
			{
				const lazyFamily_t& programs = GLSL_LazyFamily(f);
				for (int i = 0; i < programs.count; ++i)
				{
					if (levelPrograms[f][i] && !programs.programs[i].program)
					{
						GLSL_PrepareLazy(builder, allocator, f, levelPrograms[f].data());
						break;
					}
				}
			}
			GLSL_RunHelpers();
		}
		const int built = GLSL_BuildLazy(LAZY_LIGHTALL, wanted.data(), batch);
		ri.Printf(PRINT_ALL, "GLSL: %d lightall permutations for this level, %d built (%d from cache) in %d ms\n",
			numWanted, built, s_glslCache.hits - hitsBefore, ri.Milliseconds() - start);
		for (int f = LAZY_GENERIC; f < LAZY_FAMILY_COUNT; ++f)
		{
			const lazyFamily_t& levelFamily = GLSL_LazyFamily(f);
			const int buildStart = ri.Milliseconds();
			const int count = GLSL_BuildLazy(f, levelPrograms[f].data(), batch);
			ri.Printf(PRINT_DEVELOPER, "GLSL: level %s: %d built in %d ms\n",
				levelFamily.name, count, ri.Milliseconds() - buildStart);
		}
		if (batch)
			std::unordered_map<uint64_t, glslCacheEntry_t>().swap(s_glslPrebuilt);
	}

	if ( specialize || phong || md3 || stone )
	{
		const int variantStart = ri.Milliseconds();
		s_glslCache.fetchVariants = s_glslCache.enabled;
		// Linked base programs tell us which permutations use the light
		// mask. Share a helper batch with Phong and visit lightall once.
		std::vector<uint8_t> noLights(family.count);
		if (specialize)
		{
			for (int i = 0; i < family.count; ++i)
			{
				const shaderProgram_t& base = family.programs[i];
				noLights[i] = wanted[i] && base.program && !base.variants[GLSLV_NO_LOCAL_LIGHTS] &&
					base.uniforms[UNIFORM_LIGHTMASK] != -1;
			}
		}
		if ((phong || specialize) && r_shaderCompileProcesses->integer && GLSL_HelperAvailable())
		{
			Allocator allocator(GLSL_ProgramScratchSize(1024 * 1024));
			if (phong)
				GLSL_PrewarmGeometryVariants(GLSLV_PHONG, &allocator);
			if (std::find(noLights.begin(), noLights.end(), 1) != noLights.end())
			{
				ShaderProgramBuilder builder;
				shaderProgram_t scratch = {};
				GLSL_PermutationFilter prepare = { noLights.data(), false, true };
				prepare.variantDestination = &scratch;
				prepare.variant = GLSLV_NO_LOCAL_LIGHTS;
				family.load(builder, allocator, prepare);
			}
			GLSL_RunHelpers();
			R_LoadProfilePrint("renderer variant batch", variantStart);
		}
		if (phong)
		{
			const int phongStart = ri.Milliseconds();
			GLSL_PrewarmGeometryVariants(GLSLV_PHONG);
			R_LoadProfilePrint("renderer Phong variants", phongStart);
		}
		for (int i = 0; i < family.count; ++i)
			if (noLights[i])
				GLSL_GetDrawVariant(&family.programs[i], GLSLV_NO_LOCAL_LIGHTS);
		std::unordered_map<uint64_t, glslCacheEntry_t>().swap(s_glslPrebuilt);
		if ( stone )
		{
			GLSL_PrewarmGeometryVariants(GLSLV_STONE_SURFACE);
			if (R_HasModernFeatures(MODERN_TESSELLATION))
				GLSL_PrewarmGeometryVariants(GLSLV_STONE_GEOMETRY);
		}
		if ( md3 )
			R_PrewarmMd3InstanceShaders();
		s_glslCache.fetchVariants = false;
		R_LoadProfilePrint("renderer draw variants", variantStart);
	}
	if ( s_glslLazy )
		GLSL_WriteProfile();
	GLSL_CacheFlush();
	GLSL_CacheKeepLazyEntries();
}

static int GLSL_CountStartupPrograms()
{
	int count = 0;
	for (int i = 0; i < GENERICDEF_COUNT; ++i)
		count += GLSL_IsValidPermutationForGeneric(i) && GLSL_StartupWanted(LAZY_GENERIC, i) ? 1 : 0;
	const bool pom = GLSL_PomSilhouetteEnabled();
	for (int i = 0; i < LIGHTDEF_COUNT; ++i)
	{
		if (!GLSL_IsValidPermutationForLight(i & LIGHTDEF_LIGHTTYPE_MASK, i) ||
			!GLSL_StartupWanted(LAZY_LIGHTALL, i))
			continue;
		++count;
		if (pom && GLSL_PomSilhouetteLightallIndex(i) >= 0)
			++count;
	}
	for (int i = 0; i < FOGDEF_COUNT; ++i)
		count += GLSL_IsValidPermutationForFog(i) && GLSL_StartupWanted(LAZY_FOG, i) ? 1 : 0;
	for (int i = 0; i < VELOCITYDEF_COUNT; ++i)
		count += GLSL_IsValidPermutationForFog(i) && GLSL_StartupWanted(LAZY_VELOCITY, i) ? 1 : 0;
	for (int i = 0; i < SSDEF_COUNT; ++i)
		count += GLSL_IsValidPermutationForSprites(i) && GLSL_StartupWanted(LAZY_SPRITES, i) ? 1 : 0;
	for (int i = 0; i < REFRACTIONDEF_COUNT; ++i)
		count += GLSL_StartupWanted(LAZY_REFRACTION, i) ? 1 : 0;
	count += MOTIONBLURDEF_COUNT + RAINLENSDEF_COUNT + RAINLENSCOMPOSITE_COUNT;
	if (R_WaterSurfaceResourcesEnabled())
		count += (WATERDEF_COUNT >> (R_SSRResourcesEnabled() ? 0 : 2)) >> (R_WaterTessellationAvailable() ? 0 : 1);
	if (R_WaterFoamResourcesEnabled())
		++count;
	// GL 4.3 kernels: water depth contacts, Forward+ and froxel cluster builds
	if (r_waterInteraction && r_waterInteraction->integer &&
		R_HasModernFeatures(MODERN_COMPUTE | MODERN_IMAGE_LOAD_STORE | MODERN_SSBO))
		++count;
	if (R_HasModernFeatures(MODERN_COMPUTE | MODERN_SSBO))
		count += 1 + (R_VolumetricFroxelEnabled() ? 1 : 0);
	// atmosphere LUTs (3) + composite (GLSL_LoadGPUProgramAtmosphere)
	count += 4;
	// noise, march, resolve, composite, shadow map (GLSL_LoadGPUProgramClouds)
	if (R_CloudsEnabled())
		count += 5;
	if (pom)
		count += POMSDEF_DEPTH_COUNT + 2;
	// Texture color (2), shadows (2), downscale/bokeh (2), tonemap/luminance (4),
	// highpass/SSAO (2), foliage field (2), depth/gaussian blur (4), glow/bloom (3),
	// weather (4), real weather ripple injection/update (2).
	count += 27;
	if (R_RockEdgeResources())
		count += 2;
	if (R_WeatherWetnessPersistenceEnabled())
		++count;
	if (R_AOResourcesEnabled())
		count += 8;
	if (R_ScreenSpaceResourcesEnabled())
	{
		count += 2;
		if (R_SSRResourcesEnabled()) count += R_SSROpaqueResourcesEnabled() ? (2 + SSRDEF_COUNT + 6) : 2;
		if (R_SSGIResourcesEnabled()) count += 9;
		if (R_SkinSSSResourcesEnabled()) count += 3;
	}
	// composite + debug, and the compute injection / media / integration or
	// the raster injection / integration (GLSL_LoadGPUProgramVolumetric)
	if (R_VolumetricFroxelEnabled())
	{
		const int media = R_VolumetricComputeAvailable() && r_volumetricSelfShadow->integer ? 1 : 0;
		count += 4 + media;
		if (R_LiquidsAvailable() && r_volumetricFogSpecialize->integer && !r_volumetricFogDebug->integer)
			count += 1 + media;
	}
	if (R_RtSceneWanted())
		count += 3 + (R_RtShadowsSunEnabled() ? 1 : 0) + (R_RtShadowsLightsEnabled() ? 1 : 0);
	if (r_cubeMapping->integer) ++count;
	if (r_diffuseIBL->integer) count += 2;
	if (r_smaa->integer) count += 4;
	return count;
}

// Ray traced shadows (tr_rtshadows.cpp): the trace over the BVH buffers, the
// resolve / temporal pass and the filter. ssr_common.glsl is their library
// (view reconstruction, noise).
static int GLSL_LoadGPUProgramRtShadows(
	ShaderProgramBuilder& builder,
	Allocator& scratchAlloc )
{
	if (!R_RtSceneWanted())
		return 0;

	Allocator allocator(scratchAlloc.Base(), scratchAlloc.GetSize());
	const GPUProgramDesc *programDesc =
		LoadProgramSource("rt_shadows", allocator, fallback_rt_shadowsProgram);
	const uint32_t attribs = ATTR_POSITION | ATTR_TEXCOORD0;
	int numPrograms = 0;

	auto configure = [&]( shaderProgram_t *sp )
	{
		qglUseProgram(sp->program);
		GLSL_SetUniformInt(sp, UNIFORM_RTDEPTHMAP, TB_COLORMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SCREENDEPTHMAP, TB_LIGHTMAP);
		GLSL_SetUniformInt(sp, UNIFORM_RTCASCADEMAP, TB_DELUXEMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SSRTRACEMAP, TB_SHADOWMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SSRHISTORYMAP, TB_CUBEMAP);
		GLSL_SetUniformInt(sp, UNIFORM_SSRHISTORYGEOMMAP, TB_ENVBRDFMAP);
		GLSL_SetUniformInt(sp, UNIFORM_VELOCITYMAP, TB_SSAOMAP);
		// the trace has no trace map: the buffers take its units
		GLSL_SetUniformInt(sp, UNIFORM_RTSTATICBUFFER, TB_SHADOWMAP);
		GLSL_SetUniformInt(sp, UNIFORM_RTDYNAMICBUFFER, TB_SHADOWMAPARRAY);
		qglUseProgram(0);
		++numPrograms;
	};
	auto load = [&]( shaderProgram_t *sp, const char *name, const char *defines )
	{
		if ( !GLSL_LoadGPUShader(builder, sp, name, attribs, NO_XFB_VARS,
				defines, *programDesc, nullptr) )
		{
			ri.Error(ERR_FATAL, "Could not load %s shader!", name);
		}
		GLSL_InitUniforms(sp);
		configure(sp);
		GLSL_FinishGPUShader(sp);
	};
	// GL 4.3: the fragment block compiled as a compute kernel (RT_COMPUTE). False leaves sp empty
	// and the raster trace is used.
	auto loadCompute = [&]( shaderProgram_t *sp, const char *name, const char *defines )
	{
		const uint32_t features = MODERN_COMPUTE | MODERN_SSBO | MODERN_IMAGE_LOAD_STORE;
		if ( !R_HasModernFeatures(features) )
			return;
		for ( size_t i = 0; i < programDesc->numShaders; ++i )
		{
			const GPUShaderDesc& fragment = programDesc->shaders[i];
			if ( fragment.type != GPUSHADER_FRAGMENT )
				continue;
			std::vector<char> source(16384 + strlen(fragment.source) + strlen(defines));
			if ( !GLSL_GetShaderHeader(GL_COMPUTE_SHADER, defines, nullptr,
					fragment.firstLineNumber, source.data(), source.size()) )
				return;
			Q_strcat(source.data(), source.size(), fragment.source);
			// GLSL_InitComputeShader supplies the version directive itself.
			const char *body = strchr(source.data(), '\n');
			if ( body && GLSL_InitComputeShader(sp, name, body + 1, features) )
				configure(sp);
			else
				ri.Printf(PRINT_WARNING, "%s: the GL 4.3 ray traced shadow kernel failed, the raster trace is used\n", name);
			return;
		}
	};

	if (R_RtShadowsSunEnabled())
		load(&tr.rtShadowShader[0], "rt_shadow_sun", "#define RT_TRACE\n");
	if (R_RtShadowsLightsEnabled())
		load(&tr.rtShadowShader[1], "rt_shadow_lights", "#define RT_TRACE\n#define RT_LIGHTS\n");
	load(&tr.rtShadowShader[2], "rt_shadow_resolve", "#define RT_RESOLVE\n");
	load(&tr.rtShadowShader[3], "rt_shadow_filter", "#define RT_FILTER\n");
	load(&tr.rtShadowShader[4], "rt_shadow_linearize", "#define RT_LINEARIZE\n");
	if (R_RtShadowsSunEnabled())
	{
		loadCompute(&tr.rtShadowShader[5], "rt_shadow_classify_sun",
			"#define RT_COMPUTE\n#define RT_CLASSIFY\n#define RT_GROUP_X 8\n#define RT_GROUP_Y 8\n");
		loadCompute(&tr.rtShadowShader[7], "rt_shadow_trace_list_sun",
			"#define RT_COMPUTE\n#define RT_TRACE_LIST\n#define RT_GROUP_X 64\n#define RT_GROUP_Y 1\n");
	}
	if (R_RtShadowsLightsEnabled())
	{
		loadCompute(&tr.rtShadowShader[6], "rt_shadow_classify_lights",
			"#define RT_COMPUTE\n#define RT_CLASSIFY\n#define RT_LIGHTS\n#define RT_GROUP_X 8\n#define RT_GROUP_Y 8\n");
		loadCompute(&tr.rtShadowShader[8], "rt_shadow_trace_list_lights",
			"#define RT_COMPUTE\n#define RT_TRACE_LIST\n#define RT_LIGHTS\n#define RT_GROUP_X 64\n#define RT_GROUP_Y 1\n");
	}
	return numPrograms;
}

// every startup loader; GLSL_LoadGPUShaders runs them for real and, before
// that, as the dry run for rend2_glslc
static void GLSL_RunStartupLoaders( ShaderProgramBuilder& builder, Allocator& allocator,
	int& numGen, int& numLight, int& numEtc )
{
	numGen += GLSL_LoadGPUProgramGeneric(builder, allocator, GLSL_StartupFilter(LAZY_GENERIC));
	numLight += GLSL_LoadGPUProgramLightAll(builder, allocator, GLSL_StartupFilter(LAZY_LIGHTALL));
	numEtc += GLSL_LoadGPUProgramFogPass(builder, allocator, GLSL_StartupFilter(LAZY_FOG));
	numEtc += GLSL_LoadGPUProgramVelocityPass(builder, allocator, GLSL_StartupFilter(LAZY_VELOCITY));
	numEtc += GLSL_LoadGPUProgramPomSilhouette(builder, allocator);
	numEtc += GLSL_LoadGPUProgramRefraction(builder, allocator, GLSL_StartupFilter(LAZY_REFRACTION));
	numEtc += GLSL_LoadGPUProgramWaterSurface(builder, allocator);
	numEtc += GLSL_LoadGPUProgramGlass(builder, allocator);
	numEtc += GLSL_LoadGPUProgramTextureColor(builder, allocator);
	numEtc += GLSL_LoadGPUProgramPShadow(builder, allocator);
	numEtc += GLSL_LoadGPUProgramVShadow(builder, allocator);
	numEtc += GLSL_LoadGPUProgramDownscale4x(builder, allocator);
	numEtc += GLSL_LoadGPUProgramBokeh(builder, allocator);
	numEtc += GLSL_LoadGPUProgramTonemap(builder, allocator);
	numEtc += GLSL_LoadGPUProgramCalcLuminanceLevel(builder, allocator);
	numEtc += GLSL_LoadGPUProgramHighPass(builder, allocator);
	numEtc += GLSL_LoadGPUProgramSSAO(builder, allocator);
	numEtc += GLSL_LoadGPUProgramScreenSpaceAO(builder, allocator);
	numEtc += GLSL_LoadGPUProgramMotionBlur(builder, allocator);
	numEtc += GLSL_LoadGPUProgramRainLens(builder, allocator);
	numEtc += GLSL_LoadGPUProgramFxUpgrades(builder, allocator);
	numEtc += GLSL_LoadGPUProgramSSDM(builder, allocator);
	numEtc += GLSL_LoadGPUProgramRockEdge(builder, allocator);
	numEtc += GLSL_LoadGPUProgramScreenSpace(builder, allocator);
	numEtc += GLSL_LoadGPUProgramRtShadows(builder, allocator);
	numEtc += GLSL_LoadGPUProgramVolumetric(builder, allocator);
	numEtc += GLSL_LoadGPUProgramAtmosphere(builder, allocator);
	numEtc += GLSL_LoadGPUProgramClouds(builder, allocator);
	numEtc += GLSL_LoadGPUProgramFoliageField(builder, allocator);
	numEtc += GLSL_LoadGPUProgramWeatherWetness(builder, allocator);
	numEtc += GLSL_LoadGPUProgramWeatherRipple(builder, allocator);
	numEtc += GLSL_LoadGPUProgramWaterFoamField(builder, allocator);
	numEtc += GLSL_LoadGPUProgramWaterInteractionField(builder, allocator);
	numEtc += GLSL_LoadGPUProgramForwardPlusCluster(allocator);
	if (R_SmokeShadowsEnabled() || R_SmokeSunShadowsEnabled())
	{
		char defines[128];
		Com_sprintf(defines, sizeof(defines), "#define MAX_SMOKE_SHADOW_CASTERS %d\n#define SMOKE_SHADOW_LAYERS %d\n",
			MAX_SMOKE_SHADOW_CASTERS, SMOKE_SHADOW_LAYERS);
		if (GLSL_LoadComputeProgram(&tr.smokeShadowShader, "smoke_shadow",
				fallback_smoke_shadowProgram, defines, allocator, MODERN_IMAGE_LOAD_STORE))
			++numEtc;
	}
	if (r_cubeMapping->integer || r_glassSurface->integer)
		numEtc += GLSL_LoadGPUProgramPrefilterEnvMap(builder, allocator);
	if (r_diffuseIBL->integer)
		numEtc += GLSL_LoadGPUProgramDiffuseIrradiance(builder, allocator);
	numEtc += GLSL_LoadGPUProgramDepthBlur(builder, allocator);
	numEtc += GLSL_LoadGPUProgramGaussianBlur(builder, allocator);
	numEtc += GLSL_LoadGPUProgramDynamicGlowUpsample(builder, allocator);
	numEtc += GLSL_LoadGPUProgramDynamicGlowDownsample(builder, allocator);
	numEtc += GLSL_LoadGPUProgramBloomPrefilter(builder, allocator);
	numEtc += GLSL_LoadGPUProgramSurfaceSprites(builder, allocator, GLSL_StartupFilter(LAZY_SPRITES));
	numEtc += GLSL_LoadGPUProgramWeather(builder, allocator);
	numEtc += GLSL_LoadGPUProgramWaterParticles(builder, allocator);
	if (r_smaa->integer)
		numEtc += GLSL_LoadGPUProgramSMAA(builder, allocator);

}

// Linking or loading a program binary does not guarantee the driver has built
// its compute pipeline. Prime both injection paths before gameplay can select
// them. A zero-sized froxel grid exits before reading media or writing images.
static void GLSL_PrewarmFogCompute()
{
	if ( !tr.volumetricInjectComputeShader.program )
		return;

	const GLuint slot = uniformBlocksInfo[UNIFORM_BLOCK_VOLUMETRIC_FOG].slot;
	GLint previousBuffer = 0;
	qglGetIntegeri_v(GL_UNIFORM_BUFFER_BINDING, slot, &previousBuffer);
	if ( previousBuffer )
		return;

	const int start = ri.Milliseconds();
	GLint previousProgram = 0;
	qglGetIntegerv(GL_CURRENT_PROGRAM, &previousProgram);
	const VolumetricFogBlock empty = {};
	GLuint buffer = 0;
	qglGenBuffers(1, &buffer);
	qglBindBuffer(GL_UNIFORM_BUFFER, buffer);
	qglBufferData(GL_UNIFORM_BUFFER, sizeof(empty), &empty, GL_STATIC_DRAW);
	qglBindBufferBase(GL_UNIFORM_BUFFER, slot, buffer);

	const GLuint programs[] = {
		tr.volumetricInjectComputeShader.program,
		tr.volumetricInjectSmallComputeShader.program
	};
	for ( GLuint program : programs )
	{
		if ( !program )
			continue;
		qglUseProgram(program);
		qglDispatchCompute(1, 1, 1);
		GLSL_PresentStartupIfDue();
	}
	qglFinish();

	qglUseProgram(previousProgram);
	qglBindBufferBase(GL_UNIFORM_BUFFER, slot, 0);
	qglBindBuffer(GL_UNIFORM_BUFFER, glState.currentGlobalUBO);
	qglDeleteBuffers(1, &buffer);
	R_LoadProfilePrint("renderer froxel warm-up", start);
}

void GLSL_LoadGPUShaders()
{
	// liquid media (r_volumetricWater): fixed for the lifetime of these programs
	R_LiquidsLatchPrograms();
#if 0
	// vertex size = 48 bytes
	VertexFormat bspVertexFormat = {
		{
			{ 3, false, GL_FLOAT, false, 0 }, // position
			{ 2, false, GL_HALF_FLOAT, false, 12 }, // tc0
			{ 2, false, GL_HALF_FLOAT, false, 16 }, // tc1
			{ 2, false, GL_HALF_FLOAT, false, 20 }, // tc2
			{ 2, false, GL_HALF_FLOAT, false, 24 }, // tc3
			{ 2, false, GL_HALF_FLOAT, false, 28 }, // tc4
			{ 4, false, GL_UNSIGNED_INT_2_10_10_10_REV, true, 32 }, // tangent
			{ 4, false, GL_UNSIGNED_INT_2_10_10_10_REV, true, 36 }, // normal
			{ 4, false, GL_FLOAT, false, 40 }, // color
			{ 4, false, GL_UNSIGNED_INT_2_10_10_10_REV, true, 44 }, // light dir
		}
	};

	// vertex size = 32 bytes
	VertexFormat rectVertexFormat = {
		{
			{ 3, false, GL_FLOAT, false, 0 }, // position
			{ 2, false, GL_HALF_FLOAT, false, 12 }, // tc0
			{ 4, false, GL_FLOAT, false, 16 } // color
		}
	};

	// vertex size = 32 bytes
	VertexFormat g2VertexFormat = {
		{
			{ 3, false, GL_FLOAT, false, 0 }, // position
			{ 2, false, GL_HALF_FLOAT, false, 12 }, // tc0
			{ 4, false, GL_UNSIGNED_INT_2_10_10_10_REV, true, 16 }, // tangent
			{ 4, false, GL_UNSIGNED_INT_2_10_10_10_REV, true, 20 }, // normal
			{ 4, true,  GL_UNSIGNED_BYTE, false, 24 }, // bone indices
			{ 4, false, GL_UNSIGNED_BYTE, true, 28 }, // bone weights
		}
	};

	// vertex size = 44 bytes
	VertexFormat md3VertexFormat = {
		{
			{ 3, false, GL_FLOAT, false, 0 }, // position
			{ 2, false, GL_HALF_FLOAT, false, 12 }, // tc0
			{ 4, false, GL_UNSIGNED_INT_2_10_10_10_REV, true, 16 }, // tangent
			{ 4, false, GL_UNSIGNED_INT_2_10_10_10_REV, true, 20 }, // normal
			{ 3, false,p GL_FLOAT, false, 24 }, // pos2
			{ 4, false, GL_UNSIGNED_INT_2_10_10_10_REV, true, 36 }, // tangent
			{ 4, false, GL_UNSIGNED_INT_2_10_10_10_REV, true, 40 }, // normal
		}
	};
#endif

	ri.Printf(PRINT_ALL, "------- GLSL_InitGPUShaders -------\n");

	R_IssuePendingRenderCommands();

	int startTime = ri.Milliseconds();

	Allocator allocator(GLSL_ProgramScratchSize(512 * 1024));
	ShaderProgramBuilder builder;
	GLSL_LazyBegin();
	s_lightallDebug = GLSL_LightallDebugWanted();
	s_startupProgramsTotal = GLSL_CountStartupPrograms();
	s_parallelShaderCompile = ri.GL_ExtensionSupported("GL_ARB_parallel_shader_compile") ||
		ri.GL_ExtensionSupported("GL_KHR_parallel_shader_compile");
	ri.Printf(PRINT_ALL, "GLSL parallel shader compile: %s\n",
		s_parallelShaderCompile ? "available" : "unavailable");
	s_startupProgramsDone = 0;
	s_startupSplashImage = R_FindImageFile("menu/splash", IMGTYPE_COLORALPHA, IMGFLAG_NONE);
	if (!s_startupSplashImage)
		s_startupSplashImage = tr.defaultImage;
	s_startupLastPresent = ri.Milliseconds();
	GLSL_DrawStartupProgress(0);
	GLSL_CacheBegin();

	// the programs not cached yet are linked in rend2_glslc first
	if ( r_shaderCompileProcesses->integer && GLSL_HelperAvailable() )
	{
		const int dryRunStart = ri.Milliseconds();
		s_glslDryRun = true;
		int ignored[3] = {};
		GLSL_RunStartupLoaders(builder, allocator, ignored[0], ignored[1], ignored[2]);
		GLSL_DryRunEnd();
		ri.Printf(PRINT_DEVELOPER, "GLSL: %d programs not cached (dry run %d ms)\n",
			(int)s_glslHelperJobs.size(), ri.Milliseconds() - dryRunStart);
		GLSL_RunHelpers();
	}

	int numGenShaders = 0;
	int numLightShaders = 0;
	int numEtcShaders = 0;
	GLSL_RunStartupLoaders(builder, allocator, numGenShaders, numLightShaders, numEtcShaders);
	std::unordered_map<uint64_t, glslCacheEntry_t>().swap(s_glslPrebuilt);
	const int keysStart = ri.Milliseconds();
	GLSL_LazyCollectKeys(builder, allocator);
	const int keysTime = ri.Milliseconds() - keysStart;
	GLSL_CacheEnd();
	GLSL_PrewarmFogCompute();
	if (s_startupProgramsDone != s_startupProgramsTotal)
		ri.Printf(PRINT_WARNING, "GLSL startup progress: expected %d programs, loaded %d\n",
			s_startupProgramsTotal, s_startupProgramsDone);
	GLSL_DrawStartupProgress(100);
	s_startupProgramsTotal = 0;
	s_startupSplashImage = nullptr;

	ri.Printf(PRINT_ALL, "loaded %i GLSL shaders (%i gen %i light %i etc) in %5.2f seconds\n",
		numGenShaders + numLightShaders + numEtcShaders, numGenShaders, numLightShaders,
		numEtcShaders, (ri.Milliseconds() - startTime) / 1000.0);
	if ( s_glslCache.enabled )
		ri.Printf(PRINT_ALL, "GLSL cache: %i from %s, %i compiled and stored, %i rejected, %.1f MB\n",
			s_glslCache.hits, GLSL_CACHE_FILE, s_glslCache.stored, s_glslCache.rejected,
			s_glslCache.fileSize / (1024.0 * 1024.0));
	else
		ri.Printf(PRINT_ALL, "GLSL cache: off (%s)\n",
			r_shaderProgramCache->integer ? "no GL_ARB_get_program_binary" : "r_shaderProgramCache 0");
	if ( s_glslLazy )
		ri.Printf(PRINT_ALL, "GLSL lazy permutations: %d keys kept in %d ms, %d binaries in memory\n",
			(int)s_glslLazyKeys.size(), keysTime, (int)s_glslCache.entries.size());
}

void GLSL_ShutdownGPUShaders(void)
{
	int i;

	GLSL_ClearDrawVariants();
	// what was built or bound since the last level load
	GLSL_LazyFlush();
	s_glslLazy = false;
	std::unordered_set<uint64_t>().swap(s_glslLazyKeys);
	std::unordered_map<uint64_t, glslCacheEntry_t>().swap(s_glslCache.entries);

	R_LiquidsUnlatchPrograms();
	s_glslPrograms.clear();
	std::unordered_map<uint64_t, std::unordered_set<std::string>>().swap(s_glslIdentifierSets);

	ri.Printf(PRINT_ALL, "------- GLSL_ShutdownGPUShaders -------\n");

	for ( int i = 0; i < ATTR_INDEX_MAX; i++ )
		qglDisableVertexAttribArray(i);

	GLSL_BindNullProgram();

	GLSL_DeleteGPUShader(&tr.ssdmCaptureShader);
	GLSL_DeleteGPUShader(&tr.rockEdgeCaptureShader);
	GLSL_DeleteGPUShader(&tr.rockEdgeCompositeShader);
	for (int j=0;j<4;++j) GLSL_DeleteGPUShader(&tr.ssdmShader[j]);
	GLSL_LevelProgressEnd();
	GLSL_DeleteGPUShader(&tr.splashScreenShader);

	for ( i = 0; i < GENERICDEF_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.genericShader[i]);

	for (i = 0; i < REFRACTIONDEF_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.refractionShader[i]);

	for (auto& program : tr.glassShader)
		GLSL_DeleteGPUShader(&program);

	for (i = 0; i < WATERDEF_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.waterSurfaceShader[i]);

	for (i = 0; i < TEXCOLORDEF_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.textureColorShader[i]);

	for ( i = 0; i < FOGDEF_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.fogShader[i]);

	for (i = 0; i < VELOCITYDEF_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.velocityShader[i]);

	for ( i = 0; i < LIGHTDEF_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.lightallShader[i]);

	// silhouette POM, only loaded with r_pomSilhouette
	for ( i = 0; i < POMSDEF_LIGHTALL_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.lightallSilhouetteShader[i]);
	for ( i = 0; i < POMSDEF_DEPTH_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.pomSilhouetteDepthShader[i]);
	for ( i = 0; i < 2; i++)
		GLSL_DeleteGPUShader(&tr.fogSilhouetteShader[i]);

	GLSL_DeleteGPUShader(&tr.pshadowShader);
	GLSL_DeleteGPUShader(&tr.volumeShadowShader);
	GLSL_DeleteGPUShader(&tr.down4xShader);
	GLSL_DeleteGPUShader(&tr.bokehShader);

	for (i = 0; i < 2; ++i)
		GLSL_DeleteGPUShader(&tr.tonemapShader[i]);

	for ( i = 0; i < 2; i++)
		GLSL_DeleteGPUShader(&tr.calclevels4xShader[i]);

	for (int i = 0; i < 3; ++i)
		GLSL_DeleteGPUShader(&tr.gameplayExposureShader[i]);

	GLSL_DeleteGPUShader(&tr.highpassShader);
	GLSL_DeleteGPUShader(&tr.ssaoShader);

	for ( i = 0; i < 2; i++)
	{
		GLSL_DeleteGPUShader(&tr.gtaoDepthShader[i]);
		GLSL_DeleteGPUShader(&tr.gtaoShader[i]);
		GLSL_DeleteGPUShader(&tr.gtaoDenoiseShader[i]);
	}
	GLSL_DeleteGPUShader(&tr.aoCompositeShader);
	GLSL_DeleteGPUShader(&tr.aoDebugShader);

	for ( i = 0; i < MOTIONBLURDEF_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.motionBlurShader[i]);

	for ( i = 0; i < RAINLENSDEF_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.rainLensShader[i]);
	for ( i = 0; i < RAINLENSCOMPOSITE_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.rainLensCompositeShader[i]);
	for ( i = 0; i < 2; i++ )
		GLSL_DeleteGPUShader(&tr.fxDistortionShader[i]);
	GLSL_DeleteGPUShader(&tr.fxParticleShader);
	GLSL_DeleteGPUShader(&tr.fxParticleSimShader);

	GLSL_DeleteGPUShader(&tr.volumetricInjectShader);
#ifdef REND2_SP
	for (auto &programs : s_fogFixtureInject)
		for (auto &program : programs)
			GLSL_DeleteGPUShader(&program);
	for (auto &program : s_fogShaftInject)
		GLSL_DeleteGPUShader(&program);
#endif
	GLSL_DeleteGPUShader(&tr.volumetricIntegrateShader);
	GLSL_DeleteGPUShader(&tr.smokeShadowShader);
	GLSL_DeleteGPUShader(&tr.volumetricInjectComputeShader);
	GLSL_DeleteGPUShader(&tr.volumetricInjectSmallShader);
	GLSL_DeleteGPUShader(&tr.volumetricInjectSmallComputeShader);
	GLSL_DeleteGPUShader(&tr.volumetricMediaSmallComputeShader);
	GLSL_DeleteGPUShader(&tr.volumetricMediaComputeShader);
	GLSL_DeleteGPUShader(&froxelDepthTilesShader);
	GLSL_DeleteGPUShader(&froxelClassifyShader);
	GLSL_DeleteGPUShader(&tr.volumetricIntegrateComputeShader);
	GLSL_DeleteGPUShader(&tr.volumetricCompositeShader);
	GLSL_DeleteGPUShader(&tr.volumetricDebugShader);
	GLSL_DeleteGPUShader(&tr.atmosphereTransmittanceShader);
	GLSL_DeleteGPUShader(&tr.atmosphereMultiScatterShader);
	GLSL_DeleteGPUShader(&tr.atmosphereSkyViewShader);
	GLSL_DeleteGPUShader(&tr.atmosphereCompositeShader);
	GLSL_DeleteGPUShader(&tr.cloudNoiseShader);
	GLSL_DeleteGPUShader(&tr.cloudMarchShader);
	GLSL_DeleteGPUShader(&tr.cloudResolveShader);
	GLSL_DeleteGPUShader(&tr.cloudCompositeShader);
	GLSL_DeleteGPUShader(&tr.cloudShadowShader);
	GLSL_DeleteGPUShader(&tr.foliageFieldShader);
	GLSL_DeleteGPUShader(&tr.foliageFieldDebugShader);
	GLSL_DeleteGPUShader(&tr.weatherWetnessShader);
	GLSL_DeleteGPUShader(&tr.waterFoamFieldShader);
	GLSL_DeleteGPUShader(&tr.waterInteractionFieldShader);
	GLSL_DeleteGPUShader(&tr.waterIntersectionComputeShader);
	GLSL_DeleteGPUShader(&tr.spriteCullShader);
	GLSL_DeleteGPUShader(&tr.forwardPlusClusterShader);
	GLSL_DeleteGPUShader(&tr.froxelLightClusterShader);
	for ( i = 0; i < (int)ARRAY_LEN(tr.rtShadowShader); i++ )
		GLSL_DeleteGPUShader(&tr.rtShadowShader[i]);

	for ( i = 0; i < 2; i++)
		GLSL_DeleteGPUShader(&tr.screenHiZShader[i]);
	for ( i = 0; i < 2; i++ )
		GLSL_DeleteGPUShader(&tr.ssrDownsampleShader[i]);
	for ( i = 0; i < SSRDEF_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.ssrTraceShader[i]);
	GLSL_DeleteGPUShader(&tr.ssrResolveShader);
	GLSL_DeleteGPUShader(&tr.ssrRadianceShader);
	GLSL_DeleteGPUShader(&tr.ssrUpsampleShader);
	GLSL_DeleteGPUShader(&tr.ssrTemporalShader);
	GLSL_DeleteGPUShader(&tr.ssrCompositeShader);
	GLSL_DeleteGPUShader(&tr.ssrCompositeFusedShader[0]);
	GLSL_DeleteGPUShader(&tr.ssrCompositeFusedShader[1]);
	GLSL_DeleteGPUShader(&tr.ssrDebugShader);
	GLSL_DeleteGPUShader(&tr.ssgiSourceShader);
	for ( i = 0; i < SSGIDEF_COUNT; i++)
		GLSL_DeleteGPUShader(&tr.ssgiTraceShader[i]);
	GLSL_DeleteGPUShader(&tr.ssgiTemporalShader);
	GLSL_DeleteGPUShader(&tr.ssgiDenoiseShader[0]);
	GLSL_DeleteGPUShader(&tr.ssgiDenoiseShader[1]);
	GLSL_DeleteGPUShader(&tr.ssgiDenoiseGuideShader);
	GLSL_DeleteGPUShader(&tr.ssgiCompositeShader);
	GLSL_DeleteGPUShader(&tr.ssgiDebugShader);
	for ( int i = 0; i < SKINSSSDEF_COUNT; i++ )
		GLSL_DeleteGPUShader(&tr.skinSSSShader[i]);

	for ( i = 0; i < 2; i++)
		GLSL_DeleteGPUShader(&tr.depthBlurShader[i]);

	GLSL_DeleteGPUShader(&tr.prefilterEnvMapShader);
	GLSL_DeleteGPUShader(&tr.probeAverageShader);
	GLSL_DeleteGPUShader(&tr.diffuseIrradianceShader);

	for (i = 0; i < 2; ++i)
		GLSL_DeleteGPUShader(&tr.gaussianBlurShader[i]);

	GLSL_DeleteGPUShader(&tr.dglowDownsample);
	GLSL_DeleteGPUShader(&tr.dglowUpsample);
	GLSL_DeleteGPUShader(&tr.bloomPrefilter);

	for (i = 0; i < SSDEF_COUNT; ++i)
		GLSL_DeleteGPUShader(&tr.spriteShader[i]);

	GLSL_DeleteGPUShader(&tr.weatherUpdateShader);
	GLSL_DeleteGPUShader(&tr.weatherUpdateSplashShader);
	GLSL_DeleteGPUShader(&tr.weatherShader);
	GLSL_DeleteGPUShader(&tr.weatherSplashShader);
	GLSL_DeleteGPUShader(&tr.weatherSplashSurfaceShader);
	GLSL_DeleteGPUShader(&tr.weatherRippleImpulseShader);
	GLSL_DeleteGPUShader(&tr.weatherRippleUpdateShader);
	GLSL_DeleteGPUShader(&tr.waterParticleShader);

	GLSL_DeleteGPUShader(&tr.smaaEdgeShader);
	GLSL_DeleteGPUShader(&tr.smaaBlendShader);
	GLSL_DeleteGPUShader(&tr.smaaResolveShader);
	GLSL_DeleteGPUShader(&tr.smaaTemporalResolveShader);

	glState.currentProgram = 0;
	qglUseProgram(0);
}

void GLSL_BindProgram(shaderProgram_t * program)
{
	if(!program)
	{
		GLSL_BindNullProgram();
		return;
	}

	// a lazy permutation selected for the first time (r_shaderProgramLazy)
	if (!program->program)
		GLSL_EnsureProgram(program);

	if(r_logFile->integer)
	{
		// don't just call LogComment, or we will get a call to va() every frame!
		GLimp_LogComment(va("--- GL_BindProgram( %s ) ---\n", program->name));
	}

	if(glState.currentProgram != program)
	{
		qglUseProgram(program->program);
		glState.currentProgram = program;
		program->used = true;
		backEnd.pc.c_glslShaderBinds++;
	}

	// r_g2DualQuatCompare 2: the bone slots of this frame hold matrices
	if (program->g2SkinLinearLocation)
	{
		const int linear = R_G2SkinFormat() ? 0 : 1;
		if (program->g2SkinLinear != linear)
		{
			qglUniform1i(program->g2SkinLinearLocation - 1, linear);
			program->g2SkinLinear = linear;
		}
	}
}

/*
glslusage [all|reset]: loaded GLSL programs per family and how many of them
were bound since they were loaded (or the last reset); "all" also lists the
bound programs.
*/
void GLSL_Usage_f( void )
{
	if ( ri.Cmd_Argc() > 1 && !Q_stricmp(ri.Cmd_Argv(1), "reset") )
	{
		for ( shaderProgram_t *program : s_glslPrograms )
			program->used = false;
		return;
	}
	const bool listAll = ri.Cmd_Argc() > 1 && !Q_stricmp(ri.Cmd_Argv(1), "all");
	struct familyUsage_t { int loaded, used; };
	std::vector<std::pair<std::string, familyUsage_t>> families;
	int loaded = 0, used = 0;
	for ( shaderProgram_t *program : s_glslPrograms )
	{
		if ( !program->program || !program->name )
			continue;
		const char *underscore = strchr(program->name, '_');
		const std::string family = underscore ?
			std::string(program->name, underscore - program->name) : std::string(program->name);
		auto it = std::find_if(families.begin(), families.end(),
			[&]( const std::pair<std::string, familyUsage_t>& f ) { return f.first == family; });
		if ( it == families.end() )
		{
			families.push_back({ family, { 0, 0 } });
			it = families.end() - 1;
		}
		it->second.loaded++;
		loaded++;
		if ( program->used )
		{
			it->second.used++;
			used++;
			if ( listAll )
				ri.Printf(PRINT_ALL, "  %s\n", program->name);
		}
	}
	for ( const auto& f : families )
		ri.Printf(PRINT_ALL, "%-28s %4d used of %4d\n", f.first.c_str(), f.second.used, f.second.loaded);
	ri.Printf(PRINT_ALL, "GLSL usage: %d of %d programs bound, %d built on demand\n",
		used, loaded, s_glslOnDemand);
}


void GLSL_BindNullProgram(void)
{
	if(r_logFile->integer)
	{
		GLimp_LogComment("--- GL_BindNullProgram ---\n");
	}

	if(glState.currentProgram)
	{
		qglUseProgram(0);
		glState.currentProgram = NULL;
	}
}

void GLSL_VertexAttribsState(uint32_t stateBits, VertexArraysProperties *vertexArraysOut)
{
	VertexArraysProperties vertexArraysLocal;
	VertexArraysProperties *vertexArrays = vertexArraysOut;

	if ( !vertexArrays )
	{
		vertexArrays = &vertexArraysLocal;
	}

	if ( tess.useInternalVBO )
	{
		CalculateVertexArraysProperties(stateBits, vertexArrays);
		for ( int i = 0; i < vertexArrays->numVertexArrays; i++ )
		{
			int attributeIndex = vertexArrays->enabledAttributes[i];
			vertexArrays->offsets[attributeIndex] += backEndData->currentFrame->dynamicVboCommitOffset;
		}
	}
	else
	{
		CalculateVertexArraysFromVBO(stateBits, glState.currentVBO, vertexArrays);
	}

	GLSL_VertexAttribPointers(vertexArrays);

}

void GL_VertexArraysToAttribs(
	vertexAttribute_t *attribs,
	size_t attribsCount,
	const VertexArraysProperties *vertexArrays)
{
	assert(attribsCount == ATTR_INDEX_MAX);

	static const struct
	{
		int numComponents;
		GLboolean integerAttribute;
		GLenum type;
		GLboolean normalize;
	} attributes[ATTR_INDEX_MAX] = {
		{ 3, GL_FALSE, GL_FLOAT, GL_FALSE }, // position
		{ 2, GL_FALSE, GL_FLOAT, GL_FALSE }, // tc0
		{ 2, GL_FALSE, GL_FLOAT, GL_FALSE }, // tc1
		{ 2, GL_FALSE, GL_FLOAT, GL_FALSE }, // tc2
		{ 2, GL_FALSE, GL_FLOAT, GL_FALSE }, // tc3
		{ 2, GL_FALSE, GL_FLOAT, GL_FALSE }, // tc4
		{ 4, GL_FALSE, GL_UNSIGNED_INT_2_10_10_10_REV, GL_TRUE }, // tangent
		{ 4, GL_FALSE, GL_UNSIGNED_INT_2_10_10_10_REV, GL_TRUE }, // normal
		{ 4, GL_FALSE, GL_FLOAT, GL_FALSE }, // color
		{ 4, GL_FALSE, GL_UNSIGNED_INT_2_10_10_10_REV, GL_TRUE }, // light direction
		{ 4, GL_TRUE,  GL_UNSIGNED_BYTE, GL_FALSE }, // bone indices
		{ 4, GL_FALSE, GL_UNSIGNED_BYTE, GL_TRUE }, // bone weights
		// pos2 exists in both games (silhouette POM shell data in MP / world)
		{ 3, GL_FALSE, GL_FLOAT, GL_FALSE }, // pos2
#ifdef REND2_SP_MD3
		{ 4, GL_FALSE, GL_UNSIGNED_INT_2_10_10_10_REV, GL_TRUE }, // tangent2
		{ 4, GL_FALSE, GL_UNSIGNED_INT_2_10_10_10_REV, GL_TRUE }, // normal2
#endif // REND2_SP
		{ 3, GL_FALSE, GL_FLOAT, GL_FALSE }, // Ghoul2 center of rotation
	};

	for ( int i = 0; i < vertexArrays->numVertexArrays; i++ )
	{
		int attributeIndex = vertexArrays->enabledAttributes[i];
		vertexAttribute_t& attrib = attribs[i];

		attrib.vbo = glState.currentVBO;
		attrib.index = attributeIndex;
		attrib.numComponents = attributes[attributeIndex].numComponents;
		// Ghoul2 reuses the otherwise unused pos2 slot for one geometry crease
		// weight. MD3 animation and POM keep their three-component positions.
		if (attributeIndex == ATTR_INDEX_POSITION2 && vertexArrays->sizes[attributeIndex] == sizeof(float))
			attrib.numComponents = 1;
		attrib.integerAttribute = attributes[attributeIndex].integerAttribute;
		attrib.type = attributes[attributeIndex].type;
		attrib.normalize = attributes[attributeIndex].normalize;
		attrib.stride = vertexArrays->strides[attributeIndex];
		attrib.offset = vertexArrays->offsets[attributeIndex];
		attrib.stepRate = vertexArrays->stepRates[attributeIndex];
	}
}

void GLSL_VertexAttribPointers(const VertexArraysProperties *vertexArrays)
{
	// don't just call LogComment, or we will get a call to va() every frame!
	if (r_logFile->integer)
	{
		GLimp_LogComment("--- GL_VertexAttribPointers() ---\n");
	}

	vertexAttribute_t attribs[ATTR_INDEX_MAX] = {};
	GL_VertexArraysToAttribs(attribs, ARRAY_LEN(attribs), vertexArrays);
	GL_VertexAttribPointers(vertexArrays->numVertexArrays, attribs);
}


shaderProgram_t *GLSL_GetGenericShaderProgram(const shaderStage_t *pStage)
{
	int shaderAttribs = 0;

	/*if ( pStage->alphaTestType != ALPHA_TEST_NONE )
		shaderAttribs |= GENERICDEF_USE_ALPHA_TEST;*/

	if (backEnd.currentEntity->e.renderfx & (RF_DISINTEGRATE1 | RF_DISINTEGRATE2))
		shaderAttribs |= GENERICDEF_USE_RGBAGEN;

	if (backEnd.currentEntity->e.renderfx & RF_DISINTEGRATE2)
		shaderAttribs |= GENERICDEF_USE_DEFORM_VERTEXES;

	switch (pStage->rgbGen)
	{
		case CGEN_LIGHTING_DIFFUSE_ENTITY:
			if (backEnd.projection2D || (backEnd.refdef.rdflags & RDF_NOWORLDMODEL))
				shaderAttribs |= GENERICDEF_USE_RGBAGEN;
			break;
		case CGEN_LIGHTING_DIFFUSE:
			shaderAttribs |= GENERICDEF_USE_RGBAGEN;
			break;
		default:
			break;
	}

	switch (pStage->alphaGen)
	{
		case AGEN_LIGHTING_SPECULAR:
		case AGEN_PORTAL:
			shaderAttribs |= GENERICDEF_USE_RGBAGEN;
			break;
		default:
			break;
	}

	// froxel height fog: also outside the fog volumes (RB_VolumetricHeightFogSurface)
	if ((tess.fogNum || RB_VolumetricHeightFogSurface(tess.shader->sort)) &&
		pStage->adjustColorsForFog != ACFF_NONE &&
		r_drawfog->integer &&
		!tess.shader->isSky)
		shaderAttribs |= GENERICDEF_USE_FOG;

	// r_volumetricWater: the froxel fog of the blends the legacy fog leaves out
	// (RB_LiquidFogBlendMask, the same test as RB_IterateStagesGeneric)
	vec4_t liquidFogMask;
	if (!(shaderAttribs & GENERICDEF_USE_FOG) &&
		(tess.fogNum || RB_VolumetricHeightFogSurface(tess.shader->sort)) &&
		!tess.shader->fogPass &&
		r_drawfog->integer &&
		RB_LiquidFogBlendMask(pStage, tess.shader, liquidFogMask))
		shaderAttribs |= GENERICDEF_USE_FOG;

	// sprite particle lighting (r_particleLighting): the field lookup is part of
	// the froxel fog code (RB_ParticleLightNeedsFogProgram)
	if (!backEnd.depthFill && RB_ParticleLightNeedsFogProgram(tess.shader, pStage))
		shaderAttribs |= GENERICDEF_USE_FOG;

	if (pStage->bundle[0].tcGen != TCGEN_TEXTURE)
	{
		shaderAttribs |= GENERICDEF_USE_TCGEN_AND_TCMOD;
	}

	if (tess.shader->numDeforms && !ShaderRequiresCPUDeforms(tess.shader))
	{
		shaderAttribs |= GENERICDEF_USE_DEFORM_VERTEXES;
	}
#ifdef REND2_SP_MD3
	if (glState.vertexAnimation)
	{
		shaderAttribs |= GENERICDEF_USE_VERTEX_ANIMATION;
	}
#endif // REND2_SP
	if (glState.skeletalAnimation)
	{
		shaderAttribs |= GENERICDEF_USE_SKELETAL_ANIMATION;
	}

	if (pStage->bundle[0].numTexMods)
	{
		shaderAttribs |= GENERICDEF_USE_TCGEN_AND_TCMOD;
	}

	if (backEnd.currentEntity == &backEnd.entityFlare)
	{
		shaderAttribs |= GENERICDEF_USE_FLARE_TEST;
	}

	/*if (pStage->glow)
	{
		shaderAttribs |= GENERICDEF_USE_GLOW_BUFFER;
	}*/

	if (!(shaderAttribs & ~(GENERICDEF_USE_FOG | GENERICDEF_USE_TCGEN_AND_TCMOD)) &&
		RB_ParticleFadeStage(tess.shader, pStage))
	{
		shaderAttribs |= GENERICDEF_USE_PARTICLE_FADE;
		// Reuse the fog-capable particle program across volume transitions.
		// In a froxel view the unfogged stage already selects fog mode 2.
		const int fogVariant = shaderAttribs | GENERICDEF_USE_FOG;
		if (tr.genericShader[fogVariant].drawAttribs && RB_VolumetricFogMode(tess.shader->sort) != 0)
			shaderAttribs = fogVariant;
	}
	return &tr.genericShader[shaderAttribs];
}
