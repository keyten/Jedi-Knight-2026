/*
===========================================================================
Copyright (C) 1999-2005 Id Software, Inc.

This file is part of Quake III Arena source code.

Quake III Arena source code is free software; you can redistribute it
and/or modify it under the terms of the GNU General Public License as
published by the Free Software Foundation; either version 2 of the License,
or (at your option) any later version.

Quake III Arena source code is distributed in the hope that it will be
useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with Quake III Arena source code; if not, write to the Free Software
Foundation, Inc., 51 Franklin St, Fifth Floor, Boston, MA  02110-1301  USA
===========================================================================
*/
#include "tr_local.h"
#include "tr_fogbeams.h"
#include "tr_weather.h"
#include "tr_lightscene_isolate.h"
#include "fx/ParticleOrder.h"
#include "tr_allocator.h"
#include "tr_lightrecon.h"
#include "tr_pbr_contract.h"
#include "glext.h"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <vector>
#include "tr_modelocclusion.h"

// r_shadowStats: backend phases of point light cube face commands
shadowSubmitProfile_t rb_shadowSubmitProfile;
static bool rb_shadowProfileActive;

static double RB_ShadowProfileUs( std::chrono::steady_clock::time_point start )
{
	return std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() - start).count();
}

backEndData_t	*backEndData;
backEndState_t	backEnd;


static float	s_flipMatrix[16] = {
	// convert from our coordinate system (looking down X)
	// to OpenGL's coordinate system (looking down -Z)
	0, 0, -1, 0,
	-1, 0, 0, 0,
	0, 1, 0, 0,
	0, 0, 0, 1
};


/*
** GL_Bind
*/
void GL_Bind( image_t *image ) {
	int texnum;

	if ( !image ) {
		ri.Printf( PRINT_WARNING, "GL_Bind: NULL image\n" );
		texnum = tr.defaultImage->texnum;
	} else {
		texnum = image->texnum;
	}

	if ( r_nobind->integer && tr.dlightImage ) {		// performance evaluation option
		texnum = tr.dlightImage->texnum;
	}

	if ( glState.currenttextures[glState.currenttmu] != texnum ) {
		if ( image ) {
			image->frameUsed = tr.frameCount;
		}
		glState.currenttextures[glState.currenttmu] = texnum;
		if (image && image->flags & IMGFLAG_CUBEMAP)
			qglBindTexture( GL_TEXTURE_CUBE_MAP, texnum );
		else if (image->flags & IMGFLAG_3D)
			qglBindTexture(GL_TEXTURE_3D, texnum);
		else if (image->flags & IMGFLAG_2D_ARRAY)
			qglBindTexture(GL_TEXTURE_2D_ARRAY, texnum);
		else if (image->flags & IMGFLAG_TEXBUFFER)
			qglBindTexture(GL_TEXTURE_BUFFER, texnum);
		else
			qglBindTexture( GL_TEXTURE_2D, texnum );
	}
}

/*
** GL_SelectTexture
*/
void GL_SelectTexture( int unit )
{
	if ( glState.currenttmu == unit )
	{
		return;
	}

	if (!(unit >= 0 && unit < MAX_TEXTURE_UNITS))
		ri.Error( ERR_DROP, "GL_SelectTexture: unit = %i", unit );

	qglActiveTexture( GL_TEXTURE0 + unit );

	glState.currenttmu = unit;
}

/*
** GL_BindToTMU
*/
void GL_BindToTMU( image_t *image, int tmu )
{
	int		texnum;

	if (!image)
		texnum = 0;
	else
		texnum = image->texnum;

	if ( glState.currenttextures[tmu] != texnum ) {
		GL_SelectTexture( tmu );
		if (image)
			image->frameUsed = tr.frameCount;
		glState.currenttextures[tmu] = texnum;

		if (image && (image->flags & IMGFLAG_CUBEMAP))
			qglBindTexture( GL_TEXTURE_CUBE_MAP, texnum );
		else if (image && (image->flags & IMGFLAG_3D))
			qglBindTexture(GL_TEXTURE_3D, texnum);
		else if (image && (image->flags & IMGFLAG_2D_ARRAY))
			qglBindTexture(GL_TEXTURE_2D_ARRAY, texnum);
		else if (image && (image->flags & IMGFLAG_TEXBUFFER))
			qglBindTexture(GL_TEXTURE_BUFFER, texnum);
		else
			qglBindTexture( GL_TEXTURE_2D, texnum );
	}
}

/*
** GL_Cull
*/
void GL_Cull( int cullType ) {
	if ( glState.faceCulling == cullType ) {
		return;
	}

	if ( backEnd.projection2D )
		cullType = CT_TWO_SIDED;

	if ( cullType == CT_TWO_SIDED )
	{
		if ( glState.faceCulling != CT_TWO_SIDED )
			qglDisable( GL_CULL_FACE );
	}
	else
	{
		qboolean cullFront = (qboolean)(cullType == CT_FRONT_SIDED);

		if ( glState.faceCulling == CT_TWO_SIDED )
			qglEnable( GL_CULL_FACE );

		qglCullFace( cullFront ? GL_FRONT : GL_BACK);
	}

	glState.faceCulling = cullType;
}

void GL_DepthRange( float min, float max )
{
	// RB_SkyPortalOccluders: every occluder fragment lands on the near plane
	if ( backEnd.skyPortalOccluders )
		min = max = 0.0f;

	if ( glState.minDepth == min && glState.maxDepth == max )
	{
		return;
	}

	qglDepthRange(min, max);
	glState.minDepth = min;
	glState.maxDepth = max;
}

/*
** GL_State
**
** This routine is responsible for setting the most commonly changed state
** in Q3.
*/
void GL_State( uint32_t stateBits )
{
	uint32_t diff = stateBits ^ glState.glStateBits;

	if ( !diff )
	{
		return;
	}

	//
	// check depthFunc bits
	//
	if ( diff & GLS_DEPTHFUNC_BITS )
	{
		if ( stateBits & GLS_DEPTHFUNC_EQUAL )
		{
			qglDepthFunc( GL_EQUAL );
		}
		else if ( stateBits & GLS_DEPTHFUNC_GREATER )
		{
			qglDepthFunc( GL_GREATER );
		}
		else if ( stateBits & GLS_DEPTHFUNC_LESS )
		{
			qglDepthFunc( GL_LESS );
		}
		else
		{
			qglDepthFunc( GL_LEQUAL );
		}
	}

	//
	// check blend bits
	//
	if ( diff & ( GLS_SRCBLEND_BITS | GLS_DSTBLEND_BITS ) )
	{
		GLenum srcFactor = GL_ONE, dstFactor = GL_ONE;

		if ( stateBits & ( GLS_SRCBLEND_BITS | GLS_DSTBLEND_BITS ) )
		{
			switch ( stateBits & GLS_SRCBLEND_BITS )
			{
			case GLS_SRCBLEND_ZERO:
				srcFactor = GL_ZERO;
				break;
			case GLS_SRCBLEND_ONE:
				srcFactor = GL_ONE;
				break;
			case GLS_SRCBLEND_DST_COLOR:
				srcFactor = GL_DST_COLOR;
				break;
			case GLS_SRCBLEND_ONE_MINUS_DST_COLOR:
				srcFactor = GL_ONE_MINUS_DST_COLOR;
				break;
			case GLS_SRCBLEND_SRC_ALPHA:
				srcFactor = GL_SRC_ALPHA;
				break;
			case GLS_SRCBLEND_ONE_MINUS_SRC_ALPHA:
				srcFactor = GL_ONE_MINUS_SRC_ALPHA;
				break;
			case GLS_SRCBLEND_DST_ALPHA:
				srcFactor = GL_DST_ALPHA;
				break;
			case GLS_SRCBLEND_ONE_MINUS_DST_ALPHA:
				srcFactor = GL_ONE_MINUS_DST_ALPHA;
				break;
			case GLS_SRCBLEND_ALPHA_SATURATE:
				srcFactor = GL_SRC_ALPHA_SATURATE;
				break;
			default:
				ri.Error( ERR_DROP, "GL_State: invalid src blend state bits" );
				break;
			}

			switch ( stateBits & GLS_DSTBLEND_BITS )
			{
			case GLS_DSTBLEND_ZERO:
				dstFactor = GL_ZERO;
				break;
			case GLS_DSTBLEND_ONE:
				dstFactor = GL_ONE;
				break;
			case GLS_DSTBLEND_SRC_COLOR:
				dstFactor = GL_SRC_COLOR;
				break;
			case GLS_DSTBLEND_ONE_MINUS_SRC_COLOR:
				dstFactor = GL_ONE_MINUS_SRC_COLOR;
				break;
			case GLS_DSTBLEND_SRC_ALPHA:
				dstFactor = GL_SRC_ALPHA;
				break;
			case GLS_DSTBLEND_ONE_MINUS_SRC_ALPHA:
				dstFactor = GL_ONE_MINUS_SRC_ALPHA;
				break;
			case GLS_DSTBLEND_DST_ALPHA:
				dstFactor = GL_DST_ALPHA;
				break;
			case GLS_DSTBLEND_ONE_MINUS_DST_ALPHA:
				dstFactor = GL_ONE_MINUS_DST_ALPHA;
				break;
			default:
				ri.Error( ERR_DROP, "GL_State: invalid dst blend state bits" );
				break;
			}

			if (!glState.blend)
			{
				qglEnable(GL_BLEND);
				glState.blend = true;
			}
			qglBlendFunc( srcFactor, dstFactor );
		}
		else
		{
			if (glState.blend)
			{
				qglDisable(GL_BLEND);
				glState.blend = false;
			}
		}
	}

	//
	// check colormasks
	//
	if ( diff & (GLS_COLORMASK_BITS | GLS_COLORMASK_BUF1))
	{
		if ( stateBits & GLS_COLORMASK_BITS )
		{
			qglColorMask( GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE );
		}
		else if ( stateBits & GLS_COLORMASK_BUF1 )
		{
			qglColorMaski(0, GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE);
			qglColorMaski(1, GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
		}
		else
		{
			qglColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
		}

		// the screen-space attachments of renderFbo are only written by the draws
		// that ask for it, see RB_SetRenderState
		GL_ResetScreenAuxWrite();
	}

	//
	// check stenciltest
	//
	if (diff & GLS_STENCILTEST_ENABLE)
	{
		if (stateBits & GLS_STENCILTEST_ENABLE)
		{
			qglEnable(GL_STENCIL_TEST);
		}
		else
		{
			qglDisable(GL_STENCIL_TEST);
		}
	}

	//
	// check depthmask
	//
	if ( diff & GLS_DEPTHMASK_TRUE )
	{
		if ( stateBits & GLS_DEPTHMASK_TRUE )
		{
			qglDepthMask( GL_TRUE );
		}
		else
		{
			qglDepthMask( GL_FALSE );
		}
	}

	if ( diff & GLS_DEPTH_CLAMP )
	{
		if ( stateBits & GLS_DEPTH_CLAMP )
		{
			qglEnable(GL_DEPTH_CLAMP);
		}
		else
		{
			qglDisable(GL_DEPTH_CLAMP);
		}
	}

	//
	// fill/line mode
	//
	if ( diff & GLS_POLYMODE_LINE )
	{
		if ( stateBits & GLS_POLYMODE_LINE )
		{
			qglPolygonMode( GL_FRONT_AND_BACK, GL_LINE );
		}
		else
		{
			qglPolygonMode( GL_FRONT_AND_BACK, GL_FILL );
		}
	}

	//
	// depthtest
	//
	if ( diff & GLS_DEPTHTEST_DISABLE )
	{
		if ( stateBits & GLS_DEPTHTEST_DISABLE )
		{
			qglDisable( GL_DEPTH_TEST );
		}
		else
		{
			qglEnable( GL_DEPTH_TEST );
		}
	}

	if ( diff & GLS_POLYGON_OFFSET_FILL )
	{
		if ( stateBits & GLS_POLYGON_OFFSET_FILL )
		{
			qglEnable( GL_POLYGON_OFFSET_FILL );
		}
		else
		{
			qglDisable( GL_POLYGON_OFFSET_FILL );
		}
	}

	glState.glStateBits = stateBits;
}

// The driver can specialize a vertex shader for the vertex-array state. Bind
// only its linked inputs, even when the batch also supplies data for other
// stages. Query once per program and keep custom array/matrix inputs intact.
static uint32_t RB_LinkedVertexInputs(shaderProgram_t *program)
{
	constexpr uint32_t cached = 1u << 31;
	static_assert(ATTR_INDEX_MAX < 31, "vertex input cache flag");
	if (program->drawAttribs & cached)
		return program->drawAttribs & ~cached;

	GLint count = 0;
	qglGetProgramiv(program->program, GL_ACTIVE_ATTRIBUTES, &count);
	uint32_t inputs = 0;
	for (GLint i = 0; i < count; ++i)
	{
		char name[128];
		GLsizei length;
		GLint size;
		GLenum type;
		qglGetActiveAttrib(program->program, i, sizeof(name), &length, &size, &type, name);
		const GLint slot = qglGetAttribLocation(program->program, name);
		if (slot < 0 && !strncmp(name, "gl_", 3))
			continue;
		if (slot < 0 || slot >= ATTR_INDEX_MAX || size != 1 ||
			(type != GL_FLOAT && type != GL_FLOAT_VEC2 && type != GL_FLOAT_VEC3 && type != GL_FLOAT_VEC4 &&
			 type != GL_INT && type != GL_INT_VEC2 && type != GL_INT_VEC3 && type != GL_INT_VEC4 &&
			 type != GL_UNSIGNED_INT && type != GL_UNSIGNED_INT_VEC2 &&
			 type != GL_UNSIGNED_INT_VEC3 && type != GL_UNSIGNED_INT_VEC4))
		{
			inputs = (1u << ATTR_INDEX_MAX) - 1;
			break;
		}
		inputs |= 1u << slot;
	}
	program->drawAttribs = inputs | cached;
	return inputs;
}

static void GL_VertexAttribPointersMasked(
		size_t numAttributes,
		vertexAttribute_t *attributes,
		uint32_t inputs )
{
	assert(attributes != nullptr || numAttributes == 0);

	uint32_t newAttribs = 0;
	for ( size_t i = 0; i < numAttributes; i++ )
	{
		const vertexAttribute_t& attrib = attributes[i];
		const uint32_t bit = 1u << attrib.index;
		if (!(inputs & bit))
			continue;
		vertexAttribute_t& currentAttrib = glState.currentVaoAttribs[attrib.index];

		newAttribs |= bit;
		if (memcmp(&currentAttrib, &attrib, sizeof(currentAttrib)) == 0)
		{
			// No change
			continue;
		}

		R_BindVBO(attrib.vbo);
		if ( attrib.integerAttribute )
		{
			qglVertexAttribIPointer(attrib.index,
				attrib.numComponents,
				attrib.type,
				attrib.stride,
				BUFFER_OFFSET(attrib.offset));
		}
		else
		{
			qglVertexAttribPointer(attrib.index,
				attrib.numComponents,
				attrib.type,
				attrib.normalize,
				attrib.stride,
				BUFFER_OFFSET(attrib.offset));
		}

		if (currentAttrib.stepRate != attrib.stepRate)
			qglVertexAttribDivisor(attrib.index, attrib.stepRate);

		currentAttrib = attrib;
	}

	uint32_t diff = newAttribs ^ glState.vertexAttribsState;
	if ( diff )
	{
		for ( int i = 0, j = 1; i < ATTR_INDEX_MAX; i++, j <<= 1 )
		{
			// FIXME: Use BitScanForward?
			if (diff & j)
			{
				if(newAttribs & j)
					qglEnableVertexAttribArray(i);
				else
					qglDisableVertexAttribArray(i);
			}
		}

		glState.vertexAttribsState = newAttribs;
	}
}

void GL_VertexAttribPointers(size_t numAttributes, vertexAttribute_t *attributes)
{
	GL_VertexAttribPointersMasked(numAttributes, attributes, ~0u);
}

void GL_DrawIndexed(
		GLenum primitiveType,
		int numIndices,
		GLenum indexType,
		size_t offset,
		int numInstances,
		int baseVertex)
{
	assert(numInstances > 0);
	qglDrawElementsInstancedBaseVertex(
			primitiveType,
			numIndices,
			indexType,
			BUFFER_OFFSET(offset),
			numInstances,
			baseVertex);
}

void GL_MultiDrawIndexed(
		GLenum primitiveType,
		int *numIndices,
		glIndex_t **offsets,
		int numDraws)
{
	assert(numDraws > 0);
	qglMultiDrawElements(
			primitiveType,
			numIndices,
			GL_INDEX_TYPE,
			(const GLvoid **)offsets,
			numDraws);
}

void GL_Draw( GLenum primitiveType, int firstVertex, int numVertices, int numInstances )
{
	assert(numInstances > 0);
	qglDrawArraysInstanced(primitiveType, firstVertex, numVertices, numInstances);
}

void GL_SetProjectionMatrix(matrix_t matrix)
{
	Matrix16Copy(matrix, glState.projection);
	Matrix16Multiply(glState.projection, glState.modelview, glState.modelviewProjection);
}

void GL_SetModelviewMatrix(matrix_t matrix)
{
	Matrix16Copy(matrix, glState.modelview);
	Matrix16Multiply(glState.projection, glState.modelview, glState.modelviewProjection);
}

void GL_SetViewportAndScissor(int viewportX, int viewportY, int viewportWidth, int viewportHeight)
{
	if (glState.viewportOrigin[0] == viewportX &&
		glState.viewportOrigin[1] == viewportY &&
		glState.viewportSize[0] == viewportWidth &&
		glState.viewportSize[1] == viewportHeight)
		return;

	qglViewport(viewportX, viewportY, viewportWidth, viewportHeight);
	qglScissor(viewportX, viewportY, viewportWidth, viewportHeight);

	glState.viewportOrigin[0] = viewportX;
	glState.viewportOrigin[1] = viewportY;
	glState.viewportSize[0] = viewportWidth;
	glState.viewportSize[1] = viewportHeight;
}

/*
================
RB_Hyperspace

A player has predicted a teleport, but hasn't arrived yet
================
*/
static void RB_Hyperspace( void ) {
	float c = ( backEnd.refdef.time & 255 ) / 255.0f;
	vec4_t v = { c, c, c, 1.0f };
	qglClearBufferfv( GL_COLOR, 0, v );
}


static void SetViewportAndScissor( void ) {
	GL_SetProjectionMatrix( backEnd.viewParms.projectionMatrix );

	// set the window clipping
	GL_SetViewportAndScissor(backEnd.viewParms.viewportX, backEnd.viewParms.viewportY,
		backEnd.viewParms.viewportWidth, backEnd.viewParms.viewportHeight);
	if (backEnd.viewParms.sunShadowScissor[2] > 0 &&
		(backEnd.viewParms.flags & VPF_SUN_STATIC_SHADOW))
	{
		const int *box = backEnd.viewParms.sunShadowScissor;
		qglScissor(box[0], box[1], box[2], box[3]);
		// Every viewport restore (including optional cloud hooks) must retain
		// the strip. Invalidate the shared viewport/scissor cache afterwards.
		glState.viewportOrigin[0] = -1;
	}
}

/*
=================
RB_BeginDrawingView

Any mirrored or portaled views have already been drawn, so prepare
to actually render the visible surfaces for this view
=================
*/
void RB_BeginDrawingView (void) {
	int clearBits = 0;
	auto profT = rb_shadowProfileActive ?
		std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point();
	auto profPhase = [&]( int phase ) {
		if ( !rb_shadowProfileActive )
			return;
		rb_shadowSubmitProfile.us[phase] += RB_ShadowProfileUs(profT);
		profT = std::chrono::steady_clock::now();
	};

	// we will need to change the projection matrix before drawing
	// 2D images again
	backEnd.projection2D = qfalse;

	// FIXME: HUGE HACK: render to the screen fbo if we've already postprocessed the frame and aren't drawing more world
	// drawing more world check is in case of double renders, such as skyportals
	FBO_t *targetFBO = backEnd.viewParms.targetFbo;
	if (backEnd.viewParms.targetFbo == NULL &&
		tr.renderFbo &&
		!(backEnd.framePostProcessed && (backEnd.refdef.rdflags & RDF_NOWORLDMODEL)))
	{
		targetFBO = tr.renderFbo;
	}
	// Blits obey the scissor test, which still describes the previous view
	// here (possibly an exposed strip). Preserve the whole requested copy.
	const qboolean sunCacheCopy = (backEnd.viewParms.flags &
		(VPF_SUN_TILE_LOAD_SHADOW | VPF_SUN_SCROLL_SHADOW | VPF_SUN_DYNAMIC_SHADOW)) ? qtrue : qfalse;
	const GLboolean sunCacheScissor = sunCacheCopy ? qglIsEnabled(GL_SCISSOR_TEST) : GL_FALSE;
	if (sunCacheCopy)
		qglDisable(GL_SCISSOR_TEST);
	if ((backEnd.viewParms.flags & VPF_SUN_TILE_LOAD_SHADOW) &&
		tr.sunShadowPageImage && tr.sunShadowPageFbo && targetFBO)
	{
		FBO_Bind(targetFBO);
		GL_State(GLS_DEFAULT);
		qglClear(GL_DEPTH_BUFFER_BIT);

		GLint unpackBuffer, unpackAlignment;
		qglGetIntegerv(GL_PIXEL_UNPACK_BUFFER_BINDING, &unpackBuffer);
		qglGetIntegerv(GL_UNPACK_ALIGNMENT, &unpackAlignment);
		qglBindBuffer(GL_PIXEL_UNPACK_BUFFER, 0);
		qglPixelStorei(GL_UNPACK_ALIGNMENT, 4);
		// GL_BindToTMU does not select an already-cached binding's unit.
		GL_SelectTexture(0);
		for (int i = 0; i < backEnd.viewParms.sunShadowTileLoadCount; ++i)
		{
			const sunShadowTileLoad_t& load = backEnd.viewParms.sunShadowTileLoads[i];
			GL_BindToTMU(tr.sunShadowPageImage, 0);
			qglTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0,
				SUN_SHADOW_DISK_TILE_SIZE, SUN_SHADOW_DISK_TILE_SIZE,
				GL_DEPTH_COMPONENT, GL_FLOAT, load.depth);
			vec4i_t srcBox = { load.srcX, load.srcY, load.width, load.height };
			vec4i_t dstBox = { load.dstX, load.dstY, load.width, load.height };
			FBO_FastBlit(tr.sunShadowPageFbo, srcBox, targetFBO, dstBox,
				GL_DEPTH_BUFFER_BIT, GL_NEAREST);
		}
		qglPixelStorei(GL_UNPACK_ALIGNMENT, unpackAlignment);
		qglBindBuffer(GL_PIXEL_UNPACK_BUFFER, unpackBuffer);
	}
	if ((backEnd.viewParms.flags & VPF_SUN_SCROLL_SHADOW) &&
		backEnd.viewParms.targetFboLayer >= 0 &&
		backEnd.viewParms.targetFboLayer < 3 &&
		backEnd.viewParms.sunShadowCacheSourceBank >= 0 &&
		backEnd.viewParms.sunShadowCacheSourceBank < 2 &&
		tr.sunShadowStaticFbo[backEnd.viewParms.sunShadowCacheSourceBank][backEnd.viewParms.targetFboLayer] &&
		targetFBO)
	{
		// Ping-pong avoids the undefined overlapping self-blit case.  Clear the
		// destination, preserve the overlap, then the one or two strip views
		// rasterize only the newly exposed area.
		FBO_Bind(targetFBO);
		GL_State(GLS_DEFAULT);
		qglClear(GL_DEPTH_BUFFER_BIT);

		const int shiftX = backEnd.viewParms.sunShadowScrollX;
		const int shiftY = backEnd.viewParms.sunShadowScrollY;
		const int copyWidth = targetFBO->width - abs(shiftX);
		const int copyHeight = targetFBO->height - abs(shiftY);
		if (copyWidth > 0 && copyHeight > 0)
		{
			vec4i_t srcBox = {
				Q_max(0, -shiftX), Q_max(0, -shiftY), copyWidth, copyHeight };
			vec4i_t dstBox = {
				Q_max(0, shiftX), Q_max(0, shiftY), copyWidth, copyHeight };
			FBO_FastBlit(
				tr.sunShadowStaticFbo[backEnd.viewParms.sunShadowCacheSourceBank][backEnd.viewParms.targetFboLayer],
				srcBox, targetFBO, dstBox, GL_DEPTH_BUFFER_BIT, GL_NEAREST);
		}
	}
	if ((backEnd.viewParms.flags & VPF_SUN_DYNAMIC_SHADOW) &&
		backEnd.viewParms.targetFboLayer >= 0 &&
		backEnd.viewParms.targetFboLayer < 3 &&
		backEnd.viewParms.sunShadowCacheBank >= 0 &&
		backEnd.viewParms.sunShadowCacheBank < 2 &&
		tr.sunShadowStaticFbo[backEnd.viewParms.sunShadowCacheBank][backEnd.viewParms.targetFboLayer] &&
		targetFBO)
	{
		// The working layer already contains the unchanged static depth. Erase
		// only last frame's dynamic footprints before drawing the current casters.
		for (int i = 0; i < backEnd.viewParms.sunShadowRestoreRectCount; ++i)
		{
			int *rect = backEnd.viewParms.sunShadowRestoreRects[i];
			if (rect[2] <= 0 || rect[3] <= 0)
				continue;
			if (qglCopyImageSubData)
				qglCopyImageSubData(
					tr.sunShadowStaticArrayImage[backEnd.viewParms.sunShadowCacheBank]->texnum, GL_TEXTURE_2D_ARRAY,
					0, rect[0], rect[1], backEnd.viewParms.targetFboLayer,
					tr.sunShadowArrayImage->texnum, GL_TEXTURE_2D_ARRAY,
					0, rect[0], rect[1], backEnd.viewParms.targetFboLayer, rect[2], rect[3], 1);
			else
				FBO_FastBlit(
					tr.sunShadowStaticFbo[backEnd.viewParms.sunShadowCacheBank][backEnd.viewParms.targetFboLayer], rect,
					targetFBO, rect, GL_DEPTH_BUFFER_BIT, GL_NEAREST);
		}
	}
	if (sunCacheScissor)
		qglEnable(GL_SCISSOR_TEST);
	FBO_Bind(targetFBO);
	if (targetFBO == tr.ltcShadowScratchFbo)
		qglFramebufferTextureLayer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
			tr.ltcShadowArrayImage->texnum, 0, backEnd.viewParms.targetFboLayer);

	//
	// set the modelview matrix for the viewer
	//
	SetViewportAndScissor();

	// ensures that depth writes are enabled for the depth clear
	GL_State( GLS_DEFAULT );
	profPhase(SHADOWPROF_BV_BIND);
	// clear relevant buffers
	clearBits = GL_DEPTH_BUFFER_BIT;

	if ( r_clear->integer )
	{
		clearBits |= GL_COLOR_BUFFER_BIT;
	}

	if ( r_measureOverdraw->integer || r_shadows->integer == 2 )
	{
		clearBits |= GL_STENCIL_BUFFER_BIT;
	}

	if ( r_fastsky->integer && !( backEnd.refdef.rdflags & RDF_NOWORLDMODEL ) )
	{
		clearBits |= GL_COLOR_BUFFER_BIT;	// FIXME: only if sky shaders have been used
#ifdef _DEBUG
		qglClearColor( 0.8f, 0.7f, 0.4f, 1.0f );	// FIXME: get color of sky
#else
		qglClearColor( 0.0f, 0.0f, 0.0f, 1.0f );	// FIXME: get color of sky
#endif
	}

	if (
#ifndef REND2_SP
		tr.refdef.rdflags & RDF_AUTOMAP ||
#endif
		(!(backEnd.refdef.rdflags & RDF_NOWORLDMODEL)))
	{
		if (tr.world && tr.world->globalFog)
		{
			const fog_t		*fog = tr.world->globalFog;

			clearBits |= GL_COLOR_BUFFER_BIT;
			qglClearColor(fog->parms.color[0], fog->parms.color[1], fog->parms.color[2], 1.0f);
		}
	}

	// dont clear color if we have a skyportal and it has been rendered
	if (tr.world && tr.world->skyboxportal == 1 && !(tr.viewParms.isSkyPortal))
		clearBits &= ~GL_COLOR_BUFFER_BIT;

	if (clearBits > 0 && !(backEnd.viewParms.flags & VPF_NOCLEAR))
		qglClear( clearBits );

	if (backEnd.viewParms.targetFbo == NULL)
	{
		// Clear the glow target
		qglClearBufferfv (GL_COLOR, 1, colorBlack);
	}
	profPhase(SHADOWPROF_BV_CLEAR);

	// screen-space reflections / GI of this view: clears their attachments
	RB_ScreenSpaceBeginView();
	// modern water surface of this view (tr_watersurface.cpp), after the SSR decision
	RB_WaterSurfaceBeginView();

	// froxel volumetric fog of this view (tr_volumetric.cpp)
	RB_VolumetricBeginView();
	// long range atmosphere (tr_atmosphere.cpp)
	backEnd.atmosphereComposited = qfalse;
	// volumetric clouds (tr_clouds.cpp)
	backEnd.cloudsComposited = qfalse;
	backEnd.cloudSunDrawn = qfalse;
	profPhase(SHADOWPROF_BV_HOOKS);

	if ( ( backEnd.refdef.rdflags & RDF_HYPERSPACE ) )
	{
		RB_Hyperspace();
		return;
	}

	if (clearBits &&
		!(backEnd.viewParms.flags & VPF_NOCLEAR) &&
		!(backEnd.viewParms.flags & VPF_DEPTHSHADOW) &&
		tr.depthVelocityFbo != nullptr)
	{
		FBO_Bind(tr.depthVelocityFbo);
		qglClearBufferfv(GL_COLOR, 0, colorBlack);
	}

	FBO_Bind(targetFBO);

	// no screen-space AO until the depth prepass of this view computes it
	backEnd.screenAoImage = tr.whiteImage;

	// we will only draw a sun if there was sky rendered in this view
	backEnd.skyRenderedThisView = qfalse;
	backEnd.skyNumber = 1;

	// clip to the plane of the portal
	if ( backEnd.viewParms.isPortal ) {
#if 0
		float	plane[4];
		double	plane2[4];

		plane[0] = backEnd.viewParms.portalPlane.normal[0];
		plane[1] = backEnd.viewParms.portalPlane.normal[1];
		plane[2] = backEnd.viewParms.portalPlane.normal[2];
		plane[3] = backEnd.viewParms.portalPlane.dist;

		plane2[0] = DotProduct (backEnd.viewParms.ori.axis[0], plane);
		plane2[1] = DotProduct (backEnd.viewParms.ori.axis[1], plane);
		plane2[2] = DotProduct (backEnd.viewParms.ori.axis[2], plane);
		plane2[3] = DotProduct (plane, backEnd.viewParms.ori.origin) - plane[3];
#endif
		GL_SetModelviewMatrix( s_flipMatrix );
	}

	if (backEnd.viewParms.flags & VPF_POINTSHADOW)
		qglPolygonOffset(r_shadowOffsetFactor->value, r_shadowOffsetUnits->value);
	else
		qglPolygonOffset(r_offsetFactor->value, r_offsetUnits->value);
}


#define	MAC_EVENT_PUMP_MSEC		5

