// Initialized-renderer fixture of the actual receiver packer and visibility path.
void R_EmitterProbeTest_f()
{
	R_IssuePendingRenderCommands();
	struct saved_t
	{
		cvar_t *cv;
		int integer;
		float value;
	};
	std::vector<saved_t> saved;
	auto set = [&](cvar_t *cv, float value) {
		saved.push_back({cv, cv->integer, cv->value});
		cv->integer = (int)value;
		cv->value = value;
	};
	set(r_emitterLightProbes, 1);
	set(r_emitterShadows, 1);
	set(r_emitterProbeScale, 1);
	set(r_emitterProbeMaxLights, 64);
	set(r_emitterProbeSamples, 16);
	set(r_emitterShadowMaxRays, 4096);
	set(r_emitterShadowMaxLights, 4);
	set(r_emitterShadowMinArea, 256);
	set(r_emitterShadowMinIntensity, .05f);
	set(r_emitterShadowMinPower, 64);
	set(r_fullbright, 0);
	set(r_volumetricShaderAnimation, 0);
	set(r_volumetricShaderStages, 0);
	set(r_volumetricCompilerLights, 0);
	set(r_volumetricModelLights, 0);
	set(r_volumetricBrushLights, 0);
	set(r_volumetricPatchLights, 0);
	set(r_volumetricAdditiveLights, 0);
	set(R_CvarFind("r_emitterLightProbesCompare"), 0);
	set(R_CvarFind("r_emitterShadowsCompare"), 0);
	const auto savedStats = s_probeStats;
	auto savedWorld = std::move(s_probeWorld);
	auto savedCasters = std::move(s_probeCasters);
	const bool built = s_probeWorldBuilt;
	s_probeStats = {};
	s_probeWorld = emitterCaster_t();
	int checks = 0, failures = 0;
	auto check = [&](bool ok, const char *label) {
		++checks;
		if (!ok)
		{
			++failures;
			ri.Printf(PRINT_ALL, "Emitter probe FAIL: %s\n", label);
		}
	};
	{
		const vec3_t red = {2, .2f, .2f};
		const vec3_t white = {1, 1, 1};
		check(CharacterPointAttenuation(40, red, 0) == 40, "point limit disabled");
		check(CharacterPointAttenuation(.125f, red, 1) == .125f, "point limit knee");
		const float bright = CharacterPointAttenuation(4, white, 1);
		const float flash = CharacterPointAttenuation(40, white, 1);
		check(.25f < bright && bright < flash && flash < 1, "point limit preserves ordering");
		check(CharacterPointAttenuation(2, red, 1) * 2 == bright, "point limit uses peak channel");
	}
	{
		const bool previous = s_probeEmitterCollection;
		s_probeEmitterCollection = true;
		shaderStage_t reflection = {};
		reflection.active = qtrue;
		reflection.stateBits = GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE;
		reflection.rgbGen = CGEN_LIGHTING_DIFFUSE;
		check(!FogStageEmits(&reflection),
			  "scene-lit additive diffuse is not inferred as self-emission");
		reflection.rgbGen = CGEN_IDENTITY;
		reflection.alphaGen = AGEN_LIGHTING_SPECULAR;
		check(!FogStageEmits(&reflection),
			  "additive specular highlight is not inferred as self-emission");
		s_probeEmitterCollection = previous;
	}
	emitterScene_s data = {};
	data.numLights = 1;
	data.receivers[0] = 1;
	data.shadowLights[0] = 0;
	dlight_t &light = data.lights[0];
	light.areaType = DLIGHT_RECT;
	VectorSet(light.origin, 0, 0, 16);
	VectorSet(light.areaRight, 1, 0, 0);
	VectorSet(light.areaUp, 0, -1, 0);
	VectorSet(light.color, 1, .5f, .25f);
	light.halfWidth = light.halfHeight = 8;
	light.areaHalfDiagonal = sqrtf(128);
	light.radius = 512 + light.areaHalfDiagonal;
	dlight_t tiny = light;
	tiny.halfWidth = tiny.halfHeight = .5f;
	VectorSet(tiny.color, 100000, 100000, 100000);
	check(!R_EmitterShadowEligible(tiny),
		  "small emitter cannot pass shadow floor through enormous intensity");
	dlight_t dim = light;
	dim.halfWidth = dim.halfHeight = 1024;
	VectorSet(dim.color, .0001f, .0001f, .0001f);
	check(!R_EmitterShadowEligible(dim),
		  "dim emitter cannot pass shadow floor through enormous area");
	trRefEntity_t receiver = {};
	receiver.e.reType = RT_MODEL;
	AxisClear(receiver.e.axis);
	trRefdef_t scene = {};
	scene.emitterScene = &data;
	scene.entities = &receiver;
	scene.num_entities = 1;
	data.shadowCount = 1;
	light.areaDynamicShadowSlot = 40;
	float farPlane = 0;
	check(R_EmitterShadowCube(&scene, &light, &farPlane) == 40 &&
			  fabsf(farPlane - light.radius) < .001f,
		  "fog shadow lookup carries the exact current cube and depth range");
	dlight_t stale = light;
	stale.origin[0] += 8;
	check(R_EmitterShadowCube(&scene, &stale) == -1,
		  "moved source cannot borrow another pose's shadow cube");
	data.shadowCount = 0;
	light.areaDynamicShadowSlot = -1;
	auto sample = [&]() {
		EntityBlock b = {};
		R_EmitterProbeEntity(b, &scene, &receiver, 0);
		return b;
	};
	// Exercise the replacement path without requiring a real skeletal model.
	// A material and its matching automatic LTC must never contribute twice.
	{
		const int mask = r_characterLightSources->integer;
		r_characterLightSources->integer = CHAR_MATERIAL;
		data.sceneLightIndices[0] = -1;
		auto characterSample = [&]() {
			EntityBlock b = {};
			b.emitterProbeParams[3] = 1;
			R_EmitterProbeEntity(b, &scene, &receiver, 0);
			return b;
		};
		EntityBlock visible = characterSample();
		check(visible.emitterSH[3][3] > 0 && visible.emitterProbeParams[3] == 1,
			"character receives an independent material probe");
		light.areaFlags |= AREALIGHT_CHARACTER_MATERIAL;
		check(characterSample().emitterSH[3][3] == 0, "matching automatic lamp owns diffuse");
		light.areaFlags &= ~AREALIGHT_CHARACTER_MATERIAL;
		r_characterLightSources->integer = 0;
		check(characterSample().emitterSH[3][3] == 0, "source isolation disables material SH");
		data.receivers[0] = 0;
		EntityBlock fallback = characterSample();
		check(fallback.emitterProbeParams[3] == 1 && fallback.emitterProbeParams[2] == 0,
			"receiver overflow retains analytic lighting without a BSP fallback");
		data.receivers[0] = 1;
		data.sceneLightIndices[0] = 0;
		r_characterLightSources->integer = mask;
	}
	EntityBlock first = sample();
	check(first.emitterProbeParams[2] == 1 && first.emitterSH[3][3] > 0,
		  "actual packer uploads three L1 receiver probes");
	check(fabsf(first.emitterSH[4][3] - .5f * first.emitterSH[3][3]) < 1e-6f,
		  "actual packer preserves source RGB");
	light.origin[0] = 32;
	EntityBlock moved = sample();
	check(moved.emitterSH[3][0] > 0, "moving source updates packed world direction");
	light.origin[0] = 0;
	receiver.e.origin[0] = 32;
	EntityBlock receiverMoved = sample();
	check(receiverMoved.emitterSH[3][0] < 0, "moving model updates probes");
	receiver.e.origin[0] = 0;
	data.shadowCount = 1;
	const std::vector<float> wall = {-64, -64, 8, 64, -64, 8, 64,  64, 8,
									 -64, -64, 8, 64, 64,  8, -64, 64, 8};
	ProbeBuild(s_probeWorld, wall);
	s_probeStats.rays = 0;
	EntityBlock blocked = sample();
	check(blocked.emitterSH[3][3] == 0, "world geometry blocks the packed SH source");
	s_probeWorld = emitterCaster_t();
	emitterCaster_t caster;
	caster.entity = 1;
	ProbeBuild(caster, wall);
	s_probeCasters.push_back(std::move(caster));
	s_probeStats.rays = 0;
	check(sample().emitterSH[3][3] == 0, "moving brush/model geometry blocks receiver light");
	s_probeCasters[0].entity = 0;
	s_probeStats.rays = 0;
	check(sample().emitterSH[3][3] > 0,
		  "receiver geometry cannot self-occlude its own probe anchor");
	s_probeCasters[0].entity = 1;
	auto opened = wall;
	for (size_t i = 0; i < opened.size(); i += 3)
		opened[i] += 256;
	ProbeBuild(s_probeCasters[0], opened);
	s_probeStats.rays = 0;
	check(sample().emitterSH[3][3] > 0, "moving occluder away immediately restores SH light");
	r_emitterShadowMaxRays->integer = 0;
	r_emitterShadowMaxRays->value = 0;
	ProbeBuild(s_probeCasters[0], wall);
	s_probeStats.rays = 0;
	check(sample().emitterSH[3][3] > 0 && s_probeStats.rayDrops > 0,
		  "visibility budget exhaustion is explicit unshadowed fallback");
	data.shadowCount = 0;
	R_CvarFind("r_emitterLightProbesCompare")->integer = 2;
	check(sample().emitterProbeParams[2] == 0,
		  "probe Compare 2 disables the additional receiver term");
	R_CvarFind("r_emitterLightProbesCompare")->integer = 0;
	light.areaType = DLIGHT_LINE;
	VectorSet(light.areaRight, 0, 0, 1);
	VectorClear(light.areaUp);
	light.halfWidth = 8;
	light.halfHeight = 2;
	receiver.e.origin[0] = 32;
	check(sample().emitterSH[3][3] > 0, "line/tube areas work with the API's unused up vector");
	receiver.e.origin[0] = 0;

	if (tr.numModels < MAX_MOD_KNOWN)
	{
		// Exercise the actual all-family collector on a moving inline model while
		// all original fog family switches retain their own independent settings.
		void *mark = backEndData->perFrameMemory->Mark();
		world_t *originalWorld = tr.world;
		world_t world = {};
		bmodel_t worldModel = {};
		world.bmodels = &worldModel;
		tr.world = &world;
		shader_t shader = {};
		shaderStage_t stage = {};
		stage.active = qtrue;
		stage.glow = qtrue;
		stage.bundle[0].image[0] = tr.whiteImage;
		stage.rgbGen = CGEN_IDENTITY;
		shader.stages[0] = &stage;
		srfVert_t vertices[4] = {};
		const float corners[4][2] = {{-8, -4}, {8, -4}, {8, 4}, {-8, 4}};
		glIndex_t indices[6] = {0, 1, 2, 0, 2, 3};
		for (int i = 0; i < 4; ++i)
		{
			VectorSet(vertices[i].xyz, corners[i][0], corners[i][1], 16);
			VectorSet(vertices[i].normal, 0, 0, 1);
			VectorSet4(vertices[i].vertexColors[0], 1, 1, 1, 1);
		}
		srfBspSurface_t bsp = {};
		bsp.surfaceType = SF_FACE;
		bsp.numVerts = 4;
		bsp.numIndexes = 6;
		bsp.verts = vertices;
		bsp.indexes = indices;
		msurface_t surface = {};
		surface.data = (surfaceType_t *)&bsp;
		surface.shader = &shader;
		world.surfaces = &surface;
		bmodel_t brushData = {};
		brushData.worldIndex = -1;
		brushData.numSurfaces = 1;
		model_t brush = {};
		brush.type = MOD_BRUSH;
		brush.data.bmodel = &brushData;
		const int handle = tr.numModels++;
		model_t *originalModel = tr.models[handle];
		tr.models[handle] = &brush;
		trRefEntity_t door = {};
		door.e.reType = RT_MODEL;
		door.e.hModel = handle;
		AxisClear(door.e.axis);
		trRefdef_t movingScene = {};
		movingScene.entities = &door;
		movingScene.num_entities = 1;
		r_emitterShadows->integer = 1;
		r_emitterShadows->value = 1;
		R_CvarFind("r_emitterLightProbesCompare")->integer = 2;
		R_EmitterPrepareScene(&movingScene);
		check(!movingScene.emitterScene,
			  "shadow-only mode does not spend a slot on a disabled fog family");
		R_CvarFind("r_emitterLightProbesCompare")->integer = 0;
		r_emitterShadows->integer = 0;
		r_emitterShadows->value = 0;
		R_EmitterPrepareScene(&movingScene);
		check(movingScene.emitterScene && movingScene.emitterScene->numLights == 1,
			  "probe master independently collects a brush glow source");
		const float initial =
			movingScene.emitterScene ? movingScene.emitterScene->lights[0].origin[0] : 0;
		door.e.origin[0] = 64;
		R_EmitterPrepareScene(&movingScene);
		check(movingScene.emitterScene &&
				  fabsf(movingScene.emitterScene->lights[0].origin[0] - initial - 64) < .01f,
			  "moving door refreshes extracted source position in the same scene");

		{
			srfVert_t large[4];
			for (int i = 0; i < 4; ++i)
			{
				large[i] = vertices[i];
				large[i].xyz[0] = 64 + vertices[i].xyz[0] * 8;
				large[i].xyz[1] *= 8;
			}
			srfBspSurface_t largeBsp = bsp;
			largeBsp.verts = large;
			msurface_t pair[2] = {surface, surface};
			pair[1].data = (surfaceType_t *)&largeBsp;
			// The test mutates the static world in place. Rebuild the spatial
			// index just as a real map change would.
			R_ClearFogEmitterCache();
			world.surfaces = pair;
			worldModel.firstSurface = 1;
			worldModel.numSurfaces = 1;
			door.e.origin[0] = 0;
			r_emitterProbeMaxLights->integer = 1;
			R_EmitterPrepareScene(&movingScene);
			check(movingScene.emitterScene && movingScene.emitterScene->numLights == 1 &&
					  movingScene.emitterScene->lights[0].origin[0] > 32,
				  "source budget ranks area times radiance rather than brightness alone");
			r_emitterProbeMaxLights->integer = 64;
			door.e.origin[0] = 64;
			R_ClearFogEmitterCache();
			worldModel.numSurfaces = 0;
			world.surfaces = &surface;
		}
		stage.rgbGen = CGEN_WAVEFORM;
		stage.rgbWave.func = GF_SIN;
		stage.rgbWave.base = .5f;
		stage.rgbWave.amplitude = .5f;
		stage.rgbWave.frequency = 1;
		movingScene.floatTime = .25f;
		R_EmitterPrepareScene(&movingScene);
		check(movingScene.emitterScene && movingScene.emitterScene->numLights == 1,
			  "animated brush bright state reaches model probes");
		movingScene.floatTime = .75f;
		R_EmitterPrepareScene(&movingScene);
		check(!movingScene.emitterScene, "animated brush dark state removes stale source");
		R_CvarFind("r_emitterLightProbesCompare")->integer = 2;
		R_EmitterPrepareScene(&movingScene);
		check(!movingScene.emitterScene, "Compare off leaves original source path untouched");
		R_CvarFind("r_emitterLightProbesCompare")->integer = 0;

		{
			trRefdef_t areaScene = {};
			dlight_t area = light;
			area.halfWidth = area.halfHeight = 16;
			area.areaId = -1;
			area.areaFlags = AREALIGHT_TWO_SIDED | AREALIGHT_DYNAMIC;
			areaScene.num_dlights = 1;
			areaScene.dlights = &area;
			r_emitterShadows->integer = 1;
			r_emitterShadows->value = 1;
			R_EmitterPrepareScene(&areaScene);
			check(areaScene.emitterScene && areaScene.emitterScene->numLights == 1 &&
					  areaScene.emitterScene->sceneLightIndices[0] == 0,
				  "submitted area API source reaches the independent probe collector");
			check((area.areaFlags & AREALIGHT_PROBE_DIFFUSE) && areaScene.emitterScene &&
					  areaScene.emitterScene->shadowCount == 1,
				  "selected area diffuse is retired once and passes the shadow policy");
			R_CvarFind("r_emitterLightProbesCompare")->integer = 2;
			R_EmitterPrepareScene(&areaScene);
			check(!(area.areaFlags & AREALIGHT_PROBE_DIFFUSE),
				  "Compare restores original area diffuse instead of double counting");
			R_CvarFind("r_emitterLightProbesCompare")->integer = 0;
		}
				{
			mdvFrame_t frames[2] = {};
			for (int f = 0; f < 2; ++f)
			{
				VectorSet(frames[f].bounds[0], f * 20 - 2, -2, 0);
				VectorSet(frames[f].bounds[1], f * 20 + 2, 2, 8);
			}
			mdvModel_t animated = {};
			animated.numFrames = 2;
			animated.frames = frames;
			brush.type = MOD_MESH;
			brush.data.mdv[0] = &animated;
			door.e.frame = 1;
			door.e.oldframe = 0;
			door.e.backlerp = .25f;
			vec3_t anchor;
			float height;
			ProbeAnchor(door, anchor, height);
			check(fabsf(anchor[0] - 79) < .001f, "animated MD3 receiver uses interpolated current bounds");
			door.e.frame = 0;
			door.e.backlerp = 0;
			ProbeAnchor(door, anchor, height);
			check(fabsf(anchor[0] - 64) < .001f, "MD3 receiver anchor updates when its animation changes");
		}
		tr.models[handle] = originalModel;
		--tr.numModels;
		R_ClearFogEmitterCache();
		tr.world = originalWorld;
		backEndData->perFrameMemory->ResetTo(mark);
	}
	s_probeWorld = std::move(savedWorld);
	s_probeCasters = std::move(savedCasters);
	s_probeWorldBuilt = built;
	s_probeStats = savedStats;
	for (auto i = saved.rbegin(); i != saved.rend(); ++i)
	{
		i->cv->integer = i->integer;
		i->cv->value = i->value;
	}
	ri.Printf(PRINT_ALL, "Emitter receiver tests: %d checks, %d failures\n", checks, failures);
}
