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
// tr_main.c -- main control flow for each frame

#include "tr_local.h"
#include "tr_weather.h"

#include <cmath>
#include <cstdint>
#include <memory>
#include <unordered_set>
#include <string.h> // memcpy
#include <vector>
#ifndef REND2_SP
#include "ghoul2/g2_local.h"
#endif
trGlobals_t		tr;

static float	s_flipMatrix[16] = {
	// convert from our coordinate system (looking down X)
	// to OpenGL's coordinate system (looking down -Z)
	0, 0, -1, 0,
	-1, 0, 0, 0,
	0, 1, 0, 0,
	0, 0, 0, 1
};


refimport_t	ri;

// entities that will have procedurally generated surfaces will just
// point at this for their sorting surface
surfaceType_t	entitySurface = SF_ENTITY;

/*
================
R_CompareVert
================
*/
qboolean R_CompareVert(srfVert_t * v1, srfVert_t * v2, qboolean checkST)
{
	int             i;

	for (i = 0; i < 3; i++)
	{
		if (floor(v1->xyz[i] + 0.1) != floor(v2->xyz[i] + 0.1))
		{
			return qfalse;
		}

		if (checkST && ((v1->st[0] != v2->st[0]) || (v1->st[1] != v2->st[1])))
		{
			return qfalse;
		}
	}

	return qtrue;
}

/*
=============
R_CalcNormalForTriangle
=============
*/
void R_CalcNormalForTriangle(vec3_t normal, const vec3_t v0, const vec3_t v1, const vec3_t v2)
{
	vec3_t          udir, vdir;

	// compute the face normal based on vertex points
	VectorSubtract(v2, v0, udir);
	VectorSubtract(v1, v0, vdir);
	CrossProduct(udir, vdir, normal);

	VectorNormalize(normal);
}

/*
=============
R_CalcTangentsForTriangle
http://members.rogers.com/deseric/tangentspace.htm
=============
*/
void R_CalcTangentsForTriangle(vec3_t tangent, vec3_t bitangent,
							   const vec3_t v0, const vec3_t v1, const vec3_t v2,
							   const vec2_t t0, const vec2_t t1, const vec2_t t2)
{
	int             i;
	vec3_t          planes[3];
	vec3_t          u, v;

	for(i = 0; i < 3; i++)
	{
		VectorSet(u, v1[i] - v0[i], t1[0] - t0[0], t1[1] - t0[1]);
		VectorSet(v, v2[i] - v0[i], t2[0] - t0[0], t2[1] - t0[1]);

		VectorNormalize(u);
		VectorNormalize(v);

		CrossProduct(u, v, planes[i]);
	}

	//So your tangent space will be defined by this :
	//Normal = Normal of the triangle or Tangent X Bitangent (careful with the cross product,
	// you have to make sure the normal points in the right direction)
	//Tangent = ( dp(Fx(s,t)) / ds,  dp(Fy(s,t)) / ds, dp(Fz(s,t)) / ds )   or     ( -Bx/Ax, -By/Ay, - Bz/Az )
	//Bitangent =  ( dp(Fx(s,t)) / dt,  dp(Fy(s,t)) / dt, dp(Fz(s,t)) / dt )  or     ( -Cx/Ax, -Cy/Ay, -Cz/Az )

	// tangent...
	tangent[0] = -planes[0][1] / planes[0][0];
	tangent[1] = -planes[1][1] / planes[1][0];
	tangent[2] = -planes[2][1] / planes[2][0];
	VectorNormalize(tangent);

	// bitangent...
	bitangent[0] = -planes[0][2] / planes[0][0];
	bitangent[1] = -planes[1][2] / planes[1][0];
	bitangent[2] = -planes[2][2] / planes[2][0];
	VectorNormalize(bitangent);
}




/*
=============
R_CalcTangentSpace
=============
*/
void R_CalcTangentSpace(vec3_t tangent, vec3_t bitangent, vec3_t normal,
						const vec3_t v0, const vec3_t v1, const vec3_t v2, const vec2_t t0, const vec2_t t1, const vec2_t t2)
{
	vec3_t          cp, u, v;
	vec3_t          faceNormal;

	VectorSet(u, v1[0] - v0[0], t1[0] - t0[0], t1[1] - t0[1]);
	VectorSet(v, v2[0] - v0[0], t2[0] - t0[0], t2[1] - t0[1]);

	CrossProduct(u, v, cp);
	if(fabs(cp[0]) > 10e-6)
	{
		tangent[0] = -cp[1] / cp[0];
		bitangent[0] = -cp[2] / cp[0];
	}

	u[0] = v1[1] - v0[1];
	v[0] = v2[1] - v0[1];

	CrossProduct(u, v, cp);
	if(fabs(cp[0]) > 10e-6)
	{
		tangent[1] = -cp[1] / cp[0];
		bitangent[1] = -cp[2] / cp[0];
	}

	u[0] = v1[2] - v0[2];
	v[0] = v2[2] - v0[2];

	CrossProduct(u, v, cp);
	if(fabs(cp[0]) > 10e-6)
	{
		tangent[2] = -cp[1] / cp[0];
		bitangent[2] = -cp[2] / cp[0];
	}

	VectorNormalize(tangent);
	VectorNormalize(bitangent);

	// compute the face normal based on vertex points
	if ( normal[0] == 0.0f && normal[1] == 0.0f && normal[2] == 0.0f )
	{
		VectorSubtract(v2, v0, u);
		VectorSubtract(v1, v0, v);
		CrossProduct(u, v, faceNormal);
	}
	else
	{
		VectorCopy(normal, faceNormal);
	}

	VectorNormalize(faceNormal);

#if 1
	// Gram-Schmidt orthogonalize
	//tangent[a] = (t - n * Dot(n, t)).Normalize();
	VectorMA(tangent, -DotProduct(faceNormal, tangent), faceNormal, tangent);
	VectorNormalize(tangent);

	// compute the cross product B=NxT
	//CrossProduct(normal, tangent, bitangent);
#else
	// normal, compute the cross product N=TxB
	CrossProduct(tangent, bitangent, normal);
	VectorNormalize(normal);

	if(DotProduct(normal, faceNormal) < 0)
	{
		//VectorInverse(normal);
		//VectorInverse(tangent);
		//VectorInverse(bitangent);

		// compute the cross product T=BxN
		CrossProduct(bitangent, faceNormal, tangent);

		// compute the cross product B=NxT
		//CrossProduct(normal, tangent, bitangent);
	}
#endif

	VectorCopy(faceNormal, normal);
}

void R_CalcTangentSpaceFast(vec3_t tangent, vec3_t bitangent, vec3_t normal,
						const vec3_t v0, const vec3_t v1, const vec3_t v2, const vec2_t t0, const vec2_t t1, const vec2_t t2)
{
	vec3_t          cp, u, v;
	vec3_t          faceNormal;

	VectorSet(u, v1[0] - v0[0], t1[0] - t0[0], t1[1] - t0[1]);
	VectorSet(v, v2[0] - v0[0], t2[0] - t0[0], t2[1] - t0[1]);

	CrossProduct(u, v, cp);
	if(fabs(cp[0]) > 10e-6)
	{
		tangent[0] = -cp[1] / cp[0];
		bitangent[0] = -cp[2] / cp[0];
	}

	u[0] = v1[1] - v0[1];
	v[0] = v2[1] - v0[1];

	CrossProduct(u, v, cp);
	if(fabs(cp[0]) > 10e-6)
	{
		tangent[1] = -cp[1] / cp[0];
		bitangent[1] = -cp[2] / cp[0];
	}

	u[0] = v1[2] - v0[2];
	v[0] = v2[2] - v0[2];

	CrossProduct(u, v, cp);
	if(fabs(cp[0]) > 10e-6)
	{
		tangent[2] = -cp[1] / cp[0];
		bitangent[2] = -cp[2] / cp[0];
	}

	VectorNormalizeFast(tangent);
	VectorNormalizeFast(bitangent);

	// compute the face normal based on vertex points
	VectorSubtract(v2, v0, u);
	VectorSubtract(v1, v0, v);
	CrossProduct(u, v, faceNormal);

	VectorNormalizeFast(faceNormal);

#if 0
	// normal, compute the cross product N=TxB
	CrossProduct(tangent, bitangent, normal);
	VectorNormalizeFast(normal);

	if(DotProduct(normal, faceNormal) < 0)
	{
		VectorInverse(normal);
		//VectorInverse(tangent);
		//VectorInverse(bitangent);

		CrossProduct(normal, tangent, bitangent);
	}

	VectorCopy(faceNormal, normal);
#else
	// Gram-Schmidt orthogonalize
		//tangent[a] = (t - n * Dot(n, t)).Normalize();
	VectorMA(tangent, -DotProduct(faceNormal, tangent), faceNormal, tangent);
	VectorNormalizeFast(tangent);
#endif

	VectorCopy(faceNormal, normal);
}

/*
http://www.terathon.com/code/tangent.html
*/
void R_CalcTexDirs(vec3_t sdir, vec3_t tdir, const vec3_t v1, const vec3_t v2,
				   const vec3_t v3, const vec2_t w1, const vec2_t w2, const vec2_t w3)
{
	float			x1, x2, y1, y2, z1, z2;
	float			s1, s2, t1, t2, r;

	x1 = v2[0] - v1[0];
	x2 = v3[0] - v1[0];
	y1 = v2[1] - v1[1];
	y2 = v3[1] - v1[1];
	z1 = v2[2] - v1[2];
	z2 = v3[2] - v1[2];

	s1 = w2[0] - w1[0];
	s2 = w3[0] - w1[0];
	t1 = w2[1] - w1[1];
	t2 = w3[1] - w1[1];

	r = 1.0f / (s1 * t2 - s2 * t1);

	VectorSet(sdir, (t2 * x1 - t1 * x2) * r, (t2 * y1 - t1 * y2) * r, (t2 * z1 - t1 * z2) * r);
	VectorSet(tdir, (s1 * x2 - s2 * x1) * r, (s1 * y2 - s2 * y1) * r, (s1 * z2 - s2 * z1) * r);
}

void R_CalcTbnFromNormalAndTexDirs(vec3_t tangent, vec3_t bitangent, vec3_t normal, vec3_t sdir, vec3_t tdir)
{
	vec3_t n_cross_t;
	float n_dot_t, handedness;

	// Gram-Schmidt orthogonalize
	n_dot_t = DotProduct(normal, sdir);
	VectorMA(sdir, -n_dot_t, normal, tangent);
	VectorNormalize(tangent);

	// Calculate handedness
	CrossProduct(normal, sdir, n_cross_t);
	handedness = (DotProduct(n_cross_t, tdir) < 0.0f) ? -1.0f : 1.0f;

	// Calculate bitangent
	CrossProduct(normal, tangent, bitangent);
	VectorScale(bitangent, handedness, bitangent);
}

qboolean R_CalcTangentVectors(srfVert_t * dv[3])
{
	int             i;
	float           bb, s, t;
	vec3_t          bary;


	/* calculate barycentric basis for the triangle */
	bb = (dv[1]->st[0] - dv[0]->st[0]) * (dv[2]->st[1] - dv[0]->st[1]) - (dv[2]->st[0] - dv[0]->st[0]) * (dv[1]->st[1] - dv[0]->st[1]);
	if(fabs(bb) < 0.00000001f)
		return qfalse;

	/* do each vertex */
	for(i = 0; i < 3; i++)
	{
		vec3_t bitangent, nxt;

		// calculate s tangent vector
		s = dv[i]->st[0] + 10.0f;
		t = dv[i]->st[1];
		bary[0] = ((dv[1]->st[0] - s) * (dv[2]->st[1] - t) - (dv[2]->st[0] - s) * (dv[1]->st[1] - t)) / bb;
		bary[1] = ((dv[2]->st[0] - s) * (dv[0]->st[1] - t) - (dv[0]->st[0] - s) * (dv[2]->st[1] - t)) / bb;
		bary[2] = ((dv[0]->st[0] - s) * (dv[1]->st[1] - t) - (dv[1]->st[0] - s) * (dv[0]->st[1] - t)) / bb;

		dv[i]->tangent[0] = bary[0] * dv[0]->xyz[0] + bary[1] * dv[1]->xyz[0] + bary[2] * dv[2]->xyz[0];
		dv[i]->tangent[1] = bary[0] * dv[0]->xyz[1] + bary[1] * dv[1]->xyz[1] + bary[2] * dv[2]->xyz[1];
		dv[i]->tangent[2] = bary[0] * dv[0]->xyz[2] + bary[1] * dv[1]->xyz[2] + bary[2] * dv[2]->xyz[2];

		VectorSubtract(dv[i]->tangent, dv[i]->xyz, dv[i]->tangent);
		VectorNormalize(dv[i]->tangent);

		// calculate t tangent vector
		s = dv[i]->st[0];
		t = dv[i]->st[1] + 10.0f;
		bary[0] = ((dv[1]->st[0] - s) * (dv[2]->st[1] - t) - (dv[2]->st[0] - s) * (dv[1]->st[1] - t)) / bb;
		bary[1] = ((dv[2]->st[0] - s) * (dv[0]->st[1] - t) - (dv[0]->st[0] - s) * (dv[2]->st[1] - t)) / bb;
		bary[2] = ((dv[0]->st[0] - s) * (dv[1]->st[1] - t) - (dv[1]->st[0] - s) * (dv[0]->st[1] - t)) / bb;

		bitangent[0] = bary[0] * dv[0]->xyz[0] + bary[1] * dv[1]->xyz[0] + bary[2] * dv[2]->xyz[0];
		bitangent[1] = bary[0] * dv[0]->xyz[1] + bary[1] * dv[1]->xyz[1] + bary[2] * dv[2]->xyz[1];
		bitangent[2] = bary[0] * dv[0]->xyz[2] + bary[1] * dv[1]->xyz[2] + bary[2] * dv[2]->xyz[2];

		VectorSubtract(bitangent, dv[i]->xyz, bitangent);
		VectorNormalize(bitangent);

		// store bitangent handedness
		CrossProduct(dv[i]->normal, dv[i]->tangent, nxt);
		dv[i]->tangent[3] = (DotProduct(nxt, bitangent) < 0.0f) ? -1.0f : 1.0f;

		// debug code
		//% Sys_FPrintf( SYS_VRB, "%d S: (%f %f %f) T: (%f %f %f)\n", i,
		//%     stv[ i ][ 0 ], stv[ i ][ 1 ], stv[ i ][ 2 ], ttv[ i ][ 0 ], ttv[ i ][ 1 ], ttv[ i ][ 2 ] );
	}

	return qtrue;
}

/*
=================
R_CullLocalBox

Returns CULL_IN, CULL_CLIP, or CULL_OUT
=================
*/
int R_CullLocalBox(vec3_t localBounds[2]) {
#if 0
	int		i, j;
	vec3_t	transformed[8];
	float	dists[8];
	vec3_t	v;
	cplane_t	*frust;
	int			anyBack;
	int			front, back;

	if ( r_nocull->integer ) {
		return CULL_CLIP;
	}

	// transform into world space
	for (i = 0 ; i < 8 ; i++) {
		v[0] = bounds[i&1][0];
		v[1] = bounds[(i>>1)&1][1];
		v[2] = bounds[(i>>2)&1][2];

		VectorCopy( tr.ori.origin, transformed[i] );
		VectorMA( transformed[i], v[0], tr.ori.axis[0], transformed[i] );
		VectorMA( transformed[i], v[1], tr.ori.axis[1], transformed[i] );
		VectorMA( transformed[i], v[2], tr.ori.axis[2], transformed[i] );
	}

	// check against frustum planes
	anyBack = 0;
	for (i = 0 ; i < 4 ; i++) {
		frust = &tr.viewParms.frustum[i];

		front = back = 0;
		for (j = 0 ; j < 8 ; j++) {
			dists[j] = DotProduct(transformed[j], frust->normal);
			if ( dists[j] > frust->dist ) {
				front = 1;
				if ( back ) {
					break;		// a point is in front
				}
			} else {
				back = 1;
			}
		}
		if ( !front ) {
			// all points were behind one of the planes
			return CULL_OUT;
		}
		anyBack |= back;
	}

	if ( !anyBack ) {
		return CULL_IN;		// completely inside frustum
	}

	return CULL_CLIP;		// partially clipped
#else
	int             j;
	vec3_t          transformed;
	vec3_t          v;
	vec3_t          worldBounds[2];

	if(r_nocull->integer)
	{
		return CULL_CLIP;
	}

	// transform into world space
	ClearBounds(worldBounds[0], worldBounds[1]);

	for(j = 0; j < 8; j++)
	{
		v[0] = localBounds[j & 1][0];
		v[1] = localBounds[(j >> 1) & 1][1];
		v[2] = localBounds[(j >> 2) & 1][2];

		R_LocalPointToWorld(v, transformed);

		AddPointToBounds(transformed, worldBounds[0], worldBounds[1]);
	}

	return R_CullBox(worldBounds);
#endif
}

/*
=================
R_CullBox

Returns CULL_IN, CULL_CLIP, or CULL_OUT
=================
*/
static int R_CullBoxForView(vec3_t worldBounds[2], viewParms_t *viewParms) {
	int             i;
	cplane_t       *frust;
	qboolean        anyClip;
	int             r, numPlanes;

	if (viewParms->flags & VPF_CUBESHADOW)
	{
		tr.shadowCube.mask = R_ShadowCubeBoundsMask(worldBounds[0], worldBounds[1]);
		return tr.shadowCube.mask ? CULL_CLIP : CULL_OUT;
	}

	numPlanes = (viewParms->flags & VPF_FARPLANEFRUSTUM) ? 5 : 4;

	// check against frustum planes
	anyClip = qfalse;
	for(i = 0; i < numPlanes; i++)
	{
		frust = &viewParms->frustum[i];

		r = BoxOnPlaneSide(worldBounds[0], worldBounds[1], frust);

		if(r == 2)
		{
			// completely outside frustum
			return CULL_OUT;
		}
		if(r == 3)
		{
			anyClip = qtrue;
		}
	}

	if(!anyClip)
	{
		// completely inside frustum
		return CULL_IN;
	}

	// partially clipped
	return CULL_CLIP;
}

int R_CullBox(vec3_t worldBounds[2]) {
	return R_CullBoxForView(worldBounds, &tr.viewParms);
}

int R_CullBoxView(vec3_t worldBounds[2], viewParms_t *viewParms) {
	if (r_nocull->integer)
		return CULL_CLIP;
	return R_CullBoxForView(worldBounds, viewParms);
}

/*
** R_CullLocalPointAndRadius
*/
int R_CullLocalPointAndRadius( const vec3_t pt, float radius )
{
	vec3_t transformed;

	R_LocalPointToWorld( pt, transformed );

	return R_CullPointAndRadius( transformed, radius );
}

/*
** R_CullPointAndRadius
*/
int R_CullPointAndRadiusEx( const vec3_t pt, float radius, const cplane_t* frustum, int numPlanes )
{
	int		i;
	float	dist;
	const cplane_t	*frust;
	qboolean mightBeClipped = qfalse;

	if ( r_nocull->integer ) {
		return CULL_CLIP;
	}

	// check against frustum planes
	for (i = 0 ; i < numPlanes ; i++)
	{
		frust = &frustum[i];

		dist = DotProduct( pt, frust->normal) - frust->dist;
		if ( dist < -radius )
		{
			return CULL_OUT;
		}
		else if ( dist <= radius )
		{
			mightBeClipped = qtrue;
		}
	}

	if ( mightBeClipped )
	{
		return CULL_CLIP;
	}

	return CULL_IN;		// completely inside frustum
}

/*
** R_CullPointAndRadius
*/
int R_CullPointAndRadius( const vec3_t pt, float radius )
{
	if (tr.viewParms.flags & VPF_CUBESHADOW)
	{
		const vec3_t mins = { pt[0] - radius, pt[1] - radius, pt[2] - radius };
		const vec3_t maxs = { pt[0] + radius, pt[1] + radius, pt[2] + radius };
		tr.shadowCube.mask = R_ShadowCubeBoundsMask(mins, maxs);
		return tr.shadowCube.mask ? CULL_CLIP : CULL_OUT;
	}
	return R_CullPointAndRadiusEx(pt, radius, tr.viewParms.frustum, (tr.viewParms.flags & VPF_FARPLANEFRUSTUM) ? 5 : 4);
}

/*
=================
R_ShadowCubeBoundsMask

r_shadowSinglePass: the cube faces of tr.shadowCube a world space box may
cover. Face f looks along faceSign * faceAxis; with a 90 degree fov it sees
the points with depth >= |other coordinates| and depth <= radius (far plane).
For a box, max(depth) - min|u| >= 0 per side axis is necessary, so the mask is
a superset of the faces the box rasterizes into: drawing a surface into an
extra face changes no depth. 0 = outside the light's cube.
=================
*/
uint8_t R_ShadowCubeBoundsMask( const vec3_t mins, const vec3_t maxs )
{
	if ( r_nocull->integer )
		return 0x3F;

	const shadowCube_t *cube = &tr.shadowCube;
	const float eps = 1.0f;
	const float r = cube->radius + eps;
	float lo[3], hi[3], minAbs[3];
	for ( int a = 0; a < 3; a++ )
	{
		lo[a] = mins[a] - cube->origin[a];
		hi[a] = maxs[a] - cube->origin[a];
		if ( lo[a] > r || hi[a] < -r )
			return 0;
		minAbs[a] = lo[a] > 0.0f ? lo[a] : (hi[a] < 0.0f ? -hi[a] : 0.0f);
	}

	uint8_t mask = 0;
	for ( int f = 0; f < 6; f++ )
	{
		const int a = cube->faceAxis[f];
		const float depthMax = (cube->faceSign[f] > 0.0f ? hi[a] : -lo[a]) + eps;
		if ( depthMax >= 0.0f &&
			depthMax >= minAbs[(a + 1) % 3] &&
			depthMax >= minAbs[(a + 2) % 3] )
		{
			mask |= (uint8_t)(1 << f);
		}
	}
	return mask;
}

/*
=================
R_ShadowCubeOverlaps

BSP node test of a VPF_CUBESHADOW walk: the box touches the light's cube
=================
*/
qboolean R_ShadowCubeOverlaps( const vec3_t mins, const vec3_t maxs )
{
	if ( r_nocull->integer )
		return qtrue;

	const shadowCube_t *cube = &tr.shadowCube;
	const float r = cube->radius + 1.0f;
	for ( int a = 0; a < 3; a++ )
	{
		if ( mins[a] - cube->origin[a] > r || maxs[a] - cube->origin[a] < -r )
			return qfalse;
	}
	return qtrue;
}

/*
=================
R_LocalNormalToWorld

=================
*/
void R_LocalNormalToWorld (const vec3_t local, vec3_t world) {
	world[0] = local[0] * tr.ori.axis[0][0] + local[1] * tr.ori.axis[1][0] + local[2] * tr.ori.axis[2][0];
	world[1] = local[0] * tr.ori.axis[0][1] + local[1] * tr.ori.axis[1][1] + local[2] * tr.ori.axis[2][1];
	world[2] = local[0] * tr.ori.axis[0][2] + local[1] * tr.ori.axis[1][2] + local[2] * tr.ori.axis[2][2];
}

/*
=================
R_LocalPointToWorld

=================
*/
void R_LocalPointToWorld (const vec3_t local, vec3_t world) {
	world[0] = local[0] * tr.ori.axis[0][0] + local[1] * tr.ori.axis[1][0] + local[2] * tr.ori.axis[2][0] + tr.ori.origin[0];
	world[1] = local[0] * tr.ori.axis[0][1] + local[1] * tr.ori.axis[1][1] + local[2] * tr.ori.axis[2][1] + tr.ori.origin[1];
	world[2] = local[0] * tr.ori.axis[0][2] + local[1] * tr.ori.axis[1][2] + local[2] * tr.ori.axis[2][2] + tr.ori.origin[2];
}

/*
=================
R_WorldToLocal

=================
*/
void R_WorldToLocal (const vec3_t world, vec3_t local) {
	local[0] = DotProduct(world, tr.ori.axis[0]);
	local[1] = DotProduct(world, tr.ori.axis[1]);
	local[2] = DotProduct(world, tr.ori.axis[2]);
}

/*
==========================
R_TransformModelToClip

==========================
*/
void R_TransformModelToClip( const vec3_t src, const float *modelViewMatrix, const float *projectionMatrix,
							vec4_t eye, vec4_t dst ) {
	int i;

	for ( i = 0 ; i < 4 ; i++ ) {
		eye[i] =
			src[0] * modelViewMatrix[ i + 0 * 4 ] +
			src[1] * modelViewMatrix[ i + 1 * 4 ] +
			src[2] * modelViewMatrix[ i + 2 * 4 ] +
			1 * modelViewMatrix[ i + 3 * 4 ];
	}

	for ( i = 0 ; i < 4 ; i++ ) {
		dst[i] =
			eye[0] * projectionMatrix[ i + 0 * 4 ] +
			eye[1] * projectionMatrix[ i + 1 * 4 ] +
			eye[2] * projectionMatrix[ i + 2 * 4 ] +
			eye[3] * projectionMatrix[ i + 3 * 4 ];
	}
}

/*
==========================
R_TransformClipToWindow

==========================
*/
void R_TransformClipToWindow( const vec4_t clip, const viewParms_t *view, vec4_t normalized, vec4_t window ) {
	normalized[0] = clip[0] / clip[3];
	normalized[1] = clip[1] / clip[3];
	normalized[2] = ( clip[2] + clip[3] ) / ( 2 * clip[3] );

	window[0] = 0.5f * ( 1.0f + normalized[0] ) * view->viewportWidth;
	window[1] = 0.5f * ( 1.0f + normalized[1] ) * view->viewportHeight;
	window[2] = normalized[2];

	window[0] = (int) ( window[0] + 0.5 );
	window[1] = (int) ( window[1] + 0.5 );
}


/*
==========================
myGlMultMatrix

==========================
*/
void myGlMultMatrix( const float *a, const float *b, float *out ) {
	int		i, j;

	for ( i = 0 ; i < 4 ; i++ ) {
		for ( j = 0 ; j < 4 ; j++ ) {
			out[ i * 4 + j ] =
				a [ i * 4 + 0 ] * b [ 0 * 4 + j ]
				+ a [ i * 4 + 1 ] * b [ 1 * 4 + j ]
				+ a [ i * 4 + 2 ] * b [ 2 * 4 + j ]
				+ a [ i * 4 + 3 ] * b [ 3 * 4 + j ];
		}
	}
}

/*
=================
R_RotateForEntity

Generates an orientation for an entity and viewParms
Does NOT produce any GL calls
Called by both the front end and the back end
=================
*/
void R_RotateForEntity( const trRefEntity_t *ent, const viewParms_t *viewParms,
					   orientationr_t *ori )
{
	vec3_t	delta;
	float	axisLength;

	if ( ent->e.reType != RT_MODEL || ent == &tr.worldEntity ) {
		*ori = viewParms->world;
		return;
	}

	VectorCopy( ent->e.origin, ori->origin );

	VectorCopy( ent->e.axis[0], ori->axis[0] );
	VectorCopy( ent->e.axis[1], ori->axis[1] );
	VectorCopy( ent->e.axis[2], ori->axis[2] );

	ori->modelMatrix[0] = ori->axis[0][0];
	ori->modelMatrix[4] = ori->axis[1][0];
	ori->modelMatrix[8] = ori->axis[2][0];
	ori->modelMatrix[12] = ori->origin[0];

	ori->modelMatrix[1] = ori->axis[0][1];
	ori->modelMatrix[5] = ori->axis[1][1];
	ori->modelMatrix[9] = ori->axis[2][1];
	ori->modelMatrix[13] = ori->origin[1];

	ori->modelMatrix[2] = ori->axis[0][2];
	ori->modelMatrix[6] = ori->axis[1][2];
	ori->modelMatrix[10] = ori->axis[2][2];
	ori->modelMatrix[14] = ori->origin[2];

	ori->modelMatrix[3] = 0;
	ori->modelMatrix[7] = 0;
	ori->modelMatrix[11] = 0;
	ori->modelMatrix[15] = 1;

	// calculate the viewer origin in the model's space
	// needed for fog, specular, and environment mapping
	VectorSubtract( viewParms->ori.origin, ori->origin, delta );

	// compensate for scale in the axes if necessary
	if ( ent->e.nonNormalizedAxes ) {
		axisLength = VectorLength( ent->e.axis[0] );
		if ( !axisLength ) {
			axisLength = 0;
		} else {
			axisLength = 1.0f / axisLength;
		}
	} else {
		axisLength = 1.0f;
	}

	ori->viewOrigin[0] = DotProduct( delta, ori->axis[0] ) * axisLength;
	ori->viewOrigin[1] = DotProduct( delta, ori->axis[1] ) * axisLength;
	ori->viewOrigin[2] = DotProduct( delta, ori->axis[2] ) * axisLength;
}

