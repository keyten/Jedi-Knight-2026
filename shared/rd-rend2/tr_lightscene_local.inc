// Included by tr_arealights.cpp. Convert once per publication, before the
// existing LTC tree is built. A non-null empty view still owns the map list.
static LightScene::View s_localScene;
static LightScene::FogAccentLibrary localFogAccents;
static std::string localFogAccentStatus;
static LightScene::FixtureLibrary localRainFixtures;
static std::string localRainFixtureStatus;

static void LoadLocalRainFixtures()
{
	if (s_localScene && r_rainLightSceneLibrary && r_rainLightSceneLibrary->integer && localRainFixtureStatus.empty())
		localRainFixtures = R_ReadRainFixtureLibrary(*s_localScene, localRainFixtureStatus);
}

static void LoadLocalFogAccents()
{
	if (s_localScene && r_vfogAccentLibrary && r_vfogAccentLibrary->integer && localFogAccentStatus.empty())
		localFogAccents = R_ReadFogAccentLibrary(*s_localScene, localFogAccentStatus);
}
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
#ifdef REND2_SP
// Do not mutate LocalPoint or Snapshot. A missing/disabled optional mask
// must never exclude a lamp from the local, object-direct or fog selectors.
struct OptionalSpotMask {
	int handle = 0;
	LightScene::Vec3 up;
};
struct LocalSpotMasks {
	std::string status;
	std::map<std::string, int> rejected;
	std::vector<OptionalSpotMask> bySource;
	int bindings = 0, assigned = 0, submitted = 0;
} localSpotMasks;

bool SpotMasksRequested()
{
	return r_lightSceneSpotMasks->integer && r_lightSceneCookies->integer && r_spotLightCookies->integer;
}

void LoadLocalSpotMasks()
{
	auto &state = localSpotMasks;
	if (!state.status.empty() || !SpotMasksRequested()) return;
	auto library = R_ReadSpotMasks(*s_localScene, state.status);
	state.bindings = library.bindings;
	state.rejected = std::move(library.rejected);
	if (library.entries.empty()) return;
	state.bySource.resize(s_localScene->sources.size());
	// Orientation is carried on the dlight, so differently aimed lamps can
	// share one layer. Never retry a bad image per lamp or per frame.
	std::map<std::string, int> handles;
	for (const auto &entry : library.entries)
	{
		auto result = handles.emplace(entry.path, 0);
		int &handle = result.first->second;
		if (result.second && !R_OptionalSceneCookieFull())
		{
			auto key = LightScene::Hash(entry.path.data(), entry.path.size());
			handle = R_LocalSceneCookie(entry.path.c_str(), key.c_str(), false, true);
		}
		if (!handle)
		{
			++state.rejected[R_OptionalSceneCookieFull() ? "no spare layer" : "image unavailable"];
			continue;
		}
		auto &mask = state.bySource[entry.source];
		mask.handle = handle;
		mask.up = entry.up;
		++state.assigned;
	}
}

bool ApplyLocalSpotMask(size_t source, dlight_t &light)
{
	if (source >= localSpotMasks.bySource.size() || !light.spot || light.cookieLayer >= 0) return false;
	const auto &mask = localSpotMasks.bySource[source];
	if (!R_OptionalSceneCookieValid(mask.handle) || !SpotMasksRequested() || !R_LightCookiesActive())
		return false;
	const vec3_t up = {mask.up.x, mask.up.y, mask.up.z};
	R_SpotSetCookie(&light, mask.handle, up);
	return light.cookieLayer >= 0;
}

