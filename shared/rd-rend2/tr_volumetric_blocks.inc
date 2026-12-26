// Block work lists of the froxel fog injection (GL 4.3), part of tr_volumetric.cpp.
//
// The injection runs indirectly over the 8x8x1 blocks that have work. Skipped is
// only what no pixel can read, the frame is the one of the full grid:
//   - blocks whose froxels all come out as 0 (no medium, emission, beam or history)
//   - dynamic lights and emission behind the depth buffer. They have no history;
//     the baked light and the sun do and keep updating there
//   - the light field of r_particleLighting away from the sprites that read it
// r_volumetricFogBlocks: 0 every block, 1 skip, 2 also skip the lights of hidden
// blocks when r_ssrReflectedFog could march through them. r_vfogBlockVerify runs
// both on one frame and compares the volumes.

shaderProgram_t froxelDepthTilesShader;
shaderProgram_t froxelClassifyShader;

static const int FROXEL_BLOCK = 8;
static const uint32_t FROXEL_BLOCK_TAIL = 255;		// volumetric_inject.glsl
static const uint32_t FROXEL_BLOCK_ALL_FLAGS = 3;
enum { BLOCK_LIST_BINDING = 5, BLOCK_DEPTH_BINDING, BLOCK_SPRITE_BINDING };

static cvar_t *r_volumetricFogBlocks;

static struct
{
	GLuint list, depth, sprites;
	int width, height, depthSlices;		// blocks
	bool spritesAnywhere;				// sprites without usable bounds
	bool seeThrough;					// sprites drawn over the depth buffer
	bool verify;
	std::vector<uint32_t> spriteMask;	// bit per block, slice major
	std::vector<uint32_t> entries;
} s_blocks;

static void R_FogBlockVerify_f( void )
{
	s_blocks.verify = true;
}

static void R_FogBlocksRegister( void )
{
	r_volumetricFogBlocks = R_CvarInt("r_volumetricFogBlocks", "1", CVAR_ARCHIVE, 0, 2,
		"Froxel fog (r_gl43): skip work no pixel reads, 0 = off, 1 = same picture, 2 = also when fogged reflections may read it");
#ifdef REND2_SP
	ri.Cmd_AddCommand("r_vfogBlockVerify", R_FogBlockVerify_f);
	ri.Cmd_AddCommand("r_vfogStats", R_VolumetricStats_f);
#else
	ri.Cmd_AddCommand("r_vfogBlockVerify", R_FogBlockVerify_f, "Compare the skipped froxel fog work with the full volume");
	ri.Cmd_AddCommand("r_vfogStats", R_VolumetricStats_f, "Count the froxel fog work of the next frame");
#endif
}

static void R_FogBlocksShutdown( void )
{
	if ( r_volumetricFogBlocks )
	{
		ri.Cmd_RemoveCommand("r_vfogBlockVerify");
		ri.Cmd_RemoveCommand("r_vfogStats");
	}
	GLuint buffers[] = { s_blocks.list, s_blocks.depth, s_blocks.sprites };
	if ( s_blocks.list )
		qglDeleteBuffers(ARRAY_LEN(buffers), buffers);
	s_blocks = {};
}

static void RB_FogBlocksCreate( void )
{
	const int w = (s_vf.width + FROXEL_BLOCK - 1) / FROXEL_BLOCK;
	const int h = (s_vf.height + FROXEL_BLOCK - 1) / FROXEL_BLOCK;
	if ( s_blocks.list && w == s_blocks.width && h == s_blocks.height && s_vf.depth == s_blocks.depthSlices )
		return;
	if ( !s_blocks.list )
	{
		GLuint buffers[3];
		qglGenBuffers(3, buffers);
		s_blocks.list = buffers[0];
		s_blocks.depth = buffers[1];
		s_blocks.sprites = buffers[2];
	}
	s_blocks.width = w;
	s_blocks.height = h;
	s_blocks.depthSlices = s_vf.depth;
	const size_t blocks = size_t(w) * h * s_vf.depth;
	const auto allocate = []( GLuint buffer, size_t bytes ) {
		qglBindBuffer(GL_SHADER_STORAGE_BUFFER, buffer);
		qglBufferData(GL_SHADER_STORAGE_BUFFER, (GLsizeiptr)bytes, NULL, GL_DYNAMIC_DRAW);
	};
	allocate(s_blocks.list, (4 + blocks + size_t(w) * h) * sizeof(uint32_t));
	allocate(s_blocks.depth, size_t(w) * h * sizeof(float));
	allocate(s_blocks.sprites, (blocks + 31) / 32 * sizeof(uint32_t));
	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, 0);
}

