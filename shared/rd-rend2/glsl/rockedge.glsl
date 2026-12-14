/*[Vertex]*/
#ifdef ROCK_EDGE_CAPTURE
in vec3 attr_Position;
in vec2 attr_TexCoord0;
layout(std140) uniform Camera
{
	mat4 u_viewProjectionMatrix;
	vec4 u_ViewInfo;
	vec3 u_ViewOrigin;
};
layout(std140) uniform Entity { mat4 u_ModelMatrix; };
out vec2 var_RockUV;
out vec3 var_RockPosition;
void main()
{
	vec4 world = u_ModelMatrix * vec4(attr_Position, 1.0);
	gl_Position = u_viewProjectionMatrix * world;
	var_RockUV = attr_TexCoord0;
	var_RockPosition = world.xyz;
}
#else
void main()
{
	vec2 p = vec2(2.0 * float(gl_VertexID & 2) - 1.0, 4.0 * float(gl_VertexID & 1) - 1.0);
	gl_Position = vec4(p, 0.0, 1.0);
}
#endif

/*[Fragment]*/
uniform vec4 u_SSDMParams; // maximum radius in pixels, focal length, depth projection A and B
out vec4 out_Color;

#ifdef ROCK_EDGE_CAPTURE
uniform sampler2D u_NormalMap;
layout(std140) uniform Camera
{
	mat4 u_viewProjectionMatrix;
	vec4 u_ViewInfo;
	vec3 u_ViewOrigin;
};
in vec2 var_RockUV;
in vec3 var_RockPosition;
void main()
{
	vec2 dx = dFdx(var_RockUV);
	vec2 dy = dFdy(var_RockUV);
	vec3 px = dFdx(var_RockPosition);
	vec3 py = dFdy(var_RockPosition);
	float det = dx.x * dy.y - dx.y * dy.x;
	// Measure material scale on the surface, rather than in projected pixels.
	float scale = sqrt(length(px * dy.y - py * dx.y) *
		length(py * dx.x - px * dy.x)) / max(abs(det), 1e-8);
	float worldRadius = clamp(0.18 * scale, 10.0, 52.0);
	float footprint = clamp(worldRadius * u_SSDMParams.y * gl_FragCoord.w,
		0.0, u_SSDMParams.x);
	// Narrow ridges should retain their shape without turning individual
	// texels into long streaks. Filter across part of the extension footprint.
	float filterWidth = max(2.0, 0.26 * footprint);
	float height = textureGrad(u_NormalMap, var_RockUV, filterWidth * dx, filterWidth * dy).r;
	float ridge = clamp((height - 0.32) * 1.65, 0.0, 1.0);
	vec3 normal = normalize(cross(px, py));
	float facing = abs(dot(normal, normalize(u_ViewOrigin - var_RockPosition)));
	ridge *= smoothstep(0.035, 0.17, facing);
	out_Color = vec4(footprint * ridge / u_SSDMParams.x, 1.0, 0.0, 1.0);
}
#else
uniform sampler2D u_SSDMFieldMap;
uniform sampler2D u_SSDMHitMap;   // opaque scene colour
uniform sampler2D u_SSDMDepthMap; // unchanged opaque depth
uniform vec4 u_SSDMViewport;
uniform vec4 u_SSDMControl;       // x: occupancy mip

float ViewDepth(float d)
{
	return u_SSDMParams.w / min(2.0 * d - 1.0 + u_SSDMParams.z, -1e-8);
}

const vec2 rays[8] = vec2[8](
	vec2(1.0, 0.0), vec2(0.0, 1.0), vec2(-1.0, 0.0), vec2(0.0, -1.0),
	vec2(0.7071, 0.7071), vec2(-0.7071, 0.7071),
	vec2(-0.7071, -0.7071), vec2(0.7071, -0.7071));

