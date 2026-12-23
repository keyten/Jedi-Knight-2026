/*
===========================================================================
Copyright (C) 1999 - 2005, Id Software, Inc.
Copyright (C) 2000 - 2013, Raven Software, Inc.
Copyright (C) 2001 - 2013, Activision, Inc.
Copyright (C) 2005 - 2015, ioquake3 contributors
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

#ifndef __TR_TYPES_H
#define __TR_TYPES_H

#include "../game/ghoul2_shared.h"

#define	MAX_DLIGHTS		32			// can't be increased, because bit flags are used on surfaces
#define	REFENTITYNUM_BITS	11		// can't be increased without changing drawsurf bit packing
#define	REFENTITYNUM_MASK	((1<<REFENTITYNUM_BITS) - 1)
// the last N-bit number (2^REFENTITYNUM_BITS - 1) is reserved for the special world refentity,
//  and this is reflected by the value of MAX_REFENTITIES (which therefore is not a power-of-2)
#define	MAX_REFENTITIES		((1<<REFENTITYNUM_BITS) - 1)
#define	REFENTITYNUM_WORLD	((1<<REFENTITYNUM_BITS) - 1)

#define	MAX_MINI_ENTITIES	1024

// renderfx flags
#define	RF_MINLIGHT			0x00001	// allways have some light (viewmodel, some items)
#define	RF_THIRD_PERSON		0x00002	// don't draw through eyes, only mirrors (player bodies, chat sprites)
#define	RF_FIRST_PERSON		0x00004	// only draw through eyes (view weapon, damage blood blob)
#define	RF_DEPTHHACK		0x00008	// for view weapon Z crunching
#define RF_NODEPTH			0x00010	// No depth at all (seeing through walls)

#define RF_VOLUMETRIC		0x00020	// fake volumetric shading

#define	RF_NOSHADOW			0x00040	// don't add stencil shadows

#define RF_LIGHTING_ORIGIN	0x00080	// use refEntity->lightingOrigin instead of refEntity->origin
									// for lighting.  This allows entities to sink into the floor
									// with their origin going solid, and allows all parts of a
									// player to get the same lighting
#define	RF_SHADOW_PLANE		0x00100	// use refEntity->shadowPlane
#define	RF_WRAP_FRAMES		0x00200	// mod the model frames by the maxframes to allow continuous
										// animation without needing to know the frame count

#define RF_FORCE_ENT_ALPHA	0x00400 // override shader alpha settings
#define RF_RGB_TINT			0x00800 // override shader rgb settings

#define	RF_SHADOW_ONLY		0x01000	//add surfs for shadowing but don't draw them -rww

#define	RF_DISTORTION		0x02000	//area distortion effect -rww

#define RF_FORKED			0x04000	// override lightning to have forks
#define RF_TAPERED			0x08000	// lightning tapers
#define RF_GROW				0x10000	// lightning grows from start to end during its life

#define RF_DISINTEGRATE1	0x20000	// does a procedural hole-ripping thing.
#define RF_DISINTEGRATE2	0x40000	// does a procedural hole-ripping thing with scaling at the ripping point

#define RF_SETANIMINDEX		0x80000	//use backEnd.currentEntity->e.skinNum for R_BindAnimatedImage

#define RF_ALPHA_DEPTH		0x100000 //depth write on alpha model

#define RF_FORCEPOST		0x200000 //force it to post-render -rww

// SP renderfx flags, only use in SP!
#define	RF_CAP_FRAMES		0x400000	// cap the model frames by the maxframes for one shot anims
#define RF_ALPHA_FADE		0x800000	// hacks blend mode and uses whatever the set alpha is.
#define RF_PULSATE			0x1000000	// for things like a dropped saber, where we want to add an extra visual clue
#define RF_G2MINLOD			0x2000000	// force Lowest lod on g2
#define RF_CHARACTER        0x08000000 // player/NPC body; renderer close-up effects
#define RF_CHARACTER_PLAYER 0x10000000 // local/controlled player body; render-cull anchor
#define RF_CHARACTER_NO_CULL 0x20000000 // flying/large body: retain offscreen shadows
#define RDF_CINEMATIC       0x40000000 // scripted camera, explicitly set by cgame
#define RF_FX_PREVPOS       0x40000000 // RT_SPRITE: oldorigin = the sprite's position last frame (r_fxMotionBlur)
#define RF_STATIC_MODEL     0x40000000 // RT_MODEL: rigid level prop with a static world transform

#define RF_MORELIGHT		0x4000000	// allways have some light (viewmodel, some items) | SP version which is different from MP

// refdef flags
#define RDF_NOWORLDMODEL	1		// used for player configuration screen
#define RDF_HYPERSPACE		4		// teleportation effect

#define RDF_SKYBOXPORTAL	8
#define RDF_DRAWSKYBOX		16		// the above marks a scene as being a 'portal sky'.  this flag says to draw it or not

#define RDF_AUTOMAP			32		// MP only means this scene is to draw the automap -rww
#define RDF_NOFOG			64		// MP only no global fog in this scene (but still brush fog) -rww
#define RDF_ForceSightOn	128		//using force sight

#define RDF_doLAGoggles		256		// SP only Light Amp goggles
#define RDF_doFullbright	512		// SP only Light Amp goggles


extern int	skyboxportal;
extern int	drawskyboxportal;

typedef byte color4ub_t[4];

typedef struct {
	vec3_t		xyz;
	float		st[2];
	byte		modulate[4];
} polyVert_t;

typedef struct poly_s {
	qhandle_t			hShader;
	int					numVerts;
	polyVert_t			*verts;
} poly_t;

typedef enum {
	RT_MODEL,
	RT_POLY,
	RT_SPRITE,
	RT_ORIENTED_QUAD,
	RT_BEAM,
	RT_SABER_GLOW,
	RT_ELECTRICITY,
	RT_PORTALSURFACE,		// doesn't draw anything, just info for portals
	RT_LINE,
	RT_ORIENTEDLINE,
	RT_CYLINDER,
	RT_ENT_CHAIN,

	RT_MAX_MP_REF_ENTITY_TYPE,
	// SP ONLY Entity Types!
	RT_LATHE,
	RT_CLOUDS,

	RT_MAX_SP_REF_ENTITY_TYPE
} refEntityType_t;

typedef struct miniRefEntity_s
{
	refEntityType_t		reType;
	int					renderfx;

	qhandle_t			hModel;				// opaque type outside refresh

	// most recent data
	matrix3_t			axis;			// rotation vectors
	qboolean			nonNormalizedAxes;	// axis are not normalized, i.e. they have scale
	vec3_t				origin;				// also used as MODEL_BEAM's "from"

	// previous data for frame interpolation
	vec3_t				oldorigin;			// also used as MODEL_BEAM's "to"

	// texturing
	qhandle_t			customShader;		// use one image for the entire thing

	// misc
	byte				shaderRGBA[4];		// colors used by rgbgen entity shaders
	vec2_t				shaderTexCoord;		// texture coordinates used by tcMod entity modifiers

	// extra sprite information
	float				radius;
	float				rotation;			// size 2 for RT_CYLINDER or number of verts in RT_ELECTRICITY

	// misc
	float		shaderTime;			// subtracted from refdef time to control effect start times
	int			frame;				// also used as MODEL_BEAM's diameter

} miniRefEntity_t;

typedef struct refEntity_s {
	// this stucture must remain identical as the miniRefEntity_t
	//
	//
	refEntityType_t		reType;
	int					renderfx;

	qhandle_t			hModel;				// opaque type outside refresh

	// most recent data
	matrix3_t			axis;			// rotation vectors
	qboolean			nonNormalizedAxes;	// axis are not normalized, i.e. they have scale
	vec3_t				origin;				// also used as MODEL_BEAM's "from"

	// previous data for frame interpolation
	vec3_t				oldorigin;			// also used as MODEL_BEAM's "to"

	// texturing
	qhandle_t			customShader;		// use one image for the entire thing

	// misc
	byte				shaderRGBA[4];		// colors used by rgbgen entity shaders
	vec2_t				shaderTexCoord;		// texture coordinates used by tcMod entity modifiers

	// extra sprite information
	float				radius;
	float				rotation;

	// misc
	float		shaderTime;			// subtracted from refdef time to control effect start times
	int			frame;				// also used as MODEL_BEAM's diameter
	//
	//
	// end miniRefEntity_t

	//
	//
	// specific full refEntity_t data
	//
	//

	// most recent data
	vec3_t		lightingOrigin;		// so multi-part models can be lit identically (RF_LIGHTING_ORIGIN)
	float		shadowPlane;		// projection shadows go here, stencils go slightly lower

	// previous data for frame interpolation
	int			oldframe;
	float		backlerp;			// 0.0 = current, 1.0 = old

	// texturing
	int			skinNum;			// inline skin index
	qhandle_t	customSkin;			// NULL for default skin

	// texturing
	union
	{
		//		int			skinNum;		// inline skin index
		//		ivec3_t		terxelCoords;	// coords of patch for RT_TERXELS
		struct
		{
			int		miniStart;
			int		miniCount;
		} uMini;
	} uRefEnt;

	// extra sprite information
	union {
		struct
		{
			float rotation;
			float radius;
			byte  vertRGBA[4][4];
		} sprite;
		struct
		{
			float width;
			float width2;
			float stscale;
		} line;
		struct	// that whole put-the-opening-brace-on-the-same-line-as-the-beginning-of-the-definition coding style is fecal
		{
			float	width;
			vec3_t	control1;
			vec3_t	control2;
		} bezier;
		struct
		{
			float width;
			float width2;
			float stscale;
			float height;
			float bias;
			qboolean wrap;
		} cylinder;
		struct
		{
			float width;
			float deviation;
			float stscale;
			qboolean wrap;
			qboolean taper;
		} electricity;
	} data;

	float		endTime;
	float		saberLength;

	/*
	Ghoul2 Insert Start
	*/
	vec3_t		angles;				// rotation angles - used for Ghoul2

	vec3_t		modelScale;			// axis scale for models
