#include "lightscene.h"
#include "../bsp_source.h"
#include "lightrecon/disk.h"
#include <cmath>
#include <cstdlib>
#include <limits>
#include <cstring>
#include <yyjson.h>
#include <algorithm>
#include <set>
#include <stdexcept>

namespace LightScene {
std::string Hash(const void *data, size_t size)
{
	using namespace Rend2LightRecon::Disk;
	return Hex(Rend2LightRecon::Disk::Hash(data, size));
}

namespace {
using std::string;
void require(bool ok, const char *why)
{
	if (!ok) throw std::runtime_error(why);
}

bool simple(char c)
{
	return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_';
}

void identifier(const string &s)
{
	require(!s.empty() && s.size() <= 63 && simple(s.front()), "invalid id/map");
	for (char c : s) require(simple(c) || c == '.' || c == '-', "invalid id/map");
}

void path(const string &s, bool cookie)
{
	require(!s.empty() && s.front() != '/' && s.back() != '/' &&
		s.find("//") == string::npos && s.find("..") == string::npos &&
		s.front() != '.' && s.find("/.") == string::npos, "unsafe path");
	size_t n = s.size();
	size_t chars = 0;
	for (unsigned char c : s)
	{
		require(c >= 32 && c != 127 && c != ':' && c != '\\', "invalid path character");
		if ((c & 0xc0) != 0x80) ++chars;
	}
	require(chars <= 255, "path too long");
	if (!cookie) return;
	{
		require(n > 4 && s.find('/') != string::npos && s[n-5] != '/', "cookie path");
		n -= 4;
		const string ext = s.substr(n);
		require(ext == ".png" || ext == ".jpg" || ext == ".tga", "cookie extension");
	}
	for (size_t i = 0; i < n; ++i)
	{
		char c = s[i];
		require(simple(c) || (c >= 'A' && c <= 'Z') || c == '/' || c == '-', "invalid path character");
	}
}

// yyjson validates the complete UTF-8 document before schema validation.
// Keep key lengths explicit so escaped NULs cannot alias existing fields.
string str(yyjson_val *v)
{
	require(yyjson_is_str(v) && yyjson_get_len(v) <= 4*255, "expected bounded string");
	string s(yyjson_get_str(v), yyjson_get_len(v));
	require(s.find('\0') == string::npos, "NUL in string");
	return s;
}

string choice(yyjson_val *v, std::initializer_list<const char *> options)
{
	string s = str(v);
	for (auto value : options) if (s == value) return s;
	throw std::runtime_error("unknown enum or format");
}

double number(yyjson_val *v)
{
	// Keep the token length limit and distinguish a real zero from underflow.
	const char *token = yyjson_get_raw(v);
	require(token && yyjson_get_len(v) <= 64, "expected bounded number");
	yyjson_val parsed;
	require(yyjson_read_number(token, &parsed, 0, nullptr, nullptr) == token + yyjson_get_len(v),
		"invalid number");
	double n = yyjson_get_num(&parsed);
	require(std::isfinite(n) && std::abs(n) <= std::numeric_limits<float>::max(), "numeric overflow");
	if (n == 0)
		require(strcspn(token, "123456789") >= strcspn(token, "Ee"), "numeric underflow");
	require(n == 0 || float(n) != 0, "float underflow");
	return n;
}

// yyjson has already validated the decimal syntax. Check integrality
// before relying on the rounded double: 1.0000000000000001 rounds to 1.
// An exponent can shift the decimal point past trailing zeros (10e-1).
double integer(yyjson_val *value)
{
	double result = number(value);
	if (result == 0) return 0; // number() rejects underflow to zero
	const char *token = yyjson_get_raw(value);
	const char *end = token + strcspn(token, "Ee");
	const long exponent = *end ? std::strtol(end + 1, nullptr, 10) : 0;
	const char *dot = std::strchr(token, '.');
	const long fractional = dot ? long(end - dot - 1) : 0;
	long zeros = 0;
	for (const char *p = end; p != token; )
	{
		char c = *--p;
		if (c == '.') continue;
		if (c != '0') break;
		++zeros;
	}
	require(exponent >= fractional - zeros, "expected exact integer");
	return result;
}

float positive(yyjson_val *v)
{
	float f = float(number(v));
	require(f > 0, "expected positive float");
	return f;
}

struct Vector {
	double x, y, z;
	operator Vec3() const { return Vec3(float(x), float(y), float(z)); }
	Vector rounded() const { return {float(x), float(y), float(z)}; }
	double dot(Vector b) const { return x*b.x + y*b.y + z*b.z; }
};

Vector vec(yyjson_val *v)
{
	require(yyjson_arr_size(v) == 3, "expected three components");
	return {number(yyjson_arr_get(v,0)), number(yyjson_arr_get(v,1)), number(yyjson_arr_get(v,2))};
}

Vec3 color(yyjson_val *value)
{
	Vector raw = vec(value);
	for (auto v : {raw, raw.rounded()})
		require(v.x >= 0 && v.y >= 0 && v.z >= 0 &&
			std::abs(.2126*v.x + .7152*v.y + .0722*v.z - 1) < .0001, "invalid colorY1");
	return raw;
}

Vector unit(yyjson_val *value)
{
	Vector raw = vec(value);
	for (auto v : {raw, raw.rounded()})
		require(std::abs(std::sqrt(v.dot(v))-1) < .0001, "non-unit vector");
	return raw;
}

void orthogonal(Vector a, Vector b)
{
	require(std::abs(a.dot(b)) <= .0001 && std::abs(a.rounded().dot(b.rounded())) <= .0001,
		"non-orthogonal axes");
}

void tubeLength(Vector start, Vector end)
{
	Vector d{start.x-end.x, start.y-end.y, start.z-end.z};
	require(std::sqrt(d.dot(d)) > .001, "short tube");
}

using Keys = std::set<string>;
// Ignore extension fields at each level, but still reject duplicate keys.
template<class F> void object(yyjson_val *value, std::initializer_list<const char *> required, F read)
{
	require(yyjson_is_obj(value), "expected object");
	Keys keys;
	size_t i, count;
	yyjson_val *key, *field;
	yyjson_obj_foreach(value, i, count, key, field)
	{
		string name = str(key);
		require(keys.insert(name).second, "duplicate key");
		read(name, field);
	}
	for (auto k : required) require(keys.count(k) != 0, "missing field");
}

template<class F> void array(yyjson_val *value, F read)
{
	require(yyjson_is_arr(value), "expected array");
	size_t i, count;
	yyjson_val *item;
	yyjson_arr_foreach(value, i, count, item) read(item);
}

struct Validator {
	Snapshot &scene;
	int remainingIndices = 1024 * 1024;
	explicit Validator(Snapshot &s) : scene(s) {}

