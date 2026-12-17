#include "tr_local.h"
#include "tr_lightscene.h"
#include <stdexcept>

namespace {
using namespace LightScene;
World world;
Publication publication;
bool pending;
std::string status, reason;
int cookieBudget;

struct File {
	fileHandle_t handle = 0;
	~File() { if (handle) ri.FS_FCloseFile(handle); }
};

std::vector<char> readFile(const std::string &path, int limit, bool optional = false)
{
	if (path.size() > MaxVfsPath) throw std::runtime_error("VFS path too long");
	File file;
	long size = ri.FS_FOpenFileRead(path.c_str(), &file.handle, qtrue);
	if (!file.handle && optional && size < 0) return {};
	if (!file.handle || size <= 0 || size > limit) throw std::runtime_error("VFS open/length error");
	std::vector<char> data(size);
	if (ri.FS_Read(data.data(), int(size), file.handle) != size) throw std::runtime_error("short VFS read");
	return data;
}

std::string cookieHash(const std::string &path)
{
	status = "unavailable";
	reason = path;
	auto bytes = readFile(path, cookieBudget);
	cookieBudget -= int(bytes.size());
	return LightScene::Hash(bytes.data(), bytes.size());
}

View prepare(const World &candidate)
{
	if (candidate.bspSha256.empty()) return {};
	status = "error";
	reason.clear();
	try
	{
		auto data = readFile("maps/" + candidate.map + ".lightscene.json", MaxBytes, true);
		if (data.empty())
		{
			status = "missing";
			reason = "no scene file";
			return {};
		}
		cookieBudget = 64 * 1024 * 1024;
		auto next = publication.prepare(candidate, data.data(), data.size(), cookieHash);
		// All future dependent lists, histories, shadows and bakes must
		// match this generation. No legacy cache consumes this input.
		status = next->sources.empty() ? "empty" : "ready";
		reason.clear();
		return next;
	}
	catch (const std::exception &e)
	{
		reason = reason.empty() ? e.what() : "cookie " + reason + " " + e.what();
		return {};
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

void report()
{
	auto view = publication.acquire();
	ri.Printf(PRINT_ALL, "LightScene mode=%d map=%s status=%s reason=%s active=%s ownership=legacy (no adapters)\n",
		r_lightScene->integer, world.map.c_str(), status.empty() ? "inactive" : status.c_str(),
		reason.empty() ? "-" : reason.c_str(), view ? "yes" : "no");
	if (!view) return;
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
	pending = false;
	world = LightScene::World();
	status.clear();
	reason.clear();
	publication.clear();
}

void R_LightSceneCapture(LightScene::World &candidate, const void *data, long bytes)
{
	try { candidate.bspSha256 = LightScene::BspHash(data, bytes); }
	catch (const std::exception &e) { status = "error"; reason = e.what(); }
}

LightScene::View R_LightScenePrepare(LightScene::World &candidate, const world_t *w)
{
	candidate.map = w->baseName;
	if (candidate.bspSha256.empty()) return {};
	try
	{
		if (candidate.map.empty() || candidate.map.find("..") != std::string::npos ||
			candidate.map.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789_.-") != std::string::npos ||
			"maps/" + candidate.map + ".bsp" != w->name)
			throw std::runtime_error("noncanonical map path");
		candidate.surfaces = w->numsurfaces;
		candidate.entities = LightScene::CountEntities(w->entityString);
	}
	catch (const std::exception &e)
	{
		candidate.bspSha256.clear();
		status = "error";
		reason = e.what();
		return {};
	}
	return prepare(candidate);
}

void R_LightSceneFinish(LightScene::World candidate, LightScene::View prepared)
{
	world = std::move(candidate);
	publication.commit(std::move(prepared));
	report();
}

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
	if (!tr.world || world.map.empty() || world.bspSha256.empty()) { report(); return; }
	pending = true;
}

void R_LightSceneBeginFrame()
{
	if (!pending) return;
	pending = false;
	if (!cheats()) return;
	R_IssuePendingRenderCommands();
	publication.commit(prepare(world));
	report();
}
