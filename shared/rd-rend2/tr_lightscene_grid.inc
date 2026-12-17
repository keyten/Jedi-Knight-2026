// Included by tr_lightscene.cpp. Publication and replacement are on the same
// frame boundary as the scene. The draw consumes only a copy in EntityBlock.
namespace SceneGrid {
struct Node {
	uint32_t index;
	float sh[9][3];
};
static_assert(sizeof(Node) == 112, "grid v1 stride");

struct Grid {
	std::vector<Node> nodes;
	std::vector<int> lookup;
	std::string reason;
	unsigned queries = 0, models = 0, characters = 0, brushes = 0, styles = 0, blocked = 0;
	double us = 0;
	vec3_t dc{}, direction{};
};
Grid current;

template<class T> std::string triple(const T *v)
{
	std::string out = "[";
	for (int i = 0; i < 3; ++i)
	{
		if (!std::isfinite(double(v[i])) || fabs(double(v[i])) > 16777216 || int(v[i]) != v[i])
			throw std::runtime_error("unsupported grid coordinates");
		if (i) out += ",";
		out += std::to_string(int(v[i]));
	}
	return out + "]";
}

std::string digest(const std::vector<char> &data)
{
	return LightScene::Hash(data.data(), data.size());
}

Grid load(const LightScene::Snapshot &s, const world_t &w)
{
	if (!w.lightGridArray || !w.lightGridData || w.numGridArrayElements <= 0 ||
		w.numGridArrayElements > 4*1024*1024) throw std::runtime_error("missing or oversized BSP grid");
	int64_t cells = 1;
	for (int i = 0; i < 3; ++i)
	{
		if (w.lightGridBounds[i] < 2 || w.lightGridBounds[i] > w.numGridArrayElements ||
			!(w.lightGridSize[i] > 0)) throw std::runtime_error("bad BSP bounds");
		cells *= w.lightGridBounds[i];
		if (cells > w.numGridArrayElements) throw std::runtime_error("invalid dimensions");
	}
	if (cells != w.numGridArrayElements) throw std::runtime_error("grid size mismatch");
	for (auto &source : s.sources)
		if (source.channels[LightScene::Objects] && source.origin.fxEntity >= 0)
			throw std::runtime_error("unresolved FX overlap");

	const auto root = "maps/" + s.world.map + "/lighting/";
	auto json = readFile(root + "grid.json", 4096);
	auto material = readFile(root + "grid.rho", 384, false, 384);
	auto data = readFile(root + "grid.bin", int(std::min<int64_t>(cells*sizeof(Node), 128*1024*1024)));
	if (data.size() % sizeof(Node)) throw std::runtime_error("bad node stride");
	std::string cookies;
	for (const auto &pair : s.cookieHashes) cookies += pair.second;
	// v1 is canonical compact ASCII. Comparing the entire envelope also
	// rejects duplicate keys, path overrides, BOMs and trailing bytes.
	const std::string expected = std::string(
		R"({"version":1,"generator":"rbsp-fibonacci32-area4-disk4-dome32bounce16-lambert1",)"
		R"("basis":"real-orthonormal:+1,x,y,z,xy,yz,3zz-1,xz,xx-yy","units":"linearRec709 E/pi nit","scale":1,"axes":"JA_world Z up","origin":)") +
		triple(w.lightGridOrigin) + ",\"step\":" + triple(w.lightGridSize) +
		",\"dimensions\":" + triple(w.lightGridBounds) +
		R"(,"layout":"LE u32 x-fast index + 9 RGB f32; absent invalid; closed bounds","array":"grid.bin","materials":"grid.rho","bspSha256":")" +
		s.world.bspSha256 + "\",\"sceneSha256\":\"" + s.sha256 +
		"\",\"materialSha256\":\"" + digest(material) + "\",\"arraySha256\":\"" + digest(data) +
		"\",\"cookiesSha256\":\"" + LightScene::Hash(cookies.data(), cookies.size()) + "\"}";
	if (std::string(json.begin(), json.end()) != expected)
		throw std::runtime_error("grid.json format, layout, generator or dependency hash mismatch");

