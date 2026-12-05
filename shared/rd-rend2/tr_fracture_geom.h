/*
 * Fracture geometry of the breakables (r_fracture, tr_fracture.cpp), free of
 * the renderer so that tools/rend2/fracture_geom can test it on the CPU.
 *
 *   - The solid: the source triangles (the surfaces of the brush model / MD3)
 *     in connected pieces, each bounded by its convex hull planes (the planes
 *     of its own triangles that have the whole piece behind them) and its box.
 *   - The pattern: seeds placed from the material (tr_fracture.cpp); a piece of
 *     the solid is cut by the Voronoi cells of the seeds, each cell a convex
 *     polyhedron (the hull clipped by the bisector planes of the seeds). An
 *     anisotropic material (wood grain) is cut in a space squeezed along the
 *     grain, an affine map that keeps planes planar: long splinters.
 *   - A fragment: the source triangles clipped into its cell (the outer skin
 *     keeps UV, normal, tangent and shader) plus the cut faces of the cell (the
 *     inside of the material, planar UV at the texel density of the skin), and
 *     the hull faces no source triangle covers (caulked sides).
 *   - Mass properties of the cell: volume, centroid, inertia tensor (exact for
 *     the convex polyhedron), inscribed radius about the centroid, and a few
 *     hull points for the contacts.
 */
#ifndef TR_FRACTURE_GEOM_H
#define TR_FRACTURE_GEOM_H

#include <vector>
#include <cmath>
#include <cstdint>
#include <algorithm>

namespace fracgeom
{

struct V3
{
	float x, y, z;
};

inline V3 MakeV3(float x, float y, float z) { V3 v = { x, y, z }; return v; }
inline V3 operator+(V3 a, V3 b) { return MakeV3(a.x + b.x, a.y + b.y, a.z + b.z); }
inline V3 operator-(V3 a, V3 b) { return MakeV3(a.x - b.x, a.y - b.y, a.z - b.z); }
inline V3 operator*(V3 a, float s) { return MakeV3(a.x * s, a.y * s, a.z * s); }
inline V3 operator-(V3 a) { return MakeV3(-a.x, -a.y, -a.z); }
inline float Dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V3 Cross(V3 a, V3 b) { return MakeV3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x); }
inline float Length(V3 a) { return sqrtf(Dot(a, a)); }
inline V3 Normalize(V3 a)
{
	const float l = Length(a);
	return l > 1e-12f ? a * (1.0f / l) : MakeV3(0.0f, 0.0f, 1.0f);
}
inline V3 Lerp(V3 a, V3 b, float t) { return a + (b - a) * t; }
inline float Comp(V3 v, int i) { return i == 0 ? v.x : (i == 1 ? v.y : v.z); }

// symmetric 3x3, row major
struct M3
{
	float m[3][3];
};

inline M3 Zero3()
{
	M3 r;
	for (int i = 0; i < 3; ++i)
		for (int j = 0; j < 3; ++j)
			r.m[i][j] = 0.0f;
	return r;
}

inline V3 Mul(const M3 &a, V3 v)
{
	return MakeV3(a.m[0][0] * v.x + a.m[0][1] * v.y + a.m[0][2] * v.z,
		a.m[1][0] * v.x + a.m[1][1] * v.y + a.m[1][2] * v.z,
		a.m[2][0] * v.x + a.m[2][1] * v.y + a.m[2][2] * v.z);
}

