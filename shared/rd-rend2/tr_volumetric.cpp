/*
===========================================================================
Copyright (C) 2013 - 2016, OpenJK contributors

This file is part of the OpenJK source code.

OpenJK is free software; you can redistribute it and/or modify it
under the terms of the GNU General Public License version 2 as
published by the Free Software Foundation.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program; if not, see <http://www.gnu.org/licenses/>.
===========================================================================
*/

// Froxel volumetric fog (r_volumetricFog 2), see docs/rend2-volumetric-fog.md.
//
// r_volumetricFog 1 (legacy) ray marches the static light grid per fogged
// surface. Mode 2 keeps the same media (the BSP fog volumes, their colors and
// depthForOpaque) but lights it with a camera aligned froxel volume:
//
//   inject     per froxel: extinction of the fog volumes containing it and
//              the light scattered towards the camera: baked light grid
//              without the sun, the sun (cascaded shadow maps) and the
//              dynamic lights (their shadow maps), Henyey-Greenstein phase.
//              Temporally filtered with the reprojected previous volume.
//   integrate  front to back along every froxel column: in-scattering and
//              transmittance up to the far side of each slice (Beer-Lambert,
//              the same discretisation as the legacy ray march).
//   composite  one full screen pass after the opaque layers (sort <= SS_FOG):
//              scene * transmittance + in-scattering at the depth buffer.
//              Transparent surfaces keep their fog pass / in-shader fog, with
//              the volume looked up at the fragment instead of ray marched.
//
// GL 4.3 (r_gl43) uses compute injection and column integration. GL 3.2
// keeps layered raster injection and one integration draw per slice.
//
// Only the main view of the first world scene of a frame uses the volume;
// portals, mirrors, sky portals, the LA goggles and other scenes use the
// legacy fog path.

#include "tr_local.h"
#include "tr_lightscene_pilot.h"
#include "tr_lightscene.h"
#include "tr_fogbeams.h"
#ifdef REND2_SP
#include "lightscene_local_math.h"
#include <yyjson.h>
#include <unordered_map>
#endif
#include "tr_volparticle_storage.h"
#include "tr_volumetric_blocks.h"
#include "tr_weather.h"
#include "tr_pbr_contract.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <functional>
#include <vector>

cvar_t *r_volumetricFogAccent, *r_volumetricFogAccentMute;

#define FROXEL_NEAR 8.0f
#define FROXEL_AUTO_FAR 4096.0f

float R_VolumetricConfiguredFarZ(void)
{
	return Q_max(r_volumetricFogFar->value > 0.0f ? r_volumetricFogFar->value : FROXEL_AUTO_FAR,
		FROXEL_NEAR * 4.0f);
}

// camera changes between two frames that invalidate the history
#define FROXEL_CUT_DISTANCE 256.0f
#define FROXEL_CUT_COS_ANGLE 0.2588f	// 75 degrees
#define FROXEL_CUT_FOV 0.15f			// relative

// r_volumetricFogQuality 0, 1, 2: screen pixels per froxel and depth slices.
// Starting points, see docs/rend2-volumetric-fog.md (profiling).
static const int froxelQualityGridScale[] = { 16, 8, 8 };
static const int froxelQualitySlices[] = { 32, 48, 64 };

struct froxelState_t
{
	qboolean resources;
	qboolean computeAvailable;	// limits of the current resource dimensions
	qboolean rgb;				// RGB extinction (r_volumetricFogRGBExtinction, latched)
	int width, height, depth;

	// the volume of this frame
	qboolean frameActive;		// injected and integrated this frame
	qboolean frameUsable;		// lookups allowed this frame (built or frozen)
	int frameScene;				// scene of the frame that owns the volume
	int builtFrameNumber;
	qboolean built;				// GPU passes of this frame ran
	int current;				// froxelInjectImage written this frame
	bool frameParticleLight;
	qboolean frameHeightFog;	// the volume of this frame has media outside the BSP fog
								// volumes: the height fog or local fog volumes

	// the last froxelInjectImage the GPU passes actually wrote: the history
	// must not be an image whose build was skipped (never initialized or stale)
	int builtVolumeFrame;
	int builtVolumeImage;

	// the camera of the volume in froxelInjectImage[current]
	qboolean hasVolume;
	int volumeFrameNumber;
	const world_t *world;
	matrix_t viewProjection;
	vec3_t origin;
	vec3_t forward;
	float fovX, fovY;
	float nearZ, farZ;
	int debug;
	unsigned int mediumKey;
	unsigned localHistoryCuts;
	int cameraLiquid;			// LIQUID_* class at the camera (r_volumetricWater), -1 = none
	unsigned int frameIndex;

	// frozen froxel camera (r_volumetricFogFreeze)
	qboolean frozen;
	FogShaftGroups shaftGroupsReady, frozenShaftGroups;
	VolumetricFogBlock frozenBlock;
};

static froxelState_t s_vf;
static void R_FogBlocksRegister( void );
static void R_FogBlocksShutdown( void );
// Matches the Liquids block installed by RB_UpdateVolumetricConstants for
// this backend view; never select a bounded program from another view's data.
static int s_viewLiquidCount;

qboolean R_VolumetricComputeAvailable( void )
{
	if ( !s_vf.resources || !R_HasModernFeatures(MODERN_COMPUTE | MODERN_IMAGE_LOAD_STORE | MODERN_SSBO) )
		return qfalse;
	// the block lists use storage bindings up to 7
	if ( glRefConfig.maxShaderStorageBufferBindings < 8 )
		return qfalse;
	if ( glRefConfig.maxImageUnits < 6 || glRefConfig.maxComputeImageUniforms < 6 ||
		glRefConfig.maxComputeWorkGroupInvocations < 64 ||
		glRefConfig.maxComputeWorkGroupSize[0] < 8 ||
		glRefConfig.maxComputeWorkGroupSize[1] < 8 ||
		glRefConfig.maxComputeWorkGroupSize[2] < 1 ||
		(s_vf.width + 7) / 8 > glRefConfig.maxComputeWorkGroupCount[0] ||
		(s_vf.height + 7) / 8 > glRefConfig.maxComputeWorkGroupCount[1] ||
		s_vf.depth > glRefConfig.maxComputeWorkGroupCount[2] )
		return qfalse;

	GLint samplers = 0, combinedSamplers = 0, blocks = 0;
	qglGetIntegerv(GL_MAX_COMPUTE_TEXTURE_IMAGE_UNITS, &samplers);
	qglGetIntegerv(GL_MAX_COMBINED_TEXTURE_IMAGE_UNITS, &combinedSamplers);
	qglGetIntegerv(GL_MAX_COMPUTE_UNIFORM_BLOCKS, &blocks);
	// Stage limits count active samplers, not the largest global TMU index.
	return (qboolean)(samplers >= (s_vf.rgb ? 16 : 15) &&
		combinedSamplers > (s_vf.rgb ? TB_FROXELEXTINCTION : TB_LIGHTCOOKIES) && blocks >= 3);
}

#define FROXEL_LIGHTS_PER_CLUSTER	32
constexpr uint32_t FROXEL_LIST_OFFSET_LIMIT = 1u << 24;
#define FROXEL_LIGHT_TEXELS			5	// must match volumetric_inject.glsl / volumetric_debug.glsl

// glsl/fplus_cluster.glsl LightRange (std430)
struct froxelGpuRange_t
{
	uint32_t box[4];
	float sphere[4];
	float frontPlane[4];
	float shapeMinReach[4];
	float shapeMax[4];
	float shapeRight[4];
	float shapeUp[4];
	float shapeNormal[4];
};
static_assert(sizeof(froxelGpuRange_t) == 128, "froxel GPU light-range ABI");

static int R_VolumetricLightTileSize( void )
{
	const int n = r_volumetricFogLightTile->integer;
	if ( n == 0 )
	{
		constexpr int fineTile = 4;
		const uint64_t width = (s_vf.width + fineTile - 1) / fineTile;
		const uint64_t height = (s_vf.height + fineTile - 1) / fineTile;
		const uint64_t texels = width * height * s_vf.depth * (1 + FROXEL_LIGHTS_PER_CLUSTER);
		if ( texels < FROXEL_LIST_OFFSET_LIMIT && texels <= (uint64_t)glRefConfig.maxTextureBufferSize &&
			r_volumetricFogLightCompute->integer && tr.froxelLightClusterShader.program &&
			R_HasModernFeatures(MODERN_COMPUTE | MODERN_SSBO) )
			return fineTile;
		return 8;
	}
	return (n <= 5) ? 4 : ((n >= 12) ? 16 : 8);
}

// dynamic light lists of the froxels (R_VolumetricBuildLightLists): GL objects
// created with the froxel resources, deleted by R_ShutdownVolumetric
static struct
{
	GLuint lightBuffers[MAX_FRAMES];
	GLuint listBuffers[MAX_FRAMES];
	GLuint rangeBuffers[MAX_FRAMES];		// GL 4.3: froxelGpuRange_t records
	GLuint counterBuffers[MAX_FRAMES];	// GL 4.3: compact list allocator
	image_t lightImages[MAX_FRAMES];	// buffer textures, bound like images
	image_t listImages[MAX_FRAMES];
	int listCapacity;					// uints, headers plus worst-case indexes
	int lightSlot;						// buffers of this frame
	qboolean hasLights;					// this frame's volume has light lists
	qboolean verifyPending;				// r_vfogLightVerify: next compute-built view
	std::vector<uint32_t> lightCounts;
	std::vector<uint32_t> lightCursor;
	std::vector<uint32_t> lightList;

	// r_vfogLightStats: the last main view that had lights
	struct
	{
		int lights;				// point / spot lights touching the volume
		int tileSize;			// froxels per tile side
		int clusters;
		int nonEmptyClusters;
		int lightRefs;			// light / cluster pairs kept
		int maxPerCluster;
		int overflowClusters;	// clusters that hit FROXEL_LIGHTS_PER_CLUSTER
		int overflowRefs;		// light / cluster pairs dropped
		double emitterMsec;		// CPU time extracting fog-only material emitters
		double buildMsec;		// CPU preparation (+ binning in fallback mode)
		qboolean gpuBuild;		// cluster lists built by fplus_cluster.glsl
	} stats;
} s_vfl;

cvar_t *r_vfogAccentLibrary;

namespace {
struct FogUploadCounts {
	int selected, filtered, outside, waitingShadow, uploaded;
};
FogUploadCounts localFogUploads[4];
int localFogFrame = -1;
enum FogLightIsolation { FogAllLights, FogAuthoredLights, FogGameplayLights, FogWithoutStatic };
enum FogLightSource { FogGameplay, FogAuthored, FogMap, FogMaterial, FogHybrid, FogLightSourceCount };
int fogLightUploads[FogLightSourceCount][4];
struct FogHybridCounts
{
	int seen, disabled, outside, muted, noShadow, noCookie, overBudget;
};
FogHybridCounts fogHybridCounts;
constexpr int FogHybridMaxLights = 4;
constexpr int FogAccentReferenceMax = 32;
cvar_t *fogAccentBudget;
struct FogAccentReport {
	const LightScenePilot *pilot;
	const char *reason;
	int gpu;
	float scale;
};
FogAccentReport fogAccentReports[ARRAY_LEN(lightScenePilots)];
int numFogAccentReports;
unsigned fogAccentHistory;
const char *fogAccentMode;
struct FogLibraryReport {
	unsigned stamp = 0;
	const char *reason = nullptr;
	float score = 0, scale = 0, reach = 0;
	int rank = 0, gpu = -1;
	vec3_t rgb{};
};
struct FogLibrarySelection {
	uint64_t generation = 0;
	int frame = -1, budget = 0;
	vec3_t eye{}, forward{};
	float fovX = 0, fovY = 0;
	std::array<int, FogAccentReferenceMax> sources{};
	int count = 0;
};
const LightScene::FogAccentLibrary *fogLibraryReport;
std::vector<FogLibraryReport> fogLibraryReports;
unsigned fogLibraryStamp;
FogLibrarySelection fogLibrarySelection;
double fogLibrarySelectMsec;
bool fogBaselineSuppressed;
int fogIsolation;
enum FogAudit { FogAuditOff, FogAuditNoBaked, FogAuditBakedOnly, FogAuditAuthoredOnly, FogAuditMuteAuthored };
int fogAudit;
int fogAuditMuted;
bool fogSceneOwner;
int fogProbeFrame = -1;
int fogProbeInput = -1;
vec2_t fogProbeCoord;

struct FogInputSetting {
	const char *suffix, *initial, *help;
	cvar_t *cv;
};
FogInputSetting fogInputs[] = {
	{"Bsp", "1", "Original BSP light grid, including its classified baked sun"},
	{"Sh", "0", "Prepared LightScene 27L SH field (zero outside coverage)"},
	{"Scene", "0", "Direct RC lamps with the Fog channel and their authored fogScale"},
	{"Accent", "0", "Local fog accents from the 27E pilot or 27F library, with a smooth distance limit"},
	{"Sun", "1", "Independent live sun within validated cascade coverage"},
	{"Fx", "1", "Live EFX lights, including FillLight"},
	{"Gameplay", "1", "Other game-submitted dynamic and saber lights"},
	{"Placed", "0", "Lights placed in the session, including the 27H fixtures"},
	{"AutoLtc", "0", "Automatic BSP area lights, collected for fog only"},
	{"Map", "0", "Explicit maps/<map>.arealights.json descriptions"},
	{"Glow", "0", "Glow material stages"},
	{"Emissive", "0", "Explicit emitter stages and material descriptions"},
	{"SurfaceLight", "0", "Standalone compiler surfacelight and its color"},
	{"Additive", "0", "Intrinsic additive-only material stages"},
	{"ModelBeams", "0", "27K verified SP light shells, independent linear fog gain"},
};
static_assert(ARRAY_LEN(fogInputs) == FogInputCount, "fog input table");
const char *fogGeometryNames[] = {"World", "Patch", "Brush", "Model"};
cvar_t *fogMix, *fogShOrder, *fogLocalLights, *localSceneSurfaces;
cvar_t *fogGeometry[FogGeometryCount];
struct FogMixCounts {
	int candidates, uploaded, budget;
};
FogMixCounts fogMixCounts[FogInputCount];

FogInput FogMaterialInput(int flags)
{
	const int index = FogInputGlow - 1 + ((flags & FogMaterialMask) >> FogMaterialShift);
	return index >= FogInputGlow && index <= FogInputAdditive ? FogInput(index) : FogInputCount;
}

void R_FogMixStatus_f();
#ifdef REND2_SP
void BeamRegister(cvar_t *(*get)(const char *, const char *, int, const char *));
void BeamShutdown();
void FixtureBeamRegister(cvar_t *(*get)(const char *, const char *, int, const char *));
void FixtureBeamShutdown();
#endif


bool FogUploadCurrent()
{
	return backEndData && localFogFrame >= 0 && s_vf.frameUsable &&
		backEndData->realFrameNumber - localFogFrame <= 1 &&
		r_volumetricFog->integer == 2 && r_depthPrepass->integer &&
		r_drawfog->integer && !R_CompareOff(RC_VOLUMETRICFOG);
}
}

bool R_FogMixActive() { return fogMix && fogMix->integer == 1; }
bool R_FogLocalLightsEnabled()
{
	return !R_FogMixActive() || !fogLocalLights || fogLocalLights->integer != 0;
}

bool R_LocalSceneSurfacesEnabled()
{
	return !localSceneSurfaces || localSceneSurfaces->integer != 0;
}

float R_FogMixGain(FogInput input)
{
	if (input != FogInputBsp && input != FogInputSh && input != FogInputSun &&
		!R_FogLocalLightsEnabled())
		return 0.f;
	return R_FogMixRequestedGain(input);
}

float R_FogMixRequestedGain(FogInput input)
{
	if (!R_FogMixActive() || input < 0 || input >= FogInputCount)
		return 0.f;
	const float gain = fogInputs[input].cv->value;
	return std::isfinite(gain) ? Q_max(0.f, gain) : 0.f;
}
bool R_FogMixGeometry(FogGeometry geometry)
{
	return R_FogMixActive() && fogGeometry[geometry]->integer != 0;
}
int R_FogMixShOrder() { return fogShOrder && fogShOrder->integer == 2 ? 2 : 0; }
void R_FogMixCountMaterials(int flags, bool budget)
{
	const auto input = FogMaterialInput(flags);
	if (input < FogInputGlow || input > FogInputAdditive) return;
	++fogMixCounts[input].candidates;
	if (budget) ++fogMixCounts[input].budget;
}
void R_RegisterFogMix(cvar_t *(*get)(const char *, const char *, int, const char *))
{
	fogMix = get("r_vfogMix", "0", CVAR_ARCHIVE, "Froxel fog source API: 0 legacy, 1 independent linear gains");
	R_CvarRange(fogMix, 0, 1, qtrue);
	fogLocalLights = get("r_vfogLocalLights", "1", CVAR_ARCHIVE, "Allow local lights and beam replacements in fog mix 1");
	R_CvarRange(fogLocalLights, 0, 1, qtrue);
	localSceneSurfaces = get("r_lightSceneLocalSurfaces", "1", CVAR_ARCHIVE,
		"Apply local LightScene diffuse and specular to receivers; keep local emitter visibility for fog");
	R_CvarRange(localSceneSurfaces, 0, 1, qtrue);
	fogShOrder = get("r_vfogShOrder", "2", CVAR_ARCHIVE, "Froxel SH field order in mix 1: 0 DC, 2 L2");
	R_CvarRange(fogShOrder, 0, 2, qtrue);
	r_vfogAccentLibrary = get("r_vfogAccentLibrary", "0", CVAR_ARCHIVE,
		"Read LightScene fog accents from VFS instead of using the 27E pilot list");
	R_CvarRange(r_vfogAccentLibrary, 0, 1, qtrue);
	fogAccentBudget = get("r_vfogAccentBudget", "4", CVAR_CHEAT,
		"27F diagnostic: accent record budget for reference captures");
	R_CvarRange(fogAccentBudget, 1, FogAccentReferenceMax, qtrue);
	for (auto &input : fogInputs)
	{
		input.cv = get(va("r_vfog%s", input.suffix), input.initial, CVAR_ARCHIVE, input.help);
		R_CvarRange(input.cv, 0.f, 65536.f, qfalse);
	}
	for (int i = 0; i < FogGeometryCount; ++i)
	{
		fogGeometry[i] = get(va("r_vfog%s", fogGeometryNames[i]), "1", CVAR_ARCHIVE,
			"Allow material fog emitters on this geometry in mix 1");
		R_CvarRange(fogGeometry[i], 0, 1, qtrue);
	}
#ifdef REND2_SP
	ri.Cmd_AddCommand("r_vfogStatus", R_FogMixStatus_f);
#else
	ri.Cmd_AddCommand("r_vfogStatus", R_FogMixStatus_f, "Show the froxel fog sources and their gains");
#endif
#ifdef REND2_SP
	BeamRegister(get);
	FixtureBeamRegister(get);
	R_RegisterFogAtmosphere(get);
#endif
}

void R_PrintLocalFogUpload()
{
	if (!FogUploadCurrent())
	{
		ri.Printf(PRINT_ALL, "Fog upload: no current froxel light list\n");
		return;
	}
	const char *shapes[] = {"point", "spot", "rect", "tube"};
	for (int i = 0; i < 4; ++i)
	{
		const auto &n = localFogUploads[i];
		ri.Printf(PRINT_ALL, "Fog upload frame=%d %s candidates=%d flagsOrArea=%d outside=%d shadowPending=%d records=%d\n",
			localFogFrame, shapes[i], n.selected, n.filtered, n.outside, n.waitingShadow, n.uploaded);
	}
}

qboolean R_VolumetricFroxelEnabled( void )
{
	return s_vf.resources;
}

qboolean R_VolumetricFroxelRGB( void )
{
	return (qboolean)(s_vf.resources && s_vf.rgb);
}

/*
=================
R_VolumetricExtinctionColor

Relative extinction per channel of a medium (r_volumetricFogRGBExtinction):
sigma_t.rgb = sigma * c, c normalized to mean 1, so the scalar sigma (the
alpha channels, self-shadow, multiple scattering, history weights) is the
mean of sigma_t.rgb and a medium keeps its average opacity. Negative values
are clamped, black (or no color) is neutral (1 1 1).
=================
*/
void R_VolumetricExtinctionColor( const float *in, vec3_t out )
{
	// r_volumetricFogRGBCompare 2: gray absorption without vid_restart
	if ( R_CompareOff(RC_RGBEXTINCTION) )
		in = NULL;
	vec3_t c;
	for ( int i = 0; i < 3; i++ )
		c[i] = (in && in[i] > 0.0f) ? in[i] : 0.0f;
	const float mean = (c[0] + c[1] + c[2]) * (1.0f / 3.0f);
	if ( !(mean > 0.0f) )
	{
		VectorSet(out, 1.0f, 1.0f, 1.0f);
		return;
	}
	VectorScale(c, 1.0f / mean, out);
}

/*
============================================================

Density noise (r_volumetricFogNoise)

A tiling 64^3 RG8 texture generated at renderer init, sampled in world
space: r = macro field, g = detail field (independent). Each
field is a tileable gradient noise FBM (lattice periods 4, 8 and 16 cells per
tile, weights 1, 0.5, 0.25, every octave shifted by its own fraction of a cell
so that their lattice points, where gradient noise is 0, do not line up into
a visible grid), histogram equalized so that its texels are uniformly
distributed over 0..255 (mean exactly 0.5). The density modulation

  f(n; c) = (1 + c) * n^c

then has a mean of exactly 1 for any contrast c; the remaining deviation of
the filtered texture (trilinear, mips) is measured per mip level on the CPU
and divided out (noiseNorm tables, every half mip level).

============================================================
*/

#define FROXEL_NOISE_SIZE 64
#define FROXEL_NOISE_LEVELS 7		// 64, 32, ..., 1
#define FROXEL_NOISE_TEXELS (FROXEL_NOISE_SIZE * FROXEL_NOISE_SIZE * FROXEL_NOISE_SIZE)
#define FROXEL_NOISE_MEAN_SAMPLES 32768
#define FROXEL_NOISE_NORM_STEPS (2 * (FROXEL_NOISE_LEVELS - 1) + 1)
#define FROXEL_NOISE_NORM_BINS 1024
// all mip levels of one field: 64^3 + 32^3 + ... + 1
#define FROXEL_NOISE_CHAIN (262144 + 32768 + 4096 + 512 + 64 + 8 + 1)

struct noiseMeanBin_t
{
	float mean;
	int count;
};

struct froxelNoise_t
{
	qboolean valid;
	// CPU copy of both fields with the exact box filtered mips uploaded to the GPU,
	// static: kept over renderer restarts
	byte chain[2][FROXEL_NOISE_CHAIN];
	byte *levels[2][FROXEL_NOISE_LEVELS];
	// Distribution of filtered samples: built once, independent of contrast.
	noiseMeanBin_t distribution[2][FROXEL_NOISE_NORM_STEPS][FROXEL_NOISE_NORM_BINS];

	// mean normalization at lod 0, 0.5, ..., 6 (13..15 = lod 6), cached by contrast
	float normContrast[2];
	float norm[2][16];
};

static froxelNoise_t s_noise;

static uint32_t R_NoiseHash( uint32_t x )
{
	x ^= x >> 16;
	x *= 0x7feb352du;
	x ^= x >> 15;
	x *= 0x846ca68bu;
	x ^= x >> 16;
	return x;
}

static const float noiseGradients[12][3] =
{
	{ 1, 1, 0 }, { -1, 1, 0 }, { 1, -1, 0 }, { -1, -1, 0 },
	{ 1, 0, 1 }, { -1, 0, 1 }, { 1, 0, -1 }, { -1, 0, -1 },
	{ 0, 1, 1 }, { 0, -1, 1 }, { 0, 1, -1 }, { 0, -1, -1 },
};

// gradient index of every lattice point of an octave (period^3 <= 16^3)
static void R_NoiseLatticeGradients( byte *gradients, int period, uint32_t seed )
{
	for ( int iz = 0; iz < period; iz++ )
		for ( int iy = 0; iy < period; iy++ )
			for ( int ix = 0; ix < period; ix++ )
			{
				const uint32_t h = R_NoiseHash(seed ^ R_NoiseHash((uint32_t)ix + R_NoiseHash((uint32_t)iy + R_NoiseHash((uint32_t)iz))));
				gradients[(iz * period + iy) * period + ix] = (byte)(h % 12);
			}
}

static float R_NoiseFade( float t )
{
	return t * t * t * (t * (t * 6.0f - 15.0f) + 10.0f);
}

// tileable gradient noise, x, y, z in lattice cells; the lattice repeats
// every period (power of two) cells, so the tile wraps seamlessly
static float R_NoisePerlin( float x, float y, float z, int period, const byte *gradients )
{
	const int ix = (int)floorf(x);
	const int iy = (int)floorf(y);
	const int iz = (int)floorf(z);
	const float fx = x - (float)ix;
	const float fy = y - (float)iy;
	const float fz = z - (float)iz;
	const float u = R_NoiseFade(fx);
	const float v = R_NoiseFade(fy);
	const float w = R_NoiseFade(fz);

	float corners[8];
	for ( int c = 0; c < 8; c++ )
	{
		const int dx = c & 1, dy = (c >> 1) & 1, dz = (c >> 2) & 1;
		const int mask = period - 1;
		const float *g = noiseGradients[gradients[
			(((iz + dz) & mask) * period + ((iy + dy) & mask)) * period + ((ix + dx) & mask)]];
		corners[c] = g[0] * (fx - (float)dx) + g[1] * (fy - (float)dy) + g[2] * (fz - (float)dz);
	}

	const float x00 = corners[0] + u * (corners[1] - corners[0]);
	const float x10 = corners[2] + u * (corners[3] - corners[2]);
	const float x01 = corners[4] + u * (corners[5] - corners[4]);
	const float x11 = corners[6] + u * (corners[7] - corners[6]);
	const float y0 = x00 + v * (x10 - x00);
	const float y1 = x01 + v * (x11 - x01);
	return y0 + w * (y1 - y0);
}

struct noiseRank_t
{
	float value;
	int index;
	bool operator<( const noiseRank_t& other ) const
	{
		return (value != other.value) ? (value < other.value) : (index < other.index);
	}
};

// one field: FBM of 3 octaves, histogram equalized to 0..255
static void R_NoiseGenerateField( byte *out, uint32_t seed )
{
	static const int periods[3] = { 4, 8, 16 };
	static const float weights[3] = { 1.0f, 0.5f, 0.25f };
	// in cells of each octave: the tile stays periodic
	static const float shifts[3][3] = {
		{ 0.0f, 0.0f, 0.0f }, { 0.371f, 0.683f, 0.529f }, { 0.817f, 0.243f, 0.461f } };
	const int n = FROXEL_NOISE_SIZE;

	static byte gradients[3][16 * 16 * 16];
	for ( int o = 0; o < 3; o++ )
		R_NoiseLatticeGradients(gradients[o], periods[o], seed + 0x632be5abu * (uint32_t)o);

	noiseRank_t *ranks = (noiseRank_t *)Z_Malloc(FROXEL_NOISE_TEXELS * sizeof(noiseRank_t), TAG_TEMP_WORKSPACE, qfalse);
	for ( int k = 0; k < n; k++ )
	{
		for ( int j = 0; j < n; j++ )
		{
			for ( int i = 0; i < n; i++ )
			{
				float value = 0.0f;
				for ( int o = 0; o < 3; o++ )
				{
					const float scale = (float)periods[o] / (float)n;
					value += weights[o] * R_NoisePerlin(
						((float)i + 0.5f) * scale + shifts[o][0],
						((float)j + 0.5f) * scale + shifts[o][1],
						((float)k + 0.5f) * scale + shifts[o][2],
						periods[o], gradients[o]);
				}
				const int index = (k * n + j) * n + i;
				ranks[index].value = value;
				ranks[index].index = index;
			}
		}
	}

	// rank -> 0..255, every value is taken by exactly 1 / 256 of the texels
	std::sort(ranks, ranks + FROXEL_NOISE_TEXELS);
	for ( int r = 0; r < FROXEL_NOISE_TEXELS; r++ )
		out[ranks[r].index] = (byte)((r * 256) / FROXEL_NOISE_TEXELS);

	Z_Free(ranks);
}

// 2x2x2 box filter with rounding; these exact bytes are uploaded at every mip.
static void R_NoiseDownsample( const byte *in, int size, byte *out )
{
	const int half = size / 2;
	for ( int k = 0; k < half; k++ )
	{
		for ( int j = 0; j < half; j++ )
		{
			for ( int i = 0; i < half; i++ )
			{
				int sum = 0;
				for ( int c = 0; c < 8; c++ )
				{
					const int x = 2 * i + (c & 1), y = 2 * j + ((c >> 1) & 1), z = 2 * k + ((c >> 2) & 1);
					sum += in[(z * size + y) * size + x];
				}
				out[(k * half + j) * half + i] = (byte)((sum + 4) / 8);
			}
		}
	}
}

// trilinear, repeat, level of the given size, u in tile units; 0..1
static float R_NoiseSample( const byte *level, int size, const float *u )
{
	int i0[3], i1[3];
	float f[3];
	for ( int a = 0; a < 3; a++ )
	{
		const float x = u[a] * (float)size - 0.5f;
		const float fl = floorf(x);
		f[a] = x - fl;
		i0[a] = (int)fl & (size - 1);	// sizes are powers of two
		i1[a] = (i0[a] + 1) & (size - 1);
	}

	float result = 0.0f;
	for ( int c = 0; c < 8; c++ )
	{
		const int x = (c & 1) ? i1[0] : i0[0];
		const int y = (c & 2) ? i1[1] : i0[1];
		const int z = (c & 4) ? i1[2] : i0[2];
		const float w = ((c & 1) ? f[0] : 1.0f - f[0]) * ((c & 2) ? f[1] : 1.0f - f[1]) * ((c & 4) ? f[2] : 1.0f - f[2]);
		result += w * (float)level[(z * size + y) * size + x];
	}
	return result / 255.0f;
}

// as textureLod: fractional lods blend the two levels
static float R_NoiseSampleLod( int field, const float *u, float lod )
{
	lod = Com_Clamp(0.0f, (float)(FROXEL_NOISE_LEVELS - 1), lod);
	const int l = (int)lod;
	const float a = R_NoiseSample(s_noise.levels[field][l], FROXEL_NOISE_SIZE >> l, u);
	if ( l >= FROXEL_NOISE_LEVELS - 1 )
		return a;
	const float b = R_NoiseSample(s_noise.levels[field][l + 1], FROXEL_NOISE_SIZE >> (l + 1), u);
	return a + (b - a) * (lod - (float)l);
}

static float R_NoiseContrast( float n, float c )
{
	n = MAX(n, 1e-4f);
	if ( c == 1.0f )
		return 2.0f * n;
	if ( c == 2.0f )
		return 3.0f * n * n;
	return (1.0f + c) * powf(n, c);
}

// Cache the contrast-independent filtered sample distribution once. Using each
// bin's measured mean preserves the first moment (c=1) and avoids a contrast LUT:
// arbitrary contrasts stay cheap without interpolation error along that axis.
static void R_NoiseBuildDistribution( int field )
{
	static const double alpha[3] = { 0.8191725133961645, 0.6710436067037893, 0.5497004779019703 };
	for ( int j = 0; j < FROXEL_NOISE_NORM_STEPS; j++ )
	{
		double sums[FROXEL_NOISE_NORM_BINS] = {};
		noiseMeanBin_t *bins = s_noise.distribution[field][j];
		Com_Memset(bins, 0, sizeof(s_noise.distribution[field][j]));
		for ( int s = 0; s < FROXEL_NOISE_MEAN_SAMPLES; s++ )
		{
			float u[3];
			for ( int a = 0; a < 3; a++ )
			{
				const double x = 0.5 + alpha[a] * (double)s;
				u[a] = (float)(x - floor(x));
			}
			const float n = MAX(R_NoiseSampleLod(field, u, 0.5f * (float)j), 1e-4f);
			const int b = MIN((int)(n * FROXEL_NOISE_NORM_BINS), FROXEL_NOISE_NORM_BINS - 1);
			sums[b] += n;
			bins[b].count++;
		}
		for ( int b = 0; b < FROXEL_NOISE_NORM_BINS; b++ )
			bins[b].mean = bins[b].count ? (float)(sums[b] / bins[b].count) : 0.0f;
	}
}