	int index(yyjson_val *value, int count)
	{
		double v = integer(value);
		require(v >= 0 && v < count && --remainingIndices >= 0, "invalid BSP index or index budget");
		return int(v);
	}


	void origin(yyjson_val *v, Origin &o)
	{
		object(v, {"kind"}, [&](const string &k, yyjson_val *v) {
			if (k == "kind") o.kind = choice(v, {"manual","shader","model"});
			else if (k == "entity") o.entity = index(v, scene.world.entities);
			else if (k == "fxEntity") o.fxEntity = index(v, scene.world.entities);
			else if (k == "surface") o.surface = index(v, scene.world.surfaces);
			else if (k == "surfaces")
			{
				std::set<int> seen;
				array(v, [&](yyjson_val *v) {
					int i = index(v, scene.world.surfaces);
					require(seen.insert(i).second, "duplicate surface");
					o.surfaces.push_back(i);
				});
				require(!seen.empty(), "empty surfaces");
			}
			else if (k == "shader" || k == "model" || k == "effect")
			{
				string &name = k == "shader" ? o.shader : k == "model" ? o.model : o.effect;
				name = str(v);
				path(name, false);
			}
		});
	}

	void emitter(yyjson_val *v, Source &s)
	{
		Vector start{}, end{}, direction{}, right{}, up{};
		// Only recognized fields participate in the per-shape checks below.
		Keys keys;
		object(v, {"kind"}, [&](const string &k, yyjson_val *v) {
			if (k == "kind") s.kind = choice(v, {"rect","tube","point","spot"});
			else if (k == "center") s.center = vec(v);
			else if (k == "start") s.start = start = vec(v);
			else if (k == "end") s.end = end = vec(v);
			else if (k == "direction") s.direction = direction = unit(v);
			else if (k == "right") s.right = right = unit(v);
			else if (k == "size")
			{
				require(yyjson_arr_size(v) == 2, "expected two sizes");
				s.size[0] = positive(yyjson_arr_get(v,0));
				s.size[1] = positive(yyjson_arr_get(v,1));
			}
			else if (k == "radius") s.radius = positive(v);
			else if (k == "luminanceNits") s.luminanceNits = positive(v);
			else if (k == "peakCandela") s.peakCandela = positive(v);
			else if (k == "cosInner" || k == "cosOuter")
			{
				double cosine = number(v);
				require(cosine > 0 && cosine <= 1, "invalid cosine");
				(k == "cosInner" ? s.cosInner : s.cosOuter) = float(cosine);
			}
			else if (k == "falloff") s.falloff = choice(v, {"linearCosine","smoothstep"}) == "linearCosine" ?
				Falloff::LinearCosine : Falloff::Smoothstep;
			else if (k == "cookie")
			{
				object(v, {"up","path","mode"}, [&](const string &field, yyjson_val *v) {
					if (field == "up") s.cookieUp = up = unit(v);
					else if (field == "path") { s.cookiePath = str(v); path(s.cookiePath, true); }
					else if (field == "mode") s.cookieMode = choice(v, {"mask","rgb"});
				});
			}
			else return;
			keys.insert(k);
		});
		if (s.kind == "rect")
		{
			require(keys == Keys{"kind","center","direction","right","size","luminanceNits"}, "rect fields");
			orthogonal(direction, right);
		}
		else if (s.kind == "tube")
		{
			require(keys == Keys{"kind","start","end","radius","luminanceNits"}, "tube fields");
			tubeLength(start, end);
			tubeLength(start.rounded(), end.rounded());
		}
		else if (s.kind == "point")
			require(keys == Keys{"kind","center","radius","peakCandela"}, "point fields");
		else
		{
			if (keys.erase("cookie"))
			{
				orthogonal(direction, up);
				scene.cookieHashes.emplace(s.cookiePath, "");
				require(scene.cookieHashes.size() <= 256, "cookie budget");
			}
			require(keys == Keys{"kind","center","radius","peakCandela","direction","cosInner","cosOuter","falloff"}, "spot fields");
			require(s.cosInner > s.cosOuter && s.cosOuter > 0, "invalid cone");
		}
	}

