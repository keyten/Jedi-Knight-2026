#pragma once
#include "lightscene.h"
#include "tr_fogmix.h"

extern cvar_t *r_lightSceneBackground, *r_lightSceneBackgroundEV;

bool R_RoomProbeSupported();
float R_LightSceneBackgroundGain();
void RB_LightSceneBackgroundNote(bool skyPortal, const char *reason);
void RB_StageIteratorSkyClouds(float gain, unsigned int stages);

// Included after tr_local.h by the BSP loader and the renderer adapter.
std::vector<char> R_LightSceneReadBsp(const char *);
void R_LightSceneCapture(LightScene::Attempt &, const void *, long);
void R_LightScenePrepare(LightScene::Attempt &, const world_t *);
bool R_LightSceneDiagnosticsAllowed();
bool R_LightSceneMotionTraceEnabled();
bool R_LightSceneSkyActive();
void R_LocalSceneCheckBsp(const world_t *, const void *, long);
void R_LightSceneSkyLoad(const world_t *, const void *, long, const LightScene::View &);
void R_LightSceneSkyPublish(const LightScene::View &);
void R_LightSceneFinish(LightScene::Attempt);

const LightScene::Source *R_LocalFogSource(const LightScene::View &scene, const dlight_t &light);
extern cvar_t *r_vfogAccentLibrary;
#ifdef REND2_SP
extern cvar_t *r_lightSceneSpotMasks;
LightScene::SpotMaskLibrary R_ReadSpotMasks(const LightScene::Snapshot &, std::string &status);
#endif
LightScene::FogAccentLibrary R_ReadFogAccentLibrary(const LightScene::Snapshot &, std::string &status);
LightScene::FixtureLibrary R_ReadRainFixtureLibrary(const LightScene::Snapshot &, std::string &status);
const LightScene::FixtureLibrary *R_LocalRainFixtureLibrary(const LightScene::View &);
const char *R_LocalSceneVisibilityStatus(const LightScene::View &, int sourceIndex);
const LightScene::FogAccentLibrary *R_LocalFogAccentLibrary(const LightScene::View &, const char **status);

struct FogEmitterIdentity {
	const char *model;
	const char *shader;
};
int R_VolumetricEmitterLights(const trRefdef_t *scene, const vec3_t viewOrigin, dlight_t *lights,
	int capacity, FogEmitterIdentity *identities);