//	CGhoul2Info_v	*ghoul2;  		// has to be at the end of the ref-ent in order for it to be created properly
	void		*ghoul2;  		// has to be at the end of the ref-ent in order for it to be created properly
/*
Ghoul2 Insert End
*/
} refEntity_t;

#define	MAX_RENDER_STRINGS			8
#define	MAX_RENDER_STRING_LENGTH	32

typedef struct {
	int			x, y, width, height;
	float		fov_x, fov_y;
	vec3_t		vieworg;
	vec3_t		viewangles;
	matrix3_t	viewaxis;		// transformation matrix
	int			viewContents;		// world contents at vieworg

	// time in milliseconds for shader effects and other time dependent rendering issues
	int			time;

	int			rdflags;			// RDF_NOWORLDMODEL, etc

	// 1 bits will prevent the associated area from rendering at all
	byte		areamask[MAX_MAP_AREA_BYTES];

	// text messages for deform text shaders
	char		text[MAX_RENDER_STRINGS][MAX_RENDER_STRING_LENGTH];
} refdef_t;

// Foliage interaction (rend2 r_foliageInteraction): one character collider,
// a vertical capsule around the real body (never the camera). Sent once per
// frame by cgame through the optional renderer extension GetRefFoliageAPI.
#define	MAX_FOLIAGE_INTERACTORS		16
#define	FOLIAGE_INTERACTOR_PLAYER	1
#define	FOLIAGE_INTERACTOR_AIRBORNE	2	// not on the ground (the grass bend field: leaves no trail)

