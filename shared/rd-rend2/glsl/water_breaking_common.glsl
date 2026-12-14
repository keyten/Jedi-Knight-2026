/*[Fragment]*/
// Both the film and airborne foam read the resolved interaction atlas.
// A front must have a raised crest and opposing slopes on wet cells.
struct WaterBreaker
{
	float height;
	float strength;
	float convergence;
	vec2 slope;
	vec2 tangent;
	vec2 crestOffset;
};

WaterBreaker SampleWaterBreaker(sampler2D atlas, vec2 uv, vec4 rect, vec2 worldCell)
{
	WaterBreaker breaker;
	breaker.height = 0.0;
	breaker.strength = 0.0;
	breaker.convergence = 0.0;
	breaker.slope = vec2(0.0);
	breaker.tangent = vec2(0.0, 1.0);
	breaker.crestOffset = vec2(0.0);
	if (any(lessThanEqual(rect.zw, vec2(0.0))) ||
		any(lessThan(uv, rect.xy)) || any(greaterThan(uv, rect.xy + rect.zw))) return breaker;

	vec4 center = textureLod(atlas, uv, 0.0);
	if (center.a < 0.5) return breaker;
	breaker.height = center.r;
	breaker.slope = center.gb;
	if (center.r <= 0.028) return breaker;

	vec2 duv = 1.0 / vec2(textureSize(atlas, 0));
	vec4 left = textureLod(atlas, max(uv - vec2(duv.x, 0.0), rect.xy), 0.0);
	vec4 right = textureLod(atlas, min(uv + vec2(duv.x, 0.0), rect.xy + rect.zw), 0.0);
	vec4 down = textureLod(atlas, max(uv - vec2(0.0, duv.y), rect.xy), 0.0);
	vec4 up = textureLod(atlas, min(uv + vec2(0.0, duv.y), rect.xy + rect.zw), 0.0);
	vec2 wet = step(vec2(0.5), vec2(min(left.a, right.a), min(down.a, up.a)));
	vec2 cell = max(worldCell, vec2(0.5));
	vec2 opposed = max(vec2(min(left.g, -right.g), min(down.b, -up.b)), 0.0);
	vec2 crestDrop = max(center.r - vec2(max(left.r, right.r), max(down.r, up.r)), 0.0) / cell;
	vec2 closing = max(opposed, 1.45 * crestDrop) * wet;
	float compression = max(closing.x, closing.y) + 0.30 * min(closing.x, closing.y);
	breaker.strength = smoothstep(0.0035, 0.056, compression) * smoothstep(0.028, 0.36, center.r);
	if (breaker.strength <= 0.0) return breaker;

	// The largest negative curvature points across the front. Its
	// perpendicular gives the crest direction even on a diagonal patch.
	vec2 dx = (left.gb - right.gb) * (0.5 * wet.x / cell.x);
	vec2 dy = (down.gb - up.gb) * (0.5 * wet.y / cell.y);
	float diagonal = dx.x - dy.y;
	float offDiagonal = dx.y + dy.x;
	if (abs(diagonal) + abs(offDiagonal) > 1e-6)
	{
		float angle = 0.5 * atan(offDiagonal, diagonal);
		breaker.tangent = vec2(-sin(angle), cos(angle));
	}
	else if (closing.y > closing.x)
		breaker.tangent = vec2(1.0, 0.0);

	// Refine the lip position within the simulation cell using the local
	// height parabola. The lip follows the front between sample points.
	vec2 normal = vec2(-breaker.tangent.y, breaker.tangent.x);
	float acrossCurvature = dot(normal, vec2(dot(dx, normal), dot(dy, normal)));
	float alongCurvature = dx.x + dy.y - acrossCurvature;
	// A single travelling crest has little curvature along its ridge. A
	// crossing or compressing front can bend down on both horizontal axes.
	breaker.convergence = smoothstep(0.065, 0.28, alongCurvature / max(acrossCurvature, 1e-5));
	float halfCell = 0.45 * dot(abs(normal), cell);
	if (acrossCurvature > 1e-5)
		breaker.crestOffset = normal * clamp(dot(breaker.slope, normal) / acrossCurvature, -halfCell, halfCell) * wet;
	return breaker;
}

// In sheet coordinates, vortices peel away from opposite sides of the jet.
// The field uses the tangential velocity. The surface back-rotates its fine
// structure by the accumulated turn to retain curls below field resolution.
vec2 WaterJetFlow(vec2 p, vec4 jet, out vec2 material, out float wake)
{
	float width = max(jet.x, 1.0);
	float reach = clamp(jet.y * 2.35, 96.0, 760.0);
	float across = p.y / (width + 0.16 * max(p.x, 0.0));
	wake = (1.0 - smoothstep(0.42, 1.15, abs(across))) *
		(1.0 - smoothstep(0.0, reach, abs(p.x)));
	material = p;
	vec2 velocity = jet.z * wake * vec2(1.0, 0.19 * across);
	if (p.x < 0.0 || p.x > reach * 1.3 || abs(across) > 1.6) return velocity;
	float clock = jet.w * min(jet.z, 145.0) / reach;
	for (int i = 0; i < 2; ++i)
	{
		float side = i == 0 ? 1.0 : -1.0;
		float phase = clock * (i == 0 ? 1.13 : 0.96) + 0.43 * float(i);
		float age = fract(phase);
		float seed = sin(floor(phase) * 13.37 + side);
		float radius = width * (0.62 + 0.11 * seed);
		vec2 center = vec2(reach * (0.14 + 0.90 * age),
			width * (side * (0.46 + 0.15 * seed) + 0.20 * sin(5.0 * age + side)));
		vec2 d = p - center;
		float r2 = dot(d,d) / (radius * radius);
		float envelope = smoothstep(0.0, 0.19, age) * (1.0 - smoothstep(0.69, 1.0, age));
		float core = side * envelope * (1.0 - smoothstep(1.2, 2.9, r2)) / (0.29 + r2);
		velocity += vec2(-d.y, d.x) * (core * 1.52 * jet.z / radius);
		float turn = -core * (0.48 + 1.65 * age);
		float c = cos(turn), s = sin(turn);
		material += mat2(c, s, -s, c) * d - d;
	}
	return velocity;
}
