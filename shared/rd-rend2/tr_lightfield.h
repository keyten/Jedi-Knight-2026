// Precomputed light of the fixed lamps of a map: tr_lightfield.cpp
#pragma once

#include <string>
#include <unordered_set>
#include <vector>

// A material whose brightness may follow the shader clock
struct lightFieldGroup_t
{
	std::string shader;		// "" = constant
	float refTime = 0.0f;	// shader time of the baked brightness
	int instance = -1;		// entity that owns the lamps, -1 = world
	int area = -1;			// BSP area of the lamps: dark while closed doors cut it off, -1 = never
	std::string model;		// where the shader is used: model surface, or world surface without a model
	int surface = -1;
	const shader_t *material = nullptr;	// R_LightFieldResolve
};

// An entity with lamps at its spawn position
struct lightFieldInstance_t
{
	int bmodel = 0;			// inline model number, 0 = model
	std::string model;
	vec3_t origin = {};
	vec3_t axis[3] = {};
	bool switchable = false;	// can be turned off or destroyed: its state is checked live
	bool startsOff = false;
	vec3_t probe = {};		// point in front of a lamp, for the visibility test
};

struct lightFieldEmitter_t
{
	dlight_t light;
	int group;
};

struct lightFieldSources_t
{
	std::vector<lightFieldGroup_t> groups;		// 0 = constant world lamps
	std::vector<lightFieldInstance_t> instances;
	std::vector<int> surfaces;					// world surfaces with lamps
	std::vector<lightFieldEmitter_t> emitters;	// bake only
};

// Provider of the lamps, tr_lightfield_emitters.inc
void R_LightFieldCollect(lightFieldSources_t &out);
std::vector<float> R_LightFieldSourceSettings();
// brightness of a material now relative to the baked one
void R_LightFieldGroupFactor(const lightFieldGroup_t &group, float sceneTime, const refEntity_t *entity, vec3_t factor);
bool R_LightFieldResolve(lightFieldGroup_t &group, const model_t *model);	// model: the loaded group.model
bool R_LightFieldEmissive(const shader_t *shader);

// The field. Update before the lamps of a view are gathered: follows the camera and the
// switchable lamps. Without a field nothing is owned and all lamps are live.
void R_LightFieldUpdate(const trRefdef_t *refdef, const viewParms_t *view, bool enabled);
// Area lights of the map (arealights.json, r_ltcAutoAreaLights) that the field holds
bool R_LightFieldAreaLight(int id);
int R_LightFieldBspArea(const dlight_t &light);
void R_LightFieldAreaMaterials(std::unordered_set<std::string> &names);
// How far from its surface a lamp is evaluated live, 0 = it is not in the field
float R_LightFieldLiveRange(const dlight_t &light);
// Lamps of the material on world surfaces are area lights of the field
bool R_LightFieldOwnsMaterial(const char *shader);
// A lamp of the field whose live part is outside of the view
bool R_LightFieldLampHidden(const dlight_t &light);
// A lamp of the field behind a closed door
bool R_LightFieldLampCutOff(const dlight_t &light);
bool R_LightFieldOwnsSurface(int worldSurface);
bool R_LightFieldOwnsEntity(int entityNum);
unsigned R_LightFieldGeneration();	// changes with the set of owned lamps

// GLSL side: lightfield_common.glsl
void RB_LightFieldBind(shaderProgram_t *program);
void R_LightFieldSetSamplers(shaderProgram_t *program);

void R_LightFieldRegister();
void R_LightFieldWorldLoaded();
void R_LightFieldShutdown();