// 1 / E[f(n; c)] at lod 0, 0.5, ..., 6 (trilinear and mip blending).
static void R_NoiseMeasureNorm( int field, float contrast, float *norm )
{
	for ( int j = 0; j < 16; j++ )
		norm[j] = 1.0f;
	if ( contrast <= 0.0f )
		return;

	for ( int j = 0; j < FROXEL_NOISE_NORM_STEPS; j++ )
	{
		double sum = 0.0;
		const noiseMeanBin_t *bins = s_noise.distribution[field][j];
		for ( int b = 0; b < FROXEL_NOISE_NORM_BINS; b++ )
			if ( bins[b].count )
				sum += (double)bins[b].count * R_NoiseContrast(bins[b].mean, contrast);
		const double mean = sum / (double)FROXEL_NOISE_MEAN_SAMPLES;
		norm[j] = (mean > 1e-6) ? (float)(1.0 / mean) : 1.0f;
	}
	for ( int j = FROXEL_NOISE_NORM_STEPS; j < 16; j++ )
		norm[j] = norm[FROXEL_NOISE_NORM_STEPS - 1];
}

static void R_CreateVolumetricNoiseImage( void )
{
	static const uint32_t seeds[2] = { 0x5f3759dfu, 0x9e3779b9u };
	const int start = ri.Milliseconds();

	if ( !s_noise.valid )
	{
		for ( int field = 0; field < 2; field++ )
		{
			int offset = 0;
			for ( int l = 0; l < FROXEL_NOISE_LEVELS; l++ )
			{
				const int size = FROXEL_NOISE_SIZE >> l;
				s_noise.levels[field][l] = s_noise.chain[field] + offset;
				offset += size * size * size;
			}

			R_NoiseGenerateField(s_noise.levels[field][0], seeds[field]);
			for ( int l = 1; l < FROXEL_NOISE_LEVELS; l++ )
			{
				R_NoiseDownsample(s_noise.levels[field][l - 1], FROXEL_NOISE_SIZE >> (l - 1),
					s_noise.levels[field][l]);
			}
			R_NoiseBuildDistribution(field);
		}
		s_noise.normContrast[0] = s_noise.normContrast[1] = -1.0f;
		s_noise.valid = qtrue;
	}

	byte *texels = (byte *)Z_Malloc(FROXEL_NOISE_CHAIN * 2, TAG_TEMP_WORKSPACE, qfalse);
	for ( int t = 0; t < FROXEL_NOISE_CHAIN; t++ )
	{
		texels[t * 2 + 0] = s_noise.chain[0][t];
		texels[t * 2 + 1] = s_noise.chain[1][t];
	}
	const byte *mipData[FROXEL_NOISE_LEVELS];
	for ( int l = 0; l < FROXEL_NOISE_LEVELS; l++ )
		mipData[l] = texels + 2 * (s_noise.levels[0][l] - s_noise.chain[0]);
	// repeat, trilinear, full mip chain
	tr.froxelNoiseImage = R_CreateImage3D("*froxelNoise", NULL,
		FROXEL_NOISE_SIZE, FROXEL_NOISE_SIZE, FROXEL_NOISE_SIZE, GL_RG8, IMGFLAG_MIPMAP, mipData);
	Z_Free(texels);

	ri.Printf(PRINT_DEVELOPER, "Froxel fog density noise: %d^3 RG8, %d ms\n",
		FROXEL_NOISE_SIZE, ri.Milliseconds() - start);
}

// the mean normalization of both fields for the current contrasts
static const float *R_VolumetricNoiseNorm( int field, float contrast )
{
	if ( s_noise.normContrast[field] != contrast )
	{
		R_NoiseMeasureNorm(field, contrast, s_noise.norm[field]);
		s_noise.normContrast[field] = contrast;
		ri.Printf(PRINT_DEVELOPER, "Froxel fog noise %s, contrast %.2f: mean normalization %.4f %.4f %.4f %.4f %.4f %.4f %.4f (lod 0..6)\n",
			field ? "detail" : "macro", contrast,
			s_noise.norm[field][0], s_noise.norm[field][2], s_noise.norm[field][4], s_noise.norm[field][6],
			s_noise.norm[field][8], s_noise.norm[field][10], s_noise.norm[field][12]);
	}
	return s_noise.norm[field];
}

/*
============================================================

Resources

============================================================
*/

// Allocate carry only for raster, including an optional compute compile/link
// failure after FBO initialization. Slice zero initializes the running state.
void R_VolumetricEnsureRasterCarry( void )
{
	if ( !s_vf.resources || tr.froxelCarryImage[0] )
		return;
	for ( int i = 0; i < 2; ++i )
	{
		tr.froxelCarryImage[i] = R_CreateImage(
			va("*froxelCarry%d", i), NULL, s_vf.width, s_vf.height, IMGTYPE_COLORALPHA,
			IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE, GL_RGBA16F);
		if ( s_vf.rgb )
			tr.froxelCarryTImage[i] = R_CreateImage(
				va("*froxelCarryT%d", i), NULL, s_vf.width, s_vf.height, IMGTYPE_COLORALPHA,
				IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE, GL_RGBA16F);
	}
	if ( tr.froxelIntegrateFbo )
	{
		FBO_t *oldFbo = glState.currentFBO;
		FBO_Bind(tr.froxelIntegrateFbo);
		FBO_AttachTextureImage(tr.froxelCarryImage[0], 1);
		if ( s_vf.rgb )
			FBO_AttachTextureImage(tr.froxelCarryTImage[0], 3);
		const GLenum bufs[4] = { GL_COLOR_ATTACHMENT0, GL_COLOR_ATTACHMENT1, GL_COLOR_ATTACHMENT2, GL_COLOR_ATTACHMENT3 };
		qglDrawBuffers(s_vf.rgb ? 4 : 2, bufs);
		R_CheckFBO(tr.froxelIntegrateFbo);
		FBO_Bind(oldFbo);
	}
}

void R_CreateVolumetricImages( int width, int height )
{
	Com_Memset(&s_vf, 0, sizeof(s_vf));
	s_vf.builtVolumeFrame = -1;
	s_vf.builtVolumeImage = -1;
	tr.froxelInjectImage[0] = tr.froxelInjectImage[1] = NULL;
	tr.froxelDynamicImage = NULL;
	tr.froxelParticleLightImage = NULL;
	tr.froxelIntegratedImage = NULL;
	tr.froxelCarryImage[0] = tr.froxelCarryImage[1] = NULL;
	tr.froxelTailImage = NULL;
	tr.froxelNoiseImage = NULL;
	tr.froxelMediaImage = NULL;
	tr.froxelExtinctionImage[0] = tr.froxelExtinctionImage[1] = NULL;
	tr.froxelTransmittanceImage = NULL;
	tr.froxelCarryTImage[0] = tr.froxelCarryTImage[1] = NULL;

	if ( r_volumetricFog->integer != 2 )
		return;
	R_FogBlocksRegister();
	R_LightFieldRegister();

	// the VolumetricFog block (with the local fog volumes) must fit in a UBO;
	// GL 3.2 guarantees 16 KB, the block is below that
	if ( glRefConfig.maxUniformBlockSize > 0 &&
		(size_t)glRefConfig.maxUniformBlockSize < sizeof(VolumetricFogBlock) )
	{
		ri.Printf(PRINT_WARNING, "r_volumetricFog 2: uniform blocks up to %d bytes, %d needed: froxel fog disabled\n",
			glRefConfig.maxUniformBlockSize, (int)sizeof(VolumetricFogBlock));
		return;
	}

	const int quality = Com_Clampi(0, 2, r_volumetricFogQuality->integer);
	const int gridScale = r_volumetricFogGridScale->integer > 0 ?
		Com_Clampi(4, 32, r_volumetricFogGridScale->integer) : froxelQualityGridScale[quality];
	const int slices = r_volumetricFogSlices->integer > 0 ?
		Com_Clampi(16, FROXEL_MAX_SLICES, r_volumetricFogSlices->integer) : froxelQualitySlices[quality];

	s_vf.width = Q_max(1, (width + gridScale - 1) / gridScale);
	s_vf.height = Q_max(1, (height + gridScale - 1) / gridScale);
	s_vf.depth = slices;

	for ( int i = 0; i < 2; i++ )
	{
		tr.froxelInjectImage[i] = R_CreateImage3D(
			va("*froxelInject%d", i), NULL, s_vf.width, s_vf.height, s_vf.depth, GL_RGBA16F);
	}

	tr.froxelDynamicImage = R_CreateImage3D(
		"*froxelDynamic", NULL, s_vf.width, s_vf.height, s_vf.depth, GL_R11F_G11F_B10F);
	// sprite particle light field (r_particleLighting, latched): the incident
	// light of every froxel, a third layered attachment of the injection
	if ( r_particleLighting->integer )
	{
		tr.froxelParticleLightImage = R_CreateImage3D(
			"*froxelParticleLight", NULL, s_vf.width, s_vf.height, s_vf.depth, GL_R11F_G11F_B10F);
	}
	tr.froxelIntegratedImage = R_CreateImage3D(
		"*froxelIntegrated", NULL, s_vf.width, s_vf.height, s_vf.depth, GL_RGBA16F);
	tr.froxelTailImage = R_CreateImage(
		"*froxelTail", NULL, s_vf.width, s_vf.height, IMGTYPE_COLORALPHA,
		IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE, GL_RGBA16F);
	// media self-shadow (r_volumetricSelfShadow, latched): the extinction of
	// this frame, built before the injection, read along the light rays
	if ( r_volumetricSelfShadow->integer )
	{
		tr.froxelMediaImage = R_CreateImage3D(
			"*froxelMedia", NULL, s_vf.width, s_vf.height, s_vf.depth, GL_R16F);
	}
	// RGB extinction (r_volumetricFogRGBExtinction, latched): sigma_t.rgb next to the
	// injected volume (history ping-pong) and T.rgb next to the integrated one,
	// RGBA16F (R11G11B10F bands T near 1 and drifts in the temporal filter).
	// 24 bytes per froxel, nothing in the scalar mode.
	if ( r_volumetricFogRGBExtinction->integer )
	{
		GLint units = 0;
		qglGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &units);
		if ( units > TB_FROXELCARRYT )
		{
			s_vf.rgb = qtrue;
			for ( int i = 0; i < 2; i++ )
			{
				tr.froxelExtinctionImage[i] = R_CreateImage3D(
					va("*froxelExtinction%d", i), NULL, s_vf.width, s_vf.height, s_vf.depth, GL_RGBA16F);
			}
			tr.froxelTransmittanceImage = R_CreateImage3D(
				"*froxelTransmittance", NULL, s_vf.width, s_vf.height, s_vf.depth, GL_RGBA16F);
		}
		else
		{
			ri.Printf(PRINT_WARNING, "r_volumetricFogRGBExtinction: needs more than %d texture units, scalar extinction is used\n",
				TB_FROXELCARRYT);
		}
	}

	R_CreateVolumetricNoiseImage();

	s_vf.resources = qtrue;
	s_vf.computeAvailable = R_VolumetricComputeAvailable();
	// A map reload can retain GPU programs and skip the shader loader: the
	// raster programs exist only when the compute path was not loaded.
	if ( !s_vf.computeAvailable || tr.volumetricInjectShader.program )
		R_VolumetricEnsureRasterCarry();

	if ( !r_depthPrepass->integer )
		ri.Printf(PRINT_WARNING, "r_volumetricFog 2 needs r_depthPrepass 1, the legacy volumetric fog is used\n");

	ri.Printf(PRINT_ALL, "Froxel volumetric fog: %d x %d x %d froxels (%d pixels per froxel)%s\n",
		s_vf.width, s_vf.height, s_vf.depth, gridScale, s_vf.rgb ? ", RGB extinction" : "");
}

// draw buffers of the injection: 0 media, 1 dynamic light, 2 particle light
// (r_particleLighting), 3 sigma_t.rgb (r_volumetricFogRGBExtinction); absent ones GL_NONE
static int R_VolumetricInjectDrawBuffers( GLenum bufs[4] )
{
	bufs[0] = GL_COLOR_ATTACHMENT0;
	bufs[1] = GL_COLOR_ATTACHMENT1;
	bufs[2] = tr.froxelParticleLightImage ? GL_COLOR_ATTACHMENT2 : GL_NONE;
	bufs[3] = GL_COLOR_ATTACHMENT3;
	if ( s_vf.rgb )
		return 4;
	return tr.froxelParticleLightImage ? 3 : 2;
}

void R_CreateVolumetricFBOs( void )
{
	tr.froxelMediaFbo = NULL;
	tr.froxelInjectFbo = NULL;
	tr.froxelIntegrateFbo = NULL;
	tr.froxelCompositeFbo = NULL;

	if ( !s_vf.resources )
		return;

	// injection: froxelInjectImage[current] and the dynamic light volume,
	// layered (every slice in one instanced draw, the geometry shader selects
	// the layer)
	tr.froxelInjectFbo = FBO_Create("_froxelInject", s_vf.width, s_vf.height);
	FBO_Bind(tr.froxelInjectFbo);
	qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
		tr.froxelInjectImage[0]->texnum, 0, 0);
	qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT1,
		tr.froxelDynamicImage->texnum, 0, 0);
	glState.currentFBO->colorImage[0] = tr.froxelInjectImage[0];
	glState.currentFBO->colorBuffers[0] = tr.froxelInjectImage[0]->texnum;
	glState.currentFBO->colorImage[1] = tr.froxelDynamicImage;
	glState.currentFBO->colorBuffers[1] = tr.froxelDynamicImage->texnum;
	if ( tr.froxelParticleLightImage )
	{
		qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT2,
			tr.froxelParticleLightImage->texnum, 0, 0);
		glState.currentFBO->colorImage[2] = tr.froxelParticleLightImage;
		glState.currentFBO->colorBuffers[2] = tr.froxelParticleLightImage->texnum;
	}
	if ( s_vf.rgb )
	{
		qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT3,
			tr.froxelExtinctionImage[0]->texnum, 0, 0);
		glState.currentFBO->colorImage[3] = tr.froxelExtinctionImage[0];
		glState.currentFBO->colorBuffers[3] = tr.froxelExtinctionImage[0]->texnum;
	}
	{
		GLenum bufs[4];
		const int numBufs = R_VolumetricInjectDrawBuffers(bufs);
		qglDrawBuffers(numBufs, bufs);
	}
	R_CheckFBO(tr.froxelInjectFbo);

	// media (r_volumetricSelfShadow): the extinction volume alone, layered
	if ( tr.froxelMediaImage )
	{
		tr.froxelMediaFbo = FBO_Create("_froxelMedia", s_vf.width, s_vf.height);
		FBO_Bind(tr.froxelMediaFbo);
		qglFramebufferTexture(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, tr.froxelMediaImage->texnum, 0);
		glState.currentFBO->colorImage[0] = tr.froxelMediaImage;
		glState.currentFBO->colorBuffers[0] = tr.froxelMediaImage->texnum;
		const GLenum buf = GL_COLOR_ATTACHMENT0;
		qglDrawBuffers(1, &buf);
		R_CheckFBO(tr.froxelMediaFbo);
	}

	// integration: a layer of the integrated volume and the carried state
	tr.froxelIntegrateFbo = FBO_Create("_froxelIntegrate", s_vf.width, s_vf.height);
	FBO_Bind(tr.froxelIntegrateFbo);
	qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
		tr.froxelIntegratedImage->texnum, 0, 0);
	glState.currentFBO->colorImage[0] = tr.froxelIntegratedImage;
	glState.currentFBO->colorBuffers[0] = tr.froxelIntegratedImage->texnum;
	if ( tr.froxelCarryImage[0] )
		FBO_AttachTextureImage(tr.froxelCarryImage[0], 1);
	if ( s_vf.rgb )
	{
		// RGB extinction: a layer of T.rgb and its carry
		qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT2,
			tr.froxelTransmittanceImage->texnum, 0, 0);
		glState.currentFBO->colorImage[2] = tr.froxelTransmittanceImage;
		glState.currentFBO->colorBuffers[2] = tr.froxelTransmittanceImage->texnum;
		if ( tr.froxelCarryTImage[0] )
			FBO_AttachTextureImage(tr.froxelCarryTImage[0], 3);
	}
	{
		const GLenum bufs[4] = { GL_COLOR_ATTACHMENT0,
			(GLenum)(tr.froxelCarryImage[0] ? GL_COLOR_ATTACHMENT1 : GL_NONE), GL_COLOR_ATTACHMENT2,
			(GLenum)(tr.froxelCarryTImage[0] ? GL_COLOR_ATTACHMENT3 : GL_NONE) };
		qglDrawBuffers(s_vf.rgb ? 4 : 2, bufs);
	}
	R_CheckFBO(tr.froxelIntegrateFbo);

	// Clear every volume once: the images are created without data, and a
	// lookup of a volume that was never built must see no fog, not garbage
	// (NaN would be fed back by the temporal filter forever).
	{
		const float zero[4] = { 0.0f, 0.0f, 0.0f, 0.0f };
		const float noFog[4] = { 0.0f, 0.0f, 0.0f, 1.0f };

		// clears obey the color masks: draw buffer 2 (the tail) is masked by
		// default with SSR / SSGI, and a map change keeps the context (glState is
		// reset, the GL masks are not), so set every mask explicitly
		qglColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
		glState.screenAuxWrite = true;

		GL_SetViewportAndScissor(0, 0, s_vf.width, s_vf.height);

		FBO_Bind(tr.froxelInjectFbo);
		for ( int k = 0; k < s_vf.depth; k++ )
		{
			for ( int i = 0; i < 2; i++ )
			{
				qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
					tr.froxelInjectImage[i]->texnum, 0, k);
				qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT1,
					tr.froxelDynamicImage->texnum, 0, k);
				qglClearBufferfv(GL_COLOR, 0, zero);
				qglClearBufferfv(GL_COLOR, 1, zero);
			}
			if ( tr.froxelParticleLightImage )
			{
				qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT2,
					tr.froxelParticleLightImage->texnum, 0, k);
				qglClearBufferfv(GL_COLOR, 2, zero);
			}
			if ( s_vf.rgb )
			{
				// draw buffer 3 (R_VolumetricInjectDrawBuffers)
				for ( int i = 0; i < 2; i++ )
				{
					qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT3,
						tr.froxelExtinctionImage[i]->texnum, 0, k);
					qglClearBufferfv(GL_COLOR, 3, zero);
				}
			}
		}
		if ( s_vf.rgb )
			qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT3, GL_TEXTURE_2D, 0, 0);
		if ( tr.froxelParticleLightImage )
		{
			// the tail below is a 2D image: no layered attachment next to it
			qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT2, GL_TEXTURE_2D, 0, 0);
		}
		// tail light: none until the first build
		qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
			GL_TEXTURE_2D, tr.froxelTailImage->texnum, 0);
		qglClearBufferfv(GL_COLOR, 0, zero);
		qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
			tr.froxelInjectImage[0]->texnum, 0, 0);
		qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT1,
			tr.froxelDynamicImage->texnum, 0, 0);
		if ( tr.froxelParticleLightImage )
		{
			qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT2,
				tr.froxelParticleLightImage->texnum, 0, 0);
		}
		if ( s_vf.rgb )
		{
			qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT3,
				tr.froxelExtinctionImage[0]->texnum, 0, 0);
		}

		// media: empty (the layered attachment clears every layer)
		if ( tr.froxelMediaFbo )
		{
			FBO_Bind(tr.froxelMediaFbo);
			qglClearBufferfv(GL_COLOR, 0, zero);
		}

		FBO_Bind(tr.froxelIntegrateFbo);
		const float noFogRGB[4] = { 1.0f, 1.0f, 1.0f, 1.0f };
		for ( int k = 0; k < s_vf.depth; k++ )
		{
			qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
				tr.froxelIntegratedImage->texnum, 0, k);
			qglClearBufferfv(GL_COLOR, 0, noFog);
			if ( s_vf.rgb )
			{
				qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT2,
					tr.froxelTransmittanceImage->texnum, 0, k);
				qglClearBufferfv(GL_COLOR, 2, noFogRGB);
			}
		}
		if ( s_vf.rgb )
		{
			qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT2,
				tr.froxelTransmittanceImage->texnum, 0, 0);
			for ( int i = 0; tr.froxelCarryTImage[0] && i < 2; i++ )
			{
				qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT3,
					GL_TEXTURE_2D, tr.froxelCarryTImage[i]->texnum, 0);
				qglClearBufferfv(GL_COLOR, 3, noFogRGB);
			}
			if ( tr.froxelCarryTImage[0] )
				qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT3,
					GL_TEXTURE_2D, tr.froxelCarryTImage[0]->texnum, 0);
		}
		qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
			tr.froxelIntegratedImage->texnum, 0, 0);
		for ( int i = 0; tr.froxelCarryImage[0] && i < 2; i++ )
		{
			qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT1,
				GL_TEXTURE_2D, tr.froxelCarryImage[i]->texnum, 0);
			qglClearBufferfv(GL_COLOR, 1, noFog);
		}
		if ( tr.froxelCarryImage[0] )
			qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT1,
				GL_TEXTURE_2D, tr.froxelCarryImage[0]->texnum, 0);

		GL_ResetScreenAuxWrite();
	}

	// dynamic light lists: buffer textures per frame (R_VolumetricBuildLightLists)
	if ( !s_vfl.lightBuffers[0] && qglTexBuffer )
	{
		qglGenBuffers(MAX_FRAMES, s_vfl.lightBuffers);
		qglGenBuffers(MAX_FRAMES, s_vfl.listBuffers);
		const qboolean gpuLists = R_HasModernFeatures(MODERN_COMPUTE | MODERN_SSBO);
		if ( gpuLists )
		{
			qglGenBuffers(MAX_FRAMES, s_vfl.rangeBuffers);
			qglGenBuffers(MAX_FRAMES, s_vfl.counterBuffers);
		}
		const int tileSize = R_VolumetricLightTileSize();
		const int clusters = ((s_vf.width + tileSize - 1) / tileSize) *
			((s_vf.height + tileSize - 1) / tileSize) * s_vf.depth;
		s_vfl.listCapacity = clusters * (1 + FROXEL_LIGHTS_PER_CLUSTER);
		for ( int f = 0; f < MAX_FRAMES; f++ )
		{
			image_t *images[2] = { &s_vfl.lightImages[f], &s_vfl.listImages[f] };
			const GLuint buffers[2] = { s_vfl.lightBuffers[f], s_vfl.listBuffers[f] };
			const GLenum formats[2] = { GL_RGBA32F, GL_R32UI };
			for ( int b = 0; b < 2; b++ )
			{
				Com_Memset(images[b], 0, sizeof(image_t));
				Q_strncpyz(images[b]->imgName, va("*froxelLights%d_%d", f, b), sizeof(images[b]->imgName));
				images[b]->flags = IMGFLAG_TEXBUFFER;
				qglBindBuffer(GL_TEXTURE_BUFFER, buffers[b]);
				const GLsizeiptr size = b == 1 ?
					(GLsizeiptr)s_vfl.listCapacity * sizeof(uint32_t) : 16;
				qglBufferData(GL_TEXTURE_BUFFER, size, NULL, b == 1 ? GL_DYNAMIC_DRAW : GL_STREAM_DRAW);
				qglGenTextures(1, &images[b]->texnum);
				GL_BindToTMU(images[b], TB_FPLUS_LIGHTS);
				qglTexBuffer(GL_TEXTURE_BUFFER, formats[b], buffers[b]);
			}
			if ( gpuLists )
			{
				qglBindBuffer(GL_SHADER_STORAGE_BUFFER, s_vfl.rangeBuffers[f]);
				qglBufferData(GL_SHADER_STORAGE_BUFFER,
					MAX_RENDER_DLIGHTS * sizeof(froxelGpuRange_t),
					NULL, GL_STREAM_DRAW);
				qglBindBuffer(GL_SHADER_STORAGE_BUFFER, s_vfl.counterBuffers[f]);
				qglBufferData(GL_SHADER_STORAGE_BUFFER, sizeof(uint32_t), NULL, GL_STREAM_DRAW);
			}
		}
		qglBindBuffer(GL_TEXTURE_BUFFER, 0);
		if ( gpuLists )
			qglBindBuffer(GL_SHADER_STORAGE_BUFFER, 0);
	}

	// composite: color and glow of renderFbo only, the sampled depth must not
	// be attached
	tr.froxelCompositeFbo = FBO_Create("_froxelComposite", tr.renderFbo->width, tr.renderFbo->height);
	FBO_Bind(tr.froxelCompositeFbo);
	if ( tr.msaaResolveFbo )
	{
		for ( int i = 0; i < 2; i++ )
		{
			qglFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0 + i,
				GL_RENDERBUFFER, tr.renderFbo->colorBuffers[i]);
			glState.currentFBO->colorBuffers[i] = tr.renderFbo->colorBuffers[i];
		}
	}
	else
	{
		FBO_AttachTextureImage(tr.renderImage, 0);
		FBO_AttachTextureImage(tr.glowImage, 1);
	}
	{
		const GLenum bufs[2] = { GL_COLOR_ATTACHMENT0, GL_COLOR_ATTACHMENT1 };
		qglDrawBuffers(2, bufs);
	}
	R_CheckFBO(tr.froxelCompositeFbo);
}

void R_ShutdownVolumetric( void )
{
#ifdef REND2_SP
	BeamShutdown();
	FixtureBeamShutdown();
#endif
	if (fogMix) ri.Cmd_RemoveCommand("r_vfogStatus");
	R_FogBlocksShutdown();
#ifdef REND2_SP
	R_UnregisterFogAtmosphere();
#endif
	R_ClearFogL2(true);
	R_LightFieldShutdown();
	R_VolParticleStorageShutdown();
	R_FogVolumesShutdown();
	R_LiquidsShutdown();
	if ( s_vfl.lightBuffers[0] )
	{
		for ( int f = 0; f < MAX_FRAMES; f++ )
		{
			image_t *images[2] = { &s_vfl.lightImages[f], &s_vfl.listImages[f] };
			for ( int b = 0; b < 2; b++ )
			{
				for ( int u = 0; u < MAX_TEXTURE_UNITS; u++ )
				{
					if ( glState.currenttextures[u] == (int)images[b]->texnum )
						glState.currenttextures[u] = 0;
				}
				qglDeleteTextures(1, &images[b]->texnum);
			}
		}
		qglDeleteBuffers(MAX_FRAMES, s_vfl.lightBuffers);
		qglDeleteBuffers(MAX_FRAMES, s_vfl.listBuffers);
		if ( s_vfl.rangeBuffers[0] )
		{
			qglDeleteBuffers(MAX_FRAMES, s_vfl.rangeBuffers);
			qglDeleteBuffers(MAX_FRAMES, s_vfl.counterBuffers);
		}
	}
	Com_Memset(s_vfl.lightBuffers, 0, sizeof(s_vfl.lightBuffers));
	Com_Memset(s_vfl.listBuffers, 0, sizeof(s_vfl.listBuffers));
	Com_Memset(s_vfl.rangeBuffers, 0, sizeof(s_vfl.rangeBuffers));
	Com_Memset(s_vfl.counterBuffers, 0, sizeof(s_vfl.counterBuffers));
	s_vfl.listCapacity = 0;
	s_vfl.hasLights = qfalse;
}

/*
============================================================

Per frame constants (front end, RB_UpdateConstants)

============================================================
*/

// generic 4x4 inverse (column major), false if singular
qboolean R_VolumetricInvertMatrix( const float *m, float *out )
{
	float inv[16];
	inv[0] = m[5]*m[10]*m[15] - m[5]*m[11]*m[14] - m[9]*m[6]*m[15] + m[9]*m[7]*m[14] + m[13]*m[6]*m[11] - m[13]*m[7]*m[10];
	inv[4] = -m[4]*m[10]*m[15] + m[4]*m[11]*m[14] + m[8]*m[6]*m[15] - m[8]*m[7]*m[14] - m[12]*m[6]*m[11] + m[12]*m[7]*m[10];
	inv[8] = m[4]*m[9]*m[15] - m[4]*m[11]*m[13] - m[8]*m[5]*m[15] + m[8]*m[7]*m[13] + m[12]*m[5]*m[11] - m[12]*m[7]*m[9];
	inv[12] = -m[4]*m[9]*m[14] + m[4]*m[10]*m[13] + m[8]*m[5]*m[14] - m[8]*m[6]*m[13] - m[12]*m[5]*m[10] + m[12]*m[6]*m[9];
	inv[1] = -m[1]*m[10]*m[15] + m[1]*m[11]*m[14] + m[9]*m[2]*m[15] - m[9]*m[3]*m[14] - m[13]*m[2]*m[11] + m[13]*m[3]*m[10];
	inv[5] = m[0]*m[10]*m[15] - m[0]*m[11]*m[14] - m[8]*m[2]*m[15] + m[8]*m[3]*m[14] + m[12]*m[2]*m[11] - m[12]*m[3]*m[10];
	inv[9] = -m[0]*m[9]*m[15] + m[0]*m[11]*m[13] + m[8]*m[1]*m[15] - m[8]*m[3]*m[13] - m[12]*m[1]*m[11] + m[12]*m[3]*m[9];
	inv[13] = m[0]*m[9]*m[14] - m[0]*m[10]*m[13] - m[8]*m[1]*m[14] + m[8]*m[2]*m[13] + m[12]*m[1]*m[10] - m[12]*m[2]*m[9];
	inv[2] = m[1]*m[6]*m[15] - m[1]*m[7]*m[14] - m[5]*m[2]*m[15] + m[5]*m[3]*m[14] + m[13]*m[2]*m[7] - m[13]*m[3]*m[6];
	inv[6] = -m[0]*m[6]*m[15] + m[0]*m[7]*m[14] + m[4]*m[2]*m[15] - m[4]*m[3]*m[14] - m[12]*m[2]*m[7] + m[12]*m[3]*m[6];
	inv[10] = m[0]*m[5]*m[15] - m[0]*m[7]*m[13] - m[4]*m[1]*m[15] + m[4]*m[3]*m[13] + m[12]*m[1]*m[7] - m[12]*m[3]*m[5];
	inv[14] = -m[0]*m[5]*m[14] + m[0]*m[6]*m[13] + m[4]*m[1]*m[14] - m[4]*m[2]*m[13] - m[12]*m[1]*m[6] + m[12]*m[2]*m[5];
	inv[3] = -m[1]*m[6]*m[11] + m[1]*m[7]*m[10] + m[5]*m[2]*m[11] - m[5]*m[3]*m[10] - m[9]*m[2]*m[7] + m[9]*m[3]*m[6];
	inv[7] = m[0]*m[6]*m[11] - m[0]*m[7]*m[10] - m[4]*m[2]*m[11] + m[4]*m[3]*m[10] + m[8]*m[2]*m[7] - m[8]*m[3]*m[6];
	inv[11] = -m[0]*m[5]*m[11] + m[0]*m[7]*m[9] + m[4]*m[1]*m[11] - m[4]*m[3]*m[9] - m[8]*m[1]*m[7] + m[8]*m[3]*m[5];
	inv[15] = m[0]*m[5]*m[10] - m[0]*m[6]*m[9] - m[4]*m[1]*m[10] + m[4]*m[2]*m[9] + m[8]*m[1]*m[6] - m[8]*m[2]*m[5];

	const float det = m[0]*inv[0] + m[1]*inv[4] + m[2]*inv[8] + m[3]*inv[12];
	if ( fabsf(det) < 1e-30f )
		return qfalse;

	const float invDet = 1.0f / det;
	for ( int i = 0; i < 16; i++ )
		out[i] = inv[i] * invDet;
	return qtrue;
}

static float R_VolumetricHalton( unsigned int index, unsigned int base )
{
	float result = 0.0f;
	float f = 1.0f;
	while ( index > 0 )
	{
		f /= (float)base;
		result += f * (float)(index % base);
		index /= base;
	}
	return result;
}

// view distance of the near side of slice k (slice 0 starts at the camera)
static float R_VolumetricSliceDistance( int k, float nearZ, float farZ, int numSlices )
{
	if ( k <= 0 )
		return 0.0f;
	return nearZ * powf(farZ / nearZ, (float)k / (float)numSlices);
}

// slice of the view depth d (inverse of R_VolumetricSliceDistance)
static int R_VolumetricDepthSlice( float d )
{
	const float firstBoundary = R_VolumetricSliceDistance(1, s_vf.nearZ, s_vf.farZ, s_vf.depth);
	if ( d <= firstBoundary )
		return 0;
	const int k = (int)floorf((float)s_vf.depth * logf(d / s_vf.nearZ) / logf(s_vf.farZ / s_vf.nearZ));
	return Com_Clampi(0, s_vf.depth - 1, k);
}

/*
=================
R_VolumetricBuildLightLists

Dynamic lights of the froxels, clustered like Forward+ (tr_forwardplus.cpp)
but on the froxel grid: tiles of N x N froxels (r_volumetricFogLightTile 4 / 8 / 16),
one cluster per tile and slice. Every point light of the scene (Forward+: all
of them, most important first; legacy: the MAX_DLIGHTS of the Lights block) is
binned into the clusters its sphere may touch, at most FROXEL_LIGHTS_PER_CLUSTER
per cluster (the least important drop out). Two buffer textures per frame:

  lights  RGBA32F  FROXEL_LIGHT_TEXELS per light: origin, radius | color, shadow cube layer
                   (-1 none) | spot axis, cos outer (-2: point) | cos inner (-1: point),
                   projected spot shadow, cookie layer (-1 none), cookie roll
                   (tr_spotlight.cpp, tr_lightcookie.cpp)
  list    R32UI    one header per cluster (first entry | count << 24), then the
                   light indexes
=================
*/
struct froxelLightRange_t
{
	int light;		// index into the lights buffer
	int x0, x1, y0, y1, z0, z1;
	vec4_t sphere;	// view space bounding sphere
	vec4_t frontPlane;	// eye-space front of a one-sided emitter, or zero
	vec4_t shapeMinReach; // lower bound of rectangle/segment, influence radius
	vec4_t shapeMax;      // upper bound, or zero for a point/spot
	vec4_t shapeRight, shapeUp, shapeNormal; // normalized projection axes and extents
};

