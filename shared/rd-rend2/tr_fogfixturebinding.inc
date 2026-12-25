struct FixtureAperture
{
	vec3_t center, direction, right, up;
	float width, height;
};

FixtureAperture FixtureSourceAperture(const LightScene::Source &source)
{
	FixtureAperture aperture{{source.center.x, source.center.y, source.center.z},
		{source.direction.x, source.direction.y, source.direction.z},
		{source.right.x, source.right.y, source.right.z}, {}, source.size[0], source.size[1]};
	CrossProduct(aperture.direction, aperture.right, aperture.up);
	return aperture;
}

// Test the middle and four inset points against actual facing triangles. The
// inset tolerates beveled edges; faces that only touch the opening fail.
unsigned FixtureTriangleCoverage(const FixtureAperture &aperture, const vec3_t points[3],
	const vec3_t normal, float planeTolerance)
{
	if (DotProduct(normal, aperture.direction) < .96f)
		return 0;
	vec3_t delta;
	vec3_t projected[3];
	for (int i = 0; i < 3; ++i)
	{
		VectorSubtract(points[i], aperture.center, delta);
		VectorSet(projected[i], DotProduct(delta, aperture.right), DotProduct(delta, aperture.up),
			DotProduct(delta, aperture.direction));
		if (fabsf(projected[i][2]) > planeTolerance)
			return 0;
	}
	const auto &a = projected[0];
	const auto &b = projected[1];
	const auto &c = projected[2];
	const float determinant = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1]);
	if (fabsf(determinant) < .001f)
		return 0;
	unsigned coverage = 0;
	const float x = .35f * aperture.width, y = .35f * aperture.height;
	const vec2_t samples[]{{0, 0}, {-x, -y}, {-x, y}, {x, -y}, {x, y}};
	for (int i = 0; i < 5; ++i)
	{
		const float px = samples[i][0] - a[0], py = samples[i][1] - a[1];
		const float u = (px * (c[1] - a[1]) - py * (c[0] - a[0])) / determinant;
		const float v = (py * (b[0] - a[0]) - px * (b[1] - a[1])) / determinant;
		if (u >= -.0001f && v >= -.0001f && u + v <= 1.0001f)
			coverage |= 1u << i;
	}
	return coverage;
}

bool FixtureBspCovers(const msurface_t &draw, const FixtureAperture &aperture)
{
	if (!draw.data || (*draw.data != SF_FACE && *draw.data != SF_TRIANGLES))
		return false;
	if (draw.cullinfo.type & CULLINFO_BOX)
		for (int i = 0; i < 3; ++i)
			if (aperture.center[i] < draw.cullinfo.bounds[0][i] - 2.f ||
				aperture.center[i] > draw.cullinfo.bounds[1][i] + 2.f)
				return false;
	const auto &face = *reinterpret_cast<const srfBspSurface_t *>(draw.data);
	if (face.numIndexes > 12288)
		return false;
	unsigned coverage = 0;
	for (int i = 0; i + 2 < face.numIndexes && coverage != 31; i += 3)
	{
		vec3_t points[3], normal{};
		for (int j = 0; j < 3; ++j)
		{
			const auto &vertex = face.verts[face.indexes[i + j]];
			VectorCopy(vertex.xyz, points[j]);
			VectorAdd(normal, vertex.normal, normal);
		}
		VectorNormalize(normal);
		coverage |= FixtureTriangleCoverage(aperture, points, normal, 2.f);
	}
	return coverage == 31;
}

