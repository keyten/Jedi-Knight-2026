/*[Geometry]*/
// Dynamic lighting shared by weather.glsl and weatherSplash.glsl. The
// renderer's Forward+ buffers remain the source of truth; the Lights block is
// the legacy/failure fallback. Work is bounded independently of scene light
// count because this runs once per emitted weather particle.

layout(std140) uniform Camera
{
	mat4 u_viewProjectionMatrix;
	vec4 _u_ViewInfo;
	vec3 u_ViewOrigin;
	vec3 u_ViewForward;
	vec3 u_ViewLeft;
	vec3 u_ViewUp;
	ivec4 u_FPlusGrid;
	vec4 u_FPlusParams;
	vec4 u_FPlusParams2;
	vec4 u_FPlusDebug;
};

struct WeatherLight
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
	mat4 _u_WeatherShadowMvp;
	mat4 _u_WeatherShadowMvp2;
	mat4 _u_WeatherShadowMvp3;
	vec4 _u_WeatherShadowSplits;
	vec4 _u_WeatherShadowBlend;
	vec4 _u_WeatherShadowTexelSize;
	vec4 _u_WeatherShadowDepthSpan;
	vec4 _u_WeatherShadowBias;
	vec4 _u_WeatherShadowPcss;
	vec4 _u_WeatherShadowDebug;
	int u_NumLights;
	WeatherLight u_Lights[32];
};

uniform samplerBuffer u_FPlusLights;
uniform usamplerBuffer u_FPlusGridMap;
uniform usamplerBuffer u_FPlusIndexMap;
// x: 0 current/static only, 1 strongest dynamic, 2 limited cluster lights
// y: output light limit, z: debug (1 static, 2 dynamic, 3 selected count)
// w: candidate cap (8) plus bit 0 for local lights and bit 1 for sampled statistics
uniform vec4 u_RainDynamic;

#define WEATHER_FPLUS_LIGHT_TEXELS 5
#define WEATHER_FPLUS_TYPE_RECT 1.0
#define WEATHER_MAX_CANDIDATES 8

#ifdef USE_RAIN_LIGHTING_STATS
layout(std430, binding = 0) buffer RainLightingStats
{
	uint rainParticles;
	uint rainConsidered;
	uint rainSelected;
	uint rainLocalConsidered;
	uint rainLocalSelected;
	uint rainBackFace;
	uint rainOutOfReach;
	uint rainBelowThreshold;
	uint rainShadowRejected;
	uint rainFixtureHits[256]; // MAX_RENDER_DLIGHTS
};
#endif

struct WeatherDynamicResult
{
	vec3 light;
	float selected;
	vec3 primaryDirection;
	float primaryImportance;
};

float WeatherLuminance(vec3 color)
{
	return dot(color, vec3(0.2126, 0.7152, 0.0722));
}

// Matches lightall.glsl: inverse-square metres and an edge-only range window
// in physical mode, exact Q3 finite-radius attenuation in compatibility mode.
float WeatherPointAttenuation(vec3 receiverToLight, float radius, float sourceRadius,
	vec4 spot, float cosInner)
{
	float distanceSq = max(dot(receiverToLight, receiverToLight), 1e-8);
#if defined(USE_PHYSICAL_PBR)
	float x = sqrt(distanceSq) / max(radius, 1e-4);
	float edge = clamp((x - 0.8) / 0.2, 0.0, 1.0);
	float window = 1.0 - edge * edge * (3.0 - 2.0 * edge);
	float attenuation = window / (max(distanceSq, sourceRadius * sourceRadius) *
		PBR_METERS_PER_WORLD_UNIT_SQUARED);
#else
	distanceSq = max(distanceSq, 1.0);
	float attenuation = clamp(0.5 * radius * radius / distanceSq - 0.5, 0.0, 1.0);
#endif
	if (attenuation <= 0.0)
		return 0.0;
	vec3 L = receiverToLight * inversesqrt(distanceSq);
	return attenuation * smoothstep(spot.w, cosInner, dot(-L, spot.xyz));
}

int WeatherFPlusSlice(vec3 position)
{
	int slices = int(u_FPlusParams.y);
	if (slices <= 1)
		return 0;
	float depth = dot(position - u_ViewOrigin, u_ViewForward) / _u_ViewInfo.y;
	if (depth <= u_FPlusParams2.w)
		return 0;
	return clamp(1 + int(floor(log2(depth) * u_FPlusParams.z + u_FPlusParams.w)), 1, slices - 1);
}

