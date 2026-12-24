#pragma once

struct LightScenePilot {
	const char *map, *id;
	float reach;
};
// The 27E fixtures, also used by the independent rain pilot. Reach is in BSP units.
constexpr LightScenePilot lightScenePilots[] = {
	{"academy6", "model-50-0", 224},
	{"hoth2", "panel-5864-0", 192},
	{"hoth2", "panel-5904-0", 112},
	{"hoth3", "bay-ltc-39dc9f4d4f901784", 144},
	{"t3_stamp", "model-695-0", 224},
	{"taspir1", "panel-9613-0", 144},
	{"taspir2", "model-1025-0", 144},
	{"vjun1", "panel-11199-0", 128},
	{"vjun3", "panel-8339-4", 192},
};
