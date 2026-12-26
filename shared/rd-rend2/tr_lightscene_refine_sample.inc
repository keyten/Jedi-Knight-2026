// The normal path uses at most nine cell lookups and 72 traces.
// Preserve the raw support for the existing guard and diagnostic path.
static float ramp(float x)
{
	x = Com_Clamp(0.f, 1.f, x);
	return x*x*(3-2*x);
}

// Two-sided ray tests in double precision to preserve shared edges at large world coordinates.
using SunVec = std::array<double, 3>;
static SunVec sunSub(const float *a, const float *b)
{
	return {double(a[0])-b[0], double(a[1])-b[1], double(a[2])-b[2]};
}
static SunVec sunCross(const SunVec &a, const SunVec &b)
{
	return {a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]};
}
static double sunDot(const SunVec &a, const SunVec &b)
{
	return a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
}

static bool sunHitSky(const SunEdge &sun, size_t index, const float *p, const float *ray)
{
	const SunVec d{ray[0], ray[1], ray[2]};
	bool sky = false;
	double nearest = 1e30;
	for (unsigned i = sun.offsets[index]; i < sun.offsets[index+1]; ++i) {
		const auto &t = sun.triangles[sun.refs[i]];
		const auto b = sunSub(t.v[1], t.v[0]), c = sunSub(t.v[2], t.v[0]);
		const auto h = sunCross(d, c);
		const double det = sunDot(b, h);
		if (fabs(det) <= 1e-12) continue;
		const auto s = sunSub(p, t.v[0]);
		const double u = sunDot(s, h)/det;
		if (u < 0 || u > 1) continue;
		const auto q = sunCross(s, b);
		const double v = sunDot(d, q)/det;
		if (v < 0 || u+v > 1) continue;
		const double distance = sunDot(c, q)/det;
		if (distance > 0 && distance < nearest) {
			sky = t.sky;
			nearest = distance;
		}
	}
	return sky;
}

#include "tr_lightscene_sun_area.inc"

