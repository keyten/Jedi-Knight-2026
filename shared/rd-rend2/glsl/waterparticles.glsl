/*[Vertex]*/
in vec4 attr_Position;
in vec4 attr_Color;

out vec4 var_PointColor;
out float var_PointRadius;
#if defined(USE_WATER_FLUX)
in vec4 attr_TexCoord0;
out vec4 var_FragmentData;
#endif

void main()
{
	gl_Position = vec4(attr_Position.xyz, 1.0);
	var_PointColor = attr_Color;
	var_PointRadius = attr_Position.w;
#if defined(USE_WATER_FLUX)
	var_FragmentData = attr_TexCoord0;
#endif
}

/*[Geometry]*/
layout(points) in;
#if defined(USE_WATER_FLUX)
layout(triangle_strip, max_vertices = 16) out;
#else
layout(triangle_strip, max_vertices = 4) out;
#endif

layout(std140) uniform Camera
{
	mat4 u_viewProjectionMatrix;
	vec4 _u_ViewInfo;
	vec3 u_ViewOrigin;
	vec3 u_ViewForward;
	vec3 u_ViewLeft;
	vec3 u_ViewUp;
};

// [0] pixel scale, near fade start/end, outer distance
// [1] far fade band, debug view, minimum radius in pixels, bubble texture or flux strength
uniform vec4 u_WaterParticles[2];

in vec4 var_PointColor[];
in float var_PointRadius[];

out vec2 var_TexCoord;
flat out vec4 var_ParticleColor;
flat out vec4 var_ParticleCenter;
#if defined(USE_WATER_FLUX)
in vec4 var_FragmentData[];
out vec3 var_ProxyPosition;
flat out vec4 var_FoamShape;
#endif

void EmitWaterParticle(vec3 center, float radius, vec4 color, vec4 shape)
{
	float distance = length(center - u_ViewOrigin);
	color.a *= smoothstep(u_WaterParticles[0].y, u_WaterParticles[0].z, distance);
	float outer = u_WaterParticles[0].w;
	color.a *= 1.0 - smoothstep(outer * (1.0 - u_WaterParticles[1].x), outer, distance);
	float minRadius = u_WaterParticles[1].z * distance * u_WaterParticles[0].x;
	if (radius < minRadius)
	{
		float ratio = radius / minRadius;
		color.a *= ratio * ratio;
		radius = minRadius;
	}
	if (color.a < 1.0 / 1024.0 && u_WaterParticles[1].y < 0.5) return;

	vec3 viewLeft = normalize(u_ViewLeft);
	vec3 viewUp = normalize(u_ViewUp);
	const vec2 corners[] = vec2[](
		vec2(-1.0, -1.0), vec2(1.0, -1.0), vec2(-1.0, 1.0), vec2(1.0, 1.0));
	for (int i = 0; i < 4; ++i)
	{
		float extent = radius;
#if defined(USE_WATER_FLUX)
		extent *= 1.14;
#endif
		vec3 worldPos = center + extent * (-corners[i].x * viewLeft + corners[i].y * viewUp);
		gl_Position = u_viewProjectionMatrix * vec4(worldPos, 1.0);
		var_TexCoord = corners[i] * 0.5 + 0.5;
		var_ParticleColor = color;
#if defined(USE_WATER_FLUX)
		var_ParticleCenter = vec4(center, radius);
		var_FoamShape = shape;
		var_ProxyPosition = worldPos;
#else
		var_ParticleCenter = vec4(center, shape.w);
#endif
		EmitVertex();
	}
	EndPrimitive();
}

