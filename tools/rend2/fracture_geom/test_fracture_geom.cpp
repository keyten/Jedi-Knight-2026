// CPU test of the fracture geometry (shared/rd-rend2/tr_fracture_geom.h).
//   g++ -O2 -std=c++17 -I../../../shared/rd-rend2 test_fracture_geom.cpp -o test_fracture_geom
// Checks: the Voronoi cells tile the solid (volumes add up, no cell empty),
// the skin clipped into the cells keeps its area, the inertia of a box matches
// the closed form, the squeezed (wood grain) cells are long along the grain,
// and the contact points stay on the hull.
#include "tr_fracture_geom.h"
#include <cstdio>
#include <cstdlib>
#include <random>

using namespace fracgeom;

static int failures = 0;

static void Check(bool ok, const char *what, double got, double want)
{
	printf("%s %-48s got %.5f want %.5f\n", ok ? "ok  " : "FAIL", what, got, want);
	if (!ok)
		++failures;
}

static Polyhedron MakeBox(V3 mins, V3 maxs)
{
	const int tags[6] = { 0, 1, 2, 3, 4, 5 };
	return Box(mins, maxs, tags);
}

static double SkinArea(const std::vector<Vertex> &poly)
{
	double a = 0.0;
	for (size_t i = 1; i + 1 < poly.size(); ++i)
		a += 0.5 * Length(Cross(poly[i].p - poly[0].p, poly[i + 1].p - poly[0].p));
	return a;
}

// two triangles per box side, outward
static std::vector<SrcTri> BoxSkin(V3 mins, V3 maxs)
{
	std::vector<SrcTri> tris;
	const Polyhedron b = MakeBox(mins, maxs);
	for (const Face &f : b.faces)
	{
		for (int k = 1; k + 1 < 4; ++k)
		{
			SrcTri t;
			const V3 p[3] = { f.pts[0], f.pts[k], f.pts[k + 1] };
			for (int c = 0; c < 3; ++c)
			{
				t.v[c].p = p[c];
				t.v[c].n = Normalize(NewellNormal(f.pts));
				t.v[c].st[0] = p[c].x / 64.0f;
				t.v[c].st[1] = p[c].y / 64.0f;
				t.v[c].t[0] = 1; t.v[c].t[1] = 0; t.v[c].t[2] = 0; t.v[c].t[3] = 1;
			}
			t.shader = 0;
			tris.push_back(t);
		}
	}
	return tris;
}

static void TestTiling(const char *name, V3 mins, V3 maxs, int seeds, const Squeeze *sq, unsigned seed)
{
	std::mt19937 rng(seed);
	std::uniform_real_distribution<float> ux(mins.x, maxs.x), uy(mins.y, maxs.y), uz(mins.z, maxs.z);
	Polyhedron hull = MakeBox(mins, maxs);
	std::vector<V3> pts;
	for (int i = 0; i < seeds; ++i)
		pts.push_back(MakeV3(ux(rng), uy(rng), uz(rng)));
	std::vector<SrcTri> skin = BoxSkin(mins, maxs);
	double skinArea = 0.0;
	for (const SrcTri &t : skin)
		skinArea += 0.5 * Length(Cross(t.v[1].p - t.v[0].p, t.v[2].p - t.v[0].p));
	if (sq)
	{
		for (Face &f : hull.faces)
			for (V3 &p : f.pts)
				p = sq->To(p);
		for (V3 &p : pts)
			p = sq->To(p);
		for (SrcTri &t : skin)
			for (int c = 0; c < 3; ++c)
				t.v[c].p = sq->To(t.v[c].p);
	}
	const V3 size = maxs - mins;
	const double volume = (double)size.x * size.y * size.z;
	double sumVol = 0.0, sumSkin = 0.0;
	int empty = 0;
	double longAlong = 0.0, longAcross = 0.0;
	const float eps = 1e-4f * Length(size);
	for (size_t i = 0; i < pts.size(); ++i)
	{
		Polyhedron cell;
		if (!VoronoiCell(hull, pts, i, eps, cell))
		{
			++empty;
			continue;
		}
		std::vector<Plane> cuts;
		for (const Face &f : cell.faces)
		{
			if (f.tag != FACE_CUT)
				continue;
			Plane pl;
			pl.n = Normalize(NewellNormal(f.pts));
			pl.d = Dot(pl.n, f.pts[0]);
			cuts.push_back(pl);
		}
		std::vector<Vertex> out;
		for (const SrcTri &t : skin)
		{
			ClipSkin(t, cuts, eps, out);
			if (sq)
				for (Vertex &v : out)
					v.p = sq->From(v.p);
			sumSkin += SkinArea(out);
		}
		if (sq)
			for (Face &f : cell.faces)
				for (V3 &p : f.pts)
					p = sq->From(p);
		MassProps mp;
		if (!ComputeMass(cell, mp))
		{
			++empty;
			continue;
		}
		sumVol += mp.volume;
		// extent of the cell along / across the grain
		float lo[3] = { 1e30f, 1e30f, 1e30f }, hi[3] = { -1e30f, -1e30f, -1e30f };
		for (const Face &f : cell.faces)
			for (const V3 &p : f.pts)
				for (int k = 0; k < 3; ++k)
				{
					lo[k] = std::min(lo[k], Comp(p, k));
					hi[k] = std::max(hi[k], Comp(p, k));
				}
		longAlong += hi[0] - lo[0];
		longAcross += 0.5 * ((hi[1] - lo[1]) + (hi[2] - lo[2]));
		// contact points on the hull of the cell
		std::vector<V3> verts, contacts;
		Vertices(cell, 0.01f, verts);
		ContactPoints(verts, mp.centroid, 10, contacts);
		for (const V3 &c : contacts)
		{
			if (c.x < mins.x - 0.01f || c.x > maxs.x + 0.01f || c.y < mins.y - 0.01f || c.y > maxs.y + 0.01f ||
				c.z < mins.z - 0.01f || c.z > maxs.z + 0.01f)
			{
				printf("FAIL contact point outside the box\n");
				++failures;
				break;
			}
		}
	}
	char what[96];
	snprintf(what, sizeof(what), "%s: cell volumes add up", name);
	Check(fabs(sumVol - volume) < 1e-3 * volume, what, sumVol, volume);
	snprintf(what, sizeof(what), "%s: skin area kept", name);
	Check(fabs(sumSkin - skinArea) < 1e-3 * skinArea, what, sumSkin, skinArea);
	snprintf(what, sizeof(what), "%s: no empty cell", name);
	Check(empty == 0, what, empty, 0);
	if (sq)
	{
		snprintf(what, sizeof(what), "%s: splinters longer along the grain", name);
		Check(longAlong > 1.8 * longAcross, what, longAlong / std::max(longAcross, 1e-6), 1.8);
	}
}

