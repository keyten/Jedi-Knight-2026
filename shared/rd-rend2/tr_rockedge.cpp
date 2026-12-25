#include "tr_local.h"

namespace
{
struct RockEdgeMaterial
{
	char shader[MAX_QPATH];
	char height[MAX_QPATH];
};

std::vector<RockEdgeMaterial> materials;
image_t *field, *depth, *scene;
FBO_t *captureFbo, *sceneFbo;
int mip;
bool capturing, ready;
int captureDraws;

void SetViewRect()
{
	const viewParms_t& view = backEnd.viewParms;
	GL_SetViewportAndScissor(view.viewportX, view.viewportY, view.viewportWidth, view.viewportHeight);
}

void GetParams(vec4_t params)
{
	const viewParms_t& view = backEnd.viewParms;
	const float *proj = view.projectionMatrix;
	VectorSet4(params, (float)Com_Clampi(1, 10, r_rockEdgeWidth->integer),
		r_rockEdgeContrast->value, proj[10], proj[14]);
}

void LoadMaterials()
{
	const char *path = "render/rock_pixel_edges.txt";
	void *data = nullptr;
	if (ri.FS_ReadFile(path, &data) <= 0 || !data)
	{
		if (data)
			ri.FS_FreeFile(data);
		return;
	}

	const char *cursor = static_cast<const char *>(data);
#ifdef REND2_SP
	// ends with the scope; this runs at every renderer start and the engine
	// only has room for a few open sessions
	COM_ParseSession parseSession;
#else
	COM_BeginParseSession(path);
#endif
	while (cursor)
	{
		RockEdgeMaterial material = {};
		const char *name = COM_ParseExt(&cursor, qtrue);
		if (!name[0])
			break;
		COM_StripExtension(name, material.shader, sizeof(material.shader));
		const char *height = COM_ParseExt(&cursor, qfalse);
		if (!height[0])
			continue;
		Q_strncpyz(material.height, height, sizeof(material.height));
		materials.push_back(material);
	}
	ri.FS_FreeFile(data);
}
}

bool R_RockEdgeResources()
{
	return r_rockEdge->integer && r_ext_framebuffer_multisample->integer < 2;
}

void R_CreateRockEdgeImages(int width, int height, int hdrFormat)
{
	materials.clear();
	field = depth = scene = nullptr;
	captureFbo = sceneFbo = nullptr;
	if (!R_RockEdgeResources())
		return;
	LoadMaterials();
	mip = 5;
	while (mip && (width >> mip < 1 || height >> mip < 1))
		--mip;
	field = R_ScreenCreateMipImage("*rockEdgeField", width, height, GL_RG16F,
		GL_RG, GL_FLOAT, mip + 1, qtrue);
	depth = R_ScreenCreateImage("*rockEdgeDepth", width, height, GL_DEPTH24_STENCIL8, qfalse);
	scene = R_ScreenCreateImage("*rockEdgeScene", width, height, hdrFormat, qfalse);
}

void R_CreateRockEdgeFBOs()
{
	if (!field)
		return;
	captureFbo = R_ScreenCreateLevelFBO("_rockEdgeField", field, 0);
	FBO_Bind(captureFbo);
	qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_STENCIL_ATTACHMENT, GL_TEXTURE_2D, depth->texnum, 0);
	R_CheckFBO(captureFbo);
	sceneFbo = R_ScreenCreateLevelFBO("_rockEdgeScene", scene, 0);
}

image_t *R_RockEdgeHeight(const char *shader)
{
	if (materials.empty())
		return nullptr;
	char name[MAX_QPATH];
	COM_StripExtension(shader, name, sizeof(name));
	for (const RockEdgeMaterial& material : materials)
		if (!Q_stricmp(name, material.shader))
		{
			image_t *image = R_FindImageFile(material.height, IMGTYPE_COLORALPHA,
				IMGFLAG_MIPMAP | IMGFLAG_NOLIGHTSCALE | IMGFLAG_NO_COMPRESSION);
			if (!image)
				ri.Printf(PRINT_WARNING, "Rock edges: missing height image %s\n", material.height);
			return image;
		}
	return nullptr;
}

bool RB_RockEdgeWantsView()
{
	return captureFbo && !materials.empty() && r_rockEdgeWidth->integer > 0 &&
		R_ReliefMapping() != RELIEF_SSDM &&
		tr.renderFbo && glState.currentFBO == tr.renderFbo &&
		backEnd.viewParms.viewParmType == VPT_MAIN &&
		!(backEnd.refdef.rdflags & RDF_NOWORLDMODEL) &&
		!(backEnd.viewParms.flags & (VPF_DEPTHSHADOW | VPF_ORTHOGRAPHIC | VPF_SHADER_WARMUP)) &&
		!RB_WeatherImpactPass() && !R_SurfaceMaterialDebugActive();
}

