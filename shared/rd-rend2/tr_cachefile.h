// Copyright (C) 2026 OpenJK contributors. SPDX-License-Identifier: GPL-2.0-or-later
// Files the renderer generates (cache/...), replaced in one step.
#pragma once
#include <cstdio>
#include <string>

// fs_homepath/<game>/<relative>, empty when the names are not plain
std::string R_CacheNativePath(const std::string& relative);
FILE *R_CacheOpenRead(const std::string& nativePath);
bool R_CacheRemove(const std::string& nativePath);
bool R_CacheReplace(const std::string& from, const std::string& to);
