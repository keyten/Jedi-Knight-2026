/*[Fragment]*/
// Froxel volumetric fog (r_volumetricFog 2), tr_volumetric.cpp, docs/rend2-volumetric-fog.md.
//
// This file is not a program on its own: its fragment block is inserted into the fragment shaders of
// the volumetric_*.glsl programs and, with r_volumetricFog 2 only, of the fog pass, generic and
// surface sprite programs (the legacy fog paths). Everything is inside USE_FROXEL_FOG.
//
// Froxel volume: froxels x, y cover the main view, z is split in slices with exponential distances:
// slice k spans the view depths [B(k), B(k + 1)], B(k) = near * (far / near)^(k / N), and slice 0
// starts at the camera. View depth is the distance along the view forward axis.
//
//   u_FroxelVolume  RGBA16F 3D  rgb = light scattered towards the camera between the camera and
//                               the far side of the slice (B(k + 1)), a = transmittance
//   u_FroxelTail    RGBA16F 2D  rgb = light at the far side of the volume without albedo (baked + sun,
//                               phase included); the media beyond far are integrated analytically
//
// Units: extinction per world unit, as depthToOpaque of the legacy volumetric fog.
//
// RGB extinction (r_volumetricFogRGBExtinction, USE_FROXEL_RGB): the media have an extinction per channel
// sigma_t.rgb = sigma * c.rgb (c: extinction color, mean 1, so the alpha channels keep the scalar
// sigma = mean(sigma_t.rgb)). The transmittance is then a color:
//   u_FroxelTransmittance  RGBA16F 3D  rgb = T.rgb at the far side of the slice (a = mean, unused)
// and u_FroxelVolume.a is not read by the lookup (FroxelFogRGB).

#if defined(USE_FROXEL_FOG)
layout(std140) uniform VolumetricFog
{
	mat4 u_FroxelViewProjection;		// froxel camera (main view without jitter)
	mat4 u_FroxelInvViewProjection;		// inverse of the rendered view projection
	mat4 u_FroxelPrevViewProjection;	// froxel camera of the history volume
	vec4 u_FroxelViewOrigin;			// w: 1 = volume available
	vec4 u_FroxelViewForward;
	vec4 u_FroxelRayForward;			// ray of a froxel = rayForward + ndc.x * rayRight + ndc.y * rayUp
	vec4 u_FroxelRayRight;
	vec4 u_FroxelRayUp;
	vec4 u_FroxelViewport;				// view rectangle in render target texture coordinates
	vec4 u_FroxelSliceParams;			// near, far, log2(far / near), sky distance
	vec4 u_FroxelGridSize;				// froxels x, y, z, frame index
	vec4 u_FroxelJitter;				// jitter in froxel units, w: temporal accumulation
	vec4 u_FroxelTemporalParams;		// history weight, half rate (2 + frame parity, 0 off), emission scale, radiance clamp ratio
	vec4 u_FroxelLightParams;			// anisotropy g, sun scale, dynamic light scale, baked light scale
	vec4 u_FroxelSunColor;				// realtime sun radiance, w: CSM available (2: forced sun without baked sun cells)
	vec4 u_FroxelSunDirection;			// towards the sun, w: split light grid available
	vec4 u_FroxelGridOrigin;			// light grid sample origin, w: vertical cell size
	vec4 u_FroxelGridScale;				// world to light grid texture coordinates, w: horizontal cell size
	vec4 u_FroxelShadowParams;			// cascade far distance, shadow map size, dlight shadows, bias
	vec4 u_FroxelDebugParams;			// debug view, bloom, frozen volume, baked legacy calibration
	vec4 u_FroxelHeightFog;				// height fog: base extinction (0 = off), base z, 1 / falloff, log(max scale)
	vec4 u_FroxelHeightFogColor;		// rgb albedo, w: fade out start above the base
	vec4 u_FroxelHeightFogTop;			// x: top above the base (0 = no cutoff), yzw: extinction color
	vec4 u_FroxelRainParams;			// rain medium: extinction, anisotropy, max distance, enabled
	vec4 u_FroxelRainGround;			// near-ground extinction, height, weather depth range, active
	vec4 u_FroxelRainColor;				// rgb scattering albedo, w: dense rain time in seconds, negative when off
	vec4 u_FroxelRainFlow;
	vec4 u_FroxelRainLod;				// streak handoff: near distance, mid/far distance, volume coupling, active
	vec4 u_FroxelNoiseParams;			// density noise: 1 / macro period, 1 / detail period, macro contrast, detail contrast
	vec4 u_FroxelNoiseMacroOffset;		// wind offset (tile units), w: 1 = height fog is noisy
	vec4 u_FroxelNoiseDetailOffset;		// wind offset (tile units), w: history weight of the noisy media
	vec4 u_FroxelNoiseLod;				// lod offsets (macro, detail), slice thickness / view depth, w: 1 = noise on
	vec4 u_FroxelNoiseNormMacro[4];		// mean normalization at lod 0, 0.5, ..., 7.5
	vec4 u_FroxelNoiseNormDetail[4];
	vec4 u_FroxelSelfShadow;			// media self-shadow: mode (0 off, 1 sun, 2 + lights), sun samples, distance, 1 = analytic height fog beyond
	vec4 u_FroxelSelfShadowLights;		// light buffer indices of the self-shadowed dynamic lights, -1 = none
	vec4 u_FroxelMultiScatter;			// multiple scattering octaves: mode (0 off, 1 sun, 2 + self-shadowed lights), octaves, contribution b, medium length l
	vec4 u_FroxelMultiScatter2;			// attenuation a, phase c, shadow fill, rectangle sample LOD
	int u_FroxelNumFogs;
	int u_FroxelLightTile;					// dynamic light lists: froxels per tile side (0 = no lights)
	int u_FroxelLightTilesX;
	int u_FroxelLightTilesY;
	vec4 u_FroxelFogColor[MAX_GPU_FOGS];	// rgb albedo (fog color), a: extinction
	vec4 u_FroxelFogPlane[MAX_GPU_FOGS];
	vec4 u_FroxelFogMins[MAX_GPU_FOGS];		// w: has plane
	vec4 u_FroxelFogMaxs[MAX_GPU_FOGS];		// w: density noise applies
	vec4 u_FroxelFogMedium[MAX_GPU_FOGS];	// x: anisotropy g (fogAnisotropy or the global one), yzw: extinction color

	// local fog volumes (tr_fogvolume.cpp), most important first. XYZ membership masks live
	// in an R32UI buffer texture shared by raster and compute injection.
	vec4 u_FroxelLocalParams;							// count, fade start, 1 / fade length, emission (1 mixed, 2 shafts only)
	vec4 u_FroxelLocalX[MAX_GPU_FOG_VOLUMES];			// world to unit local space rows (xyz, w offset)
	vec4 u_FroxelLocalY[MAX_GPU_FOG_VOLUMES];
	vec4 u_FroxelLocalZ[MAX_GPU_FOG_VOLUMES];
	vec4 u_FroxelLocalPrevX[MAX_GPU_FOG_VOLUMES];		// the same rows in the previous frame
	vec4 u_FroxelLocalPrevY[MAX_GPU_FOG_VOLUMES];
	vec4 u_FroxelLocalPrevZ[MAX_GPU_FOG_VOLUMES];
	vec4 u_FroxelLocalColor[MAX_GPU_FOG_VOLUMES];		// rgb albedo, a: extinction (0: gone this frame)
	vec4 u_FroxelLocalShape[MAX_GPU_FOG_VOLUMES];		// shape (0 ellipsoid, 1 box), inner, 1 / (1 - inner), noisy + 2 * palette index + 32 * history break
	vec4 u_FroxelLocalMotion[MAX_GPU_FOG_VOLUMES];		// changed: 0 no, else 1 + previous shape; previous extinction, inner, 1 / (1 - inner)
	vec4 u_FroxelLocalEmission[MAX_GPU_FOG_VOLUMES];	// rgb emission per unit at full density, w: anisotropy g (shaft: base gain)
	vec4 u_FroxelLocalClusters;					// tile size, tiles X, tiles Y, words per cluster

	// BSP fog volumes that may touch a slice (CPU culled): bit i = fog i
	ivec4 u_FroxelFogSlices[FROXEL_MAX_SLICES / 4];
	// BSP fog volumes that may lie beyond far (CPU culled): x = mask, y = loop bound
	ivec4 u_FroxelTailFogs; // z: beam records present

	// extinction colors of the local fog volumes (r_volumetricFogRGBExtinction), entry 0 = neutral
	vec4 u_FroxelExtinctionPalette[FROXEL_EXTINCTION_PALETTE];

	// r_<feature>Compare split screen of the media (tr_compare.cpp): x = froxel column of the split
	// line (-1 none); mask bit RC_x: that feature is the original in the columns left of it
	vec4 u_FroxelCompareSplit; // y = LightScene owns static medium scattering
	ivec4 u_FroxelCompareMask;
	vec4 u_FroxelHybridParams; // BSP solar mask, 27H mode, independent SH gain, mix/probe selector
	uvec4 u_FroxelLocalArt; // xy: height grades, zw: atmosphere add volumes
	vec4 u_FroxelLocalShafts[MAX_FOG_SHAFT_VECTORS];
};

