static void prepareLiveFx(Grid &g)
{
	auto &live = g.liveFx;
	live = {};
	if (g.nodes.empty() || g.occluders.boxes.empty() || !r_pbrPhysical->integer)
	{
		ri.Printf(PRINT_ALL, "LiveFXGrid legacy: grid/OC01/physical mode unavailable\n");
		return;
	}
	const auto start = std::chrono::steady_clock::now();
	for (const auto &p : g.positions)
		for (int i = 0; i < 3; ++i)
			live.placement[i] = std::max(live.placement[i], fabsf(p.delta[i]));
	for (uint32_t i = 0; i < g.layer.nodes.size(); ++i)
		live.fineBins[fxBucket(g.layer.nodes[i].end)].push_back(i);
	if (r_lightSceneLiveFxGrid->integer == 2) live.bakedBounce = bakedFxBounceOrigins();
	live.ready = true;
	ri.Printf(PRINT_ALL, "LiveFXGrid ready fine=%u bins=%u indexMs=%.3f\n",
		unsigned(g.layer.nodes.size()), unsigned(live.fineBins.size()),
		std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now()-start).count());
}

struct LiveFxWork {
	unsigned limit, candidates = 0, rays = 0;
	bool candidate()
	{
		if (candidates >= limit) return false;
		++candidates;
		return true;
	}
	bool ray()
	{
		if (rays >= LiveFxMaxRays) return false;
		++rays;
		return true;
	}
};

static bool liveFxProjection(Grid &g, const FxGridEmitter &light, float units, LiveFxWork &work)
{
	auto &live = g.liveFx;
	const auto &w = *tr.world;
	const float range2 = light.range * light.range;
	auto visit = [&](uint32_t ref, const vec3_t end)
	{
		if (!work.candidate()) return false;
		vec3_t delta;
		VectorSubtract(light.origin, end, delta);
		const float distance2 = VectorLengthSquared(delta);
		if (distance2 >= range2 || distance2 < 1e-8f) return true;
		const float distance = sqrtf(distance2);
		VectorScale(delta, 1.f/distance, delta);
		const float cosine = light.light >= 0 ? 1.f : -DotProduct(delta, light.normal);
		if (cosine <= 0.f) return true;
		if (!work.ray()) return false;
		if (!fxGridVisible(g, light.origin, end)) return true;
		LiveFxHit hit{};
		hit.node = ref;
		fxCosineBasis(delta, hit.sh.data());
		const float gain = float(M_PI) * light.power[0] * cosine *
			Rend2PBR::PointIrradiance(1.f, distance, light.range, units, light.size);
		for (auto &c : hit.sh) c *= gain;
		live.scratch.push_back(hit);
		return true;
	};

	int minBase[3], maxBase[3];
	vec3_t low, high;
	for (int i = 0; i < 3; ++i)
	{
		low[i] = light.origin[i]-light.range;
		high[i] = light.origin[i]+light.range;
		minBase[i] = std::max(0, int(ceilf((low[i]-live.placement[i]-w.lightGridOrigin[i])*w.lightGridInverseSize[i])));
		maxBase[i] = std::min(w.lightGridBounds[i]-1,
			int(floorf((high[i]+live.placement[i]-w.lightGridOrigin[i])*w.lightGridInverseSize[i])));
	}
	for (int z = minBase[2]; z <= maxBase[2]; ++z)
		for (int y = minBase[1]; y <= maxBase[1]; ++y)
			for (int x = minBase[0]; x <= maxBase[0]; ++x)
			{
				// Count empty grid indices too, since the bounding box may
				// lie in a dense map region with very few published probes.
				if (!work.candidate()) return false;
				const int ref = g.lookup[(z*w.lightGridBounds[1]+y)*w.lightGridBounds[0]+x];
				if (ref < 0) continue;
				vec3_t end = {w.lightGridOrigin[0]+x*w.lightGridSize[0],
					w.lightGridOrigin[1]+y*w.lightGridSize[1], w.lightGridOrigin[2]+z*w.lightGridSize[2]};
				if (!g.positions.empty()) VectorAdd(end, g.positions[ref].delta, end);
				if (!visit(ref, end)) return false;
			}
	const auto lo = fxBucket(low), hi = fxBucket(high);
	const uint32_t base = uint32_t(g.nodes.size());
	for (int x = lo[0]; x <= hi[0]; ++x)
		for (int y = lo[1]; y <= hi[1]; ++y)
			for (int z = lo[2]; z <= hi[2]; ++z)
			{
				if (!work.candidate()) return false;
				auto bin = live.fineBins.find({x,y,z});
				if (bin == live.fineBins.end()) continue;
				for (uint32_t index : bin->second)
					if (!visit(base+index, g.layer.nodes[index].end)) return false;
			}
	return true;
}

