/*
===========================================================================
Copyright (C) 2026 OpenJK contributors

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

/*
LTC area lights (r_ltcAreaLights), Forward+ only. See
docs/rend2-ltc-area-lights.md.

Area lights are ordinary dlight_t entries with areaType != DLIGHT_POINT, so
they ride the Forward+ importance sort and cluster lists unchanged: the
bounding sphere (origin = centre, radius = influence range) is the cull
volume. lightall shades them with LTC (USE_LTC, compiled in only when the
latched cvar is set). They never enter the legacy 32 light path, the legacy
Lights UBO nor the point shadow cube selection. Froxel fog consumes their
shape separately when r_volumetricAreaLights is enabled.

Sources, merged into the scene light list:
  map file    maps/<map>.arealights.json, loaded with the map, reloaded with
              r_ltcReloadLights; static lamps default to specular only
              (their diffuse light is already in the lightmap)
  scene API   RE_AddAreaLightToScene / RE_AddLineLightToScene (sabers),
              dynamic: diffuse + specular, diffuse feeds SSGI

The LUTs (tr_ltc_data.h) come from tools/ltcfit, never fitted at startup.
*/

#include "tr_local.h"
#include "tr_fogbeams.h"
#include "lightscene_local_math.h"
#include "tr_loadprofile.h"
#include "tr_lightscene.h"
#include "tr_weather.h"
#include "json.h"
#include "lightrecon/emission_geometry.h"
#include "tr_ltc_data.h"
#include "tr_ltc_history.h"
#include "tr_pbr_contract.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <list>
#include <map>
#include <string>
#include <unordered_map>
#include <vector>

// Strict-legacy scene radiance. Physical mode instead uses the authored
// r_ltcSaberLuminance value on the common cd/m^2 scale.
#define SABER_LEGACY_AREA_RADIANCE	4.0f
#define AREALIGHT_MIN_RANGE		16.0f
#define AREALIGHT_MAX_RANGE		8192.0f

struct mapAreaLight_t
{
	int localFlags;
	size_t sceneSource;
	bool noShadow;
	int type;					// DLIGHT_RECT, DLIGHT_LINE
	vec3_t center;
	vec3_t right;
	vec3_t up;
	float halfWidth;
	float halfHeight;
	vec3_t color;				// radiance = color * intensity
	float intensity;
	qboolean physical;			// luminance keyword, cd/m^2 converted at load
	float range;
	float halfDiagonal;			// cached geometry for scene selection
	qboolean twoSided;
	int mode;					// AREAMODE_*
	qboolean automatic;			// r_ltcAutoAreaLights, not from a file
	qboolean authoredEmitter;	// source material explicitly authored physical luminance
	char name[64];
};

enum
{
	AREAMODE_STATIC_SPECULAR,	// default: spec only unless r_ltcStaticDiffuse 1
	AREAMODE_STATIC_FULL,		// static, diffuse + specular (lamps missing from the lightmap)
	AREAMODE_DYNAMIC			// treated like a scene light (diffuse feeds SSGI)
};

static const char *s_modeNames[] = { "static_specular", "static_full", "dynamic" };

static struct
{
	std::vector<mapAreaLight_t> lights;
	char mapName[MAX_QPATH];
	qboolean active;			// latched per frame
	qboolean unitsChecked;
	qboolean unitsOk;
	int ltcModCount;
	int fplusModCount;
	int saberModCount;
	qhandle_t debugShader;
	int selected;				// map light highlighted by r_ltcDebug, -1 none
} s_al = { {}, "", qfalse, qfalse, qfalse, -1, -1, -1, 0, -1 };


// Keep near-equal map lights from trading the global budget every frame.
static std::vector<unsigned char> s_previousMapSelection;
static std::vector<int> s_previousMapLights;
static std::vector<Rend2Ltc::Influence> s_mapInfluences;
static Rend2Ltc::LightTree s_mapLightTree;
static cvar_t *r_ltcCull;
static cvar_t *r_ltcMaxDistance;

static struct
{
	int views, nodes, tested, eligible, selected, dynamicCulled;
	double milliseconds;
} s_selectionStats;

static Rend2Ltc::Vec3 R_LtcVector(const vec3_t v)
{
	return {v[0], v[1], v[2]};
}

static Rend2Ltc::Influence R_LtcInfluence(int type, const vec3_t center,
	const vec3_t right, const vec3_t up, float halfWidth, float halfHeight, float range)
{
	const bool line = type == DLIGHT_LINE;
	return {R_LtcVector(center), R_LtcVector(right), R_LtcVector(up), halfWidth,
		line ? 0.0f : halfHeight, range + (line ? halfHeight : 0.0f), 0.0f, 0.0f};
}

qboolean R_AreaLightsActive( void )
{
	return s_al.active;
}

/*
============================================================

Frame state, dependencies

============================================================
*/

void R_AreaLightsBeginFrame( void )
{
	if ( !s_al.unitsChecked )
	{
		GLint units = 0;
		qglGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &units);
		s_al.unitsOk = (qboolean)(units > TB_LTC_AMPLITUDE);
		s_al.unitsChecked = qtrue;
	}

	// r_ltcAreaLightsCompare 2: no area lights this frame (sabers give their point light)
	const qboolean wanted = (qboolean)(r_ltcAreaLights->integer != 0 && !R_CompareOff(RC_LTC));
	const qboolean fplus = R_ForwardPlusActive();

	// one message per change of the cvars involved, not per frame; only the
	// first missing dependency is reported
	if ( r_ltcAreaLights->modificationCount != s_al.ltcModCount ||
		r_forwardPlus->modificationCount != s_al.fplusModCount ||
		r_ltcSaberAreaLights->modificationCount != s_al.saberModCount )
	{
		s_al.ltcModCount = r_ltcAreaLights->modificationCount;
		s_al.fplusModCount = r_forwardPlus->modificationCount;
		s_al.saberModCount = r_ltcSaberAreaLights->modificationCount;

		if ( wanted && !s_al.unitsOk )
			ri.Printf(PRINT_WARNING, "LTC area lights need more than %d texture units, disabled\n", TB_LTC_AMPLITUDE + 1);
		else if ( wanted && !fplus )
			ri.Printf(PRINT_ALL, "LTC area lights require r_forwardPlus 1\n");
		else if ( !wanted && r_ltcSaberAreaLights->integer )
			ri.Printf(PRINT_ALL, "Saber area lights require r_ltcAreaLights 1\n");
	}

	s_al.active = (qboolean)(wanted && fplus && s_al.unitsOk && tr.ltcMatrixImage && tr.ltcAmplitudeImage);
}

float R_AreaLightsDebugParam( void )
{
	return s_al.active ? (float)Com_Clampi(0, 14, r_ltcDebug->integer) : 0.0f;
}

/*
============================================================

Lookup tables

============================================================
*/

void R_CreateLtcImages( void )
{
	std::vector<uint16_t> data(LTC_LUT_SIZE * LTC_LUT_SIZE * 4);
	const float *tables[2] = { ltcTable1, ltcTable2 };
	const char *names[2] = { "*ltcMatrixLUT", "*ltcAmplitudeLUT" };
	image_t **images[2] = { &tr.ltcMatrixImage, &tr.ltcAmplitudeImage };
	for ( int t = 0; t < 2; t++ )
	{
		for ( size_t i = 0; i < data.size(); i++ )
			data[i] = FloatToHalf(tables[t][i]);
		*images[t] = R_CreateImage(
			names[t], (byte *)data.data(), LTC_LUT_SIZE, LTC_LUT_SIZE,
			IMGTYPE_COLORALPHA, IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE, GL_RGBA16F);
	}
}

void RB_AreaLightsBindTextures( SamplerBindingsWriter& samplers )
{
	samplers.AddStaticImage(tr.ltcMatrixImage, TB_LTC_MATRIX);
	samplers.AddStaticImage(tr.ltcAmplitudeImage, TB_LTC_AMPLITUDE);
	if (tr.ltcShadowArrayImage)
		samplers.AddStaticImage(tr.ltcShadowArrayImage, TB_LTC_SHADOW);
}

/*
============================================================

Map file

============================================================
*/

static qboolean R_JsonVec3( const char *obj, const char *end, const char *name, vec3_t out )
{
	const char *value = JSON_ObjectGetNamedValue(obj, end, name);
	if ( !value || JSON_ValueGetType(value, end) != JSONTYPE_ARRAY )
		return qfalse;
	const char *indexes[3];
	if ( JSON_ArrayGetIndex(value, end, indexes, 3) < 3 )
		return qfalse;
	for ( int i = 0; i < 3; i++ )
		out[i] = JSON_ValueGetFloat(indexes[i], end);
	return qtrue;
}

static float R_JsonFloat( const char *obj, const char *end, const char *name, float def )
{
	const char *value = JSON_ObjectGetNamedValue(obj, end, name);
	if ( !value || JSON_ValueGetType(value, end) != JSONTYPE_VALUE )
		return def;
	return JSON_ValueGetFloat(value, end);
}

static qboolean R_JsonBool( const char *obj, const char *end, const char *name, qboolean def )
{
	const char *value = JSON_ObjectGetNamedValue(obj, end, name);
	if ( !value || JSON_ValueGetType(value, end) != JSONTYPE_VALUE )
		return def;
	if ( *value == 't' )
		return qtrue;
	if ( *value == 'f' )
		return qfalse;
	return (qboolean)(JSON_ValueGetFloat(value, end) != 0.0f);
}

