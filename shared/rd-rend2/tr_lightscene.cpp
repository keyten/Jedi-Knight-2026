#include "tr_local.h"
#include "tr_pbr_contract.h"
#include "tr_lightscene.h"
#include "../bsp_source.h"
#include <algorithm>
#include <chrono>
#include <unordered_map>
#include <set>
#include <cmath>
#include <stdexcept>

namespace {
using namespace LightScene;
Publication publication;
const cvar_t *motionTrace;

struct BackgroundView {
	int frame = -1;
	bool calibrated = false;
	const char *reason = nullptr;
};
BackgroundView backgroundViews[2];

const char *backgroundOffReason(bool scene)
{
	if (!r_lightSceneBackground->integer) return "disabled";
	if (r_lightScene->integer != 2) return "requires r_lightScene 2";
	if (!scene) return "no active validated scene";
	if (!std::isfinite(r_lightSceneBackgroundEV->value)) return "non-finite EV";
	if (!r_lightSceneBackgroundEV->value) return "zero EV";
	if (!tr.world || !r_hdr->integer || !tr.renderFbo || !tr.renderImage ||
		tr.renderImage->internalFormat != GL_RGBA16F || !tr.linearLight || !r_pbrPhysical->integer)
		return "requires physical linear HDR";
	// The atmosphere composites the main view, including any sky portal
	// contribution. Keep the stock input intact in both views when requested.
	if (r_atmosphere->integer) return "procedural atmosphere requested";
	if (r_fastsky->integer) return "fast sky enabled";
	if (R_SurfaceMaterialDebugActive()) return "material debug view";
	return nullptr;
}

void reportBackground(bool scene)
{
	if (const char *reason = backgroundOffReason(scene))
	{
		ri.Printf(PRINT_ALL, "LightScene background=unchanged reason=%s\n", reason);
		return;
	}
	const float ev = Com_Clamp(-16.0f, 8.0f, r_lightSceneBackgroundEV->value);
	ri.Printf(PRINT_ALL, "LightScene background EV=%g gain=%g\n", ev, std::exp2(ev));
	for (int i = 0; i < 2; ++i)
	{
		const auto &view = backgroundViews[i];
		const bool recent = view.frame >= 0 && view.frame >= tr.frameCount - 1;
		const char *status = "unchanged";
		if (recent && view.calibrated)
			status = view.reason ? "partial" : "scaled";
		ri.Printf(PRINT_ALL, "LightScene background view=%s background=%s reason=%s\n",
			i ? "skyportal" : "main", status,
			recent ? (view.reason ? view.reason : "-") :
				(!i && tr.world->skyboxportal ? "sky portal owns the background" : "no stock sky submitted"));
	}
}

struct File {
	fileHandle_t handle = 0;
	~File() { if (handle) ri.FS_FCloseFile(handle); }
};

std::vector<char> readFile(const std::string &path, int limit, bool optional = false, long minimum = 1)
{
	if (path.size() > MaxVfsPath) throw std::runtime_error("VFS path too long");
	File file;
	long size = ri.FS_FOpenFileRead(path.c_str(), &file.handle, qtrue);
	if (!file.handle && optional && size < 0) return {};
	return ReadChecked(file.handle ? size : -1, minimum, limit, [&](char *data, int bytes) {
		return ri.FS_Read(data, bytes, file.handle);
	});
}

void prepare(Attempt &attempt)
{
	try
	{
		auto data = readFile("maps/" + attempt.world.map + ".lightscene.json", MaxBytes, true);
		if (data.empty())
		{
			attempt.status = "missing";
			attempt.reason = "no scene file";
			return;
		}
		int budget = 64 * 1024 * 1024;
		publication.prepare(attempt, data.data(), data.size(), [&](const std::string &path) {
			try
			{
				auto bytes = readFile(path, budget);
				budget -= int(bytes.size());
				return LightScene::Hash(bytes.data(), bytes.size());
			}
			catch (const std::exception &e)
			{
				attempt.status = "unavailable";
				throw std::runtime_error("cookie " + path + " " + e.what());
			}
		});
	}
	catch (const std::exception &e)
	{
		attempt.status = "error";
		attempt.reason = e.what();
	}
}

bool cheats()
{
#ifdef REND2_SP
	if (ri.Cvar_VariableIntegerValue("helpUsObi")) return true;
#else
	if (ri.Cvar_VariableIntegerValue("sv_cheats")) return true;
#endif
	ri.Printf(PRINT_ALL, "LightScene diagnostics are cheat protected\n");
	return false;
}

} // namespace

#include "tr_lightscene_grid.inc"

