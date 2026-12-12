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

void R_RefineRockGeometry(world_t* world)
{
	if (!r_rockGeometry->integer)
		return;
	char* file = nullptr;
	const int length = ri.FS_ReadFile("render/rock_geometry.txt", reinterpret_cast<void**>(&file));
	if (length <= 0)
	{
		if (file)
			ri.FS_FreeFile(file);
		return;
	}
	std::set<std::string> materials;
	std::istringstream list(std::string(file, length));
	std::string line;
	while (materials.size() < 1024 && std::getline(list, line))
	{
		std::istringstream entry(line);
		std::string name;
		if (entry >> name && name.compare(0, 2, "//") != 0 && name.size() < MAX_QPATH)
			materials.insert(name);
	}
	ri.FS_FreeFile(file);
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
		if (triangles > rockVertexBudget / rockTriangleVertices)
		{
			ri.Printf(PRINT_WARNING, "Rock geometry: %s exceeds subdivision budget\n", world->baseName);
			return;
		}
		surfaces.push_back(&surface);
	}
	std::map<RockEdgeKey, RockEdge> edges;
	for (msurface_t* surface : surfaces)
	{
		const auto& bsp = *reinterpret_cast<srfBspSurface_t*>(surface->data);
		for (int index = 0; index < bsp.numIndexes; index += 3)
		{
			const srfVert_t* corners[3] = {bsp.verts + bsp.indexes[index],
				bsp.verts + bsp.indexes[index + 1], bsp.verts + bsp.indexes[index + 2]};
			vec3_t normal;
			RockTriangleNormal(corners, normal);
			for (int k = 0; k < 3; ++k)
			{
				const srfVert_t& a = *corners[k];
				const srfVert_t& b = *corners[(k + 1) % 3];
				bool forward;
				const RockEdgeKey key = RockKey(a.xyz, b.xyz, forward);
				RockCollectEdge(edges[key], a, b, *corners[(k + 2) % 3], normal, forward);
			}
		}
	}
	std::map<RockPoint, RockCorner> cornersByPosition;
	for (const auto& item : edges)
	{
		const RockEdge& edge = item.second;
		for (const RockPoint* point : {&item.first.first, &item.first.second})
		{
			RockCorner& corner = cornersByPosition[*point];
			corner.pinned |= !edge.paired;
			corner.limit = std::min(corner.limit, edge.altitude * 0.2f);
			if (VectorLengthSquared(edge.offset) > 0.0f)
			{
				VectorSubtract(corner.offset, edge.offset, corner.offset);
				++corner.creases;
			}
		}
	}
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
	for (auto& item : cornersByPosition)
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
	int refined = 0, addedTriangles = 0;
	for (msurface_t* surface : surfaces)
	{
		auto& bsp = *reinterpret_cast<srfBspSurface_t*>(surface->data);
		std::vector<srfVert_t> verts;
		std::vector<glIndex_t> indexes;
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