void DrawItemSetVertexAttributes(
	DrawItem& drawItem,
	const vertexAttribute_t *attributes,
	uint32_t count,
	Allocator& allocator)
{
	drawItem.numAttributes = count;
	drawItem.attributes = ojkAllocArray<vertexAttribute_t>(allocator, count);
	if ( !drawItem.attributes )
		return;	// RB_AddDrawItem drops the item
	memcpy(
		drawItem.attributes, attributes, sizeof(*drawItem.attributes) * count);
}

void DrawItemSetSamplerBindings(
	DrawItem& drawItem,
	const SamplerBinding *bindings,
	uint32_t count,
	Allocator& allocator)
{
	drawItem.numSamplerBindings = count;
	drawItem.samplerBindings = ojkAllocArray<SamplerBinding>(allocator, count);
	if ( !drawItem.samplerBindings )
		return;
	memcpy(
		drawItem.samplerBindings,
		bindings,
		sizeof(*drawItem.samplerBindings) * count);
}

void DrawItemSetUniformBlockBindings(
	DrawItem& drawItem,
	const UniformBlockBinding *bindings,
	uint32_t count,
	Allocator& allocator)
{
	drawItem.numUniformBlockBindings = count;
	drawItem.uniformBlockBindings = ojkAllocArray<UniformBlockBinding>(
		allocator, count);
	if ( !drawItem.uniformBlockBindings )
		return;
	memcpy(
		drawItem.uniformBlockBindings,
		bindings,
		sizeof(*drawItem.uniformBlockBindings) * count);
}

UniformDataWriter::UniformDataWriter()
	: failed(false)
	, shaderProgram(nullptr)
	, scratch(scratchBuffer, sizeof(scratchBuffer), 1)
{
}

void UniformDataWriter::Start( shaderProgram_t *sp )
{
	// the uniform locations are read before the draw binds the program
	if ( !sp->program )
		GLSL_EnsureProgram(sp);
	shaderProgram = sp;
}

UniformDataWriter& UniformDataWriter::SetUniformInt( uniform_t uniform, int value )
{
	if ( shaderProgram->uniforms[uniform] == -1 )
		return *this;

	void *memory = scratch.Alloc(sizeof(UniformData) + sizeof(int));
	if ( !memory )
	{
		failed = true;
		return *this;
	}

	UniformData *header = static_cast<UniformData *>(memory);
	header->index = uniform;
	header->numElements = 1;

	int *data = reinterpret_cast<int *>(header + 1);
	*data = value;

	return *this;
}

UniformDataWriter& UniformDataWriter::SetUniformFloat( uniform_t uniform, float value )
{
	return SetUniformFloat(uniform, &value, 1);
}

UniformDataWriter& UniformDataWriter::SetUniformFloat( uniform_t uniform, float *values, size_t count )
{
	if ( shaderProgram->uniforms[uniform] == -1 )
		return *this;

	void *memory = scratch.Alloc(sizeof(UniformData) + sizeof(float)*count);
	if ( !memory )
	{
		failed = true;
		return *this;
	}

	UniformData *header = static_cast<UniformData *>(memory);
	header->index = uniform;
	header->numElements = count;
	memcpy(header + 1, values, sizeof(float) * count);

	return *this;
}

UniformDataWriter& UniformDataWriter::SetUniformVec2( uniform_t uniform, float x, float y )
{
	vec2_t values = {x, y};
	return SetUniformVec2(uniform, values);
}

UniformDataWriter& UniformDataWriter::SetUniformVec2( uniform_t uniform, const float *values, size_t count )
{
	if ( shaderProgram->uniforms[uniform] == -1 )
		return *this;

	void *memory = scratch.Alloc(sizeof(UniformData) + sizeof(vec2_t)*count);
	if ( !memory )
	{
		failed = true;
		return *this;
	}

	UniformData *header = static_cast<UniformData *>(memory);
	header->index = uniform;
	header->numElements = count;
	memcpy(header + 1, values, sizeof(vec2_t) * count);

	return *this;
}

UniformDataWriter& UniformDataWriter::SetUniformVec3( uniform_t uniform, float x, float y, float z )
{
	vec3_t values = {x, y, z};
	return SetUniformVec3(uniform, values);
}

UniformDataWriter& UniformDataWriter::SetUniformVec3( uniform_t uniform, const float *values, size_t count )
{
	if ( shaderProgram->uniforms[uniform] == -1 )
		return *this;

	void *memory = scratch.Alloc(sizeof(UniformData) + sizeof(vec3_t)*count);
	if ( !memory )
	{
		failed = true;
		return *this;
	}

	UniformData *header = static_cast<UniformData *>(memory);
	header->index = uniform;
	header->numElements = count;
	memcpy(header + 1, values, sizeof(vec3_t) * count);

	return *this;
}

UniformDataWriter& UniformDataWriter::SetUniformVec4( uniform_t uniform, float x, float y, float z, float w )
{
	vec4_t values = {x, y, z, w};
	return SetUniformVec4(uniform, values);
}

UniformDataWriter& UniformDataWriter::SetUniformVec4( uniform_t uniform, const float *values, size_t count )
{
	if ( shaderProgram->uniforms[uniform] == -1 )
		return *this;

	void *memory = scratch.Alloc(sizeof(UniformData) + sizeof(vec4_t)*count);
	if ( !memory )
	{
		failed = true;
		return *this;
	}

	UniformData *header = static_cast<UniformData *>(memory);
	header->index = uniform;
	header->numElements = count;
	memcpy(header + 1, values, sizeof(vec4_t) * count);

	return *this;
}

UniformDataWriter& UniformDataWriter::SetUniformMatrix4x3( uniform_t uniform, const float *matrix, size_t count )
{
	if ( shaderProgram->uniforms[uniform] == -1 )
		return *this;

	void *memory = scratch.Alloc(sizeof(UniformData) + sizeof(float)*12*count);
	if ( !memory )
	{
		failed = true;
		return *this;
	}

	UniformData *header = static_cast<UniformData *>(memory);
	header->index = uniform;
	header->numElements = count;
	memcpy(header + 1, matrix, sizeof(float) * 12 * count);

	return *this;
}

UniformDataWriter& UniformDataWriter::SetUniformMatrix4x4( uniform_t uniform, const float *matrix, size_t count )
{
	if ( shaderProgram->uniforms[uniform] == -1 )
		return *this;

	void *memory = scratch.Alloc(sizeof(UniformData) + sizeof(float)*16*count);
	if ( !memory )
	{
		failed = true;
		return *this;
	}

	UniformData *header = static_cast<UniformData *>(memory);
	header->index = uniform;
	header->numElements = count;
	memcpy(header + 1, matrix, sizeof(float) * 16 * count);

	return *this;
}

UniformData *UniformDataWriter::Finish( Allocator& destHeap )
{
	UniformData *endSentinel = ojkAlloc<UniformData>(scratch);
	if ( failed || !endSentinel )
	{
		return nullptr;
	}

	endSentinel->index = UNIFORM_COUNT;

	int uniformDataSize = (char *)scratch.Mark() - (char *)scratch.Base();

	// Copy scratch buffer to per-frame heap
	void *finalMemory = destHeap.Alloc(uniformDataSize);
	UniformData *result = static_cast<UniformData *>(finalMemory);
	if ( finalMemory )
		memcpy(finalMemory, scratch.Base(), uniformDataSize);
	scratch.Reset();

	failed = false;
	shaderProgram = nullptr;

	return result;
}

SamplerBindingsWriter::SamplerBindingsWriter()
	: failed(false)
	, count(0)
{
}

SamplerBindingsWriter& SamplerBindingsWriter::AddStaticImage( image_t *image, int unit )
{
	if ( count >= ARRAY_LEN(scratch) )
	{
		failed = true;
		return *this;
	}

	SamplerBinding *binding = &scratch[count];
	binding->image = image;
	binding->slot = unit;
	binding->videoMapHandle = NULL_HANDLE;
	++count;

	return *this;
}

SamplerBindingsWriter& SamplerBindingsWriter::AddAnimatedImage( textureBundle_t *bundle, int unit )
{
	int index;

	if ((r_fullbright->integer
		|| tr.refdef.doLAGoggles
		|| tr.refdef.doFullbright)
		&& bundle->isLightmap)
	{
		return AddStaticImage(tr.whiteImage, unit);
	}

	if ( bundle->isVideoMap )
	{
		SamplerBinding *binding = &scratch[count];
		if ( !binding )
		{
			failed = true;
			return *this;
		}

		binding->image = nullptr;
		binding->slot = unit;
		binding->videoMapHandle = bundle->videoMapHandle + 1;
		++count;

		return *this;
	}

	if ( bundle->numImageAnimations <= 1 )
	{
		return AddStaticImage(bundle->image[0], unit);
	}

	if (backEnd.currentEntity->e.renderfx & RF_SETANIMINDEX )
	{
		index = backEnd.currentEntity->e.skinNum;
	}
	else
	{
		// it is necessary to do this messy calc to make sure animations line up
		// exactly with waveforms of the same frequency
		index = Q_ftol( tess.shaderTime * bundle->imageAnimationSpeed * FUNCTABLE_SIZE );
		index = Q_max(0, index >> FUNCTABLE_SIZE2);
	}

	if ( bundle->oneShotAnimMap )
	{
		index = Q_min(index, bundle->numImageAnimations - 1);
	}
	else
	{
		// loop
		index %= bundle->numImageAnimations;
	}

	return AddStaticImage(bundle->image[ index ], unit);
}

SamplerBinding *SamplerBindingsWriter::Finish( Allocator& destHeap, uint32_t* numBindings )
{
	if ( failed )
	{
		return nullptr;
	}

	SamplerBinding *result = ojkAllocArray<SamplerBinding>(destHeap, count);

	if ( numBindings )
	{
		*numBindings = count;
	}

	if ( result )
		memcpy(result, scratch, sizeof(SamplerBinding)*count);
	failed = false;
	count = 0;
	return result;
}

static bool rb_particleSortView;
static uint16_t rb_particleSortLayers;
static double rb_particleSortUs;
static ParticleOrder::Entry rb_particleBatchEntry;

static bool RB_GlassBounds(const surfaceType_t *surface, vec3_t bounds[2])
{
	switch (*surface)
	{
	case SF_FACE: case SF_GRID: case SF_TRIANGLES:
	{
		const auto *bsp = reinterpret_cast<const srfBspSurface_t *>(surface);
		if (!bsp->numVerts || !bsp->verts) return false;
		ClearBounds(bounds[0], bounds[1]);
		for (int i = 0; i < bsp->numVerts; ++i)
			AddPointToBounds(bsp->verts[i].xyz, bounds[0], bounds[1]);
		return true;
	}
	case SF_VBO_MESH:
	{
		const auto *bsp = reinterpret_cast<const srfBspSurface_t *>(surface);
		VectorCopy(bsp->cullBounds[0], bounds[0]);
		VectorCopy(bsp->cullBounds[1], bounds[1]);
		return true;
	}
	case SF_MDV: case SF_VBO_MDVMESH:
	{
		const auto *mesh = *surface == SF_MDV ? reinterpret_cast<const mdvSurface_t *>(surface) :
			reinterpret_cast<const srfVBOMDVMesh_t *>(surface)->mdvSurface;
		if (!mesh->numVerts)
			return false;
		// These are the per-mesh vertex bounds computed at MD3 load, over all frames.
		VectorCopy(mesh->foliageMins, bounds[0]);
		VectorCopy(mesh->foliageMaxs, bounds[1]);
		return true;
	}
	case SF_POLY:
	{
		const auto *poly = reinterpret_cast<const srfPoly_t *>(surface);
		if (poly->numVerts < 3)
			return false;
		ClearBounds(bounds[0], bounds[1]);
		for (int i = 0; i < poly->numVerts; ++i)
			AddPointToBounds(poly->verts[i].xyz, bounds[0], bounds[1]);
		return true;
	}
	default:
		return false;
	}
}

static bool RB_GlassCoverage(const surfaceType_t *surface, int entityNum, const refEntity_t& entity, vec4i_t rect)
{
	const viewParms_t& view = backEnd.viewParms;
	constexpr int specialEntity = RF_FORCE_ENT_ALPHA | RF_RGB_TINT | RF_ALPHA_FADE |
		RF_DISINTEGRATE1 | RF_DISINTEGRATE2 | RF_DISTORTION | RF_NODEPTH;
	if (!tr.glassShader[0].program || backEnd.depthFill || backEnd.refractionFill ||
		backEnd.framePostProcessed || (backEnd.refdef.rdflags & RDF_NOWORLDMODEL) ||
		!tr.renderFbo || glState.currentFBO != tr.renderFbo || view.isPortal || view.isSkyPortal ||
		view.targetFbo || (view.flags & VPF_DEPTHSHADOW) ||
		(entity.renderfx & specialEntity) || R_SurfaceMaterialDebugActive())
		return false;

	vec3_t bounds[2];
	if (!RB_GlassBounds(surface, bounds))
		return false;

	vec4_t corners[8];
	for (int i = 0; i < 8; ++i)
	{
		const vec3_t local = { bounds[i & 1][0], bounds[(i >> 1) & 1][1], bounds[(i >> 2) & 1][2] };
		vec3_t world;
		if (entityNum == REFENTITYNUM_WORLD || *surface == SF_POLY)
			VectorCopy(local, world);
		else
		{
			VectorCopy(entity.origin, world);
			for (int axis = 0; axis < 3; ++axis)
				VectorMA(world, local[axis], entity.axis[axis], world);
		}
		vec4_t eye;
		R_TransformModelToClip(world, view.world.modelViewMatrix, view.projectionMatrix, eye, corners[i]);
	}

	vec2_t mins = { 1.0f, 1.0f }, maxs = { -1.0f, -1.0f };
	auto project = [&](const vec4_t clip) {
		if (clip[3] <= 0.0f)
			return;
		for (int axis = 0; axis < 2; ++axis)
		{
			const float ndc = clip[axis] / clip[3];
			mins[axis] = MIN(mins[axis], ndc);
			maxs[axis] = MAX(maxs[axis], ndc);
		}
	};
	for (int i = 0; i < 8; ++i)
	{
		const float nearDistance = corners[i][2] + corners[i][3];
		if (nearDistance >= 0.0f)
			project(corners[i]);
		// Clip box edges against the near plane before the perspective divide.
		for (int bit = 1; bit < 8; bit <<= 1)
		{
			if (i & bit)
				continue;
			const vec4_t& next = corners[i | bit];
			const float other = next[2] + next[3];
			if ((nearDistance < 0.0f) == (other < 0.0f))
				continue;
			const float t = nearDistance / (nearDistance - other);
			vec4_t clipped;
			for (int j = 0; j < 4; ++j)
				clipped[j] = corners[i][j] + (next[j] - corners[i][j]) * t;
			project(clipped);
		}
	}

	for (int axis = 0; axis < 2; ++axis)
	{
		mins[axis] = Com_Clamp(-1.0f, 1.0f, mins[axis]);
		maxs[axis] = Com_Clamp(-1.0f, 1.0f, maxs[axis]);
	}
	const float width = maxs[0] - mins[0];
	const float height = maxs[1] - mins[1];
	if (width <= 0.0f || height <= 0.0f || width * height * 0.25f < r_glassMinCoverage->value)
		return false;

	const int x0 = MAX(0, (int)floorf((mins[0] * 0.5f + 0.5f) * view.viewportWidth) - GLASS_SAMPLE_MARGIN);
	const int y0 = MAX(0, (int)floorf((mins[1] * 0.5f + 0.5f) * view.viewportHeight) - GLASS_SAMPLE_MARGIN);
	const int x1 = MIN(view.viewportWidth, (int)ceilf((maxs[0] * 0.5f + 0.5f) * view.viewportWidth) + GLASS_SAMPLE_MARGIN);
	const int y1 = MIN(view.viewportHeight, (int)ceilf((maxs[1] * 0.5f + 0.5f) * view.viewportHeight) + GLASS_SAMPLE_MARGIN);
	VectorSet4(rect, view.viewportX + x0, view.viewportY + y0, x1 - x0, y1 - y0);
	return true;
}

static ParticleOrder::Entry RB_SurfaceOrderEntry(const drawSurf_t& surface, int entityNum, uint32_t id)
{
	const refEntity_t& ent = entityNum == REFENTITYNUM_WORLD ? tr.worldEntity.e : backEnd.refdef.entities[entityNum].e;
	vec3_t center;
	if (*surface.surface == SF_ENTITY && R_ParticleEntity(ent))
		VectorCopy(ent.origin, center);
	else
	{
		if (!R_TransparencySort()) return {};
		switch (*surface.surface)
		{
		case SF_FACE: case SF_GRID: case SF_TRIANGLES: case SF_VBO_MESH:
			VectorCopy(((const srfBspSurface_t *)surface.surface)->cullOrigin, center);
			if (entityNum != REFENTITYNUM_WORLD)
			{
				vec3_t local; VectorCopy(center, local); VectorCopy(ent.origin, center);
				for (int j = 0; j < 3; ++j) VectorMA(center, local[j], ent.axis[j], center);
			}
			break;
		case SF_POLY:
		{
			const auto *poly = (const srfPoly_t *)surface.surface;
			if (!poly->numVerts) return {};
			VectorClear(center);
			for (int i = 0; i < poly->numVerts; ++i) VectorAdd(center, poly->verts[i].xyz, center);
			VectorScale(center, 1.0f / poly->numVerts, center);
			break;
		}
		default:
			if (entityNum == REFENTITYNUM_WORLD || ent.reType != RT_MODEL) return {};
			VectorCopy(ent.origin, center);
			break;
		}
	}
	vec3_t offset; VectorSubtract(center, backEnd.viewParms.ori.origin, offset);
	const uint32_t owner = *surface.surface == SF_ENTITY && R_ParticleEntity(ent) ?
		(uint32_t)entityNum + 1 : (0x80000000u | (id + 1));
	return {DotProduct(offset, backEnd.viewParms.ori.axis[0]), owner, 0};
}

struct Pass
{
	int maxDrawItems;
	int numDrawItems;
	DrawItem *drawItems;
	uint32_t *sortKeys;
};

static void RB_BindTextures( size_t numBindings, const SamplerBinding *bindings )
{
	for ( size_t i = 0; i < numBindings; ++i )
	{
		const SamplerBinding& binding = bindings[i];
		if ( binding.videoMapHandle )
		{
			int oldtmu = glState.currenttmu;
			GL_SelectTexture(binding.slot);
			ri.CIN_RunCinematic(binding.videoMapHandle - 1);
			ri.CIN_UploadCinematic(binding.videoMapHandle - 1);
			GL_SelectTexture(oldtmu);
		}
		else
		{
			GL_BindToTMU(binding.image, binding.slot);
		}
	}
}

static void RB_BindUniformBlocks(
	size_t numBindings,
	const UniformBlockBinding *bindings)
{
	for (size_t i = 0; i < numBindings; ++i)
	{
		const UniformBlockBinding& binding = bindings[i];
        // Sprite depth/colour permutations do not all use TemporalInfo (and
        // its offset can be the unsigned -1 sentinel). Do not bind unused
        // blocks: an invalid offset otherwise poisons the next GL dispatch.
        if (glState.currentProgram && !(glState.currentProgram->uniformBlocks & (1u << binding.block)))
            continue;
		if (binding.offset == (size_t)-1)
			RB_BindUniformBlock(binding.ubo, binding.block, 0);
		else
			RB_BindUniformBlock(binding.ubo, binding.block, binding.offset);
	}
}

static void RB_SetRenderState(const RenderState& renderState)
{
	GL_Cull(renderState.cullType);
	GL_State(renderState.stateBits);
	GL_SetScreenAuxWrite(renderState.screenAux);
	GL_DepthRange(
		renderState.depthRange.minDepth,
		renderState.depthRange.maxDepth);

	if (renderState.transformFeedback)
	{
		qglEnable(GL_RASTERIZER_DISCARD);
		qglBeginTransformFeedback(GL_POINTS);
	}
}

static void RB_BindTransformFeedbackBuffer(const bufferBinding_t& binding)
{
	if (memcmp(&glState.currentXFBBO, &binding, sizeof(binding)) != 0)
	{
		if (binding.buffer != 0)
			qglBindBufferRange(
				GL_TRANSFORM_FEEDBACK_BUFFER,
				0,
				binding.buffer,
				binding.offset,
				binding.size);
		else
			qglBindBufferBase(GL_TRANSFORM_FEEDBACK_BUFFER, 0, 0);

		glState.currentXFBBO = binding;
	}
}

static void RB_ExecuteDrawCommand(const DrawCommand& draw)
{
	const bool traceDraw = r_speeds->integer == 101;
	const int drawStart = traceDraw ? ri.Milliseconds() : 0;
	switch ( draw.type )
	{
		case DRAW_COMMAND_MULTI_INDEXED:
		{
			GL_MultiDrawIndexed(draw.primitiveType,
				draw.params.multiIndexed.numIndices,
				draw.params.multiIndexed.firstIndices,
				draw.params.multiIndexed.numDraws);
			break;
		}

		case DRAW_COMMAND_INDEXED:
		{
			GL_DrawIndexed(draw.primitiveType,
				draw.params.indexed.numIndices,
				draw.params.indexed.indexType,
				draw.params.indexed.firstIndex,
				draw.numInstances,
				draw.params.indexed.baseVertex);
			break;
		}

		case DRAW_COMMAND_INDEXED_INDIRECT:
		{
			qglBindBuffer(GL_DRAW_INDIRECT_BUFFER, draw.params.indirect.buffer);
			qglDrawElementsIndirect(draw.primitiveType, draw.params.indirect.indexType,
				(const void *)draw.params.indirect.offset);
			qglBindBuffer(GL_DRAW_INDIRECT_BUFFER, 0);
			break;
		}

		case DRAW_COMMAND_ARRAYS_INDIRECT:
		{
			qglBindBuffer(GL_DRAW_INDIRECT_BUFFER, draw.params.indirect.buffer);
			qglDrawArraysIndirect(draw.primitiveType, (const void *)draw.params.indirect.offset);
			qglBindBuffer(GL_DRAW_INDIRECT_BUFFER, 0);
			break;
		}

		case DRAW_COMMAND_ARRAYS:
		{
			GL_Draw(
				draw.primitiveType,
				draw.params.arrays.firstVertex,
				draw.params.arrays.numVertices,
				draw.numInstances);
			break;
		}

		default:
		{
			assert(!"Invalid or unhandled draw type");
			break;
		}
	}
	if (traceDraw)
	{
		const int elapsed = ri.Milliseconds() - drawStart;
		if (elapsed >= 30)
			ri.Printf(PRINT_ALL, "Runtime draw: frame %d program %s attributes %x took %d ms\n",
				backEndData->realFrameNumber,
				glState.currentProgram && glState.currentProgram->name ? glState.currentProgram->name : "-",
				glState.vertexAttribsState, elapsed);
	}
}

bool RB_GlassPrepareCopy()
{
	if (tr.glassSceneImage)
		return tr.glassCopyFbo != nullptr;

	FBO_t *source = glState.currentFBO;
	const int width = source->width;
	const int height = source->height;
	tr.glassSceneImage = R_ScreenCreateImage("*glassScene", width, height, tr.renderImage->internalFormat, qtrue);
	tr.glassDepthImage = R_ScreenCreateImage("*glassDepth", width, height, GL_DEPTH24_STENCIL8, qfalse);
	FBO_t *copy = FBO_Create("_glassCopy", width, height);
	FBO_Bind(copy);
	FBO_AttachTextureImage(tr.glassSceneImage, 0);
	qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_STENCIL_ATTACHMENT, GL_TEXTURE_2D, tr.glassDepthImage->texnum, 0);
	qglDrawBuffer(GL_COLOR_ATTACHMENT0);
	if (R_CheckFBO(copy))
		tr.glassCopyFbo = copy;
	FBO_Bind(source);
	return tr.glassCopyFbo != nullptr;
}

static void RB_GlassCopyScene(const int *rect)
{
	FBO_t *source = glState.currentFBO;
	const viewParms_t& view = backEnd.viewParms;
	const int timer = RB_ScreenBeginTimer("Glass scene copy");
	// Blits honor the scissor. The rectangle includes the maximum tap offset.
	GL_CompareScissor(rect[0], rect[1], rect[2], rect[3]);
	FBO_FastBlitIndexed(source, tr.glassCopyFbo, 0, 0, GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT, GL_NEAREST);
	FBO_Bind(source);
	GL_SetViewportAndScissor(view.viewportX, view.viewportY, view.viewportWidth, view.viewportHeight);
	RB_ScreenEndTimer(timer);
}

static void RB_DrawItems(
	int numDrawItems,
	const DrawItem *drawItems,
	uint32_t *drawOrder, bool waterReflection = false)
{
	// Weather update and render items are sorted into separate runs. Time the
	// actual GPU submissions here, rather than their construction in
	// RB_SurfaceWeather.
	int spriteTimer = -1;
	bool timedSprites = false;
	std::vector<DrawItem> md3Prepared;
	RB_Md3InstancePrepare(numDrawItems, drawItems, drawOrder, md3Prepared);
	int weatherTimer = -1;
	shaderProgram_t *timedWeatherProgram = nullptr;
	for ( int i = 0; i < numDrawItems; ++i )
	{
		const DrawItem& drawItem = md3Prepared.empty() ? drawItems[drawOrder[i]] : md3Prepared[i];
		if (drawItem.md3InstanceEntity && drawItem.draw.numInstances == 0) continue;
		const bool waterProgram = (uintptr_t)drawItem.program >= (uintptr_t)tr.waterSurfaceShader &&
			(uintptr_t)drawItem.program < (uintptr_t)(tr.waterSurfaceShader + WATERDEF_COUNT);
		if (waterReflection && (!waterProgram || drawItem.renderState.waterNoReflection))
			continue;
		if (drawItem.renderState.surfaceSprite != timedSprites)
		{
			RB_ScreenEndTimer(spriteTimer);
			timedSprites = drawItem.renderState.surfaceSprite;
			spriteTimer = timedSprites ? RB_ScreenBeginTimer("Surface sprites") : -1;
		}
		shaderProgram_t *weatherProgram =
			drawItem.program == &tr.weatherUpdateSplashShader ? &tr.weatherUpdateShader :
			drawItem.program == &tr.weatherSplashSurfaceShader ? &tr.weatherSplashShader :
			(drawItem.program == &tr.weatherUpdateShader ||
			 drawItem.program == &tr.weatherShader ||
			 drawItem.program == &tr.weatherSplashShader) ? drawItem.program : nullptr;
		if (weatherProgram != timedWeatherProgram)
		{
#ifdef REND2_SP
			if (timedWeatherProgram == &tr.weatherShader || timedWeatherProgram == &tr.weatherSplashShader)
				RB_RainLightingStats(false, timedWeatherProgram == &tr.weatherSplashShader);
#endif
			RB_ScreenEndTimer(weatherTimer);
			if (timedWeatherProgram == &tr.weatherSplashShader)
				RB_RainSplashQuery(false);
			weatherTimer = weatherProgram == &tr.weatherUpdateShader ?
				RB_ScreenBeginTimer("Weather simulation") :
				weatherProgram == &tr.weatherShader ?
				RB_ScreenBeginTimer("Weather draw") :
				weatherProgram == &tr.weatherSplashShader ?
				RB_ScreenBeginTimer("Weather splashes") : -1;
			if (weatherProgram == &tr.weatherSplashShader)
				RB_RainSplashQuery(true);
#ifdef REND2_SP
			if (weatherProgram == &tr.weatherShader || weatherProgram == &tr.weatherSplashShader)
				RB_RainLightingStats(true, weatherProgram == &tr.weatherSplashShader);
#endif
			timedWeatherProgram = weatherProgram;
		}

		const bool glassDraw = drawItem.program == &tr.glassShader[0] || drawItem.program == &tr.glassShader[1];
		const int glassTimer = glassDraw ? RB_ScreenBeginTimer("Glass optics") : -1;
		if (drawItem.glassCopyRect)
			RB_GlassCopyScene(drawItem.glassCopyRect);

		if (drawItem.ibo != nullptr)
			R_BindIBO(drawItem.ibo);

		// the reflection prepass may have a program of its own (r_waterSSROptimize)
		shaderProgram_t *program = waterReflection ?
			RB_WaterSurfaceReflectionProgram(drawItem.program) : drawItem.program;
		// Registration prepares these optional programs. A late shader or a
		// debug rebuild can use the original program's zero-light fast path.
		const bool warmingShaders = (backEnd.viewParms.flags & VPF_SHADER_WARMUP) != 0;
		const bool noLocalLights = warmingShaders ?
			(backEnd.viewParms.flags & VPF_SHADER_WARMUP_SPECIALIZED) != 0 : drawItem.noLocalLights;
		if (noLocalLights && r_lightallSpecialize->integer && !waterReflection)
		{
			shaderProgram_t *specialized = program->variants[GLSLV_NO_LOCAL_LIGHTS];
			// A linked program can still trigger driver work on its first draw.
			// Keep optional cold variants out of gameplay.
			if (specialized && specialized->program &&
				(warmingShaders || specialized->drawAttribs))
				program = specialized;
		}
		GLSL_BindProgram(program);

		// Track the actual program selected for this draw, including variants.
		GL_VertexAttribPointersMasked(drawItem.numAttributes, drawItem.attributes, RB_LinkedVertexInputs(program));
		RB_BindTextures(drawItem.numSamplerBindings, drawItem.samplerBindings);
		RB_BindUniformBlocks(
			drawItem.numUniformBlockBindings,
			drawItem.uniformBlockBindings);
		RB_BindTransformFeedbackBuffer(drawItem.transformFeedbackBuffer);

		GLSL_SetUniforms(program, drawItem.uniformData);

		RenderState state = drawItem.renderState;
		if (waterProgram)
		{
			RB_WaterSurfaceBindReflection(program, (qboolean)waterReflection);
			state.screenAux = waterReflection;
		}
		RB_SetRenderState(state);
		if (drawItem.renderState.waterLegacyClip)
			RB_WaterSurfaceLegacyScissor(qtrue);
		if (drawItem.renderState.phongCompareSide)
		{
			const viewParms_t& view = backEnd.viewParms;
			const int split = Com_Clampi(view.viewportX, view.viewportX + view.viewportWidth,
				(int)backEnd.refdef.compareSplitX);
			const bool left = drawItem.renderState.phongCompareSide == 1;
			GL_CompareScissor(left ? view.viewportX : split, view.viewportY,
				left ? split - view.viewportX : view.viewportX + view.viewportWidth - split,
				view.viewportHeight);
		}

		ModelOcclusionQuery *modelQuery = drawItem.modelOcclusion && RB_ModelOcclusionDrawCompatible(drawItem) ?
			&rb_modelQueries[drawItem.modelOcclusion - 1] : nullptr;
		const bool queryDepth = modelQuery && backEnd.depthFill && modelQuery->depthItems == 1 &&
			!(drawItem.renderState.stateBits & GLS_DEPTHFUNC_BITS);
		const bool conditional = r_modelOcclusion->integer == 1 && modelQuery && !backEnd.depthFill &&
			modelQuery->pending && modelQuery->depthItems == 1;
		if (queryDepth) qglBeginQuery(GL_SAMPLES_PASSED, modelQuery->name);
		bool modelQueryReady = false;
		if (conditional)
		{
			// A zero result alone does not prove a NO_WAIT draw was skipped:
			// unresolved conditions may draw. Count only the confirmed lower bound.
			if (r_modelOcclusionDebug->integer)
			{
				GLint available = 0;
				qglGetQueryObjectiv(modelQuery->name, GL_QUERY_RESULT_AVAILABLE, &available);
				modelQueryReady = available != 0;
			}
			qglBeginConditionalRender(modelQuery->name, GL_QUERY_NO_WAIT);
		}

		if (drawItem.cubeFaceMask)
		{
			// r_shadowLayered: the item once per cube face it covers
			GLSL_SetUniformMatrix4x4(drawItem.program, UNIFORM_CUBEFACEVIEWPROJ,
				backEnd.cubeLayerViewProj, 6);
			for (int face = 0; face < 6; ++face)
			{
				if (!(drawItem.cubeFaceMask & (1 << face)))
					continue;
				const vec4_t cubeLayer = { 1.0f, (float)face, 0.0f, 0.0f };
				GLSL_SetUniformVec4(drawItem.program, UNIFORM_CUBELAYER, cubeLayer);
				RB_ExecuteDrawCommand(drawItem.draw);
			}
			const vec4_t noCubeLayer = { 0.0f, 0.0f, 0.0f, 0.0f };
			GLSL_SetUniformVec4(drawItem.program, UNIFORM_CUBELAYER, noCubeLayer);
		}
		else
		{
			RB_ExecuteDrawCommand(drawItem.draw);
		}

		RB_ScreenEndTimer(glassTimer);
		if (queryDepth)
		{
			qglEndQuery(GL_SAMPLES_PASSED);
			modelQuery->pending = true;
		}
		if (conditional)
		{
			qglEndConditionalRender();
			++modelQuery->guardedDraws;
			if (modelQueryReady)
			{
				++modelQuery->readyDraws;
				if (drawItem.draw.type == DRAW_COMMAND_INDEXED)
					modelQuery->readyIndices += drawItem.draw.params.indexed.numIndices;
				else if (drawItem.draw.type == DRAW_COMMAND_MULTI_INDEXED)
					for (int j = 0; j < drawItem.draw.params.multiIndexed.numDraws; ++j)
						modelQuery->readyIndices += drawItem.draw.params.multiIndexed.numIndices[j];
			}
		}

		if (drawItem.renderState.transformFeedback)
		{
			qglEndTransformFeedback();
			qglDisable(GL_RASTERIZER_DISCARD);
		}
		if (drawItem.renderState.waterLegacyClip)
			RB_WaterSurfaceLegacyScissor(qfalse);
		if (drawItem.renderState.phongCompareSide)
			GL_SetViewportAndScissor(backEnd.viewParms.viewportX, backEnd.viewParms.viewportY,
				backEnd.viewParms.viewportWidth, backEnd.viewParms.viewportHeight);
	}
#ifdef REND2_SP
	if (timedWeatherProgram == &tr.weatherShader || timedWeatherProgram == &tr.weatherSplashShader)
		RB_RainLightingStats(false, timedWeatherProgram == &tr.weatherSplashShader);
#endif
	RB_ScreenEndTimer(weatherTimer);
	RB_ScreenEndTimer(spriteTimer);
	if (timedWeatherProgram == &tr.weatherSplashShader)
		RB_RainSplashQuery(false);

	GL_SetScreenAuxWrite(false);
}

