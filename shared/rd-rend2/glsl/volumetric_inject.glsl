/*[Vertex]*/
// every slice in one instanced draw: instance k = slice u_FroxelSlice + k (u_FroxelSlice -1: the tail
// pass, one instance, not layered)
uniform int u_FroxelSlice;
flat out int var_VertexSlice;

void main()
{
	vec2 position = vec2(2.0 * float(gl_VertexID & 2) - 1.0, 4.0 * float(gl_VertexID & 1) - 1.0);
	gl_Position = vec4(position, 0.0, 1.0);
	var_VertexSlice = u_FroxelSlice + gl_InstanceID;
}

/*[Geometry]*/
layout(triangles) in;
layout(triangle_strip, max_vertices = 3) out;

flat in int var_VertexSlice[];
flat out int var_Slice;

void main()
{
	for (int i = 0; i < 3; i++)
	{
		gl_Layer = max(var_VertexSlice[0], 0);
		gl_Position = gl_in[i].gl_Position;
		var_Slice = var_VertexSlice[0];
		EmitVertex();
	}
	EndPrimitive();
}

/*[Fragment]*/
#if defined(FROXEL_NORMAL_VIEW)
#define FROXEL_DEBUG_VIEW 0
#else
#define FROXEL_DEBUG_VIEW int(u_FroxelDebugParams.x)
#endif
// Froxel fog injection (tr_volumetric.cpp): one slice of the froxel volume per draw.
//
// out_Color    RGBA16F  rgb = emission (extinction * albedo * light) of the baked light and the
//                       sun, a = extinction; temporally filtered with the reprojected history
// out_Dynamic  R11G11B10F  emission of the dynamic lights, this frame only (no history, so moving
//                       sabers, bolts and explosions leave no trails)
//
// Media: the BSP fog volumes (axial bounds + the plane of their visible side), extinction and color
// as the legacy volumetric fog, plus the optional height fog (r_volumetricFogHeight*, off by default)
// whose extinction depends on world z, plus the local fog volumes (soft analytic ellipsoids / boxes,
// tr_fogvolume.cpp) listed for this slice, plus the FX particle media. Extinctions add; each medium
// scatters with its own albedo and Henyey-Greenstein g (FroxelMediumSample: up to 3 phase lobes,
// one per distinct g; media without their own g use r_volumetricFogAnisotropy). Without any of
// them there is no medium. The selected media (r_volumetricFogNoise) are multiplied by the world space
// density noise m(p) (mean 1): only the extinction changes, the light does not.
//
// Liquids (r_volumetricWater, USE_LIQUIDS, glsl/liquid_common.glsl): the water / slime / lava brushes of
// the map listed for this slice. Their extinction is the covered fraction of the froxel's depth along
// its ray (exact clip of the convex brushes), so the froxel cut by a water surface integrates its
// share of the water. The sun under a liquid passes the liquid above the froxel (exact path length to
// the surface, rgb transmittance and caustics). Sun and the directional share of reconstructed baked
// light can be enabled independently. Dynamic lights reaching a froxel in a liquid are absorbed by the
// liquid between them (same switch as the sun path, no caustic). Local-light caustics stay
// receiver-side: a Jacobian per light per froxel would multiply the liquid brush loop.
//
// Light (the phase function is 4 pi HG, 1 = isotropic, per lobe of the medium):
//   baked   light grid without the sun (isotropic, legacy brightness)
//   sun     inside the cascaded shadow maps: realtime sun radiance * shadow * phase, beyond them (and
//           where the cascades see no sun in the whole light grid cell) the baked sun part of the
//           light grid * phase
//   dynamic the lights of the froxel's cluster (CPU binned per tile and slice, R_VolumetricBuildLightLists)
//           * attenuation * phase * its shadow map
//
// out_ParticleLight  R11G11B10F  (r_particleLighting, u_ParticleLight.x > 0) the incident light at the
//                       froxel center without extinction and albedo: baked + sun + dynamic, the same
//                       shadows, attenuation and phase as the fog (phase towards the camera: valid for
//                       camera facing sprites seen from this view only). Written in empty space too,
//                       this frame only (no history). Sprite particles are lit with it (generic.glsl).
//
// out_Extinction  RGBA16F  (r_volumetricFogRGBExtinction, USE_FROXEL_RGB) sigma_t.rgb of the media, temporally
//                       filtered like out_Color.a (same weight, same reprojection). Each medium's
//                       sigma_t.rgb = sigma_i * c_i (extinction color, mean 1: out_Color.a stays the scalar
//                       sigma) and its scattering sigma_s.rgb = sigma_t.rgb * albedo.rgb.

uniform sampler3D u_FroxelHistory;
#if defined(USE_FROXEL_RGB)
uniform sampler3D u_FroxelExtinction;	// history of out_Extinction
#endif

#if defined(USE_LIQUIDS)
// the media pass (r_volumetricSelfShadow) is evaluating FroxelMedium: liquids stay out of it while
// the analytic sun path attenuates the sun under them (the self-shadow would count them twice)
bool froxelMediaPass = false;
#endif
uniform sampler3D u_VolumetricStaticGrid;	// non-sun baked baseline B (rgb), sun fraction f (a)
uniform sampler3D u_VolumetricSunGrid;
uniform sampler3D u_FogL2Field;
uniform vec4 u_FogL2Origin;		// center of node 0, inverse uniform step
uniform vec4 u_FogL2Settings;	// mode, photometric conversion relative to the atlas encoding
uniform sampler3D u_VolumetricLegacyGrid;	// merged legacy light grid (debug view 25)
#if defined(USE_SHADOWS2)
uniform sampler2DArray u_ShadowMap;		// raw sun cascade depth
#else
uniform sampler2DArrayShadow u_ShadowMap;	// legacy sun cascades
#endif
uniform sampler2DArrayShadow u_LtcShadowMap; // rectangle visibility, four cached emitter samples
uniform sampler2DArrayShadow u_ShadowMap2;	// dynamic light cube faces, 6 layers per light

#if defined(USE_CLOUD_SHADOWS)
// cloud shadows (r_cloudShadows, tr_clouds.cpp): the clouds' sun transmittance on a ground plane around the
// camera; a point below the clouds slides along the sun onto that plane. u_CloudShadow[0]: centre xy, 1 / extent
// (world units), plane z; [1]: sun xy / sun z, strength, enabled
uniform sampler2D u_CloudShadowMap;
uniform vec4 u_CloudShadow[2];

float CloudShadow(in vec3 position)
{
	if (u_CloudShadow[1].w < 0.5 || FroxelOriginal(RC_CLOUDSHADOWS) || FroxelOriginal(RC_CLOUDS))
		return 1.0;
	vec2 q = position.xy - u_CloudShadow[1].xy * (position.z - u_CloudShadow[0].w);
	vec2 uv = (q - u_CloudShadow[0].xy) * u_CloudShadow[0].z + 0.5;
	float T = textureLod(u_CloudShadowMap, uv, 0.0).r;
	vec2 edge = abs(uv - 0.5);
	float inside = 1.0 - smoothstep(0.42, 0.5, max(edge.x, edge.y));
	return mix(1.0, T, inside * u_CloudShadow[1].z);
}
#endif


#if defined(USE_FROXEL_COMPUTE)
int var_Slice;
#else
flat in int var_Slice;	// slice of this layer, -1 = tail pass
#endif

// dynamic light lists: FROXEL_LIGHT_TEXELS per light (origin, radius | color, shadow cube layer |
// spot axis, cos outer | cos inner, projected spot shadow, cookie layer, cookie roll), and per cluster a header (first entry |
// count << 24) followed by the light indexes
#define FROXEL_LIGHT_TEXELS 5
uniform samplerBuffer u_FPlusLights;
uniform usamplerBuffer u_FPlusGridMap;

struct Light
{
	vec4 origin;
	vec3 color;
	float radius;
	vec4 spot;
	vec4 spot2;
	vec4 physical;
};

layout(std140) uniform Lights
{
	mat4 u_ShadowMvp;
	mat4 u_ShadowMvp2;
	mat4 u_ShadowMvp3;
	vec4 u_ShadowSplits;
	vec4 u_ShadowBlend;
	vec4 u_ShadowTexelSize;
	vec4 u_ShadowDepthSpan;
	vec4 u_ShadowBias;
	vec4 u_ShadowPcss;
	vec4 u_ShadowDebug;
	int u_NumLights;
	Light u_Lights[MAX_DLIGHTS];
	mat4 u_SpotShadowVP[MAX_DLIGHTS];	// spot light shadow views, by shadow slot (layer 6 * slot)
};

// fragment outputs are bound to draw buffers by name (shaderOutputNames, tr_glsl.cpp):
// 0 = out_Color, 1 = out_Glow, 2 = out_SSRNormal
#if defined(USE_FROXEL_COMPUTE)
// Per-invocation results of the shared injection math.
vec4 out_Color, out_Glow, out_SSRNormal;
#else
out vec4 out_Color;
out vec4 out_Glow;
out vec4 out_SSRNormal;
#endif
#define out_Dynamic out_Glow
#define out_ParticleLight out_SSRNormal
#if defined(USE_FROXEL_RGB)
// 3 = out_SSRSpecular
#if defined(USE_FROXEL_COMPUTE)
vec4 out_SSRSpecular;
#else
out vec4 out_SSRSpecular;
#endif
#define out_Extinction out_SSRSpecular
#endif

// Block work lists (r_volumetricFogBlocks, compute only): what this 8x8x1 block of froxels needs. Work
// that no pixel can read is left out, so the frame is the same as with every flag set:
//   LIT     the light and emission of this frame (out_Dynamic, no history). A block behind the depth
//           buffer goes without it, but still updates its history: it is ready when it comes into view
//   SPRITE  a sprite of r_particleLighting may look up the light field here
#define FROXEL_BLOCK_LIT 1u
#define FROXEL_BLOCK_SPRITE 2u
#define FROXEL_BLOCK_TAIL 255u	// slice of the list entries of the tail pass
uint froxelBlockFlags = FROXEL_BLOCK_LIT | FROXEL_BLOCK_SPRITE;

float Luma(in vec3 c)
{
	return dot(c, vec3(0.2126, 0.7152, 0.0722));
}

// froxel coordinates (x, y in froxels, z in slices) to world space
vec3 FroxelWorldPosition(in vec3 froxel)
{
	vec2 ndc = froxel.xy / u_FroxelGridSize.xy * 2.0 - 1.0;
	float d = FroxelWToDepth(froxel.z / u_FroxelGridSize.z);
	vec3 ray = u_FroxelRayForward.xyz + ndc.x * u_FroxelRayRight.xyz + ndc.y * u_FroxelRayUp.xyz;
	return u_FroxelViewOrigin.xyz + ray * d;
}

// Media self-shadow (r_volumetricSelfShadow, u_FroxelSelfShadow): the light reaching a froxel is
// attenuated by exp(-optical depth) of the media between it and the light. The media pass
// (u_ParticleLight.z = 1, RB_VolumetricBuild) writes the extinction of this frame at the froxel
// centers into u_FroxelMedia (R16F, no jitter, no history: moving smoke shadows where it is now);
// the injection marches it along the light ray. Geometry shadows are applied separately.
uniform sampler3D u_FroxelMedia;

// volume texture coordinates of p (texel centers = froxel centers); false outside the volume
bool FroxelMediaCoord(in vec3 p, out vec3 coord)
{
	vec4 clip = u_FroxelViewProjection * vec4(p, 1.0);
	coord = vec3(0.0);
	if (clip.w <= 1e-3 || clip.w > u_FroxelSliceParams.y)
		return false;
	// clip.w = view depth (as the history reprojection)
	coord = vec3(clip.xy / clip.w * 0.5 + 0.5, FroxelDepthToW(clip.w));
	return all(greaterThanEqual(coord.xy, vec2(0.0))) && all(lessThanEqual(coord.xy, vec2(1.0)));
}

// Optical depth of the media along p + dir * t, t in [0, len]: steps samples, one per interval of
// a quadratic spacing (dense near p, where the shadow detail is), jittered inside its interval
// (jitter in [0, 1), the history averages the offsets). The camera relative volume knows nothing
// outside the view frustum and beyond far: where the ray leaves it the march stops and those media
// count as empty. With u_FroxelSelfShadow.w the height fog, known everywhere, is integrated
// analytically from where the march ended up to total (>= len).
float FroxelMediaOpticalDepth(in vec3 p, in vec3 dir, in float len, in float total, in int steps,
	in float jitter)
{
	float tau = 0.0;
	float tEnd = len;
	float invSteps = 1.0 / float(steps);
	float e0 = 0.0;
	for (int i = 0; i < steps; i++)
	{
		float x = float(i + 1) * invSteps;
		float e1 = len * x * x;
		vec3 coord;
		if (!FroxelMediaCoord(p + dir * mix(e0, e1, jitter), coord))
		{
			tEnd = e0;
			break;
		}
		tau += texture(u_FroxelMedia, coord).r * (e1 - e0);
		e0 = e1;
	}

	if (u_FroxelSelfShadow.w > 0.5 && u_FroxelHeightFog.x > 0.0 && total > tEnd)
	{
		vec3 a = p + dir * tEnd;
		tau += FroxelHeightOpticalDepth(a, p + dir * total, total - tEnd);
	}
	return tau;
}

// march offset of a froxel: interleaved gradient noise, rotated every frame with the temporal
// accumulation, the interval centers without it
float FroxelSelfShadowJitter(in ivec2 cell, in int slice, in float temporal)
{
	if (temporal <= 0.0)
		return 0.5;
	vec2 q = vec2(cell) + float(slice) * vec2(5.588238, 3.137);
	float n = fract(52.9829189 * fract(dot(q, vec2(0.06711056, 0.00583715))));
	return fract(n + u_FroxelGridSize.w * 0.61803399);
}

// extinction of the height fog at p, world anchored:
//   sigma0 * min(exp(-(z - base) / falloff), maxScale) * (1 - smoothstep(top - fade, top, z - base))
float FroxelHeightExtinction(in vec3 p)
{
	if (u_FroxelHeightFog.x <= 0.0)
		return 0.0;
	float h = p.z - u_FroxelHeightFog.y;
	if (u_FroxelHeightFogTop.x > 0.0 && h >= u_FroxelHeightFogTop.x)
		return 0.0;
	float extinction = u_FroxelHeightFog.x * exp(min(-h * u_FroxelHeightFog.z, u_FroxelHeightFog.w));
	if (u_FroxelHeightFogTop.x > 0.0)
		extinction *= 1.0 - smoothstep(u_FroxelHeightFogColor.w, u_FroxelHeightFogTop.x, h);
	return extinction;
}

// Average the smooth height profile over the actual integration segment. Keep XY
// jitter (the lighting ray), but not Z jitter: it must not move the slice boundaries.
// y is the extinction threshold for a 1e-5 optical-depth budget over the WHOLE
// column, rather than 1e-5 per slice. Noise and RGB are accounted for by the caller.
vec2 FroxelHeightSlice(in vec2 column, in float slice)
{
	if (u_FroxelHeightFog.x <= 0.0)
		return vec2(0.0);
	vec2 ndc = column / u_FroxelGridSize.xy * 2.0 - 1.0;
	vec3 ray = u_FroxelRayForward.xyz + ndc.x * u_FroxelRayRight.xyz + ndc.y * u_FroxelRayUp.xyz;
	float nearDepth = FroxelWToDepth(slice / u_FroxelGridSize.z);
	float farDepth = FroxelWToDepth((slice + 1.0) / u_FroxelGridSize.z);
	vec3 a = u_FroxelViewOrigin.xyz + ray * nearDepth;
	vec3 b = u_FroxelViewOrigin.xyz + ray * farDepth;
	// Integration uses the unjittered column length; use that same length for
	// the error budget even when XY jitter selects a slightly different ray.
	vec2 centerNdc = (floor(column) + 0.5) / u_FroxelGridSize.xy * 2.0 - 1.0;
	vec3 centerRay = u_FroxelRayForward.xyz + centerNdc.x * u_FroxelRayRight.xyz + centerNdc.y * u_FroxelRayUp.xyz;
	float columnLength = u_FroxelSliceParams.y * length(centerRay);
	// The integral is linear in len: len = 1 directly gives tau / sliceLength.
	return vec2(FroxelHeightOpticalDepth(a, b, 1.0),
		1e-5 / max(columnLength, 1e-6));
}

// Medium sample of the injection (per-medium albedo and anisotropy). Every medium i (BSP fog,
// height fog, local volume, FX particle medium) has an extinction s_i, an albedo a_i (rgb) and a
// Henyey-Greenstein g_i (its own, else the global r_volumetricFogAnisotropy). The overlap:
//   extinction      s = sum s_i
//   scattering      S_i = s_i * a_i (rgb)
//   phase lobes     up to FROXEL_LOBES slots, one per distinct g: the media with the same g share
//                   a slot, S_k = sum S_i, g_k = g
//   source          j = sum_k S_k * L * P(g_k)   per light term (4 pi HG, FroxelPhase)
// This is the exact mixture sum_i S_i P(g_i) as long as a froxel holds at most FROXEL_LOBES
// distinct g (legacy media: all the global g, one slot; a +g / -g overlap: two slots, both peaks
// kept; the default fog + an authored smoke + a back scattering medium: three). Only a further
// distinct g is merged into the slot of the nearest g, with the scattering weighted mean cosine
//   g_k = sum w_i g_i / sum w_i,  w_i = luma(S_i)
// (energy exact: 4 pi P averages 1 for any g; first moment exact; the lobe shape approximated;
// never a plain average of g). The weight is the luminance of S_i, not per channel.
#define FROXEL_LOBES 3

struct FroxelMediumSample
{
	vec3 scatter0;		// S_k of the slots (0 when unused)
	vec3 scatter1;
	vec3 scatter2;
	vec3 g;				// g_k of the slots
	float extinction;	// s
	float lobes;		// slots in use
	float merged;		// 1: more distinct g than slots, some were merged (debug view 37)
#if defined(USE_FROXEL_RGB)
	vec3 extinctionRGB;	// sigma_t.rgb = sum s_i * c_i (mean = extinction)
#endif
};

// lobe accumulators: rgb = sum S_i, a = sum w_i g_i; weight = sum w_i; key = g of the slot
struct FroxelLobes
{
	vec4 scatter0, scatter1, scatter2;
	vec3 weight;
	vec3 key;
	int count;
	bool merged;
};

void FroxelAddScattering(inout FroxelLobes lobes, in float extinction, in vec3 albedo, in float g)
{
	vec3 s = albedo * extinction;
	float w = Luma(s);
	if (w <= 0.0)
		return;	// black: absorbs only, no phase

	// the slot of this g, else a free one, else the nearest g
	int k = -1;
	for (int i = 0; i < lobes.count; i++)
	{
		if (abs(lobes.key[i] - g) < 1e-3)
			k = i;
	}
	if (k < 0 && lobes.count < FROXEL_LOBES)
	{
		k = lobes.count++;
		if (k == 0) lobes.key.x = g;
		else if (k == 1) lobes.key.y = g;
		else lobes.key.z = g;
	}
	if (k < 0)
	{
		lobes.merged = true;
		k = 0;
		float nearest = 1e9;
		for (int i = 0; i < FROXEL_LOBES; i++)
		{
			float weightedG = i == 0 ? lobes.scatter0.a : (i == 1 ? lobes.scatter1.a : lobes.scatter2.a);
			float d = abs(weightedG / max(lobes.weight[i], 1e-20) - g);
			if (d < nearest)
			{
				nearest = d;
				k = i;
			}
		}
	}

	// Avoid a dynamically indexed local array: some drivers back it with
	// per-invocation scratch memory throughout the injection shader.
	if (k == 0) { lobes.scatter0 += vec4(s, w * g); lobes.weight.x += w; }
	else if (k == 1) { lobes.scatter1 += vec4(s, w * g); lobes.weight.y += w; }
	else { lobes.scatter2 += vec4(s, w * g); lobes.weight.z += w; }
}

