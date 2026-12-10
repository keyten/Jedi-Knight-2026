/*[Vertex]*/
in vec4 attr_Position; // x, y, z, random value [0.0, 1.0]
in vec3 attr_Normal;
in vec3 attr_Color;
in vec4 attr_Position2; // width, height, skew.x, skew.y

uniform samplerBuffer u_SpriteData;
vec4 sprite_Position;
vec3 sprite_Normal;
vec3 sprite_Color;
vec4 sprite_Position2;


layout(std140) uniform Scene
{
	vec4 u_PrimaryLightOrigin;
	vec3 u_PrimaryLightAmbient;
	int  u_globalFogIndex;
	vec3 u_PrimaryLightColor;
	float u_PrimaryLightRadius;
	float u_frameTime;
	float u_deltaTime;
};

layout(std140) uniform Camera
{
	mat4 u_viewProjectionMatrix;
	vec4 u_ViewInfo;
	vec3 u_ViewOrigin;
	vec3 u_ViewForward;
	vec3 u_ViewLeft;
	vec3 u_ViewUp;
};

layout(std140) uniform SurfaceSprite
{
	vec2  u_FxGrow;
	float u_FxDuration;
	float u_FadeStartDistance;
	float u_FadeEndDistance;
	float u_FadeScale;
	float u_Wind;
	float u_WindIdle;
	float u_FxAlphaStart;
	float u_FxAlphaEnd;
};

// These match the visible camera even while the sprite is submitted to a
// sun-cascade depth view.  The projection itself still comes from Camera.
uniform vec3 u_SpriteViewOrigin;
uniform vec3 u_SpriteViewLeft;
uniform vec3 u_SpriteViewUp;

#if defined(AUTO_GRASS)
// r_grassCardMode: x = angular spacing (180 / x degrees per instance),
// y = lod distance of the third card (0 = no lod), z = debug mode,
// w = card width scale
uniform vec4 u_AutoGrass;
#endif

// r_foliageWind: x, y = unit wind direction, z = strength, w = speed
uniform vec4 u_FoliageWind;
// x = mode (0 legacy sway, 1 coherent breeze), y = debug color mode,
// z = frozen time (seconds), w = 1 when the time is frozen
uniform vec4 u_FoliageWindParams;

// r_foliageInteraction (foliage_interact.glsl): x = 1 when the character
// colliders bend these sprites, y = 1 for the contact heat debug color
uniform vec4 u_FoliageInteract;

// r_grassBendSegments: x = segments of the strip of a sprite (0 = quads),
// y = cards (instances) per sprite of the strip draw
uniform vec4 u_GrassStrip;

// card of the tuft: the instance (quads) or the instance within the sprite
// (strips, one instance per card and sprite)
int SpriteCardIndex()
{
	return (u_GrassStrip.x > 0.5 || u_GrassStrip.w > 0.5) ? gl_InstanceID % max(int(u_GrassStrip.y + 0.5), 1) : gl_InstanceID;
}

#if defined(VELOCITY_PASS)
layout(std140) uniform TemporalInfo
{
	mat4 u_previousViewProjectionMatrix;
	vec2 u_currentJitter;
	vec2 u_previousJitter;
	float u_previousFrameTime;
};
out vec4 var_Position;
out vec4 var_prevPosition;
#endif

out vec2 var_TexCoords;
out float var_Alpha;
out vec3 var_Color;

#if defined(FX_SPRITE)
out float var_Effectpos;
#endif

out vec3 var_WSPosition;
out vec3 var_FoliageLightDir;
out vec3 var_FoliageViewDir;
out float var_TransmissionDepth;

#if defined(AUTO_GRASS)
// World stable card direction: the random horizontal direction stored at map
// load, rotated by 180/n degrees per instance.  Independent of camera and time,
// so current and previous frame poses match.
vec2 AutoGrassCardDir()
{
	vec2 base = normalize(sprite_Normal.xy);
	float angle = float(SpriteCardIndex()) * (3.14159265 / max(u_AutoGrass.x, 1.0));
	float c = cos(angle);
	float s = sin(angle);
	return vec2(base.x * c - base.y * s, base.x * s + base.y * c);
}
#endif

#if !defined(FACE_UP) && !defined(FX_SPRITE)
// Lattice hash, wrapped to 1024 cells so large world coordinates stay exact
float WindHash(in ivec2 cell)
{
	uint h = uint(cell.x & 1023) | (uint(cell.y & 1023) << 10u);
	h *= 2654435761u;
	h ^= h >> 15u;
	h *= 2246822519u;
	h ^= h >> 13u;
	return float(h) * (1.0 / 4294967295.0);
}