// default influence range: where the irradiance of the emitter seen face on
// drops to ~1% of its radiance (E ~ L * A / d^2), at least a bit beyond the
// emitter itself
static float R_AreaLightDefaultRange( const mapAreaLight_t *l )
{
	float area = l->type == DLIGHT_LINE ?
		4.0f * (float)M_PI * l->halfWidth * l->halfHeight :
		4.0f * l->halfWidth * l->halfHeight;
	const float peakRadiance = l->intensity * MAX(l->color[0], MAX(l->color[1], l->color[2]));
	float range;
	if ( r_pbrPhysical->integer && l->physical )
	{
		const float metresPerUnit = R_PBRMetersPerWorldUnit();
		area *= metresPerUnit * metresPerUnit;
		// Cull once peak face-on illuminance falls below one lux. Both terms
		// are in the canonical scene scale, while area and range are metres.
		const float oneLuxScene = R_PBRPhysicalToScene();
		range = sqrtf(area * Q_max(peakRadiance, 0.0f) / oneLuxScene) / metresPerUnit;
	}
	else
	{
		const float radiance = Q_max(peakRadiance, 0.05f);
		range = sqrtf(area * radiance / 0.01f);
	}
	return Com_Clamp(2.0f * Q_max(l->halfWidth, l->halfHeight) + AREALIGHT_MIN_RANGE, AREALIGHT_MAX_RANGE, range);
}

// right unit, up unit and perpendicular to right; false when degenerate
static qboolean R_AreaLightAxes( vec3_t right, vec3_t up )
{
	if ( VectorNormalize(right) < 1e-4f )
		return qfalse;
	VectorMA(up, -DotProduct(up, right), right, up);
	return (qboolean)(VectorNormalize(up) >= 1e-4f);
}

static qboolean R_ParseAreaLight( const char *obj, const char *end, int index, const char *fileName, mapAreaLight_t *l )
{
	Com_Memset(l, 0, sizeof(*l));
	char type[32] = "rect";
	const char *value = JSON_ObjectGetNamedValue(obj, end, "type");
	if ( value )
		JSON_ValueGetString(value, end, type, sizeof(type));
	value = JSON_ObjectGetNamedValue(obj, end, "name");
	if ( value )
		JSON_ValueGetString(value, end, l->name, sizeof(l->name));

	if ( !Q_stricmp(type, "rect") )
	{
		l->type = DLIGHT_RECT;
		if ( !R_JsonVec3(obj, end, "center", l->center) ||
			!R_JsonVec3(obj, end, "right", l->right) ||
			!R_JsonVec3(obj, end, "up", l->up) )
		{
			ri.Printf(PRINT_WARNING, "%s: light %d: rect needs center, right and up\n", fileName, index);
			return qfalse;
		}
		if ( !R_AreaLightAxes(l->right, l->up) )
		{
			ri.Printf(PRINT_WARNING, "%s: light %d: degenerate right / up axes\n", fileName, index);
			return qfalse;
		}
		l->halfWidth = R_JsonFloat(obj, end, "halfWidth", 0.0f);
		l->halfHeight = R_JsonFloat(obj, end, "halfHeight", 0.0f);
		l->twoSided = R_JsonBool(obj, end, "twoSided", qfalse);
	}
	else if ( !Q_stricmp(type, "line") )
	{
		vec3_t start, stop;
		l->type = DLIGHT_LINE;
		if ( !R_JsonVec3(obj, end, "start", start) || !R_JsonVec3(obj, end, "end", stop) )
		{
			ri.Printf(PRINT_WARNING, "%s: light %d: line needs start and end\n", fileName, index);
			return qfalse;
		}
		VectorAdd(start, stop, l->center);
		VectorScale(l->center, 0.5f, l->center);
		VectorSubtract(stop, start, l->right);
		l->halfWidth = 0.5f * VectorNormalize(l->right);
		l->halfHeight = R_JsonFloat(obj, end, "radius", 1.0f);
		PerpendicularVector(l->up, l->right);
		l->twoSided = qtrue;
	}
	else
	{
		ri.Printf(PRINT_WARNING, "%s: light %d: unknown type \"%s\" (rect, line)\n", fileName, index, type);
		return qfalse;
	}

	if ( l->halfWidth <= 0.0f || l->halfHeight <= 0.0f )
	{
		ri.Printf(PRINT_WARNING, "%s: light %d: half sizes must be > 0\n", fileName, index);
		return qfalse;
	}

	if ( !R_JsonVec3(obj, end, "color", l->color) )
		VectorSet(l->color, 1.0f, 1.0f, 1.0f);
	const char *luminanceValue = JSON_ObjectGetNamedValue(obj, end, "luminanceNits");
	if (!luminanceValue)
		luminanceValue = JSON_ObjectGetNamedValue(obj, end, "luminance"); // early spelling
	if (luminanceValue && JSON_ValueGetType(luminanceValue, end) == JSONTYPE_VALUE)
	{
		const float luminance = Q_max(JSON_ValueGetFloat(luminanceValue, end), 0.0f);
		float chroma[3];
		if (!Rend2PBR::NormalizeChromaticity(l->color, chroma))
			return qfalse;
		VectorCopy(chroma, l->color);
		l->intensity = Rend2PBR::PhysicalToScene(luminance, R_PBRPhysicalToScene());
		l->physical = qtrue;
	}
	else
	{
		l->intensity = R_JsonFloat(obj, end, "intensity", 1.0f);
		if (r_pbrPhysical->integer)
			l->intensity *= r_pbrLegacyReference->value;
	}

	l->mode = AREAMODE_STATIC_SPECULAR;
	char mode[32] = "";
	value = JSON_ObjectGetNamedValue(obj, end, "mode");
	if ( value && JSON_ValueGetString(value, end, mode, sizeof(mode)) )
	{
		int m;
		for ( m = 0; m < (int)ARRAY_LEN(s_modeNames); m++ )
			if ( !Q_stricmp(mode, s_modeNames[m]) )
				break;
		if ( m == (int)ARRAY_LEN(s_modeNames) )
			ri.Printf(PRINT_WARNING, "%s: light %d: unknown mode \"%s\", static_specular used\n", fileName, index, mode);
		else
			l->mode = m;
	}

	l->range = R_JsonFloat(obj, end, "range", 0.0f);
	if ( l->range <= 0.0f )
		l->range = R_AreaLightDefaultRange(l);
	l->range = Com_Clamp(AREALIGHT_MIN_RANGE, AREALIGHT_MAX_RANGE, l->range);
	return qtrue;
}

static void R_AutoAreaLights( void );
static void R_ClearImageAverages( void );
static void R_ClearAreaCandidates( void );
static void R_ClearFogEmitterCache( void );
static void R_ClearLampImageMeans( void );

#include "tr_lightscene_local.inc"
#include "tr_lightscene_selection.inc"

static void R_CacheMapAreaLightMetrics( void )
{
	for (auto &h : localHistory) h.count = 0;
	s_mapInfluences.clear();
	s_mapInfluences.reserve(s_al.lights.size());
	for ( mapAreaLight_t& l : s_al.lights )
	{
		l.halfDiagonal = sqrtf(l.halfWidth * l.halfWidth + l.halfHeight * l.halfHeight);
		const float area = l.type == DLIGHT_LINE ?
			4.0f * (float)M_PI * l.halfWidth * l.halfHeight :
			4.0f * l.halfWidth * l.halfHeight;
		const float power = area * l.intensity *
			(0.2126f * l.color[0] + 0.7152f * l.color[1] + 0.0722f * l.color[2]);
		auto influence = R_LtcInfluence(l.type, l.center, l.right, l.up, l.halfWidth, l.halfHeight, l.range);
		influence.area = area;
		influence.power = power;
		s_mapInfluences.push_back(influence);
	}
	s_mapLightTree.Build(s_mapInfluences);
	s_previousMapSelection.assign(s_al.lights.size(), 0);
	s_previousMapLights.clear();
}

static bool R_ReadAreaLightFile(std::vector<mapAreaLight_t> &output)
{
	char fileName[MAX_QPATH];
	Com_sprintf(fileName, sizeof(fileName), "maps/%s.arealights.json", s_al.mapName);

	union { char *c; void *v; } buffer;
	const int length = ri.FS_ReadFile(fileName, &buffer.v);
	if ( !buffer.c || length <= 0 )
	{
		if ( buffer.c )
			ri.FS_FreeFile(buffer.v);
		return false;
	}
	const char *end = buffer.c + length;

	const char *lights = nullptr;
	if ( JSON_ValueGetType(buffer.c, end) == JSONTYPE_OBJECT )
		lights = JSON_ObjectGetNamedValue(buffer.c, end, "lights");
	if ( !lights || JSON_ValueGetType(lights, end) != JSONTYPE_ARRAY )
	{
		ri.Printf(PRINT_WARNING, "%s: expected { \"lights\": [ ... ] }\n", fileName);
		ri.FS_FreeFile(buffer.v);
		return true;
	}

	int index = 0;
	for ( const char *obj = JSON_ArrayGetFirstValue(lights, end); obj; obj = JSON_ArrayGetNextValue(obj, end), index++ )
	{
		if ( JSON_ValueGetType(obj, end) != JSONTYPE_OBJECT )
			continue;
		mapAreaLight_t l;
		if ( R_ParseAreaLight(obj, end, index, fileName, &l) )
			output.push_back(l);
	}
	ri.FS_FreeFile(buffer.v);
	ri.Printf(PRINT_ALL, "%s: %d area lights\n", fileName, (int)output.size());
	return true;
}

static std::vector<mapAreaLight_t> s_fogMapAreas, s_fogAutoAreas;
static bool s_fogMapAreasRead;
static int s_fogAutoMode = -1;

static void R_ClearFogMixAreas()
{
	s_fogMapAreasRead = false;
	s_fogMapAreas.clear();
	s_fogAutoMode = -1;
	s_fogAutoAreas.clear();
}

// The legacy surface list still chooses the file or the automatic list.
static void R_LoadAreaLightFile( void )
{
	R_ClearFogMixAreas();
	s_al.lights.clear();
	s_previousMapSelection.clear();
	s_al.selected = -1;
	if (R_LocalSceneRequested())
	{
		BuildLocalLights();
		if (s_localScene) return;
	}
	if (s_al.mapName[0] && !R_ReadAreaLightFile(s_al.lights))
		R_AutoAreaLights();
}