static qboolean R_VolumetricLightRange( const viewParms_t *view, const float *froxelProjection,
	const dlight_t *dl, qboolean lineFog, int tileSize, int tilesX, int tilesY, froxelLightRange_t *range )
{
	if ( dl->radius <= 0.0f )
		return qfalse;
	// spot lights: the sphere around the cone (tr_spotlight.cpp)
	vec3_t center;
	float radius;
	R_SpotBoundingSphere(dl, center, &radius);

	// frustum sides
	for ( int p = 0; p < 4; p++ )
	{
		const cplane_t *plane = &view->frustum[p];
		if ( DotProduct(center, plane->normal) - plane->dist < -radius )
			return qfalse;
	}

	const float *mv = view->world.modelViewMatrix;
	float eye[3];
	for ( int r = 0; r < 3; r++ )
		eye[r] = mv[r] * center[0] + mv[4 + r] * center[1] + mv[8 + r] * center[2] + mv[12 + r];
	VectorSet4(range->sphere, eye[0], eye[1], eye[2], radius);
	const float depth = -eye[2];
	if ( depth + radius <= 0.0f || depth - radius >= s_vf.farZ )
		return qfalse;

	// The influence volume is the convex hull of the corner spheres for a
	// rectangle and the end spheres for a segment. The legacy saber proxy
	// still uses the enclosing sphere because its fog is evaluated as a point.
	const bool rectangle = dl->areaType == DLIGHT_RECT;
	const int centerCount = rectangle ? 4 : lineFog ? 2 : 1;
	const float reach = centerCount > 1 ?
		Q_max(dl->radius - dl->areaHalfDiagonal, 1.0f) + (lineFog ? dl->halfHeight : 0.0f) : radius;
	const float boundsRadius = centerCount > 1 ? reach * 1.001f + 0.01f : reach;
	vec3_t centers[4];
	VectorCopy(eye, centers[0]);
	VectorClear4(range->frontPlane);
	VectorClear4(range->shapeMinReach);
	VectorClear4(range->shapeMax);
	VectorClear4(range->shapeRight);
	VectorClear4(range->shapeUp);
	VectorClear4(range->shapeNormal);
	if ( centerCount > 1 )
	{
		vec3_t right, up = {};
		for ( int axis = 0; axis < 3; axis++ )
		{
			right[axis] = mv[axis] * dl->areaRight[0] + mv[4 + axis] * dl->areaRight[1] +
				mv[8 + axis] * dl->areaRight[2];
			if ( rectangle )
				up[axis] = mv[axis] * dl->areaUp[0] + mv[4 + axis] * dl->areaUp[1] +
					mv[8 + axis] * dl->areaUp[2];
		}
		if ( rectangle && !(dl->areaFlags & AREALIGHT_TWO_SIDED) )
		{
			vec3_t normal, worldNormal;
			CrossProduct(dl->areaRight, dl->areaUp, worldNormal);
			for ( int axis = 0; axis < 3; axis++ )
				normal[axis] = mv[axis] * worldNormal[0] + mv[4 + axis] * worldNormal[1] +
					mv[8 + axis] * worldNormal[2];
			if ( VectorNormalize(normal) > 0.0f )
				VectorSet4(range->frontPlane, normal[0], normal[1], normal[2], DotProduct(normal, eye));
		}
		for ( int i = 0; i < centerCount; i++ )
		{
			VectorMA(eye, (i & 1) ? dl->halfWidth : -dl->halfWidth, right, centers[i]);
			if ( rectangle )
				VectorMA(centers[i], (i & 2) ? dl->halfHeight : -dl->halfHeight, up, centers[i]);
		}
		ClearBounds(range->shapeMinReach, range->shapeMax);
		for ( int i = 0; i < centerCount; i++ )
			AddPointToBounds(centers[i], range->shapeMinReach, range->shapeMax);
		range->shapeMinReach[3] = boundsRadius;
		// Project the same corners used above. Each axis independently gives
		// a lower bound even if the supplied emitter basis is skewed.
		auto projectShape = [&](float *axis, const vec3_t direction) {
			VectorCopy(direction, axis);
			if ( VectorNormalize(axis) == 0.0f )
				return;
			for ( int i = 0; i < centerCount; ++i )
			{
				vec3_t offset;
				VectorSubtract(centers[i], eye, offset);
				axis[3] = Q_max(axis[3], fabsf(DotProduct(axis, offset)));
			}
		};
		projectShape(range->shapeRight, right);
		if ( rectangle )
		{
			vec3_t normal;
			CrossProduct(right, up, normal);
			projectShape(range->shapeUp, up);
			projectShape(range->shapeNormal, normal);
		}
	}

	float nearDepth = 1e30f, farDepth = -1e30f;
	for ( int i = 0; i < centerCount; i++ )
	{
		nearDepth = MIN(nearDepth, -centers[i][2] - boundsRadius);
		farDepth = MAX(farDepth, -centers[i][2] + boundsRadius);
	}
	range->z0 = R_VolumetricDepthSlice(nearDepth);
	range->z1 = R_VolumetricDepthSlice(farDepth);
	range->x0 = 0;
	range->x1 = tilesX - 1;
	range->y0 = 0;
	range->y1 = tilesY - 1;

	// A box that crosses the eye plane can project across the entire view.
	if ( nearDepth <= 1.0f )
		return qtrue;

	const float *P = froxelProjection;
	float minX = 1e30f, maxX = -1e30f, minY = 1e30f, maxY = -1e30f;
	for ( int i = 0; i < centerCount; i++ )
		for ( int c = 0; c < 8; c++ )
		{
			const float x = centers[i][0] + ((c & 1) ? boundsRadius : -boundsRadius);
			const float y = centers[i][1] + ((c & 2) ? boundsRadius : -boundsRadius);
			const float z = centers[i][2] + ((c & 4) ? boundsRadius : -boundsRadius);
			const float cx = P[0] * x + P[4] * y + P[8] * z + P[12];
			const float cy = P[1] * x + P[5] * y + P[9] * z + P[13];
			const float cw = P[3] * x + P[7] * y + P[11] * z + P[15];
			if ( cw <= 1e-4f )
				return qtrue;
			minX = MIN(minX, cx / cw);
			maxX = MAX(maxX, cx / cw);
			minY = MIN(minY, cy / cw);
			maxY = MAX(maxY, cy / cw);
		}
	if ( centerCount > 1 )
	{
		// Match the half-froxel guard in the GPU cluster bounds.
		minX -= 1.0f / s_vf.width;
		maxX += 1.0f / s_vf.width;
		minY -= 1.0f / s_vf.height;
		maxY += 1.0f / s_vf.height;
	}
	if ( maxX < -1.0f || minX > 1.0f || maxY < -1.0f || minY > 1.0f )
		return qfalse;

	const float tileX = (float)(s_vf.width) / (float)tileSize;
	const float tileY = (float)(s_vf.height) / (float)tileSize;
	range->x0 = Com_Clampi(0, tilesX - 1, (int)floorf((minX * 0.5f + 0.5f) * tileX));
	range->x1 = Com_Clampi(0, tilesX - 1, (int)floorf((maxX * 0.5f + 0.5f) * tileX));
	range->y0 = Com_Clampi(0, tilesY - 1, (int)floorf((minY * 0.5f + 0.5f) * tileY));
	range->y1 = Com_Clampi(0, tilesY - 1, (int)floorf((maxY * 0.5f + 0.5f) * tileY));
	return qtrue;
}

// froxels per light tile side: 4, 8 (default) or 16. Read every frame, the
// buffers are sized per frame.
static void R_VolumetricEnsureLightListCapacity( int numClusters )
{
	const int capacity = numClusters * (1 + FROXEL_LIGHTS_PER_CLUSTER);
	if ( capacity == s_vfl.listCapacity )
		return;
	// The cvar is live. Orphan every frame slot once when its tile count
	// changes; queued draws retain their old stores.
	for ( int f = 0; f < MAX_FRAMES; f++ )
	{
		qglBindBuffer(GL_TEXTURE_BUFFER, s_vfl.listBuffers[f]);
		qglBufferData(GL_TEXTURE_BUFFER, (GLsizeiptr)capacity * sizeof(uint32_t),
			NULL, GL_DYNAMIC_DRAW);
	}
	qglBindBuffer(GL_TEXTURE_BUFFER, 0);
	s_vfl.listCapacity = capacity;
}

static qboolean RB_VolumetricBuildLightListsGPU( const froxelLightRange_t *ranges,
	int numLights, const float *froxelProjection, int slot, int tileSize,
	int tilesX, int tilesY, int numClusters )
{
	if ( !r_volumetricFogLightCompute->integer ||
		!R_HasModernFeatures(MODERN_COMPUTE | MODERN_SSBO) ||
		!tr.froxelLightClusterShader.program || !s_vfl.rangeBuffers[0] )
		return qfalse;

	const uint32_t indexCapacity = (uint32_t)numClusters * FROXEL_LIGHTS_PER_CLUSTER;
	if ( (uint64_t)numClusters + indexCapacity >= FROXEL_LIST_OFFSET_LIMIT ||
		(uint64_t)numClusters + indexCapacity > (uint32_t)s_vfl.listCapacity )
		return qfalse;

	static froxelGpuRange_t records[MAX_RENDER_DLIGHTS];
	for ( int i = 0; i < numLights; i++ )
	{
		const froxelLightRange_t& r = ranges[i];
		froxelGpuRange_t& g = records[i];
		g.box[0] = (uint32_t)r.x0 | ((uint32_t)r.x1 << 16);
		g.box[1] = (uint32_t)r.y0 | ((uint32_t)r.y1 << 16);
		g.box[2] = (uint32_t)r.z0 | ((uint32_t)r.z1 << 16);
		g.box[3] = (uint32_t)r.light | (1u << 16);
		if ( r.frontPlane[0] || r.frontPlane[1] || r.frontPlane[2] )
			g.box[3] |= 1u << 17;
		VectorCopy4(r.sphere, g.sphere);
		VectorCopy4(r.frontPlane, g.frontPlane);
		VectorCopy4(r.shapeMinReach, g.shapeMinReach);
		VectorCopy4(r.shapeMax, g.shapeMax);
		VectorCopy4(r.shapeRight, g.shapeRight);
		VectorCopy4(r.shapeUp, g.shapeUp);
		VectorCopy4(r.shapeNormal, g.shapeNormal);
	}

	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, s_vfl.rangeBuffers[slot]);
	qglBufferSubData(GL_SHADER_STORAGE_BUFFER, 0,
		(GLsizeiptr)numLights * sizeof(froxelGpuRange_t), records);
	const uint32_t zero = 0;
	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, s_vfl.counterBuffers[slot]);
	qglBufferSubData(GL_SHADER_STORAGE_BUFFER, 0, sizeof(zero), &zero);
	qglMemoryBarrier(GL_SHADER_STORAGE_BARRIER_BIT);
	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, 0);

	const float *p = froxelProjection;
	const qboolean perspective = (qboolean)(p[1] == 0.0f && p[2] == 0.0f && p[3] == 0.0f &&
		p[4] == 0.0f && p[6] == 0.0f && p[7] == 0.0f && p[11] == -1.0f && p[15] == 0.0f &&
		p[0] != 0.0f && p[5] != 0.0f);
	vec4_t params[8] = {};
	VectorSet4(params[0], (float)tilesX, (float)tilesY, (float)s_vf.depth, (float)numClusters);
	VectorSet4(params[1], (float)tileSize, (float)s_vf.width, (float)s_vf.height, (float)numLights);
	VectorSet4(params[2], 0.0f, 0.0f, s_vf.nearZ, s_vf.farZ);
	VectorSet4(params[3], p[0], p[5], p[8], p[9]);
	VectorSet4(params[4], p[12], p[13], perspective ? 1.0f : 0.0f, (float)FROXEL_LIGHTS_PER_CLUSTER);
	// The buffer is sized for the maximum light count of every froxel, so no
	// allocation can fail and the shader may use its single-atomic fast path.
	VectorSet4(params[5], 0.0f, 0.0f, (float)indexCapacity, 1.0f);

	shaderProgram_t *sp = &tr.froxelLightClusterShader;
	GLSL_BindProgram(sp);
	GLSL_SetUniformVec4N(sp, UNIFORM_FPLUSCLUSTER, params[0], 8);
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, 0, s_vfl.listBuffers[slot]);
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, 2, s_vfl.rangeBuffers[slot]);
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, 3, s_vfl.counterBuffers[slot]);
	const int timer = RB_VolumetricBeginTimer("Froxel fog light lists");
	qglDispatchCompute((numClusters + 63) / 64, 1, 1);
	RB_VolumetricEndTimer(timer);
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, 0, 0);
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, 2, 0);
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, 3, 0);
	qglMemoryBarrier(GL_TEXTURE_FETCH_BARRIER_BIT);
	GLSL_BindNullProgram();
	return qtrue;
}

static void RB_VolumetricVerifyLightListsGPU( const froxelLightRange_t *ranges,
	int numLights, int slot, int tilesX, int tilesY, int numClusters )
{
	qglMemoryBarrier(GL_BUFFER_UPDATE_BARRIER_BIT);
	std::vector<uint32_t> data((size_t)s_vfl.listCapacity);
	uint32_t used = 0;
	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, s_vfl.listBuffers[slot]);
	qglGetBufferSubData(GL_SHADER_STORAGE_BUFFER, 0,
		(GLsizeiptr)data.size() * sizeof(uint32_t), data.data());
	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, s_vfl.counterBuffers[slot]);
	qglGetBufferSubData(GL_SHADER_STORAGE_BUFFER, 0, sizeof(used), &used);
	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, 0);
	used = Q_min(used, (uint32_t)(s_vfl.listCapacity - numClusters));

	uint64_t cpuRefs = 0, gpuRefs = 0;
	int violations = 0, reported = 0;
	auto violation = [&]( int c, const char *reason ) {
		violations++;
		if ( reported++ < 5 )
		{
			const int x = c % tilesX;
			const int y = (c / tilesX) % tilesY;
			const int z = c / (tilesX * tilesY);
			ri.Printf(PRINT_ALL, "  cluster (%d,%d,%d): %s\n", x, y, z, reason);
		}
	};

	for ( int c = 0; c < numClusters; c++ )
	{
		const int x = c % tilesX;
		const int y = (c / tilesX) % tilesY;
		const int z = c / (tilesX * tilesY);
		const uint32_t header = data[c];
		const uint32_t first = header & 0xffffffu;
		const uint32_t count = header >> 24;
		gpuRefs += count;
		if ( count > FROXEL_LIGHTS_PER_CLUSTER )
			violation(c, "GPU count exceeds FROXEL_LIGHTS_PER_CLUSTER");
		if ( count && (first < (uint32_t)numClusters ||
			first + count > (uint32_t)numClusters + used) )
		{
			violation(c, "GPU index range lies outside the allocation counter");
			continue;
		}

		uint32_t cpuCount = 0, cpuAt = 0;
		for ( int n = 0; n < numLights; n++ )
		{
			const froxelLightRange_t& r = ranges[n];
			if ( x >= r.x0 && x <= r.x1 && y >= r.y0 && y <= r.y1 && z >= r.z0 && z <= r.z1 )
				cpuCount++;
		}
		cpuRefs += Q_min(cpuCount, (uint32_t)FROXEL_LIGHTS_PER_CLUSTER);
		for ( uint32_t i = 0; i < count; i++ )
		{
			const uint32_t light = data[first + i];
			qboolean found = qfalse;
			while ( cpuAt < (uint32_t)numLights )
			{
				const froxelLightRange_t& r = ranges[cpuAt++];
				if ( x >= r.x0 && x <= r.x1 && y >= r.y0 && y <= r.y1 &&
					z >= r.z0 && z <= r.z1 && (uint32_t)r.light == light )
				{
					found = qtrue;
					break;
				}
			}
			if ( !found )
				violation(c, "GPU light is not an ordered CPU-box candidate");
		}
		// The last slice skips sphere culling because its list also lights the tail.
		if ( z == s_vf.depth - 1 && count != Q_min(cpuCount, (uint32_t)FROXEL_LIGHTS_PER_CLUSTER) )
			violation(c, "last-slice list does not match CPU count");
		if ( z == s_vf.depth - 1 )
		{
			uint32_t at = 0;
			for ( int n = 0; n < numLights && at < count; n++ )
			{
				const froxelLightRange_t& r = ranges[n];
				if ( x >= r.x0 && x <= r.x1 && y >= r.y0 && y <= r.y1 && z >= r.z0 && z <= r.z1 )
				{
					if ( data[first + at] != (uint32_t)r.light )
						violation(c, "last-slice list differs from CPU order");
					at++;
				}
			}
		}
	}

	ri.Printf(PRINT_ALL,
		"Froxel light verify: CPU %llu -> GPU %llu light references, %d violation%s (%dx%dx%d)\n",
		(unsigned long long)cpuRefs, (unsigned long long)gpuRefs, violations,
		violations == 1 ? "" : "s", tilesX, tilesY, s_vf.depth);
}

// Importance for independent fixtures only. This is a ranking estimate;
// extinction and visibility still come from the actual froxel medium/shadows.
static float FogHybridImportance(const viewParms_t *view, const dlight_t *dl,
	const vec4_t heightFog, float luminance)
{
	vec3_t center;
	float radius;
	R_SpotBoundingSphere(dl, center, &radius);
	vec3_t offset;
	VectorSubtract(center, view->ori.origin, offset);
	const float depth = DotProduct(offset, view->ori.axis[0]);
	const float path = Q_min(s_vf.farZ, depth + radius) - Q_max(s_vf.nearZ, depth - radius);
	if (path <= 0)
		return 0;

	float opticalDepth = 0;
	if (heightFog[0] > 0)
		opticalDepth = path * heightFog[0] * expf(Q_min(heightFog[3],
			(heightFog[1] - center[2]) * heightFog[2]));

	// Intersect the influence and BSP fog bounds. Use its overlap projected
	// onto the view direction for a conservative participating path estimate.
	for (int i = 1; i < tr.world->numfogs; ++i)
	{
		const fog_t &fog = tr.world->fogs[i];
		if (fog.parms.depthForOpaque <= 0)
			continue;
		float overlap[3];
		for (int c = 0; c < 3; ++c)
			overlap[c] = Q_min(fog.bounds[1][c], center[c] + radius) -
				Q_max(fog.bounds[0][c], center[c] - radius);
		if (overlap[0] > 0 && overlap[1] > 0 && overlap[2] > 0)
		{
			const float projectedPath = overlap[0] * fabsf(view->ori.axis[0][0]) +
				overlap[1] * fabsf(view->ori.axis[0][1]) + overlap[2] * fabsf(view->ori.axis[0][2]);
			opticalDepth = Q_max(opticalDepth, 5.14f * Q_min(projectedPath, path) /
				fog.parms.depthForOpaque);
		}
	}

	vec3_t toEye;
	VectorSubtract(view->ori.origin, dl->origin, toEye);
	const float distance = VectorNormalize(toEye);
	const float distanceSquared = Q_max(distance * distance, 0.0625f * dl->radius * dl->radius);
	float solidAngle = 1.0f - dl->spotCosOuter;
	if (dl->areaType == DLIGHT_RECT)
	{
		vec3_t normal;
		CrossProduct(dl->areaRight, dl->areaUp, normal);
		// Allow off-axis scatter towards the camera even when the panel is edge-on.
		const float facing = Q_max(0.05f, DotProduct(normal, toEye));
		solidAngle = Q_min(1.f, 4 * dl->halfWidth * dl->halfHeight * facing / distanceSquared);
	}
	// Local volumes, particles and rain need not be represented by these
	// bounds. Keep a small ranking weight so these sources can still qualify.
	return dl->localFogScale * luminance * solidAngle *
		dl->radius * dl->radius / distanceSquared * (0.001f + Q_min(1.f, opticalDepth));
}

// Both LTC paths use four corners in the same private froxel record.
static void FogPackRectangle(float *t, const dlight_t &light, float shapeTag,
	int emitterCube, float shadowFar)
{
	VectorSet4(t, light.origin[0], light.origin[1], light.origin[2],
		Q_max(light.radius - light.areaHalfDiagonal, 1.f));
	const int shadowSlot = emitterCube >= 0 ? emitterCube / LTC_STATIC_SHADOW_SAMPLES : light.areaShadowSlot;
	VectorSet4(t + 4, light.color[0], light.color[1], light.color[2], float(shadowSlot));
	VectorSet4(t + 8, light.areaRight[0], light.areaRight[1], light.areaRight[2], light.halfWidth);
	VectorSet4(t + 12, light.areaUp[0], light.areaUp[1], light.areaUp[2], shapeTag);
	const float dynamicCube = emitterCube >= 0 || light.areaDynamicShadowSlot < 0 ? -1.f :
		float((R_LtcShadowCacheSlots() + light.areaDynamicShadowSlot) * LTC_STATIC_SHADOW_SAMPLES);
	VectorSet4(t + 16, light.halfHeight, (light.areaFlags & AREALIGHT_TWO_SIDED) ? 1.f : 0.f,
		dynamicCube, shadowFar);
}

// A model asset or material is insufficient by itself. Match the physical
// location of the emitting instance as well. The footprint test is conservative
// for a model with several emissive surfaces close to its authored aperture.
static bool FogAccentDuplicatesEmitter(const LightScene::Source &source, const dlight_t &accent,
	const FogEmitterIdentity &identity, const dlight_t &emitter)
{
	const auto &origin = source.origin;
	const bool sameModel = !origin.model.empty() && identity.model &&
		!Q_stricmp(origin.model.c_str(), identity.model);
	const bool sameMaterial = !origin.shader.empty() && identity.shader &&
		!Q_stricmp(origin.shader.c_str(), identity.shader);
	if (!sameModel && !sameMaterial)
		return false;
	const float tolerance = accent.areaHalfDiagonal + emitter.areaHalfDiagonal + 4.0f;
	return DistanceSquared(accent.origin, emitter.origin) <= tolerance * tolerance;
}

// Conservative overlap with media actually admitted to this view. Noise,
// rain exposure and depth occlusion are evaluated by injection on the GPU.
static float FogAccentOpticalDepth(const VolumetricFogBlock &media, const VolumetricParticlesBlock &particles,
	const LiquidsBlock *liquids, const viewParms_t *view, const dlight_t &light, float path)
{
	const auto *center = light.origin;
	const float radius = light.radius;
	const auto *forward = view->ori.axis[0];
	const auto boxPath = [&](const float *mins, const float *maxs) {
		float projected = 0;
		for (int axis = 0; axis < 3; ++axis)
		{
			const float overlap = Q_min(maxs[axis], center[axis] + radius) -
				Q_max(mins[axis], center[axis] - radius);
			if (overlap <= 0) return 0.f;
			projected += overlap * fabsf(forward[axis]);
		}
		return Q_min(path, projected);
	};
	float optical = 0;
	const auto &height = media.heightFog;
	const float top = media.heightFogTop[0];
	if (height[0] > 0 && (top <= 0 || center[2] - radius < height[1] + top))
	{
		const float z = top > 0 ? Q_min(center[2], (center[2] - radius + height[1] + top) * 0.5f) : center[2];
		const float fade = top > 0 ? Com_Clamp(0.f, 1.f,
			(height[1] + top - z) / (top - media.heightFogColor[3])) : 1.f;
		optical = path * height[0] * expf(Q_min(height[3], (height[1] - z) * height[2])) * fade;
	}
	for (int i = 0; i < media.numFogs; ++i)
	{
		if (media.fogColor[i][3] <= 0 ||
			(media.fogMins[i][3] && DotProduct(media.fogPlane[i], center) - media.fogPlane[i][3] < -radius))
			continue;
		optical = Q_max(optical, media.fogColor[i][3] * boxPath(media.fogMins[i], media.fogMaxs[i]));
	}
	for (int i = 0; i < int(media.localParams[0]); ++i)
	{
		// Height grades carry a density multiplier in this slot. Only
		// additive volumes have their own extinction.
		if (media.localArt[i >> 5] & (uint32_t(1) << (i & 31))) continue;
		if (media.localColor[i][3] <= 0) continue;
		const float *rows[] = {media.localX[i], media.localY[i], media.localZ[i]};
		float fraction = 1.f;
		for (const auto *row : rows)
		{
			const float span = radius * VectorLength(row);
			const float offset = DotProduct(row, center) + row[3];
			const float overlap = Q_min(1.f, offset + span) - Q_max(-1.f, offset - span);
			fraction = Q_min(fraction, span > 0 ? overlap / (2.f * span) : 0.f);
		}
		optical = Q_max(optical, media.localColor[i][3] * path * fraction);
	}
	for (int i = 0; i < int(particles.params[0]); ++i)
	{
		if (particles.center[i][3] <= 0) continue;
		vec3_t mins, maxs;
		for (int axis = 0; axis < 3; ++axis)
		{
			const float half = 1.f / particles.invExtent[i][axis];
			mins[axis] = particles.center[i][axis] - half;
			maxs[axis] = particles.center[i][axis] + half;
		}
		optical = Q_max(optical, particles.center[i][3] * boxPath(mins, maxs));
	}
	for (int i = 0; liquids && i < int(liquids->params[0]); ++i)
	{
		const int medium = int(liquids->maxs[i][3]) / 256;
		optical = Q_max(optical, liquids->material[medium * 2][3] * boxPath(liquids->mins[i], liquids->maxs[i]));
	}
	if (media.rainParams[0] > 0)
	{
		vec3_t mins, maxs;
		VectorSet(mins, view->ori.origin[0] - media.rainParams[2], view->ori.origin[1] - media.rainParams[2],
			view->ori.origin[2] - media.rainParams[2]);
		VectorSet(maxs, view->ori.origin[0] + media.rainParams[2], view->ori.origin[1] + media.rainParams[2],
			view->ori.origin[2] + media.rainParams[2]);
		optical = Q_max(optical, media.rainParams[0] * boxPath(mins, maxs));
	}
	return optical;
}

static float FogAccentProjectedArea(const float *projection, const froxelLightRange_t &range)
{
	const float depth = Q_max(-range.sphere[2], Q_max(s_vf.nearZ, 0.5f * range.sphere[3]));
	float area = 1;
	for (int axis = 0; axis < 2; ++axis)
	{
		const float scale = projection[axis * 5] / depth;
		const float center = range.sphere[axis] * scale - projection[8 + axis];
		const float extent = range.sphere[3] * scale;
		area *= Q_max(0.f, Q_min(1.f, center + extent) - Q_max(-1.f, center - extent));
	}
	return area * 0.25f;
}

#include "tr_fogbeams.inc"
#ifdef REND2_SP
bool R_LtcLightHasBrushCaster(const trRefdef_t *refdef, const dlight_t &light);
#endif
#include "tr_fogfixturebeams.inc"

static void FogAppendLibraryAccents(const LightScene::View &scene, const LightScene::FogAccentLibrary &library,
	const viewParms_t *view, const trRefdef_t *refdef, const float *projection, const VolumetricFogBlock &media,
	const VolumetricParticlesBlock &particles, const LiquidsBlock *liquids, int tileSize, int tilesX, int tilesY,
	bool mixed, bool areaEnabled, bool fogShadows, float gain, const int *activeEmitters, int numActiveEmitters,
	const FogEmitterIdentity *identities, const dlight_t *sceneLights,
	froxelLightRange_t *ranges, vec4_t *lightData, int &numLights)
{
	const auto start = std::chrono::steady_clock::now();
	const int originalCount = Q_min(refdef->num_dlights, MAX_RENDER_DLIGHTS);
	const int frame = backEndData->realFrameNumber;
	const int budget = fogAccentBudget->integer;
	const auto &previous = fogLibrarySelection;
	const bool continuity = previous.generation == scene->generation && previous.budget == budget &&
		previous.frame + 1 == frame && DistanceSquared(previous.eye, view->ori.origin) < 96.f * 96.f &&
		DotProduct(previous.forward, view->ori.axis[0]) > 0.98f &&
		fabsf(previous.fovX - view->fovX) < 1.f && fabsf(previous.fovY - view->fovY) < 1.f;
	FogLibrarySelection selection;
	selection.generation = scene->generation;
	selection.frame = frame;
	selection.budget = budget;
	selection.fovX = view->fovX;
	selection.fovY = view->fovY;
	VectorCopy(view->ori.origin, selection.eye);
	VectorCopy(view->ori.axis[0], selection.forward);

	struct Candidate {
		int entry, cube;
		const dlight_t *light;
		float shadowFar, priority;
		froxelLightRange_t range;
	};
	static std::vector<Candidate> eligible;
	eligible.clear();
	fogLibraryReports.resize(library.entries.size());
	const bool emitterAtlas = r_emitterShadows->integer && !R_CompareOff(RC_EMITTER_SHADOWS);
	for (int n = 0; n < originalCount; ++n)
	{
		const auto &light = refdef->dlights[n];
		const auto *source = R_LocalFogSource(scene, light);
		if (!source) continue;
		const int index = library.bySource[source - scene->sources.data()];
		if (index < 0) continue;
		auto &report = fogLibraryReports[index];
		if (report.stamp == fogLibraryStamp) continue;
		report = {};
		report.stamp = fogLibraryStamp;
		const auto &entry = library.entries[index];
		report.reach = Q_min(entry.reach, Q_max(light.radius - light.areaHalfDiagonal, 1.f));
		report.reason = "already in A";
		if (!mixed && (light.areaFlags & LS_FOG)) continue;
		report.reason = "no supported area shadow";
		if (light.areaType != DLIGHT_RECT || !areaEnabled || light.noShadow ||
			!fogShadows || !tr.ltcShadowArrayImage || light.areaShadowSlot < 0)
			continue;

		dlight_t bounds = light;
		bounds.radius = report.reach + light.areaHalfDiagonal;
		Candidate candidate{index, -1, &light, light.radius + light.areaHalfDiagonal, 0.f, {}};
		report.reason = "outside froxel bounds";
		if (!R_VolumetricLightRange(view, projection, &bounds, qfalse, tileSize, tilesX, tilesY, &candidate.range))
			continue;
		report.reason = "no live emitter shadow";
		if (emitterAtlas)
		{
			candidate.cube = R_EmitterShadowCube(refdef, &light, &candidate.shadowFar);
			if (candidate.cube < 0 || candidate.cube / LTC_STATIC_SHADOW_SAMPLES != light.areaShadowSlot)
				continue;
		}
		report.reason = "active emitter on same object";
		if (!mixed && std::any_of(activeEmitters, activeEmitters + numActiveEmitters, [&](int i) {
			return FogAccentDuplicatesEmitter(*source, light, identities[i - originalCount], sceneLights[i]);
		}))
			continue;

		const float depth = -candidate.range.sphere[2];
		const float path = Q_min(s_vf.farZ, depth + bounds.radius) - Q_max(s_vf.nearZ, depth - bounds.radius);
		float optical = path > 0 ? FogAccentOpticalDepth(media, particles, liquids, view, bounds, path) : 0.f;
#ifdef REND2_SP
		if (!(optical > 0.f) && path > 0.f)
			optical = FixtureBeamAccentOptical(scene, entry.source, path);
#endif
		report.reason = "no participating medium in reach";
		if (!(optical > 0)) continue;

		vec3_t toEye, normal;
		VectorSubtract(view->ori.origin, light.origin, toEye);
		const float distance = VectorNormalize(toEye);
		CrossProduct(light.areaRight, light.areaUp, normal);
		float facing = DotProduct(normal, toEye);
		if (light.areaFlags & AREALIGHT_TWO_SIDED) facing = fabsf(facing);
		const float aperture = 4.f * light.halfWidth * light.halfHeight;
		const float solidAngle = Q_min(1.f, aperture * Q_max(0.05f, facing) /
			Q_max(distance * distance, Q_max(aperture, 0.0625f * report.reach * report.reach)));
		const float luminance = 0.2126f * light.color[0] + 0.7152f * light.color[1] + 0.0722f * light.color[2];
		report.scale = gain * entry.weight * source->fogScale;
		report.score = report.scale * luminance * solidAngle *
			FogAccentProjectedArea(projection, candidate.range) * Q_min(1.f, optical);
		report.reason = "zero projected contribution";
		if (!(report.score > 0) || !std::isfinite(report.score)) continue;
#ifdef REND2_SP
		if (FixtureBeamSceneOwns(scene, entry.source))
		{
			report.reason = "same ID already uploaded by Scene";
			++fixtureBeamFrame.duplicates;
			continue;
		}
#endif

		const bool incumbent = continuity && std::binary_search(previous.sources.begin(),
			previous.sources.begin() + previous.count, entry.source);
		// A challenger must beat a still-eligible incumbent by 12%. A cut or
		// a missing shadow gives up the slot immediately.
		candidate.priority = report.score * (incumbent ? 1.12f : 1.f);
		eligible.push_back(candidate);
	}
	std::sort(eligible.begin(), eligible.end(), [&](const Candidate &a, const Candidate &b) {
		return a.priority != b.priority ? a.priority > b.priority : library.entries[a.entry].id < library.entries[b.entry].id;
	});

	const int available = Q_min(budget, MAX_RENDER_DLIGHTS - numLights);
	const char *mute = r_volumetricFogAccentMute->string;
	int mutedSource = -1;
	for (const auto &candidate : eligible)
	{
		auto &report = fogLibraryReports[candidate.entry];
		const auto &entry = library.entries[candidate.entry];
		report.rank = int(&candidate - eligible.data()) + 1;
		if (mixed) ++fogMixCounts[FogInputAccent].candidates;
		if (report.rank > available)
		{
			report.reason = report.rank > budget ? "accent budget" : "froxel record budget";
			if (mixed) ++fogMixCounts[FogInputAccent].budget;
			continue;
		}

		const bool muted = *mute && !Q_stricmp(entry.id.c_str(), mute);
		if (muted) mutedSource = entry.source;
		selection.sources[selection.count++] = entry.source;
		ranges[numLights] = candidate.range;
		ranges[numLights].light = numLights;
		float *t = lightData[numLights * FROXEL_LIGHT_TEXELS];
		FogPackRectangle(t, *candidate.light, -4000.f - report.reach, candidate.cube, candidate.shadowFar);
		VectorScale(t + 4, muted ? 0.f : report.scale, t + 4);
		if (mixed)
		{
			t[7] += 32768.f * (FogInputAccent + 1);
			++fogMixCounts[FogInputAccent].uploaded;
		}
		report.reason = muted ? "muted after selection" : "uploaded";
		report.gpu = numLights++;
		VectorCopy(t + 4, report.rgb);
	}

	// Rank changes within the same set neither reorder the temporal key nor
	// cause a history cut. A contribution change (including mute) still does.
	std::sort(selection.sources.begin(), selection.sources.begin() + selection.count);
	if (selection.count)
	{
		fogAccentHistory = (0x27f02u ^ unsigned(scene->generation)) * 16777619u;
		for (int i = 0; i < selection.count; ++i)
			fogAccentHistory = (fogAccentHistory ^ unsigned(selection.sources[i] + 1)) * 16777619u;
		fogAccentHistory = (fogAccentHistory ^ unsigned(mutedSource + 1)) * 16777619u;
		if (!mixed)
			fogAccentHistory = (fogAccentHistory ^ unsigned(r_volumetricFogAccent->modificationCount)) * 16777619u;
	}
	fogLibrarySelection = selection;
	fogLibrarySelectMsec = std::chrono::duration<double, std::milli>(
		std::chrono::steady_clock::now() - start).count();
}

