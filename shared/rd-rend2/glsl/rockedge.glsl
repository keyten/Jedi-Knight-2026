/*[Vertex]*/
#ifdef ROCK_EDGE_CAPTURE
in vec3 attr_Position;
in vec2 attr_TexCoord0;
layout(std140) uniform Camera { mat4 u_viewProjectionMatrix; };
layout(std140) uniform Entity { mat4 u_ModelMatrix; };
out vec2 var_RockUV;
void main()
{
	vec4 world = u_ModelMatrix * vec4(attr_Position, 1.0);
	gl_Position = u_viewProjectionMatrix * world;
	var_RockUV = attr_TexCoord0;
}
#else
void main()
{
	vec2 p = vec2(2.0 * float(gl_VertexID & 2) - 1.0, 4.0 * float(gl_VertexID & 1) - 1.0);
	gl_Position = vec4(p, 0.0, 1.0);
}
#endif

/*[Fragment]*/
uniform vec4 u_SSDMParams; // maximum radius in pixels, height contrast, depth projection A and B
out vec4 out_Color;

#ifdef ROCK_EDGE_CAPTURE
uniform sampler2D u_NormalMap;
in vec2 var_RockUV;
void main()
{
	// A few pixels of footprint remove isolated texel peaks before the
	// contour is filtered in screen space.
	float height = textureGrad(u_NormalMap, var_RockUV,
		2.5 * dFdx(var_RockUV), 2.5 * dFdy(var_RockUV)).r;
	out_Color = vec4(height, 1.0, 0.0, 1.0);
}
#else
uniform sampler2D u_SSDMFieldMap;
uniform sampler2D u_SSDMHitMap;
uniform sampler2D u_SSDMDepthMap;
uniform vec4 u_SSDMViewport;
uniform vec4 u_SSDMControl;

float ViewDepth(float d)
{
	return u_SSDMParams.w / min(2.0 * d - 1.0 + u_SSDMParams.z, -1e-8);
}

vec2 Field(vec2 p, vec2 scale, float lod)
{
	vec2 lo = u_SSDMViewport.xy + 0.5;
	vec2 hi = u_SSDMViewport.xy + u_SSDMViewport.zw - 0.5;
	return textureLod(u_SSDMFieldMap, clamp(p, lo, hi) * scale, lod).rg;
}

void main()
{
	vec2 p = gl_FragCoord.xy;
	ivec2 pixel = ivec2(p);
	if (texelFetch(u_SSDMFieldMap, pixel, 0).g > 0.5)
		discard;

	int lod = int(u_SSDMControl.x);
	ivec2 coarseSize = textureSize(u_SSDMFieldMap, lod);
	vec2 scale = 1.0 / vec2(textureSize(u_SSDMFieldMap, 0));
	vec2 coarse = vec2(coarseSize) * scale;
	float width = u_SSDMParams.x;
	ivec2 lo = max(ivec2((p - width) * coarse), ivec2(0));
	ivec2 hi = min(ivec2((p + width) * coarse), coarseSize - 1);
	float nearby = 0.0;
	for (int y = lo.y; y <= hi.y; ++y)
		for (int x = lo.x; x <= hi.x; ++x)
			nearby += texelFetch(u_SSDMFieldMap, ivec2(x, y), lod).g;
	if (nearby == 0.0)
		discard;

	// Shape a single continuous contour from filtered coverage. Height only
	// adjusts its threshold. A lone pixel or thin triangle cannot raise the
	// neighbourhood coverage enough to create another piece of silhouette.
	float filterLod = clamp(log2(max(width * 0.50, 1.0)), 0.0, u_SSDMControl.x);
	vec2 filtered = vec2(0.0);
	vec2 gradient = vec2(0.0);
	for (int y = -1; y <= 1; ++y)
		for (int x = -1; x <= 1; ++x)
		{
			vec2 offset = vec2(x, y);
			vec2 field = Field(p + offset * (0.55 * width), scale, filterLod);
			float weight = (2.0 - abs(offset.x)) * (2.0 - abs(offset.y));
			filtered += weight * field;
			gradient += weight * field.g * offset;
		}
	filtered *= 1.0 / 16.0;
	float height = filtered.r / max(filtered.g, 0.001);
	float relief = clamp(0.5 + u_SSDMParams.y * (height - 0.5), 0.0, 1.0);
	// Both ends of the height range grow the edge. The lower bound on
	// coverage keeps thin silhouettes from spawning independent fragments.
	float threshold = mix(0.37, 0.165, relief);
	float transition = 0.17 / u_SSDMControl.y;
	float coverage = smoothstep(threshold - 0.35 * transition,
		threshold + 0.65 * transition, filtered.g);
	if (coverage == 0.0 || dot(gradient, gradient) < 0.01)
		discard;

	// Sample the lit face along the inward coverage gradient. Depth checks
	// protect foreground objects, and the source stays on actual rock pixels.
	vec2 inward = normalize(gradient);
	ivec2 viewLo = ivec2(u_SSDMViewport.xy);
	ivec2 viewHi = ivec2(u_SSDMViewport.xy + u_SSDMViewport.zw) - 1;
	float targetZ = ViewDepth(texelFetch(u_SSDMDepthMap, pixel, 0).r);
	for (int distance = 1; distance <= int(width) + 2; ++distance)
	{
		ivec2 source = clamp(ivec2(p + float(distance) * inward), viewLo, viewHi);
		if (texelFetch(u_SSDMFieldMap, source, 0).g < 0.5)
			continue;
		float depth = texelFetch(u_SSDMDepthMap, source, 0).r;
		float sourceZ = ViewDepth(depth);
		if (targetZ - sourceZ < max(1.5, sourceZ * 0.012))
			discard;
		gl_FragDepth = depth;
		out_Color = vec4(texelFetch(u_SSDMHitMap, source, 0).rgb, coverage);
		return;
	}
	discard;
}
#endif