static bool liveFxFootprint(Grid &g, const refFxLayer_t &layer, LiveFxWork &work)
{
	auto &scratch = g.liveFx.scratch;
	scratch.clear();
	FxGridEmitter emitter{};
	VectorCopy(layer.origin, emitter.origin);
	VectorSet(emitter.power, 1.f, 1.f, 1.f);
	emitter.range = layer.radius;
	const float units = r_pbrWorldUnitsPerMeter->value;
	if (r_lightSceneLiveFxGrid->integer == 1)
	{
		emitter.light = 0;
		return liveFxProjection(g, emitter, units, work);
	}
	// Preserve the already authored bounce for a runner at its baked anchor.
	if (layer.age > 0 && std::any_of(g.liveFx.bakedBounce.begin(), g.liveFx.bakedBounce.end(),
		[&](const LightScene::Vec3 &p) {
			const float x = p.x-layer.dir[0], y = p.y-layer.dir[1];
			return x*x+y*y <= 32.f*32.f && fabsf(p.z-layer.dir[2]) <= 96.f;
		})) return true;
	constexpr unsigned samples = 8;
	if (work.rays + samples > LiveFxMaxRays) return false;
	work.rays += samples;
	std::vector<FxGridEmitter> patches;
	addFxBounce(g, emitter, units, patches, samples, true);
	for (const auto &patch : patches)
		if (!liveFxProjection(g, patch, units, work)) return false;
	// Several patches from the same light may contribute to the same node.
	std::sort(scratch.begin(), scratch.end(), [](const LiveFxHit &a, const LiveFxHit &b) { return a.node < b.node; });
	size_t count = 0;
	for (size_t i = 0; i < scratch.size(); ++i)
	{
		if (count && scratch[count-1].node == scratch[i].node)
		{
			for (int k = 0; k < 9; ++k) scratch[count-1].sh[k] += scratch[i].sh[k];
		}
		else scratch[count++] = scratch[i];
	}
	scratch.resize(count);
	return true;
}

static void applyLiveFxColor(FxGridLiveNode &node, const LiveFxHit &hit, const vec3_t delta)
{
	for (int k = 0; k < 9; ++k)
		for (int c = 0; c < 3; ++c)
			node.sh[k][c] += double(hit.sh[k])*delta[c];
}

static void removeLiveFx(LiveFxGrid &live, unsigned slot)
{
	auto &source = live.sources[slot];
	const uint32_t flag = uint32_t(1) << slot;
	vec3_t delta;
	VectorNegate(source.power, delta);
	for (const auto &hit : source.hits)
	{
		auto it = live.nodes.find(hit.node);
		it->second.owners &= ~flag;
		if (it->second.owners) applyLiveFxColor(it->second, hit, delta);
		else live.nodes.erase(it);
	}
	live.hits -= source.hits.size();
	source.hits.clear();
	source.light.age = 0;
}

static bool sameLiveFxGeometry(const refFxLayer_t &a, const refFxLayer_t &b)
{
	return a.radius == b.radius && VectorCompare(a.origin, b.origin);
}