void R_LoadAreaLights( const char *mapName )
{
	r_ltcCull = R_CvarInt("r_ltcCull", "1", CVAR_ARCHIVE, 0, 1,
		"LTC distance and camera-frustum culling before scene light and shadow selection");
	r_ltcMaxDistance = R_Cvar("r_ltcMaxDistance", "0", CVAR_ARCHIVE,
		"LTC: maximum distance from each camera to the light's influence, 0 uses the view range");
	R_CvarRange(r_ltcMaxDistance, 0, 65536, qfalse);
	const int loadStart = ri.Milliseconds();
	s_selectionStats = {};
	R_LtcShadowInvalidate();
	Q_strncpyz(s_al.mapName, mapName ? mapName : "", sizeof(s_al.mapName));
	R_ClearAreaCandidates();
	R_ClearFogEmitterCache();
	R_LoadProfilePrint("area lights reset", loadStart);
	const int fileStart = ri.Milliseconds();
	R_LoadAreaLightFile();
	R_LoadProfilePrint("area lights file/parse", fileStart);
	const int metricsStart = ri.Milliseconds();
	R_CacheMapAreaLightMetrics();
	R_LoadProfilePrint("area lights image metrics", metricsStart);
}

void R_ClearAreaLights( void )
{
	for (auto &h : localHistory) h.count = 0;
	ResetLocalLights();
	R_ClearFogMixAreas();
	R_EmitterProbeClear();
	R_LtcShadowInvalidate();
	s_al.lights.clear();
	s_mapInfluences.clear();
	s_mapLightTree.Clear();
	s_previousMapSelection.clear();
	s_previousMapLights.clear();
	s_selectionStats = {};
	R_ClearAreaCandidates();
	R_ClearFogEmitterCache();
	s_al.mapName[0] = '\0';
	s_al.selected = -1;
	s_al.debugShader = 0;
	s_al.unitsChecked = qfalse;
	R_ClearImageAverages();
}

void R_ReloadAreaLights_f( void )
{
	if ( !tr.world )
	{
		ri.Printf(PRINT_ALL, "r_ltcReloadLights: no map loaded\n");
		return;
	}
	if (s_localScene) { R_LocalSceneReport(); return; }
	R_LtcShadowInvalidate();
	R_LoadAreaLightFile();
	R_CacheMapAreaLightMetrics();
	if ( s_al.lights.empty() )
		ri.Printf(PRINT_ALL, "maps/%s.arealights.json: none loaded (r_ltcAutoAreaLights %d)\n",
			s_al.mapName, r_ltcAutoAreaLights->integer);
}

/*
============================================================

Scene

============================================================
*/



static dlight_t *R_AddAreaDlight( int type, const vec3_t center, const vec3_t right, const vec3_t up,
	float halfWidth, float halfHeight, float halfDiagonal, float range,
	const vec3_t radiance, int flags, int id, qboolean physicalSource )
{
	dlight_t *dl = R_AllocSceneDlight();
	if ( !dl )
		return nullptr;
	VectorCopy(center, dl->origin);
	VectorCopy(radiance, dl->color);
	// the cull sphere must hold every point the window reaches
	dl->areaHalfDiagonal = halfDiagonal >= 0.0f ? halfDiagonal :
		sqrtf(halfWidth * halfWidth + halfHeight * halfHeight);
	dl->radius = range + dl->areaHalfDiagonal;
	dl->areaType = type;
	dl->areaFlags = flags;
	dl->areaId = id;
	dl->physicalIntensity = physicalSource;
	dl->areaShadowSlot = -1;
	dl->areaDynamicShadowSlot = -1;
	VectorCopy(right, dl->areaRight);
	VectorCopy(up, dl->areaUp);
	dl->halfWidth = halfWidth;
	dl->halfHeight = halfHeight;
	return dl;
}

static float R_MapLightScale( const mapAreaLight_t *l )
{
	const float compatibility = r_pbrPhysical->integer && !l->physical && tr.world ? tr.world->pbrLegacyCalibration : 1.0f;
	return l->intensity * Q_max(r_ltcIntensityScale->value, 0.0f) * compatibility;
}

static int R_MapLightFlags( const mapAreaLight_t *l )
{
	int flags = l->twoSided ? AREALIGHT_TWO_SIDED : 0;
	if ( l->mode == AREAMODE_DYNAMIC )
		flags |= AREALIGHT_DYNAMIC;
	else if ( l->mode == AREAMODE_STATIC_SPECULAR && !r_ltcStaticDiffuse->integer )
		flags |= AREALIGHT_SPECULAR_ONLY;
	return flags;
}

static int R_NearestMapLight( const vec3_t point )
{
	int best = -1;
	float bestDist = 1e30f;
	for ( int i = 0; i < (int)s_al.lights.size(); i++ )
	{
		const float d = Distance(point, s_al.lights[i].center);
		if ( d < bestDist )
		{
			bestDist = d;
			best = i;
		}
	}
	return best;
}

static void R_AreaLightsDebugPolys( const refdef_t *fd );

static Rend2Ltc::View R_LtcSelectionView(const viewParms_t& view)
{
	Rend2Ltc::View result = {};
	result.origin = R_LtcVector(view.ori.origin);
	float depth = view.zFar;
	if (view.viewParmType == VPT_MAIN && r_volumetricFog->integer == 2)
	{
		// The froxel grid and its final slice can reach past the opaque depth.
		const float fogDepth = R_VolumetricConfiguredFarZ();
		depth = Q_max(depth, fogDepth * 1.1f);
	}

	const float slopeX = tanf(DEG2RAD(view.fovX * 0.5f));
	const float slopeY = tanf(DEG2RAD(view.fovY * 0.5f));
	// Keep the entire frustum, including its far corners, with room for
	// projection jitter and the sampling around the edge of the fog grid.
	const float guard = Q_max(32.0f, depth * Q_max(slopeX, slopeY) * 0.016f);
	result.distance = depth * sqrtf(1.0f + slopeX * slopeX + slopeY * slopeY) + guard;
	if (r_ltcMaxDistance->value > 0.0f)
		result.distance = Q_min(result.distance, r_ltcMaxDistance->value);

	for (int i = 0; i < 4; ++i)
	{
		const cplane_t& plane = view.frustum[i];
		result.planes[i] = {R_LtcVector(plane.normal), plane.dist - guard};
	}
	const float depthOrigin = DotProduct(view.ori.origin, view.ori.axis[0]);
	result.planes[4] = {R_LtcVector(view.ori.axis[0]), depthOrigin - guard};
	vec3_t back;
	VectorNegate(view.ori.axis[0], back);
	result.planes[5] = {R_LtcVector(back), -depthOrigin - depth - guard};
	result.numPlanes = 6;
	return result;
}

static void R_ClearMapLightHistory()
{
	for (int light : s_previousMapLights)
		s_previousMapSelection[light] = 0;
	s_previousMapLights.clear();
}

void R_LtcSelectionStats_f(void)
{
	const auto& st = s_selectionStats;
	ri.Printf(PRINT_ALL, "LTC selection: %d map lights, %d views, %d nodes, %d tested, %d eligible, %d selected, %d dynamic culled, %.3f ms\n",
		(int)s_al.lights.size(), st.views, st.nodes, st.tested, st.eligible, st.selected,
		st.dynamicCulled, st.milliseconds);
}

