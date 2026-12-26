/*[Vertex]*/
#if defined(USE_LIGHT) && !defined(USE_FAST_LIGHT)
#define PER_PIXEL_LIGHTING
#endif
in vec2 attr_TexCoord0;
#if defined(USE_LIGHTMAP) || defined(USE_TCGEN)
in vec2 attr_TexCoord1;
in vec2 attr_TexCoord2;
in vec2 attr_TexCoord3;
in vec2 attr_TexCoord4;
#endif
in vec4 attr_Color;

in vec3 attr_Position;
in vec3 attr_Normal;
#if defined(PER_PIXEL_LIGHTING)
in vec4 attr_Tangent;
#endif

#if defined(USE_VERTEX_ANIMATION)
in vec3 attr_Position2;
in vec3 attr_Normal2;
in vec4 attr_Tangent2;
#elif defined(USE_SKELETAL_ANIMATION)
in uvec4 attr_BoneIndexes;
in vec4 attr_BoneWeights;
#endif

#if defined(USE_LIGHT) && !defined(USE_LIGHT_VECTOR)
in vec3 attr_LightDirection;
#endif
#if defined(USE_PBR_DECALS)
uniform vec2 u_DecalMaterial;
#endif

#if defined(USE_SILHOUETTE_POM)
in vec3 attr_Position2;	// silhouette POM shell data, see pom_silhouette.glsl
#endif

#if defined(USE_VS_LAYER)
// r_shadowLayered: x 1 = layered point light cube draw, y = face
uniform vec4 u_CubeLayer;
uniform mat4 u_CubeFaceViewProj[6];
#endif

layout(std140) uniform Camera
{
	mat4 u_viewProjectionMatrix;
	vec4 u_ViewInfo;
	vec3 u_ViewOrigin;
	vec3 u_ViewForward;
	vec3 u_ViewLeft;
	vec3 u_ViewUp;
	// Forward+ cluster grid of this view (tr_forwardplus.cpp, CameraBlock)
	ivec4 u_FPlusGrid;    // grid texel base, light texel base, tiles x, tiles y
	vec4 u_FPlusParams;   // tile size, depth slices, slice scale, slice bias
	vec4 u_FPlusParams2;  // viewport x, viewport y, enabled, near slice distance
	vec4 u_FPlusDebug;    // r_forwardPlusDebug, selected light, max lights per cluster, r_ltcDebug
	vec4 u_SunShadowSnap;  // grid steps per NDC unit x/y (0 = off), translation on that grid
	vec4 u_FPlusLtc;       // r_ltcSpecCutoff
};

#if !defined(USE_MD3_INSTANCING)
layout(std140) uniform Entity
{
	mat4 u_ModelMatrix;
	vec4 u_LocalLightOrigin;
	vec3 u_AmbientLight;
	float u_entityTime;
	vec3 u_DirectedLight;
	float u_FXVolumetricBase;
	vec3 u_ModelLightDir;
	float u_VertexLerp;
	vec4 u_GridAmbient[3];
	vec4 u_GridDirected[3];
	vec4 u_GridDirection[3];
	vec4 u_GridParams;
	vec4 u_GridMinimum;
	vec4 u_GridScale;
	// Vector-lit shaders read FxGridSH independently of ObjectDirect. Keep
	// the preceding members to match the CPU EntityBlock offsets.
	#if defined(USE_LIGHT_VECTOR) || defined(USE_ENTITY_SUN_SPLIT) || defined(USE_EMITTER_PROBES) || defined(USE_OBJECT_DIRECT)
	vec4 u_EntitySun;
	#endif
	#if defined(USE_LIGHT_VECTOR) || defined(USE_EMITTER_PROBES) || defined(USE_OBJECT_DIRECT)
	vec4 u_EmitterSH[9];
	vec4 u_EmitterProbeParams;
	vec4 u_FxGridSH[9];
	#endif
};
#endif

#if defined(USE_SKELETAL_ANIMATION)
layout(std140) uniform Bones
{
	mat3x4 u_BoneMatrices[MAX_G2_BONES];
};
#endif

#if defined(USE_DELUXEMAP)
uniform vec4   u_EnableTextures; // x = normal, y = deluxe, z = specular, w = cube
#endif

#if defined(USE_TCGEN) || defined(USE_LIGHTMAP)
uniform int u_TCGen0;
uniform vec3 u_TCGen0Vector0;
uniform vec3 u_TCGen0Vector1;
uniform int u_TCGen1;
#endif

#if defined(USE_TCMOD)
uniform vec4 u_DiffuseTexMatrix;
uniform vec4 u_DiffuseTexOffTurb;
#endif

uniform vec4 u_BaseColor;
uniform vec4 u_VertColor;
uniform vec4 u_Disintegration;
uniform int u_ColorGen;

#if defined(PER_PIXEL_LIGHTING) && defined(USE_NORMALMAP) && defined(USE_PARALLAXMAP)
uniform sampler2D u_NormalMap;
#endif

out vec4 var_TexCoords;
out vec4 var_Color;
#if defined(USE_EMITTER_PROBES) && !defined(PER_PIXEL_LIGHTING)
out vec3 var_EmitterColor;
#endif
out float var_LeafFlutter;	// r_leafFlutterDebug 8: displacement magnitude

#if defined(PER_PIXEL_LIGHTING)
out vec4 var_Normal;
out vec4 var_Tangent;
out vec4 var_ViewDir;
out vec4 var_LightDir;
#else
out vec3 var_Position;
out vec3 var_Normal;
#endif

#if defined(USE_SILHOUETTE_POM)
out vec2 var_PomShell;
flat out float var_PomHeader;
#endif

vec4 CalcColor(vec3 position)
{
	vec4 color = vec4(1.0);
	if (u_ColorGen == CGEN_DISINTEGRATION_1)
	{
		vec3 delta = u_Disintegration.xyz - position;
		float sqrDistance = dot(delta, delta);
		if (sqrDistance < u_Disintegration.w)
		{
			color = vec4(0.0);
		}
		else if (sqrDistance < u_Disintegration.w + 60.0)
		{
			color = vec4(0.0, 0.0, 0.0, 1.0);
		}
		else if (sqrDistance < u_Disintegration.w + 150.0)
		{
			color = vec4(0.435295, 0.435295, 0.435295, 1.0);
		}
		else if (sqrDistance < u_Disintegration.w + 180.0)
		{
			color = vec4(0.6862745, 0.6862745, 0.6862745, 1.0);
		}
		return color;
	}
	else if (u_ColorGen == CGEN_DISINTEGRATION_2)
	{
		vec3 delta = u_Disintegration.xyz - position;
		float sqrDistance = dot(delta, delta);
		if (sqrDistance < u_Disintegration.w)
		{
			return vec4(0.0);
		}
		return color;
	}
	return color;
}

#if defined(USE_TCGEN) || defined(USE_LIGHTMAP)
vec2 GenTexCoords(int TCGen, vec3 position, vec3 normal, vec3 TCGenVector0, vec3 TCGenVector1)
{
	vec2 tex = attr_TexCoord0;

	switch (TCGen)
	{
		case TCGEN_LIGHTMAP:
			tex = attr_TexCoord1;
		break;

		case TCGEN_LIGHTMAP1:
			tex = attr_TexCoord2;
		break;

		case TCGEN_LIGHTMAP2:
			tex = attr_TexCoord3;
		break;

		case TCGEN_LIGHTMAP3:
			tex = attr_TexCoord4;
		break;

		case TCGEN_ENVIRONMENT_MAPPED:
		{
			vec3 localOrigin = (inverse(u_ModelMatrix) * vec4(u_ViewOrigin, 1.0)).xyz;
			vec3 viewer = normalize(localOrigin - position);
			vec2 ref = reflect(viewer, normal).yz;
			tex.s = ref.x * -0.5 + 0.5;
			tex.t = ref.y *  0.5 + 0.5;
		}
		break;

		case TCGEN_ENVIRONMENT_MAPPED_SP:
		{
			vec3 localOrigin = (inverse(u_ModelMatrix) * vec4(u_ViewOrigin, 1.0)).xyz;
			vec3 viewer = normalize(localOrigin - position);
			vec2 ref = reflect(viewer, normal).xy;
			tex.s = ref.x * -0.5;
			tex.t = ref.y * -0.5;
		}
		break;

		case TCGEN_ENVIRONMENT_MAPPED_SP_FP:
		{
			vec2 ref = reflect(u_ModelLightDir.xyz, normal).xy;
			tex.s = ref.x * -0.5 + 0.5 * u_ModelLightDir.x;
			tex.t = ref.y * -0.5 + 0.5 * u_ModelLightDir.y;
		}
		break;

		case TCGEN_VECTOR:
		{
			tex = vec2(dot(position, TCGenVector0), dot(position, TCGenVector1));
		}
		break;
	}

	return tex;
}
#endif

#if defined(USE_TCMOD)
vec2 ModTexCoords(vec2 st, vec3 position, vec4 texMatrix, vec4 offTurb)
{
	float amplitude = offTurb.z;
	float phase = offTurb.w * 2.0 * M_PI;
	vec2 st2;
	st2.x = st.x * texMatrix.x + (st.y * texMatrix.z + offTurb.x);
	st2.y = st.x * texMatrix.y + (st.y * texMatrix.w + offTurb.y);

	vec2 offsetPos = vec2(position.x + position.z, position.y);

	vec2 texOffset = sin(offsetPos * (2.0 * M_PI / 1024.0) + vec2(phase));

	return st2 + texOffset * amplitude;
}
#endif

#if defined(USE_SKELETAL_ANIMATION)
mat4x3 GetBoneMatrix(uint index)
{
	mat3x4 bone = u_BoneMatrices[index];
	return mat4x3(
		bone[0].x, bone[1].x, bone[2].x,
		bone[0].y, bone[1].y, bone[2].y,
		bone[0].z, bone[1].z, bone[2].z,
		bone[0].w, bone[1].w, bone[2].w);
}
#endif

void main()
{
#if defined(USE_MD3_INSTANCING)
	var_Md3Instance = gl_InstanceID;
#endif

#if defined(USE_VERTEX_ANIMATION)
	vec3 position  = mix(attr_Position,    attr_Position2,    u_VertexLerp);
	vec3 normal    = mix(attr_Normal,      attr_Normal2,      u_VertexLerp);
	#if defined(PER_PIXEL_LIGHTING)
	vec3 tangent   = mix(attr_Tangent.xyz, attr_Tangent2.xyz, u_VertexLerp);
	#endif
#elif defined(USE_SKELETAL_ANIMATION)
#if defined(USE_G2_DUAL_QUAT)
	mat4x3 influence = G2_DualQuatMatrix(
		u_BoneMatrices[attr_BoneIndexes[0]], u_BoneMatrices[attr_BoneIndexes[1]],
		u_BoneMatrices[attr_BoneIndexes[2]], u_BoneMatrices[attr_BoneIndexes[3]],
		attr_BoneWeights);
#else
	mat4x3 influence =
		GetBoneMatrix(attr_BoneIndexes[0]) * attr_BoneWeights[0] +
        GetBoneMatrix(attr_BoneIndexes[1]) * attr_BoneWeights[1] +
        GetBoneMatrix(attr_BoneIndexes[2]) * attr_BoneWeights[2] +
        GetBoneMatrix(attr_BoneIndexes[3]) * attr_BoneWeights[3];
#endif

    vec3 position = influence * vec4(attr_Position, 1.0);
    vec3 normal = normalize(influence * vec4(attr_Normal - vec3(0.5), 0.0));
	#if defined(PER_PIXEL_LIGHTING)
		vec3 tangent = normalize(influence * vec4(attr_Tangent.xyz - vec3(0.5), 0.0));
	#endif
#else
	vec3 position  = attr_Position;
	vec3 normal    = attr_Normal;
  #if defined(PER_PIXEL_LIGHTING)
	vec3 tangent   = attr_Tangent.xyz;
  #endif
#endif

#if !defined(USE_SKELETAL_ANIMATION)
	normal  = normal  * 2.0 - vec3(1.0);
  #if defined(PER_PIXEL_LIGHTING)
	tangent = tangent * 2.0 - vec3(1.0);
  #endif
#endif

	vec4 wsPosition = u_ModelMatrix * vec4(position, 1.0);
#if defined(USE_PHONG_TESSELLATION)
	PhongControlPoint(wsPosition.xyz, mat3(u_ModelMatrix) * normal, attr_TexCoord0);
#endif

	// r_leafFlutter: FOLIAGE_LEAF surfaces only (leaf_flutter.glsl). The
	// object space position stays at rest for tcGen and disintegration.
	vec2 leafBands = vec2(0.0);
	float leafWeight = 0.0;
	var_LeafFlutter = 0.0;
	if (LeafFlutterEnabled())
	{
		leafWeight = LeafFlutterWeight(position);
		vec3 leafOffset = LeafFlutterOffset(wsPosition.xyz, LeafFlutterSeed(u_ModelMatrix[3].xyz),
			u_LeafFlutterParams.x, leafWeight, leafBands);
		wsPosition.xyz += leafOffset;
		var_LeafFlutter = LeafFlutterMagnitude(leafOffset);
	}

	// FOLIAGE_PLANT frond skinning (plant_skin.glsl): the normal and tangent
	// turn with their section below
	vec4 plantRotation = vec4(0.0, 0.0, 0.0, 1.0);
	if (PlantSkinEnabled())
		wsPosition.xyz = PlantSkinPosition(wsPosition.xyz, false, plantRotation);

#if defined(USE_TCGEN)
	vec2 texCoords = GenTexCoords(u_TCGen0, position.xyz, normal, u_TCGen0Vector0, u_TCGen0Vector1);
#else
	vec2 texCoords = attr_TexCoord0.st;
#endif

#if defined(USE_TCMOD)
	var_TexCoords.xy = ModTexCoords(texCoords, position, u_DiffuseTexMatrix, u_DiffuseTexOffTurb);
#else
	var_TexCoords.xy = texCoords;
#endif

	vec4 disintegration = CalcColor(position);

#if defined(USE_VS_LAYER)
	// r_shadowLayered: one draw per point light cube face, into its layer
	if (u_CubeLayer.x > 0.5)
	{
		int face = int(u_CubeLayer.y);
		gl_Layer = face;
		gl_Position = u_CubeFaceViewProj[face] * wsPosition;
	}
	else
#endif
	gl_Position = u_viewProjectionMatrix * wsPosition;

	// r_sunShadowCache 2: see generic.glsl (snap to the 1/256 pixel raster grid)
	if (u_SunShadowSnap.x > 0.0)
	{
		vec2 snapLinear = (u_viewProjectionMatrix * vec4(wsPosition.xyz, 0.0)).xy;
		gl_Position.xy = floor(snapLinear * u_SunShadowSnap.xy + 0.5) / u_SunShadowSnap.xy + u_SunShadowSnap.zw;
	}

	position  = wsPosition.xyz;
	#if defined(USE_EMITTER_PROBES)
	if (u_EmitterProbeParams.z > 0.5)
		normal = normalize(transpose(inverse(mat3(u_ModelMatrix))) * normal);
	else
	#endif
	#if defined(USE_RECON_ENTITY_IRRADIANCE)
	if (u_GridMinimum.w < 0.0 && u_GridScale.x > 0.5)
		normal = normalize(transpose(inverse(mat3(u_ModelMatrix))) * normal);
	else
	#endif
		normal = normalize(mat3(u_ModelMatrix) * normal);
  #if defined(PER_PIXEL_LIGHTING)
	tangent   = normalize(mat3(u_ModelMatrix) * tangent);
  #endif
	if (LeafFlutterEnabled())
		normal = LeafFlutterNormal(normal, leafBands, leafWeight);
	if (PlantSkinEnabled())
	{
		normal = PlantSkinDirection(plantRotation, normal);
  #if defined(PER_PIXEL_LIGHTING)
		tangent = PlantSkinDirection(plantRotation, tangent);
  #endif
	}

#if defined(USE_LIGHT_VECTOR)
	vec3 L = u_LocalLightOrigin.xyz;
#elif defined(PER_PIXEL_LIGHTING)
	vec3 L = attr_LightDirection * 2.0 - vec3(1.0);
	L = (u_ModelMatrix * vec4(L, 0.0)).xyz;
#if defined(USE_PBR_DECALS) && defined(USE_LIGHT_VERTEX)
	// Runtime marks (including skinned marks) carry no baked light vector.
	if (u_DecalMaterial.y > 0.5)
		L = normal;
#endif
#endif

#if defined(USE_LIGHTMAP)
	var_TexCoords.zw = GenTexCoords(u_TCGen1, vec3(0.0), vec3(0.0), vec3(0.0), vec3(0.0));
#endif

	#if defined(USE_EMITTER_PROBES) && !defined(PER_PIXEL_LIGHTING)
	var_EmitterColor = vec3(0.0);
	#endif
	if ( u_FXVolumetricBase > 0.0 )
	{
		vec3 viewForward = u_ViewForward.xyz;

		float d = clamp(dot(normalize(viewForward), normal), 0.0, 1.0);
		d = d * d;
		d = d * d;

		var_Color = vec4(u_FXVolumetricBase * (1.0 - d));
	}
	else
	{
		var_Color = u_VertColor * attr_Color + u_BaseColor;

		#if defined(USE_EMITTER_PROBES) && !defined(PER_PIXEL_LIGHTING)
		var_EmitterColor = var_Color.rgb * disintegration.rgb;
		#endif
		#if defined(USE_LIGHT_VECTOR) && defined(USE_FAST_LIGHT)
			#if defined(USE_RECON_ENTITY_IRRADIANCE)
			if (u_GridMinimum.w >= 0.0)
			{
			#endif
			float sqrLightDist = dot(L, L);
			float NL = clamp(dot(normal, L) / sqrt(sqrLightDist), 0.0, 1.0);
			var_Color.rgb *= u_DirectedLight * NL + u_AmbientLight;
			#if defined(USE_RECON_ENTITY_IRRADIANCE)
			}
			#endif
		#endif
	}
	var_Color *= disintegration;
	// r_plantDebug 2 / 4: segments / bones of the plant fronds
	if (PlantSkinEnabled())
	{
		vec4 plantDebug = PlantSkinDebugColor();
		if (plantDebug.a > 0.0)
			var_Color = plantDebug;
	}

#if defined(PER_PIXEL_LIGHTING)
  var_LightDir = vec4(L, 0.0);
  #if defined(USE_DELUXEMAP)
	var_LightDir -= u_EnableTextures.y * var_LightDir;
  #endif
#endif

#if defined(PER_PIXEL_LIGHTING)
	vec3 viewDir = u_ViewOrigin.xyz - position;
	var_Tangent = vec4(tangent,   (attr_Tangent.w * 2.0 - 1.0));

	#if defined(USE_NORMALMAP) && defined(USE_PARALLAXMAP)
	  vec3 bitangent = cross(normal, tangent) * var_Tangent.w;
	  mat3 TBN = mat3(tangent, bitangent, normal);
	  vec3 tangentViewDir = viewDir * TBN;

	  // normal map aspect correction for parallax mapping
	  vec2 normalSize = vec2(textureSize(u_NormalMap, 0));
	  float normalMapAspect = normalSize.y / normalSize.x;

	  tangentViewDir *= vec3(
	  	max(1.0, normalMapAspect),
	  	max(1.0, 1.0 / normalMapAspect),
	  	1.0
	  );
	#else
	  vec3 tangentViewDir = vec3(0.0);
	#endif

	// store tangent view direction in other outs to save space
	var_LightDir.w = tangentViewDir.x;
	var_Normal  = vec4(normal,    tangentViewDir.y);
	var_ViewDir = vec4(viewDir,   tangentViewDir.z);
#else
	var_Normal = normal;
	var_Position = position;
#endif

#if defined(USE_SILHOUETTE_POM)
	var_PomShell = attr_Position2.xy;
	var_PomHeader = attr_Position2.z;
#endif
}

/*[Fragment]*/
#if defined(USE_LIGHT) && !defined(USE_FAST_LIGHT)
#define PER_PIXEL_LIGHTING
#endif

layout(std140) uniform Scene
{
	vec4 u_PrimaryLightOrigin;
	vec3 u_PrimaryLightAmbient;
	int  u_globalFogIndex;
	vec3 u_PrimaryLightColor;
	float u_PrimaryLightRadius;
	float u_frameTime;
	float u_deltaTime;
	// screen-space AO (tr_ao.cpp, RB_AOSceneParams)
	// x = application: 0 legacy, 1 indirect-only, 2 split (legacy left of w)
	// y = fraction of baked (lightmap/vertex) light treated as indirect
	// z = multi-bounce approximation, w = split position in window pixels
	vec4 u_AOParams;
	// x = r_aoDebug (lightall views), y = specular occlusion mode (0 scalar,
	// 1 Lagarde, 2 cone), z = bent normal strength (0 = off), w = share of a
	// model's grid ambient darkened by the sun shadow (r_entityShadowAmbient)
	vec4 u_AOParams2;
	// common scene contract: metres/unit, squared, legacy map calibration, mode
	vec4 u_PBRParams;
	// screen-space GI source (tr_ssgi.cpp, RB_SSGISceneParams): x = source bits
	// (1 dynamic light, 2 emissive, 4 legacy glow), y = 1 linear scene / 0 legacy
	// display encoded, z = emissive scale, w = legacy glow scale (USE_SSGI)
	vec4 u_SSGIParams;
	// r_<feature>Compare split screen (tr_compare.cpp): x = split line in window
	// pixels; bit RC_x of the mask: R_CompareOriginal(RC_x) left of the line
	vec4 u_CompareSplit;
	ivec4 u_CompareMask;
};

layout(std140) uniform Camera
{
	mat4 u_viewProjectionMatrix;
	vec4 u_ViewInfo;
	vec3 u_ViewOrigin;
	vec3 u_ViewForward;
	vec3 u_ViewLeft;
	vec3 u_ViewUp;
	// Forward+ cluster grid of this view (tr_forwardplus.cpp, CameraBlock)
	ivec4 u_FPlusGrid;    // grid texel base, light texel base, tiles x, tiles y
	vec4 u_FPlusParams;   // tile size, depth slices, slice scale, slice bias
	vec4 u_FPlusParams2;  // viewport x, viewport y, enabled, near slice distance
	vec4 u_FPlusDebug;    // r_forwardPlusDebug, selected light, max lights per cluster, r_ltcDebug
	vec4 u_SunShadowSnap;  // grid steps per NDC unit x/y (0 = off), translation on that grid
	vec4 u_FPlusLtc;       // r_ltcSpecCutoff
};

#if !defined(USE_MD3_INSTANCING)
layout(std140) uniform Entity
{
	mat4 u_ModelMatrix;
	vec4 u_LocalLightOrigin;
	vec3 u_AmbientLight;
	float u_entityTime;
	vec3 u_DirectedLight;
	float u_FXVolumetricBase;
	vec3 u_ModelLightDir;
	float u_VertexLerp;
	vec4 u_GridAmbient[3];
	vec4 u_GridDirected[3];
	vec4 u_GridDirection[3];
	vec4 u_GridParams;
	vec4 u_GridMinimum;
	vec4 u_GridScale;
	// Vector-lit shaders read FxGridSH independently of ObjectDirect. Keep
	// the preceding members to match the CPU EntityBlock offsets.
	#if defined(USE_LIGHT_VECTOR) || defined(USE_ENTITY_SUN_SPLIT) || defined(USE_EMITTER_PROBES) || defined(USE_OBJECT_DIRECT)
	vec4 u_EntitySun;
	#endif
	#if defined(USE_LIGHT_VECTOR) || defined(USE_EMITTER_PROBES) || defined(USE_OBJECT_DIRECT)
	vec4 u_EmitterSH[9];
	vec4 u_EmitterProbeParams;
	vec4 u_FxGridSH[9];
	#endif
};
#endif

struct Light
{
	vec4 origin;
	vec3 color;
	float radius;
	vec4 spot;		// cone axis, cos outer angle (-2: point light), tr_spotlight.cpp
	vec4 spot2;		// cos inner angle (-1: point light), shadow (-1 none, 0 cube, 1 projected), unused, unused
	vec4 physical;	// finite source radius in world units, remaining components reserved
};

layout(std140) uniform Lights
{
	uniform mat4 u_ShadowMvp;
	uniform mat4 u_ShadowMvp2;
	uniform mat4 u_ShadowMvp3;
	vec4 u_ShadowSplits;
	vec4 u_ShadowBlend;
	vec4 u_ShadowTexelSize;
	vec4 u_ShadowDepthSpan;
	vec4 u_ShadowBias;
	vec4 u_ShadowPcss;
	vec4 u_ShadowDebug;
	int u_NumLights;
	float u_ObjectDiskX, u_ObjectDiskY, u_ObjectDiskZ;
	Light u_Lights[32];
	mat4 u_SpotShadowVP[32];	// spot light shadow views, by shadow slot (layer 6 * slot)
	vec4 u_ShadowCharacters[8];	// r_sunShadowModelLayer 2: world sphere (center, radius)
	vec4 u_ShadowCharacterInfo;	// count, r_sunShadowModelLayer cascade mask
};

uniform int u_LightMask;
// Forward+ (tr_forwardplus.cpp): light data, cluster offset / count, light indexes
uniform samplerBuffer  u_FPlusLights;
uniform usamplerBuffer u_FPlusGridMap;
uniform usamplerBuffer u_FPlusIndexMap;
#if defined(USE_LTC) && defined(PER_PIXEL_LIGHTING)
// LTC area lights (tr_arealights.cpp, tr_ltc_data.h)
uniform sampler2D u_LtcMatrixMap;    // inverse LTC matrix (m00, m02, m20, m22)
uniform sampler2D u_LtcAmplitudeMap; // norm, fresnel, 0, horizon clipped sphere form factor
#if defined(USE_LTC_SHADOWS)
uniform sampler2DArrayShadow u_LtcShadowMap;
#endif
#if defined(USE_LTC_SABER_SCREEN)
uniform sampler2D u_LtcSaberScreenMap;
uniform vec4 u_LtcScreenParams;
#endif
#endif
uniform sampler2D u_DiffuseMap;
#if defined(USE_VORONOI_FRACTURING) && defined(PER_PIXEL_LIGHTING)
uniform sampler2D u_VoronoiHeight;
#endif

#if defined(CHARACTER_SOURCES)
// w selects only world Ghoul2 receivers. z is independent: 0 outside the
// receiver budget, 1 material SH, 2 also LTC SH, 3 also plain point SH.
bool CharacterReceiver() { return u_EmitterProbeParams.w > 0.5; }
// w = 1 + linear peak limit on characters. Preserve hue, N.L and BRDF
// detail by rolling off incident light before evaluating the material.
float CharacterPointAttenuation(float attenuation, vec3 color)
{
	float limit = u_EmitterProbeParams.w - 1.0;
	float peak = attenuation * max(color.r, max(color.g, color.b));
	float knee = 0.25 * limit;
	if (limit <= 0.0 || peak <= knee)
		return attenuation;
	float excess = peak - knee;
	float span = limit - knee;
	return attenuation * ((knee + span * (excess / (span + excess))) / peak);
}
bool CharacterSource(int family) { return (CHARACTER_SOURCES & family) != 0; }
#endif

#if defined(USE_EMITTER_PROBES)
vec3 MaterialEmitterLight(vec3 N, float worldZ)
{
 if(u_EmitterProbeParams.z < 0.5) return vec3(0.0);
 float t=clamp((worldZ-u_EmitterProbeParams.x)*u_EmitterProbeParams.y,-1.0,1.0);
 int lo=t<0.0 ? 0 : 1; float w=t<0.0 ? t+1.0 : t;
 vec4 r=mix(u_EmitterSH[lo*3],u_EmitterSH[(lo+1)*3],w);
 vec4 g=mix(u_EmitterSH[lo*3+1],u_EmitterSH[(lo+1)*3+1],w);
 vec4 b=mix(u_EmitterSH[lo*3+2],u_EmitterSH[(lo+1)*3+2],w);
 return max(vec3(r.w+dot(r.xyz,N),g.w+dot(g.xyz,N),b.w+dot(b.xyz,N)),vec3(0.0));
}
#endif

#if defined(USE_RECON_ENTITY_IRRADIANCE)
vec3 ReflectedEntityLightRaw(vec3 N, float worldZ)
{
	// Orthonormal real SH in the CPU field's world basis, l*l+l+m.
	vec4 sh1 = vec4(0.282094792, -0.488602512 * N.y, 0.488602512 * N.z, -0.488602512 * N.x);
	vec3 value;
	if (u_GridMinimum.w < -1.5)
	{
		vec3 low = vec3(dot(u_GridAmbient[0], sh1), dot(u_GridAmbient[1], sh1), dot(u_GridAmbient[2], sh1));
		vec3 mid = vec3(dot(u_GridDirected[0], sh1), dot(u_GridDirected[1], sh1), dot(u_GridDirected[2], sh1));
		vec3 high = vec3(dot(u_GridDirection[0], sh1), dot(u_GridDirection[1], sh1), dot(u_GridDirection[2], sh1));
		float height = (worldZ - u_GridParams.x) * u_GridParams.y;
		value = mix(mid, height < 0.0 ? low : high, min(abs(height), 1.0));
	}
	else
	{
		value = u_GridAmbient[0].rgb * sh1.x + u_GridAmbient[1].rgb * sh1.y +
			u_GridAmbient[2].rgb * sh1.z + u_GridDirected[0].rgb * sh1.w +
			u_GridDirected[1].rgb * (1.092548431 * N.x * N.y) -
			u_GridDirected[2].rgb * (1.092548431 * N.y * N.z) +
			u_GridDirection[0].rgb * (0.315391565 * (3.0 * N.z * N.z - 1.0)) -
			u_GridDirection[1].rgb * (1.092548431 * N.x * N.z) +
			u_GridDirection[2].rgb * (0.546274215 * (N.x * N.x - N.y * N.y));
	}
	return value;
}

vec3 ReflectedEntityLight(vec3 N, float worldZ)
{
	// The CPU already applied the Lambertian 1/pi and scene conversion.
	return max(ReflectedEntityLightRaw(N, worldZ), vec3(0.0));
}
#endif

#if defined(USE_ENTITY_GRID) && defined(PER_PIXEL_LIGHTING)
#if defined(USE_ENTITY_GPU_GRID)
uniform sampler3D u_EntityGridAmbient;
uniform sampler3D u_EntityGridDirected;
uniform sampler3D u_EntityGridDirection;
uniform vec3 u_LightGridOrigin;
uniform vec3 u_LightGridCellInverseSize;
#endif

struct EntityGridSample
{
	vec3 ambient;
	vec3 directed;
	vec3 direction;
	float validity;
	vec3 cell;
};

#if defined(USE_ENTITY_GPU_GRID)
EntityGridSample SampleEntityGrid(vec3 position)
{
	EntityGridSample result;
	result.ambient = vec3(0.0);
	result.directed = vec3(0.0);
	result.direction = vec3(0.0);
	result.validity = 0.0;
	result.cell = (position - u_LightGridOrigin) * u_LightGridCellInverseSize;
	ivec3 bounds = textureSize(u_EntityGridAmbient, 0);
	ivec3 base = clamp(ivec3(floor(result.cell)), ivec3(0), bounds - ivec3(1));
	vec3 fraction = fract(result.cell);
	float weightSum = 0.0;

	// Every invalid texel is zero, while direction alpha is its validity.  A
	// filtered sample therefore contains the weighted valid sum and weight in
	// four channels; divide by the latter to exactly reproduce skip-invalid
	// interpolation.  At the outer grid boundary retain the CPU-compatible
	// linear-index behavior below (an X/Y overflow wraps into the next row).
	bvec3 interiorMin = greaterThanEqual(result.cell, vec3(0.0));
	bvec3 interiorMax = lessThan(base, bounds - ivec3(1));
	if (all(interiorMin) && all(interiorMax))
	{
		vec3 texCoord = (result.cell + vec3(0.5)) / vec3(bounds);
		vec4 encodedDirection = texture(u_EntityGridDirection, texCoord);
		weightSum = encodedDirection.a;
		result.ambient = texture(u_EntityGridAmbient, texCoord).rgb;
		result.directed = texture(u_EntityGridDirected, texCoord).rgb;
		// sum(w * (2 * encodedDirection - 1)) for valid corners only
		result.direction = encodedDirection.rgb * 2.0 - vec3(weightSum);
	}
	else
	{
		for (int corner = 0; corner < 8; corner++)
		{
			ivec3 offset = ivec3(corner & 1, (corner >> 1) & 1, (corner >> 2) & 1);
			// Match the CPU's linear BSP-array bounds check, including its edge
			// behavior when a corner crosses an X or Y row boundary.
			int linear = base.x + bounds.x * (base.y + bounds.y * base.z) +
				offset.x + bounds.x * (offset.y + bounds.y * offset.z);
			if (linear >= bounds.x * bounds.y * bounds.z)
				continue;
			ivec3 address = ivec3(linear % bounds.x,
				(linear / bounds.x) % bounds.y, linear / (bounds.x * bounds.y));
			vec3 weightAxis = vec3(offset.x != 0 ? fraction.x : 1.0 - fraction.x,
				offset.y != 0 ? fraction.y : 1.0 - fraction.y,
				offset.z != 0 ? fraction.z : 1.0 - fraction.z);
			float weight = weightAxis.x * weightAxis.y * weightAxis.z;
			vec4 encodedDirection = texelFetch(u_EntityGridDirection, address, 0);
			if (encodedDirection.a < 0.5)
				continue;
			result.ambient += weight * texelFetch(u_EntityGridAmbient, address, 0).rgb;
			result.directed += weight * texelFetch(u_EntityGridDirected, address, 0).rgb;
			result.direction += weight * (encodedDirection.rgb * 2.0 - 1.0);
			weightSum += weight;
		}
	}
	if (weightSum > 0.0)
	{
		if (weightSum < 0.99)
		{
			result.ambient /= weightSum;
			result.directed /= weightSum;
		}
		result.validity = weightSum;
		float directionLength = length(result.direction);
		if (directionLength > 1e-5)
			result.direction /= directionLength;
	}
	if (u_GridScale.z < 0.5)
	{
		result.ambient *= ENTITY_GRID_LDR_RANGE;
		result.directed *= ENTITY_GRID_LDR_RANGE;
	}
	result.ambient *= u_GridScale.x;
	result.directed *= u_GridScale.y;
	return result;
}

#if defined(USE_ENTITY_GRID_L1)
// r_entityLightProbes: the three volumes hold L1 irradiance probes per colour channel (R, G, B),
// xyz = C1, w = C0 (< 0: a cell in a wall), linear, scaled at load: I_c(N) = C0_c + C1_c . N.
// Same manual 8 cell fetch as SampleEntityGrid: wall cells are skipped and the rest renormalized
// (hardware filtering would blend the probes inside the walls in).
struct EntityProbeSample
{
	vec3 c0;
	vec3 c1R;
	vec3 c1G;
	vec3 c1B;
	float validity;
};

EntityProbeSample SampleEntityProbe(vec3 position)
{
	EntityProbeSample result;
	result.c0 = vec3(0.0);
	result.c1R = vec3(0.0);
	result.c1G = vec3(0.0);
	result.c1B = vec3(0.0);
	result.validity = 0.0;
	vec3 cell = (position - u_LightGridOrigin) * u_LightGridCellInverseSize;
	ivec3 bounds = textureSize(u_EntityGridAmbient, 0);
	ivec3 base = clamp(ivec3(floor(cell)), ivec3(0), bounds - ivec3(1));
	vec3 fraction = fract(cell);
	float weightSum = 0.0;
	for (int corner = 0; corner < 8; corner++)
	{
		ivec3 offset = ivec3(corner & 1, (corner >> 1) & 1, (corner >> 2) & 1);
		int linear = base.x + bounds.x * (base.y + bounds.y * base.z) +
			offset.x + bounds.x * (offset.y + bounds.y * offset.z);
		if (linear >= bounds.x * bounds.y * bounds.z)
			continue;
		ivec3 address = ivec3(linear % bounds.x,
			(linear / bounds.x) % bounds.y, linear / (bounds.x * bounds.y));
		vec3 weightAxis = vec3(offset.x != 0 ? fraction.x : 1.0 - fraction.x,
			offset.y != 0 ? fraction.y : 1.0 - fraction.y,
			offset.z != 0 ? fraction.z : 1.0 - fraction.z);
		float weight = weightAxis.x * weightAxis.y * weightAxis.z;
		vec4 r = texelFetch(u_EntityGridAmbient, address, 0);
		if (r.w < -0.5)
			continue;
		vec4 g = texelFetch(u_EntityGridDirected, address, 0);
		vec4 b = texelFetch(u_EntityGridDirection, address, 0);
		result.c0 += weight * vec3(r.w, g.w, b.w);
		result.c1R += weight * r.xyz;
		result.c1G += weight * g.xyz;
		result.c1B += weight * b.xyz;
		weightSum += weight;
	}
	if (weightSum > 0.0)
	{
		float inv = 1.0 / weightSum;
		result.c0 *= inv;
		result.c1R *= inv;
		result.c1G *= inv;
		result.c1B *= inv;
		result.validity = weightSum;
	}
	return result;
}

vec3 EntityProbeIrradiance(in EntityProbeSample probe, in vec3 N)
{
	return max(probe.c0 + vec3(dot(probe.c1R, N), dot(probe.c1G, N), dot(probe.c1B, N)), vec3(0.0));
}
#endif
#endif

EntityGridSample SampleEntityMultiPoint(float worldZ)
{
	EntityGridSample result;
	float height = clamp((worldZ - u_GridParams.x) * u_GridParams.y, 0.0, 1.0);
	float t = height < 0.5 ? clamp((height - 0.12) / 0.38, 0.0, 1.0) :
		1.0 + clamp((height - 0.5) / 0.38, 0.0, 1.0);
	int lo = t < 1.0 ? 0 : 1;
	int hi = lo + 1;
	float blend = fract(min(t, 1.99999));
	result.ambient = mix(u_GridAmbient[lo].rgb, u_GridAmbient[hi].rgb, blend);
	result.directed = mix(u_GridDirected[lo].rgb, u_GridDirected[hi].rgb, blend);
	vec3 direction = mix(u_GridDirection[lo].rgb, u_GridDirection[hi].rgb, blend);
	float directionLength = length(direction);
	result.direction = directionLength > 1e-5 ? direction / directionLength : vec3(0.0);
	result.validity = 1.0;
	result.cell = vec3(0.0);
	return result;
}

vec3 EntityGridSRGBDecode(vec3 color)
{
	color = max(color, vec3(0.0));
	vec3 lo = color * (1.0 / 12.92);
	vec3 hi = pow((color + vec3(0.055)) * (1.0 / 1.055), vec3(2.4));
	return mix(lo, hi, greaterThan(color, vec3(0.04045)));
}

vec3 EntityGridAmbientCompatibility(vec3 ambient)
{
	ambient = min(ambient + u_GridMinimum.rgb, vec3(u_GridMinimum.w));
	if (u_GridParams.w > 0.5)
		ambient = EntityGridSRGBDecode(ambient);
	return ambient;
}

vec3 EntityGridDirectedCompatibility(vec3 directed)
{
	if (u_GridParams.w > 0.5)
		directed = EntityGridSRGBDecode(directed);
	return directed;
}
#endif

#if defined(USE_LIGHTMAP)
uniform sampler2D u_LightMap;
#endif

uniform sampler2D u_EmissiveMap;

#if defined(USE_BEVEL_NORMALS)
uniform sampler2D u_BevelNormalMap;
uniform float u_BevelStrength;
#endif

#if defined(PER_PIXEL_LIGHTING)
#if defined(USE_NORMALMAP)
uniform sampler2D u_NormalMap;
#endif

#if defined(USE_DELUXEMAP)
uniform sampler2D u_DeluxeMap;
#endif

#if defined(USE_SPECULARMAP)
uniform sampler2D u_SpecularMap;
#endif
// Shared by skinMask and materialMap. Mixed skin/eye stages pack skin
// scatter in R and material coverage in B of the same image.
uniform sampler2D u_SkinMaskMap;

#ifdef OBJECT_DISK_PROJECTION
uniform sampler2DArray u_ShadowMap;
#endif
#if defined(USE_SHADOWMAP)
#if defined(USE_SHADOWS2)
uniform sampler2DArray u_ShadowMap;
#else
uniform sampler2DArrayShadow u_ShadowMap;
#endif

#if defined(USE_SMOKE_SHADOWS) || defined(USE_SMOKE_SUN_SHADOWS)
float SmokeShadowTransmittance(sampler3D shadowMap, vec2 ndc, vec2 depth, float axial)
{
	if (axial <= depth.x || any(greaterThan(abs(ndc), vec2(1.0))))
		return 1.0;

	float layer = min((axial - depth.x) / depth.y, 1.0) * float(SMOKE_SHADOW_LAYERS - 1);
	vec3 coord = vec3(ndc * 0.5 + 0.5, (layer + 0.5) / float(SMOKE_SHADOW_LAYERS));
	return exp(-textureLod(shadowMap, coord, 0.0).r);
}
#endif

#if defined(USE_SMOKE_SUN_SHADOWS)
uniform sampler3D u_SmokeSunShadowMap;
uniform vec4 u_SmokeSunShadowProjection[4]; // scaled right/up, forward, origin
uniform vec2 u_SmokeSunShadowDepth; // near, span; zero span when inactive

float SmokeSunShadow(vec3 position)
{
	if (u_SmokeSunShadowDepth.y <= 0.0)
		return 1.0;

	vec3 offset = position - u_SmokeSunShadowProjection[3].xyz;
	vec2 ndc = vec2(dot(offset, u_SmokeSunShadowProjection[0].xyz),
		dot(offset, u_SmokeSunShadowProjection[1].xyz));
	float axial = dot(offset, u_SmokeSunShadowProjection[2].xyz);
	float transmittance = SmokeShadowTransmittance(u_SmokeSunShadowMap, ndc, u_SmokeSunShadowDepth, axial);
	float edge = max(abs(ndc.x), abs(ndc.y));
	return mix(transmittance, 1.0, smoothstep(0.9, 1.0, edge));
}
#endif

#if defined(USE_CLOUD_SHADOWS)
// cloud shadows (r_cloudShadows, tr_clouds.cpp): the clouds' sun transmittance on a ground plane around the
// camera; a point below the clouds slides along the sun onto that plane. u_CloudShadow[0]: centre xy, 1 / extent
// (world units), plane z; [1]: sun xy / sun z, strength, enabled
uniform sampler2D u_CloudShadowMap;
uniform vec4 u_CloudShadow[2];

float CloudShadow(in vec3 position)
{
	// r_cloudShadowsCompare 1: no cloud shadow left of the split line
	if (u_CloudShadow[1].w < 0.5 || R_CompareOriginal(RC_CLOUDSHADOWS) || R_CompareOriginal(RC_CLOUDS))
		return 1.0;
	vec2 q = position.xy - u_CloudShadow[1].xy * (position.z - u_CloudShadow[0].w);
	vec2 uv = (q - u_CloudShadow[0].xy) * u_CloudShadow[0].z + 0.5;
	float T = textureLod(u_CloudShadowMap, uv, 0.0).r;
	vec2 edge = abs(uv - 0.5);
	float inside = 1.0 - smoothstep(0.42, 0.5, max(edge.x, edge.y));
	return mix(1.0, T, inside * u_CloudShadow[1].z);
}
#endif
#endif

#if defined(USE_SSAO)
uniform sampler2D u_SSAOMap;
#endif

#if defined(USE_DSHADOWS)
uniform sampler2DArrayShadow u_ShadowMap2;
#endif

#if defined(USE_RT_DSHADOWS)
// r_dlightMode 3: ray traced visibility of up to four lights of this view (tr_rtshadows.cpp),
// one channel each; u_ViewInfo.z = channels traced in this view
uniform sampler2D u_RtShadowMap;
#endif

#if defined(PER_PIXEL_LIGHTING) && defined(USE_SPECULARMAP)
uniform sampler2D u_EnvBrdfMap;
#endif
#if defined(USE_CUBEMAP)
uniform samplerCube u_CubeMap;
#if defined(USE_ROOM_CUBE)
uniform samplerCube u_RoomCube;
uniform vec4 u_RoomInfo; // probe - eye, horizontal half width (zero disables)
#endif
#endif
#if defined(USE_DIFFUSE_IBL) && defined(USE_LIGHT_VECTOR)
uniform samplerCube u_DiffuseIrradianceMap;
uniform sampler2D u_ProbeAverageMap;
// x = blend, y = debug mode, z = zero-based probe index, w = valid probe
uniform vec4 u_DiffuseIBLParams;
#endif
#endif

// x = glow out, y = deluxe, z = screen shadow, w = cube
uniform vec4 u_EnableTextures;
// rgb = linear scale; |w| = 0 disabled, 1 explicit, 2 auto source; sign = legacy/linear scene
uniform vec4 u_EmissiveParams;

uniform vec4 u_NormalScale;
uniform vec4 u_SpecularScale;
// r_autoPBRDebug (tr_autopbr.cpp): rgb = material class / source color, a = 1 when on
uniform vec4 u_MaterialDebug;
#if defined(USE_DETAIL_TEXTURE) && defined(PER_PIXEL_LIGHTING)
uniform sampler2DArray u_DetailTextureMap;
uniform vec4 u_DetailTextureParams; // layer, UV repeat, slope scale, roughness scale
uniform float u_DetailTextureColor;
  #if defined(USE_DETAIL_TEXTURE_MICRO)
uniform vec4 u_DetailTextureMicroParams; // generator, cells per UV tile, strength, longitudinal scale
  #endif
#endif
// x: materialType (0 standard, 1 hair, 2 eye), y: materialMap present,
// z: hair anisotropy, w: r_materialModelDebug
uniform vec4 u_MaterialModel;
#if defined(USE_SNOW_MATERIAL)
uniform int u_SnowMaterial;
#endif
// x: material semantic version, y: legacy roughness migration,
// z: r_brdfEnergyCompensation, w: r_pbrEnergyDebug
uniform vec4 u_PBRMaterial;
#if defined(USE_PBR_DECALS)
uniform vec2 u_DecalMaterial;
#endif
uniform float u_LeafFlutterDebug;	// r_leafFlutterDebug 8: color by var_LeafFlutter
#if defined(USE_SPECULAR_AA) && defined(USE_SPECULARMAP) && !defined(USE_CLOTH_BRDF)
#define USE_GGX_SPECULAR_AA
// GGX normal-variance filtering: strength, max added perceptual roughness,
// debug view (1 material r, 2 material alpha, 3 effective r, 4 delta,
// 5 normal variance, 6 effective alpha), unused.
uniform vec4 u_SpecularAAParams;
#endif

#if defined(USE_LIQUID_SUN) || defined(USE_LIQUID_LOCAL) || defined(USE_LIQUID_BAKED) || defined(USE_WATER_REFLECTION_CAUSTICS)
// underwater direct light (tr_liquid.cpp RB_LiquidSurfaceSetupDraw): x 1 = this draw takes it
uniform vec4 u_LiquidSurface;
#endif

#if defined(USE_WETNESS) && defined(PER_PIXEL_LIGHTING)
// rain wetness, tr_weather.cpp RB_WeatherWetnessBind
uniform sampler2D u_WeatherDepthMap; // static depth, or persistent water/depth (rg)
uniform mat4 u_WeatherMvp;
uniform vec4 u_RainFlow;
// Film shares the weather bindings. Its response fields carry film strength,
// absorption strength and normal flattening. Params2.w carries the automatic
// absorption scale. Params3 carries world leveling, authored porosity
// (-1: automatic), material class and legacy metallic class.
uniform vec4 u_WetnessParams;  // strength (< 0: excluded draw), roughness scale, darkening, normal flattening
uniform vec4 u_WetnessParams2; // depth bias, normal offset (world), debug view, split x
uniform vec4 u_WetnessParams3; // facing floor, physical porosity (0/1), material class, persistent world (0/1)
uniform vec4 u_PuddleParams;   // coverage (0: off, < 0: excluded draw), roughness, slope min, slope max
uniform vec4 u_PuddleParams2;  // 1 / pattern scale, edge model on, fringe darkening, film roughness
uniform vec4 u_PuddleHeight;   // relief depth low, 1 / (high - low) (0: no usable height), softness, fill bias
uniform vec4 u_PuddleRipple; // normal slope scale, 1 / cell size, drop clock, density
uniform vec2 u_PuddleRippleAge; // youngest and oldest valid impacts, in clock cycles
uniform vec4 u_RunoffParams;   // strength (0: off, < 0: excluded draw), 1 / scale (world), flow clock (cells, mod 256), probe offset (world)
uniform vec4 u_RunoffParams2;  // wind shear x, y (per unit of fall), windward amount, pattern origin z
uniform vec4 u_RunoffFrame;    // pattern frame: horizontal axis a1 (world xy), origin xy
uniform vec4 u_WeatherMaterial; // debug: weatherResponse wetness, puddle, runoff scale, exclusion reason
uniform vec4 u_PrecipitationOptics[3]; // wet film/strength, puddle/persistence, runoff/profile active
uniform vec4 u_WaterContact[25]; // params + 12 displaced boundary segment endpoint pairs
#endif
// Runtime A/B for the standard PBR diffuse model: 0 = Lambert, 1 = Burley/Disney
uniform int u_DiffuseBRDF;
uniform float u_ParallaxBias;
uniform float u_WeatherImpactClass; // >= 0 only while filling the R8 weather class attachment
#if defined(USE_PARALLAXMAP)
// tr_pom.cpp R_PomSetUniforms, docs/rend2-pom.md
uniform vec4 u_PomShadow;		// self shadow strength (0 = off), steps, start bias (depth), softness
uniform vec4 u_PomTraversal;	// adaptive steps (0 = legacy 16 + 8), min steps, max steps, binary steps
uniform vec4 u_PomLod;			// fade start, 1 / fade width (0 = no fade), self shadowed local lights (>= 256 all)
uniform vec4 u_PomDebug;		// frozen sun direction (0 = live), r_pomDebug view
#endif

// r_<feature>Compare split screen (tr_compare.cpp): the per draw values of the compared features,
// with the original ones left of the split line (R_CompareOriginal). R_CompareSetup fills them first
// thing in main; the rest of the shader reads these instead of the uniforms.
uniform vec4 u_CompareSpecularScale;	// r_autoPBR(Roughness)Compare: the material of the original side
uniform vec4 u_CompareParams;			// x = 1: u_SpecularMap is the generated r_autoPBRRoughness map
vec4 g_SpecularScale;
vec4 g_MaterialModel;
vec4 g_PBRMaterial;
int g_DiffuseBRDF;
bool g_OriginalMaterial;	// the original side of r_autoPBRCompare / r_autoPBRRoughnessCompare
#if defined(USE_GGX_SPECULAR_AA)
vec4 g_SpecularAAParams;
#endif
#if defined(PER_PIXEL_LIGHTING) && defined(USE_DIFFUSE_IBL) && defined(USE_LIGHT_VECTOR)
vec4 g_DiffuseIBLParams;
#endif
#if defined(USE_PARALLAXMAP)
vec4 g_PomShadow;
#endif

void R_CompareSetup()
{
	g_OriginalMaterial = R_CompareOriginal(RC_AUTOPBR) || R_CompareOriginal(RC_AUTOPBRROUGHNESS);
	g_SpecularScale = g_OriginalMaterial ? u_CompareSpecularScale : u_SpecularScale;
	g_MaterialModel = u_MaterialModel;
	if (R_CompareOriginal(RC_MATERIALMODELS))
		g_MaterialModel.x = 0.0;	// standard material
	g_PBRMaterial = u_PBRMaterial;
	if (R_CompareOriginal(RC_ENERGYCOMPENSATION))
		g_PBRMaterial.z = 0.0;
	g_DiffuseBRDF = R_CompareOriginal(RC_DIFFUSEBRDF) ? 0 : u_DiffuseBRDF;
#if defined(USE_GGX_SPECULAR_AA)
	g_SpecularAAParams = u_SpecularAAParams;
	if (R_CompareOriginal(RC_SPECULARAA))
		g_SpecularAAParams.xy = vec2(0.0);	// no added roughness
#endif
#if defined(PER_PIXEL_LIGHTING) && defined(USE_DIFFUSE_IBL) && defined(USE_LIGHT_VECTOR)
	g_DiffuseIBLParams = u_DiffuseIBLParams;
	if (R_CompareOriginal(RC_DIFFUSEIBL))
		g_DiffuseIBLParams.w = 0.0;
#endif
#if defined(USE_PARALLAXMAP)
	g_PomShadow = u_PomShadow;
	if (R_CompareOriginal(RC_POMSELFSHADOW))
		g_PomShadow.x = 0.0;
#endif
#if defined(USE_LIQUIDS)
	g_liquidCausticOriginal = R_CompareOriginal(RC_WATERCAUSTICS);
#endif
}

#if defined(PER_PIXEL_LIGHTING) && defined(USE_CUBEMAP)
uniform vec4 u_CubeMapInfo;
#endif

#if defined(USE_ALPHA_TEST)
uniform int u_AlphaTestType;
#endif

#if defined(USE_SSDM) && defined(PER_PIXEL_LIGHTING)
uniform vec4 u_SSDMViewport;
flat in vec4 ssdm_Clip[3];
flat in vec4 ssdm_TexCoords[3];
flat in vec4 ssdm_Color[3];
flat in vec4 ssdm_Normal[3];
flat in vec4 ssdm_Tangent[3];
flat in vec4 ssdm_ViewDir[3];
flat in vec4 ssdm_LightDir[3];
flat in float ssdm_LeafFlutter[3];
vec4 var_TexCoords;
vec4 var_Color;
vec4 var_Normal;
vec4 var_Tangent;
vec4 var_ViewDir;
vec4 var_LightDir;
float var_LeafFlutter;

vec3 SSDMBarycentrics(vec2 pixel)
{
 vec2 p=(pixel-u_SSDMViewport.xy)/u_SSDMViewport.zw*2.0-1.0;
 vec2 a=ssdm_Clip[0].xy/ssdm_Clip[0].w;
 vec2 b=ssdm_Clip[1].xy/ssdm_Clip[1].w-a;
 vec2 c=ssdm_Clip[2].xy/ssdm_Clip[2].w-a;
 vec2 d=p-a; float det=b.x*c.y-b.y*c.x;
 float inv=abs(det)>1e-12 ? 1.0/det : 0.0;
 float v=(d.x*c.y-d.y*c.x)*inv,w=(b.x*d.y-b.y*d.x)*inv;
 return vec3(1.0-v-w,v,w);
}
vec3 SSDMPerspective(vec3 bary)
{
 vec3 q=bary/vec3(ssdm_Clip[0].w,ssdm_Clip[1].w,ssdm_Clip[2].w);
 return q/max(dot(q,vec3(1.0)),1e-12);
}
void SSDMAttributes(vec3 q)
{
 var_TexCoords=ssdm_TexCoords[0]*q.x+ssdm_TexCoords[1]*q.y+ssdm_TexCoords[2]*q.z;
 var_Color=ssdm_Color[0]*q.x+ssdm_Color[1]*q.y+ssdm_Color[2]*q.z;
 var_Normal=ssdm_Normal[0]*q.x+ssdm_Normal[1]*q.y+ssdm_Normal[2]*q.z;
 var_Tangent=ssdm_Tangent[0]*q.x+ssdm_Tangent[1]*q.y+ssdm_Tangent[2]*q.z;
 var_ViewDir=ssdm_ViewDir[0]*q.x+ssdm_ViewDir[1]*q.y+ssdm_ViewDir[2]*q.z;
 var_LightDir=ssdm_LightDir[0]*q.x+ssdm_LightDir[1]*q.y+ssdm_LightDir[2]*q.z;
 var_LeafFlutter=ssdm_LeafFlutter[0]*q.x+ssdm_LeafFlutter[1]*q.y+ssdm_LeafFlutter[2]*q.z;
}
#else
in vec4 var_TexCoords;
in vec4 var_Color;
#if defined(USE_EMITTER_PROBES) && !defined(PER_PIXEL_LIGHTING)
in vec3 var_EmitterColor;
#endif
in float var_LeafFlutter;

#if defined(PER_PIXEL_LIGHTING)
in vec4 var_Normal;
in vec4 var_Tangent;
in vec4 var_ViewDir;
in vec4 var_LightDir;
#else
in vec3 var_Position;
in vec3 var_Normal;
#endif

#endif

#if defined(USE_SILHOUETTE_POM)
in vec2 var_PomShell;
flat in float var_PomHeader;
// texture gradients of the material maps: the foot point derivatives of the
// shell fragment (the hit coordinate jumps at the displaced silhouette)
vec2 g_pomGradX;
vec2 g_pomGradY;
#endif


#if defined(USE_SSDM) && defined(PER_PIXEL_LIGHTING)
uniform vec4 u_SSDMParams;
uniform sampler2D u_SSDMHitMap;
uniform sampler2D u_SSDMDepthMap;
uniform vec4 u_SSDMControl;
vec2 g_ssdmGradX, g_ssdmGradY;
vec4 SSDMMaterialSample(sampler2D image,vec2 uv)
{
 return textureGrad(image,uv,g_ssdmGradX,g_ssdmGradY);
}
#endif


#if defined(USE_SSDM) && defined(PER_PIXEL_LIGHTING)
#define SSDM_SAMPLE(image, uv) SSDMMaterialSample(image, uv)
#else
#define SSDM_SAMPLE(image, uv) texture(image, uv)
#endif

#if defined(USE_SKY_DIFFUSE)
uniform samplerBuffer u_SkyDiffuseBuffer;
uniform vec4 u_SkyDiffuseParams; // mode, samples, BVH node count, dome shape
uniform vec4 u_SkyDiffuseDome; // dome RGB and first prefilter triangle texel
uniform vec4 u_SkyDiffuseBounds; // sphere enclosing all world SURF_SKY triangles
uniform vec4 u_SkyDiffuseSun; // direction to the disc and one minus cosine of angular radius
uniform vec4 u_SkyDiffuseSunRgb; // direct sun RGB and prefilter triangle count

float SkyDiffuseTriangle(vec3 origin, vec3 dir, vec3 v0, int slot)
{
	vec3 e1 = texelFetch(u_SkyDiffuseBuffer, slot + 1).xyz;
	vec3 e2 = texelFetch(u_SkyDiffuseBuffer, slot + 2).xyz;
	vec3 p = cross(dir, e2);
	float det = dot(e1, p);
	if (abs(det) < 1.0e-12)
		return 0.0;
	vec3 offset = origin - v0;
	float invDet = 1.0 / det;
	float u = dot(offset, p) * invDet;
	if (u < 0.0 || u > 1.0)
		return 0.0;
	vec3 q = cross(offset, e1);
	float v = dot(dir, q) * invDet;
	if (v < 0.0 || u + v > 1.0)
		return 0.0;
	return dot(e2, q) * invDet;
}

// The static shadow BVH layout, with the class of the closest triangle in v0.w.
// A traversal that exhausts its budget cannot certify visible sky.
bool SkyDiffuseVisible(vec3 origin, vec3 dir)
{
	vec3 invDir = 1.0 / mix(dir, vec3(1.0e-20), lessThan(abs(dir), vec3(1.0e-20)));
	int count = int(u_SkyDiffuseParams.z);
	float closest = 1.0e9;
	float classification = 0.0;
	int i = 0;
	const float tMin = 0.02;
	int skyCount = int(u_SkyDiffuseSunRgb.w);
	// A small sky mesh can determine the ray end before walking the big
	// world tree. Then any nearer opaque contact is sufficient.
	for (int j = 0; j < skyCount; ++j)
	{
		int slot = int(u_SkyDiffuseDome.w) + j * 3;
		float dist = SkyDiffuseTriangle(origin, dir, texelFetch(u_SkyDiffuseBuffer, slot).xyz, slot);
		if (dist > tMin && dist < closest)
			closest = dist;
	}
	if (skyCount > 0 && closest == 1.0e9)
		return false;
	for (int step = 0; step < 768 && i < count; ++step)
	{
		vec4 n0 = texelFetch(u_SkyDiffuseBuffer, i * 2);
		vec4 n1 = texelFetch(u_SkyDiffuseBuffer, i * 2 + 1);
		vec3 a = (n0.xyz - origin) * invDir;
		vec3 b = (n1.xyz - origin) * invDir;
		vec3 lo = min(a, b), hi = max(a, b);
		int link = int(n1.w);
		float enter = max(tMin, max(lo.x, max(lo.y, lo.z)));
		float exit = min(closest, min(hi.x, min(hi.y, hi.z)));
		if (enter <= exit)
		{
			if (n0.w < 0.0)
			{
				++i;
				continue;
			}
			int first = count * 2 + int(n0.w) * 3;
			for (int j = 0; j < (link & 7); ++j)
			{
				int slot = first + j * 3;
				vec4 v0 = texelFetch(u_SkyDiffuseBuffer, slot);
				if (skyCount > 0 && v0.w > 0.5)
					continue;
				float dist = SkyDiffuseTriangle(origin, dir, v0.xyz, slot);
				if (skyCount > 0 && dist > tMin && dist <= closest)
					return false;
				if (dist > tMin && (dist < closest || (dist == closest && v0.w < classification)))
				{
					closest = dist;
					classification = v0.w;
				}
			}
		}
		i = link >> 3;
	}
	return i == count && (skyCount > 0 || classification > 0.5);
}

mat3 SkyDiffuseFrame(vec3 axis)
{
	vec3 x = normalize(cross(abs(axis.z) < 0.99 ? vec3(0, 0, 1) : vec3(0, 1, 0), axis));
	return mat3(x, cross(axis, x), axis);
}

vec3 SkyDiffuseDirection(mat3 frame, float span, int sampleIndex, int sampleCount)
{
	float d = span * (float(sampleIndex) + 0.5) / float(sampleCount);
	float r = sqrt(d * (2.0 - d));
	float angle = 6.28318530718 * fract(float(sampleIndex) * 0.61803398875);
	return frame * vec3(r * cos(angle), r * sin(angle), 1.0 - d);
}

vec2 SkyDiffuseIntegral(vec3 origin, vec3 N, bool showVisibility)
{
	vec3 offset = u_SkyDiffuseBounds.xyz - origin;
	float distanceSquared = dot(offset, offset);
	float radiusSquared = u_SkyDiffuseBounds.w * u_SkyDiffuseBounds.w;
	bool cap = distanceSquared > radiusSquared;
	float ratio = min(radiusSquared / max(distanceSquared, 1.0), 1.0);
	// Outside the sphere, restrict samples to the cap that can reach it.
	float span = cap ? ratio / (1.0 + sqrt(1.0 - ratio)) : 1.0;
	vec3 axis = cap ? normalize(offset) : vec3(0, 0, 1);
	mat3 frame = SkyDiffuseFrame(axis);
	int samples = int(u_SkyDiffuseParams.y);
	float integral = 0.0;
	float visible = 0.0;
	for (int j = 0; j < samples; ++j)
	{
		vec3 dir = SkyDiffuseDirection(frame, span, j, samples);
		float cosine = max(dot(N, dir), 0.0);
		if (dir.z <= 0.0 || (!showVisibility && cosine == 0.0) || !SkyDiffuseVisible(origin, dir))
			continue;
		float distribution = u_SkyDiffuseParams.w < 1.5 ?
			3.0 * (1.0 + 2.0 * dir.z) / 7.0 : 1.4 - 0.6 * dir.z;
		integral += distribution * cosine;
		visible += 1.0;
	}
	// Solid angle of the sampled region is 2*pi*span.
	return vec2(2.0 * integral, visible) * span / float(samples);
}

float SkyDiffuseSun(vec3 origin, vec3 N)
{
	const int samples = 4;
	mat3 frame = SkyDiffuseFrame(u_SkyDiffuseSun.xyz);
	float response = 0.0;
	for (int j = 0; j < samples; ++j)
	{
		vec3 dir = SkyDiffuseDirection(frame, u_SkyDiffuseSun.w, j, samples);
		float cosine = max(dot(N, dir), 0.0);
		if (dir.z > 0.0 && cosine > 0.0 && SkyDiffuseVisible(origin, dir))
			response += cosine;
	}
	return response / float(samples);
}
#endif

out vec4 out_Color;
out vec4 out_Glow;

vec3 EmissiveLinearToLegacyScene(in vec3 color)
{
	vec3 lo = 12.92 * color;
	vec3 hi = 1.055 * pow(color, vec3(1.0 / 2.4)) - 0.055;
	return mix(lo, hi, greaterThanEqual(color, vec3(0.0031308)));
}

vec3 EmissiveLegacySceneToLinear(in vec3 color)
{
	color = max(color, vec3(0.0));
	vec3 lo = color * (1.0 / 12.92);
	vec3 hi = pow((color + vec3(0.055)) * (1.0 / 1.055), vec3(2.4));
	return mix(lo, hi, greaterThan(color, vec3(0.04045)));
}

#if defined(USE_SSR) || defined(USE_SSGI) || defined(USE_SKIN_SSS_BUFFER)
// Screen-space attachments of renderFbo (tr_screenspace.cpp): reflections
// (tr_ssr.cpp, ssr_*.glsl), diffuse GI (tr_ssgi.cpp, ssgi_*.glsl) and skin
// scattering (tr_skinsss.cpp, skin_sss.glsl). Only written by opaque stages,
// the others have them masked.
out vec4 out_SSRNormal;   // rg = octahedral world normal, b = roughness, a = SSR receiver
#if defined(USE_SSR)
out vec4 out_SSRSpecular; // rgb = sqrt(specular IBL weight)
out vec4 out_SSRCubemap;  // rgb = cubemap reflection added to out_Color, a = view depth
#endif
#if defined(USE_SSGI)
out vec4 out_SSGIAlbedo;   // rgb = sRGB encoded effective diffuse reflectance, a = GI receiver
out vec4 out_SSGIRadiance; // rgb = linear GI source radiance, a = view depth

// diffuse lobe of the dynamic lights of this fragment (scene space), the
// view independent part of their outgoing radiance: bounced by the SSGI
vec3 g_ssgiDynamicDiffuse = vec3(0.0);
#endif
#if defined(USE_SKIN_SSS_BUFFER)
out vec4 out_SkinDiffuse; // rgb = scattering skin diffuse (scene space), a = view depth (0 = not skin)
#endif

vec2 SSREncodeNormal(in vec3 n)
{
	n /= abs(n.x) + abs(n.y) + abs(n.z);
	vec2 e = n.xy;
	if (n.z < 0.0)
		e = (1.0 - abs(n.yx)) * vec2(n.x >= 0.0 ? 1.0 : -1.0, n.y >= 0.0 ? 1.0 : -1.0);
	return e * 0.5 + 0.5;
}

void SSRWriteNone(in vec3 worldPosition)
{
	float viewDepth = dot(worldPosition - u_ViewOrigin, normalize(u_ViewForward));
	out_SSRNormal = vec4(0.5, 0.5, 1.0, 0.0);
#if defined(USE_SSR)
	out_SSRSpecular = vec4(0.0);
	out_SSRCubemap = vec4(0.0, 0.0, 0.0, viewDepth);
#endif
#if defined(USE_SSGI)
	out_SSGIAlbedo = vec4(0.0);
	out_SSGIRadiance = vec4(0.0, 0.0, 0.0, viewDepth);
#endif
#if defined(USE_SKIN_SSS_BUFFER)
	out_SkinDiffuse = vec4(0.0);
#endif
}
#endif

#if defined(PER_PIXEL_LIGHTING)
// Scene-space specular-only accumulator for hair/eye debug views.
vec3 g_materialSpecular = vec3(0.0);
// Standard-lobe contributions after visibility. These are diagnostics only;
// they never feed lighting and therefore cannot apply the partition twice.
vec3 g_energyDiffuse = vec3(0.0);
vec3 g_energySpecular = vec3(0.0);
#if defined(USE_LIGHTALL_DEBUG)
vec3 g_modelFillDiffuse = vec3(0.0);
#endif
#endif

#if defined(PER_PIXEL_LIGHTING)
uniform float u_FoliageSSS;

// Thin-sheet approximation: a soft terminator and forward transmission.
// Face the shading normal toward the viewer so both sides of leaf cards agree.
// Texture colour doubles as an absorption tint (no thickness maps required).
vec3 FoliageScattering(vec3 N, vec3 E, vec3 L, vec3 albedo)
{
	if (u_FoliageSSS <= 0.0)
		return vec3(0.0);
	N *= dot(N, E) < 0.0 ? -1.0 : 1.0;
	float nl = dot(N, L);
	float wrap = max(clamp((nl + 0.4) / 1.4, 0.0, 1.0) - max(nl, 0.0), 0.0);
	float forward = pow(max(dot(-E, L), 0.0), 2.0);
	float scatter = 0.25 * wrap + 0.65 * (0.2 + 0.8 * forward) * max(-nl, 0.0);
	return albedo * mix(vec3(1.0), clamp(albedo, 0.0, 1.0), 0.5) * scatter;
}
#endif

#if defined(USE_SKIN_SSS) && defined(PER_PIXEL_LIGHTING)
// Skin scattering of the stages classified as skin (tr_skinsss.cpp).
// r_skinSSS 1: per channel wrapped diffuse lobe, red widest. A cheap
// approximation of the soft terminator, not subsurface scattering.
// r_skinSSS 2: Lambert here; the diffuse light of skin (direct, sun, dynamic
// and area lights, ambient / diffuse IBL; never specular or emission) also
// goes to out_SkinDiffuse and is diffused in screen space (skin_sss.glsl).
uniform vec4 u_SkinParams; // x = scatter of this stage (0 = not skin), y = has skin mask, z = compare split x (< 0 off)
uniform vec4 u_SkinWrap;   // rgb = wrap widths (r_skinSSS 1, else 0), w = transmission strength

float g_skinScatter = 0.0;			// scatter of this fragment (stage x mask)
vec3  g_skinWrap = vec3(0.0);		// wrap widths of this fragment, 0 = Lambert
float g_skinTransmission = 0.0;
vec3  g_skinDiffuse = vec3(0.0);	// diffuse light of this fragment, scene space

// NL of the diffuse lobe; skin in r_skinSSS 1: (NdotL + w) / (1 + w) per channel
// (not energy normalized: lit side unchanged, the terminator gains red)
vec3 SkinDiffuseNL(in float NdotL, in float NL)
{
	if (g_skinWrap.r <= 0.0)
		return vec3(NL);
	return clamp((vec3(NdotL) + g_skinWrap) / (1.0 + g_skinWrap), 0.0, 1.0);
}

// optional back light transmission (ears, fingers, r_skinSSSTransmission):
// light from behind the surface seen through it. No thickness data, so it is
// a view / light alignment and back facing falloff only.
vec3 SkinTransmission(in vec3 N, in vec3 E, in vec3 L, in vec3 light, in vec3 albedo)
{
	if (g_skinTransmission <= 0.0)
		return vec3(0.0);
	float through = pow(clamp(dot(-E, L), 0.0, 1.0), 4.0);
	float back = clamp(0.3 - dot(N, L), 0.0, 1.0);
	return light * albedo * vec3(1.0, 0.35, 0.2) * (g_skinTransmission * through * back);
}
#endif

#if defined(USE_SSGI)
// GI receiver: normal and effective diffuse reflectance. Standard PBR callers
// include metalness and average interface transmission; legacy vertex-lit
// callers have no interface metadata and retain their base diffuse semantics.
// Stored sRGB encoded for 8 bit precision.
void SSGIWriteReceiver(in vec3 N, in float roughness, in vec3 albedo)
{
  #if !(defined(USE_SSR) && defined(PER_PIXEL_LIGHTING) && defined(USE_SPECULARMAP))
	out_SSRNormal = vec4(SSREncodeNormal(N), roughness, 0.0);
  #endif
	albedo = clamp(albedo, 0.0, 1.0);
	if (u_SSGIParams.y > 0.5)
		albedo = EmissiveLinearToLegacyScene(albedo);
	out_SSGIAlbedo = vec4(albedo, 1.0);
}

// GI source radiance, linear HDR. litColor = the stage color before its own
// emission, in scene space.
void SSGIWriteRadiance(in vec3 litColor, in vec3 emissiveLinear, in vec3 stageColor)
{
	int bits = int(u_SSGIParams.x);
	bool linearScene = u_SSGIParams.y > 0.5;
	vec3 radiance = vec3(0.0);
	if ((bits & 1) != 0)
	{
		// the linear share of the dynamic diffuse light in the stored color
		vec3 d = g_ssgiDynamicDiffuse;
		radiance += linearScene ? d : max(
			EmissiveLegacySceneToLinear(litColor) - EmissiveLegacySceneToLinear(litColor - d), vec3(0.0));
	}
	if ((bits & 2) != 0)
		radiance += emissiveLinear * u_SSGIParams.z;
	if ((bits & 2) != 0 && abs(u_EmissiveParams.w) == 3.0)
		// stageColor is already the same canonical radiance written visibly.
		radiance += (linearScene ? max(stageColor, vec3(0.0)) :
			EmissiveLegacySceneToLinear(stageColor)) * u_SSGIParams.z;
	if ((bits & 4) != 0 && abs(u_EmissiveParams.w) != 3.0 &&
		(u_EnableTextures.x > 0.5 || abs(u_EmissiveParams.w) == 2.0))
	{
		// legacy glow / auto emissive: the whole stage color, no physical intensity
		radiance += (linearScene ? max(stageColor, vec3(0.0)) : EmissiveLegacySceneToLinear(stageColor)) *
			u_SSGIParams.w;
	}
	out_SSGIRadiance.rgb = radiance;
}
#endif

#if defined(OBJECT_STABLE) || defined(OBJECT_DISK_PROJECTION) || defined(OBJECT_SHARED_PROJECTION)
#define OBJECT_STABLE_SUN
#endif

#if (defined(USE_SHADOWMAP) || defined(OBJECT_DISK_PROJECTION)) && defined(PER_PIXEL_LIGHTING)
// Legacy depth is GL_DEPTH_COMPONENT16; modern raw depth is 24-bit.
#define DEPTH_MAX_ERROR 0.0000152587890625

#if defined(USE_SHADOWS2)

struct SunCascadeResult
{
#ifdef USE_OBJECT_DIRECT
	float objectCoverage;
#if defined(OBJECT_STABLE_SUN) || defined(OBJECT_SUN_DISK)
	float objectVisibility;
#endif
#endif
	float visibility;
	float rawDepth;
	float fixedPcf;
	float blockerDepth;
	float penumbraWorld;
	float biasWorld;
	float cascade;
#if defined(USE_PCSS_CHARACTER_LAYERS) || defined(USE_SUN_SHADOW_SPLIT)
	float layers;		// 1 where a character's blockers got their own penumbra,
						// r_sunShadowModelLayer: the hard layer's occlusion
#endif
};

float ShadowCascadeValue(in vec4 v, in int cascade)
{
	return cascade == 0 ? v.x : (cascade == 1 ? v.y : v.z);
}

vec3 ShadowProject(in mat4 m, in vec3 p)
{
	vec4 q = m * vec4(p, 1.0);
	return q.xyz / q.w * 0.5 + 0.5;
}

// dz / d(shadow uv) of one cascade. The receiver position derivatives are
// taken once, before cascade-dependent branches, so they remain well-defined;
// the sun projection is orthographic (affine), so the shadow-space derivatives
// are its 3x3 part times them, the same as dFdx of each projected position.
vec2 ShadowReceiverGradient(in mat4 m, in vec3 positionDx, in vec3 positionDy)
{
	vec3 dx = 0.5 * (mat3(m) * positionDx);
	vec3 dy = 0.5 * (mat3(m) * positionDy);
	float det = dx.x * dy.y - dx.y * dy.x;
	if (abs(det) < 1e-10)
		return vec2(0.0);
	return vec2(dx.z * dy.y - dy.z * dx.y,
		dx.x * dy.z - dx.z * dy.x) / det;
}

// Keep a kernel inside the cascade. Clamping its samples to the border would
// repeat the edge texels as fake blockers (or fake light); near the map edge
// the disc shrinks instead, so the shadow there only gets harder.
float ShadowKernelRadius(in vec2 uv, in float radiusUv)
{
	vec2 edge = min(uv, vec2(1.0) - uv);
	return min(radiusUv, max(min(edge.x, edge.y) - 0.5 * u_ShadowTexelSize.w, 0.0));
}

// r_sunShadowMode 2 (ray traced sun, tr_rtshadows.cpp): in a view whose sun is traced the
// cascades are read from the residual layers 3-5, the casters the tracer does not have
// (u_ViewInfo.w = 1), or not at all (2). Everywhere else they are the complete ones.
#if defined(USE_RT_SHADOWS)
int g_ShadowLayerBase = 0;
bool g_RtSunOnly = false;
#define SHADOW_LAYER(c) ((c) + g_ShadowLayerBase)
#else
#define SHADOW_LAYER(c) (c)
#endif

float ShadowRawDepth(in int cascade, in vec2 uv)
{
	ivec2 size = textureSize(u_ShadowMap, 0).xy;
	ivec2 p = clamp(ivec2(uv * vec2(size)), ivec2(0), size - ivec2(1));
	return texelFetch(u_ShadowMap, ivec3(p, SHADOW_LAYER(cascade)), 0).r;
}

float ShadowReceiverDepth(in float centerDepth, in vec2 gradient,
	in vec2 uvOffset, in float depthSpan)
{
	float correction = dot(gradient, uvOffset) * u_ShadowBias.z;
	float correctionClamp = u_ShadowBias.w / max(depthSpan, 1e-5);
	correction = clamp(correction, -correctionClamp, correctionClamp);
	return centerDepth + correction - u_ShadowBias.x / max(depthSpan, 1e-5);
}

float ShadowStableAngle(in vec3 worldPosition)
{
	vec3 cell = floor(worldPosition * 0.25);
	float h = fract(sin(dot(cell, vec3(12.9898, 78.233, 37.719))) * 43758.5453);
	return h * 6.28318530718;
}

// Per-tap sqrt/cos/sin on purpose: on the Intel UHD a golden-angle rotation
// recurrence made the main pass ~20% slower and a dynamically indexed const
// table of the disc ~5x slower (docs/rend2-shadows2.md).
vec2 ShadowVogel(in int sampleIndex, in int sampleCount, in float angleOffset)
{
	float i = float(sampleIndex) + 0.5;
	float r = sqrt(i / float(sampleCount));
	float a = i * 2.39996322973 + angleOffset;
	return vec2(cos(a), sin(a)) * r;
}

void ShadowSampleCounts(out int blockerSamples, out int filterSamples)
{
	int quality = int(u_ShadowPcss.w + 0.5);
	if (quality <= 0)
	{
		blockerSamples = 8;
		filterSamples = 8;
	}
	else if (quality == 1)
	{
		blockerSamples = 12;
		filterSamples = 16;
	}
	else
	{
		blockerSamples = 24;
		filterSamples = 32;
	}
}

// Bilinear 2x2 PCF: a penumbra of at most one texel needs no more than the
// four texels around the receiver, weighted like a bilinear fetch.
float ShadowBilinearPcf(in int cascade, in vec3 shadowPos,
	in vec2 receiverGradient, in float depthSpan)
{
	vec2 size = vec2(textureSize(u_ShadowMap, 0).xy);
	vec2 st = shadowPos.xy * size - 0.5;
	vec2 base = floor(st);
	vec2 f = st - base;
	vec4 lit;
	for (int corner = 0; corner < 4; ++corner)
	{
		vec2 texel = base + vec2(float(corner & 1), float(corner >> 1));
		vec2 offset = (texel + 0.5) / size - shadowPos.xy;
		float receiver = ShadowReceiverDepth(shadowPos.z, receiverGradient, offset, depthSpan);
		ivec2 p = clamp(ivec2(texel), ivec2(0), ivec2(size) - ivec2(1));
		lit[corner] = receiver <= texelFetch(u_ShadowMap, ivec3(p, SHADOW_LAYER(cascade)), 0).r ? 1.0 : 0.0;
	}
	return mix(mix(lit.x, lit.y, f.x), mix(lit.z, lit.w, f.x), f.y);
}

float ShadowManualPcf(in int cascade, in vec3 shadowPos,
	in vec2 receiverGradient, in float depthSpan, in float radiusUv,
	in int sampleCount, in float angle)
{
	float visibility = 0.0;
	radiusUv = ShadowKernelRadius(shadowPos.xy, radiusUv);
	for (int i = 0; i < 32; ++i)
	{
		if (i >= sampleCount)
			break;
		vec2 offset = i == 0 ? vec2(0.0) :
			ShadowVogel(i - 1, sampleCount - 1, angle) * radiusUv;
		float receiver = ShadowReceiverDepth(shadowPos.z, receiverGradient, offset, depthSpan);
		visibility += receiver <= ShadowRawDepth(cascade, shadowPos.xy + offset) ? 1.0 : 0.0;
	}
	return visibility / float(sampleCount);
}

#if defined(USE_PCSS_CHARACTER_LAYERS)
// Shadow depth range [x, y] of the nearest character sphere between the
// receiver and the sun that can reach the search disc; empty (x > y) if none.
// footprint: the sphere's disc in shadow uv (center, radius). A blocker is the
// character only inside both: depth alone would also claim canopy and walls
// at the character's height, whose soft shadow would then lighten around it.
vec2 ShadowCharacterDepth(in mat4 shadowMvp, in vec3 worldPosition,
	in float receiverDepth, in float depthSpan, in float searchWorld,
	in float uvPerWorld, out vec3 footprint)
{
	vec2 characterDepth = vec2(2.0, -1.0);
	vec4 best = vec4(0.0);
	// depth grows away from the sun along the matrix's z row
	vec3 towardSun = -normalize(vec3(shadowMvp[0][2], shadowMvp[1][2], shadowMvp[2][2]));
	float bestAlong = 1e20;
	int characters = int(u_ShadowCharacterInfo.x + 0.5);
	for (int c = 0; c < 8; ++c)
	{
		if (c >= characters)
			break;
		vec4 sphere = u_ShadowCharacters[c];
		vec3 d = sphere.xyz - worldPosition;
		float along = dot(d, towardSun);
		float reach = sphere.w + searchWorld;
		if (along + sphere.w > 0.0 && along < bestAlong &&
			dot(d, d) - along * along < reach * reach)
		{
			bestAlong = along;
			best = sphere;
			characterDepth = vec2(receiverDepth - (along + sphere.w) / depthSpan,
				receiverDepth - (along - sphere.w) / depthSpan);
		}
	}
	footprint = vec3(ShadowProject(shadowMvp, best.xyz).xy, best.w * uvPerWorld);
	return characterDepth;
}

bool ShadowInCharacter(in float sampleDepth, in vec2 uv, in vec2 characterDepth,
	in vec3 footprint)
{
	vec2 o = uv - footprint.xy;
	return sampleDepth >= characterDepth.x && sampleDepth <= characterDepth.y &&
		dot(o, o) <= footprint.z * footprint.z;
}

// ShadowManualPcf counting only the character's occluders (ShadowInCharacter),
// or only the others.
float ShadowLayerPcf(in int cascade, in vec3 shadowPos,
	in vec2 receiverGradient, in float depthSpan, in float radiusUv,
	in int sampleCount, in float angle, in vec2 characterDepth, in vec3 footprint,
	in bool character)
{
	// a contact-hard layer: the bilinear 2x2 of ShadowBilinearPcf (random taps
	// on nearest texels leave a stair-stepped edge)
	if (radiusUv <= u_ShadowTexelSize.w)
	{
		vec2 size = vec2(textureSize(u_ShadowMap, 0).xy);
		vec2 st = shadowPos.xy * size - 0.5;
		vec2 base = floor(st);
		vec2 f = st - base;
		vec4 lit;
		for (int corner = 0; corner < 4; ++corner)
		{
			vec2 texel = base + vec2(float(corner & 1), float(corner >> 1));
			vec2 offset = (texel + 0.5) / size - shadowPos.xy;
			float receiver = ShadowReceiverDepth(shadowPos.z, receiverGradient, offset, depthSpan);
			ivec2 p = clamp(ivec2(texel), ivec2(0), ivec2(size) - ivec2(1));
			float sampleDepth = texelFetch(u_ShadowMap, ivec3(p, SHADOW_LAYER(cascade)), 0).r;
			bool inCharacter = ShadowInCharacter(sampleDepth, (texel + 0.5) / size,
				characterDepth, footprint);
			lit[corner] = (receiver > sampleDepth && inCharacter == character) ? 0.0 : 1.0;
		}
		return mix(mix(lit.x, lit.y, f.x), mix(lit.z, lit.w, f.x), f.y);
	}
	float visibility = 0.0;
	radiusUv = ShadowKernelRadius(shadowPos.xy, radiusUv);
	for (int i = 0; i < 32; ++i)
	{
		if (i >= sampleCount)
			break;
		vec2 offset = i == 0 ? vec2(0.0) :
			ShadowVogel(i - 1, sampleCount - 1, angle) * radiusUv;
		float receiver = ShadowReceiverDepth(shadowPos.z, receiverGradient, offset, depthSpan);
		float sampleDepth = ShadowRawDepth(cascade, shadowPos.xy + offset);
		bool inCharacter = ShadowInCharacter(sampleDepth, shadowPos.xy + offset,
			characterDepth, footprint);
		visibility += (receiver > sampleDepth && inCharacter == character) ? 0.0 : 1.0;
	}
	return visibility / float(sampleCount);
}
#endif

SunCascadeResult EvaluateSunCascade(in mat4 shadowMvp, in int cascade,
	in vec3 worldPosition, in vec3 geometricNormal, in float normalLight,
	in vec2 receiverGradient, in float sunTangent)
{
	SunCascadeResult result;
	float worldTexel = ShadowCascadeValue(u_ShadowTexelSize, cascade);
	float depthSpan = ShadowCascadeValue(u_ShadowDepthSpan, cascade);
	float normalOffset = worldTexel * u_ShadowBias.y * (1.0 - normalLight);
	vec3 shadowPos = ShadowProject(shadowMvp, worldPosition + geometricNormal * normalOffset);

	result.visibility = 1.0;
	result.rawDepth = 1.0;
	result.fixedPcf = 1.0;
	result.blockerDepth = 1.0;
	result.penumbraWorld = 0.0;
	result.biasWorld = u_ShadowBias.x + normalOffset;
	result.cascade = float(cascade);
#ifdef USE_OBJECT_DIRECT
	result.objectCoverage = 0.0;
#endif
#if defined(USE_PCSS_CHARACTER_LAYERS) || defined(USE_SUN_SHADOW_SPLIT)
	result.layers = 0.0;
#endif

	if (any(lessThan(shadowPos, vec3(0.0))) || any(greaterThan(shadowPos, vec3(1.0))))
		return result;
#if defined(USE_RT_SHADOWS)
	if (g_RtSunOnly)
		return result;
#endif

	int debugMode = int(u_ShadowDebug.x + 0.5);
	if (debugMode == 1 || debugMode == 7 || debugMode == 9)
		return result;
	if (debugMode == 2)
	{
		result.rawDepth = ShadowRawDepth(cascade, shadowPos.xy);
		return result;
	}

	#ifdef USE_OBJECT_DIRECT
	result.objectCoverage = 1.0;
#ifdef OBJECT_STABLE_SUN
	vec2 border = min(shadowPos.xy, 1.0-shadowPos.xy);
	result.objectCoverage = smoothstep(0.0, 3.0*u_ShadowTexelSize.w, min(border.x,border.y));
#endif
#endif
	float angle = ShadowStableAngle(worldPosition);
	int blockerSamples, filterSamples;
	ShadowSampleCounts(blockerSamples, filterSamples);
	float uvPerWorld = u_ShadowTexelSize.w / max(worldTexel, 1e-5);
	float fixedRadiusUv = 1.5 * u_ShadowTexelSize.w;
	// r_shadowPCSSCompare 1: uniformly soft edges left of the split line
	bool pcssEnabled = u_ShadowPcss.z >= 0.5 && sunTangent > 0.0 && u_ShadowPcss.y > 0.0 &&
		!R_CompareOriginal(RC_PCSS);

	if (debugMode == 3 || !pcssEnabled)
		result.fixedPcf = ShadowManualPcf(cascade, shadowPos, receiverGradient,
			depthSpan, fixedRadiusUv, filterSamples, angle);
	if (debugMode == 3)
	{
		result.visibility = result.fixedPcf;
		return result;
	}

#if defined(USE_SUN_SHADOW_SPLIT)
	// r_sunShadowModelLayer: models (characters, NPCs, md3) cast into their own
	// layer, 3 + cascade, without the rest of the scene. One depth per texel
	// cannot hold both: where a high roof covers a leg in light space, the leg
	// is gone from this layer and the roof's penumbra shows through the leg's
	// shadow. The occluders are independent, so sunShadowModern multiplies the
	// visible fractions of the sun. Models stand on the ground: their penumbra
	// is contact hard, the 2x2 PCF. u_ShadowCharacterInfo.y: the cascades a
	// model can reach (tr_main.cpp).
	if ((int(u_ShadowCharacterInfo.y + 0.5) & (1 << cascade)) != 0)
		result.layers = 1.0 - ShadowBilinearPcf(cascade + 3, shadowPos, receiverGradient, depthSpan);
#endif

	if (!pcssEnabled)
	{
		result.visibility = result.fixedPcf;
		return result;
	}

	// The sun seen from the receiver is a cone of half-angle atan(x): a blocker
	// at separation d widens this penumbra only within d * x of the receiver,
	// and no caster lies nearer the sun than the map's light-side bound (depth
	// u_ShadowDepthSpan.w, 0 when unknown). Searching further only averages
	// unrelated blockers into the estimate and thins the samples out.
	float maxSeparationWorld = max(shadowPos.z - u_ShadowDepthSpan.w, 0.0) * depthSpan;
	float searchWorld = max(2.0 * worldTexel,
		min(u_ShadowPcss.y, maxSeparationWorld * sunTangent));
	float searchRadiusUv = ShadowKernelRadius(shadowPos.xy, searchWorld * uvPerWorld);
	float blockerSum = 0.0;
	float blockerCount = 0.0;
	for (int i = 0; i < 24; ++i)
	{
		if (i >= blockerSamples)
			break;
		vec2 offset = i == 0 ? vec2(0.0) :
			ShadowVogel(i - 1, blockerSamples - 1, angle) * searchRadiusUv;
		float receiver = ShadowReceiverDepth(shadowPos.z, receiverGradient, offset, depthSpan);
		float sampleDepth = ShadowRawDepth(cascade, shadowPos.xy + offset);
		if (sampleDepth < receiver)
		{
			blockerSum += sampleDepth;
			blockerCount += 1.0;
		}
	}

	if (blockerCount < 0.5)
		return result;

#if defined(USE_PCSS_CHARACTER_LAYERS)
	// r_sunShadowModelLayer 2: one averaged blocker depth gives a single
	// penumbra, so a character standing in a tree top's soft shadow would blur
	// like the tree top. The nearest character sphere (tr_main.cpp) between the
	// receiver and the sun, close enough to reach the search disc, gives a
	// shadow depth range; blockers inside it are filtered with their own
	// (contact hard) penumbra, the rest with theirs. Kept out of the ordinary
	// search loop: a second pass over the same (cached) taps runs only next
	// to a character, which keeps the common path's registers unchanged.
	vec3 footprint;
	vec2 characterDepth = ShadowCharacterDepth(shadowMvp, worldPosition,
		shadowPos.z, depthSpan, searchWorld, uvPerWorld, footprint);
	float characterSum = 0.0;
	float characterCount = 0.0;
	if (characterDepth.x <= characterDepth.y)
	{
		for (int i = 0; i < 24; ++i)
		{
			if (i >= blockerSamples)
				break;
			vec2 offset = i == 0 ? vec2(0.0) :
				ShadowVogel(i - 1, blockerSamples - 1, angle) * searchRadiusUv;
			float receiver = ShadowReceiverDepth(shadowPos.z, receiverGradient, offset, depthSpan);
			float sampleDepth = ShadowRawDepth(cascade, shadowPos.xy + offset);
			if (sampleDepth < receiver && ShadowInCharacter(sampleDepth,
				shadowPos.xy + offset, characterDepth, footprint))
			{
				characterSum += sampleDepth;
				characterCount += 1.0;
			}
		}
	}
	float otherCount = blockerCount - characterCount;
	if (characterCount > 0.5 && otherCount > 0.5)
	{
		float characterBlocker = characterSum / characterCount;
		float otherBlocker = (blockerSum - characterSum) / otherCount;
		float characterPenumbra = min(max((shadowPos.z - characterBlocker) * depthSpan, 0.0) *
			sunTangent, u_ShadowPcss.y);
		float otherPenumbra = min(max((shadowPos.z - otherBlocker) * depthSpan, 0.0) *
			sunTangent, u_ShadowPcss.y);
		result.layers = 1.0;
		result.blockerDepth = characterBlocker;
		result.penumbraWorld = characterPenumbra;
		if (debugMode == 4 || debugMode == 5)
			return result;
		// independent occluders: the visible fractions of the sun multiply
		result.visibility = ShadowLayerPcf(cascade, shadowPos, receiverGradient, depthSpan,
				max(0.5 * u_ShadowTexelSize.w, characterPenumbra * uvPerWorld),
				filterSamples, angle, characterDepth, footprint, true) *
			ShadowLayerPcf(cascade, shadowPos, receiverGradient, depthSpan,
				max(0.5 * u_ShadowTexelSize.w, otherPenumbra * uvPerWorld),
				filterSamples, angle, characterDepth, footprint, false);
		return result;
	}
#endif

	result.blockerDepth = blockerSum / blockerCount;
	float separationWorld = max((shadowPos.z - result.blockerDepth) * depthSpan, 0.0);
	result.penumbraWorld = min(separationWorld * sunTangent, u_ShadowPcss.y);
	if (debugMode == 4 || debugMode == 5)
		return result;
	float filterRadiusUv = max(0.5 * u_ShadowTexelSize.w,
		result.penumbraWorld * uvPerWorld);
	// Contact-hard penumbrae (the common case at a 0.53 degree sun) take 4
	// fetches instead of the preset's 8-32.
	if (filterRadiusUv <= u_ShadowTexelSize.w)
		result.visibility = ShadowBilinearPcf(cascade, shadowPos, receiverGradient, depthSpan);
	else
		result.visibility = ShadowManualPcf(cascade, shadowPos, receiverGradient,
			depthSpan, filterRadiusUv, filterSamples, angle);
	return result;
}

SunCascadeResult MixSunCascadeResults(in SunCascadeResult a,
	in SunCascadeResult b, in float t)
{
	SunCascadeResult r;
	r.visibility = mix(a.visibility, b.visibility, t);
	r.rawDepth = mix(a.rawDepth, b.rawDepth, t);
	r.fixedPcf = mix(a.fixedPcf, b.fixedPcf, t);
	r.blockerDepth = mix(a.blockerDepth, b.blockerDepth, t);
	r.penumbraWorld = mix(a.penumbraWorld, b.penumbraWorld, t);
	r.biasWorld = mix(a.biasWorld, b.biasWorld, t);
	r.cascade = mix(a.cascade, b.cascade, t);
#ifdef USE_OBJECT_DIRECT
	#ifdef OBJECT_STABLE_SUN
	r.objectCoverage = mix(a.objectCoverage, b.objectCoverage, t);
#else
	r.objectCoverage = min(a.objectCoverage, b.objectCoverage);
#endif
#if defined(OBJECT_STABLE_SUN) || defined(OBJECT_SUN_DISK)
	r.objectVisibility = mix(a.objectVisibility, b.objectVisibility, t);
#endif
#endif
#if defined(USE_PCSS_CHARACTER_LAYERS) || defined(USE_SUN_SHADOW_SPLIT)
	r.layers = max(a.layers, b.layers);
#endif
	return r;
}

// viewDir: the view origin minus the receiver position. Its derivatives are
// more precise than those of the absolute world position.
SunCascadeResult sunShadowModern(in vec3 viewDir,
	in vec3 geometricNormal, in float normalLight, in float sunTangent)
{
	vec3 worldPosition = u_ViewOrigin - viewDir;
	vec3 positionDx = -dFdx(viewDir);
	vec3 positionDy = -dFdy(viewDir);

	float viewDepth = dot(worldPosition - u_ViewOrigin, normalize(u_ViewForward));
	float split0 = u_ShadowSplits.x;
	float split1 = u_ShadowSplits.y;
	float half0 = u_ShadowBlend.x;
	float half1 = u_ShadowBlend.y;

	// The cascade (or the pair blended across a split) is chosen first, then
	// evaluated by one EvaluateSunCascade in a loop. Five inlined copies (one per
	// branch) cost the Intel UHD about a quarter more per fragment, as register
	// pressure (docs/rend2-gl43-review.md); the result is the same.
	int first;
	int second = -1;
	float t = 0.0;
	if (half0 > 0.0 && viewDepth >= split0 - half0 && viewDepth <= split0 + half0)
	{
		first = 0;
		second = 1;
		t = smoothstep(split0 - half0, split0 + half0, viewDepth);
	}
	else if (viewDepth < split0)
		first = 0;
	else if (half1 > 0.0 && viewDepth >= split1 - half1 && viewDepth <= split1 + half1)
	{
		first = 1;
		second = 2;
		t = smoothstep(split1 - half1, split1 + half1, viewDepth);
	}
	else if (viewDepth < split1)
		first = 1;
	else
		first = 2;

	// Only the gradients of the evaluated cascades stay live through the
	// cascade loop (register pressure on the Intel UHD).
	vec2 gradientFirst = ShadowReceiverGradient(
		first == 0 ? u_ShadowMvp : (first == 1 ? u_ShadowMvp2 : u_ShadowMvp3),
		positionDx, positionDy);
	vec2 gradientSecond = second < 0 ? vec2(0.0) : ShadowReceiverGradient(
		second == 1 ? u_ShadowMvp2 : u_ShadowMvp3, positionDx, positionDy);

	SunCascadeResult result;
	int count = second >= 0 ? 2 : 1;
	// One inlined PCSS call site. A second traversal is necessary only
	// when the selected scene disk differs from the world/specular disk.
	int iterations = count;
#if defined(OBJECT_SUN_DISK) && !defined(USE_MD3_INSTANCING) && !defined(USE_RT_SHADOWS)
	float disk = u_EmitterSH[3].w;
	if (u_GridMinimum.w == -0.5 && u_EmitterProbeParams.w == -1.0 &&
		abs(disk-sunTangent) > 1e-6 && u_ShadowPcss.z > 0.5)
		iterations += count;
#endif
	for (int pass = 0; pass < iterations; ++pass)
	{
		int i = pass;
		float tangent = sunTangent;
#if defined(OBJECT_SUN_DISK) && !defined(USE_MD3_INSTANCING) && !defined(USE_RT_SHADOWS)
		if (pass >= count)
		{
			i -= count;
			tangent = disk;
		}
#endif
		int cascade = i == 0 ? first : second;
		SunCascadeResult r = EvaluateSunCascade(
			cascade == 0 ? u_ShadowMvp : (cascade == 1 ? u_ShadowMvp2 : u_ShadowMvp3),
			cascade, worldPosition, geometricNormal, normalLight,
			i == 0 ? gradientFirst : gradientSecond, tangent);
#if defined(USE_SUN_SHADOW_SPLIT)
		r.visibility *= 1.0 - r.layers;
#endif
#if defined(OBJECT_STABLE_SUN) || defined(OBJECT_SUN_DISK)
		r.objectVisibility = r.objectCoverage * r.visibility;
#ifdef OBJECT_SUN_DISK
		if (pass >= count)
		{
			result.objectVisibility = i == 0 ? r.objectVisibility : mix(result.objectVisibility, r.objectVisibility, t);
			continue;
		}
#endif
#endif
		result = i == 0 ? r : MixSunCascadeResults(result, r, t);
	}

	float farFade = smoothstep(u_ShadowSplits.w, u_ShadowSplits.z, viewDepth);
	#ifdef USE_OBJECT_DIRECT
	#ifdef OBJECT_STABLE_SUN
	result.objectVisibility /= max(result.objectCoverage, 1e-6);
	result.objectCoverage *= 1.0 - farFade;
#else
	if (farFade > 0.0) result.objectCoverage = 0.0;
#endif
#endif
	result.visibility = mix(result.visibility, 1.0, farFade);
	return result;
}

#else

// Input: It uses texture coords as the random number seed.
// Output: Random number: [0,1), that is between 0.0 and 0.999999... inclusive.
// Author: Michael Pohoreski
// Copyright: Copyleft 2012 :-)
// Source: http://stackoverflow.com/questions/5149544/can-i-generate-a-random-number-inside-a-pixel-shader

float random( const vec2 p )
{
  // We need irrationals for pseudo randomness.
  // Most (all?) known transcendental numbers will (generally) work.
  const vec2 r = vec2(
    23.1406926327792690,  // e^pi (Gelfond's constant)
     2.6651441426902251); // 2^sqrt(2) (Gelfond-Schneider constant)
  //return fract( cos( mod( 123456789., 1e-7 + 256. * dot(p,r) ) ) );
  return mod( 123456789., 1e-7 + 256. * dot(p,r) );
}

const vec2 poissonDisk[16] = vec2[16](
	vec2( -0.94201624, -0.39906216 ),
	vec2( 0.94558609, -0.76890725 ),
	vec2( -0.094184101, -0.92938870 ),
	vec2( 0.34495938, 0.29387760 ),
	vec2( -0.91588581, 0.45771432 ),
	vec2( -0.81544232, -0.87912464 ),
	vec2( -0.38277543, 0.27676845 ),
	vec2( 0.97484398, 0.75648379 ),
	vec2( 0.44323325, -0.97511554 ),
	vec2( 0.53742981, -0.47373420 ),
	vec2( -0.26496911, -0.41893023 ),
	vec2( 0.79197514, 0.19090188 ),
	vec2( -0.24188840, 0.99706507 ),
	vec2( -0.81409955, 0.91437590 ),
	vec2( 0.19984126, 0.78641367 ),
	vec2( 0.14383161, -0.14100790 )
);

float PCF(const sampler2DArrayShadow shadowmap, const float layer, const vec2 st, const float dist, float PCFScale)
{
	float mult;
	float scale = PCFScale / r_shadowMapSize;

#if defined(USE_SHADOW_FILTER)
	float r = random(gl_FragCoord.xy / r_FBufScale);
	float sinr = sin(r);
	float cosr = cos(r);
	mat2 rmat = mat2(cosr, sinr, -sinr, cosr) * scale;

	mult =  texture(shadowmap, vec4(st + rmat * vec2(-0.7055767, 0.196515), layer, dist));
	mult += texture(shadowmap, vec4(st + rmat * vec2(0.3524343, -0.7791386), layer, dist));
	mult += texture(shadowmap, vec4(st + rmat * vec2(0.2391056, 0.9189604), layer, dist));
  #if defined(USE_SHADOW_FILTER2)
	mult += texture(shadowmap, vec4(st + rmat * vec2(-0.07580382, -0.09224417), layer, dist));
	mult += texture(shadowmap, vec4(st + rmat * vec2(0.5784913, -0.002528916), layer, dist));
	mult += texture(shadowmap, vec4(st + rmat * vec2(0.192888, 0.4064181), layer, dist));
	mult += texture(shadowmap, vec4(st + rmat * vec2(-0.6335801, -0.5247476), layer, dist));
	mult += texture(shadowmap, vec4(st + rmat * vec2(-0.5579782, 0.7491854), layer, dist));
	mult += texture(shadowmap, vec4(st + rmat * vec2(0.7320465, 0.6317794), layer, dist));

	mult *= 0.11111;
  #else
    mult *= 0.33333;
  #endif
#else
	float r = random(gl_FragCoord.xy / r_FBufScale);
	float sinr = sin(r);
	float cosr = cos(r);
	mat2 rmat = mat2(cosr, sinr, -sinr, cosr) * scale;

	mult =  texture(shadowmap, vec4(st, layer, dist));
	for (int i = 0; i < 16; i++)
	{
		vec2 delta = rmat * poissonDisk[i];
		mult += texture(shadowmap, vec4(st + delta, layer, dist));
	}
	mult *= 1.0 / 17.0;
#endif

	return mult;
}

float sunShadow(in vec3 viewOrigin, in vec3 viewDir, in vec3 biasOffset, in sampler2DArrayShadow shadowMapCascades)
{
	vec4 biasPos = vec4(viewOrigin - viewDir + biasOffset, 1.0);
	float cameraDistance = length(viewDir);

	const float PCFScale = 1.5;
	const float edgeBias = 0.5 - ( 4.0 * PCFScale / r_shadowMapSize );
	float edgefactor = 0.0;
	const float fadeTo = 1.0;
	float result = 1.0;

	vec4 shadowpos = u_ShadowMvp * biasPos;
	shadowpos.xyz = shadowpos.xyz / shadowpos.w * 0.5 + 0.5;
	if (all(lessThanEqual(abs(shadowpos.xyz - vec3(0.5)), vec3(edgeBias))))
	{
		vec3 dCoords = smoothstep(0.3, 0.45, abs(shadowpos.xyz - vec3(0.5)));
		edgefactor = 2.0 * PCFScale * clamp(dCoords.x + dCoords.y + dCoords.z, 0.0, 1.0);
		result = PCF(shadowMapCascades,
					 0.0,
					 shadowpos.xy,
					 shadowpos.z,
					 PCFScale + edgefactor);
	}
	else
	{
		shadowpos = u_ShadowMvp2 * (biasPos + vec4(biasOffset, 0.0));
		shadowpos.xyz = shadowpos.xyz / shadowpos.w * 0.5 + 0.5;
		if (all(lessThanEqual(abs(shadowpos.xyz - vec3(0.5)), vec3(edgeBias))))
		{
			vec3 dCoords = smoothstep(0.3, 0.45, abs(shadowpos.xyz - vec3(0.5)));
			edgefactor = 0.5 * PCFScale * clamp(dCoords.x + dCoords.y + dCoords.z, 0.0, 1.0);
			result = PCF(shadowMapCascades,
						 1.0,
						 shadowpos.xy,
						 shadowpos.z,
						 PCFScale + edgefactor);
		}
		else
		{
			shadowpos = u_ShadowMvp3 * (biasPos + vec4(biasOffset, 0.0));
			shadowpos.xyz = shadowpos.xyz / shadowpos.w * 0.5 + 0.5;
			if (all(lessThanEqual(abs(shadowpos.xyz - vec3(0.5)), vec3(1.0))))
			{
				result = PCF(shadowMapCascades,
							 2.0,
							 shadowpos.xy,
							 shadowpos.z,
							 PCFScale);
				float fade = clamp(cameraDistance / r_shadowCascadeZFar * 10.0 - 9.0, 0.0, 1.0);
				result = mix(result, fadeTo, fade);
			}
		}
	}

	return result;
}
#endif
#endif

#if defined(USE_PARALLAXMAP)
#define POM_VIEW_MAX_LINEAR_STEPS 64
#define POM_VIEW_MAX_BINARY_STEPS 16
#define POM_SHADOW_MAX_STEPS 32

// State of the POM view ray hit of this fragment, shared by the self shadow
// rays of every light (GetPomSelfShadow). Filled by GetParallaxOffset or, for
// silhouette POM shells, by PomSilhouetteFragment. Height convention: the red
// channel of the normalHeightMap is the flipped height (tr_image.cpp), i.e. the
// depth s in [0, 1] below the top of the relief, 0 = top.
struct PomSurface
{
	bool  valid;
	vec2  uv;			// hit texture coordinate
	float depth;		// hit depth s
	vec3  T, B, N;		// world frame the relief is extruded along (N = up)
	vec2  scale;		// texture units per unit of s per unit of tangent slope: aspect * parallaxDepth
	vec2  gradX, gradY;	// texture gradients for every height sample
	float fade;			// distance fade, 1 = full POM
	float viewSamples;
	float shadowSamples;
};
PomSurface g_pom;
float g_pomLightWeight = 0.0;	// self shadow weight of the dynamic light being evaluated
float g_pomLocalShadow = 1.0;	// r_pomDebug 5: darkest local light self shadow

// The one reading of the material height field, shared by POM and the height
// aware puddles: the normalHeightMap alpha is flipped on load (R_FindImageFile)
// and swizzled into red (RawImage_SwizzleRA), so this is the depth below the
// top of the relief, 0 = highest point, 1 = deepest (pom_silhouette.glsl
// PomSampleDepth is the same).
float SampleMaterialDepth(in sampler2D normalMap, in vec2 uv, in vec2 gradX, in vec2 gradY)
{
	return textureGrad(normalMap, uv, gradX, gradY).r;
}

// r_pomFadeStart / r_pomFadeEnd: 1 near, 0 beyond the end (normal mapping)
float PomDistanceFade(in float viewDistance)
{
	if (u_PomLod.y <= 0.0)
		return 1.0;
	return 1.0 - clamp((viewDistance - u_PomLod.x) * u_PomLod.y, 0.0, 1.0);
}

// ordinary POM: tangent frame of the vertex shader tangentViewDir, which
// includes the normal map aspect correction
void PomInitSurface(in vec2 texCoords, in vec2 dx, in vec2 dy, in float fade)
{
	g_pom.valid = false;
	g_pom.uv = texCoords;
	g_pom.depth = 0.0;
	g_pom.N = normalize(var_Normal.xyz);
	g_pom.T = normalize(var_Tangent.xyz);
	g_pom.B = cross(g_pom.N, g_pom.T) * var_Tangent.w;
	vec2 normalSize = vec2(textureSize(u_NormalMap, 0));
	float normalMapAspect = normalSize.y / normalSize.x;
	vec2 aspect = vec2(max(1.0, normalMapAspect), max(1.0, 1.0 / normalMapAspect));
	g_pom.scale = aspect * (u_NormalScale.a * fade);
	g_pom.gradX = dx;
	g_pom.gradY = dy;
	g_pom.fade = fade;
	g_pom.viewSamples = 0.0;
	g_pom.shadowSamples = 0.0;
}

// linearSearchSteps / binarySearchSteps: 16 / 8 is the legacy traversal
float RayIntersectDisplaceMap(in vec2 inDp, in vec2 ds, in sampler2D normalMap, in float parallaxBias,
	in int linearSearchSteps, in int binarySearchSteps, in vec2 dx, in vec2 dy)
{
	vec2 dp = fract(inDp - parallaxBias * ds);

	// current size of search window
	float size = 1.0 / float(linearSearchSteps);

	// current depth position
	float depth = 0.0;

	// best match found (starts with last position 1.0)
	float bestDepth = 1.0;

	// try sampling at least one border pixel
	vec2 tMin = (vec2(0.0) - dp) / ds;
	vec2 tMax = (vec2(1.0) - dp) / ds;
	vec2 t = max(tMin, tMax);
	float tExit  = min(t.x, t.y);
	float stepFraction = fract(tExit / size) * size;
	depth -= size-stepFraction;

	// search front to back for first point inside object
	for(int i = 0; i < POM_VIEW_MAX_LINEAR_STEPS; ++i)
	{
		if (i >= linearSearchSteps)
			break;
		depth += size;

		// height is flipped before uploaded to the gpu
		float t = SampleMaterialDepth(normalMap, dp + ds * depth, dx, dy);
		g_pom.viewSamples += 1.0;

		if(depth >= t)
		{
			bestDepth = depth;	// store best depth
			break;
		}
	}

	depth = bestDepth;

	// recurse around first point (depth) for closest match
	for(int i = 0; i < POM_VIEW_MAX_BINARY_STEPS; ++i)
	{
		if (i >= binarySearchSteps)
			break;
		size *= 0.5;

		// height is flipped before uploaded to the gpu
		float t = SampleMaterialDepth(normalMap, dp + ds * depth, dx, dy);

		if(depth >= t)
		{
			bestDepth = depth;
			depth -= 2.0 * size;
		}

		depth += size;
	}
	g_pom.viewSamples += float(binarySearchSteps) + 2.0;

	float beforeDepth = SampleMaterialDepth(normalMap, dp + ds * (depth-size), dx, dy) - depth + size;
	float afterDepth  = SampleMaterialDepth(normalMap, dp + ds * depth, dx, dy) - depth;
	float deltaDepth = beforeDepth - afterDepth;
	float weight = mix(0.0, beforeDepth / deltaDepth , deltaDepth > 0);
	bestDepth += weight*size;

	// the virtual hit, for the self shadow rays
	g_pom.uv = dp + ds * bestDepth;
	g_pom.depth = bestDepth;

	return bestDepth - parallaxBias;
}

// Self shadowing of direct light by the relief (r_pomSelfShadow): marches
// from the view ray hit towards the light, L = world direction towards the
// light (normalized). Soft visibility from the deepest occluder penetration
// along the ray, nearer occluders count more. 1 = lit. Only for direct light:
// the callers multiply the sun shadow and the dynamic light attenuation,
// never ambient, lightmap ambient, IBL, SSR, SSGI or emissive.
// Compiled only with r_pomSelfShadow set at renderer start
// (USE_POM_SELFSHADOW): the rays are inlined at every call site.
float GetPomSelfShadow(in vec3 L)
{
#if !defined(USE_POM_SELFSHADOW)
	return 1.0;
#else
	float strength = clamp(g_PomShadow.x, 0.0, 1.0) * g_pom.fade;
	if (!g_pom.valid || strength <= 0.0)
		return 1.0;

	vec3 Lt = vec3(dot(L, g_pom.T), dot(L, g_pom.B), dot(L, g_pom.N));
	// towards the base plane every ray ends in the relief: fade to full
	// shadow below 3 degrees instead of marching nearly horizontal rays
	const float minElevation = 0.05;
	float horizon = clamp(Lt.z / minElevation, 0.0, 1.0);
	float visibility = 0.0;
	float s0 = g_pom.depth - g_PomShadow.z;
	if (horizon > 0.0)
	{
		visibility = 1.0;
		if (s0 > 0.0)
		{
			// texture offset per unit of s climbed towards the light
			vec2 duv = Lt.xy / max(Lt.z, minElevation) * g_pom.scale;
			int steps = int(g_PomShadow.y);
			float invSteps = 1.0 / float(steps);
			float occlusion = 0.0;
			for (int i = 0; i < POM_SHADOW_MAX_STEPS; i++)
			{
				if (i >= steps || occlusion >= 1.0)
					break;
				float f = (float(i) + 0.5) * invSteps;
				float s = s0 * (1.0 - f);
				// height is flipped before uploaded to the gpu
				float h = SampleMaterialDepth(u_NormalMap, g_pom.uv + duv * (g_pom.depth - s), g_pom.gradX, g_pom.gradY);
				g_pom.shadowSamples += 1.0;
				occlusion = max(occlusion, (s - h) * g_PomShadow.w * (1.0 - f));
			}
			visibility = 1.0 - clamp(occlusion, 0.0, 1.0);
		}
		visibility *= horizon;
	}
	return mix(1.0, visibility, strength);
#endif
}

// r_pomDebugFreezeLight keeps the sun direction of the moment it was set
vec3 PomSunDirection(in vec3 primaryLightDir)
{
	return dot(u_PomDebug.xyz, u_PomDebug.xyz) > 0.0 ? normalize(u_PomDebug.xyz) : primaryLightDir;
}

vec3 PomDebugHeat(in float x)
{
	x = clamp(x, 0.0, 1.0);
	return clamp(vec3(1.5 - abs(4.0 * x - 3.0), 1.5 - abs(4.0 * x - 2.0), 1.5 - abs(4.0 * x - 1.0)), 0.0, 1.0);
}
#endif

vec2 GetParallaxOffset(in vec2 texCoords, in vec3 tangentDir)
{
#if defined(USE_PARALLAXMAP)
	vec2 dx = dFdx(texCoords);
	vec2 dy = dFdy(texCoords);
	float fade = PomDistanceFade(length(var_ViewDir.xyz));
	PomInitSurface(texCoords, dx, dy, fade);
	if (fade <= 0.0)
		return vec2(0.0);

	vec3 offsetDir = normalize(tangentDir);

	// r_pomAdaptiveSteps: more linear steps towards grazing angles, fewer
	// with the distance fade; off = the legacy 16 + 8 traversal
	int linearSteps = 16;
	int binarySteps = 8;
	if (u_PomTraversal.x > 0.0)
	{
		float grazing = 1.0 - abs(offsetDir.z);
		float steps = mix(u_PomTraversal.y, u_PomTraversal.z, grazing);
		steps = mix(min(4.0, steps), steps, fade);
		linearSteps = int(steps + 0.5);
		binarySteps = int(u_PomTraversal.w);
	}

	offsetDir.xy *= -u_NormalScale.a / offsetDir.z;
	offsetDir.xy *= fade;

	vec2 offset = offsetDir.xy * RayIntersectDisplaceMap(texCoords, offsetDir.xy, u_NormalMap, u_ParallaxBias,
		linearSteps, binarySteps, dx, dy);
	g_pom.valid = true;
	return offset;
#else
	return vec2(0.0);
#endif
}

float D_Charlie(in float sheenRoughness, in float NH)
{
	// Estevez and Kulla 2017, "Production Friendly Microfacet Sheen BRDF"
	float invAlpha = 1.0 / max(sheenRoughness, 0.01);
	float cos2h = NH * NH;
	float sin2h = max(1.0 - cos2h, 0.0078125); // 2^(-14/2), so sin2h^2 > 0 in fp16
	return (2.0 + invAlpha) * pow(sin2h, invAlpha * 0.5) / (2.0 * M_PI);
}

float V_Neubelt(in float NV, in float NL)
{
	// Neubelt and Pettineo 2013, "Crafting a Next-gen Material Pipeline for The Order: 1886"
	return 1.0 / (4.0 * (NL + NV - NL * NV));
}

float D_Ashikhmin(float clothRoughness, float nh){
                float a2 = clothRoughness * clothRoughness;
                float cos2h = nh * nh ;
                float sin2h = max(1.0 - cos2h, 0.0078125); // 2^(-14/2), so sin2h^2 > 0 in fp16
	            float sin4h = sin2h * sin2h;
                float cot2 = -cos2h / (a2 * sin2h);
	            return 1.0 / (M_PI * (4.0 * a2 + 1.0) * sin4h) * (4.0 * exp(cot2) + sin4h);

            }

vec3 Specular_CharlieSheen(float perceptualRoughness, float NoH, float NoV, float NoL, vec3 SpecularColor, float cloth)
{
	float D = cloth > 0.f ? D_Ashikhmin(perceptualRoughness, NoH) : D_Charlie(perceptualRoughness, NoH);

	return (D * V_Neubelt(NoV, NoL)) * SpecularColor; //No fresnel in the documentation.
}

vec3 Fresnel_Schlick(const vec3 f0, float f90, float VoH)
{
	// Schlick 1994, "An Inexpensive BRDF Model for Physically-Based Rendering"
	return f0 + (f90 - f0) * pow(1.0 - VoH, 5.f);
}

vec3 Diff_Burley(float roughness, float NoV, float NoL, float LoH)
{
	// Burley 2012, "Physically-Based Shading at Disney"
	float f90 = 0.5 + 2.0 * roughness * LoH * LoH;
	vec3 lightScatter = Fresnel_Schlick(vec3(1.0), f90, NoL);
	vec3 viewScatter = Fresnel_Schlick(vec3(1.0), f90, NoV);
	// Disney's retroreflection fit can integrate above a unit diffuse albedo.
	// Keep its angular softening, but cap the modulation at Lambert so the
	// interface partition remains a real energy budget.
	return min(lightScatter * viewScatter, vec3(1.0)) * (1.0 / M_PI);
}

// Lagarde/Turquin scaled-lobe approximation as used by Filament. This LUT
// stores the classic Schlick scale/bias decomposition, so scale + bias is the
// directional albedo r of an F0=1 single-scatter GGX lobe.
vec3 GgxEnergyCompensation(in vec3 F0, in vec2 dfg, in float enabled)
{
	float r = clamp(dfg.x + dfg.y, 1e-4, 1.0);
	vec3 compensation = vec3(1.0) + clamp(F0, 0.0, 1.0) * (1.0 / r - 1.0);
	return mix(vec3(1.0), compensation, clamp(enabled, 0.0, 1.0));
}

vec3 GgxDirectionalDiffuseTransmission(in vec3 F0, in vec2 dfg,
	in vec3 compensation, in float standardMaterial)
{
	vec3 singleScatterAlbedo = clamp(F0, 0.0, 1.0) * dfg.x + dfg.y;
	vec3 remaining = vec3(1.0) - clamp(singleScatterAlbedo * compensation, 0.0, 1.0);
	return mix(vec3(1.0), remaining, clamp(standardMaterial, 0.0, 1.0));
}

vec3 GgxDirectionalSpecularAlbedo(in vec3 F0, in vec2 dfg,
	in float compensationEnabled)
{
	vec3 compensation = GgxEnergyCompensation(F0, dfg,
		compensationEnabled);
	return clamp((clamp(F0, 0.0, 1.0) * dfg.x + dfg.y) *
		compensation, 0.0, 1.0);
}

// Cosine-weighted hemispherical mean of the chosen compensated GGX model.
// Four-point Gauss-Legendre quadrature makes irradiance/lightmap/SSGI
// semantics agree with the directional partition without another LUT.
vec3 GgxAverageDiffuseTransmission(in vec3 F0, in float perceptualRoughness,
	in float compensationEnabled, in float standardMaterial)
{
	#if defined(USE_SPECULARMAP)
	if (standardMaterial <= 0.0)
		return vec3(1.0);
	const vec4 mu = vec4(0.0694318442, 0.3300094782,
		0.6699905218, 0.9305681558);
	const vec4 weight = vec4(0.1739274226, 0.3260725774,
		0.3260725774, 0.1739274226);
	vec3 averageSpecular = vec3(0.0);
	for (int i = 0; i < 4; ++i)
	{
		vec2 dfg = texture(u_EnvBrdfMap,
			vec2(perceptualRoughness, mu[i])).rg;
		averageSpecular += weight[i] * (2.0 * mu[i]) *
			GgxDirectionalSpecularAlbedo(F0, dfg,
				compensationEnabled);
	}
	return vec3(1.0) - clamp(averageSpecular, 0.0, 1.0);
	#else
	return vec3(1.0);
	#endif
}

vec3 GgxDirectDiffuseTransmission(in vec3 F0, in float perceptualRoughness,
	in float NoL, in float compensationEnabled, in float standardMaterial,
	in vec3 viewTransmission, in vec3 averageTransmission)
{
	#if defined(USE_SPECULARMAP)
	if (standardMaterial <= 0.0)
		return vec3(1.0);
	vec2 incomingDfg = texture(u_EnvBrdfMap,
		vec2(perceptualRoughness, clamp(NoL, 1e-5, 1.0))).rg;
	vec3 incomingCompensation = GgxEnergyCompensation(F0, incomingDfg,
		compensationEnabled);
	vec3 incomingTransmission = GgxDirectionalDiffuseTransmission(F0,
		incomingDfg, incomingCompensation, standardMaterial);
	// Cheap layered-substrate form: transmit through the rough interface on
	// entry and exit, with the hemispherical mean in the denominator accounting
	// for repeated interface/substrate exchange. This is one coherent split,
	// not two unrelated (1-F) darkening operations.
	return clamp(incomingTransmission * viewTransmission /
		max(averageTransmission, vec3(1e-4)), 0.0, 1.0);
	#else
	return vec3(1.0);
	#endif
}

// http://www.frostbite.com/2014/11/moving-frostbite-to-pbr/
vec3 CalcSpecular(
	in vec3 specular,
	in vec3 energyCompensation,
	in float NH,
	in float NL,
	in float NE,
	in float LH,
	in float VH,
	in float perceptualRoughness
)
{
	//Using #if to define our BRDF's is a good idea.
#if !defined(USE_CLOTH_BRDF) //should define this as the base BRDF
	vec3  F = F_Schlick(specular, vec3(1.0), VH);
	float alpha = PerceptualRoughnessToAlpha(perceptualRoughness);
	float D = D_GGX(NH, alpha);
	float V = V_SmithGGXCorrelated(alpha, NE, NL);
#else //and define this as the cloth BRDF
	//this cloth model essentially uses the metallic input to help transition from isotropic to anisotropic reflections.
	//as cloth is a microfibre structure, cloth like velevet and silk tends to have anisotropy.
	vec3 F = specular; //this shading model omits fresnel
	float D = D_Charlie(perceptualRoughness, NH);
	float V = V_Neubelt(NE, NL);
#endif

	return D * F * V * energyCompensation;
}

// Practical anisotropic GGX for hair cards/shells.  The mesh UV tangent is
// the strand direction unless materialMap RG rotates it in the tangent frame.
// This remains a dielectric lobe: no metallic tint or diffuse removal.
vec3 CalcHairSpecular(
	in vec3 specular,
	in vec3 N,
	in vec3 T,
	in vec3 H,
	in float NL,
	in float NE,
	in float VH,
	in float perceptualRoughness,
	in float anisotropy)
{
	vec3 B = normalize(cross(N, T));
	float a = clamp(PerceptualRoughnessToAlpha(perceptualRoughness), 0.04, 1.0);
	float at = clamp(a * (1.0 + anisotropy), 0.04, 1.0);
	float ab = clamp(a * (1.0 - anisotropy), 0.04, 1.0);
	float HT = dot(H, T) / at;
	float HB = dot(H, B) / ab;
	float HN = max(dot(H, N), 0.0);
	float denom = HT * HT + HB * HB + HN * HN;
	float D = 1.0 / max(M_PI * at * ab * denom * denom, 1e-5);
	vec3 F = F_Schlick(specular, vec3(1.0), VH);
	float V = V_SmithGGXCorrelated(a, NE, NL);
	return D * F * V;
}

vec3 CalcMaterialSpecular(
	in vec3 specular,
	in vec3 energyCompensation,
	in vec3 N,
	in vec3 T,
	in vec3 H,
	in float NH,
	in float NL,
	in float NE,
	in float LH,
	in float VH,
	in float perceptualRoughness,
	in float materialMask)
{
	vec3 isotropic = CalcSpecular(specular, energyCompensation, NH, NL, NE, LH, VH, perceptualRoughness);
	if (int(g_MaterialModel.x + 0.5) != 1 || materialMask <= 0.0)
		return isotropic;
	vec3 hair = CalcHairSpecular(specular, N, T, H, NL, NE, VH,
		perceptualRoughness, g_MaterialModel.z);
	return mix(isotropic, hair, materialMask);
}

//Energy conserving wrap term.
float WrapLambert(in float NL, in float w)
{
	return clamp((NL + w) / pow(1.0 + w, 2.0), 0.0, 1.0);
}

vec3 Diffuse_Lambert(in vec3 DiffuseColor)
{
	return DiffuseColor * (1.0 / M_PI);
}

vec3 CalcDiffuse(
	in vec3 diffuse,
	in float NE,
	in float NL,
	in float LH,
	in float perceptualRoughness
)
{
	//Using #if to define our diffuse's is a good idea.
#if !defined(USE_CLOTH_BRDF) //should define this as the base BRDF
	if (g_DiffuseBRDF == 1)
	{
		return diffuse * Diff_Burley(perceptualRoughness, clamp(NE, 0.0, 1.0), NL, LH);
	}
	return Diffuse_Lambert(diffuse);
#else //and define this as the cloth diffuse
	//this cloth model has a wrapped diffuse, we can be energy conservant here.
	vec3 d = Diffuse_Lambert(diffuse);
	d *= WrapLambert(NL, 0.5);
	// Cheap subsurface scatter
	// ideally we should actually have a new colour for subsurface, but for cloth most times it makes sense to just use the diffuse.
	d *= clamp(diffuse + NL, 0.0, 1.0);
	return d;
#endif
}

float CalcLightAttenuation(float normDist)
{
	// zero light at 1.0, approximating q3 style
	float attenuation = 0.5 * normDist - 0.5;
	return clamp(attenuation, 0.0, 1.0);
}

float CalcPointLightAttenuation(float radius, float distanceSquared, float sourceRadius)
{
#if defined(USE_PHYSICAL_PBR)
	return PBRPointAttenuation(radius, distanceSquared, u_PBRParams.y, sourceRadius);
#else
	return CalcLightAttenuation(radius * radius / max(distanceSquared, 1e-6));
#endif
}

// spot light cone (tr_spotlight.cpp, same function in volumetric_inject.glsl):
// L = receiver to light, unit; spot = axis, cos outer. Point lights (cos outer
// -2, cos inner -1): 1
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

// r_spotLightDebug 3: spot lights only on surfaces, 4: no spot lights on surfaces
bool SpotDebugSkipLight(in float cosInner)
{
	float mode = u_ShadowDebug.z;
	return (mode == 3.0 && cosInner < -0.5) || (mode == 4.0 && cosInner > -0.5);
}

// spot light cookies (tr_lightcookie.cpp, same functions in volumetric_inject.glsl).
// One 2D array, a layer per cookie; the layer comes with the light, so the
// sampler is uniform in the loop. The lod is explicit (implicit derivatives are
// undefined in the non-uniform Forward+ loop), from the world size of a pixel.
#define LIGHT_COOKIE_SIZE 256.0
uniform sampler2DArray u_LightCookieMap;
uniform vec4 u_LightCookieParams;	// enabled, rgb, world size of a pixel at distance 1, debug mode

vec3 g_cookieDebug = vec3(0.0);		// r_spotLightCookieDebug view of the strongest cookie light

// d = unit direction light -> receiver; spot = axis, cos outer; roll around the
// axis from the stable basis of R_SpotShadowAxis. xy = cookie uv (the outer
// cone is the inscribed disc), z = t * tan outer (<= 0: behind the lamp)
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

// spot2: cos inner, projected shadow, cookie layer (-1 none), roll. 1 without cookie
vec3 SpotCookie(in vec3 d, in vec4 spot, in vec4 spot2, in float viewDist)
{
	// r_spotLightCookiesCompare 1: no pattern left of the split line
#ifdef USE_LIGHTSCENE_LOCAL
	if (spot2.y < -1.5 && spot2.z >= 0.0 && (u_LightCookieParams.x < 0.5 || R_CompareOriginal(RC_SPOTCOOKIES)))
		return vec3(0.0);
#endif // USE_LIGHTSCENE_LOCAL
	if (spot2.z < -0.5 || u_LightCookieParams.x < 0.5 || R_CompareOriginal(RC_SPOTCOOKIES))
		return vec3(1.0);
	vec3 uvr = SpotCookieUV(d, spot, spot2.w);
	if (uvr.z <= 0.0)
		return vec3(0.0);
	float texels = LIGHT_COOKIE_SIZE * 0.5 * u_LightCookieParams.z * viewDist / uvr.z;
	vec4 cookie = textureLod(u_LightCookieMap, vec3(uvr.xy, spot2.z), log2(max(texels, 1e-4)));
	return u_LightCookieParams.y > 0.5 ? cookie.rgb : vec3(cookie.a);
}

#if defined(USE_OBJECT_DIRECT) && !defined(USE_MD3_INSTANCING)
struct ObjectProjection
{
	bool valid;
	float coverage;
	float visibility;
};

vec3 ObjectDirectDelta(ObjectProjection projection, float mode, vec3 baked, vec3 replacement)
{
	if (!projection.valid || projection.coverage <= 0.0) return vec3(0.0);
	if (mode == 5.0)
		return projection.coverage * vec3(1.0-projection.visibility, projection.visibility, 0.0);
	vec3 direct = mode == 2.0 ? vec3(0.0) : mode == 3.0 ? baked : replacement * projection.visibility;
	return projection.coverage * (direct - baked);
}
#endif


#if defined(USE_DSHADOWS) || defined(USE_LTC_SHADOWS)
#define DEPTH_MAX_ERROR 0.0000152587890625

vec2 poissonDiscPolar[9] = vec2[9]
(
vec2(-0.7055767, 0.196515),    vec2(0.3524343, -0.7791386),
vec2(0.2391056, 0.9189604),    vec2(-0.07580382, -0.09224417),
vec2(0.5784913, -0.002528916), vec2(0.192888, 0.4064181),
vec2(-0.6335801, -0.5247476),  vec2(-0.5579782, 0.7491854),
vec2(0.7320465, 0.6317794)
);

// based on https://www.gamedev.net/forums/topic/687535-implementing-a-cube-map-lookup-function/5337472/
vec3 sampleCube(in vec3 v)
{
	vec3 vAbs = abs(v);
	float ma = 0.0;
	vec2 uv = vec2(0.0);
	float faceIndex = 0.0;
	if(vAbs.z >= vAbs.x && vAbs.z >= vAbs.y)
	{
		faceIndex = v.z < 0.0 ? 5.0 : 4.0;
		ma = 0.5 / vAbs.z;
		uv = vec2(v.z < 0.0 ? -v.x : v.x, -v.y);
	}
	else if(vAbs.y >= vAbs.x)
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

float pcfShadow(in sampler2DArrayShadow depthMap, in vec3 L, in float distance, in int lightId)
{
	const int samples = 9;
	const float diskRadius = M_PI / 512.0;

	vec2 polarL = vec2(atan(L.z, L.x), acos(L.y));
	float shadow = 0.0;

	for (int i = 0; i < samples; ++i)
	{
		vec2 samplePolar = poissonDiscPolar[i] * diskRadius + polarL;
		vec3 sampleVec = vec3(0.0);
		sampleVec.x = cos(samplePolar.x) * sin(samplePolar.y);
		sampleVec.z = sin(samplePolar.x) * sin(samplePolar.y);
		sampleVec.y = cos(samplePolar.y);

		vec3 lookup = sampleCube(sampleVec) + vec3(0.0, 0.0, lightId * 6.0);

		shadow += texture(depthMap, vec4(lookup, distance));
	}
	shadow /= float(samples);
	return shadow;
}

// Stretch the existing midpoint cube's filter along the projected blade.
// This changes only the lookup footprint; no additional depth views are needed.
float SaberAnisotropicShadow(in sampler2DArrayShadow depthMap, in vec3 ray,
	in float depth, in int slot, in vec3 bladeAxis, in float halfLength,
	in float tubeRadius)
{
	vec3 D = normalize(ray);
	vec3 projected = bladeAxis - D * dot(bladeAxis, D);
	float projectedLength = length(projected);
	if (projectedLength < 1e-4)
		return pcfShadow(depthMap, D, depth, slot);
	vec3 T = projected / projectedLength;
	vec3 B = normalize(cross(D, T));
	float inverseDistance = 1.0 / max(length(ray), 1.0);
	float longRadius = min(halfLength * projectedLength * inverseDistance, 0.35);
	float shortRadius = max(tubeRadius * inverseDistance, M_PI / 512.0);
	float shadow = 0.0;
	for (int i = 0; i < 9; ++i)
	{
		vec2 p = poissonDiscPolar[i];
		vec3 direction = normalize(D + T * p.x * longRadius + B * p.y * shortRadius);
		vec3 lookup = sampleCube(direction) + vec3(0.0, 0.0, float(slot * 6));
		shadow += texture(depthMap, vec4(lookup, depth));
	}
	return shadow / 9.0;
}

#if defined(USE_SMOKE_SHADOWS)
uniform sampler3D u_SmokeShadowMap;
uniform vec2 u_SmokeShadowDepth;
uniform int u_SmokeShadowSlot; // projected shadow slot + 1, zero disables the lookup

float SmokeShadow(in vec3 position, in int slot)
{
	vec4 clip = u_SpotShadowVP[slot] * vec4(position, 1.0);
	if (clip.w <= 0.0)
		return 1.0;
	// clip.w is linear axial distance, including the interval before the
	// geometry shadow's near plane.
	return SmokeShadowTransmittance(u_SmokeShadowMap, clip.xy / clip.w, u_SmokeShadowDepth, clip.w);
}
#endif

// spot light shadow (tr_spotlight.cpp): one perspective view in layer 6 * slot,
// same near 1 / far radius depth as the cube faces; position already biased
#if defined(OBJECT_SPOT_PCSS) && defined(USE_DSHADOWS)
#if OBJECT_SPOT_PCSS == 2
// The lightmap unit is free on LIGHT_VECTOR. Read the same D16 layer as
// u_ShadowMap2 without changing its hardware comparison state.
uniform sampler2DArray u_LightMap;
#endif

float ObjectSpotVisibility(vec4 clip, mat4 vp, int slot, float sourceRadius,
	float farPlane, vec3 toLight, vec3 normal)
{
	vec3 coord = clip.xyz / clip.w * 0.5 + 0.5;
	float size = float(DSHADOW_MAP_SIZE);
	float texel = 1.0 / size;
	float layer = float(slot * 6);
	vec3 rowX = vec3(vp[0].x, vp[1].x, vp[2].x);
	vec3 rowY = vec3(vp[0].y, vp[1].y, vp[2].y);
	float f = length(rowX);
	float A = farPlane / (farPlane - 1.0); // near = 1
	float z = clip.w;
	float uvPerWorld = 0.5 * f / z;
	vec2 gradient = vec2(0.0);
	float bias = min(0.25, length(toLight)*0.002);
#ifdef OBJECT_STABLE
	// Perspective depth A*(1-1/z) is affine in uv on the local tangent
	// plane. Limit the correction at silhouettes and on discontinuities.
	float denom = dot(normal, toLight);
	if (abs(denom) > 0.01)
		gradient = (2.0*A/(f*f*denom))*vec2(dot(normal,rowX), dot(normal,rowY));
	float slope = min(length(gradient)*z*z/A*texel, 1.0);
	bias = min(0.45, 0.25*texel/uvPerWorld + 0.55*slope);
#endif
	float receiver = coord.z - max(A*bias/(z*z), 1.0/65535.0);
	float limit = A*min(1.0, texel/uvPerWorld)/(z*z);
	vec2 edge = min(coord.xy, 1.0-coord.xy);
	float room = max(0.0, min(edge.x,edge.y)-texel*0.5);
#if OBJECT_SPOT_PCSS == 2
	const int probes = 9;
	const int taps = 12;
	const float cap = 14.0;
#else
	const int taps = 6;
	const float cap = 7.0;
#endif
	float search = min(room, min(cap*texel, max(texel, sourceRadius*uvPerWorld)));
#if OBJECT_SPOT_PCSS == 1
	// D16 depth = A*(1-1/z), so one texel of penumbra corresponds
	// to a constant depth difference. Probe two separations using the
	// already bound comparison sampler. No texture view or second binding.
	float dz = (2.0*A*texel)/max(f*sourceRadius, 1e-6);
	vec2 stepUV = vec2(min(room,1.25*texel),0.0);
	float nearRef = receiver-dz;
	float a = texture(u_ShadowMap2,vec4(coord.xy-stepUV,layer,nearRef));
	float b = texture(u_ShadowMap2,vec4(coord.xy+stepUV,layer,nearRef));
	float c = texture(u_ShadowMap2,vec4(coord.xy-stepUV.yx,layer,nearRef));
	float d = texture(u_ShadowMap2,vec4(coord.xy+stepUV.yx,layer,nearRef));
	float blocked = 1.0-min(min(a,b),min(c,d));
	if (blocked <= 0.0)
		return texture(u_ShadowMap2, vec4(coord.xy,layer,receiver));
	vec2 probe = a <= b ? -stepUV : stepUV;
	if (min(c,d) < min(a,b)) probe = c <= d ? -stepUV.yx : stepUV.yx;
	float wide = 1.0-texture(u_ShadowMap2,vec4(coord.xy+probe,layer,receiver-3.0*dz));
	float radius = min(search,texel*(2.0*blocked+3.0*wide));
#else
	float sum = 0.0;
	float count = 0.0;
	for (int i=0; i<probes; ++i)
	{
		// Center, then a tight cross and (on high) a wider diagonal ring.
		vec2 axis = (i==1 || i==5) ? vec2(1,0) : (i==2 || i==6) ? vec2(-1,0) :
			(i==3 || i==7) ? vec2(0,1) : vec2(0,-1);
		vec2 off = i==0 ? vec2(0) : i<5 ? axis*min(1.5*texel,search) :
			vec2(axis.x-axis.y,axis.x+axis.y)*0.707107*search;
		ivec2 pixel = clamp(ivec2((coord.xy+off)*size), ivec2(0), ivec2(size)-1);
		float d = texelFetch(u_LightMap, ivec3(pixel,slot*6),0).r;
		vec2 delta = (vec2(pixel)+0.5)*texel-coord.xy;
		if (d < receiver+clamp(dot(gradient,delta),-limit,limit))
		{
			sum += d;
			count += 1.0;
		}
	}
	// For a perspective light the projected radius is f/2 * R * (1/b - 1/z).
	// Use the D16 difference directly. A single bilinear comparison handles
	// contact and the common unoccluded case.
	float radius = min(search, 0.5*f*sourceRadius*(coord.z-sum/max(count,1.0))/A);
	if (count == 0.0 || radius <= texel)
		return texture(u_ShadowMap2, vec4(coord.xy,layer,receiver));
#endif
	float result = 0.0;
	for (int i=0; i<taps; ++i)
	{
		float a = float(i)*2.39996323;
		vec2 off = radius*sqrt((float(i)+0.5)/float(taps))*vec2(cos(a),sin(a));
		float ref = receiver + clamp(dot(gradient,off),-limit,limit);
		result += texture(u_ShadowMap2,vec4(coord.xy+off,layer,ref));
	}
	return result / float(taps);
}
#endif

float SpotShadow(in sampler2DArrayShadow depthMap, in vec3 position, in int slot, in float fovScale)
{
	vec4 clip = u_SpotShadowVP[slot] * vec4(position, 1.0);
	if (clip.w <= 1e-3)
		return 1.0;
	vec3 ndc = clip.xyz / clip.w;
	vec3 coord = ndc * 0.5 + 0.5;
	// as the cube PCF: a disk of about 1.5 texels of a 90 degree face,
	// scaled by the narrower field of view (fovScale = 1 / tan(fov / 2))
	float radius = (M_PI / 512.0) * 0.5 * fovScale;
	float shadow = 0.0;
	for (int i = 0; i < 9; ++i)
	{
		vec2 uv = coord.xy + poissonDiscPolar[i] * radius;
		shadow += texture(depthMap, vec4(uv, float(slot) * 6.0, coord.z));
	}
	return shadow / 9.0;
}

#if defined(USE_OBJECT_DIRECT) && defined(USE_DSHADOWS) && !defined(USE_MD3_INSTANCING)
// A failed slot or projection is handled by retaining its full baked share.
ObjectProjection ProjectObjectSpot(vec3 P, vec3 N, vec3 normal, float viewDistance, mat4 vp, int slot,
	vec3 origin, vec4 cookieRangeOuter, vec2 innerRadius, float mode, inout vec3 rgb, out vec3 dir)
{
	vec4 clip = vp * vec4(P, 1.0);
	vec3 delta = origin-P;
	float dist = length(delta);
	// Perspective clip.w is axial distance. Its gradient is the spot axis.
	vec4 cone = vec4(normalize(vec3(vp[0].w, vp[1].w, vp[2].w)), cookieRangeOuter.w);
	float inner = innerRadius.x;
	float radius = innerRadius.y;
#ifdef OBJECT_SPOT_PCSS
	radius = max(8.0, radius);
#endif
	vec4 cookie = vec4(abs(inner), -2.0, cookieRangeOuter.xy);
	dir = delta/max(dist, 1e-5);
	float t = clamp((dot(-dir, cone.xyz)-cone.w)/max(abs(inner)-cone.w, 1e-6), 0.0, 1.0);
	if (inner > 0.0) t = t*t*(3.0-2.0*t);
	if (dist >= cookieRangeOuter.z || t == 0.0)
	{
		rgb = vec3(0.0);
		return ObjectProjection(mode == 0.0, mode == 0.0 ? 1.0 : 0.0, 1.0);
	}
	if (!(clip.w > 0.0 && all(lessThan(abs(clip.xyz), vec3(clip.w))) &&
		(cookie.z < 0.0 || (u_LightCookieParams.x > 0.5 && !R_CompareOriginal(RC_SPOTCOOKIES)))))
		return ObjectProjection(false, 0.0, 1.0);
	float visibility = 1.0;
	rgb *= t * SpotCookie(-dir, cone, cookie, viewDistance) / (dist*dist+radius*radius);
#ifdef OBJECT_SPOT_PCSS
	if (mode == 5.0 || dot(N,dir) > 0.0)
		visibility = ObjectSpotVisibility(clip, vp, slot, innerRadius.y, cookieRangeOuter.z, delta, normal);
#else
	float f = cone.w / sqrt(max(1.0-cone.w*cone.w, 1e-6));
	float bias = min(0.25, dist*0.002);
#ifdef OBJECT_STABLE
	float footprint = 2.0*clip.w/(f*float(DSHADOW_MAP_SIZE));
	bias = min(0.45, footprint*(0.25+0.55*(1.0-abs(dot(normal,dir)))));
#endif
	visibility = SpotShadow(u_ShadowMap2, P+dir*bias, slot, f);
#endif
	// Fade inside the actual frustum, including near/far planes.
	vec3 edge = 1.0 - abs(clip.xyz / clip.w);
	float coverage = smoothstep(0.0, 0.02, t) * smoothstep(0.0, 0.02, 1.0-dist/cookieRangeOuter.z)
		* smoothstep(0.0, 4.0 / float(DSHADOW_MAP_SIZE), min(edge.x, edge.y))
		* smoothstep(0.0, 0.0001, edge.z);
	return ObjectProjection(true, mode == 0.0 ? 1.0 : coverage, visibility);
}

#if defined(USE_OBJECT_SPOT_PAIR)
struct ObjectSpot
{
	vec4 originSlot;
	vec4 direct[9];
};
layout(std140) uniform ObjectSpotPair
{
	ObjectSpot u_ObjectSpots[2];
};

vec3 ObjectSpotDelta(ObjectSpot spot, vec3 P, vec3 N, vec3 normal, float viewDistance)
{
	if (spot.originSlot.w > -2.0) return vec3(0.0);
	int slot = int(-2.0-spot.originSlot.w);
	vec3 rgb = vec3(spot.direct[0].w, spot.direct[1].w, spot.direct[2].w), dir;
	float mode = u_GridAmbient[0].w;
	ObjectProjection projection = ProjectObjectSpot(P, N, normal, viewDistance, u_SpotShadowVP[slot], slot,
		spot.originSlot.xyz, vec4(spot.direct[3].w,spot.direct[4].w,spot.direct[5].w,spot.direct[6].w),
		vec2(spot.direct[7].w,spot.direct[8].w), mode, rgb, dir);
	if (!projection.valid)
		return vec3(0.0);
	vec3 baked = spot.direct[0].rgb*0.282094792 +
		0.488602512*(-N.y*spot.direct[1].rgb+N.z*spot.direct[2].rgb-N.x*spot.direct[3].rgb) +
		1.092548431*(N.x*N.y*spot.direct[4].rgb-N.y*N.z*spot.direct[5].rgb-N.x*N.z*spot.direct[7].rgb) +
		0.315391565*(3.0*N.z*N.z-1.0)*spot.direct[6].rgb +
		0.546274215*(N.x*N.x-N.y*N.y)*spot.direct[8].rgb;
	if (mode == 0.0) return (rgb*projection.visibility)*(max(dot(N,dir),0.0)/M_PI)-baked;
	return ObjectDirectDelta(projection, mode, baked, rgb*(max(dot(N,dir),0.0)/M_PI));
}
#endif
#endif

float getLightDepth(in vec3 Vec, in float f)
{
	vec3 AbsVec = abs(Vec);
	float Z = max(AbsVec.x, max(AbsVec.y, AbsVec.z));

	const float n = 1.0;

	float NormZComp = (f + n) / (f - n) - 2 * f*n / (Z* (f - n));

	return ((NormZComp + 1.0) * 0.5);
}
#endif

/*
Dynamic lights. EvaluateDynamicLight / EvaluateDynamicLightSimple are the one
place where the radiance of a single dynamic light is computed. The legacy loop
(u_LightMask bits over the Lights block) and the Forward+ loop (cluster light
list, tr_forwardplus.cpp) only differ in which lights they iterate.
*/

// Forward+: the cluster of this fragment and its light list
#define FPLUS_HARD_CAP 256		// guards the loop against corrupted counts
#define FPLUS_LIGHT_TEXELS 5

// area light types / flags, tr_local.h DLIGHT_* / AREALIGHT_*
#define FPLUS_TYPE_RECT 1.0
#define FPLUS_TYPE_LINE 2.0
#define AREALIGHT_TWO_SIDED     1
#define AREALIGHT_SPECULAR_ONLY 2
#define AREALIGHT_DYNAMIC       4
#define AREALIGHT_SELECTED      8
#define AREALIGHT_PROBE_DIFFUSE 16

struct FPlusLight
{
	vec3  origin;		// area lights: centre
	float radius;		// area lights: influence range
	vec3  color;		// area lights: radiance
	float type;			// 0 = point, FPLUS_TYPE_*
	int   shadowSlot;	// < 0 = unshadowed
	int   flags;		// area lights: AREALIGHT_*; point lights: cookie layer (-1 none)
	float halfWidth;	// area lights: along right (line: half length)
	float halfHeight;	// area lights: along up (line: tube radius)
	int fxGridSlot;
	bool skipWorldDiffuse;
#if defined(USE_LIGHTALL_DEBUG)
	bool fillLight;
#endif
	float sourceRadius;	// point lights only, finite emitter radius in world units
	int   rtChannel;		// point lights: channel of the traced shadow (r_dlightMode 3), -1 shadow map
};

bool FPlusEnabled()
{
	return u_FPlusParams2.z > 0.0;
}

// must match R_ForwardPlusSlice (tr_forwardplus.cpp)
int FPlusSlice(in vec3 position)
{
	int numSlices = int(u_FPlusParams.y);
	if (numSlices <= 1)
		return 0;
	// CameraBlock stores forward scaled by zFar and zFar in u_ViewInfo.y.
	float depth = dot(position - u_ViewOrigin, u_ViewForward) / u_ViewInfo.y;
	if (depth <= u_FPlusParams2.w)
		return 0;
	return clamp(1 + int(floor(log2(depth) * u_FPlusParams.z + u_FPlusParams.w)), 1, numSlices - 1);
}

ivec2 FPlusTile()
{
	ivec2 tile = ivec2((gl_FragCoord.xy - u_FPlusParams2.xy) / u_FPlusParams.x);
	return clamp(tile, ivec2(0), u_FPlusGrid.zw - ivec2(1));
}

int FPlusCluster(in vec3 position)
{
	ivec2 tile = FPlusTile();
	return (FPlusSlice(position) * u_FPlusGrid.w + tile.y) * u_FPlusGrid.z + tile.x;
}

// x = first entry in the index list, y = light count
ivec2 FPlusClusterLights(in vec3 position)
{
	uvec4 cell = texelFetch(u_FPlusGridMap, u_FPlusGrid.x + FPlusCluster(position));
	return ivec2(int(cell.x), min(int(cell.y), FPLUS_HARD_CAP));
}

int FPlusLightIndex(in int entry)
{
	return int(texelFetch(u_FPlusIndexMap, entry).x);
}

// t0, t1: the first two texels of the light (FPlusFetchLightHead)
FPlusLight FPlusUnpackLight(in int lightIndex, in vec4 t0, in vec4 t1)
{
	int base = u_FPlusGrid.y + lightIndex * FPLUS_LIGHT_TEXELS;
	vec4 t2 = texelFetch(u_FPlusLights, base + 2);
	FPlusLight light;
	light.origin = t0.xyz;
	light.radius = t0.w;
	light.color = t1.rgb;
	light.type = t1.w;
	light.shadowSlot = int(t2.x);
	light.flags = int(t2.y);
	light.halfWidth = t2.z;
	light.halfHeight = t2.w;
	vec4 t4 = light.type == 0.0 ? texelFetch(u_FPlusLights, base + 4) : vec4(0.0);
	light.fxGridSlot = (light.flags & 65536) != 0 ? -1 : ((light.flags >> 17) & 63);
	light.skipWorldDiffuse = t4.w > 0.5;
#if defined(USE_LIGHTALL_DEBUG)
	light.fillLight = t4.w < -0.5 || t4.w > 1.5;
#endif
	light.sourceRadius = t4.y;
	light.rtChannel = int(t4.z + 0.5) - 1;
	return light;
}

// origin / radius and color / type: enough to reject a point or spot light
// whose range does not reach the receiver
void FPlusFetchLightHead(in int lightIndex, out vec4 t0, out vec4 t1)
{
	int base = u_FPlusGrid.y + lightIndex * FPLUS_LIGHT_TEXELS;
	t0 = texelFetch(u_FPlusLights, base);
	t1 = texelFetch(u_FPlusLights, base + 1);
}

FPlusLight FPlusFetchLight(in int lightIndex)
{
	vec4 t0, t1;
	FPlusFetchLightHead(lightIndex, t0, t1);
	return FPlusUnpackLight(lightIndex, t0, t1);
}

// A cluster is a conservative box around the light sphere, so many of its
// fragments lie outside the range; there both attenuations are exactly zero
// (CalcLightAttenuation, PBRPointAttenuation) and the light adds nothing.
// Area lights (type != 0) reach further than t0.w and test their own range.
bool FPlusPointLightMisses(in vec4 t0, in vec4 t1, in vec3 position)
{
	vec3 d = t0.xyz - position;
	return t1.w == 0.0 && dot(d, d) >= t0.w * t0.w;
}

// point lights (type 0): the spot cone, tr_spotlight.cpp. halfWidth holds the
// cos inner angle (-1: no cone), halfHeight the projected shadow flag, flags the
// cookie layer (tr_lightcookie.cpp); the axis and cos outer are fetched only for
// spot lights, the cookie roll only with a cookie. spot2 as u_Lights[].spot2
vec4 FPlusSpot(in FPlusLight light, in int lightIndex, out vec4 spot2)
{
	spot2 = vec4(light.halfWidth, light.halfHeight, float(light.flags), 0.0);
	if (light.halfWidth < -0.5)
		return vec4(0.0, 0.0, 0.0, -2.0);
	int base = u_FPlusGrid.y + lightIndex * FPLUS_LIGHT_TEXELS;
	if (light.flags >= 0)
		spot2.w = texelFetch(u_FPlusLights, base + 4).x;
	return texelFetch(u_FPlusLights, base + 3);
}

// r_forwardPlusDebug 6 / 7 / 9 only show some lights
// debug views are compiled only with r_forwardPlusDebug set at shader load
// (USE_FPLUS_DEBUG): in every lightall permutation they cost compile time
bool FPlusDebugSkipLight(in FPlusLight light, in int lightIndex)
{
#if !defined(USE_FPLUS_DEBUG)
	return false;
#else
	int mode = int(u_FPlusDebug.x);
	if (mode == 6)
		return light.shadowSlot < 0;
	if (mode == 7)
		return light.shadowSlot >= 0;
	if (mode == 9)
		return lightIndex != int(u_FPlusDebug.y);
	return false;
#endif
}

#if defined(PER_PIXEL_LIGHTING)
struct DLightSurface
{
	vec3  position;
	vec3  N;
	vec3  E;
	float NE;
	vec3  diffuse;
	vec3  specular;
	vec3  energyCompensation;
	float energyCompensationEnabled;
	float standardEnergyPartition;
	vec3  viewDiffuseTransmission;
	vec3  averageDiffuseTransmission;
	#if defined(USE_GGX_SPECULAR_AA)
	float materialPerceptualRoughness;
	#endif
	float perceptualRoughness;
	vec3  materialT;
	float materialMask;
	vec3  vertexNormal;
#if defined(USE_LIQUID_LOCAL)
	float liquidFootprint;
	int liquidClass;
#endif
};

// receiver side visibility of one light, 1 = not occluded: POM self
// shadowing (tr_pom.cpp) for the lights the budget picked, legacy and
// Forward+ alike; it scales the attenuation before the SSGI source is taken
float DynamicLightReceiverVisibility(in DLightSurface s, in vec3 L)
{
#if defined(USE_PARALLAXMAP)
	if (g_pomLightWeight > 0.0)
	{
		float visibility = mix(1.0, GetPomSelfShadow(L), g_pomLightWeight);
		g_pomLocalShadow = min(g_pomLocalShadow, visibility);
		return visibility;
	}
#endif
	return 1.0;
}

#if defined(USE_PARALLAXMAP)
// estimated contribution of a light at the receiver, for the self shadow budget
float PomLightImportance(in vec3 toLight, in vec3 lightColor, in float lightRadius,
	in float sourceRadius)
{
	float attenuation = CalcPointLightAttenuation(lightRadius, dot(toLight, toLight), sourceRadius);
	return dot(lightColor, vec3(0.2126, 0.7152, 0.0722)) * attenuation;
}

#if defined(USE_LTC)
// Cheap conservative emitter bound for POM ranking. Use this same score when
// assigning the ray weight, so area lights obey the point-light ray budget.
float PomAreaLightImportance(in vec3 position, in FPlusLight light)
{
#if !defined(USE_SPECULARMAP)
	if ((light.flags & AREALIGHT_SPECULAR_ONLY) != 0)
		return 0.0;
#endif
	vec3 delta = light.origin - position;
	float halfDiagonal = length(vec2(light.halfWidth, light.halfHeight));
	float gap = max(length(delta) - halfDiagonal, 0.0);
	float d2 = gap * gap;
	float range2 = max(light.radius * light.radius, 1.0);
	float window = clamp(1.0 - (d2 / range2) * (d2 / range2), 0.0, 1.0);
	float area = 4.0 * light.halfWidth * light.halfHeight;
	return dot(light.color, vec3(0.2126, 0.7152, 0.0722)) *
		area / max(area + d2, 1e-6) * window * window;
}
#endif

// r_pomSelfShadowLightMode 1 / 2: only the N strongest lights at this pixel get a
// self shadow ray. Returns the importance of the (N+1)-th strongest light; the
// weight of a light fades in between 1x and 1.5x of it, so the choice changes
// without pops. 0 = every light, < 0 = none.
float PomLocalLightCut(in vec3 position, in bool fplus, in ivec2 list)
{
#if !defined(USE_POM_SELFSHADOW)
	return -1.0;
#else
	int maxLights = int(u_PomLod.z);
	if (clamp(g_PomShadow.x, 0.0, 1.0) * g_pom.fade <= 0.0 || !g_pom.valid || maxLights <= 0)
		return -1.0;
	if (maxLights >= list.y)
		return 0.0;
	maxLights = min(maxLights, 4);

	float top[5] = float[5](0.0, 0.0, 0.0, 0.0, 0.0);
	for (int k = 0; k < list.y; k++)
	{
		float importance;
		if (fplus)
		{
			int lightIndex = FPlusLightIndex(list.x + k);
			FPlusLight light = FPlusFetchLight(lightIndex);
			if (FPlusDebugSkipLight(light, lightIndex))
				continue;
			if (light.type != 0.0)
			{
#if defined(USE_LTC)
				importance = PomAreaLightImportance(position, light);
#else
				continue;
#endif
			}
			else
				importance = PomLightImportance(light.origin - position, light.color, light.radius,
					light.sourceRadius);
		}
		else
		{
			if ( ( u_LightMask & ( 1 << k ) ) == 0 )
				continue;
			importance = PomLightImportance(u_Lights[k].origin.xyz - position,
				u_Lights[k].color, u_Lights[k].radius, u_Lights[k].physical.x);
		}
		// insert into the descending list of the maxLights + 1 strongest
		for (int j = 0; j < 5; j++)
		{
			if (j > maxLights)
				break;
			if (importance > top[j])
			{
				float moved = top[j];
				top[j] = importance;
				importance = moved;
			}
		}
	}
	return max(top[maxLights], 1e-8);
#endif
}

float PomLocalLightWeight(in float cut, in vec3 toLight, in vec3 lightColor,
	in float lightRadius, in float sourceRadius)
{
	if (cut < 0.0)
		return 0.0;
	if (cut == 0.0)
		return 1.0;
	return smoothstep(cut, cut * 1.5,
		PomLightImportance(toLight, lightColor, lightRadius, sourceRadius));
}
#endif

#if defined(USE_DSHADOWS)
// r_shadowDebug 10: lowest cube shadow visibility of the lights reaching this
// fragment
float g_dlightShadowVisibility = 1.0;
#endif

// shadowLayer: cube index in u_ShadowMap2 (6 layers each), < 0 = unshadowed.
// spot: cone axis, cos outer; spot2: cos inner, projected spot shadow (> 0.5:
// layer 6 * shadowLayer through u_SpotShadowVP), cookie layer, cookie roll.
// Point lights: -2 / -1, 0, -1
vec3 EvaluateDynamicLight(
	in DLightSurface s,
	in vec3 lightOrigin,
	in vec3 lightColor,
	in float lightRadius,
	in float sourceRadius,
	in int shadowLayer,
	in int rtChannel,
	in vec4 spot,
	in vec4 spot2,
	in float liquidLocal,
	in bool skipWorldDiffuse)
{
	#if defined(CHARACTER_SOURCES)
	if (CharacterReceiver() && !CharacterSource(4))
		return vec3(0.0);
	#endif
#ifdef USE_LIGHTSCENE_LOCAL
	if (spot2.y < -1.5)
	{
		int flags = int(-spot2.y) - 2;
		if ((flags & 2) != 0) return vec3(0.0);
#if defined(USE_LIGHT_VECTOR)
		if ((flags & 4) != 0) return vec3(0.0);
#endif
#if !defined(USE_SPECULARMAP)
		if ((flags & 8) == 0) return vec3(0.0);
#endif
	}
#endif // USE_LIGHTSCENE_LOCAL
	vec3  L  = lightOrigin - s.position;
	float sqrLightDist = dot(L, L);

	float attenuation = CalcPointLightAttenuation(lightRadius, sqrLightDist, sourceRadius);
	#if defined(USE_DSHADOWS)
		vec3 sampleVector = L;
	#endif
	L /= sqrt(max(sqrLightDist, 1e-12));
	float cone = SpotConeAttenuation(L, spot, spot2.x);
	attenuation *= cone;
#ifdef USE_LIGHTSCENE_LOCAL
	if (spot2.y < -1.5)
		attenuation = LocalPointAttenuation(L, spot, spot2, sqrLightDist, lightRadius, sourceRadius);
#endif // USE_LIGHTSCENE_LOCAL
	// out of range or outside the cone: every term below scales with the
	// attenuation, so skip the shadow lookups and the BRDF
	if (attenuation <= 0.0)
		return vec3(0.0);

	#if defined(USE_DSHADOWS)
		float dlightShadow = 1.0;
		#if defined(USE_SMOKE_SHADOWS)
		if (shadowLayer >= 0 && spot2.y > 0.5 && shadowLayer + 1 == u_SmokeShadowSlot)
			attenuation *= SmokeShadow(s.position, shadowLayer);
		#endif
		#if defined(USE_RT_DSHADOWS)
		// r_dlightMode 3: a traced light of this view reads its channel instead of the cube
		if (rtChannel >= 0 && float(rtChannel) < u_ViewInfo.z)
		{
			vec4 traced = texture(u_RtShadowMap, gl_FragCoord.xy / r_FBufScale);
			dlightShadow = rtChannel == 0 ? traced.x : (rtChannel == 1 ? traced.y : (rtChannel == 2 ? traced.z : traced.w));
			if (dot(s.N, L) > 0.0)
				g_dlightShadowVisibility = min(g_dlightShadowVisibility, dlightShadow);
			attenuation *= dlightShadow;
			shadowLayer = -1;
		}
		#endif
		if (shadowLayer >= 0)
		{
			bool projected = spot2.y > 0.5;
			// 1 / tan(half field of view) of the spot view (a cube face: 1)
			float fovScale = projected ? spot.w / sqrt(max(1.0 - spot.w * spot.w, 1e-6)) : 1.0;
			vec3 lookupDir = L;
			if (u_ShadowDebug.y > 0.5)
			{
				// r_dlightShadowBias 1: bias in shadow map texels at the
				// receiver (a 90 degree face spans 2 * distance, a spot view
				// 2 * distance / fovScale): a normal offset growing towards
				// grazing angles plus a clamped slope term covering the PCF
				// footprint (about 2 texels)
				vec3 geoNormal = normalize(s.vertexNormal);
				float texelWorld = 2.0 * sqrt(sqrLightDist) / (float(DSHADOW_MAP_SIZE) * fovScale);
				float cosTheta = clamp(dot(geoNormal, L), 0.0, 1.0);
				float slope = min(sqrt(1.0 - cosTheta * cosTheta) / max(cosTheta, 1e-3), 4.0);
				sampleVector -= geoNormal * (texelWorld * 1.5 * (1.0 - cosTheta));
				lookupDir = normalize(sampleVector);
				sampleVector -= lookupDir * (texelWorld * (1.0 + 2.0 * slope));
			}
			else
			{
				sampleVector += L * tan(acos(dot(s.vertexNormal, -L)));
			}
			// one call site each: every lightall permutation inlines them
			if (projected)
				dlightShadow = SpotShadow(u_ShadowMap2, lightOrigin - sampleVector, shadowLayer, fovScale);
			else
				dlightShadow = pcfShadow(u_ShadowMap2, lookupDir, getLightDepth(sampleVector, lightRadius), shadowLayer);
			if (dot(s.N, L) > 0.0)
				g_dlightShadowVisibility = min(g_dlightShadowVisibility, dlightShadow);
			attenuation *= dlightShadow;
		}
	#else
		float dlightShadow = 1.0;
	#endif
	// the cookie modulates the light before the BRDF (radial * cone * cookie * shadow)
	if (spot2.z > -0.5)
	{
		vec3 cookie = SpotCookie(-L, spot, spot2, length(s.position - u_ViewOrigin));
		lightColor *= cookie;
		float mode = u_LightCookieParams.w;
		if (mode > 0.5)
		{
			vec3 uvr = SpotCookieUV(-L, spot, spot2.w);
			vec3 v = mode < 1.5 ? vec3(fract(uvr.xy), 0.0) * step(0.0, uvr.z) :
				mode < 2.5 ? cookie : cookie * dlightShadow;
			g_cookieDebug = max(g_cookieDebug, v * cone);
		}
	}
	attenuation *= DynamicLightReceiverVisibility(s, L);
	#if defined(USE_LIQUID_LOCAL)
	// Only direct light that actually crosses an air/water boundary is focused.
	// Absorption and liquid colour come from the same optical profiles as the sun.
	if (liquidLocal > 0.5)
	{
		float crossedSurface;
		vec3 diagnostic;
		lightColor *= LiquidLocalLightTransmittance(s.position, lightOrigin,
			s.liquidFootprint, crossedSurface, diagnostic);
	}
	#endif

	#if defined(CHARACTER_SOURCES)
#ifdef USE_LIGHTSCENE_LOCAL
	if (spot2.y >= -1.5)
#endif // USE_LIGHTSCENE_LOCAL
	if (spot2.x < -0.5 && CharacterReceiver())
		attenuation = CharacterPointAttenuation(attenuation, lightColor);
	#endif
	float NL = clamp(dot(s.N, L), 0.0, 1.0);
	#if defined(USE_SPECULARMAP)
	vec3  H  = normalize(L + s.E);
	float LH = clamp(dot(L, H), 0.0, 1.0);
	#elif !defined(USE_CLOTH_BRDF)
	float LH = 0.0;
	if (g_DiffuseBRDF == 1)
	{
		vec3 H = normalize(L + s.E);
		LH = clamp(dot(L, H), 0.0, 1.0);
	}
	#endif
#ifdef USE_LIGHTSCENE_LOCAL
	if (spot2.y < -1.5)
	{
		int localFlags = int(-spot2.y) - 2;
		vec3 localDiffuse = (localFlags & 8) != 0 ?
			lightColor * s.diffuse * (attenuation * NL / M_PI) : vec3(0.0);
		g_energyDiffuse += localDiffuse;
#if defined(USE_SKIN_SSS)
		g_skinDiffuse += localDiffuse;
#endif
#if defined(USE_SPECULARMAP)
		if ((localFlags & 16) != 0) return localDiffuse;
		float NH = clamp(dot(s.N, H), 0.0, 1.0);
		float VH = clamp(dot(s.E, H), 0.0, 1.0);
		vec3 spec = lightColor * CalcMaterialSpecular(s.specular, s.energyCompensation, s.N, s.materialT,
			H, NH, NL, s.NE, LH, VH, s.perceptualRoughness, s.materialMask) * attenuation * NL;
		g_energySpecular += spec;
		if (int(g_MaterialModel.x + 0.5) != 0) g_materialSpecular += spec;
		return spec + localDiffuse;
#else
		return localDiffuse;
#endif
	}
#endif // USE_LIGHTSCENE_LOCAL
	#if !defined(USE_CLOTH_BRDF)
	#if defined(USE_SPECULARMAP)
	vec3 directDiffuse = s.diffuse * GgxDirectDiffuseTransmission(s.specular,
		s.perceptualRoughness, NL, s.energyCompensationEnabled,
		s.standardEnergyPartition, s.viewDiffuseTransmission,
		s.averageDiffuseTransmission);
	#else
	vec3 directDiffuse = s.diffuse;
	#endif
	#if defined(USE_GGX_SPECULAR_AA)
	vec3 reflectance = M_PI * CalcDiffuse(directDiffuse, s.NE, NL, LH, s.materialPerceptualRoughness);
	#else
	vec3 reflectance = M_PI * CalcDiffuse(directDiffuse, s.NE, NL, LH, s.perceptualRoughness);
	#endif
	#else
	vec3 reflectance = s.diffuse;
	// skin transmission below (USE_SKIN_SSS) tints with the plain albedo
	vec3 directDiffuse = s.diffuse;
	#endif
	#if defined(CHARACTER_SOURCES)
	// Same predicate as CharacterPointSH. Keep per-light specular and
	// transmission, including their view-dependent material responses.
	if (u_EmitterProbeParams.z > 2.5 && shadowLayer < 0 && spot2.x < -0.5)
		reflectance = vec3(0.0);
	#endif
	if (skipWorldDiffuse)
		reflectance = vec3(0.0);
	#if defined(USE_SSGI)
	// the diffuse lobe only (view independent), after shadows and receiver
	// visibility: the source of the screen-space GI
	g_ssgiDynamicDiffuse += lightColor * reflectance * attenuation * NL;
	#endif
	vec3 diffuseLight = lightColor * reflectance * attenuation * NL;
	g_energyDiffuse += diffuseLight;
	#if defined(USE_SKIN_SSS)
	// skin: wrapped diffuse lobe (r_skinSSS 1), kept apart for the diffusion
	vec3 lit = lightColor * reflectance * attenuation * SkinDiffuseNL(dot(s.N, L), NL) +
		SkinTransmission(s.N, s.E, L, lightColor * attenuation, directDiffuse);
	g_skinDiffuse += lit;
	  #if defined(USE_SPECULARMAP)
	float NH = clamp(dot(s.N, H), 0.0, 1.0);
	float VH = clamp(dot(s.E, H), 0.0, 1.0);
	vec3 specularLight = lightColor * CalcMaterialSpecular(s.specular, s.energyCompensation, s.N, s.materialT,
		H, NH, NL, s.NE, LH, VH, s.perceptualRoughness, s.materialMask) * attenuation * NL;
	lit += specularLight;
	g_energySpecular += specularLight;
	if (int(g_MaterialModel.x + 0.5) != 0)
		g_materialSpecular += specularLight;
	  #endif
	return lit + lightColor * attenuation * FoliageScattering(s.N, s.E, L, s.diffuse);
	#else
	#if defined(USE_SPECULARMAP)
	float NH = clamp(dot(s.N, H), 0.0, 1.0);
	float VH = clamp(dot(s.E, H), 0.0, 1.0);
	vec3 specularBrdf = CalcMaterialSpecular(s.specular, s.energyCompensation, s.N, s.materialT,
		H, NH, NL, s.NE, LH, VH, s.perceptualRoughness, s.materialMask);
	reflectance += specularBrdf;
	g_energySpecular += lightColor * specularBrdf * attenuation * NL;
	if (int(g_MaterialModel.x + 0.5) != 0)
		g_materialSpecular += lightColor * specularBrdf * attenuation * NL;
	#endif
	return lightColor * attenuation * (reflectance * NL + FoliageScattering(s.N, s.E, L, s.diffuse));
	#endif
}

#if defined(USE_LTC)
/*
LTC area lights (tr_arealights.cpp), Forward+ only. Rectangles, and lines
(sabers) as a thin rectangle turned towards the receiver. The polygon integral
[Heitz et al. 2016] with the horizon clipped sphere approximation [Hill and
Heitz 2016]; tables from tools/ltcfit (tr_ltc_data.h):
  specular = FF(M^-1 * quad) * (F0 * norm + (1 - F0) * fresnel)
  diffuse  = FF(quad) * albedo           (exact Lambert form factor)
FF = form factor (cosine weighted solid angle / pi). The light color is the
emitted radiance. Attenuation is the geometry itself; the smooth window at the
influence range only hides the Forward+ cull radius.
*/
#define LTC_LUT_SIZE  64.0
#define LTC_LUT_SCALE ((LTC_LUT_SIZE - 1.0) / LTC_LUT_SIZE)
#define LTC_LUT_BIAS  (0.5 / LTC_LUT_SIZE)

#if defined(USE_LTC_DEBUG)
vec3 g_ltcSpecular = vec3(0.0);
vec3 g_ltcDiffuse = vec3(0.0);
vec3 g_ltcMode = vec3(0.0);		// source mode tint, weighted by contribution
float g_ltcBest = 0.0;
int g_ltcBestLight = -1;		// strongest area light here (r_ltcDebug 8)
float g_ltcStaticVisibility = 1.0;
int g_ltcStaticSlot = -1;
float g_ltcSaberCubeVisibility = 1.0;
float g_ltcSaberScreenVisibility = 1.0;
float g_ltcSaberScreenConfidence = 0.0;
float g_ltcSaberFinalVisibility = 1.0;
#endif

// integral of the cosine lobe over one edge; the rational fit of
// theta / sin(theta) includes the 1 / (2 pi) of the form factor
vec3 LtcIntegrateEdgeVec(in vec3 v1, in vec3 v2)
{
	float x = dot(v1, v2);
	float y = abs(x);
	float a = 0.8543985 + (0.4965155 + 0.0145206 * y) * y;
	float b = 3.4175940 + (4.1616724 + y) * y;
	float v = a / b;
	float thetaSinTheta = (x > 0.0) ? v : 0.5 * inversesqrt(max(1.0 - x * x, 1e-7)) - v;
	return cross(v1, v2) * thetaSinTheta;
}

// form factor of the quad q0..q3 (receiver at the origin, tangent frame,
// winding: cross(q1 - q0, q3 - q0) points away from the emitting side)
// transformed by Minv, clipped by the horizon
float LtcQuadFormFactorVectors(in vec3 L0, in vec3 L1, in vec3 L2, in vec3 L3,
	in vec3 q0, in vec3 q1, in vec3 q3, in bool twoSided)
{
	vec3 F = LtcIntegrateEdgeVec(L0, L1) + LtcIntegrateEdgeVec(L1, L2) +
		LtcIntegrateEdgeVec(L2, L3) + LtcIntegrateEdgeVec(L3, L0);
	float len = length(F);
	if (len <= 1e-7)
		return 0.0;
	float z = F.z / len;
	if (dot(q0, cross(q1 - q0, q3 - q0)) < 0.0)
	{
		// the back of the emitter
		if (!twoSided)
			return 0.0;
		z = -z;
	}
	vec2 uv = vec2(z * 0.5 + 0.5, len) * LTC_LUT_SCALE + LTC_LUT_BIAS;
	return len * texture(u_LtcAmplitudeMap, uv).w;
}

float LtcQuadFormFactor(in mat3 Minv, in vec3 q0, in vec3 q1, in vec3 q2, in vec3 q3, in bool twoSided)
{
	return LtcQuadFormFactorVectors(normalize(Minv * q0), normalize(Minv * q1),
		normalize(Minv * q2), normalize(Minv * q3), q0, q1, q3, twoSided);
}

vec3 LtcTransformSpec(in vec4 m, in vec3 q)
{
	return vec3(m.x * q.x + m.z * q.z, q.y, m.y * q.x + m.w * q.z);
}

float LtcQuadFormFactorSpec(in vec4 m, in vec3 q0, in vec3 q1, in vec3 q2, in vec3 q3, in bool twoSided)
{
	return LtcQuadFormFactorVectors(normalize(LtcTransformSpec(m, q0)),
		normalize(LtcTransformSpec(m, q1)), normalize(LtcTransformSpec(m, q2)),
		normalize(LtcTransformSpec(m, q3)), q0, q1, q3, twoSided);
}

struct LtcSurfaceCache
{
	bool ready;
	vec3 T1;
	vec3 T2;
#if defined(USE_SPECULARMAP) && !defined(USE_CLOTH_BRDF)
	vec4 Minv;
	vec3 fresnel;
#endif
};

#if defined(USE_LTC_SHADOWS)
vec2 LtcRectangleShadow(in DLightSurface s, in FPlusLight light,
	in vec3 right, in vec3 up, in int dynamicCubeBase,
	in LtcSurfaceCache cache)
{
	const float gauss = 0.5773502691896258;
	vec3 emitterNormal = normalize(cross(right, up));
	float farPlane = light.radius + length(vec2(light.halfWidth, light.halfHeight));
	float diffuseVisible = 0.0, diffuseTotal = 0.0;
	float specularVisible = 0.0, specularTotal = 0.0;
	float plainVisible = 0.0;
	for (int i = 0; i < 4; ++i)
	{
		vec2 p = vec2((i & 1) != 0 ? gauss : -gauss,
			(i & 2) != 0 ? gauss : -gauss);
		vec3 samplePosition = light.origin + right * (p.x * light.halfWidth) +
			up * (p.y * light.halfHeight);
		vec3 ray = samplePosition - s.position;
		float distanceSq = max(dot(ray, ray), 1.0);
		vec3 direction = ray * inversesqrt(distanceSq);
		float incidence = abs(dot(emitterNormal, direction));
		float geometric = incidence / distanceSq;
		float wd = max(dot(s.N, direction), 0.0) * geometric;
		float ws = wd;
		#if defined(USE_SPECULARMAP) && !defined(USE_CLOTH_BRDF)
		vec3 tangentRay = vec3(dot(cache.T1, direction),
			dot(cache.T2, direction), dot(s.N, direction));
		vec3 transformed = normalize(LtcTransformSpec(cache.Minv, tangentRay));
		ws = max(transformed.z, 0.0) * geometric;
		#endif
		// Offset the receiver along its geometric normal to avoid contact acne.
		vec3 biasedRay = samplePosition -
			(s.position + normalize(s.vertexNormal) *
				max(0.5, 2.0 * sqrt(distanceSq) / 128.0));
		vec3 cubeCoord = sampleCube(normalize(biasedRay));
		int staticCube = light.shadowSlot * 4 + i;
		float depth = getLightDepth(biasedRay, farPlane);
		float visibility = texture(u_LtcShadowMap,
			vec4(cubeCoord.xy, cubeCoord.z + float(staticCube * 6), depth));
		if (dynamicCubeBase >= 0)
		{
			float dynamicVisibility = texture(u_LtcShadowMap,
				vec4(cubeCoord.xy, cubeCoord.z + float((dynamicCubeBase + i) * 6), depth));
			visibility = min(visibility, dynamicVisibility);
		}
		diffuseVisible += wd * visibility;
		diffuseTotal += wd;
		specularVisible += ws * visibility;
		specularTotal += ws;
		plainVisible += visibility;
	}
	float fallback = plainVisible * 0.25;
	return vec2(diffuseTotal > 1e-8 ? diffuseVisible / diffuseTotal : fallback,
		specularTotal > 1e-8 ? specularVisible / specularTotal : fallback);
}
#if defined(USE_DSHADOWS)
vec2 LtcSaberReferenceShadow(in DLightSurface s, in FPlusLight light,
	in vec3 bladeAxis, in int extraCubeBase, in float midpointFar,
	in LtcSurfaceCache cache)
{
	const float node = 0.7745966692414834;
	float diffuseVisible = 0.0, diffuseTotal = 0.0;
	float specularVisible = 0.0, specularTotal = 0.0;
	for (int i = 0; i < 3; ++i)
	{
		float t = i == 0 ? -node : (i == 2 ? node : 0.0);
		float quadrature = i == 1 ? 8.0 / 9.0 : 5.0 / 9.0;
		vec3 samplePosition = light.origin + bladeAxis *
			(t * light.halfWidth);
		vec3 ray = samplePosition - s.position;
		float distanceSq = max(dot(ray, ray), 1.0);
		vec3 direction = ray * inversesqrt(distanceSq);
		float wd = quadrature * max(dot(s.N, direction), 0.0) / distanceSq;
		float ws = wd;
		#if defined(USE_SPECULARMAP) && !defined(USE_CLOTH_BRDF)
		vec3 tangentRay = vec3(dot(cache.T1, direction),
			dot(cache.T2, direction), dot(s.N, direction));
		vec3 transformed = normalize(LtcTransformSpec(cache.Minv, tangentRay));
		ws = quadrature * max(transformed.z, 0.0) / distanceSq;
		#endif
		vec3 biasedRay = samplePosition -
			(s.position + normalize(s.vertexNormal) *
				max(0.5, 2.0 * sqrt(distanceSq) / 128.0));
		float visibility;
		if (i == 1)
			visibility = pcfShadow(u_ShadowMap2, normalize(biasedRay),
				getLightDepth(biasedRay, midpointFar), light.shadowSlot);
		else
		{
			vec3 coord = sampleCube(normalize(biasedRay));
			int cube = extraCubeBase + (i == 0 ? 0 : 1);
			visibility = texture(u_LtcShadowMap, vec4(coord.xy,
				coord.z + float(cube * 6),
				getLightDepth(biasedRay, midpointFar + light.halfWidth)));
		}
		diffuseVisible += wd * visibility;
		diffuseTotal += wd;
		specularVisible += ws * visibility;
		specularTotal += ws;
	}
	return vec2(diffuseVisible / max(diffuseTotal, 1e-8),
		specularVisible / max(specularTotal, 1e-8));
}
#endif
#endif

#if defined(USE_SPECULARMAP) && !defined(USE_CLOTH_BRDF)
// r_ltcSpecCutoff: estimate of a rectangle's highlight before the LTC integral
// (emitter solid angle x GGX at the point of its bounding cone nearest to the
// reflection ray). 0 below the cutoff, 1 above twice the cutoff.
float LtcSpecularReach(in DLightSurface s, in FPlusLight light, float window,
	float closestSq, float cutoff)
{
	vec3 c = light.origin - s.position;
	float distSq = max(dot(c, c), 1.0);
	float sinA = min((light.halfWidth + light.halfHeight) * inversesqrt(distSq), 1.0);
	float cosA = sqrt(1.0 - sinA * sinA);
	float cosT = dot(reflect(-s.E, s.N), c) * inversesqrt(distSq);
	float cosD = cosT >= cosA ? 1.0 :
		cosT * cosA + sqrt(max(1.0 - cosT * cosT, 0.0)) * sinA;
	float alpha = max(s.perceptualRoughness * s.perceptualRoughness, 0.01);
	float a2 = alpha * alpha;
	float t = 0.5 * (1.0 + cosD) * (a2 - 1.0) + 1.0;
	float D = a2 / (M_PI * t * t);
	float solidAngle = min(4.0 * light.halfWidth * light.halfHeight / max(closestSq, 1.0), 2.0 * M_PI);
	float grazing = 1.0 - clamp(s.NE, 0.0, 1.0);
	vec3 F = mix(s.specular, vec3(1.0), grazing * grazing * grazing * grazing * grazing);
	float peak = min(solidAngle * D / (4.0 * max(s.NE, 0.1)), 1.0) * window *
		dot(light.color * F, vec3(0.2126, 0.7152, 0.0722));
	return smoothstep(cutoff, 2.0 * cutoff, peak);
}
#endif

vec3 EvaluateAreaLight(in DLightSurface s, in FPlusLight light, in int lightIndex,
	inout LtcSurfaceCache cache)
{
#ifdef USE_LIGHTSCENE_LOCAL
	if ((light.flags & 256) != 0) return vec3(0.0); // LS_FOG_ONLY
#if defined(USE_LIGHT_VECTOR)
	if ((light.flags & 1024) != 0) return vec3(0.0); // LS_WORLD_ONLY
#endif
	// Every point of the emitter lies below the receiver tangent plane.
	// Reject before the extra buffer fetches, POM ray and LTC transform.
	if ((light.flags & 2048) != 0 &&
		dot(s.N, s.position - light.origin) >= light.halfWidth + light.halfHeight)
		return vec3(0.0);
#endif // USE_LIGHTSCENE_LOCAL
#if defined(USE_EMITTER_PROBES)
	#if defined(CHARACTER_SOURCES)
	if (CharacterReceiver())
	{
		if (!CharacterSource(2))
			return vec3(0.0);
		// Static lamps are specular-only on a baked world. Characters have
		// no baked direct term. Suppress only the diffuse we actually sampled.
		bool projected = u_EmitterProbeParams.z > 1.5 && (light.flags & AREALIGHT_PROBE_DIFFUSE) != 0 &&
			(light.type == FPLUS_TYPE_LINE ? u_ShadowDebug.w == 0.0 : light.shadowSlot < 0);
#ifdef USE_LIGHTSCENE_LOCAL
		if ((light.flags & 2048) == 0) // LS_LOCAL never replaces grid diffuse
#endif // USE_LIGHTSCENE_LOCAL
		light.flags &= ~AREALIGHT_SPECULAR_ONLY;
		if (projected)
			light.flags |= AREALIGHT_SPECULAR_ONLY;
	}
	else
	#endif
	if (u_EmitterProbeParams.z > 0.5 && (light.flags & AREALIGHT_PROBE_DIFFUSE) != 0)
		light.flags |= AREALIGHT_SPECULAR_ONLY;
#endif
#if !defined(USE_SPECULARMAP)
	if ((light.flags & AREALIGHT_SPECULAR_ONLY) != 0)
		return vec3(0.0);
#elif !defined(USE_CLOTH_BRDF)
	float specCutoff = 0.0; // > 0: skip highlights too faint to see
	if ((light.flags & AREALIGHT_SPECULAR_ONLY) != 0 && int(g_MaterialModel.x + 0.5) != 1)
		specCutoff = u_FPlusLtc.x;
#endif
	vec3 toReceiver = s.position - light.origin;
	// The bounding sphere is conservative for either emitter orientation.
	float reach = light.radius + light.halfWidth + light.halfHeight;
	if (dot(toReceiver, toReceiver) >= reach * reach)
		return vec3(0.0);
	int base = u_FPlusGrid.y + lightIndex * FPLUS_LIGHT_TEXELS;
	vec4 rightData = texelFetch(u_FPlusLights, base + 3);
	if (dot(toReceiver, toReceiver) >= rightData.w * rightData.w)
		return vec3(0.0);
	vec3 right = rightData.xyz;
	vec3 up = texelFetch(u_FPlusLights, base + 4).xyz;
	bool twoSided = (light.flags & AREALIGHT_TWO_SIDED) != 0;

	if (light.type == FPLUS_TYPE_LINE)
	{
		// the blade seen from the receiver: a ribbon one tube diameter wide,
		// facing it (same projected area as the tube)
		vec3 n = toReceiver - right * dot(toReceiver, right);
		float l2 = dot(n, n);
		// The stored up axis defines a stable orientation on the blade axis.
		up = cross(l2 > 1e-6 ? n * inversesqrt(l2) : cross(right, up), right);
		twoSided = true;
	}
	else if (!twoSided && dot(toReceiver, cross(right, up)) <= 0.0)
		return vec3(0.0);

	// influence window from the closest point of the emitter
	vec3 closest = light.origin +
		right * clamp(dot(toReceiver, right), -light.halfWidth, light.halfWidth) +
		up * clamp(dot(toReceiver, up), -light.halfHeight, light.halfHeight);
	float d2 = dot(s.position - closest, s.position - closest) /
		max(light.radius * light.radius, 1.0);
	float window = clamp(1.0 - d2 * d2, 0.0, 1.0);
	window *= window;
	if (window <= 0.0)
		return vec3(0.0);

#if defined(USE_SPECULARMAP) && !defined(USE_CLOTH_BRDF)
	if (specCutoff > 0.0)
	{
		window *= LtcSpecularReach(s, light, window, d2 * light.radius * light.radius, specCutoff);
		if (window <= 0.0)
			return vec3(0.0);
	}
#endif

	// POM self shadow: towards the centre (one ray, not one per corner)
	window *= DynamicLightReceiverVisibility(s, normalize(light.origin - s.position));
	if (window <= 0.0)
		return vec3(0.0);

#if defined(USE_DSHADOWS)
	// A saber owns a point-shadow cube at its centre. One visibility sample
	// approximates the blade's occlusion without adding a visible point light.
	if (light.type == FPLUS_TYPE_LINE && light.shadowSlot >= 0 &&
		u_ShadowDebug.w != 0.0 &&
		(u_ShadowDebug.w != 3.0 || texelFetch(u_FPlusLights, base + 4).w < 0.0))
	{
		vec3 sampleVector = light.origin - s.position;
		float shadowRadius = rightData.w;
		if (u_ShadowDebug.y > 0.5)
		{
			float texelWorld = 2.0 * length(sampleVector) / float(DSHADOW_MAP_SIZE);
			sampleVector -= normalize(s.vertexNormal) * texelWorld;
			sampleVector -= normalize(sampleVector) * (2.0 * texelWorld);
		}
		float shadowDepth = getLightDepth(sampleVector, shadowRadius);
		float visibility = u_ShadowDebug.w < 0.0 ?
			pcfShadow(u_ShadowMap2, normalize(sampleVector), shadowDepth, light.shadowSlot) :
			SaberAnisotropicShadow(u_ShadowMap2, sampleVector, shadowDepth,
				light.shadowSlot, right, light.halfWidth, light.halfHeight);
		#if defined(USE_LTC_DEBUG)
		g_ltcSaberCubeVisibility = min(g_ltcSaberCubeVisibility, visibility);
		#endif
		#if defined(USE_LTC_SABER_SCREEN)
		if (u_ShadowDebug.w == 2.0 && u_LtcScreenParams.x > 0.5)
		{
			int channel = int(texelFetch(u_FPlusLights, base + 4).w);
			if (channel >= 0 && channel < 2)
			{
				vec4 screen = texelFetch(u_LtcSaberScreenMap,
					ivec2(gl_FragCoord.xy), 0);
				vec2 value = channel == 0 ? screen.xy : screen.zw;
				#if defined(USE_LTC_DEBUG)
				g_ltcSaberScreenVisibility = min(g_ltcSaberScreenVisibility, value.x);
				g_ltcSaberScreenConfidence = max(g_ltcSaberScreenConfidence, value.y);
				#endif
				visibility = mix(visibility, value.x, clamp(value.y, 0.0, 1.0));
			}
		}
		#endif
		#if defined(USE_LTC_DEBUG)
		g_ltcSaberFinalVisibility = min(g_ltcSaberFinalVisibility, visibility);
		#endif
		g_dlightShadowVisibility = min(g_dlightShadowVisibility, visibility);
		window *= visibility;
		if (window <= 0.0)
			return vec3(0.0);
	}
#endif

	// Receiver state is shared by all area lights in this fragment.
	vec3 N = s.N;
	if (!cache.ready)
	{
		float signedNE = dot(N, s.E);
		vec3 T1 = s.E - N * signedNE;
		if (dot(T1, T1) < 1e-8)
			T1 = abs(N.z) < 0.999 ? cross(N, vec3(0.0, 0.0, 1.0)) : vec3(1.0, 0.0, 0.0);
		T1 = normalize(T1);
		cache.T1 = T1;
		cache.T2 = cross(N, T1);
#if defined(USE_SPECULARMAP) && !defined(USE_CLOTH_BRDF)
		// tools/ltcfit stores u = sqrt(alpha) = perceptual roughness.
		vec2 uv = vec2(clamp(s.perceptualRoughness, 0.0, 1.0),
			sqrt(1.0 - clamp(s.NE, 0.0, 1.0)));
		uv = uv * LTC_LUT_SCALE + LTC_LUT_BIAS;
		vec4 t1 = texture(u_LtcMatrixMap, uv);
		vec4 t2 = texture(u_LtcAmplitudeMap, uv);
		cache.Minv = t1;
		cache.fresnel = (s.specular * t2.x + (1.0 - s.specular) * t2.y *
			clamp(50.0 * s.specular.g, 0.0, 1.0)) * s.energyCompensation;
#endif
		cache.ready = true;
	}

	vec3 R = right * light.halfWidth;
	vec3 U = up * light.halfHeight;
	vec3 c = light.origin - s.position;
	vec3 ct = vec3(dot(cache.T1, c), dot(cache.T2, c), dot(N, c));
	vec3 rt = vec3(dot(cache.T1, R), dot(cache.T2, R), dot(N, R));
	vec3 ut = vec3(dot(cache.T1, U), dot(cache.T2, U), dot(N, U));
	vec3 q0 = ct - rt - ut;
	vec3 q1 = ct - rt + ut;
	vec3 q2 = ct + rt + ut;
	vec3 q3 = ct + rt - ut;

	vec3 radiance = light.color * window;
	vec3 diffuseOut = vec3(0.0);
	vec3 specularOut = vec3(0.0);
	float formFactor = 0.0;

	// static stock lamps: the lightmap already has their diffuse light
	#if defined(USE_CLOTH_BRDF)
	formFactor = LtcQuadFormFactor(mat3(1.0), q0, q1, q2, q3, twoSided);
	#endif
	if ((light.flags & AREALIGHT_SPECULAR_ONLY) == 0)
	{
		#if !defined(USE_CLOTH_BRDF)
		formFactor = LtcQuadFormFactor(mat3(1.0), q0, q1, q2, q3, twoSided);
		#endif
		vec3 areaDiffuse = s.diffuse;
		#if defined(USE_SPECULARMAP) && !defined(USE_CLOTH_BRDF)
		// The cosine form factor is already integrated over the emitter. Use
		// its closest representative direction only for the interface share;
		// this avoids pretending the view direction describes incoming energy.
		vec3 areaL = normalize(closest - s.position);
		float areaNL = clamp(dot(N, areaL), 0.0, 1.0);
		areaDiffuse *= GgxDirectDiffuseTransmission(s.specular,
			s.perceptualRoughness, areaNL, s.energyCompensationEnabled,
			s.standardEnergyPartition, s.viewDiffuseTransmission,
			s.averageDiffuseTransmission);
		#endif
		diffuseOut = radiance * areaDiffuse * formFactor;
	}

	#if defined(USE_SPECULARMAP)
	#if !defined(USE_CLOTH_BRDF)
	if (int(g_MaterialModel.x + 0.5) == 1 && s.materialMask > 0.0)
	{
		// The isotropic LTC table cannot represent an elongated lobe.  For
		// hair use the closest point of the rectangle/saber as a stable
		// representative direction and retain the exact diffuse form factor.
		vec3 L = normalize(closest - s.position);
		vec3 H = normalize(L + s.E);
		float NL = clamp(dot(N, L), 0.0, 1.0);
		float NH = clamp(dot(N, H), 0.0, 1.0);
		float LH = clamp(dot(L, H), 0.0, 1.0);
		float VH = clamp(dot(s.E, H), 0.0, 1.0);
		specularOut = radiance * M_PI * formFactor * CalcMaterialSpecular(
			s.specular, s.energyCompensation, N, s.materialT, H, NH, NL, s.NE, LH, VH,
			s.perceptualRoughness, s.materialMask);
	}
	else
	{
		float specFF = LtcQuadFormFactorSpec(cache.Minv, q0, q1, q2, q3, twoSided);
		specularOut = radiance * specFF * cache.fresnel;
		#if defined(MODEL_SPECULAR_FIT) && defined(USE_CUBEMAP)
		// The prefiltered cubemap was rendered with the static lamps in it. A
		// rough lobe gets them from there, here they would count twice and
		// without shadows. Smooth surfaces keep the sharp lamp shape.
		if ((light.flags & AREALIGHT_DYNAMIC) == 0 && u_EnableTextures.w > 0.0)
			specularOut *= 1.0 - smoothstep(0.35, 0.6, s.perceptualRoughness);
		#endif
	}
	#else
	// cloth (Charlie) lobe: wide, a representative point is enough
	vec3 L = normalize(closest - s.position);
	vec3 H = normalize(L + s.E);
	float NL = clamp(dot(N, L), 0.0, 1.0);
	specularOut = radiance * M_PI * formFactor * CalcSpecular(s.specular, vec3(1.0),
		clamp(dot(N, H), 0.0, 1.0), NL, s.NE, clamp(dot(L, H), 0.0, 1.0),
		clamp(dot(s.E, H), 0.0, 1.0), s.perceptualRoughness);
	#endif
	#endif
	#if defined(USE_LTC_SHADOWS)
	if (light.type == FPLUS_TYPE_RECT && light.shadowSlot >= 0)
	{
		int dynamicCubeBase = int(texelFetch(u_FPlusLights, base + 4).w);
		vec2 visibility = LtcRectangleShadow(s, light, right, up,
			dynamicCubeBase, cache);
		diffuseOut *= visibility.x;
		specularOut *= visibility.y;
		#if defined(USE_LTC_DEBUG)
		g_ltcStaticVisibility = min(g_ltcStaticVisibility,
			0.5 * (visibility.x + visibility.y));
		g_ltcStaticSlot = light.shadowSlot;
		#endif
	}
	#if defined(USE_DSHADOWS)
	if (light.type == FPLUS_TYPE_LINE && light.shadowSlot >= 0 &&
		u_ShadowDebug.w == 3.0)
	{
		int extraCubeBase = int(texelFetch(u_FPlusLights, base + 4).w);
		if (extraCubeBase >= 0)
		{
			vec2 visibility = LtcSaberReferenceShadow(s, light, right,
				extraCubeBase, rightData.w, cache);
			diffuseOut *= visibility.x;
			specularOut *= visibility.y;
			#if defined(USE_LTC_DEBUG)
			g_ltcSaberFinalVisibility = min(g_ltcSaberFinalVisibility,
				0.5 * (visibility.x + visibility.y));
			#endif
		}
	}
	#endif
	#endif
#ifdef USE_LIGHTSCENE_LOCAL
	if ((light.flags & 8192) != 0) specularOut = vec3(0.0);
#endif // USE_LIGHTSCENE_LOCAL
	#if defined(USE_SPECULARMAP)
	if (int(g_MaterialModel.x + 0.5) != 0)
		g_materialSpecular += specularOut;
	#endif
	#if defined(USE_SKIN_SSS)
	g_skinDiffuse += diffuseOut;
	#endif
	#if defined(USE_SSGI)
	// View independent diffuse is the screen-space GI source.
	g_ssgiDynamicDiffuse += diffuseOut;
	#endif
	g_energyDiffuse += diffuseOut;
	g_energySpecular += specularOut;

	#if defined(USE_LTC_DEBUG)
	g_ltcSpecular += specularOut;
	g_ltcDiffuse += diffuseOut;
	vec3 tint = light.type == FPLUS_TYPE_LINE ? vec3(0.1, 1.0, 0.2) :
		(light.flags & AREALIGHT_DYNAMIC) != 0 ? vec3(1.0, 0.5, 0.05) :
		(light.flags & AREALIGHT_SPECULAR_ONLY) != 0 ? vec3(0.1, 0.35, 1.0) : vec3(0.1, 0.9, 1.0);
	float strength = dot(specularOut + diffuseOut, vec3(0.2126, 0.7152, 0.0722));
	g_ltcMode += tint * strength;
	if (strength > g_ltcBest)
	{
		g_ltcBest = strength;
		g_ltcBestLight = lightIndex;
	}
	#endif
	return diffuseOut + specularOut;
}
#endif

bool FxGridReceiver()
{
#if defined(USE_LIGHT_VECTOR) && !defined(USE_MD3_INSTANCING)
	return u_FxGridSH[0].w > 0.5;
#else
	return false;
#endif
}

bool FxGridOwnsDiffuse(int slot)
{
#if defined(USE_LIGHT_VECTOR) && !defined(USE_MD3_INSTANCING)
	if (slot == 0 || !FxGridReceiver()) return false;
	if (slot < 0) return u_FxGridSH[3].w > 0.5;
	uint owners = uint(u_FxGridSH[1].w) | (uint(u_FxGridSH[2].w) << 16u);
	return (owners & (1u << uint(slot - 1))) != 0u;
#else
	return false;
#endif
}

vec3 StationaryFxIrradiance(vec3 N)
{
#if defined(USE_LIGHT_VECTOR) && !defined(USE_MD3_INSTANCING)
	vec3 value = .282094792 * u_FxGridSH[0].rgb;
	value += .488602512 * (-N.y*u_FxGridSH[1].rgb + N.z*u_FxGridSH[2].rgb - N.x*u_FxGridSH[3].rgb);
	value += 1.092548431 * (N.x*N.y*u_FxGridSH[4].rgb - N.y*N.z*u_FxGridSH[5].rgb -
		N.x*N.z*u_FxGridSH[7].rgb);
	value += .315391565 * (3.0*N.z*N.z-1.0) * u_FxGridSH[6].rgb;
	value += .546274215 * (N.x*N.x-N.y*N.y) * u_FxGridSH[8].rgb;
	return max(value, vec3(0.0));
#else
	return vec3(0.0);
#endif
}

vec3 CalcDynamicLightContribution(
	#if defined(USE_GGX_SPECULAR_AA)
	in float materialPerceptualRoughness,
	#endif
	in float perceptualRoughness,
	in vec3 N,
	in vec3 E,
	in vec3 viewOrigin,
	in vec3 viewDir,
	in float NE,
	in vec3 diffuse,
	in vec3 specular,
	in vec3 energyCompensation,
	in float standardEnergyPartition,
	in vec3 viewDiffuseTransmission,
	in vec3 averageDiffuseTransmission,
	in vec3 materialT,
	in float materialMask,
	in vec3 vertexNormal)
{
#if defined(USE_NO_LOCAL_LIGHTS)
    // Selected only for the exact draw inputs which upload u_LightMask = 0.
    // Removing the inactive loop also removes its register pressure.
    return vec3(0.0);
#else
	vec3 outColor = vec3(0.0);

	DLightSurface s;
	s.position = viewOrigin - viewDir;
	s.N = N;
	s.E = E;
	s.NE = NE;
	s.diffuse = diffuse;
	s.specular = specular;
	s.energyCompensation = energyCompensation;
	s.energyCompensationEnabled = g_PBRMaterial.z;
	s.standardEnergyPartition = standardEnergyPartition;
	s.viewDiffuseTransmission = viewDiffuseTransmission;
	s.averageDiffuseTransmission = averageDiffuseTransmission;
	#if defined(USE_GGX_SPECULAR_AA)
	s.materialPerceptualRoughness = materialPerceptualRoughness;
	#endif
	s.perceptualRoughness = perceptualRoughness;
	s.materialT = materialT;
	s.materialMask = materialMask;
	s.vertexNormal = vertexNormal;
#if defined(USE_LIQUID_LOCAL)
	s.liquidFootprint = length(fwidth(s.position));
	s.liquidClass = u_LiquidSurface.x > 0.5 ? LiquidPointClass(s.position) : -1;
	int liquidLights = 0;
	int liquidLightLimit = int(u_LiquidCausticLights.y + 0.5);
#endif
#if defined(USE_LTC)
	LtcSurfaceCache ltcCache;
	ltcCache.ready = false;
#endif

	if (u_LightMask == 0)
		return outColor;

	// one loop and one EvaluateDynamicLight call site for both paths: every
	// lightall permutation inlines it, a second copy doubled the compile time
	bool fplus = FPlusEnabled();
	ivec2 list = fplus ? FPlusClusterLights(s.position) : ivec2(0, min(u_NumLights, MAX_DLIGHTS));
#if defined(USE_PARALLAXMAP)
	float pomCut = PomLocalLightCut(s.position, fplus, list);
#endif
	for (int k = 0; k < list.y; k++)
	{
		vec3 lightOrigin, lightColor;
		float lightRadius;
		float sourceRadius;
		int shadowLayer;
		int rtChannel = -1;
		vec4 spot;
		vec4 spot2;
		int fxGridSlot;
		bool skipWorldDiffuse;
#if defined(USE_LIGHTALL_DEBUG)
		bool fillLight;
#endif
		if (fplus)
		{
			int lightIndex = FPlusLightIndex(list.x + k);
			vec4 head0, head1;
			FPlusFetchLightHead(lightIndex, head0, head1);
			// out of range: skip the remaining texels, the shadow and the BRDF
			if (FPlusPointLightMisses(head0, head1, s.position))
				continue;
			FPlusLight light = FPlusUnpackLight(lightIndex, head0, head1);
			if (FPlusDebugSkipLight(light, lightIndex))
				continue;
			if (light.type != 0.0)
			{
				// area light (r_ltcAreaLights): only in the USE_LTC programs.
				// r_ltcAreaLightsCompare 1: no map area lights left of the split line
				if (R_CompareOriginal(RC_LTC) && (light.flags & AREALIGHT_DYNAMIC) == 0)
					continue;
#if defined(USE_LTC)
#if defined(USE_PARALLAXMAP)
				g_pomLightWeight = pomCut < 0.0 ? 0.0 :
					pomCut == 0.0 ? 1.0 : smoothstep(pomCut, pomCut * 1.5,
						PomAreaLightImportance(s.position, light));
#endif
				outColor += EvaluateAreaLight(s, light, lightIndex, ltcCache);
#endif
				continue;
			}
			lightOrigin = light.origin;
			lightColor = light.color;
			lightRadius = light.radius;
			fxGridSlot = light.fxGridSlot;
			skipWorldDiffuse = light.skipWorldDiffuse;
#if defined(USE_LIGHTALL_DEBUG)
			fillLight = light.fillLight;
#endif
			sourceRadius = light.sourceRadius;
			shadowLayer = light.shadowSlot;
			rtChannel = light.rtChannel;
			spot = FPlusSpot(light, lightIndex, spot2);
		}
		else
		{
			if ( ( u_LightMask & ( 1 << k ) ) == 0 )
				continue;
			lightOrigin = u_Lights[k].origin.xyz;
			lightColor = u_Lights[k].color;
			lightRadius = u_Lights[k].radius;
			fxGridSlot = int(u_Lights[k].physical.w);
			skipWorldDiffuse = u_Lights[k].physical.z > 0.5;
#if defined(USE_LIGHTALL_DEBUG)
			fillLight = u_Lights[k].physical.z < -0.5 || u_Lights[k].physical.z > 1.5;
#endif
			sourceRadius = u_Lights[k].physical.x;
			spot = u_Lights[k].spot;
			spot2 = u_Lights[k].spot2;
			// the loop index is the cube; spot lights without shadow: none
			shadowLayer = u_Lights[k].spot2.y < -0.5 ? -1 : k;
			rtChannel = int(u_Lights[k].physical.y + 0.5) - 1;
		}
		if (SpotDebugSkipLight(spot2.x))
			continue;
#if defined(USE_PARALLAXMAP)
		g_pomLightWeight = PomLocalLightWeight(pomCut, lightOrigin - s.position,
			lightColor, lightRadius, sourceRadius);
#endif
		float liquidLocal = 0.0;
#if defined(USE_LIQUID_LOCAL)
		// The Forward+ list is already importance ordered. Bound the expensive
		// liquid clipping/Jacobian work independently of the normal light count.
		if (s.liquidClass >= 0 && liquidLights < liquidLightLimit &&
			lightOrigin.z > s.position.z + 1.0)
		{
			liquidLocal = 1.0;
			liquidLights++;
		}
#endif
#if defined(USE_LIGHTALL_DEBUG)
		vec3 diffuseBefore = g_energyDiffuse;
#endif
		outColor += EvaluateDynamicLight(s, lightOrigin, lightColor, lightRadius, sourceRadius,
			shadowLayer, rtChannel, spot, spot2, liquidLocal, (skipWorldDiffuse && u_FXVolumetricBase < -1.5) ||
			FxGridOwnsDiffuse(fxGridSlot));
#if defined(USE_LIGHTALL_DEBUG)
		if (fillLight && g_PBRMaterial.w >= 7.0 && g_PBRMaterial.w <= 8.0)
			g_modelFillDiffuse += g_energyDiffuse - diffuseBefore;
#endif
	}
	return outColor;
#endif
}
#else
vec3 EvaluateDynamicLightSimple(
	in vec3 position,
	in vec3 N,
	in vec3 lightOrigin,
	in vec3 lightColor,
	in float lightRadius,
	in float sourceRadius,
	in int shadowLayer,
	in vec4 spot,
	in vec4 spot2,
	in float liquidLocal,
	in float liquidFootprint)
{
#ifdef USE_LIGHTSCENE_LOCAL
	if (spot2.y < -1.5)
	{
		int flags = int(-spot2.y) - 2;
		if ((flags & 8) == 0) return vec3(0.0);
#if defined(USE_LIGHT_VECTOR)
		if ((flags & 4) != 0) return vec3(0.0);
#endif
	}
#endif // USE_LIGHTSCENE_LOCAL
	vec3 L = lightOrigin - position;
	float sqrLightDist = dot(L, L);
	float attenuation = CalcPointLightAttenuation(lightRadius, sqrLightDist, sourceRadius);
	L /= sqrt(sqrLightDist);
	attenuation *= SpotConeAttenuation(L, spot, spot2.x);
#ifdef USE_LIGHTSCENE_LOCAL
	if (spot2.y < -1.5)
		attenuation = LocalPointAttenuation(L, spot, spot2, sqrLightDist, lightRadius, sourceRadius) / M_PI;
#endif // USE_LIGHTSCENE_LOCAL
	#if defined(USE_SMOKE_SHADOWS)
	if (attenuation > 0.0 && shadowLayer >= 0 && spot2.y > 0.5 && shadowLayer + 1 == u_SmokeShadowSlot)
		attenuation *= SmokeShadow(position, shadowLayer);
	#endif
	vec3 cookie = SpotCookie(-L, spot, spot2, length(position - u_ViewOrigin));
	#if defined(USE_LIQUID_LOCAL)
	if (liquidLocal > 0.5)
	{
		float crossedSurface;
		vec3 diagnostic;
		lightColor *= LiquidLocalLightTransmittance(position, lightOrigin,
			liquidFootprint, crossedSurface, diagnostic);
	}
	#endif
	float NL = clamp(dot(N, L), 0.0, 1.0);
	#if defined(CHARACTER_SOURCES)
	if (CharacterReceiver() && !CharacterSource(4))
		return vec3(0.0);
#ifdef USE_LIGHTSCENE_LOCAL
	if (spot2.y >= -1.5)
#endif // USE_LIGHTSCENE_LOCAL
	if (spot2.x < -0.5 && CharacterReceiver())
		attenuation = CharacterPointAttenuation(attenuation, lightColor);
	#endif
	return lightColor * cookie * attenuation * NL;
}

vec3 CalcDynamicLightContribution(
	in vec3 position,
	in vec3 N )
{
#if defined(USE_NO_LOCAL_LIGHTS)
    // Selected only for the exact draw inputs which upload u_LightMask = 0.
    // Removing the inactive loop also removes its register pressure.
    return vec3(0.0);
#else
	vec3 outLight = vec3(0.0);
	if (u_LightMask == 0)
		return outLight;

	bool fplus = FPlusEnabled();
	ivec2 list = fplus ? FPlusClusterLights(position) : ivec2(0, min(u_NumLights, MAX_DLIGHTS));
#if defined(USE_LIQUID_LOCAL)
	float liquidFootprint = length(fwidth(position));
	int liquidClass = u_LiquidSurface.x > 0.5 ? LiquidPointClass(position) : -1;
	int liquidLights = 0;
	int liquidLightLimit = int(u_LiquidCausticLights.y + 0.5);
#else
	float liquidFootprint = 0.0;
#endif
	for (int k = 0; k < list.y; k++)
	{
		vec3 lightOrigin, lightColor;
		float lightRadius;
		float sourceRadius;
		int shadowLayer;
		vec4 spot;
		vec4 spot2;
		bool skipWorldDiffuse;
		if (fplus)
		{
			int lightIndex = FPlusLightIndex(list.x + k);
			vec4 head0, head1;
			FPlusFetchLightHead(lightIndex, head0, head1);
			if (head1.w != 0.0 || FPlusPointLightMisses(head0, head1, position))
				continue;
			FPlusLight light = FPlusUnpackLight(lightIndex, head0, head1);
			if (FPlusDebugSkipLight(light, lightIndex))
				continue;
			lightOrigin = light.origin;
			lightColor = light.color;
			lightRadius = light.radius;
			skipWorldDiffuse = light.skipWorldDiffuse;
			sourceRadius = light.sourceRadius;
			shadowLayer = light.shadowSlot;
			spot = FPlusSpot(light, lightIndex, spot2);
		}
		else
		{
			if ( ( u_LightMask & ( 1 << k ) ) == 0 )
				continue;
			lightOrigin = u_Lights[k].origin.xyz;
			lightColor = u_Lights[k].color;
			lightRadius = u_Lights[k].radius;
			skipWorldDiffuse = u_Lights[k].physical.z > 0.5;
			sourceRadius = u_Lights[k].physical.x;
			spot = u_Lights[k].spot;
			spot2 = u_Lights[k].spot2;
			shadowLayer = spot2.y < -0.5 ? -1 : k;
		}
		if (SpotDebugSkipLight(spot2.x))
			continue;
		float liquidLocal = 0.0;
#if defined(USE_LIQUID_LOCAL)
		if (liquidClass >= 0 && liquidLights < liquidLightLimit &&
			lightOrigin.z > position.z + 1.0)
		{
			liquidLocal = 1.0;
			liquidLights++;
		}
#endif
		if (skipWorldDiffuse && u_FXVolumetricBase < -1.5) continue;
		outLight += EvaluateDynamicLightSimple(position, N, lightOrigin, lightColor,
			lightRadius, sourceRadius, shadowLayer, spot, spot2, liquidLocal, liquidFootprint);
	}
	return outLight;
#endif
}
#endif

// r_forwardPlusDebug views that replace the lit color (1-5, 8); 6, 7 and 9
// show the filtered dynamic light alone. False = not a debug view here.
vec3 FPlusHashColor(in int n)
{
	return fract(sin(vec3(float(n)) * vec3(12.9898, 78.233, 37.719)) * 43758.5453) * 0.8 + 0.2;
}

bool FPlusDebugColor(in vec3 position, in vec3 litColor, in vec3 dynamicLight, out vec3 color)
{
	color = litColor;
#if !defined(USE_FPLUS_DEBUG)
	return false;
#else
	int mode = int(u_FPlusDebug.x);
	if (!FPlusEnabled() || mode <= 0)
		return false;

	if (mode == 6 || mode == 7 || mode == 9)
	{
		color = dynamicLight;
		return true;
	}

	ivec2 list = FPlusClusterLights(position);
	float maxLights = max(u_FPlusDebug.z, 1.0);
	if (mode == 1)
	{
		vec2 p = mod(gl_FragCoord.xy - u_FPlusParams2.xy, u_FPlusParams.x);
		bool edge = p.x < 1.0 || p.y < 1.0;
		color = edge ? vec3(1.0, 0.85, 0.1) : litColor;
	}
	else if (mode == 2)
		color = FPlusHashColor(FPlusSlice(position) + 7) * (0.35 + 0.65 * clamp(dot(litColor, vec3(0.333)), 0.0, 1.0));
	else if (mode == 3)
		color = FPlusHashColor(FPlusCluster(position));
	else if (mode == 4)
	{
		// black = none, blue -> green -> red = up to the per cluster limit
		float t = float(list.y) / maxLights;
		color = list.y == 0 ? vec3(0.02) :
			(t < 0.5 ? mix(vec3(0.0, 0.1, 1.0), vec3(0.0, 1.0, 0.1), t * 2.0) :
				mix(vec3(0.0, 1.0, 0.1), vec3(1.0, 0.05, 0.0), t * 2.0 - 1.0));
	}
	else if (mode == 5)
		color = float(list.y) >= maxLights ? vec3(1.0, 0.0, 0.0) : litColor * 0.25;
	else if (mode == 8)
	{
		// lights whose sphere contains the point, tinted by index, brighter at the centre
		vec3 sum = vec3(0.0);
		for (int k = 0; k < list.y; k++)
		{
			int lightIndex = FPlusLightIndex(list.x + k);
			FPlusLight light = FPlusFetchLight(lightIndex);
			float d = length(light.origin - position) / max(light.radius, 1.0);
			if (d < 1.0)
				sum += FPlusHashColor(lightIndex) * (0.25 + 0.75 * (1.0 - d)) * 0.5;
		}
		color = litColor * 0.15 + sum;
	}
	return true;
#endif
}

#if defined(USE_LTC_DEBUG) && defined(PER_PIXEL_LIGHTING)
// r_ltcDebug (tr_arealights.cpp): 1 specular, 2 diffuse, 3 source mode,
// 4 area lights per cluster, 5 influence bounds, 8 strongest light id.
// 6 / 7 (outlines / normals) are polygons drawn on the lit image.
bool LtcDebugColor(in vec3 position, in vec3 litColor, out vec3 color)
{
	color = litColor;
	int mode = int(u_FPlusDebug.w);
	if (!FPlusEnabled() || mode <= 0 || mode == 6 || mode == 7 || mode > 14)
		return false;

	if (mode == 1)
		color = g_ltcSpecular;
	else if (mode == 2)
		color = g_ltcDiffuse;
	else if (mode == 3)
		color = g_ltcMode + litColor * 0.05;
	else if (mode == 4 || mode == 5)
	{
		ivec2 list = FPlusClusterLights(position);
		int count = 0;
		vec3 sum = vec3(0.0);
		for (int k = 0; k < list.y; k++)
		{
			int lightIndex = FPlusLightIndex(list.x + k);
			FPlusLight light = FPlusFetchLight(lightIndex);
			if (light.type == 0.0)
				continue;
			count++;
			float d = length(light.origin - position) / max(light.radius, 1.0);
			if (d < 1.0)
			{
				vec3 c = (light.flags & AREALIGHT_SELECTED) != 0 ? vec3(1.0) : FPlusHashColor(lightIndex);
				sum += c * (0.25 + 0.75 * (1.0 - d)) * 0.5;
			}
		}
		if (mode == 4)
			color = count == 0 ? litColor * 0.15 :
				mix(vec3(0.0, 0.2, 1.0), vec3(1.0, 0.1, 0.0), clamp(float(count - 1) / 7.0, 0.0, 1.0));
		else
			color = litColor * 0.15 + sum;
	}
	else if (mode == 8)
		color = g_ltcBestLight < 0 ? litColor * 0.1 : FPlusHashColor(g_ltcBestLight);
	else if (mode == 9)
		color = vec3(g_ltcStaticVisibility);
	else if (mode == 10)
		color = g_ltcStaticSlot < 0 ? vec3(0.0) : FPlusHashColor(g_ltcStaticSlot);
	else if (mode == 11)
		color = vec3(g_ltcSaberCubeVisibility);
	else if (mode == 12)
		color = vec3(g_ltcSaberScreenVisibility);
	else if (mode == 13)
		color = vec3(g_ltcSaberScreenConfidence);
	else if (mode == 14)
		color = vec3(g_ltcSaberFinalVisibility);
	return true;
}
#endif

float luma(vec3 color)
{
	const vec3 weight = vec3(0.2126, 0.7152, 0.0722);
	return dot(color, weight);
}

// Specular IBL weight W: the factor applied to the cubemap radiance,
// (F0 * EnvBRDF.x + EnvBRDF.y) * energyCompensation. SSR replaces cubemap
// radiance with screen-space radiance under the same W, so it is computed once.
vec3 SpecularIBLWeight(in vec3 envBrdf, in vec3 specular,
	in vec3 energyCompensation)
{
#if defined(PER_PIXEL_LIGHTING) && defined(USE_SPECULARMAP) && (defined(USE_CUBEMAP) || defined(USE_SSR))
	// Base BRDF
	#if !defined(USE_CLOTH_BRDF)
		return (specular.rgb * envBrdf.x + envBrdf.y) * energyCompensation;
	// Cloth BRDF
	#else
		return vec3(envBrdf.b);
	#endif
#else
	return vec3(0.0);
#endif
}

// CalcIBLRadiance: the lightmap luminance scale of the last cubemap sample, a
// reflection occlusion proxy (dark in baked shadow); USE_SSR_ROUGH_OCCLUSION
float g_iblLightingScale = 1.0;

// Cubemap radiance of the reflection, before the specular weight
vec3 CalcIBLRadiance(
	in float perceptualRoughness,
	in vec3 N,
	in vec3 E,
	in vec3 viewOrigin,
	in vec3 viewDir,
	in vec3 lighting
)
{
#if defined(PER_PIXEL_LIGHTING) && defined(USE_CUBEMAP) && defined(USE_SPECULARMAP)
	// parallax corrected cubemap (cheaper trick)
	// from http://seblagarde.wordpress.com/2012/09/29/image-based-lighting-approaches-and-parallax-corrected-cubemap/
	vec3 parallax = u_CubeMapInfo.xyz + u_CubeMapInfo.w * viewDir;

	vec3 R = reflect(-E, N) - parallax;
	vec4 cubeLightColor = textureLod(u_CubeMap, R, perceptualRoughness * ROUGHNESS_MIPS) * u_EnableTextures.w;

	// Scale reflection based on current light luminance / max luminance of the cubemap 
	g_iblLightingScale = clamp(luma(lighting) / cubeLightColor.a, 0.0, 1.0);
	cubeLightColor.rgb *= g_iblLightingScale;
#if defined(USE_ROOM_CUBE)
	if (u_RoomInfo.w > 0.0)
	{
		vec3 offset = u_RoomInfo.xyz + viewDir;
		vec2 edge = u_RoomInfo.ww - abs(offset.xy);
		// offset is probe minus receiver. Keep full weight at the floor
		// (+56), but fade moving objects over 24 units at the open top.
		float weight = smoothstep(0.0, 32.0, min(edge.x, edge.y))
			* smoothstep(-56.0, -32.0, offset.z) * (1.0 - smoothstep(56.0, 57.0, offset.z));
		if (weight > 0.0)
		{
			vec3 ray = reflect(-E, N) - offset / u_RoomInfo.w;
			// Near a box corner the approximate parallax ray can collapse.
			// A valid prefiltered mip has positive reference luminance.
			float rayWeight = smoothstep(0.0, 0.0025, dot(ray, ray));
			if (rayWeight <= 0.0)
				return cubeLightColor.rgb;
			vec4 localLight = textureLod(u_RoomCube, ray, perceptualRoughness * ROUGHNESS_MIPS);
			if (!(localLight.a > 0.0))
				return cubeLightColor.rgb;
			weight *= rayWeight;
			float scale = clamp(luma(lighting) / localLight.a, 0.0, 1.0);
			cubeLightColor.rgb = mix(cubeLightColor.rgb, localLight.rgb * scale, weight);
			g_iblLightingScale = mix(g_iblLightingScale, scale, weight);
		}
	}
#endif
	return cubeLightColor.rgb;
#else
	return vec3(0.0);
#endif
}

vec3 CalcIBLContribution(
	in float perceptualRoughness,
	in vec3 N,
	in vec3 E,
	in vec3 viewOrigin,
	in vec3 viewDir,
	in float NE,
	in vec3 specular,
	in vec3 envBrdf,
	in vec3 energyCompensation,
	in vec3 lighting
)
{
#if defined(PER_PIXEL_LIGHTING) && defined(USE_CUBEMAP) && defined(USE_SPECULARMAP)
	return CalcIBLRadiance(perceptualRoughness, N, E, viewOrigin, viewDir, lighting) *
		SpecularIBLWeight(envBrdf, specular, energyCompensation);
#else
	return vec3(0.0);
#endif
}

#if defined(USE_WETNESS) && defined(PER_PIXEL_LIGHTING)
#if defined(USE_WEATHER_WET_FILM)
float WetFilmRamp(float wetness, float low, float high)
{
	return clamp((wetness - low) / (high - low), 0.0, 1.0);
}
#endif

// 0..1 rain exposure of a world position: the particle test of weather.glsl
// (culled when depth > stored depth) against the same map, with a small depth
// bias and a bilinear blend of 4 binary tests for a soft, stable 1 texel edge.
float ComputeRainExposure(in vec3 worldPosition, in vec3 geometricNormal, in float normalOffset)
{
	// half a texel along the normal (normalOffset): walls test the column in
	// front of them instead of their own top
	vec4 p = u_WeatherMvp * vec4(worldPosition + geometricNormal * normalOffset, 1.0);
	vec3 uvz = p.xyz / p.w * 0.5 + 0.5;
	if (any(lessThan(uvz.xy, vec2(0.0))) || any(greaterThan(uvz.xy, vec2(1.0))))
		return 0.0;

	// slope scaled: steep faces vary more in depth across one texel
	float bias = u_WetnessParams2.x * (1.0 + 2.0 * (1.0 - abs(geometricNormal.z)));
	float z = uvz.z - bias;

	ivec2 size = textureSize(u_WeatherDepthMap, 0);
	vec2 texel = uvz.xy * vec2(size) - 0.5;
	ivec2 base = ivec2(floor(texel));
	vec2 f = texel - vec2(base);
	ivec2 maxTexel = size - 1;
	#if defined(USE_WETNESS_PERSISTENCE)
	vec4 d00 = texelFetch(u_WeatherDepthMap, clamp(base,               ivec2(0), maxTexel), 0);
	vec4 d10 = texelFetch(u_WeatherDepthMap, clamp(base + ivec2(1, 0), ivec2(0), maxTexel), 0);
	vec4 d01 = texelFetch(u_WeatherDepthMap, clamp(base + ivec2(0, 1), ivec2(0), maxTexel), 0);
	vec4 d11 = texelFetch(u_WeatherDepthMap, clamp(base + ivec2(1, 1), ivec2(0), maxTexel), 0);
	// The persistence comparison binds the raw depth texture instead of the
	// wetness field. Its depth is R, while the field stores depth in B.
	bool fieldBound = abs(u_WetnessParams3.w) > 0.5;
	float e00 = step(z, fieldBound ? d00.b : d00.r), e10 = step(z, fieldBound ? d10.b : d10.r);
	float e01 = step(z, fieldBound ? d01.b : d01.r), e11 = step(z, fieldBound ? d11.b : d11.r);
	#else
	float e00 = step(z, texelFetch(u_WeatherDepthMap, clamp(base,               ivec2(0), maxTexel), 0).r);
	float e10 = step(z, texelFetch(u_WeatherDepthMap, clamp(base + ivec2(1, 0), ivec2(0), maxTexel), 0).r);
	float e01 = step(z, texelFetch(u_WeatherDepthMap, clamp(base + ivec2(0, 1), ivec2(0), maxTexel), 0).r);
	float e11 = step(z, texelFetch(u_WeatherDepthMap, clamp(base + ivec2(1, 1), ivec2(0), maxTexel), 0).r);
	#endif
	return mix(mix(e00, e10, f.x), mix(e01, e11, f.x), f.y);
}

#if defined(USE_WETNESS_PERSISTENCE)
float ComputePersistentWater(in vec3 worldPosition, in vec3 geometricNormal)
{
	vec4 p = u_WeatherMvp * vec4(worldPosition, 1.0);
	vec2 uv = p.xy / p.w * 0.5 + 0.5;
	if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0))))
		return 0.0;
	vec2 water = texture(u_WeatherDepthMap, uv).rg;
	float steep = smoothstep(0.15, 0.85, 1.0 - abs(geometricNormal.z));
	return mix(water.x, water.y, steep);
}

float ComputePersistentRunoffTrail(in vec3 worldPosition)
{
	vec4 p = u_WeatherMvp * vec4(worldPosition, 1.0);
	vec2 uv = p.xy / p.w * 0.5 + 0.5;
	if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0))))
		return 0.0;
	return texture(u_WeatherDepthMap, uv).a;
}
#endif

float PuddleValueNoise(vec2 p);

// Wet band where water meets the opaque world (r_waterShoreline): fully wet at
// the current waterline, a drying, streaked film up to the held run-up height
// (splashes, wakes, waves, flow piling against walls), with a ragged upper
// edge and a ragged reach onto flat banks.  World anchored noise only.
float ComputeWaterContact(in vec3 worldPosition)
{
	float width = max(u_WaterContact[0].y, 0.25);
	float reach = max(2.0 * width, 12.0);
	float result = 0.0;
	int count = int(u_WaterContact[0].w + 0.5);
	for (int i = 0; i < 12; ++i)
	{
		if (i >= count) break;
		vec4 a = u_WaterContact[1 + i * 2];
		vec4 b = u_WaterContact[2 + i * 2];
		vec2 ab = b.xy - a.xy;
		float abLength2 = max(dot(ab, ab), 1e-5);
		float t = clamp(dot(worldPosition.xy - a.xy, ab) / abLength2, 0.0, 1.0);
		float horizontal = length(worldPosition.xy - mix(a.xy, b.xy, t));
		if (horizontal > reach * 1.4)
			continue;
		float along = dot(worldPosition.xy, ab) * inversesqrt(abLength2);
		float currentHeight = mix(a.z, b.z, t);
		float held = max(mix(a.w, b.w, t) - currentHeight, 0.0);
		float ragged = PuddleValueNoise(vec2(along * 0.11, worldPosition.z * 0.07) + 3.7);
		float streak = PuddleValueNoise(vec2(along * 0.45, worldPosition.z * 0.015) + 11.1);
		float above = worldPosition.z - currentHeight;
		float top = width * (0.6 + 0.8 * ragged) + held * (0.45 + 0.75 * ragged) +
			held * 0.6 * smoothstep(0.55, 0.85, streak);
		float v = (1.0 - smoothstep(0.0, width * 0.75, -above)) *
			(1.0 - smoothstep(top - width * 0.5, top, above));
		// fresh water at the line, a thinner streaked film where it is drying
		float film = mix(0.6 + 0.4 * streak, 1.0, 1.0 - smoothstep(0.0, width, above));
		float edgeNoise = PuddleValueNoise(worldPosition.xy * 0.09 + 7.3);
		float h = 1.0 - smoothstep(reach * 0.35, reach, horizontal + (edgeNoise - 0.5) * reach * 0.7);
		result = max(result, h * v * film);
	}
	return result;
}

// Procedural puddles: world anchored low frequency value noise, one domain
// warp and two octaves (3 noise evaluations, 12 hashes), 0..1.
float PuddleHash(vec2 p)
{
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

float PuddleValueNoise(vec2 p)
{
	vec2 i = floor(p);
	vec2 f = p - i;
	vec2 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
	float a = PuddleHash(i);
	float b = PuddleHash(i + vec2(1.0, 0.0));
	float c = PuddleHash(i + vec2(0.0, 1.0));
	float d = PuddleHash(i + vec2(1.0, 1.0));
	return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float PuddleField(vec2 p)
{
	float w = PuddleValueNoise(p * 0.5 + 17.3);
	vec2 q = p + (w - 0.5) * 0.8;
	return 0.65 * PuddleValueNoise(q) + 0.35 * PuddleValueNoise(q * 2.3 + 5.1);
}

// Water runoff (r_weatherRunoff): a thin film with streams running down
// slopes and walls. On any plane the downhill direction (gravity projected
// on the surface) is perpendicular to the contour lines, which are
// horizontal, so a field of (horizontal across coordinate, world z) that is
// stretched along z streams along projected gravity on every slope, and a
// pattern that moves toward lower z can never run uphill. World anchored:
// no swimming with the camera, no UV seams.

// Value noise whose lattice repeats every 256 cells along y (the flow
// axis): the CPU flow clock wraps at 256 cells without a jump.
float RunoffNoise(vec2 p)
{
	vec2 i = floor(p);
	vec2 f = p - i;
	vec2 u = f * f * (3.0 - 2.0 * f);
	float y0 = mod(i.y, 256.0);
	float y1 = mod(i.y + 1.0, 256.0);
	float a = PuddleHash(vec2(i.x, y0));
	float b = PuddleHash(vec2(i.x + 1.0, y0));
	float c = PuddleHash(vec2(i.x, y1));
	float d = PuddleHash(vec2(i.x + 1.0, y1));
	return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

// across, along (world z): pattern cells, clock: cells (u_RunoffParams.z).
// Static channels (water keeps its paths) of two widths, wiggled by a low
// frequency warp, and pulses running down them at two speeds (1 and 1 / 1.7
// x r_weatherRunoffSpeed), so the whole does not read as one scrolling texture.
// Returns x = live film (thin sheet everywhere, full in the streams, pulsing),
// y = live stream core, z = static stream channel used by trail memory.
vec3 RunoffStreaks(float across, float along, float clock)
{
	float w = PuddleValueNoise(vec2(across * 0.35 + 3.1, along * 0.15));
	float a = across + (w - 0.5) * 1.6;
	float wide = smoothstep(0.52, 0.78, PuddleValueNoise(vec2(a * 1.3, along * 0.09 + 7.7)));
	float narrow = smoothstep(0.60, 0.80, PuddleValueNoise(vec2(a * 3.7 + 11.0, along * 0.22 + 2.9)));
	float stream = max(wide, 0.8 * narrow);
	// the along lattice of the moving layers repeats every 256 cells and the
	// clock enters with an integer factor: seamless clock wrap
	float p1 = RunoffNoise(vec2(a * 3.1 + 5.0, along + clock));
	float p2 = RunoffNoise(vec2(a * 5.3 + 19.0, along * 1.7 + clock));
	float pulse = 0.55 + 0.45 * smoothstep(0.25, 0.85, 0.6 * p1 + 0.4 * p2);
	return vec3(mix(0.25, 1.0, stream) * pulse, stream * pulse, stream);
}

// One streak field for the bin k (0..7) of the contour direction: across
// runs along the fixed horizontal axis at k x 22.5 degrees in the pattern
// frame. A drop drifting with the wind keeps across + shear x z constant.
vec3 RunoffBin(in vec3 rel, in float k)
{
	float angle = k * (M_PI / 8.0);
	vec2 axis = u_RunoffFrame.xy * cos(angle) + vec2(-u_RunoffFrame.y, u_RunoffFrame.x) * sin(angle);
	float across = (dot(rel.xy, axis) + dot(u_RunoffParams2.xy, axis) * rel.z) * u_RunoffParams.y;
	return RunoffStreaks(across + k * 37.0, rel.z * u_RunoffParams.y, u_RunoffParams.z);
}

// The across coordinate has to follow the contour line (horizontal, in the
// surface), but rotating it per pixel distorts badly at large world
// coordinates on curved rock. So the contour direction picks the nearest of
// 8 fixed axes (world axes, or an entity's yaw frame): walls are exact with
// any horizontal axis (flow is straight down), slopes are off by at most
// 11 degrees. One evaluation for 70 % of the directions, a continuous blend
// of two bins in between.
vec3 RunoffPattern(in vec3 worldPosition, in vec3 geometricNormal)
{
	vec2 a1 = u_RunoffFrame.xy;
	vec2 a2 = vec2(-a1.y, a1.x);
	vec3 rel = worldPosition - vec3(u_RunoffFrame.zw, u_RunoffParams2.w);
	// contour = perp(normal) in the frame, its angle mod 180 degrees in bins
	float n1 = dot(geometricNormal.xy, a1);
	float n2 = dot(geometricNormal.xy, a2);
	float bin = mod(atan(n1, -n2) * (8.0 / M_PI), 8.0);
	float k0 = floor(bin);
	float blend = clamp((bin - k0 - 0.35) / 0.3, 0.0, 1.0);
	vec3 result = vec3(0.0);
	if (blend < 1.0)
		result += (1.0 - blend) * RunoffBin(rel, k0);
	if (blend > 0.0)
		result += blend * RunoffBin(rel, mod(k0 + 1.0, 8.0));
	return result;
}

// Deterministic per-cell timing and per-impact variation in world space.
uint PuddleDropHash(uint x)
{
	x ^= x >> 16;
	x *= 0x7feb352du;
	x ^= x >> 15;
	x *= 0x846ca68bu;
	return x ^ (x >> 16);
}

float PuddleDropRandom(uint x)
{
	return float(PuddleDropHash(x) >> 8) * (1.0 / 16777216.0);
}

// A compact capillary-gravity wave train. The cosine envelope travels at
// group speed while individual crests move through it at phase speed.
// Return the height and its radial derivative in cell units.
vec2 PuddleWavePacket(float distance, float age, float wavelength,
	float groupSpeed, float phaseSpeed, float halfWidth, float footprint)
{
	float x = (distance - groupSpeed * age) / halfWidth;
	float resolvedWeight = 1.0 - smoothstep(0.32, 0.90, footprint / wavelength);
	if (abs(x) >= 1.0 || resolvedWeight <= 0.0)
		return vec2(0.0);

	const float pi = 3.14159265;
	float k = 2.0 * pi / wavelength;
	float phase = k * (distance - phaseSpeed * age);
	float window = 0.5 + 0.5 * cos(pi * x);
	float windowSlope = -0.5 * pi / halfWidth * sin(pi * x);
	float wave = sin(phase) / k;
	return resolvedWeight * vec2(wave * window, cos(phase) * window + wave * windowSlope);
}

vec3 PuddleRainRipples(vec2 worldXY, vec2 worldDX, vec2 worldDY)
{
	float toCell = u_PuddleRipple.y;
	vec2 q = worldXY * toCell;
	vec2 dx = worldDX * toCell;
	vec2 dy = worldDY * toCell;
	ivec2 base = ivec2(floor(q - 0.5));
	vec3 ripples = vec3(0.0);

	// Centers can move up to 0.25 cells from their anchor. Wave packets
	// have compact support within 0.75 cells, so these four anchors cover
	// all contributing drops even when a ring crosses into another cell.
	for (int i = 0; i < 4; ++i)
	{
		ivec2 cell = base + ivec2(i & 1, i >> 1);
		uint seed = PuddleDropHash(uint(cell.x) * 0x9e3779b9u ^ uint(cell.y) * 0x85ebca6bu);
		float clock = u_PuddleRipple.z + PuddleDropRandom(seed);
		uint cycle = uint(floor(clock)) & 4095u; // continuous across the clock wrap
		uint drop = PuddleDropHash(seed ^ (cycle * 0xc2b2ae35u));
		float age = fract(clock) - 0.25 * PuddleDropRandom(drop + 1u);
		if (age < u_PuddleRippleAge.x || age >= min(u_PuddleRippleAge.y, 0.70))
			continue;

		float chance = PuddleDropRandom(drop + 2u);
		float density = smoothstep(chance, chance + 0.08, u_PuddleRipple.w);
		float size = PuddleDropRandom(drop + 3u);
		float lifetime = mix(0.46, 0.70, size);
		if (density <= 0.0 || age >= lifetime)
			continue;

		vec2 center = vec2(cell) + 0.25 + 0.5 *
			vec2(PuddleDropRandom(drop + 4u), PuddleDropRandom(drop + 5u));
		vec2 delta = q - center;
		// Soften the radial distance at the origin for a continuous slope.
		float distance = sqrt(dot(delta, delta) + 0.00016);
		vec2 radial = delta / distance;
		float footprint = length(vec2(dot(radial, dx), dot(radial, dy)));
		float wavelength = mix(0.077, 0.115, size);
		float speed = mix(0.60, 0.73, size);
		float spread = mix(0.60, 1.15, smoothstep(0.03, 0.36, age));
		vec2 wave = PuddleWavePacket(distance, age, wavelength,
			speed, speed * 0.88, wavelength * spread, footprint);

		// A short-wavelength forerunner travels faster and damps sooner.
		float capillary = 1.0 - smoothstep(0.09, 0.38, age);
		if (capillary > 0.0)
			wave += 0.32 * capillary * PuddleWavePacket(distance, age, wavelength * 0.62,
				0.90, 0.64, wavelength * 0.57, footprint);

		float rise = smoothstep(0.016, 0.10, age);
		float decay = 1.0 - smoothstep(0.13, lifetime, age);
		float momentum = mix(0.28, 1.0, size * size);
		float weight = density * momentum * rise * decay / (1.0 + 1.6 * age);
		ripples += weight * vec3(wave.x / toCell, wave.y * radial);
	}
	return ripples;
}

#if defined(USE_PARALLAXMAP)
// Height aware puddles (r_weatherPuddleUseHeightMap): the macro basin (0 where the macro
// puddle fringe starts, 1 in its core) sets a static water level inside the
// relief of the material, depth = PuddleRelief (1 = deepest). The
// deepest cracks fill first, then the low areas, the core covers the peaks.
// x = shallow film (bumps still show), y = submerged, z = normal flattening.
vec3 PuddleMicro(in float basin, in float depth)
{
	float soft = u_PuddleHeight.z;
	float fill = basin * (1.0 + 2.0 * soft + u_PuddleHeight.w) - soft;
	float level = 1.0 - fill;
	float edge = smoothstep(level - soft, level, depth);
	float core = smoothstep(level, level + soft, depth);
	return vec3(edge, core, max(smoothstep(level, level + 2.0 * soft, depth), 0.5 * edge));
}

// SampleMaterialDepth rescaled to the relief this height map really uses
// (2nd..98th percentile, image_t heightRange): 0 = its peaks, 1 = its deepest
float PuddleRelief(in float materialDepth)
{
	return clamp((materialDepth - u_PuddleHeight.x) * u_PuddleHeight.y, 0.0, 1.0);
}
#endif
#endif

#if defined(PER_PIXEL_LIGHTING) && defined(USE_SSAO)
// Jimenez et al. 2016, "Practical Real-Time Strategies for Accurate Indirect
// Occlusion": multi-bounce fit, bright albedo loses less light in creases
vec3 AOMultiBounce(float visibility, vec3 albedo)
{
	vec3 a =  2.0404 * albedo - 0.3324;
	vec3 b = -4.7951 * albedo + 0.6417;
	vec3 c =  2.7552 * albedo + 0.6903;
	return max(vec3(visibility), ((visibility * a + b) * visibility + c) * visibility);
}

// world space GTAO bent normal, octahedral in u_SSAOMap.ba (ao_composite.glsl)
vec3 AODecodeBentNormal(vec2 e)
{
	e = e * 2.0 - 1.0;
	vec3 n = vec3(e, 1.0 - abs(e.x) - abs(e.y));
	float t = max(-n.z, 0.0);
	n.xy += vec2(n.x >= 0.0 ? -t : t, n.y >= 0.0 ? -t : t);
	return normalize(n);
}

// Solid angle of the intersection of two spherical caps (half angle cosines
// cosC1, cosC2, cosine of the angle between their axes cosB), with the
// smoothstep approximation of Oat & Sander 2007 as used by Unity HDRP
float SphericalCapIntersection(float cosC1, float cosC2, float cosB)
{
	float r1 = acos(clamp(cosC1, -1.0, 1.0));
	float r2 = acos(clamp(cosC2, -1.0, 1.0));
	float rd = acos(clamp(cosB, -1.0, 1.0));
	float capArea = 2.0 * M_PI * (1.0 - max(cosC1, cosC2));
	if (rd <= abs(r1 - r2))
		return capArea; // one cap inside the other
	if (rd >= r1 + r2)
		return 0.0;
	float diff = abs(r1 - r2);
	float x = 1.0 - clamp((rd - diff) / max(r1 + r2 - diff, 1e-4), 0.0, 1.0);
	return smoothstep(0.0, 1.0, x) * capArea;
}

// Specular occlusion of environment (cubemap) reflections from AO, u_AOParams2.y:
//   0: scalar AO (specularIBL *= AO)
//   1: Lagarde & de Rousiers 2014, "Moving Frostbite to PBR":
//      saturate(pow(N.V + ao, exp2(-16 alpha - 1)) - 1 + ao), alpha = roughness^2
//   2: Jimenez et al. 2016 cone / cone: the visibility cone around the bent
//      normal B (cos = sqrt(1 - ao), cosine weighted AO) against the GGX lobe
//      cone around R (cos = 10^-alpha^2), relative to the lobe part above the
//      surface, so an unoccluded surface is exactly 1 at any angle and a
//      mirror stays lit while R points into the unoccluded cone
float AOSpecularOcclusion(vec3 N, vec3 E, vec3 B, float NE, float visibility,
	float perceptualRoughness)
{
	int mode = int(u_AOParams2.y);
	if (mode == 0)
		return visibility;

	float alpha = PerceptualRoughnessToAlpha(perceptualRoughness);
	if (mode == 1)
		return clamp(pow(NE + visibility, exp2(-16.0 * alpha - 1.0)) - 1.0 + visibility, 0.0, 1.0);

	alpha = max(alpha, 0.01);
	vec3 R = reflect(-E, N);
	float cosVisible = sqrt(clamp(1.0 - visibility, 0.0, 1.0));
	float cosLobe = exp2(-3.32193 * alpha * alpha);
	float visible = SphericalCapIntersection(cosVisible, cosLobe, dot(B, R));
	float aboveSurface = SphericalCapIntersection(0.0, cosLobe, dot(N, R));
	return aboveSurface > 1e-6 ? clamp(visible / aboveSurface, 0.0, 1.0) : visibility;
}
#endif

#if defined(USE_DETAIL_TEXTURE) && defined(PER_PIXEL_LIGHTING)
#if defined(USE_DETAIL_TEXTURE_MICRO)
uint DetailMicroHash(ivec2 cell, uint seed)
{
	uvec2 p = uvec2(cell);
	uint h = (p.x * 0x9e3779b9u) ^ (p.y * 0x85ebca6bu) ^ seed;
	h = (h ^ (h >> 16u)) * 0x7feb352du;
	h = (h ^ (h >> 15u)) * 0x846ca68bu;
	return h ^ (h >> 16u);
}

float DetailMicroRandom(uint h)
{
	return float(h >> 8u) * (1.0 / 16777216.0);
}

// Continuous value noise with analytic derivatives in cell space.
vec3 DetailMicroNoise(vec2 p, uint seed)
{
	ivec2 i = ivec2(floor(p));
	vec2 f = fract(p);
	vec2 w = f * f * (3.0 - 2.0 * f);
	vec2 dw = 6.0 * f * (1.0 - f);
	float a = DetailMicroRandom(DetailMicroHash(i, seed));
	float b = DetailMicroRandom(DetailMicroHash(i + ivec2(1, 0), seed));
	float c = DetailMicroRandom(DetailMicroHash(i + ivec2(0, 1), seed));
	float d = DetailMicroRandom(DetailMicroHash(i + ivec2(1, 1), seed));
	return vec3(dw.x * mix(b - a, d - c, w.y), dw.y * mix(c - a, d - b, w.x),
		mix(mix(a, b, w.x), mix(c, d, w.x), w.y) - 0.5);
}

vec3 DetailMicroMark(vec2 p, uint seed, vec2 radius, bool sparse)
{
	uint hash = DetailMicroHash(ivec2(floor(p)), seed);
	vec2 center = 0.31 + 0.38 * vec2(float(hash & 255u), float((hash >> 8u) & 255u)) / 255.0;
	radius *= 0.57 + 0.43 * vec2(float((hash >> 16u) & 255u), float((hash >> 23u) & 255u)) / 255.0;
	float presence = sparse ? smoothstep(0.48, 0.94, float(hash >> 24u) / 255.0) : 1.0;
	// Mark support lies within its cell. Both the height and slope vanish at
	// its edge, including when a nearby pixel falls in a different cell.
	vec2 q = (fract(p) - center) / radius;
	float w = max(1.0 - dot(q, q), 0.0);
	return vec3(-6.0 * w * w * q / radius, w * w * w) * presence;
}

vec4 SampleMaterialMicro(vec2 uv, vec2 dx, vec2 dy, float distanceToEye)
{
	if (u_DetailTextureMicroParams.z <= 0.0 || distanceToEye >= 48.0)
		return vec4(0.0);

	// Use the uploaded diffuse texel footprint as well as eye distance.
	// The third band is useful when a source texel covers several pixels.
	vec2 diffuseSize = vec2(textureSize(u_DiffuseMap, 0));
	float texelFootprint = max(length(dx * diffuseSize), length(dy * diffuseSize));
	float magnified = 1.0 - smoothstep(0.25, 0.65, texelFootprint);
	float stretch = u_DetailTextureMicroParams.w;
	vec2 axes = stretch >= 0.0 ? vec2(stretch, 1.0) : vec2(1.0, -stretch);
	vec2 frequency = axes * u_DetailTextureMicroParams.y;
	float footprint = max(length(dx * frequency), length(dy * frequency));
	float weight = magnified * (1.0 - smoothstep(14.0, 48.0, distanceToEye)) *
		(1.0 - smoothstep(0.06, 0.23, footprint)) * u_DetailTextureMicroParams.z;
	if (weight <= 0.0)
		return vec4(0.0);

	// Generator IDs are defined by MicroPattern in tr_detail_texture.cpp.
	int generator = int(u_DetailTextureMicroParams.x);
	uint seed = uint(u_DetailTextureParams.x) * 0x9e3779b9u;
	vec2 p = uv * frequency;
	vec3 grain = DetailMicroNoise(p, seed);
	vec2 slope = 0.55 * grain.xy;
	float rough = 0.46 * grain.z;
	float color = 0.56 * grain.z;
	if (generator == 1) { // Granules and frost
		vec3 grainTip = DetailMicroMark(p, seed ^ 0xa48de719u, vec2(0.29, 0.27), false);
		slope += 0.16 * grainTip.xy;
		rough += 0.28 * (grainTip.z - 0.13);
	} else if (generator == 2 || generator == 5) { // Pits or elongated vessel pores
		vec2 radius = generator == 2 ? vec2(0.27, 0.25) : vec2(0.29, 0.17);
		vec3 pit = DetailMicroMark(p, seed ^ 0x3d5647acu, radius, true);
		slope -= (generator == 2 ? 0.09 : 0.14) * pit.xy;
		rough += 0.52 * (pit.z - 0.035);
		color -= 0.32 * (pit.z - 0.035);
	} else if (generator == 4) { // Abrasion on smooth metals and glass
		vec3 scratch = DetailMicroMark(p, seed ^ 0xd05d50c9u, vec2(0.30, 0.12), true);
		slope = 0.36 * grain.xy - 0.10 * scratch.xy;
		rough += 0.60 * (scratch.z - 0.018);
		color = 0.0;
	} else if (generator == 6) { // Interwoven threads
		vec2 phase = p * (2.0 * M_PI);
		vec2 s = sin(phase), c = cos(phase);
		slope = 0.56 * c * s.yx + 0.16 * grain.xy;
		rough += 0.27 * s.x * s.y;
	}

	// A still finer, relatively low-amplitude band resolves only at the
	// closest views. Fade by its own footprint before it can shimmer.
	bool directional = generator >= 4;
	float fineFrequency = directional ? 2.75 : 4.75;
	float fineWeight = 1.0 - smoothstep(0.07, 0.24, footprint * fineFrequency);
	if (fineWeight > 0.0) {
		// Offset the lattice directions on isotropic mineral and coating grain.
		// Keep machining and fiber directions aligned to the base UVs.
		mat2 rotation = directional ? mat2(1.0) : mat2(0.8, 0.6, -0.6, 0.8);
		vec3 fine = DetailMicroNoise(rotation * p * fineFrequency + vec2(0.37, 0.63), seed ^ 0x98b34c51u);
		slope += (directional ? 0.22 : 0.43) * fineWeight * (transpose(rotation) * fine.xy);
		rough += 0.24 * fineWeight * fine.z;
		if (generator != 4)
			color += 0.20 * fineWeight * fine.z;
	}
	return vec4(-slope * axes, rough, color) * weight;
}
#endif

vec4 SampleMaterialDetail(vec2 uv, float distanceToEye)
{
	float repeat = u_DetailTextureParams.y;
	if (repeat <= 0.0)
		return vec4(0.0);
  #if defined(USE_SILHOUETTE_POM)
	vec2 dx = g_pomGradX, dy = g_pomGradY;
  #else
	vec2 dx = dFdx(uv), dy = dFdy(uv);
  #endif
	// Evaluate derivatives before the varying distance branches.
	if (distanceToEye >= 256.0)
		return vec4(0.0);

	vec3 coord = vec3(uv * repeat, u_DetailTextureParams.x);
	const float scale = 255.0 / 127.0;
	const float zero = 128.0 / 127.0;
	vec4 detail = textureGrad(u_DetailTextureMap, coord, dx * repeat, dy * repeat) * scale - zero;
	float closeWeight = 1.0 - smoothstep(32.0, 96.0, distanceToEye);
	if (closeWeight > 0.0) {
		coord.xy = coord.xy * 3.0 + vec2(0.37, 0.61);
		vec4 fine = textureGrad(u_DetailTextureMap, coord, dx * (3.0 * repeat), dy * (3.0 * repeat)) * scale - zero;
		detail += fine * vec4(0.42, 0.42, 0.32, 0.32) * closeWeight;
	}
	detail *= 1.0 - smoothstep(96.0, 256.0, distanceToEye);
  #if defined(USE_DETAIL_TEXTURE_MICRO)
	detail += SampleMaterialMicro(uv, dx, dy, distanceToEye);
  #endif
	return detail;
}

vec3 ComposeDetailNormal(vec3 N, vec3 geoNormal, vec4 tangent, vec2 slopes)
{
	vec3 base = normalize(geoNormal);
	vec3 T = tangent.xyz - base * dot(base, tangent.xyz);
	float tangentLengthSq = dot(T, T);
	if (tangentLengthSq < 1e-8)
		return N;
	T *= inversesqrt(tangentLengthSq);
	vec3 B = cross(base, T) * (tangent.w < 0.0 ? -1.0 : 1.0);
	vec3 detail = T * slopes.x + B * slopes.y;
	// Rotate the UV tangent-plane slope from the geometric normal to the
	// normal-map result. This keeps detail oriented on strongly bumped texels.
	detail -= (base + N) * (dot(detail, N) / max(1.0 + dot(base, N), 1e-4));
	return normalize(N + detail);
}
#endif

vec3 CalcNormal( in vec3 vertexNormal, in vec4 vertexTangent, in vec2 texCoords
#if defined(USE_GGX_SPECULAR_AA)
	, out float normalMapMipVariance
#endif
)
{
#if defined(USE_NORMALMAP)
	vec3 biTangent = vertexTangent.w * cross(vertexNormal, vertexTangent.xyz);
#if defined(USE_SILHOUETTE_POM)
	vec3 sampledNormal = textureGrad(u_NormalMap, texCoords, g_pomGradX, g_pomGradY).agb * 2.0 - 1.0;
#else
	vec3 sampledNormal = SSDM_SAMPLE(u_NormalMap, texCoords).agb * 2.0 - 1.0;
#endif
	#if defined(USE_GGX_SPECULAR_AA)
	// Mips contain the unnormalised mean normal.  For unit source normals,
	// E[|n|^2] - |E[n]|^2 = 1 - |mean(n)|^2.  This recovers variance which
	// derivatives cannot see after texture minification, with no extra fetch.
	normalMapMipVariance = max(1.0 - dot(sampledNormal, sampledNormal), 0.0) *
		0.5 * dot(u_NormalScale.xy, u_NormalScale.xy);
	#endif
	vec3 N = sampledNormal;
	N.xy *= u_NormalScale.xy;
	N.z = sqrt(clamp((1.0 - N.x * N.x) - N.y * N.y, 0.0, 1.0));
	N = N.x * vertexTangent.xyz + N.y * biTangent + N.z * vertexNormal;
	return normalize(N);
#else
	#if defined(USE_GGX_SPECULAR_AA)
	normalMapMipVariance = 0.0;
	#endif
	return normalize(vertexNormal);
#endif
}

#if defined(USE_GGX_SPECULAR_AA)
float NormalDerivativeVariance(in vec3 normal)
{
	vec3 dx = dFdx(normal);
	vec3 dy = dFdy(normal);
	return dot(dx, dx) + dot(dy, dy);
}

float FilterGgxAlphaVariance(in float materialAlpha, in float slopeVariance)
{
	// Kaplanyan et al.'s compact isotropic approximation treats unresolved
	// orientation as added slope variance.  GGX has no finite second moment,
	// so alpha^2 + 2 sigma_n^2 is a bounded moment match, not an exact
	// convolution.  Crucially, variance is never added in perceptual-r space.
	return sqrt(clamp(materialAlpha * materialAlpha + 2.0 * slopeVariance,
		0.0, 1.0));
}
#endif

#if defined(USE_SILHOUETTE_POM)
// Silhouette POM (pom_silhouette.glsl): crossfade, ordinary POM for base
// surfaces inside the crossfade band, ray / height field intersection for
// shells. Returns the texture and lightmap coordinates and the view vector
// (camera - surface point) of the virtual surface, writes gl_FragDepth.
void PomSilhouetteFragment(inout vec2 texCoords, inout vec2 lmCoords, out vec3 viewDir,
	out PomHit hit, out bool shell)
{
	vec3 position = u_ViewOrigin - var_ViewDir.xyz;
	float viewDistance = length(var_ViewDir.xyz);
	vec2 uvDx = dFdx(texCoords);
	vec2 uvDy = dFdy(texCoords);
	shell = PomIsShellDraw();
	viewDir = var_ViewDir.xyz;
	hit.hit = false;
	hit.entryInside = false;
	hit.uv = texCoords;
	hit.lmUV = lmCoords;
	hit.position = position;
	hit.depth = 0.0;
	hit.t = 0.0;
	hit.samples = 0.0;
	hit.path = 0;

	bool keep = PomFadeKeep(position, u_ViewOrigin, gl_FragCoord.xy, shell);
	if (!shell)
	{
		vec3 tangentViewDir = vec3(var_LightDir.w, var_Normal.w, var_ViewDir.w);
		texCoords += GetParallaxOffset(texCoords, tangentViewDir);
		g_pomGradX = dFdx(texCoords);
		g_pomGradY = dFdy(texCoords);
		if (!keep)
			discard;
		gl_FragDepth = gl_FragCoord.z;
		return;
	}
	if (!keep)
		discard;

	vec3 N = normalize(var_Normal.xyz);
	vec3 T = normalize(var_Tangent.xyz - N * dot(N, var_Tangent.xyz));
	vec3 B = cross(N, T) * var_Tangent.w;
	vec3 rayDir = -var_ViewDir.xyz / viewDistance;
	float parallaxDepth = u_NormalScale.a;
	vec2 aspect = PomAspect(vec2(textureSize(u_NormalMap, 0)));
	float pixelFootprint = viewDistance * 2.0 * length(u_ViewUp) / (u_ViewInfo.y * r_FBufScale.y);
	PomGradients(PomIsWall(var_PomHeader), uvDx, uvDy, pixelFootprint, var_PomShell.y,
		parallaxDepth, aspect, g_pomGradX, g_pomGradY);

	hit = PomSilhouetteTrace(u_NormalMap, aspect, parallaxDepth, position, rayDir, texCoords,
		var_PomShell.x, var_PomShell.y, PomHeaderTexel(var_PomHeader), T, B, N, g_pomGradX, g_pomGradY, pixelFootprint);

	// the shell hit feeds the same self shadow rays as ordinary POM
	g_pom.valid = hit.hit && hit.path != 2;
	g_pom.uv = hit.uv;
	g_pom.depth = hit.depth;
	g_pom.T = T;
	g_pom.B = B;
	g_pom.N = N;
	g_pom.scale = aspect * parallaxDepth;
	g_pom.gradX = g_pomGradX;
	g_pom.gradY = g_pomGradY;
	g_pom.fade = 1.0;
	g_pom.viewSamples = hit.samples;
	g_pom.shadowSamples = 0.0;
	if (!hit.hit)
	{
		// r_pomSilhouetteDebug 6 keeps the pixels the ray missed
		if (int(u_PomParams2.w) != 6)
			discard;
		gl_FragDepth = gl_FragCoord.z;
		return;
	}

	texCoords = hit.uv;
  #if defined(USE_LIGHTMAP)
	lmCoords = hit.lmUV;
  #endif
	viewDir = u_ViewOrigin - hit.position;
	gl_FragDepth = PomShellDepth(u_viewProjectionMatrix, hit.position, rayDir, viewDistance + hit.t);
}
#endif

void main()
{
#if defined(USE_SSDM) && defined(PER_PIXEL_LIGHTING)
 SSDMAttributes(SSDMPerspective(SSDMBarycentrics(gl_FragCoord.xy)));
 gl_FragDepth=gl_FragCoord.z;
#endif
	R_CompareSetup();
	vec3 viewDir, lightColor, ambientColor;
	vec3 L, N, E;

	vec2 texCoords = var_TexCoords.xy;
	vec2 lmCoords = var_TexCoords.zw;
#if defined(USE_SSDM) && defined(PER_PIXEL_LIGHTING)

 vec2 baseGradX=dFdx(texCoords),baseGradY=dFdy(texCoords);
 vec4 ssdmHit=texelFetch(u_SSDMHitMap,ivec2(gl_FragCoord.xy),0);
 bool ssdmAccepted=u_SSDMParams.x>0.0 && ssdmHit.w==u_SSDMParams.x;
 bool ssdmDraw=true;
 vec3 destBary=SSDMBarycentrics(gl_FragCoord.xy);
 if(u_SSDMParams.x>0.0)
 {
  if(ssdmHit.w>0.0 && !ssdmAccepted) ssdmDraw=false;
  if(!ssdmAccepted && min(min(destBary.x,destBary.y),destBary.z)<-1e-5) ssdmDraw=false;
 }
 vec3 clipDepth=vec3(ssdm_Clip[0].z/ssdm_Clip[0].w,
  ssdm_Clip[1].z/ssdm_Clip[1].w,ssdm_Clip[2].z/ssdm_Clip[2].w);
 const float depthBias=2.0/16777215.0;
 if(u_SSDMParams.x>0.0)
  gl_FragDepth=max(dot(destBary,clipDepth)*0.5+0.5-depthBias,0.0);
 if(ssdmAccepted)
 {
  vec2 sourcePixel=ssdmHit.xy*vec2(textureSize(u_SSDMHitMap,0));
  vec3 bary=SSDMBarycentrics(sourcePixel);
  ivec2 sourceTexel=ivec2(floor(sourcePixel));
  vec3 sampleBary=SSDMBarycentrics(vec2(sourceTexel)+0.5);
  // The flat depth was rasterized at the texel center. Comparing it to the
  // subpixel hit rejects the correct triangle on steep, curved silhouettes.
  if(min(min(sampleBary.x,sampleBary.y),sampleBary.z)<-1e-5) ssdmDraw=false;
  float plane=dot(sampleBary,clipDepth)*0.5+0.5;
  float original=texelFetch(u_SSDMDepthMap,sourceTexel,0).r;
  if(abs(plane-original)>max(2e-6,abs(original)*2e-6)) ssdmDraw=false;
  if(min(min(bary.x,bary.y),bary.z)<-1e-5) bary=sampleBary;
  vec3 destView=var_ViewDir.xyz;
  SSDMAttributes(SSDMPerspective(bary));
  texCoords=var_TexCoords.xy; lmCoords=var_TexCoords.zw;
  // Exact material barycentrics; world hit lies on the destination camera ray.
  vec4 c=u_viewProjectionMatrix*vec4(u_ViewOrigin,1.0);
  vec4 b=u_viewProjectionMatrix*vec4(u_ViewOrigin-destView,1.0);
  float z=ssdmHit.z*2.0-1.0;
  float denom=z*(b.w-c.w)-(b.z-c.z);
  float t=(c.z-z*c.w)/(abs(denom)>1e-12 ? denom : -1e-12);
  var_ViewDir.xyz=destView*max(t,0.0);
  // The shared D24 prepass owns exact depth. A colour-only comparison can
  // otherwise lose alternating pixels to float->D24 rounding on real drivers.
  gl_FragDepth=max(ssdmHit.z-depthBias,0.0);
 }
 g_ssdmGradX=dFdx(texCoords); g_ssdmGradY=dFdy(texCoords);
 // Rejecting a root at a seam must not select an arbitrarily blurry mip.
 g_ssdmGradX*=min(1.0,8.0*max(length(baseGradX),1e-8)/max(length(g_ssdmGradX),1e-8));
 g_ssdmGradY*=min(1.0,8.0*max(length(baseGradY),1e-8)/max(length(g_ssdmGradY),1e-8));
 // Explicit height-only materials need a shading normal from the reconstructed geometry.
 vec3 reliefNormal=cross(dFdx(var_ViewDir.xyz),dFdy(var_ViewDir.xyz));
 float reliefLength=dot(reliefNormal,reliefNormal);
 if(u_SSDMControl.z>0.5 && ssdmAccepted && reliefLength>1e-12)
 {
  reliefNormal*=inversesqrt(reliefLength);
  var_Normal.xyz=dot(reliefNormal,var_Normal.xyz)<0.0 ? -reliefNormal : reliefNormal;
 }
 if(!ssdmDraw) discard;
#endif

#if defined(USE_SILHOUETTE_POM)
	vec3 pomViewDir;
	PomHit pomHit;
	bool pomShell;
	PomSilhouetteFragment(texCoords, lmCoords, pomViewDir, pomHit, pomShell);
#endif
#if defined(USE_SSR) || defined(USE_SSGI) || defined(USE_SKIN_SSS_BUFFER)
  #if defined(USE_SILHOUETTE_POM)
	SSRWriteNone(u_ViewOrigin - pomViewDir);
  #elif defined(PER_PIXEL_LIGHTING)
	SSRWriteNone(u_ViewOrigin - var_ViewDir.xyz);
  #else
	SSRWriteNone(var_Position);
  #endif
#endif
#if defined(PER_PIXEL_LIGHTING) && !defined(USE_SILHOUETTE_POM)
	// Unpack tangent view direction
	vec3 tangentViewDir = vec3(var_LightDir.w, var_Normal.w, var_ViewDir.w);
	vec2 tex_offset = GetParallaxOffset(texCoords, tangentViewDir);
	texCoords += tex_offset;
#endif

#if defined(USE_SILHOUETTE_POM)
	vec4 diffuse = textureGrad(u_DiffuseMap, texCoords, g_pomGradX, g_pomGradY);
#else
	vec4 diffuse = SSDM_SAMPLE(u_DiffuseMap, texCoords);
#endif
#if defined(USE_VORONOI_FRACTURING) && defined(PER_PIXEL_LIGHTING)
	float stoneFade = 1.0 - smoothstep(200.0 * 200.0, 390.0 * 390.0, dot(var_ViewDir.xyz, var_ViewDir.xyz));
	vec2 stoneUVdx = dFdx(texCoords);
	vec2 stoneUVdy = dFdy(texCoords);
	vec2 stoneSlope = vec2(0.0);
	if (stoneFade > 0.0)
	{
		vec3 relief = textureGrad(u_VoronoiHeight, texCoords, stoneUVdx, stoneUVdy).rgb;
		stoneSlope = (relief.gb * 255.0 - 128.0) * ((24.0 / 127.0) * 0.014);
		stoneSlope *= stoneFade / max(1.0, 6.0 * length(stoneSlope));
		diffuse.rgb *= 1.0 - 0.22 * relief.r * stoneFade;
	}
#endif
	diffuse.a *= var_Color.a;
#if defined(USE_ALPHA_TEST)
	if (u_AlphaTestType == ALPHA_TEST_GT0)
	{
		if (diffuse.a == 0.0)
			discard;
	}
	else if (u_AlphaTestType == ALPHA_TEST_LT128)
	{
		if (diffuse.a >= 0.5)
			discard;
	}
	else if (u_AlphaTestType == ALPHA_TEST_GE128)
	{
		if (diffuse.a < 0.5)
			discard;
	}
	else if (u_AlphaTestType == ALPHA_TEST_GE192)
	{
		if (diffuse.a < 0.75)
			discard;
	}
	else if (u_AlphaTestType == ALPHA_TEST_E255)
	{
		if (diffuse.a < 1.00)
			discard;
	}
#endif
	if (u_WeatherImpactClass >= 0.0)
	{
		out_Color = vec4(u_WeatherImpactClass);
		out_Glow = vec4(0.0);
		return;
	}

#if defined(USE_LIGHTALL_DEBUG)
	// Semantic classification also covers unlit lightall and skybox programs.
	// Alpha testing and the weather-impact ID pass above retain their silhouettes.
	if (u_MaterialDebug.a >= 2.5)
	{
		out_Color = vec4(u_MaterialDebug.rgb, 1.0);
		out_Glow = vec4(0.0);
	#if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
	#endif
		return;
	}
#endif

#if defined(PER_PIXEL_LIGHTING)
  #if defined(USE_SILHOUETTE_POM)
	viewDir = pomViewDir;
  #else
	viewDir = var_ViewDir.xyz;
  #endif
	E = normalize(viewDir);
	L = var_LightDir.xyz;
  #if defined(USE_DELUXEMAP)
	L += (texture(u_DeluxeMap, lmCoords).xyz - vec3(0.5)) * u_EnableTextures.y;
  #endif
#endif

#if defined(USE_LIGHTMAP)
	vec4 lightmapColor = texture(u_LightMap, lmCoords);
#endif

#if defined(PER_PIXEL_LIGHTING)
	float attenuation;

  #if defined(USE_LIGHTMAP)
	lightColor	= lightmapColor.rgb * var_Color.rgb;
	ambientColor = vec3 (0.0);
	attenuation = 1.0;
  #elif defined(USE_LIGHT_VECTOR)
	lightColor	= u_DirectedLight * var_Color.rgb;
	ambientColor = u_AmbientLight * var_Color.rgb;
	attenuation = 1.0;
  #elif defined(USE_LIGHT_VERTEX)
	lightColor	= var_Color.rgb;
	ambientColor = vec3 (0.0);
	attenuation = 1.0;
  #endif

  #if defined(USE_ENTITY_GRID)
	#if defined(USE_ENTITY_GPU_GRID)
	EntityGridSample gridGpu;
	#endif
	#if defined(USE_ENTITY_GRID_L1)
	// the L1 probe: the dominant direction of its vector part, the directed light along it; the
	// ambient is completed once the normal is known, so that the diffuse equals the irradiance
	EntityProbeSample probe;
	bool useProbe = u_GridParams.z > 1.5;
	if (useProbe || u_GridScale.w > 9.5)
		probe = SampleEntityProbe(u_ViewOrigin - viewDir);
	vec3 probeLightColor = vec3(0.0);
	#endif
	EntityGridSample gridMulti;
	#if defined(USE_ENTITY_GPU_GRID) && !defined(USE_ENTITY_GRID_L1)
	if (u_GridParams.z > 1.5 || u_GridScale.w > 0.5)
		gridGpu = SampleEntityGrid(u_ViewOrigin - viewDir);
	#endif
	if ((u_GridParams.z > 0.5 && u_GridParams.z < 1.5) || u_GridScale.w > 0.5)
		gridMulti = SampleEntityMultiPoint((u_ViewOrigin - viewDir).z);
	#if defined(USE_ENTITY_GRID_L1)
	if (useProbe)
	{
		vec3 luma = probe.c1R * 0.2126 + probe.c1G * 0.7152 + probe.c1B * 0.0722;
		float lumaLength = length(luma);
		L = lumaLength > 1e-6 ? luma / lumaLength : vec3(0.0, 0.0, 1.0);
		probeLightColor = 2.0 * max(vec3(dot(probe.c1R, L), dot(probe.c1G, L), dot(probe.c1B, L)), vec3(0.0));
		lightColor = probeLightColor * var_Color.rgb;
		ambientColor = probe.c0 * var_Color.rgb;
	}
	else
	#endif
	if (u_GridParams.z > 0.5)
	{
		#if defined(USE_ENTITY_GPU_GRID) && !defined(USE_ENTITY_GRID_L1)
		EntityGridSample selected = u_GridParams.z > 1.5 ? gridGpu : gridMulti;
		#else
		EntityGridSample selected = gridMulti;
		#endif
		L = selected.direction;
		lightColor = EntityGridDirectedCompatibility(selected.directed) * var_Color.rgb;
		ambientColor = EntityGridAmbientCompatibility(selected.ambient) * var_Color.rgb;
	}
  #endif
	float sqrLightDist = max(dot(L, L), 1e-12);

  #if defined(USE_SILHOUETTE_POM)
	// the base surface normal: shell walls face other directions
	vec3 vertexNormal = var_Normal.xyz * u_NormalScale.z;
  #else
	vec3 vertexNormal = mix(var_Normal.xyz, -var_Normal.xyz, float(gl_FrontFacing)) * u_NormalScale.z;
    if (u_FoliageTransmission.x > 0.5 || u_FoliageTransmission.w > 0.5)
        vertexNormal = ThinLeafShadingNormal(var_Normal.xyz);
  #endif
	#if defined(USE_GGX_SPECULAR_AA)
	float normalMapMipVariance;
	N = CalcNormal(vertexNormal, var_Tangent, texCoords, normalMapMipVariance);
	#else
	N = CalcNormal(vertexNormal, var_Tangent, texCoords);
	#endif
	#if defined(USE_BEVEL_NORMALS)
	if (u_BevelStrength > 0.0 && !R_CompareOriginal(RC_BEVELNORMALS))
	{
		// The atlas contains a model-space normal delta with exact neutral 128.
		// Static world only: no model transforms, no geometry/depth changes.
		vec3 delta = (texture(u_BevelNormalMap, var_TexCoords.zw).rgb * 255.0 - 128.0) / 63.5;
		vec3 base = normalize(vertexNormal);
		delta *= dot(base, var_Normal.xyz) < 0.0 ? -1.0 : 1.0;
		vec3 bevel = normalize(base + delta);
		// Shortest-arc rotation preserves the material normal map's detail.
		vec3 axis = cross(base, bevel);
		N = normalize(N + cross(axis, N) + cross(axis, cross(axis, N)) / max(1.0 + dot(base, bevel), 1e-4));
	}
	#endif
	#if defined(USE_VORONOI_FRACTURING)
	if (stoneFade > 0.0)
	{
		vec3 bitangent = var_Tangent.w * cross(vertexNormal, var_Tangent.xyz);
		vec3 slope = stoneSlope.x * var_Tangent.xyz + stoneSlope.y * bitangent;
		N = normalize(N - (slope - N * dot(slope, N)));
	}
	#endif
	#if defined(USE_DETAIL_TEXTURE)
	// r_detailTextureSynthesisCompare 1: no detail left of the split line
	vec4 detail = R_CompareOriginal(RC_DETAILTEXTURE) ? vec4(0.0) : SampleMaterialDetail(texCoords, length(viewDir));
	if (dot(detail.xy, detail.xy) > 0.0)
		N = ComposeDetailNormal(N, vertexNormal, var_Tangent, detail.xy * u_DetailTextureParams.z);
	#endif
	int materialType = int(g_MaterialModel.x + 0.5);
	vec3 materialT = var_Tangent.xyz - N * dot(N, var_Tangent.xyz);
	if (dot(materialT, materialT) < 1e-8)
		materialT = abs(N.z) < 0.999 ? cross(vec3(0.0, 0.0, 1.0), N) : vec3(1.0, 0.0, 0.0);
	materialT = normalize(materialT);
	float tangentSign = var_Tangent.w < 0.0 ? -1.0 : 1.0;
	vec3 materialB = normalize(cross(N, materialT)) * tangentSign;
	float materialMask = materialType == 0 ? 0.0 : 1.0;
	if (g_MaterialModel.y > 0.5)
	{
		vec3 materialMap = texture(u_SkinMaskMap, texCoords).rgb;
		vec2 direction = materialMap.rg * 2.0 - 1.0;
		if (dot(direction, direction) > 1e-4)
			materialT = normalize(materialT * direction.x + materialB * direction.y);
		materialMask = materialMap.b;
		materialB = normalize(cross(N, materialT)) * tangentSign;
	}
	L /= sqrt(sqrLightDist);
  #if defined(USE_ENTITY_GRID) && defined(USE_ENTITY_GRID_L1)
	if (useProbe)
	{
		// ambient + directed * max(N.L, 0) == the L1 irradiance; the LDR minimum light as the
		// legacy grid (RF_MINLIGHT / RF_MORELIGHT)
		vec3 irradiance = EntityProbeIrradiance(probe, N);
		vec3 ambientPart = max(irradiance - probeLightColor * max(dot(N, L), 0.0), vec3(0.0));
		if (u_GridScale.z < 0.5)
			ambientPart = max(ambientPart, u_GridParams.w > 0.5 ? EntityGridSRGBDecode(u_GridMinimum.rgb) : u_GridMinimum.rgb);
		ambientColor = ambientPart * var_Color.rgb;
	}
  #endif

  #if defined(USE_SKIN_SSS)
	g_skinScatter = u_SkinParams.x;
	if (g_skinScatter > 0.0)
	{
		if (u_SkinParams.y > 0.5)
			g_skinScatter *= texture(u_SkinMaskMap, texCoords).r;
		// r_skinSSSCompare: left half without the wrap / transmission
		bool skinLeft = gl_FragCoord.x < u_SkinParams.z;
		g_skinWrap = skinLeft ? vec3(0.0) : u_SkinWrap.rgb * g_skinScatter;
		g_skinTransmission = skinLeft ? 0.0 : u_SkinWrap.w * g_skinScatter;
	}
  #endif

  #if defined(USE_WETNESS)
	// Rain wetness: changes only the material inputs (normal here, albedo and
	// roughness below), before any lighting, so direct light, dynamic lights,
	// cubemap IBL, SSR and SSGI all see the same wet material.
	float rainExposure = 0.0;
	#if defined(USE_WETNESS_PERSISTENCE)
	float waterAmount = 0.0;
	#endif
	float wetness = 0.0;
#if defined(USE_WEATHER_WET_FILM)
	float filmDetailFlatten = 0.0;
	float filmLevel = 0.0;
#endif
	float waterContact = 0.0;
	float puddleSlope = 0.0;
	float puddleField = 0.0;
	float puddle = 0.0;
	float puddleEdge = 0.0;
	float puddleMacro = 0.0;
	float puddleMacroEdge = 0.0;
	float puddleDepth = -1.0;	// material depth of the height aware path, < 0: none
	vec4 puddleRegions = vec4(1.0, 0.0, 0.0, 0.0); // dry, damp fringe, thin film, standing water
	float puddleDarkening = 0.0;
	vec3 ripple = vec3(0.0);	// ungated rings: height, world slope
	float rippleMask = 0.0;
	vec2 rippleSlope = vec2(0.0);	// the slope applied to N
	float runoff = 0.0;			// water film / streak mask
	float runoffCore = 0.0;		// stream centres
	float runoffTrail = 0.0;	// retained static-world stream channels
	float runoffTrailMemory = 0.0; // temporal envelope from persistent wetness A
	float runoffW = 0.0;		// slope class weight: 1 - puddle slope, no down facing
	float runoffExposure = 0.0;	// rain exposure with the wall probe
	vec3 runoffFlow = vec3(0.0);	// gravity projected on the surface
	vec3 runoffField = vec3(0.0);	// live film/core + static trail channel
#if defined(USE_WEATHER_WET_FILM)
	if (u_WetnessParams2.y > 0.0 && (u_WetnessParams.x > 0.0 || u_WetnessParams2.z == 1.0))
	{
		rainExposure = ComputeRainExposure(u_ViewOrigin - viewDir, normalize(vertexNormal), u_WetnessParams2.y);
		if (!R_CompareOriginal(RC_WETNESS))
			wetness = rainExposure * max(u_WetnessParams.x, 0.0);
	}
	if (u_WaterContact[0].x > 0.0 && !R_CompareOriginal(RC_WATERSHORELINE))
	{
		waterContact = ComputeWaterContact(u_ViewOrigin - viewDir);
		wetness = max(wetness, waterContact * u_WaterContact[0].x);
	}
	wetness = clamp(wetness, 0.0, 1.0);
	if (wetness > 0.0)
	{
		vec3 substrateNormal = normalize(vertexNormal);
		filmDetailFlatten = WetFilmRamp(wetness, 0.45, 0.95) * u_WetnessParams.w;
		filmLevel = WetFilmRamp(wetness, 0.98, 1.0) *
			u_WetnessParams3.x * smoothstep(0.90, 0.98, substrateNormal.z);
		N = normalize(mix(mix(N, substrateNormal, filmDetailFlatten),
			vec3(0.0, 0.0, 1.0), filmLevel));
	}
#else
	// pixel footprint of the undisplaced surface, taken in uniform control flow
	vec2 rippleWorldXY = (u_ViewOrigin - var_ViewDir.xyz).xy;
	vec2 rippleDX = dFdx(rippleWorldXY);
	vec2 rippleDY = dFdy(rippleWorldXY);
	if (u_WetnessParams.x > 0.0 || u_WetnessParams2.z > 0.0 || u_WaterContact[0].x > 0.0)
	{
		vec3 wetGeoNormal = normalize(vertexNormal);
		if (u_WetnessParams.x > 0.0 || u_WetnessParams2.z == 1.0)
			rainExposure = ComputeRainExposure(u_ViewOrigin - viewDir, wetGeoNormal, u_WetnessParams2.y);
		// walls get about half the rain, faces pointing down none
		// (entities: most of the side, u_WetnessParams3.x)
		float facing = mix(u_WetnessParams3.x, 1.0, clamp(wetGeoNormal.z, 0.0, 1.0)) * step(-0.2, wetGeoNormal.z);
    #if defined(USE_WETNESS_PERSISTENCE)
		waterAmount = rainExposure * (u_WetnessParams3.w > 0.5 ?
			ComputePersistentWater(u_ViewOrigin - viewDir, wetGeoNormal) : 1.0);
		wetness = waterAmount * max(u_WetnessParams.x, 0.0) * facing;
    #else
		wetness = rainExposure * max(u_WetnessParams.x, 0.0) * facing;
    #endif
		// r_weatherWetnessCompare 1: dry left of the split line (puddles and runoff too)
		bool dryOriginal = R_CompareOriginal(RC_WETNESS);
		if (dryOriginal)
			wetness = 0.0;
		// r_waterShorelineCompare 1: no shoreline wet band left of the split line
		if (u_WaterContact[0].x > 0.0 && !R_CompareOriginal(RC_WATERSHORELINE))
		{
			waterContact = ComputeWaterContact(u_ViewOrigin - viewDir);
			wetness = max(wetness, waterContact * u_WaterContact[0].x);
		}
		N = normalize(mix(N, wetGeoNormal, wetness * u_WetnessParams.w));

		// Puddles: rain exposure x flat geometric normal x world noise x
		// world-only eligibility. The normal map is not used for the slope.
		puddleSlope = smoothstep(u_PuddleParams.z, u_PuddleParams.w, wetGeoNormal.z);
    #if defined(USE_WETNESS_PERSISTENCE)
		float exposureP = smoothstep(0.05, 0.65, waterAmount);
    #else
		float exposureP = smoothstep(0.5, 1.0, rainExposure);
    #endif
		bool puddleDebug = (u_WetnessParams2.z >= 5.0 && u_WetnessParams2.z <= 20.0) ||
			(u_WetnessParams2.z >= 33.0 && u_WetnessParams2.z <= 36.0);
		if (u_PuddleParams.x > 0.0 && ((wetness > 0.0 && puddleSlope * exposureP > 0.0) || puddleDebug))
		{
			puddleField = PuddleField((u_ViewOrigin - viewDir).xy * u_PuddleParams2.x);
			float t = 1.0 - u_PuddleParams.x;
			float gate = puddleSlope * exposureP * step(0.0, u_WetnessParams.x);
			puddleMacro = smoothstep(t, t + 0.06, puddleField) * gate;
			puddleMacroEdge = smoothstep(t - 0.10, t, puddleField) * gate;
			puddle = puddleMacro;
			puddleEdge = puddleMacroEdge;
			// smooth water surface: underlying detail fades in the core
			float flatten = max(puddle, puddleEdge * 0.5);
    #if defined(USE_PARALLAXMAP)
			// the real height field of the shaded (POM displaced) point decides
			// where inside the macro puddle the water stands
			if (u_PuddleHeight.y > 0.0)
			{
				puddleDepth = PuddleRelief(SampleMaterialDepth(u_NormalMap, texCoords, g_pom.gradX, g_pom.gradY));
				float basin = clamp((puddleField - (t - 0.10)) / 0.16, 0.0, 1.0);
				vec3 micro = PuddleMicro(basin, puddleDepth) * gate;
				puddleEdge = micro.x;
				puddle = micro.y;
				flatten = micro.z;
			}
    #endif
			// r_weatherPuddlesCompare 1: no puddles left of the split line
			if (dryOriginal || R_CompareOriginal(RC_PUDDLES))
				puddle = puddleEdge = flatten = 0.0;
			if (u_PuddleParams2.y > 0.5)
			{
				// The existing masks still own placement.  Split only their
				// response: the cumulative edge becomes damp on the outside and
				// thin film toward the core; the inner mask remains standing water.
				float standing = clamp(puddle, 0.0, 1.0);
				float fringe = max(clamp(puddleEdge, 0.0, 1.0) - standing, 0.0);
				float filmShare = smoothstep(0.25, 0.80, clamp(puddleEdge, 0.0, 1.0));
				float film = fringe * filmShare;
				float damp = fringe - film;
				puddleRegions = vec4(max(1.0 - damp - film - standing, 0.0), damp, film, standing);
				// Damp material keeps its relief.  A shallow film only partly
				// levels it; the water core reaches the geometric macro normal.
				flatten = clamp(0.35 * film + standing, 0.0, 1.0);
			}
			N = normalize(mix(N, wetGeoNormal, flatten));

			// Tilt standing water only. The fringe blends back to the undisturbed film.
			bool rippleDebug = u_WetnessParams2.z >= 17.0 && u_WetnessParams2.z <= 20.0;
			if (u_PuddleRipple.x > 0.0 && !R_CompareOriginal(RC_PUDDLERIPPLES) &&
				(puddle > 0.30 || rippleDebug))
			{
				ripple = PuddleRainRipples(rippleWorldXY, rippleDX, rippleDY);
				rippleMask = smoothstep(0.30, 0.88, puddle);
				rippleSlope = ripple.yz * (u_PuddleRipple.x * rippleMask);
				// height field normal (-dh/dx, -dh/dy, 1), kept in the water plane
				vec3 tilt = vec3(-rippleSlope, 0.0);
				N = normalize(N + tilt - wetGeoNormal * dot(wetGeoNormal, tilt));
			}
		}

		// Filter the wind ripples before the projected wavelength becomes subpixel.
		if (u_RainFlow.z > 0.0 && wetness > 0.0 && wetGeoNormal.z > 0.5)
		{
			vec2 wind = u_RainFlow.xy / (1.0 + length(u_RainFlow.xy));
			vec2 q = rippleWorldXY - wind * (u_RainFlow.w * 42.0);
			float fade = 1.0 - smoothstep(0.7, 3.0, max(length(rippleDX), length(rippleDY)));
			vec2 waves = vec2(PuddleValueNoise(q * 0.71), PuddleValueNoise(q * 0.93 + 31.7)) - 0.5;
			vec3 tilt = vec3(waves, 0.0) * (0.12 * wetness * fade * u_RainFlow.z);
			N = normalize(N + tilt - wetGeoNormal * dot(wetGeoNormal, tilt));
		}

		// Runoff: where puddles fade out with the slope, a film runs down.
		// Classes blend smoothly: up facing flat -> puddle (puddleSlope),
		// sloped / near vertical -> runoff (the exact complement), down
		// facing -> fading out to none on ceilings.
		const vec3 gravity = vec3(0.0, 0.0, -1.0);
		runoffFlow = gravity - wetGeoNormal * dot(gravity, wetGeoNormal);
		float flowLength = length(runoffFlow);
		runoffFlow = flowLength > 0.05 ? runoffFlow / flowLength : vec3(0.0);
		runoffW = (1.0 - smoothstep(u_PuddleParams.z, u_PuddleParams.w, wetGeoNormal.z)) *
			smoothstep(0.05, 0.2, flowLength) * smoothstep(-0.35, 0.05, wetGeoNormal.z);
		bool runoffDebug = (u_WetnessParams2.z >= 21.0 && u_WetnessParams2.z <= 26.0) ||
			u_WetnessParams2.z == 41.0 || u_WetnessParams2.z == 42.0;
		if (u_RunoffParams.x > 0.0 && ((u_WetnessParams.x > 0.0 && runoffW > 0.0) || runoffDebug))
		{
			vec3 worldPosition = u_ViewOrigin - viewDir;
			// The weather map is top down: vertical rain on up facing
			// surfaces. A steep face also tests a column a little further out
			// (r_weatherRunoffProbe, <= 32 units): an exterior wall next to open sky
			// counts as exposed, a wall under a deeper roof stays dry.
    #if defined(USE_WETNESS_PERSISTENCE)
			runoffExposure = waterAmount;
			if (u_WetnessParams3.w > 0.5)
				runoffTrailMemory = ComputePersistentRunoffTrail(worldPosition) * rainExposure;
    #else
			runoffExposure = rainExposure;
    #endif
			float steep = 1.0 - smoothstep(0.35, 0.7, wetGeoNormal.z);
			if (u_RunoffParams.w > 0.0 && steep > 0.0 && runoffExposure < 1.0)
			{
				vec3 probePosition = worldPosition + wetGeoNormal * u_RunoffParams.w;
				float probeExposure = ComputeRainExposure(worldPosition, wetGeoNormal, u_RunoffParams.w);
			#if defined(USE_WETNESS_PERSISTENCE)
				if (u_WetnessParams3.w > 0.5)
				{
					runoffTrailMemory = max(runoffTrailMemory, steep * probeExposure *
						ComputePersistentRunoffTrail(probePosition));
					probeExposure *= ComputePersistentWater(worldPosition + wetGeoNormal * u_RunoffParams.w, wetGeoNormal);
				}
			#endif
				runoffExposure = max(runoffExposure, steep * probeExposure);
			}
			// windward faces run a little more, leeward ones less
			vec2 windDir = u_RunoffParams2.xy / max(length(u_RunoffParams2.xy), 1e-6);
			float windward = 1.0 + u_RunoffParams2.z * dot(-windDir, wetGeoNormal.xy);
			float gate = runoffW * smoothstep(0.25, 0.9, runoffExposure) * windward *
				u_RunoffParams.x * step(0.0, u_WetnessParams.x);
			float trailGate = runoffW * runoffTrailMemory * windward *
				u_RunoffParams.x * step(0.0, u_WetnessParams.x);
			if (gate > 0.0 || trailGate > 0.0 || u_WetnessParams2.z == 25.0 ||
				u_WetnessParams2.z == 42.0)
				runoffField = RunoffPattern(worldPosition, wetGeoNormal);
			runoff = clamp(runoffField.x * gate, 0.0, 1.0);
			runoffCore = clamp(runoffField.y * gate, 0.0, 1.0);
			runoffTrail = clamp(runoffField.z * trailGate, 0.0, 1.0);
			runoff = max(runoff, runoffTrail);
			runoffCore = max(runoffCore, runoffTrail);
			// r_weatherRunoffCompare 1: no runoff left of the split line
			if (dryOriginal || R_CompareOriginal(RC_RUNOFF))
				runoff = runoffCore = runoffTrail = 0.0;
			// the film smooths the surface detail, most in the streams
			N = normalize(mix(N, wetGeoNormal, 0.4 * runoff + 0.4 * runoffCore));
			// a film is wet surface: the material response below (darkening,
			// roughness, per class) applies to it
			wetness = max(wetness, runoff);
		}
	}
#endif // USE_WEATHER_WET_FILM
  #endif

	// screen-space AO (r), sun contact shadow (g) and GTAO bent normal (ba) of
	// this view
	float AO = 1.0;
	float contactShadow = 1.0;
	#if defined (USE_SSAO)
	vec2 windowTex = gl_FragCoord.xy / r_FBufScale;
	vec4 screenAO = texture(u_SSAOMap, windowTex);
	AO = screenAO.r;
	contactShadow = screenAO.g;
	#if defined(USE_SILHOUETTE_POM)
	// contact shadows march the displaced depth: hard black grooves on shells
	// (r_sunShadowMode 2: the channel also holds the traced sun, which the shell keeps)
	#if defined(USE_RT_SHADOWS)
	if (pomShell && u_PomFade.w < 0.5 && u_ViewInfo.w < 0.5)
	#else
	if (pomShell && u_PomFade.w < 0.5)
	#endif
		contactShadow = 1.0;
	#endif
	#endif
	float cascadeShadow = 1.0;
	#if defined(USE_SHADOWMAP) && defined(USE_SHADOWS2)
	SunCascadeResult sunInfo;
	#endif
	#if defined(USE_PARALLAXMAP)
	float pomSunShadow = 1.0;
	#endif

  #if defined(USE_SHADOWMAP)
	vec3 primaryLightDir = normalize(u_PrimaryLightOrigin.xyz);
	float NPL = clamp(dot(N, primaryLightDir), 0.0, 1.0);
	#if defined(USE_SILHOUETTE_POM)
	// shell hits look the shadow map up above their own relief
	vec3 shadowViewDir = viewDir;
	if (pomShell && pomHit.hit)
		shadowViewDir = u_ViewOrigin - PomShadowLookupPosition(pomHit.position, pomHit.depth,
			var_PomShell.y, g_pom.N, primaryLightDir);
	#endif
	#if defined(USE_SHADOWS2)
	vec3 geometricNormal = normalize(vertexNormal);
	// A two-sided leaf receiver must be biased toward the source even when
    // viewed from its underside. Otherwise its own triangles shadow it.
    if (u_FoliageTransmission.x > 0.5)
        geometricNormal *= dot(geometricNormal, primaryLightDir) < 0.0 ? -1.0 : 1.0;
    float geometricNPL = clamp(dot(geometricNormal, primaryLightDir), 0.0, 1.0);
	#if defined(USE_RT_SHADOWS)
	// the traced sun of this view is in contactShadow (screen AO map, g)
	g_ShadowLayerBase = u_ViewInfo.w > 0.5 ? 3 : 0;
	g_RtSunOnly = u_ViewInfo.w > 1.5;
	#endif
	#if defined(USE_SILHOUETTE_POM)
	sunInfo = sunShadowModern(shadowViewDir, geometricNormal, geometricNPL, u_ShadowPcss.x);
	#else
	sunInfo = sunShadowModern(viewDir, geometricNormal, geometricNPL, u_ShadowPcss.x);
	#endif
	cascadeShadow = sunInfo.visibility;
	#else
	vec3 normalBias = vertexNormal * (1.0 - NPL);
    if (u_FoliageTransmission.x > 0.5)
        normalBias = normalize(vertexNormal) * (dot(vertexNormal, primaryLightDir) < 0.0 ? -1.0 : 1.0) *
            (1.0 - abs(dot(normalize(vertexNormal), primaryLightDir)));
	#if defined(USE_SILHOUETTE_POM)
	cascadeShadow = sunShadow(u_ViewOrigin, shadowViewDir, normalBias, u_ShadowMap);
	#else
	cascadeShadow = sunShadow(u_ViewOrigin, viewDir, normalBias, u_ShadowMap);
	#endif
	#endif
	// clouds between the surface and the sun (r_cloudShadows): part of the sun visibility, so it applies
	// wherever the sun shadow does (r_sunlightMode 1 lightmap modulation, 2 direct sun)
	#if defined(USE_CLOUD_SHADOWS)
	cascadeShadow *= CloudShadow(u_ViewOrigin - viewDir);
	#endif
	#if defined(USE_SMOKE_SUN_SHADOWS)
	float sunSmoke = SmokeSunShadow(u_ViewOrigin - viewDir);
	cascadeShadow *= sunSmoke;
	#endif
	// contact shadows only refine the near field of the cascaded shadow map
	float shadowValue = cascadeShadow * contactShadow * NPL;
	#if defined(USE_PARALLAXMAP)
	// POM self shadow: part of the sun visibility, so it applies wherever the
	// sun shadow does (r_sunlightMode 1 lightmap modulation, 2 direct sun)
	pomSunShadow = GetPomSelfShadow(PomSunDirection(primaryLightDir));
	shadowValue *= pomSunShadow;
	#endif
	#if defined(USE_ENTITY_SUN_SPLIT)
	// r_entitySunLight: the visibility of the analytic sun, its cosine is NL2
	// below. A view without the sun (no cascades of its own) leaves it unshadowed.
	bool entitySunSplit = u_EntitySun.w > 0.5;
	float entitySunVisibility = cascadeShadow * contactShadow;
	#if defined(USE_PARALLAXMAP)
	entitySunVisibility *= pomSunShadow;
	#endif
	entitySunVisibility = mix(1.0, entitySunVisibility, u_EnableTextures.z);
	#endif

	#if defined(USE_LIQUID_SUN)
	// inside a liquid (r_volumetricWater): the sun passed the liquid above the surface, rgb
	// transmittance and caustics (glsl/liquid_common.glsl). The pixel footprint is taken here, in
	// uniform control flow, for the caustic lod.
	vec3 liquidSun = vec3(1.0);
	{
		vec3 liquidPosition = u_ViewOrigin - viewDir;
		float liquidFootprint = length(fwidth(liquidPosition));
		if (u_LiquidSurface.x > 0.5)
		{
			float liquidPath;
			liquidSun = LiquidSunTransmittance(liquidPosition, primaryLightDir, liquidFootprint, liquidPath);
		}
	}
	#endif

  #if defined(USE_PHYSICAL_PBR)
	// Lightmaps, vertex light and entity grids are legacy measurements. They
	// enter the canonical scene scale once, after probe selection.
	lightColor *= u_PBRParams.z;
	ambientColor *= u_PBRParams.z;
  #endif

    #if defined(SHADOWMAP_MODULATE)
	// Mode 1's primary colour is a shadow modulator, not radiance. Retain
	// the authored baked irradiance before its front-face cosine darkens it.
	vec3 foliageBakedSun = max(lightColor, ambientColor);
	vec3 ambientScale = mix(vec3(1.0), u_PrimaryLightAmbient, u_EnableTextures.z);
	#if defined(USE_LIGHT_VECTOR)
	// Algebraically the same as mix(1, mix(ambientScale, 1, visibility),
	// amount), but avoids a uniform-dependent branch in the largest grid
	// permutations. Older Intel GLSL compilers otherwise crash during startup.
	vec3 ambientSunVisibility = vec3(cascadeShadow * contactShadow);
	#if defined(USE_PARALLAXMAP)
	ambientSunVisibility *= pomSunShadow;
	#endif
	#if defined(USE_LIQUID_SUN)
	ambientSunVisibility *= liquidSun;
	#endif
	ambientColor *= mix(vec3(1.0), ambientScale,
		(R_CompareOriginal(RC_ENTITYSHADOWAMBIENT) ? 0.0 : u_AOParams2.w) * (vec3(1.0) - ambientSunVisibility));
	#endif
	#if defined(USE_ENTITY_SUN_SPLIT)
	if (entitySunSplit)
		ambientScale = vec3(1.0);
	#endif
	#if defined(USE_LIQUID_SUN)
	// the sunlit part of the lightmap passed the liquid too
	lightColor = mix(ambientScale * lightColor, lightColor, shadowValue * liquidSun);
	#else
	lightColor = mix(ambientScale * lightColor, lightColor, shadowValue);
	#endif
    #endif
  #endif

  #if defined(USE_LIGHTMAP) || defined(USE_LIGHT_VERTEX)
	ambientColor = lightColor;
	float surfNL = clamp(dot(vertexNormal, L), 0.0, 1.0);

	// Scale the incoming light to compensate for the baked-in light angle
	// attenuation.
	lightColor /= max(surfNL, 0.25);

	// Recover any unused light as ambient, in case attenuation is over 4x or
	// light is below the surface
	ambientColor = max(ambientColor - lightColor * surfNL, 0.0);
  #endif

  #if defined(USE_LIQUID_BAKED)
	// Modulate only the separated directed baked lobe. Ambient/IBL and emissive
	// are not focused. A real surface-driven result requires an actual dominant
	// direction (entity light vector/L1 probe or enabled deluxe map); baked mode
	// 2 may use the procedural vertical fallback for old lightmaps.
	if (u_LiquidSurface.x > 0.5 && u_LiquidCausticLights.z > 0.5)
	{
		bool liquidBakedDirection = false;
	#if defined(USE_LIGHT_VECTOR)
		liquidBakedDirection = true;
	#elif defined(USE_LIGHTMAP) && defined(USE_DELUXEMAP)
		liquidBakedDirection = u_EnableTextures.y > 0.5;
	#endif
		vec3 liquidPosition = u_ViewOrigin - viewDir;
		float liquidFootprint = length(fwidth(liquidPosition));
		lightColor *= LiquidBakedLightTransmittance(liquidPosition, L,
			liquidBakedDirection, liquidFootprint);
	}
  #endif

	// Lambert and Burley diffuse both contain 1 / PI. Compensate it here to
	// preserve Rend2's legacy lightmap, vertex-light and light-grid intensity.
	// Dynamic lights apply the same compensation to their diffuse term locally.
	lightColor *= M_PI;

	// Dont scale ambient as we dont compute lambertian diffuse for it
	// We dont compute it because cloth diffuse is dependent on NL
	// So we just skip this. Reconsider this again when more BRDFS are added

	vec3 materialDiffuse = diffuse.rgb;
#if defined(USE_PBR_DECALS)
	// Keep the authored framebuffer multiplier as the base. Only the
	// reflected specular term colors the filter itself.
	vec3 decalFilterColor = diffuse.rgb * var_Color.rgb;
#if defined(USE_LIGHTMAP)
	decalFilterColor *= lightmapColor.rgb;
#endif
#endif
	vec4 specular = vec4(1.0);
	// Material-facing roughness is perceptual. Legacy sources are converted
	// immediately after decode; only named BRDF helpers produce GGX alpha.
	float roughness = 0.99;
  #if defined(USE_SPECULARMAP)
  #if !defined(USE_SPECGLOSS)
    #if defined(USE_SILHOUETTE_POM)
	vec4 ORMS = textureGrad(u_SpecularMap, texCoords, g_pomGradX, g_pomGradY);
    #else
	vec4 ORMS = SSDM_SAMPLE(u_SpecularMap, texCoords);
    #endif
	// the original side of r_autoPBR(Roughness)Compare: no generated roughness map
	if (g_OriginalMaterial && u_CompareParams.x > 0.5)
		ORMS = vec4(1.0);
	ORMS.xyzw *= g_SpecularScale.zwxy;

	specular.rgb = mix(vec3(0.08) * ORMS.w, diffuse.rgb, ORMS.z);
	diffuse.rgb *= vec3(1.0 - ORMS.z);

	// r_autoPBRRoughness scales past 1 to keep the class mean (tr_autopbr.cpp)
	roughness = mix(0.01, 1.0, clamp(ORMS.y, 0.0, 1.0));
	if (g_PBRMaterial.x < 1.5 && g_PBRMaterial.y > 0.5)
		roughness = LegacyAlphaToPerceptualRoughness(roughness);
	AO = min(ORMS.x, AO);
  #else
    #if defined(USE_SILHOUETTE_POM)
	specular = textureGrad(u_SpecularMap, texCoords, g_pomGradX, g_pomGradY);
    #else
	specular = SSDM_SAMPLE(u_SpecularMap, texCoords);
    #endif
	specular.rgb *= g_SpecularScale.xyz;
	roughness = mix(1.0, 0.01, specular.a * (1.0 - g_SpecularScale.w));
	if (g_PBRMaterial.x < 1.5 && g_PBRMaterial.y > 0.5)
		roughness = LegacyAlphaToPerceptualRoughness(roughness);
  #endif
  #endif
	// Public material domain from this point onward: perceptual roughness.
  #if defined(USE_DETAIL_TEXTURE)
	roughness += clamp(detail.z * u_DetailTextureParams.w, -0.18, 0.18);
  #endif
	roughness = clamp(roughness, 0.0, 1.0);
	if (materialType != 0 && materialMask > 0.0)
	{
		// Both models are dielectrics.  Restore diffuse energy if an authored
		// packed map accidentally marked the covered texels as metallic.
		diffuse.rgb = mix(diffuse.rgb, materialDiffuse, materialMask);
		specular.rgb = mix(specular.rgb, vec3(0.04), materialMask);
	}

  #if defined(USE_DETAIL_TEXTURE)
	// Color detail belongs to the diffuse lobe, after the authored metalness
	// split. The resulting conductor F0 is independent of the detail color.
	diffuse.rgb *= 1.0 + detail.w * u_DetailTextureColor;
  #endif

  #if defined(USE_WETNESS)
    #if defined(USE_WEATHER_WET_FILM)
	if (wetness > 0.0)
	{
		float metal = u_WetnessParams3.w;
      #if defined(USE_SPECULARMAP) && !defined(USE_SPECGLOSS)
		metal = clamp(ORMS.z, 0.0, 1.0);
      #endif
		float porosity = u_WetnessParams3.y >= 0.0 ?
			u_WetnessParams3.y * u_WetnessParams.z : roughness * u_WetnessParams2.w;
		float absorption = WetFilmRamp(wetness, 0.0, 0.35) * porosity;
		// Recover the substrate color in the mixed-metal case. Diffuse is
		// already weighted by the dielectric fraction of the material.
		vec3 substrate = clamp(diffuse.rgb / max(1.0 - metal, 0.001), 0.0, 1.0);
		diffuse.rgb *= mix(vec3(1.0), substrate, absorption * (1.0 - metal));

		float filmStrength = u_WetnessParams.y;
		roughness = mix(roughness, 0.10, WetFilmRamp(wetness, 0.20, 1.0) * filmStrength);
		specular.rgb = mix(specular.rgb, vec3(0.0204),
			WetFilmRamp(wetness, 0.25, 0.50) * filmStrength * (1.0 - metal));
		AO = mix(AO, 1.0, WetFilmRamp(wetness, 0.45, 0.95) * filmStrength);
		if (u_PrecipitationOptics[2].w > 0.5)
		{
			diffuse.rgb *= mix(vec3(1.0), u_PrecipitationOptics[0].rgb, wetness);
			specular.rgb *= mix(vec3(1.0), u_PrecipitationOptics[0].rgb, 0.12 * wetness);
		}
	}
    #else
	if (wetness > 0.0)
	{
		// a water film darkens porous (rough, dielectric) albedo and smooths
		// the surface; F0 is kept: dielectrics stay dielectric, metals metal.
		// diffuse is already (1 - metal) scaled on the ORMS path.
		// generic class: physical porosity from the material; other classes
		// (cloth, armor, ...) use their darkening as is
		float porosity = roughness;
    #if defined(USE_SPECULARMAP) && !defined(USE_SPECGLOSS)
		porosity *= 1.0 - ORMS.z;
    #endif
		porosity = mix(1.0, porosity, u_WetnessParams3.y);
		diffuse.rgb *= 1.0 - wetness * u_WetnessParams.z * porosity;
		roughness = mix(roughness, max(roughness * u_WetnessParams.y, 0.08), wetness);
		if (u_PrecipitationOptics[2].w > 0.5)
		{
			// Thin liquid transmission: deliberately close to neutral so the
			// substrate remains visible instead of becoming coloured paint.
			diffuse.rgb *= mix(vec3(1.0), u_PrecipitationOptics[0].rgb, wetness);
			specular.rgb *= mix(vec3(1.0), u_PrecipitationOptics[0].rgb, 0.12 * wetness);
		}
	}
	if (runoffCore > 0.0)
	{
		// running streams: a thicker, smoother film than the wet surface
		// around them (F0 kept, no tint, no emission)
		roughness = mix(roughness, max(roughness * 0.5, 0.06), runoffCore);
		diffuse.rgb *= 1.0 - 0.08 * runoffCore;
		if (u_PrecipitationOptics[2].w > 0.5)
			diffuse.rgb *= mix(vec3(1.0), u_PrecipitationOptics[2].rgb, runoffCore);
	}
	if (puddleEdge > 0.0)
	{
		float metal = 0.0;
    #if defined(USE_SPECULARMAP) && !defined(USE_SPECGLOSS)
		metal = ORMS.z;
    #endif
		if (u_PuddleParams2.y > 0.5)
		{
			// Four continuous material responses.  The damp fringe is kept
			// safely rough, while the film is smooth enough for the existing
			// dielectric Fresnel/IBL/SSR path without becoming a mirror edge.
			float dryRough = roughness;
			float dampRough = min(dryRough, max(dryRough * 0.82, 0.18));
			float filmRough = min(dryRough, max(u_PuddleParams2.w, u_PuddleParams.y));
			roughness = puddleRegions.x * dryRough + puddleRegions.y * dampRough +
				puddleRegions.z * filmRough + puddleRegions.w * u_PuddleParams.y;
			puddleDarkening = clamp((u_PuddleParams2.z * (puddleRegions.y + 0.65 * puddleRegions.z) +
				0.25 * puddleRegions.w) * (1.0 - metal), 0.0, 1.0);
			diffuse.rgb *= 1.0 - puddleDarkening;
			if (u_PrecipitationOptics[2].w > 0.5)
			{
				float liquid = puddleRegions.z + puddleRegions.w;
				diffuse.rgb *= mix(vec3(1.0), u_PrecipitationOptics[1].rgb, liquid);
				specular.rgb *= mix(vec3(1.0), u_PrecipitationOptics[1].rgb, 0.10 * liquid);
			}
		}
		else
		{
			// Legacy model.  Keep this branch unchanged when the master cvar is off.
			float fringeRough = min(roughness, mix(roughness, u_PuddleParams.y, 0.5));
			roughness = mix(roughness, fringeRough, puddleEdge);
			roughness = mix(roughness, u_PuddleParams.y, puddle);
			puddleDarkening = 0.25 * puddle * (1.0 - metal);
			diffuse.rgb *= 1.0 - 0.25 * puddle * (1.0 - metal);
			if (u_PrecipitationOptics[2].w > 0.5)
				diffuse.rgb *= mix(vec3(1.0), u_PrecipitationOptics[1].rgb, 0.35 * puddle);
		}
	}
    #endif
  #endif
	if (materialType == 1)
		roughness = mix(roughness, clamp(roughness, 0.25, 0.65), materialMask);
	else if (materialType == 2)
		roughness = mix(roughness, 0.08, materialMask);

	// Keep authored/material roughness for the Burley diffuse lobe.  Specular
	// AA filters only the GGX-family lobes and every downstream specular
	// consumer receives the same value (direct, sun, local/LTC, IBL and SSR).
  #if defined(USE_GGX_SPECULAR_AA)
	float materialRoughness = roughness;
	float shadingDerivativeVariance = NormalDerivativeVariance(N);
	float geometricDerivativeVariance = NormalDerivativeVariance(normalize(vertexNormal));
    #if defined(USE_WETNESS) && defined(USE_WEATHER_WET_FILM)
	float geometryWeight = 1.0 - filmLevel;
	float detailWeight = (1.0 - filmDetailFlatten) * geometryWeight;
	geometricDerivativeVariance *= geometryWeight * geometryWeight;
	normalMapMipVariance *= detailWeight * detailWeight;
    #endif
	// Separate the smooth geometric field from normal-map/weather detail.
	// Hard edges, silhouettes and invalid helper lanes can make geometric
	// derivatives arbitrarily large, so cap that term much more tightly.  The
	// residual still admits strongly perturbed normal maps without allowing a
	// triangle/UV discontinuity to turn the whole highlight matte.
	float geometricVariance = min(geometricDerivativeVariance, 0.01);
	float detailVariance = min(max(shadingDerivativeVariance -
		geometricDerivativeVariance, 0.0), 0.25);
	float normalVariance = g_SpecularAAParams.x * min(geometricVariance +
		detailVariance + min(normalMapMipVariance, 1.0), 1.0);
	float materialAlpha = PerceptualRoughnessToAlpha(roughness);
	float effectiveAlpha = FilterGgxAlphaVariance(materialAlpha, normalVariance);
	float effectiveRoughness = sqrt(effectiveAlpha);
	roughness = max(roughness, min(effectiveRoughness,
		min(1.0, roughness + g_SpecularAAParams.y)));
	effectiveAlpha = PerceptualRoughnessToAlpha(roughness);

    #if defined(USE_LIGHTALL_DEBUG)
	int specularAADebug = int(g_SpecularAAParams.z + 0.5);
	if (specularAADebug > 0)
	{
		float debugRoughness = specularAADebug == 1 ? materialRoughness :
			specularAADebug == 2 ? PerceptualRoughnessToAlpha(materialRoughness) :
			specularAADebug == 3 ? roughness :
			specularAADebug == 4 ? roughness - materialRoughness :
			specularAADebug == 5 ? normalVariance : effectiveAlpha;
		out_Color = vec4(vec3(debugRoughness), diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) || defined(USE_SSGI) || defined(USE_SKIN_SSS_BUFFER)
		SSRWriteNone(u_ViewOrigin - viewDir);
    #endif
		return;
	}
    #endif
  #endif

	// The DFG fetch is material/view state, not light state.  Reuse it for the
	// direct scaled lobe, LTC, cubemap and SSR.  Hair and eye are deliberately
	// excluded even though they reuse parts of the GGX implementation; cloth is
	// a separate Charlie lobe and water is a separate shader.
	float NE = abs(dot(N, E)) + 1e-5;
	vec3 envBrdf = vec3(0.0);
	vec3 energyCompensation = vec3(1.0);
  #if defined(USE_SPECULARMAP)
	envBrdf = texture(u_EnvBrdfMap, vec2(roughness, NE)).rgb;
    #if !defined(USE_CLOTH_BRDF)
	float standardMaterial = int(g_MaterialModel.x + 0.5) == 0 ? 1.0 : 0.0;
	// The diffuse / specular energy split belongs to r_brdfEnergyCompensation: 0 (and the original
	// side of r_brdfEnergyCompensationCompare) is Rend2's unpartitioned diffuse. Specular is unaltered.
	float standardEnergyPartition = g_PBRMaterial.z > 0.5 ? standardMaterial : 0.0;
	float standardCompensation = g_PBRMaterial.z * standardMaterial;
	energyCompensation = GgxEnergyCompensation(specular.rgb, envBrdf.rg,
		standardCompensation);
	vec3 viewDiffuseTransmission = GgxDirectionalDiffuseTransmission(
		specular.rgb, envBrdf.rg, energyCompensation, standardEnergyPartition);
	vec3 averageDiffuseTransmission = GgxAverageDiffuseTransmission(
		specular.rgb, roughness, g_PBRMaterial.z, standardEnergyPartition);
	vec3 indirectDiffuse = diffuse.rgb * viewDiffuseTransmission;
	vec3 transportDiffuse = diffuse.rgb * averageDiffuseTransmission;
    #endif
    #if defined(MODEL_SPECULAR_FIT)
	// r_modelSpecularFit: stock model textures are painted with their folds and
	// shadows and decode to 1-2% albedo, less than the 4% every dielectric
	// reflects: rough cloth turns into its own grey gloss, and skin (0.17 here,
	// 0.35 and more in reality) looks wrapped in film. Treat the darkness
	// as painted occlusion of the lobe. Metals (F0 above dielectrics) keep it.
	{
		float dielectric = 1.0 - smoothstep(0.08, 0.2, max(specular.r, max(specular.g, specular.b)));
		float paint = clamp(dot(materialDiffuse, vec3(0.2126, 0.7152, 0.0722)) / 0.30, 0.1, 1.0);
		float rough = smoothstep(0.35, 0.6, roughness);
		energyCompensation *= mix(1.0, paint, dielectric * rough);
	}
    #endif
  #endif
	#if !defined(USE_SPECULARMAP) || defined(USE_CLOTH_BRDF)
	vec3 indirectDiffuse = diffuse.rgb;
	vec3 transportDiffuse = diffuse.rgb;
	vec3 viewDiffuseTransmission = vec3(1.0);
	vec3 averageDiffuseTransmission = vec3(1.0);
	float standardEnergyPartition = 0.0;
	#endif

	// Environment reflections. Legacy application: the F0 term is scaled by AO
	// and the cubemap brightness follows the AO'd lighting (kept bit exact for
	// A/B). Indirect-only: the whole IBL result is scaled by the specular
	// occlusion, the cubemap brightness follows the unoccluded lighting.
	vec3 specularAO = specular.rgb * AO;
	float specOcclusion = 1.0;
	bool unoccludedIBL = false;
	#if defined(USE_SABER_GRID) && !defined(USE_MD3_INSTANCING)
	// Same three heights as SampleEntityMultiPoint, evaluated after the
	// baked grid/probe selection and before ambient occlusion.
#ifdef USE_LIGHTSCENE_GRID
	vec3 bladeFill = vec3(0.0);
	if (u_GridMinimum.w == -0.5 && u_GridParams.y > 0.0)
	{
		float t = clamp(((u_ViewOrigin.z - viewDir.z - u_GridParams.x) * u_GridParams.y - 0.12) / 0.38, 0.0, 2.0);
		int a = min(int(t), 1);
		int b = a + 1;
		bladeFill = mix(vec3(u_GridAmbient[a].w, u_GridDirected[a].w, u_GridDirection[a].w),
			vec3(u_GridAmbient[b].w, u_GridDirected[b].w, u_GridDirection[b].w), t - float(a)) * var_Color.rgb;
	}
#endif // USE_LIGHTSCENE_GRID
	if (u_GridMinimum.w >= 0.0 && u_GridParams.y > 0.0)
	{
		float height = (u_ViewOrigin.z - viewDir.z - u_GridParams.x) * u_GridParams.y;
		float t = clamp((height - 0.12) / 0.38, 0.0, 2.0);
		int a = min(int(t), 1);
		int b = a + 1;
		vec3 low = vec3(u_GridAmbient[a].w, u_GridDirected[a].w, u_GridDirection[a].w);
		vec3 high = vec3(u_GridAmbient[b].w, u_GridDirected[b].w, u_GridDirection[b].w);
		ambientColor += mix(low, high, t - float(a)) * var_Color.rgb;
	}
	#endif
	#if defined(CHARACTER_SOURCES)
	// Apply after all legacy grid/minlight and blade-fill adjustments.
	if (CharacterReceiver())
	{
		lightColor = vec3(0.0);
		ambientColor = u_AmbientLight * var_Color.rgb;
		#if defined(USE_RECON_ENTITY_IRRADIANCE)
		if (u_GridMinimum.w < 0.0)
			ambientColor = ReflectedEntityLight(N, (u_ViewOrigin - viewDir).z) * var_Color.rgb;
		#endif
	}
	#endif
	vec3 unoccludedLighting = lightColor + ambientColor;
	// direction of indirect (environment) light: bent towards the unoccluded
	// directions by GTAO, never used for direct light
	vec3 indirectN = N;
#if defined(USE_SSAO)
	vec3 ambientVisibility = vec3(AO);
	bool indirectOnlyAO = u_AOParams.x == 1.0 ||
		(u_AOParams.x == 2.0 && gl_FragCoord.x >= u_AOParams.w);
	if (indirectOnlyAO)
	{
		// AO is the loss of indirect light: it attenuates ambient light, the
		// share of baked lighting that is indirect, and (as specular
		// occlusion) the environment reflections, never real-time direct
		// light (sun, dynamic lights, light grid directed light)
		if (u_AOParams2.z > 0.0)
		{
			// The bent normal comes from the depth buffer: add its offset from
			// the geometric normal to the (normal mapped) shading normal. Only
			// where the screen AO sees occlusion; views without GTAO sample
			// the white image (AO 1), so their ba is never used.
			float bentWeight = u_AOParams2.z * clamp((1.0 - screenAO.r) * 2.0, 0.0, 1.0);
			vec3 geometricN = normalize(vertexNormal);
			geometricN = dot(geometricN, E) < 0.0 ? -geometricN : geometricN;
			vec3 bentN = AODecodeBentNormal(screenAO.ba);
			indirectN = normalize(N + bentWeight * (bentN - geometricN));
		}
		if (u_AOParams.z > 0.0)
			ambientVisibility = AOMultiBounce(AO, diffuse.rgb);
		ambientColor *= ambientVisibility;
    #if defined(USE_LIGHTMAP) || defined(USE_LIGHT_VERTEX)
		lightColor *= mix(vec3(1.0), ambientVisibility, u_AOParams.y);
    #endif
		specularAO = specular.rgb;
		specOcclusion = AOSpecularOcclusion(N, E, indirectN, abs(dot(N, E)) + 1e-5, AO, roughness);
		unoccludedIBL = true;
	}
	else
#endif
	ambientColor *= AO;
	vec3 iblLighting = unoccludedIBL ? unoccludedLighting : lightColor + ambientColor;

	// The cubemap provides only an angular distribution. Keep the light-grid
	// ambient as the energy source; never add the captured world's full light.
	vec3 diffuseAmbientColor = ambientColor;
#if defined(USE_LIGHTALL_DEBUG)
	vec3 modelGrid = diffuseAmbientColor;
	vec3 modelProjection = vec3(0.0);
#endif
#if defined(USE_DIFFUSE_IBL) && defined(USE_LIGHT_VECTOR)
	vec3 probeIrradiance = vec3(0.0);
	vec3 directionalFactor = vec3(1.0);
	#if defined(USE_RECON_ENTITY_IRRADIANCE)
	if (g_DiffuseIBLParams.w > 0.5 && u_GridMinimum.w >= 0.0)
	#else
	if (g_DiffuseIBLParams.w > 0.5)
	#endif
	{
		probeIrradiance = max(texture(u_DiffuseIrradianceMap, indirectN).rgb, vec3(0.0));
		vec3 averageIrradiance = max(texelFetch(u_ProbeAverageMap,
			ivec2(int(g_DiffuseIBLParams.z), 0), 0).rgb, vec3(0.0));
		float averageLuma = dot(averageIrradiance, vec3(0.2126, 0.7152, 0.0722));
		if (averageLuma > 1e-4)
		{
			// The sphere average of cosine-convolved radiance equals the
			// sphere average of radiance, so both textures have matching units.
			vec3 safeAverage = max(averageIrradiance, vec3(averageLuma * 0.05));
			directionalFactor = clamp(probeIrradiance / safeAverage,
				vec3(0.25), vec3(4.0));
		}
		diffuseAmbientColor *= mix(vec3(1.0), directionalFactor,
			clamp(g_DiffuseIBLParams.x, 0.0, 1.0));
	}
#endif

#if defined(USE_RECON_ENTITY_IRRADIANCE)
	if (u_GridMinimum.w < 0.0)
	{
		// Replace the complete grid diffuse and its synthetic directed specular
		// lobe. The independently sourced reflection, sun and dynamic passes
		// retain their original inputs.
		// Negative inverse spacing marks the two additional Ghoul2 samples.
		// Keep the independently projected sun, spot and blade fill unchanged.
		float heightGain = 1.0;
		if (u_GridMinimum.w == -0.5 && u_GridScale.y < 0.0)
		{
			float h = (u_ViewOrigin.z - viewDir.z - u_GridMinimum.y) * -u_GridScale.y;
			heightGain = mix(1.0, h < 0.0 ? u_GridMinimum.x : u_GridMinimum.z, min(abs(h), 1.0));
		}
		diffuseAmbientColor = ReflectedEntityLight(N, (u_ViewOrigin - viewDir).z) * var_Color.rgb * AO * heightGain;
#if defined(USE_LIGHTALL_DEBUG)
		modelGrid = diffuseAmbientColor;
#endif
#if defined(USE_OBJECT_DIRECT) && !defined(USE_MD3_INSTANCING)
		float layerMode = u_GridAmbient[0].w;
		// Full SH remains the fallback. Only replace it for a valid projection.
		if (u_GridMinimum.w == -0.5 && u_EmitterProbeParams.w < -0.5 && layerMode != 4.0)
		{
			vec3 P = u_ViewOrigin - viewDir;
			vec3 rgb = vec3(u_EmitterSH[0].w, u_EmitterSH[1].w, u_EmitterSH[2].w);
			vec3 dir = u_EmitterProbeParams.xyz;
			ObjectProjection projection = ObjectProjection(false, 0.0, 1.0);
#ifdef OBJECT_STABLE_SUN
			float directWeight = 1.0;
#endif
#ifdef OBJECT_DISK_PROJECTION
			vec3 primaryLightDir = vec3(u_ObjectDiskX, u_ObjectDiskY, u_ObjectDiskZ);
			SunCascadeResult sunInfo;
			sunInfo.objectCoverage = 0.0;
			sunInfo.objectVisibility = 0.0;
			sunInfo.cascade = 0.0;
			if (u_ViewInfo.w == -1.0 && u_EmitterProbeParams.w == -1.0)
			{
				vec3 geom = normalize(vertexNormal);
				sunInfo = sunShadowModern(viewDir, geom, max(dot(geom, primaryLightDir), 0.0), u_EmitterSH[3].w);
			}
#endif
#if (defined(USE_SHADOWMAP) || defined(OBJECT_DISK_PROJECTION)) && defined(USE_SHADOWS2) && !defined(USE_RT_SHADOWS)
			if (u_EmitterProbeParams.w == -1.0 && dot(dir, primaryLightDir) > 0.999999 &&
#ifdef OBJECT_SHARED_PROJECTION
				u_EnableTextures.z == 1.0 &&
#endif
				sunInfo.objectCoverage > 0.0 && u_ShadowDebug.x == 0.0)
			{
#ifdef OBJECT_STABLE_SUN
				directWeight = sunInfo.objectCoverage;
#endif
#if defined(OBJECT_STABLE_SUN) || defined(OBJECT_SUN_DISK)
				projection.visibility = sunInfo.objectVisibility;
#else
				projection.visibility = sunInfo.visibility;
#endif
				projection.valid = true;
				projection.coverage = sunInfo.objectCoverage;
			}
#endif
#if defined(USE_DSHADOWS)
			if (u_EmitterProbeParams.w <= -2.0)
			{
				int slot = int(-2.0-u_EmitterProbeParams.w);
				projection = ProjectObjectSpot(P, N, normalize(vertexNormal), length(viewDir), u_SpotShadowVP[slot], slot,
					u_EmitterProbeParams.xyz, vec4(u_EmitterSH[3].w,u_EmitterSH[4].w,u_EmitterSH[5].w,u_EmitterSH[6].w),
					vec2(u_EmitterSH[7].w,u_EmitterSH[8].w), layerMode, rgb, dir);
			}
#endif
#if (defined(USE_SHADOWMAP) || defined(OBJECT_DISK_PROJECTION)) && defined(USE_SHADOWS2) && defined(OBJECT_STABLE_SUN) && !defined(USE_RT_SHADOWS)
			if ((u_ShadowBlend.w == 1.0 || u_ShadowBlend.w == 4.0) && u_EmitterProbeParams.w == -1.0)
			{
				out_Color = vec4(float(dot(dir, primaryLightDir) > 0.999999), sunInfo.objectCoverage,
					projection.valid ? sunInfo.objectVisibility : 0.0, 1.0);
				if (u_ShadowBlend.w == 4.0)
					out_Color.rgb = projection.valid ? max(vec3(0.0), 1.0 - abs(vec3(0.0, 1.0, 2.0) - sunInfo.cascade)) : vec3(0.0);
				out_Glow = vec4(0.0);
				return;
			}
#endif
			// RX01 is a baked correction, not a projected shadow.
			if (layerMode == 0.0 && u_EmitterProbeParams.w == -1.5)
			{
				vec3 R = vec3(u_EmitterSH[3].w, u_EmitterSH[4].w, u_EmitterSH[5].w);
				vec3 U = vec3(u_EmitterSH[6].w, u_EmitterSH[7].w, u_EmitterSH[8].w);
				vec3 delta = dir-P;
				float response = 0.0, total = 0.0;
				for (int i=0; i<4; ++i)
				{
					vec3 ray = delta + (i<2 ? R : -R) + (i%2==0 ? U : -U);
					float inv = inversesqrt(max(dot(ray,ray), 0.0001));
					float weight = inv*inv*inv;
					response += weight*max(dot(N,ray)*inv,0.0);
					total += weight;
				}
				// Preserve the baked visibility and range attenuation.
				rgb *= dot(delta,cross(R,U)) < 0.0 ? response/max(total,1e-30) : 0.0;
				dir = N;
				projection.valid = true;
			}
			if (projection.valid)
			{
				vec3 residual = u_EmitterSH[0].rgb*0.282094792 +
					0.488602512*(-N.y*u_EmitterSH[1].rgb+N.z*u_EmitterSH[2].rgb-N.x*u_EmitterSH[3].rgb) +
					1.092548431*(N.x*N.y*u_EmitterSH[4].rgb-N.y*N.z*u_EmitterSH[5].rgb-N.x*N.z*u_EmitterSH[7].rgb) +
					0.315391565*(3.0*N.z*N.z-1.0)*u_EmitterSH[6].rgb +
					0.546274215*(N.x*N.x-N.y*N.y)*u_EmitterSH[8].rgb;
				if ((u_ShadowBlend.w == 2.0 || u_ShadowBlend.w == 3.0) && u_EmitterProbeParams.w == -1.0)
				{
					out_Color = vec4(u_ShadowBlend.w == 2.0 ? max(residual, vec3(0.0)) :
						rgb * projection.visibility * (max(dot(N, dir), 0.0) / M_PI), 1.0);
					out_Glow = vec4(0.0);
					return;
				}
				if (layerMode > 0.0)
				{
					vec3 full = ReflectedEntityLightRaw(N, P.z);
					vec3 delta = ObjectDirectDelta(projection, layerMode, full-residual,
						rgb*(max(dot(N,dir),0.0)/M_PI));
					diffuseAmbientColor = layerMode == 5.0 ? delta :
						max(vec3(0.0), full+delta) * var_Color.rgb * AO;
				}
				else
				{
					rgb *= projection.visibility;
					vec3 replaced = max(vec3(0.0), residual*heightGain+rgb*(max(dot(N,dir),0.0)/M_PI)) * var_Color.rgb * AO;
#ifdef OBJECT_STABLE_SUN
					diffuseAmbientColor = mix(diffuseAmbientColor, replaced, directWeight);
#else
					diffuseAmbientColor = replaced;
#endif
				}
			}
		}
#endif
#if defined(USE_OBJECT_SPOT_PAIR) && defined(USE_DSHADOWS) && !defined(USE_MD3_INSTANCING)
		if (u_GridMinimum.w == -0.5 && layerMode != 4.0 && (u_ObjectSpots[0].originSlot.w <= -2.0 || u_ObjectSpots[1].originSlot.w <= -2.0))
		{
			vec3 P = u_ViewOrigin-viewDir;
			vec3 geometricNormal = normalize(vertexNormal);
			float viewDistance = length(viewDir);
			vec3 full = layerMode == 5.0 ? vec3(0.0) : ReflectedEntityLightRaw(N, P.z);
			for (int i = 0; i < 2; ++i)
				full += ObjectSpotDelta(u_ObjectSpots[i], P, N, geometricNormal, viewDistance);
			diffuseAmbientColor = layerMode == 5.0 ? full : max(full,vec3(0.0)) * var_Color.rgb * AO;
		}
#endif
#ifdef USE_LIGHTSCENE_GRID
#if defined(USE_LIGHTALL_DEBUG)
		modelProjection = diffuseAmbientColor - modelGrid;
#endif
#if defined(USE_SABER_GRID) && !defined(USE_MD3_INSTANCING)
		if (u_GridMinimum.w == -0.5) diffuseAmbientColor += bladeFill * AO;
#endif
		// -0.5 owns diffuse only. Keep the legacy specular input.
		if (u_GridMinimum.w != -0.5)
#endif // USE_LIGHTSCENE_GRID
		lightColor = vec3(0.0);
	}
#endif
	#if defined(USE_EMITTER_PROBES)
	diffuseAmbientColor += MaterialEmitterLight(N, (u_ViewOrigin - viewDir).z) * var_Color.rgb * AO;
	#endif
	vec3  H  = normalize(L + E);
	float NL = clamp(dot(N, L), 0.0, 1.0);
	float LH = clamp(dot(L, H), 0.0, 1.0);

  #if defined(USE_GGX_SPECULAR_AA)
	vec3 directDiffuse = diffuse.rgb * GgxDirectDiffuseTransmission(specular.rgb,
		roughness, NL, g_PBRMaterial.z, standardEnergyPartition,
		viewDiffuseTransmission, averageDiffuseTransmission);
	vec3  Fd = CalcDiffuse(directDiffuse, NE, NL, LH, materialRoughness);
  #else
	vec3 directDiffuse = diffuse.rgb * GgxDirectDiffuseTransmission(specular.rgb,
		roughness, NL, g_PBRMaterial.z, standardEnergyPartition,
		viewDiffuseTransmission, averageDiffuseTransmission);
	vec3  Fd = CalcDiffuse(directDiffuse, NE, NL, LH, roughness);
  #endif
	vec3  Fs = vec3(0.0);

  #if defined(USE_SPECULARMAP)
  #if defined(USE_LIGHT_VECTOR)
	float NH = clamp(dot(N, H), 0.0, 1.0);
	float VH = clamp(dot(E, H), 0.0, 1.0);
	Fs = CalcMaterialSpecular(specular.rgb, energyCompensation, N, materialT, H, NH, NL, NE,
		LH, VH, roughness, materialMask);
  #endif

  #if ((defined(USE_LIGHTMAP) && defined(USE_DELUXEMAP)) || defined(USE_LIGHT_VERTEX)) && defined(r_deluxeSpecular)
	float NH = clamp(dot(N, H), 0.0, 1.0);
	float VH = clamp(dot(E, H), 0.0, 1.0);
	Fs = CalcMaterialSpecular(specular.rgb, energyCompensation, N, materialT, H, NH, NL, NE,
		LH, VH, roughness, materialMask) * r_deluxeSpecular;
  #endif
  #endif

#ifdef USE_LIGHTSCENE_GRID
#if defined(USE_LIGHT_VECTOR)
	if (u_GridMinimum.w == -0.5)
	{
		directDiffuse = vec3(0.0);
		Fd = vec3(0.0);
	}
#endif
#endif // USE_LIGHTSCENE_GRID
	vec3 reflectance = Fd + Fs;

#if defined(USE_SKIN_SSS)
	vec3 skinDirect = lightColor * Fd * (attenuation * SkinDiffuseNL(dot(N, L), NL)) +
		SkinTransmission(N, E, L, lightColor * attenuation, directDiffuse);
	g_skinDiffuse += skinDirect + diffuseAmbientColor * indirectDiffuse;
	out_Color.rgb  = skinDirect + lightColor * Fs * (attenuation * NL);
#else
	out_Color.rgb  = lightColor * reflectance * (attenuation * NL);
#endif
	out_Color.rgb += lightColor * attenuation * FoliageScattering(N, E, L, directDiffuse);
	vec3 ambientDiffuse = diffuseAmbientColor * indirectDiffuse;
    if (u_FoliageTransmission.w > 0.5)
    {
        vec3 leafBackAmbient = ambientColor;
      #if defined(USE_DIFFUSE_IBL) && defined(USE_LIGHT_VECTOR)
        if (g_DiffuseIBLParams.w > 0.5)
        {
            float leafViewHemisphere = smoothstep(-0.2, 0.2, dot(N, E));
            vec3 leafBackProbe = mix(probeIrradiance, max(texture(u_DiffuseIrradianceMap, -indirectN).rgb, vec3(0)), leafViewHemisphere);
            vec3 average = max(texelFetch(u_ProbeAverageMap, ivec2(int(g_DiffuseIBLParams.z), 0), 0).rgb, vec3(0));
            float luma = dot(average, vec3(0.2126, 0.7152, 0.0722));
            if (luma > 1e-4)
                leafBackAmbient *= mix(vec3(1), clamp(leafBackProbe /
                    max(average, vec3(luma * 0.05)), vec3(0.25), vec3(4)), clamp(g_DiffuseIBLParams.x, 0.0, 1.0));
        }
      #endif
      #if defined(USE_RECON_ENTITY_IRRADIANCE)
        if (u_GridMinimum.w < 0.0)
            leafBackAmbient = mix(ReflectedEntityLight(N, (u_ViewOrigin-viewDir).z),
                ReflectedEntityLight(-N, (u_ViewOrigin-viewDir).z), smoothstep(-0.2, 0.2, dot(N,E))) * var_Color.rgb * AO;
      #endif
        ambientDiffuse = ThinLeafAmbient(diffuseAmbientColor, leafBackAmbient, indirectDiffuse, texCoords);
    }
	out_Color.rgb += ambientDiffuse;
	g_energyDiffuse += lightColor * Fd * (attenuation * NL) + ambientDiffuse;
	g_energySpecular += lightColor * Fs * (attenuation * NL);
	if (materialType != 0)
		g_materialSpecular += lightColor * Fs * (attenuation * NL);

	// kept separately: r_forwardPlusDebug, later SSGI style consumers
	vec3 dynamicLight = CalcDynamicLightContribution(
  #if defined(USE_GGX_SPECULAR_AA)
		materialRoughness,
  #endif
		roughness, N, E, u_ViewOrigin,
		viewDir, NE, diffuse.rgb, specular.rgb, energyCompensation,
		standardEnergyPartition, viewDiffuseTransmission,
		averageDiffuseTransmission, materialT, materialMask, vertexNormal);
	if (FxGridReceiver())
	{
		vec3 fxDiffuse = StationaryFxIrradiance(N) * diffuse.rgb;
		fxDiffuse *= mix(vec3(1.0), viewDiffuseTransmission, standardEnergyPartition);
		dynamicLight += fxDiffuse;
		g_energyDiffuse += fxDiffuse;
#if defined(USE_SKIN_SSS)
		g_skinDiffuse += fxDiffuse;
#endif
	}
	out_Color.rgb += dynamicLight;
#if defined(USE_SSR)
	// one EnvBRDF lookup for the cubemap and the SSR weight
	vec3 iblWeight = SpecularIBLWeight(envBrdf, specularAO, energyCompensation);
	vec3 cubemapReflection = CalcIBLRadiance(roughness, N, E, u_ViewOrigin, viewDir, iblLighting) * iblWeight * specOcclusion;
	#if defined(CHARACTER_SOURCES)
	if (CharacterReceiver() && !CharacterSource(16))
		iblWeight = cubemapReflection = vec3(0.0);
	#endif
	out_Color.rgb += cubemapReflection;
	g_energySpecular += cubemapReflection;
	if (materialType != 0)
		g_materialSpecular += cubemapReflection;
  #if defined(USE_SPECULARMAP)
	out_SSRNormal = vec4(SSREncodeNormal(N), roughness, 1.0);
	// SSR hits are traced geometry, not occluded again (indirect-only: the
	// weight has no specular occlusion; ssr_composite removes the occluded
	// cubemap where SSR hits)
	vec3 ssrWeight = iblWeight;
	#if defined(USE_SSR_ROUGH_OCCLUSION)
	// ...but one mirror ray only knows the visibility of a narrow lobe. On a
	// rough surface it stands for the whole lobe, most of which a recess or a
	// face in baked shadow does not see: there the cubemap is darkened by the
	// lightmap luminance scale and the specular occlusion, while the ray finds
	// a sunlit floor and replaces the dark reflection with a bright one, in the
	// receiver speckles of the roughness map and cut where the ray leaves the
	// screen (light ghosts on shadowed walls that come and go as the view
	// turns). Rough surfaces keep the occlusion of the cubemap they replace.
	float ssrOcclusion = specOcclusion * g_iblLightingScale;
	ssrWeight *= mix(1.0, ssrOcclusion, smoothstep(0.15, 0.45, roughness));
	#endif
	out_SSRSpecular = vec4(sqrt(clamp(ssrWeight, 0.0, 1.0)), 0.0);
	out_SSRCubemap.rgb = cubemapReflection;
  #endif
#else
	vec3 iblSpecular = CalcIBLContribution(roughness, N, E, u_ViewOrigin,
		viewDir, NE, specularAO, envBrdf, energyCompensation, iblLighting) * specOcclusion;
	#if defined(CHARACTER_SOURCES)
	if (CharacterReceiver() && !CharacterSource(16))
		iblSpecular = vec3(0.0);
	#endif
	out_Color.rgb += iblSpecular;
	g_energySpecular += iblSpecular;
	if (materialType != 0)
		g_materialSpecular += iblSpecular;
#endif
#if defined(USE_SSGI)
	// The transport consumes effective diffuse reflectance: base color after
	// metalness, weather/substrate attenuation and average interface Fresnel.
	SSGIWriteReceiver(N, roughness, transportDiffuse);
#endif

  #if defined(USE_PRIMARY_LIGHT) || defined(USE_ENTITY_SUN_SPLIT)
  #if !defined(USE_PRIMARY_LIGHT)
	if (entitySunSplit)
  #endif
	{
	vec3  L2   = normalize(u_PrimaryLightOrigin.xyz);
	vec3  H2   = normalize(L2 + E);
	float NL2  = clamp(dot(N,  L2), 0.0, 1.0);
	float L2H2 = clamp(dot(L2, H2), 0.0, 1.0);
	float NH2  = clamp(dot(N,  H2), 0.0, 1.0);
	float VH2  = clamp(dot(E, H2), 0.0, 1.0);
	vec3 sunSpecular = CalcMaterialSpecular(specular.rgb, energyCompensation, N, materialT, H2, NH2,
		NL2, NE, L2H2, VH2, roughness, materialMask);
	vec3 sunAlbedo = diffuse.rgb * GgxDirectDiffuseTransmission(specular.rgb,
		roughness, NL2, g_PBRMaterial.z, standardEnergyPartition,
		viewDiffuseTransmission, averageDiffuseTransmission);
    #if defined(USE_GGX_SPECULAR_AA)
	vec3 sunDiffuse = CalcDiffuse(sunAlbedo, NE, NL2, L2H2, materialRoughness);
    #else
	vec3 sunDiffuse = CalcDiffuse(sunAlbedo, NE, NL2, L2H2, roughness);
    #endif
    #if defined(USE_SNOW_MATERIAL)
	if (u_SnowMaterial != 0)
	{
		// L2 points to the sun. The forward lobe follows the incoming ray (-L2).
		float lowSun = smoothstep(0.0, 0.08, L2.z) * (1.0 - smoothstep(0.18, 0.5, L2.z));
		float forward = max(dot(-L2, E), 0.0);
		// The squared lobe averages 1/8 over cosine-weighted views of a flat
		// surface at grazing incidence. Center it to redistribute diffuse light.
		// The sun path already weights by N.L in shadowValue and again at
		// accumulation. Relax one factor for the snow lobe and bound the gain
		// near the light horizon.
		float snowLobe = (forward * forward - 0.125) / max(NL2, 0.2);
		sunDiffuse *= 1.0 + 0.52 * lowSun * snowLobe;
	}
    #endif
    #if defined(USE_SKIN_SSS)
	reflectance = sunSpecular;
    #else
	reflectance = sunDiffuse + sunSpecular;
    #endif

    #if defined(USE_PHYSICAL_PBR)
    // C01: original diffuse already contains direct sun. A P06 exclusion
    // proof is required before adding any new diffuse, including characters.
    int sunPolicy = int(u_PrimaryLightRadius + 0.5);
    #if defined(USE_LIGHT_VECTOR)
    bool sunDiffuseAllowed = (sunPolicy & 4) != 0;
    #if defined(CHARACTER_SOURCES)
    // No original diffuse on this receiver, so no baked sun to subtract.
    sunDiffuseAllowed = sunDiffuseAllowed || CharacterReceiver();
    #endif
    #else
    bool sunDiffuseAllowed = (sunPolicy & 2) != 0;
    #endif
    if ((sunPolicy & 1) != 0 && !sunDiffuseAllowed) {
        reflectance = sunSpecular;
        #if defined(USE_SKIN_SSS)
        sunDiffuse = vec3(0.0);
        #endif
    }
    #endif

#ifdef USE_LIGHTSCENE_GRID
#if defined(USE_LIGHT_VECTOR)
	if (u_GridMinimum.w == -0.5)
	{
		sunDiffuse = vec3(0.0);
		reflectance = sunSpecular;
	}
#endif
#endif // USE_LIGHTSCENE_GRID
    #if defined(USE_ENTITY_SUN_SPLIT)
	#if defined(CHARACTER_SOURCES)
	if (CharacterReceiver())
	{
		// Visibility without N.L: the BRDF below already applies it once.
		#if defined(USE_PRIMARY_LIGHT)
		lightColor = u_PrimaryLightColor;
		#else
		lightColor = u_PrimaryLightRadius >= 1.0 ? u_PrimaryLightColor : u_EntitySun.rgb;
		#if defined(USE_PHYSICAL_PBR)
		if (u_PrimaryLightRadius < 1.0)
			lightColor *= u_PBRParams.z;
		#endif
		#endif
		lightColor *= entitySunSplit ? entitySunVisibility : 0.0;
	}
	else
	#endif
	if (entitySunSplit)
	{
		// the sun of the light grid: a legacy measurement like the grid light
		// above (the scene scale, the 1 / PI compensation of the diffuse)
		lightColor = u_EntitySun.rgb * var_Color.rgb * (M_PI * entitySunVisibility);
		#if defined(USE_PHYSICAL_PBR)
		lightColor *= u_PBRParams.z;
		#endif
	}
	else
    #endif
	{
	lightColor = u_PrimaryLightColor;
    #if defined(USE_SHADOWMAP)
	lightColor *= shadowValue;
    #endif
	}
    #if defined(USE_LIQUID_SUN)
	lightColor *= liquidSun;
    #endif

    #if defined(USE_SKIN_SSS)
	vec3 skinSun = lightColor * sunDiffuse * SkinDiffuseNL(dot(N, L2), NL2);
	g_skinDiffuse += skinSun;
	out_Color.rgb += skinSun + lightColor * reflectance * NL2;
    #else
	out_Color.rgb += lightColor * reflectance * NL2;
    #endif
	if (materialType != 0)
		g_materialSpecular += lightColor * sunSpecular * NL2;
	g_energyDiffuse += lightColor *
	#if defined(USE_SKIN_SSS)
		sunDiffuse * SkinDiffuseNL(dot(N, L2), NL2);
	#else
		(reflectance - sunSpecular) * NL2;
	#endif
	g_energySpecular += lightColor * sunSpecular * NL2;
	}
  #endif

  #if defined(USE_SHADOWMAP)
	if (u_FoliageSSS > 0.0)
	{
		// Transmission uses visibility, never shadowValue: that includes
		// max(N.L, 0), which would erase all light through a backlit leaf.
		// Include vertex-lit plants in the baked-shadow sun mode as well.
		vec3 foliageSun = u_PrimaryLightColor;
    #if defined(SHADOWMAP_MODULATE)
		foliageSun *= foliageBakedSun;
    #endif
    #if defined(USE_ENTITY_SUN_SPLIT)
		if (entitySunSplit)
		{
			foliageSun = u_EntitySun.rgb * var_Color.rgb * M_PI;
      #if defined(USE_PHYSICAL_PBR)
			foliageSun *= u_PBRParams.z;
      #endif
		}
    #endif
		foliageSun *= cascadeShadow * contactShadow;
    #if defined(USE_PARALLAXMAP)
		foliageSun *= pomSunShadow;
    #endif
    #if defined(USE_LIQUID_SUN)
		foliageSun *= liquidSun;
    #endif
    #if defined(USE_PRIMARY_LIGHT) && defined(USE_PHYSICAL_PBR)
		int foliageSunPolicy = int(u_PrimaryLightRadius + 0.5);
      #if defined(USE_LIGHT_VECTOR)
		bool foliageSunAllowed = (foliageSunPolicy & 4) != 0;
      #else
		bool foliageSunAllowed = (foliageSunPolicy & 2) != 0;
      #endif
		if ((foliageSunPolicy & 1) != 0 && !foliageSunAllowed)
			foliageSun = vec3(0.0);
    #endif
		out_Color.rgb += foliageSun * FoliageScattering(N, E, primaryLightDir,
			diffuse.rgb * averageDiffuseTransmission);
	}
  #endif

  #if defined(USE_SHADOWMAP)
	if (u_FoliageTransmission.x > 0.5 && u_FoliageTransmissionSun.a > 0.5)
	{
		float leafSunVisibility = cascadeShadow * contactShadow;
    #if defined(USE_FOLIAGE_SHADOW_TRANSMISSION) && defined(USE_SHADOWS2)
        if (u_FoliageShadowTransmission > 0.0)
        {
            vec3 leafPosition = u_ViewOrigin - viewDir;
            float solidVisibility = ThinLeafOpaqueVisibility(leafPosition,
                dot(leafPosition - u_ViewOrigin, normalize(u_ViewForward)), primaryLightDir,
                u_ShadowMvp, u_ShadowMvp2, u_ShadowMvp3, u_ShadowSplits, u_ShadowBias.x);
          #if defined(USE_CLOUD_SHADOWS)
            solidVisibility *= CloudShadow(leafPosition);
          #endif
          #if defined(USE_SMOKE_SUN_SHADOWS)
            solidVisibility *= sunSmoke;
          #endif
            leafSunVisibility = max(leafSunVisibility, solidVisibility * u_FoliageShadowTransmission);
        }
    #endif
        vec3 transmittedSun = u_FoliageTransmissionSun.rgb * leafSunVisibility;
    #if defined(USE_PARALLAXMAP)
		transmittedSun *= pomSunShadow;
    #endif
    #if defined(USE_LIQUID_SUN)
		transmittedSun *= liquidSun;
    #endif
		out_Color.rgb += transmittedSun * ThinLeafTransmission(N, E, primaryLightDir,
			diffuse.rgb, texCoords);
	}
  #endif

  #if defined(USE_SHADOWMAP) && defined(USE_SHADOWS2) && defined(USE_LIGHTALL_DEBUG)
	// r_shadowDebug 1-12. These values are deliberately written unlit; the
	// post-process path bypasses tone mapping while a shadow debug view is on.
	if (u_ShadowDebug.x >= 1.0)
	{
		vec3 debugColor;
		if (u_ShadowDebug.x == 1.0)
		{
			vec3 c0 = vec3(1.0, 0.18, 0.12);
			vec3 c1 = vec3(0.15, 1.0, 0.2);
			vec3 c2 = vec3(0.15, 0.35, 1.0);
			debugColor = sunInfo.cascade < 1.0 ?
				mix(c0, c1, sunInfo.cascade) : mix(c1, c2, sunInfo.cascade - 1.0);
		}
		else if (u_ShadowDebug.x == 2.0)
			debugColor = vec3(sunInfo.rawDepth);
		else if (u_ShadowDebug.x == 3.0)
			debugColor = vec3(sunInfo.fixedPcf);
		else if (u_ShadowDebug.x == 4.0)
			debugColor = vec3(sunInfo.blockerDepth);
		else if (u_ShadowDebug.x == 5.0)
			debugColor = vec3(sunInfo.penumbraWorld / max(u_ShadowPcss.y, 1e-5));
		else if (u_ShadowDebug.x == 6.0)
			debugColor = vec3(sunInfo.visibility);
		else if (u_ShadowDebug.x == 7.0)
			debugColor = vec3(contactShadow);
		else if (u_ShadowDebug.x == 8.0)
			debugColor = vec3(sunInfo.visibility * contactShadow);
		else if (u_ShadowDebug.x == 10.0)
		{
			// lowest dynamic light cube shadow visibility (1 without cubes)
			#if defined(USE_DSHADOWS)
			debugColor = vec3(g_dlightShadowVisibility);
			#else
			debugColor = vec3(1.0);
			#endif
		}
		else if (u_ShadowDebug.x == 12.0)
		{
			// r_entitySunLight: the analytic sun's share of the model's direct
			// light (r), its visibility (g); legacy light and the world dark blue
			#if defined(USE_ENTITY_SUN_SPLIT)
			if (entitySunSplit)
			{
				float sunLuma = dot(u_EntitySun.rgb, vec3(0.2126, 0.7152, 0.0722));
				float gridLuma = dot(u_DirectedLight, vec3(0.2126, 0.7152, 0.0722));
				debugColor = vec3(sunLuma / max(sunLuma + gridLuma, 1e-4), entitySunVisibility, 0.0);
			}
			else
			#endif
				debugColor = vec3(0.0, 0.0, 0.25);
		}
		else if (u_ShadowDebug.x == 11.0)
		{
			// skinned (Ghoul2) receivers magenta, everything else grey: shows
			// Ghoul2 self shadowing and the shadows Ghoul2 casts on the world
			#if defined(USE_SKELETAL_ANIMATION)
			debugColor = vec3(1.0, 0.25, 1.0) * (0.15 + 0.85 * sunInfo.visibility * contactShadow);
			#else
			debugColor = vec3(0.6) * (0.15 + 0.85 * sunInfo.visibility * contactShadow);
			#endif
		}
		else if (u_ShadowDebug.x == 13.0)
		{
			// r_sunShadowModelLayer 2: red where a character's blockers got
			// their own penumbra, grey elsewhere (always grey when it is off);
			// r_sunShadowModelLayer: red where the hard model layer occludes
			#if defined(USE_PCSS_CHARACTER_LAYERS) || defined(USE_SUN_SHADOW_SPLIT)
			debugColor = mix(vec3(0.6), vec3(1.0, 0.2, 0.2), sunInfo.layers) *
				(0.15 + 0.85 * sunInfo.visibility);
			#else
			debugColor = vec3(0.6) * (0.15 + 0.85 * sunInfo.visibility);
			#endif
		}
		else
			debugColor = vec3(sunInfo.biasWorld / max(u_ShadowBias.w, 1e-5));

		out_Color = vec4(debugColor, diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
		return;
	}
  #endif

#if defined(USE_DIFFUSE_IBL) && defined(USE_LIGHT_VECTOR)
	if (g_DiffuseIBLParams.y >= 1.0 && g_DiffuseIBLParams.y <= 5.0)
	{
		vec3 debugColor;
		if (g_DiffuseIBLParams.y == 1.0)
			debugColor = probeIrradiance;
		else if (g_DiffuseIBLParams.y == 2.0)
			debugColor = directionalFactor * 0.5; // neutral response = middle gray
		else if (g_DiffuseIBLParams.y == 3.0)
			debugColor = ambientColor * diffuse.rgb;
		else if (g_DiffuseIBLParams.y == 4.0)
			debugColor = diffuseAmbientColor * diffuse.rgb;
		else if (g_DiffuseIBLParams.w > 0.5)
		{
			float id = g_DiffuseIBLParams.z + 1.0;
			debugColor = fract(sin(id * vec3(12.9898, 78.233, 39.3467)) * 43758.5453);
		}
		else
			debugColor = vec3(1.0, 0.0, 1.0); // legacy fallback: no probe
		out_Color = vec4(debugColor, diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}
#endif

#if defined(USE_LTC_DEBUG) && defined(PER_PIXEL_LIGHTING)
	// r_ltcDebug 1-5, 8, written unlit (tone mapping is bypassed)
	vec3 ltcDebugColor;
	if (LtcDebugColor(u_ViewOrigin - viewDir, out_Color.rgb, ltcDebugColor))
	{
		out_Color = vec4(ltcDebugColor, diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}
#endif

	// r_forwardPlusDebug 1-9, written unlit (tone mapping is bypassed)
	vec3 fplusDebugColor;
	if (FPlusDebugColor(u_ViewOrigin - viewDir, out_Color.rgb, dynamicLight, fplusDebugColor))
	{
		out_Color = vec4(fplusDebugColor, diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}

	// r_spotLightCookieDebug 1 projected uv, 2 cookie factor, 3 cookie * shadow
	// (lights with a cookie, weighted by the cone), written unlit
  #if defined(USE_LIGHTALL_DEBUG)
	if (u_LightCookieParams.w > 0.5 && u_LightMask != 0)
	{
		out_Color = vec4(g_cookieDebug, diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}
  #endif

  #if defined(USE_ENTITY_GRID_L1)
	// r_entityLightGridDebug 10: L0 (C0), 11: L1 direction of the luminance, dimmed by |C1| / C0
	if (u_GridScale.w > 9.5)
	{
		vec3 debugColor = probe.c0;
		if (u_GridScale.w > 10.5)
		{
			vec3 luma = probe.c1R * 0.2126 + probe.c1G * 0.7152 + probe.c1B * 0.0722;
			float c0 = dot(probe.c0, vec3(0.2126, 0.7152, 0.0722));
			float lumaLength = length(luma);
			debugColor = (lumaLength > 1e-6 ? luma / lumaLength * 0.5 + 0.5 : vec3(0.5)) *
				(c0 > 1e-6 ? clamp(lumaLength / c0, 0.0, 1.0) : 0.0);
		}
		out_Color = vec4(debugColor, diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}
  #elif defined(USE_ENTITY_GPU_GRID)
	if (u_GridScale.w > 0.5)
	{
		vec3 legacy = u_AmbientLight + u_DirectedLight * max(dot(N, normalize(var_LightDir.xyz)), 0.0);
		vec3 multi = EntityGridAmbientCompatibility(gridMulti.ambient) +
			EntityGridDirectedCompatibility(gridMulti.directed) * max(dot(N, gridMulti.direction), 0.0);
		vec3 gpu = EntityGridAmbientCompatibility(gridGpu.ambient) +
			EntityGridDirectedCompatibility(gridGpu.directed) * max(dot(N, gridGpu.direction), 0.0);
		vec3 debugColor = vec3(0.0);
		if (u_GridScale.w == 1.0) debugColor = gridGpu.ambient;
		else if (u_GridScale.w == 2.0) debugColor = gridGpu.directed;
		else if (u_GridScale.w == 3.0) debugColor = gridGpu.direction * 0.5 + 0.5;
		else if (u_GridScale.w == 4.0) debugColor = vec3(gridGpu.validity);
		else if (u_GridScale.w == 5.0) debugColor = fract(gridGpu.cell * 0.125);
		else if (u_GridScale.w == 6.0) debugColor = legacy;
		else if (u_GridScale.w == 7.0) debugColor = multi;
		else if (u_GridScale.w == 8.0) debugColor = gpu;
		else if (u_GridScale.w == 9.0) debugColor = min(abs(gpu - legacy) * 4.0, vec3(1.0));
		out_Color = vec4(debugColor, diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}
  #endif

  #if defined(USE_WETNESS)
	if (u_WaterContact[0].z == 7.0)
	{
		out_Color = vec4(vec3(0.05, waterContact, waterContact), diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}
	#if defined(USE_WETNESS_PERSISTENCE)
	if (u_WetnessParams2.z == 32.0)
	{
		out_Color = vec4(mix(vec3(0.08), vec3(0.05, 0.35, 1.0), waterAmount), diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}
	if (u_WetnessParams2.z == 41.0 || u_WetnessParams2.z == 42.0)
	{
		float value = u_WetnessParams2.z == 41.0 ? runoffTrailMemory : runoffTrail;
		out_Color = vec4(mix(vec3(0.04), vec3(0.05, 0.8, 1.0), value), diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}
	#endif
	// r_weatherSurfaceDebug 1-36 (not 4 or persistence view 32), written unlit
	if (u_WetnessParams2.z >= 1.0 && u_WetnessParams2.z <= 36.0 &&
		u_WetnessParams2.z != 4.0 && u_WetnessParams2.z != 32.0)
	{
		float shade = 0.35 + 0.65 * NE;
		vec3 debugColor;
		// 11-15: material depth of the shaded point (raw, and rescaled to the
		// relief), < 0 without usable height (no normalHeightMap, flat height
		// or r_weatherPuddleUseHeightMap 0): magenta in 11, 12, 14
		float debugRawDepth = -1.0;
		float debugDepth = -1.0;
    #if defined(USE_PARALLAXMAP)
		if (u_PuddleHeight.y > 0.0)
		{
			debugRawDepth = SampleMaterialDepth(u_NormalMap, texCoords, g_pom.gradX, g_pom.gradY);
			debugDepth = PuddleRelief(debugRawDepth);
		}
    #endif
		if (u_WetnessParams2.z == 33.0) // dry / damp / film / standing region weights
		{
			const vec3 dryColor = vec3(0.32);
			const vec3 dampColor = vec3(0.45, 0.20, 0.06);
			const vec3 filmColor = vec3(0.05, 0.85, 0.85);
			const vec3 waterColor = vec3(0.05, 0.20, 1.0);
			debugColor = (puddleRegions.x * dryColor + puddleRegions.y * dampColor +
				puddleRegions.z * filmColor + puddleRegions.w * waterColor) * shade;
		}
		else if (u_WetnessParams2.z == 34.0) // final edge-model roughness
			debugColor = vec3(roughness);
		else if (u_WetnessParams2.z == 35.0) // added puddle darkening amount
			debugColor = vec3(puddleDarkening);
		else if (u_WetnessParams2.z == 36.0) // final edge-model normal
			debugColor = N * 0.5 + 0.5;
		else if (u_WetnessParams2.z >= 27.0 && u_WetnessParams2.z <= 31.0)
		{
			// material weather controls: 27 on (green) / excluded (red),
			// 28-30 weatherResponse wetness / puddle / runoff scale
			// (black 0, grey 1 = automatic, yellow > 1), 31 exclusion reason
			int reason = int(u_WeatherMaterial.w + 0.5);
			if (u_WetnessParams2.z == 27.0)
				debugColor = (reason == 0 ? vec3(0.1, 0.8, 0.2) : vec3(0.85, 0.1, 0.1)) * shade;
			else if (u_WetnessParams2.z <= 30.0)
			{
				float s = u_WetnessParams2.z == 28.0 ? u_WeatherMaterial.x :
					(u_WetnessParams2.z == 29.0 ? u_WeatherMaterial.y : u_WeatherMaterial.z);
				debugColor = (s <= 1.0 ? vec3(0.5 * s) : mix(vec3(0.5), vec3(1.0, 0.85, 0.1), clamp((s - 1.0) / 3.0, 0.0, 1.0))) * shade;
			}
			else
			{
				// none, sky, portal, liquid, translucent, blended, glow, emissive,
				// first person, weatherResponse 0, pass
				vec3 reasonColors[11] = vec3[11](vec3(0.4), vec3(0.3, 0.6, 1.0), vec3(0.6, 0.2, 0.9),
					vec3(0.05, 0.2, 0.9), vec3(0.2, 0.9, 0.9), vec3(1.0, 0.5, 0.1), vec3(1.0, 1.0, 0.2),
					vec3(1.0, 0.95, 0.75), vec3(0.9, 0.3, 0.6), vec3(0.9, 0.1, 0.1), vec3(0.1));
				debugColor = reasonColors[clamp(reason, 0, 10)] * shade;
			}
		}
		else if (u_WetnessParams2.z >= 11.0 && u_WetnessParams2.z <= 15.0 && u_WetnessParams2.z != 13.0 && u_WetnessParams2.z != 15.0 && debugDepth < 0.0)
			debugColor = vec3(1.0, 0.0, 1.0) * shade;
		else if (u_WetnessParams2.z == 11.0)	// raw sampled height, white = 1 (top of the 0..1 range)
			debugColor = vec3(1.0 - debugRawDepth);
		else if (u_WetnessParams2.z == 12.0)	// interpreted relief: deepest dark blue, peaks orange
			debugColor = mix(vec3(0.02, 0.05, 0.4), vec3(1.0, 0.55, 0.1), 1.0 - debugDepth);
		else if (u_WetnessParams2.z == 13.0)	// macro puddle mask only
			debugColor = mix(mix(vec3(0.25), vec3(0.2, 0.9, 0.9), puddleMacroEdge),
				vec3(0.05, 0.2, 1.0), puddleMacro) * shade;
		else if (u_WetnessParams2.z == 14.0)	// micro mask at a half filled basin, ungated
		{
    #if defined(USE_PARALLAXMAP)
			vec3 micro = PuddleMicro(0.5, debugDepth);
			debugColor = mix(mix(vec3(0.15 + 0.5 * (1.0 - debugDepth)), vec3(0.2, 0.9, 0.9), micro.x),
				vec3(0.05, 0.2, 1.0), micro.y);
    #else
			debugColor = vec3(1.0, 0.0, 1.0);
    #endif
		}
		else if (u_WetnessParams2.z == 15.0)	// combined puddle over the relief
			debugColor = mix(mix(vec3(0.15 + 0.5 * (1.0 - max(puddleDepth, 0.0))), vec3(0.2, 0.9, 0.9), puddleEdge),
				vec3(0.05, 0.2, 1.0), puddle);
		else if (u_WetnessParams2.z == 17.0)	// ripple height, ungated (+-0.5 = peak), bluish on puddles
			debugColor = mix(vec3(clamp(0.5 + ripple.x * u_PuddleRipple.y * 100.0, 0.0, 1.0)),
				vec3(0.1, 0.35, 1.0), 0.3 * puddle);
		else if (u_WetnessParams2.z == 18.0)	// slope applied to N: red = x, green = y
			debugColor = vec3(clamp(0.5 + 1.5 * rippleSlope, 0.0, 1.0), 0.5);
		else if (u_WetnessParams2.z == 19.0)	// masking: puddle blue, applied rings yellow, suppressed rings red
		{
			debugColor = mix(vec3(0.25), vec3(0.05, 0.2, 1.0), puddle) * shade;
			debugColor = mix(debugColor, vec3(0.7, 0.1, 0.1),
				0.7 * clamp(4.0 * u_PuddleRipple.x * length(ripple.yz) * (1.0 - rippleMask), 0.0, 1.0));
			debugColor = mix(debugColor, vec3(1.0, 0.9, 0.1), clamp(4.0 * length(rippleSlope), 0.0, 1.0));
		}
		else if (u_WetnessParams2.z == 20.0)	// final effective normal
			debugColor = N * 0.5 + 0.5;
		else if (u_WetnessParams2.z == 21.0)	// geometric normal
			debugColor = normalize(vertexNormal) * 0.5 + 0.5;
		else if (u_WetnessParams2.z >= 22.0 && u_WetnessParams2.z != 25.0 && u_WetnessParams2.z != 26.0 && u_RunoffParams.x <= 0.0)
			// runoff off (grey) or excluded draw (magenta)
			debugColor = (u_RunoffParams.x < 0.0 ? vec3(1.0, 0.0, 1.0) : vec3(0.25)) * shade;
		else if (u_WetnessParams2.z == 22.0)	// slope class: puddle blue, slope green, steep yellow, down facing red
		{
			float c = normalize(vertexNormal).z;
			vec3 runColor = mix(vec3(0.1, 0.8, 0.1), vec3(1.0, 0.85, 0.1), 1.0 - smoothstep(0.35, 0.7, c));
			debugColor = mix(vec3(0.05, 0.2, 1.0), runColor, 1.0 - smoothstep(u_PuddleParams.z, u_PuddleParams.w, c));
			debugColor = mix(vec3(0.8, 0.1, 0.1), debugColor, smoothstep(-0.35, 0.05, c)) * shade;
		}
		else if (u_WetnessParams2.z == 23.0)	// flow direction (gravity on the surface), black where flat
			debugColor = (runoffFlow * 0.5 + 0.5) * smoothstep(0.0, 0.1, length(runoffFlow));
		else if (u_WetnessParams2.z == 24.0)	// runoff mask, red: exposure added by the wall probe
		{
			debugColor = mix(vec3(0.25) * shade, vec3(0.1, 0.6, 1.0), runoff);
			debugColor = mix(debugColor, vec3(0.9, 0.9, 1.0), runoffCore * 0.6);
			debugColor = mix(debugColor, vec3(0.9, 0.1, 0.1), 0.6 * clamp(runoffExposure - rainExposure, 0.0, 1.0));
		}
		else if (u_WetnessParams2.z == 25.0)	// ungated animated flow field: film grey, streams cyan
			debugColor = mix(vec3(runoffField.x), vec3(0.1, 0.9, 1.0), runoffField.y);
		else if (u_WetnessParams2.z == 26.0)	// final roughness
			debugColor = vec3(roughness);
		else if (u_WetnessParams2.z == 1.0)
			debugColor = vec3(rainExposure) * shade;
		else if (u_WetnessParams2.z == 2.0)
			debugColor = u_WetnessParams.x < 0.0 ? vec3(1.0, 0.0, 1.0) * shade :
				mix(vec3(0.25), vec3(0.1, 0.35, 1.0), wetness) * shade;
		else if (u_WetnessParams2.z == 3.0 || u_WetnessParams2.z == 9.0)
			debugColor = vec3(roughness);
		else if (u_WetnessParams2.z == 5.0)
			debugColor = mix(vec3(0.6, 0.1, 0.1), vec3(0.1, 0.8, 0.1), puddleSlope) * shade;
		else if (u_WetnessParams2.z == 6.0)
			debugColor = u_PuddleParams.x > 0.0 ? mix(vec3(puddleField),
				vec3(0.1, 0.35, 1.0), 0.5 * step(1.0 - u_PuddleParams.x, puddleField)) : vec3(0.25) * shade;
		else if (u_WetnessParams2.z == 7.0)
			debugColor = vec3(smoothstep(0.5, 1.0, rainExposure) * puddleSlope) * shade;
		else if (u_WetnessParams2.z == 8.0)
			debugColor = mix(mix(vec3(0.25), vec3(0.2, 0.9, 0.9), puddleEdge),
				vec3(0.05, 0.2, 1.0), puddle) * shade;
		else if (u_WetnessParams2.z == 16.0)	// wet response class, r_autoPBRDebug 1 colors
		{
			int cls = int(u_WetnessParams3.z + 0.5);
			vec3 classColors[7] = vec3[7](vec3(0.55), vec3(1.0, 0.85, 0.1), vec3(1.0, 0.5, 0.4),
				vec3(0.2, 0.4, 1.0), vec3(0.55, 0.28, 0.08), vec3(0.15, 0.9, 0.3), vec3(0.8, 0.15, 0.9));
			debugColor = (u_WetnessParams.x < 0.0 ? vec3(1.0, 0.0, 1.0) : classColors[clamp(cls, 0, 6)]) * shade;
		}
		else // 10: eligibility
			debugColor = (u_PuddleParams.x < 0.0 ? vec3(1.0, 0.0, 1.0) :
				u_PuddleParams.x > 0.0 ? vec3(0.1, 0.8, 0.1) : vec3(0.25)) * shade;
		out_Color = vec4(debugColor, diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}
  #endif

  #if defined(USE_LIGHTALL_DEBUG)
	int energyDebugView = int(g_PBRMaterial.w + 0.5);
	if (energyDebugView >= 5 && energyDebugView <= 9)
	{
		// Raw linear lobe values for r_cameraCaptureHDR. Projection is
		// signed because replacing baked direct can remove light.
		vec3 debugColor = energyDebugView == 5 ? modelGrid * indirectDiffuse :
			energyDebugView == 6 ? modelProjection * indirectDiffuse :
			energyDebugView == 7 ? g_modelFillDiffuse :
			energyDebugView == 8 ? g_energyDiffuse - ambientDiffuse - g_modelFillDiffuse :
			g_energySpecular;
		out_Color = vec4(debugColor, diffuse.a);
		out_Glow = vec4(0.0);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}
	if (energyDebugView >= 1 && energyDebugView <= 4)
	{
		vec3 debugColor = energyDebugView == 1 ? g_energyDiffuse :
			energyDebugView == 2 ? g_energySpecular :
			energyDebugView == 3 ? g_energyDiffuse + g_energySpecular :
			max(vec3(1.0) - (transportDiffuse +
				(vec3(1.0) - GgxAverageDiffuseTransmission(specular.rgb,
				roughness, g_PBRMaterial.z, standardEnergyPartition))), vec3(0.0));
		out_Color = vec4(debugColor, diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}

	int materialDebugView = int(g_MaterialModel.w + 0.5);
	if (materialDebugView > 0)
	{
		vec3 debugColor = vec3(0.0);
		if (materialDebugView == 1)
			debugColor = materialType == 1 ? vec3(0.85, 0.12, 0.9) :
				(materialType == 2 ? vec3(0.1, 0.85, 1.0) : vec3(0.22));
		else if (materialDebugView == 2)
			debugColor = materialT * 0.5 + 0.5;
		else if (materialDebugView == 3)
			debugColor = materialB * 0.5 + 0.5;
		else if (materialDebugView == 4)
			debugColor = materialType == 1 ? materialT * 0.5 + 0.5 : vec3(0.0);
		else if (materialDebugView == 5)
			debugColor = materialType == 1 ? g_materialSpecular : vec3(0.0);
		else if (materialDebugView == 6)
			debugColor = materialType == 2 ? g_materialSpecular : vec3(0.0);
		else if (materialDebugView == 7)
			debugColor = vec3(materialMask);
		if (materialDebugView == 1)
			debugColor *= 0.35 + 0.65 * NE;
		out_Color = vec4(debugColor, diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}

	// r_autoPBRDebug 1-2, flat color with a little view facing shading so the
	// shape stays readable; written unlit (tone mapping is bypassed)
	// r_leafFlutterDebug 4 / 8 use the same view (tr_leafflutter.cpp)
	if (u_MaterialDebug.a > 0.0)
	{
		vec3 debugColor = u_MaterialDebug.rgb;
        bool foliageNormals = abs(u_MaterialDebug.a - 1.25) < 0.01;
        if (foliageNormals) debugColor = N * 0.5 + 0.5;
		// r_autoPBRDebug 3: final perceptual roughness (ORMS.y after g_SpecularScale)
		if (u_MaterialDebug.a > 1.5)
		#if defined(USE_GGX_SPECULAR_AA)
			debugColor = vec3(materialRoughness);
		#else
			debugColor = vec3(roughness);
		#endif
		if (u_LeafFlutterDebug == 8.0)
			debugColor = mix(vec3(0.05, 0.1, 0.8), vec3(1.0, 0.85, 0.1), var_LeafFlutter);
		out_Color = vec4(debugColor * (foliageNormals ? 1.0 : (0.35 + 0.65 * NE)), diffuse.a);
		out_Glow = vec4(0.0, 0.0, 0.0, diffuse.a);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}
  #endif

  #if defined(USE_PARALLAXMAP) && defined(USE_POM_DEBUG)
	// r_pomDebug 1-8 (compiled with r_pomDebug set at renderer start), written unlit (tone mapping is bypassed)
	int pomView = int(u_PomDebug.w);
	if (pomView >= 1)
	{
		float shade = 0.35 + 0.65 * NE;
		vec3 debugColor;
		if (pomView == 1)	// raw height at the undisplaced coordinate
			debugColor = vec3(1.0 - textureGrad(u_NormalMap, var_TexCoords.xy, g_pom.gradX, g_pom.gradY).r);
		else if (pomView == 2)	// displaced texture coordinate
			debugColor = vec3(fract(texCoords), 0.0);
		else if (pomView == 3)	// view ray hit depth, white = top
			debugColor = g_pom.valid ? vec3(1.0 - g_pom.depth) : vec3(0.3, 0.0, 0.3);
		else if (pomView == 4)	// sun self shadow (1 without a sun shadow map)
			debugColor = vec3(pomSunShadow) * shade;
		else if (pomView == 5)	// darkest self shadow of the dynamic lights
			debugColor = vec3(g_pomLocalShadow) * shade;
		else if (pomView == 6)	// view ray height samples
			debugColor = g_pom.valid ? PomDebugHeat(g_pom.viewSamples / 74.0) : vec3(0.3) * shade;
		else if (pomView == 7)	// self shadow height samples, all lights
			debugColor = PomDebugHeat(g_pom.shadowSamples / (3.0 * max(g_PomShadow.y, 1.0)));
		else	// distance fade
			debugColor = PomDebugHeat(g_pom.fade) * shade;
		out_Color = vec4(debugColor, 1.0);
		out_Glow = vec4(0.0, 0.0, 0.0, 1.0);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}
  #endif

  #if defined(USE_SILHOUETTE_POM)
	// r_pomSilhouetteDebug 4-8, 10, 11 (1-3 are overlays, 9 is the crossfade
	// split), written unlit (tone mapping is bypassed)
	int pomDebug = int(u_PomParams2.w);
	if (pomDebug >= 4 && pomDebug != 9)
	{
		float shade = 0.35 + 0.65 * NE;
		bool pomWall = pomShell && PomIsWall(var_PomHeader);
		vec3 debugColor;
		if (pomDebug == 4)	// top cap green, walls orange, base surfaces in the crossfade band blue
			debugColor = (pomShell ? (pomWall ? vec3(1.0, 0.55, 0.1) : vec3(0.2, 0.9, 0.3)) : vec3(0.3, 0.4, 1.0)) * shade;
		else if (pomDebug == 5)	// pixels drawn through a boundary wall
			debugColor = pomWall ? vec3(1.0, 0.15, 0.1) : vec3(0.3) * shade;
		else if (pomDebug == 6)	// shell pixels the ray missed (discarded otherwise)
			debugColor = (pomShell && !pomHit.hit) ? vec3(1.0, 0.0, 1.0) : vec3(0.3) * shade;
		else if (pomDebug == 7)	// virtual hit distance, 32 unit bands
			debugColor = PomHeatColor(fract(length(viewDir) / 32.0)) * shade;
		else if (pomDebug == 8)	// height samples of the ray
			debugColor = pomShell ? PomHeatColor(pomHit.samples / (u_PomParams.y + u_PomParams.z + 1.0)) : vec3(0.3) * shade;
		else if (pomDebug == 10)	// linear view depth, 2048 units
			debugColor = vec3(clamp(dot(-viewDir, normalize(u_ViewForward)) / 2048.0, 0.0, 1.0));
    #if defined(USE_ADAPTIVE_DISPLACEMENT)
		else if (pomDebug == 12)
			debugColor = !pomShell || pomHit.path == 2 ? vec3(0.15, 0.4, 1.0) :
				(pomHit.path == 1 ? vec3(0.2, 0.9, 0.3) :
				 (pomHit.path == 3 ? vec3(0.1, 0.85, 0.95) : vec3(1.0, 0.35, 0.1)));
    #endif
		else	// material normal
			debugColor = N * 0.5 + 0.5;
		out_Color = vec4(debugColor, 1.0);
		out_Glow = vec4(0.0, 0.0, 0.0, 1.0);
    #if defined(USE_SSR) && defined(USE_SPECULARMAP)
		out_SSRSpecular = vec4(0.0);
		out_SSRCubemap.rgb = vec3(0.0);
    #endif
		return;
	}
  #endif

  #if defined(USE_SSAO)
	// r_aoDebug 7-9, 12, written unlit (tone mapping is bypassed for these)
	if (u_AOParams2.x >= 7.0)
	{
		if (u_AOParams2.x == 7.0)
			out_Color.rgb = vec3(cascadeShadow);
		else if (u_AOParams2.x == 8.0)
		{
			// combined sun visibility (without N.L)
			float sunVisibility = cascadeShadow * contactShadow;
		#if defined(USE_PARALLAXMAP)
			sunVisibility *= pomSunShadow;
		#endif
			out_Color.rgb = vec3(sunVisibility);
		}
		else if (u_AOParams2.x == 12.0)
			out_Color.rgb = vec3(indirectOnlyAO ? specOcclusion : AO);
		else
			out_Color.rgb = indirectOnlyAO ? ambientVisibility : vec3(AO);
		out_Color.a = diffuse.a;
		out_Glow = vec4(0.0, 0.0, 0.0, out_Color.a);
		return;
	}
  #endif
#if defined(USE_PBR_DECALS)
	if (u_DecalMaterial.x > 0.0)
	{
		float coverage = clamp(length(decalFilterColor - vec3(u_DecalMaterial.x)) / u_DecalMaterial.x, 0.0, 1.0);
		out_Color.rgb = decalFilterColor + g_energySpecular * coverage;
	}
#endif
#else
	lightColor = var_Color.rgb;
  #if defined(USE_RECON_ENTITY_IRRADIANCE)
	if (u_GridMinimum.w < 0.0)
		lightColor *= ReflectedEntityLight(normalize(var_Normal), var_Position.z);
  #endif
  #if defined(USE_LIGHTMAP)
	lightColor *= lightmapColor.rgb;
  #endif
  #if defined(USE_EMITTER_PROBES)
	lightColor += MaterialEmitterLight(normalize(var_Normal), var_Position.z) * var_EmitterColor;
  #endif
  #if defined(USE_SSGI)
	vec3 vertexDynamicLight = CalcDynamicLightContribution(var_Position, var_Normal);
	lightColor += vertexDynamicLight;
	g_ssgiDynamicDiffuse = diffuse.rgb * vertexDynamicLight;
	SSGIWriteReceiver(normalize(var_Normal), 1.0, diffuse.rgb);
  #else
	lightColor += CalcDynamicLightContribution(var_Position, var_Normal);
  #endif

    out_Color.rgb = diffuse.rgb * lightColor;
#endif

#if defined(USE_SKY_DIFFUSE)
	if (u_SkyDiffuseParams.z > 0.0)
	{
	#if defined(PER_PIXEL_LIGHTING)
		vec3 position = u_ViewOrigin - var_ViewDir.xyz;
		vec3 vertexN = normalize(var_Normal.xyz);
		vec3 shadingN = N;
		vec3 reflectance = indirectDiffuse;
	#else
		vec3 position = var_Position;
		vec3 vertexN = normalize(var_Normal);
		vec3 shadingN = vertexN;
		vec3 reflectance = diffuse.rgb;
	#endif
		vec3 face = cross(dFdx(position), dFdy(position));
		vec3 geometricN = dot(face, face) > 1e-12 ? normalize(face) : vertexN;
		if (dot(geometricN, vertexN) < 0.0)
			geometricN = -geometricN;
		vec3 origin = position + 0.35 * geometricN;
		int mode = int(u_SkyDiffuseParams.x);
		vec2 skyResponse = mode > 0 ? SkyDiffuseIntegral(origin, shadingN, mode == 2) : vec2(0.0);
		vec3 dome = skyResponse.x * u_SkyDiffuseDome.rgb * reflectance;
		if (mode >= 2)
		{
			out_Color = vec4(mode == 2 ? vec3(skyResponse.y) : dome, diffuse.a);
			out_Glow = vec4(0.0);
			return;
		}
		#if defined(CHARACTER_SOURCES)
		if (!CharacterReceiver() || CharacterSource(16))
		#endif
		out_Color.rgb += dome;
		#if defined(CHARACTER_SOURCES)
		if (!CharacterReceiver() || (CharacterSource(8) && u_EntitySun.w < 0.5))
		#endif
		if (any(greaterThan(u_SkyDiffuseSunRgb.rgb, vec3(0.0))))
			out_Color.rgb += u_SkyDiffuseSunRgb.rgb * SkyDiffuseSun(origin, shadingN) * reflectance;
	}
#endif

#if defined(USE_WATER_REFLECTION_CAUSTICS)
	if (u_LiquidSurface.y > 0.5)
	{
#if defined(PER_PIXEL_LIGHTING)
		float reflectedCaustic = WaterReflectionCaustic(u_ViewOrigin - viewDir, vertexNormal);
#else
		float reflectedCaustic = WaterReflectionCaustic(var_Position, normalize(var_Normal));
#endif
		vec3 reflectedLight = lightmapColor.rgb * var_Color.rgb * diffuse.rgb;
#if defined(PER_PIXEL_LIGHTING) && defined(USE_PHYSICAL_PBR)
		reflectedLight *= u_PBRParams.z;
#endif
		out_Color.rgb += reflectedLight * reflectedCaustic;
	}
#endif
	out_Color.a = diffuse.a;
#if defined(USE_SSGI)
	vec3 ssgiLitColor = out_Color.rgb;
	vec3 ssgiEmissive = vec3(0.0);
#endif
	vec3 emissive = vec3(0.0);
	if (abs(u_EmissiveParams.w) == 1.0)
	{
#if defined(USE_SILHOUETTE_POM)
		vec3 emissiveLinear = textureGrad(u_EmissiveMap, texCoords, g_pomGradX, g_pomGradY).rgb * u_EmissiveParams.rgb;
#else
		vec3 emissiveLinear = SSDM_SAMPLE(u_EmissiveMap, texCoords).rgb * u_EmissiveParams.rgb;
#endif
#if defined(USE_SSGI)
		ssgiEmissive = emissiveLinear;
#endif
		if (u_EmissiveParams.w > 0.0)
		{
			emissive = emissiveLinear;
			out_Color.rgb += emissiveLinear;
		}
		else
		{
			emissive = EmissiveLinearToLegacyScene(emissiveLinear);
			out_Color.rgb = EmissiveLinearToLegacyScene(
				EmissiveLegacySceneToLinear(out_Color.rgb) + emissiveLinear);
		}
	}
	else if (abs(u_EmissiveParams.w) == 3.0)
	{
		out_Color.rgb = u_EmissiveParams.w > 0.0 ? out_Color.rgb * u_EmissiveParams.rgb :
			EmissiveLinearToLegacyScene(EmissiveLegacySceneToLinear(out_Color.rgb) * u_EmissiveParams.rgb);
		emissive = out_Color.rgb;
	}
	else if (abs(u_EmissiveParams.w) == 2.0)
	{
		emissive = out_Color.rgb;
	}
	// Legacy glow still exports the complete stage color. New emissive stages
	// export only their masked emission when the legacy keyword is absent.
	out_Glow = mix(vec4(emissive, out_Color.a), out_Color, u_EnableTextures.x);
#if defined(USE_SSGI)
	SSGIWriteRadiance(ssgiLitColor, ssgiEmissive, out_Color.rgb);
#endif
#if defined(USE_SKIN_SSS_BUFFER) && defined(PER_PIXEL_LIGHTING)
	// skin diffuse for the screen-space diffusion (tr_skinsss.cpp); the
	// visible (sharp) color keeps it too, the composite swaps it
	if (g_skinScatter > 0.0)
	{
		out_SkinDiffuse = vec4(g_skinDiffuse * g_skinScatter, max(dot(-viewDir, normalize(u_ViewForward)), 1e-3));
  #if !defined(USE_SSGI) && !(defined(USE_SSR) && defined(USE_SPECULARMAP))
		// normal aware diffusion: nobody else wrote the normal (receiver 0)
		out_SSRNormal = vec4(SSREncodeNormal(N), roughness, 0.0);
  #endif
	}
#endif

#if defined(USE_SSDM) && defined(PER_PIXEL_LIGHTING)
 if(u_SSDMParams.w>0.0 && u_SSDMParams.x>0.0)
 {
  if(u_SSDMParams.w<1.5) out_Color=vec4(0.5+(ssdmHit.xy*vec2(textureSize(u_SSDMHitMap,0))-gl_FragCoord.xy)/max(u_SSDMParams.z,1.0),0.5,1.0);
  else if(u_SSDMParams.w<2.5) out_Color=vec4(vec3(gl_FragDepth),1.0);
  else out_Color=vec4(ssdmAccepted ? vec3(0.1,1.0,0.1) : vec3(1.0,0.1,0.1),1.0);
  out_Glow=vec4(0.0);
 }
#endif
}