void ReportLocalSpotMasks()
{
	const auto &state = localSpotMasks;
	int resident = 0;
	std::map<int, int> layers;
	for (const auto &mask : state.bySource)
		if (R_OptionalSceneCookieValid(mask.handle))
		{
			++resident;
			++layers[mask.handle];
		}
	const bool enabled = SpotMasksRequested() && R_LightCookiesActive();
	ri.Printf(PRINT_ALL, "Spot masks status=%s bindings=%d assigned=%d layers=%d active=%d submitted=%d evicted=%d\n",
		!SpotMasksRequested() ? "disabled" : state.status.c_str(), state.bindings, state.assigned,
		int(layers.size()), enabled ? resident : 0, state.submitted, state.assigned - resident);
	for (const auto &reason : state.rejected)
		ri.Printf(PRINT_ALL, "Spot masks skipped=%d reason=%s\n", reason.second, reason.first.c_str());
}
#endif
std::vector<unsigned char> localVisible;
int localCookieFailures;
unsigned localFogShapes;
std::vector<const char *> localVisibility;
float localMilliseconds;
bool directArea, directSpot, directCookieMissing, directActive;
const char *directReason = "awaiting view";

const char *fogReason = "awaiting view";
static bool LocalStaticFogConflict();
static void PrintFogEmitterConflicts();
static bool LocalEntityFogConflict();

// Use the same predicates for frame selection and the full diagnostic list.
// Frame selection stops on the first blocker. Only a report formats the rest.
const char *LocalFogRestriction(std::string *details = nullptr)
{
	const char *first = nullptr;
	auto stop = [&](const char *reason) {
		if (!first) first = reason;
		if (!details) return true;
		if (!details->empty()) *details += ", ";
		*details += reason;
		return false;
	};
	if (!r_lightSceneFog->integer && stop("disabled")) return first;
	if (r_volumetricFog->integer != 2 && stop("requires fog mode 2")) return first;
	if (!R_VolumetricFroxelEnabled() && stop("froxel resources unavailable")) return first;
	if (!r_drawfog->integer && stop("drawfog disabled")) return first;
	if (!r_depthPrepass->integer && stop("depth prepass disabled")) return first;
	if (r_volumetricFogDlightScale->value <= 0 && stop("zero dynamic scattering scale")) return first;
	if (r_lightSceneFogOwner->integer)
	{
		if (r_volumetricFogStaticScale->value != 0 && (!tr.world || !tr.world->volumetricStaticGrid) &&
			!tr.refdef.resolvedSun.canonical && stop("unsplit solar baseline")) return first;
		if (R_CompareOff(RC_VOLUMETRICFOG) && stop("froxel comparison disabled")) return first;
		if ((R_CompareSplit(RC_VOLUMETRICFOG) || R_CompareSplit(RC_VOLUMETRICAREALIGHTS)) &&
			stop("split fog comparison")) return first;
		// A valid publication excludes BSP material and automatic LTC candidates.
		// Model and brush candidates have no authored LightScene source identity.
		if (LocalEntityFogConflict() && stop("unsplit model or brush emitters")) return first;
	}
	else
	{
		if (r_volumetricFogStaticScale->value != 0 &&
			stop("unsplit baked grid (requires r_volumetricFogStaticScale 0)")) return first;
		if (LocalStaticFogConflict() && stop("unsplit material emitters")) return first;
	}
	if (r_lightSceneFogOwner->integer)
	{
		const bool area = s_al.active && r_ltcMaxLights->integer > 0 &&
			r_volumetricAreaLights->integer && !R_CompareOff(RC_VOLUMETRICAREALIGHTS);
		const unsigned available = (area ? 3u : 0u) | 4u | (r_spotLights->integer ? 8u : 0u);
		if (!(localFogShapes & available) && stop("no usable authored fog emitters")) return first;
	}
	if (localCookieFailures && stop("missing cookie")) return first;
	for (const auto &p : localPoints)
		if ((p.light.areaFlags & LS_FOG) && p.light.cookieLayer >= 0 &&
			(!R_LightCookiesActive() || ((p.light.areaFlags & LS_RGB) && r_spotLightCookies->integer != 2)))
		{
			if (stop("cookie disabled")) return first;
			break;
		}
	if ((!r_dynamiclight->integer || r_vertexLight->integer == 1) && stop("dynamic lights unavailable")) return first;
	if (localPoints.empty() && (!s_al.active || !r_volumetricAreaLights->integer ||
		R_CompareOff(RC_VOLUMETRICAREALIGHTS))) stop("area disabled");
	return first;
}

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
	if (fogReason) flags &= ~LS_FOG;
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
	localFogAccents = {};
	localFogAccentStatus.clear();
	localRainFixtures = {};
	localRainFixtureStatus.clear();
	localPoints.clear();
