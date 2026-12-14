/*[Vertex]*/
void main()
{
	vec2 p = vec2(2.0 * float(gl_VertexID & 2) - 1.0,
		4.0 * float(gl_VertexID & 1) - 1.0);
	gl_Position = vec4(p, 0.0, 1.0);
}

/*[Fragment]*/
// GL 3.2 baseline persistent foam/whitewater update. R is persistent surface
// foam, G is the rasterised body mask, B is advected bulk aeration/turbulence,
// and A is the current turbulence source for diagnostics. Localized sources
// are waterfall, intersection/obstacle and continuous impact (rates) and a
// one-shot splash deposit, in RGBA respectively.  Breaking-wave, crest and
// wall-impact sources are evaluated here from the interaction render atlas and
// the flow field; nothing feeds foam merely for being a boundary cell.
uniform sampler2D u_WaterFoamMap;
uniform sampler2D u_WaterFoamSourceMap;
uniform sampler2D u_WaterFoamInteraction; // R height, GB world slope, A 0 dry / 1 + foam wet
uniform sampler2D u_WaterFlowField;       // velocity / body speed (rg), shore distance, impingement
uniform vec4 u_WaterFlowParams[2]; // contact UV & direction, half width / reach / discharge speed
uniform vec4 u_WaterFoamParams; // dt, decay/s, diffusion, advection
uniform vec4 u_WaterFoamFlow;   // body-UV velocity/s, time, crest foam strength
uniform vec4 u_WaterWhitewaterParams; // source threshold, decay/s, foam injection, static profile source
uniform vec4 u_WaterFoamSources; // waterfall rate, shore breaking scale, crest steepness scale, wall impact scale
uniform vec4 u_WaterFoamInteractionRect; // body UV -> atlas offset (xy) and scale (zw); zero scale = none
uniform vec4 u_WaterFlowFieldParams; // field enabled, body flow speed (world units/s), 1 / body extent xy
// GL 4.3: depth contacts of the interaction body (glsl/water_intersection.glsl), resampled here
// instead of into the source green channel on the CPU; x = r_waterFoamIntersection (0 = none)
uniform sampler2D u_WaterFoamIntersectionMap;
uniform vec4 u_WaterFoamIntersectionParams;
out vec4 out_Color;

