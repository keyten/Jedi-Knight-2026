#pragma once

// Optional SP registration. Neither refimport_t nor refexport_t changes.
// The engine only accepts its current, pinned main-world allocation.
using CachedBspSizeFn = int (*)(const void *);
using SetRefCachedBspSizeFn = void (*)(CachedBspSizeFn);

namespace BspSource {
constexpr long MaxBytes = 512L * 1024 * 1024;
inline bool validLength(long bytes, long minimum)
{
	return bytes >= minimum && bytes <= MaxBytes;
}
}
