// Included by tr_lightscene.cpp. Publication and replacement are on the same
// frame boundary as the scene. The draw consumes only a copy in EntityBlock.
#include <array>
#include <map>
#include <memory>
#include <yyjson.h>
#include "tr_bakedlighting.h"
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

extern cvar_t *r_lightSceneGridRecovery, *r_lightSceneGridRayCache, *r_lightSceneGridSearchCache, *r_lightSceneGridRecoveryAudit, *r_lightSceneGridVisibilityFirst;

extern cvar_t *r_lightSceneGridEmptyStyles;
extern cvar_t *r_lightSceneGridLiveStyles;

namespace SceneGrid {
#include "tr_lightscene_style.inc"
#include "tr_lightscene_refine.inc"
struct Node {
	uint32_t index;
	float sh[9][3];
};
static_assert(sizeof(Node) == 112, "grid v1 stride");

struct Placement {
	vec3_t delta;
	uint32_t reason;
};
static_assert(sizeof(Placement) == 16, "grid.pos stride");

struct Decision {
	int frame = -1;
	int model = 0;
	vec3_t origin{};
	bool active = false;
};

struct Stats {
	unsigned rejected = 0, insufficient = 0, styleDark = 0;
	float legacy = 0, reconstructed = 0, ratio = -1, confidence = 0, support = 0;
	bool accepted = false;
	vec3_t receiver{};
	unsigned refined = 0;
	unsigned queries = 0, models = 0, characters = 0, brushes = 0, styles = 0, blocked = 0;
	double us = 0;
	vec3_t dc{}, direction{};
};
#include "tr_lightscene_object_split.inc"
#include "tr_lightscene_rect.inc"
#include "tr_lightscene_occlusion.inc"
#include "tr_lightscene_receiver.inc"

#include "tr_lightscene_lower_boundary.inc"

#include "tr_lightscene_fxgrid.inc"

#ifdef REND2_SP
#include "tr_lightscene_livefx.inc"
#endif

struct Grid : Stats {
#ifdef REND2_SP
	LiveFxGrid liveFx;
#endif
	StationaryFxGrid fx;
	LowerBoundary lowerBoundary;
	Layer layer;
	bool supportField = false;
	RectGrid::Data rectangle;
	std::vector<ReceiverRect::Lamp> receiverLights;
	GridOcclusion::Mesh occluders;
	GridOcclusion::Mesh receiverSky;
	ReceiverRect::Cache receiverCache;
	std::vector<ReceiverRect::Reconstruction> reconstructions;
	ReceiverRect::Transport transport;
	std::vector<ObjectResidual> split;
	SparseObjectPair pair;
	int source = -1;
	LightScene::View view;
	std::vector<Node> nodes;
	std::vector<int> lookup;
	std::vector<Placement> positions;
	std::unordered_map<uintptr_t, Decision> history;
	std::string reason;
};
Grid current;

#ifdef REND2_SP
#include "tr_lightscene_fxgrid_build.inc"
#include "tr_lightscene_livefx_update.inc"
#endif

// Delayed CPU capture. Do not format strings or grow containers while sampling.
struct Timing { int frame; float us; int refined; const void *actor; int mode, retries, accepted; float receiverUs; };
static Timing timings[16384];
static unsigned captured;
static int profileChange;
static unsigned retries;

static bool visibilityFirst()
{
	if (!r_lightSceneGridVisibilityFirst->integer || current.occluders.boxes.empty()) return false;
	if (r_lightSceneGridRecoveryAudit->integer == 3 && r_lightSceneGridProfile->integer == 2) {
		const int phase = tr.frameCount & 3;
		return phase == 1 || phase == 2;
	}
	return true;
}

static bool searchCache()
{
	if (!r_lightSceneGridSearchCache->integer || !visibilityFirst()) return false;
	if (r_lightSceneGridRecoveryAudit->integer == 4 && r_lightSceneGridProfile->integer == 2) {
		const int phase = tr.frameCount & 3;
		return phase == 1 || phase == 2;
	}
	return true;
}

static bool rayCache()
{
	if (!r_lightSceneGridRayCache->integer || !searchCache()) return false;
	if (r_lightSceneGridRecoveryAudit->integer == 5 && r_lightSceneGridProfile->integer == 2) {
		const int phase = tr.frameCount & 3;
		return phase == 1 || phase == 2;
	}
	return true;
}

struct Work { uint64_t cycles; unsigned collisions, misses; int mode; };
static Work work[ARRAY_LEN(timings)];
static unsigned collisions;
static uint64_t threadCycles()
{
#ifdef _WIN32
	ULONG64 value;
	if (QueryThreadCycleTime(GetCurrentThread(), &value)) return value;
#endif
	return 0;
}

static bool recoveryEnabled()
{
	if (!r_lightSceneGridRecovery->integer || current.occluders.boxes.empty()) return false;
	if (r_lightSceneGridRecoveryAudit->integer == 2 && r_lightSceneGridProfile->integer == 2) {
		const int phase = tr.frameCount & 3;
		return phase == 1 || phase == 2;
	}
	return true;
}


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

Grid load(const LightScene::Snapshot &s, const world_t &w, bool pilots)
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
	const std::string header(json.begin(), json.end());
	const bool relocated = header.find(R"({"version":2,)") == 0;
	const std::string stripGenerator = std::string("offline-rect-strip-v1-") + stripRule;
	const bool strips = relocated && header.find(stripGenerator) != std::string::npos;
	const std::string generator = strips ? stripGenerator : "rbsp-fibonacci32-area4-disk4-dome32bounce16-lambert1";
	std::string expected = std::string(relocated ? R"({"version":2,)" : R"({"version":1,)") +
		R"("generator":")" + generator + R"(",)" +
		R"("basis":"real-orthonormal:+1,x,y,z,xy,yz,3zz-1,xz,xx-yy","units":"linearRec709 E/pi nit","scale":1,"axes":"JA_world Z up","origin":)" +
		triple(w.lightGridOrigin) + ",\"step\":" + triple(w.lightGridSize) +
		",\"dimensions\":" + triple(w.lightGridBounds) +
		R"(,"layout":"LE u32 x-fast index + 9 RGB f32; absent invalid; closed bounds","array":"grid.bin","materials":"grid.rho","bspSha256":")" +
		s.world.bspSha256 + "\",\"sceneSha256\":\"" + s.sha256 +
		"\",\"materialSha256\":\"" + digest(material) + "\",\"arraySha256\":\"" + digest(data) +
		"\",\"cookiesSha256\":\"" + LightScene::Hash(cookies.data(), cookies.size()) + "\"}";
	Grid result;
	if (r_lightSceneGridReceiver->integer) {
		memcpy(result.transport.rho,material.data(),sizeof(result.transport.rho));
		for (auto &rgb:result.transport.rho) for (auto &v:rgb) {
			v = LittleFloat(v);
			if (!(v>=0 && v<=1)) throw std::runtime_error("invalid grid reflectance");
		}
	}
	if (relocated)
	{
		const int size = int(data.size()/sizeof(Node)*sizeof(Placement));
		auto bytes = readFile(root + "grid.pos", size, false, size);
		expected.pop_back();
		expected += R"(,"placement":"grid.pos","policy":"connected-v1","placementSha256":")" + digest(bytes) + "\"}";
		result.positions.resize(size/sizeof(Placement));
		memcpy(result.positions.data(), bytes.data(), size);
		for (auto &p : result.positions)
		{
			p.reason = LittleLong(p.reason);
			for (auto &x : p.delta) x = LittleFloat(x);
			float len = VectorLength(p.delta);
			if (!std::isfinite(len) || p.reason > 2 ||
				(!p.reason ? len != 0 : (fabs(len-1) > .0001f && fabs(len-.5f) > .0001f)))
				throw std::runtime_error("invalid grid placement");
		}
	}
	if (header != expected)
		throw std::runtime_error("grid.json format, layout, generator or dependency hash mismatch");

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
	if (relocated && r_lightSceneGridRefine->integer)
	{
		const auto base = digest(json);
		const auto readLayer = [&](const std::string &directory) {
			return loadLayer(directory, base, s, w, result.lookup, result.nodes.size(),
				r_lightSceneGridSunEdge->integer != 0, r_lightSceneGridSunArea->integer != 0,
				r_lightSceneGridSparseLevels->integer != 0, r_lightSceneGridDetail->integer != 0,
				r_lightSceneGridHalf->integer != 0, strips);
		};
		const bool support = pilots && r_lightSceneGridSupportField->integer;
#ifdef REND2_SP
		const bool field = pilots && r_lightSceneGridField->integer;
#else
		const bool field = false;
#endif
		if (support && field)
			ri.Printf(PRINT_WARNING,"GridSupportField and GridField both enabled, using main set\n");
		if (support != field) {
			result.layer = readLayer(root+(support ? "support/" : "field/"));
			checkLayer(!result.layer.nodes.empty(), "missing pilot SH1");
			result.supportField = support;
			result.layer.field = field;
		}
		else {
			try { result.layer = readLayer(root); }
			catch (const std::exception &e) { result.layer.status = e.what(); }
		}
	}
	return result;
}

