/*[Vertex]*/

in vec3 attr_Position;
in vec3 attr_Normal;
#if defined(GLASS_TRANSMISSION)
in vec2 attr_TexCoord0;
out vec2 var_TexCoord;
#endif

layout(std140) uniform Camera
{
	mat4 u_viewProjectionMatrix;
	vec4 u_ViewInfo;
	vec3 u_ViewOrigin;
	vec3 u_ViewForward;
	vec3 u_ViewLeft;
	vec3 u_ViewUp;
};

layout(std140) uniform Entity
{
	mat4 u_ModelMatrix;
	vec4 u_LocalLightOrigin;
	vec3 u_AmbientLight;
	float u_entityTime;
	vec3 u_DirectedLight;
	float u_FXVolumetricBase;
	vec3 u_ModelLightDir;
	float u_VertexLerp;
};

uniform vec4 u_GlassParams;
out vec3 var_Position;
out vec3 var_Normal;

void main()
{
	vec4 world = u_ModelMatrix * vec4(attr_Position, 1.0);
	var_Position = world.xyz;
	var_Normal = u_GlassParams.w > 0.5 ? vec3(0.0) :
		transpose(inverse(mat3(u_ModelMatrix))) * (attr_Normal * 2.0 - 1.0);
#if defined(GLASS_TRANSMISSION)
	var_TexCoord = attr_TexCoord0;
#endif
	gl_Position = u_viewProjectionMatrix * world;
}

/*[Fragment]*/

layout(std140) uniform Camera
{
	mat4 u_viewProjectionMatrix;
	vec4 u_ViewInfo;
	vec3 u_ViewOrigin;
	vec3 u_ViewForward;
	vec3 u_ViewLeft;
	vec3 u_ViewUp;
};

uniform vec4 u_GlassParams; // profile, reflection source (cube / MP / SP), linear scene, reconstruct polygon normal
uniform vec4 u_CubeMapInfo;
uniform sampler2D u_TextureMap;
uniform samplerCube u_CubeMap;

in vec3 var_Position;
in vec3 var_Normal;
out vec4 out_Color;
out vec4 out_Glow;

const float glassIOR = 1.5;

float GlassFresnel(float cosI)
{
	const float eta = 1.0 / glassIOR;
	float cosT = sqrt(1.0 - eta * eta * (1.0 - cosI * cosI));
	float rs = (eta * cosI - cosT) / (eta * cosI + cosT);
	float rp = (cosI - eta * cosT) / (cosI + eta * cosT);
	float F = 0.5 * (rs * rs + rp * rp);
	// Sum internal reflections from the two faces of a parallel plate.
	return 2.0 * F / (1.0 + F);
}

vec3 GlassReflection(vec3 R, vec3 viewDelta, float roughness)
{
#if defined(ROUGHNESS_MIPS)
	if (u_GlassParams.y > 0.5)
	{
		vec3 parallax = u_CubeMapInfo.xyz + u_CubeMapInfo.w * viewDelta;
		return textureLod(u_CubeMap, R - parallax, roughness * ROUGHNESS_MIPS).rgb;
	}
#endif

	// The legacy stage supplies a map even when the level has no usable probe.
	vec2 uv = u_GlassParams.y < 0.0 ? R.xy * 0.5 : R.yz * 0.5 + 0.5;
	return texture(u_TextureMap, uv, roughness * 2.0).rgb;
}

#if defined(GLASS_TRANSMISSION)
uniform sampler2D u_ScreenImageMap;
uniform sampler2D u_ScreenDepthMap;
uniform sampler2D u_DeluxeMap; // stock diffuse/opacity stage, if present
in vec2 var_TexCoord;
uniform vec4 u_GlassViewport; // min xy, max xy in framebuffer pixels

vec3 SceneToLinear(vec3 rgb)
{
	return u_GlassParams.z > 0.5 ? rgb : pow(max(rgb, vec3(0.0)), vec3(2.2));
}

vec3 LinearToScene(vec3 rgb)
{
	return u_GlassParams.z > 0.5 ? rgb : pow(max(rgb, vec3(0.0)), vec3(1.0 / 2.2));
}