static void RB_WarnFrameMemory()
{
	static bool warned = false;
	if ( !warned )
		ri.Printf(PRINT_WARNING, "Per-frame draw memory is full, some surfaces are not drawn\n");
	warned = true;
}

void RB_AddDrawItem( Pass *pass, uint32_t sortKey, const DrawItem& drawItem )
{
	// Reuse bindings/uniform data and split the draw only in comparison mode.
	if (pass && drawItem.program->variantBase && !drawItem.renderState.phongCompareSide &&
		backEnd.refdef.compareSplitX >= 0.0f && R_CompareSplit(drawItem.program->voronoiFracturing ?
			RC_VORONOIFRACTURING : RC_PHONGTESSELLATION))
	{
		DrawItem original = drawItem;
		original.program = drawItem.program->variantBase;
		GLSL_EnsureProgram(original.program);
		original.draw.primitiveType = GL_TRIANGLES;
		original.renderState.phongCompareSide = 1;
		RB_AddDrawItem(pass, sortKey, original);
		DrawItem smoothed = drawItem;
		smoothed.renderState.phongCompareSide = 2;
		RB_AddDrawItem(pass, sortKey, smoothed);
		return;
	}
	// There will be no pass if we are drawing a 2D object.
	if ( pass )
	{
		// The frame memory ran out while the item was built.
		if ( (drawItem.numAttributes && !drawItem.attributes) ||
			(drawItem.numSamplerBindings && !drawItem.samplerBindings) ||
			(drawItem.numUniformBlockBindings && !drawItem.uniformBlockBindings) )
		{
			RB_WarnFrameMemory();
			return;
		}
		if ( pass->numDrawItems >= pass->maxDrawItems )
		{
			assert(!"Ran out of space for pass");
			return;
		}

		// r_shadowLayered: only the generic / lightall stage programs write
		// gl_Layer; anything else would land in face 0
		uint8_t cubeFaceMask = 0;
		if ( backEnd.cubeLayerView )
		{
			const shaderProgram_t *program = drawItem.program;
			const bool layerProgram =
				(program >= tr.genericShader && program < tr.genericShader + GENERICDEF_COUNT) ||
				(program >= tr.lightallShader && program < tr.lightallShader + LIGHTDEF_COUNT);
			if ( !layerProgram || !backEnd.cubeLayerMask )
			{
				backEnd.cubeLayerUnsupported++;
				return;
			}
			cubeFaceMask = backEnd.cubeLayerMask;
		}

		pass->sortKeys[pass->numDrawItems] = sortKey;
		DrawItem& added = pass->drawItems[pass->numDrawItems++];
		added = drawItem;
		added.modelOcclusion = rb_modelOcclusionTag;
		if (rb_modelOcclusionTag && backEnd.depthFill)
			++rb_modelQueries[rb_modelOcclusionTag - 1].depthItems;
		added.particleOwner = 0;
		added.particleDepth = 0.0f;
		if (rb_particleSortView && rb_particleBatchEntry.owner && R_TransparencySort())
		{
			added.particleOwner = rb_particleBatchEntry.owner;
			added.particleDepth = rb_particleBatchEntry.depth;
		}
		const uintptr_t entity = (uintptr_t)backEnd.currentEntity;
		const uintptr_t first = (uintptr_t)backEnd.refdef.entities;
		if (!added.particleOwner && rb_particleSortView && (rb_particleSortLayers & (1u << (sortKey >> 28))) && entity >= first &&
			entity < first + backEnd.refdef.num_entities * sizeof(trRefEntity_t) &&
			RB_ParticleSortClass(tess.shader, backEnd.currentEntity->e))
		{
			vec3_t offset;
			VectorSubtract(backEnd.currentEntity->e.origin, backEnd.viewParms.ori.origin, offset);
			added.particleDepth = DotProduct(offset, backEnd.viewParms.ori.axis[0]);
			added.particleOwner = (uint32_t)((entity - first) / sizeof(trRefEntity_t)) + 1;
			if (rb_particleBatchEntry.owner)
			{
				added.particleDepth = rb_particleBatchEntry.depth;
				added.particleOwner = rb_particleBatchEntry.owner;
			}
		}
		added.cubeFaceMask = cubeFaceMask;
		RB_Md3InstanceTag(added);
		// modern water surface: its slot of the main pass / the split view clip
		if ( backEnd.waterItemTag )
		{
			added.renderState.waterSurface = true;
			added.renderState.waterNoReflection = (tess.waterKey & WATERKEY_WATERFALL) && !r_waterfallSSR->integer;
		}
		if ( backEnd.waterLegacyClipTag )
			added.renderState.waterLegacyClip = true;
	}
	else
	{
		uint32_t drawOrder[] = {0};
		DrawItem direct = drawItem;
		direct.modelOcclusion = 0;
		RB_DrawItems(1, &direct, drawOrder);
	}
}

static Pass *RB_CreatePass( Allocator& allocator, int capacity )
{
	Pass *pass = ojkAlloc<Pass>(*backEndData->perFrameMemory);
	if ( !pass )
		return nullptr;
	*pass = {};
	pass->maxDrawItems = capacity;
	pass->drawItems = ojkAllocArray<DrawItem>(allocator, pass->maxDrawItems);
	pass->sortKeys = ojkAllocArray<uint32_t>(allocator, pass->maxDrawItems);
	if ( !pass->drawItems || !pass->sortKeys )
		return nullptr;
	return pass;
}

static void RB_PrepareForEntity( int entityNum, float originalTime )
{
	if ( entityNum != REFENTITYNUM_WORLD )
	{
		backEnd.currentEntity = &backEnd.refdef.entities[entityNum];

		backEnd.refdef.floatTime = originalTime - backEnd.currentEntity->e.shaderTime;
	}
	else
	{
		backEnd.currentEntity = &tr.worldEntity;

		backEnd.refdef.floatTime = originalTime;
	}

	// we have to reset the shaderTime as well otherwise image animations on
	// the world (like water) continue with the wrong frame
	tess.shaderTime = backEnd.refdef.floatTime - tess.shader->timeOffset;
}

static void RB_SubmitDrawSurfsForDepthFill(
	drawSurf_t *drawSurfs,
	int numDrawSurfs,
	float originalTime )
{
	shader_t *oldShader = nullptr;
	int oldEntityNum = -1;
	uint8_t oldFoliageMotion = 0;
	CBoneCache *oldBoneCache = nullptr;

	drawSurf_t *drawSurf = drawSurfs;
	for ( int i = 0; i < numDrawSurfs; i++, drawSurf++ )
	{
		shader_t *shader;
		int cubemapIndex;
		int postRender;
		int entityNum;

		R_DecomposeSort(drawSurf->sort, &entityNum, &shader, &cubemapIndex, &postRender);
		assert(shader != nullptr);
        if ((backEnd.viewParms.flags & VPF_FOLIAGE_OPAQUE_SHADOW) &&
            (drawSurf->foliage.cls != FOLIAGE_NONE || (shader->foliageHint != FOLIAGE_NONE && shader->alphaShadow && !(shader->foliageSignals & FOLIAGE_NEGATIVE)) ||
             (*drawSurf->surface == SF_SPRITES && ((srfSprites_t*)drawSurf->surface)->sprite->foliageClass != FOLIAGE_NONE)))
            continue;
		// r_leafFlutter / plant bend: depth and shadows move with the lit surface
		const uint8_t foliageMotion = R_FoliageMotionClass(drawSurf);

		const bool alphaShadowDepth =
			r_sunShadowMode->integer &&
			r_sunShadowAlphaCasters->integer &&
			shader->alphaShadow &&
			(!(backEnd.viewParms.flags & VPF_DEPTHSHADOW) ||
			 (backEnd.viewParms.flags & VPF_SHADOWCASCADES));
		const int weatherMaterial = shader->surfaceFlags & MATERIAL_MASK;
		const bool weatherImpactSurface = RB_WeatherImpactPass() &&
			((shader->contentFlags & CONTENTS_WATER) ||
			 shader->weatherImpactClass != WEATHER_IMPACT_AUTO ||
			 weatherMaterial == MATERIAL_WATER ||
			 weatherMaterial == MATERIAL_SHORTGRASS ||
			 weatherMaterial == MATERIAL_LONGGRASS ||
			 weatherMaterial == MATERIAL_DRYLEAVES ||
			 weatherMaterial == MATERIAL_GREENLEAVES ||
			 shader->foliageHint != FOLIAGE_NONE);

		if (RB_RockEdgeCapturing() && !RB_RockEdgeEligible(shader, *drawSurf->surface, entityNum))
			continue;
		if (RB_SSDMCapturing())
		{
			const trRefEntity_t *entity = entityNum == REFENTITYNUM_WORLD ?
				&tr.worldEntity : &backEnd.refdef.entities[entityNum];
			if (!RB_SSDMEligible(shader, shader->stages[0], drawSurf->fogIndex, entity))
				continue;
		}

		// a water surface drawn by the water program must stay out of the depth
		// it reads (an opaque sorted water shader would have no depth behind it)
		if ((shader->sort != SS_OPAQUE && !alphaShadowDepth && !weatherImpactSurface) ||
			(shader->useDistortion && !weatherImpactSurface) ||
			((drawSurf->waterKey & WATERKEY_INTERFACE) && backEnd.waterSurfaceView && !weatherImpactSurface) ||
			(shader->depthPrepass == DEPTHPREPASS_SKIP && !alphaShadowDepth && !weatherImpactSurface))
		{
			// Don't draw yet, let's see what's to come
			continue;
		}

		// Displaced world surfaces need the same height field in both passes.
		// So does a Phong tessellated character: its variants are prepared per
		// material, and the default shader can have them when this one does not.
		if (shader->depthPrepass == DEPTHPREPASS_SIMPLE && !RB_RockEdgeCapturing() && !RB_SSDMCapturing() && !alphaShadowDepth &&
			!RB_WeatherImpactPass() &&
			!(entityNum != REFENTITYNUM_WORLD && !(backEnd.viewParms.flags & VPF_DEPTHSHADOW) &&
			  backEnd.refdef.entities[entityNum].phongTessStrength > 0.0f) &&
			!(shader->voronoiRelief && entityNum == REFENTITYNUM_WORLD &&
			  r_voronoiFracturingGeometry->integer && RB_UsesVoronoiFracturing(shader)) &&
			*drawSurf->surface != SF_POM_SHELL && *drawSurf->surface != SF_POM_FADEBASE)
			shader = tr.defaultShader;

		// r_shadowLayered: a batch covers one set of cube faces
		if (backEnd.cubeLayerView && drawSurf->cubeFaceMask != backEnd.cubeLayerMask)
		{
			if ( oldShader != nullptr )
			{
				RB_EndSurface();
			}
			backEnd.cubeLayerMask = drawSurf->cubeFaceMask;
			oldShader = nullptr;
		}

		// Isolate only queried surfaces; the ordinary batching path is unchanged.
		const unsigned modelSlot = RB_ModelOcclusionSlot(drawSurf->surface);
		if (modelSlot)
		{
			RB_EndSurface();
			oldShader = nullptr;
			oldEntityNum = -1;
			oldBoneCache = nullptr;
			rb_modelOcclusionTag = modelSlot;
		}

		if (*drawSurf->surface == SF_MDX)
		{
			if (((CRenderableSurface*)drawSurf->surface)->boneCache != oldBoneCache)
			{
				RB_EndSurface();
				RB_BeginSurface(shader, 0, 0);
				oldBoneCache = ((CRenderableSurface*)drawSurf->surface)->boneCache;
				tr.animationBoneUboOffset = RB_GetBoneUboOffset((CRenderableSurface*)drawSurf->surface);
				tr.previousAnimationBoneUboOffset = RB_GetPreviousBoneUboOffset((CRenderableSurface*)drawSurf->surface);
			}
		}

		if ( shader == oldShader &&	entityNum == oldEntityNum && foliageMotion == oldFoliageMotion )
		{
			// fast path, same as previous sort
			rb_surfaceTable[*drawSurf->surface](drawSurf->surface);
			continue;
		}

		// change the tess parameters if needed
		// a "entityMergable" shader is a shader that can have surfaces from
		// seperate entities merged into a single batch, like smoke and blood
		// puff sprites
		if ( shader != oldShader ||
				foliageMotion != oldFoliageMotion ||
				(entityNum != oldEntityNum && !tess.entityMergable) )
		{
			if ( oldShader != nullptr )
			{
				RB_EndSurface();
			}

			RB_BeginSurface(shader, 0, 0);
			backEnd.pc.c_surfBatches++;
			oldShader = shader;
			oldFoliageMotion = foliageMotion;
			tess.foliageMotion = foliageMotion;
		}

		// change the modelview matrix if needed
		if ( entityNum != oldEntityNum )
		{
			RB_PrepareForEntity(entityNum, originalTime);
			oldEntityNum = entityNum;
		}

		// add the triangles for this surface
		assert(drawSurf->surface != nullptr);
		rb_surfaceTable[*drawSurf->surface](drawSurf->surface);
		if (modelSlot)
		{
			RB_EndSurface();
			rb_modelOcclusionTag = 0;
			oldShader = nullptr;
			oldEntityNum = -1;
			oldBoneCache = nullptr;
		}
	}

	// draw the contents of the last shader batch
	if ( oldShader != nullptr )
	{
		RB_EndSurface();
	}
}

static void RB_SubmitDrawSurfs(
	drawSurf_t *drawSurfs,
	int numDrawSurfs,
	float originalTime )
{
	shader_t *oldShader = nullptr;
	int oldEntityNum = -1;
	int oldFogNum = -1;
	int oldDlighted = 0;
	int oldPostRender = 0;
	int oldCubemapIndex = -1;
	int oldFoliageDebugClass = -1;
	bool oldFoliageSSS = false;
	uint8_t oldFoliageMotion = 0;
	uint32_t oldWaterKey = ~0u;
	CBoneCache *oldBoneCache = nullptr;
	bool oldParticleSort = false;
	bool oldOrdered = false;
	bool oldParticleBatchable = false;
	rb_particleBatchEntry = {};

	drawSurf_t *drawSurf = drawSurfs;
	const bool beamView = RB_FogBeamViewActive();
#ifdef REND2_SP
	const auto &shaftGroups = RB_FogAtmosphereShaftsActive();
#endif
	for ( int i = 0; i < numDrawSurfs; i++, drawSurf++ )
	{
		shader_t *shader;
		int cubemapIndex;
		int postRender;
		int entityNum;
		int fogNum;
		int dlighted;

		R_DecomposeSort(drawSurf->sort, &entityNum, &shader, &cubemapIndex, &postRender);
		assert(shader != nullptr);
		if (beamView && RB_FogBeamHide(drawSurf->surface, shader, entityNum))
			continue;
#ifdef REND2_SP
		if (shaftGroups.any() && shader->sort > SS_OPAQUE &&
			R_FogAtmosphereIsShaftSurface(drawSurf->surface, shader, entityNum, shaftGroups))
			continue;
#endif
        if ((backEnd.viewParms.flags & VPF_FOLIAGE_OPAQUE_SHADOW) &&
            (drawSurf->foliage.cls != FOLIAGE_NONE || (shader->foliageHint != FOLIAGE_NONE && shader->alphaShadow && !(shader->foliageSignals & FOLIAGE_NEGATIVE)) ||
             (*drawSurf->surface == SF_SPRITES && ((srfSprites_t*)drawSurf->surface)->sprite->foliageClass != FOLIAGE_NONE)))
            continue;
		// Isolate only queried surfaces; the ordinary batching path is unchanged.
		const unsigned modelSlot = RB_ModelOcclusionSlot(drawSurf->surface);
		if (modelSlot)
		{
			RB_EndSurface();
			oldShader = nullptr;
			oldEntityNum = -1;
			oldBoneCache = nullptr;
			rb_modelOcclusionTag = modelSlot;
		}

		const refEntity_t& entity = entityNum == REFENTITYNUM_WORLD ? tr.worldEntity.e : backEnd.refdef.entities[entityNum].e;
		const bool ordered = rb_particleSortView &&
			(rb_particleSortLayers & (1u << Q_min((int)shader->sort, 15))) && RB_OrderedSortClass(shader, entity);
		const ParticleOrder::Entry surfaceOrder = ordered ? RB_SurfaceOrderEntry(*drawSurf, entityNum, i) : ParticleOrder::Entry{};
		const bool transparentSurface = surfaceOrder.owner && R_TransparencySort() && !R_ParticleEntity(entity);
		vec4i_t glassRect;
		const bool glass = !postRender && shader->glassProfile &&
			RB_GlassCoverage(drawSurf->surface, entityNum, entity, glassRect);
		const bool particleSort = ordered && R_ParticleEntity(entity);
		const bool particleBatchable = particleSort && RB_ParticleBatchable(shader, entity);
		// Rounded billboards and flat oriented quads need different fade uniforms,
		// even when their material and all ordinary batch keys are identical.
		const bool shapeChange = (entity.reType == RT_SPRITE) != (backEnd.currentEntity->e.reType == RT_SPRITE) &&
			R_ParticleShapeShader(shader);
		const bool mergeParticles = particleBatchable && oldParticleBatchable &&
			!shapeChange && entity.shaderTime == backEnd.currentEntity->e.shaderTime;
		fogNum = drawSurf->fogIndex;
		dlighted = drawSurf->dlightBits;
		const bool foliageSSS = (r_foliageSSS->integer || r_foliageTransmission->integer || r_foliageAmbientTransmission->integer) && drawSurf->foliage.cls != FOLIAGE_NONE;
		int foliageDebugClass = 0;
		if (r_autoFoliageDebug->integer && r_autoFoliage->integer)
		{
			foliageDebugClass = drawSurf->foliage.cls;
			if (!foliageDebugClass && r_autoFoliageDebug->integer >= 2 &&
				drawSurf->foliage.score >= 6 && (drawSurf->foliage.reasons & FOLIAGE_ALPHA_TEST))
				foliageDebugClass = 4;
		}
		const uint8_t foliageMotion = R_FoliageMotionClass(drawSurf);

		if (*drawSurf->surface == SF_MDX)
		{
			if (((CRenderableSurface*)drawSurf->surface)->boneCache != oldBoneCache)
			{
				RB_EndSurface();
				RB_BeginSurface(shader, fogNum, cubemapIndex, drawSurf->waterKey);
				tess.dlightBits = dlighted;
				oldBoneCache = ((CRenderableSurface*)drawSurf->surface)->boneCache;
				tr.animationBoneUboOffset = RB_GetBoneUboOffset((CRenderableSurface*)drawSurf->surface);
				tr.previousAnimationBoneUboOffset = RB_GetPreviousBoneUboOffset((CRenderableSurface*)drawSurf->surface);
			}
		}

		if (    !transparentSurface && !glass && !tess.glassRect[2] && shader == oldShader &&
				fogNum == oldFogNum &&
				postRender == oldPostRender &&
				cubemapIndex == oldCubemapIndex &&
				entityNum == oldEntityNum &&
				dlighted == oldDlighted &&
				foliageDebugClass == oldFoliageDebugClass && foliageSSS == oldFoliageSSS &&
				foliageMotion == oldFoliageMotion &&
				drawSurf->waterKey == oldWaterKey &&
				backEnd.refractionFill == RB_WaterSurfaceDistortion(shader, drawSurf->waterKey) )
		{
			// fast path, same as previous sort
			rb_surfaceTable[*drawSurf->surface](drawSurf->surface);
			continue;
		}

		//
		// change the tess parameters if needed
		// a "entityMergable" shader is a shader that can have surfaces from seperate
		// entities merged into a single batch, like smoke and blood puff sprites
		if ( (transparentSurface || glass || tess.glassRect[2] || ordered != oldOrdered || shader != oldShader ||
				fogNum != oldFogNum ||
				dlighted != oldDlighted ||
				postRender != oldPostRender ||
				cubemapIndex != oldCubemapIndex ||
				foliageDebugClass != oldFoliageDebugClass || foliageSSS != oldFoliageSSS ||
				foliageMotion != oldFoliageMotion ||
				drawSurf->waterKey != oldWaterKey ||
				(entityNum != oldEntityNum && !mergeParticles && (!tess.entityMergable || particleSort || oldParticleSort || shapeChange ||
				 (R_ParticleStateIsolation() && R_ParticleEntity(backEnd.currentEntity->e) != R_ParticleEntity(
				 entityNum == REFENTITYNUM_WORLD ? tr.worldEntity.e : backEnd.refdef.entities[entityNum].e))))) )
		{
			if ( oldShader != nullptr )
			{
				RB_EndSurface();
			}

			RB_BeginSurface(shader, fogNum, cubemapIndex, drawSurf->waterKey,
				glass ? glassRect : nullptr, glass && *drawSurf->surface == SF_POLY);
			// Whole material passes share this owner. A merged run keeps its
			// first/farthest quad's tag, including tessellation overflow splits.
			rb_particleBatchEntry = (R_TransparencySort() || particleBatchable) ? surfaceOrder : ParticleOrder::Entry{};
			backEnd.pc.c_surfBatches++;
			oldShader = shader;
			oldFogNum = fogNum;
			oldDlighted = dlighted;
			oldPostRender = postRender;
			oldCubemapIndex = cubemapIndex;
			oldFoliageDebugClass = foliageDebugClass;
			oldFoliageSSS = foliageSSS;
			oldFoliageMotion = foliageMotion;
			oldWaterKey = drawSurf->waterKey;
			oldParticleSort = particleSort;
			oldOrdered = ordered;
			oldParticleBatchable = particleBatchable;
			tess.foliageDebugClass = foliageDebugClass;
			tess.foliageSSS = foliageSSS;
			tess.foliageMotion = foliageMotion;
			tess.dlightBits = dlighted;
		}

		if ( entityNum != oldEntityNum )
		{
			RB_PrepareForEntity(entityNum, originalTime);
			oldEntityNum = entityNum;
		}

		qboolean isDistortionShader = (qboolean)
			(RB_WaterSurfaceDistortion(shader, drawSurf->waterKey) || (backEnd.currentEntity && backEnd.currentEntity->e.renderfx & RF_DISTORTION));

		if (backEnd.refractionFill != isDistortionShader)
			continue;

		// add the triangles for this surface
		rb_surfaceTable[*drawSurf->surface](drawSurf->surface);
		if (modelSlot)
		{
			RB_EndSurface();
			rb_modelOcclusionTag = 0;
			oldShader = nullptr;
			oldEntityNum = -1;
			oldBoneCache = nullptr;
		}
	}

	// draw the contents of the last shader batch
	if ( oldShader != nullptr )
	{
		RB_EndSurface();
	}
}

static void RB_SubmitRenderPass(
	Pass& renderPass,
	Allocator& allocator )
{
	uint32_t *drawOrder = ojkAllocArray<uint32_t>(
		allocator, renderPass.numDrawItems);
	if ( !drawOrder )
	{
		RB_WarnFrameMemory();
		return;
	}

	uint32_t numDrawItems = renderPass.numDrawItems;
	for ( uint32_t i = 0; i < numDrawItems; ++i )
		drawOrder[i] = i;

	uint32_t *sortKeys = renderPass.sortKeys;
	const bool stableOrder = R_ParticleStableOrder();
	std::sort(drawOrder, drawOrder + numDrawItems, [sortKeys, stableOrder]( uint32_t a, uint32_t b )
	{
		// A different number of particle batches must not permute unrelated
		// translucent draws with equal state keys (e.g. stock bacta bubbles).
		return sortKeys[a] != sortKeys[b] ? sortKeys[a] < sortKeys[b] : (stableOrder && a < b);
	});
	if (rb_particleSortView)
	{
		const auto sortStart = R_ParticleProfileActive() ? std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point();
		uint32_t *scratch = ojkAllocArray<uint32_t>(allocator, numDrawItems * 2);
		for (uint32_t begin = 0, end; scratch && begin < numDrawItems; begin = end)
		{
			end = begin + 1;
			while (end < numDrawItems && (sortKeys[drawOrder[end]] >> 28) == (sortKeys[drawOrder[begin]] >> 28)) ++end;
			if (rb_particleSortLayers & (1u << (sortKeys[drawOrder[begin]] >> 28)))
			{
				ParticleOrder::SortLayer(drawOrder + begin, end - begin, scratch, [&](uint32_t i) {
					const DrawItem& item = renderPass.drawItems[i];
					return ParticleOrder::Entry{item.particleDepth, item.particleOwner, (sortKeys[i] >> 24) & 15};
				});
			}
		}
		if (R_ParticleProfileActive()) rb_particleSortUs += RB_ShadowProfileUs(sortStart);
	}

	// modern water surface (tr_watersurface.cpp): its items leave the sorted
	// order (kept in it) and get their own slot below
	uint32_t *waterOrder = nullptr;
	uint32_t numWaterItems = 0;
	uint32_t *waterLegacyOrder = nullptr;
	uint32_t numWaterLegacyItems = 0;
	if (backEnd.waterSurfaceView)
	{
		for ( uint32_t i = 0; i < numDrawItems; ++i )
		{
			numWaterItems += renderPass.drawItems[drawOrder[i]].renderState.waterSurface ? 1 : 0;
			numWaterLegacyItems += renderPass.drawItems[drawOrder[i]].renderState.waterLegacyClip ? 1 : 0;
		}
		if (numWaterItems || numWaterLegacyItems)
		{
			waterOrder = ojkAllocArray<uint32_t>(allocator, numWaterItems);
			waterLegacyOrder = ojkAllocArray<uint32_t>(allocator, numWaterLegacyItems);
			if (!waterOrder || !waterLegacyOrder)
			{
				RB_WarnFrameMemory();
				return;
			}
			uint32_t numOthers = 0;
			uint32_t numWater = 0;
			uint32_t numWaterLegacy = 0;
			for ( uint32_t i = 0; i < numDrawItems; ++i )
			{
				const uint32_t item = drawOrder[i];
				if (renderPass.drawItems[item].renderState.waterSurface)
					waterOrder[numWater++] = item;
				else if (renderPass.drawItems[item].renderState.waterLegacyClip)
					waterLegacyOrder[numWaterLegacy++] = item;
				else
					drawOrder[numOthers++] = item;
			}
			numDrawItems = numOthers;
		}
	}
	const qboolean water = (qboolean)(numWaterItems > 0);

	const bool materialDebug = R_SurfaceMaterialDebugActive() != qfalse;
	const qboolean ssr = (qboolean)(!materialDebug && RB_ScreenSpaceActive());
	const qboolean froxelFog = (qboolean)(!materialDebug && RB_VolumetricCompositeActive());
	const qboolean atmosphere = (qboolean)(!materialDebug && RB_AtmosphereActive());
	const qboolean clouds = (qboolean)(!materialDebug && RB_CloudsActive());
	bool particleDepth = !materialDebug && (R_ParticleDepthProbePending() ||
		(RB_ParticleDepthView() && !R_ParticleDepthOnDemand()));
	if (!materialDebug && RB_ParticleDepthView() && !particleDepth)
		for (uint32_t i = 0; i < numDrawItems && !particleDepth; ++i)
		{
			const DrawItem& item = renderPass.drawItems[drawOrder[i]];
			for (uint32_t j = 0; j < item.numSamplerBindings; ++j)
				if (item.samplerBindings[j].image == tr.particleDepthImage)
				{
					particleDepth = true;
					break;
				}
		}
	const bool rockEdge = RB_RockEdgeReady();
	// r_speeds 100: where the main view spends its time outside the named passes
	const bool subTimed = !backEnd.depthFill && !backEnd.refractionFill &&
		backEnd.viewParms.viewParmType == VPT_MAIN;
	auto beginSub = [subTimed](const char *name) { return subTimed ? RB_ScreenBeginTimer(name) : -1; };
	if (!ssr && !froxelFog && !atmosphere && !clouds && !water && !particleDepth && !rockEdge)
	{
		const int timer = beginSub("Sub all surfaces");
		RB_DrawItems(renderPass.numDrawItems, renderPass.drawItems, drawOrder);
		RB_ScreenEndTimer(timer);
		return;
	}

	// Screen-space GI and reflections work on the opaque surfaces: draw the
	// opaque sort (without its fog passes), run them (tr_screenspace.cpp),
	// then decals, fog and everything blended on top.
	// See RB_CreateSortKey for the key layout.
	uint32_t numOpaqueItems = 0;
	if (ssr)
	{
		numOpaqueItems = numDrawItems;
		for ( uint32_t i = 0; i < numDrawItems; ++i )
		{
			const uint32_t key = sortKeys[drawOrder[i]];
			const uint32_t layer = key >> 28;
			const uint32_t stage = (key >> 24) & 0xf;
			if ( layer > SS_OPAQUE || (layer == SS_OPAQUE && stage >= 14) )
			{
				numOpaqueItems = i;
				break;
			}
		}
	}

	// The froxel fog composite (tr_volumetric.cpp) fogs everything up to the
	// SS_FOG layer from the depth buffer, the transparent layers after it
	// look up the volume themselves (RB_VolumetricFogMode). The atmosphere
	// composite (tr_atmosphere.cpp) covers the same layers and runs first:
	// camera -> local media -> atmosphere -> surface. The clouds
	// (tr_clouds.cpp) go between the atmosphere and the froxel fog, over the
	// sun, which is drawn before them when they are on.
	// The water slot follows the same layers: the water reads the opaque scene,
	// decals and fog volume passes, and writes depth before the composites.
	uint32_t numFoggedItems = numOpaqueItems;
	if (froxelFog || atmosphere || clouds || water || particleDepth || rockEdge)
	{
		numFoggedItems = numDrawItems;
		for ( uint32_t i = numOpaqueItems; i < numDrawItems; ++i )
		{
			const uint32_t layer = sortKeys[drawOrder[i]] >> 28;
			if ( layer > SS_FOG )
			{
				numFoggedItems = i;
				break;
			}
		}
	}

	int subTimer = beginSub("Sub opaque");
	RB_DrawItems(numOpaqueItems, renderPass.drawItems, drawOrder);
	RB_ScreenEndTimer(subTimer);
	if (ssr)
		RB_RenderScreenSpaceOpaque();
	subTimer = beginSub("Sub before water");
	RB_DrawItems(numFoggedItems - numOpaqueItems, renderPass.drawItems, drawOrder + numOpaqueItems);
	if (rockEdge)
		RB_RockEdgeComposite();
	RB_ScreenEndTimer(subTimer);
	if (water)
	{
		RB_WaterSurfacePrepare();
		if (RB_WaterSurfaceReflectionBegin())
		{
			RB_DrawItems(numWaterItems, renderPass.drawItems, waterOrder, true);
			RB_WaterSurfaceReflectionEnd();
		}
		const int shadeTimer = RB_ScreenBeginTimer("Water shading");
		RB_WaterTessQuery(qtrue);
		RB_DrawItems(numWaterItems, renderPass.drawItems, waterOrder);
		RB_WaterTessQuery(qfalse);
		RB_ScreenEndTimer(shadeTimer);
		// Compose the true stock stages after the dedicated program.  The scissor
		// keeps them on the left and avoids feeding them into the scene copy that
		// the modern half samples.
		RB_DrawItems(numWaterLegacyItems, renderPass.drawItems, waterLegacyOrder);
		RB_WaterSurfaceFinish();
	}
	// r_atmosphereCompare / r_cloudsCompare 1: the left of the split line is
	// put back as it was before the composite
	subTimer = beginSub("Sub composites");
	if (atmosphere)
	{
		const qboolean split = RB_CompareSaveScene(RC_ATMOSPHERE);
		RB_AtmosphereComposite();
		if (split)
			RB_CompareRestoreScene(RC_ATMOSPHERE);
	}
	if (clouds)
	{
		RB_CloudsDrawSunEarly();
		const qboolean split = RB_CompareSaveScene(RC_CLOUDS);
		RB_CloudsComposite();
		if (split)
			RB_CompareRestoreScene(RC_CLOUDS);
	}
	if (froxelFog)
		RB_VolumetricComposite();
	if (particleDepth)
		RB_CopyParticleDepth();
	RB_ScreenEndTimer(subTimer);
	subTimer = beginSub("Sub blended");
	RB_DrawItems(numDrawItems - numFoggedItems, renderPass.drawItems, drawOrder + numFoggedItems);
	RB_ScreenEndTimer(subTimer);
}

