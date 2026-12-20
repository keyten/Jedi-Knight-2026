// Per colour view, indexed by the original main/sky/portal slot, never by
// the compacted view number. Store only the previous unbiased top K.
using LocalHistory = Rend2Ltc::SelectionHistory<MAX_RENDER_DLIGHTS>;
static LocalHistory localHistory[4];
static int localSelectionMode;

struct LocalReceivers
{
	struct Sample { Rend2Ltc::Vec3 point; bool air; };
	Sample samples[30];
	int count;
	const LocalHistory *previous;

	void sample(const viewParms_t &camera, bool fog)
	{
		count = 0;
		const auto &eye = camera.ori.origin;
		const float sx = tanf(DEG2RAD(camera.fovX * .5f));
		const float sy = tanf(DEG2RAD(camera.fovY * .5f));
		const float depth = Com_Clamp(128.f, 4096.f, camera.zFar);
		for (int y = -1; y <= 1; ++y)
		for (int x = -2; x <= 2; ++x)
		{
			vec3_t end;
			VectorMA(eye, depth, camera.ori.axis[0], end);
			VectorMA(end, depth * sx * x * .4f, camera.ori.axis[1], end);
			VectorMA(end, depth * sy * y * .7f, camera.ori.axis[2], end);
			trace_t hit = {};
#ifdef REND2_SP
			ri.SV_Trace(&hit, eye, vec3_origin, vec3_origin, end, ENTITYNUM_NONE, CONTENTS_SOLID, G2_NOCOLLIDE, 0);
#else
			ri.CM_BoxTrace(&hit, eye, end, vec3_origin, vec3_origin, 0, CONTENTS_SOLID, 0);
#endif
			if (hit.startsolid || hit.allsolid) continue;
			if (hit.fraction < 1.f)
				samples[count++] = {R_LtcVector(hit.endpos), false};
			if (fog)
			{
				vec3_t mid;
				VectorSubtract(end, eye, mid);
				VectorMA(eye, hit.fraction * .5f, mid, mid);
				samples[count++] = {R_LtcVector(mid), true};
			}
		}
	}

	float score(int i, float base) const
	{
		const auto &light = s_al.lights[i];
		const auto &shape = s_mapInfluences[i];
		const int flags = LocalFrameFlags(light.localFlags);
		vec3_t normal;
		CrossProduct(light.right, light.up, normal);
		float peak = 0;
		for (int j = 0; j < count; ++j)
		{
			const auto &s = samples[j];
			if (s.air ? !(flags & LS_FOG) : (flags & LS_FOG_ONLY)) continue;
			const float radius = shape.reach + light.halfDiagonal;
			if (DistanceSquared(s.point.data(), light.center) >= radius * radius) continue;
			const float d2 = shape.DistanceSqToEmitter(s.point);
			if (d2 >= shape.reach * shape.reach) continue;
			vec3_t delta;
			VectorSubtract(s.point.data(), light.center, delta);
			const float cosine = light.twoSided ? 1.f :
				Com_Clamp(0.f, 1.f, DotProduct(delta, normal) / sqrtf(Q_max(1.f, d2)));
			const float falloff = 1.f - d2 / (shape.reach * shape.reach);
			const float value = shape.Importance(d2, false) * (.15f + .85f * cosine) * falloff;
			peak = Q_max(peak, value);
		}
		// Keep a floor for specular receivers missed by sparse rays, including
		// reflections from off-screen emitters and non-solid geometry.
		return base + .25f * peak;
	}

	float bonus(int i) const
	{
		return previous ? previous->bonus(i) : 1.f;
	}
};