/*
=================
R_MaxEntityAxisScale

Conservative scale of the model transform for spherical bounds.  Most client
paths fold refEntity_t::modelScale into axis and mark nonNormalizedAxes; a few
older paths leave the axes normalized, so preserve modelScale as their fallback.
Axis lengths also handle mirrored and non-uniform transforms.
=================
*/
float R_MaxEntityAxisScale( const trRefEntity_t *ent )
{
	float scaleSquared = DotProduct(ent->e.axis[0], ent->e.axis[0]);
	scaleSquared = MAX(scaleSquared, DotProduct(ent->e.axis[1], ent->e.axis[1]));
	scaleSquared = MAX(scaleSquared, DotProduct(ent->e.axis[2], ent->e.axis[2]));
	const float axisScale = scaleSquared > 0.0f ? sqrtf(scaleSquared) : 1.0f;
	if ( ent->e.nonNormalizedAxes )
		return axisScale;

	float modelScale = MAX(fabsf(ent->e.modelScale[0]),
		MAX(fabsf(ent->e.modelScale[1]), fabsf(ent->e.modelScale[2])));
	return modelScale > 0.0f ? modelScale : axisScale;
}

/*
=================
R_RotateForViewer

Sets up the modelview matrix for a given viewParm
=================
*/
void R_RotateForViewer(orientationr_t *ori, viewParms_t *viewParms)
{
	float	viewerMatrix[16];
	vec3_t	origin;

	*ori = {};
	ori->axis[0][0] = 1.0f;
	ori->axis[1][1] = 1.0f;
	ori->axis[2][2] = 1.0f;
	VectorCopy(viewParms->ori.origin, ori->viewOrigin);

	// transform by the camera placement
	VectorCopy(viewParms->ori.origin, origin);

	viewerMatrix[0] = viewParms->ori.axis[0][0];
	viewerMatrix[4] = viewParms->ori.axis[0][1];
	viewerMatrix[8] = viewParms->ori.axis[0][2];
	viewerMatrix[12] = -origin[0] * viewerMatrix[0] + -origin[1] * viewerMatrix[4] + -origin[2] * viewerMatrix[8];

	viewerMatrix[1] = viewParms->ori.axis[1][0];
	viewerMatrix[5] = viewParms->ori.axis[1][1];
	viewerMatrix[9] = viewParms->ori.axis[1][2];
	viewerMatrix[13] = -origin[0] * viewerMatrix[1] + -origin[1] * viewerMatrix[5] + -origin[2] * viewerMatrix[9];

	viewerMatrix[2] = viewParms->ori.axis[2][0];
	viewerMatrix[6] = viewParms->ori.axis[2][1];
	viewerMatrix[10] = viewParms->ori.axis[2][2];
	viewerMatrix[14] = -origin[0] * viewerMatrix[2] + -origin[1] * viewerMatrix[6] + -origin[2] * viewerMatrix[10];

	viewerMatrix[3] = 0;
	viewerMatrix[7] = 0;
	viewerMatrix[11] = 0;
	viewerMatrix[15] = 1;

	// convert from our coordinate system (looking down X)
	// to OpenGL's coordinate system (looking down -Z)
	myGlMultMatrix(viewerMatrix, s_flipMatrix, ori->modelViewMatrix);
	Matrix16Identity(ori->modelMatrix);
}

/*
** SetFarClip
*/
static void R_SetFarClip( viewParms_t *viewParms, const trRefdef_t *refdef )
{
	float	farthestCornerDistance = 0;
	int		i;

	// if not rendering the world (icons, menus, etc)
	// set a 2k far clip plane
	if (refdef != NULL)
	{
		if (refdef->rdflags & RDF_NOWORLDMODEL) {
#ifndef REND2_SP
			// override the zfar then
			if (refdef->rdflags & RDF_AUTOMAP)
				viewParms->zFar = 32768.0f;
			else
#endif
				viewParms->zFar = 2048.0f;
			return;
		}
	}

	//
	// set far clipping planes dynamically
	//
	for ( i = 0; i < 8; i++ )
	{
		vec3_t v;
		float distance;

		if ( i & 1 )
		{
			v[0] = viewParms->visBounds[0][0];
		}
		else
		{
			v[0] = viewParms->visBounds[1][0];
		}

		if ( i & 2 )
		{
			v[1] = viewParms->visBounds[0][1];
		}
		else
		{
			v[1] = viewParms->visBounds[1][1];
		}

		if ( i & 4 )
		{
			v[2] = viewParms->visBounds[0][2];
		}
		else
		{
			v[2] = viewParms->visBounds[1][2];
		}

		distance = DistanceSquared( viewParms->ori.origin, v );

		if ( distance > farthestCornerDistance )
		{
			farthestCornerDistance = distance;
		}
	}

	// Bring in the zFar to the distanceCull distance
	// The sky renders at zFar so need to move it out a little
	// ...and make sure there is a minimum zfar to prevent problems
	viewParms->zFar = Com_Clamp(2048.0f, tr.distanceCull * (1.732), sqrtf( farthestCornerDistance ));
}

/*
=================
R_SetupFrustum

Set up the culling frustum planes for the current view using the results we got from computing the first two rows of
the projection matrix.
=================
*/
void R_SetupFrustum (viewParms_t *dest, float xmin, float xmax, float ymax, float zProj, float zFar, float stereoSep)
{
	vec3_t ofsorigin;
	float oppleg, adjleg, length;
	int i;

	if(stereoSep == 0 && xmin == -xmax)
	{
		// symmetric case can be simplified
		VectorCopy(dest->ori.origin, ofsorigin);

		length = sqrt(xmax * xmax + zProj * zProj);
		oppleg = xmax / length;
		adjleg = zProj / length;

		VectorScale(dest->ori.axis[0], oppleg, dest->frustum[0].normal);
		VectorMA(dest->frustum[0].normal, adjleg, dest->ori.axis[1], dest->frustum[0].normal);

		VectorScale(dest->ori.axis[0], oppleg, dest->frustum[1].normal);
		VectorMA(dest->frustum[1].normal, -adjleg, dest->ori.axis[1], dest->frustum[1].normal);
	}
	else
	{
		// In stereo rendering, due to the modification of the projection matrix, dest->ori.origin is not the
		// actual origin that we're rendering so offset the tip of the view pyramid.
		VectorMA(dest->ori.origin, stereoSep, dest->ori.axis[1], ofsorigin);

		oppleg = xmax + stereoSep;
		length = sqrt(oppleg * oppleg + zProj * zProj);
		VectorScale(dest->ori.axis[0], oppleg / length, dest->frustum[0].normal);
		VectorMA(dest->frustum[0].normal, zProj / length, dest->ori.axis[1], dest->frustum[0].normal);

		oppleg = xmin + stereoSep;
		length = sqrt(oppleg * oppleg + zProj * zProj);
		VectorScale(dest->ori.axis[0], -oppleg / length, dest->frustum[1].normal);
		VectorMA(dest->frustum[1].normal, -zProj / length, dest->ori.axis[1], dest->frustum[1].normal);
	}

	length = sqrt(ymax * ymax + zProj * zProj);
	oppleg = ymax / length;
	adjleg = zProj / length;

	VectorScale(dest->ori.axis[0], oppleg, dest->frustum[2].normal);
	VectorMA(dest->frustum[2].normal, adjleg, dest->ori.axis[2], dest->frustum[2].normal);

	VectorScale(dest->ori.axis[0], oppleg, dest->frustum[3].normal);
	VectorMA(dest->frustum[3].normal, -adjleg, dest->ori.axis[2], dest->frustum[3].normal);

	for (i=0 ; i<4 ; i++) {
		dest->frustum[i].type = PLANE_NON_AXIAL;
		dest->frustum[i].dist = DotProduct (ofsorigin, dest->frustum[i].normal);
		SetPlaneSignbits( &dest->frustum[i] );
	}

	if (zFar != 0.0f)
	{
		vec3_t farpoint;

		VectorMA(ofsorigin, zFar, dest->ori.axis[0], farpoint);
		VectorScale(dest->ori.axis[0], -1.0f, dest->frustum[4].normal);

		dest->frustum[4].type = PLANE_NON_AXIAL;
		dest->frustum[4].dist = DotProduct (farpoint, dest->frustum[4].normal);
		SetPlaneSignbits( &dest->frustum[4] );
		dest->flags |= VPF_FARPLANEFRUSTUM;
	}
}

/*
===============
R_SetupProjection
===============
*/
void R_SetupProjection(viewParms_t *dest, float zProj, float zFar, qboolean computeFrustum)
{
	float	xmin, xmax, ymin, ymax;
	float	width, height, stereoSep = r_stereoSeparation->value;

	/*
	 * offset the view origin of the viewer for stereo rendering
	 * by setting the projection matrix appropriately.
	 */

	if(stereoSep != 0)
	{
		if(dest->stereoFrame == STEREO_LEFT)
			stereoSep = zProj / stereoSep;
		else if(dest->stereoFrame == STEREO_RIGHT)
			stereoSep = zProj / -stereoSep;
		else
			stereoSep = 0;
	}

	ymax = zProj * tan(dest->fovY * M_PI / 360.0f);
	ymin = -ymax;

	xmax = zProj * tan(dest->fovX * M_PI / 360.0f);
	xmin = -xmax;

	width = xmax - xmin;
	height = ymax - ymin;

	dest->projectionMatrix[0] = 2 * zProj / width;
	dest->projectionMatrix[4] = 0;
	dest->projectionMatrix[8] = (xmax + xmin + 2 * stereoSep) / width;
	dest->projectionMatrix[12] = 2 * zProj * stereoSep / width;

	dest->projectionMatrix[1] = 0;
	dest->projectionMatrix[5] = 2 * zProj / height;
	dest->projectionMatrix[9] = ( ymax + ymin ) / height;	// normally 0
	dest->projectionMatrix[13] = 0;

	dest->projectionMatrix[3] = 0;
	dest->projectionMatrix[7] = 0;
	dest->projectionMatrix[11] = -1;
	dest->projectionMatrix[15] = 0;

	// Now that we have all the data for the projection matrix we can also setup the view frustum.
	if(computeFrustum)
		R_SetupFrustum(dest, xmin, xmax, ymax, zProj, zFar, stereoSep);
}

/*
===============
R_SetupProjectionZ

Sets the z-component transformation part in the projection matrix
===============
*/
void R_SetupProjectionZ(viewParms_t *dest)
{
	float zNear, zFar, depth;

	zNear   = dest->zNear;
	zFar	= dest->zFar;

	depth	= zFar - zNear;

	dest->projectionMatrix[2] = 0;
	dest->projectionMatrix[6] = 0;
	dest->projectionMatrix[10] = -( zFar + zNear ) / depth;
	dest->projectionMatrix[14] = -2 * zFar * zNear / depth;

	if (dest->isPortal)
	{
		float	plane[4];
		float	plane2[4];
		vec4_t q, c;

		// transform portal plane into camera space
		plane[0] = dest->portalPlane.normal[0];
		plane[1] = dest->portalPlane.normal[1];
		plane[2] = dest->portalPlane.normal[2];
		plane[3] = dest->portalPlane.dist;

		plane2[0] = -DotProduct (dest->ori.axis[1], plane);
		plane2[1] = DotProduct (dest->ori.axis[2], plane);
		plane2[2] = -DotProduct (dest->ori.axis[0], plane);
		plane2[3] = DotProduct (plane, dest->ori.origin) - plane[3];

		// Lengyel, Eric. "Modifying the Projection Matrix to Perform Oblique Near-plane Clipping".
		// Terathon Software 3D Graphics Library, 2004. http://www.terathon.com/code/oblique.html
		q[0] = (SGN(plane2[0]) + dest->projectionMatrix[8]) / dest->projectionMatrix[0];
		q[1] = (SGN(plane2[1]) + dest->projectionMatrix[9]) / dest->projectionMatrix[5];
		q[2] = -1.0f;
		q[3] = (1.0f + dest->projectionMatrix[10]) / dest->projectionMatrix[14];

		VectorScale4(plane2, 2.0f / DotProduct4(plane2, q), c);

		dest->projectionMatrix[2]  = c[0];
		dest->projectionMatrix[6]  = c[1];
		dest->projectionMatrix[10] = c[2] + 1.0f;
		dest->projectionMatrix[14] = c[3];
	}
}

/*
===============
R_SetupProjectionOrtho
===============
*/
void R_SetupProjectionOrtho(viewParms_t *dest, const vec3_t viewBounds[2])
{
	float xmin, xmax, ymin, ymax, znear, zfar;
	//viewParms_t *dest = &tr.viewParms;
	int i;
	vec3_t pop;

	// Quake3:   Projection:
	//
	//    Z  X   Y  Z
	//    | /    | /
	//    |/     |/
	// Y--+      +--X

	xmin  =  viewBounds[0][1];
	xmax  =  viewBounds[1][1];
	ymin  = -viewBounds[1][2];
	ymax  = -viewBounds[0][2];
	znear =  viewBounds[0][0];
	zfar  =  viewBounds[1][0];

	dest->projectionMatrix[0]  = 2 / (xmax - xmin);
	dest->projectionMatrix[4]  = 0;
	dest->projectionMatrix[8]  = 0;
	dest->projectionMatrix[12] = (xmax + xmin) / (xmax - xmin);

	dest->projectionMatrix[1]  = 0;
	dest->projectionMatrix[5]  = 2 / (ymax - ymin);
	dest->projectionMatrix[9]  = 0;
	dest->projectionMatrix[13] = (ymax + ymin) / (ymax - ymin);

	dest->projectionMatrix[2]  = 0;
	dest->projectionMatrix[6]  = 0;
	dest->projectionMatrix[10] = -2 / (zfar - znear);
	dest->projectionMatrix[14] = -(zfar + znear) / (zfar - znear);

	dest->projectionMatrix[3]  = 0;
	dest->projectionMatrix[7]  = 0;
	dest->projectionMatrix[11] = 0;
	dest->projectionMatrix[15] = 1;

	VectorScale(dest->ori.axis[1],  1.0f, dest->frustum[0].normal);
	VectorMA(dest->ori.origin, viewBounds[0][1], dest->frustum[0].normal, pop);
	dest->frustum[0].dist = DotProduct(pop, dest->frustum[0].normal);

	VectorScale(dest->ori.axis[1], -1.0f, dest->frustum[1].normal);
	VectorMA(dest->ori.origin, -viewBounds[1][1], dest->frustum[1].normal, pop);
	dest->frustum[1].dist = DotProduct(pop, dest->frustum[1].normal);

	VectorScale(dest->ori.axis[2],  1.0f, dest->frustum[2].normal);
	VectorMA(dest->ori.origin, viewBounds[0][2], dest->frustum[2].normal, pop);
	dest->frustum[2].dist = DotProduct(pop, dest->frustum[2].normal);

	VectorScale(dest->ori.axis[2], -1.0f, dest->frustum[3].normal);
	VectorMA(dest->ori.origin, -viewBounds[1][2], dest->frustum[3].normal, pop);
	dest->frustum[3].dist = DotProduct(pop, dest->frustum[3].normal);

	VectorScale(dest->ori.axis[0], -1.0f, dest->frustum[4].normal);
	VectorMA(dest->ori.origin, -viewBounds[1][0], dest->frustum[4].normal, pop);
	dest->frustum[4].dist = DotProduct(pop, dest->frustum[4].normal);

	for (i = 0; i < 5; i++)
	{
		dest->frustum[i].type = PLANE_NON_AXIAL;
		SetPlaneSignbits (&dest->frustum[i]);
	}

	dest->flags |= VPF_FARPLANEFRUSTUM;
}

/*
=================
R_MirrorPoint
=================
*/
void R_MirrorPoint (vec3_t in, orientation_t *surface, orientation_t *camera, vec3_t out) {
	int		i;
	vec3_t	local;
	vec3_t	transformed;
	float	d;

	VectorSubtract( in, surface->origin, local );

	VectorClear( transformed );
	for ( i = 0 ; i < 3 ; i++ ) {
		d = DotProduct(local, surface->axis[i]);
		VectorMA( transformed, d, camera->axis[i], transformed );
	}

	VectorAdd( transformed, camera->origin, out );
}

void R_MirrorVector (vec3_t in, orientation_t *surface, orientation_t *camera, vec3_t out) {
	int		i;
	float	d;

	VectorClear( out );
	for ( i = 0 ; i < 3 ; i++ ) {
		d = DotProduct(in, surface->axis[i]);
		VectorMA( out, d, camera->axis[i], out );
	}
}


/*
=============
R_PlaneForSurface
=============
*/
void R_PlaneForSurface (surfaceType_t *surfType, cplane_t *plane) {
	srfBspSurface_t	*tri;
	srfPoly_t		*poly;
	srfVert_t		*v1, *v2, *v3;
	vec4_t			plane4;

	if (!surfType) {
		Com_Memset (plane, 0, sizeof(*plane));
		plane->normal[0] = 1;
		return;
	}
	switch (*surfType) {
	case SF_FACE:
		*plane = ((srfBspSurface_t *)surfType)->cullPlane;
		return;
	case SF_TRIANGLES:
		tri = (srfBspSurface_t *)surfType;
		v1 = tri->verts + tri->indexes[0];
		v2 = tri->verts + tri->indexes[1];
		v3 = tri->verts + tri->indexes[2];
		PlaneFromPoints( plane4, v1->xyz, v2->xyz, v3->xyz );
		VectorCopy( plane4, plane->normal );
		plane->dist = plane4[3];
		return;
	case SF_POLY:
		poly = (srfPoly_t *)surfType;
		PlaneFromPoints( plane4, poly->verts[0].xyz, poly->verts[1].xyz, poly->verts[2].xyz );
		VectorCopy( plane4, plane->normal );
		plane->dist = plane4[3];
		return;
	default:
		Com_Memset (plane, 0, sizeof(*plane));
		plane->normal[0] = 1;
		return;
	}
}

/*
=================
R_GetPortalOrientation

entityNum is the entity that the portal surface is a part of, which may
be moving and rotating.

Returns qtrue if it should be mirrored
=================
*/
qboolean R_GetPortalOrientations(const msurface_t *surf, int entityNum,
							 orientation_t *surface, orientation_t *camera,
							 vec3_t pvsOrigin, qboolean *mirror ) {
	int			i;
	cplane_t	originalPlane, plane;
	trRefEntity_t	*e;
	float		d;
	vec3_t		transformed;

	// create plane axis for the portal we are seeing
	R_PlaneForSurface( surf->data, &originalPlane );

	// rotate the plane if necessary
	if ( entityNum != REFENTITYNUM_WORLD ) {
		const trRefEntity_t *currentEntity = &tr.refdef.entities[entityNum];

		// get the orientation of the entity
		R_RotateForEntity( currentEntity, &tr.viewParms, &tr.ori );

		// rotate the plane, but keep the non-rotated version for matching
		// against the portalSurface entities
		R_LocalNormalToWorld( originalPlane.normal, plane.normal );
		plane.dist = originalPlane.dist + DotProduct( plane.normal, tr.ori.origin );

		// translate the original plane
		originalPlane.dist = originalPlane.dist + DotProduct( originalPlane.normal, tr.ori.origin );
	} else {
		plane = originalPlane;
	}

	VectorCopy( plane.normal, surface->axis[0] );
	PerpendicularVector( surface->axis[1], surface->axis[0] );
	CrossProduct( surface->axis[0], surface->axis[1], surface->axis[2] );

	// locate the portal entity closest to this plane.
	// origin will be the origin of the portal, origin2 will be
	// the origin of the camera
	for ( i = 0 ; i < tr.refdef.num_entities ; i++ ) {
		e = &tr.refdef.entities[i];
		if ( e->e.reType != RT_PORTALSURFACE ) {
			continue;
		}

		d = DotProduct( e->e.origin, originalPlane.normal ) - originalPlane.dist;
		if ( d > 64 || d < -64) {
			continue;
		}

		// get the pvsOrigin from the entity
		VectorCopy( e->e.oldorigin, pvsOrigin );

		// if the entity is just a mirror, don't use as a camera point
		if ( e->e.oldorigin[0] == e->e.origin[0] &&
			e->e.oldorigin[1] == e->e.origin[1] &&
			e->e.oldorigin[2] == e->e.origin[2] ) {
			VectorScale( plane.normal, plane.dist, surface->origin );
			VectorCopy( surface->origin, camera->origin );
			VectorSubtract( vec3_origin, surface->axis[0], camera->axis[0] );
			VectorCopy( surface->axis[1], camera->axis[1] );
			VectorCopy( surface->axis[2], camera->axis[2] );

			*mirror = qtrue;
			return qtrue;
		}

		// project the origin onto the surface plane to get
		// an origin point we can rotate around
		d = DotProduct( e->e.origin, plane.normal ) - plane.dist;
		VectorMA( e->e.origin, -d, surface->axis[0], surface->origin );

		// now get the camera origin and orientation
		VectorCopy( e->e.oldorigin, camera->origin );
		AxisCopy( e->e.axis, camera->axis );
		VectorSubtract( vec3_origin, camera->axis[0], camera->axis[0] );
		VectorSubtract( vec3_origin, camera->axis[1], camera->axis[1] );

		// optionally rotate
		if ( e->e.oldframe ) {
			// if a speed is specified
			if ( e->e.frame ) {
				// continuous rotate
				d = (tr.refdef.time/1000.0f) * e->e.frame;
				VectorCopy( camera->axis[1], transformed );
				RotatePointAroundVector( camera->axis[1], camera->axis[0], transformed, d );
				CrossProduct( camera->axis[0], camera->axis[1], camera->axis[2] );
			} else {
				// bobbing rotate, with skinNum being the rotation offset
				d = sin( tr.refdef.time * 0.003f );
				d = e->e.skinNum + d * 4;
				VectorCopy( camera->axis[1], transformed );
				RotatePointAroundVector( camera->axis[1], camera->axis[0], transformed, d );
				CrossProduct( camera->axis[0], camera->axis[1], camera->axis[2] );
			}
		}
		else if ( e->e.skinNum ) {
			d = e->e.skinNum;
			VectorCopy( camera->axis[1], transformed );
			RotatePointAroundVector( camera->axis[1], camera->axis[0], transformed, d );
			CrossProduct( camera->axis[0], camera->axis[1], camera->axis[2] );
		}
		*mirror = qfalse;
		return qtrue;
	}

	// if we didn't locate a portal entity, don't render anything.
	// We don't want to just treat it as a mirror, because without a
	// portal entity the server won't have communicated a proper entity set
	// in the snapshot

	// unfortunately, with local movement prediction it is easily possible
	// to see a surface before the server has communicated the matching
	// portal surface entity, so we don't want to print anything here...

	//ri.Printf( PRINT_ALL, "Portal surface without a portal entity\n" );

	return qfalse;
}

static qboolean IsMirror( const msurface_t *surface, int entityNum )
{
	int			i;
	cplane_t	originalPlane, plane;
	trRefEntity_t	*e;
	float		d;

	// create plane axis for the portal we are seeing
	R_PlaneForSurface( surface->data, &originalPlane );

	// rotate the plane if necessary
	if ( entityNum != REFENTITYNUM_WORLD )
	{
		const trRefEntity_t *currentEntity = &tr.refdef.entities[entityNum];

		// get the orientation of the entity
		R_RotateForEntity( currentEntity, &tr.viewParms, &tr.ori );

		// rotate the plane, but keep the non-rotated version for matching
		// against the portalSurface entities
		R_LocalNormalToWorld( originalPlane.normal, plane.normal );
		plane.dist = originalPlane.dist + DotProduct( plane.normal, tr.ori.origin );

		// translate the original plane
		originalPlane.dist = originalPlane.dist + DotProduct( originalPlane.normal, tr.ori.origin );
	}

	// locate the portal entity closest to this plane.
	// origin will be the origin of the portal, origin2 will be
	// the origin of the camera
	for ( i = 0 ; i < tr.refdef.num_entities ; i++ )
	{
		e = &tr.refdef.entities[i];
		if ( e->e.reType != RT_PORTALSURFACE ) {
			continue;
		}

		d = DotProduct( e->e.origin, originalPlane.normal ) - originalPlane.dist;
		if ( d > 64 || d < -64) {
			continue;
		}

		// if the entity is just a mirror, don't use as a camera point
		if ( e->e.oldorigin[0] == e->e.origin[0] &&
			e->e.oldorigin[1] == e->e.origin[1] &&
			e->e.oldorigin[2] == e->e.origin[2] )
		{
			return qtrue;
		}

		return qfalse;
	}
	return qfalse;
}

/*
** SurfIsOffscreen
**
** Determines if a surface is completely offscreen.
*/
static qboolean SurfIsOffscreen( const msurface_t *surface, int entityNum, vec4_t clipDest[128], int *numVertices ) {
	float shortest = 100000000;
	int numTriangles;
	vec4_t clip, eye;
	int i;
	//unsigned int pointOr = 0;
	unsigned int pointAnd = (unsigned int)~0;

	// TODO: Check if set properly here already
	//R_RotateForViewer(&tr.viewParms.world, &tr.viewParms);

	RB_BeginSurface(surface->shader, 0, 0 );
	rb_surfaceTable[ *surface->data ](surface->data);

	if ( tess.numVertexes > 128 )
	{
		// Don't bother trying, just assume it's off-screen and make it look bad. Besides, artists
		// shouldn't be using this many vertices on a mirror surface anyway :)
		return qtrue;
	}

	*numVertices = tess.numVertexes;

	for ( i = 0; i < tess.numVertexes; i++ )
	{
		int j;
		unsigned int pointFlags = 0;

		R_TransformModelToClip( tess.xyz[i], tr.viewParms.world.modelViewMatrix, tr.viewParms.projectionMatrix, eye, clip );
		VectorCopy4(clip, clipDest[i]);

		for ( j = 0; j < 3; j++ )
		{
			if ( clip[j] >= clip[3] )
			{
				pointFlags |= (1 << (j*2));
			}
			else if ( clip[j] <= -clip[3] )
			{
				pointFlags |= ( 1 << (j*2+1));
			}
		}
		pointAnd &= pointFlags;
		//pointOr |= pointFlags;
	}

	// trivially reject
	if ( pointAnd )
	{
		return qtrue;
	}

	// determine if this surface is backfaced and also determine the distance
	// to the nearest vertex so we can cull based on portal range.  Culling
	// based on vertex distance isn't 100% correct (we should be checking for
	// range to the surface), but it's good enough for the types of portals
	// we have in the game right now.
	numTriangles = tess.numIndexes / 3;

	for ( i = 0; i < tess.numIndexes; i += 3 )
	{
		vec3_t normal, tNormal;

		float len;

		VectorSubtract( tess.xyz[tess.indexes[i]], tr.viewParms.ori.origin, normal );

		len = VectorLengthSquared( normal );			// lose the sqrt
		if ( len < shortest )
		{
			shortest = len;
		}

		R_VboUnpackNormal(tNormal, tess.normal[tess.indexes[i]]);

		if ( DotProduct( normal, tNormal ) >= 0 )
		{
			numTriangles--;
		}
	}
	if ( !numTriangles )
	{
		return qtrue;
	}

	// mirrors can early out at this point, since we don't do a fade over distance
	// with them (although we could)
	if ( IsMirror( surface, entityNum) )
	{
		return qfalse;
	}

	if ( shortest > (tess.shader->portalRange*tess.shader->portalRange) )
	{
		return qtrue;
	}

	return qfalse;
}