// scattering weighted mean of a per-slot value (debug views)
float FroxelLobeMean(in FroxelMediumSample m, in vec3 value)
{
	vec3 w = vec3(Luma(m.scatter0), Luma(m.scatter1), Luma(m.scatter2));
	return dot(w, value) / max(w.x + w.y + w.z, 1e-20);
}

// the medium of the fog volumes, the height fog and the local fog volumes of the slice at p, and
// the FX particle media (debug views 11, 12, 16 and 26 keep one of them, 14 drops the density
// noise).
// noisyFraction: share of the extinction that comes from noise modulated media (their history weight
// is lowered when the noise moves). localFraction: share of the local volumes (before the noise).
// localChange (only with wantChange): how much the local medium at p changed since the previous
// frame, relative to it (moving, appearing and vanishing volumes; 0 when they are static).
// particleChange: the same for the FX particle media (their own history reduction), particleFraction:
// their share of the extinction (before the noise).
// r_volumetricFogDebug 59 / 66 / 67: the liquids alone (every other medium and emission dropped)
bool FroxelLiquidOnlyView(in int debugView)
{
	return debugView == 59 || debugView == 66 || debugView == 67;
}

bool FroxelRainOnlyView(in int debugView)
{
	return debugView == 71 || debugView == 73 || debugView == 74;
}

bool FroxelRainVisibleInView(in int debugView)
{
	return debugView != 11 && debugView != 12 && debugView != 16 && debugView != 26 &&
		!FroxelLiquidOnlyView(debugView);
}

uvec2 FroxelDryArtMask(in vec3 p, in uvec2 mask)
{
#if defined(USE_LIQUIDS)
	if (u_LiquidParams.x > 0.5 && any(notEqual(mask, uvec2(0u))) && LiquidAnyInside(p, 0.0))
		return mask;
#endif
	return uvec2(0u);
}

FroxelMediumSample FroxelMedium(in vec3 p, in vec2 heightSample, in int debugView, in bool wantChange, out float noisyFraction,
	out float localFraction, out float localChange, out float particleFraction, out float particleChange)
{
	bool noise = u_FroxelNoiseLod.w > 0.5 && debugView != 14 && !FroxelOriginal(RC_FOGNOISE);
	float globalG = u_FroxelLightParams.x;
	float extinction = 0.0;			// with the noise
	float plainExtinction = 0.0;	// without the noise (the fractions)
	float noisyExtinction = 0.0;
	float plainNoisyExtinction = 0.0;
#if defined(USE_FROXEL_RGB)
	vec3 extinctionRGB = vec3(0.0);
#endif
	FroxelLobes lobes;
	lobes.scatter0 = lobes.scatter1 = lobes.scatter2 = vec4(0.0);
	lobes.weight = lobes.key = vec3(0.0);
	lobes.count = 0;
	lobes.merged = false;

	// the density noise m(p) of the noisy media, evaluated at the first one (the noise scales their
	// extinction and scattering, not their g)
	float m = -1.0;

	// local fog volumes: the membership mask of this XYZ cluster (CPU culled, tr_fogvolume.cpp)
	float localExtinction = 0.0;
	float localPrevious = 0.0;
	float localDelta = 0.0;
#if defined(USE_FROXEL_SHAFT_ONLY)
	uvec2 localMask = uvec2(0u);
#else
	uvec2 localMask = (u_FroxelLocalParams.x > 0.5 && debugView != 11 && debugView != 12 && debugView != 26 &&
		!FroxelLiquidOnlyView(debugView) && !FroxelRainOnlyView(debugView) && !FroxelOriginal(RC_FOGVOLUMES)) ?
		FroxelLocalCluster(p, var_Slice) : uvec2(0u);
#endif
	localMask &= ~FroxelDryArtMask(p, localMask & (u_FroxelLocalArt.xy | u_FroxelLocalArt.zw));
	uvec2 gradeMask = localMask & u_FroxelLocalArt.xy;
	localMask &= ~gradeMask;
	if (any(notEqual(localMask, uvec2(0u))))
	{
		float fade = FroxelLocalFade(dot(p - u_FroxelViewOrigin.xyz, u_FroxelViewForward.xyz));
		float previousFade = FroxelLocalFade((u_FroxelPrevViewProjection * vec4(p, 1.0)).w);
		while (any(notEqual(localMask, uvec2(0u))))
		{
			int i = FroxelLocalNext(localMask);
			vec4 shape = u_FroxelLocalShape[i];
			vec4 color = u_FroxelLocalColor[i];
			if (shape.x == 2.0) // emission only
				continue;
			float density = FroxelLocalShapeDensity(u_FroxelLocalX[i], u_FroxelLocalY[i],
				u_FroxelLocalZ[i], shape.x, shape.y, shape.z, p);
			float e = color.a * fade * density;

			if (wantChange)
			{
				vec4 motion = u_FroxelLocalMotion[i];
				float previous = color.a * previousFade * density;
				if (motion.x > 0.5)
				{
					previous = motion.y * previousFade * FroxelLocalShapeDensity(u_FroxelLocalPrevX[i],
						u_FroxelLocalPrevY[i], u_FroxelLocalPrevZ[i], motion.x - 1.0, motion.z, motion.w, p);
				}
				localPrevious += previous;
				// Appearance changes must invalidate history even at unchanged density.
				localDelta += shape.w >= 32.0 ? max(e, previous) : abs(e - previous);
			}

			if (e <= 0.0)
				continue;

			localExtinction += e;
			plainExtinction += e;
			if (noise && FroxelLocalNoisy(shape.w))
			{
				plainNoisyExtinction += e;
				if (m < 0.0)
					m = FroxelNoiseModulation(p, dot(p - u_FroxelViewOrigin.xyz, u_FroxelViewForward.xyz));
				e *= m;
				noisyExtinction += e;
			}
			extinction += e;
			// its own g or the global one (CPU resolved)
#if defined(USE_FROXEL_RGB)
			vec3 c = FroxelLocalExtinctionColor(shape.w);
			extinctionRGB += e * c;
			FroxelAddScattering(lobes, e, color.rgb * c, u_FroxelLocalEmission[i].w);
#else
			FroxelAddScattering(lobes, e, color.rgb, u_FroxelLocalEmission[i].w);
#endif
		}
	}
	localChange = localDelta / max(max(localExtinction, localPrevious), 1e-12);

	// FX particle media: the packed list of this slice (CPU culled and capped, tr_volparticle.cpp)
	float particleExtinction = 0.0;
	float particlePrevious = 0.0;
	float particleDelta = 0.0;
	ivec2 particleRange = (u_FroxelParticleParams.x > 0.5 && debugView != 11 && debugView != 12 &&
		debugView != 16 && !FroxelLiquidOnlyView(debugView) && !FroxelRainOnlyView(debugView) &&
		!FroxelOriginal(RC_VOLPARTICLES)) ? FroxelParticleSliceRange(var_Slice) : ivec2(0);
	int particleCount = particleRange.y;
	if (particleCount > 0)
	{
		int first = particleRange.x;
		float fade = FroxelParticleFade(dot(p - u_FroxelViewOrigin.xyz, u_FroxelViewForward.xyz));
		for (int j = 0; j < particleCount; j++)
		{
			int i = FroxelParticlePoolIndex(first + j);
			vec4 center = FROXEL_PARTICLE_FIELD(i, 0, u_FroxelParticleCenter);
			vec4 invExtent = FROXEL_PARTICLE_FIELD(i, 1, u_FroxelParticleInvExtent);
			float e = center.w * fade * FroxelParticleDensity(center.xyz, invExtent, p);
			vec4 color = FROXEL_PARTICLE_FIELD(i, 2, u_FroxelParticleColor);

			if (wantChange)
			{
				vec4 prevCenter = FROXEL_PARTICLE_FIELD(i, 3, u_FroxelParticlePrevCenter);
				float previous = e;
				if (FroxelParticleChanged(prevCenter.w))
				{
					previous = color.w * fade * FroxelParticleDensity(prevCenter.xyz,
						FROXEL_PARTICLE_FIELD(i, 4, u_FroxelParticlePrevInvExtent), p);
				}
				particlePrevious += previous;
				particleDelta += abs(e - previous);
			}

			if (e <= 0.0)
				continue;

			particleExtinction += e;
			plainExtinction += e;
			extinction += e;
#if defined(USE_FROXEL_RGB)
			extinctionRGB += vec3(e);	// FX media have no extinction color
#endif
			FroxelAddScattering(lobes, e, color.rgb, FroxelParticleAnisotropy(invExtent.w));
		}
	}
	particleChange = particleDelta / max(max(particleExtinction, particlePrevious), 1e-12);

#if defined(USE_RAIN_VOLUME)
	// Rain suspension is spatially bounded by the same top-down occlusion as
	// the drops. It is a normal FroxelMedium term, so all existing sun,
	// dynamic-light, shadow, HG and temporal code below applies unchanged.
	if (u_FroxelRainParams.w > 0.5 && FroxelRainVisibleInView(debugView) && !FroxelOriginal(RC_RAINVOLUME))
	{
		float clearance;
		float exposure = FroxelRainExposure(p, clearance);
		float distanceToCamera = length(p - u_FroxelViewOrigin.xyz);
		float distanceFade = 1.0 - smoothstep(u_FroxelRainParams.z * 0.85,
			u_FroxelRainParams.z, distanceToCamera);
		// With streak LOD the medium fades in over the same wide handoff. The
		// coupling blends from the old all-distance medium (0) to far-only (1).
		float lodWeight = 1.0;
		if (u_FroxelRainLod.w > 0.5)
		{
			float farWeight = smoothstep(u_FroxelRainLod.x, u_FroxelRainLod.y,
				distanceToCamera);
			lodWeight = mix(1.0, farWeight, u_FroxelRainLod.z);
		}
		float e = u_FroxelRainParams.x * exposure * distanceFade * lodWeight;
		if (u_FroxelRainGround.w > 0.5)
		{
			float ground = 1.0 - smoothstep(0.0, u_FroxelRainGround.y, clearance);
			e += u_FroxelRainGround.x * exposure * distanceFade * ground * lodWeight;
		}
		if (u_FroxelRainColor.w >= 0.0)
		{
			// Sloping sheets move across the view, with fine structure near the ground.
			float t = u_FroxelRainColor.w;
			vec2 sheet = p.xy + p.z * vec2(0.31, -0.23);
			float gust = sin(sheet.x * 0.014 + sheet.y * 0.009 - t * 2.2);
			float spray = sin(sheet.y * 0.038 - sheet.x * 0.024 + gust * 2.0 - t * 4.3);
			e *= 0.78 + 0.38 * gust + 0.20 * spray;
		}
		float flow = u_FroxelRainFlow.z;
		if (flow > 0.0 && e > 0.0)
		{
			vec2 wind = u_FroxelRainFlow.xy;
			vec2 drift = wind / (1.0 + length(wind));
			vec2 q = p.xy + drift * (p.z * 0.65 - u_FroxelRainFlow.w * 180.0);
			float wave = sin(dot(q, vec2(0.026, 0.018)) + sin(q.y * 0.012));
			float bands = sin(dot(q, vec2(-0.041, 0.055)) + wave * 1.8);
			e *= mix(1.0, 0.76 + 0.48 * wave + 0.22 * bands, flow);
		}
		plainExtinction += e;
		extinction += e;
#if defined(USE_FROXEL_RGB)
		extinctionRGB += vec3(e); // neutral extinction; scattering is slightly cool
#endif
		vec3 rainTint = u_FroxelRainColor.rgb * mix(vec3(1.0), vec3(0.58, 0.66, 0.85), flow);
		FroxelAddScattering(lobes, e, rainTint, u_FroxelRainParams.y);
	}
#endif

	// Grade the height layer before it contributes to the shared medium.
	if (u_FroxelHeightFog.x > 0.0 && debugView != 11 && debugView != 16 && debugView != 26 &&
		!FroxelLiquidOnlyView(debugView) && !FroxelRainOnlyView(debugView) && !FroxelOriginal(RC_HEIGHTFOG))
	{
		float densityScale = 1.0;
		vec3 scatterScale = vec3(1.0);
		float heightG = globalG;
		if (heightSample.x > 0.0 && any(notEqual(gradeMask, uvec2(0u))))
		{
			float fade = FroxelLocalFade(dot(p - u_FroxelViewOrigin.xyz, u_FroxelViewForward.xyz));
			float remaining = 1.0;
			// CPU orders grade slots from highest priority to lowest. A fully
			// covered point needs no texture/shape work for lower grades.
			while (remaining > 0.0 && any(notEqual(gradeMask, uvec2(0u))))
			{
				int i = FroxelLocalNext(gradeMask);
				vec4 shape = u_FroxelLocalShape[i];
				float coverage = fade * FroxelLocalShapeDensity(u_FroxelLocalX[i], u_FroxelLocalY[i],
					u_FroxelLocalZ[i], shape.x, shape.y, shape.z, p);
				float weight = remaining * coverage;
				if (weight <= 0.0)
					continue;
				vec4 grade = u_FroxelLocalColor[i];
				densityScale += weight * (grade.a - 1.0);
				scatterScale += weight * (grade.rgb - vec3(1.0));
				heightG += weight * (u_FroxelLocalEmission[i].w - globalG);
				remaining *= 1.0 - coverage;
			}
		}
		float e = heightSample.x * max(0.0, densityScale);
		float plain = e;
		if (noise && u_FroxelNoiseMacroOffset.w > 0.5)
		{
			if (m < 0.0)
				m = FroxelNoiseModulation(p, dot(p - u_FroxelViewOrigin.xyz, u_FroxelViewForward.xyz));
			e *= m;
		}
		// Cull only the height component; never erase local media or pure emission.
		// The normalized RGB extinction can still have one stronger channel.
		float channelScale = 1.0;
#if defined(USE_FROXEL_RGB)
		channelScale = max(u_FroxelHeightFogTop.y, max(u_FroxelHeightFogTop.z, u_FroxelHeightFogTop.w));
#endif
		if (e * channelScale < heightSample.y)
		{
			e = 0.0;
			// A noise void still belongs to the moving medium for history weighting.
			if (!noise || u_FroxelNoiseMacroOffset.w <= 0.5)
				plain = 0.0;
		}
		plainExtinction += plain;
		if (noise && u_FroxelNoiseMacroOffset.w > 0.5)
		{
			plainNoisyExtinction += plain;
			noisyExtinction += e;
		}
		extinction += e;
#if defined(USE_FROXEL_RGB)
		extinctionRGB += e * u_FroxelHeightFogTop.yzw;
		FroxelAddScattering(lobes, e, u_FroxelHeightFogColor.rgb * u_FroxelHeightFogTop.yzw * max(scatterScale, vec3(0.0)), heightG);
#else
		FroxelAddScattering(lobes, e, u_FroxelHeightFogColor.rgb * max(scatterScale, vec3(0.0)), heightG);
#endif
	}

	// the fog volumes that may touch this slice (CPU culled); max: see liquidSlice below
	int fogSlice = max(var_Slice, 0);
	int fogMask = (debugView == 12 || debugView == 16 || debugView == 26 || FroxelLiquidOnlyView(debugView) ||
		FroxelRainOnlyView(debugView)) ? 0 :
		u_FroxelFogSlices[fogSlice >> 2][fogSlice & 3];
	int numFogs = (fogMask != 0) ? u_FroxelNumFogs : 0;
	for (int i = 0; i < numFogs; i++)
	{
		if (((fogMask >> i) & 1) == 0)
			continue;

		vec4 mins = u_FroxelFogMins[i];
		vec4 maxs = u_FroxelFogMaxs[i];
		if (any(lessThan(p, mins.xyz)) || any(greaterThan(p, maxs.xyz)))
			continue;

		// same test as CalcFog (inFog) of the legacy fog
		vec4 plane = u_FroxelFogPlane[i];
		if (mins.w > 0.5 && dot(p, plane.xyz) - plane.w < 0.0)
			continue;

		// albedo: fogAlbedo or the fog color, g: fogAnisotropy or the global one (CPU resolved)
		vec4 fog = u_FroxelFogColor[i];
		float e = fog.a;
		plainExtinction += e;
		if (noise && maxs.w > 0.5)
		{
			plainNoisyExtinction += e;
			if (m < 0.0)
				m = FroxelNoiseModulation(p, dot(p - u_FroxelViewOrigin.xyz, u_FroxelViewForward.xyz));
			e *= m;
			noisyExtinction += e;
		}
		extinction += e;
#if defined(USE_FROXEL_RGB)
		extinctionRGB += e * u_FroxelFogMedium[i].yzw;
		FroxelAddScattering(lobes, e, fog.rgb * u_FroxelFogMedium[i].yzw, u_FroxelFogMedium[i].x);
#else
		FroxelAddScattering(lobes, e, fog.rgb, u_FroxelFogMedium[i].x);
#endif
	}

#if defined(USE_LIQUIDS)
	// the liquid brushes that may touch this slice (CPU culled, tr_liquid.cpp): the covered fraction
	// of the froxel's depth along its ray, from the slice near to the slice far side (union of the
	// overlapping brushes of a medium, c below is the medium slot). Static media without noise: no history
	// reduction; the lateral fraction of a froxel cut by a brush side comes from the XY jitter + history.
	// (max: the compute tail pass runs this function's caller with var_Slice -1, and a constant
	// negative index is a compile error on some drivers even in a branch never taken)
	int liquidSlice = max(var_Slice, 0);
	int liquidMask = (u_LiquidParams.x > 0.5 && !(froxelMediaPass && u_LiquidParams.z > 0.5) &&
		debugView != 11 && debugView != 12 && debugView != 16 && debugView != 26 && !FroxelRainOnlyView(debugView)) ?
		u_LiquidSlices[liquidSlice >> 2][liquidSlice & 3] : 0;
	if (liquidMask != 0)
	{
		vec3 toP = p - u_FroxelViewOrigin.xyz;
		vec3 dir = toP / max(length(toP), 1e-4);
		float cosView = max(dot(dir, u_FroxelViewForward.xyz), 1e-3);
		float sliceNear = FroxelWToDepth(float(var_Slice) / u_FroxelGridSize.z);
		float sliceFar = FroxelWToDepth(float(var_Slice + 1) / u_FroxelGridSize.z);
		vec3 covered = LiquidCoverage(u_FroxelViewOrigin.xyz, dir, sliceNear / cosView, sliceFar / cosView, liquidMask);
		vec3 fraction = covered * (cosView / max(sliceFar - sliceNear, 1e-4)) *
			LiquidFade(dot(toP, u_FroxelViewForward.xyz));
		for (int c = 0; c < 3; c++)
		{
			vec4 liquid = u_LiquidMaterial[c * 2];
			float e = liquid.a * fraction[c];
			if (e <= 0.0)
				continue;
			plainExtinction += e;
			extinction += e;
			// in-scattering albedo * extinction color in both modes (sigma_s = sigma_t.rgb * albedo)
#if defined(USE_FROXEL_RGB)
			extinctionRGB += e * liquid.rgb;
#endif
			FroxelAddScattering(lobes, e, u_LiquidMaterial[c * 2 + 1].rgb * liquid.rgb, u_LiquidMaterial[c * 2 + 1].a);
		}
	}
#endif

	localFraction = localExtinction / max(plainExtinction, 1e-12);
	particleFraction = particleExtinction / max(plainExtinction, 1e-12);
	// Do not trust old clumps when today's noise is a void. Keep the stronger
	// reduction when a clump dominates today's actual extinction, too.
	noisyFraction = clamp(max(plainNoisyExtinction / max(plainExtinction, 1e-12),
		noisyExtinction / max(extinction, 1e-12)), 0.0, 1.0);

	FroxelMediumSample result;
	result.scatter0 = lobes.scatter0.rgb;
	result.scatter1 = lobes.scatter1.rgb;
	result.scatter2 = lobes.scatter2.rgb;
	result.g = vec3(lobes.scatter0.a / max(lobes.weight[0], 1e-20),
		lobes.scatter1.a / max(lobes.weight[1], 1e-20),
		lobes.scatter2.a / max(lobes.weight[2], 1e-20));
	result.extinction = extinction;
	result.lobes = float(lobes.count);
	result.merged = lobes.merged ? 1.0 : 0.0;
#if defined(USE_FROXEL_RGB)
	result.extinctionRGB = extinctionRGB;
#endif
	return result;
}

