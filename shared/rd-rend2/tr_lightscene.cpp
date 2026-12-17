#include "tr_local.h"
#include "tr_lightscene.h"
#include "../bsp_source.h"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <stdexcept>

namespace {
using namespace LightScene;
Publication publication;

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
	if (R_LightSceneSkyRequested()) R_LightSceneSkyInfo();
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

LightScene::View R_LightSceneSnapshot()
{
	return r_lightScene && r_lightScene->integer == 2 ? publication.acquire() : LightScene::View();
}

void R_LightSceneClear()
{
	SceneGrid::current = {};
	publication.clear();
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

void R_LightSceneInfo_f() { if (cheats()) report(); }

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

void R_LightSceneBeginFrame()
{
	if (!publication.takeReload() || !cheats()) return;
	R_IssuePendingRenderCommands();
	LightScene::Attempt candidate;
	candidate.world = publication.report().world;
	prepare(candidate);
	R_LightSceneFinish(std::move(candidate));
}
