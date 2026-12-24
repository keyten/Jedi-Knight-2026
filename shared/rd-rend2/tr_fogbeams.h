#pragma once

// Only verified beam shells can be excluded, and only from their own draw.
void R_FogBeamLoadMD3(const char *path, const mdvModel_t *model);
void R_FogBeamLoadWorld(const world_t *world, const void *bytes, long size);
bool R_FogBeamUniqueSurface(const world_t *world, int surface);
bool R_FogBeamReplaced(const void *surface, int entity);
bool RB_FogBeamViewActive();
bool RB_FogBeamHide(const surfaceType_t *surface, const shader_t *shader, int entity);
