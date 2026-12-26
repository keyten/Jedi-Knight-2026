// Exercise the renderer's loader and interpolator with the generated 08A fixture.
// Only VFS, trace results and renderer PODs are supplied by this test.
#include <algorithm>
#include <array>
#include <chrono>
#include <climits>
#include <cmath>
#include <cstring>
#include <fstream>
#include <cstdio>
#include <cstdarg>
#include <iterator>
#include <map>
#include <memory>
#include <stdexcept>
#include <yyjson.h>
#include "lightscene.h"
#include "lightrecon/disk.h"

std::string LightScene::Hash(const void *data, size_t size)
{
	return Rend2LightRecon::Disk::Hex(Rend2LightRecon::Disk::Hash(data, size));
}
using vec3_t = float[3];
struct world_t {
	int lightGridBounds[3]{2,2,2};
	vec3_t lightGridSize{256,256,256}, lightGridOrigin{};
};
static float VectorLength(const vec3_t a) { return std::sqrt(a[0]*a[0]+a[1]*a[1]+a[2]*a[2]); }
static float Com_Clamp(float a, float b, float t) { return std::max(a, std::min(b, t)); }
#define VectorCopy(a,b) std::copy_n(a, 3, b)
#define VectorAdd(a,b,c) for (int r=0;r<3;++r) c[r]=a[r]+b[r]
#define VectorMA(a,k,b,c) for (int r=0;r<3;++r) c[r]=a[r]+k*b[r]
static std::vector<char> readFile(std::string name, int limit, bool)
{
	std::ifstream f(name, std::ios::binary);
	std::vector<char> bytes((std::istreambuf_iterator<char>(f)), {});
	if (!f || bytes.empty() || int(bytes.size()) > limit) throw std::runtime_error(name);
	return bytes;
}
#include "tr_lightscene_refine.inc"

enum { LS_LSNONE = 255, MAX_LIGHT_STYLES = 64 };
#include "tr_lightscene_style.inc"

static void testEmptyStyles()
{
	struct Record {
		unsigned char styles[4]{0, 1, 255, 255};
		unsigned char ambientLight[4][3]{}, directLight[4][3]{};
	} node;
	node.ambientLight[0][0] = 100;
	node.directLight[0][1] = 200;
	if (!emptyStyleChannels(node)) throw std::runtime_error("empty flicker with lit default");
	node.ambientLight[1][2] = 1;
	if (emptyStyleChannels(node)) throw std::runtime_error("styled ambient");
	node.ambientLight[1][2] = 0;
	node.directLight[1][0] = 1;
	if (emptyStyleChannels(node)) throw std::runtime_error("styled directed");
	node.directLight[1][0] = 0;
	node.styles[1] = 32;
	if (!emptyStyleChannels(node)) throw std::runtime_error("empty switchable channel");
	node.styles[3] = 1;
	if (emptyStyleChannels(node)) throw std::runtime_error("style after sentinel");
	node.styles[1] = 64;
	node.styles[3] = 255;
	if (emptyStyleChannels(node)) throw std::runtime_error("invalid style");
	if (hasLitStyleReplacement(true, 0.f) || hasLitStyleReplacement(true, -1.f) ||
		hasLitStyleReplacement(true, std::nanf("")) || hasLitStyleReplacement(true, .0005f) ||
		!hasLitStyleReplacement(true, .001f) || !hasLitStyleReplacement(true, .01f) ||
		!hasLitStyleReplacement(false, 0.f)) throw std::runtime_error("style replacement DC");
}
// The fixture runs on the supported little-endian host.
static int32_t LittleLong(int32_t v) { return v; }
static float LittleFloat(float v) { return v; }
#include "tr_lightscene_object_split.inc"
#include "tr_lightscene_rect.inc"
#include "tr_lightscene_occlusion.inc"
#include "tr_lightscene_receiver.inc"

#include <unordered_map>
#include "tr_lightscene_fxgrid.inc"

struct Grid {
	StationaryFxGrid fx;
	int source = -1;
	Layer layer;
	RectGrid::Data rectangle;
	std::vector<ObjectResidual> split;
	struct Position { vec3_t delta; };
	std::vector<Extra> nodes = std::vector<Extra>(8);
	std::vector<Position> positions = std::vector<Position>(8);
	unsigned blocked = 0, refined = 0;
};
enum { PRINT_ALL };
static struct {
	double selected = -2;
	void Printf(int, const char *fmt, ...) {
		if (std::strncmp(fmt, "RefineSelected ", 15)) return;
		va_list args;
		va_start(args, fmt);
		selected = va_arg(args, double);
		va_end(args);
	}
} ri;
static std::vector<std::array<float, 3>> blockedEnds;
static bool wall;
static int traceCount;
static unsigned retries;
struct Trace { bool startsolid, allsolid; float fraction; };
static Trace visibility(const float *p, const float *q, bool = false, bool = false)
{
	++traceCount;
	for (const auto &end : blockedEnds)
		if (fabs(q[0]-end[0]) < .003 && fabs(q[1]-end[1]) < .003 && fabs(q[2]-end[2]) < .003)
			return {false, false, .5f};
	return {false, false, wall && (p[0]-96)*(q[0]-96) < 0 ? .5f : 1.f};
}
static bool fogProbeVisible(const float *origin, const float *end)
{
	return visibility(origin, end).fraction == 1;
}
static bool enableSearchCache;
static bool searchCache() { return enableSearchCache; }
#include "tr_lightscene_refine_sample.inc"

