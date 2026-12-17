#include "lightscene.h"
#include "lightrecon/disk.h"
#include <cmath>
#include <limits>
#include <cstring>
#include <sstream>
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
	if (cookie)
	{
		require(n > 4 && s.find('/') != string::npos && s[n-5] != '/', "cookie path");
		n -= 4;
		const string ext = s.substr(n);
		require(ext == ".png" || ext == ".jpg" || ext == ".tga", "cookie extension");
	}
	for (size_t i = 0; i < n; ++i)
	{
		char c = s[i];
		require(simple(c) || (c >= 'A' && c <= 'Z') || c == '/' || c == '-' ||
			(!cookie && c == '.'), "invalid path character");
	}
}

double dot(Vec3 a, Vec3 b)
{
	return double(a.x)*b.x + double(a.y)*b.y + double(a.z)*b.z;
}

// Grammar-directed streaming parser. Nesting is bounded by the v1 grammar
// (at most 7 containers). Unknown fields never trigger a recursive skip.
struct Parser {
	const char *p, *end;
	Snapshot &scene;
	int remainingIndices = 1024 * 1024;

	Parser(const char *data, size_t n, Snapshot &s) : p(data), end(data+n), scene(s) {}
	void ws() { while (p != end && (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r')) ++p; }
	bool take(char c)
	{
		if (p == end || *p != c) return false;
		++p;
		return true;
	}
	void expect(char c) { ws(); require(take(c), "JSON syntax"); ws(); }
	bool literal(const char *s)
	{
		const size_t n = strlen(s);
		if (size_t(end-p) < n || memcmp(p,s,n)) return false;
		p += n;
		return true;
	}

	// All v1 identifiers, enums and VFS names use printable ASCII.
	string str()
	{
		require(take('"'), "expected string");
		string s;
		while (!take('"'))
		{
			require(p != end && s.size() < 255, "invalid string length");
			int c = (unsigned char)*p++;
			if (c == '\\')
			{
				if (take('u'))
				{
					c = 0;
					for (int i=0; i<4; ++i)
					{
						require(p != end, "short escape");
						char h = *p++;
						int digit = h >= '0' && h <= '9' ? h-'0' :
							h >= 'a' && h <= 'f' ? h-'a'+10 : h >= 'A' && h <= 'F' ? h-'A'+10 : -1;
						require(digit >= 0, "bad escape");
						c = c*16 + digit;
					}
				}
				else { require(take('/'), "invalid escape for v1 field"); c = '/'; }
			}
			require(c >= 32 && c < 127, "invalid v1 character");
			s += char(c);
		}
		return s;
	}
	string choice(std::initializer_list<const char *> options)
	{
		string s = str();
		for (auto value : options) if (s == value) return s;
		throw std::runtime_error("unknown enum or format");
	}

	bool digit() const { return p != end && *p >= '0' && *p <= '9'; }
	void digits()
	{
		require(digit(), "expected digit");
		while (digit()) ++p;
	}
	double number(bool integer = false)
	{
		const char *start = p;
		take('-');
		if (!take('0')) digits();
		if (!integer)
		{
			if (take('.')) digits();
			if (take('e') || take('E')) { if (!take('+')) take('-'); digits(); }
		}
		require(p-start <= 64, "number too long");
		std::istringstream in(string(start,p));
		in.imbue(std::locale::classic());
		double v;
		require(bool(in >> v) && std::isfinite(v) && std::abs(v) <= std::numeric_limits<float>::max(), "numeric overflow");
		if (v == 0)
		{
			for (const char *c = start; c < p && *c != 'e' && *c != 'E'; ++c)
				require(*c < '1' || *c > '9', "numeric underflow");
		}
		require(v == 0 || float(v) != 0, "float underflow");
		return v;
	}
	float positive()
	{
		float f = float(number());
		require(f > 0, "expected positive float");
		return f;
	}
	int index(int count)
	{
		double v = number(true);
		require(v >= 0 && v < count && --remainingIndices >= 0, "invalid BSP index or index budget");
		return int(v);
	}
	Vec3 vec()
	{
		expect('[');
		Vec3 v;
		v.x = float(number()); expect(',');
		v.y = float(number()); expect(',');
		v.z = float(number()); expect(']');
		return v;
	}
	Vec3 color()
	{
		Vec3 v = vec();
		require(v.x >= 0 && v.y >= 0 && v.z >= 0 &&
			std::abs(.2126*v.x + .7152*v.y + .0722*v.z - 1) < .0001, "invalid colorY1");
		return v;
	}
	Vec3 unit()
	{
		Vec3 v = vec();
		require(std::abs(std::sqrt(dot(v,v))-1) < .0001, "non-unit vector");
		return v;
	}

	using Keys = std::set<string>;
	template<class F> Keys object(std::initializer_list<const char *> required, F read)
	{
		Keys keys;
		expect('{');
		do {
			string k = str();
			require(keys.insert(k).second, "duplicate key");
			expect(':');
			read(k);
			ws();
			if (!take(',')) break;
			ws();
		} while (true);
		expect('}');
		for (auto k : required) require(keys.count(k) != 0, "missing field");
		return keys;
	}
	template<class F> void array(F read)
	{
		expect('[');
		if (take(']')) return;
		do {
			ws();
			read();
			ws();
		} while (take(','));
		expect(']');
	}
	void unknown() { throw std::runtime_error("unknown field"); }

	void origin(Origin &o)
	{
		object({"kind"}, [&](const string &k) {
			if (k == "kind") o.kind = choice({"manual","shader","model"});
			else if (k == "entity") o.entity = index(scene.world.entities);
			else if (k == "fxEntity") o.fxEntity = index(scene.world.entities);
			else if (k == "surface") o.surface = index(scene.world.surfaces);
			else if (k == "surfaces")
			{
				std::set<int> seen;
				array([&]() {
					int i = index(scene.world.surfaces);
					require(seen.insert(i).second, "duplicate surface");
					o.surfaces.push_back(i);
				});
				require(!seen.empty(), "empty surfaces");
			}
			else if (k == "shader" || k == "model" || k == "effect")
			{
				string &name = k == "shader" ? o.shader : k == "model" ? o.model : o.effect;
				name = str();
				path(name, false);
			}
			else unknown();
		});
	}

	void emitter(Source &s)
	{
		Keys keys = object({"kind"}, [&](const string &k) {
			if (k == "kind") s.kind = choice({"rect","tube","point","spot"});
			else if (k == "center") s.center = vec();
			else if (k == "start") s.start = vec();
			else if (k == "end") s.end = vec();
			else if (k == "direction") s.direction = unit();
			else if (k == "right") s.right = unit();
			else if (k == "size")
			{
				expect('['); s.size[0] = positive(); expect(','); s.size[1] = positive(); expect(']');
			}
			else if (k == "radius") s.radius = positive();
			else if (k == "luminanceNits") s.luminanceNits = positive();
			else if (k == "peakCandela") s.peakCandela = positive();
			else if (k == "cosInner" || k == "cosOuter")
			{
				double v = number();
				require(v > 0 && v <= 1, "invalid cosine");
				(k == "cosInner" ? s.cosInner : s.cosOuter) = float(v);
			}
			else if (k == "falloff") s.falloff = choice({"linearCosine","smoothstep"}) == "linearCosine" ?
				Falloff::LinearCosine : Falloff::Smoothstep;
			else if (k == "cookie")
			{
				object({"up","path","mode"}, [&](const string &field) {
					if (field == "up") s.cookieUp = unit();
					else if (field == "path") { s.cookiePath = str(); path(s.cookiePath, true); }
					else if (field == "mode") s.cookieMode = choice({"mask","rgb"});
					else unknown();
				});
			}
			else unknown();
		});
		if (s.kind == "rect")
		{
			require(keys == Keys{"kind","center","direction","right","size","luminanceNits"}, "rect fields");
			require(std::abs(dot(s.direction,s.right)) <= .0001, "rect axes");
		}
		else if (s.kind == "tube")
		{
			require(keys == Keys{"kind","start","end","radius","luminanceNits"}, "tube fields");
			double x = double(s.start.x)-s.end.x, y = double(s.start.y)-s.end.y, z = double(s.start.z)-s.end.z;
			require(x*x+y*y+z*z > .000001, "short tube");
		}
		else if (s.kind == "point")
			require(keys == Keys{"kind","center","radius","peakCandela"}, "point fields");
		else
		{
			if (keys.erase("cookie"))
			{
				require(std::abs(dot(s.direction,s.cookieUp)) <= .0001, "cookie axes");
				scene.cookieHashes.emplace(s.cookiePath, "");
				require(scene.cookieHashes.size() <= 256, "cookie budget");
			}
			require(keys == Keys{"kind","center","radius","peakCandela","direction","cosInner","cosOuter","falloff"}, "spot fields");
			require(s.cosInner > s.cosOuter && s.cosOuter > 0, "invalid cone");
		}
	}

	void source()
	{
		require(scene.sources.size() < MaxSources, "source limit");
		scene.sources.emplace_back();
		Source &s = scene.sources.back();
		object({"id","origin","channels","colorY1","rangeWorld","emitter"}, [&](const string &k) {
			if (k == "id")
			{
				s.id = str();
				identifier(s.id);
				require(scene.byId.emplace(s.id, scene.sources.size()-1).second, "duplicate ID");
			}
			else if (k == "origin") origin(s.origin);
			else if (k == "emitter") emitter(s);
			else if (k == "colorY1") s.colorY1 = color();
			else if (k == "rangeWorld")
			{
				double r = number();
				require(r >= 16 && r <= 8192, "invalid range");
				s.rangeWorld = float(r);
			}
			else if (k == "channels")
			{
				object({"direct","indirect","objects","specular","fog","shadows"}, [&](const string &field) {
					const char *names[] = {"direct","indirect","objects","specular","fog","shadows"};
					for (int i=0; i<ChannelCount; ++i)
						if (field == names[i])
						{
							s.channels[i] = literal("true");
							require(s.channels[i] || literal("false"), "expected boolean");
							return;
						}
					unknown();
				});
			}
			else unknown();
		});
	}

	void environment()
	{
		object({"period","dome","directional"}, [&](const string &k) {
			if (k == "period") scene.period = choice({"day","twilight","night","space","interior"});
			else if (k == "dome")
			{
				if (literal("null")) return;
				object({"profile","diffuseHorizontalLux","colorY1"}, [&](const string &field) {
					if (field == "profile") scene.domeProfile = choice({"sunny","overcast"});
					else if (field == "diffuseHorizontalLux") scene.diffuseHorizontalLux = positive();
					else if (field == "colorY1") scene.domeColorY1 = color();
					else unknown();
				});
			}
			else if (k == "directional")
			{
				if (literal("null")) return;
				object({"kind","toEmitter","diameterDegrees","directNormalLux","colorY1"}, [&](const string &field) {
					if (field == "kind") scene.directionalKind = choice({"sun","moon"});
					else if (field == "toEmitter") scene.toEmitter = unit();
					else if (field == "directNormalLux") scene.directNormalLux = positive();
					else if (field == "diameterDegrees") scene.diameterDegrees = positive();
					else if (field == "colorY1") scene.directionalColorY1 = color();
					else unknown();
				});
				require(scene.toEmitter.z > 0 && scene.diameterDegrees < 180, "invalid disk");
			}
			else unknown();
		});
		require((scene.period == "interior") == (scene.domeProfile.empty() && scene.directionalKind.empty()), "interior/sky mismatch");
	}

	void parse()
	{
		object({"format","version","map","bspSha256","space","worldUnitsPerMeter","colorSpace",
			"calibration","environment","sources"}, [&](const string &k) {
			if (k == "format") choice({"openjk.lightscene"});
			else if (k == "version") require(number(true) == 1, "unsupported version");
			else if (k == "map") { identifier(scene.world.map); require(scene.world.map.find("..") == string::npos && str() == scene.world.map, "map mismatch"); }
			else if (k == "bspSha256")
			{
				string h = str();
				require(h.size() == 64 && h.find_first_not_of("0123456789abcdef") == string::npos &&
					h == scene.world.bspSha256, "BSP hash mismatch");
			}
			else if (k == "space") choice({"JA_world"});
			else if (k == "colorSpace") choice({"linearRec709"});
			else if (k == "calibration") scene.calibration = choice({"previewEquivalent","physicalAuthored"});
			else if (k == "worldUnitsPerMeter") scene.worldUnitsPerMeter = positive();
			else if (k == "environment") environment();
			else if (k == "sources") array([&]() { source(); });
			else unknown();
		});
		require(p == end, "trailing bytes");
	}
};
} // namespace

View Decode(const World &world, uint64_t generation, const char *data, size_t bytes, CookieHash cookie)
{
	require(data && bytes && bytes <= MaxBytes, "invalid scene length");
	auto result = std::make_shared<Snapshot>();
	result->world = world;
	result->generation = generation;
	Parser(data, bytes, *result).parse();
	result->sha256 = Hash(data, bytes);
	for (auto &entry : result->cookieHashes)
	{
		require(cookie != nullptr, "cookie provider unavailable");
		entry.second = cookie(entry.first);
		require(entry.second.size() == 64 && entry.second.find_first_not_of("0123456789abcdef") == string::npos, "required cookie unavailable");
	}
	return result;
}
} // namespace LightScene