#ifdef REND2_SP
shaderProgram_t *GLSL_FogFixtureInject(bool compute, bool bounded);
shaderProgram_t *GLSL_FogShaftInject(bool bounded);

static bool FogFixtureHasAmbient(const VolumetricFogBlock &block, const VolumetricParticlesBlock &particles,
	const LiquidsBlock *liquids)
{
	if (block.heightFog[0] > 0.f || block.rainParams[0] > 0.f || block.rainGround[0] > 0.f ||
		particles.params[0] > 0.f || (liquids && liquids->params[0] > 0.f))
		return true;
	for (int i = 0; i < block.numFogs; ++i)
		if (block.fogColor[i][3] > 0.f)
			return true;
	for (int i = 0; i < int(block.localParams[0]); ++i)
	{
		const bool grade = block.localArt[i >> 5] & (uint32_t(1) << (i & 31));
		if (!grade && block.localColor[i][3] > 0.f)
			return true;
	}
	return false;
}
#endif

static void R_VolumetricBuildLightLists( VolumetricFogBlock *block, const viewParms_t *view,
	const trRefdef_t *refdef, const float *froxelProjection, int isolation, int audit, bool tagStatic,
	int hybridMode, const VolumetricParticlesBlock &particles, const LiquidsBlock *liquids,
	float accentWeight, int probeInput )
{
	const bool mixed = R_FogMixActive();
#ifdef REND2_SP
	fixtureBeamFrame = {};
	fixtureBeamFrame.ambient = !FixtureBeamIndependent() ||
		(!FixtureBeamDisabled() && FogFixtureHasAmbient(*block, particles, liquids));
	const auto *fixtures = probeInput < 0 || !FixtureBeamIndependent() ? FixtureBeamsForView(view, refdef) : nullptr;
	const bool fixtureCompute = s_vf.computeAvailable && tr.volumetricInjectComputeShader.program &&
		tr.volumetricIntegrateComputeShader.program;
	const bool fixtureMixRequested = fixtures && mixed && fixtureBeamMix->integer &&
		isolation == FogAllLights && audit == FogAuditOff;
	fixtureBeamFrame.mix = fixtureMixRequested && GLSL_FogFixtureInject(fixtureCompute, false);
	const bool fixtureMixLights = fixtureBeamFrame.mix && FixtureBeamBeginMix(*fixtures);
	if (fixtureMixRequested && !fixtureBeamFrame.mix)
		fixtureBeamFrame.status = "fixture shader unavailable";
	const auto fixtureListStart = fixtures && fixtureBeamFrame.mix ?
		std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point{};
	static std::vector<int> fixtureSources;
#endif
	for (auto &counts : fogMixCounts) counts = {};
	block->lightTileSize = 0;
	block->lightTilesX = 0;
	block->lightTilesY = 0;
	VectorSet4(block->selfShadowLights, -1.0f, -1.0f, -1.0f, -1.0f);
	s_vfl.hasLights = qfalse;
	localFogFrame = backEndData->realFrameNumber;
	for (auto &counts : localFogUploads) counts = {};
	Com_Memset(fogLightUploads, 0, sizeof(fogLightUploads));
	fogAuditMuted = 0;
	fogHybridCounts = {};
	numFogAccentReports = 0;
	fogAccentHistory = 0;
	fogAccentMode = nullptr;
	fogLibraryReport = nullptr;
	fogLibrarySelectMsec = 0;
	++fogLibraryStamp;
	const bool accentRequested = mixed ? accentWeight > 0 :
		r_volumetricFogAccent && r_volumetricFogAccent->value > 0;
	const auto accentScene = accentWeight > 0 && R_LocalSceneRequested() ?
		R_LightSceneSnapshot() : LightScene::View{};
	if (accentRequested)
		fogAccentMode = !accentWeight ? "requires BSP A with full fog and LTC" :
			!accentScene ? "LightScene local publication unavailable" : "map outside pilot";
	const auto *library = accentScene && r_vfogAccentLibrary && r_vfogAccentLibrary->integer ?
		R_LocalFogAccentLibrary(accentScene, &fogAccentMode) : nullptr;
	fogLibraryReport = library;
	const bool libraryEnabled = r_vfogAccentLibrary && r_vfogAccentLibrary->integer;
	const bool hasLibrary = library && !library->entries.empty();
	if (accentScene && !libraryEnabled)
	{
		for (const auto &pilot : lightScenePilots)
			if (accentScene->world.map == pilot.map)
				fogAccentReports[numFogAccentReports++] = {&pilot, "not evaluated", -1, 0.f};
		if (numFogAccentReports)
			fogAccentMode = mixed ? "independent accents" : "BSP A with selected accents";
	}
	const bool hasAccents = numFogAccentReports || hasLibrary;
	s_vfl.stats = {};

#ifdef REND2_SP
	BeamResetView();
#endif
	if (!s_vfl.lightBuffers[0] || (!mixed && r_volumetricFogDlightScale->value <= 0.0f))
		return;
#ifdef REND2_SP
	if (isolation == FogAllLights && audit == FogAuditOff &&
		(probeInput < 0 || probeInput == FogInputModelBeams))
		BeamSelect(refdef, view, froxelProjection, block->heightFog, block->heightFogTop[0]);
#endif

	int lightIndexes[MAX_RENDER_DLIGHTS];
	int shadowLayers[MAX_RENDER_DLIGHTS];
	int numSceneLights = mixed ? 0 : R_GetDlightList(refdef, lightIndexes, shadowLayers, MAX_RENDER_DLIGHTS);
	static dlight_t allLights[MAX_RENDER_DLIGHTS];
	static dlight_t mixedMaterials[MAX_RENDER_DLIGHTS];
	static std::vector<dlight_t> privateAreas;
	static FogEmitterIdentity emitterIdentities[MAX_RENDER_DLIGHTS];
	int activeEmitters[MAX_RENDER_DLIGHTS];
	int numActiveEmitters = 0;
	const int originalCount = Q_min(refdef->num_dlights, MAX_RENDER_DLIGHTS);
	const auto emitterStart = std::chrono::steady_clock::now();
	R_LightFieldUpdate(refdef, view, isolation == FogAllLights && audit == FogAuditOff);
	const int extra = isolation == FogAllLights && R_FogLocalLightsEnabled() ?
		R_VolumetricEmitterLights(refdef, view->ori.origin, mixed ? mixedMaterials : allLights + originalCount,
			mixed ? MAX_RENDER_DLIGHTS : MAX_RENDER_DLIGHTS - originalCount,
			!mixed && hasAccents ? emitterIdentities : nullptr) : 0;
	if (extra && !mixed)
		std::copy_n(refdef->dlights, originalCount, allLights);
	s_vfl.stats.emitterMsec = std::chrono::duration<double, std::milli>(
		std::chrono::steady_clock::now() - emitterStart).count();
	if (r_speeds->integer == 101 && s_vfl.stats.emitterMsec >= 25.0)
		ri.Printf(PRINT_ALL, "Runtime emitters: frame %d took %.3f ms (%d lights)\n",
			backEndData->realFrameNumber, s_vfl.stats.emitterMsec, extra);
	const dlight_t *sceneLights = extra && !mixed ? allLights : refdef->dlights;
	for (int i = 0; !mixed && i < extra && numSceneLights < MAX_RENDER_DLIGHTS; ++i) {
		lightIndexes[numSceneLights] = originalCount + i;
		shadowLayers[numSceneLights++] = -1;
	}
	// The legacy light list excludes area emitters. Append rectangles when
	// requested, and sabers (mode 2 retains its shadowed point proxy).
	for (int i = 0; !mixed && i < originalCount && numSceneLights < MAX_RENDER_DLIGHTS; ++i)
	{
		if ( refdef->dlights[i].areaType == DLIGHT_LINE ||
			(refdef->dlights[i].areaType == DLIGHT_RECT && r_volumetricAreaLights->integer &&
			 !R_CompareOff(RC_VOLUMETRICAREALIGHTS) && R_VolumetricLegacyEmitter(refdef->dlights+i)) )
		{
			lightIndexes[numSceneLights] = i;
			shadowLayers[numSceneLights++] = R_ForwardPlusLightShadowSlot(i);
		}
	}
	if (numSceneLights <= 0 && !mixed && !hasAccents)
		return;
	struct fogCandidate_t {
		const dlight_t *dl;
		int light, shadowLayer, shape;
		FogLightSource source;
		FogInput input;
		float score, gain;
	};
	static std::vector<fogCandidate_t> candidates;
	candidates.clear();
	const bool areaEnabled = mixed || (r_volumetricAreaLights->integer && !R_CompareOff(RC_VOLUMETRICAREALIGHTS));
	const auto lineAsArea = [&](const dlight_t *dl, FogInput input) {
		return qboolean(dl->areaType == DLIGHT_LINE &&
			((dl->areaFlags & LS_LOCAL) || (mixed && input == FogInputMap) || r_ltcSaberAreaLights->integer != 2));
	};
	const auto candidateFor = [&](const dlight_t *dl, int index, int shadow, FogInput input, FogLightSource source) {
		const int shape = dl->areaType == DLIGHT_RECT ? 2 : dl->areaType == DLIGHT_LINE ? 3 : dl->spot ? 1 : 0;
		const bool independent = source == FogHybrid;
		if (independent)
		{
			++fogHybridCounts.seen;
			if (!mixed && (hybridMode != 2 || (!dl->spot && shape != 2)))
			{
				++fogHybridCounts.disabled;
				return;
			}
			if (!(dl->localFogScale > 0))
			{
				++fogHybridCounts.muted;
				return;
			}
		}
		if (source == FogAuthored)
		{
			auto &counts = localFogUploads[shape];
			++counts.selected;
			if (!(dl->areaFlags & LS_FOG) || (dl->areaType != DLIGHT_POINT && !areaEnabled))
			{
				++counts.filtered;
				return;
			}
		}
		if ((isolation == FogAuthoredLights && source != FogAuthored) ||
			(isolation >= FogGameplayLights && source != FogGameplay))
			return;
		const qboolean lineFog = lineAsArea(dl, input);
		vec3_t nearest;
		VectorCopy(dl->origin, nearest);
		float radius = dl->radius;
		if ( lineFog )
		{
			vec3_t delta;
			VectorSubtract(view->ori.origin, dl->origin, delta);
			VectorMA(nearest, Com_Clamp(-dl->halfWidth, dl->halfWidth,
				DotProduct(delta, dl->areaRight)), dl->areaRight, nearest);
			radius = Q_max(dl->radius - dl->areaHalfDiagonal, 1.0f);
		}
		else if ( dl->areaType == DLIGHT_LINE )
			radius = Q_max(dl->radius - dl->areaHalfDiagonal, 1.0f);
		const float minDistSq = 0.0625f * radius * radius;
		const float *fogColor = lineFog || dl->areaType != DLIGHT_LINE ?
			dl->color : dl->areaFogColor;
		const float luminance = 0.2126f * fogColor[0] + 0.7152f * fogColor[1] +
			0.0722f * fogColor[2];
		const float gain = mixed ? R_FogMixGain(input) *
			((independent || input == FogInputScene) ? dl->localFogScale : 1.f) : 1.f;
		if (gain <= 0.f) return;
		const float score = independent ? FogHybridImportance(view, dl, block->heightFog, luminance) :
			luminance * (lineFog ? 0.25f : 1.0f) *
			radius * radius / Q_max(DistanceSquared(view->ori.origin, nearest), minDistSq);
		candidates.push_back({dl, index, shadow, shape, source, input, score * gain, gain});
		if (mixed && source != FogMaterial)
			++fogMixCounts[input].candidates;
	};
	if (mixed && R_FogLocalLightsEnabled())
	{
		for (int i = 0; i < originalCount; ++i)
		{
			const auto &dl = refdef->dlights[i];
			// Static/RC surface records are gathered independently below.
			if ((dl.areaFlags & LS_LOCAL) || dl.areaId >= 0) continue;
			const bool fixture = (dl.areaFlags & FOG_HYBRID_PLACED) != 0;
			const auto input = (dl.areaFlags & (FogPlacedLight | FOG_HYBRID_PLACED)) ? FogInputPlaced :
				(dl.areaFlags & (FogFxLight | FX_FILL_LIGHT)) ? FogInputFx : FogInputGameplay;
			const int shadow = R_ForwardPlusActive() ? R_ForwardPlusLightShadowSlot(i) :
				i < MAX_DLIGHTS ? i : -1;
			candidateFor(&dl, i, shadow, input, fixture ? FogHybrid : FogGameplay);
		}
		for (int i = 0; i < extra; ++i)
			candidateFor(mixedMaterials + i, originalCount + i, -1,
				FogMaterialInput(mixedMaterials[i].areaFlags), FogMaterial);
		privateAreas.clear();
#ifdef REND2_SP
		fixtureSources.clear();
		R_GatherFogMixAreaLights(refdef, privateAreas, fixtures ? fixtures->scene.get() : nullptr,
			fixtures ? &fixtureSources : nullptr);
#else
		R_GatherFogMixAreaLights(refdef, privateAreas);
#endif
		for (int i = 0; i < int(privateAreas.size()); ++i)
		{
			const auto &dl = privateAreas[i];
			const auto input = FogInput(-1 - dl.areaId);
			candidateFor(&dl, originalCount + extra + i, -1, input,
				input == FogInputScene ? FogAuthored : FogMap);
		}
	}
	else if (!mixed)
	{
		for (int i = 0; i < numSceneLights; ++i)
		{
			const int index = lightIndexes[i];
			const auto *dl = sceneLights + index;
			const auto source = (dl->areaFlags & FOG_HYBRID_PLACED) ? FogHybrid : index >= originalCount ? FogMaterial :
				(dl->areaFlags & LS_LOCAL) ? FogAuthored : dl->areaId >= 0 ? FogMap : FogGameplay;
			candidateFor(dl, index, shadowLayers[i], FogInputCount, source);
		}
	}
	bool hasModelBeams = false;
	bool hasFixtureMix = false;
#ifdef REND2_SP
	hasModelBeams = !beamChosen.empty() && !beamHideOnly->integer;
	hasFixtureMix = fixtureMixLights;
#endif
	if (candidates.empty() && !hasAccents && !hasModelBeams && !hasFixtureMix)
		return;
	std::sort(candidates.begin(), candidates.end(), [mixed](const fogCandidate_t& a, const fogCandidate_t& b) {
		if (!mixed)
		{
			// A keeps its original priority; additions fill remaining slots.
			if ((a.source == FogHybrid) != (b.source == FogHybrid))
				return b.source == FogHybrid;
			const bool localA = a.source == FogAuthored;
			const bool localB = b.source == FogAuthored;
			if (localA != localB) return localA < localB;
		}
		return a.score != b.score ? a.score > b.score : a.light < b.light;
	});

	const auto buildStart = std::chrono::steady_clock::now();
	const int tileSize = R_VolumetricLightTileSize();
	const int tilesX = (s_vf.width + tileSize - 1) / tileSize;
	const int tilesY = (s_vf.height + tileSize - 1) / tileSize;
	const int numClusters = tilesX * tilesY * s_vf.depth;
	R_VolumetricEnsureLightListCapacity(numClusters);

	// lights touching the volume, in importance order
	static_assert(FROXEL_LIGHT_TEXELS == 5 && sizeof(vec4_t) == 16, "froxel RGBA32F layout");
	static vec4_t lightData[MAX_RENDER_DLIGHTS * FROXEL_LIGHT_TEXELS
#ifdef REND2_SP
		+ BeamLimit * BeamTexels + FixtureBeamLimit * (FixtureBeamTexels + FixtureDirectionalTexels) + FixtureDustBoundsTexels
#endif
	];
	static float fogScale[MAX_RENDER_DLIGHTS];
	static FogLightSource sourceKinds[MAX_RENDER_DLIGHTS];
	const bool scaleFog = r_lightSceneFogScaleEnable->integer && R_LocalSceneRequested() && r_lightSceneFog->integer;
	static froxelLightRange_t ranges[MAX_RENDER_DLIGHTS];
	const qboolean cookiesActive = R_LightCookiesActive();
	const bool scaleUploaded = !mixed && (scaleFog || hybridMode == 2);
	const bool fogShadows = r_volumetricFogDlightShadows->integer && r_dlightMode->integer >= 2;
	int hybridLights = 0;
	int beamLights = 0;
#ifdef REND2_SP
	beamLights = BeamPackLights(lightData, ranges, sourceKinds);
#endif
	int numLights = beamLights;
	for (const auto &candidate : candidates)
	{
		const auto *dl = candidate.dl;
#ifdef REND2_SP
		const LightScene::Source *fixtureSource = nullptr;
		FixtureBeamDecision *fixtureDecision = nullptr;
		bool fixtureLiveShadow = true;
		if (fixtures && (!FixtureBeamIndependent() || fixtureMixLights) && candidate.source == FogAuthored)
		{
			const size_t index = size_t(candidate.light - originalCount - extra);
			fixtureSource = mixed ?
				(index < fixtureSources.size() ? &fixtures->scene->sources[fixtureSources[index]] : nullptr) :
				R_LocalFogSource(fixtures->scene, *dl);
			const int entry = fixtureBeamFrame.mix ? FixtureBeamIndex(*fixtures, fixtureSource) : -1;
			if (entry >= 0 && !FixtureBeamViewFilter(fixtures->entries[entry]))
				fixtureDecision = &FixtureBeamDecide(entry);
		}
#endif
		auto *input = mixed ? &fogMixCounts[candidate.input] : nullptr;
		const bool independent = candidate.source == FogHybrid;
		if (independent && hybridLights >= FogHybridMaxLights)
		{
			++fogHybridCounts.overBudget;
			if (input) ++input->budget;
			continue;
		}
		auto *counts = candidate.source == FogAuthored ? &localFogUploads[candidate.shape] : nullptr;
		const qboolean lineFog = lineAsArea(dl, candidate.input);
		const bool overBudget = numLights == MAX_RENDER_DLIGHTS;
		froxelLightRange_t discardedRange;
		froxelLightRange_t *range = overBudget ? &discardedRange : &ranges[numLights];
		// the light field has the rest of this lamp
		if ( !mixed && R_LightFieldLampCutOff(*dl) )
			continue;
		dlight_t nearPart;
		const float nearDistance = mixed ? 0.0f : R_LightFieldLiveRange(*dl);
		if ( nearDistance > 0.0f )
		{
			nearPart = *dl;
			nearPart.radius = Q_min(dl->radius, nearDistance + dl->areaHalfDiagonal);
		}
		if ( !R_VolumetricLightRange(view, froxelProjection, nearDistance > 0.0f ? &nearPart : dl, lineFog,
				tileSize, tilesX, tilesY, range) )
		{
#ifdef REND2_SP
			if (fixtureDecision) fixtureDecision->reason = "outside Scene froxel bounds";
#endif
			if (counts) ++counts->outside;
			if (independent) ++fogHybridCounts.outside;
			continue;
		}
		if (overBudget)
		{
#ifdef REND2_SP
			if (fixtureDecision) fixtureDecision->reason = "froxel record budget";
#endif
			if (input) ++input->budget;
			continue;
		}
		range->light = numLights;
		if (scaleUploaded)
			fogScale[numLights] = independent || (scaleFog && (dl->areaFlags & LS_LOCAL)) ? dl->localFogScale : 1.f;
		// spot lights without shadow (SPOTLIGHT_NOSHADOW, r_spotLightShadows 0) and
		// the legacy cube index of a light that has none
		const int shadowLayer = R_DlightCastsShadow(dl) ? candidate.shadowLayer : -1;
		const float projected = (shadowLayer >= 0 && dl->spotShadowSlot == shadowLayer) ? 1.0f : 0.0f;
		if (independent && (dl->areaFlags & FOG_HYBRID_COOKIE) &&
			(!cookiesActive || dl->cookieLayer < 0))
		{
			++fogHybridCounts.noCookie;
			continue;
		}
		if (independent && dl->spot && (!fogShadows || !tr.pointShadowArrayImage || shadowLayer < 0))
		{
			++fogHybridCounts.noShadow;
			continue;
		}
		float *t = lightData[numLights * FROXEL_LIGHT_TEXELS];
		if ( dl->areaType == DLIGHT_RECT )
		{
			// Keep the five-texel ABI: right/width, up/type, height/flags/shadows.
			float emitterFar = dl->radius + dl->areaHalfDiagonal;
			// Do not leak an unoccluded local lamp through a wall while
			// its four cubes are still waiting for the per-frame budget.
			if ((dl->areaFlags & LS_LOCAL) && !dl->noShadow && dl->areaShadowSlot < 0 &&
				r_ltcStaticShadows->integer && r_volumetricFogDlightShadows->integer &&
				r_dlightMode->integer >= 2 && tr.pointShadowArrayImage && tr.ltcShadowArrayImage &&
				(!r_emitterShadows->integer || R_CompareOff(RC_EMITTER_SHADOWS)))
			{
#ifdef REND2_SP
				if (fixtureDecision) fixtureDecision->reason = "no shadow";
#endif
				if (counts) ++counts->waitingShadow;
				continue;
			}
			const int emitterCube = (dl->areaFlags & LS_LOCAL) ?
				(mixed && dl->areaShadowSlot >= 0 && r_emitterShadows->integer ?
				 R_EmitterShadowCube(refdef, dl, &emitterFar) : -1) : R_EmitterShadowCube(refdef, dl, &emitterFar);
			if (independent && (!fogShadows || dl->noShadow || !tr.ltcShadowArrayImage ||
				(emitterCube < 0 && dl->areaShadowSlot < 0 && dl->areaDynamicShadowSlot < 0)))
			{
				++fogHybridCounts.noShadow;
				continue;
			}
#ifdef REND2_SP
			if (fixtureDecision && FixtureBeamIndependent() && r_emitterShadows->integer && !R_CompareOff(RC_EMITTER_SHADOWS))
				fixtureLiveShadow = emitterCube >= 0 && emitterCube / LTC_STATIC_SHADOW_SAMPLES == dl->areaShadowSlot;
#endif
			FogPackRectangle(t, *dl, mixed ?
				(candidate.source == FogMaterial ? -3000.f : -2000.f) :
				(candidate.light >= originalCount ? -3000.f : -2000.f) - nearDistance,
				emitterCube, emitterCube >= 0 ? emitterFar : dl->radius + dl->areaHalfDiagonal);
		}
		else if ( lineFog )
		{
			// The API's range is the old single-blade point-light radius in SP.
			VectorSet4(t + 0, dl->origin[0], dl->origin[1], dl->origin[2],
				Q_max(dl->radius - dl->areaHalfDiagonal, 1.0f));
			const bool capsule = (dl->areaFlags & LS_LOCAL) || (mixed && candidate.input == FogInputMap);
			if (capsule)
				VectorSet4(t + 4, dl->color[0], dl->color[1], dl->color[2], -1.f);
			else if (r_pbrPhysical->integer)
				VectorSet4(t + 4, dl->areaFogColor[0], dl->areaFogColor[1],
					dl->areaFogColor[2], (float)shadowLayer);
			else
				VectorSet4(t + 4, dl->color[0] * 0.25f, dl->color[1] * 0.25f,
					dl->color[2] * 0.25f, (float)shadowLayer);
			VectorSet4(t + 8, dl->areaRight[0], dl->areaRight[1], dl->areaRight[2], dl->radius);
			VectorSet4(t + 12, dl->halfWidth, -1.0f, -1.0f, -1000.0f);
			VectorSet4(t + 16, dl->halfHeight, capsule ? 1.0f : 0.0f, 0.0f, 0.0f);
		}
		else if ( dl->areaType == DLIGHT_LINE )
		{
			// Mode 2 keeps the legacy point-light fog response and midpoint
			// dynamic shadow, independently of the LTC surface intensity.
			VectorSet4(t + 0, dl->origin[0], dl->origin[1], dl->origin[2],
				Q_max(dl->radius - dl->areaHalfDiagonal, 1.0f));
			VectorSet4(t + 4, dl->areaFogColor[0], dl->areaFogColor[1],
				dl->areaFogColor[2], (float)shadowLayer);
			VectorSet4(t + 8, 0.0f, 0.0f, 0.0f, -2.0f);
			VectorSet4(t + 12, -1.0f, 0.0f, -1.0f, dl->radius);
			VectorSet4(t + 16, dl->halfHeight, 0.0f, 0.0f, 0.0f);
		}
		else
		{
			VectorSet4(t + 0, dl->origin[0], dl->origin[1], dl->origin[2], dl->radius);
			VectorSet4(t + 4, dl->color[0], dl->color[1], dl->color[2], (float)shadowLayer);
			VectorSet4(t + 8, dl->spotDir[0], dl->spotDir[1], dl->spotDir[2], dl->spotCosOuter);
			VectorSet4(t + 12, dl->spotCosInner, (dl->areaFlags & LS_LOCAL) ? R_LocalSpotTag(dl->areaFlags) : projected,
				cookiesActive ? (float)dl->cookieLayer : -1.0f, dl->cookieRoll);
			VectorSet4(t + 16, dl->emitterRadius,
				independent && (dl->areaFlags & FOG_HYBRID_COOKIE) ? 1.0f : 0.0f, 0.0f, 0.0f);
		}
		if (counts)
		{
			++counts->uploaded;
			if (fogProbeFrame >= 0 && backEndData->realFrameNumber - fogProbeFrame <= 1)
				ri.Printf(PRINT_ALL, "Fog probe light id=%d shape=%d scale=%.9g\n",
					dl->areaId, candidate.shape, scaleFog ? dl->localFogScale : 1.f);
		}
#ifdef REND2_SP
		if (fixtureSource)
		{
			if (fixtureDecision) *fixtureDecision = {"Scene without shape", "Scene", numLights};
			FixtureBeamConsider(*fixtures, fixtureSource, *dl, refdef, view, fogShadows,
				fixtureLiveShadow ? int(t[7]) : -1, candidate.score, numLights);
		}
#endif
		if (mixed)
		{
			VectorScale(t + 4, candidate.gain, t + 4);
			t[7] += 32768.f * (candidate.input + 1);
			++input->uploaded;
		}
		else if (tagStatic && candidate.source != FogGameplay)
			t[7] -= 65536.f; // tag static provenance in the private fog shadow index
		if (audit != FogAuditOff) sourceKinds[numLights] = candidate.source;
		++fogLightUploads[candidate.source][candidate.shape];
		if (independent) ++hybridLights;
		if (!mixed && hasAccents && candidate.source == FogMaterial)
			activeEmitters[numActiveEmitters++] = candidate.light;
		numLights++;
	}

	// media self-shadow of the dynamic lights (r_volumetricSelfShadow 2): only
	// the strongest few march through the media, scored by the light arriving
	// near the camera, luminance * radius^2 / max(distance, radius / 4)^2
	if ( tr.froxelMediaImage && r_volumetricSelfShadow->integer >= 2 )
	{
		const int maxShadowed = Com_Clampi(0, 4, r_volumetricSelfShadowMaxLights->integer);
		float best[4] = { 0.0f, 0.0f, 0.0f, 0.0f };
		const int firstHybrid = mixed ? numLights : numLights - hybridLights;
		int firstSlot = 0;
		for ( int n = beamLights; n < numLights; n++ )
		{
			// Hybrid lights were appended after the original records. They can
			// use spare marches without changing the visibility of those records.
			if (n == firstHybrid)
				while (firstSlot < maxShadowed && best[firstSlot] > 0.0f)
					++firstSlot;
			if (firstSlot == maxShadowed)
				break;
			const float *t = lightData[n * FROXEL_LIGHT_TEXELS];
			const float radius = t[3];
			const float luminance = 0.2126f * t[4] + 0.7152f * t[5] + 0.0722f * t[6];
			const float dist = Q_max(Distance(t, view->ori.origin), 0.25f * radius);
			const float strength = !mixed && n >= firstHybrid ? luminance * fogScale[n] : luminance;
			const float score = strength * radius * radius / Q_max(dist * dist, 1.0f);
			if ( score <= 0.0f )
				continue;
			for ( int k = firstSlot; k < maxShadowed; k++ )
			{
				if ( score > best[k] )
				{
					for ( int m = maxShadowed - 1; m > k; m-- )
					{
						best[m] = best[m - 1];
						block->selfShadowLights[m] = block->selfShadowLights[m - 1];
					}
					best[k] = score;
					block->selfShadowLights[k] = (float)n;
					break;
				}
			}
		}
	}

	// After compaction and self-shadow selection, scale only the private
	// froxel colorLayer.rgb. Its alpha is the shadow layer for every shape.
	if (scaleUploaded)
	{
		for (int n = 0; n < numLights; ++n)
		{
			if (fogScale[n] == 1.f) continue;
			vec4_t &color = lightData[n * FROXEL_LIGHT_TEXELS + 1];
			VectorScale(color, fogScale[n], color);
		}
	}

	// Use only slots left after A and its media-shadow budget. The source
	// survives the ordinary LTC selector and uses the same resident shadow map.
	if (hasLibrary)
		FogAppendLibraryAccents(accentScene, *library, view, refdef, froxelProjection, *block,
			particles, liquids, tileSize, tilesX, tilesY, mixed, areaEnabled, fogShadows,
			mixed ? accentWeight : 2.f * accentWeight, activeEmitters, numActiveEmitters,
			emitterIdentities, sceneLights, ranges, lightData, numLights);
	int numAccents = 0;
	for (int i = 0; i < numFogAccentReports; ++i)
	{
		auto &report = fogAccentReports[i];
		const auto &pilot = *report.pilot;
		const auto found = accentScene->byId.find(pilot.id);
		report.reason = "ID missing before LTC";
		if (found == accentScene->byId.end())
			continue;
		const auto &source = accentScene->sources[found->second];
		report.reason = "excluded proxy or non-emitter";
		if (source.fogProxy || source.origin.fxEntity >= 0 || !source.origin.effect.empty() ||
			!source.fxBounceEntities.empty())
			continue;
		report.reason = "no Fog channel or zero fogScale";
		if (!source.channels[LightScene::Fog] || source.fogScale <= 0)
			continue;
		report.reason = "muted by ID";
		if (!Q_stricmp(pilot.id, r_volumetricFogAccentMute->string))
			continue;

		const dlight_t *light = nullptr;
		for (int n = 0; n < originalCount; ++n)
			if (R_LocalFogSource(accentScene, refdef->dlights[n]) == &source)
			{
				light = &refdef->dlights[n];
				break;
			}
		report.reason = "not submitted by local selector";
		if (!light)
			continue;
		report.reason = "already in A";
		if (!mixed && (light->areaFlags & LS_FOG))
			continue;
		report.reason = "active emitter on same object";
		if (!mixed && std::any_of(activeEmitters, activeEmitters + numActiveEmitters, [&](int n) {
			return FogAccentDuplicatesEmitter(source, *light, emitterIdentities[n - originalCount], sceneLights[n]);
		}))
			continue;

		report.reason = "no live spot shadow";
		if (light->spot)
			continue; // RC spots never acquire a scene shadow. Leave their surface path alone.
		report.reason = "no supported area shadow";
		if (light->areaType != DLIGHT_RECT || !areaEnabled || light->noShadow ||
			!fogShadows || !tr.ltcShadowArrayImage || light->areaShadowSlot < 0)
			continue;
		float shadowFar = light->radius + light->areaHalfDiagonal;
		int emitterCube = -1;
		if (r_emitterShadows->integer && !R_CompareOff(RC_EMITTER_SHADOWS))
		{
			// The refreshed emitter atlas uses a different depth projection.
			// Verify that the resident cube belongs to this submitted rectangle.
			emitterCube = R_EmitterShadowCube(refdef, light, &shadowFar);
			if (emitterCube < 0 || emitterCube / LTC_STATIC_SHADOW_SAMPLES != light->areaShadowSlot)
				continue;
		}
#ifdef REND2_SP
		if (FixtureBeamSceneOwns(accentScene, int(found->second)))
		{
			report.reason = "same ID already uploaded by Scene";
			++fixtureBeamFrame.duplicates;
			continue;
		}
#endif
		report.reason = "27H or record budget";
		if (mixed) ++fogMixCounts[FogInputAccent].candidates;
		if (numAccents == FogHybridMaxLights || numLights == MAX_RENDER_DLIGHTS)
		{
			if (mixed) ++fogMixCounts[FogInputAccent].budget;
			continue;
		}

		const float originalReach = Q_max(light->radius - light->areaHalfDiagonal, 1.f);
		const float reach = Q_min(pilot.reach, originalReach);
		dlight_t fogBounds = *light;
		fogBounds.radius = reach + light->areaHalfDiagonal;
		auto &range = ranges[numLights];
		report.reason = "outside froxel bounds";
		if (!R_VolumetricLightRange(view, froxelProjection, &fogBounds, qfalse, tileSize, tilesX, tilesY, &range))
			continue;

		range.light = numLights;
		float *t = lightData[numLights * FROXEL_LIGHT_TEXELS];
		const float weight = accentWeight * source.fogScale;
		// Private rectangle tag. Keep the original falloff and shadow far plane.
		FogPackRectangle(t, *light, -4000.f - reach, emitterCube, shadowFar);
		VectorScale(t + 4, weight, t + 4);
		if (mixed)
		{
			t[7] += 32768.f * (FogInputAccent + 1);
			++fogMixCounts[FogInputAccent].uploaded;
		}
		report = {&pilot, "uploaded", numLights, weight};
		if (!numAccents)
			fogAccentHistory = (0x27f01u ^ unsigned(accentScene->generation) ^
				unsigned(r_volumetricFogAccent->modificationCount)) * 16777619u;
		fogAccentHistory = (fogAccentHistory ^ unsigned(found->second + 1)) * 16777619u;
		++numAccents;
		++numLights;
	}
#ifdef REND2_SP
	const auto fixtureResolveStart = fixtures ? std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point{};
	if (fixtureMixLights)
		fixtureBeamFrame.listMsec = std::chrono::duration<double, std::milli>(fixtureResolveStart - fixtureListStart).count();
	if (fixtureMixLights)
		FixtureBeamResolve(*fixtures, hasLibrary ? library : nullptr, refdef, view, fogShadows,
			froxelProjection, tileSize, tilesX, tilesY, ranges, lightData, numLights);
#endif
	if (!numLights)
	{
#ifdef REND2_SP
		if (fixtures)
			fixtureBeamFrame.msec += std::chrono::duration<double, std::milli>(
				std::chrono::steady_clock::now() - fixtureResolveStart).count();
#endif
		return;
	}

	// Keep ranges, candidate order and shadow selection intact. Only the RGB
	// that reaches fog scattering changes. Surface lighting uses a separate list.
	if (audit >= FogAuditBakedOnly)
	{
		for (int n = 0; n < numLights; ++n)
		{
			const bool authored = sourceKinds[n] == FogAuthored;
			if (audit == FogAuditBakedOnly || (audit == FogAuditAuthoredOnly && !authored) ||
				(audit == FogAuditMuteAuthored && authored))
			{
				VectorClear(lightData[n * FROXEL_LIGHT_TEXELS + 1]);
				++fogAuditMuted;
			}
		}
	}

	// Light records stay CPU-authored in both modes. The per-frame list buffer
	// has a fixed capacity so compute can write it in place.
	const int slot = backEndData->realFrameNumber % MAX_FRAMES;
	int texels = numLights * FROXEL_LIGHT_TEXELS;
#ifdef REND2_SP
	texels = BeamPackShapes(lightData, numLights, beamLights);
	if (fixtures && fixtureBeamFrame.count && (fixtureBeamFrame.mix || GLSL_FogFixtureInject(fixtureCompute, false)))
		texels = FixtureBeamPack(lightData, texels, fixtures, hasLibrary ? library : nullptr);
	if (fixtures)
		fixtureBeamFrame.msec += std::chrono::duration<double, std::milli>(
			std::chrono::steady_clock::now() - fixtureResolveStart).count();
#endif
	qglBindBuffer(GL_TEXTURE_BUFFER, s_vfl.lightBuffers[slot]);
	qglBufferData(GL_TEXTURE_BUFFER, texels * sizeof(vec4_t), lightData, GL_STREAM_DRAW);
	qglBindBuffer(GL_TEXTURE_BUFFER, 0);

	s_vfl.lightSlot = slot;
	s_vfl.hasLights = qtrue;
	block->lightTileSize = tileSize;
	block->lightTilesX = tilesX;
	block->lightTilesY = tilesY;
	s_vfl.stats.lights = numLights;
	s_vfl.stats.tileSize = tileSize;
	s_vfl.stats.clusters = numClusters;
	s_vfl.stats.gpuBuild = qfalse;

	if ( RB_VolumetricBuildLightListsGPU(ranges, numLights, froxelProjection, slot,
			tileSize, tilesX, tilesY, numClusters) )
	{
		if ( s_vfl.verifyPending )
		{
			RB_VolumetricVerifyLightListsGPU(ranges, numLights, slot, tilesX, tilesY, numClusters);
			s_vfl.verifyPending = qfalse;
		}
		s_vfl.stats.gpuBuild = qtrue;
		s_vfl.stats.nonEmptyClusters = 0;
		s_vfl.stats.lightRefs = 0;
		s_vfl.stats.maxPerCluster = 0;
		s_vfl.stats.overflowClusters = 0;
		s_vfl.stats.overflowRefs = 0;
		s_vfl.stats.buildMsec = std::chrono::duration<double, std::milli>(
			std::chrono::steady_clock::now() - buildStart).count();
		return;
	}
	if ( s_vfl.verifyPending )
	{
		ri.Printf(PRINT_ALL, "r_vfogLightVerify requires the GL 4.3 compute build (r_volumetricFogLightCompute 1).\n");
		s_vfl.verifyPending = qfalse;
	}

	// pass 1: counts, pass 2: fill (same order and cap)
	int overflowRefs = 0;
	s_vfl.lightCounts.assign(numClusters, 0);
	for ( int n = 0; n < numLights; n++ )
	{
		const froxelLightRange_t& r = ranges[n];
		for ( int z = r.z0; z <= r.z1; z++ )
			for ( int y = r.y0; y <= r.y1; y++ )
			{
				uint32_t *row = &s_vfl.lightCounts[(z * tilesY + y) * tilesX];
				for ( int x = r.x0; x <= r.x1; x++ )
				{
					if ( row[x] < FROXEL_LIGHTS_PER_CLUSTER )
						row[x]++;
					else
						overflowRefs++;
				}
			}
	}

	uint32_t total = 0;
	s_vfl.lightList.resize(numClusters);
	for ( int c = 0; c < numClusters; c++ )
	{
		s_vfl.lightList[c] = (uint32_t)numClusters + total;	// absolute first entry
		total += s_vfl.lightCounts[c];
	}
	if ( numClusters + total >= FROXEL_LIST_OFFSET_LIMIT )
	{
		s_vfl.hasLights = qfalse;
		block->lightTileSize = 0;
		block->lightTilesX = 0;
		block->lightTilesY = 0;
		return;
	}
	s_vfl.lightList.resize(numClusters + total);

	s_vfl.lightCursor.assign(numClusters, 0);
	for ( int n = 0; n < numLights; n++ )
	{
		const froxelLightRange_t& r = ranges[n];
		for ( int z = r.z0; z <= r.z1; z++ )
			for ( int y = r.y0; y <= r.y1; y++ )
			{
				const int rowStart = (z * tilesY + y) * tilesX;
				for ( int x = r.x0; x <= r.x1; x++ )
				{
					const int c = rowStart + x;
					if ( s_vfl.lightCursor[c] < s_vfl.lightCounts[c] )
						s_vfl.lightList[s_vfl.lightList[c] + s_vfl.lightCursor[c]++] = (uint32_t)r.light;
				}
			}
	}
	for ( int c = 0; c < numClusters; c++ )
		s_vfl.lightList[c] |= s_vfl.lightCounts[c] << 24;

	// This slot was last sampled MAX_FRAMES frames ago. Keep the allocation
	// fixed for the compute path and update only the CPU-built prefix.
	qglBindBuffer(GL_TEXTURE_BUFFER, s_vfl.listBuffers[slot]);
	qglBufferSubData(GL_TEXTURE_BUFFER, 0,
		(GLsizeiptr)s_vfl.lightList.size() * sizeof(uint32_t), s_vfl.lightList.data());
	qglBindBuffer(GL_TEXTURE_BUFFER, 0);
	s_vfl.stats.nonEmptyClusters = 0;
	s_vfl.stats.lightRefs = (int)total;
	s_vfl.stats.maxPerCluster = 0;
	s_vfl.stats.overflowClusters = 0;
	s_vfl.stats.overflowRefs = overflowRefs;
	for ( int c = 0; c < numClusters; c++ )
	{
		const int count = (int)s_vfl.lightCounts[c];
		if ( count > 0 )
			s_vfl.stats.nonEmptyClusters++;
		if ( count >= FROXEL_LIGHTS_PER_CLUSTER )
			s_vfl.stats.overflowClusters++;
		s_vfl.stats.maxPerCluster = Q_max(s_vfl.stats.maxPerCluster, count);
	}
	s_vfl.stats.buildMsec = std::chrono::duration<double, std::milli>(
		std::chrono::steady_clock::now() - buildStart).count();
}