void R_AddAreaLightsToScene(bool &localFogOwner, const refdef_t *fd, const viewParms_t *const *renderViews, int numRenderViews)
{
	s_selectionStats = {};
	// A loading view can have an active Forward+ pipeline before the map
	// light set (including its selection cvars) is initialized.
	if (R_LocalSceneRequested() && !s_al.mapName[0])
		return;
	if ( (!s_al.active && !s_localScene) || (fd->rdflags & RDF_NOWORLDMODEL) || !tr.world )
		return;

	const auto start = std::chrono::steady_clock::now();
	// Three colour views and, when enabled, the off-camera model-probe domain.
	std::array<Rend2Ltc::View, 4> views;
	int cameraSlot[4];
	int numViews = 0;
	for (int i = 0; i < numRenderViews; ++i)
		if (renderViews[i])
		{
			cameraSlot[numViews] = i;
			views[numViews++] = R_LtcSelectionView(*renderViews[i]);
		}
	if (!s_localScene && r_emitterLightProbes->integer && !R_CompareOff(RC_EMITTER_PROBES))
	{
		const float probeDistance = r_emitterProbeDistance->value + 128.0f;
		views[numViews++] = {R_LtcVector(fd->vieworg), {}, 0, probeDistance};
	}
	s_selectionStats.views = numViews;

	extern int r_numdlights, r_firstSceneDlight;
	if (s_localScene)
	{
		LoadLocalFogAccents();
		LoadLocalRainFixtures();
		fogReason = LocalFogRestriction();
		localFogOwner = !fogReason && r_lightSceneFogOwner->integer;
		std::fill(localVisibility.begin(), localVisibility.end(), "culled or outside light budget");
		directReason = DirectRestriction();
		if (directActive != (directReason == nullptr)) localRanking.valid = false;
		directActive = directReason == nullptr;
		reusedLocalRanking = false;
		std::copy(localBase, localBase + 4, localCounts);
		SubmitLocalPoints(views.data(), numViews, Q_max(0, R_DlightCapacity() - r_numdlights));
		if (!s_al.active)
		{
			for (int i = 0; i < 2; ++i) localCounts[i].unsupported = localCounts[i].total;
			localMilliseconds = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count();
			return;
		}
		std::fill(localVisible.begin(), localVisible.end(), 0);
		const bool fog = !fogReason && r_volumetricAreaLights->integer &&
			!R_CompareOff(RC_VOLUMETRICAREALIGHTS);
		if (!fog || R_LocalSceneUnbaked())
			for (size_t i = 0; i < s_al.lights.size(); ++i)
				if ((LocalFrameFlags(s_al.lights[i].localFlags) & LS_FOG_ONLY) &&
					(!fog || !(s_al.lights[i].localFlags & LS_FOG)))
				{
					localVisible[i] = 2;
					++localCounts[s_al.lights[i].type == DLIGHT_LINE].unsupported;
				}
	}
	const bool cull = r_ltcCull->integer != 0;
	if (cull)
	{
		// Compact the submitted scene lights before indices are assigned to
		// surfaces, clusters and shadows. Point and spot centres are untouched.
		int kept = r_firstSceneDlight;
		for (int i = kept; i < r_numdlights; ++i)
		{
			const dlight_t& light = backEndData->dlights[i];
			if (light.areaType == DLIGHT_RECT || light.areaType == DLIGHT_LINE)
			{
				const auto influence = R_LtcInfluence(light.areaType, light.origin, light.areaRight, light.areaUp,
					light.halfWidth, light.halfHeight, Q_max(light.radius - light.areaHalfDiagonal, 0.0f));
				if (std::none_of(views.begin(), views.begin() + numViews, [&](const Rend2Ltc::View& view) {
					return influence.Touches(view, influence.DistanceSqToEmitter(view.origin));
				}))
				{
					++s_selectionStats.dynamicCulled;
					continue;
				}
			}
			if (kept != i)
				backEndData->dlights[kept] = light;
			++kept;
		}
		r_numdlights = kept;
	}

	s_al.selected = -1;
	if ( r_ltcDebug->integer && !s_al.lights.empty() )
	{
		const int want = r_ltcDebugLight->integer;
		s_al.selected = want < 0 ? R_NearestMapLight(fd->vieworg) :
			(want < (int)s_al.lights.size() ? want : -1);
	}

	const int maxLights = Q_min(Com_Clampi(0, MAX_RENDER_DLIGHTS, r_ltcMaxLights->integer),
		Q_max(0, R_DlightCapacity() - r_numdlights));
	const int numLights = (int)s_al.lights.size();
	const int budget = Q_min(maxLights, numLights);
	if (!budget && !s_localScene)
	{
		R_ClearMapLightHistory();
		R_AreaLightsDebugPolys(fd);
		return;
	}

	struct candidate_t { int light, rank; float score; };
	static std::vector<candidate_t> order;
	static std::vector<Rend2Ltc::Rank> ranked;
	const bool localFog = s_localScene && !fogReason &&
		r_volumetricAreaLights->integer && !R_CompareOff(RC_VOLUMETRICAREALIGHTS);
	const size_t viewBytes = numViews * sizeof(views[0]);
	extern cvar_t *r_lightSceneLocalSelection, *r_lightSceneLocalTrace;
	const int mode = s_localScene && r_lightScene->integer == 2 ? r_lightSceneLocalSelection->integer : 0;
	if (mode != localSelectionMode)
	{
		localSelectionMode = mode;
		for (auto &h : localHistory) h.count = 0;
		localRanking.valid = false;
		R_ClearMapLightHistory();
	}
	const int profile = budget * 8 + 4 * int(localFog) + 2 * int(cull) + int(directActive);
	LocalReceivers receivers[4];
	std::vector<Rend2Ltc::Rank> unbiased[4];
	const bool reuse = !mode && s_localScene && localRanking.valid && localRanking.budget == budget &&
		localRanking.cull == cull && localRanking.fog == localFog && localRanking.count == numViews &&
		!memcmp(localRanking.views.data(), views.data(), viewBytes);
	if (reuse)
	{
		reusedLocalRanking = true;
		for (int i = 0; i < 2; ++i) localCounts[i].visible = localRanking.visible[i];
		s_selectionStats.eligible = localCounts[0].visible + localCounts[1].visible;
	}
	else order.clear();
	for (int v = 0; !reuse && v < numViews; ++v)
	{
		const auto& view = views[v];
		ranked.clear();
		if (mode)
		{
			const auto &camera = *renderViews[cameraSlot[v]];
			const auto &history = localHistory[cameraSlot[v]];
			receivers[v].previous = mode == 2 && history.continuous(tr.frameCount, profile,
				view.origin, R_LtcVector(camera.ori.axis[0]), camera.fovX, camera.fovY) ? &history : nullptr;
			receivers[v].sample(camera, localFog);
		}
		auto admit = [&](int i) {
			++s_selectionStats.tested;
			if (s_localScene && localVisible[i] == 2) return;
			const auto& influence = s_mapInfluences[i];
			const float distSq = influence.DistanceSqToEmitter(view.origin);
			if (cull && !influence.Touches(view, distSq))
				return;
			// Match Forward+'s area-light importance and retain some history
			// to keep near-equal lights from trading the last slot each frame.
			float score = influence.Importance(distSq, !mode && s_previousMapSelection[i] != 0);
			if (mode)
			{
				score = receivers[v].score(i, score);
				if (mode == 2 && budget && score > 0 && std::isfinite(score))
					Rend2Ltc::KeepBest(unbiased[v], {-score, i}, budget);
				score *= receivers[v].bonus(i);
			}
			if (!(score > 0.0f) || !std::isfinite(score))
				return;
			if (s_localScene && !localVisible[i])
			{
				localVisible[i] = 1;
				++localCounts[s_al.lights[i].type == DLIGHT_LINE].visible;
			}
			++s_selectionStats.eligible;
			if (!budget) return;
			if (cull)
				Rend2Ltc::KeepBest(ranked, {-score, i}, budget);
			else
				ranked.emplace_back(-score, i);
		};
		if (cull)
		{
			s_selectionStats.nodes += s_mapLightTree.Query(view, admit, [&]() {
				return !s_localScene && (int)ranked.size() == budget ? -ranked.front().first : 0.0f;
			});
			std::sort_heap(ranked.begin(), ranked.end());
		}
		else
		{
			for (int i = 0; i < numLights; ++i)
				admit(i);
			std::partial_sort(ranked.begin(), ranked.begin() + Q_min(budget, (int)ranked.size()), ranked.end());
		}
		const int count = Q_min(budget, (int)ranked.size());
		for (int rank = 0; rank < count; ++rank)
			order.push_back({ranked[rank].second, rank, -ranked[rank].first});
	}
	auto moreImportant = [](const candidate_t& a, const candidate_t& b) {
		if (a.rank != b.rank) return a.rank < b.rank;
		if (a.score != b.score) return a.score > b.score;
		return a.light < b.light;
	};
	if (!reuse && numViews > 1)
	{
		// Keep the best rank of each source, then give the portal views a
		// share of the common budget even when the main camera is crowded.
		std::sort(order.begin(), order.end(), [&](const candidate_t& a, const candidate_t& b) {
			return a.light != b.light ? a.light < b.light : moreImportant(a, b);
		});
		order.erase(std::unique(order.begin(), order.end(), [](const candidate_t& a, const candidate_t& b) {
			return a.light == b.light;
		}), order.end());
	}
	const int count = Q_min(budget, (int)order.size());
	if (!reuse && numViews > 1)
		std::partial_sort(order.begin(), order.begin() + count, order.end(), moreImportant);
	if (s_localScene && !reuse)
	{
		// The history bonus is an input. Cache only after membership converges.
		localRanking.valid = count == int(s_previousMapLights.size()) &&
			std::all_of(order.begin(), order.begin()+count, [](const candidate_t &entry) {
				return s_previousMapSelection[entry.light] != 0;
			});
		localRanking.count = numViews;
		localRanking.cull = cull;
		localRanking.budget = budget;
		localRanking.fog = localFog;
		memcpy(localRanking.views.data(), views.data(), viewBytes);
		for (int i = 0; i < 2; ++i) localRanking.visible[i] = localCounts[i].visible;
	}
	// Replay each full list before clearing the history input. Never alter the
	// cached heap, cluster ordering or history for the sake of diagnostics.
	if (s_localScene && r_lightScene->integer == 2 && r_lightSceneLocalTrace->integer)
	{
		std::string report = va("%s budget=%d occupied=%d views=%d selected=%d limit=%d mode=%d\n",
			s_localScene->sha256.c_str(), budget, r_numdlights, numViews, count, r_ltcMaxLights->integer, mode);
		std::vector<int> slot(numLights);
		for (int k = 0; k < count; ++k) slot[order[k].light] = k + 1;
		std::vector<bool> present(s_localScene->sources.size());
		for (const auto &l : s_al.lights) present[l.sceneSource] = true;
		for (const auto &entry : s_localScene->byId)
		{
			const auto &s = s_localScene->sources[entry.second];
			if (!present[entry.second] && (s.kind == "rect" || s.kind == "tube"))
				report += "-1 0 0 0 channels " + s.id + "\n";
		}
		for (int v = 0; v < numViews; ++v)
		{
			const auto &view = views[v];
			std::vector<Rend2Ltc::Rank> all;
			auto row = [&](int i, int rank, float score, const char *reason) {
				report += va("%d %d %d %.9g %s ", v, rank, slot[i], score, reason);
				report += s_localScene->sources[s_al.lights[i].sceneSource].id + "\n";
			};
			for (int i = 0; i < numLights; ++i)
			{
				const auto &light = s_mapInfluences[i];
				const float d = light.DistanceSqToEmitter(view.origin);
				const float score = mode ? receivers[v].score(i, light.Importance(d, false)) * receivers[v].bonus(i) :
					light.Importance(d, s_previousMapSelection[i] != 0);
				if (localVisible[i] == 2) row(i, 0, 0, "fog");
				else if (cull && !light.Touches(view, d)) row(i, 0, 0, "bounds");
				else if (!(score > 0) || !std::isfinite(score)) row(i, 0, 0, "power");
				else all.emplace_back(-score, i);
			}
			std::sort(all.begin(), all.end());
			int rank = 0;
			for (const auto &item : all)
				row(item.second, ++rank, -item.first, slot[item.second] ? "selected" : "budget");
		}
		ri.FS_WriteFile(va("ltc/%d.txt", r_lightSceneLocalTrace->integer), &report[0], int(report.size()));
	}
	if (mode == 2)
	{
		for (int v = 0; v < numViews; ++v)
		{
			auto &history = localHistory[cameraSlot[v]];
			const auto &camera = *renderViews[cameraSlot[v]];
			history.save(tr.frameCount, profile, views[v].origin, R_LtcVector(camera.ori.axis[0]),
				camera.fovX, camera.fovY, unbiased[v]);
		}
	}
	R_ClearMapLightHistory();

	for ( int k = 0; k < count; k++ )
	{
		const int i = order[k].light;
		const mapAreaLight_t *l = &s_al.lights[i];
		vec3_t radiance;
		VectorScale(l->color, R_MapLightScale(l), radiance);
		int flags = l->localFlags ? LocalFrameFlags(l->localFlags) | (l->twoSided ? AREALIGHT_TWO_SIDED : 0) : R_MapLightFlags(l);
		if ( i == s_al.selected )
			flags |= AREALIGHT_SELECTED;
		const int receiverFlags = l->localFlags ? LocalReceiverFlags(flags) : flags;
		auto *submitted = R_AddAreaDlight(l->type, l->center, l->right, l->up, l->halfWidth, l->halfHeight,
				l->halfDiagonal, l->range, radiance, receiverFlags, i, l->physical);
		if (!submitted)
		{
			if (s_localScene) localRanking.valid = false;
			break;
		}
		if (l->localFlags)
		{
			submitted->localFogScale = LocalFogScale(s_localScene->sources[l->sceneSource]);
			R_LocalShadowNote(i, "no shadow resources");
			const bool fogOnly = (flags & LS_FOG_ONLY) != 0;
			const bool fogShadows = r_volumetricFogDlightShadows->integer && r_dlightMode->integer >= 2 &&
				tr.pointShadowArrayImage;
			submitted->noShadow = l->noShadow || !r_lightSceneShadows->integer || l->type != DLIGHT_RECT ||
				(fogOnly && !fogShadows) ? qtrue : qfalse;
			++localCounts[l->type == DLIGHT_LINE].submitted;
		}
		s_previousMapSelection[i] = 1;
		s_previousMapLights.push_back(i);
	}

	R_AreaLightsDebugPolys(fd);
	s_selectionStats.selected = (int)s_previousMapLights.size();
	s_selectionStats.milliseconds =
		std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count();
	if (s_localScene) localMilliseconds = s_selectionStats.milliseconds;
}