// the compare mask of this froxel column (FroxelCompareSetup), FroxelOriginal(RC_x)
ivec4 g_froxelCompare = ivec4(0);
void FroxelCompareSetup(in int cellX)
{
	g_froxelCompare = (float(cellX) + 0.5 < u_FroxelCompareSplit.x) ? u_FroxelCompareMask : ivec4(0);
}
#define FroxelOriginal(feature) ((g_froxelCompare[(feature) >> 5] & (1 << ((feature) & 31))) != 0)

#if defined(USE_RAIN_VOLUME)
uniform sampler2D u_WeatherDepthMap;
uniform mat4 u_WeatherMvp;

// Top-down weather occlusion. The stored depth is the first roof/surface hit
// by vertical rain and grows downward. Four binary comparisons retain a hard
// roof decision while bilinearly softening only the one-texel XY boundary.
float FroxelRainExposure(in vec3 p, out float clearance)
{
	vec4 clip = u_WeatherMvp * vec4(p, 1.0);
	vec3 uvz = clip.xyz / max(clip.w, 1e-6) * 0.5 + 0.5;
	clearance = 0.0;
	if (any(lessThan(uvz.xy, vec2(0.0))) || any(greaterThan(uvz.xy, vec2(1.0))))
		return 0.0;

	ivec2 size = textureSize(u_WeatherDepthMap, 0);
	vec2 texel = uvz.xy * vec2(size) - 0.5;
	ivec2 base = ivec2(floor(texel));
	vec2 f = fract(texel);
	ivec2 hi = size - 1;
	float bias = 1.0 / max(u_FroxelRainGround.z, 1.0); // one world unit
	float z = uvz.z - bias;
	float d00 = texelFetch(u_WeatherDepthMap, clamp(base, ivec2(0), hi), 0).r;
	float d10 = texelFetch(u_WeatherDepthMap, clamp(base + ivec2(1, 0), ivec2(0), hi), 0).r;
	float d01 = texelFetch(u_WeatherDepthMap, clamp(base + ivec2(0, 1), ivec2(0), hi), 0).r;
	float d11 = texelFetch(u_WeatherDepthMap, clamp(base + ivec2(1, 1), ivec2(0), hi), 0).r;
	float exposure = mix(mix(step(z, d00), step(z, d10), f.x),
		mix(step(z, d01), step(z, d11), f.x), f.y);
	float surface = mix(mix(d00, d10, f.x), mix(d01, d11, f.x), f.y);
	clearance = max((surface - uvz.z) * u_FroxelRainGround.z, 0.0);
	return exposure;
}
#endif

// below this transmittance at far the tail is not evaluated (at most this fraction of its light
// could still reach the camera)
#define FROXEL_TAIL_MIN_TRANSMITTANCE 1e-4

// the fields packed into u_FroxelLocalShape[i].w
bool FroxelLocalNoisy(in float w)
{
	return mod(w, 2.0) > 0.5;
}

vec3 FroxelLocalExtinctionColor(in float w)
{
	return u_FroxelExtinctionPalette[(int(w) >> 1) & 15].rgb;
}