	Grid result;
	result.lookup.assign(size_t(cells), -1);
	result.nodes.resize(data.size()/sizeof(Node));
	memcpy(result.nodes.data(), data.data(), data.size());
	int previous = -1;
	for (size_t i = 0; i < result.nodes.size(); ++i)
	{
		auto &node = result.nodes[i];
		node.index = LittleLong(node.index);
		if (node.index >= result.lookup.size() || int(node.index) <= previous)
			throw std::runtime_error("bad node index");
		result.lookup[node.index] = int(i);
		previous = int(node.index);
		for (auto &rgb : node.sh)
			for (auto &v : rgb)
			{
				v = LittleFloat(v);
				if (!std::isfinite(v) || fabs(v) > 1e10f) throw std::runtime_error("bad coefficient");
			}
	}
	return result;
}

void publish(const LightScene::View &view)
{
	current = {};
	if (!view || !tr.world) { current.reason = "scene unavailable"; return; }
	if (!tr.linearLight || !r_hdr->integer) { current.reason = "requires linear HDR"; return; }
	if (r_skyDiffuse->integer || (R_LightSceneSkyRequested() && R_LightSceneSkyActive()) ||
		(R_LocalSceneRequested() && R_LocalSceneUnbaked()) ||
		(r_ltcAreaLights->integer && !R_LocalSceneRequested()))
	{ current.reason = "conflicting sky/local diffuse"; return; }
	if (r_lightReconUse->integer || r_characterLighting->integer || r_emitterLightProbes->integer)
	{ current.reason = "conflicting recon, independent character or live emitter probes"; return; }
	try { current = load(*view, *tr.world); }
	catch (const std::exception &e) { current.reason = "grid: "; current.reason += e.what(); }
}

void report()
{
	const auto &g = current;
	ri.Printf(PRINT_ALL, "LightScene grid world=legacy object.static(local+dome+disk/direct+indirect)=%s "
		"reason=%s valid=%u bytes=%u characters=%u models=%u brushFallback=%u styles=%u blocked=%u "
		"queries=%u meanUs=%.2f DC=(%g %g %g) dir=(%g %g %g)\n",
		g.nodes.empty() ? "legacy" : "L2-or-legacy",
		r_lightSceneGrid->integer == 2 ? "reserved" : g.reason.empty() ? "experimental" : g.reason.c_str(),
		unsigned(g.nodes.size()), unsigned(g.nodes.size()*sizeof(Node)+g.lookup.size()*sizeof(int)),
		g.characters, g.models, g.brushes, g.styles, g.blocked, g.queries, g.us / std::max(1u, g.queries),
		g.dc[0], g.dc[1], g.dc[2], g.direction[0], g.direction[1], g.direction[2]);
}

