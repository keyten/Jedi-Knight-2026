/*[Compute]*/
layout(local_size_x = 8, local_size_y = 8) in;
layout(r16f, binding = 0) writeonly uniform image3D u_SmokeShadowOutput;

uniform vec2 u_SmokeShadowDepth; // near and span in axial world units
uniform vec4 u_SmokeShadowRay[3]; // right, up, forward
uniform int u_SmokeShadowParallel;
uniform int u_SmokeShadowCount;
uniform vec4 u_SmokeShadowCenter[MAX_SMOKE_SHADOW_CASTERS]; // xyz relative to the light, w: extinction
uniform vec4 u_SmokeShadowExtent[MAX_SMOKE_SHADOW_CASTERS]; // xyz: inverse axes, w: inner shell

// The same soft ellipsoid profile as FroxelParticleDensity. Only integrate
// over the part of a segment inside the ellipsoid, including thin puffs.
float SmokeDensity(vec3 ellipsoidPoint, float inner)
{
	float t = clamp((length(ellipsoidPoint) - inner) / max(1.0 - inner, 1e-3), 0.0, 1.0);
	return 1.0 - t * t * (3.0 - 2.0 * t);
}

void main()
{
	ivec2 pixel = ivec2(gl_GlobalInvocationID.xy);
	vec2 ndc = (vec2(pixel) + 0.5) * 2.0 / vec2(imageSize(u_SmokeShadowOutput).xy) - 1.0;
	vec3 lateral = ndc.x * u_SmokeShadowRay[0].xyz + ndc.y * u_SmokeShadowRay[1].xyz;
	bool parallel = u_SmokeShadowParallel != 0;
	vec3 ray = u_SmokeShadowRay[2].xyz + (parallel ? vec3(0.0) : lateral);
	vec3 rayOrigin = parallel ? lateral : vec3(0.0);
	// ray is parameterized by axial world distance. Multiply by its length
	// to convert an axial interval into the distance traveled by the light.
	float rayLength = length(ray);
	float nearDepth = u_SmokeShadowDepth.x;
	float span = u_SmokeShadowDepth.y;
	float depthStep = span / float(SMOKE_SHADOW_LAYERS - 1);
	float extinction[SMOKE_SHADOW_LAYERS];
	for (int i = 0; i < SMOKE_SHADOW_LAYERS; ++i)
		extinction[i] = 0.0;

	for (int i = 0; i < u_SmokeShadowCount; ++i)
	{
		vec4 center = u_SmokeShadowCenter[i];
		vec4 extent = u_SmokeShadowExtent[i];
		vec3 origin = (rayOrigin - center.xyz) * extent.xyz;
		vec3 dir = ray * extent.xyz;
		float a = dot(dir, dir);
		float closest = -dot(origin, dir) / a;
		vec3 closestPoint = origin + closest * dir;
		float remaining = 1.0 - dot(closestPoint, closestPoint);
		if (remaining <= 0.0)
			continue;
		float halfLength = sqrt(remaining / a);
		float start = max(closest - halfLength, nearDepth);
		float end = min(closest + halfLength, nearDepth + span);
		if (end <= start)
			continue;

		int first = max(1, int(floor((start - nearDepth) / depthStep)) + 1);
		int last = min(SMOKE_SHADOW_LAYERS - 1, int(ceil((end - nearDepth) / depthStep)));
		for (int layer = first; layer <= last; ++layer)
		{
			float segmentStart = max(start, nearDepth + float(layer - 1) * depthStep);
			float segmentEnd = min(end, nearDepth + float(layer) * depthStep);
			float mid = 0.5 * (segmentStart + segmentEnd);
			float halfWidth = max(0.5 * (segmentEnd - segmentStart), 0.0);
			// Three-point Gauss-Legendre quadrature in the clipped interval.
			vec3 point = closestPoint + (mid - closest) * dir;
			vec3 delta = 0.7745966692 * halfWidth * dir;
			float density = (5.0 * (SmokeDensity(point - delta, extent.w) + SmokeDensity(point + delta, extent.w))
				+ 8.0 * SmokeDensity(point, extent.w)) / 9.0;
			extinction[layer] += center.w * (halfWidth * rayLength * density);
		}
	}

	float tau = 0.0;
	for (int layer = 0; layer < SMOKE_SHADOW_LAYERS; ++layer)
	{
		tau = min(tau + extinction[layer], 16.0);
		imageStore(u_SmokeShadowOutput, ivec3(pixel, layer), vec4(tau));
	}
}