#if defined(USE_FROXEL_PARTICLES)
uniform usamplerBuffer u_FPlusIndexMap;

#if defined(USE_FROXEL_SHAFT_ONLY)
uvec2 FroxelLocalCluster(in ivec2 cell, in int slice)
#else
uvec2 FroxelLocalCluster(in vec3 p, in int slice)
#endif
{
	if (slice < 0)
		return uvec2(0u); // analytic tail has no local entries
#if defined(USE_FROXEL_SHAFT_ONLY)
	ivec2 tile = cell / int(u_FroxelLocalClusters.x);
#else
	vec4 clip = u_FroxelViewProjection * vec4(p, 1.0);
	vec2 uv = clamp(clip.xy / max(clip.w, 1e-4) * 0.5 + 0.5, 0.0, 1.0);
	ivec2 size = ivec2(u_FroxelGridSize.xy);
	ivec2 tile = min(ivec2(uv * vec2(size)), size - 1) / int(u_FroxelLocalClusters.x);
#endif
	ivec2 tiles = ivec2(u_FroxelLocalClusters.yz);
	int words = int(u_FroxelLocalClusters.w);
	int offset = words * ((slice * tiles.y + tile.y) * tiles.x + tile.x);
	return uvec2(texelFetch(u_FPlusIndexMap, offset).r,
		words == 2 ? texelFetch(u_FPlusIndexMap, offset + 1).r : 0u);
}

// GLSL 1.50 has no findLSB; binary search and clear the lowest set bit.
int FroxelLocalNext(inout uvec2 mask)
{
	int base = mask.x != 0u ? 0 : 32;
	uint bits = base == 0 ? mask.x : mask.y;
#if defined(USE_FROXEL_COMPUTE)
	int bit = findLSB(bits);
#else
	uint v = bits;
	int bit = 0;
	if ((v & 65535u) == 0u) { v >>= 16; bit += 16; }
	if ((v & 255u) == 0u) { v >>= 8; bit += 8; }
	if ((v & 15u) == 0u) { v >>= 4; bit += 4; }
	if ((v & 3u) == 0u) { v >>= 2; bit += 2; }
	if ((v & 1u) == 0u) bit++;
#endif
	if (base == 0) mask.x = bits & (bits - 1u);
	else mask.y = bits & (bits - 1u);
	return base + bit;
}

// FX particle media (tr_volparticle.cpp, injection and debug views only), most important first. Per
// slice a packed list of the particles that overlap it: header = first pool entry | count << 16,
// pool = 16 bit particle indices.
layout(std140) uniform VolumetricParticles
{
	vec4 u_FroxelParticleParams;										// count, fade start, 1 / fade length, history floor
	vec4 u_FroxelParticleCenter[MAX_GPU_VOL_PARTICLES];				// xyz, w: extinction (0: gone this frame)
	vec4 u_FroxelParticleInvExtent[MAX_GPU_VOL_PARTICLES];			// 1 / extent per world axis, w: inner | g (FroxelParticleInner)
	vec4 u_FroxelParticleColor[MAX_GPU_VOL_PARTICLES];				// rgb albedo, w: previous extinction
	vec4 u_FroxelParticlePrevCenter[MAX_GPU_VOL_PARTICLES];			// previous frame, w: changed (0/1) + 2 * (emission slot + 1)
	vec4 u_FroxelParticlePrevInvExtent[MAX_GPU_VOL_PARTICLES];		// previous frame, w: inner | g
	ivec4 u_FroxelParticleSlices[FROXEL_MAX_SLICES / 4];				// slice headers
	ivec4 u_FroxelParticleIndex[VOL_PARTICLE_POOL / 8];				// index pool, 2 per int
	vec4 u_FroxelParticleEmission[MAX_GPU_EMISSIVE_PARTICLES];		// rgb emission per unit at the center
};

#if defined(FROXEL_PARTICLE_STORAGE_BINDING)
layout(std430, binding = FROXEL_PARTICLE_STORAGE_BINDING) readonly buffer FroxelParticleStorage
{
	vec4 s_FroxelParticles[];
};
#define FROXEL_PARTICLE_FIELD(i, field, legacy) s_FroxelParticles[FROXEL_MAX_SLICES + 5 * (i) + (field)]
#else
#define FROXEL_PARTICLE_FIELD(i, field, legacy) legacy[i]
#endif

// the fields packed into u_FroxelParticlePrevCenter[i].w
bool FroxelParticleChanged(in float w)
{
	return mod(w, 2.0) > 0.5;
}

// emission slot of a particle, -1 = not emissive
int FroxelParticleEmissionSlot(in float w)
{
	return int(floor(w * 0.5 + 0.25)) - 1;
}

// the fields packed into u_FroxelParticleInvExtent[i].w (R_VolParticlePackInner):
// round(inner * 255) + 0.001 + 0.998 * (g + 1) / 2
float FroxelParticleInner(in float w)
{
	return floor(w) * (1.0 / 255.0);
}

float FroxelParticleAnisotropy(in float w)
{
	return clamp((fract(w) - 0.001) / 0.998 * 2.0 - 1.0, -0.9, 0.9);
}
#endif

uniform sampler3D u_FroxelVolume;
uniform sampler2D u_FroxelTail;
#if defined(USE_FROXEL_RGB)
uniform sampler3D u_FroxelTransmittance;
#endif

// 0 = legacy fog, 1 = froxel volume lookup, 2 = none (the composite applied it); RGB extinction:
// 3 = RGB lookup (fog pass: its transmittance multiply draw), 4 = the in-scattering add draw of the
// fog pass
uniform int u_FroxelFogMode;

// Sprite particle lighting (r_particleLighting). u_ParticleLightVolume (R11G11B10F 3D, the froxel grid)
// holds the light arriving at the froxel center, without extinction and albedo: baked + sun +
// dynamic lights, with the shadows, attenuation and phase (towards the camera) of the fog.
// Injection: u_ParticleLight x = write it, y = debug term (0 all, 2 baked, 3 sun, 4 dynamic).
// generic.glsl: x = gain, y = floor, z = max gain, w = mix (0 off, 2 / 3 classification tint).
uniform sampler3D u_ParticleLightVolume;
uniform vec4 u_ParticleLight;
uniform float u_ParticleLightSplit;	// r_particleLightingCompare 1: unlit left of this window x