// scattering source of the sample for the light of each slot (light0..2 carry the phase of g_k)
vec3 FroxelScatter(in FroxelMediumSample m, in vec3 light0, in vec3 light1, in vec3 light2)
{
	return m.scatter0 * light0 + m.scatter1 * light1 + m.scatter2 * light2;
}

// Emission source j_e at p (radiance per world unit, the unit of the scattering source
// extinction * albedo * light): the local volumes and FX particle media of the slice that emit. Their
// density shape without the noise (stable without history), the same fade. Independent of the
// extinction: a medium with extinction 0 may glow (the integration takes the limit).
#if defined(USE_FROXEL_SHAFT_ONLY)
vec3 FroxelEmission(in vec3 p, in int debugView, in ivec2 cell)
#else
vec3 FroxelEmission(in vec3 p, in int debugView)
#endif
{
	vec3 emission = vec3(0.0);
	if (FroxelOriginal(RC_EMISSION))
		return emission;

#if defined(USE_FROXEL_SHAFT_ONLY)
	// Each local volume is an emissive shaft in this program. Load the mask
	// here to keep it out of the lifetime of the lighting intermediates.
	uvec2 localMask = FroxelLocalCluster(cell, var_Slice);
#else
	uvec2 localMask = (u_FroxelLocalParams.x > 0.5 && u_FroxelLocalParams.w > 0.5 && debugView != 26 && !FroxelLiquidOnlyView(debugView)) ? FroxelLocalCluster(p, var_Slice) : uvec2(0u);
#endif
	localMask &= ~(u_FroxelLocalArt.xy | FroxelDryArtMask(p, localMask & u_FroxelLocalArt.zw));
	if (any(notEqual(localMask, uvec2(0u))))
	{
		vec3 origin = u_FroxelViewOrigin.xyz;
		vec3 offset = p - origin;
		float viewDepth = dot(offset, u_FroxelViewForward.xyz);
		float fade = FroxelLocalFade(viewDepth);
		while (any(notEqual(localMask, uvec2(0u))))
		{
			int i = FroxelLocalNext(localMask);
			vec3 e = u_FroxelLocalEmission[i].rgb;
			if (max(e.r, max(e.g, e.b)) <= 0.0)
				continue;
			vec4 shape = u_FroxelLocalShape[i];
			float weight;
			if (shape.x == 2.0 && shape.w > 0.0)
			{
				// Normalize the ray to one unit of view depth. The ratio of covered
				// to total distance is the same in view depth and world distance.
				vec3 ray = offset / max(viewDepth, 1e-4);
				float nearDepth = FroxelWToDepth(float(var_Slice) / u_FroxelGridSize.z);
				float farDepth = FroxelWToDepth(float(var_Slice + 1) / u_FroxelGridSize.z);
				float enter = nearDepth, leave = farDepth;
				if (!FroxelShaftClip(shape, vec3(0.0), ray, enter, leave))
					continue;
				float fraction = (leave - enter) / max(farDepth - nearDepth, 1e-4);
				weight = fraction * FroxelShaftWeight(shape, ray * (0.5 * (enter + leave)),
					u_FroxelLocalEmission[i].w);
			}
			else
			{
				weight = shape.x == 2.0 ? FroxelShaftWeight(shape, p, 1.0) :
					FroxelLocalShapeDensity(u_FroxelLocalX[i], u_FroxelLocalY[i], u_FroxelLocalZ[i],
						shape.x, shape.y, shape.z, p);
			}
			emission += e * fade * weight;
		}
	}

	bool emittingParticles = u_FroxelParticleParams.x > 0.5;
#if defined(FROXEL_PARTICLE_STORAGE_BINDING)
	if (emittingParticles)
		emittingParticles = s_FroxelParticles[0].z > 0.0;
#endif
	ivec2 particleRange = (emittingParticles && debugView != 16 && !FroxelLiquidOnlyView(debugView)) ?
		FroxelParticleSliceRange(var_Slice) : ivec2(0);
	int particleCount = particleRange.y;
	if (particleCount > 0)
	{
		int first = particleRange.x;
		float fade = FroxelParticleFade(dot(p - u_FroxelViewOrigin.xyz, u_FroxelViewForward.xyz));
		for (int j = 0; j < particleCount; j++)
		{
			int i = FroxelParticlePoolIndex(first + j);
			int slot = FroxelParticleEmissionSlot(FROXEL_PARTICLE_FIELD(i, 3, u_FroxelParticlePrevCenter).w);
			if (slot < 0 || slot >= MAX_GPU_EMISSIVE_PARTICLES)
				continue;
			emission += u_FroxelParticleEmission[slot].rgb * fade *
				FroxelParticleDensity(FROXEL_PARTICLE_FIELD(i, 0, u_FroxelParticleCenter).xyz, FROXEL_PARTICLE_FIELD(i, 1, u_FroxelParticleInvExtent), p);
		}
	}

	return emission * u_FroxelTemporalParams.z;
}

// one hardware filtered tap with temporal accumulation (the jittered positions soften the beams),
// four otherwise
#if defined(USE_SHADOWS2)
float FroxelSunCompare(in float layer, in vec2 uv, in float ref)
{
	ivec2 shadowSize = textureSize(u_ShadowMap, 0).xy;
	ivec2 p = clamp(ivec2(uv * vec2(shadowSize)), ivec2(0), shadowSize - ivec2(1));
	return ref <= texelFetch(u_ShadowMap, ivec3(p, int(layer)), 0).r ? 1.0 : 0.0;
}
#endif

float SunShadowTap(in float layer, in vec3 shadowPos, in float bias, in float temporal)
{
	float ref = shadowPos.z - bias;
	#if defined(USE_SHADOWS2)
	if (temporal > 0.5)
		return FroxelSunCompare(layer, shadowPos.xy, ref);

	float texel = 0.75 / u_FroxelShadowParams.y;
	float result = 0.0;
	result += FroxelSunCompare(layer, shadowPos.xy + vec2(-texel, -texel), ref);
	result += FroxelSunCompare(layer, shadowPos.xy + vec2( texel, -texel), ref);
	result += FroxelSunCompare(layer, shadowPos.xy + vec2(-texel,  texel), ref);
	result += FroxelSunCompare(layer, shadowPos.xy + vec2( texel,  texel), ref);
	#else
	if (temporal > 0.5)
		return texture(u_ShadowMap, vec4(shadowPos.xy, layer, ref));

	float texel = 0.75 / u_FroxelShadowParams.y;
	float result = 0.0;
	result += texture(u_ShadowMap, vec4(shadowPos.xy + vec2(-texel, -texel), layer, ref));
	result += texture(u_ShadowMap, vec4(shadowPos.xy + vec2( texel, -texel), layer, ref));
	result += texture(u_ShadowMap, vec4(shadowPos.xy + vec2(-texel,  texel), layer, ref));
	result += texture(u_ShadowMap, vec4(shadowPos.xy + vec2( texel,  texel), layer, ref));
	#endif
	return result * 0.25;
}

#if defined(USE_SHADOWS2)
float SunShadowCascade(in mat4 shadowMvp, in float layer, in vec3 p,
	in float bias, in float temporal)
{
	vec4 projected = shadowMvp * vec4(p, 1.0);
	vec3 shadowPos = projected.xyz / projected.w * 0.5 + 0.5;
	if (any(lessThan(shadowPos, vec3(0.0))) || any(greaterThan(shadowPos, vec3(1.0))))
		return 1.0;
	return SunShadowTap(layer, shadowPos, bias, temporal);
}
#endif

// Sun visibility from the cascaded shadow maps (cascade selection as sunShadow() of lightall).
// coverage: 1 inside the cascades, fading to 0 at their far end (then the baked sun is used).
float SunShadow(in vec3 p, in float temporal, out float coverage)
{
	#if defined(USE_SHADOWS2)
	float bias = u_FroxelShadowParams.w;
	float viewDepth = dot(p - u_FroxelViewOrigin.xyz, normalize(u_FroxelRayForward.xyz));
	float split0 = u_ShadowSplits.x;
	float split1 = u_ShadowSplits.y;
	float half0 = u_ShadowBlend.x;
	float half1 = u_ShadowBlend.y;
	float result;

	if (half0 > 0.0 && viewDepth >= split0 - half0 && viewDepth <= split0 + half0)
	{
		float nearResult = SunShadowCascade(u_ShadowMvp, 0.0, p, bias, temporal);
		float farResult = SunShadowCascade(u_ShadowMvp2, 1.0, p, bias, temporal);
		result = mix(nearResult, farResult, smoothstep(split0 - half0, split0 + half0, viewDepth));
	}
	else if (half1 > 0.0 && viewDepth >= split1 - half1 && viewDepth <= split1 + half1)
	{
		float nearResult = SunShadowCascade(u_ShadowMvp2, 1.0, p, bias, temporal);
		float farResult = SunShadowCascade(u_ShadowMvp3, 2.0, p, bias, temporal);
		result = mix(nearResult, farResult, smoothstep(split1 - half1, split1 + half1, viewDepth));
	}
	else if (viewDepth < split0)
		result = SunShadowCascade(u_ShadowMvp, 0.0, p, bias, temporal);
	else if (viewDepth < split1)
		result = SunShadowCascade(u_ShadowMvp2, 1.0, p, bias, temporal);
	else
		result = SunShadowCascade(u_ShadowMvp3, 2.0, p, bias, temporal);

	coverage = 1.0 - smoothstep(u_ShadowSplits.w, u_ShadowSplits.z, viewDepth);
	return mix(1.0, result, coverage);
	#else
	coverage = 1.0;
	float bias = u_FroxelShadowParams.w;
	float edge = 0.5 - 2.0 / u_FroxelShadowParams.y;
	vec4 shadowPos = u_ShadowMvp * vec4(p, 1.0);
	shadowPos.xyz = shadowPos.xyz / shadowPos.w * 0.5 + 0.5;
	if (all(lessThanEqual(abs(shadowPos.xyz - vec3(0.5)), vec3(edge))))
		return SunShadowTap(0.0, shadowPos.xyz, bias, temporal);

	shadowPos = u_ShadowMvp2 * vec4(p, 1.0);
	shadowPos.xyz = shadowPos.xyz / shadowPos.w * 0.5 + 0.5;
	if (all(lessThanEqual(abs(shadowPos.xyz - vec3(0.5)), vec3(edge))))
		return SunShadowTap(1.0, shadowPos.xyz, bias, temporal);

	shadowPos = u_ShadowMvp3 * vec4(p, 1.0);
	shadowPos.xyz = shadowPos.xyz / shadowPos.w * 0.5 + 0.5;
	if (all(lessThanEqual(abs(shadowPos.xyz - vec3(0.5)), vec3(0.5))))
	{
		float cameraDistance = length(p - u_FroxelViewOrigin.xyz);
		coverage = 1.0 - clamp(cameraDistance / u_FroxelShadowParams.x * 10.0 - 9.0, 0.0, 1.0);
		return SunShadowTap(2.0, shadowPos.xyz, bias, temporal);
	}

	coverage = 0.0;
	return 1.0;
	#endif
}

// C01 exact-use admission cannot treat "outside this projection" as lit.
// Legacy SunShadow retains its historical outside-map convention.
bool CanonicalSunProjectionSupported(in vec3 p)
{
#if defined(USE_SHADOWS2)
    float viewDepth = dot(p - u_FroxelViewOrigin.xyz, normalize(u_FroxelRayForward.xyz));
    vec4 clip;
    if (viewDepth < u_ShadowSplits.x) clip = u_ShadowMvp * vec4(p, 1.0);
    else if (viewDepth < u_ShadowSplits.y) clip = u_ShadowMvp2 * vec4(p, 1.0);
    else clip = u_ShadowMvp3 * vec4(p, 1.0);
    if (abs(clip.w) < 1e-8 || any(greaterThan(abs(clip.xyz), vec3(abs(clip.w))))) return false;
    // In a blend interval both contributing projections must support the ray.
    if (u_ShadowBlend.x > 0.0 && abs(viewDepth - u_ShadowSplits.x) <= u_ShadowBlend.x) {
        vec4 a = u_ShadowMvp * vec4(p, 1.0), b = u_ShadowMvp2 * vec4(p, 1.0);
        if (abs(a.w) < 1e-8 || abs(b.w) < 1e-8 || any(greaterThan(abs(a.xyz), vec3(abs(a.w)))) ||
            any(greaterThan(abs(b.xyz), vec3(abs(b.w))))) return false;
    }
    if (u_ShadowBlend.y > 0.0 && abs(viewDepth - u_ShadowSplits.y) <= u_ShadowBlend.y) {
        vec4 a = u_ShadowMvp2 * vec4(p, 1.0), b = u_ShadowMvp3 * vec4(p, 1.0);
        if (abs(a.w) < 1e-8 || abs(b.w) < 1e-8 || any(greaterThan(abs(a.xyz), vec3(abs(a.w)))) ||
            any(greaterThan(abs(b.xyz), vec3(abs(b.w))))) return false;
    }
#endif
    return true;
}

// cube map face lookup of the dynamic light shadow maps, as lightall.glsl
vec3 FroxelSampleCube(in vec3 v)
{
	vec3 vAbs = abs(v);
	float ma = 0.0;
	vec2 uv = vec2(0.0);
	float faceIndex = 0.0;
	if (vAbs.z >= vAbs.x && vAbs.z >= vAbs.y)
	{
		faceIndex = v.z < 0.0 ? 5.0 : 4.0;
		ma = 0.5 / vAbs.z;
		uv = vec2(v.z < 0.0 ? -v.x : v.x, -v.y);
	}
	else if (vAbs.y >= vAbs.x)
	{
		faceIndex = v.y < 0.0 ? 3.0 : 2.0;
		ma = 0.5 / vAbs.y;
		uv = vec2(v.x, v.y < 0.0 ? -v.z : v.z);
	}
	else
	{
		faceIndex = v.x < 0.0 ? 1.0 : 0.0;
		ma = 0.5 / vAbs.x;
		uv = vec2(v.x < 0.0 ? v.z : -v.z, -v.y);
	}
	return vec3(uv * ma + 0.5, faceIndex);
}

// depth of the dynamic light shadow maps (perspective, near 1, far = light radius), as lightall.glsl
float FroxelLightDepth(in vec3 v, in float f)
{
	vec3 absV = abs(v);
	float z = max(absV.x, max(absV.y, absV.z));
	const float n = 1.0;
	float normZ = (f + n) / (f - n) - 2.0 * f * n / (z * (f - n));
	return (normZ + 1.0) * 0.5;
}

// L: froxel to light
float DynamicLightShadow(in vec3 L, in float dist, in float radius, in int lightIndex)
{
	// move towards the light: no surface normal to offset along
	vec3 dir = L / dist;
	vec3 sampleVector = L - dir * min(2.0 + 0.02 * dist, 0.5 * dist);
	float depth = FroxelLightDepth(sampleVector, radius);

	// 4 taps around the direction, a fixed pattern (no history for dynamic lights)
	vec3 up = abs(dir.z) < 0.99 ? vec3(0.0, 0.0, 1.0) : vec3(1.0, 0.0, 0.0);
	vec3 t = normalize(cross(up, dir));
	vec3 b = cross(dir, t);
	const float spread = 0.006;
	float layer = float(lightIndex) * 6.0;
	float result = 0.0;
	result += texture(u_ShadowMap2, vec4(FroxelSampleCube(dir + (t + b) * spread) + vec3(0.0, 0.0, layer), depth));
	result += texture(u_ShadowMap2, vec4(FroxelSampleCube(dir + (t - b) * spread) + vec3(0.0, 0.0, layer), depth));
	result += texture(u_ShadowMap2, vec4(FroxelSampleCube(dir + (-t + b) * spread) + vec3(0.0, 0.0, layer), depth));
	result += texture(u_ShadowMap2, vec4(FroxelSampleCube(dir + (-t - b) * spread) + vec3(0.0, 0.0, layer), depth));
	return result * 0.25;
}

// spot light cone, as lightall.glsl SpotConeAttenuation (tr_spotlight.cpp): L = froxel to light,
// unit; spot = axis, cos outer. Point lights (cos outer -2, cos inner -1): 1
#ifdef USE_LIGHTSCENE_LOCAL
// Local unshadowed point metadata is packed by R_LocalSpotTag.
// Legacy points and spots never enter this function.
float LocalPointAttenuation(vec3 L, vec4 spot, vec4 spot2, float d2, float radius, float emitter)
{
	if (d2 >= radius * radius || d2 <= 0.0) return 0.0;
	float cone = 1.0;
	if (spot2.x >= 0.0)
	{
		float t = clamp((dot(-L, spot.xyz) - spot.w) / (spot2.x - spot.w), 0.0, 1.0);
		cone = (int(-spot2.y) & 1) != 0 ? t : t*t*(3.0-2.0*t);
	}
	return cone / (d2 + emitter * emitter);
}
#endif // USE_LIGHTSCENE_LOCAL
float SpotConeAttenuation(in vec3 L, in vec4 spot, in float cosInner)
{
	return smoothstep(spot.w, cosInner, dot(-L, spot.xyz));
}

// spot light cookies, as SpotCookieUV / SpotCookie of lightall.glsl (tr_lightcookie.cpp): the lod
// comes from the world size of a froxel instead of a pixel, same formula
#define LIGHT_COOKIE_SIZE 256.0
uniform sampler2DArray u_LightCookieMap;
uniform vec4 u_LightCookieParams;	// enabled, rgb, world size of a froxel at distance 1, unused

vec3 SpotCookieUV(in vec3 d, in vec4 spot, in float roll)
{
	vec3 axis = spot.xyz;
	vec3 up0 = abs(axis.z) > 0.99 ? vec3(1.0, 0.0, 0.0) : vec3(0.0, 0.0, 1.0);
	vec3 left = normalize(cross(up0, axis));
	vec3 up = cross(axis, left);
	float c = cos(roll), s = sin(roll);
	float x = dot(d, left), y = dot(d, up);
	float tanOuter = sqrt(max(1.0 - spot.w * spot.w, 1e-6)) / spot.w;
	float r = dot(d, axis) * tanOuter;
	float inv = 0.5 / max(r, 1e-5);
	return vec3(0.5 - (c * x + s * y) * inv, 0.5 - (c * y - s * x) * inv, r);
}

