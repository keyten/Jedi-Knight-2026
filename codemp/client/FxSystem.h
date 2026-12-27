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

#pragma once

#include "client/cl_cgameapi.h"
#include "../../shared/fx/FxModern.h"
#include "ghoul2/G2.h"
#include "fx/FxPhysicalization.h"
#include "fx/FxPhysicalizationSources.h"

extern cvar_t	*fx_debug;

#ifdef _DEBUG
extern cvar_t	*fx_freeze;
#endif

extern cvar_t	*fx_countScale;
extern cvar_t	*fx_nearCull;

class SFxHelper
{
public:
	int		mTime;
	int		mOldTime;
	int		mFrameTime;
	bool	mTimeFrozen;
	float	mRealTime;
    FxFire::Field fire, smoke;
    FxModern::PulseField mModernPulses;
    bool mModernWorld = false, mModernTrails = false;
    int mModernTrailSegments = 0;
    int mModernNextWake = 0, mModernPushEnd = 0;
	bool mModernMotion = false;
	vec3_t mModernWind = {};
	int mModernWindRevision = -1;
	bool mParticleNearFade = false;
	refdef_t*	refdef;
#ifdef _DEBUG
	int		mMainRefs;
	int		mMiniRefs;
#endif

public:
	SFxHelper();

	inline	int	GetTime(void) { return mTime; }
	inline	int	GetFrameTime(void) { return mFrameTime; }

	void	ReInit(refdef_t* pRefdef);
	void	AdjustTime( int time );
	FxPhysical::Policy mPhysicalPolicy;
	FxPhysical::SourceTracker mPhysicalSources;
	FxPhysical::SourceLedger mPhysicalSourceScenes[2];
	FxPhysical::SourceLedger* mPhysicalSourceFrame = nullptr;
	void ReportPhysicalSources();
	float mPhysicalizationStrength = 1.0f;
	bool PhysicalizationEnabled(const char* effect) const;
	void WaterfallMistScales(const char* effect, float& radius, float& density) const;
	void AddParticleSpriteToScene(miniRefEntity_t& sprite, const char* mediumEffect, bool usesAlpha);
	bool PhysicalizationDebug() const;
	bool PhysicalizationComposite() const;
	bool PhysicalizationAdaptive() const;
	bool PhysicalizationEmission() const;
	bool MotionBlurWanted() const;	// r_fxMotionBlur (rend2): sprites send last frame's position
	void PhysicalizationPrint(const char* message, ...);

	// These functions are wrapped and used by the fx system in case it makes things a bit more portable
	void	Print( const char *msg, ... );

	// File handling
	inline	int		OpenFile( const char *path, fileHandle_t *fh, int mode )
	{
		return FS_FOpenFileByMode( path, fh, FS_READ );
	}
	inline	int		ReadFile( void *data, int len, fileHandle_t fh )
	{
		FS_Read( data, len, fh );
		return 1;
	}
	inline	void	CloseFile( fileHandle_t fh )
	{
		FS_FCloseFile( fh );
	}

	// Sound
	inline	void	PlaySound( vec3_t origin, int entityNum, int entchannel, sfxHandle_t sfxHandle, int volume, int radius )
	{
		//S_StartSound( origin, ENTITYNUM_NONE, CHAN_AUTO, sfxHandle, volume, radius );
		S_StartSound( origin, ENTITYNUM_NONE, CHAN_AUTO, sfxHandle );
	}
	inline	void	PlayLocalSound(sfxHandle_t sfxHandle, int entchannel)
	{
		//S_StartSound( origin, ENTITYNUM_NONE, CHAN_AUTO, sfxHandle, volume, radius );
		S_StartLocalSound(sfxHandle, entchannel);
	}
	inline	int		RegisterSound( const char *sound )
	{
		return S_RegisterSound( sound );
	}

	// Physics/collision
	inline	void	Trace( trace_t &tr, vec3_t start, vec3_t min, vec3_t max, vec3_t end, int skipEntNum, int flags )
	{
		TCGTrace		*td = (TCGTrace *)cl.mSharedMemory;

		if ( !min )
		{
			min = vec3_origin;
		}

		if ( !max )
		{
			max = vec3_origin;
		}

		memset(td, 0, sizeof(*td));
		VectorCopy(start, td->mStart);
		VectorCopy(min, td->mMins);
		VectorCopy(max, td->mMaxs);
		VectorCopy(end, td->mEnd);
		td->mSkipNumber = skipEntNum;
		td->mMask = flags;

		CGVM_Trace();

		tr = td->mResult;
	}

