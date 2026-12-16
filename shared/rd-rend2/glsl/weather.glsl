/*[Vertex]*/
uniform vec2 u_ZoneOffset[9];

uniform sampler2D u_ShadowMap;
uniform mat4 u_ShadowMvp;
uniform vec4 u_ViewInfo;

// 0 legacy particle (snow, spacedust, sand, fog), 1 rain streak (r_rainStreaks)
uniform int u_WeatherType;
uniform vec4 u_RainStreak;	// width scale, length scale, weather depth range
uniform vec3 u_CameraVelocity;

in vec3 attr_Position;
in vec3 attr_Color;  // velocity

out vec3 var_Velocity;
out int var_Culled;
out vec4 var_Rand;
out vec3 var_RainUp;

#if defined(USE_LIQUIDS)
// r_volumetricWater (tr_liquid.cpp RB_LiquidWeatherSetupDraw): no weather inside a liquid brush.
// The Liquids block of liquid_common.glsl (the same layout, a fragment library there); only the
// brush count, bounds and planes are read here.
layout(std140) uniform Liquids
{
	vec4 u_LiquidParams;		// x: brushes in the block
	vec4 u_LiquidCaustics;
	vec4 u_LiquidView;
	vec4 u_LiquidCausticSurface;
	vec4 u_LiquidCausticDebug;
	vec4 u_LiquidCausticLights;
	vec4 u_LiquidMaterial[6];
	vec4 u_LiquidMins[MAX_GPU_LIQUIDS];	// bounds, w: first plane
	vec4 u_LiquidMaxs[MAX_GPU_LIQUIDS];	// w: planes + 64 * medium + 256 * class
	vec4 u_LiquidWaveParams[MAX_GPU_LIQUIDS * 8];
	vec4 u_LiquidWaveTerms[MAX_GPU_LIQUIDS * 8];
	vec4 u_LiquidWaveOmega[MAX_GPU_LIQUIDS * 2];
	ivec4 u_LiquidSlices[FROXEL_MAX_SLICES / 4];
};
uniform samplerBuffer u_LiquidPlanes;
uniform vec4 u_LiquidSurface;	// x 1 = drop weather inside the liquids of the block

bool WeatherInLiquid(in vec3 p)
{
	if (u_LiquidSurface.x < 0.5)
		return false;
	int n = int(u_LiquidParams.x);
	for (int i = 0; i < n; i++)
	{
		if (any(lessThan(p, u_LiquidMins[i].xyz)) || any(greaterThan(p, u_LiquidMaxs[i].xyz)))
			continue;
		int first = int(u_LiquidMins[i].w);
		int count = int(u_LiquidMaxs[i].w) & 63;
		bool inside = true;
		for (int k = 6; k < count && inside; k++)
		{
			vec4 plane = texelFetch(u_LiquidPlanes, first + k);
			inside = dot(plane.xyz, p) - plane.w <= 0.0;
		}
		if (inside)
			return true;
	}
	return false;
}
#endif

// Per particle variation. The seed is the VBO slot (gl_VertexID includes the
// chunk's first vertex): transform feedback keeps the slot order, so a
// particle keeps its look while it falls and moves.
uint HashUint(uint x)
{
	x ^= x >> 16;
	x *= 0x7feb352du;
	x ^= x >> 15;
	x *= 0x846ca68bu;
	x ^= x >> 16;
	return x;
}