static void testSplit(Grid &g, LightScene::Snapshot &scene, const std::string &baseHash, const world_t &w)
{
	scene.directionalKind = "sun";
	const size_t n = g.nodes.size()+g.layer.nodes.size();
	std::vector<char> data(AdaptiveSplitHeader+sizeof(SplitRecord)*n);
	memcpy(data.data(), "OD02", 4);
	memcpy(data.data()+4, baseHash.data(), 64);
	memcpy(data.data()+68, g.layer.payloadHash.data(), 64);
	const int fields[] = {-1, int(g.nodes.size()), int(g.layer.nodes.size())};
	memcpy(data.data()+196, fields, sizeof(fields));
	const auto id = LightScene::Hash("sun", 3);
	memcpy(data.data()+208, id.data(), 64);
	for (size_t i = 0; i < n; ++i) {
		const auto &sh = i < g.nodes.size() ? g.nodes[i].sh : g.layer.nodes[i-g.nodes.size()].sh;
		SplitRecord pair{};
		for (int j = 0; j < 9; ++j)
			for (int c = 0; c < 3; ++c) {
				pair.residual.sh[j][c] = .25f*sh[j][c];
				pair.direct.sh[j][c] = .75f*sh[j][c];
			}
		memcpy(data.data()+AdaptiveSplitHeader+i*sizeof(pair), &pair, sizeof(pair));
	}
	auto hashPayload = [&] {
		const auto hash = LightScene::Hash(data.data()+196, data.size()-196);
		memcpy(data.data()+132, hash.data(), 64);
	};
	hashPayload();
	int source = -10;
	g.split = parseAdaptiveSplit(data, baseHash, g.layer, scene, g.nodes, source);
	checkLayer(source == -1 && g.split.size() == n);
	auto rejects = [&] {
		try { parseAdaptiveSplit(data, baseHash, g.layer, scene, g.nodes, source); }
		catch (const std::exception &) { return; }
		checkLayer(false, "accepted mismatched object layer");
	};
	// Additional source types must never be admitted by the original path.
	scene.directionalKind = "moon";
	const auto moon = LightScene::Hash("moon", 4);
	memcpy(data.data()+208, moon.data(), 64);
	hashPayload();
	rejects();
	checkLayer(parseAdaptiveSplit(data, baseHash, g.layer, scene, g.nodes, source, true).size() == n);
	LightScene::Source lamp{};
	lamp.id = "panel";
	lamp.kind = "rect";
	lamp.channels[LightScene::Direct] = lamp.channels[LightScene::Objects] = true;
	scene.sources.push_back(lamp);
	const auto panel = LightScene::Hash("panel", 5);
	const int idx = int(scene.sources.size())-1;
	memcpy(data.data()+196, &idx, 4);
	memcpy(data.data()+208, panel.data(), 64);
	hashPayload();
	rejects();
	checkLayer(parseAdaptiveSplit(data, baseHash, g.layer, scene, g.nodes, source, true).size() == n && source == idx);
	scene.sources.back().channels[LightScene::Objects] = false;
	checkLayer(!splitSource(scene, idx, true));
	scene.sources.pop_back();
	scene.directionalKind = "sun";
	memcpy(data.data()+196, fields, sizeof(fields));
	memcpy(data.data()+208, id.data(), 64);
	hashPayload();
	data[68] ^= 1;
	rejects();
	data[68] ^= 1;
	data[208] ^= 1;
	hashPayload();
	rejects();
	data[208] ^= 1;
	const float invalid = 12;
	memcpy(data.data()+AdaptiveSplitHeader, &invalid, sizeof(invalid));
	hashPayload();
	rejects();

	// Zero base support, a support ramp and a fade into the halo use exactly
	// the same traces and normalized mix for both coefficient sums.
	for (float initial : {0.f, .30f, 1.f})
		for (float x : {32.f, 64.f, 97.f, 159.f, 192.f}) {
			vec3_t p{x,96,96};
			float full[9][3]{{initial}}, control[9][3]{{initial}}, residual[9][3]{{initial*.25f}};
			float total = initial, controlTotal = initial;
			traceCount = 0;
			refine(g,w,p,control,controlTotal,false);
			const int rays = traceCount;
			traceCount = 0;
			refine(g,w,p,full,total,false,residual,true);
			checkLayer(traceCount == rays && total == controlTotal);
			for (int j = 0; j < 9; ++j)
				for (int c = 0; c < 3; ++c)
					checkLayer(fabs(control[j][c]-full[j][c]) < 1e-6f &&
						fabs(.25f*full[j][c]-residual[j][c]) < 1e-6f);
		}
}