static void updateLiveFx(Grid &g)
{
	auto &live = g.liveFx;
	const auto started = std::chrono::steady_clock::now();
	auto &incoming = live.incoming;
	std::sort(incoming.begin(), incoming.end(),
		[](const refFxLayer_t &a, const refFxLayer_t &b) { return a.age < b.age; });
	incoming.erase(std::unique(incoming.begin(), incoming.end(),
		[](const refFxLayer_t &a, const refFxLayer_t &b) { return a.age == b.age; }), incoming.end());

	const auto byIdentity = [](const refFxLayer_t &layer, int key) { return layer.age < key; };
	for (auto p = live.misses.begin(); p != live.misses.end(); )
	{
		const auto active = std::lower_bound(incoming.begin(), incoming.end(), p->first, byIdentity);
		if (active == incoming.end() || active->age != p->first) p = live.misses.erase(p);
		else ++p;
	}
	LiveFxWork work{unsigned(r_lightSceneLiveFxGridBudget->integer)};
	LiveFxStats changes;
	for (unsigned slot = 0; slot < live.sources.size(); ++slot)
	{
		const int id = live.sources[slot].light.age;
		if (!id) continue;
		const auto it = std::lower_bound(incoming.begin(), incoming.end(), id, byIdentity);
		if (it != incoming.end() && it->age == id) continue;
		if (r_lightSceneLiveFxGridTrace->integer)
			ri.Printf(PRINT_ALL, "LiveFXGrid release time=%d id=%d hits=%u\n",
				live.pending, id, unsigned(live.sources[slot].hits.size()));
		removeLiveFx(live, slot);
		++changes.removed;
	}
	for (const auto &light : incoming)
	{
		auto it = std::find_if(live.sources.begin(), live.sources.end(),
			[&](const LiveFxSource &s) { return s.light.age == light.age; });
		const bool sameGeometry = it != live.sources.end() && sameLiveFxGeometry(it->light, light);
		if (sameGeometry && VectorCompare(it->light.color, light.color))
		{
			++changes.reused;
			continue;
		}

		vec3_t power;
		if (!fxGridPower(light, r_pbrWorldUnitsPerMeter->value, power)) continue;
		if (sameGeometry)
		{
			vec3_t delta;
			VectorSubtract(power, it->power, delta);
			for (const auto &hit : it->hits) applyLiveFxColor(live.nodes.at(hit.node), hit, delta);
			VectorCopy(power, it->power);
			VectorCopy(light.color, it->light.color);
			++changes.relit;
			continue;
		}
		if (it != live.sources.end()) removeLiveFx(live, unsigned(it-live.sources.begin()));
		else it = std::find_if(live.sources.begin(), live.sources.end(),
			[](const LiveFxSource &s) { return !s.light.age; });

		const unsigned visits = work.limit-work.candidates, rays = LiveFxMaxRays-work.rays;
		const auto miss = live.misses.find(light.age);
		if (miss != live.misses.end() && sameLiveFxGeometry(miss->second.light, light) &&
			visits <= miss->second.visits && rays <= miss->second.rays)
		{
			// A fixed geometry that already exhausted this much work will
			// still fail. Retry when more budget is available or it moves.
			++changes.fallback;
			++changes.cached;
			continue;
		}
		if (it == live.sources.end())
		{
			++changes.fallback;
			continue;
		}
		if (!liveFxFootprint(g, light, work))
		{
			live.misses[light.age] = {light, visits, rays};
			++changes.fallback;
			continue;
		}
		if (live.hits+live.scratch.size() > LiveFxMaxHits)
		{
			++changes.fallback;
			continue;
		}
		live.misses.erase(light.age);
		it->light = light;
		VectorCopy(power, it->power);
		it->hits.swap(live.scratch);
		live.hits += it->hits.size();
		const uint32_t flag = uint32_t(1) << unsigned(it-live.sources.begin());
		for (const auto &hit : it->hits)
		{
			auto &node = live.nodes[hit.node];
			node.owners |= flag;
			applyLiveFxColor(node, hit, power);
		}
		if (r_lightSceneLiveFxGridTrace->integer)
			ri.Printf(PRINT_ALL, "LiveFXGrid source time=%d id=%d slot=%u origin=%.3f,%.3f,%.3f radius=%.1f hits=%u\n",
				live.pending, light.age, unsigned(it-live.sources.begin())+1, light.origin[0], light.origin[1],
				light.origin[2], light.radius, unsigned(it->hits.size()));
		++changes.rebuilt;
	}
	const double us = std::chrono::duration<double,std::micro>(std::chrono::steady_clock::now()-started).count();
	auto &stats = live.stats;
	++stats.frames;
	stats.rebuilt += changes.rebuilt;
	stats.relit += changes.relit;
	stats.reused += changes.reused;
	stats.removed += changes.removed;
	stats.cached += changes.cached;
	stats.fallback += changes.fallback;
	stats.candidates += work.candidates;
	stats.rays += work.rays;
	stats.us += us;
	if (r_lightSceneLiveFxGridTrace->integer && (!incoming.empty() || changes.removed))
		ri.Printf(PRINT_ALL, "LiveFXGrid frame time=%d lights=%u nodes=%u rebuilt=%u relit=%u reused=%u removed=%u fallback=%u cached=%u candidates=%u rays=%u us=%.3f\n",
			live.pending, unsigned(incoming.size()), unsigned(live.nodes.size()), changes.rebuilt, changes.relit,
			changes.reused, changes.removed, changes.fallback, changes.cached, work.candidates, work.rays, us);
	live.time = live.pending;
	live.pending = -1;
}

static void reportLiveFx(const LiveFxGrid &live)
{
	if (!r_lightSceneLiveFxGrid->integer) return;
	const auto &s = live.stats;
	size_t bytes = live.nodes.size()*(sizeof(FxGridLiveNode)+sizeof(uint32_t)) +
		live.incoming.capacity()*sizeof(refFxLayer_t) + live.scratch.capacity()*sizeof(LiveFxHit) +
		live.misses.size()*(sizeof(int)+sizeof(LiveFxMiss));
	for (const auto &source : live.sources) bytes += source.hits.capacity()*sizeof(LiveFxHit);
	for (const auto &bin : live.fineBins) bytes += sizeof(bin)+bin.second.capacity()*sizeof(uint32_t);
	ri.Printf(PRINT_ALL, "LiveFXGrid stats mode=%d frames=%u rebuilt=%u relit=%u reused=%u removed=%u fallback=%u cached=%u candidates=%llu rays=%llu nodes=%u payloadBytes=%u meanUs=%.3f\n",
		r_lightSceneLiveFxGrid->integer, s.frames, s.rebuilt, s.relit, s.reused, s.removed, s.fallback, s.cached,
		static_cast<unsigned long long>(s.candidates), static_cast<unsigned long long>(s.rays),
		unsigned(live.nodes.size()), unsigned(bytes), s.us/std::max(1u,s.frames));
}