#define FROXEL_DEPTH_HACK_MAX 0.3001

// view depth of the slice coordinate w (0 = camera, 1 = far). Slice 0 spans [0, B(1)] linearly, as its
// integration domain (the camera to B(1)); the others are exponential, B(k) = near * (far / near)^(k / N).
float FroxelWToDepth(in float w)
{
	float s = w * u_FroxelGridSize.z;
	float firstBoundary = u_FroxelSliceParams.x * exp2(u_FroxelSliceParams.z / u_FroxelGridSize.z);
	if (s <= 1.0)
		return max(s, 0.0) * firstBoundary;
	return u_FroxelSliceParams.x * exp2(w * u_FroxelSliceParams.z);
}

// slice coordinate of the view depth d (inverse of FroxelWToDepth)
float FroxelDepthToW(in float d)
{
	float firstBoundary = u_FroxelSliceParams.x * exp2(u_FroxelSliceParams.z / u_FroxelGridSize.z);
	if (d <= firstBoundary)
		return max(d, 0.0) / firstBoundary / u_FroxelGridSize.z;
	return log2(d / u_FroxelSliceParams.x) / u_FroxelSliceParams.z;
}

// Henyey-Greenstein phase function times 4 pi: 1 for isotropic scattering (g = 0), so the anisotropy
// redistributes the scattered light without changing its average. cosTheta: angle between the light
// propagation direction and the direction towards the camera.
float FroxelPhase(in float g, in float cosTheta)
{
	float g2 = g * g;
	float denom = max(1.0 + g2 - 2.0 * g * cosTheta, 1e-4);
	return (1.0 - g2) / (denom * sqrt(denom));
}

// Density (0..1) of a local fog volume at p. rows: world to unit local space (q = rows * p), the
// shape is the unit sphere or the unit cube. The density fades out between the inner shell and the
// boundary with a smoothstep: value and slope are 0 at the boundary, so the edge is never hard. The
// box multiplies the fades of its three axes, which also rounds its corners.
float FroxelLocalShapeDensity(in vec4 rx, in vec4 ry, in vec4 rz, in float shape, in float inner,
	in float invWidth, in vec3 p)
{
	vec3 q = vec3(dot(rx.xyz, p) + rx.w, dot(ry.xyz, p) + ry.w, dot(rz.xyz, p) + rz.w);
	if (shape < 0.5)
	{
		float r2 = dot(q, q);
		if (r2 >= 1.0)
			return 0.0;
		if (r2 <= inner * inner)
			return 1.0;
		float t = clamp((sqrt(r2) - inner) * invWidth, 0.0, 1.0);
		return 1.0 - t * t * (3.0 - 2.0 * t);
	}

	vec3 a = abs(q);
	if (max(a.x, max(a.y, a.z)) >= 1.0)
		return 0.0;
	if (max(a.x, max(a.y, a.z)) <= inner)
		return 1.0;
	vec3 t = clamp((a - vec3(inner)) * invWidth, 0.0, 1.0);
	vec3 f = 1.0 - t * t * (3.0 - 2.0 * t);
	return f.x * f.y * f.z;
}

// A shaft uses its actual BSP half-spaces. Their normals point inward.
bool FroxelShaftClip(in vec4 shape, in vec3 origin, in vec3 ray, inout float enter, inout float leave)
{
	int first = int(shape.y);
	int last = first + int(shape.z);
	for (int i = first; i < last; ++i)
	{
		vec4 plane = u_FroxelLocalShafts[i];
		float offset = dot(plane, vec4(origin, 1.0));
		float slope = dot(plane.xyz, ray);
		if (abs(slope) < 1e-6)
		{
			if (offset < 0.0)
				return false;
			continue;
		}
		float depth = -offset / slope;
		if (slope > 0.0)
			enter = max(enter, depth);
		else
			leave = min(leave, depth);
		if (leave <= enter)
			return false;
	}
	return true;
}

// p is world space for point sampling and view-origin-relative for interval sampling.
float FroxelShaftWeight(in vec4 shape, in vec3 p, in float baseGain)
{
	int first = int(shape.y);
	int last = first + int(shape.z);
	vec4 point = vec4(p, 1.0);
	float edgeWidth = shape.w == 0.0 ? 12.0 : abs(shape.w);
	float edge = edgeWidth;
	for (int i = first; i < last; ++i)
	{
		float distance = dot(u_FroxelLocalShafts[i], point);
		if (distance <= 0.0)
			return 0.0;
		edge = min(edge, distance);
	}
	float gradient = clamp(dot(u_FroxelLocalShafts[first - 1], point), 0.0, 1.0);
	float remaining = 1.0 - gradient;
	// A narrow lens needs more emission per unit near its mouth to make up for
	// the short path through it. Keep the added light away from the wide end.
	float ramp = baseGain > 1.0 ? mix(0.2, baseGain, remaining * remaining * remaining) : mix(1.0, 0.2, gradient);
	return smoothstep(0.0, edgeWidth, edge) * ramp;
}

// local volumes fade out before the last slice: the tail beyond far (FroxelTailMedium) does not
// contain them, so they must not end with a hard cut at far
float FroxelLocalFade(in float viewDepth)
{
	float t = clamp((viewDepth - u_FroxelLocalParams.y) * u_FroxelLocalParams.z, 0.0, 1.0);
	return 1.0 - t * t * (3.0 - 2.0 * t);
}

#if defined(USE_FROXEL_PARTICLES)
// Density (0..1) of an FX particle proxy at p: an ellipsoid along the world axes (invExtent.xyz), full
// density inside the inner shell (FroxelParticleInner(invExtent.w)), smoothstep to 0 at the boundary.
float FroxelParticleDensity(in vec3 center, in vec4 invExtent, in vec3 p)
{
	vec3 q = (p - center) * invExtent.xyz;
	float r2 = dot(q, q);
	if (r2 >= 1.0)
		return 0.0;
	float inner = FroxelParticleInner(invExtent.w);
	if (r2 <= inner * inner)
			return 1.0;
		float t = clamp((sqrt(r2) - inner) / max(1.0 - inner, 1e-3), 0.0, 1.0);
	return 1.0 - t * t * (3.0 - 2.0 * t);
}

