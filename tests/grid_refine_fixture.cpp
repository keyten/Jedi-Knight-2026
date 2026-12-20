// Exercise the renderer's loader and interpolator with the generated 08A fixture.
// Only VFS, trace results and renderer PODs are supplied by this test.
#include <algorithm>
#include <array>
#include <climits>
#include <cmath>
#include <cstring>
#include <fstream>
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
	if (argc != 2) return 2;
	const std::string root = std::string(argv[1])+"/";
	const auto meta = readFile(root+"grid.json", 4096, false);
	LightScene::Snapshot s{};
	s.world.bspSha256 = LightScene::Hash("bsp", 3);
	s.sha256 = LightScene::Hash("scene", 5);
	world_t w;
	Grid g;
	g.layer = loadLayer(root, LightScene::Hash(meta.data(), meta.size()), s, w, {0,1,2,3,4,5,6,7}, 8);
	checkLayer(g.layer.nodes.size() == 63);
	auto sample = [&](float x, float expected) {
		vec3_t p{x,96,96};
		float sum[9][3]{{1}}, support = 1;
		refine(g,w,p,sum,support,false);
		checkLayer(fabs(sum[0][0]/support-expected) < 1e-5f);
	};
	for (int i=0; i<=6; ++i) sample(float(i*32), 1.f+std::min(2,std::min(i,6-i)));
	wall = true;
	for (auto &node : g.layer.nodes) node.sh[0][0] = node.end[0] > 96 ? 20 : 2;
	sample(95,2);
	sample(97,20);
	checkLayer(g.blocked > 0);
	return 0;
}
