void R_ClearFogL2(bool shutdown)
{
	SceneGrid::fogField.ready = false;
	if (shutdown) SceneGrid::fogField = {};
}

int R_FogL2Mode()
{
	if (!SceneGrid::fogField.ready) return 0;
	return R_FogMixActive() ? (R_FogMixGain(FogInputSh) > 0 ? (R_FogMixShOrder() == 2 ? 2 : 1) : 0) :
		r_volumetricFogL2->integer;
}

unsigned R_FogL2SupportedNodes()
{
	return SceneGrid::fogField.ready ? SceneGrid::fogField.supportedNodes : 0;
}

unsigned R_FogL2Generation()
{
	return SceneGrid::fogField.generation;
}

void RB_BindFogL2(shaderProgram_t *program, int mode)
{
	const auto &field = SceneGrid::fogField;
	const vec4_t settings = {float(mode), (r_pbrPhysical->integer ? R_PBRPhysicalToScene() : .0001f) /
		SceneGrid::FogFieldEncoding, 0, 0};
	GLSL_SetUniformVec4(program, UNIFORM_FOGL2SETTINGS, settings);
	if (!mode) return;
	const vec4_t origin = {field.origin[0], field.origin[1], field.origin[2], 1.f / field.step};
	GLSL_SetUniformVec4(program, UNIFORM_FOGL2ORIGIN, origin);
	GL_BindToTMU(field.image, TB_FOG_L2);
}

void R_BuildFogL2_f()
{
	using namespace SceneGrid;
	auto &grid = current;
	if (ri.Cmd_Argc() != 5) {
		ri.Printf(PRINT_ALL, "usage: r_vfogBuildL2 x y z step (16, 32 or 64 BSP units)\n");
		return;
	}
	if (!tr.world || !grid.view || grid.lookup.empty() || grid.occluders.boxes.empty() ||
		!R_VolumetricFroxelEnabled()) {
		ri.Printf(PRINT_ALL, "Fog L2 unavailable: a live BSP, froxel fog and validated LightScene grid/OC01 are required\n");
		return;
	}
	const int step = atoi(ri.Cmd_Argv(4));
	if (step != 16 && step != 32 && step != 64) {
		ri.Printf(PRINT_ALL, "Fog L2 unavailable: step must be 16, 32 or 64\n");
		return;
	}
	vec3_t origin;
	const int dims[] = {FogFieldWidth, FogFieldHeight, FogFieldDepth};
	for (int j = 0; j < 3; ++j) {
		const float c = atof(ri.Cmd_Argv(j + 1));
		if (!std::isfinite(c) || fabsf(c) > 1e6f) return;
		origin[j] = c - (dims[j] - 1) * step * .5f;
	}

	R_IssuePendingRenderCommands();
	GLint max3D = 0;
	qglGetIntegerv(GL_MAX_3D_TEXTURE_SIZE, &max3D);
	if (max3D < FogFieldDepth * FogFieldBands) {
		ri.Printf(PRINT_ALL, "Fog L2 unavailable: 3D texture dimension limit\n");
		return;
	}
	const auto start = std::chrono::steady_clock::now();
	const size_t cells = size_t(FogFieldWidth) * FogFieldHeight * FogFieldDepth;
	std::vector<uint16_t> atlas(cells * FogFieldBands * 4);
	const vec3_t mins = {-float(step), -float(step), -float(step)};
	const vec3_t maxs = {float(step), float(step), float(step)};
	unsigned blocked = 0, missing = 0, base = 0, refined = 0, high = 0;
	for (int z = 0; z < FogFieldDepth; ++z)
		for (int y = 0; y < FogFieldHeight; ++y)
			for (int x = 0; x < FogFieldWidth; ++x) {
				const vec3_t point = {origin[0] + step*x, origin[1] + step*y, origin[2] + step*z};
				if (!fogClearAtBuild(point, point, mins, maxs) || fogOccluderNear(grid.occluders, point, step)) {
					++blocked;
					continue;
				}
				float sh[9][3]{};
				const int support = fogCoefficients(grid, *tr.world, point, sh);
				if (!support) { ++missing; continue; }
				if (support == 2) ++refined; else ++base;
				if (z >= 3 * FogFieldDepth / 4) ++high;
				const size_t cell = (size_t(z) * FogFieldHeight + y) * FogFieldWidth + x;
				for (int band = 0; band < FogFieldBands; ++band) {
					auto *dst = &atlas[4 * (cell + band*cells)];
					for (int ch = 0; ch < 3; ++ch) dst[ch] = Rend2BakedLighting::FloatToHalf(sh[band][ch]);
					if (band == 0) dst[3] = Rend2BakedLighting::FloatToHalf(1.f);
				}
			}

	const auto prepared = std::chrono::steady_clock::now();
	if (!fogField.image)
		fogField.image = R_CreateImage3D("*lightSceneFogL2", (byte *)atlas.data(), FogFieldWidth,
			FogFieldHeight, FogFieldDepth * FogFieldBands, GL_RGBA16F);
	else {
		GL_Bind(fogField.image);
		qglTexSubImage3D(GL_TEXTURE_3D, 0, 0, 0, 0, FogFieldWidth, FogFieldHeight,
			FogFieldDepth * FogFieldBands, GL_RGBA, GL_HALF_FLOAT, atlas.data());
	}
	++fogField.generation;
	VectorCopy(origin, fogField.origin);
	fogField.step = float(step);
	fogField.supportedNodes = base + refined;
	fogField.ready = fogField.supportedNodes > 0;
	const auto end = std::chrono::steady_clock::now();
	ri.Printf(PRINT_ALL, "Fog L2 field %s dims=%dx%dx%d origin=%.0f,%.0f,%.0f step=%d "
		"base=%u refined=%u nearWall=%u missing=%u upperSupported=%u bytes=%u build=%.3fms upload=%.3fms "
		"diskInGrid=%d od02=%s source=%d explicitSunInField=0\n", tr.world->name, FogFieldWidth, FogFieldHeight,
		FogFieldDepth, origin[0], origin[1], origin[2], step, base, refined, blocked, missing, high,
		unsigned(atlas.size() * sizeof(uint16_t)), std::chrono::duration<double, std::milli>(prepared-start).count(),
		std::chrono::duration<double, std::milli>(end-prepared).count(), grid.view->directionalKind.empty() ? 0 : 1,
		grid.split.empty() ? "inactive" : "verified", grid.source);
}