static std::string pilotPath(const Grid &g)
{
	return g.supportField ? "support/" : g.layer.field ? "field/" : "";
}

// Optional, independently validated sidecar. Never reject the base grid.
void loadSplit(Grid &g, const LightScene::View &view, bool adaptive)
{
	const auto root = "maps/" + view->world.map + "/lighting/";
	const size_t header = adaptive ? AdaptiveSplitHeader : 136;
	const size_t size = header + sizeof(SplitRecord)*(g.nodes.size()+(adaptive ? g.layer.nodes.size() : 0));
	const bool campaign = adaptive && r_lightSceneObjectDirectCampaign->integer;
	checkLayer(size <= (campaign ? CampaignSplitBudget : ObjectSplitBudget), "object split exceeds budget");
	auto raw = readFile(root+pilotPath(g)+(adaptive ? "grid.od2" : "grid.od1"), int(size), true);
	if (raw.empty()) {
		if (adaptive) ri.Printf(PRINT_ALL, "ObjectDirect fallback: missing OD02\n");
		return;
	}
	const auto base = digest(readFile(root+"grid.json", 4096));
	int index;
	std::vector<ObjectResidual> residuals;
	if (adaptive)
		residuals = parseAdaptiveSplit(raw, base, g.layer, *view, g.nodes, index, campaign);
	else {
		if (raw.size() != size || memcmp(raw.data(), "OD01", 4) ||
			std::string(raw.data()+4, 64) != base ||
			std::string(raw.data()+68, 64) != LightScene::Hash(raw.data()+132, size-132)) return;
		int32_t value;
		memcpy(&value, raw.data()+132, sizeof(value));
		index = LittleLong(value);
		if (!splitSource(*view, index)) return;
		residuals = splitRecords(raw, header, g.nodes, {});
	}
	g.split.swap(residuals);
	g.source = index;
	g.view = view;
	ri.Printf(PRINT_ALL, "ObjectDirect split loaded: source %d, %d nodes, %s, %u bytes\n",
		index, int(g.split.size()), adaptive ? "OD02" : "OD01", unsigned(g.split.size()*sizeof(ObjectResidual)));
}

static void publishSet(const LightScene::View &view, bool pilots)
{
	R_ClearFogL2(false);
	captured = 0;
	current = {};
	if (!view || !tr.world) { current.reason = "scene unavailable"; return; }
	if (!tr.linearLight || !r_hdr->integer) { current.reason = "requires linear HDR"; return; }
	if (r_skyDiffuse->integer || (R_LightSceneSkyRequested() && R_LightSceneSkyActive()) ||
		(R_LocalSceneRequested() && R_LocalSceneUnbaked()) ||
		(r_ltcAreaLights->integer && !R_LocalSceneRequested()))
	{ current.reason = "conflicting sky/local diffuse"; return; }
	if (r_lightReconUse->integer || r_characterLighting->integer || r_emitterLightProbes->integer)
	{ current.reason = "conflicting recon, independent character or live emitter probes"; return; }
	try { current = load(*view, *tr.world, pilots); }
	catch (const std::exception &e) { if (pilots) throw; current.reason = std::string("grid: ")+e.what(); return; }
	const bool pilot = !pilotPath(current).empty();
	bool needOcclusion = !current.layer.nodes.empty();
#ifdef REND2_SP
	needOcclusion |= r_lightSceneFxGrid->integer || r_lightSceneLiveFxGrid->integer;
#endif
	if (r_lightSceneGridOcclusion->integer && needOcclusion) {
		try {
			auto raw = readFile("maps/"+view->world.map+"/lighting/grid.oc1",32*1024*1024,true);
			std::vector<char> flags;
			if (r_lightSceneGridReceiver->integer)
				flags = readFile("maps/"+view->world.map+"/lighting/grid.sky",1<<20,true);
			current.occluders = GridOcclusion::parse(raw,view->world.bspSha256,flags);
			if (r_lightSceneGridReceiver->integer) {
				if (!flags.empty()) {
					current.receiverSky = ReceiverRect::skyMesh(raw,flags);
					ri.Printf(PRINT_ALL,"GridReceiver sky=%d\n",int(current.receiverSky.triangles.size()));
				}
			}
			ri.Printf(PRINT_ALL,"GridOcclusion ready triangles=%d boxes=%d\n",
				int(current.occluders.triangles.size()),int(current.occluders.boxes.size()));
		}
		catch (const std::exception &e) { if (pilot) throw; ri.Printf(PRINT_WARNING,"GridOcclusion fallback: %s\n",e.what()); }
	}
	if (r_lightSceneGridReceiver->integer && !current.occluders.boxes.empty()) {
		current.receiverLights = ReceiverRect::prepare(*view);
		if (!current.receiverLights.empty()) {
			current.receiverCache.resize(16384);
			current.reconstructions.resize(256);
		}
		if (!current.occluders.surface.empty()) {
			current.transport.records.resize(1024);
			for (const auto &a:current.receiverLights)
				if (a.bounce && std::min(a.w,a.h)>=128) current.transport.broad.push_back(a);
		}
		ri.Printf(PRINT_ALL,"GridReceiver ready lamps=%d\n",int(current.receiverLights.size()));
	}
	if (current.receiverLights.empty() && r_lightSceneGridRect->integer && current.layer.scale > 1) {
		try {
			const auto root = "maps/"+view->world.map+"/lighting/";
			auto raw = readFile(root+pilotPath(current)+"grid.rx1",16*1024*1024,true);
			current.rectangle = RectGrid::parse(raw,*view,digest(readFile(root+"grid.json",4096)),
				current.layer,current.nodes.size()+current.layer.nodes.size());
			ri.Printf(PRINT_ALL,"GridRect ready source=%d nodes=%d triangles=%d\n",current.rectangle.source,
				int(current.rectangle.nodes.size()),int(current.rectangle.triangles.size()));
		}
		catch (const std::exception &e) { if (pilot) throw; ri.Printf(PRINT_WARNING,"GridRect fallback: %s\n",e.what()); }
	}

#ifdef REND2_SP
	lowerBoundaryEnabled = ri.Cvar_Get("r_lightSceneGridLowerBoundary", "0", 0);
#else
	lowerBoundaryEnabled = ri.Cvar_Get("r_lightSceneGridLowerBoundary", "0", 0, "Use baked lower boundary cells");
#endif
	const bool boundaryEligible = lowerBoundaryEnabled->integer && !current.layer.nodes.empty() &&
		!current.occluders.boxes.empty() && current.rectangle.source < 0;
	const auto loadBoundary = [&] {
		if (!boundaryEligible) return;
		try {
			const auto root = "maps/"+view->world.map+"/lighting/";
			current.lowerBoundary = loadLowerBoundary(root,*tr.world,!current.split.empty(),pilotPath(current));
			checkLayer(!pilot || !current.lowerBoundary.cells.empty(), "missing pilot LB01");
			if (!current.lowerBoundary.cells.empty())
				ri.Printf(PRINT_ALL,"GridLowerBoundary ready cells=%u nodes=%u\n",
					unsigned(current.lowerBoundary.cells.size()),unsigned(current.lowerBoundary.nodes.size()));
		}
		catch (const std::exception &e) { if (pilot) throw; ri.Printf(PRINT_WARNING,"GridLowerBoundary fallback: %s\n",e.what()); }
	};
	if (!r_lightSceneObjectDirect->integer) { loadBoundary(); return; }
	const bool adaptive = !current.layer.nodes.empty();
	if (adaptive && !r_lightSceneObjectDirectAdaptive->integer)
	{
		ri.Printf(PRINT_ALL, "ObjectDirect fallback: adaptive SH has no split residuals\n");
		return;
	}
	if (adaptive && !current.layer.field && r_lightSceneObjectSpotPair->integer && glRefConfig.maxUniformBufferBindings > 16) {
		const auto root = "maps/" + view->world.map + "/lighting/";
		try {
			const auto raw = readFile(root+pilotPath(current)+"grid.od3", int(SparseObjectBudget), true);
			if (!raw.empty()) {
				// LB01 has a residual for OD02 only. Select one decomposition map-wide.
				if (boundaryEligible && lowerBoundaryEnabled->integer == 2) {
					try {
						auto boundary = loadLowerBoundary(root,*tr.world,true,pilotPath(current));
						if (!boundary.cells.empty()) {
							loadSplit(current,view,true);
							if (!current.split.empty()) {
								current.lowerBoundary = std::move(boundary);
								ri.Printf(PRINT_ALL,"GridLowerBoundary ready cells=%u nodes=%u; using OD02 map-wide in preference to OD03\n",
									unsigned(current.lowerBoundary.cells.size()),unsigned(current.lowerBoundary.nodes.size()));
								return;
							}
						}
					}
					catch (const std::exception &e) {
						ri.Printf(PRINT_WARNING,"GridLowerBoundary preference unavailable: %s\n",e.what());
					}
				}
				current.pair = parseSparseObjectPair(raw, digest(readFile(root+"grid.json", 4096)),
					current.layer, *view, current.nodes.size());
				current.view = view;
				const auto &a = current.pair[0], &b = current.pair[1];
				ri.Printf(PRINT_ALL, "ObjectSpotPair loaded: sources %d %d, nodes %u %u, %u resident bytes, %u file bytes\n",
					a.source, b.source, unsigned(a.nodes.size()), unsigned(b.nodes.size()),
					unsigned((a.nodes.capacity()+b.nodes.capacity())*sizeof(SparseObjectNode)), unsigned(raw.size()));
				return;
			}
			checkLayer(!pilot, "missing pilot OD03");
			ri.Printf(PRINT_ALL, "ObjectSpotPair fallback: missing OD03\n");
		}
		catch (const std::exception &e) { if (pilot) throw; ri.Printf(PRINT_WARNING, "ObjectSpotPair fallback: %s\n", e.what()); }
	}
	try { loadSplit(current, view, adaptive); checkLayer(!pilot || !current.split.empty(), "missing pilot OD02"); }
	catch (const std::exception &e) { if (pilot) throw; ri.Printf(PRINT_WARNING, "ObjectDirect fallback: %s\n", e.what()); }
	loadBoundary();
}

