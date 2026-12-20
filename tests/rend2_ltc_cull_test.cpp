#include "tr_ltc_history.h"

#include <cstdio>
#include <random>

using namespace Rend2Ltc;

static int failures = 0;

static void Check(bool condition, const char *description)
{
	if (!condition)
	{
		std::fprintf(stderr, "%s\n", description);
		++failures;
	}
}

static View Camera(float x, float y, float z, float direction = 1.0f)
{
	const float s = 0.70710678f;
	View view = {};
	view.origin = {x, y, z};
	view.numPlanes = 6;
	view.distance = 1800.0f;
	view.planes = {{
		{{s * direction, s, 0.0f}, 0.0f},
		{{s * direction, -s, 0.0f}, 0.0f},
		{{s * direction, 0.0f, s}, 0.0f},
		{{s * direction, 0.0f, -s}, 0.0f},
		{{direction, 0.0f, 0.0f}, 0.0f},
		{{-direction, 0.0f, 0.0f}, -1024.0f},
	}};
	for (Plane& plane : view.planes)
		plane.distance += Dot(plane.normal, view.origin);
	return view;
}

static bool Visible(const Influence& light, const View& view)
{
	return light.Touches(view, light.DistanceSqToEmitter(view.origin));
}

int main()
{
	SelectionHistory<2> history[3];
	const Vec3 eye = {}, axis = {1,0,0};
	history[0].save(10, 64, eye, axis, 80, 55, {{-2,8},{-1,3}});
	Check(history[0].continuous(11,64,{32,0,0},axis,80,55), "Short motion keeps history");
	Check(!history[0].continuous(11,64,{128,0,0},axis,80,55), "Teleport loses history");
	Check(!history[0].continuous(11,64,eye,{0,1,0},80,55), "Cut loses history");
	Check(!history[0].continuous(11,63,eye,axis,80,55), "Profile change loses history");
	Check(!history[0].continuous(11,64,eye,axis,70,55), "Zoom loses history");
	Check(!history[0].continuous(12,64,eye,axis,80,55), "Skipped view loses history");
	Check(!history[1].continuous(11,64,eye,axis,80,55), "Sky cannot reuse main history");
	Check(history[0].bonus(3) > 1 && history[2].bonus(3) == 1, "Portal history is independent");
	Check(1.f * history[0].bonus(8) > 1.05f, "Bonus holds a near tie");
	history[0].save(11, 64, eye, axis, 80, 55, {{-1.05f,4}});
	Check(history[0].bonus(8) == 1.f, "Unbiased replacement ends the bonus");
	history[0].count = 0;
	Check(!history[0].continuous(12,64,eye,axis,80,55), "Publication reset invalidates slots");
	const View main = Camera(0.0f, 0.0f, 0.0f);
	const Vec3 left = {0.0f, 1.0f, 0.0f};
	const Vec3 up = {0.0f, 0.0f, 1.0f};
	const Influence edge = {{120.0f, 156.0f, 0.0f}, left, up, 20.0f, 4.0f, 16.0f, 320.0f, 320.0f};
	Check(Visible(edge, main), "An offscreen emitter whose influence reaches across the edge is visible");
	const Influence behind = {{-64.0f, 0.0f, 0.0f}, left, up, 20.0f, 4.0f, 16.0f, 320.0f, 320.0f};
	Check(!Visible(behind, main), "A light wholly behind the camera is rejected");
	const Influence far = {{1120.0f, 0.0f, 0.0f}, left, up, 20.0f, 4.0f, 16.0f, 320.0f, 320.0f};
	Check(!Visible(far, main), "A light wholly past the far plane is rejected");
	View nearby = main;
	nearby.distance = 32.0f;
	Check(!Visible(edge, nearby), "A tighter radial cap rejects the offscreen emitter");
	Check(Visible(behind, Camera(0.0f, 0.0f, 0.0f, -1.0f)),
		"A reflected camera can retain a light behind the primary camera");

	std::vector<Influence> lights = {edge, behind, far};
	std::mt19937 rng(91);
	std::uniform_real_distribution<float> position(-8000.0f, 8000.0f);
	std::uniform_real_distribution<float> width(1.0f, 512.0f);
	std::uniform_real_distribution<float> reach(16.0f, 1200.0f);
	std::uniform_real_distribution<float> angle(-3.14f, 3.14f);
	std::uniform_real_distribution<float> power(1.0f, 400.0f);
	while (lights.size() < 28046)
	{
		const float rotation = angle(rng);
		const Vec3 right = {std::cos(rotation), std::sin(rotation), 0.0f};
		const float w = width(rng), h = width(rng);
		const float area = 4.0f * w * h;
		lights.push_back({{position(rng), position(rng), position(rng)}, right, up,
			w, lights.size() % 3 == 0 ? 0.0f : h, reach(rng), area * power(rng), area});
	}
	LightTree tree;
	tree.Build(lights);
	for (int i = 0; i < 64; ++i)
	{
		const View view = i == 0 ? main : Camera(position(rng), position(rng), position(rng),
			i % 2 == 0 ? 1.0f : -1.0f);
		std::vector<int> expected, actual;
		for (int light = 0; light < static_cast<int>(lights.size()); ++light)
			if (Visible(lights[light], view))
				expected.push_back(light);
		tree.Query(view, [&](int light) {
			if (Visible(lights[light], view))
				actual.push_back(light);
		}, [] { return 0.0f; });
		std::sort(actual.begin(), actual.end());
		Check(actual == expected, "The tree and linear scan must retain the same light IDs");

		const std::size_t budget = 1u << (i % 7);
		auto rank = [&](int light) -> Rank {
			const Influence& source = lights[light];
			return {-source.Importance(source.DistanceSqToEmitter(view.origin), light % 5 == 0), light};
		};
		std::vector<Rank> reference, best;
		for (int light : expected)
			reference.push_back(rank(light));
		std::sort(reference.begin(), reference.end());
		reference.resize(std::min(budget, reference.size()));
		tree.Query(view, [&](int light) {
			if (Visible(lights[light], view))
				KeepBest(best, rank(light), budget);
		}, [&] { return best.size() == budget ? -best.front().first : 0.0f; });
		std::sort_heap(best.begin(), best.end());
		Check(best == reference, "Importance pruning must keep the same ranked lights and tie order");
	}
	tree.Clear();
	int visited = 0;
	tree.Query(main, [&](int) { ++visited; }, [] { return 0.0f; });
	Check(visited == 0, "Clearing the map removes its light bounds");
	return failures ? 1 : 0;
}
