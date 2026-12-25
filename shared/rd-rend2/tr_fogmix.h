#pragma once
#include <vector>

// Private fog provenance. This never changes the surface light layout.
enum FogInput {
	FogInputBsp, FogInputSh, FogInputScene, FogInputAccent, FogInputSun,
	FogInputFx, FogInputGameplay, FogInputPlaced, FogInputAutoLtc, FogInputMap,
	FogInputGlow, FogInputEmissive, FogInputSurfaceLight, FogInputAdditive,
	FogInputModelBeams,
	FogInputCount
};
enum FogGeometry { FogGeometryWorld, FogGeometryPatch, FogGeometryBrush, FogGeometryModel, FogGeometryCount };

constexpr int FogFxLight = 1 << 25;
constexpr int FogPlacedLight = 1 << 26;
constexpr int FogMaterialShift = 27;
constexpr int FogMaterialMask = 7 << FogMaterialShift;

bool R_FogMixActive();
bool R_FogLocalLightsEnabled();
bool R_LocalSceneSurfacesEnabled();
float R_FogMixGain(FogInput input);
float R_FogMixRequestedGain(FogInput input);
bool R_FogMixGeometry(FogGeometry geometry);
int R_FogMixShOrder();
unsigned R_FogL2SupportedNodes();
void R_FogMixCountMaterials(int flags, bool budget);
void R_RegisterFogMix(cvar_t *(*get)(const char *, const char *, int, const char *));
namespace LightScene { struct Snapshot; }
void R_GatherFogMixAreaLights(const trRefdef_t *scene, std::vector<dlight_t> &lights,
	const LightScene::Snapshot *fixtureScene = nullptr, std::vector<int> *fixtureSources = nullptr);