inline bool Inverse(const M3 &a, M3 &out)
{
	const float (*m)[3] = a.m;
	const float c00 = m[1][1] * m[2][2] - m[1][2] * m[2][1];
	const float c01 = m[1][2] * m[2][0] - m[1][0] * m[2][2];
	const float c02 = m[1][0] * m[2][1] - m[1][1] * m[2][0];
	const float det = m[0][0] * c00 + m[0][1] * c01 + m[0][2] * c02;
	if (fabsf(det) < 1e-20f)
		return false;
	const float s = 1.0f / det;
	out.m[0][0] = c00 * s;
	out.m[0][1] = (m[0][2] * m[2][1] - m[0][1] * m[2][2]) * s;
	out.m[0][2] = (m[0][1] * m[1][2] - m[0][2] * m[1][1]) * s;
	out.m[1][0] = c01 * s;
	out.m[1][1] = (m[0][0] * m[2][2] - m[0][2] * m[2][0]) * s;
	out.m[1][2] = (m[0][2] * m[1][0] - m[0][0] * m[1][2]) * s;
	out.m[2][0] = c02 * s;
	out.m[2][1] = (m[0][1] * m[2][0] - m[0][0] * m[2][1]) * s;
	out.m[2][2] = (m[0][0] * m[1][1] - m[0][1] * m[1][0]) * s;
	return true;
}

// keeps dot(n, p) <= d
struct Plane
{
	V3 n;
	float d;
};

inline float Dist(const Plane &pl, V3 p) { return Dot(pl.n, p) - pl.d; }

// A vertex of the skin: rest world position and its attributes
struct Vertex
{
	V3 p;
	V3 n;
	float st[2];
	float t[4];		// tangent, w = bitangent sign
};

inline Vertex LerpVertex(const Vertex &a, const Vertex &b, float t)
{
	Vertex r;
	r.p = Lerp(a.p, b.p, t);
	r.n = Lerp(a.n, b.n, t);
	r.st[0] = a.st[0] + (b.st[0] - a.st[0]) * t;
	r.st[1] = a.st[1] + (b.st[1] - a.st[1]) * t;
	for (int i = 0; i < 4; ++i)
		r.t[i] = a.t[i] + (b.t[i] - a.t[i]) * t;
	return r;
}

struct SrcTri
{
	Vertex v[3];
	int shader;		// index into the event's shader list
};

// A face of a convex polyhedron, counter-clockwise seen from outside
struct Face
{
	std::vector<V3> pts;
	int tag;		// >= 0: hull plane of the piece; FACE_CUT: a Voronoi cut
};

const int FACE_CUT = -1;

struct Polyhedron
{
	std::vector<Face> faces;
};

/*
=============
ClipPolygon: Sutherland-Hodgman of a convex polygon by a plane, keeps the side
dist <= 0; the points on the plane go to cap
=============
*/
inline void ClipPolygon(const std::vector<V3> &in, const Plane &pl, float eps, std::vector<V3> &out, std::vector<V3> &cap)
{
	out.clear();
	const size_t n = in.size();
	if (n == 0)
		return;
	for (size_t i = 0; i < n; ++i)
	{
		const V3 a = in[i];
		const V3 b = in[(i + 1) % n];
		const float da = Dist(pl, a);
		const float db = Dist(pl, b);
		const bool ina = da <= eps;
		const bool inb = db <= eps;
		if (ina)
		{
			out.push_back(a);
			if (da >= -eps)
				cap.push_back(a);
		}
		if ((da < -eps && db > eps) || (da > eps && db < -eps))
		{
			const V3 p = Lerp(a, b, da / (da - db));
			out.push_back(p);
			cap.push_back(p);
		}
		(void)inb;
	}
	if (out.size() < 3)
		out.clear();
}

// the points of cap as one convex polygon on the plane, ccw about n
inline bool BuildCap(std::vector<V3> &pts, V3 n, float weld, std::vector<V3> &out)
{
	out.clear();
	for (const V3 &p : pts)
	{
		bool dup = false;
		for (const V3 &q : out)
		{
			const V3 d = p - q;
			if (Dot(d, d) <= weld * weld)
			{
				dup = true;
				break;
			}
		}
		if (!dup)
			out.push_back(p);
	}
	if (out.size() < 3)
		return false;
	V3 c = MakeV3(0, 0, 0);
	for (const V3 &p : out)
		c = c + p;
	c = c * (1.0f / out.size());
	const V3 u = Normalize(fabsf(n.x) < 0.9f ? Cross(n, MakeV3(1, 0, 0)) : Cross(n, MakeV3(0, 1, 0)));
	const V3 v = Cross(n, u);
	std::vector<std::pair<float, V3>> sorted;
	sorted.reserve(out.size());
	for (const V3 &p : out)
	{
		const V3 d = p - c;
		sorted.push_back(std::make_pair(atan2f(Dot(d, v), Dot(d, u)), p));
	}
	std::sort(sorted.begin(), sorted.end(), [](const std::pair<float, V3> &a, const std::pair<float, V3> &b) {
		return a.first < b.first;
	});
	for (size_t i = 0; i < sorted.size(); ++i)
		out[i] = sorted[i].second;
	return true;
}