#ifdef REND2_SP
	localSpotMasks = {};
#endif
	localVisible.clear();
	localVisibility.clear();
	for (auto &stats : localCounts) stats = {};
	for (auto &stats : localBase) stats = {};
	localCookieFailures = 0;
	localFogShapes = 0;
	directArea = directSpot = directCookieMissing = directActive = false;
	directReason = fogReason = "awaiting view";
	localMilliseconds = 0;
	localRanking.valid = reusedLocalRanking = false;
}

static float LocalFogScale(const LightScene::Source &s)
{
	return r_lightSceneFogScaleEnable->integer ? s.fogScale : 1.f;
}

mapAreaLight_t LocalAreaSource(const LightScene::Source &s, size_t index, int flags)
{
	const bool rect = s.kind == "rect";
	mapAreaLight_t l{};
	l.type = rect ? DLIGHT_RECT : DLIGHT_LINE;
	l.localFlags = flags;
	l.sceneSource = index;
	l.noShadow = !s.channels[LightScene::Shadows];
	l.range = s.rangeWorld;
	l.physical = qtrue;
	l.intensity = 1;
	CopySceneVector(s.colorY1, l.color);
	VectorScale(l.color, LocalRadiance(s.luminanceNits), l.color);
	Q_strncpyz(l.name, s.id.c_str(), sizeof(l.name));
	if (rect)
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
	return l;
}

bool LocalPointSource(const LightScene::Source &s, size_t index, int flags, dlight_t &dl)
{
	const bool spot = s.kind == "spot";
	CopySceneVector(s.center, dl.origin);
	// Negative IDs stay outside the map-area namespace. Preserve the
	// identity of even coincident spots for the temporal history.
	dl.areaId = -2 - int(index);
	dl.cookieLayer = dl.spotShadowSlot = -1;
	dl.localFogScale = LocalFogScale(s);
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
	}

	if (!s.cookiePath.empty())
	{
		vec3_t up;
		CopySceneVector(s.cookieUp, up);
		const bool rgb = s.cookieMode == "rgb";
		if (rgb) dl.areaFlags |= LS_RGB;
		std::string key = s_localScene->cookieHashes.at(s.cookiePath) +
			(rgb ? "/srgb/rgb" : "/linear/mask");
		key.append(reinterpret_cast<const char *>(up), sizeof(up));
		const int handle = r_lightSceneCookies->integer && r_spotLightCookies->integer >= (rgb ? 2 : 1) ?
			R_LocalSceneCookie(s.cookiePath.c_str(), LightScene::Hash(key.data(), key.size()).c_str(), rgb) : 0;
		R_SpotSetCookie(&dl, handle, up);
		vec3_t axisPoint;
		VectorMA(dl.origin, 64, dl.spotDir, axisPoint);
		vec2_t uv;
		if (dl.cookieLayer < 0 || !R_SpotCookieUV(&dl, axisPoint, uv))
			return false;
	}
	return true;
}

void BuildLocalLights()
{
	ResetLocalLights();
	s_localScene = R_LightSceneSnapshot();
	if (!s_localScene) return;
	LoadLocalFogAccents();
	localVisibility.resize(s_localScene->sources.size(), "awaiting view");
	// Stable ID order is also the final tie breaker for both selectors.
	for (const auto &entry : s_localScene->byId)
	{
		const auto &s = s_localScene->sources[entry.second];
		const bool spot = s.kind == "spot";
		const int type = s.kind == "rect" ? 0 : s.kind == "tube" ? 1 : spot ? 3 : 2;
		auto &stats = localCounts[type];
		++stats.total;
		int flags = LS_LOCAL | AREALIGHT_SPECULAR_ONLY;
		if (r_lightSceneFog->integer && s.channels[LightScene::Fog] && LocalFogScale(s) > 0) flags |= LS_FOG;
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
			const auto l = LocalAreaSource(s, entry.second, flags);
			if (flags & LS_FOG) localFogShapes |= 1u << type;
			s_al.lights.push_back(l);
			continue;
		}

		LocalPoint p{};
		auto &dl = p.light;
		if (!LocalPointSource(s, entry.second, flags, dl))
		{
			++stats.unsupported;
			++localCookieFailures;
			directCookieMissing |= (flags & LS_DIRECT) != 0;
			continue;
		}
		vec3_t center;
		float radius;
		R_SpotBoundingSphere(&dl, center, &radius);
		p.bounds.center = R_LtcVector(center);
		p.bounds.reach = radius;
		if (flags & LS_FOG) localFogShapes |= 1u << type;
		localPoints.push_back(p);
	}