/*
==================
RB_RenderDrawSurfList
==================
*/
static drawSurf_t *RB_OrderParticleSurfaces(drawSurf_t *surfaces, int count, Allocator& allocator)
{
	// Sort before tessellation as well as before submission: adjacent particles
	// can then share a draw without losing their per-quad transparency order.
	const auto start = R_ParticleProfileActive() ? std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point();
	auto *entries = ojkAllocArray<ParticleOrder::Entry>(allocator, count);
	auto *layers = ojkAllocArray<uint8_t>(allocator, count);
	auto *order = ojkAllocArray<uint32_t>(allocator, count);
	auto *scratch = ojkAllocArray<uint32_t>(allocator, count * 2);
	auto *sorted = ojkAllocArray<drawSurf_t>(allocator, count);
	if (!entries || !layers || !order || !scratch || !sorted)
		return surfaces;
	for (int i = 0; i < count; ++i)
	{
		order[i] = i;
		entries[i] = {};
		layers[i] = 0;
		int entity, cube, post;
		shader_t *shader;
		R_DecomposeSort(surfaces[i].sort, &entity, &shader, &cube, &post);
		const int layer = Q_min((int)shader->sort, 15);
		if (!(rb_particleSortLayers & (1u << layer)) ||
			!RB_OrderedSortClass(shader, entity == REFENTITYNUM_WORLD ? tr.worldEntity.e : backEnd.refdef.entities[entity].e)) continue;
		entries[i] = RB_SurfaceOrderEntry(surfaces[i], entity, i);
		layers[i] = layer;
	}
	for (int layer = 0; layer < 16; ++layer)
		if (rb_particleSortLayers & (1u << layer))
			ParticleOrder::SortLayer(order, count, scratch, [&](uint32_t i) {
				return layers[i] == layer ? entries[i] : ParticleOrder::Entry{};
			});
	for (int i = 0; i < count; ++i) sorted[i] = surfaces[order[i]];
	if (R_ParticleProfileActive()) rb_particleSortUs += RB_ShadowProfileUs(start);
	return sorted;
}

static void RB_RenderDrawSurfList( drawSurf_t *drawSurfs, int numDrawSurfs )
{
	const bool particleProfile = R_ParticleProfileActive() && !backEnd.depthFill && !backEnd.refractionFill &&
		backEnd.viewParms.viewParmType == VPT_MAIN && !(backEnd.refdef.rdflags & RDF_NOWORLDMODEL);
	const int recordTimer = !backEnd.depthFill && !backEnd.refractionFill &&
		backEnd.viewParms.viewParmType == VPT_MAIN ? RB_ScreenBeginTimer("Sub record") : -1;
	const auto particleStart = particleProfile ? std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point();
	rb_particleSortUs = 0.0;
	rb_particleSortView = false;
	rb_particleSortLayers = 0;
	if (!backEnd.depthFill && !backEnd.refractionFill)
		for (int i = 0; i < numDrawSurfs; ++i)
		{
			if (!R_TransparencySort() && *drawSurfs[i].surface != SF_ENTITY) continue;
			int entity, cube, post;
			shader_t *shader;
			R_DecomposeSort(drawSurfs[i].sort, &entity, &shader, &cube, &post);
			if (RB_OrderedSortClass(shader, entity == REFENTITYNUM_WORLD ? tr.worldEntity.e : backEnd.refdef.entities[entity].e) == 2 &&
				RB_SurfaceOrderEntry(drawSurfs[i], entity, i).owner)
			{
				rb_particleSortView = true;
				rb_particleSortLayers |= 1u << Q_min((int)shader->sort, 15);
			}
		}
	const auto recordStart = rb_shadowProfileActive ?
		std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point();
	/*
	merging surfaces together that share the same shader (e.g. polys, patches)
	upload per frame data - but this might be the same between render passes?

	how about:
		tr.refdef.entities[]

		and .... entityCullInfo_t tr.refdef.entityCullInfo[]
		struct visibleEntity_t
		{
			uint32_t frustumMask; // bitfield of frustums which intersect
			EntityId entityId;
		};

		foreach ghoul2 model:
			transform bones

		foreach visibleEntity:
			upload per frame data

		for polygons:
			merge them, create new surface and upload data

		for patch meshes:
			merge them, create new surface and upload data


	each surface corresponds to something which has all of its gpu data uploaded
	*/

	int estimatedNumShaderStages = (backEnd.viewParms.flags & VPF_DEPTHSHADOW) ? 1 : 4;
	if (R_CompareSplit(RC_PHONGTESSELLATION) || R_CompareSplit(RC_VORONOIFRACTURING))
		estimatedNumShaderStages *= 2;
	// The water A/B view submits the dedicated program plus every stock stage.
	// Four-stage waterfall shaders therefore need one extra item per surface;
	// without this debug-only reserve the late legacy half can be dropped when
	// the pass reaches its release-build capacity.
	if (!backEnd.depthFill && R_CompareSplit(RC_WATERSURFACE))
		++estimatedNumShaderStages;

	// Prepare memory for the current render pass
	void *allocMark = backEndData->perFrameMemory->Mark();
	assert(backEndData->currentPass == nullptr);
	// A single SF_WEATHER surface can submit one simulation and nine draws per
	// active type, plus nine bounds draws per type in the debug view.
	const int weatherItemReserve =
		backEndData->currentFrame->currentScene == 0 &&
		backEnd.viewParms.viewParmType > VPT_POINT_SHADOWS ?
			(r_weatherDebugChunks->integer ? 95 : 50) : 0;
	int spriteItemReserve = 0;
	if (r_surfaceSpritesCompute->integer)
		for (int i = 0; i < numDrawSurfs; ++i)
			if (*drawSurfs[i].surface == SF_SPRITES) spriteItemReserve += 5;
	backEndData->currentPass = RB_CreatePass(
		*backEndData->perFrameMemory,
		numDrawSurfs * estimatedNumShaderStages + weatherItemReserve + spriteItemReserve);
	if ( !backEndData->currentPass )
	{
		// a view too large for the frame memory is skipped, not a crash
		RB_WarnFrameMemory();
		backEndData->perFrameMemory->ResetTo(allocMark);
		rb_particleSortView = false;
		return;
	}

	// save original time for entity shader offsets
	float originalTime = backEnd.refdef.floatTime;
	FBO_t *fbo = glState.currentFBO;

	backEnd.currentEntity = &tr.worldEntity;
	backEnd.pc.c_surfaces += numDrawSurfs;
	if (rb_particleSortView && (R_ParticleBatching() || R_TransparencySort()))
		drawSurfs = RB_OrderParticleSurfaces(drawSurfs, numDrawSurfs, *backEndData->perFrameMemory);

	if ( backEnd.depthFill )
	{
		R_PushDebugGroup(AL_STAGE, "Depthpass");
		RB_SubmitDrawSurfsForDepthFill(drawSurfs, numDrawSurfs, originalTime);
	}
	else
	{
		R_PushDebugGroup(AL_STAGE, "Mainpass");
		RB_SubmitDrawSurfs(drawSurfs, numDrawSurfs, originalTime);

		// TODO: Find a better place to add the fog cap surface
		if (r_volumetricFog->integer 
			&& !R_SurfaceMaterialDebugActive()
			&& !(backEnd.viewParms.flags & VPF_DEPTHSHADOW)
			&& !(backEnd.refdef.rdflags & RDF_NOWORLDMODEL)
			&& !(backEnd.viewParms.isSkyPortal)
			&& tr.world->globalFog
			&& backEnd.framePostProcessed == qfalse
			&& !backEnd.volumetricView
			)
		{
			RB_EndSurface();

			backEnd.currentEntity = &tr.worldEntity;
			RB_BeginSurface(tr.volumetricFogCapShader, tr.world->globalFogIndex, 0);
			vec3_t origin, left, up;
			vec4_t color;
			VectorCopy4(tr.world->globalFog->color, color);

			float depthToRenderTo = tr.world->globalFog->parms.depthForOpaque;

			const float ymax = depthToRenderTo * tanf(backEnd.viewParms.fovY * M_PI / 360.0f);
			const float xmax = depthToRenderTo * tanf(backEnd.viewParms.fovX * M_PI / 360.0f);

			VectorNormalize(backEnd.viewParms.ori.axis[0]);
			VectorNormalize(backEnd.viewParms.ori.axis[1]);
			VectorNormalize(backEnd.viewParms.ori.axis[2]);

			VectorScale(backEnd.viewParms.ori.axis[1], xmax, left);
			VectorScale(backEnd.viewParms.ori.axis[2], ymax, up);

			VectorMA(
				backEnd.viewParms.ori.origin,
				depthToRenderTo,
				backEnd.viewParms.ori.axis[0],
				origin);

			RB_AddQuadStamp(origin, left, up, colorWhite);
			RB_EndSurface();
		}
	}

	// Do the drawing and release memory
	std::chrono::steady_clock::time_point executeStart;
	if (rb_shadowProfileActive)
	{
		rb_shadowSubmitProfile.us[SHADOWPROF_RECORD] += RB_ShadowProfileUs(recordStart);
		rb_shadowSubmitProfile.drawItems += backEndData->currentPass->numDrawItems;
		rb_shadowSubmitProfile.surfaces += numDrawSurfs;
		executeStart = std::chrono::steady_clock::now();
	}
	// the GPU time between these stamps is work queued before the submit, or
	// the GPU waiting for the recording
	RB_ScreenEndTimer(recordTimer);
	const double particleRecordUs = particleProfile ? RB_ShadowProfileUs(particleStart) : 0.0;
	const auto particleSubmitStart = particleProfile ? std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point();
	RB_SubmitRenderPass(
		*backEndData->currentPass,
		*backEndData->perFrameMemory);
	if (rb_shadowProfileActive)
		rb_shadowSubmitProfile.us[SHADOWPROF_EXECUTE] += RB_ShadowProfileUs(executeStart);
	if (particleProfile)
	{
		const double submitUs = RB_ShadowProfileUs(particleSubmitStart);
		unsigned particles = 0;
		for (int i = 0; i < backEndData->currentPass->numDrawItems; ++i)
			particles += backEndData->currentPass->drawItems[i].particleOwner != 0 &&
				!(backEndData->currentPass->drawItems[i].particleOwner & 0x80000000u);
		R_ParticleProfileFrame(particleRecordUs, submitUs, rb_particleSortUs,
			backEndData->currentPass->numDrawItems, particles);
	}

	backEndData->perFrameMemory->ResetTo(allocMark);
	backEndData->currentPass = nullptr;
	rb_particleSortView = false;

	// Reset things to how they were
	backEnd.refdef.floatTime = originalTime;
	FBO_Bind(fbo);
	GL_SetModelviewMatrix(backEnd.viewParms.world.modelViewMatrix);

	if (backEnd.viewParms.viewParmType == VPT_PORTAL || backEnd.viewParms.viewParmType == VPT_SKYPORTAL)
		tr.portalRenderedThisFrame = qtrue;
}


/*
============================================================================

RENDER BACK END FUNCTIONS

============================================================================
*/

/*
================
RB_SetGL2D

================
*/
void	RB_SetGL2D (void) {
	matrix_t matrix;
	int width, height;

	if (backEnd.projection2D && backEnd.last2DFBO == glState.currentFBO)
		return;

	backEnd.projection2D = qtrue;
	backEnd.last2DFBO = glState.currentFBO;

	if (glState.currentFBO)
	{
		width = glState.currentFBO->width;
		height = glState.currentFBO->height;
	}
	else
	{
		width = glConfig.vidWidth;
		height = glConfig.vidHeight;
	}

	// set 2D virtual screen size
	GL_SetViewportAndScissor(0, 0, width, height);

	Matrix16Ortho(0, 640, 480, 0, 0, 1, matrix);
	GL_SetProjectionMatrix(matrix);
	Matrix16Identity(matrix);
	GL_SetModelviewMatrix(matrix);

	GL_State( GLS_DEPTHTEST_DISABLE |
			  GLS_SRCBLEND_SRC_ALPHA |
			  GLS_DSTBLEND_ONE_MINUS_SRC_ALPHA );

	GL_Cull(CT_TWO_SIDED);

	// set time for 2D shaders
	backEnd.refdef.time = ri.Milliseconds();
	backEnd.refdef.floatTime = backEnd.refdef.time * 0.001f;

	// reset color scaling
	backEnd.refdef.colorScale = 1.0f;
}


/*
=============
RE_StretchRaw

FIXME: not exactly backend
Stretches a raw 32 bit power of 2 bitmap image over the given screen rectangle.
Used for cinematics.
=============
*/
void RE_StretchRaw (int x, int y, int w, int h, int cols, int rows, const byte *data, int client, qboolean dirty) {
	int			i, j;
	int			start, end;
	vec4_t quadVerts[4];
	vec2_t texCoords[4];

	if ( !tr.registered ) {
		return;
	}
	R_IssuePendingRenderCommands();

	if ( tess.numIndexes ) {
		RB_EndSurface();
	}

	// we definately want to sync every frame for the cinematics
	qglFinish();

	start = 0;
	if ( r_speeds->integer ) {
		start = ri.Milliseconds();
	}

	// make sure rows and cols are powers of 2
	for ( i = 0 ; ( 1 << i ) < cols ; i++ ) {
	}
	for ( j = 0 ; ( 1 << j ) < rows ; j++ ) {
	}
	if ( ( 1 << i ) != cols || ( 1 << j ) != rows) {
		ri.Error (ERR_DROP, "Draw_StretchRaw: size not a power of 2: %i by %i", cols, rows);
	}

	RE_UploadCinematic (cols, rows, data, client, dirty);

	if ( r_speeds->integer ) {
		end = ri.Milliseconds();
		ri.Printf( PRINT_ALL, "qglTexSubImage2D %i, %i: %i msec\n", cols, rows, end - start );
	}

	// FIXME: HUGE hack
	if (!tr.renderFbo || backEnd.framePostProcessed)
	{
		FBO_Bind(NULL);
	}
	else
	{
		FBO_Bind(tr.renderFbo);
	}

	RB_SetGL2D();

	VectorSet4(quadVerts[0], x,     y,     0.0f, 1.0f);
	VectorSet4(quadVerts[1], x + w, y,     0.0f, 1.0f);
	VectorSet4(quadVerts[2], x + w, y + h, 0.0f, 1.0f);
	VectorSet4(quadVerts[3], x,     y + h, 0.0f, 1.0f);

	VectorSet2(texCoords[0], 0.5f / cols,          0.5f / rows);
	VectorSet2(texCoords[1], (cols - 0.5f) / cols, 0.5f / rows);
	VectorSet2(texCoords[2], (cols - 0.5f) / cols, (rows - 0.5f) / rows);
	VectorSet2(texCoords[3], 0.5f / cols,          (rows - 0.5f) / rows);

	GLSL_BindProgram(&tr.textureColorShader[TEXCOLORDEF_USE_VERTICES]);

	GLSL_SetUniformMatrix4x4(&tr.textureColorShader[TEXCOLORDEF_USE_VERTICES], UNIFORM_MODELVIEWPROJECTIONMATRIX, glState.modelviewProjection);
	GLSL_SetUniformVec4(&tr.textureColorShader[TEXCOLORDEF_USE_VERTICES], UNIFORM_COLOR, colorWhite);

	RB_InstantQuad2(quadVerts, texCoords);
}

void RE_UploadCinematic (int cols, int rows, const byte *data, int client, qboolean dirty) {

	GL_Bind( tr.scratchImage[client] );

	// if the scratchImage isn't in the format we want, specify it as a new texture
	if ( cols != tr.scratchImage[client]->width || rows != tr.scratchImage[client]->height ) {
		tr.scratchImage[client]->width = tr.scratchImage[client]->uploadWidth = cols;
		tr.scratchImage[client]->height = tr.scratchImage[client]->uploadHeight = rows;
		qglTexImage2D( GL_TEXTURE_2D, 0, GL_RGB8, cols, rows, 0, GL_RGBA, GL_UNSIGNED_BYTE, data );
		qglTexParameterf( GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR );
		qglTexParameterf( GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR );
		qglTexParameterf( GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE );
		qglTexParameterf( GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE );
	} else {
		if (dirty) {
			// otherwise, just subimage upload it so that drivers can tell we are going to be changing
			// it and don't try and do a texture compression
			qglTexSubImage2D( GL_TEXTURE_2D, 0, 0, 0, cols, rows, GL_RGBA, GL_UNSIGNED_BYTE, data );
		}
	}
}


/*
=============
RB_SetColor

=============
*/
static const void	*RB_SetColor( const void *data ) {
	const setColorCommand_t	*cmd;

	cmd = (const setColorCommand_t *)data;

	backEnd.color2D[0] = cmd->color[0];
	backEnd.color2D[1] = cmd->color[1];
	backEnd.color2D[2] = cmd->color[2];
	backEnd.color2D[3] = cmd->color[3];

	return (const void *)(cmd + 1);
}

/*
=============
RB_StretchPic
=============
*/
static const void *RB_StretchPic ( const void *data ) {
	const stretchPicCommand_t	*cmd;
	shader_t *shader;

	cmd = (const stretchPicCommand_t *)data;

	// FIXME: HUGE hack
	if (!tr.renderFbo || backEnd.framePostProcessed)
	{
		FBO_Bind(NULL);
	}
	else
	{
		FBO_Bind(tr.renderFbo);
	}

	RB_SetGL2D();

	shader = cmd->shader;
	shader = (shader->remappedShader) ? shader->remappedShader : shader;
	if ( shader != tess.shader ) {
		if ( tess.numIndexes ) {
			RB_EndSurface();
		}
		backEnd.currentEntity = &backEnd.entity2D;
		RB_BeginSurface( shader, 0, 0 );
	}

	RB_CHECKOVERFLOW( 4, 6 );
	int numVerts = tess.numVertexes;
	int numIndexes = tess.numIndexes;

	tess.numVertexes += 4;
	tess.numIndexes += 6;

	tess.indexes[ numIndexes ] = numVerts + 3;
	tess.indexes[ numIndexes + 1 ] = numVerts + 0;
	tess.indexes[ numIndexes + 2 ] = numVerts + 2;
	tess.indexes[ numIndexes + 3 ] = numVerts + 2;
	tess.indexes[ numIndexes + 4 ] = numVerts + 0;
	tess.indexes[ numIndexes + 5 ] = numVerts + 1;

	VectorCopy4(backEnd.color2D, tess.vertexColors[ numVerts ]);
	VectorCopy4(backEnd.color2D, tess.vertexColors[ numVerts + 1 ]);
	VectorCopy4(backEnd.color2D, tess.vertexColors[ numVerts + 2 ]);
	VectorCopy4(backEnd.color2D, tess.vertexColors[ numVerts + 3 ]);

	tess.xyz[ numVerts ][0] = cmd->x;
	tess.xyz[ numVerts ][1] = cmd->y;
	tess.xyz[ numVerts ][2] = 0;

	tess.texCoords[ numVerts ][0][0] = cmd->s1;
	tess.texCoords[ numVerts ][0][1] = cmd->t1;

	tess.xyz[ numVerts + 1 ][0] = cmd->x + cmd->w;
	tess.xyz[ numVerts + 1 ][1] = cmd->y;
	tess.xyz[ numVerts + 1 ][2] = 0;

	tess.texCoords[ numVerts + 1 ][0][0] = cmd->s2;
	tess.texCoords[ numVerts + 1 ][0][1] = cmd->t1;

	tess.xyz[ numVerts + 2 ][0] = cmd->x + cmd->w;
	tess.xyz[ numVerts + 2 ][1] = cmd->y + cmd->h;
	tess.xyz[ numVerts + 2 ][2] = 0;

	tess.texCoords[ numVerts + 2 ][0][0] = cmd->s2;
	tess.texCoords[ numVerts + 2 ][0][1] = cmd->t2;

	tess.xyz[ numVerts + 3 ][0] = cmd->x;
	tess.xyz[ numVerts + 3 ][1] = cmd->y + cmd->h;
	tess.xyz[ numVerts + 3 ][2] = 0;

	tess.texCoords[ numVerts + 3 ][0][0] = cmd->s1;
	tess.texCoords[ numVerts + 3 ][0][1] = cmd->t2;

	return (const void *)(cmd + 1);
}

/*
=============
RB_DrawRotatePic
=============
*/
static const void *RB_RotatePic ( const void *data )
{
	const rotatePicCommand_t	*cmd;
	shader_t *shader;

	cmd = (const rotatePicCommand_t *)data;

	// FIXME: HUGE hack
	if (!tr.renderFbo || backEnd.framePostProcessed)
	{
		FBO_Bind(NULL);
	}
	else
	{
		FBO_Bind(tr.renderFbo);
	}

	RB_SetGL2D();

	shader = cmd->shader;
	shader = (shader->remappedShader) ? shader->remappedShader : shader;
	if ( shader != tess.shader ) {
		if ( tess.numIndexes ) {
			RB_EndSurface();
		}
		backEnd.currentEntity = &backEnd.entity2D;
		RB_BeginSurface( shader, 0, 0 );
	}

	RB_CHECKOVERFLOW( 4, 6 );
	int numVerts = tess.numVertexes;
	int numIndexes = tess.numIndexes;

	float angle = DEG2RAD( cmd->a );
	float s = sinf( angle );
	float c = cosf( angle );

	matrix3_t m = {
		{ c, s, 0.0f },
		{ -s, c, 0.0f },
		{ cmd->x + cmd->w, cmd->y, 1.0f }
	};

	tess.numVertexes += 4;
	tess.numIndexes += 6;

	tess.indexes[ numIndexes ] = numVerts + 3;
	tess.indexes[ numIndexes + 1 ] = numVerts + 0;
	tess.indexes[ numIndexes + 2 ] = numVerts + 2;
	tess.indexes[ numIndexes + 3 ] = numVerts + 2;
	tess.indexes[ numIndexes + 4 ] = numVerts + 0;
	tess.indexes[ numIndexes + 5 ] = numVerts + 1;

	VectorCopy4(backEnd.color2D, tess.vertexColors[ numVerts ]);
	VectorCopy4(backEnd.color2D, tess.vertexColors[ numVerts + 1]);
	VectorCopy4(backEnd.color2D, tess.vertexColors[ numVerts + 2]);
	VectorCopy4(backEnd.color2D, tess.vertexColors[ numVerts + 3 ]);

	tess.xyz[ numVerts ][0] = m[0][0] * (-cmd->w) + m[2][0];
	tess.xyz[ numVerts ][1] = m[0][1] * (-cmd->w) + m[2][1];
	tess.xyz[ numVerts ][2] = 0;

	tess.texCoords[ numVerts ][0][0] = cmd->s1;
	tess.texCoords[ numVerts ][0][1] = cmd->t1;

	tess.xyz[ numVerts + 1 ][0] = m[2][0];
	tess.xyz[ numVerts + 1 ][1] = m[2][1];
	tess.xyz[ numVerts + 1 ][2] = 0;

	tess.texCoords[ numVerts + 1 ][0][0] = cmd->s2;
	tess.texCoords[ numVerts + 1 ][0][1] = cmd->t1;

	tess.xyz[ numVerts + 2 ][0] = m[1][0] * (cmd->h) + m[2][0];
	tess.xyz[ numVerts + 2 ][1] = m[1][1] * (cmd->h) + m[2][1];
	tess.xyz[ numVerts + 2 ][2] = 0;

	tess.texCoords[ numVerts + 2 ][0][0] = cmd->s2;
	tess.texCoords[ numVerts + 2 ][0][1] = cmd->t2;

	tess.xyz[ numVerts + 3 ][0] = m[0][0] * (-cmd->w) + m[1][0] * (cmd->h) + m[2][0];
	tess.xyz[ numVerts + 3 ][1] = m[0][1] * (-cmd->w) + m[1][1] * (cmd->h) + m[2][1];
	tess.xyz[ numVerts + 3 ][2] = 0;

	tess.texCoords[ numVerts + 3 ][0][0] = cmd->s1;
	tess.texCoords[ numVerts + 3 ][0][1] = cmd->t2;

	return (const void *)(cmd + 1);
}

/*
=============
RB_DrawRotatePic2
=============
*/
static const void *RB_RotatePic2 ( const void *data )
{
	const rotatePicCommand_t	*cmd;
	shader_t *shader;

	cmd = (const rotatePicCommand_t *)data;

	// FIXME: HUGE hack
	if (!tr.renderFbo || backEnd.framePostProcessed)
	{
		FBO_Bind(NULL);
	}
	else
	{
		FBO_Bind(tr.renderFbo);
	}

	RB_SetGL2D();

	shader = cmd->shader;
	shader = (shader->remappedShader) ? shader->remappedShader : shader;
	if ( shader != tess.shader ) {
		if ( tess.numIndexes ) {
			RB_EndSurface();
		}
		backEnd.currentEntity = &backEnd.entity2D;
		RB_BeginSurface( shader, 0, 0 );
	}

	RB_CHECKOVERFLOW( 4, 6 );
	int numVerts = tess.numVertexes;
	int numIndexes = tess.numIndexes;

	float angle = DEG2RAD( cmd->a );
	float s = sinf( angle );
	float c = cosf( angle );

	matrix3_t m = {
		{ c, s, 0.0f },
		{ -s, c, 0.0f },
		{ cmd->x, cmd->y, 1.0f }
	};

	tess.numVertexes += 4;
	tess.numIndexes += 6;

	tess.indexes[ numIndexes ] = numVerts + 3;
	tess.indexes[ numIndexes + 1 ] = numVerts + 0;
	tess.indexes[ numIndexes + 2 ] = numVerts + 2;
	tess.indexes[ numIndexes + 3 ] = numVerts + 2;
	tess.indexes[ numIndexes + 4 ] = numVerts + 0;
	tess.indexes[ numIndexes + 5 ] = numVerts + 1;

	VectorCopy4(backEnd.color2D, tess.vertexColors[ numVerts ]);
	VectorCopy4(backEnd.color2D, tess.vertexColors[ numVerts + 1]);
	VectorCopy4(backEnd.color2D, tess.vertexColors[ numVerts + 2]);
	VectorCopy4(backEnd.color2D, tess.vertexColors[ numVerts + 3 ]);

	tess.xyz[ numVerts ][0] = m[0][0] * (-cmd->w * 0.5f) + m[1][0] * (-cmd->h * 0.5f) + m[2][0];
	tess.xyz[ numVerts ][1] = m[0][1] * (-cmd->w * 0.5f) + m[1][1] * (-cmd->h * 0.5f) + m[2][1];
	tess.xyz[ numVerts ][2] = 0;

	tess.texCoords[ numVerts ][0][0] = cmd->s1;
	tess.texCoords[ numVerts ][0][1] = cmd->t1;

	tess.xyz[ numVerts + 1 ][0] = m[0][0] * (cmd->w * 0.5f) + m[1][0] * (-cmd->h * 0.5f) + m[2][0];
	tess.xyz[ numVerts + 1 ][1] = m[0][1] * (cmd->w * 0.5f) + m[1][1] * (-cmd->h * 0.5f) + m[2][1];
	tess.xyz[ numVerts + 1 ][2] = 0;

	tess.texCoords[ numVerts + 1 ][0][0] = cmd->s2;
	tess.texCoords[ numVerts + 1 ][0][1] = cmd->t1;

	tess.xyz[ numVerts + 2 ][0] = m[0][0] * (cmd->w * 0.5f) + m[1][0] * (cmd->h * 0.5f) + m[2][0];
	tess.xyz[ numVerts + 2 ][1] = m[0][1] * (cmd->w * 0.5f) + m[1][1] * (cmd->h * 0.5f) + m[2][1];
	tess.xyz[ numVerts + 2 ][2] = 0;

	tess.texCoords[ numVerts + 2 ][0][0] = cmd->s2;
	tess.texCoords[ numVerts + 2 ][0][1] = cmd->t2;

	tess.xyz[ numVerts + 3 ][0] = m[0][0] * (-cmd->w * 0.5f) + m[1][0] * (cmd->h * 0.5f) + m[2][0];
	tess.xyz[ numVerts + 3 ][1] = m[0][1] * (-cmd->w * 0.5f) + m[1][1] * (cmd->h * 0.5f) + m[2][1];
	tess.xyz[ numVerts + 3 ][2] = 0;

	tess.texCoords[ numVerts + 3 ][0][0] = cmd->s1;
	tess.texCoords[ numVerts + 3 ][0][1] = cmd->t2;

	return (const void *)(cmd + 1);
}