namespace {
void report()
{
	const auto &last = publication.report();
	const auto &status = last.status;
	const auto &reason = last.reason;
	auto view = publication.acquire();
	ri.Printf(PRINT_ALL, "LightScene mode=%d map=%s status=%s reason=%s active=%s ownership=%s\n",
		r_lightScene->integer, last.world.map.c_str(), status.empty() ? "inactive" : status.c_str(),
		reason.empty() ? "-" : reason.c_str(), view ? "yes" : "no",
		R_SceneGridRequested() ? "see object grid plan" : R_LocalSceneRequested() ? "see local and sky plans" : R_LightSceneSkyRequested() ? "see sky plan" : "legacy (no adapters)");
	if (r_lightScene->integer == 2 && r_lightSceneGrid->integer) SceneGrid::report();
	if (R_LocalSceneRequested()) R_LocalSceneReport();
	else if (r_lightScene->integer == 2 && (r_lightSceneFog->integer || r_lightSceneShadows->integer))
		ri.Printf(PRINT_ALL, "LightScene fog/shadows require r_lightSceneLocal 1\n");
	if (R_LightSceneSkyRequested()) R_LightSceneSkyInfo();
	reportBackground(bool(view));
	if (!view) return;
	if (R_LightSceneSkyRequested())
		ri.Printf(PRINT_ALL, "LightScene raw lux horizontal=%g diskHorizontal=%g diameterDeg=%g toEmitter=(%g %g %g) scenePerNit=%g\n",
			view->diffuseHorizontalLux + view->directNormalLux * view->toEmitter.z,
			view->directNormalLux * view->toEmitter.z, view->diameterDegrees,
			view->toEmitter.x, view->toEmitter.y, view->toEmitter.z, r_pbrPhysicalToScene->value);
	int rect=0, tube=0, spot=0, point=0, counts[ChannelCount]{};
	for (const auto &s : view->sources)
	{
		rect += s.kind=="rect"; tube += s.kind=="tube";
		spot += s.kind=="spot"; point += s.kind=="point";
		for (int i=0; i<ChannelCount; ++i) counts[i] += s.channels[i];
	}
	ri.Printf(PRINT_ALL, "generation=%llu bsp=%s scene=%s calibration=%s period=%s profile=%s DHI=%g disk=%s DNI=%g\n",
		(unsigned long long)view->generation, view->world.bspSha256.c_str(), view->sha256.c_str(),
		view->calibration.c_str(), view->period.c_str(), view->domeProfile.c_str(), view->diffuseHorizontalLux,
		view->directionalKind.c_str(), view->directNormalLux);
	ri.Printf(PRINT_ALL, "sources=%d rect=%d tube=%d spot=%d point=%d direct=%d indirect=%d objects=%d specular=%d fog=%d shadows=%d\n",
		int(view->sources.size()), rect,tube,spot,point,counts[Direct],counts[Indirect],counts[Objects],
		counts[Specular],counts[Fog],counts[Shadows]);
}
} // namespace

#ifdef REND2_SP
LightScene::SpotMaskLibrary R_ReadSpotMasks(const LightScene::Snapshot &scene, std::string &status)
{
	try
	{
		const auto bytes = readFile("lighting/spot-masks/" + scene.world.map + ".json",
			LightScene::MaxFixtureLibraryBytes, true);
		if (!bytes.empty())
		{
			auto library = LightScene::DecodeSpotMasks(scene, bytes.data(), bytes.size());
			status = "loaded";
			return library;
		}
		status = "missing";
	}
	catch (const std::exception &e)
	{
		status = e.what();
	}
	return {};
}
#endif

static LightScene::FixtureLibrary ReadFixtureLibrary(const LightScene::Snapshot &scene,
	std::string &status, bool rain)
{
	const char *label = rain ? "Rain fixture" : "Fog accent";
	const std::string path = (rain ? "lighting/rain/" : "lighting/accents/") + scene.world.map + ".json";
	try
	{
		const auto bytes = readFile(path, LightScene::MaxFixtureLibraryBytes, true);
		if (!bytes.empty())
		{
			auto library = rain ? LightScene::DecodeRainFixtures(scene, bytes.data(), bytes.size()) :
				LightScene::DecodeFogAccents(scene, bytes.data(), bytes.size());
			status = library.entries.empty() ? "empty" : "loaded";
			ri.Printf(PRINT_ALL, "%s library %s: %s (%d entries)\n",
				label, path.c_str(), status.c_str(), int(library.entries.size()));
			return library;
		}
		status = "file missing";
	}
	catch (const std::exception &e)
	{
		status = e.what();
	}
	ri.Printf(PRINT_ALL, "%s library %s: %s\n", label, path.c_str(), status.c_str());
	return {};
}

LightScene::FogAccentLibrary R_ReadFogAccentLibrary(const LightScene::Snapshot &scene, std::string &status)
{
	return ReadFixtureLibrary(scene, status, false);
}

LightScene::FixtureLibrary R_ReadRainFixtureLibrary(const LightScene::Snapshot &scene, std::string &status)
{
	return ReadFixtureLibrary(scene, status, true);
}

LightScene::View R_LightSceneSnapshot()
{
	return r_lightScene && r_lightScene->integer == 2 ? publication.acquire() : LightScene::View();
}