void publish(const LightScene::View &view)
{
	try {
		publishSet(view,true);
		if (current.layer.field)
			ri.Printf(PRINT_ALL,"GridField loaded, sparse spot pair disabled\n");
		if (current.supportField)
			ri.Printf(PRINT_ALL,"GridSupportField loaded\n");
	}
	catch (const std::exception &e) {
		ri.Printf(PRINT_WARNING,"Grid pilot rejected (%s), reloading main set\n",e.what());
		// the retry can fail too (out of memory): legacy grid, not a crash
		try { publishSet(view,false); }
		catch (const std::exception &again) { current = {}; current.reason = again.what(); }
	}
}

void report()
{
	if (r_lightSceneGridProfile->integer) {
		for (unsigned i = 0; i < captured; ++i) {
			if (r_lightSceneGridRecoveryAudit->integer >= 5 && r_lightSceneGridProfile->integer == 2)
				ri.Printf(PRINT_ALL, "GridWork %d %p %u %u %.0f\n", timings[i].frame, timings[i].actor,
					work[i].collisions, work[i].misses, double(work[i].cycles));
			if (r_lightSceneGridRecoveryAudit->integer && r_lightSceneGridProfile->integer==2)
				ri.Printf(PRINT_ALL, "GridSearch %d %p %d %d %d\n", timings[i].frame, timings[i].actor,
					r_lightSceneGridRecoveryAudit->integer >= 5 ? work[i].mode : timings[i].mode,
					timings[i].retries, timings[i].accepted);
			if (r_lightSceneGridProfile->integer==2)
				ri.Printf(PRINT_ALL, "GridActor %d %.3f %d %p\n", timings[i].frame, timings[i].us,
					timings[i].refined, timings[i].actor);
			else
				ri.Printf(PRINT_ALL, "GridCpu %d %.3f %d receiver=%.3f\n", timings[i].frame, timings[i].us, timings[i].refined,timings[i].receiverUs);
		}
		captured = 0;
	}
#ifdef REND2_SP
	reportLiveFx(current.liveFx);
#endif
	const auto &g = current;
	if (r_lightSceneGridRefine->integer)
		ri.Printf(PRINT_ALL, "GridRefine %s nodes=%u bytes=%u area=%d\n",
			g.layer.status.empty() ? "requires-v2" : g.layer.status.c_str(),
			unsigned(g.layer.nodes.size()), unsigned(g.layer.bytes()), int(g.layer.sun.area));
	ri.Printf(PRINT_ALL, "LightScene grid world=legacy object.static(local+dome+disk/direct+indirect)=%s "
		"reason=%s valid=%u bytes=%u characters=%u models=%u brushFallback=%u styles=%u blocked=%u "
		"queries=%u meanUs=%.2f DC=(%g %g %g) dir=(%g %g %g)\n",
		g.nodes.empty() ? "legacy" : "L2-or-legacy",
		r_lightSceneGrid->integer == 2 ? "reserved" : g.reason.empty() ? "experimental" : g.reason.c_str(),
		unsigned(g.nodes.size()), unsigned(g.positions.size()*sizeof(Placement)+g.nodes.size()*sizeof(Node)+g.lookup.size()*sizeof(int)),
		g.characters, g.models, g.brushes, g.styles, g.blocked, g.queries, g.us / std::max(1u, g.queries),
		g.dc[0], g.dc[1], g.dc[2], g.direction[0], g.direction[1], g.direction[2]);
	if (r_lightSceneGridGuard->integer)
		ri.Printf(PRINT_ALL, "Grid guard last evaluated=(%g %g %g) legacy=%g L2=%g ratio=%g support=%g minSupport=0.25 confidence=%g weight=%d rejected=%u insufficient=%u fallback=%u\n",
			g.receiver[0], g.receiver[1], g.receiver[2], g.legacy, g.reconstructed, g.ratio, g.support,
			g.confidence, int(g.accepted), g.rejected, g.insufficient, g.queries-g.characters-g.models);
}

static float guardConfidence(float ratio)
{
	if (!(ratio > 0) || !std::isfinite(ratio)) return 0;
	const float t = Com_Clamp(0.f, 1.f, 2.f - fabsf(log2f(ratio)));
	return t*t*(3-2*t);
}

bool guard(Grid &g, const trRefEntity_t &ent, uintptr_t key, const float *origin,
	float legacy, float energy, float support)
{
	VectorCopy(origin, g.receiver);
	g.support = support;
	g.legacy = legacy;
	g.reconstructed = energy;
	g.ratio = legacy >= .001f ? energy/legacy : -1.f;
	g.confidence = guardConfidence(g.ratio);
	// A partial replacement cannot reproduce multipoint lighting and diffuse IBL.
	// Keep the previous whole-receiver choice in the transition band.
	if (g.history.size() >= 2*MAX_REFENTITIES)
	{
		for (auto it = g.history.begin(); it != g.history.end(); )
			if (it->second.frame < tr.frameCount-1) it = g.history.erase(it);
			else ++it;
	}
	auto &d = g.history[key];
	bool retain = d.active && d.frame >= tr.frameCount-1 && d.model == ent.e.hModel &&
		DistanceSquared(d.origin, origin) < 128*128;
	d.frame = tr.frameCount;
	d.model = ent.e.hModel;
	VectorCopy(origin, d.origin);
	d.active = g.confidence >= (retain ? .25f : .75f);
	g.accepted = d.active;
	if (!d.active) ++g.rejected;
	return d.active;
}