typedef struct {
	int			id;			// entity number, pairs the collider with the previous frame
	vec3_t		base;		// axis x, y; z = feet (origin z + mins z)
	float		height;		// maxs z - mins z (smaller when crouched)
	float		radius;		// horizontal half width of the bounding box
	vec3_t		velocity;	// world units per second
	int			flags;		// FOLIAGE_INTERACTOR_*
} foliageInteractor_t;

// Force push / pull through the foliage (rend2 r_foliageInteraction,
// r_foliageForceWaves): the shock wave of a Force push or pull leaving a
// character, sent once when it is cast through the optional renderer extension
// GetRefFoliageWaveAPI. As the front passes them, plants, grass and leaves in
// the cone are thrown away from (push) or towards (pull) the caster.
#define	FOLIAGE_FORCEWAVE_PULL		1

typedef struct {
	int			id;			// caster entity number
	vec3_t		origin;		// caster body center
	vec3_t		direction;	// aim (unit)
	float		radius;		// reach, world units
	float		cone;		// cosine of the half angle of the cone (-1 = all around)
	float		strength;	// 1 = a level 2 push
	int			flags;		// FOLIAGE_FORCEWAVE_*
} foliageForceWave_t;

// Saber cut of the foliage (rend2 r_foliageSaberCut): one step of an attacking
// lightsaber blade (only a strike, not a blade merely touching), sent through
// the optional renderer extension GetRefFoliageCutAPI. The renderer cuts the
// MD3 plants the blade sweeps through: a leaf cut part of the way keeps a slit,
// a part cut off falls as a piece of its own.
typedef struct {
	int			id;			// wielder entity number
	int			blade;		// saber * 8 + blade
	vec3_t		base0;		// blade at the start of the step
	vec3_t		tip0;
	vec3_t		base1;		// and at its end
	vec3_t		tip1;
	float		radius;		// blade radius
	float		duration;	// of the step, seconds (blade speed for the pieces)
} foliageSaberCut_t;