// The blocks that the lit sprites of the view may look up (ParticleLightLookup)
static void R_FogBlocksMarkSprites( const viewParms_t *view, const trRefdef_t *refdef, const float *froxelProjection )
{
	const int w = (s_vf.width + FROXEL_BLOCK - 1) / FROXEL_BLOCK;
	const int h = (s_vf.height + FROXEL_BLOCK - 1) / FROXEL_BLOCK;
	s_blocks.spriteMask.assign((size_t(w) * h * s_vf.depth + 31) / 32, 0u);
	s_blocks.spritesAnywhere = r_particleLightingDebug->integer != 0;
	s_blocks.seeThrough = false;

	const cvar_t *motionBlur = R_CvarFind("r_fxMotionBlur");
	const cvar_t *motionBlurMax = R_CvarFind("r_fxMotionBlurMax");
	// of a pixel at distance 1
	const float pixelSize = 2.0f * Q_max(tanf(DEG2RAD(view->fovX * 0.5f)) / Q_max(view->viewportWidth, 1),
		tanf(DEG2RAD(view->fovY * 0.5f)) / Q_max(view->viewportHeight, 1));
	for ( int i = 0; i < refdef->num_entities; i++ )
	{
		const trRefEntity_t& entity = refdef->entities[i];
		if ( entity.e.renderfx & RF_NODEPTH )
			s_blocks.seeThrough = true;
		if ( !s_vf.frameParticleLight || s_blocks.spritesAnywhere )
			continue;
		const shader_t *shader = R_ParticleLightShader(entity);
		if ( !shader )
			continue;
		for ( const shaderStage_t *stage : shader->stages )
			if ( stage && stage->active && (stage->stateBits & GLS_DEPTHTEST_DISABLE) )
				s_blocks.seeThrough = true;
		// deformed: no bounds from origin and radius
		if ( shader->numDeforms > 0 )
		{
			s_blocks.spritesAnywhere = true;
			continue;
		}

		dlight_t bounds = {};
		VectorCopy(entity.e.origin, bounds.origin);
		bounds.radius = fabsf(entity.e.radius) * 1.4143f + 1.0f;	// corners of the quad
		// The streak of RB_FxMotionBlurSprite starts one radius before the origin and ends at most
		// r_fxMotionBlurMax pixels plus one radius behind it.
		if ( entity.e.reType == RT_SPRITE && (entity.e.renderfx & RF_FX_PREVPOS) &&
			motionBlur && motionBlur->integer && motionBlurMax )
			bounds.radius += motionBlurMax->value * pixelSize * Distance(entity.e.origin, view->ori.origin);
		froxelLightRange_t range = {};
		if ( !R_VolumetricLightRange(view, froxelProjection, &bounds, qfalse, 1, s_vf.width, s_vf.height, &range) )
			continue;
		// the bicubic lookup reads two froxels around, and the next slices
		const int x0 = Q_max(0, range.x0 - 2) / FROXEL_BLOCK, x1 = Q_min(s_vf.width - 1, range.x1 + 2) / FROXEL_BLOCK;
		const int y0 = Q_max(0, range.y0 - 2) / FROXEL_BLOCK, y1 = Q_min(s_vf.height - 1, range.y1 + 2) / FROXEL_BLOCK;
		const int z1 = Q_min(s_vf.depth - 1, range.z1 + 1);
		for ( int z = Q_max(0, range.z0 - 1); z <= z1; z++ )
			for ( int y = y0; y <= y1; y++ )
				for ( int x = x0; x <= x1; x++ )
				{
					const uint32_t bit = (uint32_t(z) * h + y) * w + x;
					s_blocks.spriteMask[bit >> 5] |= 1u << (bit & 31);
				}
	}
	if ( s_blocks.spritesAnywhere )
		std::fill(s_blocks.spriteMask.begin(), s_blocks.spriteMask.end(), ~0u);
}

static void RB_FogBlocksWrite( GLuint buffer, const void *data, size_t bytes )
{
	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, buffer);
	qglBufferSubData(GL_SHADER_STORAGE_BUFFER, 0, (GLsizeiptr)bytes, data);
	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, 0);
}