static trace_t visibility(const float *origin, const float *end, bool first = false, bool cache = false)
{
	trace_t trace{};
	// Base diagnostics still need startsolid and the entity number.
	bool *world = nullptr;
	if (first && (current.occluders.blocked(origin,end,cache ? &world : nullptr,cache && rayCache()) || (world && *world))) {
		trace.fraction = 0;
		return trace;
	}
	++collisions;
#ifdef REND2_SP
	ri.SV_Trace(&trace, origin, vec3_origin, vec3_origin, end, ENTITYNUM_NONE, CONTENTS_SOLID, G2_NOCOLLIDE, 0);
	// SV_Trace labels a truncated BSP trace WORLD. A closer dynamic hit
	// replaces that entity number and must never be cached.
	if (world && trace.entityNum == ENTITYNUM_WORLD && trace.fraction < 1) *world = true;
#else
	ri.CM_BoxTrace(&trace, origin, end, vec3_origin, vec3_origin, 0, CONTENTS_SOLID, 0);
	if (world && trace.fraction < 1) *world = true;
#endif
	if (!trace.startsolid && !trace.allsolid && trace.fraction==1 &&
		!first && !current.occluders.boxes.empty() && current.occluders.blocked(origin,end))
		trace.fraction = 0;
	return trace;
}

static bool fogClearAtBuild(const float *start, const float *end, const float *mins = vec3_origin,
	const float *maxs = vec3_origin)
{
	trace_t trace{};
#ifdef REND2_SP
	ri.SV_Trace(&trace, start, mins, maxs, end, ENTITYNUM_NONE, CONTENTS_SOLID, G2_NOCOLLIDE, 0);
#else
	ri.CM_BoxTrace(&trace, start, end, mins, maxs, 0, CONTENTS_SOLID, 0);
#endif
	return !trace.startsolid && !trace.allsolid && trace.fraction == 1;
}

static bool fogProbeVisible(const float *origin, const float *end)
{
	return fogClearAtBuild(origin, end) && !current.occluders.traverse(origin, end);
}

#include "tr_lightscene_refine_sample.inc"
#include "tr_lightscene_fog_l2.inc"
#include "tr_lightscene_lower_sample.inc"

static bool authoritativePolicy()
{
#ifdef REND2_SP
	return r_lightSceneGridAuthoritative->integer != 0;
#else
	return false;
#endif
}

struct SampleTrace {
	const char *status = "accepted";
	float base = 0, refined = 0, support = 0;
	float step = -1, minSupport = .25f;
	float dc = -1, legacy = -1, legacyWeight = 0;
	bool recovery = false, boundary = false, liveStyle = false;
};

// Use the original BSP trilinear weights for animated channels only.
// The base SH can come from an entirely different (refined) stencil.
template<class Record>
static void addStyle(const Record &node, float weight, float (&layer)[9][3])
{
	const int lat = node.latLong[1]*(FUNCTABLE_SIZE/256);
	const int lng = node.latLong[0]*(FUNCTABLE_SIZE/256);
	const float x = tr.sinTable[(lat+FUNCTABLE_SIZE/4)&FUNCTABLE_MASK]*tr.sinTable[lng];
	const float y = tr.sinTable[lat]*tr.sinTable[lng];
	const float z = tr.sinTable[(lng+FUNCTABLE_SIZE/4)&FUNCTABLE_MASK];
	// Positive Cartesian basis times the clamped-cosine band integrals.
	const float lobe[] = {.88622693f, 1.0233267f*x, 1.0233267f*y, 1.0233267f*z,
		.85808553f*x*y, .85808553f*y*z, .24770796f*(3*z*z-1),
		.85808553f*x*z, .42904276f*(x*x-y*y)};
	const auto decode = [](float v) {
		return v <= .04045f ? v/12.92f : powf((v+.055f)/1.055f, 2.4f);
	};
	for (unsigned slot=0; slot<sizeof(node.styles); ++slot) {
		const unsigned style = node.styles[slot];
		if (style == LS_LSNONE) break;
		if (!style || style >= MAX_LIGHT_STYLES) continue;
		for (int c=0; c<3; ++c) {
			const float mod = styleColors[style][c]/(255.f*255.f);
			layer[0][c] += weight*3.5449077f*decode(node.ambientLight[slot][c]*mod);
			const float direct = weight*decode(node.directLight[slot][c]*mod);
			for (int k=0; k<9; ++k) layer[k][c] += direct*lobe[k];
		}
	}
}

