/* Render-only subdivision of shared creases in selected natural rock materials. */

namespace
{
using RockPoint = std::array<int, 3>;
using RockEdgeKey = std::pair<RockPoint, RockPoint>;

struct RockEdge
{
	vec3_t normal, opposite;
	vec3_t offset = {};
	float altitude;
	int uses = 0;
	bool forward;
	bool paired = false;
};

struct RockCorner
{
	vec3_t offset = {};
	float limit = 12.0f;
	int creases = 0;
	bool pinned = false;
};

constexpr int rockSegments = 4;
constexpr int rockVertexBudget = 280000;
constexpr int rockTriangleVertices = (rockSegments + 1) * (rockSegments + 2) / 2;

RockPoint RockPositionKey(const vec3_t xyz)
{
	return {{int(std::lround(64 * xyz[0])), int(std::lround(64 * xyz[1])), int(std::lround(64 * xyz[2]))}};
}

RockEdgeKey RockKey(const vec3_t a, const vec3_t b, bool& forward)
{
	const RockPoint first = RockPositionKey(a), second = RockPositionKey(b);
	forward = first < second;
	return forward ? RockEdgeKey(first, second) : RockEdgeKey(second, first);
}

void RockCollectEdge(RockEdge& edge, const srfVert_t& a, const srfVert_t& b,
	const srfVert_t& opposite, const vec3_t normal, bool forward)
{
	if (++edge.uses > 2)
	{
		edge.paired = false;
		VectorClear(edge.offset);
		return;
	}
	vec3_t axis, toOpposite, perpendicular;
	VectorSubtract(b.xyz, a.xyz, axis);
	const float length = VectorNormalize(axis);
	VectorSubtract(opposite.xyz, a.xyz, toOpposite);
	CrossProduct(axis, toOpposite, perpendicular);
	const float altitude = VectorLength(perpendicular);
	if (edge.uses == 1)
	{
		VectorCopy(opposite.xyz, edge.opposite);
		VectorCopy(normal, edge.normal);
		edge.altitude = altitude;
		edge.forward = forward;
		return;
	}

	edge.paired = forward != edge.forward;
	edge.altitude = std::min(edge.altitude, altitude);
	const float bend = DotProduct(edge.normal, normal);
	vec3_t toFirstOpposite;
	VectorSubtract(edge.opposite, a.xyz, toFirstOpposite);
	if (!edge.paired || length < 24.0f || bend > 0.988f || bend < -0.5f ||
		DotProduct(edge.normal, toOpposite) > 0.25f || DotProduct(normal, toFirstOpposite) > 0.25f)
		return;

	VectorAdd(edge.normal, normal, edge.offset);
	const float maxOffset = std::min({length * 0.22f, 33.0f, 0.44f * edge.altitude});
	VectorNormalize(edge.offset);
	VectorScale(edge.offset, maxOffset * std::sqrt((1.0f - bend) * 0.5f), edge.offset);
}

void RockTriangleNormal(const srfVert_t* const corners[3], vec3_t normal)
{
	vec3_t first, second, shading;
	VectorSubtract(corners[1]->xyz, corners[0]->xyz, first);
	VectorSubtract(corners[2]->xyz, corners[0]->xyz, second);
	CrossProduct(first, second, normal);
	VectorNormalize(normal);
	VectorAdd(corners[0]->normal, corners[1]->normal, shading);
	VectorAdd(shading, corners[2]->normal, shading);
	if (DotProduct(normal, shading) < 0.0f)
		VectorNegate(normal, normal);
}

void RockSubdivideTriangle(const srfVert_t* const corners[3], const vec3_t cornerOffsets[3],
	const RockEdge* const edges[3], const bool forward[3],
	std::vector<srfVert_t>& verts, std::vector<glIndex_t>& indexes)
{
	const bool curved = VectorLengthSquared(edges[0]->offset) || VectorLengthSquared(edges[1]->offset) ||
		VectorLengthSquared(edges[2]->offset);
	if (!curved)
	{
		for (int i = 0; i < 3; ++i)
		{
			indexes.push_back(verts.size());
			verts.push_back(*corners[i]);
			VectorAdd(verts.back().xyz, cornerOffsets[i], verts.back().xyz);
		}
		return;
	}

	int rows[rockSegments + 1];
	for (int i = 0; i <= rockSegments; ++i)
	{
		rows[i] = int(verts.size());
		for (int j = 0; j <= rockSegments - i; ++j)
		{
			const float weights[3] = {float(rockSegments - i - j) / rockSegments,
				float(i) / rockSegments, float(j) / rockSegments};
			srfVert_t vertex = {};
			for (int k = 0; k < 3; ++k)
			{
				const srfVert_t& source = *corners[k];
				const float weight = weights[k];
				VectorMA(vertex.xyz, weight, source.xyz, vertex.xyz);
				VectorMA(vertex.xyz, weight, cornerOffsets[k], vertex.xyz);
				VectorMA(vertex.normal, weight, source.normal, vertex.normal);
				VectorMA(vertex.lightdir, weight, source.lightdir, vertex.lightdir);
			for (int axis = 0; axis < 2; ++axis)
				vertex.st[axis] += weight * source.st[axis];
				for (int lm = 0; lm < MAXLIGHTMAPS; ++lm)
				{
				for (int axis = 0; axis < 2; ++axis)
					vertex.lightmap[lm][axis] += weight * source.lightmap[lm][axis];
				for (int channel = 0; channel < 4; ++channel)
					vertex.vertexColors[lm][channel] += weight * source.vertexColors[lm][channel];
				}
			}
			vec3_t creaseNormal = {};
			float creaseWeight = 0.0f;
			for (int k = 0; k < 3; ++k)
			{
				const float left = weights[k], right = weights[(k + 1) % 3];
				const float edgeWeight = 4.0f * left * right;
				// Bend the edge asymmetrically using canonical endpoint order.
				// Barycentric weights keep the opposite edge on its own curve.
				const float bend = edgeWeight * (0.55f + (forward[k] ? left - right : right - left));
				VectorMA(vertex.xyz, bend, edges[k]->offset, vertex.xyz);
				vec3_t acrossEdge;
				if (VectorNormalize2(edges[k]->offset, acrossEdge) > 0.0f)
				{
					const float influence = edgeWeight * edgeWeight * 0.85f;
					VectorMA(creaseNormal, influence, acrossEdge, creaseNormal);
					creaseWeight += influence;
				}
			}
			VectorScale(vertex.normal, 1.0f - std::min(1.0f, creaseWeight), vertex.normal);
			VectorAdd(vertex.normal, creaseNormal, vertex.normal);
			VectorNormalize(vertex.normal);
			verts.push_back(vertex);
		}
	}
	for (int i = 0; i < rockSegments; ++i)
	{
		for (int j = 0; j < rockSegments - i; ++j)
		{
			const glIndex_t a = rows[i] + j, b = rows[i + 1] + j;
			indexes.insert(indexes.end(), {a, b, a + 1});
			if (j + i < rockSegments - 1)
				indexes.insert(indexes.end(), {a + 1, b, b + 1});
		}
	}
}

using RockEdges = std::map<RockEdgeKey, RockEdge>;
using RockCorners = std::map<RockPoint, RockCorner>;

void RockCollectMesh(RockEdges& edges, const srfVert_t* verts, const glIndex_t* indexes, int numIndexes)
{
	for (int index = 0; index < numIndexes; index += 3)
	{
		const srfVert_t* corners[3] = {verts + indexes[index], verts + indexes[index + 1], verts + indexes[index + 2]};
		vec3_t normal;
		RockTriangleNormal(corners, normal);
		for (int k = 0; k < 3; ++k)
		{
			const srfVert_t& a = *corners[k];
			const srfVert_t& b = *corners[(k + 1) % 3];
			bool forward;
			const auto key = RockKey(a.xyz, b.xyz, forward);
			RockCollectEdge(edges[key], a, b, *corners[(k + 2) % 3], normal, forward);
		}
	}
}

RockCorners RockCollectCorners(const RockEdges& edges)
{
	RockCorners corners;
	for (const auto& item : edges)
	{
		const RockEdge& edge = item.second;
		for (const RockPoint* point : {&item.first.first, &item.first.second})
		{
			RockCorner& corner = corners[*point];
			corner.pinned |= !edge.paired;
			corner.limit = std::min(corner.limit, edge.altitude * 0.2f);
			if (VectorLengthSquared(edge.offset) > 0.0f)
			{
				VectorSubtract(corner.offset, edge.offset, corner.offset);
				++corner.creases;
			}
		}
	}
	return corners;
}

void RockResolveCorners(RockCorners& corners)
{
	for (auto& item : corners)
	{
		RockCorner& corner = item.second;
		if (corner.pinned || corner.creases < 2)
			VectorClear(corner.offset);
		else
		{
			const float amount = VectorNormalize(corner.offset) * 0.65f / corner.creases;
			VectorScale(corner.offset, std::min(amount, corner.limit), corner.offset);
		}
	}
}

srfVert_t RockMidpoint(const srfVert_t& a, const srfVert_t& b, const RockEdge& edge)
{
	srfVert_t v = {};
	VectorAdd(a.xyz, b.xyz, v.xyz);
	VectorScale(v.xyz, 0.5f, v.xyz);
	VectorMA(v.xyz, 0.75f, edge.offset, v.xyz);
	vec3_t normal;
	VectorNormalize2(edge.offset, normal);
	VectorAdd(a.normal, b.normal, v.normal);
	VectorScale(v.normal, 0.15f, v.normal);
	VectorMA(v.normal, 0.7f, normal, v.normal);
	VectorNormalize(v.normal);
	VectorAdd(a.lightdir, b.lightdir, v.lightdir);
	VectorScale(v.lightdir, 0.5f, v.lightdir);
	for (int axis = 0; axis < 2; ++axis)
		v.st[axis] = (a.st[axis] + b.st[axis]) * 0.5f;
	for (int lm = 0; lm < MAXLIGHTMAPS; ++lm)
	{
		for (int axis = 0; axis < 2; ++axis)
			v.lightmap[lm][axis] = (a.lightmap[lm][axis] + b.lightmap[lm][axis]) * 0.5f;
		for (int channel = 0; channel < 4; ++channel)
			v.vertexColors[lm][channel] = (a.vertexColors[lm][channel] + b.vertexColors[lm][channel]) * 0.5f;
	}
	return v;
}

bool RockBuildCompact(const srfVert_t* sourceVerts, int numVerts, const glIndex_t* sourceIndexes, int numIndexes,
	const RockEdges& edges, const RockCorners& corners, std::vector<srfVert_t>& verts, std::vector<glIndex_t>& indexes)
{
	if (!numVerts || !numIndexes)
		return false;
	verts.assign(sourceVerts, sourceVerts + numVerts);
	bool changed = false;
	for (srfVert_t& v : verts)
	{
		const auto found = corners.find(RockPositionKey(v.xyz));
		if (found == corners.end())
			continue;
		changed |= VectorLengthSquared(found->second.offset) > 0;
		VectorAdd(v.xyz, found->second.offset, v.xyz);
	}
	// Indexed by the original vertices of this surface. Duplicated BSP or UV seam
	// vertices still produce the same positions from the position-welded edge.
	std::map<std::pair<glIndex_t, glIndex_t>, glIndex_t> midpoints;
	indexes.reserve(numIndexes);
	for (int index = 0; index < numIndexes; index += 3)
	{
		const glIndex_t* v = sourceIndexes + index;
		glIndex_t m[3] = {};
		unsigned split = 0;
		for (int i = 0; i < 3; ++i)
		{
			const glIndex_t a = v[i], b = v[(i + 1) % 3];
			bool forward;
			const auto key = RockKey(sourceVerts[a].xyz, sourceVerts[b].xyz, forward);
			const RockEdge& edge = edges.at(key);
			if (VectorLengthSquared(edge.offset) <= 0)
				continue;
			const auto point = midpoints.emplace(std::minmax(a, b), glIndex_t(verts.size()));
			if (point.second)
			{
				const srfVert_t vMid = RockMidpoint(verts[a], verts[b], edge);
				verts.push_back(vMid);
			}
			m[i] = point.first->second;
			split |= 1u << i;
		}
		changed |= split != 0;
		if (!split)
			indexes.insert(indexes.end(), v, v + 3);
		else if (split == 7u)
			indexes.insert(indexes.end(), {v[0], m[0], m[2], m[0], v[1], m[1], m[2], m[1], v[2], m[0], m[1], m[2]});
		else
		{
			// Rotate the triangle so the first edge is the start of a run of
			// split edges. One split yields two triangles, two splits yield three.
			int i = 0;
			while (!(split & (1u << i)) || (split & (1u << ((i + 2) % 3))))
				++i;
			const int j = (i + 1) % 3, k = (i + 2) % 3;
			indexes.insert(indexes.end(), {v[i], m[i], v[k]});
			if (split & (1u << j))
				indexes.insert(indexes.end(), {m[i], v[j], m[j], m[i], m[j], v[k]});
			else
				indexes.insert(indexes.end(), {m[i], v[j], v[k]});
		}
	}
	return changed;
}

std::set<std::string> RockReadProfile(const char* path)
{
	void* file = nullptr;
	const int length = ri.FS_ReadFile(path, &file);
	std::set<std::string> profile;
	if (length > 0)
	{
		std::istringstream list(std::string(static_cast<const char*>(file), length));
		std::string line;
		while (profile.size() < 1024 && std::getline(list, line))
		{
			std::istringstream entry(line);
			std::string name;
			if (entry >> name && name.compare(0, 2, "//") != 0 && name.size() < MAX_QPATH)
				profile.insert(name);
		}
	}
	if (file)
		ri.FS_FreeFile(file);
	return profile;
}

std::set<std::string> rockModelPaths;


void R_RefineRockGeometry(world_t* world)
{
	if (!r_rockGeometry->integer)
		return;
	const bool compact = r_rockGeometry->integer == 2;
	std::set<std::string> materials = RockReadProfile("render/rock_geometry.txt");
	if (compact)
	{
		const auto extra = RockReadProfile("render/rock_geometry_compact.txt");
		materials.insert(extra.begin(), extra.end());
	}
	if (materials.empty())
		return;

	std::vector<msurface_t*> surfaces;
	int triangles = 0;
	for (int i = 0; i < world->numWorldSurfaces; ++i)
	{
		msurface_t& surface = world->surfaces[i];
		const shader_t& shader = *surface.shader;
		if ((*surface.data != SF_FACE && *surface.data != SF_TRIANGLES) || shader.sort != SS_OPAQUE ||
			shader.isSky || shader.isPortal || shader.numDeforms || !materials.count(shader.name))
			continue;
		const auto& bsp = *reinterpret_cast<srfBspSurface_t*>(surface.data);
		triangles += bsp.numIndexes / 3;
		if (triangles > rockVertexBudget / (compact ? 6 : rockTriangleVertices))
		{
			ri.Printf(PRINT_WARNING, "Rock geometry: %s exceeds subdivision budget\n", world->baseName);
			return;
		}
		surfaces.push_back(&surface);
	}
	RockEdges edges;
	for (msurface_t* surface : surfaces)
	{
		const auto& bsp = *reinterpret_cast<srfBspSurface_t*>(surface->data);
		RockCollectMesh(edges, bsp.verts, bsp.indexes, bsp.numIndexes);
	}
	RockCorners cornersByPosition = RockCollectCorners(edges);
	// A corner welded to a material outside the set must keep its source position.
	const std::set<msurface_t*> selected(surfaces.begin(), surfaces.end());
	for (int i = 0; i < world->numWorldSurfaces; ++i)
	{
		msurface_t& surface = world->surfaces[i];
		if (selected.count(&surface) ||
			(*surface.data != SF_FACE && *surface.data != SF_TRIANGLES && *surface.data != SF_GRID))
			continue;
		const auto& bsp = *reinterpret_cast<srfBspSurface_t*>(surface.data);
		for (int j = 0; j < bsp.numVerts; ++j)
		{
			const auto found = cornersByPosition.find(RockPositionKey(bsp.verts[j].xyz));
			if (found != cornersByPosition.end())
				found->second.pinned = true;
		}
	}
	RockResolveCorners(cornersByPosition);
	int refined = 0, addedTriangles = 0;
	for (msurface_t* surface : surfaces)
	{
		auto& bsp = *reinterpret_cast<srfBspSurface_t*>(surface->data);
		std::vector<srfVert_t> verts;
		std::vector<glIndex_t> indexes;
		if (compact)
		{
			if (!RockBuildCompact(bsp.verts, bsp.numVerts, bsp.indexes, bsp.numIndexes,
				edges, cornersByPosition, verts, indexes))
				continue;
		}
		else
		{
			bool movedCorner = false;
			for (int index = 0; index < bsp.numIndexes; index += 3)
			{
				const srfVert_t* corners[3] = {bsp.verts + bsp.indexes[index],
					bsp.verts + bsp.indexes[index + 1], bsp.verts + bsp.indexes[index + 2]};
				const RockEdge* triangleEdges[3];
				vec3_t cornerOffsets[3];
				bool forward[3];
				for (int k = 0; k < 3; ++k)
				{
					const auto key = RockKey(corners[k]->xyz, corners[(k + 1) % 3]->xyz, forward[k]);
					triangleEdges[k] = &edges.at(key);
					VectorCopy(cornersByPosition.at(RockPositionKey(corners[k]->xyz)).offset, cornerOffsets[k]);
					movedCorner |= VectorLengthSquared(cornerOffsets[k]) > 0.0f;
				}
				RockSubdivideTriangle(corners, cornerOffsets, triangleEdges, forward, verts, indexes);
			}
			if (!movedCorner && indexes.size() == size_t(bsp.numIndexes))
				continue;
		}
		++refined;
		addedTriangles += (int(indexes.size()) - bsp.numIndexes) / 3;
		bsp.numIndexes = int(indexes.size());
		bsp.numVerts = int(verts.size());
		bsp.verts = static_cast<srfVert_t*>(Hunk_Alloc(bsp.numVerts * sizeof(srfVert_t), h_low));
		bsp.indexes = static_cast<glIndex_t*>(Hunk_Alloc(bsp.numIndexes * sizeof(glIndex_t), h_low));
		Com_Memcpy(bsp.verts, verts.data(), bsp.numVerts * sizeof(srfVert_t));
		Com_Memcpy(bsp.indexes, indexes.data(), bsp.numIndexes * sizeof(glIndex_t));
		bsp.surfaceType = SF_TRIANGLES;
		surface->cullinfo.type = CULLINFO_BOX;
		for (const srfVert_t& vertex : verts)
			AddPointToBounds(vertex.xyz, surface->cullinfo.bounds[0], surface->cullinfo.bounds[1]);
	}
	if (refined)
	{
		R_ExpandLeafBoundsToSurfaces(world);
		ri.Printf(PRINT_ALL, "Rock geometry: %d surfaces, %d additional triangles\n", refined, addedTriangles);
	}
}
}


