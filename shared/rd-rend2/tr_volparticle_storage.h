// Optional volume-particle storage for the compute fog shaders.
#pragma once

constexpr int VOL_PARTICLE_STORAGE_BINDING = 4;
bool R_VolParticleStorageRequested();
void R_VolParticleStorageSetActive(bool enabled);
void R_VolParticleStorageBind();
void R_VolParticleStorageShutdown();
