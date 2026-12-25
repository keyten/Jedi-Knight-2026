// Fixed fog lamps for the light field (tr_lightfield.h). Included by tr_arealights.cpp:
// the lamps are the ones of tr_emitterlights.inc, collected for the whole map at once.
namespace {

// mean of rgb and of rgb * alpha
struct lampImageMean_t { vec3_t rgb, rgbAlpha; };
static std::unordered_map<const imageMask_t *, lampImageMean_t> s_lampImageMeans;

static const lampImageMean_t &LampImageMean(const imageMask_t *mask)
{
	const auto found = s_lampImageMeans.find(mask);
	if (found != s_lampImageMeans.end()) return found->second;
	lampImageMean_t &mean = s_lampImageMeans[mask];
	const size_t count = mask->alpha.size();
	for (int c = 0; c < 3; ++c)
	{
		double sum = 0, sumAlpha = 0;
		for (size_t i = 0; i < count; ++i)
		{
			sum += mask->rgb[3 * i + c];
			sumAlpha += double(mask->rgb[3 * i + c]) * mask->alpha[i];
		}
		mean.rgb[c] = float(sum / Q_max(count, size_t(1)));
		mean.rgbAlpha[c] = float(sumAlpha / Q_max(count, size_t(1)));
	}
	return mean;
}

// Mean emission of a material without its vertex colors
static void LampMaterialLevel(const shader_t *shader, const refEntity_t *entity, float time, vec3_t level)
{
	VectorClear(level);
	const auto stages = FogEmitterStages(shader);
	const float compiler = FogCompiler() && shader->surfaceLight > 0 ?
		shader->surfaceLight * r_volumetricCompilerScale->value : 1.f;
	const bool tinted = FogCompiler() && VectorLengthSquared(shader->surfaceLightColor) > 0;
	for (int i = 0; i < stages.count; ++i)
	{
		const auto &bundle = FogEmitterBundle(stages.stages[i]);
		image_t *image = FogStageImage(bundle, time);
		const imageMask_t *mask = image && image != tr.whiteImage ? R_ImageMask(image) : nullptr;
		if (!image || (!mask && image != tr.whiteImage)) continue;
		const auto tint = FogTint(stages.stages[i], entity, time);
		for (int c = 0; c < 3; ++c)
		{
			float value = !mask ? 1.f : tint.alphaBlend ? LampImageMean(mask).rgbAlpha[c] : LampImageMean(mask).rgb[c];
			value *= tint.vertexRgb ? tint.scale[c] : tint.rgb[c];
			if (tint.alphaBlend && !tint.vertexAlpha) value *= tint.alpha;
			level[c] += value * compiler * (tinted ? shader->surfaceLightColor[c] : 1.f);
		}
	}
}

static float LampTime(const shader_t *shader, const refEntity_t *entity, float sceneTime)
{
	if (!FogAnimate()) return 0.f;
	const float time = sceneTime - shader->timeOffset - (entity ? entity->shaderTime : 0);
	return shader->clampTime && time >= shader->clampTime ? shader->clampTime : time;
}

class LampCollector
{
public:
	explicit LampCollector(lightFieldSources_t &sources) : out(sources)
	{
		out = {};
		out.groups.emplace_back();
		context.scene = &tr.refdef;
		context.triangles = 0;
		VectorClear(context.view);
		s_fogEmit = &context;
	}
	~LampCollector() { s_fogEmit = nullptr; }

	void World()
	{
		const bmodel_t &world = tr.world->bmodels[0];
		const bool patches = FogEmitterFlag(r_volumetricPatchLights, RC_VOLEMIT_PATCHLIGHTS);
		for (size_t i = 0; i < s_al.lights.size(); ++i)
		{
			if (!R_LightFieldAreaLight(int(i))) continue;
			const mapAreaLight_t &area = s_al.lights[i];
			dlight_t light = {};
			VectorCopy(area.center, light.origin);
			VectorCopy(area.right, light.areaRight);
			VectorCopy(area.up, light.areaUp);
			VectorScale(area.color, R_MapLightScale(&area), light.color);
			light.halfWidth = area.halfWidth;
			light.halfHeight = area.halfHeight;
			light.areaHalfDiagonal = area.halfDiagonal;
			light.radius = area.range + area.halfDiagonal;
			light.areaFlags = area.twoSided ? AREALIGHT_TWO_SIDED : 0;
			out.emitters.push_back({light, Group("", 0.f, -1, R_LightFieldBspArea(light), {"", -1})});
		}
		R_LightFieldAreaMaterials(areaMaterials);
		for (int i = 0; i < world.numSurfaces; ++i)
		{
			const int index = world.firstSurface + i;
			if (Bsp(tr.world->surfaces[index], nullptr, -1, false, patches))
				out.surfaces.push_back(index);
		}
	}