/*
========================
R_MirrorViewBySurface

Returns qtrue if another view has been rendered
========================
*/
qboolean R_MirrorViewBySurface (msurface_t *surface, int entityNum) {
	vec4_t			clipDest[128];
	int				numVertices;
	viewParms_t		newParms;
	viewParms_t		oldParms;
	orientation_t	surfaceOri, camera;

	// don't recursively mirror
	if (tr.viewParms.isPortal) {
		ri.Printf( PRINT_DEVELOPER, "WARNING: recursive mirror/portal found\n" );
		return qfalse;
	}

	if ( r_noportals->integer || (r_fastsky->integer == 1) ) {
		return qfalse;
	}

	// trivially reject portal/mirror
	if ( SurfIsOffscreen(surface, entityNum, clipDest, &numVertices ) ) {
		return qfalse;
	}

	// save old viewParms so we can return to it after the mirror view
	oldParms = tr.viewParms;

	newParms = tr.viewParms;
	newParms.isPortal = qtrue;
	newParms.zFar = 0.0f;
	newParms.zNear = r_znear->value;
	newParms.flags &= ~VPF_FARPLANEFRUSTUM;
	if ( !R_GetPortalOrientations(surface, entityNum, &surfaceOri, &camera,
		newParms.pvsOrigin, &newParms.isMirror ) ) {
		return qfalse;		// bad portal, no portalentity
	}

	if (newParms.isMirror)
		newParms.flags |= VPF_NOVIEWMODEL;

	// Calculate window coordinates of this surface to get tight fitting scissor rectangle
	/*int viewportWidth = oldParms.viewportWidth;
	int viewportHeight = oldParms.viewportHeight;
	float viewportCenterX = oldParms.viewportX + 0.5f * viewportWidth;
	float viewportCenterY = oldParms.viewportY + 0.5f * viewportHeight;

	int minRectX = INT_MAX;
	int minRectY = INT_MAX;
	int maxRectX = 0;
	int maxRectY = 0;

	for ( int i = 0; i < numVertices; i++ )
	{
		float ndcX;
		float ndcY;
		float wdcX;
		float wdcY;
		int floorX;
		int floorY;
		int ceilX;
		int ceilY;

		if ( clipDest[i][0] <= -clipDest[i][3] )
			ndcX = -1.0f;
		else if ( clipDest[i][0] >= clipDest[i][3] )
			ndcX = 1.0f;
		else
			ndcX = clipDest[i][0] / clipDest[i][3];

		if ( clipDest[i][1] <= -clipDest[i][3] )
			ndcY = -1.0f;
		else if ( clipDest[i][1] >= clipDest[i][3] )
			ndcY = 1.0f;
		else
			ndcY = clipDest[i][1] / clipDest[i][3];

		wdcX = 0.5f * viewportWidth * ndcX + viewportCenterX;
		wdcY = 0.5f * viewportHeight * ndcY + viewportCenterY;

		floorX = (int)wdcX;
		floorY = (int)wdcY;

		ceilX = (int)(wdcX + 0.5f);
		ceilY = (int)(wdcY + 0.5f);

		minRectX = Q_min(minRectX, floorX);
		minRectY = Q_min(minRectY, floorY);
		maxRectX = Q_max(maxRectX, ceilX);
		maxRectY = Q_max(maxRectY, ceilY);
	}

	minRectX = Q_max(minRectX, 0);
	minRectY = Q_max(minRectY, 0);
	maxRectX = Q_min(maxRectX, oldParms.viewportX + viewportWidth);
	maxRectY = Q_min(maxRectY, oldParms.viewportY + viewportHeight);

	newParms.scissorX = minRectX;
	newParms.scissorY = minRectY;
	newParms.scissorWidth = maxRectX - minRectX;
	newParms.scissorHeight = maxRectY - minRectY;*/

	R_MirrorPoint (oldParms.ori.origin, &surfaceOri, &camera, newParms.ori.origin );

	VectorSubtract( vec3_origin, camera.axis[0], newParms.portalPlane.normal );
	newParms.portalPlane.dist = DotProduct( camera.origin, newParms.portalPlane.normal );

	R_MirrorVector (oldParms.ori.axis[0], &surfaceOri, &camera, newParms.ori.axis[0]);
	R_MirrorVector (oldParms.ori.axis[1], &surfaceOri, &camera, newParms.ori.axis[1]);
	R_MirrorVector (oldParms.ori.axis[2], &surfaceOri, &camera, newParms.ori.axis[2]);

	// OPTIMIZE further: restrict the viewport and set up the view and projection
	// matrices so they only draw into the tightest screen-space aligned box required
	// to fill the restricted viewport.

	tr.viewCount++;
	tr.viewParms = newParms;
	R_RotateForViewer(&tr.viewParms.world, &tr.viewParms);
	R_SetupProjection(&tr.viewParms, tr.viewParms.zNear, tr.viewParms.zFar, qtrue);

	R_MarkLeaves();

	// clear out the visible min/max
	ClearBounds(tr.viewParms.visBounds[0], tr.viewParms.visBounds[1]);
	int planeBits = (tr.viewParms.flags & VPF_FARPLANEFRUSTUM) ? 31 : 15;
	// set vis bounds
	R_RecursiveWorldNode(tr.world->nodes, planeBits, 0, 0);
	R_SetFarClip(&tr.viewParms, nullptr);
	R_SetupProjectionZ(&tr.viewParms);

	// render the mirror view
	tr.viewParms.currentViewParm = tr.numCachedViewParms;
	tr.viewParms.viewParmType = VPT_PORTAL;
	Com_Memcpy(&tr.cachedViewParms[tr.numCachedViewParms], &tr.viewParms, sizeof(viewParms_t));
	tr.numCachedViewParms++;

	return qtrue;
}

/*
=================
R_SpriteFogNum

See if a sprite is inside a fog volume
=================
*/
int R_SpriteFogNum( trRefEntity_t *ent ) {
	int				i;
	float			frameRadius;
	fog_t			*fog;
	vec3_t			localOrigin;

	if ( tr.refdef.rdflags & RDF_NOWORLDMODEL ) {
		return 0;
	}

	VectorCopy(ent->e.origin, localOrigin);
	frameRadius = ent->e.radius;
#ifndef REND2_SP
	int j;
	for (i = 1; i < tr.world->numfogs; i++) {
		fog = &tr.world->fogs[i];
		for (j = 0; j < 3; j++) {
			if (localOrigin[j] - frameRadius >= fog->bounds[1][j]) {
				break;
			}
			if (localOrigin[j] + frameRadius <= fog->bounds[0][j]) {
				break;
			}
		}
		if (j == 3) {
			return i;
		}
	}
	return 0;
#else
	int partialFog = 0;
	for (i = 1; i < tr.world->numfogs; i++) {
		fog = &tr.world->fogs[i];
		if (localOrigin[0] - frameRadius >= fog->bounds[0][0]
			&& localOrigin[0] + frameRadius <= fog->bounds[1][0]
			&& localOrigin[1] - frameRadius >= fog->bounds[0][1]
			&& localOrigin[1] + frameRadius <= fog->bounds[1][1]
			&& localOrigin[2] - frameRadius >= fog->bounds[0][2]
			&& localOrigin[2] + frameRadius <= fog->bounds[1][2])
		{//totally inside it
			return i;
			break;
		}
		if ((localOrigin[0] - frameRadius >= fog->bounds[0][0] && localOrigin[1] - frameRadius >= fog->bounds[0][1] && localOrigin[2] - frameRadius >= fog->bounds[0][2] &&
			localOrigin[0] - frameRadius <= fog->bounds[1][0] && localOrigin[1] - frameRadius <= fog->bounds[1][1] && localOrigin[2] - frameRadius <= fog->bounds[1][2]) ||
			(localOrigin[0] + frameRadius >= fog->bounds[0][0] && localOrigin[1] + frameRadius >= fog->bounds[0][1] && localOrigin[2] + frameRadius >= fog->bounds[0][2] &&
				localOrigin[0] + frameRadius <= fog->bounds[1][0] && localOrigin[1] + frameRadius <= fog->bounds[1][1] && localOrigin[2] + frameRadius <= fog->bounds[1][2]))
		{//partially inside it
			//if (tr.refdef.fogIndex == i || R_FogParmsMatch(tr.refdef.fogIndex, i))
			//{//take new one only if it's the same one that the viewpoint is in
			//	return i;
			//	break;
			//}
			//else 
			if (!partialFog)
			{//first partialFog
				partialFog = i;
			}
		}
	}
	return partialFog;
#endif
}

/*
==========================================================================================

DRAWSURF SORTING

==========================================================================================
*/

/*
===============
R_Radix
===============
*/
static QINLINE void R_Radix( int byte, int size, drawSurf_t *source, drawSurf_t *dest )
{
  int           count[ 256 ] = { 0 };
  int           index[ 256 ];
  int           i;
  unsigned char *sortKey = NULL;
  unsigned char *end = NULL;

  sortKey = ( (unsigned char *)&source[ 0 ].sort ) + byte;
  end = sortKey + ( size * sizeof( drawSurf_t ) );
  for( ; sortKey < end; sortKey += sizeof( drawSurf_t ) )
    ++count[ *sortKey ];

  index[ 0 ] = 0;

  for( i = 1; i < 256; ++i )
    index[ i ] = index[ i - 1 ] + count[ i - 1 ];

  sortKey = ( (unsigned char *)&source[ 0 ].sort ) + byte;
  for( i = 0; i < size; ++i, sortKey += sizeof( drawSurf_t ) )
    dest[ index[ *sortKey ]++ ] = source[ i ];
}

/*
===============
R_RadixSort

Radix sort with 4 byte size buckets
===============
*/
static void R_RadixSort( drawSurf_t *source, int size )
{
  static drawSurf_t scratch[ MAX_DRAWSURFS ];
#ifdef Q3_LITTLE_ENDIAN
  R_Radix( 0, size, source, scratch );
  R_Radix( 1, size, scratch, source );
  R_Radix( 2, size, source, scratch );
  R_Radix( 3, size, scratch, source );
#else
  R_Radix( 3, size, source, scratch );
  R_Radix( 2, size, scratch, source );
  R_Radix( 1, size, source, scratch );
  R_Radix( 0, size, scratch, source );
#endif //Q3_LITTLE_ENDIAN
}

//==========================================================================================

bool R_IsPostRenderEntity ( const trRefEntity_t *refEntity )
{
	return (refEntity->e.renderfx & RF_DISTORTION) ||
#ifndef REND2_SP
			(refEntity->e.renderfx & RF_FORCEPOST) ||
#endif
			(refEntity->e.renderfx & RF_FORCE_ENT_ALPHA);
}

/*
=================
R_DecomposeSort
=================
*/
void R_DecomposeSort( uint32_t sort, int *entityNum, shader_t **shader, int *cubemap, int *postRender )
{
	*shader = tr.sortedShaders[ ( sort >> QSORT_SHADERNUM_SHIFT ) & QSORT_SHADERNUM_MASK ];
	*postRender = (sort >> QSORT_POSTRENDER_SHIFT ) & QSORT_POSTRENDER_MASK;
	*entityNum = (sort >> QSORT_ENTITYNUM_SHIFT) & QSORT_ENTITYNUM_MASK;
	*cubemap = (sort >> QSORT_CUBEMAP_SHIFT ) & QSORT_CUBEMAP_MASK;
}

uint32_t R_CreateSortKey(int entityNum, int sortedShaderIndex, int cubemapIndex, int postRender)
{
	uint32_t key = 0;

	key |= (sortedShaderIndex & QSORT_SHADERNUM_MASK) << QSORT_SHADERNUM_SHIFT;
	key |= (cubemapIndex & QSORT_CUBEMAP_MASK) << QSORT_CUBEMAP_SHIFT;
	key |= (postRender & QSORT_POSTRENDER_MASK) << QSORT_POSTRENDER_SHIFT;
	key |= (entityNum & QSORT_ENTITYNUM_MASK) << QSORT_ENTITYNUM_SHIFT;

	return key;
}

/*
=================
R_IsStaticSunShadowCaster

The persistent sun layer must never capture geometry whose depth can change
without a BSP reload.  This is deliberately narrower than "world surface":
cutouts, shader deforms, POM shells, surface sprites, foliage motion, water and
polygon-offset material are all left in the per-frame dynamic pass.
=================
*/
qboolean R_IsStaticSunShadowCaster(
	surfaceType_t *surface,
	int entityNum,
	const shader_t *shader,
	foliageResult_t foliage,
	uint32_t waterKey)
{
	if (entityNum != REFENTITYNUM_WORLD || !surface || !shader)
		return qfalse;

	const surfaceType_t type = *surface;
	if (type != SF_FACE && type != SF_GRID && type != SF_TRIANGLES && type != SF_VBO_MESH)
		return qfalse;

	if (shader->sort != SS_OPAQUE ||
		shader->depthPrepass != DEPTHPREPASS_SIMPLE ||
		shader->numDeforms != 0 ||
		shader->alphaShadow ||
		shader->foliageHint != FOLIAGE_NONE ||
		shader->numSurfaceSpriteStages != 0 ||
		shader->pomSilhouette ||
		shader->voronoiRelief ||
		shader->useDistortion ||
		shader->polygonOffset ||
		(shader->surfaceFlags & SURF_FORCESIGHT) ||
		foliage.cls != FOLIAGE_NONE ||
		waterKey != 0)
	{
		return qfalse;
	}

	return qtrue;
}

/*
=================
R_IsSunHardShadowEntity

r_sunShadowModelLayer: models (characters, NPCs, md3 / mdr / iqm entities) cast
into the hard sun layers 3-5, the BSP, brush models and everything else into
the soft PCSS ones. A single depth per texel cannot hold both: where a high
roof covers a leg in light space, the leg is gone from the map, and the roof's
penumbra shows through the leg's shadow. Two layers multiply instead.
=================
*/
static qboolean R_SunShadowSplitActive(void)
{
	// r_sunShadowModelLayerCompare 2: models back in the shared cascades (the
	// hard layers get no casters, lightall finds them empty)
	// r_sunShadowMode 2: the layers are the residual ones, the models are traced
	return (r_sunShadowMode->integer && r_sunShadowModelLayer->integer == 1 && tr.sunShadowHardFbo[0] &&
		!R_RtShadowsSunEnabled() &&
		!R_CompareOff(RC_SUNSHADOWSPLIT)) ? qtrue : qfalse;
}

static qboolean R_IsSunHardShadowEntity(const trRefEntity_t *ent)
{
	if (ent->characterRenderCulled)
		return qfalse;
	if (ent->e.reType != RT_MODEL)
		return qfalse;
	if (ent->e.ghoul2 && G2API_HaveWeGhoul2Models(*((CGhoul2Info_v *)ent->e.ghoul2)))
		return qtrue;
	const model_t *model = R_GetModelByHandle(ent->e.hModel);
	return (model && (model->type == MOD_MESH || model->type == MOD_MDR || model->type == MOD_IQM)) ?
		qtrue : qfalse;
}

// A conservative world sphere of a hard caster; qfalse when unknown.
static qboolean R_SunShadowHardSphere(const trRefEntity_t *ent, vec4_t sphere)
{
	VectorCopy(ent->e.origin, sphere);
	if (ent->e.ghoul2)
	{
		// the sphere Ghoul2 culling and the sun cache restore use
		float scale = Q_max(fabsf(ent->e.modelScale[0]),
			Q_max(fabsf(ent->e.modelScale[1]), fabsf(ent->e.modelScale[2])));
		if (scale == 0.0f) scale = 1.0f;
		sphere[3] = ent->e.radius * scale * 1.2f;
		return sphere[3] > 0.0f ? qtrue : qfalse;
	}
	const model_t *model = R_GetModelByHandle(ent->e.hModel);
	if (!model || model->type != MOD_MESH || !model->data.mdv[0])
		return qfalse;
	const mdvModel_t *mdv = model->data.mdv[0];
	if (ent->e.frame < 0 || ent->e.frame >= mdv->numFrames ||
		ent->e.oldframe < 0 || ent->e.oldframe >= mdv->numFrames)
		return qfalse;
	float scale = 0.0f;
	for (int i = 0; i < 3; ++i)
		scale = Q_max(scale, VectorLength(ent->e.axis[i]));
	const mdvFrame_t *a = &mdv->frames[ent->e.frame], *b = &mdv->frames[ent->e.oldframe];
	sphere[3] = scale * Q_max(VectorLength(a->localOrigin) + a->radius,
		VectorLength(b->localOrigin) + b->radius);
	return sphere[3] > 0.0f ? qtrue : qfalse;
}

// Cascades (bits) a hard caster can reach. The lights UBO goes up before the
// views render, so this is decided from spheres, not from drawn surfaces.
static int R_SunShadowHardMask(const trRefdef_t *refdef, int level)
{
	if (!R_SunShadowSplitActive() || !r_drawentities->integer)
		return 0;
	const float *m = refdef->sunShadowMvp[level];
	const float sx = sqrtf(m[0] * m[0] + m[4] * m[4] + m[8] * m[8]);
	const float sy = sqrtf(m[1] * m[1] + m[5] * m[5] + m[9] * m[9]);
	const int first = (tr.world && tr.world->skyboxportal) ? tr.skyPortalEntities : 0;
	for (int i = first; i < refdef->num_entities; ++i)
	{
		const trRefEntity_t *ent = &refdef->entities[i];
		if ((ent->e.renderfx & RF_FIRST_PERSON) || !R_IsSunHardShadowEntity(ent))
			continue;
		vec4_t s;
		if (!R_SunShadowHardSphere(ent, s))
			return 1 << level;
		const float x = m[0] * s[0] + m[4] * s[1] + m[8] * s[2] + m[12];
		const float y = m[1] * s[0] + m[5] * s[1] + m[9] * s[2] + m[13];
		if (fabsf(x) <= 1.0f + s[3] * sx && fabsf(y) <= 1.0f + s[3] * sy)
			return 1 << level;
	}
	return 0;
}

// Plant surfaces of an md3 stay soft: a tree crown is as high as the BSP's.
static qboolean R_IsSunHardShadowSurface(int entityNum, const shader_t *shader, foliageResult_t foliage)
{
	if (entityNum == REFENTITYNUM_WORLD || entityNum < 0 || entityNum >= tr.refdef.num_entities)
		return qfalse;
	const trRefEntity_t *ent = &tr.refdef.entities[entityNum];
	if (!R_IsSunHardShadowEntity(ent))
		return qfalse;
	if (ent->e.ghoul2)
		return qtrue;
	return (foliage.cls == FOLIAGE_NONE && shader->foliageHint == FOLIAGE_NONE) ? qtrue : qfalse;
}

/*
=================
R_AddDrawSurf
=================
*/
void R_AddDrawSurf(
	surfaceType_t *surface,
	int entityNum,
	shader_t *shader,
	int fogIndex,
	int dlightMap,
	int postRender,
	int cubemap,
	foliageResult_t foliage, uint32_t waterKey)
{
	int index;
	drawSurf_t *surf;
	shader_t *drawShader = (shader->remappedShader) ? shader->remappedShader : shader;

	if (tr.refdef.rdflags & RDF_NOFOG)
	{
		fogIndex = 0;
	}
	else if (tr.refdef.doLAGoggles)
	{
		fogIndex = tr.world->numfogs;
	}
	if ( (drawShader->surfaceFlags & SURF_FORCESIGHT) && !(tr.refdef.rdflags & RDF_ForceSightOn) )
	{	//if shader is only seen with ForceSight and we don't have ForceSight on, then don't draw
		return;
	}

	const bool alphaSunCaster =
		(tr.viewParms.flags & VPF_SHADOWCASCADES) &&
		r_sunShadowMode->integer &&
		r_sunShadowAlphaCasters->integer &&
		drawShader->alphaShadow;
	if (tr.viewParms.flags & VPF_DEPTHSHADOW &&
		(postRender == qtrue ||
		 (drawShader->sort != SS_OPAQUE && !alphaSunCaster)))
	{
		return;
	}

	if ((tr.viewParms.flags & VPF_SHADOWCASCADES) && !(tr.viewParms.flags & VPF_FOLIAGE_OPAQUE_SHADOW) && R_SunShadowSplitActive() &&
		R_IsSunHardShadowSurface(entityNum, drawShader, foliage) !=
			((tr.viewParms.flags & VPF_SUN_HARD_SHADOW) ? qtrue : qfalse))
		return;

	// r_sunShadowMode 2: the residual layers (3-5) hold what the tracer does
	// not have; the cascades themselves stay complete for their other readers
	if ((tr.viewParms.flags & VPF_SUN_HARD_SHADOW) && R_RtShadowsResidualActive() &&
		R_RtSceneSurfaceTraced(surface, entityNum, drawShader, foliage, waterKey))
		return;

	if (tr.viewParms.flags & (VPF_SUN_STATIC_SHADOW | VPF_SUN_DYNAMIC_SHADOW))
	{
		const qboolean staticCaster = R_IsStaticSunShadowCaster(
			surface, entityNum, drawShader, foliage, waterKey);
		if ((tr.viewParms.flags & VPF_SUN_STATIC_SHADOW) && !staticCaster)
			return;
		if ((tr.viewParms.flags & VPF_SUN_DYNAMIC_SHADOW) && staticCaster)
			return;
		if ((tr.viewParms.flags & VPF_SUN_DYNAMIC_SHADOW) &&
			(drawShader->numDeforms || drawShader->foliageHint != FOLIAGE_NONE ||
			 drawShader->useDistortion || waterKey))
			tr.viewParms.sunShadowUnboundedDamage = qtrue;
	}

	// r_shadowStaticCache: the persistent part of a point/spot slot is the same
	// conservative static world the sun cache keeps
	if (tr.viewParms.flags & (VPF_POINT_STATIC_SHADOW | VPF_POINT_DYNAMIC_SHADOW))
	{
		const qboolean staticCaster = R_IsStaticSunShadowCaster(
			surface, entityNum, drawShader, foliage, waterKey);
		if ((tr.viewParms.flags & VPF_POINT_STATIC_SHADOW) ? !staticCaster : staticCaster)
			return;
	}

	uint8_t cubeFaceMask = 0x3F;
	if (tr.viewParms.flags & VPF_CUBESHADOW)
	{
		cubeFaceMask = tr.shadowCube.mask;
		if (!cubeFaceMask)
			return;
	}

	// instead of checking for overflow, we just mask the index
	// so it wraps around
	index = tr.refdef.numDrawSurfs & DRAWSURF_MASK;
	surf = tr.refdef.drawSurfs + index;
	surf->surface = surface;
	surf->foliage = foliage;
	surf->waterKey = waterKey;
	surf->cubeFaceMask = cubeFaceMask;

	// Silhouette POM needs the caster's height map in the shadow pass too.
	if (tr.viewParms.flags & VPF_DEPTHSHADOW &&
		drawShader->depthPrepass == DEPTHPREPASS_SIMPLE &&
		*surface != SF_POM_SHELL && *surface != SF_POM_FADEBASE)
	{
		surf->sort = R_CreateSortKey(entityNum, tr.defaultShader->sortedIndex, 0, 0);
		surf->dlightBits = 0;
		surf->fogIndex = 0;
	}
	else
	{
		surf->sort = R_CreateSortKey(entityNum, drawShader->sortedIndex, cubemap, postRender);
		surf->dlightBits = dlightMap;
		surf->fogIndex = fogIndex;
	}

	tr.refdef.numDrawSurfs++;
}

/*
=================
R_SortAndSubmitDrawSurfs
=================
*/
void R_SortAndSubmitDrawSurfs( drawSurf_t *drawSurfs, int numDrawSurfs ) {
	// it is possible for some views to not have any surfaces
	// Cache build views still have to clear their target, and dynamic cache
	// views still have to copy the static layer when no dynamic caster exists.
	// A moving door can leave a previously populated cube face empty.
	// Still submit the clear for every local face, including recycled slots.
	if (numDrawSurfs < 1 &&
		!((tr.viewParms.flags & (VPF_LTC_STATIC_SHADOW | VPF_LTC_DYNAMIC_SHADOW)) &&
			tr.viewParms.localBrushCasters) &&
		!(tr.viewParms.flags & (VPF_SUN_STATIC_SHADOW | VPF_SUN_DYNAMIC_SHADOW | VPF_SUN_VERIFY_SHADOW |
			VPF_SUN_HARD_SHADOW)))
		return;

	// if we overflowed MAX_DRAWSURFS, the drawsurfs
	// wrapped around in the buffer and we will be missing
	// the first surfaces, not the last ones
	if ( numDrawSurfs > MAX_DRAWSURFS )
			numDrawSurfs = MAX_DRAWSURFS;

	if (numDrawSurfs > 0)
		R_RadixSort( drawSurfs, numDrawSurfs );

	R_AddDrawSurfCmd( drawSurfs, numDrawSurfs );
}

static void R_AddEntitySurface(const trRefdef_t *refdef, trRefEntity_t *ent, int entityNum)
{
	if (ent->characterRenderCulled)
		return;
	shader_t		*shader;

	ent->needDlights = qfalse;

	//
	// the weapon model must be handled special --
	// we don't want the hacked weapon position showing in
	// mirrors, because the true body position will already be drawn
	//
	if ( (ent->e.renderfx & RF_FIRST_PERSON) && (tr.viewParms.flags & VPF_NOVIEWMODEL)) {
		return;
	}

	// simple generated models, like sprites and beams, are not culled
	switch ( ent->e.reType ) {
	case RT_PORTALSURFACE:
		break;		// don't draw anything
	case RT_SPRITE:
	case RT_BEAM:
	case RT_ORIENTED_QUAD:
	case RT_ELECTRICITY:
	case RT_LINE:
	case RT_ORIENTEDLINE:
	case RT_LATHE:
	case RT_CLOUDS:
	case RT_CYLINDER:
	case RT_SABER_GLOW:
		// self blood sprites, talk balloons, etc should not be drawn in the primary
		// view.  We can't just do this check for all entities, because md3
		// entities may still want to cast shadows from them
		if ( (ent->e.renderfx & RF_THIRD_PERSON) && !tr.viewParms.isPortal) {
			return;
		}
		// SP fx_cloudlayer: the volumetric clouds take it over (r_clouds + r_cloudLegacy)
		if ( ent->e.reType == RT_CLOUDS && R_CloudsCaptureLegacy(ent) ) {
			return;
		}
		shader = R_GetShaderByHandle( ent->e.customShader );
		R_AddDrawSurf(
			&entitySurface,
			entityNum,
			shader,
			R_SpriteFogNum(ent),
			0,
			R_IsPostRenderEntity(ent),
			0 /* cubeMap */ );
		break;

	case RT_MODEL:
		// we must set up parts of tr.ori for model culling
		R_RotateForEntity( ent, &tr.viewParms, &tr.ori );

		tr.currentModel = R_GetModelByHandle( ent->e.hModel );
		if (!tr.currentModel) {
			R_AddDrawSurf(
				&entitySurface,
				entityNum,
				tr.defaultShader,
				0,
				0,
				R_IsPostRenderEntity(ent),
				0/* cubeMap */ );
		} else {
			switch ( tr.currentModel->type ) {
			case MOD_MESH:
				R_AddMD3Surfaces( ent, entityNum );
				break;
			case MOD_MDR:
				R_MDRAddAnimSurfaces( ent, entityNum );
				break;
			case MOD_IQM:
				R_AddIQMSurfaces( ent, entityNum );
				break;
			case MOD_BRUSH:
				R_AddBrushModelSurfaces( ent, entityNum );
				break;
			case MOD_MDXM:
				if (ent->e.ghoul2)
					R_AddGhoulSurfaces(ent, entityNum);
				break;
			case MOD_BAD:		// null model axis
				if ( (ent->e.renderfx & RF_THIRD_PERSON) && !tr.viewParms.isPortal &&
					!(tr.viewParms.flags & (VPF_LTC_DYNAMIC_SHADOW | VPF_LTC_SABER_SHADOW | VPF_EMITTER_SHADOW)) ) {
					break;
				}

				if ( ent->e.ghoul2 &&
					G2API_HaveWeGhoul2Models(*((CGhoul2Info_v *)ent->e.ghoul2)) )
				{
					R_AddGhoulSurfaces(ent, entityNum);
					break;
				}

				// FIX ME: always draw null axis model instead of rejecting the drawcall
				if (tr.currentModel->dataSize > 0)
					R_AddDrawSurf(
						&entitySurface,
						entityNum,
						tr.defaultShader,
						0,
						0,
						R_IsPostRenderEntity(ent),
						0 /* cubeMap */ );
				break;
			default:
				ri.Error( ERR_DROP, "R_AddEntitySurfaces: Bad modeltype" );
				break;
			}
		}
		break;
	case RT_ENT_CHAIN:
		shader = R_GetShaderByHandle(ent->e.customShader);
		R_AddDrawSurf(
			&entitySurface,
			entityNum,
			shader,
			R_SpriteFogNum(ent),
			false,
			R_IsPostRenderEntity(ent),
			0 /* cubeMap */ );
		break;
	default:
		ri.Error( ERR_DROP, "R_AddEntitySurfaces: Bad reType" );
	}
}

/*
=============
R_AddEntitySurfaces
=============
*/
static void R_AddEntitySurfaces(const trRefdef_t *refdef)
{
	if ( !r_drawentities->integer )
	{
		return;
	}

	int entityStart = 0;
	int numEntities = refdef->num_entities;
	if (tr.world && tr.world->skyboxportal)
	{
		if (tr.viewParms.isSkyPortal)
		{
			// Stop after skyportal entities
			numEntities = tr.skyPortalEntities;
		}
		else
		{
			// Skip skyportal entities
			entityStart = tr.skyPortalEntities;
		}
	}

	for (int i = entityStart; i < numEntities; i++)
	{
		trRefEntity_t *ent = refdef->entities + i;
		// r_sunShadowModelLayer: Ghoul2 bodies are all in the hard layer, skip their
		// skinning setup here
		if ((tr.viewParms.flags & VPF_SHADOWCASCADES) && !(tr.viewParms.flags & VPF_FOLIAGE_OPAQUE_SHADOW) && ent->e.ghoul2 &&
			R_SunShadowSplitActive() && R_IsSunHardShadowEntity(ent))
			continue;
		if (tr.viewParms.flags & VPF_CUBESHADOW)
		{
			// The per face path culls, picks LODs etc. with each face's
			// orientation. Give the entity the face its origin lies in, so
			// that face keeps exactly the old choices; the cull helpers
			// then narrow the face mask to the entity bounds.
			const shadowCube_t *cube = &tr.shadowCube;
			vec3_t d;
			VectorSubtract(ent->e.origin, cube->origin, d);
			int axis = 0;
			if (fabsf(d[1]) > fabsf(d[axis])) axis = 1;
			if (fabsf(d[2]) > fabsf(d[axis])) axis = 2;
			const float sign = d[axis] < 0.0f ? -1.0f : 1.0f;
			for (int f = 0; f < 6; f++)
			{
				if (cube->faceAxis[f] == axis && cube->faceSign[f] == sign)
				{
					tr.viewParms.ori = cube->faces[f].ori;
					tr.viewParms.world = cube->faces[f].world;
					break;
				}
			}
			tr.shadowCube.mask = 0x3F;
		}
		R_AddEntitySurface(refdef, ent, i);
	}
}