void main()
{
	gl_Position = vec4(
		attr_Position.xy + u_ZoneOffset[0],
		attr_Position.z,
		1.0);

	if (u_WeatherType == 1)
	{
		uint h = HashUint(uint(gl_VertexID) * 747796405u + 2891336453u);
		var_Rand = vec4(uvec4(h, h >> 8, h >> 16, h >> 24) & uvec4(255u)) / 255.0;
		// Camera motion changes the trail alignment, not the drop's optical axis.
		var_RainUp = vec3(-attr_Color.xy, max(-attr_Color.z, 0.05));

		// velocity relative to the moving camera, never degenerating to a
		// horizontal velocity (spawned particles start at rest)
		vec3 velocity = attr_Color - u_CameraVelocity;
		float fallSpeed = max(-attr_Color.z, 0.0);
		velocity.z = min(velocity.z, -max(0.3 * fallSpeed, 0.05));

		// tilt: the legacy offset.xy += offset.z * v.xy / v.z, bounded at 3:1
		vec2 tilt = velocity.xy / velocity.z;
		float tiltLength = length(tilt);
		if (tiltLength > 3.0)
			tilt *= 3.0 / tiltLength;

		// The trail represents a short exposure of the moving drop. Smaller
		// drops tend to have shorter traces, with overlap between sizes.
		float exposure = mix(0.28, 0.74, var_Rand.y) * mix(0.8, 1.2, var_Rand.x);
		float halfLength = u_ViewInfo.y * u_RainStreak.y * exposure *
			clamp(-velocity.z / 1.4, 0.12, 2.0);
		var_Velocity = vec3(tilt, halfLength);
		var_Culled = 0;
#if defined(USE_LIQUIDS)
		// the streak's center under a liquid surface: under water, not drawn
		if (WeatherInLiquid(gl_Position.xyz))
			var_Culled = 1;
#endif
		return;
	}

	var_Rand = vec4(0.0);
	var_RainUp = vec3(0.0, 0.0, 1.0);

	var_Velocity = attr_Color;
	var_Velocity.z = min(-0.00001, var_Velocity.z);

	vec4 velocitiyOffset = u_ViewInfo.y * vec4(-var_Velocity.xy/var_Velocity.z, var_Velocity.z, 0.0);
	velocitiyOffset.xyz = mix(vec3(0.0), velocitiyOffset.xyz, float(attr_Color.z != 0.0));
	var_Velocity.z *= u_ViewInfo.z;

	vec4 depthPosition = u_ShadowMvp * (gl_Position + velocitiyOffset);
	depthPosition.xyz = depthPosition.xyz / depthPosition.w * 0.5 + 0.5;
	float depthSample = texture(u_ShadowMap, depthPosition.xy).r;

	var_Culled = int(depthPosition.z > depthSample);
	if (var_Culled == 0)
	{
		depthPosition = u_ShadowMvp * (gl_Position + velocitiyOffset -(vec4(0.0, 0.0, u_ViewInfo.y, 0.0)));
		var_Culled -= int((depthPosition.z / depthPosition.w * 0.5 + 0.5) > depthSample);
	}
#if defined(USE_LIQUIDS)
	if (WeatherInLiquid(gl_Position.xyz))
		var_Culled = 1;
#endif
}

/*[Geometry]*/
layout(points) in;
layout(triangle_strip, max_vertices = 4) out;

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

uniform vec4 u_ViewInfo;
uniform vec4 u_Color;
uniform mat4 u_ShadowMvp;
uniform sampler2D u_ShadowMap;

uniform int u_WeatherType;
uniform vec4 u_RainStreak;	// width scale, length scale, weather depth range
uniform vec4 u_RainShade;	// opacity, lighting mix, world size of a pixel at distance 1, debug
uniform vec4 u_RainFlow;
uniform vec4 u_RainLod;		// near distance, mid/far distance, density floor, active/debug
uniform vec4 u_RainLight;	// light without a grid, light grid valid
uniform int u_RainProfileEnabled;
uniform sampler3D u_VolumetricLightMap;
uniform vec3 u_LightGridOrigin;
uniform vec3 u_LightGridCellInverseSize;

in vec3 var_Velocity[];
in int  var_Culled[];
in vec4 var_Rand[];
in vec3 var_RainUp[];