	void source(yyjson_val *v)
	{
		require(scene.sources.size() < MaxSources, "source limit");
		scene.sources.emplace_back();
		Source &s = scene.sources.back();
		object(v, {"id","origin","channels","colorY1","rangeWorld","emitter"}, [&](const string &k, yyjson_val *v) {
			if (k == "id")
			{
				s.id = str(v);
				identifier(s.id);
				require(scene.byId.emplace(s.id, scene.sources.size()-1).second, "duplicate ID");
			}
			else if (k == "efxBounce")
			{
				// Optional provenance for avoiding a second reflection. The
				// effect path here can predate the active ENT/VFS replacement.
				auto entities = yyjson_obj_get(v, "entities");
				if (yyjson_is_arr(entities) && yyjson_arr_size(entities) <= size_t(scene.world.entities))
					array(entities, [&](yyjson_val *entry) {
						// Decode uses YYJSON_READ_NUMBER_AS_RAW so normal
						// yyjson integer accessors cannot read the index.
						if (!yyjson_is_raw(entry) || remainingIndices <= 0) return;
						try
						{
							const double n = integer(entry);
							if (n >= 0 && n < scene.world.entities)
							{
								s.fxBounceEntities.push_back(int(n));
								--remainingIndices;
							}
						}
						catch (const std::runtime_error &) {} // Optional metadata on older scenes.
					});
			}
			else if (k == "bounceProxy" || k == "transmissionProxy" || k == "environmentFill")
				s.fogProxy |= yyjson_is_true(v);
			else if (k == "origin") origin(v, s.origin);
			else if (k == "emitter") emitter(v, s);
			else if (k == "colorY1") s.colorY1 = color(v);
			else if (k == "rangeWorld")
			{
				double r = number(v);
				require(r >= 16 && r <= 8192, "invalid range");
				s.rangeWorld = float(r);
			}
			else if (k == "fogScale")
			{
				double scale = number(v);
				require(scale >= 0 && scale <= 1, "invalid fogScale");
				// Decimals on either side of one can round to it. Values
				// rounded up start with a significant 9, even with exponents.
				if (scale == 1)
				{
					const char *token = yyjson_get_raw(v);
					if (token[strspn(token, "0.")] != '9') integer(v);
				}
				s.fogScale = float(scale);
			}
			else if (k == "channels")
			{
				object(v, {"direct","indirect","objects","specular","fog","shadows"}, [&](const string &field, yyjson_val *v) {
					const char *names[] = {"direct","indirect","objects","specular","fog","shadows"};
					for (int i=0; i<ChannelCount; ++i)
						if (field == names[i])
						{
							require(yyjson_is_bool(v), "expected boolean");
							s.channels[i] = yyjson_get_bool(v);
							return;
						}
				});
			}
		});
	}