ivec2 FroxelParticleSliceRange(in int slice)
{
	// max: the compute tail pass calls the inject with slice -1 (see liquidSlice in FroxelMedium)
	int s = max(slice, 0);
#if defined(FROXEL_PARTICLE_STORAGE_BINDING)
	return ivec2(s_FroxelParticles[s].xy);
#else
	int header = u_FroxelParticleSlices[s >> 2][s & 3];
	return ivec2(header & 0xffff, header >> 16);
#endif
}

int FroxelParticlePoolIndex(in int entry)
{
#if defined(FROXEL_PARTICLE_STORAGE_BINDING)
	int base = FROXEL_MAX_SLICES + 5 * int(u_FroxelParticleParams.x);
	return int(s_FroxelParticles[base + (entry >> 2)][entry & 3]);
#else
	return (u_FroxelParticleIndex[entry >> 3][(entry >> 1) & 3] >> ((entry & 1) * 16)) & 0xffff;
#endif
}

// as FroxelLocalFade
float FroxelParticleFade(in float viewDepth)
{
	float t = clamp((viewDepth - u_FroxelParticleParams.y) * u_FroxelParticleParams.z, 0.0, 1.0);
	return 1.0 - t * t * (3.0 - 2.0 * t);
}
#endif

#if defined(USE_FROXEL_NOISE)
// Density noise (r_volumetricFogNoise): a tiling 64^3 texture sampled in world space, r = macro field,
// g = detail field, both uniformly distributed (histogram equalized). The modulation
//   f(n; c) = (1 + c) n^c
// has a mean of 1 for any contrast c; N(lod) removes the deviation of the filtered texture per mip level.
uniform sampler3D u_FroxelNoise;

// table of 16 values at lod 0, 0.5, ..., 7.5
float FroxelNoiseNorm(in vec4 t0, in vec4 t1, in vec4 t2, in vec4 t3, in float lod)
{
	float l = clamp(lod, 0.0, 6.0) * 2.0;
	int i = int(l);
	vec4 a = (i < 4) ? t0 : ((i < 8) ? t1 : ((i < 12) ? t2 : t3));
	int j = i + 1;
	vec4 b = (j < 4) ? t0 : ((j < 8) ? t1 : ((j < 12) ? t2 : t3));
	return mix(a[i & 3], b[j & 3], l - float(i));
}

float FroxelNoiseContrast(in float n, in float c)
{
	n = max(n, 1e-4);
	// Uniform branches: the default contrast needs no transcendental operation.
	if (c == 1.0)
		return 2.0 * n;
	if (c == 2.0)
		return 3.0 * n * n;
	return (1.0 + c) * pow(n, c);
}

// density modulation m(p), world anchored. viewDepth selects the mip level from the slice thickness
// (0: the finest level).
float FroxelNoiseModulation(in vec3 p, in float viewDepth)
{
	// World ray length = viewDepth * rayScale; no division by viewDepth is needed.
	// The debug surface view passes zero to request the finest mip.
	float worldFootprint = (viewDepth > 0.0) ? length(p - u_FroxelViewOrigin.xyz) * u_FroxelNoiseLod.z : 0.0;
	float footprint = log2(max(worldFootprint, 1e-6));
	float m = 1.0;

	float macroContrast = u_FroxelNoiseParams.z;
	if (macroContrast > 0.0)
	{
		float lod = max(footprint + u_FroxelNoiseLod.x, 0.0);
		vec3 uvw = p * u_FroxelNoiseParams.x - u_FroxelNoiseMacroOffset.xyz;
		float n = textureLod(u_FroxelNoise, uvw, lod).r;
		m *= FroxelNoiseContrast(n, macroContrast) *
			FroxelNoiseNorm(u_FroxelNoiseNormMacro[0], u_FroxelNoiseNormMacro[1],
				u_FroxelNoiseNormMacro[2], u_FroxelNoiseNormMacro[3], lod);
	}

	float detailContrast = u_FroxelNoiseParams.w;
	if (detailContrast > 0.0)
	{
		// rotated by 30 degrees around z and offset: the two tiles share no axis or origin
		float lod = max(footprint + u_FroxelNoiseLod.y, 0.0);
		vec3 q = p * u_FroxelNoiseParams.y;
		q.xy = vec2(0.8660254 * q.x - 0.5 * q.y, 0.5 * q.x + 0.8660254 * q.y);
		vec3 uvw = q + vec3(0.37, 0.61, 0.23) - u_FroxelNoiseDetailOffset.xyz;
		float n = textureLod(u_FroxelNoise, uvw, lod).g;
		m *= FroxelNoiseContrast(n, detailContrast) *
			FroxelNoiseNorm(u_FroxelNoiseNormDetail[0], u_FroxelNoiseNormDetail[1],
				u_FroxelNoiseNormDetail[2], u_FroxelNoiseNormDetail[3], lod);
	}

	return m;
}
#endif

// Integral of exp(-h / H) along a path of length len whose height above the base goes from h0 to h1
// (a straight segment): H / k * (exp(-h0 / H) - exp(-h1 / H)), k = (h1 - h0) / len. Nearly level
// segments use the midpoint (the difference would cancel).
float FroxelExpIntegral(in float h0, in float h1, in float len, in float invFalloff)
{
	float dh = (h1 - h0) * invFalloff;
	if (abs(dh) < 1e-3)
		return len * exp(-0.5 * (h0 + h1) * invFalloff);
	return len / dh * (exp(-h0 * invFalloff) - exp(-h1 * invFalloff));
}