out vec3 var_TexCoordAlpha;
out vec3 var_RainContact;		// clearance above the rain occluder (world units), near fade, far fade
flat out vec4 var_RainColor;	// tint * light, contact fade length
flat out vec4 var_RainDebug;
flat out vec3 var_RainProfile;	// view slice, profile fade, oscillation channel
flat out vec3 var_RainSunProfile;
flat out vec3 var_RainLocalProfile;

float Luminance(vec3 color)
{
	return dot(color, vec3(0.2126, 0.7152, 0.0722));
}

// Lightmap equivalent light at the particle: 1 = a surface at full texture
// brightness, which is the brightness the legacy tint assumed.
vec3 RainStaticLight(vec3 position, out vec3 directional)
{
	vec3 light = u_RainLight.rgb;
	if (u_RainLight.w > 0.5)
	{
		vec3 gridSize = vec3(textureSize(u_VolumetricLightMap, 0));
		vec3 cell = (position - u_LightGridOrigin) * u_LightGridCellInverseSize;
		light = texture(u_VolumetricLightMap, (cell + 0.5) / gridSize).rgb;
	}

	// Droplets transmit light strongly when viewed toward the source. Use
	// the grid irradiance to limit the forward lobe in shaded areas.
	float sunLuminance = Luminance(u_PrimaryLightAmbient + u_PrimaryLightColor);
	directional = vec3(0.0);
	if (sunLuminance > 1e-4)
	{
		float sunVisibility = clamp(Luminance(light) / sunLuminance, 0.0, 1.0);
		vec3 viewDir = normalize(position - u_ViewOrigin);
		float forward = max(dot(viewDir, u_PrimaryLightOrigin.xyz), 0.0);
		directional = u_PrimaryLightColor * sunVisibility *
			(0.24 * pow(forward, 4.0) + 0.76 * pow(forward, 24.0));
	}
	light = mix(vec3(1.0), light + directional, u_RainShade.y);
	directional *= u_RainShade.y;
	return light;
}

// CAVE's angles are measured in the drop's vertical frame. The horizontal
// profiles are mirrored about the view plane, and we integrate across width.
vec3 RainProfileSource(vec3 up, vec3 viewPlane, vec3 light, float weight)
{
	if (weight <= 0.0)
		return vec3(0.0);
	float vertical = clamp(dot(up, light), -1.0, 1.0);
	vec3 lightPlane = light - up * vertical;
	float relative = dot(viewPlane, lightPlane) *
		inversesqrt(max(dot(lightPlane, lightPlane), 1e-8));
	float elevation = (degrees(asin(vertical)) + 90.0) / 20.0;
	float azimuth = clamp((degrees(acos(clamp(relative, -1.0, 1.0))) - 10.0) / 20.0, 0.0, 8.0);
	return vec3(elevation, azimuth, weight);
}

float WeatherDepth(vec3 position)
{
	vec4 depthPosition = u_ShadowMvp * vec4(position, 1.0);
	return depthPosition.z / depthPosition.w * 0.5 + 0.5;
}