	inline	void	G2Trace( trace_t &tr, vec3_t start, vec3_t min, vec3_t max, vec3_t end, int skipEntNum, int flags )
	{
		TCGTrace		*td = (TCGTrace *)cl.mSharedMemory;

		if ( !min )
		{
			min = vec3_origin;
		}

		if ( !max )
		{
			max = vec3_origin;
		}

		memset(td, 0, sizeof(*td));
		VectorCopy(start, td->mStart);
		VectorCopy(min, td->mMins);
		VectorCopy(max, td->mMaxs);
		VectorCopy(end, td->mEnd);
		td->mSkipNumber = skipEntNum;
		td->mMask = flags;

		CGVM_G2Trace();

		tr = td->mResult;
	}

	inline	void	AddGhoul2Decal(int shader, vec3_t start, vec3_t dir, float size)
	{
		TCGG2Mark		*td = (TCGG2Mark *)cl.mSharedMemory;

		td->size = size;
		td->shader = shader;
		VectorCopy(start, td->start);
		VectorCopy(dir, td->dir);

		CGVM_G2Mark();
	}

	inline	void	AddFxToScene( refEntity_t *ent )
	{
#ifdef _DEBUG
		mMainRefs++;

		assert(!ent || ent->renderfx >= 0);
#endif
		re->AddRefEntityToScene( ent );
	}
	inline	void	AddFxToScene( miniRefEntity_t *ent )
	{
#ifdef _DEBUG
		mMiniRefs++;

		assert(!ent || ent->renderfx >= 0);
#endif
		re->AddMiniRefEntityToScene( ent );
	}
	// participating medium of an FX particle (rend2 volumetric FX particles,
	// optional renderer extension); nothing with other renderers
	void	AddVolumetricParticle( const refVolParticle_t *particle );

	inline	void	AddLightToScene( vec3_t org, float radius, float red, float green, float blue )
	{
		re->AddLightToScene(	org, radius, red, green, blue );
	}
	// rend2 spot light (optional renderer extension); the point light of
	// AddLightToScene with other renderers
	int		RegisterLightCookie( const char *name );	// 0 = unavailable
	void	AddSpotLightToScene( const vec3_t org, const vec3_t dir, float radius, const vec3_t rgb,
				float innerAngle, float outerAngle, int flags, int cookie = 0, const vec3_t up = NULL );

	inline	int		RegisterShader( const char *shader )
	{
		return re->RegisterShader( shader );
	}
	inline	int		RegisterModel( const char *model )
	{
		return re->RegisterModel( model );
	}

	bool AddTrailToScene(int shader, const polyVert_t* edges, int numPoints);
	inline	void	AddPolyToScene( int shader, int count, polyVert_t *verts )
	{
		re->AddPolyToScene( shader, count, verts, 1 );
	}

	inline void AddDecalToScene ( qhandle_t shader, const vec3_t origin, const vec3_t dir, float orientation, float r, float g, float b, float a, qboolean alphaFade, float radius, qboolean temporary )
	{
		re->AddDecalToScene ( shader, origin, dir, orientation, r, g, b, a, alphaFade, radius, temporary );
	}

	void	CameraShake( vec3_t origin, float intensity, int radius, int time );
	// water onto the camera lens (rend2 lens water renderer extension):
	// nothing without it
	void	AddLensWaterEvent( const vec3_t origin, int type, float strength, float radius, int lifeMs );
	bool	CanAddFxLayer( void );
	void	AddFxLayer( const refFxLayer_t &layer );
	void	AddFillLight( const vec3_t origin, float radius, const vec3_t color, bool shadows );
	qboolean GetOriginAxisFromBolt(CGhoul2Info_v *pGhoul2, int mEntNum, int modelNum, int boltNum, vec3_t /*out*/origin, vec3_t /*out*/axis[3]);
};

extern SFxHelper	theFxHelper;