// Physical fracture of the breakables (rend2 r_fracture): sent by cgame when a
// func_breakable / misc_model_breakable / func_glass breaks, through the
// optional renderer extension GetRefFractureAPI. The renderer cuts the model's
// own surfaces into fragments by the material and simulates them as rigid
// bodies; qfalse from AddFractureEvent: not taken, throw the stock chunks.
#define FRACTURE_MAT_AUTO		0	// from the surfaces (semantic classification), else stone
#define FRACTURE_MAT_STONE		1
#define FRACTURE_MAT_CONCRETE	2
#define FRACTURE_MAT_PLASTER	3
#define FRACTURE_MAT_WOOD		4
#define FRACTURE_MAT_METAL		5
#define FRACTURE_MAT_GLASS		6
#define FRACTURE_MAT_PLASTIC	7
#define FRACTURE_MAT_COUNT		8

#define FRACTURE_F_EXPLOSIVE	1	// a blast at impactPoint: radial ejection

typedef struct {
	int			model;			// qhandle_t: inline brush model ("*N") or MD3
	int			entityNum;		// the breakable (reported with the impacts), -1 none
	vec3_t		origin;			// where the model is drawn
	vec3_t		axis[3];
	float		scale;			// uniform model scale, 0 = 1
	int			skinNum;
	int			material;		// FRACTURE_MAT_*
	int			flags;			// FRACTURE_F_*
	vec3_t		impactPoint;	// where the blow landed (or the blast centre)
	vec3_t		impactDir;		// unit direction the blow travels
	float		impactSpeed;	// units/s of the fastest fragments, 0 = by material
	float		blastRadius;	// FRACTURE_F_EXPLOSIVE: debris within it is pushed
	float		pieceScale;		// fragment count multiplier (designer key), 0 = 1
	int			seed;
} refFractureEvent_t;

// a fragment hitting the world (cgame plays a bounce sound)
typedef struct {
	vec3_t		origin;
	float		speed;			// normal speed of the impact, units/s
	float		mass;			// relative
	int			material;		// FRACTURE_MAT_*
	int			entityNum;		// the breakable it came from
} refFractureImpact_t;

// Local fog volumes (rend2 froxel fog, r_volumetricFog 2): a small analytic
// participating medium (smoke pocket, steam, haze, dust) with a soft edge,
// added per scene like a dynamic light through the optional renderer
// extension GetRefFogVolumeAPI.
#define	FOGVOLUME_ELLIPSOID			0		// a sphere is an ellipsoid with equal extents
#define	FOGVOLUME_BOX				1		// oriented box