	void environment(yyjson_val *v)
	{
		object(v, {"period","dome","directional"}, [&](const string &k, yyjson_val *v) {
			if (k == "period") scene.period = choice(v, {"day","twilight","night","space","interior"});
			else if (k == "dome")
			{
				if (yyjson_is_null(v)) return;
				object(v, {"profile","diffuseHorizontalLux","colorY1"}, [&](const string &field, yyjson_val *v) {
					if (field == "profile") scene.domeProfile = choice(v, {"sunny","overcast"});
					else if (field == "diffuseHorizontalLux") scene.diffuseHorizontalLux = positive(v);
					else if (field == "colorY1") scene.domeColorY1 = color(v);
				});
			}
			else if (k == "directional")
			{
				if (yyjson_is_null(v)) return;
				object(v, {"kind","toEmitter","diameterDegrees","directNormalLux","colorY1"}, [&](const string &field, yyjson_val *v) {
					if (field == "kind") scene.directionalKind = choice(v, {"sun","moon"});
					else if (field == "toEmitter") scene.toEmitter = unit(v);
					else if (field == "directNormalLux") scene.directNormalLux = positive(v);
					else if (field == "diameterDegrees") scene.diameterDegrees = positive(v);
					else if (field == "colorY1") scene.directionalColorY1 = color(v);
				});
				require(scene.toEmitter.z > 0 && scene.diameterDegrees < 180, "invalid disk");
			}
		});
		require((scene.period == "interior") == (scene.domeProfile.empty() && scene.directionalKind.empty()), "interior/sky mismatch");
	}

