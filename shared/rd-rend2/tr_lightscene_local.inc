// Included by tr_arealights.cpp. Convert once per publication, before the
// existing LTC tree is built. A non-null empty view still owns the map list.
static LightScene::View s_localScene;
namespace {
struct LocalCount {
	int total, visible, submitted, unsupported;
};
LocalCount localCounts[4], localBase[4];
struct LocalPoint {
	dlight_t light;
	Rend2Ltc::Influence bounds;
};
std::vector<LocalPoint> localPoints;
std::vector<unsigned char> localVisible;
int localCookieFailures;
float localMilliseconds;
bool directArea, directSpot, directCookieMissing, directActive;
const char *directReason = "awaiting view";

const char *DirectRestriction()
{
	if (!R_LocalSceneUnbaked()) return "full bake or external data";
	if (!tr.linearLight || !r_hdr->integer || r_lightReconUse->integer || r_diffuseIBL->integer ||
		r_ssgi->integer || r_fullbright->integer) return "requires linear HDR without recon, diffuse IBL, SSGI or fullbright";
	if (directArea && (!s_al.active || !r_ltcMaxLights->integer || r_ltcIntensityScale->value <= 0))
		return "required LTC unavailable or zero budget";
	if (directSpot && !r_spotLights->integer) return "required spot disabled";
	if (directCookieMissing) return "required cookie unavailable";
	for (const auto &p : localPoints)
		if ((p.light.areaFlags & LS_DIRECT) && p.light.cookieLayer >= 0 &&
			(!R_LightCookiesActive() || ((p.light.areaFlags & LS_RGB) && r_spotLightCookies->integer != 2)))
			return "required cookie disabled";
	return nullptr;
}

// Apply one decision to every emitter before assigning scene indices.
int LocalFrameFlags(int flags)
{
	if (!directActive) flags &= ~LS_DIRECT;
	if (flags & LS_DIRECT) flags &= ~(AREALIGHT_SPECULAR_ONLY | LS_FOG_ONLY);
	return flags;
}

// Reuse only the static ranking. Dynamic compaction, capacity checks, light
// uploads and point/cookie eligibility still run for every scene.
struct LocalRankingCache {
	std::array<Rend2Ltc::View, 4> views;
	int count, budget, visible[2];
	bool valid, cull, fog;
} localRanking;
bool reusedLocalRanking;

void CopySceneVector(const LightScene::Vec3 &v, vec3_t dst)
{
	VectorSet(dst, v.x, v.y, v.z);
}

float LocalRadiance(float value)
{
	return LightScene::LocalScale(value, s_localScene->calibration == "previewEquivalent", R_PBRPhysicalToScene());
}

void ResetLocalLights()
{
	if (s_localScene) R_LocalSceneReleaseCookies();
	s_localScene.reset();
	localPoints.clear();
	localVisible.clear();
	for (auto &stats : localCounts) stats = {};
	for (auto &stats : localBase) stats = {};
	localCookieFailures = 0;
	directArea = directSpot = directCookieMissing = directActive = false;
	directReason = "awaiting view";
	localMilliseconds = 0;
	localRanking.valid = reusedLocalRanking = false;
}

void BuildLocalLights()
{
	ResetLocalLights();
	s_localScene = R_LightSceneSnapshot();
	if (!s_localScene) return;
	// Stable ID order is also the final tie breaker for both selectors.
	for (const auto &entry : s_localScene->byId)
	{
		const auto &s = s_localScene->sources[entry.second];
		const bool spot = s.kind == "spot";
		const int type = s.kind == "rect" ? 0 : s.kind == "tube" ? 1 : spot ? 3 : 2;
		auto &stats = localCounts[type];
		++stats.total;
		int flags = LS_LOCAL | AREALIGHT_SPECULAR_ONLY;
		if (s.channels[LightScene::Fog]) flags |= LS_FOG;
		if (!s.channels[LightScene::Specular] || !r_specularMapping->integer) flags |= LS_FOG_ONLY | LS_NO_SPEC;
		if (R_LocalSceneUnbaked() && s.channels[LightScene::Direct])
		{
			flags |= LS_DIRECT;
			directArea |= type < 2;
			directSpot |= spot;
		}
		if (!s.channels[LightScene::Objects]) flags |= LS_WORLD_ONLY;
		if ((flags & LS_FOG_ONLY) && !(flags & (LS_FOG | LS_DIRECT)))
		{
			++stats.unsupported;
			continue;
		}
		if (type <= 1)
		{
			mapAreaLight_t l{};
			l.type = type ? DLIGHT_LINE : DLIGHT_RECT;
			l.localFlags = flags;
			l.noShadow = !s.channels[LightScene::Shadows];
			l.range = s.rangeWorld;
			l.physical = qtrue;
			l.intensity = 1;
			CopySceneVector(s.colorY1, l.color);
			VectorScale(l.color, LocalRadiance(s.luminanceNits), l.color);
			Q_strncpyz(l.name, s.id.c_str(), sizeof(l.name));
			if (type == 0)
			{
				vec3_t normal;
				CopySceneVector(s.center, l.center);
				CopySceneVector(s.direction, normal);
				CopySceneVector(s.right, l.right);
				CrossProduct(normal, l.right, l.up);
				l.halfWidth = s.size[0] * .5f;
				l.halfHeight = s.size[1] * .5f;
			}
			else
			{
				vec3_t a, b;
				CopySceneVector(s.start, a);
				CopySceneVector(s.end, b);
				VectorAdd(a, b, l.center);
				VectorScale(l.center, .5f, l.center);
				VectorSubtract(b, a, l.right);
				l.halfWidth = .5f * VectorNormalize(l.right);
				l.halfHeight = s.radius;
				PerpendicularVector(l.up, l.right);
				l.twoSided = qtrue;
			}
			s_al.lights.push_back(l);
			continue;
		}

		LocalPoint p{};
		auto &dl = p.light;
		CopySceneVector(s.center, dl.origin);
		dl.areaId = dl.cookieLayer = dl.spotShadowSlot = -1;
		dl.areaFlags = flags;
		dl.noShadow = qtrue; // independent highlights never displace gameplay shadow slots
		dl.radius = s.rangeWorld;
		dl.emitterRadius = Q_max(8.0f, s.radius);
		dl.physicalIntensity = qtrue;
		const float units = s_localScene->worldUnitsPerMeter;
		dl.canonicalIntensity = LocalRadiance(s.peakCandela);
		CopySceneVector(s.colorY1, dl.color);
		// Shader distances are in BSP units. Convert cd to the numerator
		// of the inverse-square law once, independently of legacy PBR scale.
		VectorScale(dl.color, LightScene::PointNumerator(dl.canonicalIntensity, units), dl.color);
		dl.spotCosInner = -1;
		dl.spotCosOuter = -2;
		if (spot)
		{
			dl.spot = qtrue;
			CopySceneVector(s.direction, dl.spotDir);
			dl.spotCosInner = s.cosInner;
			dl.spotCosOuter = s.cosOuter;
			if (s.falloff == LightScene::Falloff::LinearCosine) dl.areaFlags |= LS_LINEAR;
			if (!s.cookiePath.empty())
			{
				vec3_t up;
				CopySceneVector(s.cookieUp, up);
				const bool rgb = s.cookieMode == "rgb";
				if (rgb) dl.areaFlags |= LS_RGB;
				std::string key = s_localScene->cookieHashes.at(s.cookiePath) +
					(rgb ? "/srgb/rgb" : "/linear/mask");
				key.append(reinterpret_cast<const char *>(up), sizeof(up));
				int handle = r_lightSceneCookies->integer && r_spotLightCookies->integer >= (rgb ? 2 : 1) ?
					R_LocalSceneCookie(s.cookiePath.c_str(), LightScene::Hash(key.data(), key.size()).c_str(), rgb) : 0;
				R_SpotSetCookie(&dl, handle, up);
				vec3_t axisPoint;
				VectorMA(dl.origin, 64, dl.spotDir, axisPoint);
				vec2_t uv;
				if (dl.cookieLayer < 0 || !R_SpotCookieUV(&dl, axisPoint, uv))
				{
					++stats.unsupported;
					++localCookieFailures;
					directCookieMissing |= (flags & LS_DIRECT) != 0;
					continue;
				}
			}
		}
		vec3_t center;
		float radius;
		R_SpotBoundingSphere(&dl, center, &radius);
		p.bounds.center = R_LtcVector(center);
		p.bounds.reach = radius;
		localPoints.push_back(p);
	}
	localVisible.resize(s_al.lights.size());
	std::copy(localCounts, localCounts + 4, localBase);
}

void SubmitLocalPoints(const Rend2Ltc::View *views, int count, int capacity)
{
	static std::vector<Rend2Ltc::Rank> ranked;
	ranked.clear();
	for (int i = 0; i < int(localPoints.size()); ++i)
	{
		const auto &p = localPoints[i];
		const auto &dl = p.light;
		auto &stats = localCounts[dl.spot ? 3 : 2];
		if ((dl.spot && !r_spotLights->integer) ||
			((LocalFrameFlags(dl.areaFlags) & LS_FOG_ONLY) && (!(dl.areaFlags & LS_FOG) || r_volumetricFog->integer != 2)) ||
			(dl.cookieLayer >= 0 && (!R_LightCookiesActive() ||
				((dl.areaFlags & LS_RGB) && r_spotLightCookies->integer != 2))))
		{
			++stats.unsupported;
			continue;
		}
		float score = -1;
		for (int v = 0; v < count; ++v)
		{
			const float d2 = p.bounds.DistanceSqToEmitter(views[v].origin);
			if (p.bounds.Touches(views[v], d2))
				score = Q_max(score, dl.canonicalIntensity / (d2 + dl.emitterRadius * dl.emitterRadius));
		}
		if (score < 0) continue;
		++stats.visible;
		if (capacity > 0) Rend2Ltc::KeepBest(ranked, {-score, i}, capacity);
	}
	std::sort_heap(ranked.begin(), ranked.end());
	for (const auto &rank : ranked)
	{
		auto *dl = R_AllocSceneDlight();
		if (!dl) break;
		*dl = localPoints[rank.second].light;
		dl->areaFlags = LocalFrameFlags(dl->areaFlags);
		++localCounts[dl->spot ? 3 : 2].submitted;
	}
}
} // namespace