void main()
{
	vec3 position = gl_in[0].gl_Position.xyz;
#if defined(USE_WATER_FLUX)
	float life = var_PointRadius[0];
	if (life <= 0.0) return;
	vec4 foam = var_FragmentData[0];
	float age = max(0.0, var_PointColor[0].w - life);
	float settled = smoothstep(0.02, 0.26, foam.w);
	float opacity = smoothstep(0.0, 0.083, age) * smoothstep(0.0, 0.22, life) *
		(1.0 - settled) * u_WaterParticles[1].w * 0.88;
	float seed = foam.y;
	float crestTurn = foam.w < 0.0 ? -foam.w - 1.0 : seed;
	float turn = 6.28318 * crestTurn + age * (1.2 + 3.0 * seed);
	vec3 color = vec3(0.92, 0.96, 1.0) * foam.z;
	if (foam.w < -2.5)
	{
		vec2 flow = var_PointColor[0].xy;
		float heading = dot(flow, flow) > 0.01 ? atan(flow.y, flow.x) : 0.0;
		float spin = age * (3.2 + 1.7 * seed) + seed * 6.28;
		vec4 shape = vec4(heading + 1.57 + 0.5 * sin(spin), seed, 0.0, spin);
		EmitWaterParticle(position, foam.x, vec4(color * 0.86, opacity), shape);
		return;
	}
	float splitTime = max(0.0, age - mix(0.085, 0.175, seed));
	float split = smoothstep(0.0, 0.20, splitTime);
	if (split < 0.999)
	{
		vec4 shape = vec4(turn, seed, settled, 0.46 * sin(turn));
		EmitWaterParticle(position, foam.x * mix(1.0, 0.65, split),
			vec4(color, opacity * (1.0 - split)), shape);
	}
	if (split > 0.0)
	{
		// The three pieces open out of the parent as it moves, then turn
		// and thin at different rates. They inherit the tracked trajectory.
		for (int i = 0; i < 3; ++i)
		{
			float child = fract(seed * 1.43 + (float(i) + 1.0) * 0.61803);
			float fan = 6.28318 * (seed + float(i) / 3.0) + 0.65 * (child - 0.5);
			float separation = foam.x * mix(1.1, 2.5, child) * (1.0 - exp(-4.1 * splitTime));
			vec3 offset = separation * vec3(cos(fan), sin(fan), (child - 0.32) * 0.64 * (1.0 - settled));
			offset.z += 0.55 * settled;
			float size = foam.x * mix(0.39, 0.65, child) * mix(1.0, 0.70, settled);
			float fade = smoothstep(0.0, mix(0.13, 0.37, child), life);
			float angle = fan + age * (1.4 - 4.2 * child);
			vec4 shape = vec4(angle, child, settled, (1.0 - settled) * 0.73 * sin(angle + child * 6.0));
			EmitWaterParticle(position + offset, size, vec4(color, opacity * split * fade), shape);
		}
	}
#else
	EmitWaterParticle(position, abs(var_PointRadius[0]), var_PointColor[0],
		vec4(0.0, 0.0, 0.0, var_PointRadius[0] < 0.0 ? 1.0 : 0.0));
#endif
}

/*[Fragment]*/
uniform sampler2D u_DiffuseMap;		// micro-bubble texture (gfx/effects/bubble)
uniform vec4 u_WaterParticles[2];

in vec2 var_TexCoord;
flat in vec4 var_ParticleColor;
flat in vec4 var_ParticleCenter;

out vec4 out_Color;
out vec4 out_Glow;

uniform vec4 u_CompareParams;	// x: r_waterParticlesCompare 1, no specks left of this window x

#if defined(USE_WATER_FLUX)
layout(std140) uniform Camera
{
	mat4 u_viewProjectionMatrix;
	vec4 _u_ViewInfo;
	vec3 u_ViewOrigin;
	vec3 u_ViewForward;
	vec3 u_ViewLeft;
	vec3 u_ViewUp;
};

uniform vec4 u_LightOrigin;
in vec3 var_ProxyPosition;
flat in vec4 var_FoamShape;

float FoamFragmentDensity(vec3 p, float seed)
{
	// Unequal lobes and holes in a local, tumbling volume. Keeping the
	// coordinates with the fragment avoids sliding texture as it travels.
	vec3 warped = p + 0.14 * sin(7.1 * p.yzx + vec3(1, 2, 3) * seed * 6.0) +
		0.06 * sin(19.0 * p.zxy - 11.0 * seed);
	warped.z -= 0.23 * sin(4.2 * p.x + seed * 7.0) + 0.14 * p.y;
	vec4 cells = textureLod(u_DiffuseMap,
		warped.xy * vec2(0.34, 0.48) + warped.z * vec2(0.21, -0.18) + seed * vec2(3.7, 5.1), 0.0);
	float core = 1.0 - dot(warped, warped * vec3(0.93, 1.0 + 0.4 * p.x, 1.30));
	vec3 shoulder = warped - vec3(0.42, -0.28, 0.15);
	core = max(core, 0.47 - 1.82 * dot(shoulder, shoulder));
	float shell = smoothstep(0.04, 0.29, core - 0.38 * cells.b);
	float gaps = smoothstep(0.20, 0.66, 0.52 * cells.r + 0.22 * cells.g + 0.26 * core);
	return shell * gaps;
}

