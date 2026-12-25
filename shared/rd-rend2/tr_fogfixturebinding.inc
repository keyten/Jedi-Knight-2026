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

constexpr char FixtureRancorModel[] = "models/map_objects/rocky_ruins/light_rancor.md3";
constexpr char FixtureRancorHash[] = "ec721f4ae28fdfefd58465ccde9706d1001aa9c7bb770cbcfad81cfd6a1805f7";
constexpr char FixtureRancorMaterial[] = "models/map_objects/rocky_ruins/light_rancor_bulb";

bool FixtureSegmentHitsTriangle(const vec3_t start, const vec3_t end, const vec3_t triangle[3])
{
	vec3_t delta, a, b, p, t, q;
	VectorSubtract(end, start, delta);
	VectorSubtract(triangle[1], triangle[0], a);
	VectorSubtract(triangle[2], triangle[0], b);
	CrossProduct(delta, b, p);
	const float det = DotProduct(a, p);
	if (fabsf(det) < .0001f)
		return false;
	VectorSubtract(start, triangle[0], t);
	const float u = DotProduct(t, p) / det;
	if (u < 0.f || u > 1.f)
		return false;
	CrossProduct(t, a, q);
	const float v = DotProduct(delta, q) / det;
	const float time = DotProduct(b, q) / det;
	return v >= 0.f && u + v <= 1.f && time >= 0.f && time <= 1.f;
}

bool FixtureBulbClearPath(const mdvModel_t &mesh, int bulb, const FixturePlacement &placement,
	const FixtureAperture &aperture, const FixtureBeam &beam)
{
	vec3_t axis[3];
	AnglesToAxis(placement.angles, axis);
	const auto clear = [&](const vec3_t start, const vec3_t end, bool checkWorld) {
		if (checkWorld)
		{
			vec3_t delta, point;
			VectorSubtract(end, start, delta);
			const int steps = Q_max(1, int(ceilf(VectorLength(delta))));
			for (int i = 0; i <= steps; ++i)
			{
				VectorMA(start, float(i) / steps, delta, point);
				if (ri.CM_PointContents(point, 0) & CONTENTS_SOLID)
					return false;
			}
		}
		// Trace the static housing in model space, without copying its geometry.
		vec3_t startOffset, endOffset, localStart, localEnd;
		VectorSubtract(start, placement.origin, startOffset);
		VectorSubtract(end, placement.origin, endOffset);
		for (int i = 0; i < 3; ++i)
		{
			localStart[i] = DotProduct(startOffset, axis[i]) / placement.scale[i];
			localEnd[i] = DotProduct(endOffset, axis[i]) / placement.scale[i];
		}
		for (int i = 0; i < mesh.numSurfaces; ++i)
		{
			if (i == bulb)
				continue;
			const auto &surface = mesh.surfaces[i];
			for (int t = 0; t + 2 < surface.numIndexes; t += 3)
			{
				vec3_t triangle[3];
				for (int j = 0; j < 3; ++j)
					VectorCopy(surface.verts[surface.indexes[t + j]].xyz, triangle[j]);
				if (FixtureSegmentHitsTriangle(localStart, localEnd, triangle))
					return false;
			}
		}
		return true;
	};
	vec3_t start, end;
	// A collision brush may enclose the lamp. The fog starts past that brush.
	VectorMA(aperture.center, beam.start, aperture.direction, end);
	if (!clear(aperture.center, end, false))
		return false;
	for (int x = -1; x <= 1; ++x)
		for (int y = -1; y <= 1; ++y)
		{
			const auto point = [&](float distance, vec3_t out) {
				const float flare = distance * beam.spread * .5f;
				VectorMA(aperture.center, distance, aperture.direction, out);
				VectorMA(out, x * (.29f * aperture.width + flare), aperture.right, out);
				VectorMA(out, y * (.29f * aperture.height + flare), aperture.up, out);
			};
			point(beam.start, start);
			point(beam.reach, end);
			if (!clear(start, end, true))
				return false;
		}
	return true;
}

const char *FixtureCompactBulb(const model_t *model, yyjson_val *bulb, yyjson_val *binding,
	const FixturePlacement &placement, const LightScene::Source &source, const FixtureBeam &beam)
{
	const auto *revision = yyjson_obj_get(bulb, "version");
	const auto *index = yyjson_obj_get(bulb, "surface");
	const char *material = yyjson_get_str(yyjson_obj_get(bulb, "material"));
	const char *name = yyjson_get_str(yyjson_obj_get(bulb, "name"));
	if (!yyjson_is_uint(revision) || yyjson_get_uint(revision) != 1 ||
		!yyjson_is_uint(index) || yyjson_get_uint(index) != 1 ||
		!name || strcmp(name, "bulb") || !material || strcmp(material, FixtureRancorMaterial))
		return "unknown compact bulb reference";
	const auto *mesh = model ? model->data.mdv[0] : nullptr;
	if (!mesh || mesh->numFrames != 1 || mesh->numSurfaces != 2)
		return "compact bulb mesh unavailable";
	for (const auto *lod : model->data.mdv)
		if (lod && lod != mesh)
			return "unverified compact bulb LOD";

	const auto &surface = mesh->surfaces[1];
	if (strcmp(surface.name, name) || surface.numVerts != 11 || surface.numIndexes != 30 ||
		surface.numShaderIndexes != 1)
		return "compact bulb topology mismatch";
	const auto *shader = R_GetShaderByHandle(surface.shaderIndexes[0]);
	if (!shader || shader->remappedShader || strcmp(shader->name, material) || !FixtureBeamShellShader(shader))
		return "compact bulb material mismatch";
	for (int i = 0; i < mesh->surfaces[0].numShaderIndexes; ++i)
		if (FixtureBeamShellShader(R_GetShaderByHandle(mesh->surfaces[0].shaderIndexes[i])))
			return "existing MD3 shell outside bulb";

	// This emitter is a shallow cap recessed in its cage. The authored
	// planar light is just below the tip, not on any of its sloped triangles.
	vec3_t center, right, up;
	const vec3_t expectedCenter{0.f, 0.f, -34.f}, expectedRight{0.f, -8.f, 0.f}, expectedUp{-7.f, 0.f, 0.f};
	if (!FixtureBeamVector(binding, "localCenter", center) ||
		!FixtureBeamVector(binding, "localRightHalf", right) || !FixtureBeamVector(binding, "localUpHalf", up) ||
		DistanceSquared(center, expectedCenter) > .0001f || DistanceSquared(right, expectedRight) > .0001f ||
		DistanceSquared(up, expectedUp) > .0001f || source.direction.z > -.999f || beam.shape != FixturePanel)
		return "compact bulb aperture mismatch";
	if (!FixtureBulbClearPath(*mesh, 1, placement, FixtureSourceAperture(source), beam))
		return "compact bulb path obstructed";
	return nullptr;
}