#ifdef REND2_SP
	LoadLocalSpotMasks();
#endif
	localVisible.resize(s_al.lights.size());
	std::copy(localCounts, localCounts + 4, localBase);
}

int LocalReceiverFlags(int flags)
{
	if (!R_LocalSceneSurfacesEnabled())
		flags = (flags & ~LS_DIRECT) | AREALIGHT_SPECULAR_ONLY | LS_FOG_ONLY | LS_NO_SPEC;
	return flags;
}

void SubmitLocalPoints(const Rend2Ltc::View *views, int count, int capacity)
{
#ifdef REND2_SP
	LoadLocalSpotMasks(); // allow enabling after the map was loaded
	localSpotMasks.submitted = 0;
#endif
	static std::vector<Rend2Ltc::Rank> ranked;
	ranked.clear();
	for (int i = 0; i < int(localPoints.size()); ++i)
	{
		const auto &p = localPoints[i];
		const auto &dl = p.light;
		auto &stats = localCounts[dl.spot ? 3 : 2];
		if ((dl.spot && !r_spotLights->integer) ||
			((LocalFrameFlags(dl.areaFlags) & LS_FOG_ONLY) && (!(dl.areaFlags & LS_FOG) || fogReason)) ||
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
#ifdef REND2_SP
		if (dl->spot && ApplyLocalSpotMask(size_t(-2 - dl->areaId), *dl)) ++localSpotMasks.submitted;
#endif
		dl->areaFlags = LocalReceiverFlags(LocalFrameFlags(dl->areaFlags));
		++localCounts[dl->spot ? 3 : 2].submitted;
	}
}
} // namespace

const LightScene::FixtureLibrary *R_LocalRainFixtureLibrary(const LightScene::View &scene)
{
	return scene && scene == s_localScene ? &localRainFixtures : nullptr;
}

const char *R_LocalSceneVisibilityStatus(const LightScene::View &scene, int sourceIndex)
{
	return scene && scene == s_localScene && sourceIndex >= 0 && size_t(sourceIndex) < localVisibility.size() ?
		localVisibility[sourceIndex] : "local LightScene unavailable";
}

const LightScene::FogAccentLibrary *R_LocalFogAccentLibrary(const LightScene::View &scene, const char **status)
{
	if (!scene || scene != s_localScene || localFogAccentStatus.empty())
	{
		*status = "awaiting local LightScene";
		return nullptr;
	}
	*status = localFogAccentStatus.c_str();
	return &localFogAccents;
}

const LightScene::Source *R_LocalFogSource(const LightScene::View &scene, const dlight_t &light)
{
	if (!scene || scene != s_localScene || !(light.areaFlags & LS_LOCAL))
		return nullptr;
	const int id = light.areaId;
	if (id >= 0 && size_t(id) < s_al.lights.size())
		return &scene->sources[s_al.lights[id].sceneSource];
	if (id <= -2 && size_t(-2 - id) < scene->sources.size())
		return &scene->sources[-2 - id];
	return nullptr;
}

void R_LocalShadowNote(int areaId, const char *state)
{
	if (s_localScene && areaId >= 0 && size_t(areaId) < s_al.lights.size())
		localVisibility[s_al.lights[areaId].sceneSource] = state;
}