ivec2 WeatherFPlusList(vec3 position)
{
	// Geometry shaders have no gl_FragCoord. Project the particle centre and
	// address the same screen tile. The last partial tile is conservatively
	// represented by the normalized grid extent.
	vec4 clip = u_viewProjectionMatrix * vec4(position, 1.0);
	vec2 screen = clip.xy / max(abs(clip.w), 1e-6) * 0.5 + 0.5;
	ivec2 tile = clamp(ivec2(screen * vec2(u_FPlusGrid.zw)),
		ivec2(0), u_FPlusGrid.zw - ivec2(1));
	int cluster = (WeatherFPlusSlice(position) * u_FPlusGrid.w + tile.y) *
		u_FPlusGrid.z + tile.x;
	uvec4 cell = texelFetch(u_FPlusGridMap, u_FPlusGrid.x + cluster);
	return ivec2(int(cell.x), int(cell.y));
}

vec3 WeatherLightResponse(vec3 position, vec3 viewDirection, vec3 normal, float surfaceResponse,
	vec3 lightOrigin, vec3 lightColor, float radius, vec4 spot, float cosInner,
	float sourceRadius,
	out float importance, out vec3 direction)
{
	vec3 toLight = lightOrigin - position;
	float attenuation = WeatherPointAttenuation(toLight, radius, sourceRadius, spot, cosInner);
	vec3 L = toLight * inversesqrt(max(dot(toLight, toLight), 1.0));
	direction = L;
	// Streaks are tiny scattering cylinders; splashes also receive a broad
	// diffuse response so crowns and sprays do not wink out as their cards turn.
	float incidence = mix(0.55 + 0.45 * abs(dot(L, viewDirection)),
		0.25 + 0.75 * max(dot(normal, L), 0.0), surfaceResponse);
	vec3 contribution = lightColor * (attenuation * incidence);
	importance = WeatherLuminance(contribution);
	if (importance < (1.0 / 512.0))
	{
		importance = 0.0;
		return vec3(0.0);
	}
	return contribution;
}

#ifdef USE_RAIN_LIGHTSCENE
uniform sampler2DArrayShadow u_LtcShadowMap;

#define WEATHER_LIGHTSCENE_RECT 16384
#define WEATHER_LTC_SHADOW_SAMPLES 4 // LTC_STATIC_SHADOW_SAMPLES
const float WeatherGauss = 0.57735026919; // R_LtcShadowSampleOrigin

float WeatherRectShadow(vec3 ray, float farPlane, int cube)
{
	// Same cube orientation, near and far planes as the LTC world shadow.
	vec3 a = abs(ray);
	float z = max(a.x, max(a.y, a.z));
	if (z <= 1.0) return 1.0;
	vec2 uv;
	int face;
	if (a.z == z)
	{
		face = ray.z < 0.0 ? 5 : 4;
		uv = vec2(ray.z < 0.0 ? -ray.x : ray.x, -ray.y);
	}
	else if (a.y == z)
	{
		face = ray.y < 0.0 ? 3 : 2;
		uv = vec2(ray.x, ray.y < 0.0 ? -ray.z : ray.z);
	}
	else
	{
		face = ray.x < 0.0 ? 1 : 0;
		uv = vec2(ray.x < 0.0 ? ray.z : -ray.z, -ray.y);
	}
	float depth = farPlane / (farPlane - 1.0) * (1.0 - 1.0 / max(z - 0.5, 1.0));
	return texture(u_LtcShadowMap, vec4(uv * (0.5 / z) + 0.5, float(cube * 6 + face), depth));
}