/*
====================
R_GenerateDrawSurfs
====================
*/
void R_GenerateDrawSurfs( viewParms_t *viewParms, trRefdef_t *refdef ) {
	// One immutable precipitation interpretation for every scene. Main, portal
	// and shadow commands copy their own refdef, so no view borrows another
	// view's exposure decision.
	R_ResolvePrecipitationState(refdef, viewParms, &refdef->precipitation);

	if (viewParms->flags & VPF_LTC_STATIC_SHADOW)
	{
		R_AddWorldSurfaces(viewParms, refdef);
		return;
	}
	if (viewParms->flags & VPF_SUN_STATIC_SHADOW)
	{
		if (!(viewParms->flags & VPF_SUN_TILE_LOAD_SHADOW))
			R_AddWorldSurfaces(viewParms, refdef);
		return;
	}
	if (viewParms->flags & VPF_POINT_STATIC_SHADOW)
	{
		R_AddWorldSurfaces(viewParms, refdef);
		return;
	}
	// (r_sunShadowMode 2: the residual view walks the scene like a cascade)
	if ((viewParms->flags & VPF_SUN_HARD_SHADOW) && !R_RtShadowsResidualActive())
	{
		if (!(refdef->sunShadowHardMask & (1 << viewParms->targetFboLayer)))
			return;
		const int first = (tr.world && tr.world->skyboxportal) ? tr.skyPortalEntities : 0;
		for (int i = first; i < refdef->num_entities; ++i)
			if (R_IsSunHardShadowEntity(&refdef->entities[i]))
				R_AddEntitySurface(refdef, &refdef->entities[i], i);
		return;
	}
	if (viewParms->flags & VPF_LTC_DYNAMIC_SHADOW)
	{
		for (int i = 0; i < refdef->num_entities; ++i)
			if (refdef->entities[i].e.reType == RT_MODEL && (refdef->entities[i].e.ghoul2 ||
				(viewParms->localBrushCasters && R_GetModelByHandle(refdef->entities[i].e.hModel)->type == MOD_BRUSH)))
				R_AddEntitySurface(refdef, &refdef->entities[i], i);
		return;
	}
	if (viewParms->flags & (VPF_LTC_SABER_SHADOW | VPF_EMITTER_SHADOW))
	{
		R_AddWorldSurfaces(viewParms, refdef);
		for (int i = 0; i < refdef->num_entities; ++i)
			if (refdef->entities[i].e.reType == RT_MODEL)
				R_AddEntitySurface(refdef, &refdef->entities[i], i);
		return;
	}

	// TODO: Get rid of this
	if (viewParms->viewParmType == VPT_PLAYER_SHADOWS)
	{
		int entityNum = viewParms->targetFboLayer;
		trRefEntity_t *ent = refdef->entities + entityNum;
		R_AddEntitySurface(refdef, ent, entityNum);
		return;
	}

	R_AddWorldSurfaces(viewParms, refdef);

	R_AddEntitySurfaces(refdef);

	if (viewParms->flags & VPF_CUBESHADOW)
		tr.shadowCube.mask = 0x3F;
	R_AddPolygonSurfaces(refdef);

	if ( tr.viewParms.viewParmType >= VPT_PORTAL &&
		 tr.world &&
		 backEndData->currentFrame->currentScene == 0 )
	{
		R_AddWeatherSurfaces();
	}

	// underwater motes and micro-bubbles (main view of the world scene only)
	R_AddWaterParticleSurfaces(refdef, viewParms);
}

/*
================
R_DebugPolygon
================
*/
void R_DebugPolygon( int color, int numPoints, float *points ) {
	// FIXME: implement this
#if 0
	int		i;

	GL_State( GLS_DEPTHMASK_TRUE | GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE );

	// draw solid shade

	qglColor3f( color&1, (color>>1)&1, (color>>2)&1 );
	qglBegin( GL_POLYGON );
	for ( i = 0 ; i < numPoints ; i++ ) {
		qglVertex3fv( points + i * 3 );
	}
	qglEnd();

	// draw wireframe outline
	GL_State( GLS_POLYMODE_LINE | GLS_DEPTHMASK_TRUE | GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE );
	qglDepthRange( 0, 0 );
	qglColor3f( 1, 1, 1 );
	qglBegin( GL_POLYGON );
	for ( i = 0 ; i < numPoints ; i++ ) {
		qglVertex3fv( points + i * 3 );
	}
	qglEnd();
	qglDepthRange( 0, 1 );
#endif
}

/*
====================
R_DebugGraphics

Visualization aid for movement clipping debugging
====================
*/
void R_DebugGraphics( void ) {
	if ( !r_debugSurface->integer ) {
		return;
	}

	R_IssuePendingRenderCommands();

	GL_Bind( tr.whiteImage);
	GL_Cull( CT_FRONT_SIDED );
	ri.CM_DrawDebugSurface( R_DebugPolygon );
}


/*
================
R_SkyPortalCollectOccluders

r_skyPortalCull: the skyportal view is drawn (and executed) before the main
view, which covers it wherever it has an opaque surface. Walk the world with
the main view's parms, which R_GatherFrameViews already set up, and keep the
surfaces the main pass draws opaque over every pixel they cover: world, opaque
sort, no blend / alpha test / deform (DEPTHPREPASS_SIMPLE). The skyportal
backend writes them at depth 0 before its own passes (RB_SkyPortalOccluders).
================
*/
static std::vector<drawSurf_t> s_skyPortalOccluders;
static viewParms_t s_skyPortalOccluderParms;
static int s_numSkyPortalOccluders;

static void R_SkyPortalCollectOccluders( void )
{
	s_numSkyPortalOccluders = 0;
	if ( !r_skyPortalCull->integer || R_CompareOff(RC_SKYPORTALCULL) || !tr.world ||
		(tr.refdef.rdflags & RDF_NOWORLDMODEL) )
		return;

	// Non-opaque q3map_alphashadow stages currently write the camera prepass
	// with modern sun alpha casters enabled. They can hide the opaque world
	// behind them and then blend over the skyportal colour. Keep that legacy
	// background intact until the camera-prepass policy is changed separately.
	if (r_sunShadowMode->integer && r_sunShadowAlphaCasters->integer)
		return;

	// Entity-forced transparency/distortion can likewise keep an opaque
	// material's prepass depth while its colour still needs the background.
	if (r_drawentities->integer)
		for (int i = 0; i < tr.refdef.num_entities; ++i)
			if (tr.refdef.entities[i].e.reType == RT_MODEL &&
				(tr.refdef.entities[i].e.renderfx & (RF_FORCE_ENT_ALPHA | RF_DISTORTION)))
				return;

	const viewParms_t *mainParms = nullptr;
	for ( int i = 0; i < tr.numCachedViewParms; i++ )
	{
		if ( tr.cachedViewParms[i].viewParmType == VPT_MAIN )
			mainParms = &tr.cachedViewParms[i];
	}
	if ( !mainParms ||
		mainParms->viewportX != tr.viewParms.viewportX ||
		mainParms->viewportY != tr.viewParms.viewportY ||
		mainParms->viewportWidth != tr.viewParms.viewportWidth ||
		mainParms->viewportHeight != tr.viewParms.viewportHeight ||
		mainParms->targetFbo != tr.viewParms.targetFbo )
		return;

	// appended after the skyportal's own surfaces, then taken out again (the
	// list wraps at MAX_DRAWSURFS: keep clear of the skyportal's own entries)
	const viewParms_t skyPortalParms = tr.viewParms;
	const int firstSurf = tr.refdef.numDrawSurfs;
	if ( firstSurf >= MAX_DRAWSURFS / 2 )
		return;
	tr.viewCount++;
	tr.viewParms = *mainParms;
	tr.viewParms.frameSceneNum = tr.frameSceneNum;
	tr.viewParms.frameCount = tr.frameCount;
	R_AddWorldSurfaces(&tr.viewParms, &tr.refdef);

	const int numSurfs = Q_min(tr.refdef.numDrawSurfs, MAX_DRAWSURFS) - firstSurf;
	if ( (int)s_skyPortalOccluders.size() < numSurfs )
		s_skyPortalOccluders.resize(numSurfs);
	for ( int i = 0; i < numSurfs; i++ )
	{
		const drawSurf_t *drawSurf = tr.refdef.drawSurfs + firstSurf + i;
		shader_t *shader;
		int cubemapIndex, postRender, entityNum;
		R_DecomposeSort(drawSurf->sort, &entityNum, &shader, &cubemapIndex, &postRender);
		if ( entityNum != REFENTITYNUM_WORLD ||
			shader->sort != SS_OPAQUE ||
			shader->depthPrepass != DEPTHPREPASS_SIMPLE ||
			shader->useDistortion ||
			(drawSurf->waterKey & WATERKEY_INTERFACE) ||
			(*drawSurf->surface != SF_FACE && *drawSurf->surface != SF_GRID &&
			 *drawSurf->surface != SF_TRIANGLES && *drawSurf->surface != SF_VBO_MESH) )
			continue;
		s_skyPortalOccluders[s_numSkyPortalOccluders++] = *drawSurf;
	}
	s_skyPortalOccluderParms = tr.viewParms;

	tr.refdef.numDrawSurfs = firstSurf;
	tr.viewCount++;
	tr.viewParms = skyPortalParms;
}

int R_SkyPortalTakeOccluders( const drawSurf_t **drawSurfs, const viewParms_t **viewParms )
{
	const int numSurfs = s_numSkyPortalOccluders;
	s_numSkyPortalOccluders = 0;
	*drawSurfs = s_skyPortalOccluders.data();
	*viewParms = &s_skyPortalOccluderParms;
	return numSurfs;
}

// A working layer persists between exact cache hits. Remember where the last
// dynamic pass could write, not where this frame's objects happen to be.
// Unknown or shader-displaced geometry deliberately falls back to a full copy.
static void R_DisableUnboundedSunShadowCache(int level);

// Separate rectangles (x0, y0, x1, y1): two characters in opposite corners of
// a cascade restore two small footprints, not the whole map between them.
struct sunShadowDamage_t
{
	int count;
	vec4i_t rects[SUN_SHADOW_MAX_RESTORE_RECTS];
};

static int64_t R_SunShadowDamageArea(int x0, int y0, int x1, int y1)
{
	return (int64_t)(x1 - x0) * (y1 - y0);
}

static void R_AddSunShadowDamage(sunShadowDamage_t& damage, int x0, int y0, int x1, int y1)
{
	if (x1 <= x0 || y1 <= y0)
		return;
	// Absorb every touching rectangle; once the list is full, fold into the
	// one whose union grows the least. Each pass removes one entry.
	for (;;)
	{
		int merge = -1;
		for (int i = 0; i < damage.count && merge < 0; ++i)
		{
			const int *r = damage.rects[i];
			if (x0 <= r[2] && r[0] <= x1 && y0 <= r[3] && r[1] <= y1)
				merge = i;
		}
		if (merge < 0 && damage.count == SUN_SHADOW_MAX_RESTORE_RECTS)
		{
			int64_t best = INT64_MAX;
			for (int i = 0; i < damage.count; ++i)
			{
				const int *r = damage.rects[i];
				const int64_t growth = R_SunShadowDamageArea(Q_min(x0, r[0]), Q_min(y0, r[1]),
					Q_max(x1, r[2]), Q_max(y1, r[3])) - R_SunShadowDamageArea(r[0], r[1], r[2], r[3]);
				if (growth < best)
				{
					best = growth;
					merge = i;
				}
			}
		}
		if (merge < 0)
			break;
		const int *r = damage.rects[merge];
		x0 = Q_min(x0, r[0]); y0 = Q_min(y0, r[1]);
		x1 = Q_max(x1, r[2]); y1 = Q_max(y1, r[3]);
		Com_Memcpy(damage.rects[merge], damage.rects[--damage.count], sizeof(vec4i_t));
	}
	VectorSet4(damage.rects[damage.count], x0, y0, x1, y1);
	damage.count++;
}

// A world overlay surface that is not animated writes the same depth on every
// exact cache hit, so the working layer never has to forget it. Only shaders
// known through the sort key qualify: simple-depth surfaces are sorted with
// the default shader and stay in the damage.
static qboolean R_SunShadowOverlayIsStable(const shader_t *shader)
{
	if (!shader || shader == tr.defaultShader ||
		shader->numDeforms || shader->foliageHint != FOLIAGE_NONE ||
		shader->numSurfaceSpriteStages || shader->pomSilhouette || shader->useDistortion ||
		(shader->surfaceFlags & SURF_FORCESIGHT))
	{
		return qfalse;
	}
	for (int i = 0; i < MAX_SHADER_STAGES; ++i)
	{
		const shaderStage_t *stage = shader->stages[i];
		if (!stage || !stage->active)
			break;
		const textureBundle_t& bundle = stage->bundle[TB_COLORMAP];
		if (bundle.numImageAnimations > 1 || bundle.isVideoMap || bundle.numTexMods)
			return qfalse;
		switch (stage->alphaGen)
		{
		case AGEN_IDENTITY:
		case AGEN_SKIP:
		case AGEN_CONST:
		case AGEN_VERTEX:
		case AGEN_ONE_MINUS_VERTEX:
			break;
		default:
			return qfalse;
		}
	}
	return qtrue;
}

static void R_PrepareSunShadowRestore()
{
	if (!(tr.viewParms.flags & VPF_SUN_DYNAMIC_SHADOW))
		return;
	struct workingLayer_t { qboolean valid; sunShadowDamage_t damage; };
	static workingLayer_t working[3] = {};
	const int level = tr.viewParms.targetFboLayer;
	if (level < 0 || level >= 3)
		return;
	const int width = tr.viewParms.viewportWidth, height = tr.viewParms.viewportHeight;
	workingLayer_t& old = working[level];
	if (tr.viewParms.sunShadowFullRestore || !old.valid)
	{
		VectorSet4(tr.viewParms.sunShadowRestoreRects[0], 0, 0, width, height);
		tr.viewParms.sunShadowRestoreRectCount = 1;
	}
	else
	{
		tr.viewParms.sunShadowRestoreRectCount = old.damage.count;
		for (int i = 0; i < old.damage.count; ++i)
		{
			const int *r = old.damage.rects[i];
			VectorSet4(tr.viewParms.sunShadowRestoreRects[i], r[0], r[1], r[2] - r[0], r[3] - r[1]);
		}
	}
	for (int i = 0; i < tr.viewParms.sunShadowRestoreRectCount; ++i)
		tr.sunShadowCacheRestoredPixels += (uint64_t)tr.viewParms.sunShadowRestoreRects[i][2] *
			tr.viewParms.sunShadowRestoreRects[i][3];

	sunShadowDamage_t damage = {};
	int lastGhoulEntity = -1;
	bool full = tr.viewParms.sunShadowUnboundedDamage != qfalse;
	const float *mvp = tr.refdef.sunShadowMvp[level];
	for (int i = tr.refdef.fistDrawSurf; i < tr.refdef.numDrawSurfs && !full; ++i)
	{
		const drawSurf_t& surf = tr.refdef.drawSurfs[i & DRAWSURF_MASK];
		int entityNum, cubemap, postRender;
		shader_t *shader;
		R_DecomposeSort(surf.sort, &entityNum, &shader, &cubemap, &postRender);
		// Raw foliage evidence includes harmless two-sided/alpha/negative
		// flags on ordinary materials. Only resolved motion changes bounds.
		if (shader->numDeforms || surf.foliage.cls != FOLIAGE_NONE)
		{
			full = true;
			break;
		}
		vec3_t bounds[2];
		const surfaceType_t type = *surf.surface;
		const refEntity_t *localEntity = nullptr;
		if ((entityNum == REFENTITYNUM_WORLD || (entityNum >= 0 && entityNum < tr.refdef.num_entities)) &&
			(type == SF_FACE || type == SF_GRID || type == SF_TRIANGLES || type == SF_VBO_MESH))
		{
			if (entityNum == REFENTITYNUM_WORLD && surf.waterKey == 0 &&
				R_SunShadowOverlayIsStable(shader))
				continue;
			const auto *bsp = (const srfBspSurface_t *)surf.surface;
			VectorCopy(bsp->cullBounds[0], bounds[0]);
			VectorCopy(bsp->cullBounds[1], bounds[1]);
			if (entityNum != REFENTITYNUM_WORLD)
				localEntity = &tr.refdef.entities[entityNum].e;
		}
		else if (type == SF_VBO_MDVMESH && entityNum >= 0 && entityNum < tr.refdef.num_entities)
		{
			const auto *mesh = (const srfVBOMDVMesh_t *)surf.surface;
			const mdvModel_t *model = mesh->mdvModel;
			localEntity = &tr.refdef.entities[entityNum].e;
			if (!model || model->plantSkel ||
				localEntity->frame < 0 || localEntity->frame >= model->numFrames ||
				localEntity->oldframe < 0 || localEntity->oldframe >= model->numFrames ||
				localEntity->backlerp < 0.0f || localEntity->backlerp > 1.0f)
			{
				full = true;
				break;
			}
			for (int j = 0; j < 3; ++j)
			{
				bounds[0][j] = Q_min(model->frames[localEntity->frame].bounds[0][j],
					model->frames[localEntity->oldframe].bounds[0][j]);
				bounds[1][j] = Q_max(model->frames[localEntity->frame].bounds[1][j],
					model->frames[localEntity->oldframe].bounds[1][j]);
			}
		}
		else if (type == SF_MDX && entityNum >= 0 && entityNum < tr.refdef.num_entities)
		{
			// A Ghoul2 entity can submit dozens of body/attachment surfaces;
			// its model sphere is identical for all of them.
			if (lastGhoulEntity == entityNum)
				continue;
			lastGhoulEntity = entityNum;
			// Use the same model sphere supplied for Ghoul2 culling / player
			// shadows, including modelScale and non-normalized entity axes.
			const refEntity_t& ent = tr.refdef.entities[entityNum].e;
			float scale = Q_max(fabsf(ent.modelScale[0]),
				Q_max(fabsf(ent.modelScale[1]), fabsf(ent.modelScale[2])));
			if (scale == 0.0f) scale = 1.0f;
			const float radius = ent.radius * scale * 1.2f;
			if (!(radius > 0.0f))
			{
				full = true;
				break;
			}
			for (int j = 0; j < 3; ++j)
			{
				const float extent = radius * (fabsf(ent.axis[0][j]) +
					fabsf(ent.axis[1][j]) + fabsf(ent.axis[2][j]));
				bounds[0][j] = ent.origin[j] - extent;
				bounds[1][j] = ent.origin[j] + extent;
			}
		}
		else
		{
			full = true;
			break;
		}
		float loX = (float)width, loY = (float)height, hiX = 0.0f, hiY = 0.0f;
		for (int corner = 0; corner < 8; ++corner)
		{
			vec3_t point;
			for (int j = 0; j < 3; ++j) point[j] = bounds[(corner >> j) & 1][j];
			if (localEntity)
			{
				vec3_t worldPoint;
				VectorCopy(localEntity->origin, worldPoint);
				for (int j = 0; j < 3; ++j)
					VectorMA(worldPoint, point[j], localEntity->axis[j], worldPoint);
				VectorCopy(worldPoint, point);
			}
			const float x = 0.5f * width * (1.0f + mvp[0] * point[0] +
				mvp[4] * point[1] + mvp[8] * point[2] + mvp[12]);
			const float y = 0.5f * height * (1.0f + mvp[1] * point[0] +
				mvp[5] * point[1] + mvp[9] * point[2] + mvp[13]);
			if (!std::isfinite(x) || !std::isfinite(y)) { full = true; break; }
			loX = Q_min(loX, x); loY = Q_min(loY, y);
			hiX = Q_max(hiX, x); hiY = Q_max(hiY, y);
		}
		if (full)
			break;
		// Guard rasterization rounding and polygon edges. Clamp before the
		// float-to-int conversion, including completely off-map objects.
		R_AddSunShadowDamage(damage,
			(int)floorf(Com_Clamp(0.0f, (float)width, loX - 4.0f)),
			(int)floorf(Com_Clamp(0.0f, (float)height, loY - 4.0f)),
			(int)ceilf(Com_Clamp(0.0f, (float)width, hiX + 4.0f)),
			(int)ceilf(Com_Clamp(0.0f, (float)height, hiY + 4.0f)));
	}
	int64_t damageArea = 0;
	for (int i = 0; i < damage.count; ++i)
		damageArea += R_SunShadowDamageArea(damage.rects[i][0], damage.rects[i][1],
			damage.rects[i][2], damage.rects[i][3]);
	// Past half the layer one copy is cheaper than several.
	if (full || 2 * damageArea > (int64_t)width * height)
	{
		damage.count = 0;
		R_AddSunShadowDamage(damage, 0, 0, width, height);
		if (full && r_sunShadowCache->integer == 1)
			R_DisableUnboundedSunShadowCache(level);
	}
	old.damage = damage;
	old.valid = qtrue;
}

/*
================
R_RenderView

A view may be either the actual camera view,
or a mirror / remote location
================
*/
void R_RenderView (viewParms_t *parms) {

	if ( parms->viewportWidth <= 0 || parms->viewportHeight <= 0 ) {
		return;
	}

	tr.viewCount++;

	tr.viewParms = *parms;
	tr.viewParms.frameSceneNum = tr.frameSceneNum;
	tr.viewParms.frameCount = tr.frameCount;

	tr.refdef.fistDrawSurf = tr.refdef.numDrawSurfs;
	tr.viewParms.sunShadowUnboundedDamage = qfalse;

	R_GenerateDrawSurfs(&tr.viewParms, &tr.refdef);
	R_PrepareSunShadowRestore();

	if (tr.viewParms.viewParmType == VPT_SKYPORTAL)
		R_SkyPortalCollectOccluders();

	R_SortAndSubmitDrawSurfs( tr.refdef.drawSurfs + tr.refdef.fistDrawSurf, tr.refdef.numDrawSurfs - tr.refdef.fistDrawSurf);

	// draw main system development information (surface outlines, etc)
	R_DebugGraphics();
}


/*
================
R_RenderCubeShadowView

r_shadowSinglePass: the 6 face views of one point light shadow cube
(VPF_POINTCUBE, consecutive in tr.cachedViewParms) from a single walk.
The surfaces are collected once with a face mask, sorted once, and every face
gets the masked subset in sort order as its own draw command, so the backend
renders each face exactly as a separate view would.
================
*/
// r_shadowLayered: surfaces drawn through the generic / lightall stage
// programs (which can write gl_Layer). The others build their own draw items.
static bool R_ShadowCubeLayerableSurface( surfaceType_t type )
{
	switch ( type )
	{
	case SF_FACE:
	case SF_GRID:
	case SF_TRIANGLES:
	case SF_POLY:
	case SF_MDV:
	case SF_MDR:
	case SF_IQM:
	case SF_MDX:
	case SF_VBO_MESH:
	case SF_VBO_MDVMESH:
		return true;
	default:
		return false;
	}
}

bool R_RenderCubeShadowView( const viewParms_t *faces, bool allowLayered, int faceSurfsOut[6] )
{
	shadowCube_t *cube = &tr.shadowCube;
	VectorCopy(faces[0].ori.origin, cube->origin);
	cube->radius = faces[0].zFar;
	cube->faces = faces;
	cube->mask = 0x3F;
	for (int f = 0; f < 6; f++)
	{
		const float *fwd = faces[f].ori.axis[0];
		int axis = 0;
		if (fabsf(fwd[1]) > fabsf(fwd[axis])) axis = 1;
		if (fabsf(fwd[2]) > fabsf(fwd[axis])) axis = 2;
		cube->faceAxis[f] = axis;
		cube->faceSign[f] = fwd[axis] < 0.0f ? -1.0f : 1.0f;
	}

	tr.viewCount++;

	tr.viewParms = faces[0];
	tr.viewParms.flags |= VPF_CUBESHADOW;
	tr.viewParms.frameSceneNum = tr.frameSceneNum;
	tr.viewParms.frameCount = tr.frameCount;

	const int first = tr.refdef.numDrawSurfs;
	tr.refdef.fistDrawSurf = first;

	R_GenerateDrawSurfs(&tr.viewParms, &tr.refdef);

	const int numSurfs = tr.refdef.numDrawSurfs - first;
	int faceSurfs[6] = {};
	int total = numSurfs;
	if (numSurfs > 0 && numSurfs <= MAX_DRAWSURFS)
	{
		R_RadixSort(tr.refdef.drawSurfs + first, numSurfs);
		for (int i = 0; i < numSurfs; i++)
		{
			const uint8_t mask = tr.refdef.drawSurfs[first + i].cubeFaceMask;
			for (int f = 0; f < 6; f++)
				faceSurfs[f] += (mask >> f) & 1;
		}
		for (int f = 0; f < 6; f++)
			total += faceSurfs[f];
	}

	if (faceSurfsOut)
		Com_Memcpy(faceSurfsOut, faceSurfs, sizeof(faceSurfs));

	// r_shadowLayered: one command, every surface once, drawn into each face
	// of its mask by the layered FBO of the cube slot
	int slot = -1;
	if (allowLayered && r_shadowLayered->integer && numSurfs > 0 && numSurfs <= MAX_DRAWSURFS)
	{
		for (int i = 0; i < MAX_DLIGHTS; i++)
		{
			if (tr.shadowCubeFbo[i * 6] == faces[0].targetFbo)
			{
				slot = i;
				break;
			}
		}
		if (slot >= 0 && !tr.shadowCubeLayerFbo[slot])
			slot = -1;
		for (int i = 0; i < numSurfs && slot >= 0; i++)
		{
			if (!R_ShadowCubeLayerableSurface(*tr.refdef.drawSurfs[first + i].surface))
				slot = -1;
		}
	}
	if (slot >= 0)
	{
		// the same products as the camera blocks of the faces (RB_UpdateCameraConstants)
		for (int f = 0; f < 6; f++)
			Matrix16Multiply(faces[f].projectionMatrix, faces[f].world.modelViewMatrix,
				tr.shadowCubeLayerViewProj[slot][f]);

		tr.viewParms = faces[0];
		tr.viewParms.flags |= VPF_CUBELAYERED;
		tr.viewParms.targetFbo = tr.shadowCubeLayerFbo[slot];
		tr.viewParms.targetFboLayer = slot;
		tr.viewParms.frameSceneNum = tr.frameSceneNum;
		tr.viewParms.frameCount = tr.frameCount;
		R_AddDrawSurfCmd(tr.refdef.drawSurfs + first, numSurfs);
		return true;
	}

	if (first + total > MAX_DRAWSURFS)
	{
		// the per face copies would wrap: render the faces one by one
		for (int f = 0; f < 6; f++)
		{
			tr.refdef.numDrawSurfs = 0;
			R_RenderView(const_cast<viewParms_t *>(&faces[f]));
		}
		return false;
	}

	for (int f = 0; f < 6; f++)
	{
		// a face without surfaces gets no command, as a separate view
		if (!faceSurfs[f])
			continue;

		const int start = tr.refdef.numDrawSurfs;
		drawSurf_t *dst = tr.refdef.drawSurfs + start;
		const uint8_t bit = (uint8_t)(1 << f);
		for (int i = 0; i < numSurfs; i++)
		{
			const drawSurf_t *src = tr.refdef.drawSurfs + first + i;
			if (src->cubeFaceMask & bit)
				*dst++ = *src;
		}
		tr.refdef.numDrawSurfs = start + faceSurfs[f];

		tr.viewParms = faces[f];
		tr.viewParms.frameSceneNum = tr.frameSceneNum;
		tr.viewParms.frameCount = tr.frameCount;
		R_AddDrawSurfCmd(tr.refdef.drawSurfs + start, faceSurfs[f]);
	}
	return false;
}