vec3 SpotCookie(in vec3 d, in vec4 spot, in vec4 spot2, in float viewDist)
{
#ifdef USE_LIGHTSCENE_LOCAL
	if (spot2.y < -1.5 && spot2.z >= 0.0 && (u_LightCookieParams.x < 0.5 || FroxelOriginal(RC_SPOTCOOKIES)))
		return vec3(0.0);
#endif // USE_LIGHTSCENE_LOCAL
	if (spot2.z < -0.5 || u_LightCookieParams.x < 0.5 || FroxelOriginal(RC_SPOTCOOKIES))
		return vec3(1.0);
	vec3 uvr = SpotCookieUV(d, spot, spot2.w);
	if (uvr.z <= 0.0)
		return vec3(0.0);
	float texels = LIGHT_COOKIE_SIZE * 0.5 * u_LightCookieParams.z * viewDist / uvr.z;
	vec4 cookie = textureLod(u_LightCookieMap, vec3(uvr.xy, spot2.z), log2(max(texels, 1e-4)));
	return u_LightCookieParams.y > 0.5 ? cookie.rgb : vec3(cookie.a);
}

// spot light shadow: the one perspective view in layer 6 * slot (u_SpotShadowVP), same depth
// convention as the cube faces; pulled towards the light as DynamicLightShadow
float SpotLightShadow(in vec3 lightOrigin, in vec3 L, in float dist, in int slot, in float cosOuter)
{
	vec3 dir = L / dist;
	vec3 position = lightOrigin - (L - dir * min(2.0 + 0.02 * dist, 0.5 * dist));
	vec4 clip = u_SpotShadowVP[slot] * vec4(position, 1.0);
	if (clip.w <= 1e-3)
		return 1.0;
	vec3 coord = clip.xyz / clip.w * 0.5 + 0.5;
	// the 0.006 radian spread of the cube taps, in the spot view's texture space
	float fovScale = cosOuter / sqrt(max(1.0 - cosOuter * cosOuter, 1e-6));
	float spread = 0.006 * 0.5 * fovScale;
	float layer = float(slot) * 6.0;
	float result = 0.0;
	result += texture(u_ShadowMap2, vec4(coord.xy + vec2( spread,  spread), layer, coord.z));
	result += texture(u_ShadowMap2, vec4(coord.xy + vec2( spread, -spread), layer, coord.z));
	result += texture(u_ShadowMap2, vec4(coord.xy + vec2(-spread,  spread), layer, coord.z));
	result += texture(u_ShadowMap2, vec4(coord.xy + vec2(-spread, -spread), layer, coord.z));
	return result * 0.25;
}

// cluster header of the froxel cell in the slice: first entry | count << 24, 0 = no lights
uint FroxelLightCluster(in ivec2 cell, in int slice)
{
	if (u_FroxelLightTile <= 0)
		return 0u;
	ivec2 tile = cell / u_FroxelLightTile;
	int cluster = (slice * u_FroxelLightTilesY + tile.y) * u_FroxelLightTilesX + tile.x;
	return texelFetch(u_FPlusGridMap, cluster).r;
}

// Henyey-Greenstein phase of the four g of the injection: xyz the lobe slots of the medium sample
// (FroxelMediumSample.g), w the global g (sprite particle light field, tail)
vec4 FroxelPhases(in vec4 g, in float cosTheta)
{
	if (all(equal(g.yzw, g.xxx)))
		return vec4(FroxelPhase(g.x, cosTheta));
	return vec4(FroxelPhase(g.x, cosTheta), FroxelPhase(g.y, cosTheta), FroxelPhase(g.z, cosTheta),
		FroxelPhase(g.w, cosTheta));
}

// Approximate multiple scattering (r_volumetricMultiScatter, u_FroxelMultiScatter): the octave model
// of Wrenninge, Kulla, Lundqvist, "Oz: The Great and Volumetric" (SIGGRAPH 2013), as used by Hillaire
// (Frostbite 2016) and the UE volumetric clouds. A self-shadowed light term L * P(g) * exp(-tau) gets
// the octaves i = 1..N
//   q^i * L_fill * P(c^i g) * exp(-a^i tau)
// (light that reached p after further scatterings: along diffuse paths, so it saw less optical depth,
// a^i, lost energy, q^i, and forgot its direction, c^i). The published model adds b^i even to thin
// media (energy from nowhere at tau -> 0) and ignores the albedo; here the energy per octave is
//   q = b * albedo * (1 - exp(-extinction * l))
// every further scattering keeps only the albedo, and a medium thin at the scale l (fog: extinction *
// l << 1) has no second scattering to speak of: order i fades as (extinction * l)^i. q <= b * albedo
// <= 0.95, so the series is bounded; the caller also clamps single + multiple scattering of a light to
// its unshadowed single scattering at an isotropic or better phase (FroxelMultiScatterClamp).
//   xyz  weights q^i * exp(-a^i tau) of the octaves 1..3 (0 beyond r_volumetricMultiScatterOctaves)
//   w    thickness 1 - exp(-extinction * l)
vec4 FroxelMultiScatterWeights(in float tau, in float extinction, in float albedo)
{
	float thickness = 1.0 - exp(-max(extinction, 0.0) * u_FroxelMultiScatter.w);
	float q = min(u_FroxelMultiScatter.z * clamp(albedo, 0.0, 1.0) * thickness, 0.95);
	vec3 w = vec3(0.0);
	float qi = 1.0;
	float ai = 1.0;
	for (int i = 0; i < 3; i++)
	{
		if (float(i) >= u_FroxelMultiScatter.y)
			break;
		qi *= q;
		ai *= u_FroxelMultiScatter2.x;
		w[i] = qi * exp(-ai * tau);
	}
	return vec4(w, thickness);
}

// sum over the octaves of weight * phase, per g of FroxelPhases (lobe slots, global)
vec4 FroxelMultiScatterPhases(in vec4 weights, in vec4 g, in float cosTheta)
{
	vec4 phases = vec4(0.0);
	float c = 1.0;
	for (int i = 0; i < 3; i++)
	{
		if (weights[i] <= 0.0)
			break;
		c *= u_FroxelMultiScatter2.y;
		phases += weights[i] * FroxelPhases(g * c, cosTheta);
	}
	return phases;
}

// Energy guard of a light term: single + multiple scattering <= the unshadowed light at the phase
// max(P, 1) (1 = isotropic, FroxelPhase is 4 pi HG). In a conservative medium lit from outside the
// radiance inside cannot exceed the incident radiance (maximum principle of a source-free transport):
// the octaves only return light that the media shadow removed, never more than the medium would
// scatter without it, whatever the albedo, density or ray length.
vec3 FroxelMultiScatterClamp(in vec3 single, in vec3 multi, in vec3 unshadowed, in float phase)
{
	return min(multi, max(unshadowed * max(phase, 1.0) - single, vec3(0.0)));
}

// Unsigned solid angle of a triangle, stable for large nearby emitters.
float FroxelTriangleSolidAngle(in vec3 a, in vec3 b, in vec3 c)
{
	return 2.0 * atan(abs(dot(a, cross(b, c))),
		1.0 + dot(a, b) + dot(b, c) + dot(c, a));
}

float FroxelRectangleSolidAngle(in vec3 delta, in vec3 right, in vec3 up)
{
	vec3 a = normalize(delta - right - up), b = normalize(delta + right - up);
	vec3 c = normalize(delta + right + up), d = normalize(delta - right + up);
	return FroxelTriangleSolidAngle(a, b, c) + FroxelTriangleSolidAngle(a, c, d);
}

float FroxelRectangleShadow(in vec3 L, in float raySq, in float farPlane, in int cube, in int dynamicCube)
{
	float dist = max(sqrt(raySq), 1e-4);
	vec3 biased = L - L / dist * min(2.0 + 0.02 * dist, 0.5 * dist);
	vec3 coord = FroxelSampleCube(normalize(biased));
	float depth = FroxelLightDepth(biased, farPlane);
	float visibility = texture(u_LtcShadowMap, vec4(coord.xy, coord.z + float(cube * 6), depth));
	if (dynamicCube >= 0)
		visibility = min(visibility, texture(u_LtcShadowMap, vec4(coord.xy, coord.z + float(dynamicCube * 6), depth)));
	return visibility;
}

vec3 FroxelRectangleRay(in vec3 center, in vec3 right, in vec3 up, in int tap)
{
	return center + ((tap & 1) != 0 ? right : -right) + ((tap & 2) != 0 ? up : -up);
}

// dynamic lights of the cluster at p (viewDir: camera to p, unit), with the phase of each g
// (FroxelPhases): light0..2 for the lobe slots, lightGlobal for the global g. The lights, shadows
// and cookies are evaluated once, each g only costs its phase.
// msMedium: extinction and albedo luma of the medium for the multiple scattering octaves of the
// self-shadowed lights (r_volumetricMultiScatter 2), extinction 0 = none
float BeamShadowFootprint(int base, ivec2 cell)
{
	int index = cell.x + 8 * cell.y;
	return texelFetch(u_FPlusLights, base + 16 + index / 4)[index % 4];
}

void ModelBeam(int base, vec3 p, vec3 viewDir, vec4 g, vec3 color, vec3 mouth, float radius,
	vec3 center, float extinction, float sampleExtinction, bool fillDust,
	inout vec3 light0, inout vec3 light1, inout vec3 light2, inout vec4 dust)
{
	float edge = 1e20;
	for (int face = 0; face < 8; ++face)
	{
		vec4 plane = texelFetch(u_FPlusLights, base + face);
		edge = min(edge, plane.w - dot(plane.xyz, p));
		if (edge <= 0.0)
			return;
	}
	vec4 nearPlane = texelFetch(u_FPlusLights, base + 8);
	vec4 farPlane = texelFetch(u_FPlusLights, base + 9);
	float nearD = nearPlane.w - dot(nearPlane.xyz, p);
	float farD = farPlane.w - dot(farPlane.xyz, p);
	if (min(nearD, farD) < 0.0)
		return;
	// Ray from the internal point through p meets one authored face. The
	// three barycentrics select that face, their sum clips at its triangle.
	vec3 radial = p - center;
	float exact = -1.0;
	for (int face = 0; face < 12; ++face)
	{
		int offset = base + 32 + 3 * face;
		vec4 a = texelFetch(u_FPlusLights, offset);
		float u = dot(a.xyz, radial);
		if (u < -1e-5)
			continue;
		vec3 b = texelFetch(u_FPlusLights, offset + 1).xyz;
		float v = dot(b, radial);
		if (v < -1e-5)
			continue;
		vec3 c = texelFetch(u_FPlusLights, offset + 2).xyz;
		float w = dot(c, radial);
		if (w >= -1e-5)
		{
			exact = (1.0 - u - v - w) * a.w;
			break;
		}
	}
	if (exact <= 0.0)
		return;
	edge = min(edge, exact);
	float t = nearD / max(nearD + farD, 1e-4);
	vec4 nearRim = texelFetch(u_FPlusLights, base + 10);
	bool lightMedium = extinction > (fillDust ? 0.0 : 1e-6);
	// Ambient lighting uses the froxel center. Dust goes into the jittered
	// medium and its extinction must be budgeted against that same sample.
	float missing = fillDust ? max(nearRim.w - sampleExtinction, 0.0) :
		(lightMedium ? 0.0 : nearRim.w);
	if (!lightMedium && missing <= 0.0)
		return;
	vec4 nearU = texelFetch(u_FPlusLights, base + 11);
	vec4 nearV = texelFetch(u_FPlusLights, base + 12);
	vec4 farRim = texelFetch(u_FPlusLights, base + 13);
	vec4 farU = texelFetch(u_FPlusLights, base + 14);
	if (t < farU.w)
		return;
	vec3 q = p - mix(nearRim.xyz, farRim.xyz, t);
	vec3 u = mix(nearU.xyz, farU.xyz, t);
	vec3 v = mix(nearV.xyz, texelFetch(u_FPlusLights, base + 15).xyz, t);
	float uu = dot(u, u), vv = dot(v, v), uv = dot(u, v);
	float qu = dot(q, u), qv = dot(q, v);
	vec2 st = vec2(vv * qu - uv * qv, uu * qv - uv * qu) / max(uu * vv - uv * uv, 1e-4);
	ivec2 cell = ivec2(min(vec2(6.0), floor(clamp(st, 0.0, 1.0) * 7.0)));
	// The CPU caches the minimum of the four rays bounding this cell.
	float blocked = BeamShadowFootprint(base, cell);
	if (t >= blocked)
		return;
	float mask = smoothstep(0.0, max(1.0, 0.025 * radius), edge) *
		smoothstep(farU.w, farU.w + 0.035, t) * (1.0 - smoothstep(0.30, 1.0, t)) *
		smoothstep(0.0, 0.035, blocked - t);
	vec3 ray = mouth - p;
	float d2 = max(dot(ray, ray), 1.0);
	float area = nearV.w;
	float unit = max(nearU.w, 0.001);
	float geometric = area > 0.0 ? min(0.5, area / (4.0 * M_PI * d2)) :
		(unit * unit / max(d2, farRim.w * farRim.w));
	vec3 radiance = color * mask * geometric;
	float cosTheta = dot(ray * inversesqrt(d2), viewDir);
	if (lightMedium)
	{
		light0 += radiance * FroxelPhase(g.x, cosTheta);
		light1 += radiance * FroxelPhase(g.y, cosTheta);
		light2 += radiance * FroxelPhase(g.z, cosTheta);
	}
	if (missing > 0.0)
	{
		dust.rgb += radiance * (0.65 * FroxelPhase(g.w, cosTheta) * missing);
		// Overlapping beams light the same dust. Count its extinction once.
		dust.a = max(dust.a, missing * mask);
	}
}

#ifdef USE_FIXTURE_BEAMS
vec3 fixtureDebugLight = vec3(0.0);

// Private tail of the froxel light buffer. The source keeps its existing
// record, cluster membership, shadow taps, range, color and phase.
vec2 FixtureBeamMedium(int offset, vec4 bounds, vec3 delta, vec4 spot,
	vec4 spot2, vec4 physical, float extinction)
{
	float axial;
	if (bounds.y < 2.0)
		axial = dot(delta, cross(spot.xyz, spot2.xyz));
	else if (bounds.y == 2.0)
		axial = dot(delta, spot.xyz); // cosInner/cosOuter come from the source attenuation
	else
		axial = length(delta - spot.xyz * clamp(dot(delta, spot.xyz), -spot2.x, spot2.x));
	if (axial <= bounds.z || axial >= bounds.w)
		return vec2(0.0);

	vec4 profile = texelFetch(u_FPlusLights, offset + 1);
	float dust = profile.w * (1.0 - smoothstep(0.0, 0.00015, extinction));
	vec2 weight = vec2(1.0);
	if (bounds.y < 2.0)
	{
		vec2 aperture = vec2(spot.w, physical.x);
		vec2 slope = vec2(profile.y);
		if (bounds.y == 1.0)
		{
			// Preserve the long dimension of a strip as it grows.
			if (aperture.x >= aperture.y)
				slope.x *= 0.2;
			else
				slope.y *= 0.2;
		}
		vec2 uv = abs(vec2(dot(delta, spot.xyz), dot(delta, spot2.xyz)));
		vec2 side = aperture + axial * slope - uv;
		weight.x = smoothstep(0.0, profile.x, min(side.x, side.y));
		// Optional weak-air trial. Keep the added medium around the center,
		// and fade it as the existing medium becomes thick enough to scatter.
		if (dust > 0.0)
		{
			vec2 core = aperture * 0.55 + axial * slope * 0.5 - uv;
			weight.y = smoothstep(0.0, profile.x, min(core.x, core.y));
		}
	}
	float longitudinal = smoothstep(0.0, profile.x, axial - bounds.z) *
		(1.0 - smoothstep(max(bounds.z + profile.x, 0.55 * bounds.w), bounds.w, axial));
	return vec2(profile.z, dust) * weight * longitudinal;
}
// Directional profiles only extend the private rectangle record. The
// coefficients are scattering per world unit and add no extinction.
float FixtureDirectionalScatter(int offset, vec4 bounds, vec3 delta, vec3 right, vec3 up)
{
	float axial = dot(delta, cross(right, up));
	if (axial <= 0.0 || axial >= bounds.w)
		return 0.0;

	vec4 profile = texelFetch(u_FPlusLights, offset + 3);
	axial -= profile.w;
	float path = bounds.w - profile.w;
	if (axial <= 0.0)
		return 0.0;

	vec4 aperture = texelFetch(u_FPlusLights, offset + 2);
	vec2 uv = abs(vec2(dot(delta, right), dot(delta, up)));
	float edge = texelFetch(u_FPlusLights, offset + 1).x;
	float onset = smoothstep(0.0, min(0.5 * edge, 0.25 * path), axial);
	float scatter = 0.0;
	if (profile.y > 0.0)
	{
		vec2 width = aperture.xy + axial * aperture.zw;
		vec2 st = uv / width;
		float normalizedRadius = bounds.y >= 6.0 ? length(st) : max(st.x, st.y);
		float softness = min(0.9, edge / min(width.x, width.y));
		float mask = 1.0 - smoothstep(1.0 - softness, 1.0, normalizedRadius);
		scatter = profile.y * mask * (1.0 - smoothstep(profile.x * path, path, axial));
	}
	if (profile.z > 0.0)
	{
		float haloReach = min(path, max(2.0 * edge, 0.25 * path));
		if (axial < haloReach)
		{
			vec2 st = uv / (1.5 * aperture.xy);
			float radiusSq = dot(st, st);
			scatter += profile.z * (1.0 - smoothstep(0.0, 1.0, radiusSq)) *
				(1.0 - smoothstep(0.0, haloReach, axial));
		}
	}
	return onset * scatter * 0.001;
}

vec3 FixtureDirectionalColor(vec3 color)
{
	// Preserve the lamp's hue and bound the contribution of HDR emitters.
	color = max(color * u_FroxelLightParams.z, vec3(0.0));
	return color / (1.0 + max(color.r, max(color.g, color.b)));
}
#endif // USE_FIXTURE_BEAMS

// r_volumetricFogLampLOD 2: half diagonal / distance of a lamp with one tap, and with all four
#define FROXEL_ONE_TAP 0.05
#define FROXEL_FOUR_TAPS 0.1