vec3 GlassSceneTap(vec2 offset, vec2 depthSlope, vec3 center)
{
	vec2 p = clamp(gl_FragCoord.xy + offset, u_GlassViewport.xy + 0.5, u_GlassViewport.zw - 0.5);
	ivec2 pixel = ivec2(p);
	float depth = texelFetch(u_ScreenDepthMap, pixel, 0).r;
	float surfaceDepth = gl_FragCoord.z + dot(vec2(pixel) + 0.5 - gl_FragCoord.xy, depthSlope);
	if (depth + 0.000002 < surfaceDepth)
		return center;
	// Use an exact texel so bilinear filtering cannot see across a rejected edge.
	return SceneToLinear(texelFetch(u_ScreenImageMap, pixel, 0).rgb);
}

vec3 GlassTransmission(vec3 V, vec3 N, bool frosted, float frost)
{
	vec2 depthSlope = vec2(dFdx(gl_FragCoord.z), dFdy(gl_FragCoord.z));
	vec3 center = SceneToLinear(texelFetch(u_ScreenImageMap, ivec2(gl_FragCoord.xy), 0).rgb);
	if (!frosted)
	{
		vec3 bent = refract(-V, N, 1.0 / glassIOR) + V;
		vec2 offset = vec2(dot(bent, -u_ViewLeft), dot(bent, u_ViewUp)) * 12.0;
		vec2 step = floor(gl_FragCoord.xy + offset - 0.5) + 0.5 - gl_FragCoord.xy;
		vec2 w = offset - step;
		vec3 row0 = mix(GlassSceneTap(step, depthSlope, center),
			GlassSceneTap(step + vec2(1, 0), depthSlope, center), w.x);
		vec3 row1 = mix(GlassSceneTap(step + vec2(0, 1), depthSlope, center),
			GlassSceneTap(step + vec2(1, 1), depthSlope, center), w.x);
		return mix(row0, row1, w.y);
	}

	// Nine taps on the already composited background, with the same foreground
	// rejection used by the curved profile. All taps fit inside the CPU halo.
	const vec2 taps[8] = vec2[8](vec2(6, 0), vec2(-6, 0), vec2(0, 6), vec2(0, -6),
		vec2(8, 8), vec2(-8, 8), vec2(-8, -8), vec2(8, -8));
	vec3 filtered = center * 2.0;
	for (int i = 0; i < 8; ++i)
		filtered += GlassSceneTap(taps[i] * frost, depthSlope, center);
	return filtered * 0.1;
}
#endif

void main()
{
	vec3 viewDelta = u_ViewOrigin - var_Position;
	vec3 V = normalize(viewDelta);
	vec3 geomNormal = cross(dFdx(var_Position), dFdy(var_Position));
	vec3 N = normalize(u_GlassParams.w > 0.5 || dot(var_Normal, var_Normal) < 0.01 ?
		geomNormal : var_Normal);
	N *= dot(V, N) < 0.0 ? -1.0 : 1.0;
	bool frosted = u_GlassParams.x == 2.0;
	float F = GlassFresnel(clamp(dot(V, N), 0.0, 1.0));
	vec3 reflection = GlassReflection(reflect(-V, N), viewDelta, frosted ? 0.42 : 0.10);

#if defined(GLASS_TRANSMISSION)
	vec4 detail = texture(u_DeluxeMap, var_TexCoord);
	vec3 transmission = GlassTransmission(V, N, frosted, mix(0.65, 1.0, detail.a));
	vec3 transmittance = frosted ? vec3(0.88, 0.91, 0.92) : vec3(0.94, 0.98, 0.99);
	transmittance *= mix(vec3(1.0), SceneToLinear(detail.rgb), 0.12 * detail.a);
	out_Color = vec4(LinearToScene(mix(transmission * transmittance, SceneToLinear(reflection), F)), 1.0);
#else
	// The blend unit supplies transmission directly from the sorted draw target.
	out_Color = vec4(reflection, F);
#endif
	out_Glow = vec4(0.0);
}