/*
=============
ClipPolyhedron: the convex polyhedron cut by a plane, the part with dist <= 0
kept and closed by a cap face (tag). False when nothing is left. A plane that
misses the polyhedron leaves it unchanged.
=============
*/
inline bool ClipPolyhedron(Polyhedron &poly, const Plane &pl, int tag, float eps)
{
	bool anyOut = false, anyIn = false;
	for (const Face &f : poly.faces)
	{
		for (const V3 &p : f.pts)
		{
			const float d = Dist(pl, p);
			if (d > eps)
				anyOut = true;
			else
				anyIn = true;
		}
	}
	if (!anyOut)
		return true;
	if (!anyIn)
	{
		poly.faces.clear();
		return false;
	}
	std::vector<V3> cap, clipped;
	std::vector<Face> faces;
	faces.reserve(poly.faces.size() + 1);
	for (const Face &f : poly.faces)
	{
		ClipPolygon(f.pts, pl, eps, clipped, cap);
		if (clipped.size() >= 3)
		{
			Face nf;
			nf.pts = clipped;
			nf.tag = f.tag;
			faces.push_back(nf);
		}
	}
	std::vector<V3> capPoly;
	if (BuildCap(cap, pl.n, eps * 4.0f, capPoly))
	{
		Face nf;
		nf.pts = capPoly;
		nf.tag = tag;
		faces.push_back(nf);
	}
	poly.faces.swap(faces);
	return poly.faces.size() >= 4;
}

inline Polyhedron Box(V3 mins, V3 maxs, const int tags[6])
{
	Polyhedron b;
	const V3 c[8] = {
		MakeV3(mins.x, mins.y, mins.z), MakeV3(maxs.x, mins.y, mins.z),
		MakeV3(maxs.x, maxs.y, mins.z), MakeV3(mins.x, maxs.y, mins.z),
		MakeV3(mins.x, mins.y, maxs.z), MakeV3(maxs.x, mins.y, maxs.z),
		MakeV3(maxs.x, maxs.y, maxs.z), MakeV3(mins.x, maxs.y, maxs.z),
	};
	// -x, +x, -y, +y, -z, +z; ccw from outside
	const int idx[6][4] = {
		{ 0, 4, 7, 3 }, { 1, 2, 6, 5 }, { 0, 1, 5, 4 }, { 3, 7, 6, 2 }, { 0, 3, 2, 1 }, { 4, 5, 6, 7 }
	};
	for (int f = 0; f < 6; ++f)
	{
		Face face;
		for (int k = 0; k < 4; ++k)
			face.pts.push_back(c[idx[f][k]]);
		face.tag = tags[f];
		b.faces.push_back(face);
	}
	return b;
}

inline V3 NewellNormal(const std::vector<V3> &pts)
{
	V3 n = MakeV3(0, 0, 0);
	const size_t k = pts.size();
	for (size_t i = 0; i < k; ++i)
	{
		const V3 a = pts[i];
		const V3 b = pts[(i + 1) % k];
		n.x += (a.y - b.y) * (a.z + b.z);
		n.y += (a.z - b.z) * (a.x + b.x);
		n.z += (a.x - b.x) * (a.y + b.y);
	}
	return n;
}

struct MassProps
{
	float volume;
	V3 centroid;
	M3 inertia;		// about the centroid, unit density
	float inradius;	// distance of the centroid to the nearest face
	float radius;	// farthest vertex from the centroid
};