// every block with every flag, and the tail
static void RB_FogBlocksFullList( void )
{
	auto& entries = s_blocks.entries;
	entries.assign({ 0u, 1u, 1u, 0u });
	for ( int z = 0; z <= s_vf.depth; z++ )
		for ( int y = 0; y < s_blocks.height; y++ )
			for ( int x = 0; x < s_blocks.width; x++ )
				entries.push_back(uint32_t(x) | (uint32_t(y) << 10) |
					((z < s_vf.depth ? uint32_t(z) : FROXEL_BLOCK_TAIL) << 20) | (FROXEL_BLOCK_ALL_FLAGS << 28));
	entries[0] = uint32_t(entries.size() - 4);
	RB_FogBlocksWrite(s_blocks.list, entries.data(), entries.size() * sizeof(uint32_t));
}

static bool RB_FogBlocksWanted( void )
{
	// the debug views show the whole volume
	return r_volumetricFogBlocks && r_volumetricFogBlocks->integer > 0 && !r_volumetricFogDebug->integer &&
		froxelClassifyShader.program && froxelDepthTilesShader.program && s_vf.frozenBlock.compareSplit[3] == 0.0f;
}

// Blocks behind the depth buffer may go without their lights
static bool RB_FogBlocksCullHidden( void )
{
	const viewParms_t& view = backEnd.viewParms;
	if ( s_blocks.seeThrough || !tr.renderDepthImage || (view.targetFbo && view.targetFbo != tr.renderFbo) )
		return false;
	return r_volumetricFogBlocks->integer == 2 || !R_WaterSSRReflectedFog() || R_CompareOff(RC_SSRREFLECTEDFOG);
}

// Lists the blocks of this frame. The textures and images of the injection are bound.
static void RB_FogBlocksBuild( const std::function<void(shaderProgram_t *)>& setUniforms )
{
	const uint32_t header[4] = { 0u, 1u, 1u, 0u };
	RB_FogBlocksWrite(s_blocks.list, header, sizeof(header));
	if ( s_vf.frameParticleLight )
		RB_FogBlocksWrite(s_blocks.sprites, s_blocks.spriteMask.data(), s_blocks.spriteMask.size() * sizeof(uint32_t));
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, BLOCK_LIST_BINDING, s_blocks.list);
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, BLOCK_DEPTH_BINDING, s_blocks.depth);
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, BLOCK_SPRITE_BINDING, s_blocks.sprites);

	const bool hidden = RB_FogBlocksCullHidden();
	if ( hidden )
	{
		// the unit of u_ScreenDepthMap is the one of the history
		GL_BindToTMU(tr.renderDepthImage, TB_COLORMAP);
		GLSL_BindProgram(&froxelDepthTilesShader);
		qglDispatchCompute(s_blocks.width, s_blocks.height, 1);
		GL_BindToTMU(tr.froxelInjectImage[s_vf.current ^ 1], TB_COLORMAP);
	}
	GLSL_BindProgram(&froxelClassifyShader);
	setUniforms(&froxelClassifyShader);
	const vec4_t mode = { s_vf.frameParticleLight ? 1.0f : 0.0f, 0.0f, hidden ? 1.0f : 0.0f, 0.0f };
	GLSL_SetUniformVec4(&froxelClassifyShader, UNIFORM_PARTICLELIGHT, mode);
	qglMemoryBarrier(GL_SHADER_STORAGE_BARRIER_BIT);
	qglDispatchCompute(s_blocks.width, s_blocks.height, s_vf.depth);
	qglMemoryBarrier(GL_SHADER_STORAGE_BARRIER_BIT | GL_COMMAND_BARRIER_BIT | GL_SHADER_IMAGE_ACCESS_BARRIER_BIT);
}

static void RB_FogBlocksDispatch( void )
{
	qglBindBufferBase(GL_SHADER_STORAGE_BUFFER, BLOCK_LIST_BINDING, s_blocks.list);
	qglBindBuffer(GL_DISPATCH_INDIRECT_BUFFER, s_blocks.list);
	qglDispatchComputeIndirect(0);
	qglBindBuffer(GL_DISPATCH_INDIRECT_BUFFER, 0);
	qglMemoryBarrier(GL_TEXTURE_FETCH_BARRIER_BIT | GL_SHADER_IMAGE_ACCESS_BARRIER_BIT);
}

// r_vfogBlockVerify: the volumes of the block list against those of the full grid,
// injected with the same history, jitter and media
struct fogBlockVolumes_t
{
	std::vector<float> source, dynamic, extinction, tail, sprites;
};