/*
=================
R_VolumetricLightStats_f

r_vfogLightStats: the froxel light lists of the last main view with lights
(as r_forwardPlusStats), for the r_volumetricFogLightTile A/B
=================
*/
namespace {
void R_FogMixStatus_f()
{
#ifdef REND2_SP
	R_FogAtmosphereStatus();
	FixtureBeamStatus();
#endif
	const bool mixed = R_FogMixActive();
	const bool live = mixed && FogUploadCurrent() && s_vf.frozenBlock.hybridParams[3] > 0.f;
	const auto &block = s_vf.frozenBlock;
	const auto *world = tr.world;
	const unsigned shNodes = world ? R_FogL2SupportedNodes() : 0;
	ri.Printf(PRINT_ALL, "Fog mix=%d live=%d map=%s SH order=%d nodes=%u (prepare with r_vfogBuildL2 x y z step)\n",
		int(mixed), int(live), world ? world->baseName : "-", R_FogMixShOrder(), shNodes);
	ri.Printf(PRINT_ALL, "Fog local lights requested=%d effective=%d reason=%s\n",
		fogLocalLights->integer, int(live && R_FogLocalLightsEnabled()),
		!mixed ? "legacy mix" : !R_FogLocalLightsEnabled() ? "master disabled" : !live ? "no current volume" : "enabled");
	ri.Printf(PRINT_ALL, "LightScene surfaces requested=%d adapter=%d\n",
		int(R_LocalSceneSurfacesEnabled()), int(R_LocalSceneRequested()));
	for (int i = 0; i < FogInputCount; ++i)
	{
		auto counts = live ? fogMixCounts[i] : FogMixCounts{};
		float actual = counts.uploaded ? R_FogMixGain(FogInput(i)) : 0.f;
		if (live && i == FogInputBsp) actual = block.lightParams[3];
		if (live && i == FogInputSh) actual = block.hybridParams[2];
		if (live && i == FogInputSun) actual = block.lightParams[1];
		if (actual > 0 && i < FogInputFx && i != FogInputScene && i != FogInputAccent)
			counts.uploaded = counts.candidates = 1;
		ri.Printf(PRINT_ALL, "Fog input %s requested=%g actual=%g candidates=%d uploaded=%d budget=%d\n",
			fogInputs[i].suffix, fogInputs[i].cv->value, actual, counts.candidates, counts.uploaded, counts.budget);
	}
	for (int i = 0; i < FogGeometryCount; ++i)
		ri.Printf(PRINT_ALL, "Fog geometry %s=%d\n", fogGeometryNames[i], int(R_FogMixGeometry(FogGeometry(i))));
}
}

void R_VolumetricLightStats_f( void )
{
	const auto& st = s_vfl.stats;
	if (!FogUploadCurrent())
	{
		ri.Printf(PRINT_ALL, "Froxel fog light lists: no current froxel light list\n");
		return;
	}
	ri.Printf(PRINT_ALL, "Fog composition isolation=%d baselineSuppressed=%d (point spot rect tube)\n",
		fogIsolation, int(fogBaselineSuppressed));
	if (fogAudit != FogAuditOff)
		ri.Printf(PRINT_ALL, "Fog audit mode=%d mutedRecords=%d\n", fogAudit, fogAuditMuted);
	const char *sources[] = {"gameplay", "authored", "map", "material", "hybrid"};
	const auto &h = fogHybridCounts;
	ri.Printf(PRINT_ALL, "Fog hybrid mode=%d solarMask=%d canonical=%d seen=%d disabled=%d outside=%d muted=%d noShadow=%d noCookie=%d overBudget=%d\n",
		int(s_vf.frozenBlock.hybridParams[1]), int(s_vf.frozenBlock.hybridParams[0]),
		int(s_vf.frozenBlock.sunDirection[3] > 1.5f), h.seen, h.disabled, h.outside, h.muted,
		h.noShadow, h.noCookie, h.overBudget);
	if (fogAccentMode)
		ri.Printf(PRINT_ALL, "Fog accent mode: %s\n", fogAccentMode);
	if (fogLibraryReport)
	{
		ri.Printf(PRINT_ALL, "Fog accent library entries=%d budget=%d history=%u CPU=%.4f ms\n",
			int(fogLibraryReport->entries.size()), fogAccentBudget->integer, fogAccentHistory, fogLibrarySelectMsec);
		for (size_t i = 0; i < fogLibraryReport->entries.size(); ++i)
		{
			const auto &entry = fogLibraryReport->entries[i];
			const FogLibraryReport empty;
			const auto &row = i < fogLibraryReports.size() && fogLibraryReports[i].stamp == fogLibraryStamp ?
				fogLibraryReports[i] : empty;
			const char *reason = entry.rejection ? entry.rejection :
				row.reason ? row.reason : "not submitted by local selector";
			ri.Printf(PRINT_ALL,
				"Fog library id=%s weight=%g reach=%g rank=%d score=%.9g gpu=%d scale=%g rgb=(%.9g %.9g %.9g): %s\n",
				entry.id.c_str(), entry.weight, row.reach > 0 ? row.reach : entry.reach, row.rank, row.score,
				row.gpu, row.scale, row.rgb[0], row.rgb[1], row.rgb[2], reason);
		}
	}
	for (int i = 0; i < numFogAccentReports; ++i)
	{
		const auto &a = fogAccentReports[i];
		ri.Printf(PRINT_ALL, "Fog accent %s reach=%g gpu=%d scale=%g: %s\n",
			a.pilot->id, a.pilot->reach, a.gpu, a.scale, a.reason);
	}
	for (int i = 0; i < FogLightSourceCount; ++i)
	{
		const auto &n = fogLightUploads[i];
		ri.Printf(PRINT_ALL, "Fog records %s: %d %d %d %d\n", sources[i], n[0], n[1], n[2], n[3]);
	}
	ri.Printf(PRINT_ALL, "  CPU material emitters: %.3f ms\n", st.emitterMsec);
	if (R_LocalSceneRequested() && r_lightSceneFog->integer)
		ri.Printf(PRINT_ALL, "LightScene fog history key changes=%u\n", s_vf.localHistoryCuts);
	ri.Printf(PRINT_ALL, "Froxel fog light lists (r_volumetricFogLightTile %d -> %d froxels)\n",
		r_volumetricFogLightTile->integer, R_VolumetricLightTileSize());
	if ( !st.clusters )
	{
		ri.Printf(PRINT_ALL, "  no lights binned yet\n");
		return;
	}
	if ( st.gpuBuild )
	{
		ri.Printf(PRINT_ALL, "  lights: %d in the volume, tile %d froxels, %d clusters\n",
			st.lights, st.tileSize, st.clusters);
		ri.Printf(PRINT_ALL, "  lists: GL 4.3 compute (cluster statistics require r_volumetricFogLightCompute 0)\n");
		ri.Printf(PRINT_ALL, "  CPU build: %.3f ms (candidates, ranges and upload only)\n", st.buildMsec);
		return;
	}
	ri.Printf(PRINT_ALL, "  lights: %d in the volume, tile %d froxels, %d clusters, %d non-empty\n",
		st.lights, st.tileSize, st.clusters, st.nonEmptyClusters);
	ri.Printf(PRINT_ALL, "  lights per cluster: avg %.2f (non-empty %.2f), max %d, cap %d\n",
		(float)st.lightRefs / st.clusters,
		st.nonEmptyClusters ? (float)st.lightRefs / st.nonEmptyClusters : 0.0f,
		st.maxPerCluster, FROXEL_LIGHTS_PER_CLUSTER);
	ri.Printf(PRINT_ALL, "  overflow: %d clusters full, %d light/cluster pairs dropped\n",
		st.overflowClusters, st.overflowRefs);
	ri.Printf(PRINT_ALL, "  CPU build: %.3f ms\n", st.buildMsec);
}

void R_VolumetricLightVerify_f( void )
{
	s_vfl.verifyPending = qtrue;
	ri.Printf(PRINT_ALL, "Froxel light-list verification queued for the next view with dynamic lights.\n");
}

void R_VolumetricProbe_f( void )
{
	const int argc = ri.Cmd_Argc();
	if (argc != 1 && argc != 3 && argc != 4)
	{
		ri.Printf(PRINT_ALL, "usage: r_vfogProbe [x_percent y_percent_from_bottom [input]]\n");
		return;
	}
	if (!backEndData || !FogUploadCurrent() || s_vf.frozen)
	{
		ri.Printf(PRINT_ALL, "Fog probe unavailable: no current live froxel view\n");
		return;
	}
	int input = -1;
	if (argc == 4)
	{
		for (int i = 0; R_FogMixActive() && i < FogInputCount; ++i)
			if (!Q_stricmp(ri.Cmd_Argv(3), fogInputs[i].suffix)) input = i;
		if (input < 0)
		{
			ri.Printf(PRINT_ALL, "A named fog probe requires mix 1 and an input from r_vfogStatus\n");
			return;
		}
	}
	fogProbeInput = input;
	for (int i = 0; i < 2; ++i)
	{
		const float p = argc >= 3 ? atof(ri.Cmd_Argv(i + 1)) : 50.0f;
		fogProbeCoord[i] = std::isfinite(p) ? Com_Clamp(0.f, 100.f, p) * 0.01f : 0.5f;
	}
	fogProbeFrame = backEndData->realFrameNumber;
}

#include "tr_volumetric_stats.inc"

/*
=================
R_VolumetricHeightFog

Height fog medium (r_volumetricFogHeight 1, off by default), world anchored:

  sigma(p) = sigma0 * min(exp(-(p.z - base) / falloff), maxScale) * cutoff
  sigma0   = -ln(1.5 / 255) / r_volumetricFogHeightOpaqueDistance * volumetricFogScale

sigma0 is converted from a depthForOpaque distance exactly like the BSP fog
volumes below, so both media share one unit (extinction per world unit).
False (and a zero base extinction) when off.
=================
*/
static float R_VolumetricHeightSetting(int component, const cvar_t *cvar)
{
#ifdef REND2_SP
	float mapValue;
	if (R_FogAtmosphereHeightSetting(component, &mapValue))
		return mapValue;
#else
	if (tr.world && (tr.world->heightFogSettingsMask & (1 << component)))
		return tr.world->heightFogSettings[component];
#endif
	if (component == 0 && !Q_stricmp(cvar->string, "auto"))
		return tr.world ? tr.world->heightFogAutoBase : 0.0f;
	return cvar->value;
}

static qboolean R_VolumetricHeightFog( vec4_t fog, vec4_t color, vec4_t top )
{
	VectorSet4(fog, 0.0f, 0.0f, 0.0f, 0.0f);
	VectorSet4(color, 0.0f, 0.0f, 0.0f, 0.0f);
	VectorSet4(top, 0.0f, 0.0f, 0.0f, 0.0f);

	const float opaque = R_VolumetricHeightSetting(1, r_volumetricFogHeightOpaqueDistance);
	if ( !r_volumetricFogHeight->integer || R_CompareOff(RC_HEIGHTFOG) || opaque <= 0.0f )
		return qfalse;

	const float extinction = (-logf(1.5f / 255.0f)) / opaque *
		tr.volumetricFogScale * r_volumetricFogScale->value;
	if ( extinction <= 0.0f )
		return qfalse;

	const float falloff = MAX(1.0f, R_VolumetricHeightSetting(2, r_volumetricFogHeightFalloff));
	const float maxScale = MAX(1.0f, r_volumetricFogHeightMaxDensity->value);
	VectorSet4(fog, extinction, R_VolumetricHeightSetting(0, r_volumetricFogHeightBase), 1.0f / falloff, logf(maxScale));

	// albedo in the fogParms convention (R_LoadFogs, ParseShader)
	vec3_t albedo = { 0.7f, 0.75f, 0.8f };
	sscanf(r_volumetricFogHeightColor->string, "%f %f %f", &albedo[0], &albedo[1], &albedo[2]);
	for ( int c = 0; c < 3; c++ )
	{
		albedo[c] = Com_Clamp(0.0f, 1.0f, albedo[c]);
		if ( tr.linearLight )
			albedo[c] = (float)sRGBtoRGB(albedo[c]);
		albedo[c] *= tr.identityLight;
	}

	// soft cutoff: fades out over the last falloff (at most the whole layer)
	const float topHeight = MAX(0.0f, R_VolumetricHeightSetting(3, r_volumetricFogHeightTopHeight));
	VectorSet4(color, albedo[0], albedo[1], albedo[2], topHeight - MIN(falloff, topHeight));

	// relative extinction per channel (r_volumetricFogRGBExtinction), mean 1
	vec3_t extinctionColor = { 1.0f, 1.0f, 1.0f };
	sscanf(r_volumetricFogHeightExtinction->string, "%f %f %f",
		&extinctionColor[0], &extinctionColor[1], &extinctionColor[2]);
	R_VolumetricExtinctionColor(extinctionColor, extinctionColor);
	VectorSet4(top, topHeight, extinctionColor[0], extinctionColor[1], extinctionColor[2]);
	return qtrue;
}

/*
=================
R_VolumetricFog_f

r_vfog: adds the froxel fog medium to any map, a front end to the height
fog cvars (r_volumetricFogHeight*), so the values persist and every map
without BSP fog volumes can get its medium (and its light beams).
=================
*/
static qboolean R_VolumetricFogParseNumber( const char *s, float *out )
{
	char *end;
	const double value = strtod(s, &end);
	if ( end == s || *end != '\0' )
		return qfalse;
	*out = (float)value;
	return qtrue;
}

static void R_VolumetricFogUsage( void )
{
	ri.Printf(PRINT_ALL,
		"usage: r_vfog                     current state\n"
		"       r_vfog on | off | reset\n"
		"       r_vfog <key> <value> ...   sets the medium and switches it on\n"
		"         opaque  <units>          distance at which the fog at the base becomes opaque\n"
		"         falloff <units>          height over which the density drops by e (large = uniform)\n"
		"         color   <r> <g> <b>      scattering color 0..1\n"
		"         base    <z> | auto       base height, auto = lowest floor of the map\n"
		"         top     <units>          soft ceiling above the base, 0 = none\n"
		"         max     <scale>          density cap below the base\n"
		"       r_vfog uniform <opaque> [r g b]   uniform haze over the whole map\n"
		"example: r_vfog opaque 2500 falloff 600 color 0.75 0.8 0.85\n");
}

static void R_VolumetricFogPrint( void )
{
	ri.Printf(PRINT_ALL, "volumetric fog medium: %s\n", r_volumetricFogHeight->integer ? "on" : "off");
	ri.Printf(PRINT_ALL, "  opaque  %g\n", R_VolumetricHeightSetting(1, r_volumetricFogHeightOpaqueDistance));
	ri.Printf(PRINT_ALL, "  falloff %g\n", R_VolumetricHeightSetting(2, r_volumetricFogHeightFalloff));
	ri.Printf(PRINT_ALL, "  color   %s\n", r_volumetricFogHeightColor->string);
	const char *baseSource = r_volumetricFogHeightBase->string;
#ifdef REND2_SP
	float mapBase;
	R_FogAtmosphereHeightSetting(0, &mapBase, &baseSource);
#else
	if (tr.world && (tr.world->heightFogSettingsMask & 1)) baseSource = "env.json";
#endif
	ri.Printf(PRINT_ALL, "  base    %g (%s)\n", R_VolumetricHeightSetting(0, r_volumetricFogHeightBase), baseSource);
	ri.Printf(PRINT_ALL, "  top     %g\n", R_VolumetricHeightSetting(3, r_volumetricFogHeightTopHeight));
#ifndef REND2_SP
	if (tr.world && tr.world->heightFogSettingsMask)
		ri.Printf(PRINT_ALL, "  env.json HeightFog overrides the corresponding cvars\n");
#endif
	ri.Printf(PRINT_ALL, "  max     %g\n", r_volumetricFogHeightMaxDensity->value);

	if ( r_volumetricFog->integer != 2 || !s_vf.resources )
		ri.Printf(PRINT_WARNING, "r_vfog needs r_volumetricFog 2 (then vid_restart)\n");
	else if ( !r_depthPrepass->integer )
		ri.Printf(PRINT_WARNING, "r_vfog needs r_depthPrepass 1\n");
}

void R_VolumetricFog_f( void )
{
	const int argc = ri.Cmd_Argc();
	if ( argc < 2 )
	{
		R_VolumetricFogPrint();
		ri.Printf(PRINT_ALL, "(r_vfog help for the parameters)\n");
		return;
	}

	const char *cmd = ri.Cmd_Argv(1);
	if ( !Q_stricmp(cmd, "help") || !Q_stricmp(cmd, "?") )
	{
		R_VolumetricFogUsage();
		return;
	}

	if ( !Q_stricmp(cmd, "on") || !Q_stricmp(cmd, "off") )
	{
		ri.Cvar_Set("r_volumetricFogHeight", !Q_stricmp(cmd, "on") ? "1" : "0");
		R_VolumetricFogPrint();
		return;
	}

	if ( !Q_stricmp(cmd, "reset") )
	{
		cvar_t *cvars[] = {
			r_volumetricFogHeight, r_volumetricFogHeightOpaqueDistance, r_volumetricFogHeightFalloff,
			r_volumetricFogHeightColor, r_volumetricFogHeightTopHeight, r_volumetricFogHeightMaxDensity,
			r_volumetricFogHeightBase };
		for ( size_t i = 0; i < ARRAY_LEN(cvars); i++ )
		{
			if ( cvars[i]->resetString )
				ri.Cvar_Set(cvars[i]->name, cvars[i]->resetString);
		}
		if ( tr.world )
			R_SetHeightFogBase(tr.world);
		R_VolumetricFogPrint();
		return;
	}

	if ( !Q_stricmp(cmd, "uniform") )
	{
		float opaque;
		if ( argc < 3 || !R_VolumetricFogParseNumber(ri.Cmd_Argv(2), &opaque) )
		{
			R_VolumetricFogUsage();
			return;
		}

		ri.Cvar_Set("r_volumetricFogHeightOpaqueDistance", va("%g", opaque));
		ri.Cvar_Set("r_volumetricFogHeightFalloff", "65536");
		ri.Cvar_Set("r_volumetricFogHeightTopHeight", "0");
		ri.Cvar_Set("r_volumetricFogHeightMaxDensity", "1");
		if ( argc >= 6 )
		{
			float rgb[3];
			for ( int c = 0; c < 3; c++ )
			{
				if ( !R_VolumetricFogParseNumber(ri.Cmd_Argv(3 + c), &rgb[c]) )
				{
					R_VolumetricFogUsage();
					return;
				}
			}
			ri.Cvar_Set("r_volumetricFogHeightColor", va("%g %g %g", rgb[0], rgb[1], rgb[2]));
		}
		ri.Cvar_Set("r_volumetricFogHeight", "1");
		R_VolumetricFogPrint();
		return;
	}

	// key value pairs: validate everything first, then apply
	struct setting_t { const char *cvar; char value[64]; };
	setting_t settings[8];
	int numSettings = 0;
	qboolean autoBase = qfalse;

	for ( int i = 1; i < argc; )
	{
		const char *key = ri.Cmd_Argv(i);
		const char *cvar = NULL;
		if ( !Q_stricmp(key, "opaque") ) cvar = "r_volumetricFogHeightOpaqueDistance";
		else if ( !Q_stricmp(key, "falloff") ) cvar = "r_volumetricFogHeightFalloff";
		else if ( !Q_stricmp(key, "base") ) cvar = "r_volumetricFogHeightBase";
		else if ( !Q_stricmp(key, "top") ) cvar = "r_volumetricFogHeightTopHeight";
		else if ( !Q_stricmp(key, "max") ) cvar = "r_volumetricFogHeightMaxDensity";
		else if ( !Q_stricmp(key, "color") ) cvar = "r_volumetricFogHeightColor";

		if ( !cvar || numSettings >= (int)ARRAY_LEN(settings) )
		{
			ri.Printf(PRINT_WARNING, "r_vfog: unknown parameter '%s'\n", key);
			R_VolumetricFogUsage();
			return;
		}

		if ( !Q_stricmp(key, "color") )
		{
			float rgb[3];
			if ( i + 3 >= argc )	// color r g b
			{
				R_VolumetricFogUsage();
				return;
			}
			for ( int c = 0; c < 3; c++ )
			{
				if ( !R_VolumetricFogParseNumber(ri.Cmd_Argv(i + 1 + c), &rgb[c]) )
				{
					R_VolumetricFogUsage();
					return;
				}
			}
			settings[numSettings].cvar = cvar;
			Com_sprintf(settings[numSettings].value, sizeof(settings[numSettings].value),
				"%g %g %g", rgb[0], rgb[1], rgb[2]);
			numSettings++;
			i += 4;
			continue;
		}

		if ( i + 1 >= argc )
		{
			R_VolumetricFogUsage();
			return;
		}

		const char *valueString = ri.Cmd_Argv(i + 1);
		if ( !Q_stricmp(key, "base") && !Q_stricmp(valueString, "auto") )
		{
			autoBase = qtrue;
			i += 2;
			continue;
		}

		float value;
		if ( !R_VolumetricFogParseNumber(valueString, &value) )
		{
			ri.Printf(PRINT_WARNING, "r_vfog: '%s' is not a number\n", valueString);
			return;
		}
		settings[numSettings].cvar = cvar;
		Com_sprintf(settings[numSettings].value, sizeof(settings[numSettings].value), "%g", value);
		numSettings++;
		i += 2;
	}

	for ( int i = 0; i < numSettings; i++ )
		ri.Cvar_Set(settings[i].cvar, settings[i].value);
	if ( autoBase )
	{
		ri.Cvar_Set("r_volumetricFogHeightBase", "auto");
		if ( tr.world )
			R_SetHeightFogBase(tr.world);
		else
			ri.Printf(PRINT_WARNING, "r_vfog: no map loaded, base auto is applied on the next map load\n");
	}
	ri.Cvar_Set("r_volumetricFogHeight", "1");
	R_VolumetricFogPrint();
}