#define	FOGVOLUME_NOISE				1		// flags: density noise (r_volumetricFogNoise 8)
#define	FOGVOLUME_ANISOTROPY		2		// flags: anisotropy is set (else r_volumetricFogAnisotropy)
#define	FOGVOLUME_EXTINCTION		4		// flags: extinctionColor is set (else neutral)

typedef struct {
	int			id;				// stable per volume (temporal filter), 0 = anonymous
	int			shape;			// FOGVOLUME_ELLIPSOID, FOGVOLUME_BOX
	vec3_t		origin;
	vec3_t		axis[3];		// orientation (unit vectors), all zero = world axes
	vec3_t		extents;		// radii / half sizes along the axes
	float		depthForOpaque;	// as fogParms: distance through full density to opaque
	float		color[3];		// scattering color 0..1, as fogParms
	float		softness;		// 0..1 of the extents over which the density fades to 0
	int			flags;			// FOGVOLUME_NOISE, FOGVOLUME_ANISOTROPY
	// emission (glowing gas, visible by itself; lights nothing: add a dlight for that).
	// Source per world unit j = emissive * emissiveDensity * shape density. emissive is
	// the HDR linear radiance of an opaque emitting medium; emissiveDensity (1 / unit)
	// <= 0 = the extinction of the volume. depthForOpaque <= 0 (no extinction) is
	// allowed for an emitting volume with emissiveDensity > 0.
	float		emissive[3];
	float		emissiveDensity;
	// Henyey-Greenstein g of the scattering (-0.9..0.9, > 0 forward), used with the
	// FOGVOLUME_ANISOTROPY flag; without it the global r_volumetricFogAnisotropy
	float		anisotropy;
	// relative extinction per channel (r_volumetricFogRGBExtinction), used with the
	// FOGVOLUME_EXTINCTION flag: sigma_t.rgb = sigma * extinctionColor / mean,
	// e.g. 3 0.5 0.5 absorbs red (the medium looks cyan). Appended last: older
	// callers that do not set the flag keep a neutral medium.
	float		extinctionColor[3];
} refFogVolume_t;

// Volumetric FX particles (rend2 froxel fog, r_volumetricFog 2, r_volumetricParticles):
// the participating medium of an FX particle that opted in with a
// "volumetricMedia" block in its .efx primitive. A soft ellipsoid proxy around
// the particle, added per scene like a dynamic light through the optional
// renderer extension GetRefVolParticleAPI. Not a refEntity flag: RF_VOLUMETRIC
// is the legacy fake volumetric shading of models (DEMP2).
typedef struct {
	int			id;				// stable per particle while it lives (temporal filter)
	vec3_t		origin;
	float		radius;			// proxy radius (world units)
	vec3_t		aspect;			// ellipsoid scale along the world axes (1 1 1 = sphere)
	float		extinction;		// per world unit at the center, alpha fade included
	float		color[3];		// scattering color (albedo) 0..1
	float		softness;		// 0..1 of the radius over which the density fades to 0
	// emission per world unit at the center (HDR linear radiance / unit, fades included,
	// see refFogVolume_t); extinction may be 0 for a pure glow
	float		emission[3];
	// Henyey-Greenstein g of the scattering, used with VOLPARTICLE_ANISOTROPY in flags
	// (else r_volumetricFogAnisotropy)
	float		anisotropy;
	int			flags;
} refVolParticle_t;

#define	VOLPARTICLE_ANISOTROPY		1		// refVolParticle_t flags: anisotropy is set
#define VOLPARTICLE_AUTODENSITY 2 // automatic non-emissive medium, exact coalescing eligible
#define VOLPARTICLE_AUTOGLOW 4 // automatic glow: lower priority, separate bounded budget