bool sample(EntityBlock &block, const trRefEntity_t &ent, uintptr_t key, bool split,
	SparseObjectSample *pair, SampleTrace &result, bool includeLiveFx = false, float *receiverUs = nullptr)
{
	auto &g = current;
	const world_t &w = *tr.world;
	const float *origin = ent.e.renderfx & RF_LIGHTING_ORIGIN ? ent.e.lightingOrigin : ent.e.origin;
	const vec3_t y709 = {.2126f, .7152f, .0722f};
	const bool log = r_lightSceneGridTrace->integer && (ent.e.ghoul2 || key == ~uintptr_t(0));
	if (log) ri.Printf(PRINT_ALL, "GridStart %d %p %d %.9g %.9g %.9g\n", tr.frameCount, ent.e.ghoul2,
		ent.e.hModel, origin[0], origin[1], origin[2]);
	const bool authoritative = authoritativePolicy();
	const bool guardRequested = r_lightSceneGridGuard->integer != 0;
	const bool guarded = guardRequested && !authoritative;
	const bool audit = (R_SceneGridAuditEnabled() || (authoritative && guardRequested)) &&
		(log || key == ~uintptr_t(0));
	result.minSupport = guarded || authoritative || !g.positions.empty() ? .25f : .05f;
	const auto stop = [&](const char *reason) {
		result.status = reason;
		return false;
	};
	vec3_t face, exterior[9]{}, exteriorResidual[9]{};
	float exteriorSupport = 0;
	float blend = 0;
	const bool below = origin[2]<w.lightGridOrigin[2];
	const float *lattice = origin;
	if (below && lowerBoundaryEnabled && lowerBoundaryEnabled->integer && !g.lowerBoundary.cells.empty()) {
		VectorCopy(origin,face);
		face[2] = w.lightGridOrigin[2];
		if (!sampleLowerBoundary(g.lowerBoundary,w,origin,face,exterior,split ? exteriorResidual : nullptr,
			exteriorSupport)) return stop("lower-boundary-unavailable");
		result.boundary = true;
		lattice = face;
		blend = ramp((face[2]-origin[2])/LowerBoundary::Step);
	}
	int cell[3];
	vec3_t fraction;
	for (int i = 0; i < 3; ++i)
	{
		float x = (lattice[i]-w.lightGridOrigin[i])*w.lightGridInverseSize[i];
		if (!std::isfinite(x)) return stop("nonfinite-origin");
		if (x < 0 || x > w.lightGridBounds[i]-1) return stop("outside-grid");
		cell[i] = std::min(int(x), w.lightGridBounds[i]-2);
		fraction[i] = x-cell[i];
	}
	const bool probes = w.entityGridL1 && w.entityGridAmbient && R_EntityLightProbesWanted() && !R_CompareOff(RC_ENTITYLIGHTGRID);
#ifdef REND2_SP
	const bool useLiveFx = includeLiveFx && !g.liveFx.nodes.empty();
	FxGridBlend fxSum(useLiveFx ? &g.liveFx.nodes : nullptr);
	const bool sampleFx = lattice == origin && (useLiveFx || !g.fx.values.empty()) && R_FillLightsActive();
#else
	FxGridBlend fxSum;
	constexpr bool sampleFx = false;
#endif
	float residual[9][3]{}, sum[9][3]{}, total = 0, legacy = 0, valid = 0;
	ReceiverRect::Stencil stencil;
	const bool reconstruct = !g.receiverLights.empty();
	bool emptyStyles = false;
	float animated[9][3]{};
	bool hasAnimated = false;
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
		const auto &legacyNode = w.lightGridData[w.lightGridArray[index]];
		const auto &style = legacyNode.styles;
		if (style[0] == LS_LSNONE) continue;
		if (style[0] || style[1] != LS_LSNONE || style[2] != LS_LSNONE || style[3] != LS_LSNONE)
		{
			const auto channels = classifyStyleChannels(legacyNode);
			if (channels == StyleChannels::Live && r_lightSceneGridLiveStyles->integer)
			{
				hasAnimated = true;
				addStyle(legacyNode, weight, animated);
			}
			else if (channels != StyleChannels::Empty || (!authoritative && !r_lightSceneGridEmptyStyles->integer))
			{
				++g.styles;
				result.liveStyle = channels == StyleChannels::Live;
				if (log) ri.Printf(PRINT_ALL, "GridStyle %d %d %.9g %u %u %u %u\n", mask, index, weight,
					style[0], style[1], style[2], style[3]);
				return stop(channels == StyleChannels::Live ? "live-style" :
					channels == StyleChannels::Invalid ? "invalid-style" : "empty-style-disabled");
			}
			else emptyStyles = true;
		}
		if ((guarded || audit) && probes && w.entityGridEnergy)
		{
			legacy += weight*w.entityGridEnergy[index];
			valid += weight;
		}
		if (blend==1 || g.lookup[index] < 0) {
			if (log && blend < 1)
				ri.Printf(PRINT_ALL, "GridMissing %d %d %.9g emptyStyle=%d\n", mask, index, weight,
					int(style[0] || style[1] != LS_LSNONE));
			continue;
		}
		if (!g.positions.empty())
			VectorAdd(end, g.positions[g.lookup[index]].delta, end);
		const bool fast = rayCache();
		auto trace = visibility(origin, end, fast, fast);
		if (fast && log) {
			// A diagnostic needs the full collision result, even on a hit.
			const auto full = visibility(origin, end);
			if (bool(trace.startsolid || trace.allsolid || trace.fraction < 1) !=
				bool(full.startsolid || full.allsolid || full.fraction < 1))
				ri.Printf(PRINT_ALL,"GridBaseMismatch %d\n",mask);
			trace = full;
		}
		if (log)
		{
			const double dcScale = .282094792 * (r_pbrPhysical->integer ? R_PBRPhysicalToScene() : .0001f);
			ri.Printf(PRINT_ALL, "GridRay %d %g %g %g %.9g %.9g %d %d %d %.9g\n", mask,
				end[0], end[1], end[2], weight, trace.fraction, trace.startsolid, trace.allsolid,
				trace.entityNum, dcScale * DotProduct(g.nodes[g.lookup[index]].sh[0], y709));
		}
		if (trace.startsolid || trace.allsolid || trace.fraction < 1)
		{ ++g.blocked; continue; }
		const auto &node = g.nodes[g.lookup[index]];
		for (int k = 0; k < 9; ++k)
			for (int c = 0; c < 3; ++c) sum[k][c] += weight*node.sh[k][c];
		if (split)
			for (int k = 0; k < 9; ++k)
				for (int c = 0; c < 3; ++c)
					residual[k][c] += weight*g.split[g.lookup[index]].sh[k][c];
		if (sampleFx) fxSum.add(g.fx, g.lookup[index], weight);
		if (pair) pair->add(g.lookup[index], weight, pair->direct);
		if (reconstruct) stencil.add(end,weight);
		total += weight;
		result.base = total;
	}
	result.step = total >= result.minSupport ? 0 : -1;
	if (blend<1 && !g.layer.nodes.empty()) result.step = refine(g, w, origin, sum, total, log, split ? residual : nullptr,
		g.source < 0, pair, recoveryEnabled(), visibilityFirst(), lattice, &result.recovery,
		sampleFx ? &fxSum : nullptr, false, reconstruct ? &stencil : nullptr);
	result.refined = result.support = total;
	if (audit) {
		result.legacyWeight = valid;
		result.legacy = valid > 0 ? legacy/valid : R_StaticGridEnergy(ent);
	}
	if (reconstruct && total>=.25f) {
		const auto start = receiverUs ? std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point{};
		const double before = .282094792 * DotProduct(sum[0],y709)/total;
		ReceiverRect::Height height;
		if (ent.e.ghoul2 && !pair)
			height.dz = block.gridParams[1]>0 ? .38/block.gridParams[1] :
				.76*Com_Clamp(16.f,48.f,ent.e.radius);
		auto reconstructLight = [&]() {
			const int active = ReceiverRect::apply(g.receiverLights,g.occluders,stencil,origin,total,sum,
				split ? residual : nullptr,g.source,&height,&g.receiverCache);
			// OD02 isolates the disk. Mixed corners can import direct sun
			// through a roof even after the local rectangle is exact.
			const auto &sun = g.layer.sun;
			if (active && split && g.source<0 && !g.receiverSky.boxes.empty() && !sun.masks.empty()) {
				const float disk = DotProduct(sum[0],y709)-DotProduct(residual[0],y709);
				float full = 0;
				for (const auto &r:sun.rays) full += total*DotProduct((r+3),y709);
				if (disk>full*.001f && disk<full*.999f) {
					memcpy(sum,residual,sizeof(sum));
					for (const auto &r:sun.rays)
						if (ReceiverRect::seesSky(g.occluders,g.receiverSky,{origin[0],origin[1],origin[2]},{r[0],r[1],r[2]}))
							for (int j=0;j<9;++j) VectorMA(sum[j],total,(r+3+3*j),sum[j]);
				}
				// Weak, sunlit stencils can extrapolate bounced light from an
				// entirely different surface. Fade out as support recovers.
				if (total<.55f && full>0 && disk>0 && !g.transport.records.empty()) {
					const double t = std::min(1.,(.55-total)/.15)*std::min(1.f,2*disk/full);
					const double blend = t*t*(3-2*t);
					auto delta = g.transport.sample({origin[0],origin[1],origin[2]},g.occluders,sun,*g.view);
					for (auto &rgb:delta) for (auto &v:rgb) v *= total;
					for (int i=0;i<stencil.count;++i) {
						const auto &node = stencil.entries[i];
						const auto &b = g.transport.sample(node.end,g.occluders,sun,*g.view);
						for (int j=0;j<9;++j) for (int k=0;k<3;++k) delta[j][k] -= node.weight*b[j][k];
					}
					for (int j=0;j<9;++j) for (int k=0;k<3;++k) {
						const float correction = float(blend*delta[j][k]);
						sum[j][k] += correction;
						residual[j][k] += correction;
					}
				}
			}
			return active;
		};
		int active = 0;
		if (ReceiverRect::mayContribute(g.receiverLights,origin)) {
			auto &cached = g.reconstructions[ReceiverRect::receiverHash(origin)%g.reconstructions.size()];
			active = cached.evaluate(origin,total,stencil,height,sum,split ? residual : nullptr,reconstructLight);
		}
		if (height.dz>0 && (height.delta[0] || height.delta[1])) {
			const double dc = split ? DotProduct(residual[0],y709) : DotProduct(sum[0],y709);
			if (dc>0) {
				block.gridScale[1] = -1.f/float(height.dz);
				VectorSet(block.gridMinimum, float(std::max(0.,1+height.delta[0]/dc)), ent.e.origin[2],
					float(std::max(0.,1+height.delta[1]/dc)));
			}
		}
		if (receiverUs) *receiverUs = float(std::chrono::duration<double,std::micro>(
			std::chrono::steady_clock::now()-start).count());
		if (log && ent.e.ghoul2) ri.Printf(PRINT_ALL,"GridHeight %g %g %g\n",height.dz,block.gridMinimum[0],block.gridMinimum[2]);
		if (log) ri.Printf(PRINT_ALL,"GridReceiver active=%d before=%.9g\n",active,before);
	}
	if (lattice != origin) {
		if (blend<1 && total<.25f) return stop("lower-boundary-inner-support");
		total = (1-blend)*total+blend*exteriorSupport;
		for (int j=0; j<9; ++j) {
			VectorScale(sum[j],1-blend,sum[j]);
			VectorMA(sum[j],blend,exterior[j],sum[j]);
			if (split) {
				VectorScale(residual[j],1-blend,residual[j]);
				VectorMA(residual[j],blend,exteriorResidual[j],residual[j]);
			}
		}
	}
	result.support = total;
	const float sceneScale = r_pbrPhysical->integer ? R_PBRPhysicalToScene() : .0001f;
	if (hasAnimated && total >= result.minSupport) {
		// Leave OD02's selected emitter and OD03 sparse spots unchanged.
		// Apply after refinement and the receiver cache so styles update each frame.
		for (int k=0; k<9; ++k) {
			VectorMA(sum[k],total/sceneScale,animated[k],sum[k]);
			if (split) VectorMA(residual[k],total/sceneScale,animated[k],residual[k]);
		}
		if (log) ri.Printf(PRINT_ALL, "GridAnimated dc=%.9g\n", .282094792f*DotProduct(animated[0],y709));
	}
	result.dc = total >= result.minSupport ? .282094792f * (sceneScale/total) * DotProduct(sum[0], y709) : -1.f;
	if (log) ri.Printf(PRINT_ALL, "GridSum %.9g %.9g\n", total,
		total > 0 ? .282094792 * sceneScale*DotProduct(sum[0], y709)/total : 0.);
	if (total < result.minSupport)
	{ ++g.insufficient; if (key == ~uintptr_t(0)) g.support = total; return stop("insufficient-visible-support"); }
	// Convert the positive Cartesian basis into ReflectedEntityLight's
	// signed m=-l..l order. E/pi is already convolved.
	const float scale = sceneScale/total;
	const float reconstructed = result.dc;
	if (!authoritative && !hasLitStyleReplacement(emptyStyles, reconstructed))
	{
		++g.styleDark;
		if (key == ~uintptr_t(0))
		{
			g.support = total;
			g.reconstructed = reconstructed;
		}
		return stop("style-dark");
	}
	if (log && key == ~uintptr_t(0))
	{
		for (int j = 0; j < 9; ++j)
			ri.Printf(PRINT_ALL, "GridSH %d %.9g %.9g %.9g\n", j, sum[j][0]/total, sum[j][1]/total, sum[j][2]/total);
		if (split)
			for (int j = 0; j < 9; ++j)
				ri.Printf(PRINT_ALL, "GridResidualSH %d %.9g %.9g %.9g\n", j,
					residual[j][0]/total, residual[j][1]/total, residual[j][2]/total);
	}
	if (!guarded && key == ~uintptr_t(0))
	{
		g.support = total;
		g.reconstructed = reconstructed;
	}
	if (guarded)
	{
		if (probes) legacy = valid > 0 ? legacy/valid : 0;
		else legacy = R_StaticGridEnergy(ent);
		if (!guard(g, ent, key, origin, legacy, reconstructed, total)) return stop("energy-guard");
	}
	if (sampleFx && VectorLengthSquared(fxSum.sh[0]) > 0.f)
	{
		static constexpr int order[] = {0,-2,3,-1,4,-5,6,-7,8};
		for (int k = 0; k < 9; ++k)
			VectorScale(fxSum.sh[abs(order[k])], (order[k]<0 ? -1.f : 1.f)/total, block.fxGridSH[k]);
		block.fxGridSH[1][3] = float(fxSum.owners & 65535u);
		block.fxGridSH[2][3] = float(fxSum.owners >> 16);
		block.fxGridSH[3][3] = fxSum.stationary ? 1.f : 0.f;
		block.fxGridSH[0][3] = 1.f;
		if (log && fxSum.owners)
			ri.Printf(PRINT_ALL, "LiveFXGrid receiver frame=%d mask=%08x step=%.3f\n",
				tr.frameCount, unsigned(fxSum.owners), result.step);
		if (log) ri.Printf(PRINT_ALL, "FXGrid sample %d step=%.3f dc=%.6g %.6g %.6g\n",
			tr.frameCount, result.step, block.fxGridSH[0][0]*.282094792f,
			block.fxGridSH[0][1]*.282094792f, block.fxGridSH[0][2]*.282094792f);
	}
	static constexpr int order[] = {0,-2,3,-1,4,-5,6,-7,8};
	for (int k = 0; k < 9; ++k)
	{
		float *dst = k < 3 ? block.gridAmbient[k] : k < 6 ? block.gridDirected[k-3] : block.gridDirection[k-6];
		VectorScale(sum[abs(order[k])], (order[k]<0 ? -scale : scale), dst);
		// Live emitter probes and LightScene grid are mutually exclusive.
		if (split) VectorScale(residual[abs(order[k])], (order[k]<0 ? -scale : scale), block.emitterSH[k]);
	}
	if (pair) {
		for (int i = 0; i < 2; ++i)
			if (pair->spots[i])
				for (auto &rgb : pair->direct[i].sh) VectorScale(rgb, scale, rgb);
	}
	// Leave the L1 direction available to the existing specular and IBL paths.
	if (probes)
	{
		block.gridParams[2] = 2.f;
		block.gridParams[3] = tr.forcedLinearLight ? 1.f : 0.f;
		block.gridScale[2] = w.hdrLightGrid ? 1.f : 0.f;
	}
	block.gridMinimum[3] = -.5f;
	// L2 uses RGB only. Keep the mode with this receiver across queued draws.
	block.gridAmbient[0][3] = float(r_lightSceneDirectLayers->integer);
	block.gridScale[0] = ent.e.nonNormalizedAxes ? 1.0f : 0.0f;
	VectorScale(sum[0], .282094792f/total, g.dc);
	for (int i = 0; i < 3; ++i)
		g.direction[i] = sum[i+1][0]*.2126f + sum[i+1][1]*.7152f + sum[i+1][2]*.0722f;
	VectorNormalize(g.direction);
	if (ent.e.ghoul2) ++g.characters; else ++g.models;
	return true;
}
static void reportSample(const SampleTrace &result, const trRefEntity_t &ent, const char *path, bool audit)
{
	ri.Printf(PRINT_ALL, "GridResult %s path=%s base=%.9g refined=%.9g support=%.9g min=%.9g step=%g recovery=%d boundary=%d dc=%.9g\n",
		result.status, path, result.base, result.refined, result.support, result.minSupport, result.step,
		int(result.recovery), int(result.boundary), result.dc);
	if (audit) {
		const float legacy = result.legacy < 0 ? R_StaticGridEnergy(ent) : result.legacy;
		const float ratio = legacy >= .001f && result.dc >= 0 ? result.dc/legacy : -1.f;
		ri.Printf(PRINT_ALL, "GridAudit legacy=%.9g sh=%.9g ratio=%.9g confidence=%.9g legacyWeight=%.9g source=%s\n",
			legacy, result.dc, ratio, guardConfidence(ratio), result.legacyWeight,
			result.legacyWeight > 0 ? "L1-DC" : "BSP-entity-proxy");
	}
}