	void Entities()
	{
		const char *text = tr.world->entityString ? tr.world->entityString : "";
		std::unordered_map<std::string, std::string> keys;
		std::string key;
		bool haveKey = false;
		for (; *text; ++text)
		{
			if (*text == '{') { keys.clear(); haveKey = false; }
			else if (*text == '}') Entity(keys);
			else if (*text == '"')
			{
				const char *end = strchr(++text, '"');
				if (!end) return;
				if (haveKey) keys[key].assign(text, end);
				else key.assign(text, end);
				haveKey = !haveKey;
				text = end;
			}
		}
	}

private:
	using Keys = std::unordered_map<std::string, std::string>;
	struct Place { std::string model; int surface; };

	static const char *Value(const Keys &keys, const char *name)
	{
		const auto found = keys.find(name);
		return found == keys.end() ? "" : found->second.c_str();
	}

	void Entity(const Keys &keys)
	{
		const std::string type = Value(keys, "classname");
		const char *model = Value(keys, "model"), *model2 = Value(keys, "model2");
		lightFieldInstance_t instance;
		sscanf(Value(keys, "origin"), "%f %f %f", &instance.origin[0], &instance.origin[1], &instance.origin[2]);
		AxisCopy(axisDefault, instance.axis);
		if (model[0] == '*')
		{
			// never at rest
			static const char *moving[] = {"func_rotating", "func_train", "func_bobbing", "func_pendulum"};
			for (const char *name : moving) if (type == name) return;
			if (type.compare(0, 5, "func_")) return;
			instance.bmodel = atoi(model + 1);
			instance.switchable = true;
			instance.startsOff = type == "func_usable" && (atoi(Value(keys, "spawnflags")) & 1);
			if (instance.bmodel > 0 && instance.bmodel < tr.world->numBModels) Instance(instance);
			if (!IsMd3(model2)) return;
			instance.bmodel = 0;
			instance.model = model2;
			Instance(instance);
			return;
		}
		if ((type != "misc_model_static" && type != "misc_model_breakable") || !IsMd3(model)) return;
		vec3_t angles = {}, scale = {1, 1, 1};
		if (sscanf(Value(keys, "angles"), "%f %f %f", &angles[0], &angles[1], &angles[2]) != 3)
			VectorSet(angles, 0, atof(Value(keys, "angle")), 0);
		sscanf(Value(keys, "modelscale_vec"), "%f %f %f", &scale[0], &scale[1], &scale[2]);
		const float uniform = atof(Value(keys, "modelscale"));
		if (uniform != 0) VectorSet(scale, uniform, uniform, uniform);
		AnglesToAxis(angles, instance.axis);
		for (int j = 0; j < 3; ++j) VectorScale(instance.axis[j], scale[j], instance.axis[j]);
		instance.model = model;
		instance.switchable = type != "misc_model_static";
		Instance(instance);
	}

	static bool IsMd3(const char *name)
	{
		const size_t length = strlen(name);
		return length > 4 && !Q_stricmp(name + length - 4, ".md3");
	}