const char *FixtureBspBinding(int surface, const char *material, const LightScene::Source &source,
	std::map<std::string, std::vector<int>> &byMaterial)
{
	const auto &origin = source.origin;
	if (origin.surface >= 0 || !origin.surfaces.empty())
		return "source already has explicit BSP geometry";
	if (source.kind != "rect" || origin.kind != "shader" || !origin.model.empty() || origin.shader != material)
		return "source material mismatch";
	const auto &draw = tr.world->surfaces[surface];
	if (!draw.shader || Q_stricmp(draw.shader->name, material))
		return "BSP material mismatch";
	const auto aperture = FixtureSourceAperture(source);
	if (!FixtureBspCovers(draw, aperture))
		return "BSP aperture misses facing triangles";

	auto inserted = byMaterial.emplace(material, std::vector<int>{});
	auto &faces = inserted.first->second;
	if (inserted.second)
		for (int i = 0; i < tr.world->numWorldSurfaces; ++i)
		{
			const auto &other = tr.world->surfaces[i];
			if (other.shader && !Q_stricmp(other.shader->name, material))
				faces.push_back(i);
		}
	for (int candidate : faces)
		if (candidate != surface && FixtureBspCovers(tr.world->surfaces[candidate], aperture))
			return "ambiguous BSP aperture";
	return nullptr;
}

const char *FixtureModelAperture(const mdvModel_t *mesh, yyjson_val *part, const FixturePlacement &placement,
	const LightScene::Source &source, const std::vector<const LightScene::Source *> &emitters)
{
	const auto *ordinal = yyjson_obj_get(part, "surface");
	const auto *triangle = yyjson_obj_get(part, "triangle");
	const char *name = yyjson_get_str(yyjson_obj_get(part, "name"));
	const char *material = yyjson_get_str(yyjson_obj_get(part, "material"));
	if (!mesh || mesh->numFrames != 1 || !yyjson_is_uint(ordinal) || yyjson_get_uint(ordinal) >= unsigned(mesh->numSurfaces) ||
		!yyjson_is_uint(triangle) || !name || !material)
		return "invalid MD3 aperture reference";
	const auto &surface = mesh->surfaces[yyjson_get_uint(ordinal)];
	if (Q_stricmp(surface.name, name) || surface.numShaderIndexes != 1 ||
		Q_stricmp(R_GetShaderByHandle(surface.shaderIndexes[0])->name, material))
		return "MD3 aperture material or surface mismatch";
	for (int i = 0; i < mesh->numSurfaces; ++i)
		if (&mesh->surfaces[i] != &surface && !Q_stricmp(mesh->surfaces[i].name, name))
			return "ambiguous MD3 surface name";
	if (surface.numIndexes > 12288 || yyjson_get_uint(triangle) >= unsigned(surface.numIndexes / 3) || emitters.size() > 16)
		return "MD3 aperture exceeds geometry budget";

	const auto aperture = FixtureSourceAperture(source);
	std::vector<FixtureAperture> others;
	for (const auto *emitter : emitters)
		if (emitter != &source)
		{
			if (emitter->kind != "rect")
				return "ambiguous MD3 emitter geometry";
			others.push_back(FixtureSourceAperture(*emitter));
		}
	vec3_t axis[3];
	AnglesToAxis(placement.angles, axis);
	unsigned coverage = 0;
	int anchor = -1;
	for (int i = 0; i + 2 < surface.numIndexes; i += 3)
	{
		vec3_t points[3], normal{};
		for (int j = 0; j < 3; ++j)
		{
			const auto &vertex = surface.verts[surface.indexes[i + j]];
			VectorCopy(placement.origin, points[j]);
			for (int k = 0; k < 3; ++k)
			{
				VectorMA(points[j], vertex.xyz[k] * placement.scale[k], axis[k], points[j]);
				VectorMA(normal, vertex.normal[k] / placement.scale[k], axis[k], normal);
			}
		}
		VectorNormalize(normal);
		const unsigned hit = FixtureTriangleCoverage(aperture, points, normal, 3.f);
		if (!hit)
			continue;
		for (const auto &other : others)
			if (FixtureTriangleCoverage(other, points, normal, 3.f))
				return "ambiguous shared MD3 aperture";
		if (anchor < 0 && (hit & 1))
			anchor = i / 3;
		coverage |= hit;
	}
	return coverage == 31 && anchor >= 0 && unsigned(anchor) == yyjson_get_uint(triangle)
		? nullptr : "MD3 triangles do not match source aperture";
}