void DynamicLights(in uint cluster, in vec3 p, in vec3 viewDir, in vec4 g, in float jitter, in vec2 msMedium,
	in float sampleExtinction,
	in bool suppressStatic, in bool includeAccents, out vec3 light0, out vec3 light1, out vec3 light2, out vec3 lightGlobal,
	out vec4 beamDust)
{
	light0 = vec3(0.0);
	light1 = vec3(0.0);
	light2 = vec3(0.0);
	lightGlobal = vec3(0.0);
	beamDust = vec4(0.0);
	int first = int(cluster & 0xffffffu);
	int count = int(cluster >> 24);
#if defined(USE_LIQUIDS)
	// p in a liquid: the light reaches it through the liquid between them (r_volumetricWaterSunPath,
	// the same switch as the sun path: with it on the media pass leaves liquids out, so a
	// self-shadowed light is not attenuated twice). Debug view 70 drops it (A/B with view 4).
	bool liquidPath = u_LiquidParams.x > 0.5 && u_LiquidParams.z > 0.5 &&
		FROXEL_DEBUG_VIEW != 70 && LiquidAnyInside(p, 1.0);
#else
	const bool liquidPath = false;
#endif
	for (int j = 0; j < count; j++)
	{
		int i = int(texelFetch(u_FPlusGridMap, first + j).r);
		if ((froxelBlockFlags & FROXEL_BLOCK_LIT) == 0u)
		{
			// model beams and fixtures: their dust goes into the history
			float record = texelFetch(u_FPlusLights, i * FROXEL_LIGHT_TEXELS + 3).w;
			if (record != -8192.0 && record > -16384.0)
				continue;
		}
		vec4 originRadius = texelFetch(u_FPlusLights, i * FROXEL_LIGHT_TEXELS);
		vec4 colorLayer = texelFetch(u_FPlusLights, i * FROXEL_LIGHT_TEXELS + 1);
		vec4 spot = texelFetch(u_FPlusLights, i * FROXEL_LIGHT_TEXELS + 2);
		vec4 spot2 = texelFetch(u_FPlusLights, i * FROXEL_LIGHT_TEXELS + 3);
		vec4 physical = texelFetch(u_FPlusLights, i * FROXEL_LIGHT_TEXELS + 4);
		float radius = originRadius.w;

#ifdef USE_FIXTURE_BEAMS
		int fixtureOffset = 0;
		bool fixtureOnly = false;
		vec4 fixtureBounds;
		if (spot2.w <= -16384.0)
		{
			fixtureOffset = int(-16384.0 - spot2.w);
			fixtureBounds = texelFetch(u_FPlusLights, fixtureOffset);
			spot2.w = fixtureBounds.x;
			fixtureOnly = fixtureBounds.w < 0.0;
			fixtureBounds.w = abs(fixtureBounds.w);
			if (fixtureOnly && !includeAccents)
				continue;
		}
#endif // USE_FIXTURE_BEAMS
		bool beam = spot2.w == -8192.0;
		bool accent = spot2.w < -4000.0 && !beam;
		if ((accent || beam) && !includeAccents)
			continue;
		bool mixed = u_FroxelHybridParams.w > 0.5;
		if (mixed)
		{
			float tag = floor((colorLayer.w + 1.0) / 32768.0);
			if (u_FroxelHybridParams.w > 1.5 && tag + 1.0 != u_FroxelHybridParams.w)
				continue;
			colorLayer.w -= tag * 32768.0;
		}
		if (beam)
		{
			ModelBeam(int(physical.x), p, viewDir, g, colorLayer.rgb, originRadius.xyz,
				radius, spot.xyz, msMedium.x, sampleExtinction, physical.y > 0.5, light0, light1, light2, beamDust);
			continue;
		}
#ifdef USE_FIXTURE_BEAMS
		if (includeAccents && msMedium.x <= 0.0 &&
			(fixtureOffset == 0 || (u_FroxelTailFogs.z & 2) == 0))
			continue;
#else
		if (includeAccents && msMedium.x <= 0.0)
			continue;
#endif
		bool rectangle = spot2.w < -1999.0;
		bool lineLight = spot2.w < -999.0 && !rectangle;
		// Fog-only material emitters have their own CPU compare switches.
		if (!mixed && rectangle && spot2.w > -2999.0 &&
			(FroxelOriginal(RC_VOLUMETRICAREALIGHTS) || FroxelOriginal(RC_LTC)))
			continue;

		// r_spotLightDebug 3: no dynamic light in the fog, 4: spot lights only
		float spotDebug = u_ShadowDebug.z;
		if (spotDebug == 3.0 || (spotDebug == 4.0 && (rectangle || lineLight || spot2.x < -0.5)))
			continue;

		// Only covered cells replace the static source set. In holes the
		// same private records and shadow indices still implement BSP A.
		bool staticRecord = colorLayer.w < -32768.0;
		if (suppressStatic && staticRecord) continue;
		int shadowLayer = int(colorLayer.w + (staticRecord ? 65536.0 : 0.0));
		bool geometryShadowed = u_FroxelShadowParams.z > 0.5 && shadowLayer >= 0;
		bool mediaShadowed = u_FroxelSelfShadow.x > 1.5 && !FroxelOriginal(RC_SELFSHADOW) &&
			any(equal(vec4(float(i)), u_FroxelSelfShadowLights));
		vec3 centerRay = originRadius.xyz - p;
#ifdef USE_FIXTURE_BEAMS
		vec2 fixture = vec2(0.0);
		float directional = 0.0;
		if (fixtureOffset > 0 && includeAccents && geometryShadowed)
		{
			bool authored = fixtureBounds.y >= 4.0;
			if (authored)
				directional = FixtureDirectionalScatter(fixtureOffset, fixtureBounds, -centerRay, spot.xyz, spot2.xyz);
			if (FROXEL_DEBUG_VIEW == 75 && rectangle)
			{
				// Show which side of the aperture owns the volume before shadowing.
				float axial = dot(-centerRay, cross(spot.xyz, spot2.xyz));
				vec3 delta = axial < 0.0 ? centerRay : -centerRay;
				float mask = authored ?
					1000.0 * FixtureDirectionalScatter(fixtureOffset, fixtureBounds, delta, spot.xyz, spot2.xyz) :
					FixtureBeamMedium(fixtureOffset, fixtureBounds, delta, spot, spot2, physical, 0.0).x / 3.0;
				fixtureDebugLight += (axial < 0.0 ? vec3(0.003, 0.0, 0.0) : vec3(0.0, 0.009, 0.0)) * mask;
				continue;
			}
			if (authored)
				fixtureBounds.y = mod(fixtureBounds.y, 2.0);
			fixture = FixtureBeamMedium(fixtureOffset, fixtureBounds, -centerRay,
				spot, spot2, physical, msMedium.x);
		}
		bool localScatter = fixture.y > 0.0 || directional > 0.0;
		if (fixtureOnly && !localScatter && (fixture.x <= 0.0 || msMedium.x <= 0.0))
			continue;
		if (fixtureOffset > 0 && msMedium.x <= 0.0 && !localScatter && includeAccents)
			continue;
#endif // USE_FIXTURE_BEAMS
		vec3 tapRight = vec3(0.0), tapUp = vec3(0.0);
		vec4 tapWeights = vec4(0.0);
		float rectangleScale = 0.0;
#ifdef USE_FIXTURE_BEAMS
		float fixtureInverseWeight = 0.0;
		vec3 directionalColor = vec3(0.0);
#endif // USE_FIXTURE_BEAMS
		if (rectangle)
		{
			vec3 right = spot.xyz * spot.w;
			vec3 up = spot2.xyz * physical.x;
			vec3 normal = normalize(cross(spot.xyz, spot2.xyz));
			vec3 delta = -centerRay;
			float side = dot(delta, normal);
			if (abs(side) < 1e-4 || (physical.y < 0.5 && side <= 0.0))
				continue;
			vec3 closest = originRadius.xyz + spot.xyz * clamp(dot(delta, spot.xyz), -spot.w, spot.w) +
				spot2.xyz * clamp(dot(delta, spot2.xyz), -physical.x, physical.x);
			vec3 toSurface = p - closest;
			float distanceSq = dot(toSurface, toSurface);
			float accentFade = 1.0;
			float reach = (spot2.w < -2999.0 ? -3000.0 : -2000.0) - spot2.w;
			if (reach > 0.5 && !accent)
			{
				// the light field has the rest of this lamp (LightField::FieldShare)
				if (distanceSq >= reach * reach)
					continue;
				accentFade = 1.0 - smoothstep(0.5 * reach, reach, sqrt(distanceSq));
			}
			if (accent)
			{
				float reach = -4000.0 - spot2.w;
				float reachSq = reach * reach;
				if (distanceSq >= reachSq || !geometryShadowed)
					continue;
				accentFade = 1.0 - smoothstep(0.36 * reachSq, reachSq, distanceSq);
			}
			float rangeSq = distanceSq / (radius * radius);
			// The cluster also covers froxels past the actual falloff.
			if (rangeSq >= 1.0)
				continue;
			float rangeFade = 1.0 - rangeSq * rangeSq;
#ifdef USE_FIXTURE_BEAMS
			if (directional > 0.0)
				directionalColor = FixtureDirectionalColor(colorLayer.rgb) *
					(directional * accentFade * rangeFade * rangeFade);
#endif
			bool directQuadrature = !mediaShadowed && !liquidPath;
			bool phaseOnly = !geometryShadowed && directQuadrature;
			float spread = 1.0;
			float centerSq = max(dot(delta, delta), 1e-4);
#ifdef USE_FIXTURE_BEAMS
			bool oneTap = u_FroxelMultiScatter2.w > 1.5 && directQuadrature && reach < 0.5 && fixtureOffset == 0;
#else
			bool oneTap = u_FroxelMultiScatter2.w > 1.5 && directQuadrature && reach < 0.5;
#endif
			if (oneTap)
			{
				// r_volumetricFogLampLOD 2: a lamp that looks small from here is a point
				spread = smoothstep(FROXEL_ONE_TAP * FROXEL_ONE_TAP, FROXEL_FOUR_TAPS * FROXEL_FOUR_TAPS,
					(dot(right, right) + dot(up, up)) / centerSq);
				if (spread == 0.0)
				{
					float visibility = 1.0;
					if (geometryShadowed)
					{
						// the cached cubes stand at the taps, there is none at the center
						vec3 ray = FroxelRectangleRay(centerRay, right * 0.57735026919, up * 0.57735026919, 0);
						visibility = FroxelRectangleShadow(ray, dot(ray, ray), physical.w, shadowLayer * 4,
							physical.z >= 0.0 ? int(physical.z) : -1);
						if (visibility <= 0.0)
							continue;
					}
					float inverse = inversesqrt(centerSq);
					float amount = spot.w * physical.x * abs(side) * inverse * inverse * inverse / M_PI;
					vec3 light = colorLayer.rgb * (amount * rangeFade * rangeFade * accentFade * visibility);
					vec4 phase = FroxelPhases(g, dot(centerRay, viewDir) * inverse);
					light0 += light * phase.x;
					light1 += light * phase.y;
					light2 += light * phase.z;
					if (!accent)
						lightGlobal += light * phase.w;
					continue;
				}
			}
			float solidAngle = 0.0;
#ifdef USE_FIXTURE_BEAMS
			// Pure authored scatter needs the existing shadow taps, but no
			// rectangle solid angle when there is no legacy contribution.
			if (!fixtureOnly || fixture.y > 0.0 || (fixture.x > 0.0 && msMedium.x > 0.0) ||
				FROXEL_DEBUG_VIEW == 76)
#endif
			{
				solidAngle = FroxelRectangleSolidAngle(-delta, right, up) * rangeFade * rangeFade * accentFade / (4.0 * M_PI);
			}
			if (!oneTap && phaseOnly && u_FroxelMultiScatter2.w > 0.5)
			{
				// Shrink the phase quadrature smoothly as angular extent falls.
				// The original rectangle still supplies the solid angle and falloff.
				float angularRadiusSq = (dot(right, right) + dot(up, up)) / max(dot(delta, delta), 1e-4);
				spread = smoothstep(0.025 * 0.025, 0.06 * 0.06, angularRadiusSq);
				if (spread == 0.0)
				{
					vec4 phase = FroxelPhases(g, dot(normalize(centerRay), viewDir));
					vec3 light = colorLayer.rgb * solidAngle;
					light0 += light * phase.x;
					light1 += light * phase.y;
					light2 += light * phase.z;
					lightGlobal += light * phase.w;
					continue;
				}
			}
			tapRight = right * (0.57735026919 * spread);
			tapUp = up * (0.57735026919 * spread);
			float totalWeight = 0.0;
			vec4 weightedPhase = vec4(0.0);
#ifdef USE_FIXTURE_BEAMS
			float fixtureVisibleWeight = 0.0;
			bool fixtureDebugTransport = FROXEL_DEBUG_VIEW == 76 && fixtureOffset > 0;
#endif // USE_FIXTURE_BEAMS
			for (int k = 0; k < 4; ++k)
			{
				vec3 ray = FroxelRectangleRay(centerRay, tapRight, tapUp, k);
				float raySq = dot(ray, ray);
				float safeSq = max(raySq, 1e-4);
				float weight = abs(dot(normal, normalize(ray))) / safeSq;
				if (oneTap)
					weight *= k == 0 ? 4.0 - 3.0 * spread : spread;	// towards the one shadow of the point
				totalWeight += weight;
				if (directQuadrature)
				{
					float visibility = 1.0;
					if (geometryShadowed)
					{
						int dynamicCube = physical.z >= 0.0 ? int(physical.z) + k : -1;
						vec3 shadowRay = oneTap ? FroxelRectangleRay(centerRay, right * 0.57735026919, up * 0.57735026919, k) : ray;
						visibility = FroxelRectangleShadow(shadowRay, dot(shadowRay, shadowRay), physical.w,
							shadowLayer * 4 + k, dynamicCube);
						if (visibility <= 0.0)
							continue;
					}
					vec3 dir = phaseOnly ? ray * inversesqrt(safeSq) : ray / sqrt(safeSq);
					weightedPhase += (weight * visibility) * FroxelPhases(g, dot(dir, viewDir));
#ifdef USE_FIXTURE_BEAMS
				if (fixture.y > 0.0 || fixtureDebugTransport)
					fixtureVisibleWeight += weight * visibility;
#endif // USE_FIXTURE_BEAMS
				}
				else
					tapWeights[k] = weight;
			}
			float safeWeight = max(totalWeight, 1e-20);
			rectangleScale = solidAngle / safeWeight;
#ifdef USE_FIXTURE_BEAMS
			if (localScatter && !directQuadrature)
				fixtureInverseWeight = 1.0 / safeWeight;
#endif // USE_FIXTURE_BEAMS
			if (directQuadrature)
			{
				// Normalize once after accumulating the four visible phase samples.
				vec4 phase = weightedPhase * rectangleScale;
#ifdef USE_FIXTURE_BEAMS
				if (directional > 0.0)
				{
					vec3 art = directionalColor * min(4.0, 4.0 * M_PI * weightedPhase.w / safeWeight);
					beamDust.rgb += art;
					if (FROXEL_DEBUG_VIEW == 77)
						fixtureDebugLight += art;
				}
				if (fixtureDebugTransport)
				{
					float shape = max(fixture.x / 3.0, 1000.0 * directional);
					float visibility = fixtureVisibleWeight / safeWeight;
					float inputLight = Luma(colorLayer.rgb) * solidAngle;
					fixtureDebugLight += vec3(shape * inputLight / (1.0 + inputLight), shape * visibility,
						10000.0 * fixture.y * visibility) * 0.006;
				}
				if (fixtureOnly)
				{
					vec3 light = colorLayer.rgb * fixture.x;
					light0 += light * phase.x;
					light1 += light * phase.y;
					light2 += light * phase.z;
					if (fixture.y > 0.0)
						beamDust += vec4(colorLayer.rgb * (fixture.y * phase.w * u_FroxelLightParams.z),
							fixture.y * fixtureVisibleWeight / max(totalWeight, 1e-20));
					continue;
				}
#endif
				light0 += colorLayer.rgb * phase.x;
				light1 += colorLayer.rgb * phase.y;
				light2 += colorLayer.rgb * phase.z;
#ifdef USE_FIXTURE_BEAMS
				if (fixture.x > 0.0)
				{
					vec3 extra = colorLayer.rgb * fixture.x;
					light0 += extra * phase.x;
					light1 += extra * phase.y;
					light2 += extra * phase.z;
				}
				if (fixture.y > 0.0)
				{
					vec3 scatter = colorLayer.rgb * (fixture.y * phase.w * u_FroxelLightParams.z);
					beamDust += vec4(scatter, fixture.y * fixtureVisibleWeight / max(totalWeight, 1e-20));
				}
#endif // USE_FIXTURE_BEAMS
				if (!accent)
					lightGlobal += colorLayer.rgb * phase.w;
				continue;
			}
		}
		// Four Gauss samples resolve phase and cached visibility independently;
		// normalising to the exact solid angle bounds the near-emitter energy.
		for (int sampleIndex = 0; sampleIndex < (rectangle ? 4 : 1); ++sampleIndex)
		{
			// Saber fog proxy: use the closest point on the blade, while surface
			// lighting continues to evaluate the LTC emitter exactly once.
			vec3 source = originRadius.xyz;
			if (lineLight)
				source += spot.xyz * clamp(dot(p - source, spot.xyz), -spot2.x, spot2.x);
			vec3 L = rectangle ? FroxelRectangleRay(centerRay, tapRight, tapUp, sampleIndex) : source - p;
			float raySq = dot(L, L);
			float sqrDist = max(raySq, 1e-4);
			float attenuation;
			if (rectangle)
				attenuation = rectangleScale * tapWeights[sampleIndex];
			else
			{
				// Same canonical point-light law as lightall.
#if defined(USE_PHYSICAL_PBR)
				attenuation = PBRPointAttenuation(radius, sqrDist,
					PBR_METERS_PER_WORLD_UNIT_SQUARED, physical.x);
#else
				attenuation = clamp(0.5 * radius * radius / sqrDist - 0.5, 0.0, 1.0);
#endif
			}
#ifdef USE_LIGHTSCENE_LOCAL
			// Approximate a radiating capsule by its projected area. The
			// nearest segment point sets the phase direction and range.
			if (lineLight && physical.y > 0.5)
			{
				float rangeSq = sqrDist / (radius * radius);
				if (rangeSq >= 1.0 || (!mixed && FroxelOriginal(RC_VOLUMETRICAREALIGHTS))) continue;
				float r = physical.x;
				float projectedLength = 2.0 * spot2.x * length(cross(spot.xyz, centerRay)) /
					max(length(centerRay), 1e-4);
				float projectedArea = r * (2.0 * projectedLength + M_PI * r);
				float fade = 1.0 - rangeSq * rangeSq;
				attenuation = fade * fade * min(0.5, projectedArea / (4.0 * M_PI * sqrDist));
			}
			if (!rectangle && !lineLight && spot2.y < -1.5)
			{
				attenuation = LocalPointAttenuation(L * inversesqrt(sqrDist), spot, spot2, sqrDist, radius, physical.x);
				// Candela / m^2 gives illuminance. FroxelPhase is 4*pi times
				// normalized HG; rectangles already divide their solid angle by 4*pi.
				if (u_FroxelCompareSplit.z > 0.5)
					attenuation *= 1.0 / (4.0 * M_PI);
			}
#endif // USE_LIGHTSCENE_LOCAL
			if (attenuation <= 0.0)
				continue;

			float dist = sqrt(sqrDist);
#ifdef USE_LIGHTSCENE_LOCAL
			if (spot2.y >= -1.5)
#endif // USE_LIGHTSCENE_LOCAL
			if (!lineLight && !rectangle)
				attenuation *= SpotConeAttenuation(L / dist, spot, spot2.x);
			if (attenuation <= 0.0)
				continue;
			// Reject black gobo texels before phase, geometry PCF and the media march.
			vec3 cookie = vec3(1.0);
			if (!rectangle && spot2.z >= 0.0)
			{
				if (!lineLight && physical.y > 0.5 &&
					(u_LightCookieParams.x < 0.5 || FroxelOriginal(RC_SPOTCOOKIES)))
					continue;
				cookie = SpotCookie(-L / dist, spot, spot2, length(p - u_FroxelViewOrigin.xyz));
				if (!any(greaterThan(cookie, vec3(0.0))))
					continue;
			}
			float shadow = 1.0;
			float geometryShadow = 1.0;
			float mediaTau = -1.0;	// < 0: no media shadow, no octaves
			// shadow cube layer (legacy: i, Forward+: slot or -1)
			if (geometryShadowed)
			{
				if (rectangle)
				{
					int dynamicCube = physical.z >= 0.0 ? int(physical.z) + sampleIndex : -1;
					shadow = FroxelRectangleShadow(L, raySq, physical.w, shadowLayer * 4 + sampleIndex, dynamicCube);
				}
				else if (lineLight)
				{
					vec3 shadowL = originRadius.xyz - p;
					shadow = DynamicLightShadow(shadowL, max(length(shadowL), 1e-2), spot.w, shadowLayer);
				}
				else if (spot2.y > 0.5)
					shadow = SpotLightShadow(originRadius.xyz, L, dist, shadowLayer, spot.w);
				else
					shadow = DynamicLightShadow(L, dist,
						spot2.x < -0.5 && spot2.w > 0.0 ? spot2.w : radius, shadowLayer);
			}
			if (accent && shadow <= 0.0)
				continue;
			// light travels from the light (-L) to the camera (-viewDir)
			vec4 phase = FroxelPhases(g, dot(L / dist, viewDir));
			geometryShadow = shadow;

			// media self-shadow of the strongest few lights (r_volumetricSelfShadow 2, chosen by
			// R_VolumetricBuildLightLists), half the sun samples; the others only get their geometry shadow.
			// The octaves may lighten a geometry shadow a little, so the march also runs in it when they are on.
			bool msLight = u_FroxelMultiScatter.x > 1.5 && msMedium.x > 0.0 && !FroxelOriginal(RC_MULTISCATTER) &&
				!FroxelOriginal(RC_SELFSHADOW);
			if (mediaShadowed && (shadow > 0.0 || (msLight && u_FroxelMultiScatter2.z > 0.0)))
			{
				int steps = max(3, int(u_FroxelSelfShadow.y) / 2);
				mediaTau = FroxelMediaOpticalDepth(p, L / dist, min(dist, u_FroxelSelfShadow.z), dist, steps, jitter);
				shadow *= exp(-mediaTau);
			}

			// pointAtten * coneAtten * cookie * liquid * shadow * phase
			vec3 unshadowed = colorLayer.rgb * cookie * attenuation;
#if defined(USE_LIQUIDS)
			// an attenuation of the light itself (as the clouds for the sun): the octaves' "unshadowed" too
			vec3 liquidTransmission = liquidPath ? LiquidLocalLightAbsorption(p, L / dist, dist) : vec3(1.0);
			unshadowed *= liquidTransmission;
#endif
#ifdef USE_FIXTURE_BEAMS
			if (directional > 0.0 && shadow > 0.0)
			{
				vec3 art = directionalColor * (shadow * tapWeights[sampleIndex] * fixtureInverseWeight *
					min(4.0, 4.0 * M_PI * phase.w));
#if defined(USE_LIQUIDS)
				art *= liquidTransmission;
#endif
				beamDust.rgb += art;
				if (FROXEL_DEBUG_VIEW == 77)
					fixtureDebugLight += art;
			}
#endif
			vec3 light = unshadowed * shadow;
#ifdef USE_FIXTURE_BEAMS
			if (fixtureOnly)
			{
				vec3 extra = light * fixture.x;
				light0 += extra * phase.x;
				light1 += extra * phase.y;
				light2 += extra * phase.z;
				if (fixture.y > 0.0)
				{
					float sampleWeight = rectangle ? tapWeights[sampleIndex] * fixtureInverseWeight : 1.0;
					beamDust += vec4(light * (fixture.y * phase.w * u_FroxelLightParams.z),
						fixture.y * sampleWeight * geometryShadow);
				}
				continue;
			}
#endif
			vec3 add0 = light * phase.x;
			vec3 add1 = light * phase.y;
			vec3 add2 = light * phase.z;
			vec3 addGlobal = light * phase.w;

			// multiple scattering octaves of a self-shadowed light (r_volumetricMultiScatter 2)
			if (msLight && mediaTau >= 0.0)
			{
				vec4 weights = FroxelMultiScatterWeights(mediaTau, msMedium.x, msMedium.y);
				vec4 msPhase = FroxelMultiScatterPhases(weights, g, dot(L / dist, viewDir));
				vec3 msLightColor = unshadowed * mix(geometryShadow, 1.0, u_FroxelMultiScatter2.z * weights.w);
				add0 += FroxelMultiScatterClamp(add0, msLightColor * msPhase.x, unshadowed, phase.x);
				add1 += FroxelMultiScatterClamp(add1, msLightColor * msPhase.y, unshadowed, phase.y);
				add2 += FroxelMultiScatterClamp(add2, msLightColor * msPhase.z, unshadowed, phase.z);
				addGlobal += FroxelMultiScatterClamp(addGlobal, msLightColor * msPhase.w, unshadowed, phase.w);
			}

			light0 += add0;
			light1 += add1;
			light2 += add2;
#ifdef USE_FIXTURE_BEAMS
			if (fixture.x > 0.0)
			{
				vec3 extra = light * fixture.x;
				light0 += extra * phase.x;
				light1 += extra * phase.y;
				light2 += extra * phase.z;
			}
			if (fixture.y > 0.0)
			{
				float sampleWeight = rectangle ? tapWeights[sampleIndex] * fixtureInverseWeight : 1.0;
				beamDust += vec4(light * (fixture.y * phase.w * u_FroxelLightParams.z),
					fixture.y * sampleWeight * geometryShadow);
			}
#endif // USE_FIXTURE_BEAMS
			if (!accent)
				lightGlobal += addGlobal;
		} // emitter samples
	}
}

