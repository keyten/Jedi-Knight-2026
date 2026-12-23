static constexpr int FxBucketSize = 128;
static constexpr size_t FxBuildLimit = 4 * 1024 * 1024;
static constexpr size_t FxValueLimit = 524288;

static Point fxBucket(const float *position)
{
	return {int(floorf(position[0]/FxBucketSize)), int(floorf(position[1]/FxBucketSize)),
		int(floorf(position[2]/FxBucketSize))};
}

struct FxGridEmitter {
	vec3_t origin, power, normal{};
	float range, size = Rend2PBR::kDefaultEmitterRadiusMeters;
	int light = -1; // Only the direct emitter owns a matching live diffuse lobe.
};

static trace_t fxGridTrace(const vec3_t from, const vec3_t to)
{
	trace_t trace{};
	ri.SV_Trace(&trace, from, vec3_origin, vec3_origin, to, ENTITYNUM_NONE,
		CONTENTS_SOLID, G2_NOCOLLIDE, 0);
	return trace;
}

static bool fxGridVisible(Grid &g, const vec3_t from, const vec3_t to)
{
	if (g.occluders.blocked(from, to)) return false;
	const auto trace = fxGridTrace(from, to);
	return !trace.startsolid && !trace.allsolid && trace.fraction == 1.f;
}

static std::vector<LightScene::Vec3> bakedFxBounceOrigins()
{
	std::vector<LightScene::Vec3> anchors;
	const auto scene = publication.acquire();
	if (!scene) return anchors;
	std::set<int> existing;
	for (const auto &source : scene->sources)
		if (source.channels[LightScene::Objects])
			existing.insert(source.fxBounceEntities.begin(), source.fxBounceEntities.end());
	for (const auto &source : scene->sources)
		if (source.origin.fxEntity >= 0 && existing.count(source.origin.fxEntity))
		{
			auto center = source.center;
			if (source.kind == "tube")
				center = {(source.start.x+source.end.x)*.5f,
					(source.start.y+source.end.y)*.5f, (source.start.z+source.end.z)*.5f};
			anchors.push_back(center);
		}
	return anchors;
}

static void addFxBounce(Grid &g, const FxGridEmitter &light, float units,
	std::vector<FxGridEmitter> &emitters, int samples = 16, bool limitPath = false)
{
	// Reference experiment. OC01 has no reflectance or texture IDs. Estimate
	// transport from neutral 20% Lambertian surfaces with fixed solid-angle
	// quadrature and a patch footprint from the first hit.
	constexpr float rho = .20f;
	const float solidAngle = 4.f*float(M_PI)/samples;
	for (int k = 0; k < samples; ++k)
	{
		const float z = 1.f-2.f*(k+.5f)/samples, theta = k*2.39996323f;
		float r = sqrtf(1.f-z*z);
		vec3_t direction = {r*cosf(theta), r*sinf(theta), z}, end;
		VectorMA(light.origin, light.range, direction, end);
		const auto hit = fxGridTrace(light.origin, end);
		const float cosine = -DotProduct(direction, hit.plane.normal);
		if (hit.startsolid || hit.allsolid || hit.fraction >= 1.f || hit.entityNum != ENTITYNUM_WORLD ||
			cosine < .15f || hit.fraction*light.range < 2.f) continue;
		FxGridEmitter patch{};
		VectorMA(hit.endpos, 1.f, hit.plane.normal, patch.origin);
		if (g.occluders.blocked(light.origin, patch.origin)) continue;
		VectorCopy(hit.plane.normal, patch.normal);
		const float distance = hit.fraction*light.range;
		// Moving lights use the remaining path length as their bounce range.
		patch.range = limitPath ? light.range-distance : light.range;
		patch.size = Rend2PBR::WorldDistanceToMeters(
			distance*sqrtf(solidAngle/(float(M_PI)*cosine)), units);
		VectorScale(light.power, rho*solidAngle/float(M_PI)*Rend2PBR::RangeWindow(distance, light.range), patch.power);
		emitters.push_back(patch);
	}
}

static bool fxGridPower(const refFxLayer_t &layer, float units, vec3_t power)
{
	if (!Rend2PBR::NormalizeChromaticity(layer.color, power)) return false;
	const float intensity = Rend2PBR::LegacyRadiusToSceneCandela(layer.radius, units,
		r_pbrLegacyReference->value) * Rend2PBR::Luminance(layer.color);
	VectorScale(power, intensity, power);
	return true;
}

static void fxCosineBasis(const vec3_t delta, float *out)
{
	const float x = delta[0], y = delta[1], z = delta[2];
	constexpr float l1 = .488602512f * (2.f/3.f);
	constexpr float l2 = .25f * 1.092548431f;
	const float basis[] = {.282094792f, l1*x, l1*y, l1*z, l2*x*y, l2*y*z,
		.25f*.315391565f*(3.f*z*z-1.f), l2*x*z, .25f*.546274215f*(x*x-y*y)};
	std::copy(std::begin(basis), std::end(basis), out);
}