// Spot lights (rend2): a dynamic light limited to a cone around dir, added per
// scene like a dynamic light through the optional renderer extension
// GetRefSpotLightAPI. The radial falloff is the one of AddLightToScene
// (radius = range); the cone fades smoothly from innerAngle to outerAngle.
#define SPOTLIGHT_SKIP_WORLD_DIFFUSE 4
#define SPOTLIGHT_FX_POINT 8
#define SPOTLIGHT_FX_SOURCE 16 // submitted by the EFX system, including ordinary lights
#define FX_FILL_SKIP_WORLD_DIFFUSE -1 // reserved count for FX_LAYER_FILL_LIGHT
#define SPOTLIGHT_ADDITIVE	1	// as AddAdditiveLightToScene
#define SPOTLIGHT_NOSHADOW	2	// never casts a shadow (r_dlightMode 2)

typedef struct {
	vec3_t		origin;
	vec3_t		dir;			// cone axis, away from the light (normalized by the renderer)
	float		radius;			// range, as the intensity of AddLightToScene
	float		color[3];		// as AddLightToScene
	float		innerAngle;		// degrees from the axis, full intensity inside
	float		outerAngle;		// degrees from the axis, zero outside (clamped to 89)
	int			flags;			// SPOTLIGHT_*
	int			cookie;			// RegisterLightCookie handle, 0 = none (a spot light only)
	vec3_t		up;				// optional top of the cookie, zero = a stable default
} refSpotLight_t;

// Canonical physical point/spot authoring. RGB supplies chromaticity; intensity
// is photometric Y. CPU ingestion converts once to Rend2 scene units.
#define PHYSICALLIGHT_POINT 0
#define PHYSICALLIGHT_SPOT  1
#define PHYSICALUNIT_CANDELA 0
#define PHYSICALUNIT_LUMENS  1
typedef struct {
	int type;
	int unit;
	vec3_t origin;
	vec3_t dir;
	vec3_t color;
	float intensity;
	float range;		// culling/window range in world units, not brightness
	float innerAngle;
	float outerAngle;
	int flags;		// SPOTLIGHT_* for a spot
} refPhysicalLight_t;

// Lens water events (rend2 r_rainLens): water thrown onto the virtual camera
// lens by the world (splashes, waterfall spray, leaving water), posted through
// the optional renderer extension GetRefLensWaterAPI. Events are one-shot; a
// spray lasts `duration` seconds. The renderer resolves them against the main
// view: without LENSWATER_F_ORIGIN they always reach the lens.
#define LENSWATER_SPLASH	0	// a burst of drops and local film
#define LENSWATER_SPRAY		1	// repeated small impacts for duration seconds
#define LENSWATER_EMERGE	2	// the camera left water: broad film, sheets, streams

#define LENSWATER_F_ORIGIN	1	// origin/radius valid: distance falloff and side bias
#define LENSWATER_F_DIR		2	// dir valid: world direction the water travels
#define LENSWATER_F_LOCAL	4	// about the viewer itself (the player emerging)

typedef struct {
	int			type;			// LENSWATER_SPLASH, ...
	int			flags;			// LENSWATER_F_*
	vec3_t		origin;			// world position of the source
	vec3_t		dir;			// world direction the water travels
	float		radius;			// reach of the source (world units)
	float		strength;		// 0..2, 1 = nominal
	float		duration;		// seconds, LENSWATER_SPRAY only (0 = default)
} refLensWaterEvent_t;

// Explicit layer of an authored EFX, submitted through GetRefFxLayerAPI.
typedef enum {
	FX_LAYER_HAZE,
	FX_LAYER_SHOCKWAVE,
	FX_LAYER_SPARKS,
	FX_LAYER_EMBERS,
	FX_LAYER_DUST,
	FX_LAYER_FILL_LIGHT,
	FX_LAYER_COUNT,
	// Load-time commands use the existing SP FX layer extension ABI.
	FX_LAYER_STATIONARY_BEGIN,
	FX_LAYER_STATIONARY_LIGHT,
	FX_LAYER_STATIONARY_END,
	FX_LAYER_LIVE_GRID_RESET,
	FX_LAYER_LIVE_GRID_BEGIN,
	FX_LAYER_LIVE_GRID_LIGHT,
	FX_LAYER_LIVE_GRID_END
} refFxLayerType_t;