// Fixed lamps beyond their near part (r_volumetricFogLightField, lightfield_common.glsl), added to the
// lights of DynamicLights: same units and phases
void LightFieldLights(in vec3 p, in vec3 viewDir, in vec4 g, inout vec3 light0, inout vec3 light1,
	inout vec3 light2, inout vec3 lightGlobal)
{
	LightFieldSample s;
	if (u_ShadowDebug.z == 3.0 || u_ShadowDebug.z == 4.0 || !LightFieldLookup(p, s))
		return;
#if defined(USE_LIQUIDS)
	bool liquidPath = u_LiquidParams.x > 0.5 && u_LiquidParams.z > 0.5 && FROXEL_DEBUG_VIEW != 70 && LiquidAnyInside(p, 1.0);
#endif
	for (int i = 0; i < LIGHTFIELD_LOBES; i++)
	{
		vec3 direction;
		float coherence;
		vec3 light = LightFieldLobe(s, i, direction, coherence);
		if (light == vec3(0.0))
			continue;
#if defined(USE_LIQUIDS)
		if (liquidPath)
			light *= LiquidLocalLightAbsorption(p, direction, 1024.0);
#endif
		vec4 phase = FroxelPhases(g * coherence, dot(direction, viewDir));
		light0 += light * phase.x;
		light1 += light * phase.y;
		light2 += light * phase.z;
		lightGlobal += light * phase.w;
	}
}

struct FogL2Light
{
	vec3 dc;
	vec3 l1;
	vec3 l2;
};

vec3 FogL2Band(vec3 tc, float stride, int band)
{
	tc.z += float(band) * stride;
	return texture(u_FogL2Field, tc).rgb;
}

// Positive Cartesian real SH. Bake coefficients already contain the E/pi
// Lambert kernel [1, 2/3, 1/4]. Undo it only for available bands. Normalized
// HG multiplies incident bands by [1, g, g*g]; the directions point to lights
// and viewDir points from the camera toward the sample.
FogL2Light FogL2Project(vec3 a0, vec3 a1, vec3 a2)
{
	return FogL2Light(0.2820947918 * a0, 1.5 * a1, 4.0 * a2);
}

vec3 FogL2Evaluate(FogL2Light light, float g)
{
	// A truncated series can ring below zero, particularly for a small disk.
	return max(vec3(0.0), light.dc + g * light.l1 + (g * g) * light.l2);
}

// The explicit-light diagnostics should show the same ownership as
// the beauty frame. Views 20/23--25 still inspect the legacy BSP split.
bool FogL2LightingView(int debugView)
{
	return debugView <= 6 || debugView == 30 || debugView == 32 ||
		(debugView >= 43 && debugView <= 50) || debugView == 70;
}

bool FogL2Sample(vec3 p, out FogL2Light light)
{
	vec3 dims = vec3(textureSize(u_FogL2Field, 0));
	vec3 latticeDims = dims * vec3(1.0, 1.0, 1.0 / 9.0);
	vec3 q = (p - u_FogL2Origin.xyz) * u_FogL2Origin.w;
	if (any(lessThan(q, vec3(0.0))) || any(greaterThan(q, latticeDims - 1.0)))
		return false;
	vec3 tc = (q + 0.5) / dims; // confined to the centers of this slab
	vec4 dc = texture(u_FogL2Field, tc);
	if (dc.a < 0.9999) return false; // the whole filtered footprint must be supported

	vec3 l1 = vec3(0.0), l2 = vec3(0.0);
	if (u_FogL2Settings.x == 2.0)
	{
		vec3 d = normalize(p - u_FroxelViewOrigin.xyz);
		float stride = 1.0 / 9.0;
		l1 = 0.4886025119 * (d.x * FogL2Band(tc, stride, 1) +
			d.y * FogL2Band(tc, stride, 2) + d.z * FogL2Band(tc, stride, 3));
		l2 = 1.092548431 * (d.x * d.y * FogL2Band(tc, stride, 4) +
			d.y * d.z * FogL2Band(tc, stride, 5) + d.x * d.z * FogL2Band(tc, stride, 7)) +
			0.3153915653 * (3.0 * d.z * d.z - 1.0) * FogL2Band(tc, stride, 6) +
			0.5462742153 * (d.x * d.x - d.y * d.y) * FogL2Band(tc, stride, 8);
	}
	float scale = u_FogL2Settings.y * (u_FroxelHybridParams.w > 0.5 ?
		u_FroxelHybridParams.z : u_FroxelLightParams.w);
	light = FogL2Project(dc.rgb * scale, l1 * scale, l2 * scale);
	return true;
}

// Ordinary non-sun baked baseline and authored sun; no fitted directional field.
// B is isotropic. Sun phase remains per medium lobe; views 20/23/24/25 inspect B/S.
struct FroxelStaticLight
{
	vec3 baseline;
	vec3 sun;
	vec3 sunUnshadowed;
	vec4 sunPhase;
	vec3 bakedSun;
};

// Baked light is isotropic; k is shared with the per-lobe sun API.
vec3 FroxelStaticLobe(in FroxelStaticLight l, in int k)
{
	// Particle lighting reads baseline separately; only scattering changes owner.
	return u_FroxelCompareSplit.y > 0.5 ? vec3(0.0) : l.baseline + l.bakedSun * l.sunPhase[k];
}

vec3 FroxelSunLobe(in FroxelStaticLight l, in int k)
{
	return l.sun * l.sunPhase[k];
}

// Baked baseline is sampled at the froxel centre; sun shadows use jittered p.
FroxelStaticLight BakedAndSunLight(in vec3 p, in vec3 pc, in float temporal, in vec4 g, in int debugView)
{
	FroxelStaticLight l;
	l.sun = vec3(0.0);
	l.sunUnshadowed = vec3(0.0);
	l.sunPhase = vec4(1.0);
	l.bakedSun = vec3(0.0);
	bool mixed = u_FroxelHybridParams.w > 0.5;

	vec3 gridCoordC = (pc - u_FroxelGridOrigin.xyz) * u_FroxelGridScale.xyz;
	vec4 staticGrid = texture(u_VolumetricStaticGrid, gridCoordC);
	staticGrid.rgb *= u_FroxelDebugParams.w;
	l.baseline = staticGrid.rgb * u_FroxelLightParams.w;
	float sunWeight = u_FroxelSunColor.w > 1.5 ? 1.0 : staticGrid.a;


	vec3 gridCoord = (p - u_FroxelGridOrigin.xyz) * u_FroxelGridScale.xyz;
	if (debugView == 20 || (debugView >= 23 && debugView <= 25))
	{
		vec3 bakedSun = (u_FroxelSunDirection.w > 0.5) ?
			texture(u_VolumetricSunGrid, gridCoordC).rgb * u_FroxelDebugParams.w : vec3(0.0);
		vec3 reconstructed = staticGrid.rgb + bakedSun;
		if (debugView == 23)
			l.baseline = bakedSun * u_FroxelLightParams.w;
		else if (debugView == 24)
			l.baseline = reconstructed * u_FroxelLightParams.w;
		else if (debugView == 25)	// 100 * |B + S - legacy| (the legacy grid of the fog without the split)
			l.baseline = abs(reconstructed - texture(u_VolumetricLegacyGrid, gridCoordC).rgb) * 100.0;
		return l;
	}

#if defined(USE_LIQUIDS)
	// No measured direction in the ordinary baked baseline: caustic mode 1 is
	// a no-op; mode 2 remains the explicit procedural approximation.
	if ((int(u_LiquidCausticLights.x + 0.5) & 4) != 0 &&
		u_LiquidCausticLights.z > 0.5 && LiquidPointClass(pc) >= 0)
	{
		bool bakedDirectionValid = false;
		vec3 bakedDirection = vec3(0.0, 0.0, 1.0);
		vec3 directionalFraction = vec3(1.0);
		// No direction means mode 1 is a no-op. Mode 2 is explicitly the
		// procedural approximation and may affect the whole baked baseline.
		directionalFraction = vec3(1.0);
		float viewDepth = max(dot(pc - u_FroxelViewOrigin.xyz,
			u_FroxelViewForward.xyz), 1.0);
		vec3 bakedLiquid = LiquidBakedLightTransmittance(pc, bakedDirection,
			bakedDirectionValid, viewDepth * u_LiquidView.z);
		vec3 bakedModulation = mix(vec3(1.0), bakedLiquid, directionalFraction);
		l.baseline *= bakedModulation;
	}
#endif

	if (u_FroxelSunDirection.w > 0.5 || (mixed && u_FroxelLightParams.y > 0.0))
	{
		// sunlight travels along -sunDirection, towards the camera is -viewDir
		vec3 viewDir = normalize(p - u_FroxelViewOrigin.xyz);
		l.sunPhase = FroxelPhases(g, dot(u_FroxelSunDirection.xyz, viewDir));
		if (mixed)
		{
			bool splitBsp = u_FroxelSunDirection.w == 1.0;
			if (splitBsp && u_FroxelLightParams.w > 0.0)
				l.bakedSun = texture(u_VolumetricSunGrid, gridCoord).rgb *
					(u_FroxelDebugParams.w * u_FroxelLightParams.w);
			bool live = u_FroxelLightParams.y > 0.0 &&
				(u_FroxelSunDirection.w < 1.5 || CanonicalSunProjectionSupported(p));
			bool maskBsp = u_FroxelHybridParams.x > 0.5 && any(greaterThan(l.bakedSun, vec3(0.0)));
			if (live || maskBsp)
			{
				float coverage;
				float shadow = SunShadow(p, temporal, coverage);
				if (maskBsp)
					l.bakedSun *= mix(1.0, clamp(shadow, 0.0, 1.0), clamp(coverage, 0.0, 1.0));
				if (live)
				{
					l.sunUnshadowed = u_FroxelSunColor.rgb * coverage * (splitBsp ? sunWeight : 1.0);
					l.sun = l.sunUnshadowed * shadow;
				}
			}
		}
        else if (u_FroxelSunDirection.w > 1.5) {
            // P06 proves the original baseline excludes this source. Use only
            // CSM visibility within its valid coverage; no static average mask.
            float coverage = 0.0;
            float shadow = u_FroxelSunColor.w > 0.5 && CanonicalSunProjectionSupported(p) ? SunShadow(p, temporal, coverage) : 0.0;
            l.sunUnshadowed = u_FroxelSunColor.rgb * coverage;
            l.sun = l.sunUnshadowed * shadow;
        } else {
		vec3 bakedSun = texture(u_VolumetricSunGrid, gridCoord).rgb * u_FroxelDebugParams.w;
		l.sunUnshadowed = bakedSun;
		l.sun = bakedSun;
		if (u_FroxelHybridParams.x > 0.5)
		{
			// Only the BSP direct fraction already attributed to this sun is
			// eligible. Neither the residual nor the solar energy is replaced.
			if (any(greaterThan(bakedSun, vec3(0.0))))
			{
				float coverage;
				float shadow = SunShadow(p, temporal, coverage);
				l.sun *= mix(1.0, clamp(shadow, 0.0, 1.0), clamp(coverage, 0.0, 1.0));
			}
		}
		else if (u_FroxelSunColor.w > 0.5)
		{
			float coverage;
			float shadow = SunShadow(p, temporal, coverage);

			// The sun part of the light grid is S = f D, f = sun alignment * sky visibility of the cell
			// (traced at map load, R_BuildBakedFogLighting); the other (1 - f) D stays in the
			// baseline. Inside the cascades the realtime sun replaces exactly that part, f * sun, with
			// its shadow: a window edge cell (f 0.2) never gets the full sun on top of 0.8 D, and deep
			// indoors (f 0) the sun stays baked light.
			l.sun = mix(bakedSun, u_FroxelSunColor.rgb * (sunWeight * shadow), coverage);
			l.sunUnshadowed = mix(bakedSun, u_FroxelSunColor.rgb * sunWeight, coverage);

		}
        }
		l.sun *= u_FroxelLightParams.y;
		l.sunUnshadowed *= u_FroxelLightParams.y;
#if defined(USE_CLOUD_SHADOWS)
		// clouds between the medium and the sun (r_cloudShadows): an attenuation of the sun itself, so the
		// "unshadowed" sun of the self-shadow / particle light terms gets it too
		{
			float cloudShadow = CloudShadow(p);
			l.sun *= cloudShadow;
			l.sunUnshadowed *= cloudShadow;
		}
#endif

#if defined(USE_LIQUIDS)
		// under a liquid surface: the sun passed the liquid above p (r_volumetricWaterSunPath), with
		// caustics blurred to the froxel size
		if (u_LiquidParams.x > 0.5)
		{
			float pathLength;
			float viewDepth = max(dot(p - u_FroxelViewOrigin.xyz, u_FroxelViewForward.xyz), 1.0);
			vec3 liquidSun = LiquidSunTransmittance(p, u_FroxelSunDirection.xyz, viewDepth * u_LiquidView.z, pathLength);
			l.sun *= liquidSun;
			l.sunUnshadowed *= liquidSun;
		}
#endif
	}

	return l;
}

// media pass (r_volumetricSelfShadow): the extinction of this frame at the froxel center
float FroxelMediaExtinction(in ivec2 cell, in int slice, in int debugView)
{
	float unused0, unused1, unused2, unused3, unused4;
	FroxelCompareSetup(cell.x);
#if defined(USE_LIQUIDS)
	froxelMediaPass = true;
#endif
	vec3 center = FroxelWorldPosition(vec3(vec2(cell) + 0.5, float(slice) + 0.5));
	// Self-shadow rays are not camera rays: retain point density here.
	float extinction = FroxelMedium(center, vec2(FroxelHeightExtinction(center), 0.0), debugView, false, unused0, unused1, unused2, unused3,
		unused4).extinction;
	if (isnan(extinction) || isinf(extinction))
		extinction = 0.0;
	return max(extinction, 0.0);
}

// volume coordinates of pc in the previous volume, false outside of it (disocclusion)
bool FroxelHistoryCoord(in vec3 pc, out vec3 coord)
{
	vec4 prevClip = u_FroxelPrevViewProjection * vec4(pc, 1.0);
	coord = vec3(0.0);
	if (prevClip.w <= 0.0)
		return false;
	coord = vec3(prevClip.xy / prevClip.w * 0.5 + 0.5, FroxelDepthToW(prevClip.w));
	return all(greaterThanEqual(coord, vec3(0.0))) && all(lessThanEqual(coord, vec3(1.0)));
}

#if defined(USE_FROXEL_COMPUTE)
// r_volumetricFogHalfRate kept the dynamic light of the previous frame
bool g_froxelKept = false;

