// r_vfogStats: one-shot work counters of the live froxel volume.
//
// Everything is counted on the CPU from data the frame already produced: the
// resolved depth, the injected volume, the light lists and the particle bounds
// of this frame. No fog shader, uniform or pass changes, so the picture and the
// GPU timers of the other frames are untouched. The frame that runs the command
// stalls on readbacks: do not time it.
//
// Included by tr_volumetric.cpp.

#define FOG_STATS_BLOCK			8	// local size of the injection work group
#define FOG_STATS_DEPTH_MARGIN	2	// slices kept behind the farthest surface
#define FOG_STATS_TILE_BORDER	2	// froxels read by the filtered lookups around a tile

struct fogStatsParticle_t { vec3_t center; float radius, depth; };

static struct
{
	int request;			// frame of r_vfogStats, -1 = none
	int captureFrame;		// frame whose particles and liquids are held
	int emissive;
	int numParticles;
	int liquidSlices[FROXEL_MAX_SLICES];
	fogStatsParticle_t particles[MAX_REF_VOL_PARTICLES * 2];
} s_fogStats = { -1, -1 };

bool R_VolumetricStatsPending( void )
{
	return s_fogStats.request >= 0;
}

static void R_VolumetricStatsBegin( int frame )
{
	s_fogStats.captureFrame = frame;
	s_fogStats.numParticles = 0;
	s_fogStats.emissive = 0;
	Com_Memset(s_fogStats.liquidSlices, 0, sizeof(s_fogStats.liquidSlices));
}

// one uploaded FX particle: the sphere around its current and previous medium
void R_VolumetricStatsParticle( const vec3_t center, float radius, float depth, bool emissive )
{
	if ( s_fogStats.numParticles >= ARRAY_LEN(s_fogStats.particles) )
		return;
	fogStatsParticle_t *p = &s_fogStats.particles[s_fogStats.numParticles++];
	VectorCopy(center, p->center);
	p->radius = radius;
	p->depth = depth;
	s_fogStats.emissive += emissive;
}

void R_VolumetricStats_f( void )
{
	if ( !backEndData || !FogUploadCurrent() || s_vf.frozen )
	{
		ri.Printf(PRINT_ALL, "FOGSTATS unavailable: no live froxel volume (skipped=1)\n");
		return;
	}
	s_fogStats.request = backEndData->realFrameNumber;
}

// farthest view depth of every froxel column, from the depth the composite reads
static void RB_FogStatsColumnDepth( std::vector<float>& farthest )
{
	const auto &view = backEnd.viewParms;
	const auto &block = s_vf.frozenBlock;
	const int width = tr.renderDepthImage->width, height = tr.renderDepthImage->height;
	std::vector<float> depth(size_t(width) * height);
	GLint pack;
	qglGetIntegerv(GL_PACK_ALIGNMENT, &pack);
	qglPixelStorei(GL_PACK_ALIGNMENT, 4);
	// from the framebuffer: glGetTexImage of the depth texture returned zeros
	// in some views on an NVIDIA driver while the shaders read it correctly
	FBO_t *oldFbo = glState.currentFBO;
	FBO_Bind(tr.msaaResolveFbo ? tr.msaaResolveFbo : tr.renderFbo);
	qglReadPixels(0, 0, width, height, GL_DEPTH_COMPONENT, GL_FLOAT, depth.data());
	FBO_Bind(oldFbo);
	qglPixelStorei(GL_PACK_ALIGNMENT, pack);

	farthest.assign(size_t(s_vf.width) * s_vf.height, 0.0f);
	for ( int y = 0; y < view.viewportHeight; y++ )
	{
		const int py = view.viewportY + y;
		if ( py < 0 || py >= height )
			continue;
		const int cy = Q_min(int((y + 0.5f) * s_vf.height / view.viewportHeight), s_vf.height - 1);
		for ( int x = 0; x < view.viewportWidth; x++ )
		{
			const int px = view.viewportX + x;
			if ( px < 0 || px >= width )
				continue;
			// FroxelSceneWorldPosition: sky at 1, the view weapon in [0, 0.3]
			float z = depth[size_t(py) * width + px];
			float d = 1e30f;
			if ( z < 1.0f )
			{
				if ( z <= 0.3001f )
					z /= 0.3f;
				vec4_t clip = { 2.0f * (x + 0.5f) / view.viewportWidth - 1.0f,
					2.0f * (y + 0.5f) / view.viewportHeight - 1.0f, 2.0f * z - 1.0f, 1.0f }, world;
				Matrix16Transform(block.invViewProjection, clip, world);
				vec3_t delta;
				for ( int c = 0; c < 3; c++ )
					delta[c] = world[c] / world[3] - s_vf.origin[c];
				d = DotProduct(delta, s_vf.forward);
			}
			const int cx = Q_min(int((x + 0.5f) * s_vf.width / view.viewportWidth), s_vf.width - 1);
			float &column = farthest[size_t(cy) * s_vf.width + cx];
			column = Q_max(column, d);
		}
	}
}