#ifdef REND2_SP
/*
=============
RB_ScissorPic
=============
*/
const void *RB_Scissor(const void *data)
{
	const scissorCommand_t	*cmd;

	cmd = (const scissorCommand_t *)data;

	if (!backEnd.projection2D)
	{
		RB_SetGL2D();
	}

	if (cmd->x >= 0)
	{
		qglScissor(cmd->x, (glConfig.vidHeight - cmd->y - cmd->h), cmd->w, cmd->h);
	}
	else
	{
		qglScissor(0, 0, glConfig.vidWidth, glConfig.vidHeight);
	}

	return (const void *)(cmd + 1);
}
#endif

/*
=============
RB_PrefilterEnvMap
=============
*/

static const void *RB_PrefilterEnvMap(const void *data) {

	const convolveCubemapCommand_t *cmd = (const convolveCubemapCommand_t *)data;

	// finish any 2D drawing if needed
	if (tess.numIndexes)
		RB_EndSurface();

	RB_SetGL2D();

	GL_State(GLS_DEPTHTEST_DISABLE);
	GL_Cull(CT_TWO_SIDED);
	GL_BindToTMU(tr.renderCubeImage, TB_CUBEMAP);

	if (cmd->filterSpecular)
	{
		// GL_BindToTMU may leave another unit active when the binding is cached.
		GL_SelectTexture(TB_CUBEMAP);
		qglGenerateMipmap(GL_TEXTURE_CUBE_MAP);
		if (!cmd->cubemap->image)
		{
			GLenum cubemapFormat = r_hdr->integer ? GL_RGBA16F : GL_RGBA8;
			// The specular roughness chain retains its existing format and size.
			cmd->cubemap->image = R_CreateImage(
				va("*cubeMap%d", cmd->cubemapId), NULL,
				CUBE_MAP_SIZE, CUBE_MAP_SIZE, IMGTYPE_COLORALPHA,
				IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE |
				IMGFLAG_MIPMAP | IMGFLAG_CUBEMAP, cubemapFormat);
		}
		assert(cmd->cubemap->image);

		vec3_t directLight, ambientLight, direction;
		R_LightForPoint(cmd->cubemap->origin, ambientLight, directLight, direction);
		VectorScale(directLight, 1.0f / 255.0f / r_directedScale->value, directLight);
		VectorScale(ambientLight, 1.0f / 255.0f / r_ambientScale->value, ambientLight);
		const vec3_t lumaVec = { 0.2126f, 0.7152f, 0.0722f };
		float maxLuma = MAX(0.0001f, MAX(DotProduct(directLight, lumaVec), DotProduct(ambientLight, lumaVec)));

		int width = cmd->cubemap->image->width;
		int height = cmd->cubemap->image->height;
		const float roughnessMips = (float)CUBE_MAP_ROUGHNESS_MIPS;
		for (int level = 0; level <= CUBE_MAP_ROUGHNESS_MIPS; level++)
		{
			FBO_Bind(tr.filterCubeFbo);
			qglFramebufferTexture(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, cmd->cubemap->image->texnum, level);
			glState.currentFBO->colorImage[0] = cmd->cubemap->image;
			glState.currentFBO->colorBuffers[0] = cmd->cubemap->image->texnum;
			GLSL_BindProgram(&tr.prefilterEnvMapShader);
			GL_SetViewportAndScissor(0, 0, width, height);
			vec4_t viewInfo;
			VectorSet4(viewInfo, maxLuma, level, roughnessMips, level / roughnessMips);
			GLSL_SetUniformVec4(&tr.prefilterEnvMapShader, UNIFORM_VIEWINFO, viewInfo);
			RB_InstantTriangle();
			width /= 2;
			height /= 2;
		}
	}

	if (cmd->filterDiffuse)
	{
		assert(tr.probeAverageImage);
		if (!cmd->cubemap->diffuseIrradianceImage)
		{
			cmd->cubemap->diffuseIrradianceImage = R_CreateImage(
				va("*diffuseIrradiance%d", cmd->cubemapId), NULL,
				DIFFUSE_IRRADIANCE_SIZE, DIFFUSE_IRRADIANCE_SIZE,
				IMGTYPE_COLORALPHA,
				IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE | IMGFLAG_CUBEMAP,
				GL_RGBA16F);
		}

		FBO_Bind(tr.filterCubeFbo);
		qglFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
			tr.probeAverageImage->texnum, 0);
		glState.currentFBO->colorImage[0] = tr.probeAverageImage;
		glState.currentFBO->colorBuffers[0] = tr.probeAverageImage->texnum;
		GLSL_BindProgram(&tr.probeAverageShader);
		GL_SetViewportAndScissor(cmd->cubemapId, 0, 1, 1);
		RB_InstantTriangle();

		qglFramebufferTexture(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
			cmd->cubemap->diffuseIrradianceImage->texnum, 0);
		glState.currentFBO->colorImage[0] = cmd->cubemap->diffuseIrradianceImage;
		glState.currentFBO->colorBuffers[0] = cmd->cubemap->diffuseIrradianceImage->texnum;
		GLSL_BindProgram(&tr.diffuseIrradianceShader);
		GL_SetViewportAndScissor(0, 0, DIFFUSE_IRRADIANCE_SIZE, DIFFUSE_IRRADIANCE_SIZE);
		RB_InstantTriangle();
	}

	return (const void *)(cmd + 1);
}


static void RB_RenderDepthOnly( drawSurf_t *drawSurfs, int numDrawSurfs )
{
	RB_PrepareModelOcclusion(drawSurfs, numDrawSurfs);
	backEnd.depthFill = qtrue;

	bool needVelocityBuffer = 
		!(backEnd.viewParms.flags & VPF_DEPTHSHADOW) &&
		tr.depthVelocityFbo != nullptr;
	FBO_t *oldFbo = glState.currentFBO;
	if (needVelocityBuffer)
	{
		FBO_Bind(tr.depthVelocityFbo);
	}
	else if (RB_WeatherImpactPass())
	{
		qglColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
	}
	else
	{
		qglColorMask(GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE);
	}

	// r_depthPrepassVerify: the depth-only velocity programs against lightall /
	// generic. One family writes the depth, the other draws again with LESS
	// and no depth write; any sample that passes is nearer in the second
	// family. The order alternates per frame, so 0 both ways = bit-identical.
	const bool verify = r_depthPrepassVerify->integer && r_depthPrepassFast->integer &&
		!needVelocityBuffer && !RB_WeatherImpactPass() &&
		!(backEnd.viewParms.flags & VPF_DEPTHSHADOW);
	static int verifyFrame;
	const bool legacyFirst = verify && (++verifyFrame & 1);

	backEnd.depthPrepassLegacy = legacyFirst;
	RB_RenderDrawSurfList(drawSurfs, numDrawSurfs);
	backEnd.depthPrepassLegacy = false;

	if (verify)
	{
		static GLuint query;
		if (!query)
			qglGenQueries(1, &query);
		backEnd.depthPrepassLegacy = !legacyFirst;
		backEnd.depthPrepassCompare = true;
		qglBeginQuery(GL_SAMPLES_PASSED, query);
		RB_RenderDrawSurfList(drawSurfs, numDrawSurfs);
		qglEndQuery(GL_SAMPLES_PASSED);
		backEnd.depthPrepassCompare = false;
		backEnd.depthPrepassLegacy = false;

		GLuint nearer = 0;
		qglGetQueryObjectuiv(query, GL_QUERY_RESULT, &nearer);
		ri.Printf(PRINT_ALL, "depth prepass verify: %s nearer than %s: %u samples (%d surfs)\n",
			legacyFirst ? "fast" : "legacy", legacyFirst ? "legacy" : "fast",
			nearer, numDrawSurfs);
	}

	if (needVelocityBuffer)
		FBO_Bind(oldFbo);

	qglColorMask(
		!backEnd.colorMask[0],
		!backEnd.colorMask[1],
		!backEnd.colorMask[2],
		!backEnd.colorMask[3]);
	GL_ResetScreenAuxWrite();
	backEnd.depthFill = qfalse;

	if (tr.msaaResolveVelocityFbo && needVelocityBuffer)
	{
		FBO_FastBlit(
			tr.depthVelocityFbo, NULL,
			tr.msaaResolveVelocityFbo, NULL,
			GL_COLOR_BUFFER_BIT,
			GL_NEAREST);
	}

	// Only resolve the main pass depth
	if (tr.msaaResolveFbo && backEnd.viewParms.targetFbo == tr.renderFbo)
	{
		FBO_FastBlit(
			tr.renderFbo, NULL,
			tr.msaaResolveFbo, NULL,
			GL_DEPTH_BUFFER_BIT,
			GL_NEAREST);
	}
	else if (tr.renderFbo == NULL)
	{
		// If we're rendering directly to the screen, copy the depth to a texture
		GL_BindToTMU(tr.renderDepthImage, 0);
		qglCopyTexImage2D(
			GL_TEXTURE_2D, 0,
			GL_DEPTH_COMPONENT24, 0,
			0, glConfig.vidWidth,
			glConfig.vidHeight, 0);
	}
}

static void RB_RenderMainPass( drawSurf_t *drawSurfs, int numDrawSurfs )
{
	if ( backEnd.viewParms.flags & VPF_DEPTHSHADOW )
	{
		return;
	}

	RB_RenderDrawSurfList(drawSurfs, numDrawSurfs);

	const int extrasTimer = backEnd.viewParms.viewParmType == VPT_MAIN ?
		RB_ScreenBeginTimer("Sub main extras") : -1;
	// under clouds the sun was drawn before their composite (RB_CloudsDrawSunEarly)
	if (r_drawSun->integer && !backEnd.cloudSunDrawn)
	{
		RB_DrawSun(0.1f, tr.sunShader);
	}

	if (r_drawSunRays->integer)
	{
		FBO_t *oldFbo = glState.currentFBO;
		FBO_Bind(tr.sunRaysFbo);

		qglClearColor( 0.0f, 0.0f, 0.0f, 1.0f );
		qglClear( GL_COLOR_BUFFER_BIT );

		tr.sunFlareQueryActive[tr.sunFlareQueryIndex] = qtrue;
		qglBeginQuery(GL_SAMPLES_PASSED, tr.sunFlareQuery[tr.sunFlareQueryIndex]);

		RB_DrawSun(0.3f, tr.sunFlareShader);

		qglEndQuery(GL_SAMPLES_PASSED);

		// the rays start from what the clouds let through
		RB_CloudsSunRaysMask();

		FBO_Bind(oldFbo);
	}

	// r_fxGpuParticles / r_fxDistortion (tr_fxupgrades.cpp): after every
	// transparent surface of the main view, before the stencil shadows
	RB_FxUpgradesView();
	// darken down any stencil shadows
	RB_ShadowFinish();

	RB_RenderFlares();
	RB_ScreenEndTimer(extrasTimer);
}

static void RB_RenderAllDepthRelatedPasses( drawSurf_t *drawSurfs, int numDrawSurfs )
{
	if ( backEnd.refdef.rdflags & RDF_NOWORLDMODEL )
	{
		return;
	}

	bool rockEdge = false;
	if (RB_RockEdgeWantsView())
	{
		for (int i = 0; i < numDrawSurfs && !rockEdge; ++i)
		{
			shader_t *shader;
			int entity, cubemap, postRender;
			R_DecomposeSort(drawSurfs[i].sort, &entity, &shader, &cubemap, &postRender);
			rockEdge = RB_RockEdgeEligible(shader, *drawSurfs[i].surface, entity);
		}
	}
	if ( !r_depthPrepass->integer && !RB_SSDMWantsView() && !rockEdge &&
		!(r_ltcSaberShadows->integer == 2 &&
			backEnd.viewParms.viewParmType == VPT_MAIN) &&
		!(backEnd.viewParms.flags & VPF_DEPTHSHADOW) )
	{
		return;
	}

	FBO_t *oldFbo = glState.currentFBO;

	if (backEnd.viewParms.flags & VPF_DEPTHCLAMP)
	{
		qglEnable(GL_DEPTH_CLAMP);
	}

	const int prepassTimer = (backEnd.viewParms.flags & VPF_DEPTHSHADOW) ? -1 : RB_ScreenBeginTimer("Depth prepass");
	RB_RenderDepthOnly(drawSurfs, numDrawSurfs);
	RB_ScreenEndTimer(prepassTimer);

	if (RB_SSDMWantsView())
	{
		const int timer = RB_ScreenBeginTimer("SSDM");
		RB_SSDMBeginCapture();
		backEnd.depthFill = qtrue;
		RB_RenderDrawSurfList(drawSurfs, numDrawSurfs);
		backEnd.depthFill = qfalse;
		RB_SSDMEndCapture();
		RB_SSDMResolve();
		RB_ScreenEndTimer(timer);
		FBO_Bind(oldFbo);
		SetViewportAndScissor();
	}
	if (rockEdge)
	{
		const int timer = RB_ScreenBeginTimer("Rock edge capture");
		RB_RockEdgeBeginCapture();
		backEnd.depthFill = qtrue;
		RB_RenderDrawSurfList(drawSurfs, numDrawSurfs);
		backEnd.depthFill = qfalse;
		RB_RockEdgeEndCapture();
		RB_ScreenEndTimer(timer);
	}
	RB_ScreenPrepareSaberDepth();

	// r_sunShadowMode 2 / r_dlightMode 3: traced visibility of this view
	RB_RenderRtShadows();

	// SSAO / GTAO / contact shadows for the main pass of this view (tr_ao.cpp)
	RB_RenderScreenSpaceLighting();

	// froxel volumetric fog of the main view (tr_volumetric.cpp)
	RB_VolumetricBuild();

	// reset viewport and scissor
	FBO_Bind(oldFbo);
	SetViewportAndScissor();

	if (backEnd.viewParms.flags & VPF_DEPTHCLAMP)
	{
		qglDisable(GL_DEPTH_CLAMP);
	}
}

static void RB_UpdateCameraConstants(gpuFrame_t *frame)
{
	for (int i = 0; i < tr.numCachedViewParms; i++)
	{
		backEnd.viewParms = tr.cachedViewParms[i];
		const float zmax = tr.cachedViewParms[i].zFar;
		const float zmin = tr.cachedViewParms[i].zNear;

		const float ymax = zmax * tanf(backEnd.viewParms.fovY * M_PI / 360.0f);
		const float xmax = zmax * tanf(backEnd.viewParms.fovX * M_PI / 360.0f);

		vec3_t viewBasis[3];

		VectorNormalize(tr.cachedViewParms[i].ori.axis[0]);
		VectorNormalize(tr.cachedViewParms[i].ori.axis[1]);
		VectorNormalize(tr.cachedViewParms[i].ori.axis[2]);

		VectorScale(tr.cachedViewParms[i].ori.axis[0], zmax, viewBasis[0]);
		VectorScale(tr.cachedViewParms[i].ori.axis[1], xmax, viewBasis[1]);
		VectorScale(tr.cachedViewParms[i].ori.axis[2], ymax, viewBasis[2]);

		CameraBlock cameraBlock = {};
		Matrix16Multiply(
			tr.cachedViewParms[i].projectionMatrix,
			tr.cachedViewParms[i].world.modelViewMatrix,
			cameraBlock.viewProjectionMatrix);
		VectorSet4(cameraBlock.viewInfo, zmax / zmin, zmax, 0.0f, 0.0f);
		// ray traced shadows of this view: z = traced light channels, w = sun
		// (1 residual shadow map layers, 2 traced only), tr_rtshadows.cpp
		R_RtShadowsViewInfo(&tr.cachedViewParms[i], &tr.refdef,
			&cameraBlock.viewInfo[2], &cameraBlock.viewInfo[3]);
		if (tr.cachedViewParms[i].flags & VPF_OBJECT_DISK)
			cameraBlock.viewInfo[3] = -1.f;
		VectorCopy(viewBasis[0], cameraBlock.viewForward);
		VectorCopy(viewBasis[1], cameraBlock.viewLeft);
		VectorCopy(viewBasis[2], cameraBlock.viewUp);
		VectorCopy(tr.cachedViewParms[i].ori.origin, cameraBlock.viewOrigin);
		RB_ForwardPlusCameraParams(tr.cachedViewParms[i].currentViewParm, &cameraBlock);

		// Scrolled cascades reuse depth rasterized under an older translation.
		// Float rounding of M * v differs per translation, which moves vertices
		// by ~1e-5 pixel: coverage flips at edges passing ~1/700 pixel from a
		// texel centre (10-29 ffa3 trace: a wall corner, error 0.52) and depth
		// differs in thousands of copied texels. Snapping the translation-free
		// part to the 1/256 pixel raster grid and adding a grid-aligned
		// translation makes an integer texel scroll exact (generic.glsl and
		// lightall.glsl; the static depth fill runs lightall).
		const int snapWidth = tr.cachedViewParms[i].viewportWidth;
		const int snapHeight = tr.cachedViewParms[i].viewportHeight;
		if (r_sunShadowCache->integer == 2 && r_sunShadowMode->integer &&
			(tr.cachedViewParms[i].flags & VPF_SHADOWCASCADES) &&
			(tr.cachedViewParms[i].flags & VPF_ORTHOGRAPHIC) &&
			snapWidth > 0 && snapHeight > 0 &&
			!(snapWidth & (snapWidth - 1)) && !(snapHeight & (snapHeight - 1)))
		{
			const double stepsX = 128.0 * snapWidth, stepsY = 128.0 * snapHeight;
			VectorSet4(cameraBlock.sunShadowSnap, (float)stepsX, (float)stepsY,
				(float)(floor(cameraBlock.viewProjectionMatrix[12] * stepsX + 0.5) / stepsX),
				(float)(floor(cameraBlock.viewProjectionMatrix[13] * stepsY + 0.5) / stepsY));
		}

		if (backEnd.viewParms.viewParmType == VPT_MAIN && frame->currentScene == 0)
			memcpy(frame->viewProjectionMatrix, cameraBlock.viewProjectionMatrix, sizeof(matrix_t));

		tr.cameraUboOffsets[tr.cachedViewParms[i].currentViewParm] = RB_AppendConstantsData(
			frame, &cameraBlock, sizeof(cameraBlock));
	}
}

static void RB_UpdateTemporalConstants(gpuFrame_t *frame, gpuFrame_t *previousFrame, const trRefdef_t *refdef)
{
	if (tr.depthVelocityFbo == nullptr || !frame || !previousFrame)
	{
		tr.temporalHistoryValid = qtrue;
		tr.temporalInfoUboOffset = -1;
		return;
	}

	// cuts, teleports, map loads (motion blur only, tr_motionblur.cpp)
	RB_MotionBlurUpdateHistory(frame, previousFrame, refdef);

	TemporalBlock tempBlock = {};
	if (tr.temporalHistoryValid)
		memcpy(tempBlock.previousViewProjectionMatrix, previousFrame->viewProjectionMatrix, sizeof(matrix_t));
	else
		memcpy(tempBlock.previousViewProjectionMatrix, frame->viewProjectionMatrix, sizeof(matrix_t));
	tempBlock.previousTime = previousFrame->time;

	if (R_SMAAMode() == 2)
	{
		const vec2_t jitterPos[2] =
		{
			{0.25f, -.25f},
			{-.25f, 0.25f}
		};
		VectorCopy2(jitterPos[backEndData->realFrameNumber % 2], tempBlock.currentJitter);
		VectorCopy2(jitterPos[(backEndData->realFrameNumber + 1) % 2], tempBlock.previousJitter);
	}
	tr.temporalInfoUboOffset = RB_AppendConstantsData(
		frame, &tempBlock, sizeof(tempBlock));
}

static void RB_UpdateSceneConstants(gpuFrame_t *frame, const trRefdef_t *refdef)
{
	SceneBlock sceneBlock = {};
	VectorCopy4(refdef->sunDir, sceneBlock.primaryLightOrigin);
	VectorCopy(refdef->sunAmbCol, sceneBlock.primaryLightAmbient);
	VectorCopy(refdef->sunCol, sceneBlock.primaryLightColor);
	if (refdef->resolvedSun.canonical)
	{
		// C01: sunCol is already scene illuminance. No second calibration.
		sceneBlock.primaryLightRadius = 1.0f + (refdef->resolvedSun.worldDiffuse ? 2.0f : 0.0f) +
			(refdef->resolvedSun.entityDiffuse ? 4.0f : 0.0f);
	}
	else if (r_pbrPhysical->integer)
	{
		if (r_pbrSunIlluminance->value > 0.0f)
			R_PBRCanonicalColor(refdef->sunCol, r_pbrSunIlluminance->value,
				sceneBlock.primaryLightColor);
		else
			VectorScale(sceneBlock.primaryLightColor,
				tr.world ? tr.world->pbrLegacyCalibration : 1.0f,
				sceneBlock.primaryLightColor);
	}
	if (tr.world != nullptr)
		sceneBlock.globalFogIndex = tr.world->globalFogIndex - 1;
	else
		sceneBlock.globalFogIndex = -1;
	sceneBlock.currentTime = refdef->floatTime;
	sceneBlock.frameTime = refdef->frameTime;
	RB_AOSceneParams(sceneBlock.aoParams, sceneBlock.aoParams2);
	sceneBlock.aoParams[3] = refdef->compareSplitX;
	// r_entityShadowAmbient: the share of a model's grid ambient that the sun
	// shadow darkens like the world lightmap (lightall, SHADOWMAP_MODULATE only)
	sceneBlock.aoParams2[3] = r_sunlightMode->integer == 1 && !R_CompareOff(RC_ENTITYSHADOWAMBIENT) ?
		Com_Clamp(0.0f, 1.0f, r_entityShadowAmbient->value) : 0.0f;
	const float metersPerUnit = R_PBRMetersPerWorldUnit();
	VectorSet4(sceneBlock.pbrParams, metersPerUnit, metersPerUnit * metersPerUnit,
		tr.world ? tr.world->pbrLegacyCalibration : 1.0f,
		r_pbrPhysical->integer ? 1.0f : 0.0f);
	RB_SSGISceneParams(sceneBlock.ssgiParams);
	// constants of this scene are built before its back end runs: the split
	// line comes from refdef, not backEnd.refdef
	R_CompareSceneParams(sceneBlock.compareSplit, sceneBlock.compareMask);
	sceneBlock.compareSplit[0] = refdef->compareSplitX;
	frame->time = refdef->floatTime;

	tr.sceneUboOffset = RB_AppendConstantsData(
		frame, &sceneBlock, sizeof(sceneBlock));
}

static void RB_UpdateLightsConstants(gpuFrame_t *frame, const trRefdef_t *refdef)
{
	LightsBlock lightsBlock = {};
	VectorCopy(refdef->objectDiskDirection, lightsBlock.objectDiskDirection);

	memcpy(lightsBlock.shadowVP1, refdef->sunShadowMvp[0], sizeof(matrix_t));
	memcpy(lightsBlock.shadowVP2, refdef->sunShadowMvp[1], sizeof(matrix_t));
	memcpy(lightsBlock.shadowVP3, refdef->sunShadowMvp[2], sizeof(matrix_t));
	VectorSet4(lightsBlock.shadowSplits,
		refdef->sunShadowSplits[0], refdef->sunShadowSplits[1], refdef->sunShadowSplits[2],
		refdef->sunShadowSplits[2] * 0.9f);
	VectorSet4(lightsBlock.shadowBlend,
		refdef->sunShadowBlendWidths[0], refdef->sunShadowBlendWidths[1],
		refdef->sunShadowSplits[2], float(r_lightSceneObjectSunDebug->integer));
	VectorSet4(lightsBlock.shadowTexelSize,
		refdef->sunShadowTexelSize[0], refdef->sunShadowTexelSize[1],
		refdef->sunShadowTexelSize[2], 1.0f / (float)Q_max(1, r_shadowMapSize->integer));
	VectorSet4(lightsBlock.shadowDepthSpan,
		refdef->sunShadowDepthSpan[0], refdef->sunShadowDepthSpan[1],
		refdef->sunShadowDepthSpan[2], refdef->sunShadowDepthTop);
	VectorSet4(lightsBlock.shadowBias,
		Com_Clamp(0.0f, 8.0f, r_shadowDepthBias->value),
		Com_Clamp(0.0f, 8.0f, r_shadowNormalBias->value),
		Com_Clamp(0.0f, 4.0f, r_shadowSlopeBias->value),
		Com_Clamp(0.0f, 32.0f, r_shadowReceiverBiasClamp->value));
	const float angularRadius = Com_Clamp(0.0f, 8.0f, r_shadowSunAngularDiameter->value) *
		(float)M_PI / 360.0f;
	VectorSet4(lightsBlock.shadowPcss,
		tanf(angularRadius),
		Com_Clamp(0.0f, 256.0f, r_shadowPCSSMaxPenumbra->value),
		r_shadowPCSS->integer && !R_CompareOff(RC_PCSS) ? 1.0f : 0.0f,
		(float)Com_Clampi(0, 2, r_shadowPCSSQuality->integer));
	VectorSet4(lightsBlock.shadowDebug,
		(float)Com_Clampi(0, 13, r_shadowDebug->integer),
		r_dlightShadowBias->integer ? 1.0f : 0.0f,
		(float)Com_Clampi(0, 4, r_spotLightDebug->integer),
		(float)Com_Clampi(-1, 3, r_ltcSaberShadows->integer));
	const int shadowCharacters = Com_Clampi(0, MAX_SUN_SHADOW_CHARACTERS, refdef->numSunShadowCharacters);
	for (int i = 0; i < shadowCharacters; ++i)
		VectorCopy4(refdef->sunShadowCharacters[i], lightsBlock.shadowCharacters[i]);
	VectorSet4(lightsBlock.shadowCharacterInfo, (float)shadowCharacters,
		(float)(refdef->sunShadowHardMask & 7), 0.0f, 0.0f);

	// legacy: the first MAX_DLIGHTS lights, shadow cube i. Forward+: the most
	// important ones (froxel fog), shadow slot or -1 (tr_forwardplus.cpp)
	int lightIndexes[MAX_DLIGHTS];
	int shadowLayers[MAX_DLIGHTS];
	lightsBlock.numLights = R_GetUboDlights(refdef, lightIndexes, shadowLayers);
	const qboolean cookiesActive = R_LightCookiesActive();
	for (int i = 0; i < lightsBlock.numLights; ++i)
	{
		const dlight_t *dlight = refdef->dlights + lightIndexes[i];
		LightsBlock::Light *lightData = lightsBlock.lights + i;

		// w = shadow cube layer (lightall uses the index in the legacy loop)
		VectorSet4(
			lightData->origin,
			dlight->origin[0],
			dlight->origin[1],
			dlight->origin[2],
			(float)shadowLayers[i]);
		VectorCopy(dlight->color, lightData->color);
		lightData->radius = dlight->radius;
		// spot lights (tr_spotlight.cpp); y: shadow of the legacy loop, -1
		// none (it uses the loop index as the cube), 1 projected, 0 cube
		const qboolean projected = (qboolean)(dlight->spotShadowSlot >= 0 &&
			dlight->spotShadowSlot == shadowLayers[i]);
		VectorSet4(lightData->spot, dlight->spotDir[0], dlight->spotDir[1], dlight->spotDir[2],
			dlight->spotCosOuter);
		VectorSet4(lightData->spot2, dlight->spotCosInner,
			(dlight->areaFlags & LS_LOCAL) ? R_LocalSpotTag(dlight->areaFlags) :
			shadowLayers[i] < 0 || !R_DlightCastsShadow(dlight) ? -1.0f : (projected ? 1.0f : 0.0f),
			cookiesActive ? (float)dlight->cookieLayer : -1.0f, dlight->cookieRoll);
		// y: 1 + channel of the traced visibility (r_dlightMode 3), 0 = shadow map
		VectorSet4(lightData->physical, dlight->emitterRadius,
			(float)(R_RtShadowsLightChannel(lightIndexes[i]) + 1),
			R_PackDynamicFxFlags(dlight->areaFlags),
			(dlight->areaFlags & FX_GRID_DIFFUSE) ? -1.0f :
				float((dlight->areaFlags & FX_LIVE_GRID_MASK) >> FX_LIVE_GRID_SHIFT));
	}
	// spot shadow views of this scene, by shadow slot (R_GatherFrameViews)
	for (int i = 0; i < refdef->num_dlights; ++i)
	{
		const dlight_t *dlight = refdef->dlights + i;
		if (dlight->spotShadowSlot >= 0 && dlight->spotShadowSlot < MAX_DLIGHT_SHADOWS)
			memcpy(lightsBlock.spotShadowVP[dlight->spotShadowSlot], dlight->spotShadowVP, sizeof(matrix_t));
	}
	if (r_lightSceneObjectDirect->integer && !(refdef->rdflags & RDF_NOWORLDMODEL))
		for (int i = 0; i < (R_ObjectSpotPairActive() ? 2 : 1); ++i)
			if (unsigned(refdef->objectSpotSlot[i]) < MAX_DLIGHT_SHADOWS)
				memcpy(lightsBlock.spotShadowVP[refdef->objectSpotSlot[i]], refdef->objectSpotVP[i], sizeof(matrix_t));
	// TODO: Add pshadow data

	tr.lightsUboOffset = RB_AppendConstantsData(
		frame, &lightsBlock, sizeof(lightsBlock));
}

static void RB_UpdateFogsConstants(gpuFrame_t *frame)
{
	FogsBlock fogsBlock = {};
	if (tr.world == nullptr)
	{
		fogsBlock.numFogs = 0;
	}
	else
	{
		fogsBlock.numFogs = tr.world->numfogs - 1; // Don't reserve fog 0 as 'null'
	}

	if (fogsBlock.numFogs > MAX_GPU_FOGS)
	{
		ri.Printf(PRINT_DEVELOPER, "Too many fogs in current map. Increase MAX_GPU_FOGS\n");
		fogsBlock.numFogs = MAX_GPU_FOGS;
	}

	for (int i = 0; i < fogsBlock.numFogs; ++i)
	{
		const fog_t *fog = tr.world->fogs + i + 1;
		FogsBlock::Fog *fogData = fogsBlock.fogs + i;

		VectorCopy4(fog->surface, fogData->plane);
		VectorCopy4(fog->color, fogData->color);
		if (r_volumetricFog->integer)
		{
			fogData->depthToOpaque = (-logf(1.5f / 255.0f)) / fog->parms.depthForOpaque * tr.volumetricFogScale * r_volumetricFogScale->value;
		}
		else
		{
			fogData->depthToOpaque = sqrtf(-logf(1.0f / 255.0f)) / fog->parms.depthForOpaque;
		}
		
		fogData->hasPlane = fog->hasSurface;
	}
	if (tr.refdef.doLAGoggles && fogsBlock.numFogs+1 <= MAX_GPU_FOGS)
	{
		FogsBlock::Fog *fogData = fogsBlock.fogs + fogsBlock.numFogs;

		vec4_t color = {
			0.75f,
			0.42f + Q_flrand(0.0f, 1.0f) * 0.025f,
			0.07f,
			1.0f
		};
		const float depthForOpaque = (
			r_volumetricFog->integer ? 
			(-logf(1.0f / 255.0f)) / 700.f :
			sqrtf(-logf(1.0f / 255.0f)) / 700.f);

		VectorCopy4(color, fogData->color);
		fogData->depthToOpaque = depthForOpaque;
		fogData->hasPlane = 0;
		fogsBlock.numFogs++;
	}
	tr.fogsUboOffset = RB_AppendConstantsData(
		frame, &fogsBlock, sizeof(fogsBlock));
}