static float refine(Grid &g, const world_t &w, const float *origin, float sum[9][3], float &total, bool log,
	float (*residual)[3] = nullptr, bool residualWithoutSun = false, SparseObjectSample *pair = nullptr,
	bool recover = false, bool first = false, const float *lattice = nullptr, bool *recovered = nullptr,
	FxGridBlend *fxSum = nullptr, bool fogField = false, ReceiverRect::Stencil *stencil = nullptr)
{
	if (!lattice) lattice = origin;
	float selected = total >= .25f ? 0 : -1;
	size_t sunCell = 0;
	bool resolved = false;
	float fractions[4]{};
	ObjectResidual receiver{};
	float gain = -1;
	const int depth = g.layer.depth;
	const bool cache = first && searchCache() && g.layer.search.size() == size_t(depth);
	// Nonzero extra refs uniquely identify the actual shifted endpoint.
	// A hash collision is a miss. Never share dynamic visibility between
	// receivers, frames, or even separate calls for the same receiver.
	int memo[128];
	if (first) memset(memo,0,sizeof(memo));
	// A standalone interior tier extends a four-level layer. Preserve its
	// original interpolation wherever a normal tier already succeeded.
	const bool reserve = recover && g.layer.reserveOnly;
	const bool detail = g.layer.detail && !reserve;
	// Only after all normal tiers fail, revisit fine cells from finest to
	// coarsest. Retain the original sun cell and the same split/SH path.
	for (int pass = 0; pass < (recover ? 2*depth : depth); ++pass)
	{
		const bool retry = pass >= depth;
		if (retry && total >= .25f) break;
		const int level = retry ? 2*depth-1-pass : pass;
		if (retry && level < 3) break;
		if (reserve && level == 4 && total >= .25f) break;
		const auto &cells = g.layer.cells[level];
		if (cells.empty()) continue;
		const int scale = g.layer.scale, ticks = (64*scale) >> level;
		const float h = float(ticks)/scale;
		Point lo;
		vec3_t f;
		for (int i = 0; i < 3; ++i)
		{
			int last = (w.lightGridBounds[i]-1)*int(w.lightGridSize[i])*scale/ticks-1;
			int ix = std::min(last, int((lattice[i]-w.lightGridOrigin[i])/h));
			lo[i] = scale*int(w.lightGridOrigin[i])+ix*ticks;
			f[i] = (lattice[i]-float(lo[i])/scale)/h;
		}
		auto cell = std::lower_bound(cells.begin(), cells.end(), lo,
			[](const Cell &c, const Point &q) { return c.lo < q; });
		if (cell == cells.end() || cell->lo != lo) continue;
		if (level == 3) sunCell = size_t(cell-cells.begin());
		float margin = 0;
		for (unsigned k = 0; k < 27; ++k)
		{
			if (!(cell->cores & (1u<<k))) continue;
			float m = 1;
			for (unsigned i = 0, t = k; i < 3; ++i, t /= 3)
			{
				if (t%3 == 0) m = std::min(m, 1-f[i]);
				if (t%3 == 2) m = std::min(m, f[i]);
			}
			margin = std::max(margin, m);
		}
		if (margin <= 0) continue;
		if (retry) ++retries;
		auto *neighbors = cache ? &g.layer.search[level] : nullptr;
		const bool reuse = retry && cache && neighbors->valid && neighbors->lo == lo;
		if (retry && cache && !reuse) {
			neighbors->lo = lo;
			neighbors->valid = true;
			memset(neighbors->refs, 0, sizeof(neighbors->refs));
		}
		if (retry && log) ri.Printf(PRINT_ALL, "GridRecovery %g\n", h);
		if (!fogField && level>=6 && gain<0 && g.rectangle.source>=0) {
			gain = RectGrid::evaluate(g.rectangle,origin,receiver);
			if (log) ri.Printf(PRINT_ALL,"GridRect gain %.9g source %d\n",gain,g.rectangle.source);
		}
		ObjectResidual interpolated{};
		ReceiverRect::Stencil child;
		float fine[9][3]{}, fineResidual[9][3]{}, support = 0, disk[4]{};
		FxGridBlend fineFx(fxSum ? fxSum->live : nullptr);
		ObjectResidual fineDirect[2];
		if (pair) memset(fineDirect, 0, sizeof(fineDirect));
		const auto &sun = g.layer.sun;
		vec3_t offset{};
		const bool resolve = !fogField && h <= 8 && !sun.offsets.empty();
		for (int k = 0; k < (retry ? 64 : 8); ++k)
		{
			int ref = 0;
			float weight = 1;
			vec3_t end;
			if (retry) {
				// A compact radial kernel on the surrounding 4^3 lattice.
				// Only published adaptive samples, never a guessed wall side.
				const auto &nodes = g.layer.nodes;
				if (reuse) {
					ref = neighbors->refs[k];
					if (!ref) continue;
				} else {
					Point q;
					for (int j = 0; j < 3; ++j)
						q[j] = lo[j]+ticks*(((k>>(2*j))&3)-1);
					auto it = std::lower_bound(nodes.begin(), nodes.end(), q,
						[](const Extra &a, const Point &b) { return a.q < b; });
					if (it == nodes.end() || it->q != q) continue;
					ref = int(it-nodes.begin())+1;
					if (cache) neighbors->refs[k] = ref;
				}
				const auto d = sunSub(origin, nodes[ref-1].end);
				const float r2 = float(sunDot(d,d))/(h*h);
				if (r2 >= 4) continue;
				const float t = 1-r2*.25f;
				weight = t*t;
			} else {
				ref = cell->corner[k];
				if (!ref) continue;
				for (int j = 0; j < 3; ++j) {
					bool high = (k & (1<<j)) != 0;
					weight *= high ? f[j] : 1-f[j];
					end[j] = float(lo[j])/scale+high*h;
				}
				if (weight <= 0) continue;
			}
			const float (*sh)[3];
			if (ref < 0)
			{
				VectorAdd(end, g.positions[-1-ref].delta, end);
				sh = g.nodes[-1-ref].sh;
			}
			else
			{
				const auto &node = g.layer.nodes[ref-1];
				VectorCopy(node.end, end);
				sh = node.sh;
			}
			const unsigned slot = unsigned(ref) & 127;
			bool blocked;
			if (first && ref > 0 && (memo[slot] == ref || memo[slot] == -ref)) {
				blocked = memo[slot] < 0;
			} else {
				if (fogField)
					blocked = !fogProbeVisible(origin, end);
				else
				{
					const auto trace = visibility(origin, end, first, cache);
					blocked = trace.startsolid || trace.allsolid || trace.fraction < 1;
				}
				if (first && ref > 0) memo[slot] = blocked ? -ref : ref;
			}
			if (log) ri.Printf(PRINT_ALL, "RefineRay %g %d %g %g %g %.9g blocked=%d\n",
				h, ref, end[0], end[1], end[2], weight, int(blocked));
			if (blocked) { ++g.blocked; continue; }
			support += weight;
			if (stencil) child.add(end,weight);
			if (detail && h <= 8)
				for (int j = 0; j < 3; ++j)
					offset[j] += weight*(end[j]-origin[j]);
			if (resolve) {
				const size_t index = ref < 0 ? size_t(-1-ref) : sun.masks.size()-g.layer.nodes.size()+ref-1;
				for (int r = 0; r < 4; ++r)
					if (sun.masks[index] & (1u<<r)) disk[r] += weight;
			}
			for (int j = 0; j < 9; ++j) VectorMA(fine[j], weight, sh[j], fine[j]);
			const size_t index = ref < 0 ? size_t(-1-ref) : g.nodes.size()+ref-1;
			if (residual)
				for (int j = 0; j < 9; ++j)
					VectorMA(fineResidual[j], weight, g.split[index].sh[j], fineResidual[j]);
			if (gain>0) RectGrid::accumulate(g.rectangle,uint32_t(index),weight,interpolated);
			if (fxSum) fineFx.add(g.fx, uint32_t(index), weight);
			if (pair) pair->add(uint32_t(index), weight, fineDirect);
		}
		const bool coarse = total >= .25f;
		float alpha = coarse ? ramp(margin)*ramp((support-.25f)*4) :
			((margin == 1 || retry) && support >= .25f ? 1.f : 0.f);
		// A large first moment means the available light comes from one side.
		// Fade towards supported parent data without dropping sole coverage.
		if (detail && h <= 8 && coarse && alpha > 0) {
			float drift = 0;
			for (float x : offset) drift = std::max(drift, fabsf(x));
			// A less supported parent cannot correct an extrapolation.
			const float advantage = ramp((total-support)*4.f);
			alpha *= 1.f-advantage*(1.f-ramp(2.f-4.f*drift/(support*h)));
		}
		if (log) ri.Printf(PRINT_ALL, "RefineStep %g support=%.9g mix=%.9g %s\n", h, support, alpha,
			alpha > 0 ? "used" : support <= .25f ? "support" : "ring-without-base");
		if (alpha <= 0) continue;
		// Replace only the interpolated direct disk, before applying the ring fade.
		if (resolve) {
			if (!resolved) {
				const float area = sun.area ? SunArea::coverage(sun, sunCell, origin) : -1.f;
				if (log && sun.area) ri.Printf(PRINT_ALL, "SunArea %.9g\n", area);
				for (int r = 0; r < 4; ++r)
					fractions[r] = area >= 0 ? area : (sunHitSky(sun, sunCell, origin, sun.rays[r]) ? 1.f : 0.f);
				resolved = true;
			}
			for (int r = 0; r < 4; ++r) {
				const auto &ray = sun.rays[r];
				const float fraction = fractions[r];
				const float delta = fraction*support-disk[r];
				for (int j = 0; j < 9; ++j) {
					VectorMA(fine[j], delta, (ray+3+j*3), fine[j]);
					// The sun has already been removed from the solar residual.
					if (residual && !residualWithoutSun)
						VectorMA(fineResidual[j], delta, (ray+3+j*3), fineResidual[j]);
				}
			}
		}
		// Keep the existing OD02 split closed. If it isolates this very
		// rectangle, the residual already excludes it.
		if (gain>0) {
			for (int j=0;j<9;++j)
				for (int c=0;c<3;++c) {
					const float delta = gain*(support*receiver.sh[j][c]-interpolated.sh[j][c]);
					fine[j][c] += delta;
					if (residual && g.source!=g.rectangle.source) fineResidual[j][c] += delta;
				}
		}
		const float factor = coarse ? (1-alpha)*support/total : 0;
		for (int j = 0; j < 9; ++j)
			for (int c = 0; c < 3; ++c)
				sum[j][c] = factor*sum[j][c]+alpha*fine[j][c];
		if (residual)
			for (int j = 0; j < 9; ++j)
				for (int c = 0; c < 3; ++c)
					residual[j][c] = factor*residual[j][c]+alpha*fineResidual[j][c];
		if (fxSum) fxSum->mix(factor, alpha, fineFx);
		if (pair) pair->blend(factor, alpha, fineDirect);
		if (stencil) stencil->mix(factor,child,alpha);
		total = support;
		selected = h;
		if (recovered) *recovered = retry;
	}
	if (!fogField && selected > 0) ++g.refined;
	if (log) ri.Printf(PRINT_ALL, "RefineSelected %g\n", selected);
	return selected;
}
