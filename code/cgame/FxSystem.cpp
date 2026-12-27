/*
===========================================================================
Copyright (C) 2000 - 2013, Raven Software, Inc.
Copyright (C) 2001 - 2013, Activision, Inc.
Copyright (C) 2013 - 2015, OpenJK contributors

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

#include "common_headers.h"
#include "FxLightFilter.h"

#if !defined(FX_SCHEDULER_H_INC)
	#include "FxScheduler.h"
#endif

#include "cg_media.h"	//for cgs.model_draw for G2

extern vmCvar_t	fx_debug;
extern vmCvar_t	fx_freeze;
extern vmCvar_t fx_physicalization, fx_physicalizationDebug, fx_physicalizationStrength;
extern vmCvar_t fx_physicalizationComposite, fx_physicalizationAdaptive, fx_physicalizationEmission, fx_physicalizationSources;
static FxLightFilter::Filter fxLightFilter;
static cvar_t *removeLightsFromFx;
static cvar_t *physicalOptIn, *physicalOptOut;
static cvar_t *waterfallMist, *waterfallMistDensity, *waterfallMistRadius, *waterfallMistBalance;
static cvar_t *fxMotionBlur;
static cvar_t *fxFireForce, *fxSmokeForce;
static cvar_t *fxModernMotion, *fxModernWind, *fxModernWorld, *fxModernTrails;
static cvar_t *fxTrailBatching, *fxTrailCapability;

static bool FX_IsWaterfallMist(const char *effect)
{
	return effect && !Q_stricmp(effect, "effects/env/waterfall_mist.efx");
}

bool SFxHelper::PhysicalizationEnabled(const char* effect) const
{
	return (FX_IsWaterfallMist(effect) && waterfallMist && waterfallMist->integer) || mPhysicalPolicy.Enabled(effect);
}

void SFxHelper::WaterfallMistScales(const char* effect, float& radius, float& density) const
{
	if (!FX_IsWaterfallMist(effect) || !waterfallMist || !waterfallMist->integer) return;
	radius *= waterfallMistRadius ? waterfallMistRadius->value : 1.0f;
	density *= (waterfallMistDensity ? waterfallMistDensity->value : 1.0f) *
		(waterfallMistBalance ? waterfallMistBalance->value : 0.65f) * 3.0f;
}

void SFxHelper::AddParticleSpriteToScene(refEntity_t& sprite, const char* mediumEffect, bool usesAlpha)
{
	if (waterfallMist && waterfallMist->integer && FX_IsWaterfallMist(mediumEffect))
	{
		// Leave headroom for lit mist and spray where the additive sprites overlap.
		refEntity_t mist = sprite;
		if (usesAlpha)
			mist.shaderRGBA[3] = (byte)(mist.shaderRGBA[3] * 0.30f);
		else
			for (int c = 0; c < 3; ++c) mist.shaderRGBA[c] = (byte)(mist.shaderRGBA[c] * 0.30f);

		AddFxToScene(&mist);
		return;
	}

	AddFxToScene(&sprite);
}

bool SFxHelper::PhysicalizationDebug() const { return fx_physicalizationDebug.integer != 0; }
bool SFxHelper::PhysicalizationComposite() const { return fx_physicalizationComposite.integer == 1; }
bool SFxHelper::PhysicalizationAdaptive() const { return fx_physicalizationAdaptive.integer == 1; }
bool SFxHelper::PhysicalizationEmission() const { return fx_physicalizationEmission.integer == 1; }
bool SFxHelper::MotionBlurWanted() const { return fxMotionBlur && fxMotionBlur->integer != 0; }

void SFxHelper::PhysicalizationPrint(const char* message, ...) {
	char text[1024];
	va_list args;
	va_start(args, message);
	Q_vsnprintf(text, sizeof(text), message, args);
	va_end(args);
	gi.Printf("%s", text);
}

void FX_ModernImpulse(const vec3_t origin, const vec3_t forward, float radius, float strength, bool forcePush)
{
    if (theFxHelper.mModernWorld)
        theFxHelper.mModernPulses.Add(origin, forward, theFxHelper.mTime, radius, strength, forcePush);
}

extern void CG_ExplosionEffects( vec3_t origin, float intensity, int radius, int time );

// Trace the static world only. Actors should not shield nearby flames.
bool FxFire::Visible(const vec3_t from, const vec3_t to)
{
    trace_t trace;
    cgi_CM_BoxTrace(&trace, from, to, vec3_origin, vec3_origin, 0, MASK_SOLID);
    return trace.fraction == 1.0f && !trace.startsolid;
}

void FX_FireForce(const vec3_t origin, const vec3_t axis, float radius, float power, bool pull)
{
    if (fxSmokeForce && fxSmokeForce->integer && theFxHelper.mModernMotion)
        theFxHelper.smoke.Cast(theFxHelper.mTime, origin, axis, radius, power, pull);
    if (fxFireForce && fxFireForce->integer)
        theFxHelper.fire.Cast(theFxHelper.mTime, origin, axis, radius, power, pull);
}

void SFxHelper::Init()
{
	mTime = 0;
	mPhysicalSources.Reset();
	for (auto& scene : mPhysicalSourceScenes) scene.Begin(mPhysicalSources.Generation());
	// Lists are not VM mirrors: Cvar_Update rejects strings over 255 bytes.
	fxLightFilter = {};
	removeLightsFromFx = gi.cvar("r_removeLightsFromFx", "0", CVAR_TEMP);
	physicalOptIn = gi.cvar("fx_physicalizationOptIn", "", CVAR_ARCHIVE);
	physicalOptOut = gi.cvar("fx_physicalizationOptOut", "", CVAR_ARCHIVE);
	waterfallMist = gi.cvar("r_waterfallMist", "0", CVAR_ARCHIVE);
	waterfallMistDensity = gi.cvar("r_waterfallMistDensity", "1", CVAR_ARCHIVE);
	waterfallMistRadius = gi.cvar("r_waterfallMistRadius", "1", CVAR_ARCHIVE);
	waterfallMistBalance = gi.cvar("r_waterfallMistBalance", "0.65", CVAR_ARCHIVE);
	fxMotionBlur = gi.cvar("r_fxMotionBlur", "0", CVAR_ARCHIVE);
	fxModernMotion = gi.cvar("fx_modernMotion", "0", CVAR_ARCHIVE);
    fxSmokeForce = gi.cvar("fx_smokeForce", "1", CVAR_ARCHIVE);
    fxFireForce = gi.cvar("fx_fireForce", "1", CVAR_ARCHIVE);
    fxModernWorld = gi.cvar("fx_modernWorld", "0", CVAR_ARCHIVE);
    fxModernTrails = gi.cvar("fx_modernTrails", "0", CVAR_ARCHIVE);
    fxTrailBatching = gi.cvar("r_fxTrailBatching", "0", CVAR_ARCHIVE);
    fxTrailCapability = gi.cvar("cl_rendererFxTrail", "0", CVAR_ROM);
    fire.count = smoke.count = 0;
    mModernPulses = {};
    mModernNextWake = 0;
    mPreviewSeed = 0;
    mPreviewStep = 0;
    for (auto& curve : mPreviewCurves) curve = {};

	fxModernWind = gi.cvar("fx_modernWind", "0 0 0", CVAR_ARCHIVE);
}

//------------------------------------------------------
void SFxHelper::Print( const char *msg, ... )
{
#ifndef FINAL_BUILD

	va_list		argptr;
	char		text[1024];

	va_start( argptr, msg );
	Q_vsnprintf (text, sizeof(text), msg, argptr);
	va_end( argptr );

	gi.Printf( text );

#endif
}

//------------------------------------------------------
void SFxHelper::AdjustTime( int frameTime )
{
	static const cvar_t *nearFade = gi.cvar("r_particleCulling", "1", CVAR_ARCHIVE | CVAR_LATCH);
	static const cvar_t *renderer = gi.cvar("cl_renderer", "", 0);
    mModernWorld = fxModernWorld && fxModernWorld->integer != 0;
    mModernTrails = fxModernTrails && fxModernTrails->integer != 0;
    mModernTrailSegments = 0;
    if (mModernWorld && mTime >= mModernNextWake && cg.snap) {
        mModernNextWake = mTime + 96;
        const auto& ps = cg.snap->ps;
        if (ps.groundEntityNum != ENTITYNUM_NONE) {
            vec3_t forward = {ps.velocity[0], ps.velocity[1], 0.0f};
            const float speed = VectorNormalize(forward);
            if (speed > 80.0f)
                mModernPulses.Add(ps.origin, forward, mTime, 65.0f, std::min(180.0f, speed * 0.55f));
        }
    }
    mModernMotion = fxModernMotion && fxModernMotion->integer != 0;
    if (mModernMotion && fxModernWind->modificationCount != mModernWindRevision) {
        mModernWindRevision = fxModernWind->modificationCount;
        if (!FxModern::ReadValues(fxModernWind->string, mModernWind, 3, -1024.0f, 1024.0f))
            VectorClear(mModernWind);
    }
	mParticleNearFade = nearFade && nearFade->integer && renderer && strstr(renderer->string, "rend2");
	mPhysicalSources.Enable(fx_physicalizationSources.integer == 1);
	mPhysicalizationStrength = FxPhysical::Strength(fx_physicalizationStrength.value);
	if (physicalOptIn && physicalOptOut)
		mPhysicalPolicy.Update(fx_physicalization.integer, physicalOptIn->string, physicalOptOut->string);
    if (fx_freeze.integer == 1 && mPreviewStep > 0 && !cg_paused.integer) {
        mFrameTime = mPreviewStep;
        mFloatFrameTime = mPreviewStep * 0.001f;
        mTime += mPreviewStep;
        mPreviewStep = 0;
    }
    else if ( fx_freeze.integer || ( frameTime <= 0 ))
	{
		// Allow no time progression when we are paused.
		mFrameTime = 0;
		mFloatFrameTime = 0.0f;
	}
	else
	{
		if ( !cg_paused.integer )
		{
			if ( frameTime > 300 ) // hack for returning from paused and time bursts
			{
				frameTime = 300;
			}

			mFrameTime = frameTime;
			mFloatFrameTime = mFrameTime * 0.001f;
			mTime += mFrameTime;
		}
	}
    if (smoke.count) {
        if (mModernMotion && fxSmokeForce->integer) smoke.Advance(mTime, mFrameTime);
        else smoke.count = 0;
    }
    if (fire.count) {
        if (fxFireForce && fxFireForce->integer) fire.Advance(mTime);
        else fire.count = 0;
    }
}

//------------------------------------------------------
int SFxHelper::OpenFile( const char *file, fileHandle_t *fh, int mode )
{
//	char path[256];

//	sprintf( path, "%s/%s", FX_FILE_PATH, file );
	return cgi_FS_FOpenFile( file, fh, FS_READ );
}

//------------------------------------------------------
int SFxHelper::ReadFile( void *data, int len, fileHandle_t fh )
{
	return cgi_FS_Read( data, len, fh );
}

//------------------------------------------------------
void SFxHelper::CloseFile( fileHandle_t fh )
{
	cgi_FS_FCloseFile( fh );
}

//------------------------------------------------------
void SFxHelper::PlaySound( const vec3_t org, int entityNum, int entchannel, int sfxHandle )
{
	cgi_S_StartSound( org, entityNum, entchannel, sfxHandle );
}

//------------------------------------------------------
void SFxHelper::PlayLocalSound( int sfxHandle, int channelNum )
{
	cgi_S_StartLocalSound(sfxHandle, channelNum);
}

//------------------------------------------------------
void SFxHelper::Trace( trace_t *tr, vec3_t start, vec3_t min, vec3_t max,
						vec3_t end, int skipEntNum, int flags )
{
	CG_Trace( tr, start, min, max, end, skipEntNum, flags );
}

void SFxHelper::G2Trace( trace_t *tr, vec3_t start, vec3_t min, vec3_t max,
						vec3_t end, int skipEntNum, int flags )
{
	//CG_Trace( tr, start, min, max, end, skipEntNum, flags, G2_COLLIDE );
	gi.trace(tr, start, NULL, NULL, end, skipEntNum, flags, G2_COLLIDE, 0);
}

//------------------------------------------------------
void SFxHelper::AddFxToScene( refEntity_t *ent )
{
	cgi_R_AddRefEntityToScene( ent );
}

//------------------------------------------------------
int SFxHelper::RegisterShader( const gsl::cstring_span& shader )
{
	// TODO: it would be nice to change the ABI here to allow for passing of string views
	return cgi_R_RegisterShader( std::string( shader.begin(), shader.end() ).c_str() );
}

//------------------------------------------------------
int SFxHelper::RegisterSound( const gsl::cstring_span& sound )
{
	// TODO: it would be nice to change the ABI here to allow for passing of string views
	return cgi_S_RegisterSound( std::string( sound.begin(), sound.end() ).c_str() );
}

//------------------------------------------------------
int SFxHelper::RegisterModel( const gsl::cstring_span& model )
{
	return cgi_R_RegisterModel( std::string( model.begin(), model.end() ).c_str() );
}

//------------------------------------------------------
bool SFxHelper::SkipWorldDiffuse(const char *owner) const
{
	if (cl_rendererSpotLights.integer < 3 || !removeLightsFromFx) return false;
	fxLightFilter.Update(removeLightsFromFx->string, removeLightsFromFx->modificationCount);
	return fxLightFilter.Matches(owner);
}

void SFxHelper::AddLightToScene( vec3_t org, float radius, float red, float green, float blue, bool skipWorldDiffuse )
{
	if (skipWorldDiffuse || cl_rendererSpotLights.integer >= 3)
	{
		const vec3_t rgb = {red, green, blue};
		AddSpotLightToScene(org, vec3_origin, radius, rgb, 0, 0,
			SPOTLIGHT_FX_POINT | (skipWorldDiffuse ? SPOTLIGHT_SKIP_WORLD_DIFFUSE : 0));
		return;
	}
	cgi_R_AddLightToScene( org, radius, red, green, blue );
}

//------------------------------------------------------
int SFxHelper::RegisterLightCookie( const char *name )
{
	// cl_rendererSpotLights 2: the engine has CG_R_REGISTERLIGHTCOOKIE
	if ( cl_rendererSpotLights.integer >= 2 )
	{
		return cgi_R_RegisterLightCookie( name );
	}
	return 0;
}

//------------------------------------------------------
void SFxHelper::AddSpotLightToScene( const vec3_t org, const vec3_t dir, float radius, const vec3_t rgb,
	float innerAngle, float outerAngle, int flags, int cookie, const vec3_t up )
{
	// set by the engine when its renderer has spot lights: older engines lack
	// the trap
	if ( cl_rendererSpotLights.integer )
	{
		refSpotLight_t light = {};
		VectorCopy( org, light.origin );
		VectorCopy( dir, light.dir );
		light.radius = radius;
		VectorCopy( rgb, light.color );
		light.innerAngle = innerAngle;
		light.outerAngle = outerAngle;
		light.flags = flags | SPOTLIGHT_FX_SOURCE;
		light.cookie = cookie;
		if ( up )
			VectorCopy( up, light.up );
		cgi_R_AddSpotLight( &light );
		return;
	}
	cgi_R_AddLightToScene( org, radius, rgb[0], rgb[1], rgb[2] );
}

//------------------------------------------------------
void SFxHelper::AddVolumetricParticle( const refVolParticle_t *particle )
{
	// the renderer cvar, mirrored: older engines lack the trap
	if ( r_volumetricParticles.integer )
	{
		cgi_R_AddVolumetricParticle( particle );
	}
}

//------------------------------------------------------
bool SFxHelper::AddTrailToScene(int shader, const polyVert_t* edges, int numPoints)
{
    return numPoints > 2 && fxTrailBatching && fxTrailBatching->integer && fxTrailCapability->integer && cgi_R_AddFxTrail(shader, edges, numPoints);
}

void SFxHelper::AddPolyToScene( int shader, int count, polyVert_t *verts )
{
	cgi_R_AddPolyToScene( shader, count, verts );
}

//------------------------------------------------------
void SFxHelper::CameraShake( vec3_t origin, float intensity, int radius, int time )
{
	CG_ExplosionEffects( origin, intensity, radius, time );
}

//------------------------------------------------------
extern bool gEffectsInPortal;

bool SFxHelper::CanAddFxLayer( void )
{
	return !gEffectsInPortal && cl_rendererFxLayers.integer;
}

void SFxHelper::AddFxLayer( const refFxLayer_t &layer )
{
	if ( CanAddFxLayer() )
		cgi_R_AddFxLayer( &layer );
}

void SFxHelper::AddFillLight( const vec3_t origin, float radius, const vec3_t color, bool shadows, bool skipWorldDiffuse, int runner )
{
	refFxLayer_t layer = {};
	layer.age = runner;
	layer.type = FX_LAYER_FILL_LIGHT;
	VectorCopy( origin, layer.origin );
	VectorCopy( color, layer.color );
	layer.radius = radius;
	if (skipWorldDiffuse) layer.count = FX_FILL_SKIP_WORLD_DIFFUSE;
	layer.shadows = shadows ? qtrue : qfalse;
	AddFxLayer( layer );
}

//------------------------------------------------------
void SFxHelper::AddLensWaterEvent( const vec3_t origin, int type, float strength, float radius, int lifeMs )
{
	CG_LensWaterEvent( type, origin, radius > 0.0f ? LENSWATER_F_ORIGIN : 0, radius,
		strength > 0.0f ? strength : 1.0f, lifeMs * 0.001f );
}

//------------------------------------------------------
int SFxHelper::GetOriginAxisFromBolt(const centity_t &cent, int modelNum, int boltNum, vec3_t /*out*/origin, vec3_t /*out*/axis[3])
{
	if ((cg.time-cent.snapShotTime) > 200)
	{ //you were added more than 200ms ago, so I say you are no longer valid/in our snapshot.
		return 0;
	}

	int doesBoltExist;
	mdxaBone_t 	boltMatrix;
	vec3_t	G2Angles = {cent.lerpAngles[0] , cent.lerpAngles[1], cent.lerpAngles[2]};
	if ( cent.currentState.eType == ET_PLAYER )
	{//players use cent.renderAngles
		VectorCopy( cent.renderAngles, G2Angles );

		if ( cent.gent //has a game entity
			&& cent.gent->s.m_iVehicleNum != 0 //in a vehicle
			&& cent.gent->m_pVehicle //have a valid vehicle pointer
			&& cent.gent->m_pVehicle->m_pVehicleInfo->type != VH_FIGHTER //it's not a fighter
			&& cent.gent->m_pVehicle->m_pVehicleInfo->type != VH_SPEEDER //not a speeder
			)
		{
			G2Angles[PITCH]=0;
			G2Angles[ROLL] =0;
		}
	}

	// go away and get me the bolt position for this frame please
	doesBoltExist = gi.G2API_GetBoltMatrix(cent.gent->ghoul2, modelNum,
		boltNum, &boltMatrix, G2Angles,
		cent.lerpOrigin, cg.time, cgs.model_draw,
		cent.currentState.modelScale);
	// set up the axis and origin we need for the actual effect spawning
	origin[0] = boltMatrix.matrix[0][3];
	origin[1] = boltMatrix.matrix[1][3];
	origin[2] = boltMatrix.matrix[2][3];

	axis[1][0] = boltMatrix.matrix[0][0];
	axis[1][1] = boltMatrix.matrix[1][0];
	axis[1][2] = boltMatrix.matrix[2][0];

	axis[0][0] = boltMatrix.matrix[0][1];
	axis[0][1] = boltMatrix.matrix[1][1];
	axis[0][2] = boltMatrix.matrix[2][1];

	axis[2][0] = boltMatrix.matrix[0][2];
	axis[2][1] = boltMatrix.matrix[1][2];
	axis[2][2] = boltMatrix.matrix[2][2];
	return doesBoltExist;
}

#include "fx/FxPhysicalizationSourcesReport.h"