bool RB_RockEdgeEligible(const shader_t *shader, surfaceType_t surface, int entityNum)
{
	if (!shader->rockEdgeHeight || shader->sort != SS_OPAQUE || shader->numDeforms ||
		shader->polygonOffset || shader->useDistortion || shader->depthPrepass == DEPTHPREPASS_SKIP)
		return false;
	const shaderStage_t *stage = shader->stages[0];
	if (!stage || stage->alphaTestType != ALPHA_TEST_NONE ||
		(stage->stateBits & (GLS_SRCBLEND_BITS | GLS_DSTBLEND_BITS | GLS_DEPTHTEST_DISABLE)))
		return false;
	if (entityNum == REFENTITYNUM_WORLD)
		return surface == SF_FACE || surface == SF_GRID || surface == SF_TRIANGLES ||
			surface == SF_VBO_MESH;

	const refEntity_t& entity = backEnd.refdef.entities[entityNum].e;
	return (surface == SF_MDV || surface == SF_VBO_MDVMESH) && entity.reType == RT_MODEL &&
		entity.frame == entity.oldframe &&
		!(entity.renderfx & (RF_DEPTHHACK | RF_FORCE_ENT_ALPHA | RF_DISTORTION));
}

void RB_RockEdgeBeginView()
{
	capturing = ready = false;
}

bool RB_RockEdgeCapturing() { return capturing; }
bool RB_RockEdgeReady() { return ready && !backEnd.depthFill && glState.currentFBO == tr.renderFbo; }

void RB_RockEdgeBeginCapture()
{
	FBO_FastBlit(tr.renderFbo, nullptr, captureFbo, nullptr, GL_DEPTH_BUFFER_BIT, GL_NEAREST);
	FBO_Bind(captureFbo);
	SetViewRect();
	qglColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
	GL_ResetScreenAuxWrite();
	const GLfloat zero[4] = {};
	qglClearBufferfv(GL_COLOR, 0, zero);
	captureDraws = 0;
	capturing = true;
}

void RB_RockEdgeEndCapture()
{
	capturing = false;
	ready = captureDraws != 0;
	FBO_Bind(tr.renderFbo);
	qglColorMask(!backEnd.colorMask[0], !backEnd.colorMask[1],
		!backEnd.colorMask[2], !backEnd.colorMask[3]);
	GL_ResetScreenAuxWrite();
	SetViewRect();
}

void RB_RockEdgeSetupDraw(const shader_t *shader, UniformDataWriter& uniforms, SamplerBindingsWriter& samplers)
{
	vec4_t params;
	GetParams(params);
	uniforms.SetUniformVec4(UNIFORM_SSDMPARAMS, params);
	samplers.AddStaticImage(shader->rockEdgeHeight, TB_NORMALMAP);
	++captureDraws;
}

void RB_RockEdgeComposite()
{
	ready = false;
	const int timer = RB_ScreenBeginTimer("Rock edge resolve");
	FBO_FastBlit(tr.renderFbo, nullptr, sceneFbo, nullptr, GL_COLOR_BUFFER_BIT, GL_NEAREST);
	shaderProgram_t *sp = &tr.rockEdgeCompositeShader;
	RB_ScreenBeginPass(tr.renderFbo, sp, field->width, field->height,
		GLS_DEPTHMASK_TRUE | GLS_SRCBLEND_SRC_ALPHA | GLS_DSTBLEND_ONE_MINUS_SRC_ALPHA);
	SetViewRect();

	GL_BindToTMU(field, 0);
	GL_SelectTexture(0);
	qglGenerateMipmap(GL_TEXTURE_2D);
	GL_BindToTMU(scene, 1);
	GL_BindToTMU(depth, 2);
	vec4_t params;
	GetParams(params);
	const viewParms_t& view = backEnd.viewParms;
	const vec4_t viewport = { (float)view.viewportX, (float)view.viewportY,
		(float)view.viewportWidth, (float)view.viewportHeight };
	const vec4_t control = { (float)mip, r_rockEdgeSharpness->value, 0, 0 };
	GLSL_SetUniformVec4(sp, UNIFORM_SSDMPARAMS, params);
	GLSL_SetUniformVec4(sp, UNIFORM_SSDMVIEWPORT, viewport);
	GLSL_SetUniformVec4(sp, UNIFORM_SSDMCONTROL, control);
	GL_SetScreenAuxWrite(false);
	qglColorMaski(1, GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE);
	RB_InstantTriangle();
	qglColorMaski(1, !backEnd.colorMask[0], !backEnd.colorMask[1],
		!backEnd.colorMask[2], !backEnd.colorMask[3]);
	RB_ScreenEndTimer(timer);
}