/*
=================
R_VolumetricNoise

Density noise constants (r_volumetricFogNoise, off by default):

  sigma = sigma_plain + m(p) * sigma_noisy
  m(p)  = N_M(lod) * f(n_M; c_M) * N_D(lod) * f(n_D; c_D),  f(n; c) = (1 + c) n^c
  n_M   = noise.r at p / P_M - windOffset_M
  n_D   = noise.g at R30(p / P_D) + offset - windOffset_D

The wind offsets are wrapped to the tile (the texture repeats), in double
precision from a piecewise constant velocity and renderer time. A moving
medium lowers the history weight of the noisy media so that the lag stays below a tenth
of the finest noise feature:

  lag = |wind| * dt * w / (1 - w) <= lambda  ->  w_noise = min(w, lambda / (lambda + |wind| * dt))

False when no medium is noisy (or both contrasts are 0).
=================
*/
#define FROXEL_NOISE_COS30 0.8660254f
#define FROXEL_NOISE_SIN30 0.5f

struct froxelNoiseWind_t
{
	qboolean valid;
	const world_t *world;
	int epochTime, lastTime;
	float wind[3], periods[2];
	double phase[2][3];
};

static froxelNoiseWind_t s_noiseWind;

// Re-anchor only on wind/period changes. This integrates velocity continuously
// without per-frame floating point accumulation, including repeated views at t.
static void R_VolumetricNoiseWind( VolumetricFogBlock *block, int time, const float *wind, float macroPeriod, float detailPeriod )
{
	const float periods[2] = { macroPeriod, detailPeriod };
	if ( !s_noiseWind.valid || s_noiseWind.world != tr.world || time < s_noiseWind.lastTime )
	{
		Com_Memset(&s_noiseWind, 0, sizeof(s_noiseWind));
		s_noiseWind.valid = qtrue;
		s_noiseWind.world = tr.world;
		s_noiseWind.epochTime = time;
		VectorCopy(wind, s_noiseWind.wind);
		memcpy(s_noiseWind.periods, periods, sizeof(periods));
	}

	const double seconds = ((double)time - (double)s_noiseWind.epochTime) * 0.001;
	const double velocity[2][3] = {
		{ s_noiseWind.wind[0], s_noiseWind.wind[1], s_noiseWind.wind[2] },
		{ FROXEL_NOISE_COS30 * (double)s_noiseWind.wind[0] - FROXEL_NOISE_SIN30 * (double)s_noiseWind.wind[1],
		  FROXEL_NOISE_SIN30 * (double)s_noiseWind.wind[0] + FROXEL_NOISE_COS30 * (double)s_noiseWind.wind[1],
		  s_noiseWind.wind[2] } };
	const bool changed = memcmp(wind, s_noiseWind.wind, sizeof(s_noiseWind.wind)) != 0 ||
		memcmp(periods, s_noiseWind.periods, sizeof(periods)) != 0;
	for ( int field = 0; field < 2; field++ )
	{
		for ( int c = 0; c < 3; c++ )
		{
			const double p = s_noiseWind.phase[field][c] + velocity[field][c] * seconds / s_noiseWind.periods[field];
			const double phase = p - floor(p);
			(field ? block->noiseDetailOffset : block->noiseMacroOffset)[c] = (float)phase;
			if ( changed )
				s_noiseWind.phase[field][c] = phase;
		}
	}
	if ( changed )
	{
		s_noiseWind.epochTime = time;
		VectorCopy(wind, s_noiseWind.wind);
		memcpy(s_noiseWind.periods, periods, sizeof(periods));
	}
	s_noiseWind.lastTime = time;
}

static qboolean R_VolumetricNoise( VolumetricFogBlock *block, const trRefdef_t *refdef, float historyWeight )
{
	const int mask = r_volumetricFogNoise->integer & 15;
	const float macroContrast = Com_Clamp(0.0f, 4.0f, r_volumetricFogNoiseContrast->value);
	const float detailContrast = Com_Clamp(0.0f, 4.0f, r_volumetricFogNoiseDetailContrast->value);
	const float macroPeriod = MAX(64.0f, r_volumetricFogNoiseScale->value);
	const float detailPeriod = MAX(16.0f, r_volumetricFogNoiseDetailScale->value);

	vec3_t wind = { 0.0f, 0.0f, 0.0f };
	sscanf(r_volumetricFogNoiseWind->string, "%f %f %f", &wind[0], &wind[1], &wind[2]);
	R_VolumetricNoiseWind(block, refdef->time, wind, macroPeriod, detailPeriod);
	if ( !mask || R_CompareOff(RC_FOGNOISE) || !tr.froxelNoiseImage ||
		(macroContrast <= 0.0f && detailContrast <= 0.0f) )
		return qfalse;

	VectorSet4(block->noiseParams, 1.0f / macroPeriod, 1.0f / detailPeriod, macroContrast, detailContrast);
	block->noiseMacroOffset[3] = (mask & 1) ? 1.0f : 0.0f;

	// history weight of the noisy media
	const float speed = VectorLength(wind);
	const float finestPeriod = (macroContrast > 0.0f && detailContrast > 0.0f) ? MIN(macroPeriod, detailPeriod) :
		((macroContrast > 0.0f) ? macroPeriod : detailPeriod);
	const float finest = finestPeriod / 16.0f;
	const float lambda = 0.1f * finest;
	const float dt = Com_Clamp(1.0f / 240.0f, 1.0f / 15.0f, refdef->frameTime * 0.001f);
	block->noiseDetailOffset[3] = (speed > 0.0f) ?
		MIN(historyWeight, lambda / (lambda + speed * dt)) : historyWeight;

	// lod = log2(slice thickness / texel size) - 1: one level sharper than the
	// froxel, the jittered positions average the rest over the frames
	const float sliceRatio = powf(s_vf.farZ / s_vf.nearZ, 1.0f / (float)s_vf.depth) - 1.0f;
	VectorSet4(block->noiseLod,
		log2f((float)FROXEL_NOISE_SIZE / macroPeriod) - 1.0f,
		log2f((float)FROXEL_NOISE_SIZE / detailPeriod) - 1.0f,
		sliceRatio,
		1.0f);

	const float *macroNorm = R_VolumetricNoiseNorm(0, macroContrast);
	const float *detailNorm = R_VolumetricNoiseNorm(1, detailContrast);
	for ( int j = 0; j < 16; j++ )
	{
		block->noiseNormMacro[j >> 2][j & 3] = macroNorm[j];
		block->noiseNormDetail[j >> 2][j & 3] = detailNorm[j];
	}

	return qtrue;
}

static unsigned int R_VolumetricHashBytes( unsigned int key, const void *data, size_t size )
{
	const byte *bytes = (const byte *)data;
	for ( size_t i = 0; i < size; i++ )
		key = (key ^ bytes[i]) * 16777619u;
	return key;
}

// The medium and light settings the history was built with (a change resets
// it): the radiance clamp cannot repair a history whose extinction or noise
// coordinates are different. Wind changes also reset its temporal response.
static qboolean R_VolumetricRainSupported( void )
{
	static GLint textureUnits = -1;
	if ( textureUnits < 0 )
		qglGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &textureUnits);
	return (qboolean)(textureUnits > TB_WEATHERDEPTH);
}

static float R_VolumetricRainProfile( const precipitationState_t& rain )
{
	switch ( rain.subtype )
	{
	case RAIN_WEATHER_LIGHT:  return 0.02f;
	case RAIN_WEATHER_NORMAL: return 1.0f;
	case RAIN_WEATHER_HEAVY:  return MAX(0.0f, r_rainVolumeHeavyMultiplier->value);
	case RAIN_WEATHER_ACID:   return rain.optical.active ? 1.0f : 0.0f;
	default: return 0.0f;
	}
}

qboolean R_VolumetricRainActive( const trRefdef_t *refdef )
{
	return (qboolean)(refdef && r_volumetricFog && r_volumetricFog->integer == 2 &&
		s_vf.resources && r_depthPrepass && r_depthPrepass->integer &&
		r_drawfog && r_drawfog->integer && tr.renderFbo &&
		(!r_volumetricFogFreeze || !r_volumetricFogFreeze->integer) &&
		!(refdef->rdflags & (RDF_NOWORLDMODEL | RDF_HYPERSPACE)) && !refdef->doLAGoggles &&
		r_rainVolume && r_rainVolume->integer && !R_CompareOff(RC_RAINVOLUME) && refdef->precipitation.primaryView &&
		refdef->precipitation.current && R_VolumetricRainProfile(refdef->precipitation) > 0.0f &&
		tr.weatherSystem && tr.weatherSystem->depthMapValid && tr.weatherDepthImage &&
		R_VolumetricRainSupported());
}

static unsigned int R_VolumetricMediumKey( const trRefdef_t *refdef, qboolean rainActive )
{
	const float values[] = {
		(float)r_volumetricFogNoise->integer,
		r_volumetricFogNoiseScale->value,
		r_volumetricFogNoiseContrast->value,
		r_volumetricFogNoiseDetailScale->value,
		r_volumetricFogNoiseDetailContrast->value,
		r_volumetricFogScale->value,
		tr.volumetricFogScale,
		(float)r_volumetricFogHeight->integer,
		R_VolumetricHeightSetting(1, r_volumetricFogHeightOpaqueDistance),
		R_VolumetricHeightSetting(0, r_volumetricFogHeightBase),
		R_VolumetricHeightSetting(2, r_volumetricFogHeightFalloff),
		r_volumetricFogHeightMaxDensity->value,
		R_VolumetricHeightSetting(3, r_volumetricFogHeightTopHeight),
		r_volumetricFogAnisotropy->value,
		r_volumetricFogSunScale->value,
		r_volumetricFogStaticScale->value,
		// the realtime sun color (refdef->sunCol) of maps without sunlit grid
		// cells; r_forceSun 2 animates it every frame and is left to the clamp
		(float)r_forceSun->integer,
		r_forceSunLightScale->value,
		(float)r_sunlightMode->integer,
		// the sun octaves are in the history (r_volumetricMultiScatter)
		(float)r_volumetricMultiScatter->integer,
		(float)r_volumetricMultiScatterOctaves->integer,
		r_volumetricMultiScatterAttenuation->value,
		r_volumetricMultiScatterContribution->value,
		r_volumetricMultiScatterPhase->value,
		r_volumetricMultiScatterLength->value,
		r_volumetricMultiScatterShadowFill->value,
		(float)(r_rainVolume ? r_rainVolume->integer : 0),
		r_rainVolumeStrength ? r_rainVolumeStrength->value : 0.0f,
		r_rainVolumeHeavyMultiplier ? r_rainVolumeHeavyMultiplier->value : 0.0f,
		r_rainVolumeAnisotropy ? r_rainVolumeAnisotropy->value : 0.0f,
		r_rainVolumeGroundStrength ? r_rainVolumeGroundStrength->value : 0.0f,
		r_rainVolumeGroundHeight ? r_rainVolumeGroundHeight->value : 0.0f,
		r_rainVolumeMaxDistance ? r_rainVolumeMaxDistance->value : 0.0f,
		(float)(r_rainLOD ? r_rainLOD->integer : 0),
		r_rainLODNear ? r_rainLODNear->value : 0.0f,
		r_rainLODMid ? r_rainLODMid->value : 0.0f,
		r_rainLODFarVolumeCoupling ? r_rainLODFarVolumeCoupling->value : 0.0f,
		rainActive && refdef ? (float)refdef->precipitation.subtype : 0.0f,
		rainActive && refdef ? refdef->precipitation.normalizedIntensity : 0.0f };
	unsigned int key = R_VolumetricHashBytes(2166136261u, values, sizeof(values));
	key = R_VolumetricHashBytes(key, r_volumetricFogHeightColor->string, strlen(r_volumetricFogHeightColor->string));
	key = R_VolumetricHashBytes(key, r_volumetricFogHeightExtinction->string, strlen(r_volumetricFogHeightExtinction->string));
	key = R_VolumetricHashBytes(key, r_volumetricFogNoiseWind->string, strlen(r_volumetricFogNoiseWind->string));
    if (refdef && refdef->resolvedSun.canonical) {
        const unsigned marker = 0x433031u;
        key = R_VolumetricHashBytes(key, &marker, sizeof(marker));
        key = R_VolumetricHashBytes(key, refdef->sunDir, sizeof(vec3_t));
        key = R_VolumetricHashBytes(key, refdef->sunCol, sizeof(vec3_t));
        key = R_VolumetricHashBytes(key, &refdef->resolvedSun.volumetricDirect, sizeof(bool));
    }
	// the cloud shadows change the injected sun (not hashed without them: the key stays as before)
	const int cloudShadows = R_CloudShadowKey();
	if ( cloudShadows )
		key = R_VolumetricHashBytes(key, &cloudShadows, sizeof(cloudShadows));
	// r_<feature>Compare of the media: a new mode or split line is a new medium
	static const rendererCompare_t mediaCompares[] = {
		RC_HEIGHTFOG, RC_FOGNOISE, RC_SELFSHADOW, RC_MULTISCATTER, RC_RGBEXTINCTION, RC_FOGVOLUMES,
		RC_EMISSION, RC_VOLPARTICLES, RC_RAINVOLUME, RC_CLOUDSHADOWS, RC_VOLUMETRICWATER };
	int compareModes = 0;
	for ( size_t i = 0; i < ARRAY_LEN(mediaCompares); i++ )
		compareModes = compareModes * 3 + Com_Clampi(0, 2, R_CompareMode(mediaCompares[i]));
	if ( compareModes )
	{
		key = R_VolumetricHashBytes(key, &compareModes, sizeof(compareModes));
		if ( refdef )
			key = R_VolumetricHashBytes(key, &refdef->compareSplitX, sizeof(refdef->compareSplitX));
	}
	return key;
}

static const viewParms_t *R_VolumetricMainView( void )
{
	for ( int i = tr.numCachedViewParms - 1; i >= 0; i-- )
	{
		if ( tr.cachedViewParms[i].viewParmType == VPT_MAIN )
			return &tr.cachedViewParms[i];
	}
	return NULL;
}

static bool R_ParticleLightForView(const trRefdef_t *refdef);
static const shader_t *R_ParticleLightShader(const trRefEntity_t& entity);
#include "tr_volumetric_blocks.inc"

/*
=================
RB_UpdateVolumetricConstants

Decides if this scene builds (or reuses) the froxel volume and appends the
VolumetricFog block. Every scene gets a block, inactive ones with
viewOrigin.w = 0.
=================
*/
void RB_UpdateVolumetricConstants( gpuFrame_t *frame, const trRefdef_t *refdef )
{
	s_vf.shaftGroupsReady.reset();
	tr.volumetricFogUboOffset = -1;
	tr.volParticlesUboOffset = -1;
	tr.liquidsUboOffset = -1;
	s_viewLiquidCount = 0;
	if ( !s_vf.resources )
		return;

	// liquid media (r_volumetricWater, tr_liquid.cpp): every scene gets a Liquids
	// block, lightall reads it too; empty unless this scene builds the volume
	static LiquidsBlock liquids;
	const qboolean liquidsAvailable = R_LiquidsAvailable();
	if ( liquidsAvailable )
	{
		static const LiquidsBlock noLiquids = {};
		tr.liquidsUboOffset = RB_AppendConstantsData(frame, &noLiquids, sizeof(noLiquids));
	}

	VolumetricFogBlock block = {};
	const int frameNumber = backEndData->realFrameNumber;
	const viewParms_t *view = R_VolumetricMainView();
	const qboolean rainActive = R_VolumetricRainActive(refdef);

	// the tint state for cgame from the camera of the scene that owns the
	// volume (a later scene of the same frame does not override it)
	if ( liquidsAvailable && s_vf.builtFrameNumber != frameNumber )
		R_LiquidsUpdateActive(refdef, view);

	if ( s_vf.builtFrameNumber != frameNumber )
	{
		// a new frame
		s_vf.frameActive = qfalse;
		s_vf.frameUsable = qfalse;
		s_vf.built = qfalse;
	}
	else
	{
		// another scene of a frame that already owns the volume
		tr.volumetricFogUboOffset = RB_AppendConstantsData(frame, &block, sizeof(block));
		return;
	}

	vec4_t heightFog, heightFogColor, heightFogTop;
	const qboolean heightFogOn = R_VolumetricHeightFog(heightFog, heightFogColor, heightFogTop);
	s_vf.frameHeightFog = qfalse;
	s_vf.frameParticleLight = view && R_ParticleLightForView(refdef);

	const float nearZ = FROXEL_NEAR;
	const float farZ = R_VolumetricConfiguredFarZ();

	const qboolean worldView = (qboolean)(
		view != NULL &&
		tr.world != NULL &&
		// no fog, rain, local or FX particle medium: nothing to do
		// the sprite particle light field (r_particleLighting) needs the injection even without media
		(tr.world->numfogs > 1 || heightFogOn || rainActive ||
#ifdef REND2_SP
			(R_FogMixGain(FogInputModelBeams) > 0.f && beamDust->value > 0.f && !beamAssets.empty()) ||
#endif
			R_FogVolumesInFrustum(view, refdef, farZ) ||
			R_VolParticlesInFrustum(view, refdef, farZ) || s_vf.frameParticleLight ||
			R_LiquidsInFrustum(view, view->ori.axis[0], farZ)
#ifdef REND2_SP
			|| FixtureBeamNeedsMedium(view, refdef, farZ)
#endif
		) &&
		tr.renderFbo != NULL &&
		!(refdef->rdflags & (RDF_NOWORLDMODEL | RDF_HYPERSPACE)) &&
		!refdef->doLAGoggles &&
		r_depthPrepass->integer &&
		r_drawfog->integer &&
		// r_volumetricFogCompare 2: no froxel volume, the surfaces' own fog
		!R_CompareOff(RC_VOLUMETRICFOG) &&
		view->targetFbo == NULL);

	if ( !worldView )
	{
		// A ceiling can see the pool's reflection with the entire pool outside
		// the camera frustum. Keep the receiver data without starting a fog pass.
		if ( liquidsAvailable && R_WaterReflectionCausticsEnabled() &&
			!(refdef->rdflags & (RDF_NOWORLDMODEL | RDF_HYPERSPACE)) )
		{
			Com_Memset(&liquids, 0, sizeof(liquids));
			if ( R_LiquidsBuildReflection(&liquids, view, farZ, refdef->floatTime) )
				tr.liquidsUboOffset = RB_AppendConstantsData(frame, &liquids, sizeof(liquids));
		}
		tr.volumetricFogUboOffset = RB_AppendConstantsData(frame, &block, sizeof(block));
		return;
	}

	s_vf.builtFrameNumber = frameNumber;
	s_vf.frameScene = frame->currentScene;
	if ( R_VolumetricStatsPending() )
		R_VolumetricStatsBegin(frameNumber);
	s_vf.frameHeightFog = heightFogOn;

	// projection of the rendered view; the froxel camera drops the SMAA T2x
	// jitter (written to P[2] and P[6], see R_GatherFrameViews)
	matrix_t renderViewProjection, froxelProjection, froxelViewProjection;
	Matrix16Multiply(view->projectionMatrix, view->world.modelViewMatrix, renderViewProjection);
	Matrix16Copy(view->projectionMatrix, froxelProjection);
	froxelProjection[2] = 0.0f;
	froxelProjection[6] = 0.0f;
	Matrix16Multiply(froxelProjection, view->world.modelViewMatrix, froxelViewProjection);
	if ( s_vf.computeAvailable )
		R_FogBlocksMarkSprites(view, refdef, froxelProjection);

	vec3_t forward, right, up;
	VectorCopy(view->ori.axis[0], forward);
	VectorScale(view->ori.axis[1], -1.0f, right);
	VectorCopy(view->ori.axis[2], up);
	VectorNormalize(forward);
	VectorNormalize(right);
	VectorNormalize(up);

	// the frozen volume keeps its camera (r_volumetricFogFreeze)
	const qboolean freeze = (qboolean)(r_volumetricFogFreeze->integer && s_vf.hasVolume && s_vf.world == tr.world && s_vf.frozenShaftGroups.none());
	if ( freeze && !s_vf.frozen )
	{
		s_vf.frozen = qtrue;
	}
	else if ( !freeze )
	{
		s_vf.frozen = qfalse;
	}

	// sky distance: the legacy fog cap of a global fog sits at depthForOpaque
	float skyDistance = view->zFar;
	if ( tr.world->globalFog )
		skyDistance = MAX(skyDistance, tr.world->globalFog->parms.depthForOpaque);

	matrix_t invRenderViewProjection;
	if ( !R_VolumetricInvertMatrix(renderViewProjection, invRenderViewProjection) )
		Matrix16Identity(invRenderViewProjection);

	vec4_t viewport;
	VectorSet4(viewport,
		view->viewportX / (float)tr.renderFbo->width,
		view->viewportY / (float)tr.renderFbo->height,
		view->viewportWidth / (float)tr.renderFbo->width,
		view->viewportHeight / (float)tr.renderFbo->height);

	if ( s_vf.frozen )
	{
		block = s_vf.frozenBlock;
		Matrix16Copy(invRenderViewProjection, block.invViewProjection);
		VectorCopy4(viewport, block.viewport);
		block.sliceParams[3] = skyDistance;
		block.debugParams[0] = (float)r_volumetricFogDebug->integer;
		block.debugParams[1] = r_volumetricFogBloom->value;
		block.debugParams[2] = 1.0f;

		s_vf.frameActive = qfalse;
		s_vf.frameUsable = qtrue;
		tr.volumetricFogUboOffset = RB_AppendConstantsData(frame, &block, sizeof(block));

		// the debug views read the particle block: none while frozen
		static const VolumetricParticlesBlock noParticles = {};
		tr.volParticlesUboOffset = RB_AppendConstantsData(frame, &noParticles, sizeof(noParticles));
		return;
	}

	// history
	const int debug = r_volumetricFogDebug->integer;
	const bool mixed = R_FogMixActive();
	const int probeInput = mixed && fogProbeFrame >= 0 && frameNumber - fogProbeFrame <= 1 ? fogProbeInput : -1;
	const auto mixGain = [probeInput](FogInput input) {
		return probeInput < 0 || probeInput == input ? R_FogMixGain(input) : 0.f;
	};
	unsigned int mediumKey = R_VolumetricMediumKey(refdef, rainActive);
#ifdef REND2_SP
	mediumKey = R_FogAtmosphereHistory(mediumKey);
#endif
	if (mixed)
	{
		auto mix = [&](unsigned value) { mediumKey = (mediumKey ^ value) * 16777619u; };
		mix(0x27f00u + unsigned(probeInput + 1));
		for (const auto &input : fogInputs) mix(input.cv->modificationCount);
		for (auto *geometry : fogGeometry) mix(geometry->modificationCount);
		mix(fogShOrder->modificationCount);
		mix(fogLocalLights->integer);
		mix(r_volumetricShaderAnimation->modificationCount);
		mix(r_volumetricShaderStages->modificationCount);
		mix(r_volumetricCompilerScale->modificationCount);
		mix(R_FogHybridLightRevision());
		if (const auto view = R_LightSceneSnapshot()) mix(unsigned(view->generation));
	}
	if (R_LocalSceneRequested()) mediumKey = R_LocalFogHistory(mediumKey, refdef);
	fogIsolation = mixed ? FogAllLights : r_volumetricFogLightIsolation->integer;
	fogAudit = mixed ? FogAuditOff : r_volumetricFogAudit->integer;
	fogSceneOwner = !mixed && refdef->localFogOwner;
	// Without a split grid or independent sun, the legacy baseline can include sunlight.
	const bool canDropBaseline = tr.world->volumetricStaticGrid || refdef->resolvedSun.canonical ||
		r_volumetricFogStaticScale->value == 0.0f;
	fogBaselineSuppressed = fogSceneOwner || (canDropBaseline &&
		(fogIsolation == FogWithoutStatic || fogAudit == FogAuditNoBaked || fogAudit == FogAuditAuthoredOnly));
	if (fogAudit == FogAuditBakedOnly)
		fogBaselineSuppressed = false;
	if (fogAudit != FogAuditOff)
		mediumKey = (mediumKey ^ (0x27b00u + 2u * fogAudit + unsigned(fogBaselineSuppressed))) * 16777619u;
	if (fogIsolation != FogAllLights)
		mediumKey = (mediumKey ^ (0x27a00u + fogIsolation * 2u + unsigned(fogBaselineSuppressed))) * 16777619u;
	// The test field owns the complete static term where it is supported.
	// Owner and source audit modes remain independent tests.
	const int l2Mode = !fogBaselineSuppressed && fogIsolation == FogAllLights && fogAudit == FogAuditOff ?
		R_FogL2Mode() : 0;
	if (l2Mode)
		mediumKey = ((mediumKey ^ (0x27d00u + l2Mode)) * 16777619u ^ R_FogL2Generation()) * 16777619u;
	const int hybridMode = mixed ? r_volumetricFogHybrid->integer :
		!l2Mode && !fogBaselineSuppressed && fogIsolation == FogAllLights &&
		fogAudit == FogAuditOff && r_volumetricFogStaticScale->value > 0 ?
		r_volumetricFogHybrid->integer : 0;
	// Existing P06 sources already carry their own independence proof.
	const bool hybridSolar = hybridMode && !refdef->resolvedSun.canonical &&
		tr.world->volumetricStaticGrid && tr.world->volumetricHasSunCells &&
		(view->flags & VPF_USESUNLIGHT) && tr.sunShadowArrayImage &&
		DotProduct(refdef->sunDir, tr.world->volumetricBakedSunDir) >= 0.9999f;
	block.hybridParams[0] = hybridSolar ? 1.0f : 0.0f;
	block.hybridParams[1] = float(hybridMode);
	block.hybridParams[2] = mixed && l2Mode ? mixGain(FogInputSh) : 0.f;
	block.hybridParams[3] = mixed ? float(2 + probeInput) : 0.f;
	if (hybridMode)
		mediumKey = (mediumKey ^ (0x27e00u + 2u * hybridMode + unsigned(hybridSolar))) * 16777619u;
	if (hybridMode == 2)
		mediumKey = (mediumKey ^ R_FogHybridLightRevision()) * 16777619u;
	const float accentWeight = mixed ? R_FogMixGain(FogInputAccent) :
		r_volumetricFogAccent && r_volumetricFogAccent->value > 0 &&
		!l2Mode && !hybridMode && !fogBaselineSuppressed && fogIsolation == FogAllLights &&
		fogAudit == FogAuditOff && r_volumetricFogStaticScale->value > 0 && r_lightSceneFog->integer &&
		!R_CompareOff(RC_VOLUMETRICFOG) && !R_CompareSplit(RC_VOLUMETRICFOG) &&
		!R_CompareOff(RC_LTC) && !R_CompareSplit(RC_LTC) &&
		!R_CompareOff(RC_VOLUMETRICAREALIGHTS) && !R_CompareSplit(RC_VOLUMETRICAREALIGHTS) ?
		r_volumetricFogAccent->value : 0.f;
	const bool localPhotometry = mixed || r_volumetricFogLocalPhotometry->integer != 0;
	if (localPhotometry)
		mediumKey = (mediumKey ^ 0x27c00u) * 16777619u;
	if ( liquidsAvailable )
		mediumKey = R_LiquidsMediumKey(mediumKey);
	// the liquid around the camera, once per view (collision of the world model,
	// the same brushes as the GPU media). Crossing the surface cuts the history.
	const int cameraLiquid = (liquidsAvailable && R_LiquidClassMask()) ? R_LiquidPointClass(view->ori.origin) : -1;
	const qboolean temporal = (qboolean)(r_volumetricFogTemporal->integer != 0);
	qboolean historyValid = (qboolean)(
		temporal &&
		s_vf.hasVolume &&
		s_vf.volumeFrameNumber + 1 == frameNumber &&
		s_vf.builtVolumeFrame + 1 == frameNumber &&	// the previous volume was really built
		s_vf.builtVolumeImage == s_vf.current &&		// and is the history image of this frame
		s_vf.world == tr.world &&
		s_vf.nearZ == nearZ &&
		s_vf.farZ == farZ &&
		s_vf.debug == debug &&
		s_vf.cameraLiquid == cameraLiquid &&
		!r_volumetricFogReset->integer &&
		tr.temporalHistoryValid);
	if ( historyValid )
	{
		if ( Distance(s_vf.origin, view->ori.origin) > FROXEL_CUT_DISTANCE ||
			DotProduct(s_vf.forward, forward) < FROXEL_CUT_COS_ANGLE ||
			fabsf(s_vf.fovX - view->fovX) > FROXEL_CUT_FOV * s_vf.fovX ||
			fabsf(s_vf.fovY - view->fovY) > FROXEL_CUT_FOV * s_vf.fovY )
		{
			historyValid = qfalse;
		}
	}
	if ( r_volumetricFogReset->integer )
		ri.Cvar_Set("r_volumetricFogReset", "0");

	s_vf.current ^= 1;
	s_vf.frameActive = qtrue;
	s_vf.frameUsable = qtrue;
	s_vf.hasVolume = qtrue;
	s_vf.volumeFrameNumber = frameNumber;
	s_vf.world = tr.world;
	VectorCopy(view->ori.origin, s_vf.origin);
	VectorCopy(forward, s_vf.forward);
	s_vf.fovX = view->fovX;
	s_vf.fovY = view->fovY;
	s_vf.nearZ = nearZ;
	s_vf.farZ = farZ;
	s_vf.debug = debug;
	s_vf.cameraLiquid = cameraLiquid;
	s_vf.frameIndex++;

	// froxel camera
	const float *P = froxelProjection;
	Matrix16Copy(froxelViewProjection, block.viewProjection);
	Matrix16Copy(invRenderViewProjection, block.invViewProjection);
	VectorSet4(block.viewOrigin, view->ori.origin[0], view->ori.origin[1], view->ori.origin[2], 1.0f);
	VectorSet4(block.viewForward, forward[0], forward[1], forward[2], 0.0f);
	for ( int c = 0; c < 3; c++ )
	{
		block.rayForward[c] = forward[c] + right[c] * (P[8] / P[0]) + up[c] * (P[9] / P[5]);
		block.rayRight[c] = right[c] / P[0];
		block.rayUp[c] = up[c] / P[5];
	}
	VectorCopy4(viewport, block.viewport);
	VectorSet4(block.sliceParams, nearZ, farZ, log2f(farZ / nearZ), skyDistance);
	// r_volumetricFogHalfRate: a froxel is injected every other frame (compute path), so the
	// jitter and noise sequences advance once per two frames
	const bool halfRate = temporal && r_volumetricFogHalfRate->integer && s_vf.computeAvailable &&
		tr.volumetricInjectComputeShader.program;
	const unsigned int sampleIndex = halfRate ? s_vf.frameIndex >> 1 : s_vf.frameIndex;
	VectorSet4(block.gridSize, (float)s_vf.width, (float)s_vf.height, (float)s_vf.depth, (float)(sampleIndex & 1023));

	// r_<feature>Compare split screens of the media: the froxel columns left
	// of the split line of this scene are injected as the original
	R_CompareSceneParams(block.compareSplit, block.compareMask);
	block.compareSplit[1] = fogBaselineSuppressed ? 1.0f : 0.0f;
	block.compareSplit[2] = localPhotometry ? 1.0f : 0.0f;
	block.compareSplit[3] = float(l2Mode);
	block.compareSplit[0] = refdef->compareSplitX < 0.0f ? -1.0f :
		(refdef->compareSplitX - (float)view->viewportX) / (float)MAX(1, view->viewportWidth) * (float)s_vf.width;

	// jitter inside the froxel, a new position every frame (8 frame cycle)
	if ( temporal )
	{
		const unsigned int i = (sampleIndex & 7) + 1;
		VectorSet4(block.jitter,
			R_VolumetricHalton(i, 2) - 0.5f,
			R_VolumetricHalton(i, 3) - 0.5f,
			R_VolumetricHalton(i, 5) - 0.5f,
			1.0f);
	}

	VectorSet4(block.temporalParams,
		r_volumetricFogHistoryWeight->value,
		1.0f,
		// emission of local volumes / FX particles (r_volumetricEmissionCompare 2: none)
		R_CompareOff(RC_EMISSION) || fogAudit == FogAuditBakedOnly || fogAudit == FogAuditAuthoredOnly ?
			0.0f : MAX(r_volumetricEmission->value, 0.0f),
		4.0f);	// history radiance clamped to [current / 4, current * 4]

	const float globalAnisotropy = Com_Clamp(-0.9f, 0.9f, r_volumetricFogAnisotropy->value);
	VectorSet4(block.lightParams,
		globalAnisotropy,
		mixed ? mixGain(FogInputSun) : fogAudit == FogAuditBakedOnly || fogAudit == FogAuditAuthoredOnly ?
			0.0f : r_volumetricFogSunScale->value,
		mixed ? 1.f : r_volumetricFogDlightScale->value,
		mixed ? (tr.world->volumetricStaticGrid || tr.world->volumetricLightMaps[0] ? mixGain(FogInputBsp) : 0.f) :
			r_volumetricFogStaticScale->value);

	// sun: realtime with the cascaded shadow maps rendered for this view,
	// otherwise the baked sun part of the light grid
	const qboolean splitGrid = (qboolean)(!refdef->resolvedSun.canonical && tr.world->volumetricStaticGrid != NULL);
	const qboolean csm = qboolean((mixed || splitGrid || refdef->resolvedSun.canonical) &&
		(view->flags & VPF_USESUNLIGHT) && tr.sunShadowArrayImage);
	if (mixed && (!csm || (refdef->resolvedSun.canonical && !refdef->resolvedSun.volumetricDirect)))
		block.lightParams[1] = 0.f;
	vec3_t sunColor;
	if (refdef->resolvedSun.canonical)
		VectorScale(refdef->sunCol, 1.0f / (4.0f * M_PI), sunColor); // phase below is 4*pi HG
	else if ( tr.world->volumetricHasSunCells )
		VectorCopy(tr.world->volumetricSunRadiance, sunColor);
	else
		VectorCopy(refdef->sunCol, sunColor);
	if (r_pbrPhysical->integer && !refdef->resolvedSun.canonical)
	{
		if (r_pbrSunIlluminance->value > 0.0f)
			R_PBRCanonicalColor(refdef->sunCol, r_pbrSunIlluminance->value, sunColor);
		else
			VectorScale(sunColor, tr.world->pbrLegacyCalibration, sunColor);
	}
	// An explicitly forced sun must also light fog on maps whose baked grid
	// contains no classified sun. Otherwise its zero split weights erase every
	// shaft even though the surface renderer is drawing the forced sun shadows.
	const qboolean forcedSun = (qboolean)(r_forceSun->integer &&
		!refdef->resolvedSun.canonical && !tr.world->volumetricHasSunCells);
	VectorSet4(block.sunColor, sunColor[0], sunColor[1], sunColor[2], csm ? (forcedSun ? 2.0f : 1.0f) : 0.0f);
	VectorSet4(block.sunDirection, refdef->sunDir[0], refdef->sunDir[1], refdef->sunDir[2], refdef->resolvedSun.canonical ? (refdef->resolvedSun.volumetricDirect ? 2.0f : -1.0f) : (splitGrid ? 1.0f : 0.0f));

	// light grid, as the legacy fog pass: origin half a cell below, texture
	// coordinates = (p - origin) * inverseSize / bounds
	if ( tr.world->lightGridData )
	{
		vec3_t sampleOrigin;
		VectorMA(tr.world->lightGridOrigin, -0.5f, tr.world->lightGridSize, sampleOrigin);
		VectorSet4(block.gridOrigin, sampleOrigin[0], sampleOrigin[1], sampleOrigin[2], tr.world->lightGridSize[2]);
		for ( int c = 0; c < 3; c++ )
			block.gridScale[c] = tr.world->lightGridInverseSize[c] / (float)MAX(1, tr.world->lightGridBounds[c]);
		block.gridScale[3] = tr.world->lightGridSize[0];	// horizontal cell size
	}

	const qboolean dlightShadows = (qboolean)(
		r_volumetricFogDlightShadows->integer &&
		r_dlightMode->integer >= 2 &&
		tr.pointShadowArrayImage != NULL);
	VectorSet4(block.shadowParams,
		r_shadowCascadeZFar->value,
		(float)r_shadowMapSize->integer,
		(dlightShadows || (refdef->emitterScene && refdef->emitterScene->shadowCount && tr.ltcShadowArrayImage && !R_CompareOff(RC_EMITTER_SHADOWS))) ? 1.0f : 0.0f,
		0.0002f);	// cascade depth bias (normalized depth)

	VectorSet4(block.debugParams, (float)debug, r_volumetricFogBloom->value, 0.0f,
		r_pbrPhysical->integer ? tr.world->pbrLegacyCalibration : 1.0f);

	// media self-shadow: the media pass builds the extinction of this frame
	// before the injection (RB_VolumetricBuild)
	// r_volumetricSelfShadowCompare 2: off without vid_restart (so are the
	// multiple scattering octaves, which need it)
	VectorSet4(block.selfShadow,
		tr.froxelMediaImage && !R_CompareOff(RC_SELFSHADOW) ? (float)r_volumetricSelfShadow->integer : 0.0f,
		(float)Com_Clampi(2, 16, r_volumetricSelfShadowSamples->integer),
		Com_Clamp(32.0f, 8192.0f, r_volumetricSelfShadowDistance->value),
		r_volumetricSelfShadowOutsideHeightFog->integer ? 1.0f : 0.0f);

	// approximate multiple scattering: octaves of the self-shadowed light terms,
	// so only with the media self-shadow (without an optical depth towards the
	// light there is no lost energy to return). a <= b (Hillaire 2016): an octave
	// never gains more from the lower attenuation than it loses by its weight.
	{
		static qboolean warnedNoSelfShadow = qfalse;
		static qboolean warnedAttenuation = qfalse;
		int msMode = R_CompareOff(RC_MULTISCATTER) ? 0 : r_volumetricMultiScatter->integer;
		if ( msMode && !block.selfShadow[0] && !R_CompareOff(RC_SELFSHADOW) )
		{
			if ( !warnedNoSelfShadow )
				ri.Printf(PRINT_ALL, "r_volumetricMultiScatter needs r_volumetricSelfShadow (vid_restart), ignored\n");
			warnedNoSelfShadow = qtrue;
			msMode = 0;
		}
		// the dynamic light octaves only exist where their media shadow does
		msMode = MIN(msMode, (int)block.selfShadow[0]);
		const float b = Com_Clamp(0.0f, 1.0f, r_volumetricMultiScatterContribution->value);
		float a = Com_Clamp(0.0f, 1.0f, r_volumetricMultiScatterAttenuation->value);
		if ( a > b )
		{
			if ( !warnedAttenuation )
				ri.Printf(PRINT_ALL, "r_volumetricMultiScatterAttenuation %g > r_volumetricMultiScatterContribution %g: clamped to %g (energy)\n", a, b, b);
			warnedAttenuation = qtrue;
			a = b;
		}
		VectorSet4(block.multiScatter, (float)msMode, (float)Com_Clampi(1, 3, r_volumetricMultiScatterOctaves->integer), b,
			Com_Clamp(1.0f, 4096.0f, r_volumetricMultiScatterLength->value));
		VectorSet4(block.multiScatter2, a, Com_Clamp(0.0f, 1.0f, r_volumetricMultiScatterPhase->value),
			Com_Clamp(0.0f, 0.5f, r_volumetricMultiScatterShadowFill->value), 0.0f);
	}
	block.multiScatter2[3] = (float)Com_Clampi(0, 2, r_volumetricFogRectLOD->integer);

	// height fog medium, added to the fog volumes by the injection
	VectorCopy4(heightFog, block.heightFog);
	VectorCopy4(heightFogColor, block.heightFogColor);
	VectorCopy4(heightFogTop, block.heightFogTop);

	// Optional rain suspension: one more FroxelMedium term. Point exposure is
	// resolved on the GPU from the top-down weather depth, so a camera in a
	// doorway can still see the outdoor curtain while roofed froxels stay dry.
	if ( rainActive )
	{
		const precipitationState_t& rain = refdef->precipitation;
		const float intensity = Com_Clamp(0.0f, 2.0f, rain.normalizedIntensity);
		const float extinction = MAX(0.0f, r_rainVolumeStrength->value) * intensity *
			R_VolumetricRainProfile(rain);
		VectorSet4(block.rainParams, extinction,
			Com_Clamp(-0.9f, 0.9f, r_rainVolumeAnisotropy->value),
			MAX(1.0f, MIN(farZ, r_rainVolumeMaxDistance->value)), 1.0f);
		const qboolean ground = (qboolean)(rain.subtype == RAIN_WEATHER_HEAVY &&
			r_rainVolumeGroundStrength->value > 0.0f);
		VectorSet4(block.rainGround,
			ground ? r_rainVolumeGroundStrength->value * intensity : 0.0f,
			Com_Clamp(1.0f, 1024.0f, r_rainVolumeGroundHeight->value),
			MAX(tr.weatherSystem->depthRangeWorld, 1.0f), ground ? 1.0f : 0.0f);
		VectorSet4(block.rainColor, rain.optical.atmosphericMediumTint[0],
			rain.optical.atmosphericMediumTint[1], rain.optical.atmosphericMediumTint[2],
			rain.rawParticleCount > 5000 ? refdef->floatTime : -1.0f);
		const float lodNear = MAX(0.0f, r_rainLODNear->value);
		const float lodMid = MAX(lodNear + 1.0f, r_rainLODMid->value);
		const qboolean lodActive = (qboolean)(r_rainLOD->integer != 0 && !R_CompareOff(RC_RAINLOD));
		VectorSet4(block.rainFlow, rain.wind[0], rain.wind[1], r_rainWindEffects->value, refdef->floatTime);
		VectorSet4(block.rainLod, lodNear, lodMid,
			Com_Clamp(0.0f, 1.0f, r_rainLODFarVolumeCoupling->value), lodActive ? 1.0f : 0.0f);
	}

	// density noise of the selected media
	const qboolean noise = R_VolumetricNoise(&block, refdef, block.temporalParams[0]);
	const int noiseMask = noise ? (r_volumetricFogNoise->integer & 15) : 0;

	// media: every fog volume of the map, as the Fogs block (volumetric units)
	int numFogs = tr.world->numfogs - 1;
	numFogs = Com_Clampi(0, MAX_GPU_FOGS, numFogs);
	block.numFogs = numFogs;
	for ( int i = 0; i < numFogs; i++ )
	{
		const fog_t *fog = tr.world->fogs + i + 1;
		const float extinction = (-logf(1.5f / 255.0f)) / fog->parms.depthForOpaque *
			tr.volumetricFogScale * r_volumetricFogScale->value;
		// per fog medium (fogAlbedo / fogAnisotropy shader keywords), else the legacy
		// fog color and the global r_volumetricFogAnisotropy
		if ( fog->parms.hasAlbedo )
		{
			VectorSet4(block.fogColor[i], fog->parms.albedo[0] * tr.identityLight,
				fog->parms.albedo[1] * tr.identityLight, fog->parms.albedo[2] * tr.identityLight, extinction);
		}
		else
			VectorSet4(block.fogColor[i], fog->color[0], fog->color[1], fog->color[2], extinction);
		// fogExtinctionColor (r_volumetricFogRGBExtinction), mean 1; neutral without it
		vec3_t extinctionColor;
		R_VolumetricExtinctionColor(fog->parms.hasExtinctionColor ? fog->parms.extinctionColor : NULL,
			extinctionColor);
		VectorSet4(block.fogMedium[i], fog->parms.hasAnisotropy ? fog->parms.anisotropy : globalAnisotropy,
			extinctionColor[0], extinctionColor[1], extinctionColor[2]);
		VectorCopy4(fog->surface, block.fogPlane[i]);
		VectorSet4(block.fogMins[i], fog->bounds[0][0], fog->bounds[0][1], fog->bounds[0][2], fog->hasSurface ? 1.0f : 0.0f);
		const qboolean noisy = (qboolean)(noiseMask & ((fog == tr.world->globalFog) ? 4 : 2));
		VectorSet4(block.fogMaxs[i], fog->bounds[1][0], fog->bounds[1][1], fog->bounds[1][2], noisy ? 1.0f : 0.0f);
	}

	// the slices each fog volume may touch: its bounds against the frustum
	// sides and its view depth range, one slice wider on both sides (the
	// injection samples at jittered positions, up to half a slice away), and
	// the fogs of the tail beyond far
	for ( int i = 0; i < numFogs; i++ )
	{
		const fog_t *fog = tr.world->fogs + i + 1;
		qboolean visible = qtrue;
		for ( int p = 0; p < 4 && visible; p++ )
		{
			// the corner of the bounds furthest along the plane normal
			const cplane_t *plane = &view->frustum[p];
			vec3_t corner;
			for ( int c = 0; c < 3; c++ )
				corner[c] = fog->bounds[plane->normal[c] >= 0.0f ? 1 : 0][c];
			if ( DotProduct(corner, plane->normal) - plane->dist < 0.0f )
				visible = qfalse;
		}
		if ( !visible )
			continue;

		float minDepth = 1e30f, maxDepth = -1e30f;
		for ( int c = 0; c < 8; c++ )
		{
			const vec3_t corner = {
				fog->bounds[c & 1][0], fog->bounds[(c >> 1) & 1][1], fog->bounds[(c >> 2) & 1][2] };
			vec3_t delta;
			VectorSubtract(corner, view->ori.origin, delta);
			const float depth = DotProduct(delta, forward);
			minDepth = MIN(minDepth, depth);
			maxDepth = MAX(maxDepth, depth);
		}

		// some of its bounds lie beyond far: the analytic tail (FroxelTailMedium) must see it.
		// Fogs entirely closer than far are skipped there, per pixel of the composite.
		if ( maxDepth > farZ )
		{
			block.tailFogs[0] |= 1 << i;
			block.tailFogs[1] = i + 1;
		}

		if ( maxDepth < 0.0f || minDepth > farZ )
			continue;

		const int z0 = Q_max(0, R_VolumetricDepthSlice(minDepth) - 1);
		const int z1 = Q_min(s_vf.depth - 1, R_VolumetricDepthSlice(maxDepth) + 1);
		for ( int k = z0; k <= z1; k++ )
			block.fogSlices[k] |= 1 << i;
	}

	// local fog volumes: culled, importance sorted, XYZ cluster masks (tr_fogvolume.cpp).
	// Like the height fog they are outside the BSP fog volumes: transparent
	// surfaces without a fog volume look the volume up too.
	const int numLocalVolumes = R_FogVolumesBuild(&block, view, refdef, forward, nearZ, farZ, s_vf.depth,
		(noiseMask & 8) ? qtrue : qfalse, s_vf.shaftGroupsReady);

	// FX particle media: culled, capped, per slice lists (tr_volparticle.cpp),
	// in their own block (the VolumetricFog block is near the UBO minimum)
	static VolumetricParticlesBlock particles;
	const int numParticles = R_VolParticlesBuild(&particles, view, refdef, forward, nearZ, farZ, s_vf.depth);
	tr.volParticlesUboOffset = RB_AppendConstantsData(frame, &particles, sizeof(particles));

	// liquid media: the nearest liquid brushes, per slice masks (tr_liquid.cpp)
	int numLiquids = 0;
	if ( liquidsAvailable )
	{
		numLiquids = R_LiquidsBuild(&liquids, view, forward, farZ, s_vf.depth, R_VolumetricDepthSlice,
			cameraLiquid, refdef->floatTime);
		s_viewLiquidCount = numLiquids;
		if ( R_VolumetricStatsPending() )
			Com_Memcpy(s_fogStats.liquidSlices, liquids.slices, s_vf.depth * sizeof(int));
		// world size of a froxel per unit of view depth: lod of the caustics in the volume
		liquids.view[2] = 2.0f * tanf(DEG2RAD(view->fovY * 0.5f)) / (float)MAX(1, s_vf.height);
		tr.liquidsUboOffset = RB_AppendConstantsData(frame, &liquids, sizeof(liquids));
	}

	// transparent surfaces without a BSP fog (a water surface) look the volume up
	s_vf.frameHeightFog = (qboolean)(heightFogOn || numLocalVolumes > 0 || numParticles > 0 || numLiquids > 0);

	R_VolumetricBuildLightLists(&block, view, refdef, froxelProjection, fogIsolation, fogAudit, l2Mode != 0 && !mixed,
		hybridMode, particles, numLiquids ? &liquids : nullptr, accentWeight, probeInput);
#ifdef REND2_SP
	if (fixtureBeamFrame.history)
		mediumKey = (mediumKey ^ fixtureBeamFrame.history) * 16777619u;
	if (beamHistory)
		mediumKey = (mediumKey ^ beamHistory) * 16777619u;
	historyValid = qboolean(historyValid && s_vf.frozenShaftGroups == s_vf.shaftGroupsReady &&
		!R_FogAtmosphereHasMovingShafts(s_vf.shaftGroupsReady));
#endif
	if (fogAccentHistory)
		mediumKey = (mediumKey ^ fogAccentHistory) * 16777619u;
	historyValid = qboolean(historyValid && s_vf.mediumKey == mediumKey);
	Matrix16Copy(historyValid ? s_vf.viewProjection : froxelViewProjection, block.prevViewProjection);
	Matrix16Copy(froxelViewProjection, s_vf.viewProjection);
	if (R_LocalSceneRequested() && r_lightSceneFog->integer && s_vf.mediumKey != mediumKey)
		++s_vf.localHistoryCuts;
	if (R_LightSceneMotionTraceEnabled())
	{
		ri.Printf(PRINT_ALL, "MotionFog %d time=%d history=%d medium=%u previous=%u liquid=%d\n",
			tr.frameCount, refdef->time, int(historyValid), mediumKey, s_vf.mediumKey, cameraLiquid);
	}
	s_vf.mediumKey = mediumKey;

	if (!historyValid)
	{
		block.temporalParams[0] = block.temporalParams[1] = 0.f;
		block.noiseDetailOffset[3] = 0.f;
	}
	else if (halfRate)
	{
		// the same response time in frames: one blend of weight w^2 per two frames
		block.temporalParams[0] *= block.temporalParams[0];
		block.noiseDetailOffset[3] *= block.noiseDetailOffset[3];
		block.temporalParams[1] = 2.f + (s_vf.frameIndex & 1);
	}

	// Use the spare analytic-tail component; 27Z owns the local cluster parameters.
	block.tailFogs[2] = fogMixCounts[FogInputModelBeams].uploaded > 0 ? 1 : 0;
#ifdef REND2_SP
	if (fixtureBeamFrame.localBounds)
	{
		block.tailFogs[2] |= 2;
		block.tailFogs[3] = fixtureBeamFrame.localBounds;
		s_vf.frameHeightFog = qtrue;
	}
#endif
	s_vf.frozenBlock = block;
	s_vf.frozenShaftGroups = s_vf.shaftGroupsReady;
	tr.volumetricFogUboOffset = RB_AppendConstantsData(frame, &block, sizeof(block));
}

