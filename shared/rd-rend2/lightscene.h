#pragma once

#include "tr_lightrecon_types.h"
#include <atomic>
#include <map>
#include <memory>
#include <string>
#include <vector>

namespace LightScene {
using Rend2LightRecon::Vec3;
constexpr int MaxBytes = 16 * 1024 * 1024;
constexpr int MaxSources = 16384;
constexpr size_t MaxVfsPath = 255; // FS_FOpenFileRead uses MAX_ZPATH including NUL.
int CountEntities(const char *text);
std::string BspHash(const void *bytes, long size);

struct World {
	std::string map, bspSha256;
	int entities = 0, surfaces = 0;
};

struct Origin {
	std::string kind, model, effect, shader;
	int entity = -1, fxEntity = -1, surface = -1;
	std::vector<int> surfaces;
};

enum Channel { Direct, Indirect, Objects, Specular, Fog, Shadows, ChannelCount };
enum class Falloff { LinearCosine, Smoothstep };
struct Source {
	std::string id, kind;
	Origin origin;
	bool channels[ChannelCount]{};
	Vec3 colorY1, center, direction, right, start, end, cookieUp;
	float rangeWorld = 0, radius = 0, size[2]{}, luminanceNits = 0, peakCandela = 0;
	float cosInner = 0, cosOuter = 0;
	Falloff falloff = Falloff::LinearCosine;
	std::string cookiePath, cookieMode;
};

struct Snapshot {
	World world;
	uint64_t generation = 0;
	std::string sha256, calibration, period, domeProfile, directionalKind;
	Vec3 domeColorY1, directionalColorY1, toEmitter;
	float worldUnitsPerMeter = 0, diffuseHorizontalLux = 0, directNormalLux = 0, diameterDegrees = 0;
	std::vector<Source> sources;
	std::map<std::string, size_t> byId;
	std::map<std::string, std::string> cookieHashes;
};

using View = std::shared_ptr<const Snapshot>;
using CookieHash = std::string (*)(const std::string &);
std::string Hash(const void *bytes, size_t size);
// Throws on invalid input. No publication or resource loading during parsing.
View Decode(const World &world, uint64_t generation, const char *data, size_t bytes, CookieHash cookie);

// Single front-end writer. A render worker holds its own reference for the
// entire frame, even if the next world is already loading.
class Publication {
	View active;
	uint64_t generation = 0;
public:
	View acquire() const { return std::atomic_load(&active); }
	void clear() { std::atomic_store(&active, View()); }
	View prepare(const World &world, const char *data, size_t bytes, CookieHash cookie) const
	{
		return Decode(world, generation + 1, data, bytes, cookie);
	}
	void commit(View next)
	{
		if (!next) return;
		generation = next->generation;
		std::atomic_store(&active, std::move(next));
	}
};
}

// Consumer API. Pin on the front end once per frame. Null unless mode 2.
LightScene::View R_LightSceneSnapshot();