vec3 WeatherEvaluateLocalRect(vec3 position, vec3 viewDirection, vec3 normal, float surfaceResponse, int base,
	vec4 t0, vec3 radiance, vec4 t2, vec3 rainParams, float minimumImportance,
	out float importance, out vec3 direction
#ifdef USE_RAIN_LIGHTING_STATS
	, inout uvec4 rejected
#endif
	)
{
	importance = 0.0;
	direction = vec3(0.0);
	vec3 delta = position - t0.xyz;
	float centerDistanceSq = dot(delta, delta);
	// The emitter's half diagonal plus reach encloses its entire influence.
	// Library lights outside that sphere need no basis or shadow fetches.
	if (rainParams.z > 0.0 && centerDistanceSq > rainParams.z)
	{
#ifdef USE_RAIN_LIGHTING_STATS
		++rejected.y;
#endif
		return vec3(0.0);
	}
	vec4 right = texelFetch(u_FPlusLights, base + 3);
	vec4 up = texelFetch(u_FPlusLights, base + 4);
	float side = dot(delta, cross(right.xyz, up.xyz));
	if (side <= 0.0)
	{
#ifdef USE_RAIN_LIGHTING_STATS
		++rejected.x;
#endif
		return vec3(0.0);
	}
	vec2 local = vec2(dot(delta, right.xyz), dot(delta, up.xyz));
	vec2 closest = clamp(local, -t2.zw, t2.zw);
	vec3 ray = right.xyz * closest.x + up.xyz * closest.y - delta;
	float distanceSq = dot(ray, ray);
	float rangeSq = distanceSq / max(rainParams.x * rainParams.x, 1e-4);
	if (rangeSq >= 1.0)
	{
#ifdef USE_RAIN_LIGHTING_STATS
		++rejected.y;
#endif
		return vec3(0.0);
	}

	// Projected rectangle area over distance squared approximates its solid angle.
	// The denominator keeps the short-distance value bounded. Area and distance
	// have the same world-unit scale; the uploaded linear RGB is already radiance.
	float area = 4.0 * t2.z * t2.w;
	float d2 = max(centerDistanceSq, 1e-4);
	float solidAngle = (side * inversesqrt(d2)) * area / (d2 + area / (2.0 * M_PI));
	float rangeFade = 1.0 - rangeSq * rangeSq;
	direction = ray * inversesqrt(max(distanceSq, 1.0));
	float incidence = mix(0.55 + 0.45 * abs(dot(direction, viewDirection)),
		0.25 + 0.75 * max(dot(normal, direction), 0.0), surfaceResponse);
	vec3 contribution = radiance * (solidAngle * rangeFade * rangeFade * incidence * rainParams.y / (4.0 * M_PI));
	const float minimumVisible = 1.0 / 8192.0;
	float upperBound = WeatherLuminance(contribution);
	if (upperBound < minimumVisible || upperBound <= minimumImportance)
	{
#ifdef USE_RAIN_LIGHTING_STATS
		++rejected.z;
#endif
		return vec3(0.0);
	}

	vec3 rightTap = right.xyz * (WeatherGauss * t2.z);
	vec3 upTap = up.xyz * (WeatherGauss * t2.w);
	float farPlane = right.w + (right.w - t0.w);
	int firstCube = int(t2.x) * WEATHER_LTC_SHADOW_SAMPLES;
	int dynamicCube = int(up.w);
	float visibility = 0.0;
	for (int i = 0; i < WEATHER_LTC_SHADOW_SAMPLES; ++i)
	{
		vec3 sampleRay = -delta + ((i & 1) != 0 ? rightTap : -rightTap) +
			((i & 2) != 0 ? upTap : -upTap);
		float visible = WeatherRectShadow(sampleRay, farPlane, firstCube + i);
		if (visible > 0.0 && dynamicCube >= 0)
			visible = min(visible, WeatherRectShadow(sampleRay, farPlane, dynamicCube + i));
		visibility += visible;
	}
	visibility *= 1.0 / float(WEATHER_LTC_SHADOW_SAMPLES);
	importance = upperBound * visibility;
	if (importance < minimumVisible)
	{
#ifdef USE_RAIN_LIGHTING_STATS
		++rejected.w;
#endif
		importance = 0.0;
		return vec3(0.0);
	}
	return contribution * visibility;
}
#endif