/*
=================
RB_VolumetricMediaImages

The media of the froxel volume of this view (r_ssrReflectedFog): injected
scattering + extinction, dynamic light scattering and, with RGB extinction,
sigma_t.rgb (else NULL). False when no volume was built for this view.
=================
*/
qboolean RB_VolumetricMediaImages( image_t **source, image_t **dynamic, image_t **extinction )
{
	*source = *dynamic = *extinction = NULL;
	if ( !s_vf.resources || !backEnd.volumetricView || !s_vf.built || tr.volumetricFogUboOffset == -1 )
		return qfalse;
	*source = tr.froxelInjectImage[s_vf.builtVolumeImage];
	*dynamic = tr.froxelDynamicImage;
	if ( s_vf.rgb )
		*extinction = tr.froxelExtinctionImage[s_vf.builtVolumeImage];
	return qtrue;
}

UniformBlockBinding RB_GetVolumetricFogBlockUniformBinding( void )
{
	const byte currentFrameScene = backEndData->currentFrame->currentScene;
	UniformBlockBinding binding = {};
	binding.ubo = backEndData->currentFrame->ubo[currentFrameScene];
	binding.block = UNIFORM_BLOCK_VOLUMETRIC_FOG;
	binding.offset = (tr.volumetricFogUboOffset == -1) ? 0 : tr.volumetricFogUboOffset;
	return binding;
}

/*
============================================================

Views and draws

============================================================
*/

/*
=================
RB_VolumetricBeginView

Called by RB_BeginDrawingView: does this view use the froxel volume?
=================
*/
void RB_VolumetricBeginView( void )
{
	backEnd.volumetricView = qfalse;
	backEnd.volumetricComposited = qfalse;

	if ( !s_vf.resources || !s_vf.frameUsable )
		return;

	const viewParms_t& viewParms = backEnd.viewParms;
	if ( viewParms.viewParmType != VPT_MAIN || viewParms.isPortal || viewParms.isSkyPortal )
		return;
	if ( viewParms.flags & VPF_DEPTHSHADOW )
		return;
	if ( backEndData->currentFrame->currentScene != s_vf.frameScene )
		return;
	if ( glState.currentFBO != tr.renderFbo || backEnd.framePostProcessed )
		return;
	if ( backEnd.refdef.rdflags & (RDF_NOWORLDMODEL | RDF_HYPERSPACE) )
		return;

	backEnd.volumetricView = qtrue;
}

/*
=================
RB_VolumetricFogMode

How a fogged draw of this sort gets its fog in the current view:
0 = legacy fog, 1 = froxel volume lookup, 2 = none (the composite after the
opaque layers applies it).
=================
*/
int RB_VolumetricFogMode( float sort )
{
	// The main view state survives into HUD and menu draws. Screen-space
	// UI must not inherit its froxel fog or the height-fog surface path.
	if ( backEnd.projection2D || !backEnd.volumetricView || backEnd.depthFill || backEnd.refractionFill )
		return 0;

	// the sort key keeps the integer part of the sort (RB_CreateSortKey)
	return ((int)sort <= SS_FOG) ? 2 : 1;
}

/*
=================
RB_VolumetricHeightFogSurface

The height fog is everywhere, not only inside the fog volumes: surfaces
without a fog volume (fogNum 0) that look the volume up themselves (layers
after SS_FOG) must be drawn with their fog path too. The layers up to SS_FOG
get it from the composite.
=================
*/
qboolean RB_VolumetricHeightFogSurface( float sort )
{
	return (qboolean)(s_vf.frameHeightFog && RB_VolumetricFogMode(sort) == 1);
}

void RB_VolumetricSetupFogDraw( int mode, UniformDataWriter& uniforms, SamplerBindingsWriter& samplers )
{
	if ( !s_vf.resources )
		return;

	// RGB extinction: the lookup of T.rgb (u_FroxelFogMode 3)
	if ( mode == 1 && s_vf.rgb )
		mode = 3;
	uniforms.SetUniformInt(UNIFORM_FROXELFOGMODE, mode);
	if ( mode == 1 || mode == 3 )
	{
		samplers.AddStaticImage(tr.froxelIntegratedImage, TB_CUBEMAP);
		samplers.AddStaticImage(tr.froxelTailImage, TB_ENVBRDFMAP);
	}
	if ( mode == 3 )
		samplers.AddStaticImage(tr.froxelTransmittanceImage, TB_FROXELTRANSMITTANCE);
}

/*
=================
RB_VolumetricSetupFogPassDraw

The fog pass (RB_FogPass) blends one color over the surface: the scalar
lookup outputs (S, 1 - T) for ONE, ONE_MINUS_SRC_ALPHA. With RGB extinction
it is drawn twice: rgbPass 1 the transmittance (u_FroxelFogMode 3, blend
ZERO, SRC_COLOR), rgbPass 2 the in-scattering (4, ONE, ONE). Call after
RB_VolumetricSetupFogDraw (overrides its mode).
=================
*/
void RB_VolumetricSetupFogPassDraw( int rgbPass, UniformDataWriter& uniforms, SamplerBindingsWriter& samplers )
{
	if ( !s_vf.rgb || rgbPass <= 0 )
		return;
	uniforms.SetUniformInt(UNIFORM_FROXELFOGMODE, rgbPass == 1 ? 3 : 4);
}

/*
=================
RB_ParticleLightClass

Sprite particle lighting (r_particleLighting): which FX sprite stages are lit by
the particle light field. From the shader state only, no names:
- the entity is a sprite (RT_SPRITE: CParticle, CFlash) or an oriented quad
  (RT_ORIENTED_QUAD: COrientedParticle), not RF_VOLUMETRIC / first person
- lit: alpha blending, GL_SRC_ALPHA or GL_ONE (premultiplied) over
  GL_ONE_MINUS_SRC_ALPHA: smoke, dust, steam. The color is a reflectance.
- unlit: everything else, additive (GL_ONE / GL_SRC_ALPHA over GL_ONE: sparks,
  flashes, glows, fire) and modulate (darkening filters). An additive sprite
  emits light, lighting it would grey it out where there is no light.
- unlit as well: glow stages, rgbGen lightingDiffuse (already lit)
- the shader keyword particleLighting on / off overrides the blend test
=================
*/
static bool R_ParticleLightEntity(const refEntity_t& entity)
{
	return (entity.reType == RT_SPRITE || entity.reType == RT_ORIENTED_QUAD) &&
		!(entity.renderfx & (RF_VOLUMETRIC | RF_FIRST_PERSON));
}

static int R_ParticleLightStage(const shader_t *shader, const shaderStage_t *stage)
{
	if ( shader->particleLight < 0 )
		return PARTICLE_LIGHT_UNLIT;
	if ( stage->glow ||
		stage->rgbGen == CGEN_LIGHTING_DIFFUSE ||
		stage->rgbGen == CGEN_LIGHTING_DIFFUSE_ENTITY )
		return PARTICLE_LIGHT_UNLIT;
	if ( shader->particleLight > 0 )
		return PARTICLE_LIGHT_LIT;

	const uint32_t src = stage->stateBits & GLS_SRCBLEND_BITS;
	const uint32_t dst = stage->stateBits & GLS_DSTBLEND_BITS;
	if ( dst == GLS_DSTBLEND_ONE_MINUS_SRC_ALPHA &&
		(src == GLS_SRCBLEND_SRC_ALPHA || src == GLS_SRCBLEND_ONE) )
		return PARTICLE_LIGHT_LIT;
	return PARTICLE_LIGHT_UNLIT;
}

int RB_ParticleLightClass( const shader_t *shader, const shaderStage_t *stage )
{
	const trRefEntity_t *ent = backEnd.currentEntity;
	if ( !ent || ent == &tr.worldEntity || !stage || !shader || !R_ParticleLightEntity(ent->e) )
		return PARTICLE_LIGHT_NONE;
	return R_ParticleLightStage(shader, stage);
}

// the shader of a sprite that reads the light field, else NULL
static const shader_t *R_ParticleLightShader(const trRefEntity_t& entity)
{
	if ( entity.characterRenderCulled || (entity.e.renderfx & RF_THIRD_PERSON) ||
		!R_ParticleLightEntity(entity.e) )
		return NULL;

	const shader_t *shader = R_GetShaderByHandle(entity.e.customShader);
	if ( shader->remappedShader )
		shader = shader->remappedShader;
	if ( (int)shader->sort <= SS_FOG )
		return NULL;

	for ( const shaderStage_t *stage : shader->stages )
		if ( stage && stage->active && R_ParticleLightStage(shader, stage) == PARTICLE_LIGHT_LIT )
			return shader;
	return NULL;
}

static bool R_ParticleLightForView(const trRefdef_t *refdef)
{
	if ( !tr.froxelParticleLightImage )
		return false;

	const int debug = r_particleLightingDebug->integer;
	if ( debug >= 1 && debug <= 4 )
		return true;
	if ( r_particleLightingMix->value <= 0.0f )
		return false;
	if ( debug == 5 )
		return true;
	if ( !r_drawentities->integer )
		return false;

	// Only the main view reads the field. Its generated sprite surfaces use
	// the entity's custom shader, with the ordinary draw-time remap applied.
	for ( int i = 0; i < refdef->num_entities; ++i )
		if ( R_ParticleLightShader(refdef->entities[i]) )
			return true;
	return false;
}

// the field of this frame can be looked up by this draw
static qboolean RB_ParticleLightActive( const shader_t *shader )
{
	return (qboolean)(
		s_vf.frameParticleLight && s_vf.built &&
		r_particleLightingMix->value > 0.0f &&
		RB_VolumetricFogMode(shader->sort) == 1);
}

/*
=================
RB_ParticleLightNeedsFogProgram

The lookup is in the froxel fog code of generic.glsl (USE_FOG): lit sprites
(and, with r_particleLightingDebug 5, the unlit ones) use the fog permutation
even outside of fog. Their fog mode is then 2 (none) unless they are fogged.
=================
*/
qboolean RB_ParticleLightNeedsFogProgram( const shader_t *shader, const shaderStage_t *stage )
{
	if ( !RB_ParticleLightActive(shader) )
		return qfalse;
	const int particleClass = RB_ParticleLightClass(shader, stage);
	if ( particleClass == PARTICLE_LIGHT_LIT )
		return qtrue;
	return (qboolean)(particleClass == PARTICLE_LIGHT_UNLIT && r_particleLightingDebug->integer == 5);
}

/*
=================
RB_ParticleLightSetupDraw

u_ParticleLight of the generic programs, set for every generic stage (the
value stays in the program): x = gain (r_particleLightingScale over the map
average light, so that an average place keeps the authored color), y = floor,
z = max gain, w = mix (0 = off; 2 / 3 = r_particleLightingDebug 5 tint of a
lit / unlit sprite).
=================
*/
void RB_ParticleLightSetupDraw( const shader_t *shader, const shaderStage_t *stage,
	UniformDataWriter& uniforms, SamplerBindingsWriter& samplers )
{
	if ( !s_vf.resources )
		return;

	vec4_t params = { 0.0f, 0.0f, 0.0f, 0.0f };
	if ( RB_ParticleLightNeedsFogProgram(shader, stage) )
	{
		const int particleClass = RB_ParticleLightClass(shader, stage);
		if ( r_particleLightingDebug->integer == 5 )
		{
			params[3] = (particleClass == PARTICLE_LIGHT_LIT) ? 2.0f : 3.0f;
		}
		else if ( !R_CompareOff(RC_PARTICLELIGHTING) )
		{
			// the field carries the baked light times its fog weight:
			// r_vfogBsp in the mix, r_volumetricFogStaticScale without it
			const float bakedWeight = fogMix->integer ? R_FogMixGain(FogInputBsp) :
				r_volumetricFogStaticScale->value;
			const float reference = MAX(0.05f,
				(tr.world ? tr.world->particleLightReference : 0.0f) * bakedWeight);
			params[0] = r_particleLightingScale->value / reference;
			params[1] = r_particleLightingFloor->value;
			params[2] = 4.0f;
			params[3] = r_particleLightingMix->value;
		}
		samplers.AddStaticImage(tr.froxelParticleLightImage, TB_SHADOWMAPARRAY);
	}
	uniforms.SetUniformVec4(UNIFORM_PARTICLELIGHT, params);
	// r_particleLightingCompare 1: the sprites keep their painted color left of the split line
	uniforms.SetUniformFloat(UNIFORM_PARTICLELIGHTSPLIT, R_CompareSplitX(RC_PARTICLELIGHTING));
}

/*
============================================================

GPU passes

============================================================
*/

// GPU timers (r_speeds 100), same bookkeeping as RB_BeginTimedBlock
int RB_VolumetricBeginTimer( const char *name )
{
	if ( !glRefConfig.timerQuery || r_speeds->integer != 100 )
		return -1;

	gpuFrame_t *frame = &backEndData->frames[backEndData->realFrameNumber % MAX_FRAMES];
	if ( tr.numTimedBlocks >= (MAX_GPU_TIMERS / 2) || frame->numTimers + 2 > MAX_GPU_TIMERS )
		return -1;

	const int handle = tr.numTimedBlocks++;
	gpuTimer_t *timer = frame->timers + frame->numTimers++;
	gpuTimedBlock_t *timedBlock = frame->timedBlocks + handle;
	timedBlock->beginTimer = timer->queryName;
	Q_strncpyz(timedBlock->name, name, sizeof(timedBlock->name));
	frame->numTimedBlocks++;

	qglQueryCounter(timer->queryName, GL_TIMESTAMP);
	return handle;
}

void RB_VolumetricEndTimer( int handle )
{
	if ( handle < 0 )
		return;

	gpuFrame_t *frame = &backEndData->frames[backEndData->realFrameNumber % MAX_FRAMES];
	gpuTimer_t *timer = frame->timers + frame->numTimers++;
	frame->timedBlocks[handle].endTimer = timer->queryName;
	qglQueryCounter(timer->queryName, GL_TIMESTAMP);
}

static void RB_VolumetricViewViewport( void )
{
	GL_SetViewportAndScissor(backEnd.viewParms.viewportX, backEnd.viewParms.viewportY,
		backEnd.viewParms.viewportWidth, backEnd.viewParms.viewportHeight);
}