static dlight_t *R_AddRuntimeAreaLight( const vec3_t center, const vec3_t right, const vec3_t up,
	float halfWidth, float halfHeight, float range, float r, float g, float b, int twoSided,
	qboolean physicalSource )
{
	if ( !tr.registered || !s_al.active || halfWidth <= 0.0f || halfHeight <= 0.0f )
		return nullptr;
	vec3_t axisRight, axisUp;
	VectorCopy(right, axisRight);
	VectorCopy(up, axisUp);
	if ( !R_AreaLightAxes(axisRight, axisUp) )
		return nullptr;
	vec3_t radiance;
	VectorSet(radiance, r, g, b);
	VectorScale(radiance, Q_max(r_ltcIntensityScale->value, 0.0f), radiance);
	range = Com_Clamp(AREALIGHT_MIN_RANGE, AREALIGHT_MAX_RANGE, range);
	return R_AddAreaDlight(DLIGHT_RECT, center, axisRight, axisUp, halfWidth, halfHeight, -1.0f, range, radiance,
		AREALIGHT_DYNAMIC | (twoSided ? AREALIGHT_TWO_SIDED : 0), -1, physicalSource);
}

dlight_t *R_AddFogHybridPanel(const vec3_t center, const vec3_t right, const vec3_t up,
	float halfWidth, float halfHeight, float range, const vec3_t color)
{
	return R_AddRuntimeAreaLight(center, right, up, halfWidth, halfHeight, range,
		color[0], color[1], color[2], qfalse, qtrue);
}

void RE_AddAreaLightToScene( const vec3_t center, const vec3_t right, const vec3_t up,
	float halfWidth, float halfHeight, float range, float r, float g, float b, int twoSided )
{
	R_AddRuntimeAreaLight(center, right, up, halfWidth, halfHeight, range, r, g, b, twoSided, qfalse);
}

void R_AddPhysicalAreaLightToScene( const vec3_t center, const vec3_t right, const vec3_t up,
	float halfWidth, float halfHeight, float range, float r, float g, float b, int twoSided )
{
	if (auto *light = R_AddRuntimeAreaLight(center, right, up, halfWidth, halfHeight, range, r, g, b, twoSided, qtrue))
		light->areaFlags |= FogPlacedLight;
}

/*
A line emitter (saber blade). Returns qfalse when the renderer does not take
it (area lights inactive, r_ltcSaberAreaLights 0, no room): the caller then adds
its old point light, so the two never light the same frame twice.
*/
qboolean RE_AddLineLightToScene( const vec3_t start, const vec3_t end, float radius,
	float range, float r, float g, float b )
{
	// r_ltcSaberCompare 2: the caller adds the original point light
	if ( !tr.registered || !s_al.active || !r_ltcSaberAreaLights->integer || R_CompareOff(RC_LTCSABER) )
		return qfalse;

	vec3_t center, axis, up;
	VectorAdd(start, end, center);
	VectorScale(center, 0.5f, center);
	VectorSubtract(end, start, axis);
	const float halfLength = 0.5f * VectorNormalize(axis);
	if ( halfLength < 0.25f )
		return qfalse;
	PerpendicularVector(up, axis);

	vec3_t radiance;
	VectorSet(radiance, r, g, b);
	if (r_pbrPhysical->integer)
	{
		float chroma[3];
		if (!Rend2PBR::NormalizeChromaticity(radiance, chroma))
			return qfalse;
		VectorScale(chroma, Rend2PBR::PhysicalToScene(
			Q_max(r_ltcSaberLuminance->value, 0.0f), R_PBRPhysicalToScene()), radiance);
	}
	else
	{
		VectorScale(radiance, SABER_LEGACY_AREA_RADIANCE *
			Q_max(r_ltcSaberIntensityScale->value, 0.0f), radiance);
	}
	// Only change the support window. The projected solid angle of the
	// finite blade still determines the near field and inverse-square tail.
	if (r_ltcSaberRange->integer > 0)
		range = r_ltcSaberRange->value;
	range = Com_Clamp(AREALIGHT_MIN_RANGE, AREALIGHT_MAX_RANGE, range);
	dlight_t *light = R_AddAreaDlight(DLIGHT_LINE, center, axis, up, halfLength,
		Com_Clamp(0.25f, 16.0f, radius), -1.0f, range, radiance,
		AREALIGHT_DYNAMIC | AREALIGHT_TWO_SIDED, -1,
		(qboolean)(r_pbrPhysical->integer != 0));
	if (!light)
		return qfalse;
	VectorSet(light->areaFogColor, r, g, b);
	if (r_pbrPhysical->integer)
	{
		// Far-field side-on intensity of the finite Lambertian cylinder:
		// luminance times projected rectangle (length * diameter), in m^2.
		// Froxel fog uses this canonical candela proxy; LTC surfaces continue to
		// integrate the actual line geometry and luminance.
		const float metresPerUnit = R_PBRMetersPerWorldUnit();
		const float projectedArea = 4.0f * halfLength * light->halfHeight *
			metresPerUnit * metresPerUnit;
		VectorScale(radiance, projectedArea, light->areaFogColor);
	}
	return qtrue;
}

/*
============================================================

Debug: r_ltcDebug 6 outlines, 7 normals (polygons, seen through walls);
the other views are in lightall (LtcDebugColor)

============================================================
*/

qhandle_t RE_RegisterShaderFromImage( const char *name, const int *lightmapIndexes, const byte *styles, image_t *image, qboolean mipRawImage );

void R_AddDebugSegment( const refdef_t *fd, qhandle_t shader, const vec3_t a, const vec3_t b, const byte *rgba, float width )
{
	vec3_t dir, toEye, side;
	VectorSubtract(b, a, dir);
	VectorSubtract(a, fd->vieworg, toEye);
	CrossProduct(dir, toEye, side);
	if ( VectorNormalize(side) < 1e-6f )
		return;
	const float w = width * (0.35f + 0.0015f * VectorLength(toEye));
	VectorScale(side, w, side);

	polyVert_t verts[4];
	VectorSubtract(a, side, verts[0].xyz);
	VectorAdd(a, side, verts[1].xyz);
	VectorAdd(b, side, verts[2].xyz);
	VectorSubtract(b, side, verts[3].xyz);
	for ( int i = 0; i < 4; i++ )
	{
		verts[i].st[0] = verts[i].st[1] = 0.5f;
		Com_Memcpy(verts[i].modulate, rgba, 4);
	}
	RE_AddPolyToScene(shader, 4, verts, 1);
}

static void R_DebugSegment( const refdef_t *fd, const vec3_t a, const vec3_t b, const byte *rgba, float width )
{
	R_AddDebugSegment(fd, s_al.debugShader, a, b, rgba, width);
}

