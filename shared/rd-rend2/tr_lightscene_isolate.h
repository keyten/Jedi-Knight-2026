#pragma once

#include "lightscene.h"

extern cvar_t *r_lightSceneIsolate;

// Render-only control for the zero-hModel Ghoul2 body in the SP walk test.
// Each control remembers one instance. Never apply one actor's data to another.
struct SceneIsolationKey
{
	const void *instance = nullptr;
	uint64_t generation = 0;
	int change = -1;
	int frame = -1;

	bool reset(const trRefEntity_t &ent, uint64_t publication)
	{
		const bool fresh = instance != ent.e.ghoul2 || generation != publication ||
			change != r_lightSceneIsolate->modificationCount || frame < tr.frameCount - 1 || frame > tr.frameCount;
		instance = ent.e.ghoul2;
		generation = publication;
		change = r_lightSceneIsolate->modificationCount;
		frame = tr.frameCount;
		return fresh;
	}
};

inline LightScene::View SceneIsolationView(const trRefEntity_t &ent, int bits)
{
	if (!r_lightSceneIsolate || !(r_lightSceneIsolate->integer & bits) || !r_lightSceneMeter->integer ||
		!ent.e.ghoul2 || ent.e.hModel || ent.e.reType != RT_MODEL ||
		(ent.e.renderfx & (RF_DEPTHHACK | RF_VOLUMETRIC | RF_NODEPTH)))
		return {};
	return R_LightSceneSnapshot();
}