float Hash(vec2 p)
{
	return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

void main()
{
	ivec2 size = textureSize(u_WaterFoamMap, 0);
	vec2 texel = 1.0 / vec2(size);
	vec2 uv = gl_FragCoord.xy * texel;
	vec4 source = texture(u_WaterFoamSourceMap, uv);
	float mask = texture(u_WaterFoamMap, uv).g;
	if (mask < 0.5)
	{
		out_Color = vec4(0.0);
		return;
	}
	if (u_WaterFoamIntersectionParams.x > 0.0)
	{
		// the nearest interaction cell, as the CPU resample (8 bit source)
		ivec2 contactSize = textureSize(u_WaterFoamIntersectionMap, 0);
		ivec2 contactCell = min(ivec2(gl_FragCoord.xy) * contactSize / size, contactSize - 1);
		float contact = texelFetch(u_WaterFoamIntersectionMap, contactCell, 0).r * u_WaterFoamIntersectionParams.x;
		if (contact > 0.004)
			source.g = max(source.g, floor(255.0 * clamp(contact, 0.0, 1.0)) / 255.0);
	}

	float dt = u_WaterFoamParams.x;
	// body-UV velocity: the uniform body flow, or the spatial field (slow at
	// banks, turning along walls) when r_waterFlowField built one
	vec2 velocity = u_WaterFoamFlow.xy;
	vec4 field = vec4(0.0);
	if (u_WaterFlowFieldParams.x > 0.5)
	{
		field = texture(u_WaterFlowField, uv);
		velocity = field.rg * u_WaterFlowFieldParams.y * u_WaterFlowFieldParams.zw;
	}
	// A localized waterfall source has no useful authored body flow on many
	// pools.  The negative gradient of its R-channel footprint is a cheap radial
	// outflow approximation; it vanishes smoothly outside the impact region.
	vec2 radialFlow = vec2(0.0);
	if (source.r > 0.0 && u_WaterFoamFlow.w < 1.0)
	{
		float sourceLeft = textureLod(u_WaterFoamSourceMap, uv - vec2(texel.x, 0.0), 0.0).r;
		float sourceRight = textureLod(u_WaterFoamSourceMap, uv + vec2(texel.x, 0.0), 0.0).r;
		float sourceDown = textureLod(u_WaterFoamSourceMap, uv - vec2(0.0, texel.y), 0.0).r;
		float sourceUp = textureLod(u_WaterFoamSourceMap, uv + vec2(0.0, texel.y), 0.0).r;
		vec2 sourceGradient = vec2(sourceRight - sourceLeft, sourceUp - sourceDown);
		if (length(sourceGradient) > 1e-5)
			radialFlow = -normalize(sourceGradient) * texel * 6.0 * source.r * (1.0 - u_WaterFoamFlow.w);
	}
	float jet = 0.0;
	if (u_WaterFlowParams[1].z > 0.0)
	{
		vec2 delta = (uv - u_WaterFlowParams[0].xy) / u_WaterFlowFieldParams.zw;
		vec2 forward = u_WaterFlowParams[0].zw;
		vec2 transverse = vec2(-forward.y, forward.x);
		vec2 material;
		vec2 local = vec2(dot(delta, forward), dot(delta, transverse));
		vec2 push = WaterJetFlow(local, u_WaterFlowParams[1], material, jet);
		velocity += (push.x * forward + push.y * transverse) * u_WaterFlowFieldParams.zw;
	}
	float stream = u_WaterFoamFlow.w * smoothstep(8.0, 48.0,
		length(velocity / max(u_WaterFlowFieldParams.zw, vec2(1e-6))));
	vec2 previousUV = clamp(uv - (velocity * u_WaterFoamParams.w + radialFlow) * dt,
		0.5 * texel, vec2(1.0) - 0.5 * texel);
	// Clip the backtrace before the first dry cell, including a fast jet
	// crossing a narrow rock. Fixed LOD inside the divergent loop.
	if (u_WaterFoamIntersectionParams.y > 0.5)
	{
		vec2 span = abs(previousUV - uv) / texel;
		int steps = int(ceil(max(span.x, span.y)));
		if (steps > 12) previousUV = mix(uv, previousUV, 12.0 / float(steps));
		steps = min(steps, 12);
		for (int j = 1; j <= steps; ++j)
		{
			vec2 probe = mix(uv, previousUV, float(j) / float(steps));
			if (textureLod(u_WaterFoamMap, probe, 0.0).g < 0.5)
			{
				previousUV = mix(uv, previousUV, float(j - 1) / float(steps));
				break;
			}
		}
	}
	// Foam concentration and aeration travel together. Share the stencil.
	vec2 center = texture(u_WaterFoamMap, previousUV).rb;
	vec2 west = texture(u_WaterFoamMap, previousUV - vec2(texel.x, 0.0)).rb;
	vec2 east = texture(u_WaterFoamMap, previousUV + vec2(texel.x, 0.0)).rb;
	vec2 south = texture(u_WaterFoamMap, previousUV - vec2(0.0, texel.y)).rb;
	vec2 north = texture(u_WaterFoamMap, previousUV + vec2(0.0, texel.y)).rb;
	vec2 neighbours = 0.25 * (west + east + south + north);
	// Counteract the diffusion of repeated fractional-cell backtraces.
	// Limit the correction to the local range to avoid inventing extrema.
	if (stream > 0.0 && center.r > 0.001)
	{
		vec2 f = fract((uv - previousUV) / texel);
		vec2 curvature = vec2(west.r + east.r, south.r + north.r) - 2.0 * center.r;
		float corrected = center.r - 0.42 * stream * dot(f * (1.0 - f), curvature);
		float lo = min(min(west.r, east.r), min(north.r, south.r));
		float hi = max(max(west.r, east.r), max(north.r, south.r));
		center.r = clamp(corrected, min(lo, center.r), max(hi, center.r));
	}
	float diffusion = clamp(u_WaterFoamParams.z * dt, 0.0, 0.24);
	float concentration = mix(center.x, neighbours.x, diffusion);
	// Newly entrained fine bubbles survive the fast turnaround. Outside
	// the jet the ordinary nonlinear collapse takes over.
	float decay = (1.0 + 1.6 * concentration) * (1.0 - 0.76 * jet);
	// Thin residual foam in moving water lives for several seconds. Dense
	// deposits still collapse quickly so successive crests stay separate.
	decay = mix(decay, min(decay, 0.21 + 1.35 * concentration * concentration), stream);
	concentration *= exp(-u_WaterFoamParams.y * decay * dt);
	float turbulence = mix(center.y, neighbours.y, min(diffusion * 1.6, 0.24));
	turbulence *= exp(-u_WaterWhitewaterParams.y * dt);

	// Event-driven sources (rates per second).
	float breaking = 0.0;
	if (u_WaterFoamInteractionRect.z > 0.0)
	{
		vec4 disturbance = texture(u_WaterFoamInteraction, u_WaterFoamInteractionRect.xy + uv * u_WaterFoamInteractionRect.zw);
		if (u_WaterFoamIntersectionParams.y > 0.5)
		{
			// The resolved atlas carries impact foam in alpha above one.
			breaking += u_WaterFoamSources.y * max(0.0, disturbance.a - 1.0) * 5.0;
		}
		float slope = disturbance.a > 0.5 ? length(disturbance.gb) : 0.0;
		// waves breaking on a bank: steep disturbance next to the body edge
		float edge = 1.0 - min(min(texture(u_WaterFoamMap, uv + vec2(1.5 * texel.x, 0.0)).g,
			texture(u_WaterFoamMap, uv - vec2(1.5 * texel.x, 0.0)).g),
			min(texture(u_WaterFoamMap, uv + vec2(0.0, 1.5 * texel.y)).g,
			texture(u_WaterFoamMap, uv - vec2(0.0, 1.5 * texel.y)).g));
		breaking += u_WaterFoamSources.y * edge * smoothstep(0.08, 0.35, slope) * 3.0;
		// crests steeper than a wave can hold spill anywhere
		breaking += u_WaterFoamSources.z * smoothstep(0.35, 0.75, slope) * 3.0;
		if (u_WaterFoamFlow.w > 0.0)
		{
			vec4 rect = u_WaterFoamInteractionRect;
			vec2 cells = rect.zw * vec2(textureSize(u_WaterFoamInteraction, 0)) + vec2(1.0);
			vec2 worldCell = 1.0 / max(cells * u_WaterFlowFieldParams.zw, vec2(1e-6));
			WaterBreaker crest = SampleWaterBreaker(u_WaterFoamInteraction, rect.xy + uv * rect.zw, rect, worldCell);
			breaking += 5.0 * u_WaterFoamFlow.w * crest.strength * mix(0.55, 1.0, crest.convergence);
		}
	}
	// Compression and shear entrain fresh air. Take velocity differences in
	// world units per second across the actual flow grid. A uniform current
	// transports foam without generating it, even at high speed.
	if (u_WaterFoamFlow.w > 0.0 && u_WaterFlowFieldParams.x > 0.5 && u_WaterFlowFieldParams.y > 0.0)
	{
		vec2 h = 1.0 / vec2(textureSize(u_WaterFlowField, 0));
		vec2 scale = 0.5 * u_WaterFlowFieldParams.y * u_WaterFlowFieldParams.zw / h;
		vec2 dx = (texture(u_WaterFlowField, uv + vec2(h.x, 0)).rg -
			texture(u_WaterFlowField, uv - vec2(h.x, 0)).rg) * scale.x;
		vec2 dy = (texture(u_WaterFlowField, uv + vec2(0, h.y)).rg -
			texture(u_WaterFlowField, uv - vec2(0, h.y)).rg) * scale.y;
		float strain = max(0.0, -dx.x - dy.y) + 0.38 * abs(dx.y + dy.x);
		breaking += u_WaterFoamFlow.w * smoothstep(0.13, 0.85, strain) *
			smoothstep(8.0, 52.0, length(field.rg) * u_WaterFlowFieldParams.y) * (0.85 + turbulence * 2.1);
	}
	// flow running into a wall (r_waterFlowImpact)
	breaking += u_WaterFoamSources.w * field.a * field.a * 6.0;

	// The falling column entrains enough bubbles to form a dense boil. The
	// bounded source image stores the drop-dependent footprint, not coverage.
	float rate = u_WaterFoamSources.x + source.r * (5.0 + 6.0 * u_WaterFoamFlow.w) + source.g + source.b * 0.75 + breaking;
	// Analytic breakup keeps steady sources from painting solid rectangles.
	// Stable in body UV, it changes slowly enough to advect.
	float breakup = mix(0.72, 1.0,
		Hash(floor(uv * vec2(size) * 0.5) + floor(u_WaterFoamFlow.z * 2.0)));
	// Static profile flow is deliberately conservative and patchy. Local
	// waterfall, obstacle and impact sources override it; the mask look-ahead
	// adds aeration where resolved flow runs into a body boundary.
	vec2 flowDir = length(velocity) > 1e-6 ? normalize(velocity) : vec2(0.0);
	float aheadMask = texture(u_WaterFoamMap, clamp(uv + flowDir * texel * 1.5,
		0.5 * texel, vec2(1.0) - 0.5 * texel)).g;
	float obstacle = length(flowDir) > 0.0 ? 1.0 - aheadMask : 0.0;
	if (u_WaterFlowFieldParams.x > 0.5)
		obstacle = max(obstacle, field.a);
	float staticSource = u_WaterWhitewaterParams.w * mix(0.62, 1.0, breakup);
	float rawSource = max(staticSource, max(source.r, max(source.g * 0.9, source.b * 0.75)));
	rawSource = max(rawSource, obstacle * u_WaterWhitewaterParams.w * 1.35);
	float sourceWidth = max(0.08, min(0.3, 1.0 - u_WaterWhitewaterParams.x));
	float whitewaterSource = smoothstep(u_WaterWhitewaterParams.x,
		min(u_WaterWhitewaterParams.x + sourceWidth, 1.0), rawSource);
	rate += whitewaterSource * u_WaterWhitewaterParams.z;
	// Saturating accumulation: a steady source reaches an equilibrium below
	// one instead of clamping into a flat white sheet.
	float deposit = mix(rate * breakup * dt, 1.0 - exp(-rate * breakup * dt), u_WaterFoamFlow.w);
	concentration += deposit * (1.0 - concentration);
	// one-shot splash deposit (already a quantity, not a rate)
	concentration += source.a * (1.0 - concentration);
	concentration = clamp(concentration, 0.0, 1.0);
	turbulence = clamp(turbulence + whitewaterSource * dt, 0.0, 1.0);
	out_Color = vec4(concentration, mask, turbulence, whitewaterSource);
}
