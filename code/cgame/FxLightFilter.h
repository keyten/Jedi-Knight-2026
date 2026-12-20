#pragma once

#include <string>
#include <vector>

namespace FxLightFilter
{
inline std::string Normalize(const std::string &path)
{
	std::string key;
	for (char c : path)
	{
		if (c == '\\') c = '/';
		if (c == '/' && !key.empty() && key.back() == '/') continue;
		key += c >= 'A' && c <= 'Z' ? char(c + 'a' - 'A') : c;
	}
	if (key.compare(0, 8, "effects/") == 0) key.erase(0, 8);
	if (key.size() >= 4 && key.compare(key.size()-4, 4, ".efx") == 0)
		key.resize(key.size()-4);
	return key;
}

// Reparse only on cvar changes. Keys on the primitives are already normalized.
class Filter
{
	int revision = -1;
	std::vector<std::string> keys;
public:
	void Update(const char *list, int modificationCount)
	{
		if (revision == modificationCount) return;
		revision = modificationCount;
		keys.clear();
		if (!list || !*list || (list[0] == '0' && !list[1])) return;

		const std::string paths(list);
		const char *sep = " ,;\t\r\n";
		for (auto i = paths.find_first_not_of(sep); i != std::string::npos; )
		{
			const auto end = paths.find_first_of(sep, i);
			const auto key = Normalize(paths.substr(i, end-i));
			if (!key.empty()) keys.push_back(key);
			i = paths.find_first_not_of(sep, end);
		}
	}

	bool Matches(const char *owner) const
	{
		for (const auto &key : keys)
			if (key == owner) return true;
		return false;
	}
};
}