static bool buildStationaryFx(Grid &g)
{
	const auto start = std::chrono::steady_clock::now();
	auto &fx = g.fx;
	const auto &w = *tr.world;
	const size_t base = g.nodes.size();
	if (!base || fx.lights.empty() || g.occluders.boxes.empty() || !r_pbrPhysical->integer)
	{
		ri.Printf(PRINT_ALL, "FXGrid legacy: lights=%d grid=%d OC01=%d physical=%d\n",
			int(fx.lights.size()), int(base), int(!g.occluders.boxes.empty()), r_pbrPhysical->integer);
		return false;
	}

	const bool direct = (r_lightSceneFxGrid->integer & 1) != 0;
	const bool bounce = (r_lightSceneFxGrid->integer & 2) != 0;
	const auto bakedBounce = bounce ? bakedFxBounceOrigins() : std::vector<LightScene::Vec3>{};
	const float units = r_pbrWorldUnitsPerMeter->value;
	std::vector<FxGridEmitter> emitters;
	std::vector<bool> used(fx.lights.size());
	int blockedBounce = 0, bounceEmitters = 0;
	for (unsigned i = 0; i < fx.lights.size(); ++i)
	{
		const auto &light = fx.lights[i];
		FxGridEmitter emitter{};
		if (!fxGridPower(light, units, emitter.power)) continue;
		VectorCopy(light.origin, emitter.origin);
		emitter.range = light.radius;
		emitter.light = i;
		if (direct) emitters.push_back(emitter);
		if (bounce)
		{
			const auto covered = std::any_of(bakedBounce.begin(), bakedBounce.end(), [&](const LightScene::Vec3 &p) {
				const float x = p.x-light.dir[0], y = p.y-light.dir[1];
				return x*x+y*y <= 32.f*32.f && fabsf(p.z-light.dir[2]) <= 96.f;
			});
			if (covered) ++blockedBounce;
			else
			{
				const size_t before = emitters.size();
				addFxBounce(g, emitter, units, emitters);
				bounceEmitters += int(emitters.size()-before);
			}
		}
	}
	std::map<Point, std::vector<unsigned>> buckets;
	size_t references = 0;
	for (unsigned i = 0; i < emitters.size(); ++i)
	{
		const auto &light = emitters[i];
		vec3_t low, high;
		for (int axis = 0; axis < 3; ++axis)
		{
			low[axis] = light.origin[axis]-light.range;
			high[axis] = light.origin[axis]+light.range;
		}
		const auto lo = fxBucket(low), hi = fxBucket(high);
		for (int x = lo[0]; x <= hi[0]; ++x)
			for (int y = lo[1]; y <= hi[1]; ++y)
				for (int z = lo[2]; z <= hi[2]; ++z)
				{
					if (++references > FxBuildLimit) return false;
					buckets[{x,y,z}].push_back(i);
				}
	}

	size_t tests = 0, rays = 0, baseLit = 0;
	const size_t nodes = base+g.layer.nodes.size();
	fx.pages.resize((nodes+StationaryFxGrid::PageNodes-1)/StationaryFxGrid::PageNodes);
	for (size_t index = 0; index < nodes; ++index)
	{
		vec3_t end;
		if (index < base)
		{
			unsigned coord = g.nodes[index].index;
			for (int j = 0; j < 3; ++j)
			{
				end[j] = w.lightGridOrigin[j]+(coord%w.lightGridBounds[j])*w.lightGridSize[j];
				coord /= w.lightGridBounds[j];
			}
			if (!g.positions.empty()) VectorAdd(end, g.positions[index].delta, end);
		}
		else VectorCopy(g.layer.nodes[index-base].end, end);
		const auto bin = buckets.find(fxBucket(end));
		if (bin == buckets.end()) continue;
		ObjectResidual sample{};
		for (unsigned id : bin->second)
		{
			if (++tests > FxBuildLimit) return false;
			const auto &light = emitters[id];
			vec3_t delta;
			VectorSubtract(light.origin, end, delta);
			const float distance2 = VectorLengthSquared(delta);
			if (distance2 >= light.range*light.range || distance2 < 1e-8f) continue;
			const float distance = sqrtf(distance2);
			VectorScale(delta, 1.f/distance, delta);
			const float cosine = light.light >= 0 ? 1.f : -DotProduct(delta, light.normal);
			if (cosine <= 0.f) continue;
			++rays;
			if (!fxGridVisible(g, light.origin, end)) continue;
			const float attenuation = cosine * Rend2PBR::PointIrradiance(1.f, distance, light.range, units, light.size);
			vec3_t rgb;
			VectorScale(light.power, attenuation, rgb);
			float basis[9];
			fxCosineBasis(delta, basis);
			for (int k = 0; k < 9; ++k) VectorMA(sample.sh[k], float(M_PI)*basis[k], rgb, sample.sh[k]);
			if (light.light >= 0) used[light.light] = true;
		}
		if (sample.sh[0][0] <= 0.f && sample.sh[0][1] <= 0.f && sample.sh[0][2] <= 0.f) continue;
		if (fx.values.size() >= FxValueLimit) return false;
		fx.insert(index, sample);
		if (index < base) ++baseLit;
	}
	fx.owners.assign(MAX_GENTITIES+1, -1);
	int admitted = 0;
	for (unsigned i = 0; i < fx.lights.size(); ++i)
		if (used[i])
		{
			fx.owners[fx.lights[i].age] = i;
			++admitted;
		}
	const size_t bytes = (fx.pages.capacity()+fx.slots.capacity())*sizeof(unsigned) +
		fx.owners.capacity()*sizeof(int) +
		fx.values.capacity()*sizeof(ObjectResidual)+fx.lights.capacity()*sizeof(refFxLayer_t);
	const double ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now()-start).count();
	ri.Printf(PRINT_ALL, "FXGrid ready map=%s admitted=%d registered=%d base=%d fine=%d candidates=%d rays=%d bytes=%d ms=%.3f\n",
		w.baseName, admitted, int(fx.lights.size()), int(baseLit), int(fx.values.size()-baseLit),
		int(tests), int(rays), int(bytes), ms);
	if (bounce) ri.Printf(PRINT_ALL, "FXGrid bounce emitters=%d bakedExcluded=%d\n",
		bounceEmitters, blockedBounce);
	return !fx.values.empty();
}
