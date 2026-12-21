static bool sampleLowerBoundary(const LowerBoundary &layer, const world_t &w, const float *origin,
	const float *face, float sum[9][3], float (*residual)[3], float &support)
{
	auto clear = [&](const float *p) {
		auto trace = visibility(origin,p);
		return !trace.startsolid && !trace.allsolid && trace.fraction==1;
	};
	if (!clear(face)) return false;
	const int dims[] = {layer.width,layer.height,LowerBoundary::Layers+1};
	int cell[3];
	vec3_t frac, low;
	for (int a=0; a<3; ++a) {
		const float floor = w.lightGridOrigin[a]-(a==2 ? LowerBoundary::Layers*LowerBoundary::Step : 0);
		const float x = (origin[a]-floor)/LowerBoundary::Step;
		if (!(x>=0 && x<=dims[a]-1)) return false;
		cell[a] = std::min(int(x),dims[a]-2);
		frac[a] = x-cell[a];
		low[a] = floor+cell[a]*LowerBoundary::Step;
	}
	const auto id = uint32_t((cell[2]*(dims[1]-1)+cell[1])*(dims[0]-1)+cell[0]);
	if (!std::binary_search(layer.cells.begin(),layer.cells.end(),id)) return false;
	for (int mask=0; mask<8; ++mask) {
		uint32_t key=0;
		float weight=1;
		vec3_t point;
		for (int a=2; a>=0; --a) {
			const bool high = (mask & (1<<a))!=0;
			weight *= high ? frac[a] : 1-frac[a];
			point[a] = low[a]+(high ? LowerBoundary::Step : 0);
			key = key*dims[a]+cell[a]+int(high);
		}
		if (weight<=0) continue;
		const auto it = std::lower_bound(layer.nodes.begin(),layer.nodes.end(),key,
			[](const LowerBoundary::Record &n, uint32_t index) { return n.index<index; });
		if (it==layer.nodes.end() || it->index!=key || !clear(point)) continue;
		for (int j=0; j<9; ++j) {
			VectorMA(sum[j],weight,it->full[j],sum[j]);
			if (residual) VectorMA(residual[j],weight,it->residual[j],residual[j]);
		}
		support += weight;
	}
	return support>=.25f;
}