static void R_AreaLightsDebugPolys( const refdef_t *fd )
{
	const int mode = r_ltcDebug->integer;
	if ( mode != 6 && mode != 7 )
		return;
	if ( !s_al.debugShader )
		s_al.debugShader = RE_RegisterShaderFromImage("*ltcDebugLines", lightmaps2d, stylesDefault, tr.whiteImage, qfalse);

	// every area light of the scene so far (map lights and dynamic ones)
	extern int r_numdlights;
	extern int r_firstSceneDlight;
	for ( int i = r_firstSceneDlight; i < r_numdlights; i++ )
	{
		const dlight_t *dl = &backEndData->dlights[i];
		if ( dl->areaType == DLIGHT_POINT )
			continue;
		const qboolean selected = (qboolean)((dl->areaFlags & AREALIGHT_SELECTED) != 0);
		byte rgba[4] = { 255, 220, 40, 220 };	// map lights yellow
		if ( dl->areaFlags & AREALIGHT_DYNAMIC )
		{
			rgba[1] = 120;	// dynamic orange
			rgba[2] = 20;
		}
		if ( selected )
			rgba[1] = rgba[2] = 255;
		const float width = selected ? 2.0f : 1.0f;

		vec3_t R, U, corners[4];
		VectorScale(dl->areaRight, dl->halfWidth, R);
		VectorScale(dl->areaUp, dl->halfHeight, U);
		if ( dl->areaType == DLIGHT_LINE )
			VectorClear(U);
		for ( int c = 0; c < 4; c++ )
		{
			VectorMA(dl->origin, (c == 0 || c == 1) ? -1.0f : 1.0f, R, corners[c]);
			VectorMA(corners[c], (c == 0 || c == 3) ? -1.0f : 1.0f, U, corners[c]);
		}

		if ( mode == 6 )
		{
			for ( int c = 0; c < 4; c++ )
				R_DebugSegment(fd, corners[c], corners[(c + 1) & 3], rgba, width);
			// influence bounds of the selected light: three great circles
			if ( selected )
			{
				const byte ring[4] = { 255, 255, 255, 90 };
				const int segments = 32;
				for ( int axis = 0; axis < 3; axis++ )
					for ( int s = 0; s < segments; s++ )
					{
						vec3_t p[2];
						for ( int e = 0; e < 2; e++ )
						{
							const float a = 2.0f * M_PI * (s + e) / segments;
							vec3_t o = { 0.0f, 0.0f, 0.0f };
							o[(axis + 1) % 3] = cosf(a) * dl->radius;
							o[(axis + 2) % 3] = sinf(a) * dl->radius;
							VectorAdd(dl->origin, o, p[e]);
						}
						R_DebugSegment(fd, p[0], p[1], ring, 1.0f);
					}
			}
		}
		else
		{
			// emitting normal (both ways when two sided), right (red), up (green)
			vec3_t normal, tip;
			CrossProduct(dl->areaRight, dl->areaUp, normal);
			const float len = Com_Clamp(8.0f, 64.0f, 0.25f * dl->radius);
			VectorMA(dl->origin, len, normal, tip);
			if ( dl->areaType != DLIGHT_LINE )
				R_DebugSegment(fd, dl->origin, tip, rgba, width);
			if ( (dl->areaFlags & AREALIGHT_TWO_SIDED) && dl->areaType != DLIGHT_LINE )
			{
				VectorMA(dl->origin, -len, normal, tip);
				R_DebugSegment(fd, dl->origin, tip, rgba, width * 0.5f);
			}
			const byte red[4] = { 255, 40, 40, 220 }, green[4] = { 40, 255, 40, 220 };
			VectorMA(dl->origin, dl->halfWidth, dl->areaRight, tip);
			R_DebugSegment(fd, dl->origin, tip, red, 0.75f);
			if ( dl->areaType != DLIGHT_LINE )
			{
				VectorMA(dl->origin, dl->halfHeight, dl->areaUp, tip);
				R_DebugSegment(fd, dl->origin, tip, green, 0.75f);
			}
		}
	}
}

/*
============================================================

Console

============================================================
*/

static void R_PrintMapLight( int i )
{
	const mapAreaLight_t *l = &s_al.lights[i];
	ri.Printf(PRINT_ALL,
		"%3d %-5s %-15s%s centre (%.1f %.1f %.1f) half %.1f x %.1f range %.0f color (%.2f %.2f %.2f) x %.2f%s %s\n",
		i, l->type == DLIGHT_LINE ? "line" : "rect", s_modeNames[l->mode], l->automatic ? " auto" : "",
		l->center[0], l->center[1], l->center[2], l->halfWidth, l->halfHeight, l->range,
		l->color[0], l->color[1], l->color[2], l->intensity, l->twoSided ? " two sided" : "", l->name);
}

void R_AreaLightsList_f( void )
{
	ri.Printf(PRINT_ALL, "maps/%s.arealights.json: %d lights, r_ltcAreaLights %s\n",
		s_al.mapName, (int)s_al.lights.size(), s_al.active ? "active" : "inactive");
	for ( int i = 0; i < (int)s_al.lights.size(); i++ )
		R_PrintMapLight(i);
}

void R_AreaLightsNearest_f( void )
{
	const int i = R_NearestMapLight(tr.refdef.vieworg);
	if ( i < 0 )
	{
		ri.Printf(PRINT_ALL, "no area lights on this map\n");
		return;
	}
	ri.Printf(PRINT_ALL, "nearest area light (%.0f units, r_ltcDebugLight %d shows it):\n",
		Distance(tr.refdef.vieworg, s_al.lights[i].center), i);
	R_PrintMapLight(i);
}

/*
============================================================

Candidates from the emissive surfaces of the loaded map: used by
r_ltcAutoAreaLights (in memory, at map load, when the map has no
.arealights.json) and by r_ltcExtractLights (written for review, never
loaded by itself; the map is never changed).

Stock JA lamps are a lightmapped surface plus an additive "glow" stage
whose mask texture is lit only where the lamp is (often a thin strip of a
larger texture); surfacelight is almost never set. So:
  1. emitting shaders: glow or emissive stage, or a surfacelight hint;
     sky and nodraw excluded
  2. coplanar, vertex connected triangles of one shader form a group
  3. the group is sampled in texture space: samples inside its triangles
     whose mask texel is lit become world points (through the triangle
     barycentrics), with their linear color
  4. the rectangle is fitted to the lit points (principal axis in the
     plane), emitting along the face normal
  5. radiance = lit power / rectangle area (sum of lit colors times the
     area per sample), so a strip of a big texture keeps its energy;
     confidence = lit area / rectangle area
Stages whose texture coordinates move (tcMod, tcGen) cannot be sampled:
the whole group is the rectangle with the texture average as radiance.

The mask is a small mip level read back once per image, at map load.

============================================================
*/

#define AUTO_LIT_LUMINANCE		0.1f	// linear: a mask texel above this emits
#define AUTO_MAX_SAMPLES		96		// per texture axis and group
#define AUTO_MIN_LIT_AREA		16.0f	// square units: skip indicators and buttons
#define AUTO_MIN_HALF_SIZE		1.0f
#define AUTO_CONFIDENCE			0.6f	// r_ltcAutoAreaLights 1
#define AUTO_CONFIDENCE_WIDE	0.35f	// r_ltcAutoAreaLights 2
#define AUTO_MIN_RADIANCE		0.02f

struct extractTri_t : Rend2LightRecon::Core::Emission::Triangle
{
	const shader_t *shader;
};

struct litPoint_t
{
	vec3_t p;
};

struct areaCandidate_t
{
	mapAreaLight_t light;
	const shader_t *shader;
	float litArea;			// square units
	float confidence;
	qboolean hinted;		// surfacelight given
	qboolean animated;		// blinking / pulsing / animMap / deformed emitter
	qboolean sampled;		// fitted to the lit texels (else the whole surface)
};

struct imageMask_t : Rend2LightRecon::Core::Emission::Mask
{
    std::vector<float> alpha; // source blend coverage for fog-only additive stages
};

static std::unordered_map<const image_t *, imageMask_t> s_imageMasks;

// the emissive surface candidates of the loaded map, scanned once for both the
// LTC auto lights and the volumetric reconstruction anchors
static std::vector<areaCandidate_t> s_candidates;
static int s_candidateTriangles;
static qboolean s_candidatesValid;

// images die with the renderer
static void R_ClearImageAverages( void )
{
	s_imageMasks.clear();
	R_ClearLampImageMeans();
}

static qboolean R_ShaderEmits( const shader_t *sh, qboolean *hinted )
{
	*hinted = (qboolean)(sh->surfaceLight > 0.0f);
	if ( sh->isSky || (sh->surfaceFlags & (SURF_SKY | SURF_NODRAW)) )
		return qfalse;
	if ( *hinted )
		return qtrue;
	for ( int s = 0; s < MAX_SHADER_STAGES; s++ )
		if ( sh->stages[s] && sh->stages[s]->active && (sh->stages[s]->glow || sh->stages[s]->emissive) )
			return qtrue;
	return qfalse;
}

static float R_SrgbToLinear( float c )
{
	return c <= 0.04045f ? c / 12.92f : powf((c + 0.055f) / 1.055f, 2.4f);
}

// linear colors of a mip level of at most 128 x 128; NULL = no data
// (constant white for the white image)
static const imageMask_t *R_ImageMask( image_t *image )
{
	if ( !image || (image->flags & IMGFLAG_CUBEMAP) )
		return nullptr;
	auto it = s_imageMasks.find(image);
	if ( it != s_imageMasks.end() )
		return it->second.width > 0 ? &it->second : nullptr;

	imageMask_t& mask = s_imageMasks[image];
	mask.width = mask.height = 0;
	VectorSet(mask.average, 1.0f, 1.0f, 1.0f);

	GL_Bind(image);
	int level = -1, width = 0, height = 0;
	for ( int l = 0; l < 16; l++ )
	{
		GLint w = 0, h = 0;
		qglGetTexLevelParameteriv(GL_TEXTURE_2D, l, GL_TEXTURE_WIDTH, &w);
		qglGetTexLevelParameteriv(GL_TEXTURE_2D, l, GL_TEXTURE_HEIGHT, &h);
		if ( w <= 0 || h <= 0 )
			break;
		level = l;
		width = w;
		height = h;
		if ( w <= 128 && h <= 128 )
			break;
	}
	if ( level < 0 )
		return nullptr;

	std::vector<float> texels((size_t)width * height * 4);
	qglGetTexImage(GL_TEXTURE_2D, level, GL_RGBA, GL_FLOAT, texels.data());
	// float images hold linear values, the rest is sRGB authored
	const qboolean linear = (qboolean)(image->internalFormat == GL_RGBA16F ||
		image->internalFormat == GL_RGB16F || image->internalFormat == GL_RGBA32F);
	mask.width = width;
	mask.height = height;
	mask.clamp = (image->flags & IMGFLAG_CLAMPTOEDGE) != 0;
	mask.rgb.resize((size_t)width * height * 3);
    mask.alpha.resize((size_t)width * height);
    for (int i=0;i<width*height;++i) mask.alpha[i]=Com_Clamp(0,1,texels[i*4+3]);
	double sum[3] = { 0.0, 0.0, 0.0 };
	for ( int i = 0; i < width * height; i++ )
		for ( int c = 0; c < 3; c++ )
		{
			const float v = texels[i * 4 + c];
			const float lin = linear ? v : R_SrgbToLinear(Com_Clamp(0.0f, 1.0f, v));
			mask.rgb[i * 3 + c] = lin;
			sum[c] += lin;
		}
	for ( int c = 0; c < 3; c++ )
		mask.average[c] = (float)(sum[c] / (width * height));
	return &mask;
}

// the stage the lamp is drawn with, its image bundle and color multiplier
struct emitterStage_t
{
	const shaderStage_t *stage;
	int bundle;
	vec3_t scale;
	qboolean animated;
	qboolean staticCoords;	// plain texture coordinates: the mask can be sampled
	qboolean physical;		// scale is already canonical physical scene radiance
};