static void testSparsePair(Grid &g, LightScene::Snapshot scene, const std::string &baseHash, const world_t &w)
{
	scene.sources.resize(2);
	for (int i = 0; i < 2; ++i) {
		auto &spot = scene.sources[i];
		spot.kind = "spot";
		spot.id = i ? "second" : "first";
		spot.channels[LightScene::Objects] = spot.channels[LightScene::Direct] =
			spot.channels[LightScene::Shadows] = true;
	}
	const auto &extra = g.layer.nodes;
	const size_t count = g.nodes.size()+extra.size();
	std::vector<char> data(SparseObjectHeader+2*sizeof(SparseObjectNode)*extra.size());
	memcpy(data.data(), "OD03", 4);
	memcpy(data.data()+4, baseHash.data(), 64);
	memcpy(data.data()+68, g.layer.payloadHash.data(), 64);
	const uint32_t sizes[] = {uint32_t(g.nodes.size()),uint32_t(extra.size())};
	memcpy(data.data()+196,sizes,sizeof(sizes));
	for (int i = 0; i < 2; ++i) {
		const uint32_t header[] = {uint32_t(i),uint32_t(extra.size())};
		memcpy(data.data()+204+i*72,header,sizeof(header));
		const auto &id = scene.sources[i].id;
		const auto hash = LightScene::Hash(id.data(), id.size());
		memcpy(data.data()+212+i*72,hash.data(),64);
		for (size_t j = 0; j < extra.size(); ++j) {
			SparseObjectNode rec{};
			rec.index = uint32_t(g.nodes.size()+j);
			rec.direct.sh[0][0] = (i ? .5f : .25f)*extra[j].sh[0][0];
			memcpy(data.data()+SparseObjectHeader+(i*extra.size()+j)*sizeof(rec), &rec, sizeof(rec));
		}
	}
	auto seal = [&] {
		const auto hash = LightScene::Hash(data.data()+196,data.size()-196);
		memcpy(data.data()+132,hash.data(),64);
	};
	seal();
	const auto pair = parseSparseObjectPair(data,baseHash,g.layer,scene,g.nodes.size());
	for (float x : {32.f,64.f,97.f,159.f,192.f}) {
		vec3_t p{x,96,96};
		float full[9][3]{{1}}, reference[9][3]{{1}}, total=1, support=1;
		SparseObjectSample sample{};
		sample.spots[0] = &pair[0]; sample.spots[1] = &pair[1];
		sample.direct[0].sh[0][0] = .25f;
		sample.direct[1].sh[0][0] = .5f;
		traceCount = 0;
		refine(g,w,p,reference,support,false);
		const int traces = traceCount;
		traceCount = 0;
		refine(g,w,p,full,total,false,nullptr,false,&sample);
		checkLayer(total == support && traceCount == traces && full[0][0] == reference[0][0]);
		checkLayer(fabs(sample.direct[0].sh[0][0]-.25f*full[0][0]) < 1e-6f &&
			fabs(sample.direct[1].sh[0][0]-.5f*full[0][0]) < 1e-6f);
	}
	auto rejects = [&] {
		try { parseSparseObjectPair(data,baseHash,g.layer,scene,g.nodes.size()); }
		catch (const std::exception &) { return; }
		checkLayer(false, "accepted malformed OD03");
	};
	data[132] ^= 1; rejects();
	seal();
	data[212] ^= 1; seal(); rejects(); data[212] ^= 1;
	const uint32_t invalid = uint32_t(count);
	memcpy(data.data()+SparseObjectHeader,&invalid,sizeof(invalid));
	seal(); rejects();
}

static void testSolarCorrection(Grid &g, const world_t &w)
{
	vec3_t p{101,96,96};
	float sum[9][3]{{1}}, residual[9][3]{{.25f}}, total = 1;
	auto sun = std::move(g.layer.sun);
	refine(g,w,p,sum,total,false,residual,true);
	const float interpolated = sum[0][0]/total;
	const float rest = residual[0][0]/total;
	g.layer.sun = std::move(sun);
	for (bool subtractSun : {false, true}) {
		float full[9][3]{{1}}, split[9][3]{{.25f}}, support = 1;
		refine(g,w,p,full,support,false,split,subtractSun);
		const float delta = full[0][0]/support-interpolated;
		checkLayer(fabs(delta) > .1f);
		checkLayer(fabs(split[0][0]/support-rest-(subtractSun ? 0.f : delta)) < 1e-6f);
	}
}

static void testOcclusion()
{
	// An exact static blocker cannot leak on either kind of key change.
	GridOcclusion::Mesh cache;
	cache.rays.resize(4);
	// All rays share a set. Warming four unique keys must not evict any.
	const float base[] = {1,2,3};
	for (int pass=0;pass<2;++pass) {
		for (int i=0;i<4;++i) {
			const float end[] = {float(i),4,5};
			bool *bit = nullptr;
			checkLayer(!cache.blocked(base,end,&bit,true) && bit);
			if (!pass) *bit = (i&1)!=0;
			else checkLayer(*bit == ((i&1)!=0));
		}
	}
	checkLayer(cache.misses==4);
	cache.rays.resize(1);
	const float keya[] = {0,0,0}, keyb[] = {1,2,3}, keyc[] = {1,2,3.125f};
	bool *world = nullptr;
	checkLayer(!cache.blocked(keya,keyb,&world) && world && !*world);
	*world = true;
	checkLayer(!cache.blocked(keya,keyb,&world) && *world);
	checkLayer(!cache.blocked(keya,keyc,&world) && !*world);
	*world = true;
	checkLayer(!cache.blocked(keyb,keyc,&world) && !*world);

	const std::string bsp(64,'a');
	std::string payload = bsp;
	for (int i=0;i<32;++i) {
		const float x = 2.f*i;
		RectGrid::Triangle t{x,-1,0,x+1,-1,0,x,1,0};
		payload.append(reinterpret_cast<const char*>(&t),sizeof(t));
	}
	const auto blob = "OC01"+LightScene::Hash(payload.data(),payload.size())+payload;
	std::vector<char> raw(blob.begin(),blob.end());
	auto mesh = GridOcclusion::parse(raw,bsp);
	checkLayer(mesh.boxes.size()>1);
	for (int i=0;i<64;++i) {
		const float x = i+.25f;
		vec3_t p{x,0,1}, q{x,0,-1}, edge{x,0,0};
		checkLayer(mesh.blocked(p,q)==(i%2==0));
		checkLayer(mesh.blocked(q,p)==(i%2==0));
		checkLayer(!mesh.blocked(p,edge) && !mesh.blocked(edge,q) && !mesh.blocked(p,p));
	}
	auto rejected = [&](const std::string &hash) {
		try { GridOcclusion::parse(raw,hash); }
		catch (const std::runtime_error &) { return true; }
		return false;
	};
	checkLayer(rejected(std::string(64,'b')));
	raw.back() ^= 1;
	checkLayer(rejected(bsp));
	raw.resize(4);
	checkLayer(rejected(bsp));
}