static void RB_VolumetricBindBlocks( void )
{
	const byte scene = backEndData->currentFrame->currentScene;
	const GLuint frameUbo = backEndData->currentFrame->ubo[scene];

	if ( tr.sceneUboOffset == -1 )
		RB_BindUniformBlock(tr.staticUbo, UNIFORM_BLOCK_SCENE, tr.defaultSceneUboOffset);
	else
		RB_BindUniformBlock(frameUbo, UNIFORM_BLOCK_SCENE, tr.sceneUboOffset);

	if ( tr.lightsUboOffset == -1 )
		RB_BindUniformBlock(tr.staticUbo, UNIFORM_BLOCK_LIGHTS, tr.defaultLightsUboOffset);
	else
		RB_BindUniformBlock(frameUbo, UNIFORM_BLOCK_LIGHTS, tr.lightsUboOffset);

	const UniformBlockBinding binding = RB_GetVolumetricFogBlockUniformBinding();
	RB_BindUniformBlock(binding.ubo, binding.block, binding.offset);

	// FX particle media, read by the injection and the debug views
	if ( tr.volParticlesUboOffset != -1 )
		RB_BindUniformBlock(frameUbo, UNIFORM_BLOCK_VOLUMETRIC_PARTICLES, tr.volParticlesUboOffset);

	// liquid media (r_volumetricWater): block, plane buffer, caustic pattern
	if ( tr.liquidsUboOffset != -1 )
	{
		RB_BindUniformBlock(frameUbo, UNIFORM_BLOCK_LIQUIDS, tr.liquidsUboOffset);
		R_LiquidsBindTextures();
	}
}

/*
=================
RB_VolumetricBuild

Injection and integration of the froxel volume. Called after the depth
prepass of the main view: the shadow maps of this frame are rendered.
=================
*/
void RB_VolumetricBuild( void )
{
	if ( !backEnd.volumetricView || !s_vf.frameActive || s_vf.built )
		return;

	const bool compute = s_vf.computeAvailable && tr.volumetricInjectComputeShader.program &&
		tr.volumetricIntegrateComputeShader.program &&
		(!tr.froxelMediaFbo || tr.volumetricMediaComputeShader.program) &&
		R_HasModernFeatures(MODERN_COMPUTE | MODERN_IMAGE_LOAD_STORE);
	// the raster programs are only compiled without the compute path; programs
	// kept over a renderer restart could lack both (no volume, no composite)
	if ( !compute && !tr.volumetricInjectShader.program )
		return;

	s_vf.built = qtrue;

	FBO_t *oldFbo = glState.currentFBO;
	const int current = s_vf.current;
	const int previous = current ^ 1;
	s_vf.builtVolumeFrame = s_vf.volumeFrameNumber;
	s_vf.builtVolumeImage = current;

	R_PushDebugGroup(AL_STAGE, "Froxel fog");
	GL_Cull(CT_TWO_SIDED);
	GL_State(GLS_DEPTHTEST_DISABLE);
	RB_VolumetricBindBlocks();
	if ( compute )
	{
		R_VolParticleStorageBind();
		// Order image overwrites after texture reads from the previous frame.
		qglMemoryBarrier(GL_SHADER_IMAGE_ACCESS_BARRIER_BIT);
		FBO_Bind(NULL);
	}
	auto bindOutput = []( GLuint unit, image_t *image, GLenum format, bool layered )
	{
		qglBindImageTexture(unit, image ? image->texnum : 0, 0,
			layered ? GL_TRUE : GL_FALSE, 0, GL_WRITE_ONLY, format);
	};

	// media (r_volumetricSelfShadow): the extinction of this frame at the
	// froxel centers, no jitter and no history, so the light rays of the
	// injection see the current density (moving smoke) of every froxel. The
	// injection program in its media mode (u_ParticleLight.z), all slices in
	// one layered draw.
	int timer;
	if ( tr.froxelMediaFbo )
	{
		timer = RB_VolumetricBeginTimer("Froxel fog media");
		shaderProgram_t *sp = compute ? &tr.volumetricMediaComputeShader : &tr.volumetricInjectShader;
		if (r_liquidSpatialCache->integer && s_viewLiquidCount <= 2)
		{
			shaderProgram_t *boundedProgram = compute ? &tr.volumetricMediaSmallComputeShader : &tr.volumetricInjectSmallShader;
			if (boundedProgram->program) sp = boundedProgram;
		}
		if ( !compute )
			FBO_Bind(tr.froxelMediaFbo);
		GL_SetViewportAndScissor(0, 0, s_vf.width, s_vf.height);
		GLSL_BindProgram(sp);
		GL_BindToTMU(tr.froxelNoiseImage, TB_DELUXEMAP);
		if ( tr.weatherSystem && tr.weatherDepthImage && R_VolumetricRainSupported() )
		{
			GL_BindToTMU(tr.weatherDepthImage, TB_WEATHERDEPTH);
			GLSL_SetUniformMatrix4x4(sp, UNIFORM_WEATHERMVP, tr.weatherSystem->weatherMVP);
		}
		R_FogVolumesBindClusters();
		const vec4_t mediaMode = { 0.0f, 0.0f, 1.0f, 0.0f };
		GLSL_SetUniformVec4(sp, UNIFORM_PARTICLELIGHT, mediaMode);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELSLICE, 0);
		if ( compute )
		{
			bindOutput(5, tr.froxelMediaImage, GL_R16F, true);
			qglDispatchCompute((s_vf.width + 7) / 8, (s_vf.height + 7) / 8, s_vf.depth);
			// the injection samples the media; nothing else reads them as an image
			qglMemoryBarrier(GL_TEXTURE_FETCH_BARRIER_BIT);
		}
		else
			qglDrawArraysInstanced(GL_TRIANGLES, 0, 3, s_vf.depth);
		RB_VolumetricEndTimer(timer);
	}

	// Injection + temporal filter: one 3D dispatch or one layered draw.
	timer = RB_VolumetricBeginTimer(compute ? "Froxel fog blocks" : "Froxel fog inject");
	{
		shaderProgram_t *sp = compute ? &tr.volumetricInjectComputeShader : &tr.volumetricInjectShader;
		const bool bounded = r_liquidSpatialCache->integer && s_viewLiquidCount <= 2;
		if (bounded)
		{
			shaderProgram_t *boundedProgram = compute ? &tr.volumetricInjectSmallComputeShader : &tr.volumetricInjectSmallShader;
			if (boundedProgram->program) sp = boundedProgram;
		}
#ifdef REND2_SP
		if (fixtureBeamFrame.uploaded)
		{
			if (auto *fixture = GLSL_FogFixtureInject(compute, bounded))
				sp = fixture;
		}
		else if (compute && s_vf.frozenBlock.localParams[3] == 2.0f)
		{
			if (auto *shafts = GLSL_FogShaftInject(sp == &tr.volumetricInjectSmallComputeShader))
				sp = shafts;
		}
#endif
		if ( !compute )
			FBO_Bind(tr.froxelInjectFbo);
		GL_SetViewportAndScissor(0, 0, s_vf.width, s_vf.height);
		GLSL_BindProgram(sp);

		image_t *staticGrid = tr.world->volumetricStaticGrid ? tr.world->volumetricStaticGrid : tr.whiteImage3D;
		image_t *sunGrid = tr.world->volumetricSunGrid ? tr.world->volumetricSunGrid : tr.whiteImage3D;
		if ( !tr.world->volumetricStaticGrid && tr.world->volumetricLightMaps[0] )
			staticGrid = tr.world->volumetricLightMaps[0];
		image_t *legacyGrid = tr.world->volumetricLightMaps[0] ? tr.world->volumetricLightMaps[0] : tr.blackImage3D;
		if (backEnd.refdef.resolvedSun.canonical && tr.world->volumetricLightMaps[0]) staticGrid = legacyGrid; // preserve the full original baseline

		GL_BindToTMU(tr.froxelInjectImage[previous], TB_COLORMAP);
		GL_BindToTMU(tr.froxelNoiseImage, TB_DELUXEMAP);
		if ( tr.weatherSystem && tr.weatherDepthImage && R_VolumetricRainSupported() )
		{
			GL_BindToTMU(tr.weatherDepthImage, TB_WEATHERDEPTH);
			GLSL_SetUniformMatrix4x4(sp, UNIFORM_WEATHERMVP, tr.weatherSystem->weatherMVP);
		}
		R_FogVolumesBindClusters();
		GL_BindToTMU(staticGrid, TB_LIGHTMAP);
		GL_BindToTMU(sunGrid, TB_NORMALMAP);
		GL_BindToTMU(legacyGrid, TB_EMISSIVEMAP);
		RB_BindFogL2(sp, int(s_vf.frozenBlock.compareSplit[3]));
		RB_LightFieldBind(sp);
		if ( tr.sunShadowArrayImage )
			GL_BindToTMU(tr.sunShadowArrayImage, TB_SHADOWMAP);
		if ( tr.pointShadowArrayImage )
			GL_BindToTMU(tr.pointShadowArrayImage, TB_SHADOWMAPARRAY);
		if ( tr.ltcShadowArrayImage )
			GL_BindToTMU(tr.ltcShadowArrayImage, TB_FROXELAREASHADOW);
		if ( s_vfl.hasLights )
		{
			GL_BindToTMU(&s_vfl.lightImages[s_vfl.lightSlot], TB_FPLUS_LIGHTS);
			GL_BindToTMU(&s_vfl.listImages[s_vfl.lightSlot], TB_FPLUS_GRID);
		}
		if ( tr.froxelMediaImage )
			GL_BindToTMU(tr.froxelMediaImage, TB_FROXELMEDIA);
		// RGB extinction: the history of sigma_t.rgb
		if ( s_vf.rgb )
			GL_BindToTMU(tr.froxelExtinctionImage[previous], TB_FROXELEXTINCTION);

		// every slice: instance k renders layer k
		GLenum bufs[4];
		const int numBufs = R_VolumetricInjectDrawBuffers(bufs);
		if ( !compute )
		{
			qglFramebufferTexture(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, tr.froxelInjectImage[current]->texnum, 0);
			qglFramebufferTexture(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT1, tr.froxelDynamicImage->texnum, 0);
			if ( tr.froxelParticleLightImage )
				qglFramebufferTexture(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT2, tr.froxelParticleLightImage->texnum, 0);
			if ( s_vf.rgb )
				qglFramebufferTexture(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT3, tr.froxelExtinctionImage[current]->texnum, 0);
			// draw buffers 2 and up are color masked by default with SSR / SSGI (GL_ResetScreenAuxWrite)
			if ( numBufs > 2 )
				GL_SetScreenAuxWrite(true);
			qglDrawBuffers(numBufs, bufs);
		}
		{
			// sprite particle light field: on, debug term (r_particleLightingDebug 2-4)
			const int term = r_particleLightingDebug->integer;
			vec4_t particleLight;
			VectorSet4(particleLight, s_vf.frameParticleLight ? 1.0f : 0.0f,
				(term >= 2 && term <= 4) ? (float)term : 0.0f, 0.0f, 0.0f);
			GLSL_SetUniformVec4(sp, UNIFORM_PARTICLELIGHT, particleLight);
		}
		{
			// spot light cookies (tr_lightcookie.cpp): lod from the world size of a froxel
			vec4_t cookie;
			R_LightCookieParams(2.0f * tanf(DEG2RAD(backEnd.viewParms.fovY * 0.5f)) / (float)s_vf.height, cookie);
			GLSL_SetUniformVec4(sp, UNIFORM_LIGHTCOOKIEPARAMS, cookie);
			if ( cookie[0] > 0.0f )
				GL_BindToTMU(R_LightCookieImage(), TB_LIGHTCOOKIES);
		}
		// cloud shadows on the sun (r_cloudShadows, tr_clouds.cpp)
		RB_CloudShadowBindDirect(sp);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELSLICE, 0);
		if ( compute )
		{
			bindOutput(0, tr.froxelInjectImage[current], GL_RGBA16F, true);
			bindOutput(1, tr.froxelDynamicImage, GL_R11F_G11F_B10F, true);
			bindOutput(2, tr.froxelParticleLightImage, GL_R11F_G11F_B10F, true);
			bindOutput(3, tr.froxelExtinctionImage[current], GL_RGBA16F, true);
			bindOutput(4, tr.froxelTailImage, GL_RGBA16F, false);
			RB_FogBlocksCreate();
			const bool verify = s_blocks.verify && RB_FogBlocksWanted();
			s_blocks.verify = false;
			fogBlockVolumes_t listed, full;
			std::vector<uint32_t> entries;
			if ( RB_FogBlocksWanted() )
			{
				RB_FogBlocksBuild([]( shaderProgram_t *program ) {
					if ( tr.weatherSystem && tr.weatherDepthImage && R_VolumetricRainSupported() )
						GLSL_SetUniformMatrix4x4(program, UNIFORM_WEATHERMVP, tr.weatherSystem->weatherMVP);
				});
				GLSL_BindProgram(sp);
				if ( verify )
				{
					RB_FogBlocksDispatch();
					RB_FogBlocksRead(listed);
					RB_FogBlocksReadList(entries);
				}
			}
			if ( verify || !RB_FogBlocksWanted() )
				RB_FogBlocksFullList();
			RB_VolumetricEndTimer(timer);
			timer = RB_VolumetricBeginTimer("Froxel fog inject");
			RB_FogBlocksDispatch();
			if ( verify )
			{
				RB_FogBlocksRead(full);
				RB_FogBlocksCompare(listed, full, entries);
			}
		}
		else
		{
			qglDrawArraysInstanced(GL_TRIANGLES, 0, 3, s_vf.depth);
			if ( numBufs > 2 )
				GL_ResetScreenAuxWrite();
			if ( tr.froxelParticleLightImage )
				qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT2, GL_TEXTURE_2D, 0, 0);
			if ( s_vf.rgb )
				qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT3, GL_TEXTURE_2D, 0, 0);

			// tail pass: the light at the far side of the volume (FroxelLookup
			// lights the media beyond far with it), into the 2D tail alone (a
			// layered attachment next to it would make the framebuffer incomplete)
			const GLenum buf = GL_COLOR_ATTACHMENT0;
			qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
				GL_TEXTURE_2D, tr.froxelTailImage->texnum, 0);
			qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT1, GL_TEXTURE_2D, 0, 0);
			qglDrawBuffers(1, &buf);
			GLSL_SetUniformInt(sp, UNIFORM_FROXELSLICE, -1);
			RB_InstantTriangle();
			qglDrawBuffers(numBufs, bufs);
		}
	}
	RB_VolumetricEndTimer(timer);

	// Front to back integration: one invocation per XY column, or one draw per slice.
	timer = RB_VolumetricBeginTimer("Froxel fog integrate");
	{
		shaderProgram_t *sp = compute ? &tr.volumetricIntegrateComputeShader : &tr.volumetricIntegrateShader;
		if ( !compute )
			FBO_Bind(tr.froxelIntegrateFbo);
		GL_SetViewportAndScissor(0, 0, s_vf.width, s_vf.height);
		GLSL_BindProgram(sp);
		GL_BindToTMU(tr.froxelInjectImage[current], TB_COLORMAP);
		GL_BindToTMU(tr.froxelDynamicImage, TB_NORMALMAP);
		if ( s_vf.rgb )
		{
			// T.rgb and its carry in draw buffers 2 and 3
			GL_BindToTMU(tr.froxelExtinctionImage[current], TB_FROXELEXTINCTION);
			if ( !compute )
				GL_SetScreenAuxWrite(true);
		}

		if ( compute )
		{
			bindOutput(0, tr.froxelIntegratedImage, GL_RGBA16F, true);
			bindOutput(1, tr.froxelTransmittanceImage, GL_RGBA16F, true);
			qglDispatchCompute((s_vf.width + 7) / 8, (s_vf.height + 7) / 8, 1);
			qglMemoryBarrier(GL_TEXTURE_FETCH_BARRIER_BIT | GL_SHADER_IMAGE_ACCESS_BARRIER_BIT);
			for ( GLuint unit = 0; unit < 6; ++unit )
				bindOutput(unit, NULL, GL_RGBA16F, false);
		}
		else
		{
			for ( int k = 0; k < s_vf.depth; k++ )
			{
				const int carryWrite = k & 1;
				qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
					tr.froxelIntegratedImage->texnum, 0, k);
				qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT1,
					GL_TEXTURE_2D, tr.froxelCarryImage[carryWrite]->texnum, 0);
				GL_BindToTMU(tr.froxelCarryImage[carryWrite ^ 1], TB_LIGHTMAP);
				if ( s_vf.rgb )
				{
					qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT2,
						tr.froxelTransmittanceImage->texnum, 0, k);
					qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT3,
						GL_TEXTURE_2D, tr.froxelCarryTImage[carryWrite]->texnum, 0);
					GL_BindToTMU(tr.froxelCarryTImage[carryWrite ^ 1], TB_FROXELCARRYT);
				}

				GLSL_SetUniformInt(sp, UNIFORM_FROXELSLICE, k);
				RB_InstantTriangle();
			}
			if ( s_vf.rgb )
				GL_ResetScreenAuxWrite();
		}
	}
	RB_VolumetricEndTimer(timer);

	FBO_Bind(oldFbo);
}

float R_VolumetricFarZ( void )
{
	return (s_vf.built || s_vf.frozen) ? s_vf.farZ : 0.0f;
}

qboolean RB_VolumetricLookupReady( void )
{
	return (qboolean)(s_vf.resources && backEnd.volumetricView && (s_vf.built || s_vf.frozen));
}

qboolean RB_VolumetricCompositeActive( void )
{
	return (qboolean)(
		backEnd.volumetricView &&
		!backEnd.projection2D &&
		!backEnd.volumetricComposited &&
		!backEnd.depthFill &&
		!backEnd.refractionFill &&
		(s_vf.built || s_vf.frozen));
}

#ifdef REND2_SP
const FogShaftGroups &RB_FogAtmosphereShaftsAdmitted()
{
	static const FogShaftGroups empty;
	return s_vf.built && !s_vf.frozen ? s_vf.shaftGroupsReady : empty;
}

const FogShaftGroups &RB_FogAtmosphereShaftsActive()
{
	static const FogShaftGroups empty;
	const auto &admitted = RB_FogAtmosphereShaftsAdmitted();
	return admitted.any() && RB_VolumetricCompositeActive() ? admitted : empty;
}
#endif

/*
=================
RB_VolumetricBindLookup

Binds the blocks and the volume textures of a froxel lookup (FroxelFog,
units of GLSL_SetFroxelLookupUnits) for another program of this view, e.g.
the atmosphere composition debug view. qfalse without a usable volume.
=================
*/
qboolean RB_VolumetricBindLookup( void )
{
	if ( !backEnd.volumetricView || !(s_vf.built || s_vf.frozen) )
		return qfalse;

	RB_VolumetricBindBlocks();
	GL_BindToTMU(tr.froxelIntegratedImage, TB_CUBEMAP);
	GL_BindToTMU(tr.froxelTailImage, TB_ENVBRDFMAP);
	if ( s_vf.rgb )
		GL_BindToTMU(tr.froxelTransmittanceImage, TB_FROXELTRANSMITTANCE);
	return qtrue;
}

// Read a column from the actual textures used by the current composite.
static void RB_FogProbeColumns(int x, int y)
{
	const size_t count = size_t(s_vf.width) * s_vf.height * s_vf.depth;
	if (count > (128u << 20) / sizeof(vec4_t))
	{
		ri.Printf(PRINT_ALL, "Fog probe columns unavailable: volume exceeds readback limit\n");
		return;
	}
	std::vector<float> pixels(count * 4);
	image_t *images[] = { tr.froxelInjectImage[s_vf.builtVolumeImage], tr.froxelDynamicImage,
		tr.froxelIntegratedImage, tr.froxelExtinctionImage[s_vf.builtVolumeImage],
		tr.froxelTransmittanceImage, tr.froxelTailImage };
	const char *names[] = { "source", "dynamic", "integrated", "extinction", "transmittance", "tail" };
	if (R_HasModernFeatures(MODERN_IMAGE_LOAD_STORE))
		qglMemoryBarrier(GL_TEXTURE_UPDATE_BARRIER_BIT);
	for (int i = 0; i < ARRAY_LEN(images); ++i)
	{
		if (!images[i]) continue;
		const bool tail = images[i] == tr.froxelTailImage;
		GL_BindToTMU(images[i], TB_COLORMAP);
		qglGetTexImage(tail ? GL_TEXTURE_2D : GL_TEXTURE_3D, 0, GL_RGBA, GL_FLOAT, pixels.data());
		for (int z = 0; z < (tail ? 1 : s_vf.depth); ++z)
		{
			const float *v = &pixels[4 * ((size_t(z) * s_vf.height + y) * s_vf.width + x)];
			ri.Printf(PRINT_ALL, "Fog probe voxel %s %d %.9g %.9g %.9g %.9g\n",
				names[i], z, v[0], v[1], v[2], v[3]);
		}
	}
}

static int FogProbePixel(int origin, int extent, float coordinate)
{
	return origin + Q_min(int(coordinate * extent), extent - 1);
}

static void RB_ReadFogProbeColor(vec4_t color)
{
	const auto &view = backEnd.viewParms;
	GLint previous;
	qglGetIntegerv(GL_READ_BUFFER, &previous);
	qglReadBuffer(GL_COLOR_ATTACHMENT0);
	qglReadPixels(FogProbePixel(view.viewportX, view.viewportWidth, fogProbeCoord[0]),
		FogProbePixel(view.viewportY, view.viewportHeight, fogProbeCoord[1]),
		1, 1, GL_RGBA, GL_FLOAT, color);
	qglReadBuffer(previous);
}

static void RB_FogProbe(shaderProgram_t *sp, const float *before, const float *after)
{
	const int requestedFrame = fogProbeFrame;
	fogProbeFrame = -1;
	if (backEndData->realFrameNumber < requestedFrame || backEndData->realFrameNumber - requestedFrame > 1 || s_vf.frozen)
		return;

	const auto &view = backEnd.viewParms;
	const int px = FogProbePixel(view.viewportX, view.viewportWidth, fogProbeCoord[0]);
	const int py = FogProbePixel(view.viewportY, view.viewportHeight, fogProbeCoord[1]);
	const int x = Q_min(int((px - view.viewportX + 0.5f) * s_vf.width / view.viewportWidth), s_vf.width - 1);
	const int y = Q_min(int((py - view.viewportY + 0.5f) * s_vf.height / view.viewportHeight), s_vf.height - 1);
	const auto &block = s_vf.frozenBlock;
	if (block.hybridParams[3] > 0.f)
	{
		const int input = int(block.hybridParams[3]) - 2;
		ri.Printf(PRINT_ALL, "Fog probe input=%s; RGB still includes intrinsic medium emission\n",
			input >= 0 && input < FogInputCount ? fogInputs[input].suffix : "all");
	}
	vec3_t ray;
	VectorMA(block.rayForward, 2.0f * (x + 0.5f) / s_vf.width - 1.0f, block.rayRight, ray);
	VectorMA(ray, 2.0f * (y + 0.5f) / s_vf.height - 1.0f, block.rayUp, ray);
	ri.Printf(PRINT_ALL, "Fog probe frame=%d debug=%d audit=%d owner=%d baselineSuppressed=%d history=%g l2=%d rgb=%d pixel=%d,%d cell=%d,%d slices=%d near=%g far=%g rayScale=%.9g\n",
		backEndData->realFrameNumber, s_vf.debug, fogAudit, int(fogSceneOwner), int(fogBaselineSuppressed),
		block.temporalParams[0], int(block.compareSplit[3]), int(s_vf.rgb), px, py, x, y, s_vf.depth, s_vf.nearZ, s_vf.farZ, VectorLength(ray));
	if (before && after)
	{
		ri.Printf(PRINT_ALL, "Fog probe composite surface before %.9g %.9g %.9g %.9g\n",
			before[0], before[1], before[2], before[3]);
		ri.Printf(PRINT_ALL, "Fog probe composite surface after %.9g %.9g %.9g %.9g\n",
			after[0], after[1], after[2], after[3]);
	}

	// Four outputs at the same sampled depth: black, white, direct T, depth.
	// Row 1 evaluates the same ray at the sky distance, including the far tail.
	FBO_t target{};
	Q_strncpyz(target.name, "fog probe", sizeof(target.name));
	GLuint buffer;
	qglGenFramebuffers(1, &target.frameBuffer);
	qglGenRenderbuffers(1, &buffer);
	FBO_t *oldFbo = glState.currentFBO;
	FBO_Bind(&target);
	qglBindRenderbuffer(GL_RENDERBUFFER, buffer);
	qglRenderbufferStorage(GL_RENDERBUFFER, GL_RGBA32F, 4, 2);
	qglFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, buffer);
	if (qglCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE)
	{
		GL_SetViewportAndScissor(0, 0, 4, 2);
		GL_State(GLS_DEPTHTEST_DISABLE);
		const vec4_t coord = {(px + .5f) / tr.renderFbo->width, (py + .5f) / tr.renderFbo->height, 0, 0};
		GLSL_SetUniformVec4(sp, UNIFORM_COLOR, coord);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELFOGMODE, 5);
		RB_InstantTriangle();
		vec4_t values[8];
		qglReadPixels(0, 0, 4, 2, GL_RGBA, GL_FLOAT, values);
		const char *names[] = {"black", "white", "T", "depth"};
		for (int i = 0; i < 8; ++i)
			ri.Printf(PRINT_ALL, "Fog probe composite %s %s %.9g %.9g %.9g %.9g\n",
				i < 4 ? "surface" : "sky", names[i & 3], values[i][0], values[i][1], values[i][2], values[i][3]);
	}
	else
		ri.Printf(PRINT_ALL, "Fog probe composite unavailable: float target incomplete\n");
	qglBindRenderbuffer(GL_RENDERBUFFER, 0);
	FBO_Bind(oldFbo);
	qglDeleteRenderbuffers(1, &buffer);
	qglDeleteFramebuffers(1, &target.frameBuffer);

	RB_FogProbeColumns(x, y);
}

/*
=================
RB_VolumetricComposite

Fog of everything drawn so far (sort <= SS_FOG, the sky included) from the
depth buffer: color * T + S, glow * T. Called by RB_SubmitRenderPass with
renderFbo bound.
=================
*/
void RB_VolumetricComposite( void )
{
	if ( !RB_VolumetricCompositeActive() )
		return;

	backEnd.volumetricComposited = qtrue;

	FBO_t *oldFbo = glState.currentFBO;
	const int timer = RB_VolumetricBeginTimer("Froxel fog composite");

	// MSAA: the depth texture is the resolve target
	if ( tr.msaaResolveFbo )
	{
		// blits are clipped by the scissor rectangle
		GL_SetViewportAndScissor(0, 0, tr.renderFbo->width, tr.renderFbo->height);
		FBO_FastBlit(tr.renderFbo, NULL, tr.msaaResolveFbo, NULL, GL_DEPTH_BUFFER_BIT, GL_NEAREST);
	}

	shaderProgram_t *sp = &tr.volumetricCompositeShader;
	FBO_Bind(tr.froxelCompositeFbo);
	RB_VolumetricViewViewport();
	GL_Cull(CT_TWO_SIDED);
	// Multisample color needs a resolve. The one-shot target check is only
	// taken for the ordinary single-sample HDR composite.
	const bool readColor = fogProbeFrame >= 0 && !tr.msaaResolveFbo;
	vec4_t before, after;
	if (readColor) RB_ReadFogProbeColor(before);

	// color * T + S (source alpha = T), glow * T. The destination alpha is
	// kept: GL_State only masks all channels, so mask alpha directly and
	// restore the full mask GL_State assumes afterwards.
	GLSL_BindProgram(sp);
	RB_VolumetricBindBlocks();
	GL_BindToTMU(tr.renderDepthImage, TB_COLORMAP);
	GL_BindToTMU(tr.froxelIntegratedImage, TB_CUBEMAP);
	GL_BindToTMU(tr.froxelTailImage, TB_ENVBRDFMAP);
	if ( s_vf.rgb )
	{
		// RGB extinction: color * T.rgb (blend ZERO, SRC_COLOR), then + S
		// (ONE, ONE); the same for the glow. Two draws, in this order.
		GL_BindToTMU(tr.froxelTransmittanceImage, TB_FROXELTRANSMITTANCE);
		GL_State(GLS_DEPTHTEST_DISABLE | GLS_SRCBLEND_ZERO | GLS_DSTBLEND_SRC_COLOR);
		qglColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_FALSE);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELFOGMODE, 3);
		RB_InstantTriangle();
		GL_State(GLS_DEPTHTEST_DISABLE | GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE);
		qglColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_FALSE);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELFOGMODE, 4);
		RB_InstantTriangle();
	}
	else
	{
		GL_State(GLS_DEPTHTEST_DISABLE | GLS_SRCBLEND_ONE | GLS_DSTBLEND_SRC_ALPHA);
		qglColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_FALSE);
		GLSL_SetUniformInt(sp, UNIFORM_FROXELFOGMODE, 1);
		RB_InstantTriangle();
	}
	qglColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
	GL_ResetScreenAuxWrite();

	RB_VolumetricEndTimer(timer);
	if (fogProbeFrame >= 0)
	{
		if (readColor) RB_ReadFogProbeColor(after);
		RB_FogProbe(sp, readColor ? before : nullptr, readColor ? after : nullptr);
	}
	RB_FogStats();

	FBO_Bind(oldFbo);
	RB_VolumetricViewViewport();
}

/*
=================
RB_VolumetricDebugOverlay

r_volumetricFogDebug views, drawn over the tone mapped frame
=================
*/
void RB_VolumetricDebugOverlay( void )
{
	// r_particleLightingDebug 1-4: the particle light field instead of a fog view
	const qboolean particleLightView = (qboolean)(tr.froxelParticleLightImage != NULL &&
		r_particleLightingDebug->integer >= 1 && r_particleLightingDebug->integer <= 4);
	if ( !s_vf.resources || (!r_volumetricFogDebug->integer && !particleLightView) || !s_vf.frameUsable )
		return;
	if ( backEnd.refdef.rdflags & (RDF_NOWORLDMODEL | RDF_HYPERSPACE) )
		return;

	shaderProgram_t *sp = &tr.volumetricDebugShader;
	FBO_Bind(NULL);
	GL_SetViewportAndScissor(0, 0, glConfig.vidWidth, glConfig.vidHeight);
	GL_Cull(CT_TWO_SIDED);
	// views 18 (local fog volume bounds), 28 (FX particle proxies), 60 (liquid
	// brushes) and 69 (liquid fog bypass legend) are drawn over the frame
	if ( !particleLightView && (r_volumetricFogDebug->integer == 18 || r_volumetricFogDebug->integer == 28 ||
		r_volumetricFogDebug->integer == 60 || r_volumetricFogDebug->integer == 69) )
		GL_State(GLS_DEPTHTEST_DISABLE | GLS_SRCBLEND_SRC_ALPHA | GLS_DSTBLEND_ONE_MINUS_SRC_ALPHA);
	else
		GL_State(GLS_DEPTHTEST_DISABLE);
	GLSL_BindProgram(sp);
	RB_VolumetricBindBlocks();

	// MSAA: renderDepthImage holds the resolved depth of the main view
	GL_BindToTMU(tr.renderDepthImage, TB_COLORMAP);
	GL_BindToTMU(tr.froxelInjectImage[s_vf.current], TB_LIGHTMAP);
	GL_BindToTMU(tr.froxelDynamicImage, TB_NORMALMAP);
	GL_BindToTMU(tr.froxelIntegratedImage, TB_CUBEMAP);
	GL_BindToTMU(tr.froxelTailImage, TB_ENVBRDFMAP);
	GL_BindToTMU(tr.froxelNoiseImage, TB_DELUXEMAP);
	if ( tr.weatherSystem && tr.weatherDepthImage && R_VolumetricRainSupported() )
	{
		GL_BindToTMU(tr.weatherDepthImage, TB_WEATHERDEPTH);
		GLSL_SetUniformMatrix4x4(sp, UNIFORM_WEATHERMVP, tr.weatherSystem->weatherMVP);
	}
	R_FogVolumesBindClusters();
	if ( tr.froxelParticleLightImage )
		GL_BindToTMU(tr.froxelParticleLightImage, TB_ENTITYGRID_AMBIENT);
	// view 40: the extinction of this frame (r_volumetricSelfShadow)
	if ( tr.froxelMediaImage )
		GL_BindToTMU(tr.froxelMediaImage, TB_FROXELMEDIA);
	// views 51-56: RGB extinction (r_volumetricFogRGBExtinction)
	if ( s_vf.rgb )
	{
		GL_BindToTMU(tr.froxelTransmittanceImage, TB_FROXELTRANSMITTANCE);
		GL_BindToTMU(tr.froxelExtinctionImage[s_vf.current], TB_FROXELEXTINCTION);
	}
	// view 29: the dynamic light lists of the froxel slices
	if ( s_vfl.hasLights )
	{
		GL_BindToTMU(&s_vfl.lightImages[s_vfl.lightSlot], TB_FPLUS_LIGHTS);
		GL_BindToTMU(&s_vfl.listImages[s_vfl.lightSlot], TB_FPLUS_GRID);
	}
	{
		vec4_t particleLight = { particleLightView ? 1.0f : 0.0f, 0.0f, 0.0f, 0.0f };
		GLSL_SetUniformVec4(sp, UNIFORM_PARTICLELIGHT, particleLight);
	}
	RB_InstantTriangle();
}