// Coordinate diagnostics use the same visibility and calibration as a real
// receiver, without contributing to frame counters or inheriting model history.
void probe()
{
	const bool audit = R_SceneGridAuditEnabled() || r_lightSceneGridGuard->integer;
	if ((!audit && !r_lightSceneGridTrace->integer) || !tr.world || ri.Cmd_Argc() != 4) return;
	trRefEntity_t ent{};
	for (int i = 0; i < 3; ++i)
	{
		ent.e.origin[i] = float(atof(ri.Cmd_Argv(i+1)));
		if (!std::isfinite(ent.e.origin[i])) return;
	}
	if (r_lightSceneGridTrace->integer)
	{
		vec3_t ambient, direct, direction;
		if (R_LightForPoint(ent.e.origin, ambient, direct, direction))
			ri.Printf(PRINT_ALL, "GridLegacy %.9g %.9g %.9g %.9g %.9g %.9g\n",
				ambient[0], ambient[1], ambient[2], direct[0], direct[1], direct[2]);
#ifdef REND2_SP
		// Standing SP player bounds, raised by one unit to avoid floor contact.
		vec3_t standing;
		VectorCopy(ent.e.origin, standing);
		standing[2] += 1.f;
		const vec3_t mins{-16,-16,-24}, maxs{16,16,40};
		trace_t fit, floor;
		constexpr int playerMask = CONTENTS_SOLID | CONTENTS_PLAYERCLIP | CONTENTS_BODY | CONTENTS_TERRAIN;
		ri.SV_Trace(&fit, standing, mins, maxs, standing, 0, playerMask, G2_NOCOLLIDE, 0);
		vec3_t below;
		VectorCopy(standing, below);
		below[2] -= 68.f;
		ri.SV_Trace(&floor, standing, mins, maxs, below, 0, playerMask, G2_NOCOLLIDE, 0);
		ri.Printf(PRINT_ALL, "GridPlayerFit %d %d %.9g\n", int(fit.startsolid || fit.allsolid),
			int(floor.startsolid || floor.allsolid), floor.fraction);
#endif
	}
	SampleTrace result;
	if (!R_SceneGridRequested() || current.nodes.empty()) {
		result.status = R_SceneGridRequested() ? "grid-unavailable" : "grid-disabled";
		reportSample(result, ent, "legacy", audit);
		return;
	}
	EntityBlock block{};
	auto &stats = static_cast<Stats &>(current);
	const Stats saved = stats;
	stats = {};
	const uintptr_t key = ~uintptr_t(0);
	const bool ok = sample(block, ent, key, !current.split.empty(), nullptr, result);
	reportSample(result, ent, ok ? "full-sh-probe" : "legacy", audit);
	ri.Printf(PRINT_ALL, "Grid probe (%g %g %g) legacy=%g L2=%g ratio=%g support=%g minSupport=0.25 confidence=%g weight=%d status=%s\n",
		ent.e.origin[0], ent.e.origin[1], ent.e.origin[2], stats.legacy, stats.reconstructed,
		stats.ratio, stats.support, stats.confidence, int(ok),
		ok ? "accepted" : stats.rejected ? "energy" : stats.styles ? "style" : stats.styleDark ? "style-dark" : "support/bounds");
	current.history.erase(key);
	stats = saved;
}
} // namespace SceneGrid

