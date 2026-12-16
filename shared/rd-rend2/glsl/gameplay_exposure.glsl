/*[Vertex]*/
void main()
{
	vec2 uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
	gl_Position = vec4(2.0 * uv - 1.0, 0.0, 1.0);
}

/*[Fragment]*/
uniform sampler2D u_TextureMap;
uniform sampler2D u_LevelsMap;
uniform vec4 u_Color;
uniform vec4 u_ViewInfo;
uniform vec2 u_AutoExposureMinMax;

out vec4 out_Color;

const int TILE_SIDE = 8;
const int BIN_GROUPS = 8;
const float FIRST_LOG = -20.0;

#if defined(HISTOGRAM_PASS)

void main()
{
	ivec2 pixel = ivec2(gl_FragCoord.xy);
	ivec2 tile = ivec2(pixel.x, pixel.y / BIN_GROUPS);
	vec4 bins = vec4(4 * (pixel.y % BIN_GROUPS)) + vec4(0, 1, 2, 3);
	vec4 counts = vec4(0.0);

	// Fixed, stratified grid across the actual 3-D viewport. Mild centre weighting
	// leaves the outer frame, including visible sky, in the light budget.
	for (int y = 0; y < TILE_SIDE; ++y)
	for (int x = 0; x < TILE_SIDE; ++x)
	{
		vec2 uv = (vec2(tile * TILE_SIDE + ivec2(x, y)) + 0.5) / 64.0;
		vec3 rgb = texture(u_TextureMap, u_ViewInfo.xy + uv * u_ViewInfo.zw).rgb;
		float luminance = dot(max(rgb, vec3(0.0)), vec3(0.2126, 0.7152, 0.0722));
		float logLum = luminance > 0.0 ? log2(luminance) * u_Color.x : -100.0;
		float bin = 0.0;
		if (!isnan(logLum) && !isinf(logLum) && logLum >= -15.0)
			bin = clamp(1.0 + logLum - FIRST_LOG, 1.0, 31.0);
		vec2 centre = uv * 2.0 - 1.0;
		float weight = 1.0 - 0.5 * min(dot(centre, centre), 1.0);
		counts += weight * max(vec4(0.0), 1.0 - abs(bins - bin));
	}
	out_Color = counts;
}

#elif defined(TARGET_PASS)

void main()
{
	float counts[BIN_GROUPS * 4];
	float total = 0.0;
	for (int group = 0; group < BIN_GROUPS; ++group)
	{
		vec4 groupCounts = vec4(0.0);
		for (int y = 0; y < TILE_SIDE; ++y)
		for (int x = 0; x < TILE_SIDE; ++x)
			groupCounts += texelFetch(u_TextureMap, ivec2(x, y * BIN_GROUPS + group), 0);
		for (int bin = 0; bin < 4; ++bin)
			counts[group * 4 + bin] = groupCounts[bin];
		total += dot(groupCounts, vec4(1.0));
	}

	float signal = total - counts[0];
	float black = counts[0] / max(total, 1.0);
	if (signal < 0.05 * total || total <= 0.0)
	{
		out_Color = vec4(u_Color.w, u_Color.w, FIRST_LOG, 1.0);
		return;
	}

	float lo = 0.10 * signal;
	float hi = 0.85 * signal;
	float trimmed = 0.0;
	float cumulative = 0.0;
	float upper = FIRST_LOG;
	float upperThreshold = max(0.0, 0.92 * total - counts[0]);
	for (int bin = 1; bin < BIN_GROUPS * 4; ++bin)
	{
		float logLum = FIRST_LOG + float(bin - 1);
		float next = cumulative + counts[bin];
		float included = clamp(next, lo, hi) - clamp(cumulative, lo, hi);
		trimmed += included * logLum;
		if (cumulative < upperThreshold && next >= upperThreshold)
			upper = logLum;
		cumulative = next;
	}

	float middle = trimmed / (hi - lo);
	// The upper percentile imposes a second, independent limit on requested gain.
	float target = max(middle, upper - u_Color.x);
	out_Color = vec4(middle, target, upper, black);
}

#else

void main()
{
	vec4 sampleLevels = texelFetch(u_TextureMap, ivec2(0), 0);
	float range = u_Color.y;
	float target = clamp(sampleLevels.y, u_AutoExposureMinMax.x, u_AutoExposureMinMax.y);
	float adapted = target;
	if (u_Color.z < 0.5)
	{
		float previous = clamp((texelFetch(u_LevelsMap, ivec2(0), 0).g * 2.0 - 1.0) * range,
			u_AutoExposureMinMax.x, u_AutoExposureMinMax.y);
		if (sampleLevels.a >= 0.95)
			target = previous;

		// Increasing metered luminance reduces gain. Cap its slew so one flash
		// cannot drive the output several stops during a single sample interval.
		float dt = u_Color.x;
		float tau = target > previous ? 0.20 : 0.85;
		float change = (target - previous) * (1.0 - exp(-dt / tau));
		adapted = previous + min(change, 8.0 * dt);
	}

	float encoded = adapted / (2.0 * range) + 0.5;
	out_Color = vec4(encoded, encoded, encoded, 1.0);
}

#endif