void main()
{
	ivec2 p = ivec2(gl_FragCoord.xy);
	// Never replace any part of the original rock, even if it has zero height.
	if (texelFetch(u_SSDMFieldMap, p, 0).g > 0.5)
		discard;

	int lod = int(u_SSDMControl.x);
	ivec2 coarseSize = textureSize(u_SSDMFieldMap, lod);
	vec2 coarseScale = vec2(coarseSize) / vec2(textureSize(u_SSDMFieldMap, 0));
	ivec2 coarseLo = max(ivec2((gl_FragCoord.xy - u_SSDMParams.x) * coarseScale), ivec2(0));
	ivec2 coarseHi = min(ivec2((gl_FragCoord.xy + u_SSDMParams.x) * coarseScale), coarseSize - 1);
	float occupied = 0.0;
	for (int y = coarseLo.y; y <= coarseHi.y && occupied == 0.0; ++y)
		for (int x = coarseLo.x; x <= coarseHi.x; ++x)
			occupied += texelFetch(u_SSDMFieldMap, ivec2(x, y), lod).r;
	if (occupied == 0.0)
		discard;

	ivec2 viewLo = ivec2(u_SSDMViewport.xy);
	ivec2 viewHi = ivec2(u_SSDMViewport.xy + u_SSDMViewport.zw);
	ivec2 source = p;
	float radius = 0.0;
	float bestSquared = (u_SSDMParams.x + 1.0) * (u_SSDMParams.x + 1.0);
	for (int step = 1; step <= int(u_SSDMParams.x);)
	{
		if (source != p && float(step - 1) > sqrt(bestSquared) + 0.75)
			break;
		for (int dir = 0; dir < 8; ++dir)
		{
			ivec2 offset = ivec2(round(rays[dir] * float(step)));
			ivec2 point = p + offset;
			if (any(lessThan(point, viewLo)) || any(greaterThanEqual(point, viewHi)))
				continue;
			vec2 field = texelFetch(u_SSDMFieldMap, point, 0).rg;
			if (field.g < 0.5)
				continue;
			if (step > 4)
			{
				// Refine the coarser part of the search against the first
				// occupied pixel to avoid stepping past the visible edge.
				ivec2 previous = ivec2(round(rays[dir] * float(step - 1)));
				vec2 nearer = texelFetch(u_SSDMFieldMap, p + previous, 0).rg;
				if (nearer.g > 0.5)
				{
					offset = previous;
					point = p + offset;
					field = nearer;
				}
			}
			// Resolve the closest visible boundary independently of height.
			// A tall ridge further along the edge must not take over a valley.
			float squared = dot(vec2(offset), vec2(offset));
			if (squared < bestSquared)
			{
				source = point;
				radius = field.r * u_SSDMParams.x;
				bestSquared = squared;
			}
		}
		if (step == int(u_SSDMParams.x))
			break;
		step = min(step + (step >= 4 ? 2 : 1), int(u_SSDMParams.x));
	}
	if (source == p)
		discard;
	if (radius - sqrt(bestSquared) < -3.0)
		discard;

	// A short local search removes the eight-ray stair step when neither ray
	// lands on the closest pixel of a diagonal edge.
	ivec2 first = source;
	for (int y = -1; y <= 1; ++y)
		for (int x = -1; x <= 1; ++x)
		{
			ivec2 point = first + ivec2(x, y);
			vec2 offset = vec2(point - p);
			float squared = dot(offset, offset);
			if (squared >= bestSquared || any(lessThan(point, viewLo)) ||
				any(greaterThanEqual(point, viewHi)))
				continue;
			vec2 field = texelFetch(u_SSDMFieldMap, point, 0).rg;
			if (field.g > 0.5)
			{
				source = point;
				bestSquared = squared;
				radius = field.r * u_SSDMParams.x;
			}
		}
	float distanceToEdge = sqrt(bestSquared) - 0.5;
	if (radius - distanceToEdge < -0.25)
		discard;
	float sourceDepth = texelFetch(u_SSDMDepthMap, source, 0).r;
	float sourceZ = ViewDepth(sourceDepth);
	float targetZ = ViewDepth(texelFetch(u_SSDMDepthMap, p, 0).r);
	if (targetZ - sourceZ < max(1.5, sourceZ * 0.012))
		discard;

	// A thin triangle or a crack between materials is not a rock face.
	// Check support on both sides of the ray further inside the surface.
	vec2 direction = normalize(vec2(source - p));
	ivec2 inside = source + ivec2(round(5.0 * direction));
	ivec2 across = ivec2(round(2.0 * vec2(-direction.y, direction.x)));
	ivec2 a = inside + across;
	ivec2 b = inside - across;
	if (any(lessThan(min(a, b), viewLo)) || any(greaterThanEqual(max(a, b), viewHi)))
		discard;
	vec2 supportA = texelFetch(u_SSDMFieldMap, a, 0).rg;
	vec2 supportB = texelFetch(u_SSDMFieldMap, b, 0).rg;
	if (min(supportA.g, supportB.g) < 0.5)
		discard;
	radius = min(radius, 1.25 + 0.5 * u_SSDMParams.x * (supportA.r + supportB.r));
	float coverage = clamp(radius - distanceToEdge + 0.25, 0.0, 1.0);
	if (coverage == 0.0)
		discard;
	float supportZ = ViewDepth(texelFetch(u_SSDMDepthMap, inside, 0).r);
	if (abs(supportZ - sourceZ) > max(4.0, sourceZ * 0.035))
		discard;

	// Continue a narrow band of visible surface colour. Stretching just the
	// last texel of the contour would make vertical or diagonal stripes.
	ivec2 colourPixel = source + ivec2(round(direction * min(5.0, 0.38 * distanceToEdge)));
	if (texelFetch(u_SSDMFieldMap, colourPixel, 0).g < 0.5)
		colourPixel = source;
	gl_FragDepth = sourceDepth;
	out_Color = vec4(texelFetch(u_SSDMHitMap, colourPixel, 0).rgb, coverage);
}
#endif