typedef struct refFxLayer_s {
	refFxLayerType_t type;
	float origin[3];
	float dir[3];          // world-space emission axis for sparks and dust
	float color[3];        // fill light RGB
	float radius;          // world units for distortion and fill light
	float strength;        // relative distortion amplitude or spark heat
	int life;              // distortion duration, milliseconds
	int age;               // burst age, or FillLight identity (positive runner, negative primitive, zero for legacy)
	int count;             // particles in this GPU burst
	qboolean shadows;      // allow a fill light to enter the dynamic shadow budget
} refFxLayer_t;

// World-space disturbances for the modern water surface.  The leading fields
// retain the original interaction API layout; the remaining fields describe a
// physical splash event.  A zero bodyId asks the renderer to resolve the water
// body from position.
#define WATERINTERACT_DIRECTIONAL 1
enum {
	WATERSPLASH_ENTRY,
	WATERSPLASH_EXIT,
	WATERSPLASH_PROJECTILE,
	WATERSPLASH_HEAVY,
	WATERSPLASH_FOOT,
	WATERSPLASH_WADE,	// knee-deep or deeper stride (EV_FOOTWADE)
	WATERSPLASH_SWIM		// surface swim stroke (EV_SWIM)
};
typedef struct {
	vec3_t		position;
	vec3_t		direction;
	float		radius;
	float		strength;
	int			flags;
	int			type;		// WATERSPLASH_* (or a caller-defined diagnostic tag)
	int			bodyId;		// 0 = resolve by position
	vec3_t		surfaceNormal;
	vec3_t		velocity;
	float		normalVelocity;
	vec3_t		tangentVelocity;
	float		energy;		// saturated 0..1 response used by visual outputs
	float		foam;		// foam amount injected into the body-local field
	int			sprayCount;	// diagnostic output count requested by the caller
} refWaterImpulse_t;

// refWaterSource_t.type.  Wakes remain zero for ABI-compatible callers.
enum {
	WATERFOAMSOURCE_WAKE = 0,
	WATERFOAMSOURCE_WATERFALL,
	WATERFOAMSOURCE_INTERSECTION,
	WATERFOAMSOURCE_IMPACT_POOL,
	WATERFOAMSOURCE_SHORELINE,
	WATERFOAMSOURCE_WAVE_STEEPNESS
};

typedef struct {
	int			id;			// stable caller ID for a continuous source
	vec3_t		position;
	vec3_t		direction;
	float		radius;
	float		strength;	// wake impulse per distance sample (zero still updates tracking)
	int			flags;
	int			type;
	vec3_t		velocity;	// world velocity; horizontal component drives the wake
	float		boundsMinZ;	// vertical bounds relative to position
	float		boundsMaxZ;
	float		width;		// waterline intersection width
	float		foam;		// foam deposited by each sample
} refWaterSource_t;


typedef enum {
	STEREO_CENTER,
	STEREO_LEFT,
	STEREO_RIGHT
} stereoFrame_t;


/*
** glconfig_t
**
** Contains variables specific to the OpenGL configuration
** being run right now.  These are constant once the OpenGL
** subsystem is initialized.
*/
typedef enum {
	TC_NONE,
	TC_S3TC,
	TC_S3TC_DXT,
	TC_S3TC_ARB
} textureCompression_t;

typedef struct glconfig_s {
	const char				*renderer_string;
	const char				*vendor_string;
	const char				*version_string;
	const char				*extensions_string;

	int						maxTextureSize;			// queried from GL
	int						maxActiveTextures;		// multitexture ability
	float					maxTextureFilterAnisotropy;

	int						colorBits, depthBits, stencilBits;

	qboolean				deviceSupportsGamma;
	textureCompression_t	textureCompression;
	qboolean				textureEnvAddAvailable;
	qboolean				clampToEdgeAvailable;

	int						vidWidth, vidHeight;

	int						displayFrequency;

	// synonymous with "does rendering consume the entire screen?", therefore
	// a Voodoo or Voodoo2 will have this set to TRUE, as will a Win32 ICD that
	// used CDS.
	qboolean				isFullscreen;
	qboolean				stereoEnabled;
} glconfig_t;

#endif	// __TR_TYPES_H
