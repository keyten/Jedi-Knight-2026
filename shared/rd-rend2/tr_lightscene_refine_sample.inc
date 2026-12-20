// Fixed upper bound: four binary searches, 32 additional point traces.
// Preserve the raw support for the existing guard and diagnostic path.
static float ramp(float x)
{
	x = Com_Clamp(0.f, 1.f, x);
	return x*x*(3-2*x);
}

static void refine(Grid &g, const world_t &w, const float *origin, float sum[9][3], float &total, bool log)
{
	int selected = total >= .25f ? 0 : -1;
	for (int level = 0; level < 4; ++level)
	{
		const auto &cells = g.layer.cells[level];
		if (cells.empty()) continue;
		const int h = 64 >> level;
		Point lo;
		vec3_t f;
		for (int i = 0; i < 3; ++i)
		{
			int last = (w.lightGridBounds[i]-1)*int(w.lightGridSize[i])/h-1;
			int ix = std::min(last, int((origin[i]-w.lightGridOrigin[i])/h));
			lo[i] = int(w.lightGridOrigin[i])+ix*h;
			f[i] = (origin[i]-lo[i])/h;
		}
		auto cell = std::lower_bound(cells.begin(), cells.end(), lo,
			[](const Cell &c, const Point &q) { return c.lo < q; });
		if (cell == cells.end() || cell->lo != lo) continue;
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
		float fine[9][3]{}, support = 0;
		for (int k = 0; k < 8; ++k)
		{
			int ref = cell->corner[k];
			if (!ref) continue;
			float weight = 1;
			vec3_t end;
			for (int j = 0; j < 3; ++j)
			{
				bool high = (k & (1<<j)) != 0;
				weight *= high ? f[j] : 1-f[j];
				end[j] = float(lo[j]+high*h);
			}
			if (weight <= 0) continue;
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
			const auto trace = visibility(origin, end);
			bool blocked = trace.startsolid || trace.allsolid || trace.fraction < 1;
			if (log) ri.Printf(PRINT_ALL, "RefineRay %d %d %g %g %g %.9g blocked=%d\n",
				h, ref, end[0], end[1], end[2], weight, int(blocked));
			if (blocked) { ++g.blocked; continue; }
			support += weight;
			for (int j = 0; j < 9; ++j) VectorMA(fine[j], weight, sh[j], fine[j]);
		}
		const bool coarse = total >= .25f;
		const float alpha = coarse ? ramp(margin)*ramp((support-.25f)*4) :
			(margin == 1 && support >= .25f ? 1.f : 0.f);
		if (log) ri.Printf(PRINT_ALL, "RefineStep %d support=%.9g mix=%.9g %s\n", h, support, alpha,
			alpha > 0 ? "used" : support <= .25f ? "support" : "ring-without-base");
		if (alpha <= 0) continue;
		const float factor = coarse ? (1-alpha)*support/total : 0;
		for (int j = 0; j < 9; ++j)
			for (int c = 0; c < 3; ++c)
				sum[j][c] = factor*sum[j][c]+alpha*fine[j][c];
		total = support;
		selected = h;
	}
	if (selected > 0) ++g.refined;
	if (log) ri.Printf(PRINT_ALL, "RefineSelected %d\n", selected);
}