namespace {
using namespace Rend2LightRecon;
constexpr unsigned kEntityIrradianceCacheSize = 256;
struct EntityIrradianceCache
{
	uint64_t generation = 0;
	vec3_t origin{};
	float spacing = 0;
	Status status = Status::Unavailable;
	int count = 0;
	// Unscaled coefficients, either nine RGB SH values or three RGB L1 samples.
	vec4_t coefficients[9]{};
};
EntityIrradianceCache s_entityIrradiance[kEntityIrradianceCacheSize];
struct EntityIrradianceStats
{
	uint64_t generation = 0;
	int queries = 0, cacheHits = 0, root = 0, body = 0, fallback = 0;
	double microseconds = 0;
};
EntityIrradianceStats s_entityIrradianceStats;

void RB_PackReflectedIrradiance(EntityIrradianceCache &entry, const Snapshot &snapshot)
{
	auto &stats = s_entityIrradianceStats;
	const Vec3 origin(entry.origin[0], entry.origin[1], entry.origin[2]);
	++stats.queries;
	const auto centre = snapshot.SampleReflectedIrradianceSH(origin);
	entry.status = centre.status;
	if (!centre)
		return;
	if (entry.spacing > 0 && centre.value.degree <= 1)
	{
		Vec3 p = origin;
		p.z -= entry.spacing;
		const auto lower = snapshot.SampleReflectedIrradianceSH(p);
		p.z = origin.z + entry.spacing;
		const auto upper = snapshot.SampleReflectedIrradianceSH(p);
		stats.queries += 2;
		// Same convex free-space cell: blending these anchors cannot cross a
		// wall, even when rooms share a region through a distant open door.
		if (lower && upper && lower.value.degree <= 1 && upper.value.degree <= 1 &&
			lower.value.cell == centre.value.cell && upper.value.cell == centre.value.cell &&
			lower.value.region == centre.value.region && upper.value.region == centre.value.region)
		{
			const IrradianceSHSample *body[] = { &lower.value, &centre.value, &upper.value };
			for (int i = 0; i < 3; ++i)
				for (int k = 0; k < 4; ++k)
				{
					const auto &c = body[i]->coefficients[k];
					entry.coefficients[i * 3 + 0][k] = c.x;
					entry.coefficients[i * 3 + 1][k] = c.y;
					entry.coefficients[i * 3 + 2][k] = c.z;
				}
			entry.count = 3;
			return;
		}
	}
	for (int k = 0; k < 9; ++k)
	{
		const auto &c = centre.value.coefficients[k];
		VectorSet(entry.coefficients[k], c.x, c.y, c.z);
	}
	entry.count = 1;
}

void RB_UpdateEntityIrradiance(EntityBlock &block, const trRefEntity_t &entity,
	const Snapshot &snapshot, unsigned entityIndex)
{
	if (entity.e.reType != RT_MODEL || entity.e.renderfx & (RF_VOLUMETRIC | RF_NODEPTH) ||
		(!entity.e.ghoul2 && R_GetModelByHandle(entity.e.hModel)->type == MOD_BRUSH))
		return;
	// A parsed sun can be inseparable from the historical grid on a fast or
	// modulation-only path. Keep that path unless it has a separate sun term.
	if (tr.sunParsed && !entity.sunSplit && (r_sunlightMode->integer != 2 ||
		(!r_normalMapping->integer && !r_specularMapping->integer)))
	{
		++s_entityIrradianceStats.fallback;
		return;
	}
	if (entity.e.nonNormalizedAxes)
	{
		vec3_t cross;
		CrossProduct(entity.e.axis[0], entity.e.axis[1], cross);
		const float det = DotProduct(cross, entity.e.axis[2]);
		if (!std::isfinite(det) || fabsf(det) < 1e-8f)
			return;
	}
	const auto start = std::chrono::steady_clock::now();
	const float *origin = entity.e.renderfx & RF_LIGHTING_ORIGIN ? entity.e.lightingOrigin : entity.e.origin;
	const float spacing = entity.e.ghoul2 ?
		Com_Clamp(4.0f, 20.0f, 0.35f * entity.e.radius * R_MaxEntityAxisScale(&entity)) : 0.0f;
	auto &entry = s_entityIrradiance[entityIndex % kEntityIrradianceCacheSize];
	auto &stats = s_entityIrradianceStats;
	if (entry.generation == snapshot.Generation() && VectorCompare(entry.origin, origin) &&
		entry.spacing == spacing)
		++stats.cacheHits;
	else
	{
		entry = {};
		entry.generation = snapshot.Generation();
		VectorCopy(origin, entry.origin);
		entry.spacing = spacing;
		RB_PackReflectedIrradiance(entry, snapshot);
	}
	if (entry.status == Status::Ok)
	{
		// Lambertian reflected radiance E/pi. Legacy uses the documented
		// fixed scene conversion, independent of the stock grid's transfer.
		const float scale = (r_pbrPhysical->integer ? R_PBRPhysicalToScene() :
			Rend2PBR::kDefaultPhysicalToScene) / float(M_PI);
		for (int i = 0; i < 3; ++i)
		{
			VectorScale4(entry.coefficients[i], scale, block.gridAmbient[i]);
			VectorScale4(entry.coefficients[i + 3], scale, block.gridDirected[i]);
			VectorScale4(entry.coefficients[i + 6], scale, block.gridDirection[i]);
		}
		block.gridMinimum[3] = entry.count == 3 ? -2.0f : -1.0f;
		block.gridScale[0] = entity.e.nonNormalizedAxes ? 1.0f : 0.0f;
		if (entry.count == 3)
		{
			block.gridParams[0] = origin[2];
			block.gridParams[1] = 1.0f / spacing;
			++stats.body;
		}
		else
			++stats.root;
	}
	else
		++stats.fallback;
	stats.microseconds += std::chrono::duration<double, std::micro>(
		std::chrono::steady_clock::now() - start).count();
}
} // namespace

void RB_EntityIrradianceInfo(void)
{
	const auto &s = s_entityIrradianceStats;
	const auto snapshot = R_ReconstructedLighting();
	const bool current = s.generation && s.generation == snapshot.Generation() &&
		r_lightReconUse->integer && r_lightReconEntities->integer;
	const auto stats = current ? s : EntityIrradianceStats{};
	ri.Printf(PRINT_ALL, "entity-irradiance generation=%llu queries=%d hits=%d root=%d body=%d fallback=%d cpu=%.2fus cache=%u bytes ubo-extra=0\n",
		static_cast<unsigned long long>(stats.generation), stats.queries, stats.cacheHits,
		stats.root, stats.body, stats.fallback, stats.microseconds, unsigned(sizeof(s_entityIrradiance)));
}

static void RB_UpdateEntityLightConstants(
	EntityBlock& entityBlock,
	const trRefEntity_t *refEntity, bool liveStyleFallback = false)
{
	static const float normalizeFactor = 1.0f / 255.0f;

	VectorScale(refEntity->ambientLight, normalizeFactor, entityBlock.ambientLight);
	VectorScale(refEntity->directedLight, normalizeFactor, entityBlock.directedLight);
	VectorCopy(refEntity->lightDir, entityBlock.lightOrigin);

	vec3_t lightDir;
	float lightRadius;
	VectorCopy(refEntity->modelLightDir, lightDir);
	lightRadius = 300.0f;
	if (r_shadows->integer == 2)
	{
		lightDir[2] = 0.0f;
		VectorNormalize(lightDir);
		VectorSet(lightDir, lightDir[0] * 0.3f, lightDir[1] * 0.3f, 1.0f);
		lightRadius = refEntity->e.lightingOrigin[2] - refEntity->e.shadowPlane + 64.0f;
	}

	VectorCopy(lightDir, entityBlock.modelLightDir);
	entityBlock.lightOrigin[3] = lightRadius;
	if (refEntity->sunSplit)
	{
		// r_entitySunLight: the directed light without its sun part, along its own
		// direction; the sun is lit per pixel (lightall USE_ENTITY_SUN_SPLIT)
		VectorScale(refEntity->residualLight, normalizeFactor, entityBlock.directedLight);
		VectorCopy(refEntity->residualDir, entityBlock.lightOrigin);
		VectorScale(refEntity->sunSplitLight, normalizeFactor, entityBlock.entitySun);
		entityBlock.entitySun[3] = 1.0f;
	}
	if (entityBlock.gridMinimum[3] < 0.0f ||
		(r_entityLightGrid->integer == 0 && r_entityLightGridDebug->integer == 0))
		return;

	// r_entityLightGridCompare 2: one grid sample per model, without vid_restart
	// Dense BSP textures contain the style values from upload time. The
	// per-model BSP sample above already contains the current style colors.
	int gridMode = liveStyleFallback || R_CompareOff(RC_ENTITYLIGHTGRID) ? 0 : r_entityLightGrid->integer;
	if (refEntity == &tr.worldEntity || refEntity->e.reType != RT_MODEL ||
		!tr.world || !tr.world->lightGridData ||
		(backEnd.refdef.rdflags & RDF_NOWORLDMODEL) ||
		r_fullbright->integer || backEnd.refdef.doLAGoggles)
		gridMode = 0;
	if (gridMode == 2 && (!tr.world->entityGridAmbient ||
		!tr.world->entityGridDirected || !tr.world->entityGridDirection))
		gridMode = 0;
	// the shaders were built for L1 probes (or not): legacy light if the volumes do not match
	if (gridMode == 2 && tr.world->entityGridL1 != R_EntityLightProbesWanted())
		gridMode = 0;

	entityBlock.gridParams[2] = (float)gridMode;
	entityBlock.gridParams[3] = tr.forcedLinearLight ? 1.0f : 0.0f;
	entityBlock.gridScale[0] = r_ambientScale->value;
	entityBlock.gridScale[1] = r_directedScale->value;
	entityBlock.gridScale[2] = tr.world && tr.world->hdrLightGrid ? 1.0f : 0.0f;
	entityBlock.gridScale[3] = (float)((refEntity != &tr.worldEntity &&
		refEntity->e.reType == RT_MODEL && tr.world && tr.world->entityGridAmbient) ?
		r_entityLightGridDebug->integer : 0);
	entityBlock.gridMinimum[3] = tr.hdrLighting ? 65504.0f : tr.identityLightByte * normalizeFactor;
	if (!tr.hdrLighting)
	{
		vec3_t minimum;
		if (refEntity->e.renderfx & RF_MINLIGHT)
		{
			if (refEntity->e.shaderRGBA[0] == 255 && refEntity->e.shaderRGBA[1] == 255 && refEntity->e.shaderRGBA[2] == 0)
				VectorSet(minimum, 255, 255, 0);
			else
				VectorSet(minimum, 16, 96, 150);
		}
		else if (refEntity->e.renderfx & RF_MORELIGHT)
			VectorSet(minimum, 96, 96, 96);
		else
			VectorSet(minimum, 32, 32, 32);
		for (int c = 0; c < 3; c++)
			entityBlock.gridMinimum[c] = minimum[c] * tr.identityLight * normalizeFactor;
	}

	if (gridMode != 1 && entityBlock.gridScale[3] == 0.0f)
		return;

	// The current model bounds are not exposed for Ghoul2. Use its renderer
	// radius as a conservative height until posed bounds become available.
	vec3_t mins, maxs;
	R_ModelBounds(refEntity->e.hModel, mins, maxs);
	float lower = 1e30f, upper = -1e30f;
	if (VectorCompare(mins, maxs))
	{
		float scale = MAX(fabsf(refEntity->e.modelScale[0]),
			MAX(fabsf(refEntity->e.modelScale[1]), fabsf(refEntity->e.modelScale[2])));
		if (scale == 0.0f)
			scale = 1.0f;
		const float radius = MAX(1.0f, refEntity->e.radius * scale);
		lower = refEntity->e.origin[2] - radius;
		upper = refEntity->e.origin[2] + radius;
	}
	else
	{
		for (int corner = 0; corner < 8; corner++)
		{
			float z = refEntity->e.origin[2];
			for (int axis = 0; axis < 3; axis++)
				z += (corner & (1 << axis) ? maxs[axis] : mins[axis]) * refEntity->e.axis[axis][2];
			lower = MIN(lower, z);
			upper = MAX(upper, z);
		}
	}
	entityBlock.gridParams[0] = lower;
	entityBlock.gridParams[1] = 1.0f / MAX(upper - lower, 1.0f);
	const float heights[3] = { 0.12f, 0.5f, 0.88f };
	for (int sample = 0; sample < 3; sample++)
	{
		vec3_t point;
		VectorCopy(refEntity->e.origin, point);
		point[2] = lower + (upper - lower) * heights[sample];
		if (refEntity->e.renderfx & RF_LIGHTING_ORIGIN)
		{
			for (int c = 0; c < 3; c++)
				point[c] += refEntity->e.lightingOrigin[c] - refEntity->e.origin[c];
		}
		vec3_t ambient, directed, direction;
		if (!R_LightForPoint(point, ambient, directed, direction))
			continue;
		for (int c = 0; c < 3; c++)
		{
			entityBlock.gridAmbient[sample][c] = ambient[c] * normalizeFactor;
			entityBlock.gridDirected[sample][c] = directed[c] * normalizeFactor;
			entityBlock.gridDirection[sample][c] = direction[c];
		}
	}
}

static void RB_IsolateReceiver(EntityBlock &block, const trRefEntity_t &ent, bool accepted, const vec3_t eye)
{
	auto view = SceneIsolationView(ent, 2 | 4 | 8 | 16);
	if (!view) return;
	const int flags = r_lightSceneIsolate->integer;
	if (flags & 16)
	{
		const float *p = ent.e.origin;
		ri.Printf(PRINT_ALL, "Isolate view %d %.6f %.6f %.6f %.6f %.6f %.6f\n",
			tr.frameCount, eye[0], eye[1], eye[2], p[0], p[1], p[2]);
	}
	if (flags & 2)
	{
		static SceneIsolationKey key;
		static float axes[12];
		// Column four (the actual translation) must follow the walk.
		if (key.reset(ent, view->generation))
		{
			memcpy(axes, block.modelMatrix, sizeof(axes));
			ri.Printf(PRINT_ALL, "Isolate axes %d\n", tr.frameCount);
		}
		else memcpy(block.modelMatrix, axes, sizeof(axes));
	}
	// Never bypass a rejection or modify the guard's inputs/history.
	if (!accepted) return;
	if (flags & 8)
	{
		memset(block.gridAmbient, 0, sizeof(block.gridAmbient));
		memset(block.gridDirected, 0, sizeof(block.gridDirected));
		memset(block.gridDirection, 0, sizeof(block.gridDirection));
		const float dc = .25f / .282094792f;
		VectorSet(block.gridAmbient[0], dc, dc, dc);
	}
	else if (flags & 4)
	{
		static SceneIsolationKey key;
		static EntityBlock saved;
		if (key.reset(ent, view->generation))
		{
			saved = block;
			ri.Printf(PRINT_ALL, "Isolate SH %d\n", tr.frameCount);
		}
		else
		{
			memcpy(block.gridAmbient, saved.gridAmbient, sizeof(block.gridAmbient));
			memcpy(block.gridDirected, saved.gridDirected, sizeof(block.gridDirected));
			memcpy(block.gridDirection, saved.gridDirection, sizeof(block.gridDirection));
		}
	}
}

static void RB_UpdateEntityMatrixConstants(
	EntityBlock& entityBlock,
	const trRefEntity_t *refEntity)
{
	orientationr_t ori;
	R_RotateForEntity(refEntity, &backEnd.viewParms, &ori);
	Matrix16Copy(ori.modelMatrix, entityBlock.modelMatrix);
}

static void RB_UpdateEntityModelConstants(
	EntityBlock& entityBlock,
	const trRefEntity_t *refEntity)
{
	static const float normalizeFactor = 1.0f / 255.0f;

	entityBlock.fxVolumetricBase = -1.0f;
	if (refEntity->e.renderfx & RF_VOLUMETRIC)
		entityBlock.fxVolumetricBase = refEntity->e.shaderRGBA[0] * normalizeFactor;

	entityBlock.vertexLerp = 0.0f;
	if (refEntity->e.oldframe || refEntity->e.frame)
		if (refEntity->e.oldframe != refEntity->e.frame)
			entityBlock.vertexLerp = refEntity->e.backlerp;

	entityBlock.entityTime = 0.0f;
	if (refEntity != &tr.worldEntity)
		entityBlock.entityTime = -refEntity->e.shaderTime;
}

static void RB_UpdateSkyEntityConstants(gpuFrame_t *frame, const trRefdef_t *refdef)
{
	EntityBlock skyEntityBlock = {};
	skyEntityBlock.fxVolumetricBase = -1.0f;

	if (tr.world && tr.world->skyboxportal)
		Matrix16Translation(tr.skyPortalParms.ori.origin, skyEntityBlock.modelMatrix);
	else
		Matrix16Translation(refdef->vieworg, skyEntityBlock.modelMatrix);
	tr.skyEntityUboOffset = RB_AppendConstantsData(
		frame, &skyEntityBlock, sizeof(skyEntityBlock));
}

static void ComputeDeformValues(
	//const trRefEntity_t *refEntity,
	const shader_t *shader,
	deform_t *type,
	genFunc_t *waveFunc,
	vec4_t deformParams0,
	vec4_t deformParams1)
{
	// u_DeformGen
	*type = DEFORM_NONE;
	*waveFunc = GF_NONE;

	// Handled via the CGEN_DISINTEGRATION_2 color gen, as both just happen at the same time
	/*if (refEntity->e.renderfx & RF_DISINTEGRATE2)
	{
		*type = DEFORM_DISINTEGRATION;
		return;
	}*/

	if (!ShaderRequiresCPUDeforms(shader))
	{
		// only support the first one
		const deformStage_t  *ds = &shader->deforms[0];

		switch (ds->deformation)
		{
		case DEFORM_WAVE:
			*type = DEFORM_WAVE;
			*waveFunc = ds->deformationWave.func;

			deformParams0[0] = ds->deformationWave.base;
			deformParams0[1] = ds->deformationWave.amplitude;
			deformParams0[2] = ds->deformationWave.phase;
			deformParams0[3] = ds->deformationWave.frequency;
			deformParams1[0] = ds->deformationSpread;
			deformParams1[1] = 0.0f;
			deformParams1[2] = 0.0f;
			break;

		case DEFORM_BULGE:
			*type = DEFORM_BULGE;

			deformParams0[0] = 0.0f;
			deformParams0[1] = ds->bulgeHeight; // amplitude
			deformParams0[2] = ds->bulgeWidth;  // phase
			deformParams0[3] = ds->bulgeSpeed * 0.1f;  // frequency
			deformParams1[0] = 0.0f;
			deformParams1[1] = 0.0f;
			deformParams1[2] = 0.0f;

			if (ds->bulgeSpeed == 0.0f && ds->bulgeWidth == 0.0f)
				*type = DEFORM_BULGE_UNIFORM;

			break;

		case DEFORM_MOVE:
			*type = DEFORM_MOVE;
			*waveFunc = ds->deformationWave.func;

			deformParams0[0] = ds->deformationWave.base;
			deformParams0[1] = ds->deformationWave.amplitude;
			deformParams0[2] = ds->deformationWave.phase;
			deformParams0[3] = ds->deformationWave.frequency;
			deformParams1[0] = ds->moveVector[0];
			deformParams1[1] = ds->moveVector[1];
			deformParams1[2] = ds->moveVector[2];

			break;

		case DEFORM_NORMALS:
			*type = DEFORM_NORMALS;

			deformParams0[0] = 0.0f;
			deformParams0[1] = ds->deformationWave.amplitude; // amplitude
			deformParams0[2] = 0.0f;  // phase
			deformParams0[3] = ds->deformationWave.frequency;  // frequency
			deformParams1[0] = 0.0f;
			deformParams1[1] = 0.0f;
			deformParams1[2] = 0.0f;
			break;

		case DEFORM_PROJECTION_SHADOW:
			*type = DEFORM_PROJECTION_SHADOW;
			/*
			deformParams0[0] = backEnd.ori.axis[0][2];
			deformParams0[1] = backEnd.ori.axis[1][2];
			deformParams0[2] = backEnd.ori.axis[2][2];
			deformParams0[3] = backEnd.ori.origin[2] - refEntity->e.shadowPlane;

			vec3_t lightDir;
			VectorCopy(refEntity->modelLightDir, lightDir);
			lightDir[2] = 0.0f;
			VectorNormalize(lightDir);
			VectorSet(lightDir, lightDir[0] * 0.3f, lightDir[1] * 0.3f, 1.0f);

			deformParams1[0] = lightDir[0];
			deformParams1[1] = lightDir[1];
			deformParams1[2] = lightDir[2];*/
			break;

		default:
			break;
		}
	}
}

void RB_AddShaderToShaderInstanceUBO(shader_t *shader)
{
	if (shader->numDeforms != 1 && !shader->portalRange && !shader->timeOffset)
	{
		shader->ShaderInstanceUboOffset = -1;
		return;
	}

	ShaderInstanceBlock shaderInstanceBlock = {};
	ComputeDeformValues(
		shader,
		(deform_t *)&shaderInstanceBlock.deformType,
		(genFunc_t *)&shaderInstanceBlock.deformFunc,
		shaderInstanceBlock.deformParams0,
		shaderInstanceBlock.deformParams1);
	shaderInstanceBlock.portalRange = shader->portalRange;
	shaderInstanceBlock.time = -shader->timeOffset;

	shader->ShaderInstanceUboOffset = RB_AddShaderInstanceBlock((void*)&shaderInstanceBlock);
}

// Dynamic ambient overlay on the entity grid. Keep the BSP textures and
// dominant light direction intact. The three unused w components at each
// height hold RGB, except when those slots contain reconstructed SH.
static void RB_AddSaberGrid(EntityBlock& block, const trRefEntity_t& ent,
	const dlight_t *const *blades, int count)
{
	if (!ent.e.ghoul2 || ent.e.reType != RT_MODEL || block.gridMinimum[3] <= -1.0f)
		return;

	const float *origin = ent.e.renderfx & RF_LIGHTING_ORIGIN ? ent.e.lightingOrigin : ent.e.origin;
	// Match the three CPU grid heights. Legacy and GPU grids need their
	// own vertical coordinates for this model-local overlay.
	if (block.gridParams[1] <= 0.0f)
	{
		const float radius = Com_Clamp(16.0f, 48.0f, ent.e.radius * R_MaxEntityAxisScale(&ent));
		block.gridParams[0] = ent.e.origin[2] - radius;
		block.gridParams[1] = 0.5f / radius;
	}
	const float spacing = 0.38f / block.gridParams[1];
	for (int i = 0; i < count; ++i)
	{
		const dlight_t& blade = *blades[i];
		const float reach = blade.radius + spacing;
		if (DistanceSquared(origin, blade.origin) >= reach * reach)
			continue;
		const float range = blade.radius - blade.areaHalfDiagonal;
		const float area = 4.0f * blade.halfWidth * blade.halfHeight;
		for (int j = 0; j < 3; ++j)
		{
			vec3_t point, delta, closest;
			VectorCopy(origin, point);
			point[2] += block.gridParams[0] - ent.e.origin[2] + (0.12f + 0.38f * j) / block.gridParams[1];
			VectorSubtract(point, blade.origin, delta);
			const float along = Com_Clamp(-blade.halfWidth, blade.halfWidth, DotProduct(delta, blade.areaRight));
			VectorMA(blade.origin, along, blade.areaRight, closest);
			const float d2 = DistanceSquared(point, closest);
			if (d2 >= range * range)
				continue;
			trace_t trace = {};
#ifdef REND2_SP
			ri.SV_Trace(&trace, point, vec3_origin, vec3_origin, closest, ENTITYNUM_NONE, CONTENTS_SOLID, G2_NOCOLLIDE, 0);
#else
			ri.CM_BoxTrace(&trace, point, closest, vec3_origin, vec3_origin, 0, CONTENTS_SOLID, 0);
#endif
			if (trace.startsolid || trace.allsolid || trace.fraction < 1.0f)
				continue;
			// Broad, bounded fill only. Direct diffuse and specular stay in LTC.
			const float x = d2 / (range * range);
			const float fade = 1.0f - x * x;
			const float fill = r_ltcSaberGrid->value * 0.35f * area * fade * fade /
				(d2 + 48.0f * 48.0f + area);
			block.gridAmbient[j][3] += blade.color[0] * fill;
			block.gridDirected[j][3] += blade.color[1] * fill;
			block.gridDirection[j][3] += blade.color[2] * fill;
		}
	}
}

static void RB_UpdateEntityConstants(
	gpuFrame_t *frame, const trRefdef_t *refdef)
{
	RB_Md3InstanceBeginScene();
	R_UpdateEntityLightGridTextures(tr.world);
	const bool profileSH = r_characterLightProfile->integer == 1 && !(refdef->rdflags & RDF_NOWORLDMODEL);
	double shUs = 0;
	const dlight_t *blades[MAX_RENDER_DLIGHTS];
	int bladeCount = 0;
	if (!r_characterLighting->integer && r_ltcSaberGrid->value > 0.0f && tr.world && !(refdef->rdflags & RDF_NOWORLDMODEL) &&
		!r_fullbright->integer && !refdef->doLAGoggles && !r_entityLightGridDebug->integer)
	{
		for (int i = 0; i < refdef->num_dlights; ++i)
		{
			const dlight_t& light = refdef->dlights[i];
			if (light.areaType == DLIGHT_LINE && (light.areaFlags & AREALIGHT_DYNAMIC))
				blades[bladeCount++] = &light;
		}
	}
	Rend2LightRecon::Snapshot irradiance;
	if (r_lightReconUse->integer && r_lightReconEntities->integer && tr.world &&
		!(refdef->rdflags & RDF_NOWORLDMODEL) && !r_fullbright->integer &&
		!refdef->doLAGoggles && !r_entityLightGridDebug->integer &&
		(!refdef->resolvedSun.canonical || refdef->resolvedSun.entityDiffuse || r_characterLighting->integer))
		irradiance = R_ReconstructedLighting();
	const bool useIrradiance = irradiance.GetCapability(Rend2LightRecon::Capability::ReflectedIrradianceSH).status ==
		Rend2LightRecon::Status::Ok;
	s_entityIrradianceStats = {};
	if (useIrradiance)
		s_entityIrradianceStats.generation = irradiance.Generation();
	memset(tr.entityUboOffsets, 0, sizeof(tr.entityUboOffsets));
	memset(tr.previousEntityUboOffsets, 0, sizeof(tr.previousEntityUboOffsets));
	const bool spotPairBlock = r_lightSceneObjectSpotPair->integer && glRefConfig.maxUniformBufferBindings > 16 &&
		r_lightSceneObjectDirect->integer && R_SceneGridRequested();
	if (spotPairBlock) {
		const ObjectSpotPairBlock empty{};
		tr.defaultObjectSpotPairUboOffset = RB_AppendConstantsData(frame, &empty, sizeof(empty));
		memset(tr.objectSpotPairUboOffsets, 0, sizeof(tr.objectSpotPairUboOffsets));
	}
	const bool useSpotPair = spotPairBlock && R_ObjectSpotPairActive();

	trRefEntity_t *ent = &tr.worldEntity;
	R_SetupEntityLighting(refdef, ent);

	EntityBlock worldEntityBlock = {};
	RB_UpdateEntityLightConstants(worldEntityBlock, ent);
	RB_UpdateEntityMatrixConstants(worldEntityBlock, ent);
	RB_UpdateEntityModelConstants(worldEntityBlock, ent);
	// Sprites and equivalent model blocks can share the unmarked constants.
	const long commonOffset = RB_AppendConstantsData(frame, &worldEntityBlock, sizeof(worldEntityBlock));
	tr.entityUboOffsets[REFENTITYNUM_WORLD] = commonOffset;
	// Negative values disable volumetric modulation. Reserve -2 for the BSP
	// receiver so inline brush models can keep the same lightmap shader.
	for (int i = 0; i < refdef->num_dlights; ++i)
		if (refdef->dlights[i].areaFlags & FX_SKIP_WORLD_DIFFUSE)
		{
			EntityBlock bspBlock = worldEntityBlock;
			bspBlock.fxVolumetricBase = -2.0f;
			tr.entityUboOffsets[REFENTITYNUM_WORLD] = RB_AppendConstantsData(frame, &bspBlock, sizeof(bspBlock));
			break;
		}

	for (int i = 0; i < refdef->num_entities; i++)
	{
		ent = &refdef->entities[i];
		if (ent->characterRenderCulled)
			continue;

		if (ent->e.reType != RT_MODEL 
			&& ent->e.shaderTime == -worldEntityBlock.entityTime
			&& !(ent->e.renderfx & RF_VOLUMETRIC))
		{
			tr.entityUboOffsets[i] = commonOffset;
			tr.previousEntityUboOffsets[i] = -1;
			continue;
		}

		R_SetupEntityLighting(refdef, ent);

		EntityBlock entityBlock = {};
		const bool character = R_CharacterReceiver(refdef, ent);
		const bool environment = (r_characterLightSources->integer & CHAR_ENVIRONMENT) != 0;
		if (r_lightScene->integer == 2 && r_lightSceneGridTrace->integer && !R_SceneGridRequested() &&
			ent->e.ghoul2 && !(refdef->rdflags & RDF_NOWORLDMODEL) && R_LightSceneSnapshot())
		{
			const float *p = ent->e.renderfx & RF_LIGHTING_ORIGIN ? ent->e.lightingOrigin : ent->e.origin;
			ri.Printf(PRINT_ALL, "GridLegacy %d %p %d %g %g %g\n", tr.frameCount, ent->e.ghoul2,
				ent->e.hModel, p[0], p[1], p[2]);
		}
		ObjectSpotPairBlock spotPair;
		const bool pairReceiver = useSpotPair && ent->e.ghoul2;
		if (pairReceiver) memset(&spotPair, 0, sizeof(spotPair));
		bool liveStyleFallback = false;
		const bool sceneGrid = R_SceneGridRequested() && !character && !useIrradiance &&
			R_SceneGridSample(entityBlock, pairReceiver ? &spotPair : nullptr, *ent, *refdef, liveStyleFallback);
		if (sceneGrid && pairReceiver && spotPair.active())
			tr.objectSpotPairUboOffsets[i] = RB_AppendConstantsData(frame, &spotPair, sizeof(spotPair));
		if (useIrradiance && (character ? environment : (!refdef->resolvedSun.canonical || refdef->resolvedSun.entityDiffuse)))
			RB_UpdateEntityIrradiance(entityBlock, *ent, irradiance, i);
		if (character)
		{
			// Leave gridParams.z at zero even when the BSP GPU grid is enabled.
			// Preserve the independent C04 coefficients above. A valid axis keeps
			// half-vector math finite even though the synthetic direct lobe is zero.
			VectorSet4(entityBlock.lightOrigin, 0, 0, 1, 300);
			VectorSet(entityBlock.modelLightDir, 0, 0, 1);
			if (entityBlock.gridMinimum[3] >= 0)
				VectorScale(ent->ambientLight, 1.0f / 255, entityBlock.ambientLight);
			entityBlock.emitterProbeParams[3] = 1.0f;
			// Sun mode 1 sends a white modulation factor to the world shader.
			// Recover the map sun colour for this receiver, never a BSP grid sample.
			if ((r_characterLightSources->integer & CHAR_SUN) && r_sunlightMode->integer &&
				r_depthPrepass->integer && (tr.sunParsed || r_forceSun->integer || refdef->resolvedSun.canonical))
			{
				if (r_sunlightMode->integer == 1 && !refdef->resolvedSun.canonical)
				{
					float scale = powf(2.0f, r_mapOverBrightBits->integer - tr.overbrightBits - 8);
					if (r_forceSun->integer)
						scale *= r_forceSunLightScale->value;
					VectorScale(tr.sunLight, scale, entityBlock.entitySun);
				}
				entityBlock.entitySun[3] = 2.0f;
			}
		}
		else
			RB_UpdateEntityLightConstants(entityBlock, ent, liveStyleFallback);
		if (bladeCount)
			RB_AddSaberGrid(entityBlock, *ent, blades, bladeCount);
		RB_UpdateEntityMatrixConstants(entityBlock, ent);
		RB_UpdateEntityModelConstants(entityBlock, ent);
		const auto probeStart = profileSH ? std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point{};
		if (!sceneGrid) R_EmitterProbeEntity(entityBlock, refdef, ent, i);
		// Keep the character flag even for receivers outside the SH budget.
		if (entityBlock.emitterProbeParams[3] > 0)
			entityBlock.emitterProbeParams[3] = 1.0f + r_characterPointLimit->value;
		if (profileSH)
			shUs += std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() - probeStart).count();
		if (r_lightSceneIsolate->integer && !(refdef->rdflags & RDF_NOWORLDMODEL))
			RB_IsolateReceiver(entityBlock, *ent, sceneGrid, refdef->vieworg);
		RB_Md3InstanceCacheEntity(i, *ent, entityBlock);

		if (entityBlock == worldEntityBlock)
			tr.entityUboOffsets[i] = commonOffset;
		else
			tr.entityUboOffsets[i] = RB_AppendConstantsData(
				frame, &entityBlock, sizeof(entityBlock));
		tr.previousEntityUboOffsets[i] = -1;

		if (!backEndData->cachePreviousFrameUbos)
			continue;

		// We only want to track models as these might have different model matrices across frames
		if (ent->e.reType != RT_MODEL)
			continue;

		model_t *model = R_GetModelByHandle(ent->e.hModel);
		if (!model)
			continue;

		if (frame->numCachedModelUboOffsets >= MAX_REFENTITIES)
		{
			ri.Printf(PRINT_DEVELOPER, "Too many models to cache, skipping now.\n");
		}
		else
		{
			frame->cachedModelUboOffsets[frame->numCachedModelUboOffsets].type = model->type;
			frame->cachedModelUboOffsets[frame->numCachedModelUboOffsets].hModel = ent->e.hModel;
			if ((model->type == MOD_MDXM || model->type == MOD_BAD) && ent->e.ghoul2)
				frame->cachedModelUboOffsets[frame->numCachedModelUboOffsets].ghoulPointer = ent->e.ghoul2;
			else
				frame->cachedModelUboOffsets[frame->numCachedModelUboOffsets].ghoulPointer = nullptr;

			VectorCopy(ent->e.origin, frame->cachedModelUboOffsets[frame->numCachedModelUboOffsets].origin);
			VectorClear(frame->cachedModelUboOffsets[frame->numCachedModelUboOffsets].velocity);
			frame->cachedModelUboOffsets[frame->numCachedModelUboOffsets].modelUboOffset = tr.entityUboOffsets[i];
			frame->numCachedModelUboOffsets++;
		}

		if (!backEndData->previousFrame || !tr.temporalHistoryValid)
			continue;

		float shortestDistance = 9999999.0f;
		int foundCache = -1;
		for (int j = 0; j < backEndData->previousFrame->numCachedModelUboOffsets; j++)
		{
			modelUboCache_t *currentCache = &backEndData->previousFrame->cachedModelUboOffsets[j];
			if (currentCache->type != model->type)
				continue;

			// ghoul2 models have a unique pointer, so no need to guess later
			if ((model->type == MOD_MDXM || model->type == MOD_BAD) && currentCache->ghoulPointer == ent->e.ghoul2)
			{
				shortestDistance = 0;
				foundCache = j;
				break;
			}
			if (currentCache->hModel != ent->e.hModel)
				continue;
			
			// shortest path, model hasn't moved between frames
			if (VectorCompare(currentCache->origin, ent->e.origin))
			{
				foundCache = j;
				shortestDistance = 0.f;
				break;
			}

			// use the predicted position for matching models
			vec3_t predictedOrigin;
			VectorAdd(currentCache->origin, currentCache->velocity, predictedOrigin);
			float sqrDist = DistanceSquared(predictedOrigin, ent->e.origin);
			if (sqrDist < shortestDistance)
			{
				foundCache = j;
				shortestDistance = sqrDist;
			}
		}

		if (foundCache == -1)
			continue;

		if (frame->numCachedModelUboOffsets <= MAX_REFENTITIES)
			VectorSubtract(
				ent->e.origin,
				backEndData->previousFrame->cachedModelUboOffsets[foundCache].origin,
				frame->cachedModelUboOffsets[frame->numCachedModelUboOffsets-1].velocity);

		tr.previousEntityUboOffsets[i] = backEndData->previousFrame->cachedModelUboOffsets[foundCache].modelUboOffset;
	}

	RB_UpdateSkyEntityConstants(frame, refdef);
	if (profileSH)
		ri.Printf(PRINT_ALL, "charCPU sh=%.1f\n", shUs);
}