// Integral of min(exp(-h / H), maxScale) along a segment of length len whose height above the base
// goes from h0 to h1: capped (constant) below hCap, exponential above.
float FroxelHeightCappedIntegral(in float h0, in float h1, in float len)
{
	float invFalloff = u_FroxelHeightFog.z;
	float maxScale = exp(u_FroxelHeightFog.w);
	if (invFalloff <= 0.0)
		return len * min(1.0, maxScale);
	float hCap = -u_FroxelHeightFog.w / invFalloff;
	float lo = min(h0, h1);
	float hi = max(h0, h1);
	float integral;
	if (lo >= hCap)
		integral = FroxelExpIntegral(h0, h1, len, invFalloff);
	else if (hi <= hCap)
		integral = len * maxScale;
	else
	{
		float capLen = len * (hCap - lo) / (hi - lo);
		integral = capLen * maxScale + FroxelExpIntegral(hCap, hi, len - capLen, invFalloff);
	}
	return integral;
}

// the part [t.x, t.y] of the unit parameter range where a height h0 + dh * t is inside [lo, hi]
// (empty when t.x >= t.y)
vec2 FroxelHeightBand(in float h0, in float dh, in float lo, in float hi)
{
	if (abs(dh) < 1e-6)
		return (h0 >= lo && h0 <= hi) ? vec2(0.0, 1.0) : vec2(1.0, 0.0);
	float ta = (lo - h0) / dh;
	float tb = (hi - h0) / dh;
	return clamp(vec2(min(ta, tb), max(ta, tb)), 0.0, 1.0);
}

// Optical depth of the height fog along the segment a -> b (length len), the density of the
// injection (FroxelHeightExtinction): sigma0 * min(exp(-h / H), maxScale) * (1 - smoothstep(fade, top, h)).
// Below the fade: analytic. Inside the fade: 3 point Gauss-Legendre along the segment (exact for the
// cubic of the smoothstep times a polynomial of degree 2; the exponential changes by at most e there,
// since the fade is at most one falloff wide). Above the top: nothing.
float FroxelHeightOpticalDepth(in vec3 a, in vec3 b, in float len)
{
	float h0 = a.z - u_FroxelHeightFog.y;
	float h1 = b.z - u_FroxelHeightFog.y;
	// Avoid exponentials for segments entirely above the finite ceiling.
	if (u_FroxelHeightFogTop.x > 0.0 && min(h0, h1) >= u_FroxelHeightFogTop.x)
		return 0.0;

	if (u_FroxelHeightFogTop.x <= 0.0)
		return u_FroxelHeightFog.x * FroxelHeightCappedIntegral(h0, h1, len);

	float fade = u_FroxelHeightFogColor.w;
	float top = u_FroxelHeightFogTop.x;
	float dh = h1 - h0;
	// A horizontal segment on the fade boundary belongs to only one band.
	if (abs(dh) < 1e-6)
		return u_FroxelHeightFog.x * len * exp(min(-h0 * u_FroxelHeightFog.z, u_FroxelHeightFog.w)) *
			(1.0 - smoothstep(fade, top, h0));
	float integral = 0.0;

	vec2 below = FroxelHeightBand(h0, dh, -1e20, fade);
	if (below.x < below.y)
		integral += FroxelHeightCappedIntegral(h0 + dh * below.x, h0 + dh * below.y, len * (below.y - below.x));

	vec2 band = FroxelHeightBand(h0, dh, fade, top);
	if (band.x < band.y)
	{
		float mid = 0.5 * (band.x + band.y);
		float halfWidth = 0.5 * (band.y - band.x);
		vec3 t = mid + halfWidth * vec3(-0.7745967, 0.0, 0.7745967);
		vec3 h = h0 + dh * t;
		vec3 f = exp(min(-h * u_FroxelHeightFog.z, vec3(u_FroxelHeightFog.w))) *
			(1.0 - smoothstep(vec3(fade), vec3(top), h));
		integral += len * halfWidth * dot(f, vec3(5.0, 8.0, 5.0) / 9.0);
	}

	return u_FroxelHeightFog.x * integral;
}

// The medium beyond the slices, along the segment a -> b (direction dir, length len), analytic:
// the BSP fog volumes clipped to their bounds and visible side, and the height fog. rgb: optical
// depth weighted albedo, a: optical depth. The local fog volumes have faded out before far.
vec4 FroxelTailMedium(in vec3 a, in vec3 dir, in float len)
{
	int debugView = int(u_FroxelDebugParams.x);
	vec4 result = vec4(0.0);

	bool rainDebug = debugView >= 71 && debugView <= 74;
	if (u_FroxelHeightFog.x > 0.0 && debugView != 11 && debugView != 16 && !rainDebug)
	{
		float tau = FroxelHeightOpticalDepth(a, a + dir * len, len);
		result += vec4(u_FroxelHeightFogColor.rgb * tau, tau);
	}

	// only the fogs that reach beyond far (CPU culled, u_FroxelTailFogs)
	int numFogs = (debugView == 12 || debugView == 16 || rainDebug) ? 0 : u_FroxelTailFogs.y;
	vec3 invDir = 1.0 / mix(dir, vec3(1e-8), lessThan(abs(dir), vec3(1e-8)));
	for (int i = 0; i < numFogs; i++)
	{
		if (((u_FroxelTailFogs.x >> i) & 1) == 0)
			continue;

		// slab test of the bounds
		vec3 t0 = (u_FroxelFogMins[i].xyz - a) * invDir;
		vec3 t1 = (u_FroxelFogMaxs[i].xyz - a) * invDir;
		vec3 tMin = min(t0, t1);
		vec3 tMax = max(t0, t1);
		float enter = max(max(max(tMin.x, tMin.y), tMin.z), 0.0);
		float leave = min(min(min(tMax.x, tMax.y), tMax.z), len);
		if (enter >= leave)
			continue;

		// the visible side of the fog plane (inFog of CalcFog): dot(p, n) - dist >= 0
		if (u_FroxelFogMins[i].w > 0.5)
		{
			vec4 plane = u_FroxelFogPlane[i];
			float f0 = dot(a, plane.xyz) - plane.w;
			float k = dot(dir, plane.xyz);
			if (abs(k) < 1e-8)
			{
				if (f0 < 0.0)
					continue;
			}
			else if (k > 0.0)
				enter = max(enter, -f0 / k);
			else
				leave = min(leave, -f0 / k);
			if (enter >= leave)
				continue;
		}

		vec4 fog = u_FroxelFogColor[i];
		float tau = fog.a * (leave - enter);
		result += vec4(fog.rgb * tau, tau);
	}

	return result;
}