// called after the composite: the depth is resolved and the volume is complete
static void RB_FogStats( void )
{
	const int requested = s_fogStats.request;
	if ( requested < 0 || s_fogStats.captureFrame < requested ||
		s_fogStats.captureFrame != backEndData->realFrameNumber )
		return;
	s_fogStats.request = -1;
	if ( s_vf.frozen || !s_vf.built )
		return;

	const int w = s_vf.width, h = s_vf.height, n = s_vf.depth;
	const size_t cells = size_t(w) * h * n;
	const auto &block = s_vf.frozenBlock;

	std::vector<float> farthest;
	RB_FogStatsColumnDepth(farthest);
	if ( R_HasModernFeatures(MODERN_IMAGE_LOAD_STORE) )
		qglMemoryBarrier(GL_TEXTURE_UPDATE_BARRIER_BIT | GL_BUFFER_UPDATE_BARRIER_BIT);
	std::vector<float> source(cells * 4), dynamic(cells * 4);
	GL_BindToTMU(tr.froxelInjectImage[s_vf.builtVolumeImage], TB_COLORMAP);
	qglGetTexImage(GL_TEXTURE_3D, 0, GL_RGBA, GL_FLOAT, source.data());
	GL_BindToTMU(tr.froxelDynamicImage, TB_COLORMAP);
	qglGetTexImage(GL_TEXTURE_3D, 0, GL_RGBA, GL_FLOAT, dynamic.data());

	// cluster headers: light count in the top byte
	const int tile = s_vfl.hasLights ? int(block.lightTileSize) : 0;
	const int tilesX = int(block.lightTilesX), tilesY = int(block.lightTilesY);
	std::vector<uint32_t> headers;
	if ( tile > 0 )
	{
		headers.resize(size_t(tilesX) * tilesY * n);
		qglBindBuffer(GL_TEXTURE_BUFFER, s_vfl.listBuffers[s_vfl.lightSlot]);
		qglGetBufferSubData(GL_TEXTURE_BUFFER, 0, headers.size() * sizeof(uint32_t), headers.data());
		qglBindBuffer(GL_TEXTURE_BUFFER, 0);
	}

	// the view basis: a point at view depth d is origin + d * (F + nx * R + ny * U)
	const float rx = VectorLength(block.rayRight), ry = VectorLength(block.rayUp);
	std::vector<vec3_t> local(s_fogStats.numParticles);
	for ( int i = 0; i < s_fogStats.numParticles; i++ )
	{
		vec3_t delta;
		VectorSubtract(s_fogStats.particles[i].center, s_vf.origin, delta);
		local[i][0] = s_fogStats.particles[i].depth;
		local[i][1] = DotProduct(delta, block.rayRight) / rx;
		local[i][2] = DotProduct(delta, block.rayUp) / ry;
	}

	const int bw = (w + FOG_STATS_BLOCK - 1) / FOG_STATS_BLOCK, bh = (h + FOG_STATS_BLOCK - 1) / FOG_STATS_BLOCK;
	std::vector<float> blockDepth(size_t(bw) * bh, 0.0f);
	for ( int y = 0; y < h; y++ )
		for ( int x = 0; x < w; x++ )
			for ( int by = Q_max(0, y - FOG_STATS_TILE_BORDER) / FOG_STATS_BLOCK;
				by <= Q_min(h - 1, y + FOG_STATS_TILE_BORDER) / FOG_STATS_BLOCK; by++ )
				for ( int bx = Q_max(0, x - FOG_STATS_TILE_BORDER) / FOG_STATS_BLOCK;
					bx <= Q_min(w - 1, x + FOG_STATS_TILE_BORDER) / FOG_STATS_BLOCK; bx++ )
				{
					float &d = blockDepth[size_t(by) * bw + bx];
					d = Q_max(d, farthest[size_t(y) * w + x]);
				}

	uint64_t mediumCells = 0, dynamicCells = 0, behindCells = 0, litCells = 0, lightRefs = 0, activeLightRefs = 0;
	uint64_t mediumBlocks = 0, behindBlocks = 0, behindBlocks0 = 0, activeBlocks = 0, activeLitBlocks = 0, particleBlocks = 0;
	uint64_t activeCells = 0, visibleMediumCells = 0;
	uint64_t testsSlice = 0, testsCluster = 0, testsActive = 0, liquidRefs = 0;
	int maxSlice = 0, maxCluster = 0, slicesWithMedium = 0, slicesWithParticles = 0;

	for ( int k = 0; k < n; k++ )
	{
		const float d0 = R_VolumetricSliceDistance(k, s_vf.nearZ, s_vf.farZ, n);
		const float d1 = R_VolumetricSliceDistance(k + 1, s_vf.nearZ, s_vf.farZ, n);
		const float keep = R_VolumetricSliceDistance(Q_max(0, k - FOG_STATS_DEPTH_MARGIN), s_vf.nearZ, s_vf.farZ, n);

		// the list R_VolParticlesBuild gives every cell of this slice (none in the last)
		std::vector<int> slice;
		for ( int i = 0; i < s_fogStats.numParticles && k < n - 1; i++ )
			if ( local[i][0] + s_fogStats.particles[i].radius >= d0 && local[i][0] - s_fogStats.particles[i].radius <= d1 )
				slice.push_back(i);
		maxSlice = Q_max(maxSlice, int(slice.size()));
		slicesWithParticles += !slice.empty();
		int liquids = 0;
		for ( int bits = s_fogStats.liquidSlices[k]; bits; bits &= bits - 1 )
			liquids++;
		bool sliceMedium = false;

		for ( int by = 0; by < bh; by++ )
			for ( int bx = 0; bx < bw; bx++ )
			{
				const int x0 = bx * FOG_STATS_BLOCK, x1 = Q_min(w, x0 + FOG_STATS_BLOCK);
				const int y0 = by * FOG_STATS_BLOCK, y1 = Q_min(h, y0 + FOG_STATS_BLOCK);
				const int count = (x1 - x0) * (y1 - y0);

				// sphere against the frustum of the block
				const float sides[4] = { (2.0f * x0 / w - 1.0f) * rx, (2.0f * x1 / w - 1.0f) * rx,
					(2.0f * y0 / h - 1.0f) * ry, (2.0f * y1 / h - 1.0f) * ry };
				int clustered = 0;
				for ( int i : slice )
				{
					bool inside = true;
					for ( int s = 0; s < 4 && inside; s++ )
					{
						const float distance = (local[i][1 + s / 2] - sides[s] * local[i][0]) / sqrtf(1.0f + sides[s] * sides[s]);
						inside = ((s & 1) ? -distance : distance) >= -s_fogStats.particles[i].radius;
					}
					clustered += inside;
				}
				maxCluster = Q_max(maxCluster, clustered);
				particleBlocks += clustered > 0;

				int medium = 0, lit = 0, refs = 0;
				for ( int y = y0; y < y1; y++ )
					for ( int x = x0; x < x1; x++ )
					{
						const size_t c = 4 * ((size_t(k) * h + y) * w + x);
						const bool glow = dynamic[c] > 0.0f || dynamic[c + 1] > 0.0f || dynamic[c + 2] > 0.0f;
						const bool has = source[c + 3] > 1e-7f || glow;
						medium += has;
						dynamicCells += glow;
						visibleMediumCells += has && d0 <= farthest[size_t(y) * w + x];
						if ( tile > 0 )
						{
							const int lights = int(headers[(size_t(k) * tilesY + y / tile) * tilesX + x / tile] >> 24);
							lit += lights > 0;
							refs += lights;
						}
					}

				const float seen = blockDepth[size_t(by) * bw + bx];
				const bool behind = keep > seen;
				behindBlocks += behind;
				behindBlocks0 += d0 > seen;
				behindCells += behind ? count : 0;
				mediumCells += medium;
				mediumBlocks += medium > 0;
				sliceMedium = sliceMedium || medium > 0;
				litCells += lit;
				lightRefs += refs;
				liquidRefs += uint64_t(liquids) * count;

				// the medium at the jittered position, again at the centre of lit
				// froxels, and once more for the emission
				const uint64_t evaluations = count + lit + (s_fogStats.emissive ? count : 0);
				testsSlice += evaluations * slice.size();
				testsCluster += evaluations * clustered;
				if ( medium > 0 && !behind )
				{
					activeBlocks++;
					activeLitBlocks += lit > 0;
					activeCells += count;
					activeLightRefs += refs;
					testsActive += evaluations * clustered;
				}
			}
		slicesWithMedium += sliceMedium;
	}

	float nearest = 1e30f, deepest = 0.0f;
	int sky = 0;
	for ( float d : farthest )
	{
		nearest = Q_min(nearest, d);
		if ( d >= 1e30f )
			sky++;
		else
			deepest = Q_max(deepest, d);
	}
	const uint64_t blocks = uint64_t(bw) * bh * n;
	ri.Printf(PRINT_ALL, "FOGSTATS grid=%dx%dx%d cells=%llu blocks=%llu far=%g frame=%d\n", w, h, n,
		(unsigned long long)cells, (unsigned long long)blocks, s_vf.farZ, backEndData->realFrameNumber);
	ri.Printf(PRINT_ALL, "FOGSTATS depth columns=%d sky=%d nearest=%g deepest=%g viewport=%d,%d,%dx%d zFar=%g inverseFailed=%d\n",
		w * h, sky, nearest, deepest, backEnd.viewParms.viewportX, backEnd.viewParms.viewportY,
		backEnd.viewParms.viewportWidth, backEnd.viewParms.viewportHeight, backEnd.viewParms.zFar,
		int(block.invViewProjection[0] == 1.0f && block.invViewProjection[5] == 1.0f && block.invViewProjection[15] == 1.0f));
	ri.Printf(PRINT_ALL, "FOGSTATS cells medium=%llu visibleMedium=%llu dynamic=%llu behind=%llu active=%llu lit=%llu\n",
		(unsigned long long)mediumCells, (unsigned long long)visibleMediumCells, (unsigned long long)dynamicCells,
		(unsigned long long)behindCells, (unsigned long long)activeCells, (unsigned long long)litCells);
	ri.Printf(PRINT_ALL, "FOGSTATS blocks medium=%llu behind=%llu behindNoMargin=%llu active=%llu activeLit=%llu particles=%llu slicesMedium=%d\n",
		(unsigned long long)mediumBlocks, (unsigned long long)behindBlocks, (unsigned long long)behindBlocks0,
		(unsigned long long)activeBlocks, (unsigned long long)activeLitBlocks, (unsigned long long)particleBlocks, slicesWithMedium);
	ri.Printf(PRINT_ALL, "FOGSTATS particles uploaded=%d emissive=%d slices=%d maxSlice=%d maxBlock=%d testsSlice=%llu testsBlock=%llu testsActive=%llu\n",
		s_fogStats.numParticles, s_fogStats.emissive, slicesWithParticles, maxSlice, maxCluster,
		(unsigned long long)testsSlice, (unsigned long long)testsCluster, (unsigned long long)testsActive);
	ri.Printf(PRINT_ALL, "FOGSTATS lights uploaded=%d refs=%llu activeRefs=%llu liquids=%d liquidRefs=%llu bspFogs=%d particleLight=%d\n",
		s_vfl.hasLights ? s_vfl.stats.lights : 0, (unsigned long long)lightRefs, (unsigned long long)activeLightRefs,
		s_viewLiquidCount, (unsigned long long)liquidRefs, tr.world->numfogs - 1, int(s_vf.frameParticleLight));
}