// Smooth value noise in [0, 1]
float WindNoise(in vec2 x)
{
	vec2 i = floor(x);
	vec2 f = x - i;
	f = f * f * (3.0 - 2.0 * f);
	ivec2 c = ivec2(i);
	float a = WindHash(c);
	float b = WindHash(c + ivec2(1, 0));
	float d = WindHash(c + ivec2(0, 1));
	float e = WindHash(c + ivec2(1, 1));
	return mix(mix(a, b, f.x), mix(d, e, f.x), f.y);
}

// debug output of the last FoliageWind evaluation
float g_WindGust = 0.0;
vec2 g_WindBend = vec2(0.0);

// r_foliageInteraction: which bend field CalculateVertexOffset samples (the
// velocity pass evaluates the previous frame too) and the contact it found
bool g_FoliagePrevious = false;
float g_FoliageHeat = 0.0;

// r_foliageWind 1: coherent breeze.  A pure function of the sprite anchor, its
// stable random seed and time; no camera or instance input, so all cards of a
// tuft, the shadow views and both velocity frames get the same displacement.
// Returns the horizontal tip displacement (xy) the blade bends to.
vec3 FoliageWind(in vec2 anchor, in float seed, in float t, in float height)
{
	vec2 dir = u_FoliageWind.xy;
	vec2 side = vec2(-dir.y, dir.x);
	float tw = t * u_FoliageWind.w;

	// gust field scrolling downwind: patchy ~512u swells (value noise) moving
	// ~60u/s, plus ~180u gust fronts moving ~70u/s whose crests are bent
	// sideways so they don't form straight rows
	float along = dot(anchor, dir);
	float across = dot(anchor, side);
	float gustL = WindNoise(anchor * (1.0 / 512.0) - dir * (tw * 0.12));
	float gustS = sin(along * 0.035 - tw * 2.45 + 1.3 * sin(across * 0.013 + tw * 0.21));
	float gust = max(0.25 + 0.75 * gustL + 0.18 * gustS, 0.0);

	// the blade leans downwind and bobs with a ripple travelling along the wind
	// (~125u, ~0.5Hz, small per blade phase offset); a faint cross wind flutter
	// at a per blade rate breaks up the rows
	float ripple = sin(tw * 3.0 - along * 0.05 + seed * 1.5);
	float lean = gust * (0.6 + 0.3 * ripple);
	float flutter = 0.2 * gust * sin(tw * (4.5 + 2.0 * seed) + seed * 6.2832);
	g_WindGust = gustL;
	g_WindBend = vec2(lean, flutter);

	float h = abs(height);
	vec2 disp = (dir * lean + side * flutter) * (h * 0.12 * u_FoliageWind.z * u_WindIdle);

	// keep extreme ssWind values sane (FoliageBladeBend keeps the length)
	float len2 = dot(disp, disp);
	float maxLen = 0.5 * h;
	if (len2 > maxLen * maxLen)
		disp *= maxLen * inversesqrt(len2);
	return vec3(disp, 0.0);
}
#endif

// The vertex of the sprite: card edge side (+1 / -1), s along the height (0
// bottom .. 1 top) and the corner of the legacy quad (FACE_UP sprites).
// Quads: 4 vertices per sprite (gl_VertexID % 4). Strips (r_grassBendSegments,
// near surfaces): a triangle strip of u_GrassStrip.x segments per instance,
// the sprite data stepping per instance.
void SpriteVertex(out int vertex_id, out float side, out float s)
{
	if (u_GrassStrip.x > 0.5)
	{
		int column = gl_VertexID & 1;
		int row = gl_VertexID >> 1;
		side = column == 0 ? 1.0 : -1.0;
		s = float(row) / u_GrassStrip.x;
		vertex_id = column == 0 ? (row == 0 ? 0 : 1) : (row == 0 ? 3 : 2);
	}
	else
	{
		vertex_id = gl_VertexID % 4;
		side = vertex_id < 2 ? 1.0 : -1.0;
		s = (vertex_id == 1 || vertex_id == 2) ? 1.0 : 0.0;
	}
}