// Compare static visibility with the original traversal for moving and
// repeated receivers. Include short rays, long rays and neighborhood edges.
static void verifyOcclusion(const std::string &path, const std::string &hash)
{
	auto mesh = GridOcclusion::parse(readFile(path,32<<20,false),hash);
	size_t tested = 0, blocked = 0;
	const size_t stride = std::max(size_t(1),mesh.triangles.size()/256);
	for (size_t i=0;i<mesh.triangles.size();i+=stride) {
		const auto &tri = mesh.triangles[i];
		for (int axis=0;axis<3;++axis) {
			vec3_t q;
			for (int k=0;k<3;++k) q[k] = (tri[k]+tri[k+3]+tri[k+6])/3.f;
			for (float length : {.125f,1.f,8.f,16.f,16.001f,64.f,128.f}) {
				vec3_t p, end;
				VectorCopy(q,p);
				VectorCopy(q,end);
				end[axis] += length*.5f;
				p[axis] -= length*.5f;
				for (int j=0;j<4;++j) {
					p[(axis+1)%3] += .03125f;
					bool expected = mesh.traverse(p,end);
					checkLayer(mesh.blocked(p,end)==expected && mesh.blocked(p,end)==expected);
					blocked += expected;
					++tested;
				}
			}
		}
	}
	checkLayer(blocked>0 && blocked<tested);
	std::printf("%zu %zu\n",tested,blocked);
}

// Isolate static traversal cost on captured segments. Shift the origins
// by a different sub-cell offset every frame to avoid stationary cache hits.
static void benchOcclusion(const std::string &path, const std::string &hash)
{
	auto mesh = GridOcclusion::parse(readFile(path,32<<20,false),hash);
	struct Segment { vec3_t origin, end; };
	std::vector<Segment> rays;
	Segment s;
	while (std::scanf("%f%f%f%f%f%f", &s.origin[0],&s.origin[1],&s.origin[2],
		&s.end[0],&s.end[1],&s.end[2])==6) rays.push_back(s);
	checkLayer(!rays.empty());
	std::vector<double> samples[2];
	std::vector<unsigned char> answer(rays.size());
	for (int frame=0;frame<264;++frame) {
		for (int pass=0;pass<2;++pass) {
			const bool fast = (pass^frame)&1;
			const auto start = std::chrono::steady_clock::now();
			for (size_t i=0;i<rays.size();++i) {
				const auto &r = rays[i];
				vec3_t p{r.origin[0]+float(frame)/2048,r.origin[1],r.origin[2]};
				const bool hit = fast ? mesh.blocked(p,r.end) : mesh.traverse(p,r.end);
				if (pass) checkLayer(hit==bool(answer[i]));
				else answer[i] = hit;
			}
			const auto elapsed = std::chrono::steady_clock::now()-start;
			if (frame>=8) samples[fast].push_back(std::chrono::duration<double,std::micro>(elapsed).count());
		}
	}
	for (auto &times : samples) {
		std::sort(times.begin(),times.end());
		std::printf("%zu segments, us p50 %.3f p95 %.3f max %.3f\n",rays.size(),times[128],times[243],times.back());
	}
}