int main()
{
	// inertia of a box about its centre: m/12 (b^2 + c^2)
	{
		Polyhedron b = MakeBox(MakeV3(-10, -20, -5), MakeV3(30, 20, 15));
		MassProps mp;
		ComputeMass(b, mp);
		const double vol = 40.0 * 40.0 * 20.0;
		Check(fabs(mp.volume - vol) < 1e-3 * vol, "box volume", mp.volume, vol);
		Check(Length(mp.centroid - MakeV3(10, 0, 5)) < 1e-3f, "box centroid", Length(mp.centroid), Length(MakeV3(10, 0, 5)));
		const double ixx = vol / 12.0 * (40.0 * 40.0 + 20.0 * 20.0);
		const double izz = vol / 12.0 * (40.0 * 40.0 + 40.0 * 40.0);
		Check(fabs(mp.inertia.m[0][0] - ixx) < 1e-3 * ixx, "box inertia xx", mp.inertia.m[0][0], ixx);
		Check(fabs(mp.inertia.m[2][2] - izz) < 1e-3 * izz, "box inertia zz", mp.inertia.m[2][2], izz);
		Check(fabs(mp.inertia.m[0][1]) < 1e-2 * ixx, "box inertia xy", mp.inertia.m[0][1], 0.0);
		Check(fabs(mp.inradius - 10.0f) < 1e-3f, "box inradius", mp.inradius, 10.0);
	}
	// a clipped box: an oblique cut halves a cube
	{
		Polyhedron b = MakeBox(MakeV3(0, 0, 0), MakeV3(10, 10, 10));
		Plane pl;
		pl.n = Normalize(MakeV3(1, 1, 0));
		pl.d = Dot(pl.n, MakeV3(5, 5, 0));
		ClipPolyhedron(b, pl, FACE_CUT, 1e-4f);
		MassProps mp;
		ComputeMass(b, mp);
		Check(fabs(mp.volume - 500.0) < 0.01, "diagonal half of a cube", mp.volume, 500.0);
	}
	TestTiling("stone block 12 seeds", MakeV3(0, 0, 0), MakeV3(64, 48, 96), 12, NULL, 1);
	TestTiling("wall 40 seeds", MakeV3(-128, -8, 0), MakeV3(128, 8, 192), 40, NULL, 7);
	TestTiling("glass pane 60 seeds", MakeV3(-64, -1, 0), MakeV3(64, 1, 96), 60, NULL, 3);
	Squeeze sq;
	sq.g = MakeV3(1, 0, 0);
	sq.k = 0.28f;
	TestTiling("plank squeezed 14 seeds", MakeV3(0, 0, 0), MakeV3(128, 16, 16), 14, &sq, 5);
	TestTiling("crate squeezed 12 seeds", MakeV3(0, 0, 0), MakeV3(48, 48, 48), 12, &sq, 11);
	printf("%s (%d failures)\n", failures ? "FAILED" : "PASSED", failures);
	return failures ? 1 : 0;
}