vec3 CalculateVertexOffset( in int vertex_id, in float side, in float s, in float sprite_time, in float wind_time, in float fadeScale)
{
	float width = sprite_Position2.x;
	float height = sprite_Position2.y;
	vec2 skew = sprite_Position2.zw;

	width += u_FadeScale * fadeScale * width;

#if defined(FX_SPRITE)
	var_Effectpos = fract((sprite_time+10000.0*sprite_Position.w) / u_FxDuration);
	width += var_Effectpos * width * u_FxGrow.x;
	height += var_Effectpos * height * u_FxGrow.y;
#endif

#if defined(FACE_UP)
	float halfWidth = width * 0.5;
	vec3 offsets[] = vec3[](
		vec3( halfWidth, -halfWidth, 0.0),
		vec3( halfWidth,  halfWidth, 0.0),
		vec3(-halfWidth,  halfWidth, 0.0),
		vec3(-halfWidth, -halfWidth, 0.0)
	);
	vec3 offset = offsets[vertex_id];
#elif !defined(FACE_FLATTENED)
	// the upper left vertex is offset to make the sprite visible from above
	float halfWidth = width * 0.5;
	vec3 offset = vec3(side * halfWidth, side < 0.0 ? 0.2 * s : 0.0, height * s);
#else
	float offsetValue = mix(width, height, sprite_Position.w);
	vec3 offset = vec3(side * offsetValue, side < 0.0 ? 0.2 * s : 0.0, height * s);
#endif

#if defined(FACE_CAMERA)
	offset = (offset.x * normalize(u_SpriteViewLeft)) + (offset.z * normalize(u_SpriteViewUp));
#elif defined(FACE_FLATTENED)
	// Make this sprite face in some direction
	vec3 fwdVec = cross(sprite_Normal, vec3(0.0, 0.0, 1.0));
	offset.xy = (offset.x * sprite_Normal.xy) + (offset.y * width * fwdVec.xy);
#elif defined(AUTO_GRASS)
	// Cards share the anchor, so the instances form a cross / tri-card tuft
	vec2 cardDir = AutoGrassCardDir();
	vec2 cardFwd = vec2(-cardDir.y, cardDir.x);
	offset.xy = (offset.x * u_AutoGrass.w * cardDir) + (offset.y * width * cardFwd);
#elif !defined(FACE_UP)
	// Make this sprite face in some direction in direction of the camera
	vec3 lftVec = normalize(u_SpriteViewLeft);
	vec3 fwdVec = cross(lftVec, vec3(0.0, 0.0, 1.0));
	offset.xy = (offset.x * normalize(sprite_Normal.xy + 2.0 * lftVec.xy)) + (offset.y * width * fwdVec.xy);
#endif

#if !defined(FACE_UP) && !defined(FX_SPRITE)
	// the rest stem leans along the skew
	offset.xy += skew * s;
	bool interaction = u_FoliageInteract.x > 0.5;
	// horizontal tip displacement of the wind; the blade bends to it as a beam
	vec2 windTip = vec2(0.0);
	if (interaction && FoliageInteractionNoWind())
	{
		// r_foliageInteractionDebug 4: interaction only
	}
	else if (u_FoliageWindParams.x < 0.5)
	{
		float angle = (sprite_Position.x + sprite_Position.y) * 0.02 + (sprite_time * 0.0015);
		windTip = vec2(cos(angle), sin(angle)) * (height * u_WindIdle * 0.075);
	}
	else if (u_WindIdle > 0.0)
	{
		windTip = FoliageWind(sprite_Position.xy, sprite_Position.w, wind_time, height).xy;
	}

	// r_foliageInteraction: the grass state of the bend field at the tuft
	// anchor (all cards of a tuft bend the same way), a hard contact of the
	// legs at the probe height (foliage_interact.glsl)
	vec2 delta = vec2(0.0);
	if (interaction)
	{
		delta = FoliageFieldDisplacement(sprite_Position.xy, g_FoliagePrevious);
		g_FoliageHeat = clamp(length(delta) * (1.0 / 16.0), 0.0, 1.0);
	}

	// an inextensible blade: the point s of the stem moves along the curve
	offset += FoliageBladeBend(vec3(skew, height), s, windTip, delta);
#endif
	return offset;
}