void R_LocalSceneReport()
{
	ri.Printf(PRINT_ALL, "Local owner=%s world/object localDirect=%s indirect=legacy reason=%s LTC=%d spot=%d fog=%d cookiesFailed=%d selection=%.3f ms reused=%d\n",
		s_localScene ? "LightScene" : "legacy", directActive ? "unbaked" : "legacy",
		directReason ? directReason : "-", s_al.active, r_spotLights->integer,
		r_volumetricFog->integer, localCookieFailures, localMilliseconds, int(reusedLocalRanking));
	if (!s_localScene) return;
	if (!s_al.active) ri.Printf(PRINT_ALL, "Local rect/tube require r_forwardPlus, r_ltcAreaLights and LTC texture units\n");
	if (!r_spotLights->integer) ri.Printf(PRINT_ALL, "Local spot disabled by r_spotLights\n");
	if (!r_dynamiclight->integer || r_vertexLight->integer == 1)
		ri.Printf(PRINT_ALL, "Local submission requires r_dynamiclight and no forced vertex lighting\n");
	if (!r_specularMapping->integer)
		ri.Printf(PRINT_ALL, "Local surface highlights require r_specularMapping\n");
	ri.Printf(PRINT_ALL, "Local capabilities: no local point shadows, water or weather proxies. Fog requires r_volumetricFog 2, LTC fog requires r_volumetricAreaLights 1\n");
	if (localCookieFailures)
		ri.Printf(PRINT_ALL, "Local cookie unavailable: check r_lightSceneCookies, r_spotLightCookies, exact path, image decode and 16-layer limit\n");
	const char *types[] = {"rect", "tube", "point", "spot"};
	for (int i = 0; i < 4; ++i)
	{
		const auto &c = localCounts[i];
		ri.Printf(PRINT_ALL, "Local %s total=%d eligible=%d submitted=%d culled=%d dropped=%d unsupported=%d\n",
			types[i], c.total, c.visible, c.submitted, c.total-c.visible-c.unsupported,
			c.visible-c.submitted, c.unsupported);
	}
}
