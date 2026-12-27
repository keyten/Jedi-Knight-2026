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

#if !defined(CG_LOCAL_H_INC)
	#include "cg_local.h"
#endif

#ifndef FX_SYSTEM_H_INC
#define FX_SYSTEM_H_INC

#include "qcommon/safe/gsl.h"
#include "../../shared/fx/FxModern.h"
#include "fx/FxPhysicalization.h"
#include "fx/FxPhysicalizationSources.h"


#define irand	Q_irand
#define flrand	Q_flrand

extern vmCvar_t	fx_debug;
extern vmCvar_t	fx_freeze;

extern void	CG_CalcEntityLerpPositions( centity_t * );

struct SFxHelper
{
	int		mTime;
	int		mFrameTime;
	float	mFloatFrameTime;
    FxFire::Field fire, smoke;
    FxModern::PulseField mModernPulses;
    uint32_t mPreviewSeed = 0;
    int mPreviewStep = 0;
    enum PreviewChannel { PreviewSize, PreviewAlpha, PreviewIntensity, PreviewCount };
    FxModern::Curve mPreviewCurves[PreviewCount];
    bool mModernWorld = false, mModernTrails = false;
    int mModernTrailSegments = 0;
    int mModernNextWake = 0;
	bool mModernMotion = false;
	vec3_t mModernWind = {};
	int mModernWindRevision = -1;
	bool mParticleNearFade = false;

	void	Init();
	void	AdjustTime( int time );
	FxPhysical::Policy mPhysicalPolicy;
	FxPhysical::SourceTracker mPhysicalSources;
	FxPhysical::SourceLedger mPhysicalSourceScenes[2];
	FxPhysical::SourceLedger* mPhysicalSourceFrame = nullptr;
	void ReportPhysicalSources();
	float mPhysicalizationStrength = 1.0f;
	bool PhysicalizationEnabled(const char* effect) const;
	void WaterfallMistScales(const char* effect, float& radius, float& density) const;
	void AddParticleSpriteToScene(refEntity_t& sprite, const char* mediumEffect, bool usesAlpha);
	bool PhysicalizationDebug() const;
	bool PhysicalizationComposite() const;
	bool PhysicalizationAdaptive() const;
	bool PhysicalizationEmission() const;
	bool MotionBlurWanted() const;	// r_fxMotionBlur (rend2): sprites send last frame's position
	void PhysicalizationPrint(const char* message, ...);

	// These functions are wrapped and used by the fx system in case it makes things a bit more portable
	void	Print( const char *msg, ... );

	// File handling
	int		OpenFile( const char *path, fileHandle_t *fh, int mode );
	int		ReadFile( void *data, int len, fileHandle_t fh );
	void	CloseFile( fileHandle_t fh );

	// Sound
	void	PlaySound( const vec3_t origin, int entityNum, int entchannel, sfxHandle_t sfx );
	void	PlayLocalSound( sfxHandle_t sfx, int channelNum );
	int		RegisterSound( const gsl::cstring_span& sound );

	//G2
	int		GetOriginAxisFromBolt(const centity_t &cent, int modelNum, int boltNum, vec3_t /*out*/origin, vec3_t /*out*/*axis);

	// Physics/collision
	void	Trace( trace_t *tr, vec3_t start, vec3_t min, vec3_t max, vec3_t end, int skipEntNum, int flags );
	void	G2Trace( trace_t *tr, vec3_t start, vec3_t min, vec3_t max, vec3_t end, int skipEntNum, int flags );

	void	AddFxToScene( refEntity_t *ent );
	bool SkipWorldDiffuse(const char *owner) const;
	void	AddLightToScene( vec3_t org, float radius, float red, float green, float blue, bool skipWorldDiffuse );
	// rend2 spot light (optional engine / renderer extension); the point light
	// of AddLightToScene without it
	int		RegisterLightCookie( const char *name );	// 0 = unavailable
	void	AddSpotLightToScene( const vec3_t org, const vec3_t dir, float radius, const vec3_t rgb,
				float innerAngle, float outerAngle, int flags, int cookie = 0, const vec3_t up = NULL );
	// participating medium of an FX particle (rend2 volumetric FX particles,
	// engine + renderer extension); nothing unless r_volumetricParticles is set
	void	AddVolumetricParticle( const refVolParticle_t *particle );

	int		RegisterShader( const gsl::cstring_span& shader );
	int		RegisterModel( const gsl::cstring_span& model );

	bool AddTrailToScene(int shader, const polyVert_t* edges, int numPoints);
	void	AddPolyToScene( int shader, int count, polyVert_t *verts );

	void	CameraShake( vec3_t origin, float intensity, int radius, int time );
	// water onto the camera lens (rend2 lens water, engine + renderer
	// extension): nothing without it
	void	AddLensWaterEvent( const vec3_t origin, int type, float strength, float radius, int lifeMs );
	bool	mLiveFxGrid = false;
	int		mLiveFxSerial = 0;
	bool	CanAddFxLayer( void );
	void	AddFxLayer( const refFxLayer_t &layer );
	void	AddFillLight( const vec3_t origin, float radius, const vec3_t color, bool shadows, bool skipWorldDiffuse, int runner );
};

extern SFxHelper	theFxHelper;

#endif // FX_SYSTEM_H_INC