static void testReceiver()
{
	using namespace ReceiverRect;
	const Lamp lamp{{0,0,0},{0,0,1},{1,0,0},{0,1,0},{1,1,1},1,1,10,100,4,2};
	{
		vec3_t edge{320,0,0}, inside{319.99f,0,0}, behind{0,0,-1};
		checkLayer(!mayContribute({lamp},edge) && mayContribute({lamp},inside));
		// Even behind an emitter, a baked corner may need subtraction.
		checkLayer(mayContribute({lamp},behind));
		auto broad = lamp;
		broad.radius = 512;
		checkLayer(mayContribute({lamp,broad},edge));
		checkLayer(!mayContribute(std::vector<Lamp>(8,lamp),edge));
		checkLayer(mayContribute(std::vector<Lamp>(9,lamp),edge));
	}
	GridOcclusion::Mesh mesh;
	const V center{0,0,1};
	Integral open{lamp,mesh};
	open.project(center,1,true);
	// The square covers exactly one sixth of the unit sphere.
	checkLayer(fabs(open.bands[0]-.2820947918*10*(1-1e-8)*(1-1e-8)*2*acos(-1.)/3)<1e-7);
	vec3_t p{0,0,1}, a{0,0,2}, b{0,0,3};
	Stencil stencil, child;
	stencil.add(a,.5f);
	child.add(b,.75f);
	stencil.mix(.75f,child,.5f);
	Integral baked{lamp,mesh};
	baked.project({0,0,2},.375,false);
	baked.project({0,0,3},.375,false);
	for (int split : {1,2}) {
		float sum[9][3]{}, residual[9][3]{};
		sum[0][0] = residual[0][0] = float(1+baked.bands[0]);
		checkLayer(apply({lamp},mesh,stencil,p,.75f,sum,residual,split)==1);
		checkLayer(fabs(sum[0][0]-1-.75*open.bands[0])<1e-6);
		checkLayer(fabs(residual[0][0]-(split==2 ? 1+baked.bands[0] : sum[0][0]))<1e-6);
	}
	mesh.triangles.push_back({-8,-8,.5f,8,-8,.5f,0,8,.5f});
	mesh.build(0,1);
	Integral shadow{lamp,mesh};
	shadow.project(center,1,true);
	checkLayer(shadow.bands[0]==0);
	GridOcclusion::Mesh sky;
	sky.triangles.push_back({-8,-8,0,8,-8,0,0,8,0});
	sky.build(0,1);
	checkLayer(seesSky(sky,sky,center,{0,0,-1}));
	checkLayer(!seesSky(mesh,sky,center,{0,0,-1}));
	checkLayer(!seesSky(sky,sky,center,{0,0,1}));
	// Half the narrow dimension is occluded. A single central row
	// incorrectly classifies the whole strip as either open or blocked.
	Lamp strip = lamp;
	strip.h = .04;
	GridOcclusion::Mesh half;
	half.triangles.push_back({-8,0,.5f,8,0,.5f,0,8,.5f});
	half.build(0,1);
	Integral partial{strip,half};
	Cache cache(1);
	accumulate(partial,center,.25,true,&cache);
	accumulate(partial,center,.75,true,&cache);
	GridOcclusion::Mesh empty;
	Integral whole{strip,empty};
	whole.project(center,1,true);
	checkLayer(fabs(2*partial.bands[0]-whole.bands[0])<1e-9);
	Integral legacy{strip,half}, cached{strip,half};
	legacy.project(center,1,false);
	accumulate(cached,center,1,false,&cache);
	checkLayer(legacy.bands==cached.bands);

	{
		Reconstruction slot;
		Stencil accepted;
		float pos[3]{1,2,3};
		accepted.add(pos,.5f);
		int calls = 0;
		auto query = [&](float support, double dz, float dc, float rest, bool split) {
			Reconstruction::SH incoming{}, residual{};
			incoming[0][0] = dc;
			residual[0][1] = rest;
			Height h;
			h.dz = dz;
			int used = slot.evaluate(pos,support,accepted,h,incoming,split ? residual : nullptr,[&]() {
				++calls;
				incoming[8][2] = 7;
				if (split) residual[5][1] = 3;
				h.delta[1] = -2;
				return 4;
			});
			checkLayer(used==4 && h.delta[1]==-2 && incoming[8][2]==7 && (!split || residual[5][1]==3));
		};
		query(.5f,8,1,0,true);
		query(.5f,8,1,0,true);
		checkLayer(calls==1);
		accepted.entries[0].end[2] += .001;
		query(.5f,8,1,0,true);
		accepted.entries[0].weight = .4f;
		query(.5f,8,1,0,true);
		query(.4f,8,1,0,true);
		query(.4f,9,1,0,true);
		query(.4f,9,2,0,true);
		query(.4f,9,2,1,true);
		query(.4f,9,2,1,false);
		pos[0] += .01f;
		query(.4f,9,2,1,false);
		checkLayer(calls==9);
	}

	// The outer band reconstructs area4, without changing the integral
	// outside the old adaptive radius or retaining a stale corner.
	vec3_t outer{0,0,6};
	float field[9][3]{};
	for (int j=0;j<9;++j) field[j][0] = float(baked.bands[j]);
	Integral expected{lamp,empty};
	expected.project({0,0,6},.75,false);
	checkLayer(apply({lamp},empty,stencil,outer,.75f,field,nullptr,-1)==1);
	for (int j=0;j<9;++j) checkLayer(fabs(field[j][0]-expected.bands[j])<1e-6);
	Cache set(4);
	for (int i=0;i<32;++i) {
		const V position{.125*(i%5),.2*(i%3),1.};
		Integral direct{strip,half}, reuse{strip,half};
		direct.project(position,1,i%2!=0);
		accumulate(reuse,position,1,i%2!=0,&set);
		checkLayer(direct.bands==reuse.bands);
	}
	// Surface tags must follow triangles across BVH partitions.
	GridOcclusion::Mesh tagged;
	for (int i : {5,1,3,2,4,0}) {
		float x = float(i*4);
		tagged.triangles.push_back({x,0,0,x+2,0,0,x,2,0});
		tagged.surface.push_back(static_cast<unsigned char>(i));
	}
	tagged.build(0,tagged.triangles.size());
	for (int i=0;i<6;++i) {
		double distance;
		size_t face;
		checkLayer(tagged.segment({4.*i+.5,.5,1},{0,0,-2},&distance,&face));
		checkLayer(distance==.5 && tagged.surface[face]==i);
	}
	// No first bounce off sky. An opaque plane with zero reflectance
	// contributes nothing at the very same position.
	Transport transport;
	transport.records.resize(1);
	LightScene::Snapshot scene;
	scene.domeColorY1.x=1;
	scene.diffuseHorizontalLux=1000;
	SunEdge sun{};
	sky.surface.push_back(32);
	checkLayer(transport.sample({0,0,-1},sky,sun,scene)[0][0]>0);
	sky.surface[0]=0;
	checkLayer(transport.sample({0,0,-2},sky,sun,scene)[0][0]==0);
}

