// Included inside R_Register with LIGHTRECON_GET set to the SP or MP API.
// Kept testable with CPU-only registration shims; no engine dependency here.
#define LIGHTRECON_CONTROL(name, maximum, description) \
	name = LIGHTRECON_GET(#name, "0", CVAR_ARCHIVE, description); \
	R_CvarRange(name, 0, maximum, qtrue);
#define LIGHTRECON_CONSUMER(name, kind, flags, description) \
	name = LIGHTRECON_GET(#name, "0", flags, description); \
	R_CvarRange(name, 0, 1, qtrue);
#include "tr_lightrecon_cvars.inc"
#undef LIGHTRECON_CONSUMER
#undef LIGHTRECON_CONTROL

#if defined(REND2_SP) && !defined(JK2_MODE)
extern void R_RegisterFogMix(cvar_t *(*get)(const char *, const char *, int, const char *));
R_RegisterFogMix(LIGHTRECON_GET);
extern cvar_t *r_volumetricFogAccent, *r_volumetricFogAccentMute;
r_volumetricFogAccent = LIGHTRECON_GET("r_volumetricFogAccent", "0", 0,
	"27E pilot: weight of approved LightScene fog accents over the BSP baseline (0 to 0.5)");
R_CvarRange(r_volumetricFogAccent, 0, 0.5f, qfalse);
r_volumetricFogAccentMute = LIGHTRECON_GET("r_volumetricFogAccentMute", "", 0,
	"27E pilot: exclude one stable LightScene source ID from the accent list");
#endif