void main()
{
    if (u_GrassStrip.z > 0.5)
    {
        int first = int(attr_Position.x) * 4;
        sprite_Position = texelFetch(u_SpriteData, first);
        sprite_Normal = texelFetch(u_SpriteData, first + 1).xyz;
        sprite_Color = texelFetch(u_SpriteData, first + 2).xyz;
        sprite_Position2 = texelFetch(u_SpriteData, first + 3);
    }
    else
    {
        sprite_Position = attr_Position;
        sprite_Normal = attr_Normal;
        sprite_Color = attr_Color;
        sprite_Position2 = attr_Position2;
    }
	vec3 V = u_SpriteViewOrigin - sprite_Position.xyz;
	float distanceToCamera = length(V);
	float fadeScale = smoothstep(u_FadeStartDistance, u_FadeEndDistance,
						distanceToCamera);
	
	if (fadeScale >= 1.0)
	{
		gl_Position = vec4(0.0);
		return;
	}

#if defined(AUTO_GRASS)
	// adaptive lod: the third card erodes like the distance fade, then
	// collapses to a zero area primitive
	float cardFade = 0.0;
	if (SpriteCardIndex() >= 2 && u_AutoGrass.y > 0.0)
	{
		cardFade = smoothstep(u_AutoGrass.y, u_AutoGrass.y * 1.33, distanceToCamera);
		if (cardFade >= 1.0)
		{
			gl_Position = vec4(0.0);
			return;
		}
	}
#endif

	float sprite_time = u_frameTime * 1000.0;
	// r_foliageWindDebug 3 freezes the breeze in both frames
	bool windFrozen = u_FoliageWindParams.w > 0.5;
	float wind_time = windFrozen ? u_FoliageWindParams.z : u_frameTime;
	int vertex_id;
	float side, s;
	SpriteVertex(vertex_id, side, s);
	vec3 offset = CalculateVertexOffset(vertex_id, side, s, sprite_time, wind_time, fadeScale);
#if !defined(FACE_UP) && !defined(FX_SPRITE)
	float windGust = g_WindGust;
	vec2 windBend = g_WindBend;
#endif

	vec4 worldPos = vec4(sprite_Position.xyz + offset, 1.0);
	gl_Position = u_viewProjectionMatrix * worldPos;
	var_WSPosition = worldPos.xyz;
	var_FoliageLightDir = u_PrimaryLightOrigin.xyz;
	var_FoliageViewDir = u_SpriteViewOrigin - worldPos.xyz;
	var_TransmissionDepth = dot(worldPos.xyz - u_ViewOrigin, u_ViewForward);

#if !defined(FACE_UP) && !defined(FX_SPRITE)
	float foliageHeat = g_FoliageHeat;
#endif

#if defined(VELOCITY_PASS)
	var_Position = gl_Position;
	sprite_time = u_previousFrameTime * 1000.0;
	wind_time = windFrozen ? u_FoliageWindParams.z : u_previousFrameTime;
#if !defined(FACE_UP) && !defined(FX_SPRITE)
	g_FoliagePrevious = true;
#endif
	offset = CalculateVertexOffset(vertex_id, side, s, sprite_time, wind_time, fadeScale);
	worldPos = vec4(sprite_Position.xyz + offset, 1.0);
	var_prevPosition = u_previousViewProjectionMatrix * worldPos;
#endif

#if defined(FACE_UP)
	const vec2 texcoords[] = vec2[](
		vec2(1.0, 1.0),
		vec2(1.0, 0.0),
		vec2(0.0, 0.0),
		vec2(0.0, 1.0)
	);
	var_TexCoords = texcoords[vertex_id];
#else
	// along the blade: v from the bottom (1) to the top (0)
	var_TexCoords = vec2(side > 0.0 ? 1.0 : 0.0, 1.0 - s);
#endif
	var_Color = sprite_Color;
	var_Alpha = 1.0 - fadeScale;

#if !defined(FACE_UP) && !defined(FX_SPRITE)
	if (u_FoliageWindParams.x > 0.5 && u_FoliageWindParams.y > 0.5)
	{
		if (u_FoliageWindParams.y < 3.0)
		{
			// red = downwind lean, green = cross wind flutter, blue = calm;
			// sprites without ssWind stay dark blue
			float lean = clamp(windBend.x * u_WindIdle * u_FoliageWind.z, 0.0, 1.0);
			var_Color = vec3(lean, 0.5 + 2.0 * windBend.y * u_WindIdle * u_FoliageWind.z, 1.0 - lean);
		}
		else
		{
			// large gust wave
			var_Color = vec3(windGust);
		}
	}
	// r_foliageInteractionDebug 8: collider contact, blue 0 -> yellow 1
	if (u_FoliageInteract.y > 0.5)
		var_Color = mix(vec3(0.05, 0.1, 0.8), vec3(1.0, 0.85, 0.1), foliageHeat);
#endif

#if defined(AUTO_GRASS)
	var_Alpha *= 1.0 - cardFade;

	int debugMode = int(u_AutoGrass.z + 0.5);
	if (debugMode == 1)
	{
		// card index
		const vec3 cardColors[] = vec3[](
			vec3(1.0, 0.15, 0.1), vec3(0.1, 1.0, 0.15), vec3(0.15, 0.3, 1.0));
		var_Color = cardColors[min(SpriteCardIndex(), 2)];
	}
	else if (debugMode == 2)
	{
		// card orientation, 180 degree symmetric
		vec2 dir = AutoGrassCardDir();
		dir *= sign(dir.x + 1e-4);
		var_Color = vec3(0.5 + 0.5 * dir.x, 0.5 + 0.5 * dir.y, 0.5 - 0.5 * dir.y);
	}
	else if (debugMode == 6)
		var_Color = vec3(0.1, 1.0, 0.2);	// lod: three cards
	else if (debugMode == 7)
		var_Color = vec3(1.0, 0.55, 0.05);	// lod: two cards
#endif

}