void R_RenderDlightCubemaps(const refdef_t *fd)
{
	int i;

	for (i = 0; i < tr.refdef.num_dlights; i++)
	{
		viewParms_t		shadowParms;
		int j;

		Com_Memset( &shadowParms, 0, sizeof( shadowParms ) );

		shadowParms.viewportX = 0;
		shadowParms.viewportY = 0;
		shadowParms.viewportWidth = DSHADOW_MAP_SIZE;
		shadowParms.viewportHeight = DSHADOW_MAP_SIZE;
		shadowParms.isPortal = qfalse;
		shadowParms.isMirror = qfalse;

		shadowParms.fovX = 90;
		shadowParms.fovY = 90;

		shadowParms.flags = VPF_DEPTHSHADOW | VPF_NOVIEWMODEL | VPF_POINTSHADOW;
		shadowParms.zFar = tr.refdef.dlights[i].radius;
		shadowParms.zNear = 1.0f;

		VectorCopy( tr.refdef.dlights[i].origin, shadowParms.ori.origin );

		for (j = 0; j < 6; j++)
		{
			switch(j)
			{
				case 0:
					// -X
					VectorSet( shadowParms.ori.axis[0], -1,  0,  0);
					VectorSet( shadowParms.ori.axis[1],  0,  0, -1);
					VectorSet( shadowParms.ori.axis[2],  0,  1,  0);
					break;
				case 1:
					// +X
					VectorSet( shadowParms.ori.axis[0],  1,  0,  0);
					VectorSet( shadowParms.ori.axis[1],  0,  0,  1);
					VectorSet( shadowParms.ori.axis[2],  0,  1,  0);
					break;
				case 2:
					// -Y
					VectorSet( shadowParms.ori.axis[0],  0, -1,  0);
					VectorSet( shadowParms.ori.axis[1],  1,  0,  0);
					VectorSet( shadowParms.ori.axis[2],  0,  0, -1);
					break;
				case 3:
					// +Y
					VectorSet( shadowParms.ori.axis[0],  0,  1,  0);
					VectorSet( shadowParms.ori.axis[1],  1,  0,  0);
					VectorSet( shadowParms.ori.axis[2],  0,  0,  1);
					break;
				case 4:
					// -Z
					VectorSet( shadowParms.ori.axis[0],  0,  0, -1);
					VectorSet( shadowParms.ori.axis[1],  1,  0,  0);
					VectorSet( shadowParms.ori.axis[2],  0,  1,  0);
					break;
				case 5:
					// +Z
					VectorSet( shadowParms.ori.axis[0],  0,  0,  1);
					VectorSet( shadowParms.ori.axis[1], -1,  0,  0);
					VectorSet( shadowParms.ori.axis[2],  0,  1,  0);
					break;
			}

			shadowParms.targetFbo = tr.shadowCubeFbo[i*6+j];
			shadowParms.targetFboLayer = 0;

			R_RenderView(&shadowParms);

			R_IssuePendingRenderCommands();

			tr.refdef.numDrawSurfs = 0;
		}
	}
}

void R_SetOrientationOriginAndAxis(
	orientationr_t& orientation,
	const vec3_t origin,
	const vec3_t forward,
	const vec3_t left,
	const vec3_t up)
{
	VectorCopy(origin, orientation.origin);
	VectorCopy(forward, orientation.axis[0]);
	VectorCopy(left, orientation.axis[1]);
	VectorCopy(up, orientation.axis[2]);
}

void R_SetOrientationOriginAndAxis(
	orientationr_t& orientation,
	const vec3_t origin,
	const matrix3_t axis)
{
	R_SetOrientationOriginAndAxis(orientation, origin, axis[0], axis[1], axis[2]);
}

void R_SetupViewParmsForOrthoRendering(
	int viewportWidth,
	int viewportHeight,
	FBO_t *fbo,
	viewParmFlags_t viewParmFlags,
	const orientationr_t& orientation,
	const vec3_t viewBounds[2])
{
	viewParms_t& viewParms = tr.viewParms;

	viewParms = {};
	viewParms.viewportWidth  = viewportWidth;
	viewParms.viewportHeight = viewportHeight;
	viewParms.flags = viewParmFlags;
	viewParms.targetFbo = fbo;
	viewParms.zFar = viewBounds[1][0];
	VectorCopy(orientation.origin, viewParms.ori.origin);
	for (int i = 0; i < 3; ++i)
		VectorCopy(orientation.axis[i], viewParms.ori.axis[i]);

	VectorCopy(orientation.origin, viewParms.pvsOrigin);

	tr.viewCount++;

	viewParms.frameSceneNum = tr.frameSceneNum;
	viewParms.frameCount = tr.frameCount;

	R_RotateForViewer(&viewParms.world, &viewParms);
	R_SetupProjectionOrtho(&viewParms, viewBounds);
}

void R_SetupPshadowMaps(trRefdef_t *refdef)
{
	int i;

	// first, make a list of shadows
	for ( i = 0; i < refdef->num_entities; i++)
	{
		trRefEntity_t *ent = &refdef->entities[i];

		if (ent->characterRenderCulled || (ent->e.renderfx & (RF_FIRST_PERSON | RF_NOSHADOW | RF_DEPTHHACK)))
			continue;

		if((ent->e.renderfx & RF_THIRD_PERSON))
			continue;

		if (ent->e.reType == RT_MODEL)
		{
			model_t *model = R_GetModelByHandle( ent->e.hModel );
			pshadow_t shadow;
			float radius = 0.0f;
			vec3_t diff;
			int j;

			if (!model)
				continue;

			switch (model->type)
			{
				case MOD_MDXM:
				case MOD_BAD:
				{
					if (ent->e.ghoul2 && G2API_HaveWeGhoul2Models(*((CGhoul2Info_v *)ent->e.ghoul2)))
					{
						shader_t *cust_shader = nullptr;
						if (ent->e.customShader)
						{
							cust_shader = R_GetShaderByHandle(ent->e.customShader);
							if (cust_shader->sort != SS_OPAQUE)
								continue;
						}
						// handles both scaled axes and legacy modelScale-only paths
						radius = ent->e.radius * ent->maxModelScale * 1.2f;
					}
				}
				break;

				default:
					break;
			}

			if (!radius)
				continue;

			// Cull entities that are behind the viewer by more than lightRadius
			VectorSubtract(ent->e.lightingOrigin, refdef->vieworg, diff);
			if (DotProduct(diff, refdef->viewaxis[0]) < -r_pshadowDist->value)
				continue;

			memset(&shadow, 0, sizeof(shadow));

			shadow.numEntities = 1;
			shadow.entityNums[0] = i;
			shadow.viewRadius = radius;
			shadow.lightRadius = r_pshadowDist->value;
			VectorCopy(ent->e.lightingOrigin, shadow.viewOrigin);
			shadow.sort = DotProduct(diff, diff) / (radius * radius);
			VectorCopy(ent->e.origin, shadow.entityOrigins[0]);
			shadow.entityRadiuses[0] = radius;

			for (j = 0; j < MAX_CALC_PSHADOWS; j++)
			{
				pshadow_t swap;

				if (j + 1 > refdef->num_pshadows)
				{
					refdef->num_pshadows = j + 1;
					refdef->pshadows[j] = shadow;
					break;
				}

				// sort shadows by distance from camera divided by radius
				// FIXME: sort better
				if (refdef->pshadows[j].sort <= shadow.sort)
					continue;

				swap = refdef->pshadows[j];
				refdef->pshadows[j] = shadow;
				shadow = swap;
			}
		}
	}

	// cap number of drawn pshadows
	if (refdef->num_pshadows > MAX_DRAWN_PSHADOWS)
	{
		refdef->num_pshadows = MAX_DRAWN_PSHADOWS;
	}

	// next, fill up the rest of the shadow info
	for ( i = 0; i < refdef->num_pshadows; i++)
	{
		pshadow_t *shadow = &refdef->pshadows[i];
		vec3_t up;
		vec3_t ambientLight, directedLight, lightDir;

		VectorSet(lightDir, 0.57735f, 0.57735f, 0.57735f);

		R_LightForPoint(shadow->viewOrigin, ambientLight, directedLight, lightDir);
#if 1
		lightDir[2] = 0.0f;
		VectorNormalize(lightDir);
		VectorSet(lightDir, lightDir[0] * 0.3f, lightDir[1] * 0.3f, 1.0f);
		VectorNormalize(lightDir);
#else
		// sometimes there's no light
		if (DotProduct(lightDir, lightDir) < 0.9f)
			VectorSet(lightDir, 0.0f, 0.0f, 1.0f);
#endif
		if (shadow->viewRadius * 3.0f > shadow->lightRadius)
		{
			shadow->lightRadius = shadow->viewRadius * 3.0f;
		}

		VectorMA(shadow->viewOrigin, shadow->viewRadius, lightDir, shadow->lightOrigin);

		// make up a projection, up doesn't matter
		VectorScale(lightDir, -1.0f, shadow->lightViewAxis[0]);
		VectorSet(up, 0, 0, -1);

		if ( fabs(DotProduct(up, shadow->lightViewAxis[0])) > 0.9f )
		{
			VectorSet(up, -1, 0, 0);
		}

		CrossProduct(shadow->lightViewAxis[0], up, shadow->lightViewAxis[1]);
		VectorNormalize(shadow->lightViewAxis[1]);
		CrossProduct(shadow->lightViewAxis[0], shadow->lightViewAxis[1], shadow->lightViewAxis[2]);

		VectorCopy(shadow->lightViewAxis[0], shadow->cullPlane.normal);
		shadow->cullPlane.dist = DotProduct(shadow->cullPlane.normal, shadow->lightOrigin);
		shadow->cullPlane.type = PLANE_NON_AXIAL;
		SetPlaneSignbits(&shadow->cullPlane);
	}
}

void R_RenderCubemapSide(const cubemap_t &probe, int cubemapIndex, int cubemapSide, bool bounce)
{
	refdef_t refdef = {};

	VectorCopy(probe.origin, refdef.vieworg);
	refdef.fov_x = 90;
	refdef.fov_y = 90;
	refdef.width = tr.renderCubeFbo[cubemapSide]->width;
	refdef.height = tr.renderCubeFbo[cubemapSide]->height;
	refdef.x = 0;
	refdef.y = 0;

	switch (cubemapSide)
	{
	case 0:
		// +X
		VectorSet(refdef.viewaxis[0], 1, 0, 0);
		VectorSet(refdef.viewaxis[1], 0, 0, 1);
		VectorSet(refdef.viewaxis[2], 0, -1, 0);
		break;
	case 1:
		// -X
		VectorSet(refdef.viewaxis[0], -1, 0, 0);
		VectorSet(refdef.viewaxis[1], 0, 0, -1);
		VectorSet(refdef.viewaxis[2], 0, -1, 0);
		break;
	case 2:
		// +Y
		VectorSet(refdef.viewaxis[0], 0, 1, 0);
		VectorSet(refdef.viewaxis[1], -1, 0, 0);
		VectorSet(refdef.viewaxis[2], 0, 0, 1);
		break;
	case 3:
		// -Y
		VectorSet(refdef.viewaxis[0], 0, -1, 0);
		VectorSet(refdef.viewaxis[1], -1, 0, 0);
		VectorSet(refdef.viewaxis[2], 0, 0, -1);
		break;
	case 4:
		// +Z
		VectorSet(refdef.viewaxis[0], 0, 0, 1);
		VectorSet(refdef.viewaxis[1], -1, 0, 0);
		VectorSet(refdef.viewaxis[2], 0, -1, 0);
		break;
	case 5:
		// -Z
		VectorSet(refdef.viewaxis[0], 0, 0, -1);
		VectorSet(refdef.viewaxis[1], 1, 0, 0);
		VectorSet(refdef.viewaxis[2], 0, -1, 0);
		break;
	}

	RE_BeginFrame(STEREO_CENTER);

	RE_BeginScene(&refdef);

	tr.refdef.colorScale = 1.0f;
	// no r_<feature>Compare split screen baked into the cubemaps
	tr.refdef.compareSplitX = -1.0f;

	for (int i = 0; i < tr.numCachedViewParms; i++)
	{
		if (!tr.cachedViewParms[i].targetFbo)
		{
			tr.cachedViewParms[i].targetFbo = tr.renderCubeFbo[cubemapSide];
			tr.cachedViewParms[i].targetFboLayer = 0;
			tr.cachedViewParms[i].flags |= VPF_NOVIEWMODEL;
			tr.cachedViewParms[i].flags |= VPF_NODIFFUSEIBL;
			if (!bounce)
				tr.cachedViewParms[i].flags |= VPF_NOCUBEMAPS;
		}
		R_PushDebugGroup(AL_VIEW, va("Cubemap %i, side %i", cubemapIndex, cubemapSide));
		R_RenderView(&tr.cachedViewParms[i]);
		R_IssuePendingRenderCommands();
		tr.refdef.numDrawSurfs = 0;
	}

	RE_EndScene();

	R_NewFrameSync();
}

static void R_AddShaderWarmupModels(const vec3_t origin)
{
	// Ordinary MD3s use a different vertex layout from BSP surfaces. Submit
	// registered models that add a new material to the warmup view.
	std::vector<uint8_t> seen(tr.numShaders);
	int submitted = 0;
	for (int i = 1; i < tr.numModels && submitted < 48; ++i)
	{
		const model_t *model = R_GetModelByHandle(i);
		if (model->type != MOD_MESH || !model->data.mdv[0] || model->data.mdv[0]->numFrames != 1 ||
			model->data.mdv[0]->plantSkel)
			continue;
		const mdvModel_t& mdv = *model->data.mdv[0];
		bool newMaterial = false;
		for (int s = 0; s < mdv.numSurfaces; ++s)
		{
			const mdvSurface_t& mesh = mdv.surfaces[s];
			const int shader = mesh.numShaderIndexes ? mesh.shaderIndexes[0] : tr.defaultShader->index;
			newMaterial |= !seen[shader];
			seen[shader] = 1;
		}
		if (!newMaterial)
			continue;
		refEntity_t entity = {};
		entity.reType = RT_MODEL;
		entity.hModel = i;
		entity.renderfx = RF_NOSHADOW | RF_LIGHTING_ORIGIN;
		std::fill_n(entity.shaderRGBA, 4, 255);
		AxisClear(entity.axis);
		VectorSet(entity.modelScale, 1.0f, 1.0f, 1.0f);
		VectorCopy(origin, entity.lightingOrigin);
		VectorCopy(origin, entity.origin);
		entity.origin[0] += 128.0f;
		VectorCopy(entity.origin, entity.oldorigin);
#ifdef REND2_CAPTURE_SP_ASSETS
		ri.Printf(PRINT_ALL, "RECIPE D %s\n", model->name);
#endif
		RE_AddRefEntityToScene(&entity);
		++submitted;
	}
}

void R_PrewarmLevelDraws(void)
{
	const cvar_t *mode = R_CvarInt("r_shaderDrawPrewarm", "-1", CVAR_ARCHIVE, -1, 1,
		"Prepare representative driver draw states during level loading (-1 NVIDIA, 0 off, 1 on)");
	if (!tr.world || !tr.renderFbo || glConfig.stereoEnabled || r_norefresh->integer ||
		!mode->integer || (mode->integer < 0 && !Q_stristr(glConfig.vendor_string, "NVIDIA")))
		return;

	refdef_t refdef = {};
	refdef.width = glConfig.vidWidth;
	refdef.height = glConfig.vidHeight;
	refdef.fov_x = 90.0f;
	refdef.fov_y = 75.0f;
	refdef.time = tr.refdef.time;
	AxisClear(refdef.viewaxis);
	for (int i = tr.world->numDecisionNodes; i < tr.world->numnodes; ++i)
	{
		const mnode_t& leaf = tr.world->nodes[i];
		if (leaf.cluster < 0)
			continue;
		VectorAdd(leaf.mins, leaf.maxs, refdef.vieworg);
		VectorScale(refdef.vieworg, 0.5f, refdef.vieworg);
		break;
	}

	GLSL_LevelProgressDriver();
	const int start = ri.Milliseconds();
	int draws = 0;
	const int passes = r_lightallSpecialize->integer ? 2 : 1;
	R_IssuePendingRenderCommands();
	FBO_t *const previousFbo = glState.currentFBO;
	for (int pass = 0; pass < passes; ++pass)
	{
		R_InitNextFrame();
		RE_BeginFrame(STEREO_CENTER);
		R_AddShaderWarmupModels(refdef.vieworg);
		const int flags = VPF_SHADER_WARMUP | (pass ? VPF_SHADER_WARMUP_SPECIALIZED : 0);
		RE_BeginScene(&refdef, flags);
		R_RenderView(&tr.cachedViewParms[0]);
		draws += tr.refdef.numDrawSurfs;
		R_IssuePendingRenderCommands();
		RE_EndScene();
		backEndData->currentFrame->hasMainView = qfalse;
		R_NewFrameSync();
	}
	R_InitNextFrame();
	R_ClearFlares();
	qglFinish();
	FBO_Bind(previousFbo);
	ri.Printf(PRINT_ALL, "GLSL: driver warmup submitted %d surfaces in %d views (%d ms)\n",
		draws, passes, ri.Milliseconds() - start);
}

void R_SetupViewParms(const trRefdef_t *refdef)
{
	tr.viewCount++;
	Com_Memset(&tr.viewParms, 0, sizeof(viewParms_t));
	tr.viewParms.viewportX = refdef->x;

	// Shoud be just refef->y but this flips the menu orientation for models, so its actually needed like this
	if (!tr.world || refdef->rdflags & RDF_NOWORLDMODEL)
		tr.viewParms.viewportY = glConfig.vidHeight - (refdef->y + refdef->height);
	else
		tr.viewParms.viewportY = refdef->y;

	tr.viewParms.viewportWidth = refdef->width;
	tr.viewParms.viewportHeight = refdef->height;
	tr.viewParms.zNear = r_znear->value;

	tr.viewParms.fovX = refdef->fov_x;
	tr.viewParms.fovY = refdef->fov_y;

	VectorCopy(refdef->vieworg, tr.viewParms.ori.origin);
	VectorCopy(refdef->viewaxis[0], tr.viewParms.ori.axis[0]);
	VectorCopy(refdef->viewaxis[1], tr.viewParms.ori.axis[1]);
	VectorCopy(refdef->viewaxis[2], tr.viewParms.ori.axis[2]);

	VectorCopy(refdef->vieworg, tr.viewParms.pvsOrigin);

	R_RotateForViewer(&tr.viewParms.world, &tr.viewParms);
	R_SetupProjection(&tr.viewParms, tr.viewParms.zNear, tr.viewParms.zFar, qtrue);

	if (tr.world && !(refdef->rdflags & RDF_NOWORLDMODEL))
	{
		R_MarkLeaves();

		// clear out the visible min/max
		ClearBounds(tr.viewParms.visBounds[0], tr.viewParms.visBounds[1]);
		int planeBits = (tr.viewParms.flags & VPF_FARPLANEFRUSTUM) ? 31 : 15;
		// set vis bounds
		R_RecursiveWorldNode(tr.world->nodes, planeBits, 0, 0);
	}

	R_SetFarClip(&tr.viewParms, refdef);
	R_SetupProjectionZ(&tr.viewParms);
}

qboolean R_AddPortalView(const trRefdef_t *refdef)
{
	if (!tr.world || refdef->rdflags & RDF_NOWORLDMODEL || r_noportals->integer || r_fastsky->integer == 1)
		return qfalse;

	// A portal surface requires a matching camera entity, including mirrors.
	int entity = 0;
	while (entity < refdef->num_entities && refdef->entities[entity].e.reType != RT_PORTALSURFACE)
		++entity;
	if (entity == refdef->num_entities)
		return qfalse;

	std::vector<msurface_t *> portals;
	R_GetVisibleWorldPortalSurfaces(portals);
	for (msurface_t *surface : portals)
	{
		// Only one mirror view at a time. The snapshot remains valid when
		// the recursive view changes tr.viewCount / the compact visible lists.
		if (R_MirrorViewBySurface(surface, REFENTITYNUM_WORLD)) return qtrue;
	}

	for (int i = 0; i < refdef->num_entities; i++)
	{
		trRefEntity_t *ent = &refdef->entities[i];
		switch (ent->e.reType) {
		case RT_PORTALSURFACE:
			break;		// don't draw anything
		case RT_SPRITE:
		case RT_BEAM:
		case RT_ORIENTED_QUAD:
		case RT_ELECTRICITY:
		case RT_LINE:
		case RT_ORIENTEDLINE:
		case RT_CYLINDER:
		case RT_SABER_GLOW:
			break;

		case RT_MODEL:

			// we must set up parts of tr.ori for model culling
			R_RotateForEntity(ent, &tr.viewParms, &tr.ori);

			tr.currentModel = R_GetModelByHandle(ent->e.hModel);
			if (!tr.currentModel) {
				continue;
			}
			else {
				switch (tr.currentModel->type) {
				case MOD_BRUSH:
				{
					//R_AddBrushModelSurfaces(ent, i);
					bmodel_t *bmodel = tr.currentModel->data.bmodel;
					world_t *world = R_GetWorld(bmodel->worldIndex);
					for (int j = 0; j < bmodel->numSurfaces; j++) {
						int surf = bmodel->firstSurface + j;

						// TODO: use pvs of misc_bsp models
						msurface_t	*surface = world->surfaces + surf;
						if (surface->shader->sort != SS_PORTAL) {
							continue;
						}

						// if the mirror was completely clipped away, we may need to check another surface
						if (R_MirrorViewBySurface(surface, i)) {
							return qtrue;		// only one mirror view at a time
						}
					}
				}
				break;
				case MOD_MESH:
				case MOD_MDR:
				case MOD_IQM:
				case MOD_MDXM:
				case MOD_BAD:
				default:
					break;
				}
			}
			break;
		case RT_ENT_CHAIN:
			break;
		default:
			break;
		}
	}

	return qfalse;
}

static float CalcSplit(float n, float f, float i, float m)
{
	return (n * pow(f / n, i / m) + (f - n) * i / m) / 2.0f;
}

struct sunShadowCacheState_t
{
	world_t *world;
	int casterGeneration;
	uint64_t casterSettings;
	qboolean valid[3];
	qboolean observed[3];
	int stableFrames[3];
	float observedMvp[3][16];
	qboolean unbounded[3];
	float unboundedMvp[3][16];
	float mvp[3][16];
	vec3_t axis[3][3];
	vec3_t bounds[3][2];
	float centerX[3], centerY[3];
	float texelX[3], texelY[3];
	int bank[3];
};

static sunShadowCacheState_t s_sunShadowCache;

static void R_DisableUnboundedSunShadowCache(int level)
{
	// Mode 1 is the low-overhead path, not a mandatory full-layer copy for
	// scenes with unbounded moving foliage/deforms. Retry when the window or
	// caster settings change; modes 2/3 remain explicit experiments.
	s_sunShadowCache.unbounded[level] = qtrue;
	Com_Memcpy(s_sunShadowCache.unboundedMvp[level], tr.refdef.sunShadowMvp[level],
		sizeof(s_sunShadowCache.unboundedMvp[level]));
}

struct sunShadowDiskPage_t
{
	uint64_t layoutKey;
	int pageX, pageY;
	std::vector<float> depth;
};

uint32_t R_SunShadowDiskChecksum(const float *depth, size_t count)
{
	const byte *bytes = (const byte *)depth;
	uint32_t hash = 2166136261u;
	for (size_t i = 0; i < count * sizeof(float); ++i)
	{
		hash ^= bytes[i];
		hash *= 16777619u;
	}
	return hash;
}

static std::vector<std::unique_ptr<sunShadowDiskPage_t>> s_sunShadowDiskPages;
static std::vector<std::unique_ptr<sunShadowTileLoad_t[]>> s_sunShadowDiskLoadLists;
static std::unordered_set<uint64_t> s_sunShadowDiskScheduled;
static world_t *s_sunShadowDiskHashWorld;
static int s_sunShadowDiskHashGeneration;
static uint64_t s_sunShadowDiskWorldHash;

static uint64_t R_SunShadowHashBytes(uint64_t hash, const void *data, size_t size)
{
	const byte *bytes = (const byte *)data;
	for (size_t i = 0; i < size; ++i)
	{
		hash ^= bytes[i];
		hash *= UINT64_C(1099511628211);
	}
	return hash;
}

static uint64_t R_SunShadowHashString(uint64_t hash, const char *text)
{
	return R_SunShadowHashBytes(hash, text, strlen(text) + 1);
}

static uint64_t R_SunShadowCasterSettingsKey(void)
{
	const int settings[] = { r_drawworld->integer, r_nocurves->integer,
		r_facePlaneCull->integer, r_nocull->integer };
	uint64_t hash = R_SunShadowHashBytes(UINT64_C(14695981039346656037), settings, sizeof(settings));
	return R_SunShadowHashBytes(hash, &r_lodCurveError->value, sizeof(r_lodCurveError->value));
}

static int R_SunShadowFloorDiv(int value, int divisor)
{
	int quotient = value / divisor;
	if (value % divisor < 0)
		--quotient;
	return quotient;
}

void R_SunShadowDiskTilePath(char *path, size_t pathSize, uint64_t layoutKey,
	int pageX, int pageY)
{
	const char *mapName = tr.world ? tr.world->baseName : "unknown";
	Com_sprintf(path, (int)pathSize, "shadowcache/%s/%016llx_%d_%d.ssd",
		mapName, (unsigned long long)layoutKey, pageX, pageY);
}

static uint64_t R_SunShadowWorldDiskHash(void)
{
	if (s_sunShadowDiskHashWorld == tr.world &&
		s_sunShadowDiskHashGeneration == tr.sunShadowCasterGeneration)
	{
		return s_sunShadowDiskWorldHash;
	}

	uint64_t hash = UINT64_C(14695981039346656037);
	hash = R_SunShadowHashString(hash, tr.world->name);
	hash = R_SunShadowHashBytes(hash, &tr.world->dataSize, sizeof(tr.world->dataSize));
	for (int i = 0; i < tr.world->numWorldSurfaces; ++i)
	{
		msurface_t *surface = &tr.world->surfaces[i];
		shader_t *shader = surface->shader->remappedShader ?
			surface->shader->remappedShader : surface->shader;
		if (!R_IsStaticSunShadowCaster(
			surface->data, REFENTITYNUM_WORLD, shader, {}, surface->waterKey))
		{
			continue;
		}

		const surfaceType_t type = *surface->data;
		hash = R_SunShadowHashBytes(hash, &type, sizeof(type));
		hash = R_SunShadowHashString(hash, shader->name);
		hash = R_SunShadowHashBytes(hash, &shader->cullType, sizeof(shader->cullType));
		const srfBspSurface_t *bsp = (const srfBspSurface_t *)surface->data;
		hash = R_SunShadowHashBytes(hash, &bsp->numVerts, sizeof(bsp->numVerts));
		hash = R_SunShadowHashBytes(hash, &bsp->numIndexes, sizeof(bsp->numIndexes));
		if (bsp->verts)
			for (int v = 0; v < bsp->numVerts; ++v)
				hash = R_SunShadowHashBytes(hash, bsp->verts[v].xyz, sizeof(bsp->verts[v].xyz));
		if (bsp->indexes)
			hash = R_SunShadowHashBytes(hash, bsp->indexes,
				(size_t)bsp->numIndexes * sizeof(*bsp->indexes));
	}

	s_sunShadowDiskHashWorld = tr.world;
	s_sunShadowDiskHashGeneration = tr.sunShadowCasterGeneration;
	s_sunShadowDiskWorldHash = hash;
	return hash;
}

uint64_t R_StaticShadowDiskKey(void)
{
	if (!tr.world)
		return 0;
	const uint64_t settings = R_SunShadowCasterSettingsKey();
	return R_SunShadowHashBytes(R_SunShadowWorldDiskHash(), &settings, sizeof(settings));
}

static uint64_t R_SunShadowDiskLayoutKey(
	int level, const vec3_t lightViewAxis[3], const vec3_t lightviewBounds[2],
	float texelX, float texelY, int width, int height)
{
	uint64_t hash = R_SunShadowWorldDiskHash();
	const uint32_t version = SUN_SHADOW_DISK_VERSION;
	const uint64_t settings = R_SunShadowCasterSettingsKey();
	hash = R_SunShadowHashBytes(hash, &settings, sizeof(settings));
	hash = R_SunShadowHashBytes(hash, &version, sizeof(version));
	hash = R_SunShadowHashBytes(hash, &level, sizeof(level));
	hash = R_SunShadowHashBytes(hash, lightViewAxis, sizeof(vec3_t) * 3);
	hash = R_SunShadowHashBytes(hash, lightviewBounds, sizeof(vec3_t) * 2);
	hash = R_SunShadowHashBytes(hash, &texelX, sizeof(texelX));
	hash = R_SunShadowHashBytes(hash, &texelY, sizeof(texelY));
	hash = R_SunShadowHashBytes(hash, &width, sizeof(width));
	hash = R_SunShadowHashBytes(hash, &height, sizeof(height));
	return hash;
}

static uint64_t R_SunShadowDiskPageToken(uint64_t layoutKey, int pageX, int pageY)
{
	uint64_t hash = R_SunShadowHashBytes(
		UINT64_C(14695981039346656037), &layoutKey, sizeof(layoutKey));
	hash = R_SunShadowHashBytes(hash, &pageX, sizeof(pageX));
	return R_SunShadowHashBytes(hash, &pageY, sizeof(pageY));
}