void FroxelInject(ivec2 cell)
{
#else
void main()
{
	ivec2 cell = ivec2(gl_FragCoord.xy);
#endif
	FroxelCompareSetup(cell.x);
#if defined(USE_LIQUIDS)
	g_liquidCausticOriginal = FroxelOriginal(RC_WATERCAUSTICS);
#endif
	float temporal = u_FroxelJitter.w;
	int debugView = FROXEL_DEBUG_VIEW;

#if !defined(USE_FROXEL_COMPUTE)
	// media pass of the raster path; compute has its own kernel (USE_FROXEL_MEDIA_PASS)
	if (u_ParticleLight.z > 0.5)
	{
		out_Color = vec4(FroxelMediaExtinction(cell, var_Slice, debugView));
		out_Dynamic = vec4(0.0);
		out_ParticleLight = vec4(0.0);
#if defined(USE_FROXEL_RGB)
		out_Extinction = vec4(0.0);
#endif
		return;
	}
#endif
	// the global g: the tail beyond far and the sprite particle light field (not a medium)
	float g = u_FroxelLightParams.x;

	// tail pass (var_Slice < 0, into u_FroxelTail): the light at the far side of the volume,
	// without albedo, lights the media beyond far (FroxelLookup). No medium test: a fog volume may
	// start beyond far. The tail light is stored with its phase: the media beyond far (BSP fog
	// volumes, height fog) are lit with the global g there, also a fog with fogAnisotropy.
	if (var_Slice < 0)
	{
		vec3 pf = FroxelWorldPosition(vec3(vec2(cell) + 0.5, u_FroxelGridSize.z));
		FogL2Light fieldTail;
		bool covered = u_FogL2Settings.x > 0.0 && FogL2LightingView(debugView) &&
			FogL2Sample(pf, fieldTail);
		vec3 light = vec3(0.0), sunTail = vec3(0.0);
		if (covered)
			light = FogL2Evaluate(fieldTail, g);
		if (!covered || u_FroxelHybridParams.w > 0.5)
		{
			FroxelStaticLight tail = BakedAndSunLight(pf, pf, 0.0, vec4(g), debugView);
			sunTail = FroxelSunLobe(tail, 3);
			light += FroxelStaticLobe(tail, 3) + sunTail;
		}
		if (u_FogL2Settings.x == 3.0)
			light = covered ? vec3(0.0, 0.5, 0.08) : vec3(0.5, 0.02, 0.0);
		if (debugView == 3)
			light = sunTail;
		else if (debugView == 4 || debugView == 70)
			light = vec3(0.0);
		else if (debugView == 5)
			light -= sunTail;
		else if (debugView == 31 || debugView == 33 || debugView == 34 || (debugView >= 35 && debugView <= 50))
			light = vec3(0.0);
		if (any(isnan(light)) || any(isinf(light)))
			light = vec3(0.0);
		out_Color = vec4(light, 1.0);
		out_Dynamic = vec4(0.0);
		out_ParticleLight = vec4(0.0);
#if defined(USE_FROXEL_RGB)
		out_Extinction = vec4(0.0);
#endif
		return;
	}

	float slice = float(var_Slice);

	// the baked light and the sun are sampled at a jittered position and accumulated over frames, the
	// dynamic lights at the froxel center
	vec3 center = vec3(vec2(cell) + 0.5, slice + 0.5);
	vec3 p = FroxelWorldPosition(center + u_FroxelJitter.xyz * temporal);
	vec3 pc = FroxelWorldPosition(center);

#if defined(USE_FROXEL_COMPUTE)
	// r_volumetricFogHalfRate (u_FroxelTemporalParams.y = 2 + frame parity, 0 without history):
	// every other slice keeps the reprojected history, and the dynamic volume its value of the
	// previous frame. A whole 8x8 group is one slice, so the group skips together. Computed in
	// full: froxels without history, with cluster lights (they flash) or with sprite particle light.
	if (u_FroxelTemporalParams.y > 1.5 && ((var_Slice + int(u_FroxelTemporalParams.y)) & 1) != 0 &&
		debugView == 0 &&
		!(u_ParticleLight.x > 0.5 && (froxelBlockFlags & FROXEL_BLOCK_SPRITE) != 0u) &&
		(((froxelBlockFlags & FROXEL_BLOCK_LIT) == 0u && u_FroxelTailFogs.z == 0) ||
			(FroxelLightCluster(cell, var_Slice) >> 24) == 0u))
	{
		vec3 coord;
		if (FroxelHistoryCoord(pc, coord))
		{
			vec4 history = texture(u_FroxelHistory, coord);
			if (history.a > 0.0 && !any(isnan(history)) && !any(isinf(history)))
			{
				out_Color = history;
				out_Dynamic = vec4(0.0);
				out_ParticleLight = vec4(0.0);
#if defined(USE_FROXEL_RGB)
				out_Extinction = vec4(texture(u_FroxelExtinction, coord).rgb, history.a);
#endif
				g_froxelKept = true;
				return;
			}
		}
	}
#endif

	float noisyFraction, localFraction, localChange, particleFraction, particleChange;
	vec2 heightSample = FroxelHeightSlice(center.xy + u_FroxelJitter.xy * temporal, slice);
	FroxelMediumSample medium = FroxelMedium(p, heightSample, debugView, true, noisyFraction, localFraction, localChange,
		particleFraction, particleChange);

	// FX particles (smoke) change all the time: where their density changed the history keeps only the
	// floor r_volumetricParticlesHistory of its weight (no long smoke ghost), not 0 (the jittered samples of a
	// drifting puff would flicker)
	float particleKeep = mix(1.0, u_FroxelParticleParams.w, smoothstep(0.02, 0.25, particleChange));

	bool blockLit = (froxelBlockFlags & FROXEL_BLOCK_LIT) != 0u;
	bool spriteLight = u_ParticleLight.x > 0.5 && (froxelBlockFlags & FROXEL_BLOCK_SPRITE) != 0u;

	// the medium at the center is only needed where the cluster has dynamic lights
	uint cluster = FroxelLightCluster(cell, var_Slice);
	if (!blockLit && u_FroxelTailFogs.z == 0)
		cluster = 0u;
#if defined(USE_FROXEL_RGB)
	FroxelMediumSample mediumCenter = FroxelMediumSample(vec3(0.0), vec3(0.0), vec3(0.0), vec3(0.0), 0.0, 0.0, 0.0, vec3(0.0));
#else
	FroxelMediumSample mediumCenter = FroxelMediumSample(vec3(0.0), vec3(0.0), vec3(0.0), vec3(0.0), 0.0, 0.0, 0.0);
#endif
	if ((cluster >> 24) != 0u || (LightFieldActive() && blockLit))
	{
		float unused0, unused1, unused2, unused3, unused4;
		vec2 heightCenter = temporal == 0.0 ? heightSample : FroxelHeightSlice(center.xy, slice);
		mediumCenter = FroxelMedium(pc, heightCenter, debugView, false, unused0, unused1, unused2, unused3, unused4);
	}

	// baked light and sun, with the phases of the lobe slots of the medium and of the global g
	FogL2Light field;
	bool l2Active = u_FogL2Settings.x > 0.0 && FogL2LightingView(debugView) &&
		(medium.extinction > 0.0 || mediumCenter.extinction > 0.0) && FogL2Sample(pc, field);
	bool mixed = u_FroxelHybridParams.w > 0.5;
	FroxelStaticLight staticLight = FroxelStaticLight(vec3(0.0), vec3(0.0), vec3(0.0), vec4(1.0), vec3(0.0));
	if ((!l2Active || mixed) && medium.extinction > 0.0)
		staticLight = BakedAndSunLight(p, pc, temporal, vec4(medium.g, g), debugView);

	// media self-shadow of the sun: the optical depth of this frame's media towards the sun, on top
	// of the geometry (cascade) shadow. Only where the froxel has a medium lit by the sun, or the
	// sprite particle light field needs it.
	float selfShadowJitter = FroxelSelfShadowJitter(cell, var_Slice, temporal);
	float mediaTau = 0.0;
	float mediaT = 1.0;
	vec3 sunGeometry = staticLight.sun;
	if (u_FroxelSelfShadow.x > 0.5 && u_FroxelSunDirection.w > 0.5 && !FroxelOriginal(RC_SELFSHADOW) &&
		((medium.extinction > 0.0 && any(greaterThan(staticLight.sunUnshadowed, vec3(0.0)))) || spriteLight))
	{
		mediaTau = FroxelMediaOpticalDepth(p, u_FroxelSunDirection.xyz, u_FroxelSelfShadow.z, 32768.0,
			int(u_FroxelSelfShadow.y), selfShadowJitter);
		mediaT = exp(-mediaTau);
	}
	staticLight.sun *= mediaT;
	// debug views 43 geometry shadow only, 44 media shadow only (45 = both, as view 3)
	if (debugView == 43)
		staticLight.sun = sunGeometry;
	else if (debugView == 44)
		staticLight.sun = staticLight.sunUnshadowed * mediaT;

	// multiple scattering octaves of the sun (r_volumetricMultiScatter, FroxelMultiScatterWeights) from
	// the media optical depth towards the sun. The geometry (cascade) shadow is lightened by at most
	// r_volumetricMultiScatterShadowFill * thickness: a thick cloud in a shadow glows a little, the shadow stays.
	// In the history like the single scattering (same jitter, same radiance clamp).
	vec3 msSun0 = vec3(0.0);
	vec3 msSun1 = vec3(0.0);
	vec3 msSun2 = vec3(0.0);
	vec3 msSunGlobal = vec3(0.0);
	float msThickness = 0.0;
	if (u_FroxelMultiScatter.x > 0.5 && u_FroxelSelfShadow.x > 0.5 && u_FroxelSunDirection.w > 0.5 &&
		!FroxelOriginal(RC_MULTISCATTER) && !FroxelOriginal(RC_SELFSHADOW) &&
		medium.extinction > 0.0 && any(greaterThan(staticLight.sunUnshadowed, vec3(0.0))))
	{
		float albedo = Luma(medium.scatter0 + medium.scatter1 + medium.scatter2) / medium.extinction;
		vec4 weights = FroxelMultiScatterWeights(mediaTau, medium.extinction, albedo);
		msThickness = weights.w;
		vec3 viewDir = normalize(p - u_FroxelViewOrigin.xyz);
		vec4 msPhase = FroxelMultiScatterPhases(weights, vec4(medium.g, g), dot(u_FroxelSunDirection.xyz, viewDir));
		vec3 sunFill = mix(sunGeometry, staticLight.sunUnshadowed, u_FroxelMultiScatter2.z * weights.w);
		vec3 sunSingle = staticLight.sun;
		vec3 sunTop = staticLight.sunUnshadowed;
		vec4 sp = staticLight.sunPhase;
		msSun0 = FroxelMultiScatterClamp(sunSingle * sp.x, sunFill * msPhase.x, sunTop, sp.x);
		msSun1 = FroxelMultiScatterClamp(sunSingle * sp.y, sunFill * msPhase.y, sunTop, sp.y);
		msSun2 = FroxelMultiScatterClamp(sunSingle * sp.z, sunFill * msPhase.z, sunTop, sp.z);
		msSunGlobal = FroxelMultiScatterClamp(sunSingle * sp.w, sunFill * msPhase.w, sunTop, sp.w);
	}

	// dynamic lights
	vec3 dynamic0 = vec3(0.0);
	vec3 dynamic1 = vec3(0.0);
	vec3 dynamic2 = vec3(0.0);
	vec3 dynamicGlobal = vec3(0.0);
	vec4 beamDust = vec4(0.0);
#ifdef USE_FIXTURE_BEAMS
	bool emptyLight = (u_FroxelTailFogs.z & 1) != 0;
	if (!emptyLight && mediumCenter.extinction <= 0.0 && u_FroxelTailFogs.w > 0 && (cluster >> 24) != 0u)
	{
		vec3 lo = texelFetch(u_FPlusLights, u_FroxelTailFogs.w).xyz;
		vec3 hi = texelFetch(u_FPlusLights, u_FroxelTailFogs.w + 1).xyz;
		emptyLight = all(greaterThanEqual(pc, lo)) && all(lessThanEqual(pc, hi));
	}
	if (mediumCenter.extinction > 0.0 || (emptyLight && (cluster >> 24) != 0u))
#else
	if (mediumCenter.extinction > 0.0 || (u_FroxelTailFogs.z != 0 && (cluster >> 24) != 0u))
#endif
	{
		vec3 viewDir = normalize(pc - u_FroxelViewOrigin.xyz);
		vec2 msMedium = vec2(mediumCenter.extinction,
			Luma(mediumCenter.scatter0 + mediumCenter.scatter1 + mediumCenter.scatter2) / max(mediumCenter.extinction, 1e-12));
		// a slot without scattering takes the g of the first: its light is multiplied by 0, and lights
		// with one g for all slots need one phase. The global g is for the sprites and the beam dust.
		vec4 lightG = vec4(mediumCenter.g, g);
		if (mediumCenter.lobes < 1.5)
			lightG.y = lightG.x;
		if (mediumCenter.lobes < 2.5)
			lightG.z = lightG.x;
		if (!spriteLight && u_FroxelTailFogs.z == 0)
			lightG.w = lightG.x;
		DynamicLights(cluster, pc, viewDir, lightG, selfShadowJitter, msMedium,
			medium.extinction, l2Active && !mixed, true, dynamic0, dynamic1, dynamic2,
			dynamicGlobal, beamDust);
		if (LightFieldActive() && blockLit && mediumCenter.extinction > 0.0)
			LightFieldLights(pc, viewDir, lightG, dynamic0, dynamic1, dynamic2, dynamicGlobal);
		dynamic0 *= u_FroxelLightParams.z;
		dynamic1 *= u_FroxelLightParams.z;
		dynamic2 *= u_FroxelLightParams.z;
		dynamicGlobal *= u_FroxelLightParams.z;
	}

	// sprite particle light field: the light at the froxel center, also where there is no medium,
	// with the global g (the sprites are no medium of the volume). Baked + sun at the center without
	// the temporal jitter (full shadow filter, no history), reused when the fog evaluated them there
	// already.
	vec3 particleLight = vec3(0.0);
	if (spriteLight)
	{
		vec3 particleStatic, particleSun;
		if (!l2Active && medium.extinction > 0.0 && temporal == 0.0 && debugView < 20)
		{
			particleStatic = staticLight.baseline;
			particleSun = FroxelSunLobe(staticLight, 3) + msSunGlobal;
		}
		else
		{
			FroxelStaticLight l = BakedAndSunLight(pc, pc, 0.0, vec4(g), 0);
			particleStatic = l.baseline;
			particleSun = FroxelSunLobe(l, 3) * mediaT + msSunGlobal;
		}

		vec3 particleDynamic = dynamicGlobal;
		if ((cluster >> 24) != 0u && (l2Active || mediumCenter.extinction <= 0.0))
		{
			vec3 viewDir = normalize(pc - u_FroxelViewOrigin.xyz);
			vec3 unused0, unused1, unused2;
			vec4 unusedDust;
			DynamicLights(cluster, pc, viewDir, vec4(g), selfShadowJitter, vec2(0.0), 0.0, false, false,
				unused0, unused1, unused2, particleDynamic, unusedDust);
			particleDynamic *= u_FroxelLightParams.z;
		}
		if (LightFieldActive() && (l2Active || mediumCenter.extinction <= 0.0))
		{
			vec3 unused0 = vec3(0.0), unused1 = vec3(0.0), unused2 = vec3(0.0), field = vec3(0.0);
			LightFieldLights(pc, normalize(pc - u_FroxelViewOrigin.xyz), vec4(g), unused0, unused1, unused2, field);
			particleDynamic = ((cluster >> 24) != 0u ? particleDynamic : vec3(0.0)) + field * u_FroxelLightParams.z;
		}

		int term = int(u_ParticleLight.y);
		if (term == 2)
			particleLight = particleStatic;
		else if (term == 3)
			particleLight = particleSun;
		else if (term == 4)
			particleLight = particleDynamic;
		else
			particleLight = particleStatic + particleSun + particleDynamic;
		if (any(isnan(particleLight)) || any(isinf(particleLight)))
			particleLight = vec3(0.0);
	}

	// the light of each lobe slot: baked + sun, and the dynamic lights
	vec3 static0 = l2Active ? FogL2Evaluate(field, medium.g.x) : vec3(0.0);
	vec3 static1 = l2Active ? FogL2Evaluate(field, medium.g.y) : vec3(0.0);
	vec3 static2 = l2Active ? FogL2Evaluate(field, medium.g.z) : vec3(0.0);
	if (!l2Active || mixed)
	{
		static0 += FroxelStaticLobe(staticLight, 0);
		static1 += FroxelStaticLobe(staticLight, 1);
		static2 += FroxelStaticLobe(staticLight, 2);
	}
	vec3 sun0 = FroxelSunLobe(staticLight, 0);
	vec3 sun1 = FroxelSunLobe(staticLight, 1);
	vec3 sun2 = FroxelSunLobe(staticLight, 2);

	// debug views 46 sun single scattering, 47 sun octaves only, 48 both (as view 3); the views of an
	// isolated shadow (2, 43, 44) stay single scattering
	vec3 ssSun0 = sun0;
	vec3 ssSun1 = sun1;
	vec3 ssSun2 = sun2;
	if (debugView == 47)
	{
		sun0 = msSun0;
		sun1 = msSun1;
		sun2 = msSun2;
	}
	else if (debugView != 2 && debugView != 43 && debugView != 44 && debugView != 46)
	{
		sun0 += msSun0;
		sun1 += msSun1;
		sun2 += msSun2;
	}

	// debug views of a single light term
	if (debugView == 2)
	{
		sun0 = staticLight.sunUnshadowed * staticLight.sunPhase.x;
		sun1 = staticLight.sunUnshadowed * staticLight.sunPhase.y;
		sun2 = staticLight.sunUnshadowed * staticLight.sunPhase.z;
		static0 = static1 = static2 = vec3(0.0);
		dynamic0 = dynamic1 = dynamic2 = vec3(0.0);
	}
	else if (debugView == 3 || (debugView >= 43 && debugView <= 48))
	{
		static0 = static1 = static2 = vec3(0.0);
		dynamic0 = dynamic1 = dynamic2 = vec3(0.0);
	}
	else if (debugView == 4 || debugView == 70)
	{
		static0 = static1 = static2 = vec3(0.0);
		sun0 = sun1 = sun2 = vec3(0.0);
	}
	else if (debugView == 5 || debugView == 20 || (debugView >= 23 && debugView <= 25))
	{
		sun0 = sun1 = sun2 = vec3(0.0);
		dynamic0 = dynamic1 = dynamic2 = vec3(0.0);
	}

	// j_scatter = sum_k S_k * L * P(g_k) (FroxelMediumSample)
	vec4 current = vec4(FroxelScatter(medium, static0 + sun0, static1 + sun1, static2 + sun2), medium.extinction);
	current += beamDust;
	// The jittered sun visibility is a sample of a froxel, not a lighting
	// change. Let history span its full shadowed/unshadowed range: clamping
	// to current * k alone erases a thin shaft whenever the sample hits a leaf,
	// and current / k biases sparsely lit froxels upwards on the next lit sample.
	vec3 sunHistoryRange = vec3(0.0);
	if (u_FroxelSunColor.w > 0.5 &&
		(debugView == 0 || debugView == 3 || (debugView >= 43 && debugView <= 48)))
	{
		sunHistoryRange = FroxelScatter(medium,
			staticLight.sunUnshadowed * staticLight.sunPhase.x,
			staticLight.sunUnshadowed * staticLight.sunPhase.y,
			staticLight.sunUnshadowed * staticLight.sunPhase.z);
	}
#if defined(USE_FROXEL_RGB)
	// r_volumetricFogRGBCompare 1: gray absorption (the mean) in the original columns
	vec3 currentExtinction = FroxelOriginal(RC_RGBEXTINCTION) ? vec3(medium.extinction) : medium.extinctionRGB;
	currentExtinction += vec3(beamDust.a);
#endif
#ifdef USE_FIXTURE_BEAMS
	if (debugView >= 75 && debugView <= 77)
	{
		current.rgb = fixtureDebugLight;
		dynamic0 = dynamic1 = dynamic2 = vec3(0.0);
		if (debugView != 77)
		{
			current.a = 0.0;
#if defined(USE_FROXEL_RGB)
			currentExtinction = vec3(0.0);
#endif
		}
	}
#endif

	// emission j_e at the froxel center: no jitter and no history (it goes to the dynamic volume), so
	// a fast fire or explosion leaves no after-image and the history clamp sees scattering only
#if defined(USE_FROXEL_SHAFT_ONLY)
	vec3 emission = blockLit ? FroxelEmission(pc, debugView, cell) : vec3(0.0);
#else
	vec3 emission = blockLit ? FroxelEmission(pc, debugView) : vec3(0.0);
#endif
	if (FroxelRainOnlyView(debugView) || (debugView >= 75 && debugView <= 77))
		emission = vec3(0.0);
	if (u_FogL2Settings.x == 3.0)
	{
		current.rgb = (l2Active ? vec3(0.0, 0.5, 0.08) : vec3(0.5, 0.02, 0.0)) * medium.extinction;
		dynamic0 = dynamic1 = dynamic2 = emission = vec3(0.0);
	}

	// debug view 17: share of the local volumes (red) and of the other media (green), integrated
	// like an emission: the integrated rg is each medium's share of the opacity along the ray
	if (debugView == 17)
		current.rgb = vec3(localFraction, 1.0 - localFraction, 0.0) * medium.extinction;

	// debug view 27: FX particle media, red = history reduction where the particle density changed,
	// green = their share of the medium, integrated like view 17
	if (debugView == 27)
		current.rgb = vec3(1.0 - particleKeep, particleFraction, 0.0) * medium.extinction;

	// debug views 35-39 of the medium sample, integrated like view 17 (value * extinction: the
	// opacity weighted value along the ray, no light):
	//   35 extinction (white = opacity)
	//   36 single scattering albedo sum_k S_k / extinction, rgb (dark = absorptive)
	//   37 lobe slots: red = slots in use / 3, green = more distinct g than slots (merged,
	//      approximated), blue = 1 - the share of the strongest slot in the scattering
	//   38 effective mixed g (scattering weighted mean cosine): red > 0 forward, blue < 0 backward
	//   39 phase of the sunlight towards the camera, the lobe mixture: P / (1 + P), 0.5 grey =
	//      isotropic, brighter forward, darker backward
	//   41 optical depth of the media towards the sun / 8 (r_volumetricSelfShadow)
	//   42 media transmittance towards the sun
	//   49 multiple scattering ratio of the sun: octaves / (single + octaves), luma (r_volumetricMultiScatter)
	//   50 optical depth: red = towards the sun / 8, green = extinction * r_volumetricMultiScatterLength / 8,
	//      blue = thickness 1 - exp(-extinction * l)
	bool mediumDebug = (debugView >= 35 && debugView <= 42 && debugView != 40) || debugView == 49 || debugView == 50;
	if (mediumDebug)
	{
		vec3 scatter = medium.scatter0 + medium.scatter1 + medium.scatter2;
		vec3 value = vec3(0.0);
		if (debugView == 35)
			value = vec3(1.0);
		else if (debugView == 36)
			value = scatter / max(medium.extinction, 1e-12);
		else if (debugView == 37)
		{
			vec3 w = vec3(Luma(medium.scatter0), Luma(medium.scatter1), Luma(medium.scatter2));
			float strongest = max(w.x, max(w.y, w.z)) / max(w.x + w.y + w.z, 1e-20);
			value = vec3(medium.lobes / 3.0, medium.merged, 1.0 - strongest);
		}
		else if (debugView == 41)
			value = vec3(mediaTau * 0.125);
		else if (debugView == 42)
			value = vec3(mediaT);
		else if (debugView == 49)
		{
			float ss = Luma(FroxelScatter(medium, ssSun0, ssSun1, ssSun2));
			float ms = Luma(FroxelScatter(medium, msSun0, msSun1, msSun2));
			value = vec3(ms / max(ss + ms, 1e-12));
		}
		else if (debugView == 50)
			value = vec3(mediaTau, medium.extinction * u_FroxelMultiScatter.w, 8.0 * msThickness) * 0.125;
		else if (debugView == 38)
		{
			float gMixed = FroxelLobeMean(medium, medium.g);
			value = vec3(max(gMixed, 0.0), 0.0, max(-gMixed, 0.0));
		}
		else
		{
			vec3 viewDir = normalize(p - u_FroxelViewOrigin.xyz);
			vec4 phases = FroxelPhases(vec4(medium.g, g), dot(u_FroxelSunDirection.xyz, viewDir));
			float phase = FroxelLobeMean(medium, phases.xyz);
			value = vec3(phase / (1.0 + phase));
		}
		current.rgb = value * medium.extinction;
	}

	// temporal accumulation with the reprojected history. Noise modulated media that move with the
	// wind use a lower weight (R_VolumetricNoise), so the drifting density leaves no trail. Where a
	// local volume moved, appeared or vanished the history is dropped in proportion to the change of
	// its density: no smoke ghost behind a moving volume, full history for static ones.
	float weight = u_FroxelTemporalParams.x;
	float froxelWeight = mix(weight, u_FroxelNoiseDetailOffset.w, noisyFraction);
	froxelWeight *= 1.0 - smoothstep(0.02, 0.25, localChange);
	froxelWeight *= particleKeep;
	if (weight > 0.0)
	{
		weight = 0.0;
		{
			vec3 coord;
			if (FroxelHistoryCoord(pc, coord))
			{
				vec4 history = texture(u_FroxelHistory, coord);

				// a corrupt history (NaN, Inf) would be fed back forever: drop it
				if (any(isnan(history)) || any(isinf(history)) || history.a < 0.0)
					history = current;

				// the light may have changed (moving shadows, switched lights): clamp the radiance
				// of the history to a range around the current one
				if (current.a > 0.0 && history.a > 0.0)
				{
					float k = u_FroxelTemporalParams.w;
					vec3 radiance = current.rgb / current.a;
					vec3 sunRange = sunHistoryRange / current.a;
					vec3 baseline = max(radiance - sunRange, vec3(0.0));
					vec3 historyRadiance = clamp(history.rgb / history.a,
						baseline / k, max(radiance, baseline * k + sunRange) + 1e-4);
					history.rgb = historyRadiance * history.a;
				}

				weight = froxelWeight;
				current = mix(current, history, weight);
#if defined(USE_FROXEL_RGB)
				vec3 historyExtinction = texture(u_FroxelExtinction, coord).rgb;
				if (any(isnan(historyExtinction)) || any(isinf(historyExtinction)) ||
					any(lessThan(historyExtinction, vec3(0.0))))
					historyExtinction = currentExtinction;
				currentExtinction = mix(currentExtinction, historyExtinction, weight);
#endif
			}
		}
	}

	if (debugView == 8)
		current.rgb = vec3(weight) * current.a;

	// one bad froxel must not poison the next frames (history) nor the integrated column
	vec4 dynamicEmission = vec4(FroxelScatter(mediumCenter, dynamic0, dynamic1, dynamic2), 1.0);
	if (debugView == 17 || mediumDebug)
		dynamicEmission.rgb = vec3(0.0);
	if (mediumDebug)
		emission = vec3(0.0);

	// j_total = j_scatter + j_emissive. Debug views: 30 scattering source, 31 emissive source,
	// 32 both (integrated with the extinction forced to 0: the sum of j * length along the ray),
	// 33 emission integrated with the real extinction (self absorption), 34 history contribution
	// (red: the history part of the scattering, green: the emission, never from history)
	if (debugView == 30)
		emission = vec3(0.0);
	else if (debugView == 31 || debugView == 33)
	{
		current.rgb = vec3(0.0);
		dynamicEmission.rgb = vec3(0.0);
	}
	else if (debugView == 34)
	{
		vec3 luma = vec3(0.2126, 0.7152, 0.0722);
		current.rgb = vec3(weight * dot(current.rgb, luma), 0.0, 0.0);
		dynamicEmission.rgb = vec3(0.0);
		emission = vec3(0.0, dot(emission, luma), 0.0);
	}
	dynamicEmission.rgb += emission;

	if (any(isnan(current)) || any(isinf(current)))
		current = vec4(0.0);
	if (any(isnan(dynamicEmission)) || any(isinf(dynamicEmission)))
		dynamicEmission = vec4(0.0, 0.0, 0.0, 1.0);

#if defined(USE_FROXEL_RGB)
	// the debug views that integrate a value * extinction measure a scalar opacity
	if (debugView == 8 || debugView == 17 || debugView == 27 || mediumDebug)
		currentExtinction = vec3(current.a);
	if (any(isnan(currentExtinction)) || any(isinf(currentExtinction)))
		currentExtinction = vec3(0.0);
	out_Extinction = vec4(max(currentExtinction, vec3(0.0)), current.a);
#endif

	out_Color = current;
	out_Dynamic = dynamicEmission;
	out_ParticleLight = vec4(particleLight, 1.0);
}

#if defined(USE_FROXEL_COMPUTE)
// Work list of the injection: an indirect dispatch command, then one entry per group,
// block x | y << 10 | slice << 20 | flags << 28
layout(std430, binding = 5) buffer FroxelBlockList
{
	uint u_BlockGroups[3];
	uint u_BlockPad;
	uint u_BlockEntries[];
};
#if defined(USE_FROXEL_DEPTH_TILES)
layout(std430, binding = 6) writeonly buffer FroxelBlockDepth { float u_BlockDepth[]; };
#elif defined(USE_FROXEL_CLASSIFY)
layout(std430, binding = 6) readonly buffer FroxelBlockDepth { float u_BlockDepth[]; };
#endif
// Keep a warp in one depth slice: adjacent lanes reuse the same media lists
// and nearby light-grid / history texels rather than mixing four slice depths.
layout(local_size_x = 8, local_size_y = 8, local_size_z = 1) in;
layout(rgba16f, binding = 0) uniform restrict writeonly image3D u_InjectOutput;
layout(r11f_g11f_b10f, binding = 1) uniform restrict writeonly image3D u_DynamicOutput;
layout(r11f_g11f_b10f, binding = 2) uniform restrict writeonly image3D u_ParticleOutput;
#if defined(USE_FROXEL_RGB)
layout(rgba16f, binding = 3) uniform restrict writeonly image3D u_ExtinctionOutput;
#endif
layout(rgba16f, binding = 4) uniform restrict writeonly image2D u_TailOutput;
layout(r16f, binding = 5) uniform restrict writeonly image3D u_MediaOutput;

ivec2 FroxelBlockGrid()
{
	return (ivec2(u_FroxelGridSize.xy) + 7) / 8;
}

#if defined(USE_FROXEL_DEPTH_TILES)
// View depth of the farthest pixel that can read the froxels of an 8x8 tile: its pixels and those of
// the two froxels around it (texture filter, MSAA edges).
uniform sampler2D u_ScreenDepthMap;
shared uint tileDepth;	// bits of a float >= 0: ordered like the float

void main()
{
	ivec2 tile = ivec2(gl_WorkGroupID.xy);
	if (gl_LocalInvocationIndex == 0u)
		tileDepth = 0u;
	barrier();

	vec2 size = vec2(textureSize(u_ScreenDepthMap, 0));
	vec2 origin = u_FroxelViewport.xy * size;
	vec2 pixelsPerFroxel = u_FroxelViewport.zw * size / u_FroxelGridSize.xy;
	ivec2 first = ivec2(floor(origin));
	ivec2 last = ivec2(ceil(origin + u_FroxelViewport.zw * size)) - 1;
	ivec2 lo = max(ivec2(floor(origin + vec2(tile * 8 - 2) * pixelsPerFroxel)), first);
	ivec2 hi = min(ivec2(ceil(origin + vec2(tile * 8 + 10) * pixelsPerFroxel)), last);
	float farthest = 0.0;
	for (int y = lo.y + int(gl_LocalInvocationID.y); y <= hi.y; y += 8)
	{
		for (int x = lo.x + int(gl_LocalInvocationID.x); x <= hi.x; x += 8)
		{
			// the view weapon is moved back to its real depth, as in FroxelSceneWorldPosition
			float depth = texelFetch(u_ScreenDepthMap, ivec2(x, y), 0).r;
			farthest = max(farthest, depth <= FROXEL_DEPTH_HACK_MAX ? depth / 0.3 : depth);
		}
	}
	atomicMax(tileDepth, floatBitsToUint(farthest));
	barrier();

	if (gl_LocalInvocationIndex == 0u)
	{
		float depth = uintBitsToFloat(tileDepth);
		float viewDepth = 1e30;
		if (depth < 1.0)
		{
			vec4 p = u_FroxelInvViewProjection * vec4(0.0, 0.0, depth * 2.0 - 1.0, 1.0);
			viewDepth = dot(p.xyz / p.w - u_FroxelViewOrigin.xyz, u_FroxelViewForward.xyz);
		}
		u_BlockDepth[tile.y * FroxelBlockGrid().x + tile.x] = viewDepth;
	}
}
#elif defined(USE_FROXEL_CLASSIFY)
// One group per block: lists the blocks with work and their flags, writes the zeros of the others.
// u_ParticleLight: x = sprite light field, z = drop the lights of the blocks behind the depth buffer
layout(std430, binding = 7) readonly buffer FroxelBlockSprites { uint u_BlockSprites[]; };
shared uint blockWork;
shared uint blockListed;

// true when the injection of this froxel writes something other than zeros
bool FroxelHasWork(in ivec2 cell, in bool lit)
{
	float temporal = u_FroxelJitter.w;
	vec3 center = vec3(vec2(cell) + 0.5, float(var_Slice) + 0.5);
	vec3 pc = FroxelWorldPosition(center);

	if (u_FroxelTailFogs.z != 0 && (FroxelLightCluster(cell, var_Slice) >> 24) != 0u)
		return true;

	vec3 coord;
	if (u_FroxelTemporalParams.x > 0.0 && FroxelHistoryCoord(pc, coord))
	{
		if (any(notEqual(texture(u_FroxelHistory, coord), vec4(0.0))))
			return true;
#if defined(USE_FROXEL_RGB)
		if (any(notEqual(texture(u_FroxelExtinction, coord).rgb, vec3(0.0))))
			return true;
#endif
	}

	float unused0, unused1, unused2, unused3, unused4;
	vec2 height = FroxelHeightSlice(center.xy + u_FroxelJitter.xy * temporal, float(var_Slice));
	if (FroxelMedium(FroxelWorldPosition(center + u_FroxelJitter.xyz * temporal), height, 0, false,
		unused0, unused1, unused2, unused3, unused4).extinction != 0.0)
		return true;
	if (!lit)
		return false;
	if (temporal != 0.0 && FroxelMedium(pc, FroxelHeightSlice(center.xy, float(var_Slice)), 0, false,
		unused0, unused1, unused2, unused3, unused4).extinction != 0.0)
		return true;
	return any(notEqual(FroxelEmission(pc, 0), vec3(0.0)));
}

void main()
{
	ivec3 block = ivec3(gl_WorkGroupID);
	ivec2 grid = FroxelBlockGrid();
	int tile = block.y * grid.x + block.x;
	ivec3 cell = ivec3(gl_GlobalInvocationID);
	bool inside = all(lessThan(cell, ivec3(u_FroxelGridSize.xyz)));
	if (gl_LocalInvocationIndex == 0u)
		blockWork = 0u;
	barrier();

	// Two slices of margin: the filter of the lookups, and pixels between the depth samples.
	bool lit = u_ParticleLight.z < 0.5 || block.z <= 2 ||
		FroxelWToDepth(float(block.z - 2) / u_FroxelGridSize.z) <= u_BlockDepth[tile];
	var_Slice = cell.z;
	FroxelCompareSetup(cell.x);
	if (inside && FroxelHasWork(cell.xy, lit))
		atomicOr(blockWork, 1u);
	barrier();

	if (gl_LocalInvocationIndex == 0u)
	{
		int bit = block.z * grid.x * grid.y + tile;
		bool sprite = lit && u_ParticleLight.x > 0.5 && ((u_BlockSprites[bit >> 5] >> uint(bit & 31)) & 1u) != 0u;
		blockListed = blockWork != 0u || sprite ? 1u : 0u;
		uint xy = uint(block.x) | (uint(block.y) << 10);
		if (blockListed != 0u)
			u_BlockEntries[atomicAdd(u_BlockGroups[0], 1u)] = xy | (uint(block.z) << 20) |
				(((lit ? FROXEL_BLOCK_LIT : 0u) | (sprite ? FROXEL_BLOCK_SPRITE : 0u)) << 28);
		if (block.z == 0)
			u_BlockEntries[atomicAdd(u_BlockGroups[0], 1u)] = xy | (FROXEL_BLOCK_TAIL << 20);
	}
	barrier();

	if (inside && blockListed == 0u)
	{
		imageStore(u_InjectOutput, cell, vec4(0.0));
		imageStore(u_DynamicOutput, cell, vec4(0.0));
#if defined(USE_FROXEL_RGB)
		imageStore(u_ExtinctionOutput, cell, vec4(0.0));
#endif
	}
}
#elif defined(USE_FROXEL_MEDIA_PASS)
// Media pass kernel: only the medium evaluation, so its register use is not
// sized by the lighting path of the full injection.
void main()
{
	ivec3 cell = ivec3(gl_GlobalInvocationID);
	if (any(greaterThanEqual(cell, ivec3(u_FroxelGridSize.xyz))))
		return;
	var_Slice = cell.z;
	imageStore(u_MediaOutput, cell, vec4(FroxelMediaExtinction(cell.xy, cell.z, FROXEL_DEBUG_VIEW)));
}
#else
void main()
{
	// a zero-sized grid only prewarms the pipeline (GLSL_PrewarmFogCompute)
	if (u_FroxelGridSize.x < 1.0)
		return;
	uint entry = u_BlockEntries[gl_WorkGroupID.x];
	uint slice = (entry >> 20) & 255u;
	bool tail = slice == FROXEL_BLOCK_TAIL;
	froxelBlockFlags = entry >> 28;
	ivec3 cell = ivec3(ivec2(entry & 1023u, (entry >> 10) & 1023u) * 8 + ivec2(gl_LocalInvocationID.xy),
		tail ? 0 : int(slice));
	if (any(greaterThanEqual(cell.xy, ivec2(u_FroxelGridSize.xy))))
		return;
	// one call site: the injection is inlined once
	var_Slice = tail ? -1 : cell.z;
	FroxelInject(cell.xy);
	if (tail)
	{
		// the analytic light of the column at the far side of the volume
		imageStore(u_TailOutput, cell.xy, out_Color);
		return;
	}
	imageStore(u_InjectOutput, cell, out_Color);
	if (!g_froxelKept)
		imageStore(u_DynamicOutput, cell, out_Dynamic);
	if (u_ParticleLight.x > 0.5 && (froxelBlockFlags & FROXEL_BLOCK_SPRITE) != 0u)
		imageStore(u_ParticleOutput, cell, out_ParticleLight);
#if defined(USE_FROXEL_RGB)
	imageStore(u_ExtinctionOutput, cell, out_Extinction);
#endif
}
#endif
#endif