uint64_t R_LocalShadowIdentity(int areaId)
{
	if (!s_localScene || areaId < 0 || size_t(areaId) >= s_al.lights.size()) return 0;
	const auto &scene = *s_localScene;
	const auto &source = scene.sources[s_al.lights[areaId].sceneSource];
	uint64_t hash = 14695981039346656037ULL;
	for (const auto *part : {&scene.world.bspSha256, &scene.sha256, &source.id})
		for (unsigned char c : *part) hash = (hash ^ c) * 1099511628211ULL;
	return hash;
}

unsigned R_LocalFogHistory(unsigned key, const trRefdef_t *scene)
{
	if (!s_localScene || !r_lightSceneFog->integer) return key;
	auto mix = [&](unsigned value) { key = (key ^ value) * 16777619u; };
	// Reload replaces the immutable source table, including its scales.
	mix(unsigned(s_localScene->generation));
	if (r_lightSceneFogScaleEnable->integer) mix(1);
	if (scene->localFogOwner) mix(0x464f4731u);
	mix(fogReason == nullptr);
	mix(r_volumetricAreaLights->integer);
	mix(R_CompareOff(RC_VOLUMETRICAREALIGHTS));
	mix(r_spotLights->integer);
	mix(r_spotLightCookies->integer);
#ifdef REND2_SP
	if (localSpotMasks.assigned) mix(SpotMasksRequested());
#endif
	mix(r_ltcStaticShadows->integer);
	mix(r_ltcShadowBaked->integer);
	mix(r_emitterShadows->integer);
	mix(r_ltcMaxLights->integer);
	mix(r_volumetricFogRectLOD->integer);
	mix(r_ltcIntensityScale->modificationCount);
	mix(r_volumetricFogDlightScale->modificationCount);
	mix(r_volumetricFogStaticScale->modificationCount);
	mix(R_CompareOff(RC_SPOTCOOKIES));
	mix(r_dlightMode->integer);
	mix(r_volumetricFogDlightShadows->integer);
	for (int i = 0; i < scene->num_dlights; ++i)
	{
		const auto &l = scene->dlights[i];
		if ((l.areaFlags & (LS_LOCAL | LS_FOG)) != (LS_LOCAL | LS_FOG)) continue;
		mix(l.areaId);
		mix(l.cookieLayer);
		mix(l.areaShadowSlot);
		mix(l.areaDynamicShadowSlot);
	}
	return key;
}