static void testRect()
{
	testReceiver();
	Grid g;
	world_t w{};
	Cell cell{};
	cell.cores = 1u<<13;
	g.layer.depth = 7;
	g.split.resize(8);
	auto &a = g.rectangle;
	a.source = 2;
	a.center = {.5,.5,0};
	a.normal = {0,0,1};
	a.right = {1,0,0};
	a.up = {0,1,0};
	a.rgb = {1,1,1};
	a.w = a.h = 1;
	a.luminance = 10;
	a.range = 100;
	for (int i=0;i<3;++i) {
		w.lightGridBounds[i] = 2;
		w.lightGridSize[i] = 64;
	}
	for (int i=0;i<8;++i) {
		cell.corner[i] = -1-i;
		g.nodes[i].sh[0][0] = 10;
		g.split[i].sh[0][0] = 7;
		RectGrid::Record r{};
		r.index = i;
		r.direct.sh[0][0] = 4;
		a.nodes.push_back(r);
	}
	g.layer.cells[6].push_back(cell);
	vec3_t p{.5f,.5f,.5f};
	ObjectResidual receiver{};
	checkLayer(RectGrid::evaluate(a,p,receiver)==1 && receiver.sh[0][0]>0);
	for (int source : {1,2}) {
		g.source = source;
		float sum[9][3]{}, residual[9][3]{}, total = 1;
		refine(g,w,p,sum,total,false,residual);
		checkLayer(fabs(sum[0][0]-(6+receiver.sh[0][0]))<1e-5);
		checkLayer(fabs(residual[0][0]-(source==2 ? 7 : 3+receiver.sh[0][0]))<1e-5);
	}
	a.triangles.push_back({-10,-10,.3f,10,-10,.3f,0,10,.3f});
	ObjectResidual blocked{};
	checkLayer(RectGrid::evaluate(a,p,blocked)==1 && blocked.sh[0][0]==0);
	a.triangles.clear();
	p[2] = -.5f;
	checkLayer(RectGrid::evaluate(a,p,blocked)==1 && blocked.sh[0][0]==0);
	p[2] = 6;
	checkLayer(RectGrid::evaluate(a,p,blocked)==.5f);
	p[2] = 8;
	checkLayer(RectGrid::evaluate(a,p,blocked)==0);
}

static void testRecovery()
{
	Grid g;
	world_t w;
	Cell cell{};
	cell.lo = {88,88,88};
	cell.cores = 1u<<13;
	g.layer.cells[3].push_back(cell);
	for (int x : {88,96,104}) {
		Extra node{};
		node.q = {x,88,88};
		node.end[0] = x == 96 ? 97.f : float(x);
		node.end[1] = node.end[2] = 88;
		node.sh[0][0] = x == 88 ? 3.f : 100.f;
		g.layer.nodes.push_back(node);
	}
	g.split.resize(g.nodes.size()+3);
	g.split[g.nodes.size()].sh[0][0] = 2;
	const float p[] = {92,89,89};
	float sum[9][3]{}, residual[9][3]{}, total = 0;
	wall = true;
	refine(g,w,p,sum,total,false);
	checkLayer(total == 0);
	refine(g,w,p,sum,total,false,residual,false,nullptr,true);
	checkLayer(total >= .25f && fabs(sum[0][0]/total-3)<1e-5 && residual[0][0]/total==2);
	traceCount = 0;
	refine(g,w,p,sum,total,false,nullptr,false,nullptr,true);
	checkLayer(traceCount == 0);
	// The sparse FX layer must reuse the accepted samples, including the
	// shadow-side rejection, without adding any visibility traces.
	g.fx.pages.resize(1);
	g.fx.insert(g.nodes.size(), g.split[g.nodes.size()]);
	FxGridBlend fx;
	total = 0;
	traceCount = 0;
	refine(g,w,p,sum,total,false,residual,false,nullptr,true);
	const int withoutFx = traceCount;
	total = 0;
	traceCount = 0;
	refine(g,w,p,sum,total,false,residual,false,nullptr,true,false,nullptr,nullptr,&fx);
	checkLayer(total >= .25f && fx.sh[0][0] == residual[0][0] && traceCount == withoutFx);
	// Two overlapping live lights share the front probe. A third lies
	// behind the same wall that rejected the reflected-light sample.
	FxGridLiveNodes live;
	const uint32_t first = uint32_t(g.nodes.size());
	live[first].sh[0][0] = 3;
	live[first].owners = (1u << 2) | (1u << 31);
	live[first+1].sh[0][0] = 100;
	live[first+1].owners = 1u << 4;
	FxGridBlend combined(&live);
	total = 0;
	traceCount = 0;
	refine(g,w,p,sum,total,false,residual,false,nullptr,true,false,nullptr,nullptr,&combined);
	checkLayer(total >= .25f && combined.stationary && combined.owners == live[first].owners);
	checkLayer(fabs(combined.sh[0][0]/total-5.f)<1e-6 && traceCount == withoutFx);
	FxGridBlend child(&live);
	child.owners = 1u << 4;
	combined.mix(0.f, 1.f, child);
	checkLayer(!combined.stationary && combined.owners == child.owners);
	blockedEnds.push_back({88,88,88});
	total = 0;
	refine(g,w,p,sum,total,false,nullptr,false,nullptr,true);
	checkLayer(total == 0);
	blockedEnds.clear();
	// The shifted corner behind the wall is also in the radial stencil.
	// Reuse its blocked result, but do not retain it for a new query.
	g.layer.cells[3].front().corner[1] = 2;
	traceCount = 0;
	refine(g,w,p,sum,total,false,nullptr,false,nullptr,true);
	const int baseline = traceCount;
	const float saved = total;
	checkLayer(total >= .25f && fabs(sum[0][0]/total-3)<1e-5);
	total = 0;
	traceCount = 0;
	refine(g,w,p,sum,total,false,nullptr,false,nullptr,true,true);
	checkLayer(traceCount == baseline-1 && total == saved && fabs(sum[0][0]/total-3)<1e-5);
	// Changing the receiver within one stencil must change its weights.
	g.layer.search.resize(g.layer.depth);
	enableSearchCache = true;
	total = 0;
	refine(g,w,p,sum,total,false,nullptr,false,nullptr,true,true);
	checkLayer(g.layer.search[3].valid && total == saved);
	const float moved[] = {93,89,89};
	total = 0;
	refine(g,w,moved,sum,total,false,nullptr,false,nullptr,true,true);
	const float warm = total;
	enableSearchCache = false;
	total = 0;
	refine(g,w,moved,sum,total,false,nullptr,false,nullptr,true,true);
	checkLayer(warm == total && warm != saved && total >= .25f);
	enableSearchCache = true;
	blockedEnds.push_back({88,88,88});
	total = 0;
	refine(g,w,p,sum,total,false,nullptr,false,nullptr,true,true);
	checkLayer(total == 0);
	enableSearchCache = false;
	g.layer.cells[3].front().corner[1] = 0;
	blockedEnds.clear();
	wall = false;
	g.layer.reserveOnly = g.layer.detail = true;
	g.layer.depth = 5;
	cell.corner[0] = 1;
	g.layer.cells[4].push_back(cell);
	const float q[] = {89,89,89};
	total = 1;
	sum[0][0] = 7;
	refine(g,w,q,sum,total,false,nullptr,false,nullptr,true);
	checkLayer(total == 1 && sum[0][0] == 7);
	total = 0;
	refine(g,w,q,sum,total,false,nullptr,false,nullptr,true);
	checkLayer(total >= .25f && sum[0][0]/total == 3);
}