#include "tr_lightscene_fog_l2_commands.inc"

bool R_ObjectSpotPairActive()
{
	return SceneGrid::current.pair[0].source >= 0;
}

int R_ObjectSpotIndex(const trRefdef_t &scene, int which)
{
	const auto &g = SceneGrid::current;
	const int source = R_ObjectSpotPairActive() ? g.pair[which].source : which == 0 ? g.source : -1;
	if (!r_lightSceneObjectDirect->integer || !g.view || source < 0 || g.view->sources[source].kind != "spot" ||
		!R_ForwardPlusActive() || !tr.pointShadowArrayImage || r_dlightMode->integer != 2) return -1;
	for (int i = 0; i < scene.num_dlights; ++i)
	{
		const auto &l = scene.dlights[i];
		if ((l.areaFlags & LS_LOCAL) && l.areaId == -2-source && R_SpotProjectedShadow(&l) &&
			(g.view->sources[source].cookiePath.empty() || l.cookieLayer >= 0)) return i;
	}
	return -1;
}

bool R_ObjectDiskProjection(vec3_t direction)
{
	VectorClear(direction);
	const auto &g = SceneGrid::current;
	const char *reason = nullptr;
	if (!r_lightSceneObjectSunProjection->integer) reason = "opt-out";
	else if (r_sunlightMode->integer) reason = "shared sun";
	else if (r_sunShadowMode->integer != 1) reason = "requires raster cascades";
	else if (!r_depthPrepass->integer || !tr.sunShadowArrayImage) reason = "no shadow target";
	else if (!R_SceneGridRequested() || !r_lightSceneObjectDirect->integer) reason = "object direct disabled";
	else if (r_lightSceneDirectLayers->integer == 4) reason = "full SH requested";
	else if (!g.view || g.split.empty() || g.source >= 0 || g.view->directNormalLux <= 0)
		reason = "no validated disk split";
	else if (tr.refdef.resolvedSun.explicitOverride) reason = "explicit sun override";
	else if (tr.refdef.resolvedSun.canonical || r_lightReconUse->integer) reason = "LightRecon";
	else if (r_atmosphere->integer) reason = "atmosphere";
	else
	{
		const auto &d = g.view->toEmitter;
		VectorSet(direction, d.x, d.y, d.z);
		VectorNormalize(direction);
	}
	if (r_lightSceneGridTrace->integer)
		ri.Printf(PRINT_ALL, "ObjectDiskProjection %s primary %.6f %.6f %.6f object %.6f %.6f %.6f flags %x\n",
			reason ? reason : "dedicated", tr.refdef.sunDir[0], tr.refdef.sunDir[1], tr.refdef.sunDir[2],
			direction[0], direction[1], direction[2], tr.refdef.rdflags);
	return !reason;
}

static void packObjectSpot(vec4_t params, vec4_t (&sh)[9], const LightScene::Snapshot &view,
	int source, const dlight_t &light, int slot, float scale)
{
	const auto &s = view.sources[source];
	const float power = s.peakCandela*view.worldUnitsPerMeter*view.worldUnitsPerMeter*scale;
	VectorSet4(params, light.origin[0], light.origin[1], light.origin[2], -2.f-slot);
	sh[0][3] = s.colorY1.x*power;
	sh[1][3] = s.colorY1.y*power;
	sh[2][3] = s.colorY1.z*power;
	sh[3][3] = float(light.cookieLayer);
	sh[4][3] = light.cookieRoll;
	sh[5][3] = light.radius;
	sh[6][3] = light.spotCosOuter;
	sh[7][3] = s.falloff == LightScene::Falloff::Smoothstep ? light.spotCosInner : -light.spotCosInner;
	sh[8][3] = (r_lightSceneObjectSpotPCSS->integer == 1 || tr.objectSpotDepth.texnum) ? s.radius : light.emitterRadius;
}

#ifdef REND2_SP
void R_LiveFxGridCommand(const refFxLayer_t &layer)
{
	if (!r_lightSceneLiveFxGrid->integer) return;
	auto &grid = SceneGrid::current;
	auto &live = grid.liveFx;
	try
	{
		switch (layer.type)
		{
		case FX_LAYER_LIVE_GRID_RESET:
			SceneGrid::prepareLiveFx(grid);
			break;
		case FX_LAYER_LIVE_GRID_BEGIN:
			if (!live.ready) break;
			live.pending = layer.life;
			live.incoming.clear();
			break;
		case FX_LAYER_LIVE_GRID_LIGHT:
			if (live.pending >= 0 && layer.age && layer.age <= MAX_GENTITIES &&
				live.incoming.size() < MAX_GENTITIES+256 && layer.radius >= 1.f && layer.radius <= 512.f &&
				VectorLengthSquared(layer.origin) < 1e12f && layer.color[0] >= 0.f &&
				layer.color[1] >= 0.f && layer.color[2] >= 0.f &&
				layer.color[0] <= 64.f && layer.color[1] <= 64.f && layer.color[2] <= 64.f &&
				VectorLengthSquared(layer.color) > 0.f && R_FillLightsActive())
				live.incoming.push_back(layer);
			break;
		case FX_LAYER_LIVE_GRID_END:
			if (live.pending >= 0 && live.pending == layer.life) SceneGrid::updateLiveFx(grid);
			break;
		default:
			break;
		}
	}
	catch (const std::bad_alloc &)
	{
		live = {};
		ri.Printf(PRINT_WARNING, "LiveFXGrid memory budget exhausted; retained Forward+ lighting\n");
	}
}

int R_LiveFxGridOwner(const refFxLayer_t &layer, const refdef_t &view)
{
	const auto &live = SceneGrid::current.liveFx;
	if (!layer.age || r_lightSceneLiveFxGrid->integer != 1 || live.time != view.time ||
		view.rdflags & (RDF_SKYBOXPORTAL | RDF_NOWORLDMODEL)) return 0;
	for (unsigned i = 0; i < live.sources.size(); ++i)
	{
		const auto &source = live.sources[i];
		if (source.light.age == layer.age && !source.hits.empty() && source.light.radius == layer.radius &&
			(layer.age > 0 || VectorCompare(source.light.origin, layer.origin)))
			return int(i)+1;
	}
	return 0;
}

void R_StationaryFxGridCommand(const refFxLayer_t &layer)
{
	if (!r_lightSceneFxGrid->integer) return;
	auto &grid = SceneGrid::current;
	auto &fx = grid.fx;
	switch (layer.type)
	{
	case FX_LAYER_STATIONARY_BEGIN:
		fx = {};
		break;
	case FX_LAYER_STATIONARY_LIGHT:
		if (layer.age > 0 && layer.age <= MAX_GENTITIES &&
			layer.radius >= 1.f && layer.radius <= 1024.f &&
			VectorLengthSquared(layer.origin) < 1e12f && layer.color[0] >= 0.f &&
			layer.color[1] >= 0.f && layer.color[2] >= 0.f &&
			layer.color[0] <= 64.f && layer.color[1] <= 64.f && layer.color[2] <= 64.f)
			fx.lights.push_back(layer);
		break;
	case FX_LAYER_STATIONARY_END:
		try
		{
			if (SceneGrid::buildStationaryFx(grid)) break;
		}
		catch (const std::bad_alloc &) {}
		ri.Printf(PRINT_ALL, "FXGrid no ownership published; live FillLight retained\n");
		fx = {};
		break;
	default:
		break;
	}
}

bool R_StationaryFxGridOwns(const refFxLayer_t &layer)
{
	const auto &fx = SceneGrid::current.fx;
	if (layer.age <= 0 || unsigned(layer.age) >= fx.owners.size()) return false;
	const int index = fx.owners[layer.age];
	if (index < 0) return false;
	const auto &fixed = fx.lights[index];
	// A registered primitive may carry wind bend. A reused runner ID by
	// itself can never claim a light at a different location or range.
	return fixed.radius == layer.radius && DistanceSquared(fixed.origin, layer.origin) <= 64.01f;
}
#endif