	void Instance(lightFieldInstance_t &instance)
	{
		if (instance.bmodel ? !FogBrushEnabled() : !FogModelEnabled()) return;
		refEntity_t entity = {};
		entity.reType = RT_MODEL;
		VectorCopy(instance.origin, entity.origin);
		AxisCopy(instance.axis, entity.axis);
		VectorSet4(entity.shaderRGBA, 255, 255, 255, 255);
		const int index = int(out.instances.size());
		const size_t first = out.emitters.size();
		if (instance.bmodel)
		{
			const bmodel_t &model = tr.world->bmodels[instance.bmodel];
			for (int i = 0; i < model.numSurfaces; ++i)
				Bsp(tr.world->surfaces[model.firstSurface + i], &entity, index, instance.switchable, true);
		}
		else
		{
			entity.hModel = RE_RegisterModel(instance.model.c_str());
			const model_t *model = R_GetModelByHandle(entity.hModel);
			if (!model || model->type != MOD_MESH || !model->data.mdv[0]) return;
			for (int s = 0; s < model->data.mdv[0]->numSurfaces; ++s)
			{
				const mdvSurface_t &surface = model->data.mdv[0]->surfaces[s];
				const shader_t *shader = FogModelShader(entity, surface);
				if (!shader || !FogEmitterStages(shader).count) continue;
				fogMd3EmitterMesh_t mesh{0, 0, 0, {}, {}, {}};
				FogBuildMd3EmitterMesh(surface, mesh);
				Mesh(shader, mesh.triangles, mesh.components, &entity, index, instance.switchable,
					{instance.model, s});
			}
		}
		if (first == out.emitters.size()) return;
		const dlight_t &lamp = out.emitters[first].light;
		vec3_t normal;
		CrossProduct(lamp.areaRight, lamp.areaUp, normal);
		VectorMA(lamp.origin, 16.f, normal, instance.probe);
		out.instances.push_back(instance);
	}

	bool Bsp(const msurface_t &surface, const refEntity_t *entity, int instance, bool switchable, bool patches)
	{
		if (!surface.data || !surface.shader) return false;
		const surfaceType_t type = *surface.data;
		if (type != SF_FACE && type != SF_TRIANGLES && !(patches && type == SF_GRID)) return false;
		const shader_t *shader = surface.shader->remappedShader ? surface.shader->remappedShader : surface.shader;
		if (!FogEmitterStages(shader).count) return false;
		const auto &bsp = *reinterpret_cast<const srfBspSurface_t *>(surface.data);
		if (!bsp.verts || !bsp.indexes || bsp.numVerts < 3) return false;
		std::vector<fogEmitterTri_t> triangles;
		for (int i = 0; i + 2 < bsp.numIndexes && triangles.size() < 8192; i += 3)
		{
			fogEmitterTri_t triangle;
			bool valid = true;
			for (int k = 0; k < 3 && valid; ++k)
			{
				valid = bsp.indexes[i + k] < unsigned(bsp.numVerts);
				if (valid) triangle.v[k] = bsp.verts[bsp.indexes[i + k]];
			}
			if (valid) triangles.push_back(triangle);
		}
		return Mesh(shader, triangles, FogEmitterComponents(triangles), entity, instance, switchable,
			{"", int(&surface - tr.world->surfaces)});
	}

	bool Mesh(const shader_t *shader, const std::vector<fogEmitterTri_t> &triangles, const std::vector<int> &components,
		const refEntity_t *entity, int instance, bool switchable, const Place &place)
	{
		// Area lights and fog lamps of a material exclude each other
		if (!entity && areaMaterials.count(shader->name)) return false;
		const auto stages = FogEmitterStages(shader);
		const bool changes = !FogEmitterTimeIndependent(shader, stages);
		const float time = changes ? Brightest(shader) : 0.f;
		context.triangles = 0;
		context.fixedTime = &time;
		std::vector<dlight_t> lights;
		FogEmitterMesh(shader, stages, triangles, components, entity, lights);
		context.fixedTime = nullptr;
		context.materials.clear();
		if (lights.empty()) return false;
		for (const auto &light : lights)
			out.emitters.push_back({light, Group(changes ? shader->name : "", time, switchable ? instance : -1,
				R_LightFieldBspArea(light), place)});
		return true;
	}

	float Brightest(const shader_t *shader)
	{
		const auto known = brightest.find(shader);
		if (known != brightest.end()) return known->second;
		float best = 0, top = -1;
		for (int i = 0; i < 64; ++i)
		{
			const float time = shader->clampTime ? shader->clampTime * i / 63.f : 0.377f * i;
			vec3_t level;
			LampMaterialLevel(shader, nullptr, time, level);
			const float brightness = 0.2126f * level[0] + 0.7152f * level[1] + 0.0722f * level[2];
			if (brightness > top) { top = brightness; best = time; }
		}
		return brightest[shader] = best;
	}

