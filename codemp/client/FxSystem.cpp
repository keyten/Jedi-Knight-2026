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

#include "client.h"
#include "cl_cgameapi.h"
#include "FxScheduler.h"
#include "qcommon/cm_public.h"
#include "ghoul2/G2.h"

void SFxHelper::AddVolumetricParticle( const refVolParticle_t *particle )
{
	if ( reVolParticles && reVolParticles->AddVolumetricParticleToScene )
	{
		reVolParticles->AddVolumetricParticleToScene( particle );
	}
}

int SFxHelper::RegisterLightCookie( const char *name )
{
	if ( reSpotLights && reSpotLights->RegisterLightCookie )
	{
		return reSpotLights->RegisterLightCookie( name );
	}
	return 0;
}

void SFxHelper::AddSpotLightToScene( const vec3_t org, const vec3_t dir, float radius, const vec3_t rgb,
	float innerAngle, float outerAngle, int flags, int cookie, const vec3_t up )
{
	if ( reSpotLights && reSpotLights->AddSpotLightToScene )
	{
		refSpotLight_t light = {};
		VectorCopy( org, light.origin );
		VectorCopy( dir, light.dir );
		light.radius = radius;
		VectorCopy( rgb, light.color );
		light.innerAngle = innerAngle;
		light.outerAngle = outerAngle;
		light.flags = flags;
		light.cookie = cookie;
		if ( up )
			VectorCopy( up, light.up );
		reSpotLights->AddSpotLightToScene( &light );
		return;
	}
	re->AddLightToScene( org, radius, rgb[0], rgb[1], rgb[2] );
}

cvar_t	*fx_debug;
#ifdef _DEBUG
cvar_t	*fx_freeze;
#endif
cvar_t	*fx_countScale;
cvar_t	*fx_nearCull;
static cvar_t *fx_physicalization, *fx_physicalizationOptIn, *fx_physicalizationOptOut, *fx_physicalizationDebug;
static cvar_t *fx_physicalizationStrength;
static cvar_t *fx_physicalizationComposite, *fx_physicalizationAdaptive, *fx_physicalizationEmission, *fx_physicalizationSources;
static cvar_t *waterfallMist, *waterfallMistDensity, *waterfallMistRadius, *waterfallMistBalance;
static cvar_t *fxMotionBlur;
static cvar_t *fxFireForce, *fxSmokeForce;
static cvar_t *fxModernMotion, *fxModernWind, *fxModernWorld, *fxModernTrails;
static cvar_t *fxTrailBatching;

bool SFxHelper::AddTrailToScene(int shader, const polyVert_t* edges, int numPoints)
{
    return numPoints > 2 && fxTrailBatching && fxTrailBatching->integer && reFxTrail && reFxTrail->AddTrail(shader, edges, numPoints);
}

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

void SFxHelper::AddParticleSpriteToScene(miniRefEntity_t& sprite, const char* mediumEffect, bool usesAlpha)
{
	if (waterfallMist && waterfallMist->integer && FX_IsWaterfallMist(mediumEffect))
	{
		// Leave headroom for lit mist and spray where the additive sprites overlap.
		miniRefEntity_t mist = sprite;
		if (usesAlpha)
			mist.shaderRGBA[3] = (byte)(mist.shaderRGBA[3] * 0.30f);
		else
			for (int c = 0; c < 3; ++c) mist.shaderRGBA[c] = (byte)(mist.shaderRGBA[c] * 0.30f);

		AddFxToScene(&mist);
		return;
	}

	AddFxToScene(&sprite);
}

bool SFxHelper::PhysicalizationDebug() const { return fx_physicalizationDebug && fx_physicalizationDebug->integer != 0; }
bool SFxHelper::PhysicalizationComposite() const { return fx_physicalizationComposite && fx_physicalizationComposite->integer == 1; }
bool SFxHelper::PhysicalizationAdaptive() const { return fx_physicalizationAdaptive && fx_physicalizationAdaptive->integer == 1; }
bool SFxHelper::PhysicalizationEmission() const { return fx_physicalizationEmission && fx_physicalizationEmission->integer == 1; }
bool SFxHelper::MotionBlurWanted() const { return fxMotionBlur && fxMotionBlur->integer != 0; }

void SFxHelper::PhysicalizationPrint(const char* message, ...) {
	char text[1024];
	va_list args;
	va_start(args, message);
	Q_vsnprintf(text, sizeof(text), message, args);
	va_end(args);
	Com_Printf("%s", text);
}

#define DEFAULT_EXPLOSION_RADIUS	512

// Trace the static world only. Actors should not shield nearby flames.
bool FxFire::Visible(const vec3_t from, const vec3_t to)
{
    trace_t trace;
    CM_BoxTrace(&trace, from, to, vec3_origin, vec3_origin, 0, MASK_SOLID, qfalse);
    return trace.fraction == 1.0f && !trace.startsolid;
}