vec3 WeatherEvaluateFPlus(vec3 position, vec3 viewDirection, vec3 normal, float surfaceResponse,
	int lightIndex, int rainFlags, float minimumImportance, out float importance, out vec3 direction
#ifdef USE_RAIN_LIGHTING_STATS
	, out bool localCandidate, inout uvec4 rejected
#endif
	)
{
	int base = u_FPlusGrid.y + lightIndex * WEATHER_FPLUS_LIGHT_TEXELS;
#ifdef USE_RAIN_LIGHTING_STATS
	localCandidate = false;
#endif
	vec4 t1 = texelFetch(u_FPlusLights, base + 1);
	vec4 t2 = texelFetch(u_FPlusLights, base + 2);
#ifdef USE_LIGHTSCENE_LOCAL
	// Local lights require rain permission independent of their surface flags.
	if (t1.w == 0.0 ? t2.w < -1.5 : (int(t2.y) & 2048) != 0)
	{
#ifdef USE_RAIN_LIGHTSCENE
		if ((rainFlags & 1) != 0 &&
			t1.w == WEATHER_FPLUS_TYPE_RECT && (int(t2.y) & WEATHER_LIGHTSCENE_RECT) != 0)
		{
#ifdef USE_RAIN_LIGHTING_STATS
			localCandidate = true;
#endif
			vec4 t0 = texelFetch(u_FPlusLights, base);
			int rainBase = rainFlags >> 2;
			vec3 rainParams = rainBase > 0 ? texelFetch(u_FPlusLights, rainBase + lightIndex).xyz :
				vec3(t0.w, 1.0, 0.0);
			return WeatherEvaluateLocalRect(position, viewDirection, normal, surfaceResponse,
				base, t0, t1.rgb, t2, rainParams, minimumImportance, importance, direction
#ifdef USE_RAIN_LIGHTING_STATS
				, rejected
#endif
				);
		}
#endif
		importance = 0.0;
		return vec3(0.0);
	}
#endif // USE_LIGHTSCENE_LOCAL
	vec4 t0 = texelFetch(u_FPlusLights, base);
	vec3 lightOrigin = t0.xyz;
	vec4 spot = vec4(0.0, 0.0, 0.0, -2.0);
	float cosInner = -1.0;

	if (t1.w == 0.0)
	{
		cosInner = t2.z;
		if (cosInner > -0.5)
			spot = texelFetch(u_FPlusLights, base + 3);
	}
	else
	{
		// A line saber or rectangle remains one light in Forward+. Approximate
		// its rain response from the closest point on the emitter, preserving
		// its authoritative color and influence radius.
		vec3 right = texelFetch(u_FPlusLights, base + 3).xyz;
		vec3 local = position - lightOrigin;
		lightOrigin += right * clamp(dot(local, right), -t2.z, t2.z);
		if (t1.w == WEATHER_FPLUS_TYPE_RECT)
		{
			vec3 up = texelFetch(u_FPlusLights, base + 4).xyz;
			lightOrigin += up * clamp(dot(local, up), -t2.w, t2.w);
		}
	}
	return WeatherLightResponse(position, viewDirection, normal, surfaceResponse, lightOrigin,
		t1.rgb, t0.w, spot, cosInner,
		t1.w == 0.0 ? texelFetch(u_FPlusLights, base + 4).y : 0.0, importance, direction);
}

vec3 WeatherEvaluateUbo(vec3 position, vec3 viewDirection, vec3 normal, float surfaceResponse,
	int lightIndex, out float importance, out vec3 direction)
{
	WeatherLight light = u_Lights[lightIndex];
#ifdef USE_LIGHTSCENE_LOCAL
	if (light.spot2.y < -1.5)
	{
		importance = 0.0;
		return vec3(0.0);
	}
#endif // USE_LIGHTSCENE_LOCAL
	return WeatherLightResponse(position, viewDirection, normal, surfaceResponse,
		light.origin.xyz, light.color, light.radius, light.spot, light.spot2.x,
		light.physical.x, importance, direction);
}