static void RB_FogBlocksRead( fogBlockVolumes_t& v )
{
	qglMemoryBarrier(GL_TEXTURE_UPDATE_BARRIER_BIT | GL_BUFFER_UPDATE_BARRIER_BIT);
	const size_t columns = size_t(s_vf.width) * s_vf.height, cells = columns * s_vf.depth;
	const auto read = []( image_t *image, GLenum target, size_t count, std::vector<float>& out ) {
		if ( !image )
			return;
		out.resize(count * 4);
		GL_BindToTMU(image, TB_COLORMAP);
		qglGetTexImage(target, 0, GL_RGBA, GL_FLOAT, out.data());
	};
	read(tr.froxelInjectImage[s_vf.current], GL_TEXTURE_3D, cells, v.source);
	read(tr.froxelDynamicImage, GL_TEXTURE_3D, cells, v.dynamic);
	if ( s_vf.rgb )
		read(tr.froxelExtinctionImage[s_vf.current], GL_TEXTURE_3D, cells, v.extinction);
	read(tr.froxelTailImage, GL_TEXTURE_2D, columns, v.tail);
	if ( s_vf.frameParticleLight )
		read(tr.froxelParticleLightImage, GL_TEXTURE_3D, cells, v.sprites);
	GL_BindToTMU(tr.froxelInjectImage[s_vf.current ^ 1], TB_COLORMAP);
}

static void RB_FogBlocksReadList( std::vector<uint32_t>& entries )
{
	entries.resize(4 + size_t(s_blocks.width) * s_blocks.height * (s_vf.depth + 1));
	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, s_blocks.list);
	qglGetBufferSubData(GL_SHADER_STORAGE_BUFFER, 0, entries.size() * sizeof(uint32_t), entries.data());
	qglBindBuffer(GL_SHADER_STORAGE_BUFFER, 0);
}

static void RB_FogBlocksCompare( const fogBlockVolumes_t& list, const fogBlockVolumes_t& full,
	const std::vector<uint32_t>& entries )
{
	const size_t blocks = size_t(s_blocks.width) * s_blocks.height * s_vf.depth;
	const uint32_t unlisted = FROXEL_BLOCK_ALL_FLAGS + 1;
	std::vector<uint32_t> flags(blocks, unlisted);
	uint32_t listed = 0, lit = 0, sprites = 0;
	for ( uint32_t i = 0; i < entries[0] && 4 + i < entries.size(); i++ )
	{
		const uint32_t e = entries[4 + i], z = (e >> 20) & 255u;
		if ( z == FROXEL_BLOCK_TAIL )
			continue;
		flags[(size_t(z) * s_blocks.height + ((e >> 10) & 1023u)) * s_blocks.width + (e & 1023u)] = e >> 28;
		listed++;
		lit += (e >> 28) & 1u;
		sprites += (e >> 29) & 1u;
	}
	ri.Printf(PRINT_ALL, "FOGBLOCKS total=%u listed=%u lit=%u sprite=%u hiddenCull=%d\n", (unsigned)blocks, listed, lit,
		sprites, int(RB_FogBlocksCullHidden()));

	// which: 0 every froxel, 1 not in blocks listed without LIT, 2 only in SPRITE blocks
	const auto compare = [&]( const char *name, const std::vector<float>& a, const std::vector<float>& b, int which ) {
		size_t compared = 0, different = 0;
		float worst = 0.0f, largest = 0.0f;
		const bool tail = a.size() == size_t(s_vf.width) * s_vf.height * 4;
		for ( size_t i = 0; i < a.size() / 4; i++ )
		{
			if ( !tail )
			{
				const size_t x = i % s_vf.width, y = i / s_vf.width % s_vf.height, z = i / (size_t(s_vf.width) * s_vf.height);
				const uint32_t f = flags[(z * s_blocks.height + y / FROXEL_BLOCK) * s_blocks.width + x / FROXEL_BLOCK];
				if ( (which == 1 && !(f & (1u | unlisted))) || (which == 2 && !(f & 2u)) )
					continue;
			}
			compared++;
			bool same = true;
			for ( int c = 0; c < 4; c++ )
			{
				const float delta = fabsf(a[i * 4 + c] - b[i * 4 + c]);
				same = same && delta == 0.0f;
				worst = Q_max(worst, delta);
				largest = Q_max(largest, fabsf(b[i * 4 + c]));
			}
			different += !same;
		}
		ri.Printf(PRINT_ALL, "FOGBLOCKS %s compared=%u different=%u worst=%g largest=%g\n", name, (unsigned)compared,
			(unsigned)different, worst, largest);
	};
	compare("source", list.source, full.source, 0);
	compare("dynamic", list.dynamic, full.dynamic, 1);
	if ( !list.extinction.empty() )
		compare("extinction", list.extinction, full.extinction, 0);
	compare("tail", list.tail, full.tail, 0);
	if ( !list.sprites.empty() )
		compare("sprites", list.sprites, full.sprites, 2);
}