static sunShadowDiskPage_t *R_LoadSunShadowDiskPage(
	uint64_t layoutKey, int pageX, int pageY)
{
	for (const auto& page : s_sunShadowDiskPages)
		if (page->layoutKey == layoutKey && page->pageX == pageX && page->pageY == pageY)
			return page.get();

	char path[MAX_OSPATH];
	R_SunShadowDiskTilePath(path, sizeof(path), layoutKey, pageX, pageY);
	void *file = NULL;
	const int length = ri.FS_ReadFile(path, &file);
	const int depthBytes = SUN_SHADOW_DISK_TILE_SIZE * SUN_SHADOW_DISK_TILE_SIZE * sizeof(float);
	if (!file || length != (int)sizeof(sunShadowDiskHeader_t) + depthBytes)
	{
		if (file)
			ri.FS_FreeFile(file);
		return NULL;
	}

	const sunShadowDiskHeader_t *header = (const sunShadowDiskHeader_t *)file;
	if (header->magic != SUN_SHADOW_DISK_MAGIC ||
		header->version != SUN_SHADOW_DISK_VERSION ||
		header->tileSize != SUN_SHADOW_DISK_TILE_SIZE ||
		header->layoutKey != layoutKey ||
		header->pageX != pageX || header->pageY != pageY)
	{
		ri.FS_FreeFile(file);
		return NULL;
	}

	std::unique_ptr<sunShadowDiskPage_t> page(new sunShadowDiskPage_t);
	page->layoutKey = layoutKey;
	page->pageX = pageX;
	page->pageY = pageY;
	page->depth.resize(SUN_SHADOW_DISK_TILE_SIZE * SUN_SHADOW_DISK_TILE_SIZE);
	Com_Memcpy(page->depth.data(), header + 1, depthBytes);
	const uint32_t checksum = header->checksum;
	ri.FS_FreeFile(file);
	if (R_SunShadowDiskChecksum(page->depth.data(), page->depth.size()) != checksum)
		return NULL;
	for (float depth : page->depth)
	{
		if (!std::isfinite(depth) || depth < 0.0f || depth > 1.0f)
			return NULL;
	}
	s_sunShadowDiskPages.push_back(std::move(page));
	return s_sunShadowDiskPages.back().get();
}

static qboolean R_TryLoadSunShadowDiskWindow(
	viewParms_t *view, uint64_t layoutKey, int originX, int originY,
	int width, int height)
{
	std::vector<sunShadowTileLoad_t> loads;
	const int firstPageX = R_SunShadowFloorDiv(originX, SUN_SHADOW_DISK_TILE_SIZE);
	const int lastPageX = R_SunShadowFloorDiv(originX + width - 1, SUN_SHADOW_DISK_TILE_SIZE);
	const int firstPageY = R_SunShadowFloorDiv(originY, SUN_SHADOW_DISK_TILE_SIZE);
	const int lastPageY = R_SunShadowFloorDiv(originY + height - 1, SUN_SHADOW_DISK_TILE_SIZE);
	for (int pageY = firstPageY; pageY <= lastPageY; ++pageY)
	{
		for (int pageX = firstPageX; pageX <= lastPageX; ++pageX)
		{
			sunShadowDiskPage_t *page = R_LoadSunShadowDiskPage(layoutKey, pageX, pageY);
			if (!page)
				return qfalse;
			const int pageOriginX = pageX * SUN_SHADOW_DISK_TILE_SIZE;
			const int pageOriginY = pageY * SUN_SHADOW_DISK_TILE_SIZE;
			const int globalX = Q_max(originX, pageOriginX);
			const int globalY = Q_max(originY, pageOriginY);
			const int globalEndX = Q_min(originX + width, pageOriginX + SUN_SHADOW_DISK_TILE_SIZE);
			const int globalEndY = Q_min(originY + height, pageOriginY + SUN_SHADOW_DISK_TILE_SIZE);
			sunShadowTileLoad_t load = {};
			load.srcX = globalX - pageOriginX;
			load.srcY = globalY - pageOriginY;
			load.dstX = globalX - originX;
			load.dstY = globalY - originY;
			load.width = globalEndX - globalX;
			load.height = globalEndY - globalY;
			load.depth = page->depth.data();
			loads.push_back(load);
		}
	}

	std::unique_ptr<sunShadowTileLoad_t[]> stored(new sunShadowTileLoad_t[loads.size()]);
	Com_Memcpy(stored.get(), loads.data(), loads.size() * sizeof(loads[0]));
	view->sunShadowTileLoadCount = (int)loads.size();
	view->sunShadowTileLoads = stored.get();
	view->sunShadowDiskLayoutKey = layoutKey;
	view->sunShadowDiskOriginX = originX;
	view->sunShadowDiskOriginY = originY;
	s_sunShadowDiskLoadLists.push_back(std::move(stored));
	tr.sunShadowCacheDiskHits++;
	tr.sunShadowCacheDiskLoads += (int)loads.size();
	ri.Printf(PRINT_ALL, "Sun shadow disk: loaded %u pages for window %d %d\n",
		(unsigned)loads.size(), originX, originY);
	return qtrue;
}

void R_NewSunShadowCasterGeneration(void)
{
	// tr is cleared on renderer restart, whereas these translation-unit
	// statics may survive.  A monotonically increasing identity prevents an
	// accidentally reused world/FBO address from looking like a cache hit.
	static int nextGeneration = 1;
	tr.sunShadowCasterGeneration = nextGeneration++;
}

void R_InvalidateSunShadowCache(void)
{
	Com_Memset(&s_sunShadowCache, 0, sizeof(s_sunShadowCache));
	R_NewSunShadowCasterGeneration();
	s_sunShadowDiskPages.clear();
	s_sunShadowDiskLoadLists.clear();
	s_sunShadowDiskScheduled.clear();
	s_sunShadowDiskHashWorld = NULL;
	s_sunShadowDiskHashGeneration = -1;
	s_sunShadowDiskWorldHash = 0;
	R_ResetSunShadowDynamicWorld();
	RB_ResetSunShadowDiskSaves();
}

/*
Keep the light-space depth projection independent of the camera.  XY is still
the per-cascade, texel-snapped window; Z encloses the map with enough room for
ordinary dynamic casters.  Without this rebasing, translating the camera along
the sun direction changes every stored depth value and makes reuse invalid.
*/
static float R_StabilizeSunShadowDepth(
	const vec3_t lightViewAxis[3], float planeX, float planeY,
	vec3_t lightOrigin, vec3_t lightviewBounds[2])
{
	if (!tr.world)
		return 0.0f;

	const vec3_t *mapBounds = tr.world->bmodels[0].bounds;
	float depthMin = 1.0e30f;
	float depthMax = -1.0e30f;
	for (int corner = 0; corner < 8; ++corner)
	{
		vec3_t point;
		point[0] = mapBounds[(corner >> 0) & 1][0];
		point[1] = mapBounds[(corner >> 1) & 1][1];
		point[2] = mapBounds[(corner >> 2) & 1][2];
		const float depth = DotProduct(point, lightViewAxis[0]);
		depthMin = Q_min(depthMin, depth);
		depthMax = Q_max(depthMax, depth);
	}

	const float margin = Q_max(4096.0f, r_shadowCascadeZFar->value);
	const float depthCenter = 0.5f * (depthMin + depthMax);
	const float depthRadius = 0.5f * (depthMax - depthMin) + margin;
	// Reconstruct from the orthonormal basis instead of correcting the old
	// point in place. Camera motion along the light axis then produces bitwise
	// identical matrices rather than a few residual floating-point ulps.
	VectorScale(lightViewAxis[0], depthCenter, lightOrigin);
	VectorMA(lightOrigin, planeX, lightViewAxis[1], lightOrigin);
	VectorMA(lightOrigin, planeY, lightViewAxis[2], lightOrigin);
	lightviewBounds[0][0] = -depthRadius;
	lightviewBounds[1][0] = depthRadius;
	return depthCenter;
}

enum sunShadowCacheAction_t
{
	SUN_CACHE_BYPASS,
	SUN_CACHE_FULL,
	SUN_CACHE_HIT,
	SUN_CACHE_SCROLL,
	SUN_CACHE_DISK
};

static sunShadowCacheAction_t R_ClassifySunShadowCache(
	int level,
	const float mvp[16],
	const vec3_t lightViewAxis[3],
	const vec3_t lightOrigin,
	const vec3_t lightviewBounds[2],
	float texelX,
	float texelY,
	int width,
	int height,
	int *shiftX,
	int *shiftY,
	int *cacheBank,
	int *sourceBank)
{
	if (s_sunShadowCache.world != tr.world ||
		s_sunShadowCache.casterGeneration != tr.sunShadowCasterGeneration ||
		s_sunShadowCache.casterSettings != R_SunShadowCasterSettingsKey())
	{
		Com_Memset(&s_sunShadowCache, 0, sizeof(s_sunShadowCache));
		s_sunShadowCache.world = tr.world;
		s_sunShadowCache.casterGeneration = tr.sunShadowCasterGeneration;
		s_sunShadowCache.casterSettings = R_SunShadowCasterSettingsKey();
	}

	*shiftX = *shiftY = 0;
	*sourceBank = s_sunShadowCache.bank[level];
	*cacheBank = s_sunShadowCache.bank[level];
	if (r_sunShadowCache->integer == 1 && s_sunShadowCache.unbounded[level])
	{
		if (memcmp(s_sunShadowCache.unboundedMvp[level], mvp, sizeof(s_sunShadowCache.unboundedMvp[level])) == 0)
		{
			s_sunShadowCache.valid[level] = qfalse;
			tr.sunShadowCacheBypasses++;
			return SUN_CACHE_BYPASS;
		}
		s_sunShadowCache.unbounded[level] = qfalse;
	}

	if (s_sunShadowCache.valid[level] &&
		memcmp(s_sunShadowCache.mvp[level], mvp, sizeof(s_sunShadowCache.mvp[level])) == 0)
	{
		tr.sunShadowCacheHits++;
		return SUN_CACHE_HIT;
	}
	if (r_sunShadowCache->integer == 1)
	{
		// A changing projection must not pay for a static build + full copy +
		// dynamic pass on every frame. Render the original single pass until
		// this snapped projection survives for four consecutive observations.
		if (!s_sunShadowCache.observed[level] ||
			memcmp(s_sunShadowCache.observedMvp[level], mvp, sizeof(s_sunShadowCache.observedMvp[level])) != 0)
		{
			Com_Memcpy(s_sunShadowCache.observedMvp[level], mvp, sizeof(s_sunShadowCache.observedMvp[level]));
			s_sunShadowCache.observed[level] = qtrue;
			s_sunShadowCache.stableFrames[level] = 0;
		}
		if (++s_sunShadowCache.stableFrames[level] < 4)
		{
			s_sunShadowCache.valid[level] = qfalse;
			tr.sunShadowCacheBypasses++;
			return SUN_CACHE_BYPASS;
		}
	}

	sunShadowCacheAction_t action = SUN_CACHE_FULL;
	if (r_sunShadowCache->integer >= 2 &&
		s_sunShadowCache.valid[level] && tr.sunShadowStaticFbo[1][level] &&
		memcmp(s_sunShadowCache.axis[level], lightViewAxis, sizeof(s_sunShadowCache.axis[level])) == 0 &&
		memcmp(s_sunShadowCache.bounds[level], lightviewBounds, sizeof(s_sunShadowCache.bounds[level])) == 0 &&
		s_sunShadowCache.texelX[level] == texelX &&
		s_sunShadowCache.texelY[level] == texelY)
	{
		const float centerX = DotProduct(lightOrigin, lightViewAxis[1]);
		const float centerY = DotProduct(lightOrigin, lightViewAxis[2]);
		const float deltaX = (centerX - s_sunShadowCache.centerX[level]) / texelX;
		const float deltaY = (centerY - s_sunShadowCache.centerY[level]) / texelY;
		const int deltaTexelsX = (int)roundf(deltaX);
		const int deltaTexelsY = (int)roundf(deltaY);
		if ((deltaTexelsX || deltaTexelsY) &&
			fabsf(deltaX - (float)deltaTexelsX) < 0.01f &&
			fabsf(deltaY - (float)deltaTexelsY) < 0.01f &&
			abs(deltaTexelsX) < width && abs(deltaTexelsY) < height)
		{
			// R_RotateForViewer maps light axis 1 to -OpenGL X, while axis 2
			// remains +OpenGL Y.  Account for that handedness here.
			*shiftX = deltaTexelsX;
			*shiftY = -deltaTexelsY;
			*sourceBank = s_sunShadowCache.bank[level];
			*cacheBank = 1 - s_sunShadowCache.bank[level];
			action = SUN_CACHE_SCROLL;
			tr.sunShadowCacheScrolls++;
			tr.sunShadowCacheUpdatedPixels += (uint64_t)width * height -
				(uint64_t)(width - abs(*shiftX)) * (height - abs(*shiftY));
		}
	}

	Com_Memcpy(s_sunShadowCache.mvp[level], mvp, sizeof(s_sunShadowCache.mvp[level]));
	Com_Memcpy(s_sunShadowCache.axis[level], lightViewAxis, sizeof(s_sunShadowCache.axis[level]));
	Com_Memcpy(s_sunShadowCache.bounds[level], lightviewBounds, sizeof(s_sunShadowCache.bounds[level]));
	s_sunShadowCache.centerX[level] = DotProduct(lightOrigin, lightViewAxis[1]);
	s_sunShadowCache.centerY[level] = DotProduct(lightOrigin, lightViewAxis[2]);
	s_sunShadowCache.texelX[level] = texelX;
	s_sunShadowCache.texelY[level] = texelY;
	s_sunShadowCache.bank[level] = *cacheBank;
	s_sunShadowCache.valid[level] = qtrue;
	if (action == SUN_CACHE_FULL)
	{
		tr.sunShadowCacheMisses++;
		tr.sunShadowCacheUpdatedPixels += (uint64_t)width * height;
	}
	return action;
}

static void R_AppendSunShadowStripView(
	const viewParms_t& fullView,
	const orientationr_t& orientation,
	const vec3_t fullBounds[2],
	int level,
	int cacheBank,
	int sourceBank,
	int shiftX,
	int shiftY,
	int x,
	int y,
	int width,
	int height,
	qboolean scroll)
{
	const int mapWidth = tr.sunShadowFbo[level]->width;
	const int mapHeight = tr.sunShadowFbo[level]->height;
	vec3_t stripBounds[2];
	VectorCopy(fullBounds[0], stripBounds[0]);
	VectorCopy(fullBounds[1], stripBounds[1]);
	const float spanX = fullBounds[1][1] - fullBounds[0][1];
	const float spanY = fullBounds[1][2] - fullBounds[0][2];
	stripBounds[0][1] = fullBounds[1][1] - spanX * (float)(x + width) / (float)mapWidth;
	stripBounds[1][1] = fullBounds[1][1] - spanX * (float)x / (float)mapWidth;
	stripBounds[0][2] = fullBounds[0][2] + spanY * (float)y / (float)mapHeight;
	stripBounds[1][2] = fullBounds[0][2] + spanY * (float)(y + height) / (float)mapHeight;

	viewParmFlags_t flags = (viewParmFlags_t)(
		VPF_DEPTHSHADOW | VPF_DEPTHCLAMP | VPF_ORTHOGRAPHIC | VPF_NOVIEWMODEL |
		VPF_SHADOWCASCADES | VPF_SUN_STATIC_SHADOW | VPF_NOCLEAR);
	if (scroll)
		flags = (viewParmFlags_t)(flags | VPF_SUN_SCROLL_SHADOW);
	R_SetupViewParmsForOrthoRendering(
		width, height, tr.sunShadowStaticFbo[cacheBank][level], flags, orientation, stripBounds);
	// Keep the full cascade's raster transform. Changing projection for a
	// one-pixel strip changes clipping/interpolation precision and creates
	// seams. The narrow frustum still reduces CPU traversal; scissor bounds
	// the GPU writes, with the same vertex transform as a complete rebuild.
	Matrix16Copy(fullView.projectionMatrix, tr.viewParms.projectionMatrix);
	tr.viewParms.world = fullView.world;
	tr.viewParms.viewportWidth = mapWidth;
	tr.viewParms.viewportHeight = mapHeight;
	VectorSet4(tr.viewParms.sunShadowScissor, x, y, width, height);
	tr.viewParms.targetFboLayer = level;
	tr.viewParms.sunShadowCacheBank = cacheBank;
	tr.viewParms.sunShadowCacheSourceBank = sourceBank;
	tr.viewParms.sunShadowScrollX = shiftX;
	tr.viewParms.sunShadowScrollY = shiftY;
	tr.viewParms.currentViewParm = tr.numCachedViewParms;
	tr.viewParms.viewParmType = VPT_SUN_SHADOWS;
	Com_Memcpy(&tr.cachedViewParms[tr.numCachedViewParms], &tr.viewParms, sizeof(viewParms_t));
	tr.numCachedViewParms++;
}

// Build at most one missing page per cascade/scene in the page scratch FBO.
// A guard band keeps viewport clipping away from every persisted page edge;
// storing cropped cascade depth instead can bake clip-dependent edge pixels.
static void R_QueueSunShadowDiskPage(
	const viewParms_t& fullView, const vec3_t fullBounds[2], int level,
	uint64_t layoutKey, int originX, int originY, float texelX, float texelY)
{
	if (!tr.sunShadowPageFbo)
		return;
	const int firstX = R_SunShadowFloorDiv(originX, SUN_SHADOW_DISK_TILE_SIZE);
	const int lastX = R_SunShadowFloorDiv(originX + fullView.viewportWidth - 1, SUN_SHADOW_DISK_TILE_SIZE);
	const int firstY = R_SunShadowFloorDiv(originY, SUN_SHADOW_DISK_TILE_SIZE);
	const int lastY = R_SunShadowFloorDiv(originY + fullView.viewportHeight - 1, SUN_SHADOW_DISK_TILE_SIZE);
	for (int pageY = firstY; pageY <= lastY; ++pageY)
		for (int pageX = firstX; pageX <= lastX; ++pageX)
		{
			const uint64_t token = R_SunShadowDiskPageToken(layoutKey, pageX, pageY);
			if (!s_sunShadowDiskScheduled.insert(token).second)
				continue;
			if (R_LoadSunShadowDiskPage(layoutKey, pageX, pageY))
				continue;
			const viewParms_t savedView = tr.viewParms;
			const float planeX = -(pageX + 0.5f) * SUN_SHADOW_DISK_TILE_SIZE * texelX;
			const float planeY = (pageY + 0.5f) * SUN_SHADOW_DISK_TILE_SIZE * texelY;
			const float depth = fullView.world.modelViewMatrix[14];
			orientationr_t orientation = fullView.ori;
			VectorScale(orientation.axis[0], depth, orientation.origin);
			VectorMA(orientation.origin, planeX, orientation.axis[1], orientation.origin);
			VectorMA(orientation.origin, planeY, orientation.axis[2], orientation.origin);
			vec3_t pageBounds[2];
			VectorCopy(fullBounds[0], pageBounds[0]);
			VectorCopy(fullBounds[1], pageBounds[1]);
			pageBounds[0][1] = -0.5f * SUN_SHADOW_DISK_SCRATCH_SIZE * texelX;
			pageBounds[1][1] = -pageBounds[0][1];
			pageBounds[0][2] = -0.5f * SUN_SHADOW_DISK_SCRATCH_SIZE * texelY;
			pageBounds[1][2] = -pageBounds[0][2];
			R_SetupViewParmsForOrthoRendering(SUN_SHADOW_DISK_SCRATCH_SIZE, SUN_SHADOW_DISK_SCRATCH_SIZE,
				tr.sunShadowPageFbo, VPF_DEPTHSHADOW | VPF_DEPTHCLAMP | VPF_ORTHOGRAPHIC |
				VPF_NOVIEWMODEL | VPF_SHADOWCASCADES | VPF_SUN_STATIC_SHADOW | VPF_SUN_TILE_SAVE_SHADOW,
				orientation, pageBounds);
			tr.viewParms.world.modelViewMatrix[12] = planeX;
			tr.viewParms.world.modelViewMatrix[13] = -planeY;
			tr.viewParms.world.modelViewMatrix[14] = depth;
			tr.viewParms.targetFboLayer = level;
			tr.viewParms.sunShadowDiskLayoutKey = layoutKey;
			tr.viewParms.sunShadowDiskOriginX = pageX * SUN_SHADOW_DISK_TILE_SIZE - SUN_SHADOW_DISK_GUARD_SIZE;
			tr.viewParms.sunShadowDiskOriginY = pageY * SUN_SHADOW_DISK_TILE_SIZE - SUN_SHADOW_DISK_GUARD_SIZE;
			tr.viewParms.currentViewParm = tr.numCachedViewParms;
			tr.viewParms.viewParmType = VPT_SUN_SHADOWS;
			tr.cachedViewParms[tr.numCachedViewParms++] = tr.viewParms;
			tr.sunShadowCacheUpdatedPixels += (uint64_t)SUN_SHADOW_DISK_SCRATCH_SIZE * SUN_SHADOW_DISK_SCRATCH_SIZE;
			tr.viewParms = savedView;
			return;
		}
}

/*
=============================================================================

Point / spot shadow cache

The point-shadow array persists across frames.  A slot is reusable only when
the exact light, world material state and every potential caster affecting the
light are unchanged.  Time-dependent opaque world surfaces and ambiguous
dynamic model animation conservatively make the slot dirty; this trades some
misses for never retaining stale depth.

=============================================================================
*/

struct pointShadowCacheEntry_t
{
	uint64_t key;
	uint64_t generation;
	qboolean valid;
};

static pointShadowCacheEntry_t s_pointShadowCache[MAX_DLIGHT_SHADOWS];
// r_shadowStaticCache: the static world depth kept per slot (light state only)
static pointShadowCacheEntry_t s_pointShadowStatic[POINT_SHADOW_STATIC_MAX_SLOTS];
static int s_shadowStaticBuilds, s_shadowStaticReuses;
static uint64_t s_pointShadowLastKey[POINT_SHADOW_STATIC_MAX_SLOTS];	// light key of the slot's last plan
// r_shadowStaticCache 2: slots rendered both ways this scene
static int s_shadowStaticVerifySlots[POINT_SHADOW_STATIC_MAX_SLOTS];
static int s_shadowStaticVerifyLayers[POINT_SHADOW_STATIC_MAX_SLOTS];
static int s_numShadowStaticVerify;
static uint64_t s_pointShadowCacheGeneration = 1;
static int s_shadowCacheScene = -1;
static uint64_t s_shadowCacheWorldKey;
static int s_shadowCacheHits, s_shadowCacheMisses, s_shadowCacheUncacheable;
static std::vector<const msurface_t *> s_shadowTimeDependentWorldSurfaces;
// world / generations the list above was collected for
static const world_t *s_shadowWorldScanWorld;
static int s_shadowWorldScanGeneration;
static uint64_t s_shadowWorldScanCacheGeneration;

static uint64_t R_ShadowHashBytes(uint64_t hash, const void *data, size_t size)
{
	const byte *bytes = (const byte *)data;
	for (size_t i = 0; i < size; ++i)
	{
		hash ^= bytes[i];
		hash *= UINT64_C(1099511628211);
	}
	return hash;
}

template <typename T>
static uint64_t R_ShadowHashValue(uint64_t hash, const T& value)
{
	return R_ShadowHashBytes(hash, &value, sizeof(value));
}

static shader_t *R_ShadowEffectiveShader(shader_t *shader)
{
	return shader && shader->remappedShader ? shader->remappedShader : shader;
}

static qboolean R_ShadowShaderTimeDependent(shader_t *shader)
{
	shader = R_ShadowEffectiveShader(shader);
	if (!shader || shader->sort != SS_OPAQUE)
		return qfalse;
	if (shader->numDeforms || shader->foliageHint != FOLIAGE_NONE ||
		shader->numSurfaceSpriteStages || shader->voronoiRelief ||
		(shader->surfaceFlags & SURF_FORCESIGHT))
		return qtrue;
	for (int i = 0; i < shader->numUnfoggedPasses; ++i)
	{
		const shaderStage_t *stage = shader->stages[i];
		if (!stage || stage->alphaTestType == ALPHA_TEST_NONE)
			continue;
		const textureBundle_t& bundle = stage->bundle[TB_COLORMAP];
		if (bundle.numImageAnimations > 1 || bundle.isVideoMap || bundle.numTexMods ||
			stage->alphaGen == AGEN_WAVEFORM)
			return qtrue;
	}
	return qfalse;
}

static qboolean R_ShadowLightTouchesSurface(const dlight_t *light, const msurface_t *surface)
{
	const cullinfo_t& cull = surface->cullinfo;
	if (cull.type & CULLINFO_SPHERE)
	{
		const float radius = light->radius + cull.radius;
		return (qboolean)(DistanceSquared(light->origin, cull.localOrigin) <= radius * radius);
	}
	if (cull.type & CULLINFO_BOX)
	{
		float distanceSq = 0.0f;
		for (int axis = 0; axis < 3; ++axis)
		{
			float delta = 0.0f;
			if (light->origin[axis] < cull.bounds[0][axis])
				delta = cull.bounds[0][axis] - light->origin[axis];
			else if (light->origin[axis] > cull.bounds[1][axis])
				delta = light->origin[axis] - cull.bounds[1][axis];
			distanceSq += delta * delta;
		}
		return (qboolean)(distanceSq <= light->radius * light->radius);
	}
	return qtrue;
}

static void R_ShadowCacheBeginScene(const trRefdef_t *refdef)
{
	if (s_shadowCacheScene == tr.sceneCount)
		return;
	s_shadowCacheScene = tr.sceneCount;
	uint64_t hash = UINT64_C(1469598103934665603);
	hash = R_ShadowHashValue(hash, s_pointShadowCacheGeneration);
	hash = R_ShadowHashValue(hash, tr.world);
	// World surface shaders only change through R_RemapShader, which bumps
	// tr.sunShadowCasterGeneration (as does a map load).  Rescan the world for
	// animated depth casters only then, not every scene: the walk over every
	// world surface used to cost O(surfaces) per frame with a shadowed light.
	hash = R_ShadowHashValue(hash, tr.sunShadowCasterGeneration);
	if (s_shadowWorldScanWorld != tr.world ||
		s_shadowWorldScanGeneration != tr.sunShadowCasterGeneration ||
		s_shadowWorldScanCacheGeneration != s_pointShadowCacheGeneration)
	{
		s_shadowWorldScanWorld = tr.world;
		s_shadowWorldScanGeneration = tr.sunShadowCasterGeneration;
		s_shadowWorldScanCacheGeneration = s_pointShadowCacheGeneration;
		s_shadowTimeDependentWorldSurfaces.clear();
		if (tr.world)
		{
			// each shadowed light then only visits this normally short list
			for (int i = 0; i < tr.world->numWorldSurfaces; ++i)
			{
				const msurface_t *surface = &tr.world->surfaces[i];
				if (R_ShadowShaderTimeDependent(surface->shader))
					s_shadowTimeDependentWorldSurfaces.push_back(surface);
			}
		}
	}
	hash = R_ShadowHashBytes(hash, r_shadowOffsetFactor->string,
		strlen(r_shadowOffsetFactor->string));
	hash = R_ShadowHashBytes(hash, r_shadowOffsetUnits->string,
		strlen(r_shadowOffsetUnits->string));
	hash = R_ShadowHashValue(hash, r_shadowCasterLod->integer);
	// Both the full-slot and static-world cache must follow the same draw and
	// culling controls as an uncached walk (including debug toggles).
	hash = R_ShadowHashValue(hash, R_SunShadowCasterSettingsKey());
	hash = R_ShadowHashValue(hash, refdef->rdflags & (RDF_NOWORLDMODEL | RDF_ForceSightOn));
	s_shadowCacheWorldKey = hash;
}

static float R_ShadowEntityRadius(const trRefEntity_t *ent, qboolean *known)
{
	*known = qtrue;
	float radius = ent->e.radius;
	if (radius <= 0.0f && ent->e.hModel)
	{
		vec3_t mins, maxs;
		R_ModelBounds(ent->e.hModel, mins, maxs);
		radius = RadiusFromBounds(mins, maxs);
	}
	if (radius <= 0.0f)
	{
		*known = qfalse;
		return 0.0f;
	}
	float scale = 1.0f;
	for (int axis = 0; axis < 3; ++axis)
	{
		scale = Q_max(scale, VectorLength(ent->e.axis[axis]));
		scale = Q_max(scale, fabsf(ent->e.modelScale[axis]));
	}
	return radius * scale;
}

static qboolean R_ShadowEntityTouchesLight(const trRefEntity_t *ent, const dlight_t *light)
{
	qboolean known;
	const float radius = R_ShadowEntityRadius(ent, &known);
	if (!known)
		return qtrue;
	const float total = light->radius + radius;
	return (qboolean)(DistanceSquared(ent->e.origin, light->origin) <= total * total);
}