/*[Fragment]*/
uniform sampler2D u_DiffuseMap;

#if defined(VELOCITY_PASS)
layout(std140) uniform TemporalInfo
{
	mat4 u_previousViewProjectionMatrix;
	vec2 u_currentJitter;
	vec2 u_previousJitter;
	float u_previousFrameTime;
};
in vec4 var_Position;
in vec4 var_prevPosition;
#endif

uniform vec4 u_MaterialDebug;

in vec2 var_TexCoords;
in vec3 var_Color;
in float var_Alpha;

#if defined(FX_SPRITE)
in float var_Effectpos;
#endif

in vec3 var_WSPosition;
in vec3 var_FoliageLightDir;
in vec3 var_FoliageViewDir;
in float var_TransmissionDepth;
uniform float u_FoliageSSS;
#if !defined(VELOCITY_PASS) && !defined(FX_SPRITE) && !defined(FACE_UP)
// Prefix of the renderer's Lights std140 block, at the same offsets.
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
};
#if defined(TRANSMISSION_LEGACY_SHADOW)
uniform sampler2DArrayShadow u_TransmissionShadowMap;
#else
uniform sampler2DArray u_TransmissionShadowMap;
#endif
float TransmissionSunVisibility(vec3 position, vec3 L, vec3 n)
{
	if (var_TransmissionDepth >= u_ShadowSplits.z || u_ShadowSplits.z <= 0.0)
		return 0.0;
	int cascade = var_TransmissionDepth < u_ShadowSplits.x ? 0 :
		(var_TransmissionDepth < u_ShadowSplits.y ? 1 : 2);
	// Bias toward the source, using the actual thin-card receiver plane.
	n *= dot(n, L) < 0.0 ? -1.0 : 1.0;
	vec3 projected = vec3(-1.0);
    // A fitted near cascade may not cover a near-camera sprite. Try the
    // wider existing cascades before treating the receiver as uncovered.
    for (int attempt = 0; attempt < 3; ++attempt)
    {
        float worldTexel = cascade == 0 ? u_ShadowTexelSize.x : (cascade == 1 ? u_ShadowTexelSize.y : u_ShadowTexelSize.z);
        vec4 p = vec4(position + n * worldTexel * u_ShadowBias.y + L * u_ShadowBias.x, 1.0);
        vec4 clip = cascade == 0 ? u_ShadowMvp * p :
            (cascade == 1 ? u_ShadowMvp2 * p : u_ShadowMvp3 * p);
        projected = clip.xyz / clip.w * 0.5 + 0.5;
        if (all(greaterThanEqual(projected.xy, vec2(0.0))) && all(lessThanEqual(projected.xy, vec2(1.0))) && projected.z <= 1.0)
            break;
        if (cascade >= 2) return 0.0;
        ++cascade;
    }
// Before the fitted caster depth interval there can be no blocker.
#if defined(TRANSMISSION_LEGACY_SHADOW)
	float visibility = projected.z < 0.0 ? 1.0 : texture(u_TransmissionShadowMap, vec4(projected.xy, float(cascade), projected.z));
#else
	ivec2 size = textureSize(u_TransmissionShadowMap, 0).xy;
	vec2 texel = projected.xy * vec2(size) - 0.5;
	ivec2 base = ivec2(floor(texel));
	vec2 f = fract(texel);
	vec4 lit;
	for (int i = 0; i < 4; ++i)
	{
		ivec2 q = clamp(base + ivec2(i & 1, i >> 1), ivec2(0), size - 1);
		float depth = texelFetch(u_TransmissionShadowMap, ivec3(q, cascade), 0).r;
		lit[i] = projected.z <= depth ? 1.0 : 0.0;
	}
	float visibility = mix(mix(lit.x, lit.y, f.x), mix(lit.z, lit.w, f.x), f.y);
#endif
	float start = max(u_ShadowSplits.w, u_ShadowSplits.z * 0.85);
	return visibility * (1.0 - smoothstep(min(start, u_ShadowSplits.z - 0.001), u_ShadowSplits.z, var_TransmissionDepth));
}
#endif