static qboolean R_ShaderEmitterStage( const shader_t *sh, emitterStage_t *out )
{
	Com_Memset(out, 0, sizeof(*out));
	for ( int s = 0; s < MAX_SHADER_STAGES && !out->stage; s++ )
	{
		const shaderStage_t *st = sh->stages[s];
		if ( st && st->active && st->emissive && st->bundle[TB_EMISSIVEMAP].image[0] )
		{
			out->stage = st;
			out->bundle = TB_EMISSIVEMAP;
		}
	}
	for ( int s = 0; s < MAX_SHADER_STAGES && !out->stage; s++ )
	{
		const shaderStage_t *st = sh->stages[s];
		if ( st && st->active && st->glow )
			out->stage = st;
	}
	// surfacelight hint only: the base texture, as the lamp is drawn
	if ( !out->stage && sh->stages[0] && sh->stages[0]->active )
		out->stage = sh->stages[0];
	if ( !out->stage )
		return qfalse;

	const shaderStage_t *st = out->stage;
	const textureBundle_t *b = &st->bundle[out->bundle];
	VectorSet(out->scale, 1.0f, 1.0f, 1.0f);
	if ( out->bundle == TB_EMISSIVEMAP )
		R_EmissiveStageCanonicalScale(st, out->scale);
	else if ( r_pbrPhysical->integer && st->emissiveProvenance == EMISSIVE_AUTO_INFERRED )
		R_EmissiveStageCanonicalScale(st, out->scale);
	else if ( st->rgbGen == CGEN_CONST )
		VectorCopy(st->constantColor, out->scale);
	out->physical = (qboolean)(r_pbrPhysical->integer &&
		(st->emissivePhysical || st->emissive || st->emissiveProvenance == EMISSIVE_AUTO_INFERRED));

	out->animated = (qboolean)(st->rgbGen == CGEN_WAVEFORM || b->numImageAnimations > 1 || sh->numDeforms > 0);
	out->staticCoords = (qboolean)(b->tcGen == TCGEN_TEXTURE && b->numTexMods == 0);
	return qtrue;
}

// rectangle in the plane (normal) around the points, along their principal axis
static void R_FitRect( const std::vector<const float *>& points, const vec3_t normal, float margin, mapAreaLight_t *l )
{
	Rend2LightRecon::Core::Emission::Rectangle rect;
	Rend2LightRecon::Core::Emission::FitRectangle(points, normal, margin, rect);
	VectorCopy(rect.center, l->center);
	VectorCopy(rect.right, l->right);
	VectorCopy(rect.up, l->up);
	l->halfWidth = rect.halfWidth;
	l->halfHeight = rect.halfHeight;
	// Legacy LTC presentation offset; canonical evidence retains the actual source plane.
	VectorMA(l->center, 0.25f, normal, l->center);
}

// one candidate from the points of a lit region (sampled: blob of texel
// samples of sampleArea each, else the surface corners with its area);
// peak = brightest texel of the region, the radiance never exceeds it
static void R_EmitCandidate( const areaCandidate_t& base, const std::vector<const float *>& points,
	const vec3_t power, const vec3_t peak, float litArea, qboolean sampled, const vec3_t normal,
	const vec3_t scale, std::vector<areaCandidate_t>& out )
{
	if ( points.size() < 3 )
		return;
	areaCandidate_t c = base;
	mapAreaLight_t *l = &c.light;
	c.sampled = sampled;
	// a lit sample stands for a small square: half its side of margin
	R_FitRect(points, normal, sampled ? 0.5f * sqrtf(litArea / points.size()) : 0.0f, l);
	if ( l->halfWidth < 0.5f || l->halfHeight < 0.5f )
		return;

	const float rectArea = 4.0f * l->halfWidth * l->halfHeight;
	if ( sampled )
		c.litArea = litArea;
	c.confidence = Com_Clamp(0.0f, 1.0f, c.litArea / rectArea);

	// radiance: lit power spread over the rectangle (a blob of a few samples
	// can get a rectangle smaller than its samples: capped at the peak)
	for ( int k = 0; k < 3; k++ )
		l->color[k] = Q_min(power[k] / rectArea, peak[k]) * scale[k];
	l->intensity = 1.0f;
	l->mode = AREAMODE_STATIC_SPECULAR;
	l->twoSided = qfalse;
	l->range = R_AreaLightDefaultRange(l);
	l->automatic = qtrue;
	Q_strncpyz(l->name, c.shader->name, sizeof(l->name));
	out.push_back(c);
}

static void R_BuildCandidate( const std::vector<extractTri_t>& tris, const std::vector<int>& members,
	std::vector<areaCandidate_t>& out )
{
	const shader_t *sh = tris[members[0]].shader;

	// plane: area weighted normal
	vec3_t normal = { 0, 0, 0 };
	float area = 0.0f;
	for ( int m : members )
	{
		VectorMA(normal, tris[m].area, tris[m].normal, normal);
		area += tris[m].area;
	}
	if ( area < 1.0f || VectorNormalize(normal) < 1e-4f )
		return;

	areaCandidate_t c;
	Com_Memset(&c, 0, sizeof(c));
	mapAreaLight_t *l = &c.light;
	l->type = DLIGHT_RECT;
	c.shader = sh;
	R_ShaderEmits(sh, &c.hinted);

	emitterStage_t emitter;
	if ( !R_ShaderEmitterStage(sh, &emitter) )
		return;
	c.animated = emitter.animated;
	l->physical = emitter.physical;
	l->authoredEmitter = emitter.stage->emissivePhysical;
	image_t *image = emitter.stage->bundle[emitter.bundle].image[0];
	const imageMask_t *mask = image == tr.whiteImage ? nullptr : R_ImageMask(image);

	std::vector<Rend2LightRecon::Core::Emission::Triangle> geometry;
	geometry.reserve(members.size());
	std::vector<int> local;
	for (int m : members)
	{
		local.push_back((int)geometry.size());
		geometry.push_back(tris[m]);
	}
	Rend2LightRecon::Core::ReadContext context;
	context.maxBytes = 32u * 1024 * 1024;
	std::vector<Rend2LightRecon::Core::Emission::Blob> blobs;
	if (!Rend2LightRecon::Core::Emission::Sample(geometry, local, mask,
												 emitter.staticCoords != qfalse, AUTO_LIT_LUMINANCE,
												 AUTO_MAX_SAMPLES, context, blobs))
		return;
	for (const auto &blob : blobs)
	{
		std::vector<const float *> points;
		for (const auto &p : blob.points)
			points.push_back(p.p);
		c.litArea = blob.area;
		R_EmitCandidate(c, points, blob.power, blob.peak, blob.sampled ? blob.area : 1.0f,
						blob.sampled ? qtrue : qfalse, normal, emitter.scale, out);
	}
}

static void R_FindAreaLightCandidates( const world_t *world, std::vector<areaCandidate_t>& out, int *numTriangles )
{
	out.clear();
	std::vector<extractTri_t> tris;
	for ( int s = 0; s < world->numsurfaces; s++ )
	{
		const msurface_t *surf = &world->surfaces[s];
		qboolean hinted;
		if ( !surf->shader || !surf->data || !R_ShaderEmits(surf->shader, &hinted) )
			continue;
		if ( *surf->data != SF_FACE && *surf->data != SF_TRIANGLES )
			continue;
		const srfBspSurface_t *bsp = (const srfBspSurface_t *)surf->data;
		if ( !bsp->verts || !bsp->indexes )
			continue;
		for ( int i = 0; i + 2 < bsp->numIndexes; i += 3 )
		{
			extractTri_t t;
			t.shader = surf->shader;
			vec3_t surfaceNormal = { 0.0f, 0.0f, 0.0f };
			for ( int k = 0; k < 3; k++ )
			{
				const srfVert_t *v = &bsp->verts[bsp->indexes[i + k]];
				VectorCopy(v->xyz, t.v[k]);
				VectorAdd(surfaceNormal, v->normal, surfaceNormal);
				t.st[k][0] = v->st[0];
				t.st[k][1] = v->st[1];
			}
			vec3_t e1, e2;
			VectorSubtract(t.v[1], t.v[0], e1);
			VectorSubtract(t.v[2], t.v[0], e2);
			CrossProduct(e1, e2, t.normal);
			t.area = 0.5f * VectorNormalize(t.normal);
			// BSP index winding can oppose the visible surface normal. Emit
			// into the surface's front hemisphere, not into the lamp housing.
			if ( DotProduct(t.normal, surfaceNormal) < 0.0f )
				VectorNegate(t.normal, t.normal);
			if ( t.area > 0.01f )
				tris.push_back(t);
		}
	}
	*numTriangles = (int)tris.size();

	// Shared CPU grouping; stable numeric material identities replace pointer text keys.
	std::map<const shader_t *, uint32_t> materialIds;
	std::vector<Rend2LightRecon::Core::Emission::Triangle> geometry;
	geometry.reserve(tris.size());
	for (const auto &t : tris)
	{
		auto added = materialIds.emplace(t.shader, (uint32_t)materialIds.size());
		geometry.push_back(t);
		geometry.back().material = added.first->second;
	}
	for (const auto &group : Rend2LightRecon::Core::Emission::Groups(geometry))
		R_BuildCandidate(tris, group, out);
}

static void R_ClearAreaCandidates( void )
{
	s_candidates.clear();
	s_candidateTriangles = 0;
	s_candidatesValid = qfalse;
}

static const std::vector<areaCandidate_t>& R_AreaLightCandidates( const world_t *world )
{
	if ( !s_candidatesValid )
	{
		R_FindAreaLightCandidates(world, s_candidates, &s_candidateTriangles);
		s_candidatesValid = qtrue;
	}
	return s_candidates;
}