static qboolean R_ShadowWorldCacheable(const dlight_t *light)
{
	if (!tr.world)
		return qfalse;
	for (const msurface_t *surface : s_shadowTimeDependentWorldSurfaces)
	{
		if (R_ShadowLightTouchesSurface(light, surface))
			return qfalse;
	}
	return qtrue;
}

static uint64_t R_ShadowDynamicCasterKey(const trRefdef_t *refdef, const dlight_t *light,
	qboolean *cacheable)
{
	uint64_t hash = s_shadowCacheWorldKey;
	const cvar_t *modelSettings[] = { r_lodscale, r_lodbias, r_autolodscalevalue,
		r_noServerGhoul2, r_phongTessellation, r_phongTessMaxCharacters,
		r_phongTessDistance, r_phongTessGameplay, r_phongTessLevel,
		r_phongTessStrength, r_phongTessMaxDisplacement };
	for (const cvar_t *setting : modelSettings)
		hash = R_ShadowHashBytes(hash, setting->string, strlen(setting->string) + 1);
	// Frozen animation time does not freeze camera-selected caster LOD or
	// character tessellation. Camera motion must not reuse their old depth.
	if (r_shadowCasterLod->integer || r_phongTessellation->integer)
	{
		hash = R_ShadowHashBytes(hash, refdef->vieworg, sizeof(refdef->vieworg));
		hash = R_ShadowHashBytes(hash, refdef->viewaxis, sizeof(refdef->viewaxis));
		hash = R_ShadowHashValue(hash, refdef->fov_x);
		hash = R_ShadowHashValue(hash, refdef->fov_y);
	}
	*cacheable = (refdef->rdflags & RDF_NOWORLDMODEL) ? qtrue : R_ShadowWorldCacheable(light);
	if (!*cacheable)
		return hash;
	hash = R_ShadowHashValue(hash, r_drawentities->integer);
	// r_drawentities 0: R_AddEntitySurfaces adds no entity to any view
	const int numEntities = r_drawentities->integer ? refdef->num_entities : 0;
	for (int i = 0; i < numEntities; ++i)
	{
		const trRefEntity_t *ent = &refdef->entities[i];
		if (ent->characterRenderCulled || (ent->e.renderfx & RF_FIRST_PERSON) || R_IsPostRenderEntity(ent) ||
			ent->e.reType == RT_PORTALSURFACE)
			continue;
		if (ent->e.reType != RT_MODEL)
		{
			// Generated entities are normally additive/translucent and therefore
			// rejected by R_AddDrawSurf in a depth-shadow view.  An opaque one can
			// generate view- or time-dependent geometry for which there is no
			// general bound here, so do not cache this scene conservatively.
			shader_t *shader = R_ShadowEffectiveShader(R_GetShaderByHandle(ent->e.customShader));
			if (!shader || shader->sort == SS_OPAQUE)
			{
				*cacheable = qfalse;
				return hash;
			}
			continue;
		}
		if (!R_ShadowEntityTouchesLight(ent, light))
			continue;
		hash = R_ShadowHashValue(hash, i);
		hash = R_ShadowHashBytes(hash, &ent->e, sizeof(ent->e));
		model_t *model = R_GetModelByHandle(ent->e.hModel);
		// Skeletal/vertex models and their material animations can change depth
		// without changing the refEntity bytes.  Keep the cache exact by making
		// such a local caster dirty as scene time advances.  Static brush movers
		// still get stable hits until their transform changes.
		if (!model || model->type != MOD_BRUSH || ent->e.ghoul2)
			hash = R_ShadowHashValue(hash, refdef->time);
		else
		{
			bmodel_t *bmodel = model->data.bmodel;
			world_t *world = R_GetWorld(bmodel->worldIndex);
			for (int s = 0; s < bmodel->numSurfaces; ++s)
				if (R_ShadowShaderTimeDependent(world->surfaces[bmodel->firstSurface + s].shader))
				{
					hash = R_ShadowHashValue(hash, refdef->time);
					break;
				}
		}
	}
	for (int i = 0; i < refdef->numPolys; ++i)
	{
		const srfPoly_t *poly = &refdef->polys[i];
		// R_AddDrawSurf drops non-opaque surfaces from depth shadow views, so
		// marks and particles (blended, often fading every frame) cast nothing
		// here and must not make the slot dirty
		shader_t *polyShader = R_GetShaderByHandle(poly->hShader);
		const shader_t *drawShader = R_ShadowEffectiveShader(polyShader);
		if (drawShader && drawShader->sort != SS_OPAQUE)
			continue;
		vec3_t mins, maxs;
		ClearBounds(mins, maxs);
		for (int v = 0; v < poly->numVerts; ++v)
			AddPointToBounds(poly->verts[v].xyz, mins, maxs);
		float distanceSq = 0.0f;
		for (int axis = 0; axis < 3; ++axis)
		{
			const float delta = light->origin[axis] < mins[axis] ? mins[axis] - light->origin[axis] :
				(light->origin[axis] > maxs[axis] ? light->origin[axis] - maxs[axis] : 0.0f);
			distanceSq += delta * delta;
		}
		if (distanceSq > light->radius * light->radius)
			continue;
		hash = R_ShadowHashValue(hash, poly->hShader);
		hash = R_ShadowHashValue(hash, poly->numVerts);
		hash = R_ShadowHashBytes(hash, poly->verts, (size_t)poly->numVerts * sizeof(polyVert_t));
		if (R_ShadowShaderTimeDependent(polyShader))
			hash = R_ShadowHashValue(hash, refdef->time);
	}
	return hash;
}

enum pointShadowPlan_t
{
	POINT_SHADOW_HIT,			// the slot still holds this light's depth
	POINT_SHADOW_FULL,			// one pass, every caster
	POINT_SHADOW_STATIC_BUILD,	// static world pass, save it, then the other casters
	POINT_SHADOW_STATIC_REUSE	// restore the saved static world, then the other casters
};

// r_shadowStaticCache: the static store exists (created here on first use) and
// covers the slot. Copies need ARB_copy_image (core in GL 4.3).
static qboolean R_PointShadowStaticAvailable(int slot)
{
	if (!r_shadowStaticCache->integer || !qglCopyImageSubData || !tr.pointShadowArrayImage ||
		slot < 0 || slot >= POINT_SHADOW_STATIC_MAX_SLOTS)
		return qfalse;
	if (!tr.pointShadowStaticArrayImage)
	{
		// sized by the shadow budget, not by every possible slot: 6 layers of
		// DSHADOW_MAP_SIZE^2 16 bit depth (3 MiB at 512) per slot
		const int budget = R_ForwardPlusActive() ? r_forwardPlusMaxShadowLights->integer : 4;
		tr.pointShadowStaticSlots = Com_Clampi(1, POINT_SHADOW_STATIC_MAX_SLOTS, budget);
		tr.pointShadowStaticArrayImage = R_Create2DImageArray("*pointshadowStaticImage", NULL,
			DSHADOW_MAP_SIZE, DSHADOW_MAP_SIZE, tr.pointShadowStaticSlots * 6, IMGTYPE_COLORALPHA,
			IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE, GL_DEPTH_COMPONENT16);
		Com_Memset(s_pointShadowStatic, 0, sizeof(s_pointShadowStatic));
	}
	return (qboolean)(tr.pointShadowStaticArrayImage && slot < tr.pointShadowStaticSlots);
}

static pointShadowPlan_t R_PointShadowPlan(int slot, const trRefdef_t *refdef, const dlight_t *light)
{
	if (slot < 0 || slot >= MAX_DLIGHT_SHADOWS)
		return POINT_SHADOW_FULL;
	// r_shadowVerify compares the slot's own passes, keep them whole
	const qboolean forceRedraw = (qboolean)(r_shadowVerify->integer != 0);
	const qboolean useStatic = (qboolean)(!forceRedraw && R_PointShadowStaticAvailable(slot));
	if (!r_shadowCache->integer && !useStatic)
	{
		s_pointShadowCache[slot].valid = qfalse;
		return POINT_SHADOW_FULL;
	}
	R_ShadowCacheBeginScene(refdef);
	// Only projection/depth-affecting light state belongs in the keys.  Color,
	// cookie, physical intensity and receiver-only bias may change while the
	// exact same depth map remains valid.
	uint64_t lightKey = s_shadowCacheWorldKey;
	lightKey = R_ShadowHashBytes(lightKey, light->origin, sizeof(light->origin));
	lightKey = R_ShadowHashValue(lightKey, light->radius);
	lightKey = R_ShadowHashValue(lightKey, light->spot);
	if (light->spot)
	{
		lightKey = R_ShadowHashBytes(lightKey, light->spotDir, sizeof(light->spotDir));
		lightKey = R_ShadowHashValue(lightKey, light->spotCosOuter);
	}

	pointShadowCacheEntry_t& entry = s_pointShadowCache[slot];
	if (r_shadowCache->integer)
	{
		qboolean cacheable;
		const uint64_t key = R_ShadowHashValue(R_ShadowDynamicCasterKey(refdef, light, &cacheable), lightKey);
		if (!cacheable)
		{
			entry.valid = qfalse;
			++s_shadowCacheUncacheable;
		}
		else if (!forceRedraw && entry.valid && entry.generation == s_pointShadowCacheGeneration &&
			entry.key == key)
		{
			++s_shadowCacheHits;
			return POINT_SHADOW_HIT;
		}
		else
		{
			entry.key = key;
			entry.generation = s_pointShadowCacheGeneration;
			entry.valid = qtrue;
			++s_shadowCacheMisses;
		}
	}
	else
		entry.valid = qfalse;

	if (!useStatic)
		return POINT_SHADOW_FULL;
	// The static pass keeps R_IsStaticSunShadowCaster surfaces only (BSP world
	// whose depth cannot change without a reload or a remap, both in the world
	// key); time-dependent world surfaces, movers, models and polys always go to
	// the dynamic pass, so the static copy depends on the light alone.
	pointShadowCacheEntry_t& stat = s_pointShadowStatic[slot];
	if (stat.valid && stat.generation == s_pointShadowCacheGeneration && stat.key == lightKey)
	{
		++s_shadowStaticReuses;
		return POINT_SHADOW_STATIC_REUSE;
	}
	// A moving light (saber, blaster bolt) would rebuild every frame: a static
	// pass, a copy and the dynamic pass cost more than one ordinary pass. Build
	// only once the light has kept its key for a frame.
	const qboolean stationary = (qboolean)(s_pointShadowLastKey[slot] == lightKey);
	s_pointShadowLastKey[slot] = lightKey;
	if (!stationary)
		return POINT_SHADOW_FULL;
	stat.key = lightKey;
	stat.generation = s_pointShadowCacheGeneration;
	stat.valid = qtrue;
	++s_shadowStaticBuilds;
	return POINT_SHADOW_STATIC_BUILD;
}

// Appends the views of one point/spot shadow slot (6 cube faces, or the one
// projected spot view) for its plan. The first view of each pass carries the
// slot operation that tr_scene queues before it: faces without casters get no
// draw command, so only the slot command clears / restores them.
static void R_AppendPointShadowViews(const viewParms_t *views, int count, int slot, pointShadowPlan_t plan)
{
	// r_shadowStaticCache 2: after the cached passes, read the slot back and
	// render it again in one ordinary pass (which is what the slot keeps)
	const qboolean verify = (qboolean)((r_shadowCache->integer == 2 ||
		(r_shadowStaticCache->integer == 2 &&
		 (plan == POINT_SHADOW_STATIC_BUILD || plan == POINT_SHADOW_STATIC_REUSE))) &&
		s_numShadowStaticVerify < POINT_SHADOW_STATIC_MAX_SLOTS);
	// A full-cache hit needs no ordinary draw, only snapshot + reference while
	// verifying. A miss is drawn normally before the same exact-depth check.
	const int ordinaryPasses = plan == POINT_SHADOW_HIT ? 0 :
		(plan == POINT_SHADOW_STATIC_BUILD ? 2 : 1);
	const int passes = ordinaryPasses + (verify ? 1 : 0);
	for (int pass = 0; pass < passes; ++pass)
	{
		int extraFlags = 0;
		int op = POINT_SHADOW_SLOT_CLEAR;
		if (verify && pass == passes - 1)
			op = POINT_SHADOW_SLOT_SNAPSHOT;
		else if (plan == POINT_SHADOW_STATIC_BUILD && pass == 0)
			extraFlags = VPF_POINT_STATIC_SHADOW;
		else if (plan == POINT_SHADOW_STATIC_BUILD || plan == POINT_SHADOW_STATIC_REUSE)
		{
			extraFlags = VPF_POINT_DYNAMIC_SHADOW | VPF_NOCLEAR;
			op = plan == POINT_SHADOW_STATIC_BUILD ? POINT_SHADOW_SLOT_SAVE : POINT_SHADOW_SLOT_RESTORE;
		}
		for (int f = 0; f < count; ++f)
		{
			if (tr.numCachedViewParms >= MAX_CACHED_VIEW_PARMS)
				return;
			viewParms_t *view = &tr.cachedViewParms[tr.numCachedViewParms];
			*view = views[f];
			view->flags |= extraFlags;
			view->currentViewParm = tr.numCachedViewParms;
			view->pointShadowSlot = slot;
			view->pointShadowSlotLayers = count;
			view->pointShadowSlotOp = f == 0 ? op : POINT_SHADOW_SLOT_NONE;
			tr.numCachedViewParms++;
		}
	}
	if (verify)
	{
		s_shadowStaticVerifySlots[s_numShadowStaticVerify] = slot;
		s_shadowStaticVerifyLayers[s_numShadowStaticVerify] = count;
		++s_numShadowStaticVerify;
	}
}

// r_shadowStaticCache 2: after every view of the scene, compare each slot's
// full render with the snapshot of its cached passes, then back to 1
void R_QueuePointShadowStaticVerify(void)
{
	if (r_shadowStaticCache->integer != 2 && r_shadowCache->integer != 2)
		return;
	for (int i = 0; i < s_numShadowStaticVerify; ++i)
	{
		viewParms_t view = {};
		view.pointShadowSlotOp = POINT_SHADOW_SLOT_COMPARE;
		view.pointShadowSlot = s_shadowStaticVerifySlots[i];
		view.pointShadowSlotLayers = s_shadowStaticVerifyLayers[i];
		R_QueuePointShadowSlotCmd(&view);
	}
	if (!s_numShadowStaticVerify)
		ri.Printf(PRINT_ALL, "shadow cache verify: no eligible shadow slot this frame\n");
	s_numShadowStaticVerify = 0;
	if (r_shadowStaticCache->integer == 2)
		ri.Cvar_Set("r_shadowStaticCache", "1");
	if (r_shadowCache->integer == 2)
		ri.Cvar_Set("r_shadowCache", "1");
}

void R_ShadowCacheInvalidate(void)
{
	++s_pointShadowCacheGeneration;
	if (!s_pointShadowCacheGeneration)
		s_pointShadowCacheGeneration = 1;
	Com_Memset(s_pointShadowCache, 0, sizeof(s_pointShadowCache));
	Com_Memset(s_pointShadowStatic, 0, sizeof(s_pointShadowStatic));
	s_shadowCacheScene = -1;
	s_shadowTimeDependentWorldSurfaces.clear();
}

void R_ShadowCacheGetStats(int *hits, int *misses, int *uncacheable, int *staticBuilds,
	int *staticReuses, qboolean reset)
{
	if (hits) *hits = s_shadowCacheHits;
	if (misses) *misses = s_shadowCacheMisses;
	if (uncacheable) *uncacheable = s_shadowCacheUncacheable;
	if (staticBuilds) *staticBuilds = s_shadowStaticBuilds;
	if (staticReuses) *staticReuses = s_shadowStaticReuses;
	if (reset)
		s_shadowCacheHits = s_shadowCacheMisses = s_shadowCacheUncacheable =
			s_shadowStaticBuilds = s_shadowStaticReuses = 0;
}

// r_sunShadowModelLayer 2: the Ghoul2 casters nearest the camera, as the
// conservative model spheres the sun cache restore uses. lightall filters the
// blockers inside a sphere's light-space depth range with their own penumbra.
static void R_GatherSunShadowCharacters(trRefdef_t *refdef)
{
	refdef->numSunShadowCharacters = 0;
	if (!r_sunShadowMode->integer || r_sunShadowModelLayer->integer != 2 || !r_drawentities->integer ||
		R_CompareOff(RC_SUNSHADOWSPLIT) || R_SunShadowSplitActive())
		return;
	const int first = (tr.world && tr.world->skyboxportal) ? tr.skyPortalEntities : 0;
	float distanceSq[MAX_SUN_SHADOW_CHARACTERS];
	for (int i = first; i < refdef->num_entities; ++i)
	{
		const refEntity_t& ent = refdef->entities[i].e;
		if (refdef->entities[i].characterRenderCulled || ent.reType != RT_MODEL || !ent.ghoul2 || (ent.renderfx & RF_FIRST_PERSON) ||
			!G2API_HaveWeGhoul2Models(*((CGhoul2Info_v *)ent.ghoul2)))
			continue;
		float scale = Q_max(fabsf(ent.modelScale[0]),
			Q_max(fabsf(ent.modelScale[1]), fabsf(ent.modelScale[2])));
		if (scale == 0.0f) scale = 1.0f;
		const float radius = ent.radius * scale * 1.2f;
		if (!(radius > 0.0f))
			continue;
		const float d = DistanceSquared(ent.origin, refdef->vieworg);
		int slot = refdef->numSunShadowCharacters;
		if (slot == MAX_SUN_SHADOW_CHARACTERS)
		{
			// replace the farthest one if this is nearer
			slot = 0;
			for (int j = 1; j < MAX_SUN_SHADOW_CHARACTERS; ++j)
				if (distanceSq[j] > distanceSq[slot])
					slot = j;
			if (d >= distanceSq[slot])
				continue;
		}
		else
			refdef->numSunShadowCharacters++;
		VectorCopy(ent.origin, refdef->sunShadowCharacters[slot]);
		refdef->sunShadowCharacters[slot][3] = radius;
		distanceSq[slot] = d;
	}
}

// r_shadowPointCull: a point light whose sphere no colour view of the scene can
// see lights no pixel, its cube is not needed. The margin covers the subpixel jitter.
static bool R_PointShadowLightSeen(const dlight_t *light, const viewParms_t *const *views, int numViews)
{
	const float reach = light->radius * 1.02f + 8.0f;
	for (int v = 0; v < numViews; ++v)
	{
		bool inside = views[v] != nullptr;
		for (int p = 0; inside && p < 4; ++p)
		{
			const cplane_t& plane = views[v]->frustum[p];
			inside = DotProduct(light->origin, plane.normal) - plane.dist > -reach;
		}
		// The sky room is far from the lights of the map, but its camera looks their way.
		for (int axis = 0; inside && views[v]->viewParmType == VPT_SKYPORTAL && axis < 3; ++axis)
			inside = light->origin[axis] + reach > views[v]->visBounds[0][axis] &&
				light->origin[axis] - reach < views[v]->visBounds[1][axis];
		if (inside)
			return true;
	}
	return false;
}