layout(std140) uniform SurfaceSprite
{
	vec2  u_FxGrow;
	float u_FxDuration;
	float u_FadeStartDistance;
	float u_FadeEndDistance;
	float u_FadeScale;
	float u_Wind;
	float u_WindIdle;
	float u_FxAlphaStart;
	float u_FxAlphaEnd;
};

#if defined(USE_FOG)
layout(std140) uniform Camera
{
	mat4 u_viewProjectionMatrix;
	vec4 u_ViewInfo;
	vec3 u_ViewOrigin;
	vec3 u_ViewForward;
	vec3 u_ViewLeft;
	vec3 u_ViewUp;
};

struct Fog
{
	vec4 plane;
	vec4 color;
	float depthToOpaque;
	bool hasPlane;
};

layout(std140) uniform Fogs
{
	int u_NumFogs;
	Fog u_Fogs[MAX_GPU_FOGS];
};

uniform int u_FogIndex;
uniform vec4 u_FogColorMask;

#if defined(USE_VOLUMETRIC_FOG)
uniform sampler3D u_VolumetricLightMap;

uniform vec3 u_LightGridOrigin;
uniform vec3 u_LightGridCellInverseSize;
#endif
#endif

#if defined(USE_ALPHA_TEST)
uniform int u_AlphaTestType;
#endif
uniform vec4 u_FoliageDebug;

out vec4 out_Color;
#if !defined(VELOCITY_PASS)
out vec4 out_Glow;
#endif

#if defined(USE_FOG)
#if defined(USE_VOLUMETRIC_FOG)
vec3 CalcVolumetricFogColor(in vec3 startPosition, in vec3 endPosition, in Fog fog)
{
	ivec3 gridSize = textureSize(u_VolumetricLightMap, 0);
	vec3 invGridSize = u_LightGridCellInverseSize / vec3(gridSize);
	
	const int steps = r_volumetricFogSamples;
	vec3 step = (endPosition - startPosition) / steps;
	float z = fog.depthToOpaque * length(step);

	vec3 position = startPosition;
	float transmittance  = 1.0;
	vec3 color = vec3(0.0);
	for (int i = 0; i < steps; i++)
	{
		float currentTransmittance = exp(-z);
		float currentOpacity = 1.0 - currentTransmittance;

		vec3 gridCell = (position - u_LightGridOrigin) * invGridSize;
		color += texture(u_VolumetricLightMap, gridCell).rgb * transmittance * currentOpacity;
		transmittance *= currentTransmittance;
		
		position += step;
	}
	return color;
}
#endif

vec4 CalcFog(in vec3 viewOrigin, in vec3 position, in Fog fog)
{
	bool inFog = dot(viewOrigin, fog.plane.xyz) - fog.plane.w >= 0.0 || !fog.hasPlane;

	// line: x = o + tv
	// plane: (x . n) + d = 0
	// intersects: dot(o + tv, n) + d = 0
	//             dot(o + tv, n) = -d
	//             dot(o, n) + t*dot(n, v) = -d
	//             t = -(d + dot(o, n)) / dot(n, v)
	vec3 V = position - viewOrigin;

	// fogPlane is inverted in tr_bsp for some reason.
	float t = -(fog.plane.w + dot(viewOrigin, -fog.plane.xyz)) / dot(V, -fog.plane.xyz);

	bool intersects = (t > 0.0 && t <= 1.0);
	if (inFog == intersects)
		return vec4(0.0);

	float distToVertexFromViewOrigin = length(V);
	float distToIntersectionFromViewOrigin = t * distToVertexFromViewOrigin;

	float distOutsideFog = max(distToVertexFromViewOrigin - distToIntersectionFromViewOrigin, 0.0);
	float distThroughFog = mix(distOutsideFog, distToVertexFromViewOrigin, inFog);

	float z = fog.depthToOpaque * distThroughFog;
#if defined(USE_VOLUMETRIC_FOG)
	vec3 startPosition = mix((V * t) + viewOrigin, viewOrigin, vec3(inFog));
	vec3 endPosition = (normalize(V) * distThroughFog) + startPosition;
	vec3 color = CalcVolumetricFogColor(startPosition, endPosition, fog);
	return vec4(color * fog.color.rgb, 1.0 - clamp(exp(-z), 0.0, 1.0));
#else
	return vec4(fog.color.rgb, 1.0 - clamp(exp(-(z * z)), 0.0, 1.0));
#endif
}
#endif