float WaterFluxCoverage(out vec3 hit, out float shading)
{
	vec3 center = var_ParticleCenter.xyz;
	float radius = var_ParticleCenter.w;
	float seed = var_FoamShape.y;
	float settled = var_FoamShape.z;
	float turn = var_FoamShape.x;
	float roll = var_FoamShape.w;
	vec3 along = vec3(cos(turn), sin(turn), 0.0);
	vec3 across = vec3(-along.y, along.x, 0.0) * cos(roll) + vec3(0, 0, sin(roll));
	vec3 up = cross(along, across);
	vec3 axes = radius * vec3(1.0, mix(0.32, 0.60, seed),
		mix(0.26, 0.53, fract(seed * 4.31)) * mix(1.0, 0.34, settled));
	vec3 ray = normalize(var_ProxyPosition - u_ViewOrigin);
	float mid = dot(center - u_ViewOrigin, ray);
	vec3 delta = u_ViewOrigin + ray * mid - center;
	vec3 origin = vec3(dot(delta, along), dot(delta, across), dot(delta, up)) / axes;
	vec3 direction = vec3(dot(ray, along), dot(ray, across), dot(ray, up)) / axes;
	float a = dot(direction, direction);
	float b = dot(origin, direction);
	float d = b * b - a * (dot(origin, origin) - 1.0);
	if (d <= 0.0) discard;
	float first = max(-mid, (-b - sqrt(d)) / a);
	float last = (-b + sqrt(d)) / a;
	if (last <= first) discard;

	const int samples = 8;
	float stepLength = (last - first) / float(samples);
	float density = 0.0;
	float nearest = last;
	for (int i = 0; i < samples; ++i)
	{
		float distance = first + (float(i) + 0.5) * stepLength;
		float cell = FoamFragmentDensity(origin + direction * distance, seed);
		density += cell;
		if (cell > 0.055) nearest = min(nearest, distance);
	}
	if (nearest == last) discard;
	hit = u_ViewOrigin + ray * (mid + nearest);
	vec4 clip = u_viewProjectionMatrix * vec4(hit, 1.0);
	if (clip.w <= 0.0) discard;
	gl_FragDepth = clip.z / clip.w * 0.5 + 0.5;

	vec3 local = (origin + direction * nearest) / axes;
	vec3 normal = normalize(along * local.x + across * local.y + up * local.z + vec3(0.0, 0.0, 1e-4));
	vec3 light = normalize(u_LightOrigin.xyz + vec3(0.0, 0.0, 1e-4));
	shading = 0.92 + 0.52 * max(dot(normal, light), 0.0) + 0.13 * density / float(samples);
	return 1.0 - exp(-6.5 * density * stepLength / radius);
}
#endif

void main()
{
	if (gl_FragCoord.x < u_CompareParams.x)
		discard;
	vec3 color = var_ParticleColor.rgb;
	vec3 fogPosition = var_ParticleCenter.xyz;
	float coverage;
	int debugView = int(u_WaterParticles[1].y + 0.5);
#if defined(USE_WATER_FLUX)
	float shading;
	coverage = WaterFluxCoverage(fogPosition, shading);
	color = mix(color, vec3(dot(color, vec3(0.2126, 0.7152, 0.0722))), 0.76) * shading;
#else
	vec2 q = var_TexCoord * 2.0 - 1.0;
	float r2 = dot(q, q);
	if (r2 >= 1.0)
		discard;

	bool bubble = var_ParticleCenter.w > 0.5;
	if (bubble && u_WaterParticles[1].w > 0.5)
	{
		// stock bubble: light rim, clear middle; its brightness shades the rim
		vec4 tex = texture(u_DiffuseMap, vec2(var_TexCoord.x, 1.0 - var_TexCoord.y));
		coverage = tex.a;
		color *= tex.rgb;
	}
	else if (bubble)
	{
		// no bubble texture: a procedural ring with a faint middle
		float rim = (sqrt(r2) - 0.78) / 0.14;
		coverage = (0.12 + 0.88 * exp(-rim * rim)) * (1.0 - r2 * r2 * r2 * r2);
	}
	else
	{
		// procedural mote: soft Gaussian speck, zero at the quad edge
		coverage = exp(-3.0 * r2) * (1.0 - r2);
	}
	if (debugView == 1)
	{
		// placement: opaque, cyan motes, yellow bubbles, no fog
		float mask = step(0.05, coverage);
		out_Color = vec4((bubble ? vec3(1.0, 0.9, 0.1) : vec3(0.1, 0.9, 1.0)) * mask, mask);
		out_Glow = vec4(0.0);
		return;
	}
#endif
	float a = coverage * var_ParticleColor.a;

	// premultiplied over (ONE, ONE_MINUS_SRC_ALPHA). The medium between the
	// camera and the particle (froxel fog, transparent layers look it up
	// themselves): color * T + S * alpha, as the liquid blends of generic.
	vec3 premultiplied = color * a;
#if defined(USE_FROXEL_FOG)
	if (debugView != 2)
	{
#if defined(USE_FROXEL_RGB)
		if (u_FroxelFogMode == 3)
		{
			vec3 T;
			vec3 S = FroxelFogRGB(fogPosition, T);
			premultiplied = premultiplied * T + S * a;
		}
		else
#endif
		if (u_FroxelFogMode == 1)
		{
			vec4 fog = FroxelFog(fogPosition);
			premultiplied = premultiplied * fog.a + fog.rgb * a;
		}
	}
#endif

	out_Color = vec4(premultiplied, a);
	// glow alpha 0 keeps the bloom buffer behind the particle untouched
	out_Glow = vec4(0.0);
}