void R_InitRockModelProfiles()
{
	rockModelPaths = r_rockGeometry->integer == 2 ? RockReadProfile("render/rock_models.txt") : std::set<std::string>();
}

void R_RefineRockModel(mdvModel_t* model, const char* path)
{
	if (rockModelPaths.empty() || model->numFrames != 1 || model->numSurfaces != 1 || !rockModelPaths.count(path))
		return;
	mdvSurface_t& mesh = model->surfaces[0];
	if (!mesh.numVerts || !mesh.numIndexes || mesh.numIndexes % 3)
		return;
	for (int i = 0; i < mesh.numIndexes; ++i)
		if (mesh.indexes[i] >= static_cast<glIndex_t>(mesh.numVerts))
			return;

	std::vector<srfVert_t> input(mesh.numVerts);
	for (int i = 0; i < mesh.numVerts; ++i)
	{
		VectorCopy(mesh.verts[i].xyz, input[i].xyz);
		VectorCopy(mesh.verts[i].normal, input[i].normal);
		VectorCopy2(mesh.st[i].st, input[i].st);
	}
	RockEdges edges;
	RockCollectMesh(edges, input.data(), mesh.indexes, mesh.numIndexes);
	RockCorners corners = RockCollectCorners(edges);
	RockResolveCorners(corners);
	std::vector<srfVert_t> verts;
	std::vector<glIndex_t> indexes;
	if (!RockBuildCompact(input.data(), mesh.numVerts, mesh.indexes, mesh.numIndexes, edges, corners, verts, indexes) ||
		verts.size() >= SHADER_MAX_VERTEXES || indexes.size() >= SHADER_MAX_INDEXES)
		return;

	// Keep the new mesh inside the existing culling volume and leave authored
	// bounds available to client/game callers of R_ModelBounds.
	const mdvFrame_t& frame = model->frames[0];
	for (auto& v : verts)
	{
		for (int axis = 0; axis < 3; ++axis)
			v.xyz[axis] = Com_Clamp(frame.bounds[0][axis], frame.bounds[1][axis], v.xyz[axis]);
		if (frame.radius > 0)
		{
			vec3_t offset;
			VectorSubtract(v.xyz, frame.localOrigin, offset);
			const float distance = VectorLength(offset);
			if (distance > frame.radius)
				VectorMA(frame.localOrigin, frame.radius / distance, offset, v.xyz);
		}
	}

	const int added = (int(indexes.size()) - mesh.numIndexes) / 3;
	mesh.numVerts = int(verts.size());
	mesh.numIndexes = int(indexes.size());
	mesh.verts = static_cast<mdvVertex_t*>(Hunk_Alloc(mesh.numVerts * sizeof(*mesh.verts), h_low));
	mesh.st = static_cast<mdvSt_t*>(Hunk_Alloc(mesh.numVerts * sizeof(*mesh.st), h_low));
	mesh.indexes = static_cast<glIndex_t*>(Hunk_Alloc(mesh.numIndexes * sizeof(*mesh.indexes), h_low));
	for (int i = 0; i < mesh.numVerts; ++i)
	{
		VectorCopy(verts[i].xyz, mesh.verts[i].xyz);
		VectorCopy(verts[i].normal, mesh.verts[i].normal);
		VectorCopy2(verts[i].st, mesh.st[i].st);
	}
	Com_Memcpy(mesh.indexes, indexes.data(), mesh.numIndexes * sizeof(*mesh.indexes));
	R_InitFoliageSurface(&mesh, 1);
	ri.Printf(PRINT_DEVELOPER, "Rock model: %s, %d additional triangles\n", path, added);
}