void FX_FireForce(const vec3_t origin, const vec3_t axis, float radius, float power, bool pull)
{
    if (fxSmokeForce && fxSmokeForce->integer && theFxHelper.mModernMotion)
        theFxHelper.smoke.Cast(theFxHelper.mTime, origin, axis, radius, power, pull);
    if (fxFireForce && fxFireForce->integer)
        theFxHelper.fire.Cast(theFxHelper.mTime, origin, axis, radius, power, pull);
}

SFxHelper::SFxHelper() :
	mTime(0),
	mOldTime(0),
	mFrameTime(0),
	mTimeFrozen(false),
	refdef(0)
{
}

void SFxHelper::ReInit(refdef_t* pRefdef)
{
	fx_physicalization = Cvar_Get("fx_physicalization", "0", CVAR_ARCHIVE);
	fx_physicalizationOptIn = Cvar_Get("fx_physicalizationOptIn", "", CVAR_ARCHIVE);
	fx_physicalizationOptOut = Cvar_Get("fx_physicalizationOptOut", "", CVAR_ARCHIVE);
	fx_physicalizationDebug = Cvar_Get("fx_physicalizationDebug", "0", 0);
	fx_physicalizationStrength = Cvar_Get("fx_physicalizationStrength", "1", CVAR_ARCHIVE);
	fx_physicalizationComposite = Cvar_Get("fx_physicalizationComposite", "0", CVAR_ARCHIVE);
	fx_physicalizationAdaptive = Cvar_Get("fx_physicalizationAdaptive", "0", CVAR_ARCHIVE);
	fx_physicalizationEmission = Cvar_Get("fx_physicalizationEmission", "0", CVAR_ARCHIVE);
	fx_physicalizationSources = Cvar_Get("fx_physicalizationSources", "0", CVAR_ARCHIVE);
	waterfallMist = Cvar_Get("r_waterfallMist", "0", CVAR_ARCHIVE);
	waterfallMistDensity = Cvar_Get("r_waterfallMistDensity", "1", CVAR_ARCHIVE);
	waterfallMistRadius = Cvar_Get("r_waterfallMistRadius", "1", CVAR_ARCHIVE);
	waterfallMistBalance = Cvar_Get("r_waterfallMistBalance", "0.65", CVAR_ARCHIVE);
	fxMotionBlur = Cvar_Get("r_fxMotionBlur", "0", CVAR_ARCHIVE);
	fxModernMotion = Cvar_Get("fx_modernMotion", "0", CVAR_ARCHIVE);
    fxSmokeForce = Cvar_Get("fx_smokeForce", "1", CVAR_ARCHIVE);
    fxFireForce = Cvar_Get("fx_fireForce", "1", CVAR_ARCHIVE);
    fxModernWorld = Cvar_Get("fx_modernWorld", "0", CVAR_ARCHIVE);
    fxModernTrails = Cvar_Get("fx_modernTrails", "0", CVAR_ARCHIVE);
    fxTrailBatching = Cvar_Get("r_fxTrailBatching", "0", CVAR_ARCHIVE);
    fire.count = smoke.count = 0;
    mModernPulses = {};
    mModernNextWake = 0;
    mModernPushEnd = 0;

	fxModernWind = Cvar_Get("fx_modernWind", "0 0 0", CVAR_ARCHIVE);
	mPhysicalSources.Reset();
	for (auto& scene : mPhysicalSourceScenes) scene.Begin(mPhysicalSources.Generation());
	mTime = 0;
	mOldTime = 0;
	mFrameTime = 0;
	mTimeFrozen = false;
	refdef = pRefdef;
}

//------------------------------------------------------
void SFxHelper::Print( const char *msg, ... )
{
	va_list		argptr;
	char		text[1024];

	va_start( argptr, msg );
	Q_vsnprintf(text, sizeof(text), msg, argptr);
	va_end( argptr );

	Com_DPrintf( text );
}