void R_GatherFrameViews(trRefdef_t *refdef, const refdef_t *fd, int warmupFlags)
{
	refdef->numSunShadowCharacters = 0;
	refdef->sunShadowHardMask = 0;
	if (warmupFlags)
	{
		// Temporary draw views never advertise prepared shadow-cache layers.
		R_SetupViewParms(refdef);
		tr.viewParms.viewParmType = VPT_MAIN;
		tr.viewParms.stereoFrame = STEREO_CENTER;
		tr.viewParms.flags = warmupFlags | VPF_NOVIEWMODEL;
		tr.cachedViewParms[0] = tr.viewParms;
		tr.numCachedViewParms = 1;
		return;
	}
	// Disk page pointers are only needed until this scene's cached views have
	// executed. The previous scene has been submitted before another gather,
	// so dropping them here bounds CPU memory to the pages of one scene.
	if (r_sunShadowCache->integer >= 3)
	{
		s_sunShadowDiskPages.clear();
		s_sunShadowDiskLoadLists.clear();
	}
	int mainFlags = 0;
	const viewParms_t *skyView = nullptr;
	// skyportal view
	if (tr.world &&
		tr.world->skyboxportal &&
		!(refdef->rdflags & RDF_NOWORLDMODEL))
	{
		tr.viewCount++;
		tr.viewParms = tr.skyPortalParms;
		R_RotateForViewer(&tr.viewParms.world, &tr.viewParms);
		R_SetupProjection(&tr.viewParms, tr.viewParms.zNear, tr.viewParms.zFar, qtrue);

		VectorCopy(tr.skyPortalParms.pvsOrigin, tr.viewParms.pvsOrigin);
		R_MarkLeaves();

		// clear out the visible min/max
		ClearBounds(tr.viewParms.visBounds[0], tr.viewParms.visBounds[1]);
		int planeBits = (tr.viewParms.flags & VPF_FARPLANEFRUSTUM) ? 31 : 15;
		// set vis bounds
		R_RecursiveWorldNode(tr.world->nodes, planeBits, 0, 0);
		R_SetFarClip(&tr.viewParms, refdef);
		R_SetupProjectionZ(&tr.viewParms);

		tr.viewParms.currentViewParm = tr.numCachedViewParms;
		tr.viewParms.viewParmType = VPT_SKYPORTAL;
		Com_Memcpy(&tr.cachedViewParms[tr.numCachedViewParms], &tr.viewParms, sizeof(viewParms_t));
		skyView = &tr.cachedViewParms[tr.numCachedViewParms];
		tr.numCachedViewParms++;
	}

	// Resolve the actual colour cameras before allocating LTC lights and shadow
	// slots. Queue the portal and main passes after the shadow passes as usual.
	R_SetupViewParms(refdef);
	tr.viewParms.viewParmType = VPT_MAIN;
	const viewParms_t mainView = tr.viewParms;
	viewParms_t portalView;
	const bool hasPortal = R_AddPortalView(refdef);
	if (hasPortal)
	{
		portalView = tr.cachedViewParms[--tr.numCachedViewParms];
		tr.viewParms = mainView;
		R_MarkLeaves();
	}

	const viewParms_t *colorViews[] = { &mainView, skyView, hasPortal ? &portalView : nullptr };
	const cvar_t *pointCull = R_CvarFind("r_shadowPointCull");
	const bool cullPointShadows = pointCull && pointCull->integer;

	refdef->localFogOwner = false;
	if (!(refdef->rdflags & RDF_NOWORLDMODEL) && r_dynamiclight->integer && r_vertexLight->integer != 1)
	{
		const viewParms_t *views[] = {
			hasPortal && r_portalOnly->integer ? nullptr : &mainView,
			skyView,
			hasPortal ? &portalView : nullptr,
		};
		R_AddAreaLightsToScene(refdef->localFogOwner, fd, views, ARRAY_LEN(views));
		extern int r_numdlights, r_firstSceneDlight, r_numpolys, r_firstScenePoly;
		refdef->num_dlights = r_numdlights - r_firstSceneDlight;
		refdef->numPolys = r_numpolys - r_firstScenePoly;
	}
	R_EmitterPrepareScene(refdef);

	if (!(refdef->rdflags & RDF_NOWORLDMODEL))
	{
		// Forward+: light importance order and shadow slot budget of this scene
		R_ForwardPlusPrepareScene(refdef);
		R_LtcShadowGatherViews(refdef);
		R_EmitterShadowGatherViews(refdef);

		// dlight shadowmaps. Legacy: cube i for light i. Forward+: cube s for
		// the light owning shadow slot s (r_forwardPlusMaxShadowLights)
		const bool objectPair = R_ObjectSpotPairActive();
		const bool reuseObjectSlot = objectPair || r_lightSceneDirectLayers->integer != 0;
		for (int i = 0; i < 2; ++i) {
			refdef->objectSpotSlot[i] = -1;
			refdef->objectSpotIndex[i] = R_ObjectSpotIndex(*refdef, i);
		}
		const int numShadowCubes = R_ForwardPlusActive() ?
			R_ForwardPlusNumShadowSlots() : refdef->num_dlights;
		for (int i = 0; i < refdef->num_dlights; i++)
			refdef->dlights[i].spotShadowSlot = -1;
		// Borrow only the unused tail. Keep the normal light's noShadow and
		// spotShadowSlot untouched for specular, smoke, fog and world surfaces.
		int extra = 0, borrowed[2];
		const int budget = Q_min(MAX_DLIGHT_SHADOWS, r_forwardPlusMaxShadowLights->integer);
		for (int j = 0; j < (objectPair ? 2 : 1); ++j) {
			const int index = refdef->objectSpotIndex[j];
			if (index < 0) continue;
			bool scheduled = false;
			if (reuseObjectSlot && R_DlightCastsShadow(&refdef->dlights[index])) {
				for (int i = 0; i < numShadowCubes; ++i)
					if (R_ForwardPlusShadowSlotLight(i) == index) {
						scheduled = true;
						break;
					}
			}
			if (!scheduled && numShadowCubes+extra < budget)
				borrowed[extra++] = j;
		}
		if ((numShadowCubes || extra) && r_dlightMode->integer >= 2)
		{
			for (int i = 0; i < numShadowCubes + extra; i++)
			{
				viewParms_t		shadowParms;
				int j;
				const bool objectOnly = i >= numShadowCubes;
				const int object = objectOnly ? borrowed[i-numShadowCubes] : -1;
				const int lightNum = objectOnly ? refdef->objectSpotIndex[object] : R_ForwardPlusActive() ?
					R_ForwardPlusShadowSlotLight(i) : i;
				if (lightNum < 0 || lightNum >= refdef->num_dlights)
					continue;	// Forward+: unused slot below the last one
				dlight_t *shadowLight = &refdef->dlights[lightNum];
				// spot lights (tr_spotlight.cpp): SPOTLIGHT_NOSHADOW / r_spotLightShadows 0
				if (objectOnly ? !tr.shadowCubeFbo[i * 6] : !R_DlightCastsShadow(shadowLight))
					continue;
				// The slot stays assigned: the light is drawn on the frame it comes into view.
				if (cullPointShadows && !objectOnly && !shadowLight->spot &&
					shadowLight->areaType == DLIGHT_POINT &&
					!R_PointShadowLightSeen(shadowLight, colorViews, ARRAY_LEN(colorViews)))
					continue;

				Com_Memset(&shadowParms, 0, sizeof(shadowParms));

				shadowParms.viewportX = 0;
				shadowParms.viewportY = 0;
				shadowParms.viewportWidth = DSHADOW_MAP_SIZE;
				shadowParms.viewportHeight = DSHADOW_MAP_SIZE;
				shadowParms.isPortal = qfalse;
				shadowParms.isMirror = qfalse;

				shadowParms.fovX = 90;
				shadowParms.fovY = 90;

				shadowParms.flags = VPF_DEPTHSHADOW | VPF_NOVIEWMODEL | VPF_POINTSHADOW;
				shadowParms.zFar = refdef->dlights[lightNum].radius;
				shadowParms.zNear = 1.0f;

				VectorCopy(refdef->dlights[lightNum].origin, shadowParms.ori.origin);

				if (R_SpotProjectedShadow(shadowLight))
				{
					// a spot light: one perspective view along the cone into
					// layer 0 of its cube slot, sampled through spotShadowVP
					shadowParms.fovX = shadowParms.fovY = R_SpotShadowFov(shadowLight);
					R_SpotShadowAxis(shadowLight, shadowParms.ori.axis);

					shadowParms.targetFbo = tr.shadowCubeFbo[i * 6];
					shadowParms.targetFboLayer = 0;

					shadowParms.currentViewParm = tr.numCachedViewParms;
					shadowParms.viewParmType = VPT_POINT_SHADOWS;

					R_RotateForViewer(&shadowParms.world, &shadowParms);
					R_SetupProjection(&shadowParms, shadowParms.zNear, shadowParms.zFar, qtrue);
					R_SetupProjectionZ(&shadowParms);

					Matrix16Multiply(shadowParms.projectionMatrix, shadowParms.world.modelViewMatrix,
						objectOnly ? refdef->objectSpotVP[object] : shadowLight->spotShadowVP);
					if (objectOnly) refdef->objectSpotSlot[object] = i;
					else {
						shadowLight->spotShadowSlot = i;
						if (reuseObjectSlot)
							for (int j = 0; j < 2; ++j)
								if (refdef->objectSpotIndex[j] == lightNum) {
									refdef->objectSpotSlot[j] = i;
									memcpy(refdef->objectSpotVP[j], shadowLight->spotShadowVP, sizeof(matrix_t));
								}
					}
					const pointShadowPlan_t plan = R_PointShadowPlan(i, refdef, shadowLight);
					if (plan != POINT_SHADOW_HIT || r_shadowCache->integer == 2)
						R_AppendPointShadowViews(&shadowParms, 1, i, plan);
					continue;
				}

				const pointShadowPlan_t plan = R_PointShadowPlan(i, refdef, shadowLight);
				if (plan == POINT_SHADOW_HIT && r_shadowCache->integer != 2)
					continue;
				viewParms_t faceParms[6];

				for (j = 0; j < 6; j++)
				{
					switch (j)
					{
					case 0:
						// -X
						VectorSet(shadowParms.ori.axis[0], -1, 0, 0);
						VectorSet(shadowParms.ori.axis[1], 0, 0, -1);
						VectorSet(shadowParms.ori.axis[2], 0, 1, 0);
						break;
					case 1:
						// +X
						VectorSet(shadowParms.ori.axis[0], 1, 0, 0);
						VectorSet(shadowParms.ori.axis[1], 0, 0, 1);
						VectorSet(shadowParms.ori.axis[2], 0, 1, 0);
						break;
					case 2:
						// -Y
						VectorSet(shadowParms.ori.axis[0], 0, -1, 0);
						VectorSet(shadowParms.ori.axis[1], 1, 0, 0);
						VectorSet(shadowParms.ori.axis[2], 0, 0, -1);
						break;
					case 3:
						// +Y
						VectorSet(shadowParms.ori.axis[0], 0, 1, 0);
						VectorSet(shadowParms.ori.axis[1], 1, 0, 0);
						VectorSet(shadowParms.ori.axis[2], 0, 0, 1);
						break;
					case 4:
						// -Z
						VectorSet(shadowParms.ori.axis[0], 0, 0, -1);
						VectorSet(shadowParms.ori.axis[1], 1, 0, 0);
						VectorSet(shadowParms.ori.axis[2], 0, 1, 0);
						break;
					case 5:
						// +Z
						VectorSet(shadowParms.ori.axis[0], 0, 0, 1);
						VectorSet(shadowParms.ori.axis[1], -1, 0, 0);
						VectorSet(shadowParms.ori.axis[2], 0, 1, 0);
						break;
					}

					shadowParms.targetFbo = tr.shadowCubeFbo[i * 6 + j];
					shadowParms.targetFboLayer = 0;
					shadowParms.flags |= VPF_POINTCUBE;

					shadowParms.viewParmType = VPT_POINT_SHADOWS;

					R_RotateForViewer(&shadowParms.world, &shadowParms);
					R_SetupProjection(&shadowParms, shadowParms.zNear, shadowParms.zFar, qtrue);
					R_SetupProjectionZ(&shadowParms);

					faceParms[j] = shadowParms;
				}
				R_AppendPointShadowViews(faceParms, 6, i, plan);
			}
		}

		// pshadow shadowmaps
		if (r_shadows->integer == 4)
		{
			R_SetupPshadowMaps(refdef);

			for (int i = 0; i < tr.refdef.num_pshadows; i++)
			{
				pshadow_t *shadow = &tr.refdef.pshadows[i];

				tr.viewParms.viewportX = 0;
				tr.viewParms.viewportY = 0;
				tr.viewParms.viewportWidth = PSHADOW_MAP_SIZE;
				tr.viewParms.viewportHeight = PSHADOW_MAP_SIZE;
				tr.viewParms.isPortal = qfalse;
				tr.viewParms.isMirror = qfalse;

				tr.viewParms.fovX = 90;
				tr.viewParms.fovY = 90;

				tr.viewParms.targetFbo = tr.pshadowFbos[i];
				tr.viewParms.targetFboLayer = shadow->entityNums[0];

				tr.viewParms.flags = (viewParmFlags_t)(VPF_DEPTHSHADOW | VPF_NOVIEWMODEL);
				tr.viewParms.viewParmType = VPT_PLAYER_SHADOWS;
				tr.viewParms.zFar = shadow->lightRadius;

				VectorCopy(shadow->lightOrigin, tr.viewParms.ori.origin);

				VectorCopy(shadow->lightViewAxis[0], tr.viewParms.ori.axis[0]);
				VectorCopy(shadow->lightViewAxis[1], tr.viewParms.ori.axis[1]);
				VectorCopy(shadow->lightViewAxis[2], tr.viewParms.ori.axis[2]);

				{
					tr.viewCount++;
					tr.viewParms.frameSceneNum = tr.frameSceneNum;
					tr.viewParms.frameCount = tr.frameCount;

					// set viewParms.world
					R_RotateForViewer(&tr.viewParms.world, &tr.viewParms);

					{
						float xmin, xmax, ymin, ymax, znear, zfar;
						viewParms_t *dest = &tr.viewParms;
						vec3_t pop;

						xmin = ymin = -shadow->viewRadius;
						xmax = ymax = shadow->viewRadius;
						znear = 0;
						zfar = shadow->lightRadius;

						dest->projectionMatrix[0] = 2 / (xmax - xmin);
						dest->projectionMatrix[4] = 0;
						dest->projectionMatrix[8] = (xmax + xmin) / (xmax - xmin);
						dest->projectionMatrix[12] = 0;

						dest->projectionMatrix[1] = 0;
						dest->projectionMatrix[5] = 2 / (ymax - ymin);
						dest->projectionMatrix[9] = (ymax + ymin) / (ymax - ymin);	// normally 0
						dest->projectionMatrix[13] = 0;

						dest->projectionMatrix[2] = 0;
						dest->projectionMatrix[6] = 0;
						dest->projectionMatrix[10] = 2 / (zfar - znear);
						dest->projectionMatrix[14] = 0;

						dest->projectionMatrix[3] = 0;
						dest->projectionMatrix[7] = 0;
						dest->projectionMatrix[11] = 0;
						dest->projectionMatrix[15] = 1;

						VectorScale(dest->ori.axis[1], 1.0f, dest->frustum[0].normal);
						VectorMA(dest->ori.origin, -shadow->viewRadius, dest->frustum[0].normal, pop);
						dest->frustum[0].dist = DotProduct(pop, dest->frustum[0].normal);

						VectorScale(dest->ori.axis[1], -1.0f, dest->frustum[1].normal);
						VectorMA(dest->ori.origin, -shadow->viewRadius, dest->frustum[1].normal, pop);
						dest->frustum[1].dist = DotProduct(pop, dest->frustum[1].normal);

						VectorScale(dest->ori.axis[2], 1.0f, dest->frustum[2].normal);
						VectorMA(dest->ori.origin, -shadow->viewRadius, dest->frustum[2].normal, pop);
						dest->frustum[2].dist = DotProduct(pop, dest->frustum[2].normal);

						VectorScale(dest->ori.axis[2], -1.0f, dest->frustum[3].normal);
						VectorMA(dest->ori.origin, -shadow->viewRadius, dest->frustum[3].normal, pop);
						dest->frustum[3].dist = DotProduct(pop, dest->frustum[3].normal);

						VectorScale(dest->ori.axis[0], -1.0f, dest->frustum[4].normal);
						VectorMA(dest->ori.origin, -shadow->lightRadius, dest->frustum[4].normal, pop);
						dest->frustum[4].dist = DotProduct(pop, dest->frustum[4].normal);

						for (int j = 0; j < 5; j++)
						{
							dest->frustum[j].type = PLANE_NON_AXIAL;
							SetPlaneSignbits(&dest->frustum[j]);
						}

						dest->flags |= VPF_FARPLANEFRUSTUM;
					}

					tr.viewParms.currentViewParm = tr.numCachedViewParms;
					Com_Memcpy(&tr.cachedViewParms[tr.numCachedViewParms], &tr.viewParms, sizeof(viewParms_t));
					tr.numCachedViewParms++;
				}
			}

		}

		// sun shadowmaps
		const bool objectDisk = VectorLengthSquared(refdef->objectDiskDirection) > 0.f;
		if (objectDisk || (r_sunlightMode->integer && r_depthPrepass->value && (r_forceSun->integer || tr.sunShadows || refdef->resolvedSun.canonical)))
		{
			vec3_t lightViewAxis[3];
			vec3_t lightOrigin;
			float splitZNear, splitZFar, splitBias;
			float viewZNear, viewZFar;
			vec3_t lightviewBounds[2];

			viewZNear = r_shadowCascadeZNear->value;
			viewZFar = r_shadowCascadeZFar->value;
			splitBias = r_shadowCascadeZBias->value;

			float cascadeSplits[3];
			cascadeSplits[0] = CalcSplit(viewZNear, viewZFar, 1, 3) + splitBias;
			cascadeSplits[1] = CalcSplit(viewZNear, viewZFar, 2, 3) + splitBias;
			cascadeSplits[2] = viewZFar;
			if (r_sunShadowMode->integer)
			{
				// Keep malformed cvar combinations from producing inverted slices in
				// the modern path. The legacy path below deliberately remains exact.
				cascadeSplits[0] = Com_Clamp(viewZNear + 1.0f, viewZFar - 2.0f, cascadeSplits[0]);
				cascadeSplits[1] = Com_Clamp(cascadeSplits[0] + 1.0f, viewZFar - 1.0f, cascadeSplits[1]);
			}

			const float blendFraction = r_sunShadowMode->integer ?
				Com_Clamp(0.0f, 0.3f, r_shadowCascadeBlend->value) : 0.0f;
			const float cascadeSpans[3] = {
				cascadeSplits[0] - viewZNear,
				cascadeSplits[1] - cascadeSplits[0],
				viewZFar - cascadeSplits[1] };
			float blendHalfWidths[2] = {
				0.5f * blendFraction * Q_min(cascadeSpans[0], cascadeSpans[1]),
				0.5f * blendFraction * Q_min(cascadeSpans[1], cascadeSpans[2]) };
			for (int i = 0; i < 3; ++i)
				refdef->sunShadowSplits[i] = cascadeSplits[i];
			for (int i = 0; i < 2; ++i)
				refdef->sunShadowBlendWidths[i] = blendHalfWidths[i];
			refdef->sunShadowDepthTop = (r_sunShadowMode->integer && tr.world) ? 1.0f : 0.0f;

			for (int level = 0; level < 3; level++)
			{
				if (r_sunShadowMode->integer)
				{
					splitZNear = level == 0 ? viewZNear : cascadeSplits[level - 1] - blendHalfWidths[level - 1];
					splitZFar = level == 2 ? viewZFar : cascadeSplits[level] + blendHalfWidths[level];
				}
				else switch (level)
				{
				case 0:
				default:
					splitZNear = viewZNear;
					splitZFar = CalcSplit(viewZNear, viewZFar, 1, 3) + splitBias;
					break;
				case 1:
					splitZNear = CalcSplit(viewZNear, viewZFar, 1, 3) + splitBias;
					splitZFar = CalcSplit(viewZNear, viewZFar, 2, 3) + splitBias;
					break;
				case 2:
					splitZNear = CalcSplit(viewZNear, viewZFar, 2, 3) + splitBias;
					splitZFar = viewZFar;
					break;
				}

				VectorCopy(refdef->vieworg, lightOrigin);
				// Make up a projection
				VectorScale((objectDisk ? refdef->objectDiskDirection : refdef->sunDir), -1.0f, lightViewAxis[0]);
				// Use world up as light view up
				VectorSet(lightViewAxis[2], 0, 0, 1);

				// Check if too close to parallel to light direction
				if (fabs(DotProduct(lightViewAxis[2], lightViewAxis[0])) > 0.9f)
				{
					// Use world left as light view up
					VectorSet(lightViewAxis[2], 0, 1, 0);
				}

				// clean axes
				CrossProduct(lightViewAxis[2], lightViewAxis[0], lightViewAxis[1]);
				VectorNormalize(lightViewAxis[1]);
				CrossProduct(lightViewAxis[0], lightViewAxis[1], lightViewAxis[2]);

				// Create bounds for light projection using slice of view projection
				{
					ClearBounds(lightviewBounds[0], lightviewBounds[1]);

					vec3_t point, base;
					float lx, ly, radius;
					vec3_t splitCenter, frustrumPoint0, frustrumPoint7;

					VectorSet(splitCenter, 0.f, 0.f, 0.f);

					if (r_sunShadowMode->integer)
					{
						// A stable bounding sphere for the symmetric camera-frustum slice.
						// Its center and radius depend only on FOV and split distances, not
						// camera rotation or translation.
						const float tanX = tanf(refdef->fov_x * (float)M_PI / 360.0f);
						const float tanY = tanf(refdef->fov_y * (float)M_PI / 360.0f);
						const float radialSq = tanX * tanX + tanY * tanY;
						const float centerDistance = Q_min(
							splitZFar,
							0.5f * (splitZNear + splitZFar) * (1.0f + radialSq));
						const float nearAxial = centerDistance - splitZNear;
						const float farAxial = splitZFar - centerDistance;
						const float nearRadiusSq = nearAxial * nearAxial + splitZNear * splitZNear * radialSq;
						const float farRadiusSq = farAxial * farAxial + splitZFar * splitZFar * radialSq;
						radius = sqrtf(Q_max(nearRadiusSq, farRadiusSq));
						// Quantization prevents tiny FOV/split floating-point variations from
						// changing the projection extent.
						radius = ceilf(radius * 16.0f) * (1.0f / 16.0f);
						VectorMA(refdef->vieworg, centerDistance, refdef->viewaxis[0], splitCenter);

						lightviewBounds[0][0] = lightviewBounds[0][1] = lightviewBounds[0][2] = -radius;
						lightviewBounds[1][0] = lightviewBounds[1][1] = lightviewBounds[1][2] = radius;
						VectorCopy(splitCenter, lightOrigin);
					}
					else
					{

					// add view near plane
					lx = splitZNear * tan(refdef->fov_x * M_PI / 360.0f);
					ly = splitZNear * tan(refdef->fov_y * M_PI / 360.0f);
					VectorMA(refdef->vieworg, splitZNear, refdef->viewaxis[0], base);

					VectorMA(base, lx, refdef->viewaxis[1], point);
					VectorMA(point, ly, refdef->viewaxis[2], point);
					VectorCopy(point, frustrumPoint0);
					VectorAdd(point, splitCenter, splitCenter);

					VectorMA(base, -lx, refdef->viewaxis[1], point);
					VectorMA(point, ly, refdef->viewaxis[2], point);
					VectorAdd(point, splitCenter, splitCenter);

					VectorMA(base, lx, refdef->viewaxis[1], point);
					VectorMA(point, -ly, refdef->viewaxis[2], point);
					VectorAdd(point, splitCenter, splitCenter);

					VectorMA(base, -lx, refdef->viewaxis[1], point);
					VectorMA(point, -ly, refdef->viewaxis[2], point);
					VectorAdd(point, splitCenter, splitCenter);

					// add view far plane
					lx = splitZFar * tan(refdef->fov_x * M_PI / 360.0f);
					ly = splitZFar * tan(refdef->fov_y * M_PI / 360.0f);
					VectorMA(refdef->vieworg, splitZFar, refdef->viewaxis[0], base);

					VectorMA(base, lx, refdef->viewaxis[1], point);
					VectorMA(point, ly, refdef->viewaxis[2], point);
					VectorAdd(point, splitCenter, splitCenter);

					VectorMA(base, -lx, refdef->viewaxis[1], point);
					VectorMA(point, ly, refdef->viewaxis[2], point);
					VectorAdd(point, splitCenter, splitCenter);

					VectorMA(base, lx, refdef->viewaxis[1], point);
					VectorMA(point, -ly, refdef->viewaxis[2], point);
					VectorAdd(point, splitCenter, splitCenter);

					VectorMA(base, -lx, refdef->viewaxis[1], point);
					VectorMA(point, -ly, refdef->viewaxis[2], point);
					VectorCopy(point, frustrumPoint7);
					VectorAdd(point, splitCenter, splitCenter);

					VectorScale(splitCenter, 1.0f / 8.0f, splitCenter);
					radius = Distance(frustrumPoint0, frustrumPoint7) / 2.0f;
					lightviewBounds[0][0] = -radius;
					lightviewBounds[0][1] = -radius;
					lightviewBounds[0][2] = -radius;
					lightviewBounds[1][0] = radius;
					lightviewBounds[1][1] = radius;
					lightviewBounds[1][2] = radius;

					VectorCopy(splitCenter, lightOrigin);
					}
				}

				const float worldUnitsPerTexelX =
					(lightviewBounds[1][1] - lightviewBounds[0][1]) / (float)tr.sunShadowFbo[level]->width;
				const float worldUnitsPerTexelY =
					(lightviewBounds[1][2] - lightviewBounds[0][2]) / (float)tr.sunShadowFbo[level]->height;
				refdef->sunShadowTexelSize[level] = Q_max(worldUnitsPerTexelX, worldUnitsPerTexelY);
				float stablePlaneX = 0.0f, stablePlaneY = 0.0f, stableDepth = 0.0f;
				if (r_sunShadowMode->integer)
				{
					// Snap the light camera itself so its matrices, frustum and PVS origin
					// all describe the same texel-aligned view. Only the two shadow-plane
					// axes are snapped; light-space depth is left continuous.
					const float lightX = DotProduct(lightOrigin, lightViewAxis[1]);
					const float lightY = DotProduct(lightOrigin, lightViewAxis[2]);
					const float snappedX = floorf(lightX / worldUnitsPerTexelX + 0.5f) * worldUnitsPerTexelX;
					const float snappedY = floorf(lightY / worldUnitsPerTexelY + 0.5f) * worldUnitsPerTexelY;
					stableDepth = R_StabilizeSunShadowDepth(
						lightViewAxis, snappedX, snappedY, lightOrigin, lightviewBounds);
					stablePlaneX = snappedX;
					stablePlaneY = snappedY;
				}
				refdef->sunShadowDepthSpan[level] = lightviewBounds[1][0] - lightviewBounds[0][0];

				orientationr_t orientation = {};
				R_SetOrientationOriginAndAxis(orientation, lightOrigin, lightViewAxis);

				R_SetupViewParmsForOrthoRendering(
					tr.sunShadowFbo[level]->width,
					tr.sunShadowFbo[level]->height,
					tr.sunShadowFbo[level],
					VPF_DEPTHSHADOW | VPF_DEPTHCLAMP | VPF_ORTHOGRAPHIC | VPF_NOVIEWMODEL | VPF_SHADOWCASCADES,
					orientation,
					lightviewBounds);
				if (r_sunShadowMode->integer)
				{
					// Use the original scalar light coordinates directly. Reprojecting
					// the reconstructed world origin introduces XY-dependent depth
					// rounding even though the intended Z projection is unchanged.
					tr.viewParms.world.modelViewMatrix[12] = stablePlaneX;
					tr.viewParms.world.modelViewMatrix[13] = -stablePlaneY;
					tr.viewParms.world.modelViewMatrix[14] = stableDepth;
				}

				if (!r_sunShadowMode->integer)
				{
					// Preserve the original implementation, including its process-lifetime
					// first-cascade texel size, for exact legacy A/B comparisons.
					static float worldUnitsPerTexel = 2.0f * lightviewBounds[1][0] / (float)tr.sunShadowFbo[level]->width;
					static float invWorldUnitsPerTexel = tr.sunShadowFbo[level]->width / (2.0f * lightviewBounds[1][0]);

					tr.viewParms.world.modelViewMatrix[12] = floorf(tr.viewParms.world.modelViewMatrix[12] * invWorldUnitsPerTexel);
					tr.viewParms.world.modelViewMatrix[13] = floorf(tr.viewParms.world.modelViewMatrix[13] * invWorldUnitsPerTexel);
					tr.viewParms.world.modelViewMatrix[14] = floorf(tr.viewParms.world.modelViewMatrix[14] * invWorldUnitsPerTexel);

					tr.viewParms.world.modelViewMatrix[12] *= worldUnitsPerTexel;
					tr.viewParms.world.modelViewMatrix[13] *= worldUnitsPerTexel;
					tr.viewParms.world.modelViewMatrix[14] *= worldUnitsPerTexel;
				}

				Matrix16Multiply(
					tr.viewParms.projectionMatrix,
					tr.viewParms.world.modelViewMatrix,
					refdef->sunShadowMvp[level]);
				if (r_sunShadowMode->integer && tr.world)
				{
					// No caster is nearer the sun than the map's light-side bound,
					// which bounds the PCSS blocker search (lightall). The stable Z
					// interval makes this the same for every cascade; keep the
					// smallest anyway, a lower bound only widens the search.
					const vec3_t *mapBounds = tr.world->bmodels[0].bounds;
					const float *m = refdef->sunShadowMvp[level];
					for (int corner = 0; corner < 8; ++corner)
					{
						const float x = mapBounds[(corner >> 0) & 1][0];
						const float y = mapBounds[(corner >> 1) & 1][1];
						const float z = mapBounds[(corner >> 2) & 1][2];
						const float depth = 0.5f * (m[2] * x + m[6] * y + m[10] * z + m[14]) + 0.5f;
						refdef->sunShadowDepthTop = Q_min(refdef->sunShadowDepthTop, Q_max(0.0f, depth));
					}
				}

				tr.viewParms.viewParmType = VPT_SUN_SHADOWS;
				// r_sunShadowModelLayer: the same cascade camera, models only, into
				// layer 3 + level; not cached, cleared and redrawn every frame
				viewParms_t hardParms = tr.viewParms;
                if (r_foliageTransmission->integer && tr.foliageOpaqueShadowFbo[level])
                {
                    viewParms_t solid = tr.viewParms;
                    solid.flags |= VPF_FOLIAGE_OPAQUE_SHADOW;
                    solid.targetFbo = tr.foliageOpaqueShadowFbo[level];
                    solid.targetFboLayer = level;
                    solid.viewportWidth = solid.targetFbo->width;
                    solid.viewportHeight = solid.targetFbo->height;
                    solid.currentViewParm = tr.numCachedViewParms;
                    Com_Memcpy(&tr.cachedViewParms[tr.numCachedViewParms++], &solid, sizeof(solid));
                }
				const qboolean cacheEnabled =
					(r_sunShadowCache->integer && tr.sunShadowStaticFbo[0][level] != NULL) ? qtrue : qfalse;
				if (cacheEnabled)
				{
					int shiftX, shiftY, cacheBank, sourceBank;
					sunShadowCacheAction_t action = R_ClassifySunShadowCache(
						level,
						refdef->sunShadowMvp[level],
						lightViewAxis,
						lightOrigin,
						lightviewBounds,
						worldUnitsPerTexelX,
						worldUnitsPerTexelY,
						tr.sunShadowFbo[level]->width,
						tr.sunShadowFbo[level]->height,
						&shiftX, &shiftY, &cacheBank, &sourceBank);
					uint64_t diskLayoutKey = 0;
					int diskOriginX = 0, diskOriginY = 0;
					viewParms_t diskParms = tr.viewParms;
					if (r_sunShadowCache->integer >= 3)
					{
						const int mapWidth = tr.sunShadowFbo[level]->width;
						const int mapHeight = tr.sunShadowFbo[level]->height;
						diskLayoutKey = R_SunShadowDiskLayoutKey(
							level, lightViewAxis, lightviewBounds,
							worldUnitsPerTexelX, worldUnitsPerTexelY, mapWidth, mapHeight);
						diskOriginX = (int)roundf(
							-DotProduct(lightOrigin, lightViewAxis[1]) / worldUnitsPerTexelX) - mapWidth / 2;
						diskOriginY = (int)roundf(
							DotProduct(lightOrigin, lightViewAxis[2]) / worldUnitsPerTexelY) - mapHeight / 2;
						if (action == SUN_CACHE_FULL && R_TryLoadSunShadowDiskWindow(
							&diskParms, diskLayoutKey, diskOriginX, diskOriginY, mapWidth, mapHeight))
						{
							action = SUN_CACHE_DISK;
							tr.sunShadowCacheMisses--;
							tr.sunShadowCacheUpdatedPixels -= (uint64_t)mapWidth * mapHeight;
						}
					}
					if (action == SUN_CACHE_FULL)
					{
						viewParms_t staticParms = tr.viewParms;
						staticParms.targetFbo = tr.sunShadowStaticFbo[cacheBank][level];
						staticParms.targetFboLayer = level;
						staticParms.sunShadowCacheBank = cacheBank;
						staticParms.flags |= VPF_SUN_STATIC_SHADOW;
						staticParms.currentViewParm = tr.numCachedViewParms;
						Com_Memcpy(&tr.cachedViewParms[tr.numCachedViewParms], &staticParms, sizeof(viewParms_t));
						tr.numCachedViewParms++;
					}
					else if (action == SUN_CACHE_SCROLL)
					{
						const viewParms_t fullParms = tr.viewParms;
						qboolean firstStrip = qtrue;
						const int mapWidth = tr.sunShadowFbo[level]->width;
						const int mapHeight = tr.sunShadowFbo[level]->height;
						if (shiftX)
						{
							const int width = abs(shiftX);
							const int x = shiftX > 0 ? 0 : mapWidth - width;
							R_AppendSunShadowStripView(fullParms, orientation, lightviewBounds, level,
								cacheBank, sourceBank, shiftX, shiftY,
								x, 0, width, mapHeight, firstStrip);
							firstStrip = qfalse;
						}
						if (shiftY)
						{
							const int height = abs(shiftY);
							const int y = shiftY > 0 ? 0 : mapHeight - height;
							R_AppendSunShadowStripView(fullParms, orientation, lightviewBounds, level,
								cacheBank, sourceBank, shiftX, shiftY,
								0, y, mapWidth, height, firstStrip);
						}
						tr.viewParms = fullParms;
					}
					else if (action == SUN_CACHE_DISK)
					{
						diskParms.targetFbo = tr.sunShadowStaticFbo[cacheBank][level];
						diskParms.targetFboLayer = level;
						diskParms.sunShadowCacheBank = cacheBank;
						diskParms.flags |= VPF_SUN_STATIC_SHADOW |
							VPF_SUN_TILE_LOAD_SHADOW | VPF_NOCLEAR;
						diskParms.currentViewParm = tr.numCachedViewParms;
						diskParms.viewParmType = VPT_SUN_SHADOWS;
						Com_Memcpy(&tr.cachedViewParms[tr.numCachedViewParms], &diskParms, sizeof(viewParms_t));
						tr.numCachedViewParms++;
					}

					if (action != SUN_CACHE_BYPASS)
					{
						tr.viewParms.flags |= VPF_SUN_DYNAMIC_SHADOW | VPF_NOCLEAR;
						tr.viewParms.targetFboLayer = level;
						tr.viewParms.sunShadowCacheBank = cacheBank;
						tr.viewParms.sunShadowFullRestore = action != SUN_CACHE_HIT ? qtrue : qfalse;
					}
					if (r_sunShadowCache->integer >= 3)
						R_QueueSunShadowDiskPage(tr.viewParms, lightviewBounds, level,
							diskLayoutKey, diskOriginX, diskOriginY, worldUnitsPerTexelX, worldUnitsPerTexelY);
				}

				tr.viewParms.currentViewParm = tr.numCachedViewParms;
				Com_Memcpy(&tr.cachedViewParms[tr.numCachedViewParms], &tr.viewParms, sizeof(viewParms_t));
				tr.numCachedViewParms++;

				refdef->sunShadowHardMask |= R_SunShadowHardMask(refdef, level);
				if (R_SunShadowSplitActive() || R_RtShadowsResidualActive())
				{
					// always cleared: water reads the hard layers without the mask
					hardParms.targetFbo = tr.sunShadowHardFbo[level];
					hardParms.targetFboLayer = level;
					hardParms.flags |= VPF_SUN_HARD_SHADOW;
					hardParms.currentViewParm = tr.numCachedViewParms;
					Com_Memcpy(&tr.cachedViewParms[tr.numCachedViewParms], &hardParms, sizeof(viewParms_t));
					tr.numCachedViewParms++;
				}
			}
			R_GatherSunShadowCharacters(refdef);
			mainFlags |= objectDisk ? VPF_OBJECT_DISK : VPF_USESUNLIGHT;
		}
	}

	// main view
	{
		if (hasPortal)
		{
			portalView.currentViewParm = tr.numCachedViewParms;
			tr.cachedViewParms[tr.numCachedViewParms++] = portalView;
			// this is a debug option to see exactly what is being mirrored
			if (r_portalOnly->integer)
			{
				tr.viewParms = portalView;
				return;
			}
		}

		tr.viewParms = mainView;
		tr.viewParms.stereoFrame = STEREO_CENTER; // FIXME
		tr.viewParms.flags = mainFlags;

		tr.viewParms.currentViewParm = tr.numCachedViewParms;
		tr.viewParms.viewParmType = VPT_MAIN;

		if (R_SMAAMode() == 2)
		{
			const vec2_t jitterPos[2] =
			{
				{-.25f, 0.25f},
				{0.25f, -.25f},
			};
			tr.viewParms.projectionMatrix[2] = 2.0 * jitterPos[backEndData->realFrameNumber % 2][0] / glConfig.vidWidth;
			tr.viewParms.projectionMatrix[6] = 2.0 * jitterPos[backEndData->realFrameNumber % 2][1] / glConfig.vidHeight;
		}

		Com_Memcpy(&tr.cachedViewParms[tr.numCachedViewParms], &tr.viewParms, sizeof(viewParms_t));
		tr.numCachedViewParms++;
	}
}