void main()
{
#if defined(USE_ALPHA_TEST)
	float alphaTestValue = 0.5;
	if (u_AlphaTestType == ALPHA_TEST_GT0)
	{
		alphaTestValue = 0.0;
	}
	else if (u_AlphaTestType == ALPHA_TEST_GE192)
	{
		alphaTestValue = 0.75;
	}
#else
	const float alphaTestValue = 0.5;
#endif

	out_Color = texture(u_DiffuseMap, var_TexCoords);
	vec3 transmissionAlbedo = out_Color.rgb;
	out_Color.rgb *= var_Color;
#if !defined(VELOCITY_PASS) && !defined(FX_SPRITE) && !defined(FACE_UP)
	if (u_FoliageSSS > 0.0 && dot(var_FoliageLightDir, var_FoliageLightDir) > 1e-6)
	{
		vec3 normal = cross(dFdx(var_WSPosition), dFdy(var_WSPosition));
		normal *= inversesqrt(max(dot(normal, normal), 1e-12));
		vec3 E = var_FoliageViewDir * inversesqrt(max(dot(var_FoliageViewDir, var_FoliageViewDir), 1e-12));
		normal *= dot(normal, E) < 0.0 ? -1.0 : 1.0;
		vec3 L = var_FoliageLightDir * inversesqrt(max(dot(var_FoliageLightDir, var_FoliageLightDir), 1e-12));
		float nl = dot(normal, L);
		float forward = pow(max(dot(-E, L), 0.0), 2.0);
		float scatter = 0.25 * max(clamp((nl + 0.4) / 1.4, 0.0, 1.0) - max(nl, 0.0), 0.0)
			+ 0.65 * (0.2 + 0.8 * forward) * max(-nl, 0.0);
		vec3 tint = mix(vec3(1.0), clamp(texture(u_DiffuseMap, var_TexCoords).rgb, 0.0, 1.0), 0.5);
		out_Color.rgb += out_Color.rgb * tint * scatter;
	}
#endif
#if !defined(VELOCITY_PASS) && !defined(FX_SPRITE) && !defined(FACE_UP)
	if (u_FoliageTransmission.x > 0.5 && u_FoliageTransmissionSun.a > 0.5)
	{
		vec3 normal = cross(dFdx(var_WSPosition), dFdy(var_WSPosition));
		normal *= inversesqrt(max(dot(normal, normal), 1e-12));
		vec3 V = var_FoliageViewDir * inversesqrt(max(dot(var_FoliageViewDir, var_FoliageViewDir), 1e-12));
		vec3 L = var_FoliageLightDir * inversesqrt(max(dot(var_FoliageLightDir, var_FoliageLightDir), 1e-12));
		normal *= dot(normal, V) < 0.0 ? -1.0 : 1.0;
		// The same continuous two-sided lobe as model leaves.
		if (ThinLeafBacklight(normal, V, L) > 0.0)
		{
			float visibility = TransmissionSunVisibility(var_WSPosition, L, normal);
          #if defined(USE_FOLIAGE_SHADOW_TRANSMISSION)
            if (u_FoliageShadowTransmission > 0.0)
                visibility = max(visibility, u_FoliageShadowTransmission * ThinLeafOpaqueVisibility(
                    var_WSPosition, var_TransmissionDepth, L, u_ShadowMvp, u_ShadowMvp2, u_ShadowMvp3, u_ShadowSplits, u_ShadowBias.x));
          #endif
			if (visibility > 0.0)
				out_Color.rgb += u_FoliageTransmissionSun.rgb * visibility *
					ThinLeafTransmission(normal, V, L, transmissionAlbedo, var_TexCoords);
		}
	}
#endif
#if !defined(VELOCITY_PASS) && !defined(FX_SPRITE) && !defined(FACE_UP)
    if (u_FoliageTransmission.w > 0.5)
    {
        // Stock sprites carry baked irradiance, not a separate ambient grid.
        // Use its isotropic estimate; replace only the ambient diffuse share.
        vec3 ambientSource = max(var_Color, vec3(0));
        out_Color.rgb += ThinLeafAmbient(ambientSource, ambientSource, transmissionAlbedo, var_TexCoords) - ambientSource * transmissionAlbedo;
    }
#endif
	out_Color.a *= var_Alpha*(1.0 - alphaTestValue) + alphaTestValue;

#if defined(FX_SPRITE)
	float fxalpha = u_FxAlphaEnd - u_FxAlphaStart;
	if (u_FxAlphaEnd < 0.05)
	{
	if (var_Effectpos > 0.5)
		out_Color.a *= u_FxAlphaStart + (fxalpha * (var_Effectpos - 0.5) * 2.0);
	else
		out_Color.a *= u_FxAlphaStart + (fxalpha * (0.5 - var_Effectpos) * 2.0);
	}
	else
	{
		out_Color.a *= u_FxAlphaStart + (fxalpha * var_Effectpos);
	}
#endif

#if defined(USE_ALPHA_TEST)
	if (u_AlphaTestType == ALPHA_TEST_GT0)
	{
		if (out_Color.a == 0.0)
			discard;
	}
	else if (u_AlphaTestType == ALPHA_TEST_LT128)
	{
		if (out_Color.a >= 0.5)
			discard;
	}
	else if (u_AlphaTestType == ALPHA_TEST_GE128)
	{
		if (out_Color.a < 0.5)
			discard;
	}
	else if (u_AlphaTestType == ALPHA_TEST_GE192)
	{
		if (out_Color.a < 0.75)
			discard;
	}
	else if (u_AlphaTestType == ALPHA_TEST_E255)
	{
		if (out_Color.a < 1.00)
			discard;
	}
#endif

#if !defined(VELOCITY_PASS)
	if (u_MaterialDebug.a >= 2.5)
	{
		out_Color = vec4(u_MaterialDebug.rgb, 1.0);
		out_Glow = vec4(0.0);
		return;
	}
	if (u_FoliageDebug.a > 0.0)
    {
        out_Color.rgb = u_FoliageDebug.rgb;
        if (abs(u_FoliageDebug.a - 1.25) < 0.01)
            out_Color.rgb = normalize(cross(dFdx(var_WSPosition), dFdy(var_WSPosition))) * 0.5 + 0.5;
    }
#endif

#if defined(USE_FOG)
#if defined(USE_FROXEL_FOG)
	// froxel volume of the main view (r_volumetricFog 2): transmittance and
	// in-scattering up to the sprite, or none when the composite applies it
	if (u_FroxelFogMode != 0)
	{
		if (u_FroxelFogMode == 1)
		{
			vec4 froxelFog = FroxelFog(var_WSPosition);
	#if defined(ADDITIVE_BLEND)
			out_Color.rgb *= froxelFog.a;
	#else
			out_Color.rgb = out_Color.rgb * froxelFog.a + froxelFog.rgb;
	#endif
		}
	#if defined(USE_FROXEL_RGB)
		else if (u_FroxelFogMode == 3)
		{
			// RGB extinction (r_volumetricFogRGBExtinction)
			vec3 froxelT;
			vec3 froxelS = FroxelFogRGB(var_WSPosition, froxelT);
		#if defined(ADDITIVE_BLEND)
			out_Color.rgb *= froxelT;
		#else
			out_Color.rgb = out_Color.rgb * froxelT + froxelS;
		#endif
		}
	#endif
	}
	else
	{
#endif
	Fog fog = u_Fogs[u_FogIndex];
	vec4 fogColorOpacity = CalcFog(u_ViewOrigin, var_WSPosition, fog);
#if defined(ADDITIVE_BLEND)
	out_Color.rgb *= fogColorOpacity.rgb * (1.0 - fogColorOpacity.a);
#else
#if defined(USE_VOLUMETRIC_FOG)
	out_Color.rgb = out_Color.rgb * (1.0-fogColorOpacity.a) + fogColorOpacity.rgb;
#else
	out_Color.rgb = mix(out_Color.rgb, fogColorOpacity.rgb, fogColorOpacity.a);
#endif
#endif
#if defined(USE_FROXEL_FOG)
	}
#endif
#endif

#if defined(ADDITIVE_BLEND)
	out_Color.rgb *= out_Color.a;
#endif

#if defined(VELOCITY_PASS)
	vec2 currentPos = (var_Position.xy / var_Position.w) * 0.5 + 0.5;
	vec2 prevPos = (var_prevPosition.xy / var_prevPosition.w) * 0.5 + 0.5;
	vec2 motionVector = currentPos - prevPos;

	motionVector -= u_currentJitter / r_FBufScale.xy;
	motionVector -= u_previousJitter / r_FBufScale.xy;

	out_Color = vec4(motionVector, 0.0, 1.0);
#else
	out_Glow = vec4(0.0);
#endif
	
}