/*
=============
ComputeMass: volume, centroid and inertia of a closed convex polyhedron
(Blow / Binstock: tetrahedra from a reference point to every face triangle)
=============
*/
inline bool ComputeMass(const Polyhedron &poly, MassProps &mp)
{
	V3 ref = MakeV3(0, 0, 0);
	int count = 0;
	for (const Face &f : poly.faces)
		for (const V3 &p : f.pts)
		{
			ref = ref + p;
			++count;
		}
	if (count == 0)
		return false;
	ref = ref * (1.0f / count);

	double vol = 0.0;
	double cx = 0.0, cy = 0.0, cz = 0.0;
	double C[3][3] = { { 0, 0, 0 }, { 0, 0, 0 }, { 0, 0, 0 } };
	for (const Face &f : poly.faces)
	{
		for (size_t i = 1; i + 1 < f.pts.size(); ++i)
		{
			const V3 a = f.pts[0] - ref;
			const V3 b = f.pts[i] - ref;
			const V3 c = f.pts[i + 1] - ref;
			const double det = Dot(a, Cross(b, c));
			vol += det / 6.0;
			const V3 s = a + b + c;
			cx += det / 24.0 * s.x;
			cy += det / 24.0 * s.y;
			cz += det / 24.0 * s.z;
			const float va[3][3] = { { a.x, a.y, a.z }, { b.x, b.y, b.z }, { c.x, c.y, c.z } };
			const float vs[3] = { s.x, s.y, s.z };
			for (int r = 0; r < 3; ++r)
				for (int q = 0; q < 3; ++q)
				{
					double sum = (double)vs[r] * vs[q];
					for (int k = 0; k < 3; ++k)
						sum += (double)va[k][r] * va[k][q];
					C[r][q] += det / 120.0 * sum;
				}
		}
	}
	if (vol <= 1e-6)
		return false;
	const double ox = cx / vol, oy = cy / vol, oz = cz / vol;
	const double o[3] = { ox, oy, oz };
	// covariance about the centroid
	for (int r = 0; r < 3; ++r)
		for (int q = 0; q < 3; ++q)
			C[r][q] -= vol * o[r] * o[q];
	const double tr = C[0][0] + C[1][1] + C[2][2];
	for (int r = 0; r < 3; ++r)
		for (int q = 0; q < 3; ++q)
			mp.inertia.m[r][q] = (float)((r == q ? tr : 0.0) - C[r][q]);
	mp.volume = (float)vol;
	mp.centroid = ref + MakeV3((float)ox, (float)oy, (float)oz);

	mp.inradius = 1e30f;
	mp.radius = 0.0f;
	for (const Face &f : poly.faces)
	{
		const V3 n = Normalize(NewellNormal(f.pts));
		const float dist = Dot(n, f.pts[0] - mp.centroid);
		mp.inradius = std::min(mp.inradius, dist);
		for (const V3 &p : f.pts)
			mp.radius = std::max(mp.radius, Length(p - mp.centroid));
	}
	if (mp.inradius < 0.0f)
		mp.inradius = 0.0f;
	return true;
}

// the distinct vertices of the polyhedron
inline void Vertices(const Polyhedron &poly, float weld, std::vector<V3> &out)
{
	out.clear();
	for (const Face &f : poly.faces)
		for (const V3 &p : f.pts)
		{
			bool dup = false;
			for (const V3 &q : out)
			{
				const V3 d = p - q;
				if (Dot(d, d) <= weld * weld)
				{
					dup = true;
					break;
				}
			}
			if (!dup)
				out.push_back(p);
		}
}

// up to maxPoints of pts spread out (farthest point sampling from c)
inline void ContactPoints(const std::vector<V3> &pts, V3 c, int maxPoints, std::vector<V3> &out)
{
	out.clear();
	if (pts.empty())
		return;
	std::vector<float> best(pts.size(), 1e30f);
	size_t first = 0;
	float farthest = -1.0f;
	for (size_t i = 0; i < pts.size(); ++i)
	{
		const float d = Length(pts[i] - c);
		if (d > farthest)
		{
			farthest = d;
			first = i;
		}
	}
	size_t pick = first;
	while ((int)out.size() < maxPoints)
	{
		out.push_back(pts[pick]);
		float bestD = -1.0f;
		size_t next = pick;
		for (size_t i = 0; i < pts.size(); ++i)
		{
			const V3 d = pts[i] - pts[pick];
			best[i] = std::min(best[i], Dot(d, d));
			if (best[i] > bestD)
			{
				bestD = best[i];
				next = i;
			}
		}
		if (bestD <= 1e-6f)
			break;
		pick = next;
	}
}