void EmitRain()
{
	const vec2 corners[] = vec2[](
		vec2(-1.0, -1.0),
		vec2( 1.0, -1.0),
		vec2(-1.0,  1.0),
		vec2( 1.0,  1.0)
	);
	vec3 P = gl_in[0].gl_Position.xyz;
	vec3 V = u_ViewOrigin - P;
	float viewDistance = length(V);
	float fadeDistance = u_ViewInfo.w;
	if (viewDistance < 16.0 || viewDistance >= fadeDistance)
		return;
	vec4 rand = var_Rand[0];
	float lodAlpha = 1.0;
	bool lodDebug = u_RainLod.w > 1.5;
	if (u_RainLod.w > 0.5)
	{
		// Thin stable particle IDs rather than contiguous draw ranges. The
		// retained streaks compensate opacity up to 4x; below that AA-safe cap
		// density, rather than a few saturated lines, carries the transition.
		float density = mix(1.0, u_RainLod.z,
			smoothstep(u_RainLod.x, u_RainLod.y, viewDistance));
		float handoff = 1.0 - smoothstep(u_RainLod.x, u_RainLod.y, viewDistance);
		float lodRand = fract(dot(rand, vec4(1.0, 57.0, 113.0, 241.0)));
		if (!lodDebug && (viewDistance >= u_RainLod.y || lodRand > density))
			return;
		lodAlpha = handoff * min(4.0, 1.0 / max(density, 1e-4));
	}

	vec3 axis = vec3(var_Velocity[0].xy, 1.0);
	float sheetWeight = 1.0;
	if (u_RainStreak.w >= 0.0)
	{
		vec2 sheet = P.xy + P.z * vec2(0.31, -0.23);
		float gust = sin(sheet.x * 0.014 + sheet.y * 0.009 - u_RainStreak.w * 2.2);
		axis.xy += vec2(0.12, -0.07) * gust;
		sheetWeight = (1.0 + 0.36 * gust) * mix(0.65, 1.35, smoothstep(80.0, 550.0, viewDistance));
	}
	if (u_RainFlow.z > 0.0)
	{
		vec2 drift = u_RainFlow.xy / (1.0 + length(u_RainFlow.xy));
		vec2 q = P.xy + drift * (P.z * 0.65 - u_RainFlow.w * 180.0);
		float wave = sin(dot(q, vec2(0.026, 0.018)) + sin(q.y * 0.012));
		sheetWeight *= mix(1.0, 0.4 + 2.1 * smoothstep(-0.5, 1.0, wave), u_RainFlow.z);
		vec4 depth = u_ShadowMvp * vec4(P, 1.0);
		float surface = textureLod(u_ShadowMap, depth.xy / depth.w * 0.5 + 0.5, 0.0).r;
		float height = (surface - WeatherDepth(P)) * u_RainStreak.z;
		float shear = u_RainFlow.z * (1.0 - smoothstep(0.0, 100.0, height));
		vec4 upstream = u_ShadowMvp * vec4(P - vec3(drift * 65.0, 0.0), 1.0);
		float upDepth = textureLod(u_ShadowMap, upstream.xy / upstream.w * 0.5 + 0.5, 0.0).r;
		float wake = smoothstep(4.0, 50.0, abs(surface - upDepth) * u_RainStreak.z);
		axis.xy += vec2(-drift.y, drift.x) * shear * wake * 0.35 * sin(dot(q, vec2(0.09, 0.13)));
		axis.xy -= drift * shear * (0.6 + 0.25 * wave);
	}
	vec3 across = cross(V, axis);
	float acrossSquared = dot(across, across);
	if (acrossSquared < 1e-5)
		return;
	vec3 side = across * inversesqrt(acrossSquared);
	// Limit angular length in the foreground, including strongly slanted rain.
	float verticalExtent = min(var_Velocity[0].z, 0.045 * viewDistance / length(axis));
	vec3 halfTrail = axis * verticalExtent;
	vec4 depthPosition = u_ShadowMvp * vec4(P - halfTrail, 1.0);
	float depthSample = textureLod(u_ShadowMap, depthPosition.xy / depthPosition.w * 0.5 + 0.5, 0.0).r;
	if (WeatherDepth(P + halfTrail) > depthSample)
		return;

	float presetWidth = u_ViewInfo.x * u_RainStreak.x;
	float radius = presetWidth * mix(0.07, 0.32, rand.x * rand.x);
	// Camera block basis vectors are scaled to the far plane.
	float viewDepth = dot(-V, u_ViewForward) / _u_ViewInfo.y;
	float pixelSize = max(viewDepth, 1.0) * u_RainShade.z;
	// Broaden the profile by the pixel filter and a little foreground defocus.
	// Reduce its peak by the same ratio to preserve integrated coverage.
	float filterWidth = pixelSize * mix(0.90, 0.62, smoothstep(25.0, 110.0, viewDistance));
	if (u_RainStreak.w >= 0.0)
		radius = min(radius, 0.72 * pixelSize);
	if (rand.w > 0.94)
		filterWidth *= 1.0 + u_RainFlow.z * 1.8 * (1.0 - smoothstep(40.0, 145.0, viewDistance));
	float profileWidth = length(vec2(radius, filterWidth));
	// Keep the ribbon inside the CPU chunk bounds, including at low resolutions.
	float halfWidth = min(2.4 * profileWidth, max(1.15 * presetWidth, 0.5 * pixelSize) + 4.0);
	float subPixel = radius / profileWidth;

	float brightness = sheetWeight * mix(0.52, 1.48, rand.z * rand.z);
	float projectedLength = 2.0 * verticalExtent * sqrt(acrossSquared) / viewDistance;
	float motionFade = smoothstep(0.0, 1.25 * pixelSize, projectedLength);
	float opacity = u_Color.a * u_RainShade.x * mix(0.72, 1.0, rand.w) * subPixel * lodAlpha * motionFade;
	vec3 sun;
	vec3 staticLight = RainStaticLight(P, sun);
	WeatherDynamicResult dynamic = WeatherDynamicLight(P, vec3(0.0, 0.0, 1.0), 0.0);
	vec3 light = WeatherComposeLighting(staticLight, dynamic);
	vec3 profile = vec3(0.0);
	vec3 sunProfile = vec3(0.0);
	vec3 localProfile = vec3(0.0);
	if (u_RainProfileEnabled != 0 && u_RainDynamic.z == 0.0)
	{
		// Fade with projected length so unresolved highlights converge to
		// the analytical profile before they can alias.
		profile.y = smoothstep(8.0, 24.0, projectedLength / pixelSize);
		if (profile.y > 0.0)
		{
			vec3 up = normalize(var_RainUp[0]);
			vec3 view = V / viewDistance;
			float vertical = clamp(dot(up, view), -1.0, 1.0);
			vec3 viewPlane = view - up * vertical;
			viewPlane *= inversesqrt(max(dot(viewPlane, viewPlane), 1e-8));
			// The downloadable database covers one camera hemisphere.
			profile.x = min(degrees(asin(abs(vertical))) / 20.0, 4.0);
			profile.z = floor(fract(dot(rand, vec4(53.0, 101.0, 167.0, 197.0))) * 4.0);
			float energy = max(Luminance(light), 1e-4);
			sunProfile = RainProfileSource(up, viewPlane, u_PrimaryLightOrigin.xyz, Luminance(sun) / energy);
			localProfile = RainProfileSource(up, viewPlane, dynamic.primaryDirection, dynamic.primaryImportance / energy);
		}
	}
	vec3 tint = u_Color.rgb / max(u_Color.a, 1e-4);
	vec3 scatter = tint * light * brightness / (1.0 + 0.35 * Luminance(light));
	vec4 rainColor = vec4(scatter, clamp(halfTrail.z * 0.4, 1.0, 5.0));
	vec4 debugColor = vec4(light, subPixel);
	if (u_RainShade.w == 5.0)
		debugColor = vec4(rand.xyz, 1.0);
	else if (lodDebug)
	{
		float middle = smoothstep(u_RainLod.x, u_RainLod.y, viewDistance);
		vec3 band = viewDistance <= u_RainLod.x ? vec3(0.1, 1.0, 0.2) :
			viewDistance < u_RainLod.y ? mix(vec3(1.0, 0.8, 0.05), vec3(0.2, 0.5, 1.0), middle) :
			vec3(0.1, 0.35, 1.0);
		debugColor = vec4(band, 1.0);
	}

	for (int i = 0; i < 4; ++i)
	{
		vec3 worldPos = P + corners[i].x * halfWidth * side + corners[i].y * halfTrail;
		gl_Position = u_viewProjectionMatrix * vec4(worldPos, 1.0);

		float vertexDistance = distance(u_ViewOrigin, worldPos);
		float nearFade = smoothstep(20.0, 64.0, vertexDistance);
		float farFade = 1.0 - smoothstep(0.15 * fadeDistance, fadeDistance, vertexDistance);
		float clearance = (depthSample - WeatherDepth(worldPos)) * u_RainStreak.z;

		var_TexCoordAlpha = vec3(corners[i].x * halfWidth / profileWidth,
			0.5 - 0.5 * corners[i].y, opacity * nearFade * farFade);
		var_RainContact = vec3(clearance, nearFade, farFade);
		var_RainColor = rainColor;
		var_RainDebug = debugColor;
		var_RainProfile = profile;
		var_RainSunProfile = sunProfile;
		var_RainLocalProfile = localProfile;
		EmitVertex();
	}
	EndPrimitive();
}