void R_LocalSceneReport()
{
#ifdef REND2_SP
	if (s_localScene) ReportLocalSpotMasks();
#endif
	ri.Printf(PRINT_ALL, "Local owner=%s world/object localDirect=%s indirect=legacy reason=%s LTC=%d spot=%d fog=%d cookiesFailed=%d selection=%.3f ms reused=%d\n",
		s_localScene ? "LightScene" : "legacy", directActive ? "unbaked" : "legacy",
		directReason ? directReason : "-", s_al.active, r_spotLights->integer,
		r_volumetricFog->integer, localCookieFailures, localMilliseconds, int(reusedLocalRanking));
	if (!s_localScene) {
		ri.Printf(PRINT_ALL, "LightScene fog/shadows: no active publication; legacy static scattering\n");
		return;
	}
	ri.Printf(PRINT_ALL, "LightScene fog local=%s directional=legacy shadows=%d full bake unchanged\n",
		fogReason ? fogReason : "scene", r_lightSceneShadows->integer);
	ri.Printf(PRINT_ALL, "Static fog owner=%s configuredGridScale=%g fogScaleEnable=%d\n",
		fogReason ? "legacy or disabled" : r_lightSceneFogOwner->integer ? "LightScene" : "LightScene (legacy guards)",
		r_volumetricFogStaticScale->value, r_lightSceneFogScaleEnable->integer);
	std::string blockers;
	LocalFogRestriction(&blockers);
	ri.Printf(PRINT_ALL, "Fog blockers=%s\n", blockers.empty() ? "none" : blockers.c_str());
	PrintFogEmitterConflicts();
	ri.Printf(PRINT_ALL, "Fog prerequisites: requested=%d mode=%d resources=%d draw=%d depth=%d dlightScale=%g dynamic=%d vertex=%d area=%d compareOff=%d\n",
		r_lightSceneFog->integer, r_volumetricFog->integer, int(R_VolumetricFroxelEnabled()), r_drawfog->integer,
		r_depthPrepass->integer, r_volumetricFogDlightScale->value, r_dynamiclight->integer, r_vertexLight->integer,
		s_al.active && r_volumetricAreaLights->integer && !R_CompareOff(RC_VOLUMETRICAREALIGHTS), R_CompareOff(RC_VOLUMETRICFOG));
	int allowed[4]{}, channelOff[4]{}, zero[4]{};
	for (const auto &s : s_localScene->sources)
	{
		const int shape = s.kind == "rect" ? 0 : s.kind == "tube" ? 1 : s.kind == "spot" ? 3 : 2;
		if (!s.channels[LightScene::Fog]) ++channelOff[shape];
		else if (LocalFogScale(s) == 0) ++zero[shape];
		else ++allowed[shape];
	}
	R_PrintLocalFogUpload();
	if (localMilliseconds > 0 && R_LightSceneDiagnosticsAllowed() && (r_lightSceneFog->integer || r_lightSceneShadows->integer))
		for (const auto &s : s_localScene->sources)
		{
			const char *shadow = !r_lightSceneShadows->integer ? "off" :
				!s.channels[LightScene::Shadows] ? "channel" : s.kind != "rect" ? "unsupported shape" :
				!s_al.active || !r_ltcStaticShadows->integer || !tr.ltcShadowArrayImage ? "LTC unavailable" :
				r_emitterShadows->integer && !R_CompareOff(RC_EMITTER_SHADOWS) ? "emitter policy" : localVisibility[&s - s_localScene->sources.data()];
			const char *fog = !s.channels[LightScene::Fog] ? "channel" : !LocalFogScale(s) ? "zero scale" : fogReason ? fogReason :
				(s.kind == "rect" || s.kind == "tube") && (!s_al.active || !r_volumetricAreaLights->integer ||
				R_CompareOff(RC_VOLUMETRICAREALIGHTS)) ? "area disabled" :
				s.kind == "spot" && !r_spotLights->integer ? "spot disabled" : "subject to view budget";
			ri.Printf(PRINT_ALL, "LightScene id=%s fog=%s shadow=%s\n", s.id.c_str(), fog, shadow);
		}
	if (!s_al.active) ri.Printf(PRINT_ALL, "Local rect/tube require r_forwardPlus, r_ltcAreaLights and LTC texture units\n");
	if (!r_spotLights->integer) ri.Printf(PRINT_ALL, "Local spot disabled by r_spotLights\n");
	if (!r_dynamiclight->integer || r_vertexLight->integer == 1)
		ri.Printf(PRINT_ALL, "Local submission requires r_dynamiclight and no forced vertex lighting\n");
	if (!r_specularMapping->integer)
		ri.Printf(PRINT_ALL, "Local surface highlights require r_specularMapping\n");
	ri.Printf(PRINT_ALL, "Local capabilities: local point shadows unavailable. SP rain uses eligible shadowed Forward+ rectangles. Fog requires r_volumetricFog 2, LTC fog requires r_volumetricAreaLights 1\n");
	if (localCookieFailures)
		ri.Printf(PRINT_ALL, "Local cookie unavailable: check r_lightSceneCookies, r_spotLightCookies, exact path, image decode and 16-layer limit\n");
	const char *types[] = {"rect", "tube", "point", "spot"};
	for (int i = 0; i < 4; ++i)
	{
		const auto &c = localCounts[i];
		ri.Printf(PRINT_ALL, "Fog authored %s allowed=%d channelOff=%d zeroScale=%d\n", types[i], allowed[i], channelOff[i], zero[i]);
		ri.Printf(PRINT_ALL, "Local %s total=%d eligible=%d submitted=%d culled=%d dropped=%d unsupported=%d\n",
			types[i], c.total, c.visible, c.submitted, c.total-c.visible-c.unsupported,
			c.visible-c.submitted, c.unsupported);
	}
}