WeatherDynamicResult WeatherDynamicLight(vec3 position, vec3 normal, float surfaceResponse)
{
	WeatherDynamicResult result;
	result.light = vec3(0.0);
	result.selected = 0.0;
	result.primaryDirection = vec3(0.0);
	result.primaryImportance = 0.0;
	int mode = int(u_RainDynamic.x + 0.5);
	int rainFlags = int(u_RainDynamic.w);
#ifdef USE_RAIN_LIGHTING_STATS
	bool measure = (rainFlags & 2) != 0;
	uvec4 rejected = uvec4(0u);
	int considered = 0, locals = 0, selectedLocals = 0;
	int bestLocal = -1;
	if (measure)
		atomicAdd(rainParticles, 1u);
#endif
	if (mode <= 0)
		return result;

	bool fplus = u_FPlusParams2.z > 0.0;
	ivec2 list = fplus ? WeatherFPlusList(position) : ivec2(0, u_NumLights);
	int candidates = min(list.y, WEATHER_MAX_CANDIDATES);
	if (candidates == 0)
		return result;
	vec3 viewDirection = normalize(position - u_ViewOrigin);
	int outputLimit = mode == 1 ? 1 : clamp(int(u_RainDynamic.y + 0.5), 1, WEATHER_MAX_CANDIDATES);
	vec3 best = vec3(0.0);
	for (int k = 0; k < WEATHER_MAX_CANDIDATES; ++k)
	{
		if (k >= candidates || (mode == 2 && int(result.selected) >= outputLimit))
			break;
		int lightIndex = fplus ? int(texelFetch(u_FPlusIndexMap, list.x + k).x) : k;
		float importance;
		vec3 direction;
		vec3 contribution;
#ifdef USE_RAIN_LIGHTING_STATS
		bool localCandidate = false;
		++considered;
#endif
		if (fplus)
			contribution = WeatherEvaluateFPlus(position, viewDirection, normal, surfaceResponse,
				lightIndex, rainFlags, mode == 1 ? result.primaryImportance : 0.0, importance, direction
#ifdef USE_RAIN_LIGHTING_STATS
				, localCandidate, rejected
#endif
				);
		else
			contribution = WeatherEvaluateUbo(position, viewDirection, normal, surfaceResponse,
				lightIndex, importance, direction);
#ifdef USE_RAIN_LIGHTING_STATS
		locals += localCandidate ? 1 : 0;
#endif
		if (importance <= 0.0)
			continue;
		if (importance > result.primaryImportance)
		{
			result.primaryImportance = importance;
			result.primaryDirection = direction;
			best = contribution;
#ifdef USE_RAIN_LIGHTING_STATS
			bestLocal = localCandidate ? lightIndex : -1;
#endif
		}
		if (mode == 2)
		{
			result.light += contribution;
			result.selected += 1.0;
#ifdef USE_RAIN_LIGHTING_STATS
			if (measure && localCandidate)
			{
				++selectedLocals;
				atomicAdd(rainFixtureHits[lightIndex], 1u);
			}
#endif
		}
	}
	if (mode == 1 && result.primaryImportance > 0.0)
	{
		result.light = best;
		result.selected = 1.0;
#ifdef USE_RAIN_LIGHTING_STATS
		if (measure && bestLocal >= 0)
		{
			selectedLocals = 1;
			atomicAdd(rainFixtureHits[bestLocal], 1u);
		}
#endif
	}
#ifdef USE_RAIN_LIGHTING_STATS
	if (measure)
	{
		atomicAdd(rainConsidered, uint(considered));
		atomicAdd(rainSelected, uint(result.selected));
		atomicAdd(rainLocalConsidered, uint(locals));
		atomicAdd(rainLocalSelected, uint(selectedLocals));
		if (rejected.x > 0u) atomicAdd(rainBackFace, rejected.x);
		if (rejected.y > 0u) atomicAdd(rainOutOfReach, rejected.y);
		if (rejected.z > 0u) atomicAdd(rainBelowThreshold, rejected.z);
		if (rejected.w > 0u) atomicAdd(rainShadowRejected, rejected.w);
	}
#endif
	return result;
}

vec3 WeatherComposeLighting(vec3 staticLight, WeatherDynamicResult dynamic)
{
	int mode = int(u_RainDynamic.x + 0.5);
	int debugMode = int(u_RainDynamic.z + 0.5);
	if (debugMode == 1)
		return staticLight;
	if (debugMode == 2)
		return dynamic.light;
	if (debugMode == 3)
	{
		float limit = max(mode == 1 ? 1.0 : u_RainDynamic.y, 1.0);
		float count = clamp(dynamic.selected / limit, 0.0, 1.0);
		return mix(vec3(0.02, 0.02, 0.08), vec3(0.1, 1.0, 0.2), count);
	}
	return staticLight + dynamic.light;
}

vec3 WeatherApplyDynamicLight(vec3 staticLight, vec3 position, vec3 normal,
	float surfaceResponse)
{
	return WeatherComposeLighting(staticLight, WeatherDynamicLight(position, normal, surfaceResponse));
}
