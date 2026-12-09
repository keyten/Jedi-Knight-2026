/*[Fragment]*/
uniform vec4 u_FoliageTransmission; // enabled, authored map, strength, reserved
uniform vec4 u_FoliageTransmissionSun; // incident solar RGB, valid shadowed source
uniform sampler2D u_FoliageTransmissionMap;

vec3 ThinLeafTransmission(vec3 N, vec3 V, vec3 L, vec3 albedo, vec2 uv)
{
	N *= dot(N, V) < 0.0 ? -1.0 : 1.0;
	float back = max(-dot(N, L), 0.0);
	float alignment = max(dot(-V, L), 0.0);
	float phase = 0.35 + 0.65 * alignment * alignment;
	// Default absorption follows the original leaf colour, without sampling
	// its baked illumination. Authored RGBA can make veins/stems opaque.
	vec3 colour = sqrt(clamp(albedo, 0.0, 1.0));
	float amount = 1.0;
	if (u_FoliageTransmission.y > 0.5)
	{
		vec4 mask = texture(u_FoliageTransmissionMap, uv);
		colour = clamp(mask.rgb, 0.0, 1.0);
		amount = clamp(mask.a, 0.0, 1.0);
	}
	return colour * (u_FoliageTransmission.z * amount * back * phase);
}
