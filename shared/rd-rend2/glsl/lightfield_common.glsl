/*[Fragment]*/
// Precomputed light of the fixed lamps (tr_lightfield.cpp). A window of the map around the
// camera, addressed modulo its size: a brick keeps its texels while the window moves.
uniform sampler3D u_LightFieldColor;	// rgb
uniform sampler3D u_LightFieldLobes;	// six slabs, +x -x +y -y +z -z: luminance * direction to the lamps, luminance
uniform vec4 u_LightFieldOrigin;	// center of the window, 1 / node distance (0 = no field)
uniform vec4 u_LightFieldExtent;	// half size without the border, width of the fade

#define LIGHTFIELD_LOBES 6

struct LightFieldSample
{
	vec3 coord;		// texels of the window
	vec3 chroma;	// rgb of luminance 1
};

bool LightFieldActive()
{
	return u_LightFieldOrigin.w > 0.0;
}

// false = no light of the field here
bool LightFieldLookup(in vec3 p, out LightFieldSample s)
{
	s = LightFieldSample(vec3(0.0), vec3(0.0));
	vec3 edge = (u_LightFieldExtent.xyz - abs(p - u_LightFieldOrigin.xyz)) / u_LightFieldExtent.w;
	float inside = clamp(min(edge.x, min(edge.y, edge.z)), 0.0, 1.0);
	if (inside <= 0.0)
		return false;
	vec3 size = vec3(textureSize(u_LightFieldColor, 0));
	s.coord = p * u_LightFieldOrigin.w + 0.5;
	vec3 color = textureLod(u_LightFieldColor, s.coord / size, 0.0).rgb;
	float luminance = dot(color, vec3(0.2126, 0.7152, 0.0722));
	if (luminance <= 0.0)
		return false;
	s.coord.z = mod(s.coord.z, size.z);
	s.chroma = color * (inside / (256.0 * luminance));	// LightField::LobeScale
	return true;
}

// Color of the light of one lobe, its mean direction (unit, to the lamps) and how much the
// directions agree (0..1): a Henyey-Greenstein phase takes it as a factor of g
vec3 LightFieldLobe(in LightFieldSample s, in int lobe, out vec3 direction, out float coherence)
{
	vec3 size = vec3(textureSize(u_LightFieldLobes, 0));
	float slab = size.z / float(LIGHTFIELD_LOBES);
	vec4 light = textureLod(u_LightFieldLobes, vec3(s.coord.xy, s.coord.z + 1.0 + slab * float(lobe)) / size, 0.0);
	float len = length(light.xyz);
	direction = len > 0.0 ? light.xyz / len : vec3(0.0, 0.0, 1.0);
	coherence = light.w > 0.0 ? min(len / light.w, 1.0) : 0.0;
	return s.chroma * light.w;
}