// r_lightSceneWorldSun: the direction of the authored sun disk for the realtime
// sun of the scene. Maps without a sun in their sky shader otherwise cast the
// cascades along the default direction, and the object SH, whose sun is only
// shadowed by cascades along its own disk, stays unshadowed.
bool R_LightSceneWorldSun(vec3_t direction)
{
	if (!r_lightSceneWorldSun->integer || r_forceSun->integer != 1)
		return false;
	const auto view = R_LightSceneSnapshot();
	if (!view || view->directionalKind != "sun" || view->directNormalLux <= 0.0f)
		return false;
	VectorSet(direction, view->toEmitter.x, view->toEmitter.y, view->toEmitter.z);
	return VectorNormalize(direction) > 0.0f;
}

float R_LightSceneBackgroundGain()
{
	if (!r_lightSceneBackground->integer || r_lightScene->integer != 2 ||
		backgroundOffReason(bool(publication.acquire())))
		return 1.0f;
	return std::exp2(Com_Clamp(-16.0f, 8.0f, r_lightSceneBackgroundEV->value));
}

void RB_LightSceneBackgroundNote(bool skyPortal, const char *reason)
{
	auto &view = backgroundViews[skyPortal ? 1 : 0];
	if (view.frame != tr.frameCount)
		view = {tr.frameCount, false, nullptr};
	if (reason)
		view.reason = reason;
	else
		view.calibrated = true;
}

void R_LightSceneClear()
{
	R_ClearFogL2(false);
	SceneGrid::current = {};
	SceneGrid::captured = 0;
	publication.clear();
	for (auto &view : backgroundViews)
		view = {};
}

std::vector<char> R_LightSceneReadBsp(const char *name)
{
	try { return readFile(name, BspSource::MaxBytes, false, sizeof(dheader_t)); }
	catch (const std::exception &e)
	{
		ri.Error(ERR_DROP, "BSP %s: %s", name, e.what());
		return {};
	}
}

void R_LightSceneCapture(LightScene::Attempt &candidate, const void *data, long bytes)
{
	try { candidate.world.bspSha256 = LightScene::BspHash(data, bytes); }
	catch (const std::exception &e) { candidate.status = "error"; candidate.reason = e.what(); }
}

void R_LightScenePrepare(LightScene::Attempt &candidate, const world_t *w)
{
	auto &world = candidate.world;
	world.map = w->baseName;
	if (world.bspSha256.empty()) return;
	try
	{
		if (world.map.empty() || world.map.find("..") != std::string::npos ||
			world.map.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789_.-") != std::string::npos ||
			"maps/" + world.map + ".bsp" != w->name)
			throw std::runtime_error("noncanonical map path");
		world.surfaces = w->numsurfaces;
		world.entities = LightScene::CountEntities(w->entityString);
	}
	catch (const std::exception &e)
	{
		world.bspSha256.clear();
		candidate.status = "error";
		candidate.reason = e.what();
		return;
	}
	prepare(candidate);
}

void R_LightSceneFinish(LightScene::Attempt candidate)
{
	const bool refresh = R_LocalSceneRequested() && (candidate.view || !publication.acquire());
	const bool refreshGrid = R_SceneGridRequested() && (candidate.view || !publication.acquire());
	publication.commit(std::move(candidate));
	if (refresh) R_LoadAreaLights(publication.report().world.map.c_str());
	if (R_LightSceneSkyRequested()) R_LightSceneSkyPublish(publication.acquire());
	if (refreshGrid) SceneGrid::publish(publication.acquire());
	report();
}

bool R_LightSceneDiagnosticsAllowed() { return cheats(); }

void R_LightSceneInfo_f()
{
	if (!cheats()) return;
	report();
	SceneGrid::probe();
}

void R_LightSceneList_f()
{
	if (!cheats()) return;
	auto view = publication.acquire();
	if (!view) { report(); return; }
	for (const auto &entry : view->byId)
	{
		const auto &s = view->sources[entry.second];
		ri.Printf(PRINT_ALL, "%s/%s %s range=%g\n", view->world.map.c_str(), s.id.c_str(), s.kind.c_str(), s.rangeWorld);
	}
}

void R_LightSceneReload_f()
{
	if (!cheats()) return;
	if (!tr.world || !publication.queueReload()) report();
}

bool R_LightSceneMotionTraceEnabled()
{
	return motionTrace && motionTrace->integer;
}

void R_LightSceneBeginFrame()
{
	if (!motionTrace)
		motionTrace = R_CvarInt("r_lightSceneMotionTrace", "0", CVAR_CHEAT, 0, 1,
			"Log Forward+ lights and volumetric history for LightScene motion analysis");
	if (!publication.takeReload() || !cheats()) return;
	R_IssuePendingRenderCommands();
	LightScene::Attempt candidate;
	candidate.world = publication.report().world;
	prepare(candidate);
	R_LightSceneFinish(std::move(candidate));
}
