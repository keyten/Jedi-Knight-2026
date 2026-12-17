#pragma once
#include "lightscene.h"

// Included after tr_local.h by the BSP loader and the renderer adapter.
std::vector<char> R_LightSceneReadBsp(const char *);
void R_LightSceneCapture(LightScene::Attempt &, const void *, long);
void R_LightScenePrepare(LightScene::Attempt &, const world_t *);
void R_LightSceneFinish(LightScene::Attempt);
