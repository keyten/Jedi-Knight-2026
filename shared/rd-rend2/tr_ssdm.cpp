// Screen-space displacement of surface coordinates. See docs/rend2-ssdm.md.
#include "tr_local.h"

static const int SSDM_MAX_LEVELS = 6;
static bool s_resources, s_modelResources, s_capture, s_ready;
static int s_levels, s_captureDraws;
static image_t *s_field, *s_seed, *s_flatDepth, *s_hit[2];
static FBO_t *s_captureFbo, *s_fieldFbo[SSDM_MAX_LEVELS], *s_hitFbo[2][SSDM_MAX_LEVELS];
static FBO_t *s_depthFbo;
static std::unordered_map<unsigned, int> s_modelOwners;

reliefMapping_t R_ReliefMapping(void)
{
	if (r_reliefMapping->integer < 0)
		return r_parallaxMapping->integer ? RELIEF_POM : RELIEF_NORMAL;
	return (reliefMapping_t)Com_Clampi(RELIEF_NORMAL, RELIEF_SPOM, r_reliefMapping->integer);
}
qboolean R_UseParallaxMapping(void)
{
	const reliefMapping_t mode = R_ReliefMapping();
	return (qboolean)(mode == RELIEF_POM || mode == RELIEF_ADAPTIVE || mode == RELIEF_SPOM);
}
qboolean R_SSDMResourcesEnabled(void) { return (qboolean)s_resources; }
qboolean RB_SSDMCapturing(void) { return (qboolean)s_capture; }

void R_CreateSSDMImages(int width, int height)
{
	if (!tr.textureColorShader[0].program)
	{
		GLint units = 0, combinedUnits = 0, geometryComponents=0, fragmentComponents=0;
		qglGetIntegerv(GL_MAX_GEOMETRY_OUTPUT_COMPONENTS,&geometryComponents);
		qglGetIntegerv(GL_MAX_FRAGMENT_INPUT_COMPONENTS,&fragmentComponents);
		qglGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &units);
		qglGetIntegerv(GL_MAX_COMBINED_TEXTURE_IMAGE_UNITS, &combinedUnits);
		s_resources = R_ReliefMapping() == RELIEF_SSDM && r_normalMapping->integer &&
			units > TB_SSDM_COORD && geometryComponents>=96 && fragmentComponents>=96 && r_ext_framebuffer_multisample->integer < 2;
		s_modelResources = s_resources && combinedUnits > TB_SSDM_MODEL_COORD;
		if (R_ReliefMapping() == RELIEF_SSDM && !s_resources)
			ri.Printf(PRINT_WARNING, "SSDM: needs normal mapping, 19 fragment texture units, 96 geometry/fragment components and MSAA off; using normal mapping\n");
	}
	s_capture = s_ready = false;
	if (!s_resources) return;
	s_levels = Com_Clampi(1, SSDM_MAX_LEVELS, r_ssdmLevels->integer);
	while (s_levels > 1 && (width >> (s_levels-1) < 1 || height >> (s_levels-1) < 1)) --s_levels;
	s_field = R_ScreenCreateMipImage("*ssdmField", width, height, GL_RGBA32F, GL_RGBA, GL_FLOAT, s_levels, qfalse);
	s_seed=R_ScreenCreateMipImage("*ssdmSeed",Q_max(1,width/2),Q_max(1,height/2),GL_RG32F,GL_RG,GL_FLOAT,Q_max(1,s_levels-1),qfalse);
	s_flatDepth = R_CreateImage("*ssdmFlatDepth", NULL, width, height, IMGTYPE_COLORALPHA,
		IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE, GL_DEPTH24_STENCIL8);
	for (int i=0; i<2; ++i)
		s_hit[i] = R_ScreenCreateMipImage(va("*ssdmHit%d",i), width, height, GL_RGBA32F,
			GL_RGBA, GL_FLOAT, s_levels, qfalse);
}
void R_CreateSSDMFBOs(void)
{
	if (!s_resources) return;
	s_captureFbo = R_ScreenCreateLevelFBO("_ssdmCapture", s_field, 0);
	qglFramebufferTexture2D(GL_FRAMEBUFFER,GL_DEPTH_STENCIL_ATTACHMENT,GL_TEXTURE_2D,s_flatDepth->texnum,0);
	R_CheckFBO(s_captureFbo);
	for (int level=0; level<s_levels; ++level)
	{
		s_fieldFbo[level] = R_ScreenCreateLevelFBO(va("_ssdmField%d",level),s_field,level);
		if(level>0)
		{
			FBO_Bind(s_fieldFbo[level]);
			qglFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT1,GL_TEXTURE_2D,s_seed->texnum,level-1);
			const GLenum bufs[2]={GL_COLOR_ATTACHMENT0,GL_COLOR_ATTACHMENT1}; qglDrawBuffers(2,bufs);
			R_CheckFBO(s_fieldFbo[level]);
		}
		for (int i=0; i<2; ++i)
			s_hitFbo[i][level] = R_ScreenCreateLevelFBO(va("_ssdmHit%d_%d",i,level),s_hit[i],level);
	}
	// This FBO shares the final hit image but has its own writable depth.
	s_depthFbo = R_ScreenCreateLevelFBO("_ssdmDepth",s_hit[0],0);
	FBO_CreateBuffer(s_depthFbo, GL_DEPTH24_STENCIL8, 0, 0);
	R_CheckFBO(s_depthFbo);
}
qboolean RB_SSDMWantsView(void)
{
	return (qboolean)(s_resources && R_ReliefMapping() == RELIEF_SSDM && r_ssdmStrength->value>0 && !R_CompareOff(RC_SSDM) &&
		backEnd.viewParms.viewParmType==VPT_MAIN && !RB_WeatherImpactPass() && !(backEnd.refdef.rdflags & RDF_NOWORLDMODEL) &&
		!(backEnd.viewParms.flags & (VPF_DEPTHSHADOW | VPF_ORTHOGRAPHIC)));
}
void RB_SSDMBeginView(void)
{
	s_capture = s_ready = false;
	s_modelOwners.clear();
}

