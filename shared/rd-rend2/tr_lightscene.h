#pragma once
#include "lightscene.h"

// Included after tr_local.h by the BSP loader and the renderer adapter.
std::vector<char> R_LightSceneReadBsp(const char *);
void R_LightSceneCapture(LightScene::Attempt &, const void *, long);
void R_LightScenePrepare(LightScene::Attempt &, const world_t *);
bool R_LightSceneDiagnosticsAllowed();
bool R_LightSceneSkyActive();
void R_LocalSceneCheckBsp(const world_t *, const void *, long);
void R_LightSceneSkyLoad(const world_t *, const void *, long, const LightScene::View &);
void R_LightSceneSkyPublish(const LightScene::View &);
void R_LightSceneFinish(LightScene::Attempt);