	int Group(const char *shader, float time, int instance, int area, const Place &place)
	{
		if (!shader[0] && instance < 0 && area < 0) return 0;
		for (size_t i = 1; i < out.groups.size(); ++i)
			if (out.groups[i].instance == instance && out.groups[i].area == area &&
				out.groups[i].shader == shader) return int(i);
		out.groups.push_back({shader, time, instance, area, place.model, place.surface});
		return int(out.groups.size() - 1);
	}

	lightFieldSources_t &out;
	fogEmitterContext_t context;
	std::unordered_map<const shader_t *, float> brightest;
	std::unordered_set<std::string> areaMaterials;
};
} // namespace

static void R_ClearLampImageMeans( void )
{
	s_lampImageMeans.clear();
}

void R_LightFieldCollect(lightFieldSources_t &out)
{
	LampCollector collector(out);
	collector.World();
	collector.Entities();
}

bool R_LightFieldAreaLight(int id)
{
	if (id < 0 || id >= int(s_al.lights.size())) return false;
	const mapAreaLight_t &light = s_al.lights[id];
	return light.type == DLIGHT_RECT && !light.localFlags && light.halfWidth > 0 && light.halfHeight > 0;
}

void R_LightFieldAreaMaterials(std::unordered_set<std::string> &names)
{
	names.clear();
	for (size_t i = 0; i < s_al.lights.size(); ++i)
		if (s_al.lights[i].automatic && R_LightFieldAreaLight(int(i))) names.insert(s_al.lights[i].name);
}

std::vector<float> R_LightFieldSourceSettings()
{
	vec3_t areaSum = {};	// changes with the list of area lights and their brightness
	for (size_t i = 0; i < s_al.lights.size(); ++i)
		if (R_LightFieldAreaLight(int(i)))
		{
			const mapAreaLight_t &light = s_al.lights[i];
			areaSum[0] += VectorLength(light.color) * R_MapLightScale(&light);
			areaSum[1] += light.range;
			areaSum[2] += light.halfWidth * light.halfHeight;
		}
	const bool areas = r_volumetricAreaLights->integer != 0 && s_al.active;
	return {float(FogAnimate()), float(FogStages()), float(FogCompiler()), float(FogAdditive()),
		float(FogModelEnabled()), float(FogBrushEnabled()),
		float(FogEmitterFlag(r_volumetricPatchLights, RC_VOLEMIT_PATCHLIGHTS)),
		r_volumetricEmitterDistance->value, r_volumetricCompilerScale->value, float(r_pbrPhysical->integer),
		r_pbrLegacyReference->value, R_PBRPhysicalToScene(), R_PBRMetersPerWorldUnit(),
		float(s_localScene != nullptr), float(areas), float(s_al.lights.size()), areaSum[0], areaSum[1], areaSum[2]};
}

void R_LightFieldGroupFactor(const lightFieldGroup_t &group, float sceneTime, const refEntity_t *entity, vec3_t factor)
{
	VectorSet(factor, 1, 1, 1);
	const shader_t *shader = group.material;
	if (!shader) return;
	const shader_t *live = shader->remappedShader ? shader->remappedShader : shader;
	vec3_t now, baked;
	LampMaterialLevel(live, entity, LampTime(live, entity, sceneTime), now);
	LampMaterialLevel(shader, nullptr, group.refTime, baked);
	for (int c = 0; c < 3; ++c)
		factor[c] = baked[c] > 1e-6f ? Com_Clamp(0.f, 4.f, now[c] / baked[c]) : 0.f;
}

// The shader of a loaded map. False = the map has another one there.
bool R_LightFieldResolve(lightFieldGroup_t &group, const model_t *model)
{
	group.material = nullptr;
	if (group.shader.empty()) return true;
	if (model)
	{
		const refEntity_t entity = {};
		if (model->type != MOD_MESH || !model->data.mdv[0] || group.surface < 0 ||
			group.surface >= model->data.mdv[0]->numSurfaces) return false;
		group.material = FogModelShader(entity, model->data.mdv[0]->surfaces[group.surface]);
	}
	else if (group.surface >= 0 && group.surface < tr.world->numsurfaces)
		group.material = tr.world->surfaces[group.surface].shader;
	return group.material && group.shader == group.material->name;
}

bool R_LightFieldEmissive(const shader_t *shader)
{
	return FogEmitterStages(shader).count > 0;
}