shaderProgram_t *RB_SSDMModelProgram(const shaderStage_t *stage)
{
	shaderProgram_t *base = &tr.lightallShader[stage->glslShaderIndex & ~LIGHTDEF_USE_PARALLAXMAP];
	shaderProgram_t *program = GLSL_GetDrawVariant(base, GLSLV_SSDM_MODEL);
	return program == base ? nullptr : program;
}

qboolean RB_SSDMEligible(const shader_t *shader, const shaderStage_t *stage, int fogNum,
	const trRefEntity_t *entity)
{
	if (!(s_resources && shader && stage && entity && !fogNum && shader->sort==SS_OPAQUE &&
		shader->numUnfoggedPasses==1 && !shader->numDeforms && !shader->useDistortion &&
		!shader->voronoiRelief && shader->depthPrepass != DEPTHPREPASS_SKIP &&
		stage->glslShaderGroup==tr.lightallShader &&
		(stage->glslShaderIndex & LIGHTDEF_USE_PARALLAXMAP) &&
		stage->alphaTestType==ALPHA_TEST_NONE &&
		!(stage->stateBits & (GLS_SRCBLEND_BITS | GLS_DSTBLEND_BITS | GLS_DEPTHTEST_DISABLE)) &&
		stage->bundle[0].tcGen==TCGEN_TEXTURE && !stage->bundle[0].numTexMods))
		return qfalse;

	const int lightType = stage->glslShaderIndex & LIGHTDEF_LIGHTTYPE_MASK;
	if (entity == &tr.worldEntity)
		return (qboolean)(lightType == LIGHTDEF_USE_LIGHTMAP || lightType == LIGHTDEF_USE_LIGHT_VERTEX);

	return (qboolean)(s_modelResources && lightType == LIGHTDEF_USE_LIGHT_VECTOR &&
		entity->e.reType == RT_MODEL && (entity->e.renderfx & RF_STATIC_MODEL) &&
		!entity->e.frame && !entity->e.oldframe && !entity->e.ghoul2 &&
		entity->plantBoneOffset < 0 && !entity->plantCutDraw && !shader->entityMergable &&
		R_GetModelByHandle(entity->e.hModel)->type == MOD_MESH &&
		RB_SSDMWantsView() && RB_SSDMModelProgram(stage));
}

