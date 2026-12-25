#pragma once

// Block work lists of the froxel fog injection (tr_volumetric_blocks.inc)
extern shaderProgram_t froxelDepthTilesShader;	// farthest pixel of every 8x8 tile
extern shaderProgram_t froxelClassifyShader;	// blocks with work, zeros in the others

// one-shot work counters (tr_volumetric_stats.inc)
bool R_VolumetricStatsPending( void );
void R_VolumetricStatsParticle( const vec3_t center, float radius, float depth, bool emissive );