// Reconstruct the low-resolution field with a cubic B-spline in XY. Trilinear
// magnification exposes the froxel lattice around narrow sun shafts and bright,
// short-lived lights. Positive cubic weights smooth those cell boundaries without
// ringing (negative light or transmittance above 1). Pair adjacent weights so four
// hardware trilinear taps cover the 4x4 footprint; Z stays linear between the
// integrated slice boundaries. Do not use this on temporal history: repeated
// spatial filtering there would diffuse the volume every frame.
vec4 FroxelSampleVolume(in sampler3D volume, in vec3 coord)
{
	vec2 size = vec2(textureSize(volume, 0).xy);
	vec2 p = coord.xy * size - 0.5;
	vec2 cell = floor(p);
	vec2 f = p - cell;
	vec2 inv = 1.0 - f;
	vec2 w0 = inv * inv * inv / 6.0;
	vec2 w1 = (3.0 * f * f * f - 6.0 * f * f + 4.0) / 6.0;
	vec2 w2 = (-3.0 * f * f * f + 3.0 * f * f + 3.0 * f + 1.0) / 6.0;
	vec2 w3 = f * f * f / 6.0;
	vec2 g0 = w0 + w1;
	vec2 g1 = w2 + w3;
	vec2 h0 = (cell - 0.5 + w1 / g0) / size;
	vec2 h1 = (cell + 1.5 + w3 / g1) / size;
	vec4 row0 = mix(texture(volume, vec3(h0, coord.z)),
		texture(volume, vec3(h1.x, h0.y, coord.z)), g1.x);
	vec4 row1 = mix(texture(volume, vec3(h0.x, h1.y, coord.z)),
		texture(volume, vec3(h1, coord.z)), g1.x);
	return mix(row0, row1, g1.y);
}

// In-scattering (rgb) and transmittance (a) between the camera and the view depth d of worldPos,
// along the ray through uv (froxel volume texture coordinates). rayScale: path length per unit of
// view depth.
vec4 FroxelLookup(in vec2 uv, in float d, in float rayScale, in vec3 worldPos)
{
	float numSlices = u_FroxelGridSize.z;
	float farZ = u_FroxelSliceParams.y;
	float firstBoundary = FroxelWToDepth(1.0 / numSlices);

	float dc = clamp(d, 0.0, farZ);
	// texel k holds the value at B(k + 1)
	float b = FroxelDepthToW(max(dc, firstBoundary)) * numSlices;
	vec4 fog = FroxelSampleVolume(u_FroxelVolume, vec3(uv, (b - 0.5) / numSlices));

	// the first slice starts at the camera
	if (dc < firstBoundary)
		fog = mix(vec4(0.0, 0.0, 0.0, 1.0), fog, dc / firstBoundary);

	// beyond the slices: the media between far and d (bounded fog volumes end or begin there), lit
	// by the light at the far side of the volume (u_FroxelTail, without albedo). Nothing beyond far
	// is seen through an opaque volume: dense fog maps skip the tail loop.
	if (d > farZ && fog.a > FROXEL_TAIL_MIN_TRANSMITTANCE)
	{
		vec3 toPos = worldPos - u_FroxelViewOrigin.xyz;
		vec3 a = u_FroxelViewOrigin.xyz + toPos * (farZ / d);
		float len = (d - farZ) * rayScale;
		vec4 medium = FroxelTailMedium(a, toPos / max(length(toPos), 1e-6), len);
		if (medium.a > 0.0)
		{
			vec3 light = texture(u_FroxelTail, uv).rgb;
			float t = exp(-medium.a);
			fog.rgb += fog.a * (medium.rgb / medium.a) * light * (1.0 - t);
			fog.a *= t;
		}
	}

	return fog;
}

#if defined(USE_FROXEL_RGB)
// FroxelTailMedium per channel: returns the scattering optical depth sum albedo_i * tau_i.rgb,
// tau: the optical depth sum tau_i.rgb (tau_i.rgb = c_i.rgb * tau_i)
vec3 FroxelTailMediumRGB(in vec3 a, in vec3 dir, in float len, out vec3 tau)
{
	int debugView = int(u_FroxelDebugParams.x);
	vec3 scatter = vec3(0.0);
	tau = vec3(0.0);

	bool rainDebug = debugView >= 71 && debugView <= 74;
	if (u_FroxelHeightFog.x > 0.0 && debugView != 11 && debugView != 16 && !rainDebug)
	{
		vec3 t = FroxelHeightOpticalDepth(a, a + dir * len, len) * u_FroxelHeightFogTop.yzw;
		scatter += u_FroxelHeightFogColor.rgb * t;
		tau += t;
	}

	int numFogs = (debugView == 12 || debugView == 16 || rainDebug) ? 0 : u_FroxelTailFogs.y;
	vec3 invDir = 1.0 / mix(dir, vec3(1e-8), lessThan(abs(dir), vec3(1e-8)));
	for (int i = 0; i < numFogs; i++)
	{
		if (((u_FroxelTailFogs.x >> i) & 1) == 0)
			continue;

		vec3 t0 = (u_FroxelFogMins[i].xyz - a) * invDir;
		vec3 t1 = (u_FroxelFogMaxs[i].xyz - a) * invDir;
		vec3 tMin = min(t0, t1);
		vec3 tMax = max(t0, t1);
		float enter = max(max(max(tMin.x, tMin.y), tMin.z), 0.0);
		float leave = min(min(min(tMax.x, tMax.y), tMax.z), len);
		if (enter >= leave)
			continue;

		if (u_FroxelFogMins[i].w > 0.5)
		{
			vec4 plane = u_FroxelFogPlane[i];
			float f0 = dot(a, plane.xyz) - plane.w;
			float k = dot(dir, plane.xyz);
			if (abs(k) < 1e-8)
			{
				if (f0 < 0.0)
					continue;
			}
			else if (k > 0.0)
				enter = max(enter, -f0 / k);
			else
				leave = min(leave, -f0 / k);
			if (enter >= leave)
				continue;
		}

		vec4 fog = u_FroxelFogColor[i];
		vec3 t = fog.a * (leave - enter) * u_FroxelFogMedium[i].yzw;
		scatter += fog.rgb * t;
		tau += t;
	}

	return scatter;
}