static int SSDMOwner(const shader_t *shader, const trRefEntity_t *entity)
{
	if (entity == &tr.worldEntity)
		return shader->index + 1;

	// Keep the IDs exact as floats and distinguish copies of a shared material.
	const unsigned key = (unsigned)(entity - backEnd.refdef.entities) * MAX_SHADERS + shader->index;
	if (s_capture)
		return s_modelOwners.emplace(key, MAX_SHADERS + 1 + (int)s_modelOwners.size()).first->second;

	const auto owner = s_modelOwners.find(key);
	return owner != s_modelOwners.end() ? owner->second : 0;
}
void RB_SSDMSetupDraw(const shader_t *shader, const shaderStage_t *stage, int fogNum,
	UniformDataWriter& uniforms, SamplerBindingsWriter& samplers)
{
	if (!s_resources) return;
	const bool eligible = (s_capture || s_ready) && RB_SSDMWantsView() &&
		RB_SSDMEligible(shader, stage, fogNum, backEnd.currentEntity);
	const int owner = eligible ? SSDMOwner(shader, backEnd.currentEntity) : 0;
	if (s_capture && owner) ++s_captureDraws;
	const vec4_t params = { (float)owner,
		r_ssdmStrength->value, Q_min(r_ssdmMaxDisplacement->value,(float)(4 << (s_levels-1))), (float)r_ssdmDebug->integer };
	const vec4_t viewport = { (float)backEnd.viewParms.viewportX,(float)backEnd.viewParms.viewportY,
		(float)backEnd.viewParms.viewportWidth,(float)backEnd.viewParms.viewportHeight };
	const image_t *normal=stage->bundle[TB_NORMALMAP].image[0];
	const int lightType = stage->glslShaderIndex & LIGHTDEF_LIGHTTYPE_MASK;
	const vec4_t control={(float)r_ssdmSilhouette->integer,params[2],normal && normal->ssdmHeightOnly ? 1.0f : 0.0f,
		// the capture: hold recessed baked models; the colour draw: per triangle quad margin
		s_capture ? (lightType == LIGHTDEF_USE_LIGHT_VERTEX ? 1.0f : 0.0f) : (float)r_ssdmTightBounds->integer};
	uniforms.SetUniformVec4(UNIFORM_SSDMCONTROL,control);
	uniforms.SetUniformVec4(UNIFORM_SSDMPARAMS,params);
	uniforms.SetUniformVec4(UNIFORM_SSDMVIEWPORT,viewport);
	if (s_capture)
		samplers.AddStaticImage(tr.renderDepthImage, TB_SSDM_COORD);
	else if (stage->glslShaderGroup==tr.lightallShader)
	{
		if (lightType == LIGHTDEF_USE_LIGHTMAP || lightType == LIGHTDEF_USE_LIGHT_VERTEX)
		{
			samplers.AddStaticImage(s_hit[0], TB_SSDM_HIT);
			samplers.AddStaticImage(s_flatDepth, TB_SSDM_COORD);
		}
		else if (eligible && lightType == LIGHTDEF_USE_LIGHT_VECTOR)
		{
			samplers.AddStaticImage(s_hit[0], TB_SSDM_MODEL_HIT);
			samplers.AddStaticImage(s_flatDepth, TB_SSDM_MODEL_COORD);
		}
	}
}
void RB_SSDMBeginCapture(void)
{
	// Never sample the depth texture attached to the framebuffer being written.
	FBO_FastBlit(tr.renderFbo,NULL,s_captureFbo,NULL,GL_DEPTH_BUFFER_BIT,GL_NEAREST);
	FBO_Bind(s_captureFbo);
	GL_SetViewportAndScissor(backEnd.viewParms.viewportX,backEnd.viewParms.viewportY,
		backEnd.viewParms.viewportWidth,backEnd.viewParms.viewportHeight);
	qglColorMask(GL_TRUE,GL_TRUE,GL_TRUE,GL_TRUE);
	const GLfloat zero[4]={0,0,0,0};
	qglClearBufferfv(GL_COLOR,0,zero);

	// Keep renderer auxiliary colour masks consistent with the direct colour-mask change.
	GL_ResetScreenAuxWrite();
	s_captureDraws=0;
	s_capture=true;
}
void RB_SSDMEndCapture(void) { s_capture=false; }
static void SSDMPass(FBO_t *fbo, int program, int level, int state=GLS_DEPTHTEST_DISABLE)
{
	shaderProgram_t *sp=&tr.ssdmShader[program];
	RB_ScreenBeginPass(fbo,sp,fbo->width,fbo->height,state);
	const vec4_t params={(float)(program==1 && level==s_levels-1 ? -level-0.25f : level),(float)r_ssdmIterations->integer,
		(float)s_field->width,(float)s_field->height};
	const vec4_t viewport={(float)backEnd.viewParms.viewportX,(float)backEnd.viewParms.viewportY,
		(float)backEnd.viewParms.viewportWidth,(float)backEnd.viewParms.viewportHeight};
	GLSL_SetUniformVec4(sp,UNIFORM_SSDMPARAMS,params);
	GLSL_SetUniformVec4(sp,UNIFORM_SSDMVIEWPORT,viewport);
	GL_BindToTMU(s_flatDepth,3);
	const vec4_t control={(float)r_ssdmSilhouette->integer,Q_min(r_ssdmMaxDisplacement->value,(float)(4 << (s_levels-1))),0,0};
	GLSL_SetUniformVec4(sp,UNIFORM_SSDMCONTROL,control);
	RB_InstantTriangle();
}
static void SSDMRestoreColorMask(void)
{
	qglColorMask(!backEnd.colorMask[0], !backEnd.colorMask[1],
		!backEnd.colorMask[2], !backEnd.colorMask[3]);
	GL_ResetScreenAuxWrite();
}
void RB_SSDMResolve(void)
{
	if (!s_captureDraws)
	{
		SSDMRestoreColorMask();
		return;
	}
	// Restrict the sampled mip range before rendering into the next mip (GL feedback rule).
	for (int level=1; level<s_levels; ++level)
	{
		RB_ScreenSetLevelRange(s_field,0,level-1,level-1);
		if (level>1)
			RB_ScreenSetLevelRange(s_seed,2,level-2,level-2);
		else
			GL_BindToTMU(tr.whiteImage,2); // mip 0 is the destination: never bind it for sampling
		SSDMPass(s_fieldFbo[level],0,level);
	}
	RB_ScreenSetLevelRange(s_field,0,0,s_levels-1);
	RB_ScreenSetLevelRange(s_seed,2,0,Q_max(0,s_levels-2));
	// Alternating textures: no pass reads a texture attached to its draw framebuffer.
	for (int level=s_levels-1; level>=0; --level)
	{
		const int dst=level&1;
		RB_ScreenSetLevelRange(s_hit[1-dst],1,0,s_levels-1);
		GL_BindToTMU(s_field,0);
		SSDMPass(s_hitFbo[dst][level],1,level);
	}
	// Final validation and depth are a separate draw: depth test enabled against a cleared target.
	FBO_Bind(s_depthFbo);
	GL_State(GLS_DEPTHMASK_TRUE);
	qglClearDepth(1.0);
	qglClear(GL_DEPTH_BUFFER_BIT | GL_STENCIL_BUFFER_BIT);
	// Final inverse result resides in hit[0]; depth draw only reads hit[0], so detach it first.
	qglDrawBuffer(GL_NONE);
	qglReadBuffer(GL_NONE);
	qglFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,0,0);
	GL_BindToTMU(s_hit[0],1);
	SSDMPass(s_depthFbo,2,0,GLS_DEPTHMASK_TRUE);
	GL_SetViewportAndScissor(backEnd.viewParms.viewportX,backEnd.viewParms.viewportY,
		backEnd.viewParms.viewportWidth,backEnd.viewParms.viewportHeight);
	FBO_FastBlit(s_depthFbo,NULL,tr.renderFbo,NULL,GL_DEPTH_BUFFER_BIT,GL_NEAREST);
	FBO_Bind(s_depthFbo);
	qglFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,s_hit[0]->texnum,0);
	qglDrawBuffer(GL_COLOR_ATTACHMENT0);
	qglReadBuffer(GL_COLOR_ATTACHMENT0);

	if (tr.depthVelocityFbo && tr.temporalInfoUboOffset>=0)
	{
		shaderProgram_t *sp=&tr.ssdmShader[3];
		screenViewInfo_t info; RB_ScreenGetViewInfo(info);
		RB_ScreenBeginPass(tr.depthVelocityFbo,sp,tr.depthVelocityFbo->width,tr.depthVelocityFbo->height);
		const byte scene=backEndData->currentFrame->currentScene;
		RB_BindUniformBlock(backEndData->currentFrame->ubo[scene],UNIFORM_BLOCK_TEMPORAL_INFO,tr.temporalInfoUboOffset);
		const float *proj=backEnd.viewParms.projectionMatrix;
		const vec4_t projection={proj[0],proj[5],proj[10],proj[14]};
		const vec4_t offsets={proj[8],proj[9],0,0};
		GLSL_SetUniformVec4(sp,UNIFORM_SSRPROJECTION,projection);
		GLSL_SetUniformVec4(sp,UNIFORM_SSRTEXELSIZE,offsets);
		GLSL_SetUniformMatrix4x4(sp,UNIFORM_SSRWORLDTOVIEW,info.viewToWorld,1);
		GL_BindToTMU(s_hit[0],1);
		SSDMPass(tr.depthVelocityFbo,3,0);
	}
	s_ready=true;
	SSDMRestoreColorMask();
}
