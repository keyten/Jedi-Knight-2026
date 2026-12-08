// Standalone regression of production SH/area math and production BVH visibility.
#include "tr_emitter_probe_math.h"
#include "tr_rtbvh.h"
#include <cstdio>
#include <cstring>
#include <limits>
static int checks, failures;
static void Check(bool ok, const char *name)
{
	++checks;
	if (!ok)
	{
		++failures;
		std::printf("FAIL %s\n", name);
	}
}
static void Integrate(float out[3][4], const float *receiver, const float *center, int side,
					  const rtBvh_t *bvh = nullptr, const rtTri_t *tris = nullptr)
{
	const float right[3] = {1, 0, 0}, up[3] = {0, -1, 0}, rgb[3] = {1, .5f, .25f};
	for (int y = 0; y < side; ++y)
		for (int x = 0; x < side; ++x)
		{
			EmitterProbe::Sample s;
			if (!EmitterProbe::RectangleSample(center, right, up, 8, 8, false, receiver, x, y, side,
											   s))
				continue;
			if (bvh)
			{
				float delta[3];
				for (int k = 0; k < 3; ++k)
					delta[k] = s.point[k] - receiver[k];
				float length = EmitterProbe::Normalize(delta);
				if (RtBvh_AnyHit(bvh->nodes.data(), (int)bvh->nodes.size(), tris, receiver, delta,
								 .5f, length - .5f, nullptr))
					continue;
			}
			EmitterProbe::Add(out, rgb, s.direction, s.solidAngle, 1);
		}
}
int main()
{
	using namespace EmitterProbe;
	Check(Eligible(64, .25f, 64, .02f, 16), "inclusive area/intensity/power boundary");
	Check(!Eligible(1, 1000, 64, .02f, 16), "tiny brilliant emitter cannot buy shadows with power");
	Check(!Eligible(1000000, .001f, 64, .02f, 16),
		  "large dim emitter cannot buy shadows with area");
	Check(!Eligible(64, .1f, 64, .02f, 16), "independent minimum power");
	Check(!Eligible(64, std::numeric_limits<float>::quiet_NaN(), 64, .02f, 16),
		  "nonfinite intensity rejected");
	const float receiver[3] = {0, 0, 0}, center[3] = {0, 0, 16}, front[3] = {0, 0, 1},
				back[3] = {0, 0, -1};
	float sh[3][4] = {};
	Integrate(sh, receiver, center, 4);
	float exact = 4 * std::atan(64.0f / (16 * std::sqrt(16.0f * 16 + 128)));
	Check(std::fabs(sh[0][3] - exact / (4 * Pi)) < 1e-6f,
		  "integrated rectangle C0 matches analytic solid angle");
	Check(std::fabs(sh[1][3] - .5f * sh[0][3]) < 1e-6f &&
			  std::fabs(sh[2][3] - .25f * sh[0][3]) < 1e-6f,
		  "RGB channels preserve radiance ratios");
	Check(Evaluate(sh[0], front) > 0 && Evaluate(sh[0], back) == 0,
		  "SH shades material orientation without a specular pseudo-light");
	float coarse[3][4] = {}, fine[3][4] = {};
	Integrate(coarse, receiver, center, 2);
	Integrate(fine, receiver, center, 8);
	Check(std::fabs(coarse[0][3] - fine[0][3]) < 1e-6f,
		  "changing integration budget preserves source solid angle");
	float moved[3] = {32, 0, 16}, motion[3][4] = {};
	Integrate(motion, receiver, moved, 4);
	Check(motion[0][0] > 0, "moving light updates SH direction");
	float movedReceiver[3] = {32, 0, 0}, receiverSH[3][4] = {};
	Integrate(receiverSH, movedReceiver, center, 4);
	Check(receiverSH[0][0] < 0, "moving receiver updates SH direction");
	float above[3] = {0, 0, 32}, dark[3][4] = {};
	Integrate(dark, above, center, 4);
	Check(dark[0][3] == 0, "one-sided source does not illuminate its rear hemisphere");
	Check(RangeFade(0, 128) == 1 && RangeFade(128, 128) == 0 && RangeFade(256, 128) == 0,
		  "bounded influence window");
	const float wall[] = {-64, -64, 8, 64, -64, 8, 64, 64, 8, -64, -64, 8, 64, 64, 8, -64, 64, 8};
	rtBvh_t bvh;
	Check(RtBvh_Build(wall, 2, &bvh), "production occluder BVH builds");
	rtTri_t tris[2];
	RtBvh_PackTriangles(&bvh, wall, tris);
	float blocked[3][4] = {};
	Integrate(blocked, receiver, center, 4, &bvh, tris);
	Check(blocked[0][3] == 0, "opaque geometry removes area light before SH projection");
	float openWall[18];
	for (int i = 0; i < 18; ++i)
		openWall[i] = wall[i] + (i % 3 == 0 ? 256 : 0);
	RtBvh_Build(openWall, 2, &bvh);
	RtBvh_PackTriangles(&bvh, openWall, tris);
	float open[3][4] = {};
	Integrate(open, receiver, center, 4, &bvh, tris);
	Check(std::fabs(open[0][3] - sh[0][3]) < 1e-6f,
		  "moving door immediately restores illumination without stale visibility");
	std::printf("Emitter probe tests: %d checks, %d failures\n", checks, failures);
	return failures ? 1 : 0;
}