void main()
{
	if (u_WeatherType == 1)
	{
		if (var_Culled[0] == 0)
			EmitRain();
		return;
	}

	vec3 offsets[] = vec3[](
		vec3(-u_ViewInfo.x, -u_ViewInfo.y, 0.0),
		vec3( u_ViewInfo.x, -u_ViewInfo.y, 0.0),
		vec3(-u_ViewInfo.x,  u_ViewInfo.y, 0.0),
		vec3( u_ViewInfo.x,  u_ViewInfo.y, 0.0)
	);

	const vec2 texcoords[] = vec2[](
		vec2(1.0, 1.0),
		vec2(0.0, 1.0),
		vec2(1.0, 0.0),
		vec2(0.0, 0.0)
	);

	if (var_Culled[0] <= 0)
	{
		vec3 P = gl_in[0].gl_Position.xyz;
		vec3 V = u_ViewOrigin - P;
		vec2 toCamera = normalize(vec2(V.y, -V.x));
		for (int i = 0; i < 4; ++i)
		{
			vec3 offset = vec3(offsets[i].x * toCamera.xy, offsets[i].y);
			if (var_Velocity[0].z != 0.0)
				offset.xy += offset.z * var_Velocity[0].xy / var_Velocity[0].z;
			vec4 worldPos = vec4(P + offset, 1.0);
			gl_Position = u_viewProjectionMatrix * worldPos;

			float distance = distance(u_ViewOrigin, worldPos.xyz);
			float alpha = (u_ViewInfo.w - distance) / u_ViewInfo.w;
			if (var_Culled[0] < 0 && offsets[i].y < 0.0)
				alpha = 0.0;

			var_TexCoordAlpha = vec3(texcoords[i], clamp(alpha, 0.0, 1.0));
			var_RainContact = vec3(0.0);
			var_RainColor = vec4(0.0);
			var_RainDebug = vec4(0.0);
			var_RainProfile = vec3(0.0);
			var_RainSunProfile = vec3(0.0);
			var_RainLocalProfile = vec3(0.0);
			EmitVertex();
		}
		EndPrimitive();
	}
}