static void RB_UpdateGhoul2Constants(gpuFrame_t *frame, const trRefdef_t *refdef, bool includeCulled = false)
{
	for (int i = 0; i < refdef->num_entities; i++)
	{
		const trRefEntity_t *ent = &refdef->entities[i];
		if (ent->characterRenderCulled && (!includeCulled || DistanceSquared(ent->e.origin, refdef->vieworg) > r_emitterProbeDistance->value * r_emitterProbeDistance->value))
			continue;
		if (ent->e.reType != RT_MODEL)
			continue;

		model_t *model = R_GetModelByHandle(ent->e.hModel);
		if (!model)
			continue;

		switch (model->type)
		{
		case MOD_MDXM:
		case MOD_BAD:
		{
			// Transform Bones and upload them
			RB_TransformBones(ent, refdef, backEndData->realFrameNumber, frame);
		}
		break;

		default:
			break;
		}
	}
}

// Source extraction and shadow view gathering must see this scene's pose, not
// the previous draw's bone cache. Upload once, before gathering emitter views;
// the ordinary constants pass reuses these same bone slots.
void RB_PrepareEmitterBones(trRefdef_t *refdef)
{
	refdef->emitterBonesPrepared = qfalse;
	if (!(r_characterLighting->integer && (r_characterLightSources->integer & CHAR_MATERIAL)) &&
		(!r_emitterLightProbes->integer || R_CompareOff(RC_EMITTER_PROBES)) &&
		(!r_emitterShadows->integer || R_CompareOff(RC_EMITTER_SHADOWS)))
		return;
	if (!tr.world || (refdef->rdflags & RDF_NOWORLDMODEL))
		return;
	gpuFrame_t *frame = backEndData->currentFrame;
	RB_BeginConstantsUpdate(frame);
	RB_UpdateGhoul2Constants(frame, refdef, true);
	RB_EndConstantsUpdate(frame);
	refdef->emitterBonesPrepared = qtrue;
}

void RB_UpdateConstants(const trRefdef_t *refdef)
{
	gpuFrame_t *frame = backEndData->currentFrame;
	RB_BeginConstantsUpdate(frame);

	// r_dlightMode 3: which lights are traced; the camera blocks carry the count
	R_RtShadowsAssignLights(refdef);
	// cluster light lists first: the camera blocks carry their grid parameters
	RB_UpdateForwardPlus(frame, refdef);
	RB_UpdateCameraConstants(frame);
	RB_UpdateSceneConstants(frame, refdef);
	RB_UpdateTemporalConstants(frame, backEndData->previousFrame, refdef);
	RB_LeafFlutterBeginFrame(refdef->floatTime, backEndData->previousFrame ?
		backEndData->previousFrame->time : refdef->floatTime);
	RB_UpdateFoliageInteractionConstants(frame, refdef, backEndData->previousFrame ?
		backEndData->previousFrame->time : refdef->floatTime);
	RB_UpdateLightsConstants(frame, refdef);
	RB_UpdateFogsConstants(frame);
	if (!refdef->emitterBonesPrepared)
		RB_UpdateGhoul2Constants(frame, refdef);
	RB_UpdateEntityConstants(frame, refdef);
	// Emissive skinned models use the same current bone matrices as the draw.
	RB_UpdateVolumetricConstants(frame, refdef);

	RB_EndConstantsUpdate(frame);
}

/*
=============
RB_DrawBuffer

=============
*/
static const void	*RB_DrawBuffer( const void *data ) {
	const drawBufferCommand_t	*cmd;

	cmd = (const drawBufferCommand_t *)data;

	// finish any 2D drawing if needed
	if(tess.numIndexes)
		RB_EndSurface();

	return (const void *)(cmd + 1);
}

/*
===============
RB_ShowImages

Draw all the images to the screen, on top of whatever
was there.  This is used to test for texture thrashing.

Also called by RE_EndRegistration
===============
*/
void RB_ShowImages( void ) {
	int		i;
	image_t	*image;
	float	x, y, w, h;
	int		start, end;

	RB_SetGL2D();

	qglClear( GL_COLOR_BUFFER_BIT );

	qglFinish();

	start = ri.Milliseconds();

	image = tr.images;
	for ( i=0 ; i < tr.numImages; i++, image = image->poolNext ) {
		w = glConfig.vidWidth / 20;
		h = glConfig.vidHeight / 15;
		x = i % 20 * w;
		y = i / 20 * h;

		// show in proportional size in mode 2
		if ( r_showImages->integer == 2 ) {
			w *= image->uploadWidth / 512.0f;
			h *= image->uploadHeight / 512.0f;
		}

		{
			vec4_t quadVerts[4];

			GL_Bind(image);

			VectorSet4(quadVerts[0], x, y, 0, 1);
			VectorSet4(quadVerts[1], x + w, y, 0, 1);
			VectorSet4(quadVerts[2], x + w, y + h, 0, 1);
			VectorSet4(quadVerts[3], x, y + h, 0, 1);

			RB_InstantQuad(quadVerts);
		}
	}

	qglFinish();

	end = ri.Milliseconds();
	ri.Printf( PRINT_ALL, "%i msec to draw all images\n", end - start );

}

/*
=============
RB_ColorMask

=============
*/
static const void *RB_ColorMask(const void *data)
{
	const colorMaskCommand_t *cmd = (colorMaskCommand_t *)data;

	// finish any 2D drawing if needed
	RB_EndSurface();

	// reverse color mask, so 0 0 0 0 is the default
	backEnd.colorMask[0] = (qboolean)(!cmd->rgba[0]);
	backEnd.colorMask[1] = (qboolean)(!cmd->rgba[1]);
	backEnd.colorMask[2] = (qboolean)(!cmd->rgba[2]);
	backEnd.colorMask[3] = (qboolean)(!cmd->rgba[3]);

	qglColorMask(cmd->rgba[0], cmd->rgba[1], cmd->rgba[2], cmd->rgba[3]);
	GL_ResetScreenAuxWrite();

	return (const void *)(cmd + 1);
}

/*
=============
RB_PointShadowSlot

r_shadowStaticCache and empty faces: one point/spot shadow slot as a whole
=============
*/
static const void *RB_PointShadowSlot(const void *data)
{
	const pointShadowSlotCommand_t *cmd = (const pointShadowSlotCommand_t *)data;
	if (tess.numIndexes)
		RB_EndSurface();

	const int slot = cmd->slot;
	const int layers = Q_min(Q_max(cmd->layers, 1), 6);
	if (slot < 0 || slot >= MAX_DLIGHT_SHADOWS || !tr.pointShadowArrayImage)
		return (const void *)(cmd + 1);

	// r_shadowStaticCache 2: depth of the cached passes, per slot
	static std::vector<uint16_t> snapshots[MAX_DLIGHT_SHADOWS];
	const size_t layerTexels = (size_t)DSHADOW_MAP_SIZE * DSHADOW_MAP_SIZE;
	if (cmd->op == POINT_SHADOW_SLOT_SNAPSHOT || cmd->op == POINT_SHADOW_SLOT_COMPARE)
	{
		std::vector<uint16_t> current(layerTexels * layers);
		GLint packBuffer, packAlignment;
		qglGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING, &packBuffer);
		qglGetIntegerv(GL_PACK_ALIGNMENT, &packAlignment);
		qglBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
		qglPixelStorei(GL_PACK_ALIGNMENT, 2);
		for (int f = 0; f < layers; ++f)
		{
			FBO_Bind(tr.shadowCubeFbo[slot * 6 + f]);
			qglReadPixels(0, 0, DSHADOW_MAP_SIZE, DSHADOW_MAP_SIZE, GL_DEPTH_COMPONENT,
				GL_UNSIGNED_SHORT, current.data() + layerTexels * f);
		}
		qglPixelStorei(GL_PACK_ALIGNMENT, packAlignment);
		qglBindBuffer(GL_PIXEL_PACK_BUFFER, packBuffer);
		if (cmd->op == POINT_SHADOW_SLOT_SNAPSHOT)
			snapshots[slot].swap(current);
		else if (snapshots[slot].size() == current.size())
		{
			size_t differ = 0;
			int maxDelta = 0;
			for (size_t t = 0; t < current.size(); ++t)
			{
				const int delta = abs((int)current[t] - (int)snapshots[slot][t]);
				if (delta)
				{
					++differ;
					maxDelta = Q_max(maxDelta, delta);
				}
			}
			ri.Printf(PRINT_ALL, "point shadow cache verify: slot %d, %d layers, %u of %u depth texels differ (max %d/65535)\n",
				slot, layers, (unsigned)differ, (unsigned)current.size(), maxDelta);
		}
	}
	if (cmd->op == POINT_SHADOW_SLOT_CLEAR || cmd->op == POINT_SHADOW_SLOT_SNAPSHOT)
	{
		GL_State(GLS_DEFAULT);	// depth writes on for the clear
		for (int f = 0; f < layers; ++f)
		{
			if (!tr.shadowCubeFbo[slot * 6 + f])
				continue;
			FBO_Bind(tr.shadowCubeFbo[slot * 6 + f]);
			GL_SetViewportAndScissor(0, 0, DSHADOW_MAP_SIZE, DSHADOW_MAP_SIZE);
			qglClear(GL_DEPTH_BUFFER_BIT);
		}
	}
	else if ((cmd->op == POINT_SHADOW_SLOT_SAVE || cmd->op == POINT_SHADOW_SLOT_RESTORE) &&
		tr.pointShadowStaticArrayImage && qglCopyImageSubData && slot < tr.pointShadowStaticSlots)
	{
		const GLuint live = tr.pointShadowArrayImage->texnum;
		const GLuint store = tr.pointShadowStaticArrayImage->texnum;
		const qboolean save = (qboolean)(cmd->op == POINT_SHADOW_SLOT_SAVE);
		qglCopyImageSubData(save ? live : store, GL_TEXTURE_2D_ARRAY, 0, 0, 0, slot * 6,
			save ? store : live, GL_TEXTURE_2D_ARRAY, 0, 0, 0, slot * 6,
			DSHADOW_MAP_SIZE, DSHADOW_MAP_SIZE, layers);
	}
	return (const void *)(cmd + 1);
}

/*
=============
RB_ClearDepth

=============
*/
static const void *RB_ClearDepth(const void *data)
{
	const clearDepthCommand_t *cmd = (clearDepthCommand_t *)data;

	// finish any 2D drawing if needed
	if(tess.numIndexes)
		RB_EndSurface();

	// texture swapping test
	if (r_showImages->integer)
		RB_ShowImages();

	if (!tr.renderFbo || backEnd.framePostProcessed)
	{
		FBO_Bind(NULL);
	}
	else
	{
		FBO_Bind(tr.renderFbo);
	}

	qglClear(GL_DEPTH_BUFFER_BIT);

	// if we're doing MSAA, clear the depth texture for the resolve buffer
	if (tr.msaaResolveFbo)
	{
		FBO_Bind(tr.msaaResolveFbo);
		qglClear(GL_DEPTH_BUFFER_BIT);
	}


	return (const void *)(cmd + 1);
}


static bool s_presentWorldDrawn;

/*
=============
RB_SwapBuffers

=============
*/
static const void	*RB_SwapBuffers( const void *data ) {
	const swapBuffersCommand_t	*cmd;

	// finish any 2D drawing if needed
	if ( tess.numIndexes ) {
		RB_EndSurface();
	}

	ResetGhoul2RenderableSurfaceHeap();

	// texture swapping test
	if ( r_showImages->integer ) {
		RB_ShowImages();
	}

	cmd = (const swapBuffersCommand_t *)data;

	// we measure overdraw by reading back the stencil buffer and
	// counting up the number of increments that have happened
	if ( r_measureOverdraw->integer ) {
		int i;
		long sum = 0;
		unsigned char *stencilReadback;

		stencilReadback = (unsigned char *)Hunk_AllocateTempMemory( glConfig.vidWidth * glConfig.vidHeight );
		qglReadPixels( 0, 0, glConfig.vidWidth, glConfig.vidHeight, GL_STENCIL_INDEX, GL_UNSIGNED_BYTE, stencilReadback );

		for ( i = 0; i < glConfig.vidWidth * glConfig.vidHeight; i++ ) {
			sum += stencilReadback[i];
		}

		backEnd.pc.c_overDraw += sum;
		Hunk_FreeTempMemory( stencilReadback );
	}

	if (!backEnd.framePostProcessed)
	{
		if (tr.msaaResolveFbo && r_hdr->integer)
		{
			// Resolving an RGB16F MSAA FBO to the screen messes with the brightness, so resolve to an RGB16F FBO first
			FBO_FastBlit(tr.renderFbo, NULL, tr.msaaResolveFbo, NULL, GL_COLOR_BUFFER_BIT, GL_NEAREST);
			FBO_FastBlit(tr.msaaResolveFbo, NULL, NULL, NULL, GL_COLOR_BUFFER_BIT, GL_NEAREST);
		}
		else if (tr.renderFbo)
		{
			FBO_FastBlit(tr.renderFbo, NULL, NULL, NULL, GL_COLOR_BUFFER_BIT, GL_NEAREST);
		}
	}

	if ( tr.numFramesToCapture > 0 )
	{
		tr.numFramesToCapture--;
		if ( !tr.numFramesToCapture )
		{
			ri.Printf( PRINT_ALL, "Frames captured\n" );
			ri.FS_FCloseFile(tr.debugFile);
			tr.debugFile = 0;
		}
	}

	GLSL_LevelProgressCapture();

	// A hidden in-game frame is complete in the offscreen buffer. Readbacks
	// already use that buffer, and the normal GPU fence still owns this slot.
	static const cvar_t *hiddenWindow = R_Cvar("r_hiddenWindow", "0", CVAR_LATCH, "Render in a hidden window");
	const bool offscreenOnly = tr.presentFbo && hiddenWindow->integer && s_presentWorldDrawn && tr.world;
	s_presentWorldDrawn = false;
	if (!offscreenOnly)
		GLimp_PresentFrame();

	R_NewFrameSync();

	// A window swap normally submits the command queue. Offscreen frames
	// must submit explicitly so recycling the slot does not drive submission.
	if (offscreenOnly)
	{
		const bool trace = r_speeds->integer == 101;
		const int start = trace ? ri.Milliseconds() : 0;
		qglFlush();
		if (trace)
		{
			const int elapsed = ri.Milliseconds() - start;
			if (elapsed >= 20)
				ri.Printf(PRINT_ALL, "Runtime flush: frame %d took %d ms\n", backEndData->realFrameNumber - 1, elapsed);
		}
	}

	GLimp_LogComment( "***************** RB_SwapBuffers *****************\n\n\n" );

	R_PushDebugGroup(AL_NONE, "Done with frame");

	window_t presentWindow = window;
	if (offscreenOnly)
		presentWindow.api = GRAPHICS_API_OPENGL_OFFSCREEN;
	ri.WIN_Present( &presentWindow );

	return (const void *)(cmd + 1);
}

/*
=============
RB_LegacyGlowPrepare

The original dynamic glow chain (r_bloom -1) in glowFboScaled
=============
*/
static void RB_LegacyGlowPrepare(image_t *sceneImage, qboolean rainLensFieldActive)
{
	GL_Cull(CT_TWO_SIDED);
	RB_BloomDownscale(tr.glowImage, tr.glowFboScaled[0], rainLensFieldActive);

	if (r_dynamicGlowBloom->value > 0.0f)
	{
		FBO_Bind(tr.glowFboScaled[0]);
		GL_State(GLS_DEPTHTEST_DISABLE | GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE);
		GL_SetViewportAndScissor(0, 0, tr.renderFbo->width, tr.renderFbo->height);

		GLSL_BindProgram(&tr.highpassShader);
		GL_BindToTMU(sceneImage, 0);
		GLSL_SetUniformVec3(&tr.highpassShader, UNIFORM_TONEMINAVGMAXLINEAR, tr.refdef.toneMinAvgMaxLinear);
		GLSL_SetUniformFloat(&tr.highpassShader, UNIFORM_BLOOMSTRENGTH, r_dynamicGlowBloom->value);

		// Draw fullscreen triangle
		qglDrawArrays(GL_TRIANGLES, 0, 3);
	}

	int numPasses = Com_Clampi(1, ARRAY_LEN(tr.glowFboScaled), r_dynamicGlowPasses->integer);
	for ( int i = 1; i < numPasses; i++ )
		RB_BloomDownscale(tr.glowFboScaled[i - 1], tr.glowFboScaled[i]);

	for ( int i = numPasses - 2; i >= 0; i-- )
		RB_BloomUpscale(tr.glowFboScaled[i + 1], tr.glowFboScaled[i]);
}

/*
=============
RB_DynamicGlowPrepare

Downscaled glow / bloom source for the dynamic glow composite
=============
*/
static void RB_DynamicGlowPrepare(image_t *sceneImage, qboolean rainLensFieldActive)
{
	if (RB_ModernBloomActive())
	{
		// Preserve the dedicated emissive/glow MRT. Optional scene energy is
		// extracted with a soft knee; its default weight is zero so white
		// diffuse surfaces do not automatically become light sources.
		FBO_Bind(tr.glowFboScaled[0]);
		GL_Cull(CT_TWO_SIDED);
		GL_State(GLS_DEPTHTEST_DISABLE);
		GL_SetViewportAndScissor(0, 0, tr.glowFboScaled[0]->width, tr.glowFboScaled[0]->height);
		GLSL_BindProgram(&tr.bloomPrefilter);
		GL_BindToTMU(tr.glowImage, TB_COLORMAP);
		GL_BindToTMU(sceneImage, TB_LIGHTMAP);
		GL_BindToTMU(rainLensFieldActive ? tr.rainLensFieldImage : tr.whiteImage, TB_NORMALMAP);
		vec4_t lensParams = {rainLensFieldActive ? 1.0f : 0.0f, 0.0f,
			R_RainLensRefractionScale(), 0.0f};
		GLSL_SetUniformVec4(&tr.bloomPrefilter, UNIFORM_RAINLENSPARAMS, lensParams);
		vec4_t bloomParams = {r_bloomThreshold->value, r_bloomKnee->value,
			r_bloomSceneIntensity->value, tr.linearLight ? 1.0f : 0.0f};
		GLSL_SetUniformVec4(&tr.bloomPrefilter, UNIFORM_BLOOMPARAMS, bloomParams);
		qglDrawArrays(GL_TRIANGLES, 0, 3);

		int numPasses = Com_Clampi(2, ARRAY_LEN(tr.glowFboScaled), r_dynamicGlowPasses->integer);
		for (int i = 1; i < numPasses; i++)
			RB_BloomDownscale(tr.glowFboScaled[i - 1], tr.glowFboScaled[i]);
		for (int i = numPasses - 2; i >= 1; i--)
			RB_BloomUpscaleModern(tr.glowFboScaled[i + 1], tr.glowFboScaled[i], r_bloomScatter->value);
		return;
	}

	if (R_BloomMode() != -1 || !r_dynamicGlow->integer)
		return;

	RB_LegacyGlowPrepare(sceneImage, rainLensFieldActive);
}

/*
=============
RB_SMAAEdgesAndWeights

SMAA edge detection and blending weights of the current scene image
=============
*/
static void RB_SMAAEdgesAndWeights(image_t *sceneImage)
{
	GL_Cull(CT_TWO_SIDED);
	GL_State(GLS_DEPTHTEST_DISABLE);
	
	FBO_Bind(tr.smaaEdgeFbo);
	GL_SetViewportAndScissor(0, 0, tr.smaaEdgeFbo->width, tr.smaaEdgeFbo->height);
	qglClearBufferfv(GL_COLOR, 0, colorBlack);
	GLSL_BindProgram(&tr.smaaEdgeShader);
	GL_BindToTMU(sceneImage, 0);
	qglDrawArrays(GL_TRIANGLES, 0, 3);

	FBO_Bind(tr.smaaBlendFbo);
	GL_SetViewportAndScissor(0, 0, tr.smaaBlendFbo->width, tr.smaaBlendFbo->height);
	qglClearBufferfv(GL_COLOR, 0, colorBlack);
	GLSL_BindProgram(&tr.smaaBlendShader);
	vec4_t subsamplesIndices;
	if (R_SMAAMode() == 1 || R_SMAAMode() == 3)
		VectorSet4(subsamplesIndices, 0.f, 0.f, 0.f, 0.f);
	else if (R_SMAAMode() == 2)
	{
		if (backEndData->realFrameNumber % 2 == 0)
			VectorSet4(subsamplesIndices, 1.f, 1.f, 1.f, 0.f);
		else
			VectorSet4(subsamplesIndices, 2.f, 2.f, 2.f, 0.f);
	}
	GLSL_SetUniformVec4(&tr.smaaBlendShader, UNIFORM_VIEWINFO, subsamplesIndices);
	GL_BindToTMU(tr.smaaEdgeImage, 0);
	GL_BindToTMU(tr.smaaAreaImage, 1);
	GL_BindToTMU(tr.smaaSearchImage, 2);
	qglDrawArrays(GL_TRIANGLES, 0, 3);
}

/*
=============
RB_SMAATemporalResolve

SMAA T2x: neighborhood blending, temporal resolve into srcFbo and history
update. Needs RB_SMAAEdgesAndWeights first.
=============
*/
static void RB_SMAATemporalResolve(FBO_t *srcFbo, vec4i_t dstBox)
{
	FBO_Bind(tr.smaaResolveFbo);
	GL_SetViewportAndScissor(0, 0, tr.smaaResolveFbo->width, tr.smaaResolveFbo->height);
	GLSL_BindProgram(&tr.smaaResolveShader);
	GL_BindToTMU(tr.renderImage, 0);
	GL_BindToTMU(tr.smaaBlendImage, 1);
	GL_BindToTMU(tr.velocityImage, 2);
	GLSL_SetUniformVec4(&tr.smaaResolveShader, UNIFORM_COLOR, colorWhite);
	qglDrawArrays(GL_TRIANGLES, 0, 3);

	FBO_Bind(srcFbo);
	GL_SetViewportAndScissor(0, 0, srcFbo->width, srcFbo->height);
	GLSL_BindProgram(&tr.smaaTemporalResolveShader);
	GL_BindToTMU(tr.smaaResolveImage, 0);
	// after a camera cut (motion blur history checks) the history is unrelated:
	// resolve against the current frame only
	GL_BindToTMU(tr.temporalHistoryValid ? tr.historyImage : tr.smaaResolveImage, 1);
	GL_BindToTMU(tr.velocityImage, 2);
	GLSL_SetUniformVec4(&tr.smaaResolveShader, UNIFORM_COLOR, colorWhite);
	qglDrawArrays(GL_TRIANGLES, 0, 3);

	FBO_FastBlitFromTexture(tr.renderImage, tr.historyFbo, dstBox, NULL, 0);
}

/*
=============
RB_PostProcess

=============
*/
const void *RB_PostProcess(const void *data)
{
	const postProcessCommand_t *cmd = (const postProcessCommand_t *)data;
	FBO_t *srcFbo;
	vec4i_t srcBox, dstBox;
	qboolean autoExposure;

	// finish any 2D drawing if needed
	if(tess.numIndexes)
		RB_EndSurface();

	if (cmd)
	{
		backEnd.refdef = cmd->refdef;
		backEnd.viewParms = cmd->viewParms;
	}

	srcFbo = tr.renderFbo;
	if (tr.msaaResolveFbo)
	{
		// Resolve the MSAA before anything else
		// Can't resolve just part of the MSAA FBO, so multiple views will suffer a performance hit here
		// A color blit writes the read attachment to EVERY enabled draw
		// attachment. Preserve the already-resolved screen material buffers
		// (also used by the SSR/SSGI debug overlays) instead of filling them
		// with scene color. Glow is resolved separately below when needed.
		FBO_FastBlitIndexed(tr.renderFbo, tr.msaaResolveFbo, 0, 0,
			GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT, GL_NEAREST);
		srcFbo = tr.msaaResolveFbo;

		if ( (R_BloomMode() == -1 && r_dynamicGlow->integer) || RB_ModernBloomActive() )
		{
			FBO_FastBlitIndexed(tr.renderFbo, tr.msaaResolveFbo, 1, 1, GL_COLOR_BUFFER_BIT, GL_NEAREST);
		}
	}

	dstBox[0] = backEnd.viewParms.viewportX;
	dstBox[1] = backEnd.viewParms.viewportY;
	dstBox[2] = backEnd.viewParms.viewportWidth;
	dstBox[3] = backEnd.viewParms.viewportHeight;

	autoExposure = (qboolean)(R_CameraMode() == 2 ||
		(R_CameraMode() == 0 && (r_autoExposure->integer || r_forceAutoExposure->integer)));
	extern cvar_t *r_lightSceneLocalHDR;
	const bool toneMap = r_hdr->integer && (r_toneMap->integer || r_forceToneMap->integer);
	if (r_lightScene->integer == 2 && r_lightSceneLocalHDR->integer && tr.linearLight &&
		r_hdr->integer && srcFbo && R_LightSceneSnapshot())
	{
		const size_t count = size_t(srcFbo->width) * srcFbo->height;
		if (count && count <= 0x7fffffff / (4 * sizeof(float)))
		{
			std::vector<float> rgba(count * 4);
			FBO_t *previous = glState.currentFBO;
			FBO_Bind(srcFbo);
			GLint packBuffer = 0;
			qglGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING, &packBuffer);
			qglBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
			qglReadPixels(0, 0, srcFbo->width, srcFbo->height, GL_RGBA, GL_FLOAT, rgba.data());
			qglBindBuffer(GL_PIXEL_PACK_BUFFER, packBuffer);
			FBO_Bind(previous);
			ri.FS_WriteFile(va("ltc/%d-%dx%d.rgba", r_lightSceneLocalHDR->integer,
				srcFbo->width, srcFbo->height), rgba.data(), int(rgba.size() * sizeof(float)));
		}
	}
	if (r_lightScene->integer == 2 && r_lightSceneMeter->integer && tr.linearLight && r_hdr->integer &&
		srcFbo && srcFbo->width >= 7 && srcFbo->height >= 7 && R_LightSceneSnapshot())
	{
		FBO_t *previous = glState.currentFBO;
		FBO_Bind(srcFbo);
		// An asynchronous screenshot can leave its pixel pack buffer bound.
		// Read into client memory, then restore the pending readback state.
		GLint packBuffer = 0;
		qglGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING, &packBuffer);
		qglBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
		float pixels[49][4]{};
		const int y = Com_Clamp(3, srcFbo->height-4, srcFbo->height*r_lightSceneMeter->integer/100);
		qglReadPixels(srcFbo->width/2-3, y-3, 7, 7, GL_RGBA, GL_FLOAT, pixels);
		qglBindBuffer(GL_PIXEL_PACK_BUFFER, packBuffer);
		FBO_Bind(previous);
		double sum = 0;
		for (auto &p : pixels) sum += .2126*p[0]+.7152*p[1]+.0722*p[2];
		ri.Printf(PRINT_ALL, "SceneMeter %d %d %.9g\n", tr.frameCount, y, sum/49);
	}
	if (r_cameraCaptureHDR->integer)
		RB_CaptureExposureInput(srcFbo, dstBox);
	RB_UpdateGameplayExposure(srcFbo, dstBox, toneMap && autoExposure && !RB_AODebugBypassesToneMap());