//------------------------------------------------------
void SFxHelper::AdjustTime( int frametime )
{
    mModernWorld = fxModernWorld && fxModernWorld->integer != 0;
    mModernTrails = fxModernTrails && fxModernTrails->integer != 0;
    mModernTrailSegments = 0;
    if (mModernWorld && cl.snap.valid) {
        const auto& ps = cl.snap.ps;
        if (ps.forceHandExtend == HANDEXTEND_FORCEPUSH && ps.forceHandExtendTime != mModernPushEnd) {
            mModernPushEnd = ps.forceHandExtendTime;
            // The pose also covers reactions. Check the local push input.
            if (cl.cmdNumber > 0 && (cl.cmds[cl.cmdNumber % CMD_BACKUP].buttons & BUTTON_FORCEPOWER) &&
                ps.fd.forcePowerSelected == FP_PUSH) {
                vec3_t direction;
                AngleVectors(ps.viewangles, direction, nullptr, nullptr);
                mModernPulses.Add(ps.origin, direction, mTime, 384.0f, 620.0f, true);
            }
        }
    }
    if (mModernWorld && mTime >= mModernNextWake && cl.snap.valid) {
        mModernNextWake = mTime + 96;
        const auto& ps = cl.snap.ps;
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
	mParticleNearFade = Cvar_VariableIntegerValue("r_particleCulling") != 0 &&
		strstr(Cvar_VariableString("cl_renderer"), "rend2") != nullptr;
	mPhysicalSources.Enable(fx_physicalizationSources && fx_physicalizationSources->integer == 1);
	if (frametime > 0 && frametime < mTime) mPhysicalSources.Reset();
	if (fx_physicalizationStrength)
		mPhysicalizationStrength = FxPhysical::Strength(fx_physicalizationStrength->value);
	if (fx_physicalization)
		mPhysicalPolicy.Update(fx_physicalization->integer, fx_physicalizationOptIn->string, fx_physicalizationOptOut->string);
#ifdef _DEBUG
	if ( fx_freeze->integer || ( frametime <= 0 ))
#else
	if ( frametime <= 0 )
#endif
	{
		// Allow no time progression when we are paused.
		mFrameTime = 0;
		mRealTime = 0.0f;
	}
	else
	{
		mOldTime = mTime;
		mTime = frametime;
		mFrameTime = mTime - mOldTime;

		mRealTime = mFrameTime * 0.001f;


/*		mFrameTime = frametime;
		mTime += mFrameTime;
		mRealTime = mFrameTime * 0.001f;*/

//		mHalfRealTimeSq = mRealTime * mRealTime * 0.5f;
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
extern bool gEffectsInPortal;

bool SFxHelper::CanAddFxLayer( void )
{
	return !gEffectsInPortal && reFxLayers && reFxLayers->AddFxLayer;
}

void SFxHelper::AddFxLayer( const refFxLayer_t &layer )
{
	if ( CanAddFxLayer() )
		reFxLayers->AddFxLayer( &layer );
}

void SFxHelper::AddFillLight( const vec3_t origin, float radius, const vec3_t color, bool shadows )
{
	refFxLayer_t layer = {};
	layer.type = FX_LAYER_FILL_LIGHT;
	VectorCopy( origin, layer.origin );
	VectorCopy( color, layer.color );
	layer.radius = radius;
	layer.shadows = shadows ? qtrue : qfalse;
	AddFxLayer( layer );
}

//------------------------------------------------------
void SFxHelper::AddLensWaterEvent( const vec3_t origin, int type, float strength, float radius, int lifeMs )
{
	if ( !reLensWater || !reLensWater->AddLensWaterEvent )
		return;
	refLensWaterEvent_t event = {};
	event.type = type;
	if ( radius > 0.0f )
	{
		event.flags = LENSWATER_F_ORIGIN;
		VectorCopy( origin, event.origin );
		event.radius = radius;
	}
	event.strength = strength > 0.0f ? strength : 1.0f;
	event.duration = lifeMs * 0.001f;
	reLensWater->AddLensWaterEvent( &event );
}

void SFxHelper::CameraShake( vec3_t origin, float intensity, int radius, int time )
{
	TCGCameraShake	*data = (TCGCameraShake *)cl.mSharedMemory;

	VectorCopy(origin, data->mOrigin);
	data->mIntensity = intensity;
	data->mRadius = radius;
	data->mTime = time;

	CGVM_CameraShake();
}

//------------------------------------------------------
qboolean SFxHelper::GetOriginAxisFromBolt(CGhoul2Info_v *pGhoul2, int mEntNum, int modelNum, int boltNum, vec3_t /*out*/origin, vec3_t /*out*/axis[3])
{
	qboolean doesBoltExist;
	mdxaBone_t 		boltMatrix;
	TCGGetBoltData	*data = (TCGGetBoltData*)cl.mSharedMemory;
	data->mEntityNum = mEntNum;
	CGVM_GetLerpData();//this func will zero out pitch and roll for players, and ridable vehicles

	//Fixme: optimize these VM calls away by storing

	// go away and get me the bolt position for this frame please
	doesBoltExist = re->G2API_GetBoltMatrix(*pGhoul2, modelNum, boltNum,
		&boltMatrix, data->mAngles, data->mOrigin, theFxHelper.mOldTime, 0, data->mScale);

	if (doesBoltExist)
	{	// set up the axis and origin we need for the actual effect spawning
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
	}
	return doesBoltExist;
}

#include "fx/FxPhysicalizationSourcesReport.h"