/*[Fragment]*/
uniform vec4 u_Color;
uniform sampler2D u_DiffuseMap;
uniform sampler2D u_DeluxeMap;	// optional CAVE streak profiles

uniform int u_WeatherType;
uniform vec4 u_RainShade;	// opacity, lighting mix, world size of a pixel at distance 1, debug

in vec3 var_TexCoordAlpha;
in vec3 var_RainContact;
flat in vec4 var_RainColor;
flat in vec4 var_RainDebug;
flat in vec3 var_RainProfile;
flat in vec3 var_RainSunProfile;
flat in vec3 var_RainLocalProfile;

out vec4 out_Color;
out vec4 out_Glow;

// Layout produced by build_rain_streak_profiles.py: 9 azimuth rows per
// elevation, 10 elevations per view, then 5 environment rows. Linear texture
// filtering interpolates along the streak and across adjacent azimuth rows.
float SampleRainProfile(float along, float row, int channel)
{
	vec2 uv = vec2((along * 63.0 + 0.5) / 64.0, (row + 0.5) / 512.0);
	return textureLod(u_DeluxeMap, uv, 0.0)[channel] * 2.5;
}

float RainProfileAtView(float along, float baseRow, vec2 source, int channel)
{
	float elevation = floor(source.x);
	float row = baseRow + source.y;
	float lower = SampleRainProfile(along, row + elevation * 9.0, channel);
	float upper = SampleRainProfile(along, row + min(elevation + 1.0, 9.0) * 9.0, channel);
	return mix(lower, upper, fract(source.x));
}