#if 0
	if (r_ssao->integer)
	{
		srcBox[0] = backEnd.viewParms.viewportX      * tr.screenSsaoImage->width  / (float)glConfig.vidWidth;
		srcBox[1] = backEnd.viewParms.viewportY      * tr.screenSsaoImage->height / (float)glConfig.vidHeight;
		srcBox[2] = backEnd.viewParms.viewportWidth  * tr.screenSsaoImage->width  / (float)glConfig.vidWidth;
		srcBox[3] = backEnd.viewParms.viewportHeight * tr.screenSsaoImage->height / (float)glConfig.vidHeight;

		//FBO_BlitFromTexture(tr.screenSsaoImage, srcBox, NULL, srcFbo, dstBox, NULL, NULL, GLS_SRCBLEND_DST_COLOR | GLS_DSTBLEND_ZERO);
		srcBox[1] = tr.screenSsaoImage->height - srcBox[1];
		srcBox[3] = -srcBox[3];

		int blendMode = GLS_SRCBLEND_DST_COLOR | GLS_DSTBLEND_ZERO;
		if (r_ssao->integer == 2)
			blendMode = GLS_SRCBLEND_ONE | GLS_DSTBLEND_ZERO;

		FBO_Blit(tr.screenSsaoFbo, srcBox, NULL, srcFbo, dstBox, NULL, NULL, blendMode);
	}
#endif

	// With motion blur the SMAA T2x temporal resolve runs first (its history
	// must stay sharp), then the blur, then bloom (from the blurred HDR scene)
	// and the SMAA 1 edges (of the blurred scene). Without it the order is
	// unchanged. See docs/rend2-motion-blur.md.
	const qboolean motionBlur = RB_MotionBlurActive();

	// Lens rain (screen fixed) takes the same order: after the temporal
	// resolve so the drops stay out of its history, before bloom scene
	// extraction. The dedicated emissive MRT remains independent.
	// r_rainLensCompare 2: the lens water keeps its simulation, not drawn
	const qboolean rainLens = (qboolean)(RB_RainLensUpdate(cmd ? &cmd->rainLens : NULL) &&
		(!R_CompareOff(RC_RAINLENS) || r_rainLensDebug->integer));
	// Rain lens has color only. Keep the resolved scene FBO for the final
	// depth blit even when subsequent color passes use rainLensFbo.
	FBO_t *depthFbo = srcFbo;

	if (motionBlur || rainLens)
	{
		if (R_SMAAMode() == 2)
		{
			RB_SMAAEdgesAndWeights(srcFbo->colorImage[0]);
			RB_SMAATemporalResolve(srcFbo, dstBox);
		}

		// r_motionBlurCompare / r_rainLensCompare 1: the unblurred / dry
		// scene left of the split line
		if (RB_MotionBlur(srcFbo) && !r_motionBlurDebug->integer)
		{
			RB_CompareRestoreLeft(RC_MOTIONBLUR, srcFbo, tr.motionBlurFbo);
			srcFbo = tr.motionBlurFbo;
		}
		if (rainLens)
		{
			RB_RainLens(srcFbo);
			if (!r_rainLensDebug->integer)
			{
				RB_CompareRestoreLeft(RC_RAINLENS, srcFbo, tr.rainLensFbo);
				srcFbo = tr.rainLensFbo;
			}
		}
		RB_DynamicGlowPrepare(srcFbo->colorImage[0], (qboolean)(rainLens && !r_rainLensDebug->integer));

		if (R_SMAAMode() && R_SMAAMode() != 2)
			RB_SMAAEdgesAndWeights(srcFbo->colorImage[0]);
	}
	else
	{
		RB_DynamicGlowPrepare(srcFbo->colorImage[0], qfalse);

		if (R_SMAAMode())
		{
			RB_SMAAEdgesAndWeights(srcFbo->colorImage[0]);
			if (R_SMAAMode() == 2)
				RB_SMAATemporalResolve(srcFbo, dstBox);
		}
	}

	srcBox[0] = backEnd.viewParms.viewportX;
	srcBox[1] = backEnd.viewParms.viewportY;
	srcBox[2] = backEnd.viewParms.viewportWidth;
	srcBox[3] = backEnd.viewParms.viewportHeight;

	float exposure = (R_CameraMode() == 0 ? r_cameraExposure->value : 0.0f) +
		tr.overbrightBits;

	if (srcFbo)
	{
		if (RB_AODebugBypassesToneMap())
		{
			// AO and sun-shadow visibility debug modes are already display values.
			FBO_FastBlit(srcFbo, srcBox, NULL, dstBox, GL_COLOR_BUFFER_BIT, GL_NEAREST);
		}
		else if (toneMap)
		{
			RB_ToneMap(srcFbo, srcBox, NULL, dstBox, autoExposure);
			RB_ExposureDebugPixels(depthFbo, srcBox);
		}
		else if (R_SMAAMode() == 1)
		{
			FBO_Bind(NULL);
			GL_SetViewportAndScissor(0, 0, srcFbo->width, srcFbo->height);
			GLSL_BindProgram(&tr.smaaResolveShader);
			GL_BindToTMU(srcFbo->colorImage[0], 0);
			GL_BindToTMU(tr.smaaBlendImage, 1);
			GL_BindToTMU(tr.velocityImage, 2);
			if (exposure == 0.0f)
			{
				GLSL_SetUniformVec4(&tr.smaaResolveShader, UNIFORM_COLOR, colorWhite);
			}
			else
			{
				vec4_t color;
				color[0] =
				color[1] =
				color[2] = pow(2, exposure);
				color[3] = 1.0f;
				GLSL_SetUniformVec4(&tr.smaaResolveShader, UNIFORM_COLOR, color);
			}
			qglDrawArrays(GL_TRIANGLES, 0, 3);
		}
		else if (exposure == 0.0f)
		{
			FBO_FastBlit(srcFbo, srcBox, NULL, dstBox, GL_COLOR_BUFFER_BIT, GL_NEAREST);
		}
		else
		{
			vec4_t color;

			color[0] =
			color[1] =
			color[2] = pow(2, exposure);
			color[3] = 1.0f;

			FBO_FastBlitFromTexture(srcFbo->colorImage[0], NULL, dstBox, color, 0);
		}

		// Copy depth buffer to the backbuffer for depth culling refractive surfaces
		FBO_FastBlit(depthFbo, srcBox, NULL, dstBox, GL_DEPTH_BUFFER_BIT, GL_NEAREST);
	}

	if (r_drawSunRays->integer && !RB_AODebugBypassesToneMap())
		RB_SunRays(NULL, srcBox, NULL, dstBox);

#if 0
	if (backEnd.refdef.blurFactor > 0.0f)
		RB_BokehBlur(NULL, srcBox, NULL, dstBox, backEnd.refdef.blurFactor);
#endif

	if (r_debugWeather->integer == 2)
	{
		FBO_BlitFromTexture(tr.weatherDepthImage, NULL, NULL, NULL, nullptr, NULL, NULL, 0);
	}
	if (r_rainSplashSurfaceDebug->integer && tr.weatherImpactClassImage)
	{
		// R8 levels are class / 6: black hard-dry, then hard-wet, puddle,
		// water, soil, vegetation, and white metal.
		FBO_BlitFromTexture(tr.weatherImpactClassImage, NULL, NULL, NULL, nullptr, NULL, NULL, 0);
	}
	if (r_waterRainRippleDebug->integer == 1 && tr.weatherImpactClassImage)
	{
		FBO_BlitFromTexture(tr.weatherImpactClassImage, NULL, NULL, NULL,
			nullptr, NULL, NULL, 0);
	}
	else if (r_waterRainRippleDebug->integer == 2 && tr.weatherWaterRippleImpulseImage)
	{
		FBO_BlitFromTexture(tr.weatherWaterRippleImpulseImage, NULL, NULL, NULL,
			nullptr, NULL, NULL, 0);
	}

	if (r_ssao->integer == 2 && tr.screenSsaoImage)
	{
		vec4i_t dstBox;
		VectorSet4(dstBox, 0, glConfig.vidHeight, 512, -512);
		FBO_BlitFromTexture(tr.screenSsaoImage, NULL, NULL, NULL, dstBox, NULL, NULL, 0);
		VectorSet4(dstBox, 512, glConfig.vidHeight, 512, -512);
		FBO_BlitFromTexture(tr.quarterImage[0], NULL, NULL, NULL, dstBox, NULL, NULL, 0);
		VectorSet4(dstBox, 1024, glConfig.vidHeight, 512, -512);
		FBO_BlitFromTexture(tr.quarterImage[1], NULL, NULL, NULL, dstBox, NULL, NULL, 0);
	}

	if (0)
	{
		vec4i_t dstBox;
		VectorSet4(dstBox, 256, glConfig.vidHeight - 256, 256, 256);
		FBO_BlitFromTexture(tr.sunRaysImage, NULL, NULL, NULL, dstBox, NULL, NULL, 0);
	}

#if 0
	if (r_cubeMapping->integer && tr.numCubemaps)
	{
		vec4i_t dstBox;
		int cubemapIndex = R_CubemapForPoint( backEnd.viewParms.ori.origin );

		if (cubemapIndex)
		{
			VectorSet4(dstBox, 0, glConfig.vidHeight - 256, 256, 256);
			//FBO_BlitFromTexture(tr.renderCubeImage, NULL, NULL, NULL, dstBox, &tr.testcubeShader, NULL, 0);
			FBO_BlitFromTexture(tr.cubemaps[cubemapIndex - 1], NULL, NULL, NULL, dstBox, &tr.testcubeShader, NULL, 0);
		}
	}
#endif

	// r_bloomCompare 1: HDR bloom right of the split line (tone map pass), the
	// original glow (r_dynamicGlow) left of it, built now in the same images
	const float bloomSplitX = RB_ModernBloomActive() && r_dynamicGlow->integer != 0 ?
		R_CompareSplitX(RC_BLOOM) : -1.0f;
	if (bloomSplitX >= 0.0f && !RB_AODebugBypassesToneMap())
		RB_LegacyGlowPrepare(srcFbo->colorImage[0], (qboolean)(rainLens && !r_rainLensDebug->integer));

	if (((R_BloomMode() == -1 && r_dynamicGlow->integer != 0) || bloomSplitX >= 0.0f) &&
		!RB_AODebugBypassesToneMap())
	{
		// Composite the glow/bloom texture
		int blendFunc = 0;
		vec4_t color;
		color[0] =
		color[1] =
		color[2] = pow(2, exposure);
		color[3] = 1.0f;

		if ( r_dynamicGlow->integer == 2 )
		{
			// Debug output
			blendFunc = GLS_SRCBLEND_ONE | GLS_DSTBLEND_ZERO;
		}
		else if ( r_dynamicGlowSoft->integer )
		{
			blendFunc = GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE_MINUS_SRC_COLOR;
			color[0] = color[1] = color[2] = r_dynamicGlowIntensity->value;
		}
		else
		{
			blendFunc = GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE;
			color[0] = color[1] = color[2] = r_dynamicGlowIntensity->value;
		}

		if (bloomSplitX >= 0.0f)
		{
			FBO_Bind(NULL);
			GL_SetViewportAndScissor(dstBox[0], dstBox[1], dstBox[2], dstBox[3]);
			GL_CompareScissor(dstBox[0], dstBox[1], (int)bloomSplitX - dstBox[0], dstBox[3]);
			GL_Cull(CT_TWO_SIDED);
			GL_State(GLS_DEPTHTEST_DISABLE | blendFunc);
			GLSL_BindProgram(&tr.textureColorShader[TEXCOLORDEF_SCREEN_TRIANGLE]);
			GL_BindToTMU(tr.glowFboScaled[0]->colorImage[0], TB_COLORMAP);
			GLSL_SetUniformVec4(&tr.textureColorShader[TEXCOLORDEF_SCREEN_TRIANGLE], UNIFORM_COLOR, color);
			RB_InstantTriangle();
			GL_SetViewportAndScissor(dstBox[0], dstBox[1], dstBox[2], dstBox[3]);
		}
		else
			FBO_FastBlitFromTexture(tr.glowFboScaled[0]->colorImage[0], NULL, dstBox, color, blendFunc);
	}

	RB_AODebugOverlay();
	RB_RtShadowsDebugOverlay();
	RB_MotionBlurDebugOverlay();
	RB_RainLensDebugOverlay();
	RB_ScreenSpaceDebugOverlay();
	RB_VolumetricDebugOverlay();
	RB_FoliageFieldDebugOverlay();

	backEnd.framePostProcessed = qtrue;
	FBO_Bind(NULL);
	backEnd.refractionFill = qtrue;
	RB_RenderDrawSurfList(
		backEnd.refdef.drawSurfs + backEnd.refdef.fistDrawSurf,
		backEnd.refdef.numDrawSurfs - tr.refdef.fistDrawSurf);
	backEnd.refractionFill = qfalse;

	// r_<feature>Compare: where the split screen is
	RB_CompareDrawSplitLine();

	return (const void *)(cmd + 1);
}

static const void *RB_BeginTimedBlock( const void *data )
{
	const beginTimedBlockCommand_t *cmd = (const beginTimedBlockCommand_t *)data;
	if ( glRefConfig.timerQuery )
	{
		gpuFrame_t *currentFrame = &backEndData->frames[backEndData->realFrameNumber % MAX_FRAMES];
		gpuTimer_t *timer = currentFrame->timers + currentFrame->numTimers++;

		if ( cmd->timerHandle >= 0 && currentFrame->numTimers <= MAX_GPU_TIMERS )
		{
			gpuTimedBlock_t *timedBlock = currentFrame->timedBlocks + cmd->timerHandle;
			timedBlock->beginTimer = timer->queryName;
			Q_strncpyz(timedBlock->name, cmd->name, sizeof(timedBlock->name));

			currentFrame->numTimedBlocks++;

			qglQueryCounter( timer->queryName, GL_TIMESTAMP );
		}
	}

	return (const void *)(cmd + 1);
}

static const void *RB_EndTimedBlock( const void *data )
{
	const endTimedBlockCommand_t *cmd = (const endTimedBlockCommand_t *)data;
	if ( glRefConfig.timerQuery )
	{
		gpuFrame_t *currentFrame = &backEndData->frames[backEndData->realFrameNumber % MAX_FRAMES];
		gpuTimer_t *timer = currentFrame->timers + currentFrame->numTimers++;

		if ( cmd->timerHandle >= 0 && currentFrame->numTimers <= MAX_GPU_TIMERS )
		{
			gpuTimedBlock_t *timedBlock = currentFrame->timedBlocks + cmd->timerHandle;
			timedBlock->endTimer = timer->queryName;

			qglQueryCounter( timer->queryName, GL_TIMESTAMP );
		}
	}

	return (const void *)(cmd + 1);
}


/*
=============
RB_SkyPortalOccluders

r_skyPortalCull: the skyportal view is drawn first and the main view covers
it wherever the main view has an opaque surface. Before the skyportal draws,
write the main view's opaque world surfaces (no blend, no alpha test, no
deform: DEPTHPREPASS_SIMPLE, collected by R_SkyPortalCollectOccluders) into
the depth buffer at depth 0 with the main camera. Every skyportal fragment
there then fails the depth test, so only the pixels the main view leaves
uncovered are shaded. The main view clears depth before its own passes.
=============
*/
static void RB_SkyPortalOccluders( void )
{
	const drawSurf_t *occluders;
	const viewParms_t *mainParms;
	const int numOccluders = R_SkyPortalTakeOccluders(&occluders, &mainParms);
	if ( numOccluders <= 0 )
		return;

	const viewParms_t skyPortalParms = backEnd.viewParms;
	backEnd.viewParms = *mainParms;
	SetViewportAndScissor();

	backEnd.depthFill = qtrue;
	backEnd.skyPortalOccluders = qtrue;
	qglColorMask(GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE);
	RB_RenderDrawSurfList(const_cast<drawSurf_t *>(occluders), numOccluders);
	qglColorMask(
		!backEnd.colorMask[0],
		!backEnd.colorMask[1],
		!backEnd.colorMask[2],
		!backEnd.colorMask[3]);
	GL_ResetScreenAuxWrite();
	backEnd.skyPortalOccluders = qfalse;
	backEnd.depthFill = qfalse;
	GL_DepthRange(0.0f, 1.0f);

	backEnd.viewParms = skyPortalParms;
	SetViewportAndScissor();
	GL_SetModelviewMatrix(backEnd.viewParms.world.modelViewMatrix);
}

struct savedSunShadowPage_t
{
	uint64_t layoutKey;
	int pageX, pageY;
};

static std::vector<savedSunShadowPage_t> s_savedSunShadowPages;

// R_InvalidateSunShadowCache: a new map / caster generation saves again.
void RB_ResetSunShadowDiskSaves(void)
{
	s_savedSunShadowPages.clear();
	s_savedSunShadowPages.shrink_to_fit();
}

static int RB_SunShadowFloorDiv(int value, int divisor)
{
	int quotient = value / divisor;
	if (value % divisor < 0)
		--quotient;
	return quotient;
}

static int RB_SunShadowCeilDiv(int value, int divisor)
{
	return -RB_SunShadowFloorDiv(-value, divisor);
}

static void RB_SaveSunShadowDiskPages(void)
{
	const viewParms_t& view = backEnd.viewParms;
	FBO_t *target = view.targetFbo;
	if (!target || !tr.world || !view.sunShadowDiskLayoutKey)
		return;

	const int width = target->width;
	const int height = target->height;
	std::vector<float> depth((size_t)width * height);
	FBO_t *oldFbo = glState.currentFBO;
	FBO_Bind(target);
	GLint packBuffer, packAlignment;
	qglGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING, &packBuffer);
	qglGetIntegerv(GL_PACK_ALIGNMENT, &packAlignment);
	// An asynchronous screenshot may leave its PBO bound across frames.
	qglBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
	qglPixelStorei(GL_PACK_ALIGNMENT, 4);
	qglReadPixels(0, 0, width, height, GL_DEPTH_COMPONENT, GL_FLOAT, depth.data());
	qglPixelStorei(GL_PACK_ALIGNMENT, packAlignment);
	qglBindBuffer(GL_PIXEL_PACK_BUFFER, packBuffer);
	FBO_Bind(oldFbo);

	const int firstPageX = RB_SunShadowCeilDiv(
		view.sunShadowDiskOriginX, SUN_SHADOW_DISK_TILE_SIZE);
	const int lastPageX = RB_SunShadowFloorDiv(
		view.sunShadowDiskOriginX + width, SUN_SHADOW_DISK_TILE_SIZE);
	const int firstPageY = RB_SunShadowCeilDiv(
		view.sunShadowDiskOriginY, SUN_SHADOW_DISK_TILE_SIZE);
	const int lastPageY = RB_SunShadowFloorDiv(
		view.sunShadowDiskOriginY + height, SUN_SHADOW_DISK_TILE_SIZE);
	const size_t tilePixels = (size_t)SUN_SHADOW_DISK_TILE_SIZE * SUN_SHADOW_DISK_TILE_SIZE;
	for (int pageY = firstPageY; pageY < lastPageY; ++pageY)
	{
		for (int pageX = firstPageX; pageX < lastPageX; ++pageX)
		{
			qboolean alreadySaved = qfalse;
			for (const savedSunShadowPage_t& old : s_savedSunShadowPages)
			{
				if (old.layoutKey == view.sunShadowDiskLayoutKey &&
					old.pageX == pageX && old.pageY == pageY)
				{
					alreadySaved = qtrue;
					break;
				}
			}
			if (alreadySaved)
				continue;

			std::vector<byte> file(sizeof(sunShadowDiskHeader_t) + tilePixels * sizeof(float));
			sunShadowDiskHeader_t *header = (sunShadowDiskHeader_t *)file.data();
			header->magic = SUN_SHADOW_DISK_MAGIC;
			header->version = SUN_SHADOW_DISK_VERSION;
			header->tileSize = SUN_SHADOW_DISK_TILE_SIZE;
			header->layoutKey = view.sunShadowDiskLayoutKey;
			header->pageX = pageX;
			header->pageY = pageY;
			float *tile = (float *)(header + 1);
			const int sourceX = pageX * SUN_SHADOW_DISK_TILE_SIZE - view.sunShadowDiskOriginX;
			const int sourceY = pageY * SUN_SHADOW_DISK_TILE_SIZE - view.sunShadowDiskOriginY;
			for (int y = 0; y < SUN_SHADOW_DISK_TILE_SIZE; ++y)
			{
				Com_Memcpy(tile + (size_t)y * SUN_SHADOW_DISK_TILE_SIZE,
					depth.data() + (size_t)(sourceY + y) * width + sourceX,
					SUN_SHADOW_DISK_TILE_SIZE * sizeof(float));
			}
			header->checksum = R_SunShadowDiskChecksum(tile, tilePixels);

			char path[MAX_OSPATH];
			R_SunShadowDiskTilePath(path, sizeof(path),
				view.sunShadowDiskLayoutKey, pageX, pageY);
			ri.FS_WriteFile(path, file.data(), (int)file.size());
			// FS_WriteFile reports nothing: a page whose file does not read
			// back byte for byte stays unsaved and is written again later.
			void *written = NULL;
			const int writtenSize = ri.FS_ReadFile(path, &written);
			const bool same = written && writtenSize == (int)file.size() &&
				memcmp(written, file.data(), file.size()) == 0;
			if (written)
				ri.FS_FreeFile(written);
			if (!same)
			{
				ri.Printf(PRINT_DEVELOPER, "Sun shadow disk: could not write %s\n", path);
				continue;
			}
			savedSunShadowPage_t saved = { view.sunShadowDiskLayoutKey, pageX, pageY };
			s_savedSunShadowPages.push_back(saved);
			tr.sunShadowCacheDiskWrites++;
		}
	}
}

/*
=============
RB_DrawSurfs

=============
*/
static const void *RB_DrawSurfs(const void *data) {
	const drawSurfsCommand_t	*cmd;

	// finish any 2D drawing if needed
	if (tess.numIndexes) {
		RB_EndSurface();
	}

	cmd = (const drawSurfsCommand_t *)data;

	backEnd.refdef = cmd->refdef;
	backEnd.viewParms = cmd->viewParms;
	if (backEnd.viewParms.viewParmType == VPT_MAIN &&
		!(backEnd.viewParms.flags & VPF_SHADER_WARMUP) && !(backEnd.refdef.rdflags & RDF_NOWORLDMODEL))
		s_presentWorldDrawn = true;

	RB_ResetModelOcclusion();

	// r_shadowLayered: all faces of a point light cube (R_RenderCubeShadowView)
	backEnd.cubeLayerView = (qboolean)((backEnd.viewParms.flags & VPF_CUBELAYERED) != 0);
	backEnd.cubeLayerMask = 0;
	backEnd.cubeLayerViewProj = backEnd.cubeLayerView ?
		&tr.shadowCubeLayerViewProj[backEnd.viewParms.targetFboLayer][0][0] : nullptr;

	// r_shadowStats: phases of a point light cube face command
	rb_shadowProfileActive = r_shadowStats->integer &&
		(backEnd.viewParms.flags & VPF_POINTCUBE) != 0;
	shadowSubmitProfile_t &prof = rb_shadowSubmitProfile;
	const bool traceView = r_speeds->integer == 101;
	const int bindsBefore = backEnd.pc.c_glslShaderBinds;
	auto t = (rb_shadowProfileActive || traceView) ?
		std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point();
	const auto commandStart = t;
	auto phaseEnd = [&]( int phase ) {
		if ( !rb_shadowProfileActive && !traceView )
			return;
		const auto now = std::chrono::steady_clock::now();
		const double us = std::chrono::duration<double, std::micro>(now - t).count();
		if ( rb_shadowProfileActive )
			prof.us[phase] += us;
		if ( traceView && us >= 25000.0 )
			ri.Printf(PRINT_ALL, "Runtime view: frame %d type %d phase %d took %.3f ms\n",
				backEndData->realFrameNumber, backEnd.viewParms.viewParmType, phase, us / 1000.0);
		t = now;
	};

	const int beginTimer = backEnd.viewParms.viewParmType == VPT_MAIN ?
		RB_ScreenBeginTimer("Sub view begin") : -1;
	RB_WaterSurfaceSetCoverage(cmd->drawSurfs, cmd->numDrawSurfs);
	RB_WeatherRippleUpdate();
	RB_WeatherWetnessUpdate();
	phaseEnd(SHADOWPROF_PRE);

	// clear the z buffer, set the modelview, etc
	RB_SSDMBeginView();
	RB_RockEdgeBeginView();
	RB_BeginDrawingView();
	phaseEnd(SHADOWPROF_BEGINVIEW);
	RB_ScreenEndTimer(beginTimer);

	// r_skyPortalCull: hide the pixels the main view will cover
	if (backEnd.viewParms.viewParmType == VPT_SKYPORTAL && cmd->numDrawSurfs > 0)
		RB_SkyPortalOccluders();

	if (cmd->numDrawSurfs > 0)
	{
		// cloud shadow map of the main view, before the froxel injection and
		// the surfaces sample it (tr_clouds.cpp)
		if (r_clouds->integer)
		{
			RB_CloudsBeginView();
			SetViewportAndScissor();
		}
		phaseEnd(SHADOWPROF_CLOUDS);
		if (r_smokeShadows->integer || r_smokeSunShadows->integer)
			RB_SmokeShadowBuild();

		const double recordExecuteBefore = prof.us[SHADOWPROF_RECORD] + prof.us[SHADOWPROF_EXECUTE];
		const int depthTimer = backEnd.viewParms.viewParmType == VPT_MAIN ?
			RB_ScreenBeginTimer("Sub depth related") : -1;
		RB_RenderAllDepthRelatedPasses(cmd->drawSurfs, cmd->numDrawSurfs);
		RB_ScreenEndTimer(depthTimer);
		if (rb_shadowProfileActive)
		{
			prof.us[SHADOWPROF_DEPTHREST] -=
				prof.us[SHADOWPROF_RECORD] + prof.us[SHADOWPROF_EXECUTE] - recordExecuteBefore;
			// record + execute were added inside: the rest is the remainder
			const auto now = std::chrono::steady_clock::now();
			const double depthUs = std::chrono::duration<double, std::micro>(now - t).count();
			prof.us[SHADOWPROF_DEPTHREST] += depthUs;
			t = now;
		}
		else
			phaseEnd(SHADOWPROF_DEPTHREST);

		RB_RenderMainPass(cmd->drawSurfs, cmd->numDrawSurfs);
		phaseEnd(SHADOWPROF_MAINPASS);
	}
	if (backEnd.viewParms.flags & VPF_SUN_TILE_SAVE_SHADOW)
		RB_SaveSunShadowDiskPages();

	if (rb_shadowProfileActive)
	{
		prof.totalUs += std::chrono::duration<double, std::micro>(
			std::chrono::steady_clock::now() - commandStart).count();
		prof.commands++;
		prof.programBinds += backEnd.pc.c_glslShaderBinds - bindsBefore;
		rb_shadowProfileActive = false;
	}
	backEnd.cubeLayerView = qfalse;
	backEnd.cubeLayerViewProj = nullptr;

	return (const void *)(cmd + 1);
}


/*
====================
RB_ExecuteRenderCommands
====================
*/
void RB_ExecuteRenderCommands( const void *data ) {
	int		t1, t2;

	t1 = ri.Milliseconds ();
	const bool trace = r_speeds->integer == 101;

	while ( 1 ) {
		data = PADP(data, sizeof(void *));
		const int command = *(const int *)data;
		const int start = trace ? ri.Milliseconds() : 0;
		const int frame = trace ? backEndData->realFrameNumber : 0;

		switch ( command ) {
		case RC_SET_COLOR:
			data = RB_SetColor( data );
			break;
		case RC_STRETCH_PIC:
			data = RB_StretchPic( data );
			break;
		case RC_ROTATE_PIC:
			data = RB_RotatePic( data );
			break;
		case RC_ROTATE_PIC2:
			data = RB_RotatePic2( data );
			break;
#ifdef REND2_SP
		case RC_SCISSOR:
			data = RB_Scissor(data);
			break;
#endif
		case RC_DRAW_SURFS:
			data = RB_DrawSurfs( data );
			break;
		case RC_DRAW_BUFFER:
			data = RB_DrawBuffer( data );
			break;
		case RC_SWAP_BUFFERS:
			data = RB_SwapBuffers( data );
			break;
		case RC_SCREENSHOT:
			data = RB_TakeScreenshotCmd( data );
			break;
		case RC_VIDEOFRAME:
			data = RB_TakeVideoFrameCmd( data );
			break;
		case RC_COLORMASK:
			data = RB_ColorMask(data);
			break;
		case RC_CLEARDEPTH:
			data = RB_ClearDepth(data);
			break;
		case RC_CONVOLVECUBEMAP:
			data = RB_PrefilterEnvMap( data );
			break;
		case RC_POSTPROCESS:
			data = RB_PostProcess(data);
			break;
		case RC_BEGIN_TIMED_BLOCK:
			data = RB_BeginTimedBlock(data);
			break;
		case RC_END_TIMED_BLOCK:
			data = RB_EndTimedBlock(data);
			break;
		case RC_FOLIAGE_FIELD:
			data = RB_FoliageFieldCommand(data);
			break;
		case RC_PLANT_BONES:
			data = RB_PlantBonesCommand(data);
			break;
		case RC_POINT_SHADOW_SLOT:
			data = RB_PointShadowSlot(data);
			break;
		case RC_END_OF_LIST:
		default:
			// finish any 2D drawing if needed
			if(tess.numIndexes)
				RB_EndSurface();

			// stop rendering
			t2 = ri.Milliseconds ();
			backEnd.pc.msec = t2 - t1;
			return;
		}

		if (trace)
		{
			const int elapsed = ri.Milliseconds() - start;
			if (elapsed >= 35)
			{
				const char *name = command == RC_DRAW_SURFS ? "draw surfaces" :
					command == RC_POSTPROCESS ? "postprocess" :
					command == RC_SWAP_BUFFERS ? "submit frame" : "other";
				ri.Printf(PRINT_ALL, "Runtime command: frame %d %s (%d) took %d ms\n",
					frame, name, command, elapsed);
			}
		}
	}

}
