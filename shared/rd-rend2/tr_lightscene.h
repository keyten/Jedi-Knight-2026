#pragma once
#include "lightscene.h"

// Included after tr_local.h by the BSP loader and the renderer adapter.
void R_LightSceneCapture(LightScene::World &, const void *, long);
LightScene::View R_LightScenePrepare(LightScene::World &, const world_t *);
void R_LightSceneFinish(LightScene::World, LightScene::View);