float DirectionalRainProfile(float along, float view, vec2 source, int channel)
{
	float lower = RainProfileAtView(along, floor(view) * 90.0, source, channel);
	float upper = RainProfileAtView(along, min(floor(view) + 1.0, 4.0) * 90.0, source, channel);
	return mix(lower, upper, fract(view));
}

void main()
{
	if (u_WeatherType == 1)
	{
		// A narrow optical profile with a soft shutter envelope. The falling
		// end is a little sharper, without giving the trace a solid head.
		float x = var_TexCoordAlpha.x;
		float along = var_TexCoordAlpha.y;
		float coverage = exp2(-1.442695 * x * x) * (1.0 - smoothstep(1.6, 2.4, abs(x)));
		coverage *= smoothstep(0.0, 0.46, along) * (1.0 - smoothstep(0.82, 1.0, along));

		// fade out over the last units above the rain occluder
		float clearance = var_RainContact.x;
		float contact = smoothstep(0.0, var_RainColor.w, clearance);
		float exposure = coverage * var_TexCoordAlpha.z * contact;

		// A blurred drop primarily scatters light. Keep extinction small so
		// unlit drops do not paint dark lines across the sky.
		float profile = 1.0;
		if (var_RainProfile.y > 0.0)
		{
			float view = var_RainProfile.x;
			int channel = int(var_RainProfile.z);
			float ambient = SampleRainProfile(along, 450.0 + view, channel);
			profile = ambient;
			if (var_RainSunProfile.z > 0.0)
				profile += var_RainSunProfile.z * (DirectionalRainProfile(along, view, var_RainSunProfile.xy, channel) - ambient);
			if (var_RainLocalProfile.z > 0.0)
				profile += var_RainLocalProfile.z * (DirectionalRainProfile(along, view, var_RainLocalProfile.xy, channel) - ambient);
			profile = mix(1.0, profile, var_RainProfile.y);
		}
		out_Color = vec4(var_RainColor.rgb * (exposure * profile), min(0.045 * exposure, 1.0));
		// glow alpha 0 keeps the bloom buffer behind the rain untouched
		out_Glow = vec4(0.0);

		int debugMode = int(u_RainShade.w);
		if (debugMode > 0)
		{
			vec3 debugColor = vec3(coverage);
			if (debugMode == 2)
				debugColor = vec3(1.0 - var_RainContact.y, var_RainContact.y * var_RainContact.z, 1.0 - var_RainContact.z);
			else if (debugMode == 3)
				debugColor = var_RainDebug.rgb * 0.5;
			else if (debugMode == 4)
				debugColor = clearance < 0.0 ? vec3(1.0, 0.0, 1.0) : mix(vec3(1.0, 0.0, 0.0), vec3(0.0, 1.0, 0.0), contact);
			else if (debugMode == 5)
				debugColor = var_RainDebug.rgb;
			else if (debugMode == 6)
				debugColor = var_RainDebug.rgb;
			// opaque over the streak so the value is readable; contact keeps
			// its hidden part (magenta) visible
			float mask = step(0.05, coverage);
			out_Color = vec4(debugColor * mask, mask);
		}
		return;
	}

	out_Color = texture(u_DiffuseMap, var_TexCoordAlpha.xy) * u_Color * var_TexCoordAlpha.z;

	out_Glow.rgb = vec3(0.0);
	out_Glow.a = out_Color.a;
}
