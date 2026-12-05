// Automatic, cached BSP shading bevels. Positions and silhouettes stay intact.
#pragma once

extern cvar_t *r_bevelNormals;
extern cvar_t *r_bevelRadius;
extern cvar_t *r_bevelAtlasScale;
void R_BevelLoadWorld(world_t *world);
bool R_BevelEnabled();
void R_BevelClear();
void R_BevelCacheDelete_f();
void RB_BevelBind(const shaderStage_t *stage, UniformDataWriter& uniforms,
    SamplerBindingsWriter& samplers);
