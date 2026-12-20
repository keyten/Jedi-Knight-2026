// Unit-disk coordinates. For a ray d = axis + x*u + y*v the three
// barycentrics divided by hit distance are linear in x,y (Cramer's rule).
// Their signs bound the projected triangle; their sum orders depth.
namespace SunArea {
struct XY { double x, y; };
struct Line {
	double a, b, c;
	double at(XY p) const { return a*p.x+b*p.y+c; }
};
struct Face {
	Line edge[3], depth;
	bool sky;
};
struct Poly {
	XY v[32];
	int count;
	bool push(XY p) {
		if (count == 32) return false;
		v[count++] = p;
		return true;
	}
};

static bool project(const SunEdge &sun, const SunTriangle &triangle, const float *p, Face &out)
{
	const SunVec v[] = {sunSub(triangle.v[0],p), sunSub(triangle.v[1],p), sunSub(triangle.v[2],p)};
	const double det = sunDot(v[0],sunCross(v[1],v[2]));
	if (fabs(det) < 1e-15) return false;
	out.sky = triangle.sky;
	out.depth = {};
	for (int i = 0; i < 3; ++i) {
		const auto n = sunCross(v[(i+1)%3],v[(i+2)%3]);
		auto dot = [&](int j) {
			const auto &d = sun.basis[j];
			return (n[0]*d[0]+n[1]*d[1]+n[2]*d[2])/det;
		};
		const Line e{dot(1),dot(2),dot(0)};
		if (e.c+fabs(e.a)+fabs(e.b) <= 0) return false;
		out.edge[i] = e;
		out.depth.a += e.a;
		out.depth.b += e.b;
		out.depth.c += e.c;
	}
	return true;
}

// Keep the positive half-plane, optionally retaining the rejected fragment.
static bool clip(Poly &poly, Line line, Poly *outside = nullptr)
{
	Poly inside;
	inside.count = 0;
	if (outside) outside->count = 0;
	if (!poly.count) return true;
	XY a = poly.v[poly.count-1];
	double da = line.at(a);
	for (int i = 0; i < poly.count; ++i) {
		const XY b = poly.v[i];
		double db = line.at(b);
		if ((da < 0 && db > 0) || (da > 0 && db < 0)) {
			const double t = da/(da-db);
			const XY q{a.x+t*(b.x-a.x),a.y+t*(b.y-a.y)};
			if (!inside.push(q) || (outside && !outside->push(q))) return false;
		}
		if (db >= 0 && !inside.push(b)) return false;
		if (outside && db <= 0 && !outside->push(b)) return false;
		a = b;
		da = db;
	}
	poly.count = inside.count;
	std::copy_n(inside.v, inside.count, poly.v);
	return true;
}

// Signed area swept by each directed edge. Split at the circle; outside
// portions contribute circular sectors, inside portions contribute triangles.
static double diskArea(const Poly &poly)
{
	double sum = 0;
	for (int i = 0; i < poly.count; ++i) {
		const XY a = poly.v[i], b = poly.v[(i+1)%poly.count];
		const XY d{b.x-a.x,b.y-a.y};
		const double len = d.x*d.x+d.y*d.y;
		if (len < 1e-24) continue;
		const double h = a.x*d.x+a.y*d.y;
		const double disc = h*h-len*(a.x*a.x+a.y*a.y-1);
		double t[4] = {0};
		int n = 1;
		if (disc > 0) {
			const double s = sqrt(disc);
			for (double k : {(-h-s)/len,(-h+s)/len})
				if (k > 0 && k < 1) t[n++] = k;
		}
		t[n++] = 1;
		XY u = a;
		for (int j = 1; j < n; ++j) {
			const XY v{a.x+t[j]*d.x,a.y+t[j]*d.y};
			const double x = u.x+v.x, y = u.y+v.y;
			const double cross = u.x*v.y-u.y*v.x;
			sum += x*x+y*y < 4 ? cross : atan2(cross, u.x*v.x+u.y*v.y);
			u = v;
		}
	}
	return sum*.5;
}

// The cheap projection tests the bounding square. At capacity tighten its
// edge bounds to the unit disk, keeping tangencies and near-tangencies.
static bool outsideDisk(const Face &face)
{
	for (const auto &e : face.edge)
		if (e.c < 0 && e.c*e.c > (e.a*e.a+e.b*e.b)*(1.+1e-12)) return true;
	// Individual half-planes may overlap the disk while their intersection
	// misses even the bounding square. At most seven vertices after clipping.
	Poly square{{{-1,-1}, {1,-1}, {1,1}, {-1,1}}, 4};
	for (const auto &e : face.edge)
		if (!clip(square,e)) return false;
	return square.count == 0;
}

// Bounded work and stack. On overflow keep the existing four-ray solution.
static float coverage(const SunEdge &sun, size_t cell, const float *p)
{
	Face faces[64];
	int count = 0;
	bool tightened = false;
	for (unsigned i = sun.offsets[cell]; i < sun.offsets[cell+1]; ++i) {
		Face f;
		if (!project(sun, sun.triangles[sun.refs[i]], p, f)) continue;
		if (count == 64 && !tightened) {
			tightened = true;
			int kept = 0;
			for (int j = 0; j < count; ++j) {
				if (outsideDisk(faces[j])) continue;
				if (kept != j) faces[kept] = faces[j];
				++kept;
			}
			count = kept;
		}
		if (tightened && outsideDisk(f)) continue;
		if (count == 64) return -1;
		faces[count++] = f;
	}
	struct Piece { Poly poly; int next; };
	Piece pending[32];
	double area = 0;
	int budget = 4096;
	for (int i = 0; i < count; ++i) {
		const auto &sky = faces[i];
		if (!sky.sky) continue;
		auto &start = pending[0];
		start.poly.count = 4;
		start.poly.v[0] = {-1,-1};
		start.poly.v[1] = {1,-1};
		start.poly.v[2] = {1,1};
		start.poly.v[3] = {-1,1};
		for (auto line : sky.edge)
			if (!clip(start.poly, line)) return -1;
		if (start.poly.count < 3) continue;
		start.next = 0;
		int size = 1;
		while (size) {
			const auto &piece = pending[--size];
			Poly visible;
			visible.count = piece.poly.count;
			std::copy_n(piece.poly.v, visible.count, visible.v);
			for (int j = piece.next; j < count; ++j) {
				if (i == j) continue;
				if (--budget < 0) return -1;
				const auto &other = faces[j];
				const Line closer{other.depth.a-sky.depth.a,other.depth.b-sky.depth.b,
								  other.depth.c-sky.depth.c};
				// Coplanar overlap belongs to the first triangle, as for ray tests.
				const bool tie = fabs(closer.a)+fabs(closer.b)+fabs(closer.c) < 1e-14;
				if (tie && j > i) continue;
				if (!tie && closer.c+fabs(closer.a)+fabs(closer.b) <= 0) continue;
				// Split off disjoint fragments outside the nearer triangle.
				// Only the intersection is hidden; all fragments continue at j+1.
				for (int k = 0; k < (tie ? 3 : 4) && visible.count >= 3; ++k) {
					if (size == 32) return -1;
					Piece &out = pending[size];
					if (!clip(visible, k < 3 ? other.edge[k] : closer, &out.poly)) return -1;
					if (out.poly.count >= 3) {
						out.next = j+1;
						++size;
					}
				}
				visible.count = 0;
				break;
			}
			if (visible.count >= 3) area += diskArea(visible);
		}
	}
	return Com_Clamp(0.f, 1.f, float(area/3.141592653589793));
}
} // namespace SunArea