// (1 - exp(-x)) / x per channel, the series below 0.05 (as the integration)
vec3 FroxelPhi(in vec3 x, in vec3 t)
{
	vec3 series = 1.0 - x * (1.0 / 2.0 - x * (1.0 / 6.0 - x * (1.0 / 24.0 - x * (1.0 / 120.0))));
	return mix((1.0 - t) / max(x, vec3(1e-20)), series, lessThan(x, vec3(0.05)));
}

// FroxelLookup with a transmittance per channel: returns the in-scattering, T = T.rgb
vec3 FroxelLookupRGB(in vec2 uv, in float d, in float rayScale, in vec3 worldPos, out vec3 T)
{
	float numSlices = u_FroxelGridSize.z;
	float farZ = u_FroxelSliceParams.y;
	float firstBoundary = FroxelWToDepth(1.0 / numSlices);

	float dc = clamp(d, 0.0, farZ);
	float b = FroxelDepthToW(max(dc, firstBoundary)) * numSlices;
	vec3 coord = vec3(uv, (b - 0.5) / numSlices);
	vec3 S = FroxelSampleVolume(u_FroxelVolume, coord).rgb;
	T = FroxelSampleVolume(u_FroxelTransmittance, coord).rgb;

	if (dc < firstBoundary)
	{
		float f = dc / firstBoundary;
		S *= f;
		T = mix(vec3(1.0), T, f);
	}

	// beyond the slices: the media between far and d per channel, S += T * light * (sigma_s / sigma_t)
	// * (1 - exp(-tau)) = T * light * scatter * phi(tau), T *= exp(-tau)
	if (d > farZ && max(max(T.r, T.g), T.b) > FROXEL_TAIL_MIN_TRANSMITTANCE)
	{
		vec3 toPos = worldPos - u_FroxelViewOrigin.xyz;
		vec3 a = u_FroxelViewOrigin.xyz + toPos * (farZ / d);
		float len = (d - farZ) * rayScale;
		vec3 tau;
		vec3 scatter = FroxelTailMediumRGB(a, toPos / max(length(toPos), 1e-6), len, tau);
		if (any(greaterThan(tau, vec3(0.0))) || any(greaterThan(scatter, vec3(0.0))))
		{
			vec3 light = texture(u_FroxelTail, uv).rgb;
			vec3 t = exp(-tau);
			S += T * light * scatter * FroxelPhi(tau, t);
			T *= t;
		}
	}

	return S;
}
#endif

// light of the particle light field at worldPos (froxel texel centers: slice k at w = (k + 0.5) / N)
vec3 ParticleLightLookup(in vec3 worldPos)
{
	vec4 clip = u_FroxelViewProjection * vec4(worldPos, 1.0);
	if (clip.w <= 0.0)
		return vec3(0.0);
	vec2 uv = clamp((clip.xy / clip.w) * 0.5 + 0.5, 0.0, 1.0);
	float d = dot(worldPos - u_FroxelViewOrigin.xyz, u_FroxelViewForward.xyz);
	float w = FroxelDepthToW(clamp(d, 0.0, u_FroxelSliceParams.y));
	return FroxelSampleVolume(u_ParticleLightVolume, vec3(uv, w)).rgb;
}

// In-scattering (rgb) and transmittance (a) between the camera and worldPos
vec4 FroxelFog(in vec3 worldPos)
{
	vec4 clip = u_FroxelViewProjection * vec4(worldPos, 1.0);
	if (clip.w <= 0.0)
		return vec4(0.0, 0.0, 0.0, 1.0);

	vec2 uv = (clip.xy / clip.w) * 0.5 + 0.5;
	vec3 toPos = worldPos - u_FroxelViewOrigin.xyz;
	float d = dot(toPos, u_FroxelViewForward.xyz);
	float rayScale = length(toPos) / max(d, 1e-3);

	// a frozen volume (r_volumetricFogFreeze) only covers its own frustum
	if (u_FroxelDebugParams.z > 0.5 && (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))))
		return vec4(0.0, 0.0, 0.0, 1.0);

	return FroxelLookup(clamp(uv, 0.0, 1.0), d, rayScale, worldPos);
}

#if defined(USE_FROXEL_RGB)
// In-scattering between the camera and worldPos, T = the transmittance per channel
vec3 FroxelFogRGB(in vec3 worldPos, out vec3 T)
{
	T = vec3(1.0);
	vec4 clip = u_FroxelViewProjection * vec4(worldPos, 1.0);
	if (clip.w <= 0.0)
		return vec3(0.0);

	vec2 uv = (clip.xy / clip.w) * 0.5 + 0.5;
	vec3 toPos = worldPos - u_FroxelViewOrigin.xyz;
	float d = dot(toPos, u_FroxelViewForward.xyz);
	float rayScale = length(toPos) / max(d, 1e-3);

	if (u_FroxelDebugParams.z > 0.5 && (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))))
		return vec3(0.0);

	return FroxelLookupRGB(clamp(uv, 0.0, 1.0), d, rayScale, worldPos, T);
}
#endif

// World position of the depth buffer sample at render target coordinates tc. The first person view
// model (depth hack range) is moved back to its real depth, the sky is at the sky distance.
vec3 FroxelSceneWorldPosition(in vec2 tc, in float depth)
{
	vec2 ndc = (tc - u_FroxelViewport.xy) / u_FroxelViewport.zw * 2.0 - 1.0;

	if (depth >= 1.0)
	{
		vec4 farPoint = u_FroxelInvViewProjection * vec4(ndc, 1.0, 1.0);
		vec3 dir = farPoint.xyz / farPoint.w - u_FroxelViewOrigin.xyz;
		dir /= max(dot(dir, u_FroxelViewForward.xyz), 1e-6);
		return u_FroxelViewOrigin.xyz + dir * u_FroxelSliceParams.w;
	}

	if (depth <= FROXEL_DEPTH_HACK_MAX)
		depth /= 0.3;

	vec4 p = u_FroxelInvViewProjection * vec4(ndc, depth * 2.0 - 1.0, 1.0);
	return p.xyz / p.w;
}
#endif