int main(int argc, char **argv)
{
	testEmptyStyles();
	if (argc==4 && std::string(argv[1])=="--occlusion-bench") {
		benchOcclusion(argv[2],argv[3]);
		return 0;
	}
	if (argc==4 && std::string(argv[1])=="--occlusion") {
		verifyOcclusion(argv[2],argv[3]);
		return 0;
	}
	if (argc==2 && std::string(argv[1])=="--recovery") { testRecovery(); return 0; }
	if (argc==2 && std::string(argv[1])=="--rect") { testRect(); testOcclusion(); return 0; }
	if (argc < 2 || argc > 4) return 2;
	const std::string root = std::string(argv[1])+"/";
	const auto meta = readFile(root+"grid.json", 4096, false);
	LightScene::Snapshot s{};
	s.world.bspSha256 = LightScene::Hash("bsp", 3);
	s.sha256 = LightScene::Hash("scene", 5);
	world_t w;
	Grid g;
	if (argc >= 3 && std::string(argv[2]) != "edge") {
		// Replay independently traced rays against the actual serialized map layer.
		std::ifstream input(argv[2]);
		size_t count, queries;
		checkLayer(bool(input >> s.world.bspSha256 >> s.sha256 >> count >> queries));
		size_t extent = 1;
		for (int j = 0; j < 3; ++j) {
			checkLayer(bool(input >> w.lightGridOrigin[j] >> w.lightGridSize[j] >> w.lightGridBounds[j]));
			extent *= w.lightGridBounds[j];
		}
		const bool benchmark = argc == 4 && std::string(argv[3]) == "bench";
		if (benchmark || (argc == 4 && std::string(argv[3]) == "full")) {
			// Use the real x-fast lookup, including missing and relocated corners.
			std::vector<int> lookup(extent, -1);
			std::ifstream nodes(root+"grid.bin", std::ios::binary);
			std::ifstream pos(root+"grid.pos", std::ios::binary);
			g.nodes.resize(count);
			g.positions.resize(count);
			for (size_t i = 0; i < count; ++i) {
				unsigned id, reason;
				nodes.read(reinterpret_cast<char *>(&id), 4);
				nodes.read(reinterpret_cast<char *>(g.nodes[i].sh), 108);
				pos.read(reinterpret_cast<char *>(g.positions[i].delta), 12);
				pos.read(reinterpret_cast<char *>(&reason), 4);
				checkLayer(nodes && pos && id < extent && lookup[id] == -1);
				lookup[id] = int(i);
			}
			const auto base = LightScene::Hash(meta.data(), meta.size());
			bool sparse = false;
			for (float h : w.lightGridSize) sparse |= int(h)%64 != 0;
			if (sparse) {
				bool rejected = false;
				try { loadLayer(root, base, s, w, lookup, count); }
				catch (const std::exception &) { rejected = true; }
				checkLayer(rejected);
			}
			g.layer = loadLayer(root, base, s, w, lookup, count, true, false, true, true, true,
				std::string(meta.begin(), meta.end()).find(stripRule) != std::string::npos);
			if (g.layer.scale > 1) {
				bool rejected = false;
				try { loadLayer(root, base, s, w, lookup, count, true, false, true, true); }
				catch (const std::exception &) { rejected = true; }
				checkLayer(rejected);
			}
			if (g.layer.detail) {
				bool rejected = false;
				try { loadLayer(root, base, s, w, lookup, count, true, false, true); }
				catch (const std::exception &) { rejected = true; }
				checkLayer(rejected);
			}
			for (size_t i = 0; i < queries; ++i) {
				vec3_t p;
				float sum[9][3]{}, total;
				checkLayer(bool(input >> p[0] >> p[1] >> p[2] >> total));
				for (auto &band : sum)
					for (auto &v : band) checkLayer(bool(input >> v));
				unsigned n;
				checkLayer(bool(input >> n) && n <= 72);
				blockedEnds.resize(n);
				for (auto &end : blockedEnds)
					checkLayer(bool(input >> end[0] >> end[1] >> end[2]));
				if (benchmark) {
					using Clock = std::chrono::steady_clock;
					const unsigned hits = g.refined;
					const auto start = Clock::now();
					float checksum = 0;
					for (int j = 0; j < 64; ++j) {
						float copy[9][3], weight = total;
						std::memcpy(copy, sum, sizeof(copy));
						refine(g, w, p, copy, weight, false);
						checksum += copy[0][0] + weight;
					}
					const double us = std::chrono::duration<double, std::micro>(Clock::now()-start).count();
					std::printf("%u %.6f %.9g\n", g.refined-hits, us/64, checksum);
					continue;
				}
				ri.selected = -2;
				refine(g, w, p, sum, total, true);
				std::printf("%g %.9g", ri.selected, total);
				for (auto &band : sum)
					for (auto v : band) std::printf(" %.9g", total >= .25f ? v/total : 0.f);
				std::printf("\n");
			}
			return 0;
		}
		g.layer = loadLayer(root, LightScene::Hash(meta.data(), meta.size()), s, w,
							std::vector<int>(extent, -1), count, true, argc == 4,
							argc == 4 && std::string(argv[3]) == "sparse-area");
		if (argc == 4) checkLayer(g.layer.sun.area);
		checkLayer(queries > 0 && !g.layer.sun.offsets.empty());
		for (size_t i = 0; i < queries; ++i) {
			vec3_t p;
			Point key;
			int mask;
			checkLayer(bool(input >> key[0] >> key[1] >> key[2] >> p[0] >> p[1] >> p[2] >> mask));
			const auto &cells = g.layer.cells[3];
			auto it = std::lower_bound(cells.begin(), cells.end(), key,
				[](const Cell &c, const Point &q) { return c.lo < q; });
			checkLayer(it != cells.end() && it->lo == key);
			if (argc == 4) {
				double reference;
				checkLayer(bool(input >> reference));
				const float area = SunArea::coverage(g.layer.sun, it-cells.begin(), p);
				std::printf("%zu %.9g %.9g\n", i, area, reference);
				if (area < 0 || fabs(area-reference) > .01) return 4;
			}
			for (int j = 0; j < 4; ++j) {
				const bool sky = sunHitSky(g.layer.sun, it-cells.begin(), p, g.layer.sun.rays[j]);
				if (sky != bool(mask & (1<<j))) return 3;
			}
		}
		return 0;
	}
	const auto baseHash = LightScene::Hash(meta.data(), meta.size());
	g.layer = loadLayer(root, baseHash, s, w, {0,1,2,3,4,5,6,7}, 8);
	testSplit(g, s, baseHash, w);
	testSparsePair(g, s, baseHash, w);
	auto sample = [&](float x, float expected) {
		vec3_t p{x,96,96};
		float sum[9][3]{{1}}, support = 1;
		refine(g,w,p,sum,support,false);
		checkLayer(fabs(sum[0][0]/support-expected) < 1e-5f);
	};
	if (argc == 3) {
		// Cvar off keeps ordinary interpolation for a file with edge data.
		sample(99, 3.75f);
		g.layer = loadLayer(root, LightScene::Hash(meta.data(), meta.size()), s, w,
							{0,1,2,3,4,5,6,7}, 8, true);
		sample(88, 1);
		sample(92, 2);
		sample(99, 3);
		sample(101, 5);
		testSolarCorrection(g, w);
		sample(108, 3);
		sample(112, 1);
		// Analytic circular segment against x=100 at distance 29. Include
		// a duplicate blocker and a duplicate sky face to catch double counts.
		auto &sun = g.layer.sun;
		sun.basis[0][2] = 1;
		sun.basis[1][0] = sun.basis[2][1] = 1./29.;
		sun.area = true;
		sample(99, 3);
		sample(100, 4);
		sample(101, 5);
		sun.offsets = {0,5};
		sun.refs = {0,1,2,1,0};
		for (int i = -100; i <= 100; ++i) {
			vec3_t p{100.f+i*.01f,96,96};
			const double x = p[0]-100.;
			const double expected = (acos(-x)+x*sqrt(1-x*x))/3.141592653589793;
			checkLayer(fabs(SunArea::coverage(sun,0,p)-expected) < 1e-6);
		}
		// x+y >= 1.6 in disk space intersects the square, but misses the disk.
		// More than 64 of these triangles must not hide a true half-disk.
		vec3_t center{100,96,96};
		SunTriangle corner{};
		corner.v[0][0] = 100.6f; corner.v[0][1] = 97;
		corner.v[1][0] = 101; corner.v[1][1] = 96.6f;
		corner.v[2][0] = 101; corner.v[2][1] = 97;
		for (auto &v : corner.v) v[2] = 125;
		SunArea::Face face;
		checkLayer(SunArea::project(sun,corner,center,face) && SunArea::outsideDisk(face));
		sun.triangles.push_back(corner);
		sun.refs.insert(sun.refs.begin(), 67, unsigned(sun.triangles.size()-1));
		sun.offsets[1] = unsigned(sun.refs.size());
		checkLayer(fabs(SunArea::coverage(sun,0,center)-.5) < 1e-6);
		return 0;
	}
	checkLayer(g.layer.nodes.size() == 63);
	for (int i=0; i<=6; ++i) sample(float(i*32), 1.f+std::min(2,std::min(i,6-i)));
	wall = true;
	for (auto &node : g.layer.nodes) node.sh[0][0] = node.end[0] > 96 ? 20 : 2;
	sample(95,2);
	sample(97,20);
	checkLayer(g.blocked > 0);
	return 0;
}
