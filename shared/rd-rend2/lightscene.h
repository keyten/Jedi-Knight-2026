#pragma once

#include "tr_lightrecon_types.h"
#include <atomic>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <vector>

namespace LightScene {
using Rend2LightRecon::Vec3;
constexpr int MaxBytes = 16 * 1024 * 1024;
constexpr int MaxSources = 16384;
constexpr size_t MaxVfsPath = 255; // FS_FOpenFileRead uses MAX_ZPATH including NUL.
std::vector<char> ReadChecked(long size, long minimum, long limit,
	const std::function<int(char *, int)> &read);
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
	std::vector<int> fxBounceEntities;
	bool channels[ChannelCount]{};
	float fogScale = 1.f;
	bool fogProxy = false;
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
struct FixtureEntry {
	std::string id;
	float weight = 0, reach = 0;
	int source = -1;
	const char *rejection = nullptr;
};

struct FixtureLibrary {
	std::vector<FixtureEntry> entries;
	std::vector<int> bySource;
};

using FogAccentLibrary = FixtureLibrary;
constexpr int MaxFixtureLibraryBytes = 2 * 1024 * 1024;
FogAccentLibrary DecodeFogAccents(const Snapshot &, const char *, size_t);
FixtureLibrary DecodeRainFixtures(const Snapshot &, const char *, size_t);

// Optional dynamic modulation. Never add these to Snapshot::cookieHashes.
struct SpotMask {
	std::string path;
	Vec3 up;
	size_t source = 0;
};
struct SpotMaskLibrary {
	std::vector<SpotMask> entries;
	std::map<std::string, int> rejected;
	int bindings = 0;
};
SpotMaskLibrary DecodeSpotMasks(const Snapshot &, const char *, size_t);

using CookieHash = std::function<std::string(const std::string &)>;
std::string Hash(const void *bytes, size_t size);
// Throws on invalid input. No publication or resource loading during parsing.
View Decode(const World &world, uint64_t generation, const char *data, size_t bytes, CookieHash cookie);

// Kept local during world initialization. An aborted load destroys both
// the candidate and its diagnostics without exposing either to commands.
struct Attempt {
	World world;
	View view;
	std::string status, reason;
};

// Single front-end writer. A render worker holds its own reference for the
// entire frame, even if the next world is already loading.
class Publication {
	View active;
	uint64_t generation = 0;
	Attempt last;
	bool pending = false;
public:
	const Attempt &report() const { return last; }
	bool queueReload() {
		pending = !last.world.bspSha256.empty();
		return pending;
	}
	bool takeReload() {
		bool requested = pending;
		pending = false;
		return requested;
	}
	View acquire() const { return std::atomic_load(&active); }
	void clear()
	{
		pending = false;
		last = Attempt();
		std::atomic_store(&active, View());
	}
	void prepare(Attempt &attempt, const char *data, size_t bytes, CookieHash cookie) const;
	void commit(Attempt attempt)
	{
		// A failed reload replaces only the diagnostic report. clear() has
		// already detached the prior view if this is a new world.
		if (attempt.view)
		{
			generation = attempt.view->generation;
			std::atomic_store(&active, std::move(attempt.view));
		}
		last = std::move(attempt);
	}
};
}

// Consumer API. Pin on the front end once per frame. Null unless mode 2.
LightScene::View R_LightSceneSnapshot();
