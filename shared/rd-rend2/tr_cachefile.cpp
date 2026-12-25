// Copyright (C) 2026 OpenJK contributors. SPDX-License-Identifier: GPL-2.0-or-later
// tr_cachefile.cpp -- generated files that other game instances may be reading
#include "tr_local.h"
#include "tr_cachefile.h"
#ifdef _WIN32
#include <windows.h>
#else
#include <unistd.h>
#endif

namespace {
bool SafeComponent(const char *p)
{
	if (!p || !*p)
		return false;
	for (; *p; ++p)
		if (!((*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z') ||
			(*p >= '0' && *p <= '9') || *p == '_' || *p == '-'))
			return false;
	return true;
}

#ifdef _WIN32
std::wstring Wide(const std::string& p)
{
	const int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, p.c_str(), -1, nullptr, 0);
	if (!n)
		return {};
	std::wstring s((size_t)n, L'\0');
	MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, p.c_str(), -1, &s[0], n);
	return s;
}
#endif
}

std::string R_CacheNativePath(const std::string& relative)
{
	char home[MAX_OSPATH] = {}, game[MAX_QPATH] = {};
	ri.Cvar_VariableStringBuffer("fs_homepath", home, sizeof(home));
	ri.Cvar_VariableStringBuffer("fs_game", game, sizeof(game));
	if (!*game)
		Q_strncpyz(game, "base", sizeof(game));
	if (!*home || !SafeComponent(game) || relative.empty())
		return {};
	return std::string(home) + "/" + game + "/" + relative;
}

FILE *R_CacheOpenRead(const std::string& p)
{
	if (p.empty())
		return nullptr;
#ifdef _WIN32
	return _wfopen(Wide(p).c_str(), L"rb");
#else
	return std::fopen(p.c_str(), "rb");
#endif
}

bool R_CacheRemove(const std::string& p)
{
	if (p.empty())
		return false;
#ifdef _WIN32
	return _wremove(Wide(p).c_str()) == 0;
#else
	return std::remove(p.c_str()) == 0;
#endif
}

bool R_CacheReplace(const std::string& from, const std::string& to)
{
	if (from.empty() || to.empty())
		return false;
#ifdef _WIN32
	return MoveFileExW(Wide(from).c_str(), Wide(to).c_str(),
		MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH) != 0;
#else
	return std::rename(from.c_str(), to.c_str()) == 0;
#endif
}

/*
Writes a temporary file and renames it over `qpath`. A crash, a full disk or a
second game instance leaves the old file or the new one, never a part of one.
*/
bool R_WriteFileAtomic(const char *qpath, const void *data, int size)
{
	const std::string target = R_CacheNativePath(qpath);
	if (target.empty())
	{
		ri.FS_WriteFile(qpath, data, size);
		return true;
	}
#ifdef _WIN32
	const unsigned pid = (unsigned)GetCurrentProcessId();
#else
	const unsigned pid = (unsigned)getpid();
#endif
	const std::string temp = std::string(qpath) + "." + std::to_string(pid) + ".tmp";
	fileHandle_t file = ri.FS_FOpenFileWrite(temp.c_str(), qfalse);
	if (!file)
	{
		ri.Printf(PRINT_WARNING, "Cannot write %s\n", temp.c_str());
		return false;
	}
	bool ok = ri.FS_Write(data, size, file) == size;
	ri.FS_FCloseFile(file);
	const std::string nativeTemp = R_CacheNativePath(temp);
	ok = ok && R_CacheReplace(nativeTemp, target);
	if (!ok)
	{
		R_CacheRemove(nativeTemp);
		ri.Printf(PRINT_WARNING, "Could not replace %s, keeping the old file\n", qpath);
	}
	return ok;
}