	void parse(yyjson_val *v)
	{
		object(v, {"format","version","map","bspSha256","space","worldUnitsPerMeter","colorSpace",
			"calibration","environment","sources"}, [&](const string &k, yyjson_val *v) {
			if (k == "format") choice(v, {"openjk.lightscene"});
			else if (k == "version") require(integer(v) == 1, "unsupported version");
			else if (k == "map") { identifier(scene.world.map); require(scene.world.map.find("..") == string::npos && str(v) == scene.world.map, "map mismatch"); }
			else if (k == "bspSha256")
			{
				string h = str(v);
				require(h.size() == 64 && h.find_first_not_of("0123456789abcdef") == string::npos &&
					h == scene.world.bspSha256, "BSP hash mismatch");
			}
			else if (k == "space") choice(v, {"JA_world"});
			else if (k == "colorSpace") choice(v, {"linearRec709"});
			else if (k == "calibration") scene.calibration = choice(v, {"previewEquivalent","physicalAuthored"});
			else if (k == "worldUnitsPerMeter") scene.worldUnitsPerMeter = positive(v);
			else if (k == "environment") environment(v);
			else if (k == "sources") array(v, [&](yyjson_val *v) { source(v); });
		});
	}
};
} // namespace

std::vector<char> ReadChecked(long size, long minimum, long limit,
	const std::function<int(char *, int)> &read)
{
	require(size > 0 && size >= minimum && size <= limit && size <= std::numeric_limits<int>::max(),
		"VFS open/length error");
	std::vector<char> bytes(size);
	require(read(bytes.data(), int(size)) == size, "short VFS read");
	return bytes;
}

std::string BspHash(const void *bytes, long size)
{
	require(bytes && BspSource::validLength(size, 1), "unknown or excessive BSP length");
	return Hash(bytes, size);
}

// BSP entity lumps contain flat blocks of quoted key/value pairs. Count
// only structural braces. COM_Parse loses the distinction between { and "{".
int CountEntities(const char *p)
{
	require(p != nullptr, "missing BSP entities");
	auto skip = [&]() {
		for (;;)
		{
			while (*p && static_cast<unsigned char>(*p) <= 32) ++p;
			if (p[0] == '/' && p[1] == '/')
				p += strcspn(p, "\n");
			else if (p[0] == '/' && p[1] == '*')
			{
				const char *end = strstr(p+2, "*/");
				require(end != nullptr, "unterminated BSP comment");
				p = end+2;
			}
			else return;
		}
	};
	int count = 0;
	skip();
	while (*p)
	{
		require(*p == '{', "expected BSP entity");
		++p;
		skip();
		while (*p != '}')
		{
			for (int i = 0; i < 2; ++i)
			{
				require(*p == '"', "expected quoted BSP key/value");
				const char *end = strchr(p+1, '"');
				require(end != nullptr, "unterminated BSP key/value");
				p = end+1;
				skip();
			}
		}
		++count;
		++p;
		skip();
	}
	require(count > 0, "empty BSP entities");
	return count;
}

View Decode(const World &world, uint64_t generation, const char *data, size_t bytes, CookieHash cookie)
{
	require(data && bytes && bytes <= MaxBytes, "invalid scene length");
	auto result = std::make_shared<Snapshot>();
	result->world = world;
	result->generation = generation;
	{
		const auto flags = YYJSON_READ_NUMBER_AS_RAW;
		const size_t memory = std::min<size_t>(yyjson_read_max_memory_usage(bytes, flags), 96u << 20);
		std::unique_ptr<char[]> pool(new char[memory]);
		yyjson_alc allocator;
		require(yyjson_alc_pool_init(&allocator, pool.get(), memory), "JSON memory budget");
		yyjson_read_err error{};
		// Without READ_INSITU yyjson makes its own copy in the bounded pool.
		std::unique_ptr<yyjson_doc, decltype(&yyjson_doc_free)> doc(
			yyjson_read_opts(const_cast<char *>(data), bytes, flags, &allocator, &error), yyjson_doc_free);
		if (!doc) throw std::runtime_error(string("JSON: ") + error.msg + " at byte " + std::to_string(error.pos));
		Validator(*result).parse(yyjson_doc_get_root(doc.get()));
	}
	result->sha256 = Hash(data, bytes);
	for (auto &entry : result->cookieHashes)
	{
		require(cookie != nullptr, "cookie provider unavailable");
		entry.second = cookie(entry.first);
		require(entry.second.size() == 64 && entry.second.find_first_not_of("0123456789abcdef") == string::npos, "required cookie unavailable");
	}
	return result;
}
SpotMaskLibrary DecodeSpotMasks(const Snapshot &scene, const char *data, size_t bytes)
{
	require(data && bytes && bytes <= MaxFixtureLibraryBytes, "invalid mask library length");
	std::unique_ptr<yyjson_doc, decltype(&yyjson_doc_free)> doc(
		yyjson_read_opts(const_cast<char *>(data), bytes, YYJSON_READ_NUMBER_AS_RAW,
			nullptr, nullptr), yyjson_doc_free);
	require(bool(doc), "invalid mask JSON");
	auto *root = yyjson_doc_get_root(doc.get());
	object(root, {"version", "map", "sceneSha256", "bindings"}, [&](const string &key, yyjson_val *v) {
		if (key == "version") require(integer(v) == 1, "unsupported mask version");
		if (key == "map") require(str(v) == scene.world.map, "mask map mismatch");
		if (key == "sceneSha256") require(str(v) == scene.sha256, "mask sceneSha256 mismatch");
	});
	auto *rows = yyjson_obj_get(root, "bindings");
	require(yyjson_is_obj(rows) && yyjson_obj_size(rows) <= MaxSources, "invalid mask bindings");
	SpotMaskLibrary library;
	Keys ids;
	size_t i, count;
	yyjson_val *key, *row;
	yyjson_obj_foreach(rows, i, count, key, row)
	{
		++library.bindings;
		try
		{
			const string id = str(key);
			identifier(id);
			require(ids.insert(id).second, "duplicate mask ID");
			auto found = scene.byId.find(id);
			require(found != scene.byId.end(), "unknown mask ID");
			const auto &s = scene.sources[found->second];
			require(s.kind == "spot", "not a spot");
			require(s.cookiePath.empty(), "built-in cookie");
			SpotMask entry;
			entry.source = found->second;
			object(row, {"path", "mode", "up"}, [&](const string &field, yyjson_val *value) {
				if (field == "mode") require(str(value) == "mask", "expected linear mask");
				if (field == "path")
				{
					entry.path = str(value);
					path(entry.path, true);
					const string prefix = "lighting/cookies/";
					require(entry.path.compare(0, prefix.size(), prefix) == 0 &&
						entry.path.find('/', prefix.size()) == string::npos &&
						entry.path.substr(entry.path.size()-4) == ".png", "expected lighting/cookies/*.png");
				}
				if (field == "up")
				{
					const auto up = unit(value);
					orthogonal({s.direction.x, s.direction.y, s.direction.z}, up);
					entry.up = up;
				}
			});
			library.entries.push_back(std::move(entry));
		}
		catch (const std::runtime_error &e)
		{
			++library.rejected[e.what()];
		}
	}
	return library;
}

static FixtureLibrary DecodeFixtures(const Snapshot &scene, const char *data, size_t bytes, bool rain)
{
	require(data && bytes && bytes <= MaxFixtureLibraryBytes, "invalid fixture library length");
	yyjson_read_err error{};
	std::unique_ptr<yyjson_doc, decltype(&yyjson_doc_free)> doc(
		yyjson_read_opts(const_cast<char *>(data), bytes, YYJSON_READ_NUMBER_AS_RAW,
			nullptr, &error), yyjson_doc_free);
	if (!doc) throw std::runtime_error(string("JSON: ") + error.msg + " at byte " + std::to_string(error.pos));

	FixtureLibrary library;
	const char *arrayKey = rain ? "fixtures" : "accents";
	auto *root = yyjson_doc_get_root(doc.get());
	object(root, {"version", "map", "sceneSha256", arrayKey}, [&](const string &key, yyjson_val *v) {
		if (key == "version") require(integer(v) == 1, "unsupported fixture library version");
		if (key == "map") require(str(v) == scene.world.map, "fixture map mismatch");
		if (key == "sceneSha256") require(str(v) == scene.sha256, "fixture sceneSha256 mismatch");
	});

	auto *rows = yyjson_obj_get(root, arrayKey);
	require(yyjson_is_arr(rows) && yyjson_arr_size(rows) <= MaxSources, "invalid fixture array");
	library.bySource.assign(scene.sources.size(), -1);
	library.entries.reserve(yyjson_arr_size(rows));
	Keys ids;
	size_t i, count;
	yyjson_val *row;
	yyjson_arr_foreach(rows, i, count, row)
	{
		FixtureEntry entry;
		object(row, {"id", "weight", "reachWorld"}, [&](const string &key, yyjson_val *v) {
			if (key == "id") { entry.id = str(v); identifier(entry.id); }
			if (key == "weight")
			{
				const double weight = number(v);
				require(float(weight) > 0 && weight <= 1, "fixture weight outside (0, 1]");
				entry.weight = float(weight);
			}
			if (key == "reachWorld") entry.reach = positive(v);
		});
		require(ids.insert(entry.id).second, "duplicate fixture ID");
		const auto found = scene.byId.find(entry.id);
		if (found == scene.byId.end())
			entry.rejection = "ID absent from LightScene";
		else
		{
			entry.source = int(found->second);
			const auto &s = scene.sources[entry.source];
			if (s.fogProxy || s.origin.fxEntity >= 0 || !s.origin.effect.empty() || !s.fxBounceEntities.empty())
				entry.rejection = "excluded proxy or non-emitter";
			else if (!rain && (!s.channels[Fog] || s.fogScale <= 0))
				entry.rejection = "no Fog channel or zero fogScale";
			else if (rain && !s.cookiePath.empty())
				entry.rejection = "masked emitter";
			else if (s.kind != "rect")
				entry.rejection = "shape has no supported rectangular shadow";
			if (!entry.rejection)
				library.bySource[entry.source] = int(library.entries.size());
		}
		library.entries.push_back(std::move(entry));
	}
	return library;
}

FogAccentLibrary DecodeFogAccents(const Snapshot &scene, const char *data, size_t bytes)
{
	return DecodeFixtures(scene, data, bytes, false);
}

FixtureLibrary DecodeRainFixtures(const Snapshot &scene, const char *data, size_t bytes)
{
	return DecodeFixtures(scene, data, bytes, true);
}

void Publication::prepare(Attempt &attempt, const char *data, size_t bytes, CookieHash cookie) const
{
	attempt.view.reset();
	attempt.reason.clear();
	attempt.status = "error";
	try
	{
		attempt.view = Decode(attempt.world, generation + 1, data, bytes, std::move(cookie));
		attempt.status = attempt.view->sources.empty() ? "empty" : "ready";
	}
	catch (const std::exception &e)
	{
		attempt.reason = e.what();
	}
}
} // namespace LightScene