bool R_SceneGridSample(EntityBlock &block, ObjectSpotPairBlock *pairBlock, const trRefEntity_t &ent,
	const trRefdef_t &scene, bool &liveStyleFallback)
{
	auto &g = SceneGrid::current;
	if (g.nodes.empty() || !tr.world || scene.rdflags & RDF_NOWORLDMODEL || scene.doLAGoggles ||
		r_fullbright->integer || r_entityLightGridDebug->integer || ent.e.reType != RT_MODEL ||
		ent.e.renderfx & (RF_DEPTHHACK | RF_VOLUMETRIC | RF_NODEPTH)) return false;
	const auto *model = R_GetModelByHandle(ent.e.hModel);
	if (!model) return false;
	if (model->type == MOD_BRUSH) { ++g.brushes; return false; }
	if (model->type != MOD_MESH && !ent.e.ghoul2) return false;
	const bool audit = r_lightSceneGridProfile->integer == 2 && r_lightSceneGridRecoveryAudit->integer >= 5;
	const unsigned casts = SceneGrid::collisions, misses = g.occluders.misses;
	const uint64_t ticks = audit ? SceneGrid::threadCycles() : 0;
	const auto start = std::chrono::steady_clock::now();
	++g.queries;
	uintptr_t key = ent.e.ghoul2 ? reinterpret_cast<uintptr_t>(ent.e.ghoul2) : uintptr_t(&ent-scene.entities);
	const bool log = r_lightSceneGridTrace->integer && ent.e.ghoul2;
	const unsigned styles = g.styles, insufficient = g.insufficient, blocked = g.blocked, rejected = g.rejected;
	const unsigned refined = g.refined, attempts = SceneGrid::retries;
	const bool sun = !g.split.empty() && g.source < 0 && r_sunShadowMode->integer == 1 && tr.sunShadowArrayImage &&
		(VectorLengthSquared(scene.objectDiskDirection) > 0.f || (r_sunlightMode->integer && r_depthPrepass->integer &&
		(r_forceSun->integer || tr.sunShadows || scene.resolvedSun.canonical)));
	const auto projected = [&](int i) {
		return scene.objectSpotSlot[i] >= 0 && unsigned(scene.objectSpotIndex[i]) < unsigned(scene.num_dlights);
	};
	const bool rect = !g.split.empty() && g.source >= 0 && g.view->sources[g.source].kind == "rect";
	const bool spot = !g.split.empty() && !rect && g.source >= 0 && projected(0);
	SceneGrid::SparseObjectSample pair;
	SceneGrid::SparseObjectSample *pairSample = nullptr;
	if (pairBlock && ent.e.ghoul2 && R_ObjectSpotPairActive()) {
		if (log) ri.Printf(PRINT_ALL, "ObjectSpotPair receiver %d slots %d %d\n",
			tr.frameCount, scene.objectSpotSlot[0], scene.objectSpotSlot[1]);
		for (int i = 0; i < 2; ++i)
			if (projected(i)) {
				pair.spots[i] = &g.pair[i];
				pair.direct[i] = {};
				pairSample = &pair;
			}
	}
	float receiverUs = 0;
	SceneGrid::SampleTrace result;
#ifdef REND2_SP
	const bool liveFx = g.liveFx.time == scene.time && !(scene.rdflags & RDF_SKYBOXPORTAL);
#else
	constexpr bool liveFx = false;
#endif
	bool ok = SceneGrid::sample(block, ent, key, sun || spot || rect, pairSample, result, liveFx,
		r_lightSceneGridProfile->integer ? &receiverUs : nullptr);
	liveStyleFallback = result.liveStyle && SceneGrid::authoritativePolicy();
	if (ok && pairSample) {
		const float scale = r_pbrPhysical->integer ? R_PBRPhysicalToScene() : .0001f;
		const int order[] = {0,-2,3,-1,4,-5,6,-7,8};
		for (int i = 0; i < 2; ++i) {
			if (!pair.spots[i]) continue;
			auto &out = pairBlock->spot[i];
			packObjectSpot(out.originSlot, out.direct, *g.view, g.pair[i].source,
				scene.dlights[scene.objectSpotIndex[i]], scene.objectSpotSlot[i], scale);
			for (int k = 0; k < 9; ++k)
				VectorScale(pair.direct[i].sh[abs(order[k])], order[k]<0 ? -1.f : 1.f, out.direct[k]);
		}
	}
	if (ok && !g.split.empty())
	{
		const float scale = r_pbrPhysical->integer ? R_PBRPhysicalToScene() : .0001f;
		const auto &v = *g.view;
		if (log) ri.Printf(PRINT_ALL, "ObjectDirect receiver %d source %d slot %d sun %.6f %.6f %.6f\n",
			tr.frameCount, g.source, scene.objectSpotSlot[0], scene.sunDir[0], scene.sunDir[1], scene.sunDir[2]);
		if (sun)
		{
			const auto &d = v.toEmitter, &rgb = v.directionalColorY1;
			VectorSet4(block.emitterProbeParams, d.x, d.y, d.z, -1.f);
			block.emitterSH[0][3] = rgb.x*v.directNormalLux*scale;
			block.emitterSH[1][3] = rgb.y*v.directNormalLux*scale;
			block.emitterSH[2][3] = rgb.z*v.directNormalLux*scale;
			if (r_lightSceneObjectSunDisk->integer || VectorLengthSquared(scene.objectDiskDirection) > 0.f)
				block.emitterSH[3][3] = tanf(v.diameterDegrees * (float)M_PI / 360.f);
		}
		else if (rect)
		{
			// The split DC difference gives the integrated, occluded flux.
			// Supply the same four sample offsets as the offline rectangle rule.
			const auto &s = v.sources[g.source];
			VectorSet4(block.emitterProbeParams, s.center.x, s.center.y, s.center.z, -1.5f);
			const vec3_t n = {s.direction.x, s.direction.y, s.direction.z};
			const vec3_t r = {s.right.x, s.right.y, s.right.z};
			vec3_t up;
			CrossProduct(n, r, up);
			for (int i = 0; i < 3; ++i)
			{
				block.emitterSH[i][3] = std::max(0.f, (block.gridAmbient[0][i]-block.emitterSH[0][i])/0.282094792f);
				block.emitterSH[3+i][3] = r[i]*s.size[0]*.25f;
				block.emitterSH[6+i][3] = up[i]*s.size[1]*.25f;
			}
		}
		else if (spot)
			packObjectSpot(block.emitterProbeParams, block.emitterSH, v, g.source,
				scene.dlights[scene.objectSpotIndex[0]], scene.objectSpotSlot[0], scale);
	}
	if (log)
	{
		SceneGrid::reportSample(result, ent, liveStyleFallback ? "bsp-live-style" : !ok ? "legacy" : pairSample ? "od03" :
			sun ? "od-sun" : rect ? "od-rect" : spot ? "od-spot" : "full-sh",
			R_SceneGridAuditEnabled() || r_lightSceneGridGuard->integer);
		if (g.layer.field && ok)
			ri.Printf(PRINT_ALL, "GridField receiver %s\n", sun ? "sun" : rect ? "rect" : spot ? "spot" : "full");
		bool evaluated = r_lightSceneGridGuard->integer && !SceneGrid::authoritativePolicy() &&
			(ok || g.rejected != rejected);
		ri.Printf(PRINT_ALL, "GridEnd %d %u %u %u %g %g %g %d\n", tr.frameCount, g.styles-styles,
			g.insufficient-insufficient, g.blocked-blocked, evaluated ? g.legacy : -1.f,
			evaluated ? g.reconstructed : -1.f, evaluated ? g.confidence : -1.f, int(ok));
	}
	if (!ok && r_lightSceneGridGuard->integer) g.history.erase(key);
	const double elapsed = std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now()-start).count();
	const uint64_t endTicks = ticks ? SceneGrid::threadCycles() : 0;
	g.us += elapsed;
	if (r_lightSceneGridProfile->integer) {
		using namespace SceneGrid;
		if (profileChange != r_lightSceneGridProfile->modificationCount) {
			captured = 0;
			profileChange = r_lightSceneGridProfile->modificationCount;
		}
		if (audit && captured < ARRAY_LEN(timings))
			work[captured] = {endTicks > ticks ? endTicks-ticks : 0, collisions-casts,
				g.occluders.misses-misses, int(rayCache())};
		if (captured < ARRAY_LEN(timings))
			timings[captured++] = {tr.frameCount, float(elapsed), int(g.refined != refined), ent.e.ghoul2,
				int(r_lightSceneGridRecoveryAudit->integer==4 ? searchCache() : r_lightSceneGridRecoveryAudit->integer==3 ? visibilityFirst() : recoveryEnabled()), int(retries-attempts), int(ok),receiverUs};
	}
	return ok;
}