bool sample(EntityBlock &block, const trRefEntity_t &ent)
{
	auto &g = current;
	const world_t &w = *tr.world;
	const float *origin = ent.e.renderfx & RF_LIGHTING_ORIGIN ? ent.e.lightingOrigin : ent.e.origin;
	int cell[3];
	vec3_t fraction;
	for (int i = 0; i < 3; ++i)
	{
		float x = (origin[i]-w.lightGridOrigin[i])*w.lightGridInverseSize[i];
		if (!(x >= 0 && x <= w.lightGridBounds[i]-1)) return false;
		cell[i] = std::min(int(x), w.lightGridBounds[i]-2);
		fraction[i] = x-cell[i];
	}
	float sum[9][3]{}, total = 0;
	for (int mask = 0; mask < 8; ++mask)
	{
		vec3_t end;
		int index = 0;
		float weight = 1;
		for (int i = 2; i >= 0; --i)
		{
			bool upper = (mask & (1<<i)) != 0;
			int coord = cell[i]+int(upper);
			index = index*w.lightGridBounds[i]+coord;
			end[i] = w.lightGridOrigin[i]+coord*w.lightGridSize[i];
			weight *= upper ? fraction[i] : 1-fraction[i];
		}
		if (weight <= 0) continue;
		const auto &style = w.lightGridData[w.lightGridArray[index]].styles;
		if (style[0] == LS_LSNONE) continue;
		if (style[0] || style[1] != LS_LSNONE || style[2] != LS_LSNONE || style[3] != LS_LSNONE)
		{ ++g.styles; return false; }
		if (g.lookup[index] < 0) continue;
		trace_t trace{};
#ifdef REND2_SP
		ri.SV_Trace(&trace, origin, vec3_origin, vec3_origin, end, ENTITYNUM_NONE, CONTENTS_SOLID, G2_NOCOLLIDE, 0);
#else
		ri.CM_BoxTrace(&trace, origin, end, vec3_origin, vec3_origin, 0, CONTENTS_SOLID, 0);
#endif
		if (trace.startsolid || trace.allsolid || trace.fraction < 1)
		{ ++g.blocked; continue; }
		const auto &node = g.nodes[g.lookup[index]];
		for (int k = 0; k < 9; ++k)
			for (int c = 0; c < 3; ++c) sum[k][c] += weight*node.sh[k][c];
		total += weight;
	}
	if (total < .05f) return false;
	// Convert the positive Cartesian basis into ReflectedEntityLight's
	// signed m=-l..l order. E/pi is already convolved.
	const float scale = (r_pbrPhysical->integer ? R_PBRPhysicalToScene() : .0001f)/total;
	const int order[] = {0,-2,3,-1,4,-5,6,-7,8};
	for (int k = 0; k < 9; ++k)
	{
		float *dst = k < 3 ? block.gridAmbient[k] : k < 6 ? block.gridDirected[k-3] : block.gridDirection[k-6];
		VectorScale(sum[abs(order[k])], (order[k]<0 ? -scale : scale), dst);
	}
	// Leave the L1 direction available to the existing specular and IBL paths.
	if (w.entityGridL1 && w.entityGridAmbient && R_EntityLightProbesWanted() && !R_CompareOff(RC_ENTITYLIGHTGRID))
	{
		block.gridParams[2] = 2.f;
		block.gridParams[3] = tr.forcedLinearLight ? 1.f : 0.f;
		block.gridScale[2] = w.hdrLightGrid ? 1.f : 0.f;
	}
	block.gridMinimum[3] = -.5f;
	block.gridScale[0] = ent.e.nonNormalizedAxes ? 1.0f : 0.0f;
	VectorScale(sum[0], .282094792f/total, g.dc);
	for (int i = 0; i < 3; ++i)
		g.direction[i] = sum[i+1][0]*.2126f + sum[i+1][1]*.7152f + sum[i+1][2]*.0722f;
	VectorNormalize(g.direction);
	if (ent.e.ghoul2) ++g.characters; else ++g.models;
	return true;
}
} // namespace SceneGrid

bool R_SceneGridSample(EntityBlock &block, const trRefEntity_t &ent, const trRefdef_t &scene)
{
	auto &g = SceneGrid::current;
	if (g.nodes.empty() || !tr.world || scene.rdflags & RDF_NOWORLDMODEL || scene.doLAGoggles ||
		r_fullbright->integer || r_entityLightGridDebug->integer || ent.e.reType != RT_MODEL ||
		ent.e.renderfx & (RF_DEPTHHACK | RF_VOLUMETRIC | RF_NODEPTH)) return false;
	const auto *model = R_GetModelByHandle(ent.e.hModel);
	if (!model) return false;
	if (model->type == MOD_BRUSH) { ++g.brushes; return false; }
	if (model->type != MOD_MESH && !ent.e.ghoul2) return false;
	const auto start = std::chrono::steady_clock::now();
	++g.queries;
	bool ok = SceneGrid::sample(block, ent);
	g.us += std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now()-start).count();
	return ok;
}