static qboolean R_AutoAccepts( const areaCandidate_t *c, int mode )
{
	const mapAreaLight_t *l = &c->light;
	if ( c->animated || c->litArea < AUTO_MIN_LIT_AREA * (mode >= 2 ? 0.5f : 1.0f) ||
		l->halfWidth < AUTO_MIN_HALF_SIZE || l->halfHeight < AUTO_MIN_HALF_SIZE )
	{
		return qfalse;
	}
	if ( MAX(l->color[0], MAX(l->color[1], l->color[2])) < AUTO_MIN_RADIANCE )
		return qfalse;
	return (qboolean)(c->confidence >= (mode >= 2 ? AUTO_CONFIDENCE_WIDE : AUTO_CONFIDENCE));
}

// one lamp split in fragments of the same size: keep the first
static qboolean R_AutoDuplicate(const mapAreaLight_t *l, const std::vector<mapAreaLight_t> &lights)
{
	for (const mapAreaLight_t &o : lights)
	{
		const float d = DotProduct(o.right, l->right);
		if ( Distance(o.center, l->center) < 4.0f && d * d > 0.98f &&
			fabsf(o.halfWidth - l->halfWidth) < 2.0f && fabsf(o.halfHeight - l->halfHeight) < 2.0f )
		{
			return qtrue;
		}
	}
	return qfalse;
}

static void R_AutoAreaLights( void )
{
	// latched r_ltcAreaLights: turning it on reloads the map (vid_restart),
	// so maps loaded without it skip the scan and the texture readbacks
	const int mode = r_ltcAutoAreaLights->integer;
	if ( mode <= 0 || !r_ltcAreaLights->integer || !tr.world )
		return;

	const std::vector<areaCandidate_t>& candidates = R_AreaLightCandidates(tr.world);

	int skipped = 0;
	for ( const areaCandidate_t& c : candidates )
	{
		if ( !R_AutoAccepts(&c, mode) || R_AutoDuplicate(&c.light, s_al.lights) )
		{
			skipped++;
			continue;
		}
		s_al.lights.push_back(c.light);
		if ( r_pbrPhysical->integer )
		{
			emitterStage_t emitter;
			if ( R_ShaderEmitterStage(c.shader, &emitter) )
				ri.Printf(PRINT_DEVELOPER,
					"emissive physicalization: %s class %d %.0f nits confidence %.2f (%s), LTC linked\n",
					c.shader->name, (int)emitter.stage->emissiveClass,
					emitter.stage->emissiveLuminance, emitter.stage->emissiveConfidence,
					emitter.stage->emissiveReason ? emitter.stage->emissiveReason : "authored");
		}
	}
	ri.Printf(PRINT_ALL, "r_ltcAutoAreaLights %d: %d area lights from %d emissive surfaces (%d skipped)\n",
		mode, (int)s_al.lights.size(), (int)candidates.size(), skipped);
}

void R_ExtractAreaLights_f( void )
{
	if ( !tr.world )
	{
		ri.Printf(PRINT_ALL, "r_ltcExtractLights: no map loaded\n");
		return;
	}

	std::vector<areaCandidate_t> candidates;
	int numTriangles = 0;
	R_FindAreaLightCandidates(tr.world, candidates, &numTriangles);

	const int autoMode = Q_max(1, r_ltcAutoAreaLights->integer);
	std::string out = "{\n\t\"generator\": \"r_ltcExtractLights\",\n\t\"lights\": [\n";
	int numOut = 0, numReview = 0;
	for ( const areaCandidate_t& c : candidates )
	{
		const mapAreaLight_t *l = &c.light;
		// what r_ltcAutoAreaLights would take needs no review
		const qboolean review = (qboolean)!R_AutoAccepts(&c, autoMode);
		char entry[1400];
		Com_sprintf(entry, sizeof(entry),
			"%s\t\t{\n"
			"\t\t\t\"type\": \"rect\",\n"
			"\t\t\t\"name\": \"%s\",\n"
			"\t\t\t\"center\": [%.2f, %.2f, %.2f],\n"
			"\t\t\t\"right\": [%.4f, %.4f, %.4f],\n"
			"\t\t\t\"up\": [%.4f, %.4f, %.4f],\n"
			"\t\t\t\"halfWidth\": %.2f,\n"
			"\t\t\t\"halfHeight\": %.2f,\n"
			"\t\t\t\"color\": [%.3f, %.3f, %.3f],\n"
			"\t\t\t\"intensity\": 1.0,\n"
			"\t\t\t\"range\": %.0f,\n"
			"\t\t\t\"mode\": \"static_specular\",\n"
			"\t\t\t\"twoSided\": false,\n"
			"\t\t\t\"surfacelight\": %.1f,\n"
			"\t\t\t\"litArea\": %.1f,\n"
			"\t\t\t\"fittedToTexels\": %s,\n"
			"\t\t\t\"animated\": %s,\n"
			"\t\t\t\"confidence\": %.2f,\n"
			"\t\t\t\"review\": %s\n"
			"\t\t}",
			numOut ? ",\n" : "", c.shader->name,
			l->center[0], l->center[1], l->center[2], l->right[0], l->right[1], l->right[2],
			l->up[0], l->up[1], l->up[2], l->halfWidth, l->halfHeight,
			l->color[0], l->color[1], l->color[2], l->range, c.shader->surfaceLight, c.litArea,
			c.sampled ? "true" : "false", c.animated ? "true" : "false", c.confidence,
			review ? "true" : "false");
		out += entry;
		numOut++;
		if ( review )
			numReview++;
	}
	out += "\n\t]\n}\n";

	char fileName[MAX_QPATH];
	Com_sprintf(fileName, sizeof(fileName), "maps/%s.arealights.generated.json", tr.world->baseName);
	ri.FS_WriteFile(fileName, out.c_str(), (int)out.size());
	ri.Printf(PRINT_ALL, "%s: %d candidates (%d marked for review) from %d emissive triangles\n",
		fileName, numOut, numReview, numTriangles);
}

static dlight_t FogAreaRecord(const mapAreaLight_t &area)
{
	dlight_t light{};
	VectorCopy(area.center, light.origin);
	VectorCopy(area.right, light.areaRight);
	VectorCopy(area.up, light.areaUp);
	light.halfWidth = area.halfWidth;
	light.halfHeight = area.halfHeight;
	light.areaHalfDiagonal = sqrtf(area.halfWidth * area.halfWidth + area.halfHeight * area.halfHeight);
	light.radius = area.range + light.areaHalfDiagonal;
	const float calibration = r_pbrPhysical->integer && !area.physical ? tr.world->pbrLegacyCalibration : 1.f;
	VectorScale(area.color, area.intensity * calibration, light.color);
	light.areaFlags = area.localFlags | (area.twoSided ? AREALIGHT_TWO_SIDED : 0);
	light.areaType = area.type;
	light.physicalIntensity = area.physical;
	light.areaId = light.areaShadowSlot = light.areaDynamicShadowSlot = light.spotShadowSlot = light.cookieLayer = -1;
	light.noShadow = qtrue;
	return light;
}

void R_GatherFogMixAreaLights(const trRefdef_t *scene, std::vector<dlight_t> &lights,
	const LightScene::Snapshot *fixtureScene, std::vector<int> *fixtureSources)
{
	const auto append = [&](dlight_t light, FogInput input) {
		// Only the private records use this field to carry their input.
		light.areaId = -1 - int(input);
		lights.push_back(light);
	};
	if (s_localScene && R_FogMixGain(FogInputScene) > 0)
	{
		// Reuse the shadow assignment of the submitted surface rectangle, if present.
		std::vector<const dlight_t *> submitted(s_localScene->sources.size());
		for (int i = 0; i < scene->num_dlights; ++i)
		{
			const auto &light = scene->dlights[i];
			const auto *source = R_LocalFogSource(s_localScene, light);
			if (source)
				submitted[source - s_localScene->sources.data()] = &light;
		}
		for (const auto &entry : s_localScene->byId)
		{
			const auto &s = s_localScene->sources[entry.second];
			if (!s.channels[LightScene::Fog] || s.fogScale <= 0)
				continue;
			dlight_t light{};
			if (s.kind == "rect" || s.kind == "tube")
			{
				light = FogAreaRecord(LocalAreaSource(s, entry.second, LS_LOCAL | LS_FOG));
				const auto *original = submitted[entry.second];
				if (original && !original->noShadow)
				{
					light.noShadow = original->noShadow;
					light.areaShadowSlot = original->areaShadowSlot;
					light.areaDynamicShadowSlot = original->areaDynamicShadowSlot;
				}
			}
			else if (!LocalPointSource(s, entry.second, LS_LOCAL | LS_FOG, light))
				continue;
#ifdef REND2_SP
			if (light.spot) ApplyLocalSpotMask(entry.second, light);
#endif
			if (light.cookieLayer >= 0 && (!R_LightCookiesActive() || R_CompareOff(RC_SPOTCOOKIES)))
				continue;
			light.localFogScale = s.fogScale;
			append(light, FogInputScene);
		if (fixtureSources && fixtureScene == s_localScene.get())
			fixtureSources->push_back(int(entry.second));
		}
	}

	if (R_FogMixGain(FogInputMap) > 0 && s_al.mapName[0])
	{
		if (!s_fogMapAreasRead)
		{
			R_ReadAreaLightFile(s_fogMapAreas);
			s_fogMapAreasRead = true;
		}
		for (const auto &area : s_fogMapAreas)
			append(FogAreaRecord(area), FogInputMap);
	}
	if (R_FogMixGain(FogInputAutoLtc) > 0 && tr.world)
	{
		const int mode = Q_max(1, r_ltcAutoAreaLights->integer);
		if (mode != s_fogAutoMode)
		{
			s_fogAutoMode = mode;
			s_fogAutoAreas.clear();
			for (const auto &candidate : R_AreaLightCandidates(tr.world))
				if (R_AutoAccepts(&candidate, mode) && !R_AutoDuplicate(&candidate.light, s_fogAutoAreas))
					s_fogAutoAreas.push_back(candidate.light);
		}
		for (const auto &area : s_fogAutoAreas)
			append(FogAreaRecord(area), FogInputAutoLtc);
	}
}

#include "tr_emitterlights.inc"

#include "tr_lightfield_emitters.inc"

#include "tr_emitter_test.inc"

#include "tr_emitter_probes.inc"

#include "tr_emitter_probe_test.inc"
