// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

// Optional Rend2 export. Points are left/right pairs from oldest to newest.
// On rejection the caller still owns all segments and may submit legacy quads.
enum { FX_TRAIL_MAX_POINTS = 12 };

typedef struct refFxTrailExport_s {
    qboolean (*AddTrail)(qhandle_t shader, const polyVert_t* edges, int numPoints);
} refFxTrailExport_t;

typedef const refFxTrailExport_t* (QDECL *GetRefFxTrailAPI_t)(void);
