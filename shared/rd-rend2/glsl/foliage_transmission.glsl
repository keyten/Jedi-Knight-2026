/*[Fragment]*/
uniform vec4 u_FoliageTransmission; // sun enabled, authored map, sun strength, ambient enabled
uniform vec4 u_FoliageTransmissionSun; // incident solar RGB, valid shadowed source
uniform sampler2D u_FoliageTransmissionMap;

vec4 ThinLeafProperties(vec3 albedo, vec2 uv)
{
    vec4 leaf = vec4(sqrt(clamp(albedo, 0.0, 1.0)), 1.0);
    if (u_FoliageTransmission.y > 0.5)
        leaf = clamp(texture(u_FoliageTransmissionMap, uv), 0.0, 1.0);
    return leaf;
}

// Foliage uses an authored, continuous lighting field (often deliberately bent
// across a whole frond/crown). Neither a triangle-facing bit nor sign(N.V)
// may reorient it: the former exposes folds, the latter introduces a new
// discontinuity inside a smooth leaf and flips its normal-map frame as V moves.
// Transmission below already handles both sides of this field. Keep the frame
// independent of the camera, including mirrored portal winding.
vec3 ThinLeafShadingNormal(vec3 authoredNormal)
{
    return authoredNormal * inversesqrt(max(dot(authoredNormal, authoredNormal), 1e-12));
}

float ThinLeafBacklight(vec3 N, vec3 V, vec3 L)
{
    // An unoriented thin sheet: N and -N must give identical results. The
    // product varies continuously at a grazing view, unlike flipping N at
    // N.V == 0. A small wrap models diffuse scattering near the terminator.
    float opposite = dot(N, L) * dot(N, V);
    return clamp((0.2 - opposite) / 1.2, 0.0, 1.0);
}

vec3 ThinLeafTransmission(vec3 N, vec3 V, vec3 L, vec3 albedo, vec2 uv)
{
    float alignment = max(dot(-V, L), 0.0);
    float phase = 0.5 + 0.5 * alignment * alignment;
    vec4 leaf = ThinLeafProperties(albedo, uv);
    return leaf.rgb * (u_FoliageTransmission.z * leaf.a * ThinLeafBacklight(N, V, L) * phase);
}

vec3 ThinLeafAmbient(vec3 front, vec3 back, vec3 albedo, vec2 uv)
{
    vec4 leaf = ThinLeafProperties(albedo, uv);
    float transmitted = 0.4 * leaf.a;
    // Repartition the ambient diffuse budget, instead of adding an unbounded
    // emissive fill. A black environment stays black; opaque veins keep the
    // original reflected response. Both hemispheres are irradiance sources.
    return mix(front * albedo, back * leaf.rgb, transmitted);
}

#if defined(USE_FOLIAGE_SHADOW_TRANSMISSION)
uniform sampler2DArray u_FoliageOpaqueShadowMap;
uniform float u_FoliageShadowTransmission;
float ThinLeafOpaqueVisibility(vec3 position, float viewDepth, vec3 L,
    mat4 m0, mat4 m1, mat4 m2, vec4 splits, float bias)
{
    if (viewDepth >= splits.z || splits.z <= 0.0) return 0.0;
    int cascade = viewDepth < splits.x ? 0 : (viewDepth < splits.y ? 1 : 2);
    vec3 p = vec3(-1.0);
    for (int i = 0; i < 3; ++i)
    {
        vec4 q = (cascade == 0 ? m0 : (cascade == 1 ? m1 : m2)) * vec4(position + L * max(bias, 0.5), 1.0);
        p = q.xyz / q.w * 0.5 + 0.5;
        if (all(greaterThanEqual(p.xy, vec2(0))) && all(lessThanEqual(p.xy, vec2(1))) && p.z <= 1.0) break;
        if (cascade >= 2) return 0.0;
        ++cascade;
    }
    ivec2 size = textureSize(u_FoliageOpaqueShadowMap, 0).xy;
    vec2 st = p.xy * vec2(size) - 0.5;
    ivec2 base = ivec2(floor(st));
    vec2 f = fract(st);
    vec4 lit;
    for (int i = 0; i < 4; ++i)
    {
        ivec2 q = clamp(base + ivec2(i & 1, i >> 1), ivec2(0), size - 1);
        lit[i] = p.z <= texelFetch(u_FoliageOpaqueShadowMap, ivec3(q, cascade), 0).r ? 1.0 : 0.0;
    }
    return mix(mix(lit.x, lit.y, f.x), mix(lit.z, lit.w, f.x), f.y) *
        (1.0 - smoothstep(splits.z * 0.9, splits.z, viewDepth));
}
#endif
