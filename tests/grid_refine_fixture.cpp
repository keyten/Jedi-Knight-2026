// Exercise the renderer's loader and interpolator with the generated 08A fixture.
// Only VFS, trace results and renderer PODs are supplied by this test.
#include <algorithm>
#include <array>
#include <climits>
#include <cmath>
#include <cstring>
#include <fstream>
#include <cstdio>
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

struct Grid {
	Layer layer;
	Extra nodes[8]{};
	struct { vec3_t delta; } positions[8]{};
	unsigned blocked = 0, refined = 0;
};
enum { PRINT_ALL };
static struct { void Printf(int, const char *, ...) {} } ri;
static bool wall;
struct Trace { bool startsolid, allsolid; float fraction; };
static Trace visibility(const float *p, const float *q)
{
	return {false, false, wall && (p[0]-96)*(q[0]-96) < 0 ? .5f : 1.f};
}
#include "tr_lightscene_refine_sample.inc"

int main(int argc, char **argv)
{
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
		g.layer = loadLayer(root, LightScene::Hash(meta.data(), meta.size()), s, w,
							std::vector<int>(extent, -1), count, true, argc == 4);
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
	g.layer = loadLayer(root, LightScene::Hash(meta.data(), meta.size()), s, w, {0,1,2,3,4,5,6,7}, 8);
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