/*
=============
Affine squeeze along a unit axis g by factor k (k < 1 squeezes): p + (k - 1)(p.g)g.
Voronoi cells in the squeezed space are long along g in world space.
=============
*/
struct Squeeze
{
	V3 g;
	float k;
	V3 To(V3 p) const { return p + g * ((k - 1.0f) * Dot(p, g)); }
	V3 From(V3 p) const { return p + g * ((1.0f / k - 1.0f) * Dot(p, g)); }
	Plane PlaneTo(const Plane &pl) const
	{
		// n.p <= d with p = From(p'): n.(p' + g (1/k - 1)(p'.g)) = (n + g (1/k - 1)(n.g)).p'
		Plane r;
		const V3 n = pl.n + g * ((1.0f / k - 1.0f) * Dot(pl.n, g));
		const float l = Length(n);
		r.n = n * (1.0f / l);
		r.d = pl.d / l;
		return r;
	}
};

/*
=============
VoronoiCell: the cell of seed i inside hull: hull clipped by the bisector planes
of the other seeds, nearest first, until the rest are too far to cut it
=============
*/
inline bool VoronoiCell(const Polyhedron &hull, const std::vector<V3> &seeds, size_t i, float eps, Polyhedron &cell)
{
	cell = hull;
	const V3 si = seeds[i];
	std::vector<std::pair<float, size_t>> order;
	order.reserve(seeds.size());
	for (size_t j = 0; j < seeds.size(); ++j)
	{
		if (j == i)
			continue;
		const V3 d = seeds[j] - si;
		order.push_back(std::make_pair(Dot(d, d), j));
	}
	std::sort(order.begin(), order.end());
	for (const auto &o : order)
	{
		// a seed farther than twice the farthest vertex can't cut the cell
		float r2 = 0.0f;
		for (const Face &f : cell.faces)
			for (const V3 &p : f.pts)
			{
				const V3 d = p - si;
				r2 = std::max(r2, Dot(d, d));
			}
		if (o.first > 4.0f * r2)
			break;
		const V3 sj = seeds[o.second];
		const V3 dn = sj - si;
		const float len = Length(dn);
		if (len < 1e-4f)
			continue;
		Plane pl;
		pl.n = dn * (1.0f / len);
		pl.d = Dot(pl.n, (si + sj) * 0.5f);
		if (!ClipPolyhedron(cell, pl, FACE_CUT, eps))
			return false;
	}
	return !cell.faces.empty();
}

/*
=============
ClipSkin: a source triangle into a convex region (planes, dist <= 0), as a
polygon of vertices with attributes; empty when it is outside
=============
*/
inline void ClipSkin(const SrcTri &tri, const std::vector<Plane> &planes, float eps, std::vector<Vertex> &out)
{
	out.assign(tri.v, tri.v + 3);
	std::vector<Vertex> tmp;
	for (const Plane &pl : planes)
	{
		tmp.clear();
		const size_t n = out.size();
		for (size_t i = 0; i < n; ++i)
		{
			const Vertex &a = out[i];
			const Vertex &b = out[(i + 1) % n];
			const float da = Dist(pl, a.p);
			const float db = Dist(pl, b.p);
			if (da <= eps)
				tmp.push_back(a);
			if ((da < -eps && db > eps) || (da > eps && db < -eps))
				tmp.push_back(LerpVertex(a, b, da / (da - db)));
		}
		out.swap(tmp);
		if (out.size() < 3)
		{
			out.clear();
			return;
		}
	}
}

} // namespace fracgeom

#endif
