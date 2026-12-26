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
// tr_map.c

#include "tr_local.h"
#include "tr_fogbeams.h"
#include "tr_bevel.h"
#include "tr_loadprofile.h"
#include "tr_lightrecon.h"
#include "tr_lightscene.h"
#include "../bsp_source.h"
#include "../map_load_profile_version.h"

#define JSON_IMPLEMENTATION
#include "json.h"
#undef JSON_IMPLEMENTATION

#include "tr_cache.h"
#include "tr_weather.h"
#include <chrono>
#include <vector>
#include <array>
#include <map>
#include <set>
#include <string>
#include <sstream>

#include <cmath>

/*

Loads and prepares a map file for scene rendering.

A single entry point:

void RE_LoadWorldMap( const char *name );

*/

static	world_t		s_worldData;
static	byte		*fileBase;

//===============================================================================

static void HSVtoRGB( float h, float s, float v, float rgb[3] )
{
	int i;
	float f;
	float p, q, t;

	h *= 5;

	i = floor( h );
	f = h - i;

	p = v * ( 1 - s );
	q = v * ( 1 - s * f );
	t = v * ( 1 - s * ( 1 - f ) );

	switch ( i )
	{
	case 0:
		rgb[0] = v;
		rgb[1] = t;
		rgb[2] = p;
		break;
	case 1:
		rgb[0] = q;
		rgb[1] = v;
		rgb[2] = p;
		break;
	case 2:
		rgb[0] = p;
		rgb[1] = v;
		rgb[2] = t;
		break;
	case 3:
		rgb[0] = p;
		rgb[1] = q;
		rgb[2] = v;
		break;
	case 4:
		rgb[0] = t;
		rgb[1] = p;
		rgb[2] = v;
		break;
	case 5:
		rgb[0] = v;
		rgb[1] = p;
		rgb[2] = q;
		break;
	}
}

/*
===============
R_ColorShiftLightingBytes

===============
*/
static	void R_ColorShiftLightingBytes( byte in[4], byte out[4] ) {
	int		shift, r, g, b;

	// shift the color data based on overbright range
	shift = Q_max( 0, r_mapOverBrightBits->integer - tr.overbrightBits );

	// shift the data based on overbright range
	r = in[0] << shift;
	g = in[1] << shift;
	b = in[2] << shift;

	// normalize by color instead of saturating to white
	if ( ( r | g | b ) > 255 ) {
		int		max;

		max = r > g ? r : g;
		max = max > b ? max : b;
		r = r * 255 / max;
		g = g * 255 / max;
		b = b * 255 / max;
	}

	out[0] = r;
	out[1] = g;
	out[2] = b;
	out[3] = in[3];
}


/*
===============
R_ColorShiftLightingFloats

===============
*/
static void R_ColorShiftLightingFloats(float in[4], float out[4], float scale, bool overbrightBits = true )
{
	float r, g, b;

	if (overbrightBits)
		scale *= pow(2.0f, r_mapOverBrightBits->integer - tr.overbrightBits);

	r = in[0] * scale;
	g = in[1] * scale;
	b = in[2] * scale;

	if (!glRefConfig.floatLightmap)
	{
		if (r > 1.0f || g > 1.0f || b > 1.0f)
		{
			float high = Q_max(Q_max(r, g), b);

			r /= high;
			g /= high;
			b /= high;
		}
	}

	out[0] = r;
	out[1] = g;
	out[2] = b;
	out[3] = in[3];
}

/*
===============
R_LinearizeLightingColor

With r_linearLighting, lighting data of maps without HDR lightmaps
(lightmaps, vertex colors, light grid) is sRGB encoded. Decode it.
===============
*/
static void R_LinearizeLightingColor(float color[3])
{
	if (!tr.forcedLinearLight)
		return;

	color[0] = (float)sRGBtoRGB(color[0]);
	color[1] = (float)sRGBtoRGB(color[1]);
	color[2] = (float)sRGBtoRGB(color[2]);
}

/*
===============
R_SetupLinearLighting

Decides whether the map is lit in linear light, before any of its
lighting data or shaders are loaded
===============
*/
static void R_SetupLinearLighting(void)
{
	tr.hdrLighting = qfalse;
	tr.linearLight = qfalse;
	tr.forcedLinearLight = qfalse;

	if (!r_linearLighting->integer && !r_pbrPhysical->integer)
		return;

	// Linear values need the float render target, and the sRGB encoding
	// done by the tone map pass
	if (!r_hdr->integer || !r_toneMap->integer)
	{
		ri.Printf(PRINT_WARNING, "WARNING: linear/physical scene lighting needs r_hdr 1 and r_toneMap 1, ignored\n");
		return;
	}

	// Overbright bits scale lighting in gamma space
	if (tr.overbrightBits)
	{
		ri.Printf(PRINT_WARNING, "WARNING: linear/physical scene lighting needs r_overBrightBits 0, ignored\n");
		return;
	}

	tr.linearLight = qtrue;
	tr.forcedLinearLight = qtrue;
}

void ColorToRGBA16F(const vec3_t color, unsigned short rgba16f[4])
{
	rgba16f[0] = FloatToHalf(color[0]);
	rgba16f[1] = FloatToHalf(color[1]);
	rgba16f[2] = FloatToHalf(color[2]);
	rgba16f[3] = FloatToHalf(1.0f);
}

/*
===============
R_LoadLightmaps

===============
*/
#define	DEFAULT_LIGHTMAP_SIZE	128
#define MAX_LIGHTMAP_PAGES 2
static	void R_LoadLightmaps( world_t *worldData, lump_t *l, lump_t *surfs, LightReconBspCapture &observations ) {
	byte		*buf = NULL, *buf_p = NULL;
	dsurface_t  *surf;
	int			len;
	byte		*image;
	int			imageSize;
	int			i, j, numLightmaps = 0, textureInternalFormat = 0;
	float maxIntensity = 0;
	int numColorComponents = 3;

	bool hdr_capable = glRefConfig.floatLightmap && r_hdr->integer;

	tr.lightmapSize = DEFAULT_LIGHTMAP_SIZE;
	R_SetupLinearLighting();
	tr.worldInternalLightmapping = qfalse;

	len = l->filelen;
	// test for external lightmaps
	if (!len) {
		for (i = 0, surf = (dsurface_t *)(fileBase + surfs->fileofs);
			(unsigned)i < surfs->filelen / sizeof(dsurface_t);
			i++, surf++) {
			for (int j = 0; j < MAXLIGHTMAPS; j++)
			{
				numLightmaps = MAX(numLightmaps, LittleLong(surf->lightmapNum[j]) + 1);
			}
		}
		buf = NULL;
	}
	else
	{
		numLightmaps = len / (tr.lightmapSize * tr.lightmapSize * 3);
		buf = fileBase + l->fileofs;
		tr.worldInternalLightmapping = qtrue;
	}

	if (numLightmaps == 0)
	{
		observations.Embedded(l->fileofs, l->filelen, false);
		return;
	}

	// test for hdr lighting
	if (hdr_capable && tr.worldInternalLightmapping)
	{
		char filename[MAX_QPATH];
		byte *externalLightmap = NULL;
		int lightmapWidth = tr.lightmapSize;
		int lightmapHeight = tr.lightmapSize;
		Com_sprintf(filename, sizeof(filename), "maps/%s/lm_%04d.hdr", worldData->baseName, 0);
		R_LoadHDRImage(filename, &externalLightmap, &lightmapWidth, &lightmapHeight);
		if (externalLightmap != NULL)
		{
			tr.worldInternalLightmapping = qfalse;
			Hunk_FreeTempMemory(externalLightmap);
		}
	}

	// we are about to upload textures
	R_IssuePendingRenderCommands();

	// check for deluxe mapping
	if (numLightmaps <= 1)
	{
		tr.worldDeluxeMapping = qfalse;
	}
	else
	{
		tr.worldDeluxeMapping = qtrue;
		tr.worldInternalDeluxeMapping = qtrue;
		// Check that none of the deluxe maps are referenced by any of the map surfaces.
		for (i = 0, surf = (dsurface_t *)(fileBase + surfs->fileofs);
			tr.worldDeluxeMapping && (unsigned)i < surfs->filelen / sizeof(dsurface_t);
			i++, surf++) {
			for (int j = 0; j < MAXLIGHTMAPS; j++)
			{
				int lightmapNum = LittleLong(surf->lightmapNum[j]);

				if (lightmapNum >= 0 && (lightmapNum & 1) != 0) {
					tr.worldDeluxeMapping = qfalse;
					tr.worldInternalDeluxeMapping = qfalse;
					break;
				}
			}
		}
		if (tr.worldDeluxeMapping == qtrue && (!len))
			numLightmaps++;
	}

	// Preserve every original RGB8 image, including embedded deluxe maps and
	// embedded alternatives to external HDR. No atlas or colour conversion yet.
	observations.Embedded(l->fileofs, l->filelen, tr.worldDeluxeMapping != qfalse);

	imageSize = tr.lightmapSize * tr.lightmapSize * 4 * 2;
	image = (byte *)Z_Malloc(imageSize, TAG_BSP, qfalse);

	if (tr.worldDeluxeMapping)
		numLightmaps >>= 1;

	if (tr.worldInternalLightmapping)
	{
		const int targetLightmapsPerX = (int)ceilf(sqrtf(numLightmaps));

		int lightmapsPerX = 1;
		while (lightmapsPerX < targetLightmapsPerX)
			lightmapsPerX *= 2;

		tr.lightmapsPerAtlasSide[0] = lightmapsPerX;
		tr.lightmapsPerAtlasSide[1] = (int)ceilf((float)numLightmaps / lightmapsPerX);

		tr.lightmapAtlasSize[0] = tr.lightmapsPerAtlasSide[0] * LIGHTMAP_WIDTH;
		tr.lightmapAtlasSize[1] = tr.lightmapsPerAtlasSide[1] * LIGHTMAP_HEIGHT;

		// FIXME: What happens if we need more?
		tr.numLightmaps = 1;
	}
	else
	{
		tr.numLightmaps = numLightmaps;
	}

	tr.lightmaps = (image_t **)Hunk_Alloc( tr.numLightmaps * sizeof(image_t *), h_low );

	if (tr.worldDeluxeMapping)
	{
		tr.deluxemaps = (image_t **)Hunk_Alloc( tr.numLightmaps * sizeof(image_t *), h_low );
	}

	if (hdr_capable)
		textureInternalFormat = GL_RGBA16F;
	else if (tr.forcedLinearLight)
		textureInternalFormat = GL_SRGB8_ALPHA8; // decoded by the hardware
	else
		textureInternalFormat = GL_RGBA8;

	if (tr.worldInternalLightmapping)
	{
		for (i = 0; i < tr.numLightmaps; i++)
		{
			tr.lightmaps[i] = R_CreateImage(
				va("_lightmapatlas%d", i),
				NULL,
				tr.lightmapAtlasSize[0],
				tr.lightmapAtlasSize[1],
				IMGTYPE_COLORALPHA,
				IMGFLAG_NOLIGHTSCALE | IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE,
				textureInternalFormat);

			if (tr.worldDeluxeMapping)
			{
				tr.deluxemaps[i] = R_CreateImage(
					va("_fatdeluxemap%d", i),
					NULL,
					tr.lightmapAtlasSize[0],
					tr.lightmapAtlasSize[1],
					IMGTYPE_DELUXE,
					IMGFLAG_NOLIGHTSCALE | IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE,
					0);
			}
		}
	}

	for (i = 0; i < numLightmaps; i++)
	{
		GLimp_PumpLoadingEvents();
		int xoff = 0, yoff = 0;
		int lightmapnum = i;
		// expand the 24 bit on-disk to 32 bit

		if (tr.worldInternalLightmapping)
		{
			xoff = (i % tr.lightmapsPerAtlasSide[0]) * tr.lightmapSize;
			yoff = (i / tr.lightmapsPerAtlasSide[0]) * tr.lightmapSize;
			lightmapnum = 0;
		}

		// if (tr.worldLightmapping)
		{
			char filename[MAX_QPATH];
			char resolvedSource[MAX_QPATH] = {};
			byte *externalLightmap = NULL;
			float *hdrL = NULL;
			int lightmapWidth = tr.lightmapSize;
			int lightmapHeight = tr.lightmapSize;
			int bppc;
			bool foundLightmap = true;

			if (!tr.worldInternalLightmapping)
			{
				if (hdr_capable)
					Com_sprintf(filename, sizeof(filename), "maps/%s/lm_%04d.hdr", worldData->baseName, i * (tr.worldDeluxeMapping ? 2 : 1));
				else
					Com_sprintf(filename, sizeof(filename), "maps/%s/lm_%04d.tga", worldData->baseName, i * (tr.worldDeluxeMapping ? 2 : 1));

				bppc = 16;
				R_LoadHDRImage(filename, &externalLightmap, &lightmapWidth, &lightmapHeight);
				if (!externalLightmap)
				{
					bppc = 8;
					R_LoadImageSource(filename, &externalLightmap, &lightmapWidth, &lightmapHeight,
						resolvedSource, sizeof(resolvedSource));
				}
				const int logicalIndex = i * (tr.worldDeluxeMapping ? 2 : 1);
				if (externalLightmap)
					observations.External(logicalIndex, false, resolvedSource[0] ? resolvedSource : filename,
						lightmapWidth, lightmapHeight, externalLightmap, bppc > 8);
				else
					observations.Missing(logicalIndex, false, filename, hdr_capable);
			}

			if (externalLightmap)
			{
				int newImageSize = lightmapWidth * lightmapHeight * 4 * 2;
				if (tr.worldInternalLightmapping && (lightmapWidth != tr.lightmapSize || lightmapHeight != tr.lightmapSize))
				{
					ri.Printf(PRINT_ALL, "Error loading %s: non %dx%d lightmaps\n", filename, tr.lightmapSize, tr.lightmapSize);
					Z_Free(externalLightmap);
					externalLightmap = NULL;
					continue;
				}
				else if (newImageSize > imageSize)
				{
					Z_Free(image);
					imageSize = newImageSize;
					image = (byte *)Z_Malloc(imageSize, TAG_BSP, qfalse);
				}
				numColorComponents = 4;
			}
			if (!externalLightmap)
			{
				lightmapWidth = tr.lightmapSize;
				lightmapHeight = tr.lightmapSize;
				numColorComponents = 3;
			}

			foundLightmap = true;
			if (externalLightmap)
			{
				if (bppc > 8)
				{
					hdrL = (float *)externalLightmap;
					tr.hdrLighting = qtrue;
					tr.linearLight = qtrue;
					tr.forcedLinearLight = qfalse;
				}
				else
				{
					buf_p = externalLightmap;
				}
			}
			else if (buf)
			{
				if (tr.worldDeluxeMapping)
					buf_p = buf + (i * 2) * tr.lightmapSize * tr.lightmapSize * 3;
				else
					buf_p = buf + i * tr.lightmapSize * tr.lightmapSize * 3;
			}
			else
			{
				buf_p = NULL;
				foundLightmap = false;
			}

			if (foundLightmap)
			{
				for (j = 0; j < lightmapWidth * lightmapHeight; j++)
				{
					if (hdrL && hdr_capable)
					{
						vec4_t color;
						int column = (j % lightmapWidth);
						int rowIndex = (int)floor(j / lightmapHeight) * lightmapHeight;

						int index = column + rowIndex;

						memcpy(color, &hdrL[index * 3], 12);

						color[3] = 1.0f;

						R_ColorShiftLightingFloats(color, color, 1.0f, false);

						ColorToRGBA16F(color, (uint16_t *)(&image[j * 8]));
					}
					else if (buf_p && hdr_capable)
					{
						vec4_t color;

						//hack: convert LDR lightmap to HDR one
						color[0] = MAX(buf_p[j*numColorComponents + 0], 0.499f);
						color[1] = MAX(buf_p[j*numColorComponents + 1], 0.499f);
						color[2] = MAX(buf_p[j*numColorComponents + 2], 0.499f);

						// if under an arbitrary value (say 12) grey it out
						// this prevents weird splotches in dimly lit areas
						if (color[0] + color[1] + color[2] < 12.0f)
						{
							float avg = (color[0] + color[1] + color[2]) * 0.3333f;
							color[0] = avg;
							color[1] = avg;
							color[2] = avg;
						}
						color[3] = 1.0f;

						R_ColorShiftLightingFloats(color, color, 1.0f / 255.0f, true);
						R_LinearizeLightingColor(color);

						ColorToRGBA16F(color, (unsigned short *)(&image[j * 8]));
					}
					else if (buf_p)
					{
						if (r_lightmap->integer == 2)
						{	// color code by intensity as development tool	(FIXME: check range)
							float r = buf_p[j*numColorComponents + 0];
							float g = buf_p[j*numColorComponents + 1];
							float b = buf_p[j*numColorComponents + 2];
							float intensity;
							float out[3] = { 0.0, 0.0, 0.0 };

							intensity = 0.33f * r + 0.685f * g + 0.063f * b;

							if (intensity > 255)
								intensity = 1.0f;
							else
								intensity /= 255.0f;

							if (intensity > maxIntensity)
								maxIntensity = intensity;

							HSVtoRGB(intensity, 1.00, 0.50, out);

							image[j * 4 + 0] = out[0] * 255;
							image[j * 4 + 1] = out[1] * 255;
							image[j * 4 + 2] = out[2] * 255;
							image[j * 4 + 3] = 255;
						}
						else
						{
							R_ColorShiftLightingBytes(&buf_p[j * numColorComponents], &image[j * 4]);
							image[j * 4 + 3] = 255;
						}
					}
				}

				if (tr.worldInternalLightmapping)
					R_UpdateSubImage(
						tr.lightmaps[lightmapnum],
						image,
						xoff,
						yoff,
						lightmapWidth,
						lightmapHeight);
				else
					tr.lightmaps[i] = R_CreateImage(
						va("*lightmap%d", i),
						image,
						lightmapWidth,
						lightmapHeight,
						IMGTYPE_COLORALPHA,
						IMGFLAG_NOLIGHTSCALE |
						IMGFLAG_NO_COMPRESSION |
						IMGFLAG_CLAMPTOEDGE,
						textureInternalFormat);
			}

			if (externalLightmap)
				Z_Free(externalLightmap);
		}

		if (tr.worldDeluxeMapping && buf)
		{
			buf_p = buf + (i * 2 + 1) * tr.lightmapSize * tr.lightmapSize * 3;

			for (j = 0; j < tr.lightmapSize * tr.lightmapSize; j++) {
				image[j * 4 + 0] = buf_p[j * 3 + 0];
				image[j * 4 + 1] = buf_p[j * 3 + 1];
				image[j * 4 + 2] = buf_p[j * 3 + 2];

				// make 0,0,0 into 127,127,127
				if ((image[j * 4 + 0] == 0) && (image[j * 4 + 1] == 0) && (image[j * 4 + 2] == 0))
				{
					image[j*4+0] =
					image[j*4+1] =
					image[j*4+2] = 127;
				}

				image[j * 4 + 3] = 255;
			}

			if (tr.worldInternalLightmapping)
			{
				R_UpdateSubImage(
					tr.deluxemaps[lightmapnum],
					image,
					xoff,
					yoff,
					tr.lightmapSize,
					tr.lightmapSize);
			}
			else
			{
				tr.deluxemaps[i] = R_CreateImage(
					va("*deluxemap%d", i),
					image,
					tr.lightmapSize,
					tr.lightmapSize,
					IMGTYPE_DELUXE,
					IMGFLAG_NOLIGHTSCALE |
					IMGFLAG_NO_COMPRESSION |
					IMGFLAG_CLAMPTOEDGE,
					0);
			}
		}
		else if (r_deluxeMapping->integer || observations.Needed())
		{
			char filename[MAX_QPATH];
			char resolvedSource[MAX_QPATH] = {};
			byte *externalLightmap = NULL;
			int lightmapWidth = tr.lightmapSize;
			int lightmapHeight = tr.lightmapSize;

			// try loading additional deluxemaps
			if (tr.worldDeluxeMapping)
				Com_sprintf(filename, sizeof(filename), "maps/%s/lm_%04d.tga", worldData->baseName, i * 2 + 1);
			else
				Com_sprintf(filename, sizeof(filename), "maps/%s/dm_%04d.tga", worldData->baseName, i);

			R_LoadImageSource(filename, &externalLightmap, &lightmapWidth, &lightmapHeight,
				resolvedSource, sizeof(resolvedSource));
			if (!externalLightmap)
			{
				observations.Missing(tr.worldDeluxeMapping ? i * 2 + 1 : i, true, filename, false,
					tr.worldDeluxeMapping ? i * 2 : i);
				continue;
			}
			observations.External(tr.worldDeluxeMapping ? i * 2 + 1 : i, true,
				resolvedSource[0] ? resolvedSource : filename, lightmapWidth, lightmapHeight, externalLightmap, false,
				tr.worldDeluxeMapping ? i * 2 : i);
			if (!r_deluxeMapping->integer)
			{
				// Observation-only probe: never create a deluxe GPU resource or alter
				// renderer deluxe detection when this rendering feature is disabled.
				Z_Free(externalLightmap);
				continue;
			}

			if (tr.worldInternalLightmapping && (lightmapWidth != tr.lightmapSize || lightmapHeight != tr.lightmapSize))
			{
				ri.Printf(PRINT_ALL, "Error loading %s: non %dx%d deluxemaps\n", filename, tr.lightmapSize, tr.lightmapSize);
				Z_Free(externalLightmap);
				externalLightmap = NULL;
				continue;
			}

			int newImageSize = lightmapWidth * lightmapHeight * 4 * 2;
			if (newImageSize > imageSize)
			{
				Z_Free(image);
				imageSize = newImageSize;
				image = (byte *)Z_Malloc(imageSize, TAG_BSP, qfalse);
			}

			buf_p = externalLightmap;

			for (j = 0; j < lightmapWidth * lightmapHeight; j++) {
				image[j * 4 + 0] = buf_p[j * 4 + 0];
				image[j * 4 + 1] = buf_p[j * 4 + 1];
				image[j * 4 + 2] = buf_p[j * 4 + 2];

				// make 0,0,0 into 127,127,127
				if ((image[j * 4 + 0] == 0) && (image[j * 4 + 1] == 0) && (image[j * 4 + 2] == 0))
				{
					image[j * 4 + 0] =
					image[j * 4 + 1] =
					image[j * 4 + 2] = 127;
				}

				image[j * 4 + 3] = 255;
			}

			if (!tr.deluxemaps)
			{
				tr.deluxemaps = (image_t **)Hunk_Alloc(tr.numLightmaps * sizeof(image_t *), h_low);
				if (tr.worldInternalLightmapping)
				{
					tr.deluxemaps[lightmapnum] = R_CreateImage(
						va("_fatdeluxemap%d", i),
						NULL,
						tr.lightmapAtlasSize[0],
						tr.lightmapAtlasSize[1],
						IMGTYPE_DELUXE,
						IMGFLAG_NOLIGHTSCALE | IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE,
						0);
				}
			}

			if (tr.worldInternalLightmapping)
			{
				R_UpdateSubImage(
					tr.deluxemaps[lightmapnum],
					image,
					xoff,
					yoff,
					lightmapWidth,
					lightmapHeight);
			}
			else
			{
				tr.deluxemaps[i] = R_CreateImage(
					va("*deluxemap%d", i),
					image,
					lightmapWidth,
					lightmapHeight,
					IMGTYPE_DELUXE,
					IMGFLAG_NOLIGHTSCALE |
					IMGFLAG_NO_COMPRESSION |
					IMGFLAG_CLAMPTOEDGE,
					0);
			}

			Z_Free(externalLightmap);
			externalLightmap = NULL;
		}
	}

	if ( r_lightmap->integer == 2 )	{
		ri.Printf( PRINT_ALL, "Brightest lightmap value: %d\n", ( int ) ( maxIntensity * 255 ) );
	}

	Z_Free(image);

	if (tr.deluxemaps)
		tr.worldDeluxeMapping = qtrue;
	}


static float FatPackU(float input, int lightmapnum)
{
	if (lightmapnum < 0)
		return input;

	if (tr.worldInternalDeluxeMapping)
		lightmapnum >>= 1;

	if (tr.lightmapAtlasSize[0] > 0)
	{
		const int lightmapXOffset = lightmapnum % tr.lightmapsPerAtlasSide[0];
		const float invLightmapSide = 1.0f / tr.lightmapsPerAtlasSide[0];

		return (lightmapXOffset * invLightmapSide) + (input * invLightmapSide);
	}

	return input;
}

static float FatPackV(float input, int lightmapnum)
{
	if (lightmapnum < 0)
		return input;

	if (tr.worldInternalDeluxeMapping)
		lightmapnum >>= 1;

	if (tr.lightmapAtlasSize[1] > 0)
	{
		const int lightmapYOffset = lightmapnum / tr.lightmapsPerAtlasSide[0];
		const float invLightmapSide = 1.0f / tr.lightmapsPerAtlasSide[1];

		return (lightmapYOffset * invLightmapSide) + (input * invLightmapSide);
	}

	return input;
}


static int FatLightmap(int lightmapnum)
{
	if (lightmapnum < 0)
		return lightmapnum;

	if (tr.worldInternalDeluxeMapping)
		lightmapnum >>= 1;

	if (tr.lightmapAtlasSize[0] > 0)
		return 0;

	return lightmapnum;
}

/*
=================
RE_SetWorldVisData

This is called by the clipmodel subsystem so we can share the 1.8 megs of
space in big maps...
=================
*/
void RE_SetWorldVisData( const byte *vis ) {
	tr.externalVisData = vis;
}


/*
=================
R_LoadVisibility
=================
*/
static void R_LoadVisibility( world_t *worldData, lump_t *l ) {
	int		len;
	byte	*buf;

	len = (worldData->numClusters + 63) & ~63;
	worldData->novis = (byte *)Hunk_Alloc(len, h_low);
	Com_Memset(worldData->novis, 0xff, len);

	len = l->filelen;
	if ( !len ) {
		return;
	}
	buf = fileBase + l->fileofs;

	worldData->numClusters = LittleLong( ((int *)buf)[0] );
	worldData->clusterBytes = LittleLong( ((int *)buf)[1] );

	// CM_Load should have given us the vis data to share, so
	// we don't need to allocate another copy
	if ( tr.externalVisData ) {
		worldData->vis = tr.externalVisData;
	} else {
		byte	*dest;

		dest = (byte *)Hunk_Alloc( len - 8, h_low );
		Com_Memcpy( dest, buf + 8, len - 8 );
		worldData->vis = dest;
	}
}

//===============================================================================


/*
===============
ShaderForShaderNum
===============
*/
static long long s_surfaceShaderLookupUsec;
static int s_surfaceShaderLookupCount;
static bool s_profileSurfaceShaders;
static shader_t *ShaderForShaderNum( const world_t *worldData, int shaderNum, const int *lightmapNums, const byte *lightmapStyles, const byte *vertexStyles ) {
	shader_t	*shader;
	dshader_t	*dsh;
	const byte	*styles = lightmapStyles;

	int _shaderNum = LittleLong( shaderNum );
	if ( _shaderNum < 0 || _shaderNum >= worldData->numShaders ) {
		ri.Error( ERR_DROP, "ShaderForShaderNum: bad num %i", _shaderNum );
	}
	dsh = &worldData->shaders[ _shaderNum ];

	if ( lightmapNums[0] == LIGHTMAP_BY_VERTEX ) {
		styles = vertexStyles;
	}

	if ( r_vertexLight->integer ) {
		lightmapNums = lightmapsVertex;
		styles = vertexStyles;
	}

	if ( r_fullbright->integer ) {
		lightmapNums = lightmapsFullBright;
	}

	const bool profileLookup = s_profileSurfaceShaders;
	const auto lookupStart = profileLookup ? std::chrono::steady_clock::now() :
		std::chrono::steady_clock::time_point();
	// Generated terrain shaders can omit the material tag stored in the BSP.
	const qboolean bspSnow = (qboolean)(r_snowMaterial->integer && r_sunlightMode->integer == 2 &&
		(dsh->surfaceFlags & MATERIAL_MASK) == MATERIAL_SNOW);
	shader = R_FindShader( dsh->shader, lightmapNums, styles, qtrue, bspSnow );
	if (profileLookup)
	{
		s_surfaceShaderLookupUsec += std::chrono::duration_cast<std::chrono::microseconds>(
			std::chrono::steady_clock::now() - lookupStart).count();
		++s_surfaceShaderLookupCount;
	}

	// if the shader had errors, just use default shader
	if ( shader->defaultShader ) {
		return tr.defaultShader;
	}

	return shader;
}

/*
===============
ParseFace
===============
*/
static void ParseFace( const world_t *worldData, dsurface_t *ds, drawVert_t *verts, packedTangentSpace_t *tangentSpace, float *hdrVertColors, msurface_t *surf, int *indexes, shader_t*& authored ) {
	int			i, j;
	srfBspSurface_t	*cv;
	glIndex_t  *tri;
	int			numVerts, numIndexes, badTriangles;
	int realLightmapNum[MAXLIGHTMAPS];

	for ( j = 0; j < MAXLIGHTMAPS; j++ )
	{
		realLightmapNum[j] = FatLightmap (LittleLong (ds->lightmapNum[j]));
	}

	surf->numSurfaceSprites = 0;
	surf->surfaceSprites = nullptr;

	// get fog volume
	surf->fogIndex = LittleLong( ds->fogNum ) + 1;
	if (!surf->fogIndex && worldData->globalFog != nullptr)
	{
		surf->fogIndex = worldData->globalFogIndex;
	}

	// get shader value
	surf->shader = ShaderForShaderNum( worldData, ds->shaderNum, realLightmapNum, ds->lightmapStyles, ds->vertexStyles);
	authored = surf->shader; // observation facts before an optional debug drawing override
	if ( r_singleShader->integer && !surf->shader->isSky ) {
		surf->shader = tr.defaultShader;
	}

	numVerts = LittleLong(ds->numVerts);
	numIndexes = LittleLong(ds->numIndexes);

	//cv = Hunk_Alloc(sizeof(*cv), h_low);
	cv = (srfBspSurface_t *)surf->data;
	cv->surfaceType = SF_FACE;

	cv->numIndexes = numIndexes;
	cv->indexes = (glIndex_t *)Hunk_Alloc(numIndexes * sizeof(cv->indexes[0]), h_low);

	cv->numVerts = numVerts;
	cv->verts = (srfVert_t *)Hunk_Alloc(numVerts * sizeof(cv->verts[0]), h_low);

	// copy vertexes
	surf->cullinfo.type = CULLINFO_PLANE | CULLINFO_BOX;
	ClearBounds(surf->cullinfo.bounds[0], surf->cullinfo.bounds[1]);
	verts += LittleLong(ds->firstVert);
	if (tangentSpace)
		tangentSpace += LittleLong(ds->firstVert);
	for(i = 0; i < numVerts; i++)
	{
		vec4_t color;

		for(j = 0; j < 3; j++)
		{
			cv->verts[i].xyz[j] = LittleFloat(verts[i].xyz[j]);
			cv->verts[i].normal[j] = LittleFloat(verts[i].normal[j]);
		}

		if (tangentSpace)
		{
			for (j = 0; j < 4; j++)
				cv->verts[i].tangent[j] = LittleFloat(tangentSpace[i].tangentAndSign[j]);
		}

		AddPointToBounds(cv->verts[i].xyz, surf->cullinfo.bounds[0], surf->cullinfo.bounds[1]);

		for(j = 0; j < 2; j++)
		{
			cv->verts[i].st[j] = LittleFloat(verts[i].st[j]);
		}

		for ( j = 0; j < MAXLIGHTMAPS; j++ )
		{
			cv->verts[i].lightmap[j][0] = FatPackU(
				LittleFloat(verts[i].lightmap[j][0]), ds->lightmapNum[j]);
			cv->verts[i].lightmap[j][1] = FatPackV(
				LittleFloat(verts[i].lightmap[j][1]), ds->lightmapNum[j]);

			float scale = 1.0f / 255.0f;
			if (hdrVertColors)
			{
				float *hdrColor = hdrVertColors + (ds->firstVert + i) * 3;
				color[0] = hdrColor[0];
				color[1] = hdrColor[1];
				color[2] = hdrColor[2];
				scale = 1.0f;
			}
			else
			{
				//hack: convert LDR vertex colors to HDR
				if (r_hdr->integer)
				{
					color[0] = MAX(verts[i].color[j][0], 0.499f);
					color[1] = MAX(verts[i].color[j][1], 0.499f);
					color[2] = MAX(verts[i].color[j][2], 0.499f);
				}
				else
				{
					color[0] = verts[i].color[j][0];
					color[1] = verts[i].color[j][1];
					color[2] = verts[i].color[j][2];
				}
			}
			color[3] = verts[i].color[j][3] / 255.0f;

			R_ColorShiftLightingFloats( color, cv->verts[i].vertexColors[j], scale, hdrVertColors == NULL );
			if ( hdrVertColors == NULL )
				R_LinearizeLightingColor( cv->verts[i].vertexColors[j] );
		}
	}

	// copy triangles
	badTriangles = 0;
	indexes += LittleLong(ds->firstIndex);
	for(i = 0, tri = cv->indexes; i < numIndexes; i += 3, tri += 3)
	{
		for(j = 0; j < 3; j++)
		{
			tri[j] = LittleLong(indexes[i + j]);

			if(tri[j] >= (unsigned)numVerts)
			{
				ri.Error(ERR_DROP, "Bad index in face surface");
			}
		}

		if ((tri[0] == tri[1]) || (tri[1] == tri[2]) || (tri[0] == tri[2]))
		{
			tri -= 3;
			badTriangles++;
		}
	}

	if (badTriangles)
	{
		ri.Printf(PRINT_WARNING, "Face has bad triangles, originally shader %s %d tris %d verts, now %d tris\n", surf->shader->name, numIndexes / 3, numVerts, numIndexes / 3 - badTriangles);
		cv->numIndexes -= badTriangles * 3;
	}

	// take the plane information from the lightmap vector
	for ( i = 0 ; i < 3 ; i++ ) {
		cv->cullPlane.normal[i] = LittleFloat( ds->lightmapVecs[2][i] );
	}
	cv->cullPlane.dist = DotProduct( cv->verts[0].xyz, cv->cullPlane.normal );
	SetPlaneSignbits( &cv->cullPlane );
	cv->cullPlane.type = PlaneTypeForNormal( cv->cullPlane.normal );
	surf->cullinfo.plane = cv->cullPlane;

	surf->data = (surfaceType_t *)cv;
}


/*
===============
ParseMesh
===============
*/
static void ParseMesh ( const world_t *worldData, dsurface_t *ds, drawVert_t *verts, packedTangentSpace_t *tangentSpace, float *hdrVertColors, msurface_t *surf, shader_t*& authored ) {
	srfBspSurface_t	*grid;
	int				i, j;
	int				width, height, numPoints;
	srfVert_t points[MAX_PATCH_SIZE*MAX_PATCH_SIZE];
	vec3_t			bounds[2];
	vec3_t			tmpVec;
	static surfaceType_t	skipData = SF_SKIP;
	int realLightmapNum[MAXLIGHTMAPS];

	for ( j = 0; j < MAXLIGHTMAPS; j++ )
		realLightmapNum[j] = FatLightmap(LittleLong (ds->lightmapNum[j]));

	surf->numSurfaceSprites = 0;
	surf->surfaceSprites = nullptr;

	// get fog volume
	surf->fogIndex = LittleLong( ds->fogNum ) + 1;
	if (!surf->fogIndex && worldData->globalFog != nullptr)
	{
		surf->fogIndex = worldData->globalFogIndex;
	}

	// get shader value
	surf->shader = ShaderForShaderNum( worldData, ds->shaderNum, realLightmapNum, ds->lightmapStyles, ds->vertexStyles );
	authored = surf->shader;
	if ( r_singleShader->integer && !surf->shader->isSky ) {
		surf->shader = tr.defaultShader;
	}

	// we may have a nodraw surface, because they might still need to
	// be around for movement clipping
	if ( worldData->shaders[ LittleLong( ds->shaderNum ) ].surfaceFlags & SURF_NODRAW ) {
		surf->data = &skipData;
		return;
	}

	width = LittleLong( ds->patchWidth );
	height = LittleLong( ds->patchHeight );

	if(width < 0 || width > MAX_PATCH_SIZE || height < 0 || height > MAX_PATCH_SIZE)
		ri.Error(ERR_DROP, "ParseMesh: bad size");

	verts += LittleLong( ds->firstVert );
	if (tangentSpace)
		tangentSpace += LittleLong(ds->firstVert);
	numPoints = width * height;
	for(i = 0; i < numPoints; i++)
	{
		vec4_t color;

		for(j = 0; j < 3; j++)
		{
			points[i].xyz[j] = LittleFloat(verts[i].xyz[j]);
			points[i].normal[j] = LittleFloat(verts[i].normal[j]);
		}

		if (tangentSpace)
		{
			for (j = 0; j < 4; j++)
				points[i].tangent[j] = LittleFloat(tangentSpace[i].tangentAndSign[j]);
		}

		for(j = 0; j < 2; j++)
		{
			points[i].st[j] = LittleFloat(verts[i].st[j]);
		}

		for ( j = 0; j < MAXLIGHTMAPS; j++ )
		{
			points[i].lightmap[j][0] = FatPackU(LittleFloat(verts[i].lightmap[j][0]), ds->lightmapNum[j]);
			points[i].lightmap[j][1] = FatPackV(LittleFloat(verts[i].lightmap[j][1]), ds->lightmapNum[j]);

			float scale = 1.0f / 255.0f;
			if (hdrVertColors)
			{
				float *hdrColor = hdrVertColors + (ds->firstVert + i)*3;
				color[0] = hdrColor[0];
				color[1] = hdrColor[1];
				color[2] = hdrColor[2];
				scale = 1.0f;
			}
			else
			{
				//hack: convert LDR vertex colors to HDR
				if (r_hdr->integer)
				{
					color[0] = MAX(verts[i].color[j][0], 0.499f);
					color[1] = MAX(verts[i].color[j][1], 0.499f);
					color[2] = MAX(verts[i].color[j][2], 0.499f);
				}
				else
				{
					color[0] = verts[i].color[j][0];
					color[1] = verts[i].color[j][1];
					color[2] = verts[i].color[j][2];
				}
			}
			color[3] = verts[i].color[j][3] / 255.0f;

			R_ColorShiftLightingFloats( color, points[i].vertexColors[j], scale, hdrVertColors == NULL );
			if ( hdrVertColors == NULL )
				R_LinearizeLightingColor( points[i].vertexColors[j] );
		}
	}

	// pre-tesseleate
	grid = R_SubdividePatchToGrid( width, height, points );
	surf->data = (surfaceType_t *)grid;

	// copy the level of detail origin, which is the center
	// of the group of all curves that must subdivide the same
	// to avoid cracking
	for ( i = 0 ; i < 3 ; i++ ) {
		bounds[0][i] = LittleFloat( ds->lightmapVecs[0][i] );
		bounds[1][i] = LittleFloat( ds->lightmapVecs[1][i] );
	}
	VectorAdd( bounds[0], bounds[1], bounds[1] );
	VectorScale( bounds[1], 0.5f, grid->lodOrigin );
	VectorSubtract( bounds[0], grid->lodOrigin, tmpVec );
	grid->lodRadius = VectorLength( tmpVec );
}

/*
===============
ParseTriSurf
===============
*/
static void ParseTriSurf( const world_t *worldData, dsurface_t *ds, drawVert_t *verts, packedTangentSpace_t *tangentSpace, float *hdrVertColors, msurface_t *surf, int *indexes, shader_t*& authored ) {
	srfBspSurface_t *cv;
	glIndex_t  *tri;
	int             i, j;
	int             numVerts, numIndexes, badTriangles;
	int realLightmapNum[MAXLIGHTMAPS];

	for ( j = 0; j < MAXLIGHTMAPS; j++ )
		realLightmapNum[j] = FatLightmap(LittleLong (ds->lightmapNum[j]));

	surf->numSurfaceSprites = 0;
	surf->surfaceSprites = nullptr;

	// get fog volume
	surf->fogIndex = LittleLong( ds->fogNum ) + 1;
	if (!surf->fogIndex && worldData->globalFog != nullptr)
	{
		surf->fogIndex = worldData->globalFogIndex;
	}

	// get shader
	surf->shader = ShaderForShaderNum( worldData, ds->shaderNum, realLightmapNum, ds->lightmapStyles, ds->vertexStyles );
	authored = surf->shader;
	if ( r_singleShader->integer && !surf->shader->isSky ) {
		surf->shader = tr.defaultShader;
	}

	numVerts = LittleLong(ds->numVerts);
	numIndexes = LittleLong(ds->numIndexes);

	//cv = Hunk_Alloc(sizeof(*cv), h_low);
	cv = (srfBspSurface_t *)surf->data;
	cv->surfaceType = SF_TRIANGLES;

	cv->numIndexes = numIndexes;
	cv->indexes = (glIndex_t *)Hunk_Alloc(numIndexes * sizeof(cv->indexes[0]), h_low);

	cv->numVerts = numVerts;
	cv->verts = (srfVert_t *)Hunk_Alloc(numVerts * sizeof(cv->verts[0]), h_low);

	surf->data = (surfaceType_t *) cv;

	// copy vertexes
	surf->cullinfo.type = CULLINFO_BOX;
	ClearBounds(surf->cullinfo.bounds[0], surf->cullinfo.bounds[1]);
	verts += LittleLong(ds->firstVert);
	if (tangentSpace)
		tangentSpace += LittleLong(ds->firstVert);
	for (i = 0; i < numVerts; i++)
	{
		vec4_t color;

		for (j = 0; j < 3; j++)
		{
			cv->verts[i].xyz[j] = LittleFloat(verts[i].xyz[j]);
			cv->verts[i].normal[j] = LittleFloat(verts[i].normal[j]);
		}

		if (tangentSpace)
		{
			for (j = 0; j < 4; j++)
				cv->verts[i].tangent[j] = LittleFloat(tangentSpace[i].tangentAndSign[j]);
		}

		AddPointToBounds( cv->verts[i].xyz, surf->cullinfo.bounds[0], surf->cullinfo.bounds[1] );

		for(j = 0; j < 2; j++)
		{
			cv->verts[i].st[j] = LittleFloat(verts[i].st[j]);
		}

		for ( j = 0; j < MAXLIGHTMAPS; j++ )
		{
			cv->verts[i].lightmap[j][0] = FatPackU(
				LittleFloat(verts[i].lightmap[j][0]), ds->lightmapNum[j]);
			cv->verts[i].lightmap[j][1] = FatPackV(
				LittleFloat(verts[i].lightmap[j][1]), ds->lightmapNum[j]);

			float scale = 1.0f / 255.0f;
			if (hdrVertColors)
			{
				float *hdrColor = hdrVertColors + ((ds->firstVert + i) * 3);
				color[0] = hdrColor[0];
				color[1] = hdrColor[1];
				color[2] = hdrColor[2];
				scale = 1.0f;
			}
			else
			{
				//hack: convert LDR vertex colors to HDR
				if (r_hdr->integer)
				{
					color[0] = MAX(verts[i].color[j][0], 0.499f);
					color[1] = MAX(verts[i].color[j][1], 0.499f);
					color[2] = MAX(verts[i].color[j][2], 0.499f);
				}
				else
				{
					color[0] = verts[i].color[j][0];
					color[1] = verts[i].color[j][1];
					color[2] = verts[i].color[j][2];
				}
			}
			color[3] = verts[i].color[j][3] / 255.0f;

			R_ColorShiftLightingFloats( color, cv->verts[i].vertexColors[j], scale, hdrVertColors == NULL );
			if ( hdrVertColors == NULL )
				R_LinearizeLightingColor( cv->verts[i].vertexColors[j] );
		}
	}

	// copy triangles
	badTriangles = 0;
	indexes += LittleLong(ds->firstIndex);
	for(i = 0, tri = cv->indexes; i < numIndexes; i += 3, tri += 3)
	{
		for(j = 0; j < 3; j++)
		{
			tri[j] = LittleLong(indexes[i + j]);

			if(tri[j] >= (unsigned)numVerts)
			{
				ri.Error(ERR_DROP, "Bad index in face surface");
			}
		}

		if ((tri[0] == tri[1]) || (tri[1] == tri[2]) || (tri[0] == tri[2]))
		{
			tri -= 3;
			badTriangles++;
		}
	}

	if (badTriangles)
	{
		ri.Printf(PRINT_WARNING, "Trisurf has bad triangles, originally shader %s %d tris %d verts, now %d tris\n", surf->shader->name, numIndexes / 3, numVerts, numIndexes / 3 - badTriangles);
		cv->numIndexes -= badTriangles * 3;
	}
}

/*
===============
ParseFlare
===============
*/
static void ParseFlare( const world_t *worldData, dsurface_t *ds, drawVert_t *verts, msurface_t *surf, int *indexes, shader_t*& authored ) {
	srfFlare_t		*flare;
	int				i;

	surf->numSurfaceSprites = 0;
	surf->surfaceSprites = nullptr;

	// get fog volume
	surf->fogIndex = LittleLong( ds->fogNum ) + 1;
	if (!surf->fogIndex && worldData->globalFog != nullptr)
	{
		surf->fogIndex = worldData->globalFogIndex;
	}

	// get shader
	surf->shader = ShaderForShaderNum( worldData, ds->shaderNum, lightmapsVertex, ds->lightmapStyles, ds->vertexStyles );
	authored = surf->shader;
	if ( r_singleShader->integer && !surf->shader->isSky ) {
		surf->shader = tr.defaultShader;
	}

	//flare = Hunk_Alloc( sizeof( *flare ), h_low );
	flare = (srfFlare_t *)surf->data;
	flare->surfaceType = SF_FLARE;

	if (surf->shader == tr.defaultShader)
		flare->shader = tr.flareShader;
	else
		flare->shader = surf->shader;

	surf->data = (surfaceType_t *)flare;

	for ( i = 0 ; i < 3 ; i++ ) {
		flare->origin[i] = LittleFloat( ds->lightmapOrigin[i] );
		flare->color[i] = LittleFloat( ds->lightmapVecs[0][i] );
		flare->normal[i] = LittleFloat( ds->lightmapVecs[2][i] );
	}

	R_LinearizeLightingColor( flare->color );
}


/*
=================
R_MergedWidthPoints

returns true if there are grid points merged on a width edge
=================
*/
int R_MergedWidthPoints(srfBspSurface_t *grid, int offset) {
	int i, j;

	for (i = 1; i < grid->width-1; i++) {
		for (j = i + 1; j < grid->width-1; j++) {
			if ( fabs(grid->verts[i + offset].xyz[0] - grid->verts[j + offset].xyz[0]) > .1) continue;
			if ( fabs(grid->verts[i + offset].xyz[1] - grid->verts[j + offset].xyz[1]) > .1) continue;
			if ( fabs(grid->verts[i + offset].xyz[2] - grid->verts[j + offset].xyz[2]) > .1) continue;
			return qtrue;
		}
	}
	return qfalse;
}

/*
=================
R_MergedHeightPoints

returns true if there are grid points merged on a height edge
=================
*/
int R_MergedHeightPoints(srfBspSurface_t *grid, int offset) {
	int i, j;

	for (i = 1; i < grid->height-1; i++) {
		for (j = i + 1; j < grid->height-1; j++) {
			if ( fabs(grid->verts[grid->width * i + offset].xyz[0] - grid->verts[grid->width * j + offset].xyz[0]) > .1) continue;
			if ( fabs(grid->verts[grid->width * i + offset].xyz[1] - grid->verts[grid->width * j + offset].xyz[1]) > .1) continue;
			if ( fabs(grid->verts[grid->width * i + offset].xyz[2] - grid->verts[grid->width * j + offset].xyz[2]) > .1) continue;
			return qtrue;
		}
	}
	return qfalse;
}

/*
=================
R_FixSharedVertexLodError_r

NOTE: never sync LoD through grid edges with merged points!

FIXME: write generalized version that also avoids cracks between a patch and one that meets half way?
=================
*/
void R_FixSharedVertexLodError_r( world_t *worldData, int start, srfBspSurface_t *grid1 ) {
	int j, k, l, m, n, offset1, offset2, touch;
	srfBspSurface_t *grid2;

	for ( j = start; j < worldData->numsurfaces; j++ ) {
		//
		grid2 = (srfBspSurface_t *) worldData->surfaces[j].data;
		// if this surface is not a grid
		if ( grid2->surfaceType != SF_GRID ) continue;
		// if the LOD errors are already fixed for this patch
		if ( grid2->lodFixed == 2 ) continue;
		// grids in the same LOD group should have the exact same lod radius
		if ( grid1->lodRadius != grid2->lodRadius ) continue;
		// grids in the same LOD group should have the exact same lod origin
		if ( grid1->lodOrigin[0] != grid2->lodOrigin[0] ) continue;
		if ( grid1->lodOrigin[1] != grid2->lodOrigin[1] ) continue;
		if ( grid1->lodOrigin[2] != grid2->lodOrigin[2] ) continue;
		//
		touch = qfalse;
		for (n = 0; n < 2; n++) {
			//
			if (n) offset1 = (grid1->height-1) * grid1->width;
			else offset1 = 0;
			if (R_MergedWidthPoints(grid1, offset1)) continue;
			for (k = 1; k < grid1->width-1; k++) {
				for (m = 0; m < 2; m++) {

					if (m) offset2 = (grid2->height-1) * grid2->width;
					else offset2 = 0;
					if (R_MergedWidthPoints(grid2, offset2)) continue;
					for ( l = 1; l < grid2->width-1; l++) {
					//
						if ( fabs(grid1->verts[k + offset1].xyz[0] - grid2->verts[l + offset2].xyz[0]) > .1) continue;
						if ( fabs(grid1->verts[k + offset1].xyz[1] - grid2->verts[l + offset2].xyz[1]) > .1) continue;
						if ( fabs(grid1->verts[k + offset1].xyz[2] - grid2->verts[l + offset2].xyz[2]) > .1) continue;
						// ok the points are equal and should have the same lod error
						grid2->widthLodError[l] = grid1->widthLodError[k];
						touch = qtrue;
					}
				}
				for (m = 0; m < 2; m++) {

					if (m) offset2 = grid2->width-1;
					else offset2 = 0;
					if (R_MergedHeightPoints(grid2, offset2)) continue;
					for ( l = 1; l < grid2->height-1; l++) {
					//
						if ( fabs(grid1->verts[k + offset1].xyz[0] - grid2->verts[grid2->width * l + offset2].xyz[0]) > .1) continue;
						if ( fabs(grid1->verts[k + offset1].xyz[1] - grid2->verts[grid2->width * l + offset2].xyz[1]) > .1) continue;
						if ( fabs(grid1->verts[k + offset1].xyz[2] - grid2->verts[grid2->width * l + offset2].xyz[2]) > .1) continue;
						// ok the points are equal and should have the same lod error
						grid2->heightLodError[l] = grid1->widthLodError[k];
						touch = qtrue;
					}
				}
			}
		}
		for (n = 0; n < 2; n++) {
			//
			if (n) offset1 = grid1->width-1;
			else offset1 = 0;
			if (R_MergedHeightPoints(grid1, offset1)) continue;
			for (k = 1; k < grid1->height-1; k++) {
				for (m = 0; m < 2; m++) {

					if (m) offset2 = (grid2->height-1) * grid2->width;
					else offset2 = 0;
					if (R_MergedWidthPoints(grid2, offset2)) continue;
					for ( l = 1; l < grid2->width-1; l++) {
					//
						if ( fabs(grid1->verts[grid1->width * k + offset1].xyz[0] - grid2->verts[l + offset2].xyz[0]) > .1) continue;
						if ( fabs(grid1->verts[grid1->width * k + offset1].xyz[1] - grid2->verts[l + offset2].xyz[1]) > .1) continue;
						if ( fabs(grid1->verts[grid1->width * k + offset1].xyz[2] - grid2->verts[l + offset2].xyz[2]) > .1) continue;
						// ok the points are equal and should have the same lod error
						grid2->widthLodError[l] = grid1->heightLodError[k];
						touch = qtrue;
					}
				}
				for (m = 0; m < 2; m++) {

					if (m) offset2 = grid2->width-1;
					else offset2 = 0;
					if (R_MergedHeightPoints(grid2, offset2)) continue;
					for ( l = 1; l < grid2->height-1; l++) {
					//
						if ( fabs(grid1->verts[grid1->width * k + offset1].xyz[0] - grid2->verts[grid2->width * l + offset2].xyz[0]) > .1) continue;
						if ( fabs(grid1->verts[grid1->width * k + offset1].xyz[1] - grid2->verts[grid2->width * l + offset2].xyz[1]) > .1) continue;
						if ( fabs(grid1->verts[grid1->width * k + offset1].xyz[2] - grid2->verts[grid2->width * l + offset2].xyz[2]) > .1) continue;
						// ok the points are equal and should have the same lod error
						grid2->heightLodError[l] = grid1->heightLodError[k];
						touch = qtrue;
					}
				}
			}
		}
		if (touch) {
			grid2->lodFixed = 2;
			R_FixSharedVertexLodError_r ( worldData, start, grid2 );
			//NOTE: this would be correct but makes things really slow
			//grid2->lodFixed = 1;
		}
	}
}

/*
=================
R_FixSharedVertexLodError

This function assumes that all patches in one group are nicely stitched together for the highest LoD.
If this is not the case this function will still do its job but won't fix the highest LoD cracks.
=================
*/
void R_FixSharedVertexLodError( world_t *worldData ) {
	int i;
	srfBspSurface_t *grid1;

	for ( i = 0; i < worldData->numsurfaces; i++ ) {
		//
		grid1 = (srfBspSurface_t *) worldData->surfaces[i].data;
		// if this surface is not a grid
		if ( grid1->surfaceType != SF_GRID )
			continue;
		//
		if ( grid1->lodFixed )
			continue;
		//
		grid1->lodFixed = 2;
		// recursively fix other patches in the same LOD group
		R_FixSharedVertexLodError_r( worldData, i + 1, grid1);
	}
}


/*
===============
R_StitchPatches
===============
*/
int R_StitchPatches( world_t *worldData, int grid1num, int grid2num ) {
	float *v1, *v2;
	srfBspSurface_t *grid1, *grid2;
	int k, l, m, n, offset1, offset2, row, column;

	grid1 = (srfBspSurface_t *) worldData->surfaces[grid1num].data;
	grid2 = (srfBspSurface_t *) worldData->surfaces[grid2num].data;
	for (n = 0; n < 2; n++) {
		//
		if (n) offset1 = (grid1->height-1) * grid1->width;
		else offset1 = 0;
		if (R_MergedWidthPoints(grid1, offset1))
			continue;
		for (k = 0; k < grid1->width-2; k += 2) {

			for (m = 0; m < 2; m++) {

				if ( grid2->width >= MAX_GRID_SIZE )
					break;
				if (m) offset2 = (grid2->height-1) * grid2->width;
				else offset2 = 0;
				for ( l = 0; l < grid2->width-1; l++) {
				//
					v1 = grid1->verts[k + offset1].xyz;
					v2 = grid2->verts[l + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;

					v1 = grid1->verts[k + 2 + offset1].xyz;
					v2 = grid2->verts[l + 1 + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;
					//
					v1 = grid2->verts[l + offset2].xyz;
					v2 = grid2->verts[l + 1 + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) < .01 &&
							fabs(v1[1] - v2[1]) < .01 &&
							fabs(v1[2] - v2[2]) < .01)
						continue;
					//
					//ri.Printf( PRINT_ALL, "found highest LoD crack between two patches\n" );
					// insert column into grid2 right after after column l
					if (m) row = grid2->height-1;
					else row = 0;
					grid2 = R_GridInsertColumn( grid2, l+1, row,
									grid1->verts[k + 1 + offset1].xyz, grid1->widthLodError[k+1]);
					grid2->lodStitched = qfalse;
					worldData->surfaces[grid2num].data = (surfaceType_t *) grid2;
					return qtrue;
				}
			}
			for (m = 0; m < 2; m++) {

				if (grid2->height >= MAX_GRID_SIZE)
					break;
				if (m) offset2 = grid2->width-1;
				else offset2 = 0;
				for ( l = 0; l < grid2->height-1; l++) {
					//
					v1 = grid1->verts[k + offset1].xyz;
					v2 = grid2->verts[grid2->width * l + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;

					v1 = grid1->verts[k + 2 + offset1].xyz;
					v2 = grid2->verts[grid2->width * (l + 1) + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;
					//
					v1 = grid2->verts[grid2->width * l + offset2].xyz;
					v2 = grid2->verts[grid2->width * (l + 1) + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) < .01 &&
							fabs(v1[1] - v2[1]) < .01 &&
							fabs(v1[2] - v2[2]) < .01)
						continue;
					//
					//ri.Printf( PRINT_ALL, "found highest LoD crack between two patches\n" );
					// insert row into grid2 right after after row l
					if (m) column = grid2->width-1;
					else column = 0;
					grid2 = R_GridInsertRow( grid2, l+1, column,
										grid1->verts[k + 1 + offset1].xyz, grid1->widthLodError[k+1]);
					grid2->lodStitched = qfalse;
					worldData->surfaces[grid2num].data = (surfaceType_t *) grid2;
					return qtrue;
				}
			}
		}
	}
	for (n = 0; n < 2; n++) {
		//
		if (n) offset1 = grid1->width-1;
		else offset1 = 0;
		if (R_MergedHeightPoints(grid1, offset1))
			continue;
		for (k = 0; k < grid1->height-2; k += 2) {
			for (m = 0; m < 2; m++) {

				if ( grid2->width >= MAX_GRID_SIZE )
					break;
				if (m) offset2 = (grid2->height-1) * grid2->width;
				else offset2 = 0;
				for ( l = 0; l < grid2->width-1; l++) {
				//
					v1 = grid1->verts[grid1->width * k + offset1].xyz;
					v2 = grid2->verts[l + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;

					v1 = grid1->verts[grid1->width * (k + 2) + offset1].xyz;
					v2 = grid2->verts[l + 1 + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;
					//
					v1 = grid2->verts[l + offset2].xyz;
					v2 = grid2->verts[(l + 1) + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) < .01 &&
							fabs(v1[1] - v2[1]) < .01 &&
							fabs(v1[2] - v2[2]) < .01)
						continue;
					//
					//ri.Printf( PRINT_ALL, "found highest LoD crack between two patches\n" );
					// insert column into grid2 right after after column l
					if (m) row = grid2->height-1;
					else row = 0;
					grid2 = R_GridInsertColumn( grid2, l+1, row,
									grid1->verts[grid1->width * (k + 1) + offset1].xyz, grid1->heightLodError[k+1]);
					grid2->lodStitched = qfalse;
					worldData->surfaces[grid2num].data = (surfaceType_t *) grid2;
					return qtrue;
				}
			}
			for (m = 0; m < 2; m++) {

				if (grid2->height >= MAX_GRID_SIZE)
					break;
				if (m) offset2 = grid2->width-1;
				else offset2 = 0;
				for ( l = 0; l < grid2->height-1; l++) {
				//
					v1 = grid1->verts[grid1->width * k + offset1].xyz;
					v2 = grid2->verts[grid2->width * l + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;

					v1 = grid1->verts[grid1->width * (k + 2) + offset1].xyz;
					v2 = grid2->verts[grid2->width * (l + 1) + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;
					//
					v1 = grid2->verts[grid2->width * l + offset2].xyz;
					v2 = grid2->verts[grid2->width * (l + 1) + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) < .01 &&
							fabs(v1[1] - v2[1]) < .01 &&
							fabs(v1[2] - v2[2]) < .01)
						continue;
					//
					//ri.Printf( PRINT_ALL, "found highest LoD crack between two patches\n" );
					// insert row into grid2 right after after row l
					if (m) column = grid2->width-1;
					else column = 0;
					grid2 = R_GridInsertRow( grid2, l+1, column,
									grid1->verts[grid1->width * (k + 1) + offset1].xyz, grid1->heightLodError[k+1]);
					grid2->lodStitched = qfalse;
					worldData->surfaces[grid2num].data = (surfaceType_t *) grid2;
					return qtrue;
				}
			}
		}
	}
	for (n = 0; n < 2; n++) {
		//
		if (n) offset1 = (grid1->height-1) * grid1->width;
		else offset1 = 0;
		if (R_MergedWidthPoints(grid1, offset1))
			continue;
		for (k = grid1->width-1; k > 1; k -= 2) {

			for (m = 0; m < 2; m++) {

				if ( grid2->width >= MAX_GRID_SIZE )
					break;
				if (m) offset2 = (grid2->height-1) * grid2->width;
				else offset2 = 0;
				for ( l = 0; l < grid2->width-1; l++) {
				//
					v1 = grid1->verts[k + offset1].xyz;
					v2 = grid2->verts[l + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;

					v1 = grid1->verts[k - 2 + offset1].xyz;
					v2 = grid2->verts[l + 1 + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;
					//
					v1 = grid2->verts[l + offset2].xyz;
					v2 = grid2->verts[(l + 1) + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) < .01 &&
							fabs(v1[1] - v2[1]) < .01 &&
							fabs(v1[2] - v2[2]) < .01)
						continue;
					//
					//ri.Printf( PRINT_ALL, "found highest LoD crack between two patches\n" );
					// insert column into grid2 right after after column l
					if (m) row = grid2->height-1;
					else row = 0;
					grid2 = R_GridInsertColumn( grid2, l+1, row,
										grid1->verts[k - 1 + offset1].xyz, grid1->widthLodError[k+1]);
					grid2->lodStitched = qfalse;
					worldData->surfaces[grid2num].data = (surfaceType_t *) grid2;
					return qtrue;
				}
			}
			for (m = 0; m < 2; m++) {

				if (grid2->height >= MAX_GRID_SIZE)
					break;
				if (m) offset2 = grid2->width-1;
				else offset2 = 0;
				for ( l = 0; l < grid2->height-1; l++) {
				//
					v1 = grid1->verts[k + offset1].xyz;
					v2 = grid2->verts[grid2->width * l + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;

					v1 = grid1->verts[k - 2 + offset1].xyz;
					v2 = grid2->verts[grid2->width * (l + 1) + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;
					//
					v1 = grid2->verts[grid2->width * l + offset2].xyz;
					v2 = grid2->verts[grid2->width * (l + 1) + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) < .01 &&
							fabs(v1[1] - v2[1]) < .01 &&
							fabs(v1[2] - v2[2]) < .01)
						continue;
					//
					//ri.Printf( PRINT_ALL, "found highest LoD crack between two patches\n" );
					// insert row into grid2 right after after row l
					if (m) column = grid2->width-1;
					else column = 0;
					grid2 = R_GridInsertRow( grid2, l+1, column,
										grid1->verts[k - 1 + offset1].xyz, grid1->widthLodError[k+1]);
					if (!grid2)
						break;
					grid2->lodStitched = qfalse;
					worldData->surfaces[grid2num].data = (surfaceType_t *) grid2;
					return qtrue;
				}
			}
		}
	}
	for (n = 0; n < 2; n++) {
		//
		if (n) offset1 = grid1->width-1;
		else offset1 = 0;
		if (R_MergedHeightPoints(grid1, offset1))
			continue;
		for (k = grid1->height-1; k > 1; k -= 2) {
			for (m = 0; m < 2; m++) {

				if ( grid2->width >= MAX_GRID_SIZE )
					break;
				if (m) offset2 = (grid2->height-1) * grid2->width;
				else offset2 = 0;
				for ( l = 0; l < grid2->width-1; l++) {
				//
					v1 = grid1->verts[grid1->width * k + offset1].xyz;
					v2 = grid2->verts[l + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;

					v1 = grid1->verts[grid1->width * (k - 2) + offset1].xyz;
					v2 = grid2->verts[l + 1 + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;
					//
					v1 = grid2->verts[l + offset2].xyz;
					v2 = grid2->verts[(l + 1) + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) < .01 &&
							fabs(v1[1] - v2[1]) < .01 &&
							fabs(v1[2] - v2[2]) < .01)
						continue;
					//
					//ri.Printf( PRINT_ALL, "found highest LoD crack between two patches\n" );
					// insert column into grid2 right after after column l
					if (m) row = grid2->height-1;
					else row = 0;
					grid2 = R_GridInsertColumn( grid2, l+1, row,
										grid1->verts[grid1->width * (k - 1) + offset1].xyz, grid1->heightLodError[k+1]);
					grid2->lodStitched = qfalse;
					worldData->surfaces[grid2num].data = (surfaceType_t *) grid2;
					return qtrue;
				}
			}
			for (m = 0; m < 2; m++) {

				if (grid2->height >= MAX_GRID_SIZE)
					break;
				if (m) offset2 = grid2->width-1;
				else offset2 = 0;
				for ( l = 0; l < grid2->height-1; l++) {
				//
					v1 = grid1->verts[grid1->width * k + offset1].xyz;
					v2 = grid2->verts[grid2->width * l + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;

					v1 = grid1->verts[grid1->width * (k - 2) + offset1].xyz;
					v2 = grid2->verts[grid2->width * (l + 1) + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) > .1)
						continue;
					if ( fabs(v1[1] - v2[1]) > .1)
						continue;
					if ( fabs(v1[2] - v2[2]) > .1)
						continue;
					//
					v1 = grid2->verts[grid2->width * l + offset2].xyz;
					v2 = grid2->verts[grid2->width * (l + 1) + offset2].xyz;
					if ( fabs(v1[0] - v2[0]) < .01 &&
							fabs(v1[1] - v2[1]) < .01 &&
							fabs(v1[2] - v2[2]) < .01)
						continue;
					//
					//ri.Printf( PRINT_ALL, "found highest LoD crack between two patches\n" );
					// insert row into grid2 right after after row l
					if (m) column = grid2->width-1;
					else column = 0;
					grid2 = R_GridInsertRow( grid2, l+1, column,
										grid1->verts[grid1->width * (k - 1) + offset1].xyz, grid1->heightLodError[k+1]);
					grid2->lodStitched = qfalse;
					worldData->surfaces[grid2num].data = (surfaceType_t *) grid2;
					return qtrue;
				}
			}
		}
	}
	return qfalse;
}

/*
===============
R_TryStitchPatch

This function will try to stitch patches in the same LoD group together for the highest LoD.

Only single missing vertice cracks will be fixed.

Vertices will be joined at the patch side a crack is first found, at the other side
of the patch (on the same row or column) the vertices will not be joined and cracks
might still appear at that side.
===============
*/
int R_TryStitchingPatch( world_t *worldData, int grid1num ) {
	int j, numstitches;
	srfBspSurface_t *grid1, *grid2;

	numstitches = 0;
	grid1 = (srfBspSurface_t *) worldData->surfaces[grid1num].data;
	for ( j = 0; j < worldData->numsurfaces; j++ ) {
		//
		grid2 = (srfBspSurface_t *) worldData->surfaces[j].data;
		// if this surface is not a grid
		if ( grid2->surfaceType != SF_GRID ) continue;
		// grids in the same LOD group should have the exact same lod radius
		if ( grid1->lodRadius != grid2->lodRadius ) continue;
		// grids in the same LOD group should have the exact same lod origin
		if ( grid1->lodOrigin[0] != grid2->lodOrigin[0] ) continue;
		if ( grid1->lodOrigin[1] != grid2->lodOrigin[1] ) continue;
		if ( grid1->lodOrigin[2] != grid2->lodOrigin[2] ) continue;
		//
		while (R_StitchPatches(worldData, grid1num, j))
		{
			numstitches++;
		}
	}
	return numstitches;
}

/*
===============
R_StitchAllPatches
===============
*/
void R_StitchAllPatches( world_t *worldData ) {
	int i, stitched, numstitches;
	srfBspSurface_t *grid1;

	numstitches = 0;
	do
	{
		stitched = qfalse;
		for ( i = 0; i < worldData->numsurfaces; i++ ) {
			//
			grid1 = (srfBspSurface_t *) worldData->surfaces[i].data;
			// if this surface is not a grid
			if ( grid1->surfaceType != SF_GRID )
				continue;
			//
			if ( grid1->lodStitched )
				continue;
			//
			grid1->lodStitched = qtrue;
			stitched = qtrue;
			//
			numstitches += R_TryStitchingPatch( worldData, i );
		}
	}
	while (stitched);
	ri.Printf( PRINT_ALL, "stitched %d LoD cracks\n", numstitches );
}

/*
===============
R_MovePatchSurfacesToHunk
===============
*/
void R_MovePatchSurfacesToHunk( world_t *worldData ) {
	int i, size;
	srfBspSurface_t *grid, *hunkgrid;

	for ( i = 0; i < worldData->numsurfaces; i++ ) {
		//
		grid = (srfBspSurface_t *) worldData->surfaces[i].data;
		// if this surface is not a grid
		if ( grid->surfaceType != SF_GRID )
			continue;
		//
		size = sizeof(*grid);
		hunkgrid = (srfBspSurface_t *)Hunk_Alloc(size, h_low);
		Com_Memcpy(hunkgrid, grid, size);

		hunkgrid->widthLodError = (float *)Hunk_Alloc( grid->width * 4, h_low );
		Com_Memcpy( hunkgrid->widthLodError, grid->widthLodError, grid->width * 4 );

		hunkgrid->heightLodError = (float *)Hunk_Alloc( grid->height * 4, h_low );
		Com_Memcpy( hunkgrid->heightLodError, grid->heightLodError, grid->height * 4 );

		hunkgrid->numIndexes = grid->numIndexes;
		hunkgrid->indexes = (glIndex_t *)Hunk_Alloc(grid->numIndexes * sizeof(glIndex_t), h_low);
		Com_Memcpy(hunkgrid->indexes, grid->indexes, grid->numIndexes * sizeof(glIndex_t));

		hunkgrid->numVerts = grid->numVerts;
		hunkgrid->verts = (srfVert_t *)Hunk_Alloc(grid->numVerts * sizeof(srfVert_t), h_low);
		Com_Memcpy(hunkgrid->verts, grid->verts, grid->numVerts * sizeof(srfVert_t));

		R_FreeSurfaceGridMesh( grid );

		worldData->surfaces[i].data = (surfaceType_t *) hunkgrid;
	}
}


/*
=================
BSPSurfaceCompare
compare function for qsort()
=================
*/
static int BSPSurfaceCompare(const void *a, const void *b)
{
	msurface_t   *aa, *bb;

	aa = *(msurface_t **) a;
	bb = *(msurface_t **) b;

	// shader first
	if(aa->shader->sortedIndex < bb->shader->sortedIndex)
		return -1;

	else if(aa->shader->sortedIndex > bb->shader->sortedIndex)
		return 1;

	// by fogIndex
	if(aa->fogIndex < bb->fogIndex)
		return -1;

	else if(aa->fogIndex > bb->fogIndex)
		return 1;

	// by cubemapIndex
	if(aa->cubemapIndex < bb->cubemapIndex)
		return -1;

	else if(aa->cubemapIndex > bb->cubemapIndex)
		return 1;


	return 0;
}

/*
===============
R_CreateWorldVBOs
===============
*/
static void R_CreateWorldVBOs( world_t *worldData )
{
	int             i, j, k;

	int             numVerts;
	packedVertex_t  *verts;

	int             numIndexes;
	glIndex_t      *indexes;

    int             numSortedSurfaces;
	msurface_t   *surface, **firstSurf, **lastSurf, **currSurf;
	msurface_t  **surfacesSorted;

	VBO_t *vbo;
	IBO_t *ibo;

	int maxVboSize = 64 * 1024 * 1024;
	int maxIboSize = 16 * 1024 * 1024;

	int             startTime, endTime;

	startTime = ri.Milliseconds();

	// silhouette POM shells are built from the packed vertices below
	R_PomSilhouetteBeginWorld(worldData);

	// count surfaces
	numSortedSurfaces = 0;
	for(surface = &worldData->surfaces[0]; surface < &worldData->surfaces[worldData->numsurfaces]; surface++)
	{
		srfBspSurface_t *bspSurf;
		shader_t *shader = surface->shader;

		if (shader->isPortal)
			continue;

		if (shader->isSky)
			continue;

		if (ShaderRequiresCPUDeforms(shader))
			continue;

		// check for this now so we can use srfBspSurface_t* universally in the rest of the function
		if (!(*surface->data == SF_FACE || *surface->data == SF_GRID || *surface->data == SF_TRIANGLES))
			continue;

		bspSurf = (srfBspSurface_t *) surface->data;

		if (!bspSurf->numIndexes || !bspSurf->numVerts)
			continue;

		numSortedSurfaces++;
	}

	// presort surfaces
	surfacesSorted = (msurface_t **)Z_Malloc(numSortedSurfaces * sizeof(*surfacesSorted), TAG_BSP);

	j = 0;
	for(surface = &worldData->surfaces[0]; surface < &worldData->surfaces[worldData->numsurfaces]; surface++)
	{
		srfBspSurface_t *bspSurf;
		shader_t *shader = surface->shader;

		if (shader->isPortal)
			continue;

		if (shader->isSky)
			continue;

		if (ShaderRequiresCPUDeforms(shader))
			continue;

		// check for this now so we can use srfBspSurface_t* universally in the rest of the function
		if (!(*surface->data == SF_FACE || *surface->data == SF_GRID || *surface->data == SF_TRIANGLES))
			continue;

		bspSurf = (srfBspSurface_t *) surface->data;

		if (!bspSurf->numIndexes || !bspSurf->numVerts)
			continue;

		surfacesSorted[j++] = surface;
	}

	qsort(surfacesSorted, numSortedSurfaces, sizeof(*surfacesSorted), BSPSurfaceCompare);

	k = 0;
	for(firstSurf = lastSurf = surfacesSorted; firstSurf < &surfacesSorted[numSortedSurfaces]; firstSurf = lastSurf)
	{
		int currVboSize, currIboSize;

		// Find range of surfaces to merge by:
		// - Collecting a number of surfaces which fit under maxVboSize/maxIboSize, or
		// - All the surfaces with a single shader which go over maxVboSize/maxIboSize
		currVboSize = currIboSize = 0;
		while (currVboSize < maxVboSize && currIboSize < maxIboSize && lastSurf < &surfacesSorted[numSortedSurfaces])
		{
			int addVboSize, addIboSize, currShaderIndex;

			addVboSize = addIboSize = 0;
			currShaderIndex = (*lastSurf)->shader->sortedIndex;

			for(currSurf = lastSurf; currSurf < &surfacesSorted[numSortedSurfaces] && (*currSurf)->shader->sortedIndex == currShaderIndex; currSurf++)
			{
				srfBspSurface_t *bspSurf = (srfBspSurface_t *) (*currSurf)->data;

				addVboSize += bspSurf->numVerts * sizeof(srfVert_t);
				addIboSize += bspSurf->numIndexes * sizeof(glIndex_t);
			}

			if ((currVboSize != 0 && addVboSize + currVboSize > maxVboSize)
			 || (currIboSize != 0 && addIboSize + currIboSize > maxIboSize))
				break;

			lastSurf = currSurf;

			currVboSize += addVboSize;
			currIboSize += addIboSize;
		}

		// count verts/indexes/surfaces
		numVerts = 0;
		numIndexes = 0;
		for (currSurf = firstSurf; currSurf < lastSurf; currSurf++)
		{
			srfBspSurface_t *bspSurf = (srfBspSurface_t *) (*currSurf)->data;

			numVerts += bspSurf->numVerts;
			numIndexes += bspSurf->numIndexes;
		}

		GLimp_PumpLoadingEvents();
		ri.Printf(PRINT_ALL, "...calculating world VBO %d ( %i verts %i tris )\n", k, numVerts, numIndexes / 3);

		// create arrays
		verts = (packedVertex_t *)Hunk_AllocateTempMemory(numVerts * sizeof(packedVertex_t)); 
		indexes = (glIndex_t *)Hunk_AllocateTempMemory(numIndexes * sizeof(glIndex_t)); 

		// set up indices and copy vertices
		numVerts = 0;
		numIndexes = 0;
		for (currSurf = firstSurf; currSurf < lastSurf; currSurf++)
		{
			srfBspSurface_t *bspSurf = (srfBspSurface_t *) (*currSurf)->data;
			glIndex_t *surfIndex;

			bspSurf->firstIndex = numIndexes;
			bspSurf->minIndex = numVerts + bspSurf->indexes[0];
			bspSurf->maxIndex = numVerts + bspSurf->indexes[0];

			for(i = 0, surfIndex = bspSurf->indexes; i < bspSurf->numIndexes; i++, surfIndex++)
			{
				indexes[numIndexes++] = numVerts + *surfIndex;
				bspSurf->minIndex = MIN(bspSurf->minIndex, numVerts + *surfIndex);
				bspSurf->maxIndex = MAX(bspSurf->maxIndex, numVerts + *surfIndex);
			}

			bspSurf->firstVert = numVerts;

			for(i = 0; i < bspSurf->numVerts; i++)
			{
				packedVertex_t& vert = verts[numVerts++];

				VectorCopy (bspSurf->verts[i].xyz, vert.position);
				vert.normal = R_VboPackNormal (bspSurf->verts[i].normal);
				vert.tangent = 0u;

				VectorCopy2 (bspSurf->verts[i].st, vert.texcoords[0]);

				for (int j = 0; j < MAXLIGHTMAPS; j++)
				{
					VectorCopy2 (bspSurf->verts[i].lightmap[j], vert.texcoords[1 + j]);
				}

				for (int j = 0; j < MAXLIGHTMAPS; j++)
				{
					VectorCopy4 (bspSurf->verts[i].vertexColors[j], vert.colors[j]);
				}

				vert.lightDirection = R_VboPackNormal (bspSurf->verts[i].lightdir);
			}
		}

		R_CalcMikkTSpaceBSPSurface(numIndexes/3, verts, indexes);

		for (currSurf = firstSurf; currSurf < lastSurf; currSurf++)
			R_PomSilhouetteCollect(worldData, *currSurf, verts, indexes);

		vbo = R_CreateVBO((byte *)verts, sizeof (packedVertex_t) * numVerts, VBO_USAGE_STATIC, va("%s_%i", worldData->baseName, k));
		ibo = R_CreateIBO((byte *)indexes, numIndexes * sizeof (glIndex_t), VBO_USAGE_STATIC, va("%s_%i", worldData->baseName, k));

		// Setup the offsets and strides
		vbo->offsets[ATTR_INDEX_POSITION] = offsetof(packedVertex_t, position);
		vbo->offsets[ATTR_INDEX_NORMAL] = offsetof(packedVertex_t, normal);
		vbo->offsets[ATTR_INDEX_TANGENT] = offsetof(packedVertex_t, tangent);
		vbo->offsets[ATTR_INDEX_TEXCOORD0] = offsetof(packedVertex_t, texcoords[0]);
		vbo->offsets[ATTR_INDEX_TEXCOORD1] = offsetof(packedVertex_t, texcoords[1]);
		vbo->offsets[ATTR_INDEX_TEXCOORD2] = offsetof(packedVertex_t, texcoords[2]);
		vbo->offsets[ATTR_INDEX_TEXCOORD3] = offsetof(packedVertex_t, texcoords[3]);
		vbo->offsets[ATTR_INDEX_TEXCOORD4] = offsetof(packedVertex_t, texcoords[4]);
		vbo->offsets[ATTR_INDEX_COLOR] = offsetof(packedVertex_t, colors);
		vbo->offsets[ATTR_INDEX_LIGHTDIRECTION] = offsetof(packedVertex_t, lightDirection);

		const size_t packedVertexSize = sizeof(packedVertex_t);
		vbo->strides[ATTR_INDEX_POSITION] = packedVertexSize;
		vbo->strides[ATTR_INDEX_NORMAL] = packedVertexSize;
		vbo->strides[ATTR_INDEX_TANGENT] = packedVertexSize;
		vbo->strides[ATTR_INDEX_TEXCOORD0] = packedVertexSize;
		vbo->strides[ATTR_INDEX_TEXCOORD1] = packedVertexSize;
		vbo->strides[ATTR_INDEX_TEXCOORD2] = packedVertexSize;
		vbo->strides[ATTR_INDEX_TEXCOORD3] = packedVertexSize;
		vbo->strides[ATTR_INDEX_TEXCOORD4] = packedVertexSize;
		vbo->strides[ATTR_INDEX_COLOR] = packedVertexSize;
		vbo->strides[ATTR_INDEX_LIGHTDIRECTION] = packedVertexSize;

		vbo->sizes[ATTR_INDEX_POSITION] = sizeof(verts->position);
		vbo->sizes[ATTR_INDEX_NORMAL] = sizeof(verts->normal);
		vbo->sizes[ATTR_INDEX_TEXCOORD0] = sizeof(verts->texcoords[0]);
		vbo->sizes[ATTR_INDEX_TEXCOORD1] = sizeof(verts->texcoords[0]);
		vbo->sizes[ATTR_INDEX_TEXCOORD2] = sizeof(verts->texcoords[0]);
		vbo->sizes[ATTR_INDEX_TEXCOORD3] = sizeof(verts->texcoords[0]);
		vbo->sizes[ATTR_INDEX_TEXCOORD4] = sizeof(verts->texcoords[0]);
		vbo->sizes[ATTR_INDEX_TANGENT] = sizeof(verts->tangent);
		vbo->sizes[ATTR_INDEX_LIGHTDIRECTION] = sizeof(verts->lightDirection);
		vbo->sizes[ATTR_INDEX_COLOR] = sizeof(verts->colors);

		// point bsp surfaces to VBO
		for (currSurf = firstSurf; currSurf < lastSurf; currSurf++)
		{
			srfBspSurface_t *bspSurf = (srfBspSurface_t *) (*currSurf)->data;

			bspSurf->vbo = vbo;
			bspSurf->ibo = ibo;
		}

		Hunk_FreeTempMemory(indexes);
		Hunk_FreeTempMemory(verts);

		k++;
	}

	Z_Free(surfacesSorted);

	R_PomSilhouetteFinishWorld(worldData);

	endTime = ri.Milliseconds();
	ri.Printf(PRINT_ALL, "world VBOs calculation time = %5.2f seconds\n", (endTime - startTime) / 1000.0);
}

/*
===============
R_LoadSurfaces
===============
*/
static	void R_LoadSurfaces( world_t *worldData, lump_t *surfs, lump_t *verts, lump_t *indexLump, LightReconBspCapture& observations ) {
	const int surfacesStart = ri.Milliseconds();
	int stageStart = surfacesStart;
	dsurface_t	*in;
	msurface_t	*out;
	drawVert_t	*dv;
	int			*indexes;
	int			count;
	int			numFaces, numMeshes, numTriSurfs, numFlares;
	int			i;
	float *hdrVertColors = NULL;

	numFaces = 0;
	numMeshes = 0;
	numTriSurfs = 0;
	numFlares = 0;

	if (surfs->filelen % sizeof(*in))
		ri.Error (ERR_DROP, "LoadMap: funny lump size in %s",worldData->name);
	count = surfs->filelen / sizeof(*in);

	dv = (drawVert_t *)(fileBase + verts->fileofs);
	if (verts->filelen % sizeof(*dv))
		ri.Error (ERR_DROP, "LoadMap: funny lump size in %s",worldData->name);

	indexes = (int *)(fileBase + indexLump->fileofs);
	if ( indexLump->filelen % sizeof(*indexes))
		ri.Error (ERR_DROP, "LoadMap: funny lump size in %s",worldData->name);

	out = (msurface_t *)Hunk_Alloc ( count * sizeof(*out), h_low );

	worldData->surfaces = out;
	worldData->numsurfaces = count;
	worldData->surfacesViewCount = (int *)Hunk_Alloc ( count * sizeof(*worldData->surfacesViewCount), h_low );
	worldData->surfacesDlightBits = (int *)Hunk_Alloc ( count * sizeof(*worldData->surfacesDlightBits), h_low );
	worldData->surfacesPshadowBits = (int *)Hunk_Alloc ( count * sizeof(*worldData->surfacesPshadowBits), h_low );

	// load hdr vertex colors
	if (r_hdr->integer)
	{
		char filename[MAX_QPATH];
		int size;

		Com_sprintf( filename, sizeof( filename ), "maps/%s/vertlight.raw", worldData->baseName);
		//ri.Printf(PRINT_ALL, "looking for %s\n", filename);

		size = ri.FS_ReadFile(filename, (void **)&hdrVertColors);

		if (hdrVertColors)
		{
			//ri.Printf(PRINT_ALL, "Found!\n");
			if ((unsigned)size != sizeof(float) * 3 * verts->filelen / sizeof(*dv))
			{
				// a sidecar of another build of the map: use the colors in the BSP
				ri.Printf(PRINT_WARNING, "Ignoring %s: bad size (%i, expected %i)\n", filename, size, (int)((sizeof(float)) * 3 * verts->filelen / sizeof(*dv)));
				ri.FS_FreeFile(hdrVertColors);
				hdrVertColors = NULL;
			}
		}
		observations.VertexHdrSource(filename, hdrVertColors, hdrVertColors ? static_cast<size_t>(size) : 0,
			verts->filelen / sizeof(*dv));
	}
	else observations.VertexHdrSidecar(worldData->baseName, verts->filelen / sizeof(*dv));

	// load vertex tangent space
	packedTangentSpace_t *tangentSpace = NULL;
	char filename[MAX_QPATH];
	Com_sprintf(filename, sizeof(filename), "maps/%s.tspace", worldData->baseName);
	int size = ri.FS_ReadFile(filename, (void **)&tangentSpace);

	if (tangentSpace)
	{
		if ((unsigned)size != sizeof(tangentSpace[0]) * verts->filelen / sizeof(*dv))
		{
			ri.Printf(PRINT_WARNING, "Ignoring %s: bad size (%i, expected %i)\n", filename, size, (int)(sizeof(float) * 4 * verts->filelen / sizeof(*dv)));
			ri.FS_FreeFile(tangentSpace);
			tangentSpace = NULL;
		}
	}
	R_LoadProfilePrint("surfaces alloc/sidecar reads", stageStart);
	stageStart = ri.Milliseconds();
	s_profileSurfaceShaders = R_LoadProfileEnabled();
	s_surfaceShaderLookupUsec = 0;
	s_surfaceShaderLookupCount = 0;
	if (s_profileSurfaceShaders) R_ShaderLoadProfileBegin();


	// Two passes, allocate surfaces first, then load them full of data
	// This ensures surfaces are close together to reduce L2 cache misses when using VBOs,
	// which don't actually use the verts and indexes
	in = (dsurface_t *)(fileBase + surfs->fileofs);
	out = worldData->surfaces;
	for ( i = 0 ; i < count ; i++, in++, out++ ) {
		switch ( LittleLong( in->surfaceType ) ) {
			case MST_PATCH:
				// FIXME: do this
				break;
			case MST_TRIANGLE_SOUP:
				out->data = (surfaceType_t *)Hunk_Alloc( sizeof(srfBspSurface_t), h_low);
				break;
			case MST_PLANAR:
				out->data = (surfaceType_t *)Hunk_Alloc( sizeof(srfBspSurface_t), h_low);
				break;
			case MST_FLARE:
				out->data = (surfaceType_t *)Hunk_Alloc( sizeof(srfFlare_t), h_low);
				break;
			default:
				break;
		}
	}

	in = (dsurface_t *)(fileBase + surfs->fileofs);
	out = worldData->surfaces;
	for ( i = 0 ; i < count ; i++, in++, out++ ) {
		GLimp_PumpLoadingEvents();
		shader_t* authored = nullptr;
		switch ( LittleLong( in->surfaceType ) ) {
		case MST_PATCH:
			ParseMesh ( worldData, in, dv, tangentSpace, hdrVertColors, out, authored );
			if (*out->data == SF_SKIP)
			{
				// a nodraw patch only has the shared skip tag, no srfBspSurface_t
				out->cullinfo.type = CULLINFO_NONE;
			}
			else
			{
				srfBspSurface_t *surface = (srfBspSurface_t *)out->data;

				out->cullinfo.type = CULLINFO_BOX | CULLINFO_SPHERE;
				VectorCopy(surface->cullBounds[0], out->cullinfo.bounds[0]);
				VectorCopy(surface->cullBounds[1], out->cullinfo.bounds[1]);
				VectorCopy(surface->cullOrigin, out->cullinfo.localOrigin);
				out->cullinfo.radius = surface->cullRadius;
			}
			numMeshes++;
			break;
		case MST_TRIANGLE_SOUP:
			ParseTriSurf( worldData, in, dv, tangentSpace, hdrVertColors, out, indexes, authored );
			numTriSurfs++;
			break;
		case MST_PLANAR:
			ParseFace( worldData, in, dv, tangentSpace, hdrVertColors, out, indexes, authored );
			numFaces++;
			break;
		case MST_FLARE:
			ParseFlare( worldData, in, dv, out, indexes, authored );
			{
				out->cullinfo.type = CULLINFO_NONE;
			}
			numFlares++;
			break;
		default:
			ri.Error( ERR_DROP, "Bad surfaceType" );
		}
		if (observations.GeometryNeeded())
		{
			const auto& sourceShader = worldData->shaders[LittleLong(in->shaderNum)];
			observations.SurfaceMaterial(i, authored, sourceShader.surfaceFlags, sourceShader.contentFlags);
		}
	}

	R_LoadProfilePrint("surfaces parse/materials", stageStart);
	if (R_LoadProfileEnabled())
		ri.Printf(PRINT_ALL, "[map load] %-28s %6d ms (%d lookups)\n",
			"surfaces shader lookup", (int)(s_surfaceShaderLookupUsec / 1000),
			s_surfaceShaderLookupCount);
	R_ShaderLoadProfileEnd("BSP surface materials");
	stageStart = ri.Milliseconds();

	if (tangentSpace)
		ri.FS_FreeFile(tangentSpace);

	if (hdrVertColors)
	{
		ri.FS_FreeFile(hdrVertColors);
	}

	if ( r_patchStitching->integer ) {
		R_StitchAllPatches(worldData);
	}

	R_FixSharedVertexLodError(worldData);

	if ( r_patchStitching->integer ) {
		R_MovePatchSurfacesToHunk(worldData);
	}
	R_LoadProfilePrint("surfaces patch stitching/LOD", stageStart);
	R_LoadProfilePrint("surfaces total", surfacesStart);

	ri.Printf( PRINT_ALL, "...loaded %d faces, %i meshes, %i trisurfs, %i flares\n",
		numFaces, numMeshes, numTriSurfs, numFlares );
}



/*
=================
R_LoadSubmodels
=================
*/
static void R_LoadSubmodels( world_t *worldData, int worldIndex, lump_t *l ) {
	dmodel_t	*in;
	bmodel_t	*out;
	int			i, j, count;

	in = (dmodel_t *)(fileBase + l->fileofs);
	if (l->filelen % sizeof(*in))
		ri.Error (ERR_DROP, "LoadMap: funny lump size in %s",worldData->name);
	count = l->filelen / sizeof(*in);

	worldData->numBModels = count;
	worldData->bmodels = out = (bmodel_t *)Hunk_Alloc( count * sizeof(*out), h_low );

	for ( i=0 ; i<count ; i++, in++, out++ ) {
		model_t *model;

		model = R_AllocModel();

		if ( model == NULL ) {
			ri.Error(ERR_DROP, "R_LoadSubmodels: R_AllocModel() failed");
		}

		model->type = MOD_BRUSH;
		model->data.bmodel = out;
		if (worldIndex >= 0)
		{
			Com_sprintf( model->name, sizeof( model->name ), "*%d-%d", worldIndex+1, i );
		}
		else
		{
			Com_sprintf( model->name, sizeof( model->name ), "*%d", i );
		}

		for (j=0 ; j<3 ; j++) {
			out->bounds[0][j] = LittleFloat (in->mins[j]);
			out->bounds[1][j] = LittleFloat (in->maxs[j]);
		}

		CModelCache->InsertModelHandle(model->name, model->index);

		out->worldIndex = worldIndex;
		out->firstSurface = LittleLong( in->firstSurface );
		out->numSurfaces = LittleLong( in->numSurfaces );

		if (i == 0)
		{
			// Add this for limiting VBO surface creation
			worldData->numWorldSurfaces = out->numSurfaces;
		}
	}
}



//==================================================================

/*
=================
R_SetParent
=================
*/
static	void R_SetParent (mnode_t *node, mnode_t *parent)
{
	node->parent = parent;
	if (node->contents != -1)
		return;
	R_SetParent (node->children[0], node);
	R_SetParent (node->children[1], node);
}

/*
=================
R_LoadNodesAndLeafs
=================
*/
static	void R_LoadNodesAndLeafs (world_t *worldData, lump_t *nodeLump, lump_t *leafLump) {
	int			i, j, p;
	dnode_t		*in;
	dleaf_t		*inLeaf;
	mnode_t 	*out;
	int			numNodes, numLeafs;

	in = (dnode_t *)(fileBase + nodeLump->fileofs);
	if (nodeLump->filelen % sizeof(dnode_t) ||
		leafLump->filelen % sizeof(dleaf_t) ) {
		ri.Error (ERR_DROP, "LoadMap: funny lump size in %s",worldData->name);
	}
	numNodes = nodeLump->filelen / sizeof(dnode_t);
	numLeafs = leafLump->filelen / sizeof(dleaf_t);

	out = (mnode_t *)Hunk_Alloc ( (numNodes + numLeafs) * sizeof(*out), h_low);	

	worldData->nodes = out;
	worldData->numnodes = numNodes + numLeafs;
	worldData->numDecisionNodes = numNodes;

	// load nodes
	for ( i=0 ; i<numNodes; i++, in++, out++)
	{
		for (j=0 ; j<3 ; j++)
		{
			out->mins[j] = LittleLong (in->mins[j]);
			out->maxs[j] = LittleLong (in->maxs[j]);
		}

		p = LittleLong(in->planeNum);
		out->plane = worldData->planes + p;

		out->contents = CONTENTS_NODE;	// differentiate from leafs

		for (j=0 ; j<2 ; j++)
		{
			p = LittleLong (in->children[j]);
			if (p >= 0)
				out->children[j] = worldData->nodes + p;
			else
				out->children[j] = worldData->nodes + numNodes + (-1 - p);
		}
	}

	// load leafs
	inLeaf = (dleaf_t *)(fileBase + leafLump->fileofs);
	for ( i=0 ; i<numLeafs ; i++, inLeaf++, out++)
	{
		for (j=0 ; j<3 ; j++)
		{
			out->mins[j] = LittleLong (inLeaf->mins[j]);
			out->maxs[j] = LittleLong (inLeaf->maxs[j]);
		}

		out->cluster = LittleLong(inLeaf->cluster);
		out->area = LittleLong(inLeaf->area);

		if ( out->cluster >= worldData->numClusters ) {
			worldData->numClusters = out->cluster + 1;
		}

		out->firstmarksurface = LittleLong(inLeaf->firstLeafSurface);
		out->nummarksurfaces = LittleLong(inLeaf->numLeafSurfaces);
	}

	// chain decendants
	R_SetParent (worldData->nodes, NULL);
}

//=============================================================================

/*
=================
R_LoadShaders
=================
*/
static	void R_LoadShaders( world_t *worldData, lump_t *l ) {
	int		i, count;
	dshader_t	*in, *out;

	in = (dshader_t *)(fileBase + l->fileofs);
	if (l->filelen % sizeof(*in))
		ri.Error (ERR_DROP, "LoadMap: funny lump size in %s",worldData->name);
	count = l->filelen / sizeof(*in);
	out = (dshader_t *)Hunk_Alloc ( count*sizeof(*out), h_low );

	worldData->shaders = out;
	worldData->numShaders = count;

	Com_Memcpy( out, in, count*sizeof(*out) );

	for ( i=0 ; i<count ; i++ ) {
		out[i].surfaceFlags = LittleLong( out[i].surfaceFlags );
		out[i].contentFlags = LittleLong( out[i].contentFlags );
	}
}


/*
=================
R_ExpandLeafBoundsToSurfaces

A surface is only reached through the leaves that list it, but a patch (or a
face) can extend past those leaves' cells. Frustum culling on the cell bounds
then drops it where only its overhang is in view: 10-29 ffa3, an h_sandstone
patch whose seven leaves were all outside a sun cascade although the patch
covered texels at the cascade edge (r_sunShadowCache 2 reuse made it visible
as a mismatch). Grow every leaf, and its ancestors, to its surfaces' bounds.
=================
*/
static void R_ExpandLeafBoundsToSurfaces(world_t *worldData)
{
	for (int i = worldData->numDecisionNodes; i < worldData->numnodes; ++i)
	{
		mnode_t *leaf = worldData->nodes + i;
		for (int j = 0; j < leaf->nummarksurfaces; ++j)
		{
			const int surfNum = worldData->marksurfaces[leaf->firstmarksurface + j];
			if (surfNum < 0 || surfNum >= worldData->numsurfaces)
				continue;
			const cullinfo_t& cull = worldData->surfaces[surfNum].cullinfo;
			if (!(cull.type & CULLINFO_BOX))
				continue;
			for (mnode_t *node = leaf; node; node = node->parent)
			{
				if (cull.bounds[0][0] >= node->mins[0] && cull.bounds[0][1] >= node->mins[1] &&
					cull.bounds[0][2] >= node->mins[2] && cull.bounds[1][0] <= node->maxs[0] &&
					cull.bounds[1][1] <= node->maxs[1] && cull.bounds[1][2] <= node->maxs[2])
					break;
				AddPointToBounds(cull.bounds[0], node->mins, node->maxs);
				AddPointToBounds(cull.bounds[1], node->mins, node->maxs);
			}
		}
	}
}

#include "tr_rock_geometry.inc"

/*
=================
R_LoadMarksurfaces
=================
*/
static	void R_LoadMarksurfaces (world_t *worldData, lump_t *l)
{
	int		i, j, count;
	int		*in;
	int     *out;

	in = (int *)(fileBase + l->fileofs);
	if (l->filelen % sizeof(*in))
		ri.Error (ERR_DROP, "LoadMap: funny lump size in %s",worldData->name);
	count = l->filelen / sizeof(*in);
	out = (int *)Hunk_Alloc ( count*sizeof(*out), h_low);	

	worldData->marksurfaces = out;
	worldData->nummarksurfaces = count;

	for ( i=0 ; i<count ; i++)
	{
		j = LittleLong(in[i]);
		out[i] = j;
	}
}


/*
=================
R_LoadPlanes
=================
*/
static	void R_LoadPlanes( world_t *worldData, lump_t *l ) {
	int			i, j;
	cplane_t	*out;
	dplane_t 	*in;
	int			count;
	int			bits;

	in = (dplane_t *)(fileBase + l->fileofs);
	if (l->filelen % sizeof(*in))
		ri.Error (ERR_DROP, "LoadMap: funny lump size in %s",worldData->name);
	count = l->filelen / sizeof(*in);

	out = (cplane_t *)Hunk_Alloc ( count*2*sizeof(*out), h_low);	

	worldData->planes = out;
	worldData->numplanes = count;

	for ( i=0 ; i<count ; i++, in++, out++) {
		bits = 0;
		for (j=0 ; j<3 ; j++) {
			out->normal[j] = LittleFloat (in->normal[j]);
			if (out->normal[j] < 0) {
				bits |= 1<<j;
			}
		}

		out->dist = LittleFloat (in->dist);
		out->type = PlaneTypeForNormal( out->normal );
		out->signbits = bits;
	}
}

/*
=================
R_LoadFogs

=================
*/
static	void R_LoadFogs( world_t *worldData, lump_t *l, lump_t *brushesLump, lump_t *sidesLump ) {
	int			i;
	fog_t		*out;
	dfog_t		*fogs;
	dbrush_t 	*brushes, *brush;
	dbrushside_t	*sides;
	int			count, brushesCount, sidesCount;
	int			sideNum;
	int			planeNum;
	shader_t	*shader;
	float		d;
	int			firstSide;

	fogs = (dfog_t *)(fileBase + l->fileofs);
	if (l->filelen % sizeof(*fogs)) {
		ri.Error (ERR_DROP, "LoadMap: funny lump size in %s",worldData->name);
	}
	count = l->filelen / sizeof(*fogs);

	// create fog strucutres for them
	worldData->numfogs = count + 1;
	worldData->fogs = (fog_t *)Hunk_Alloc ( worldData->numfogs*sizeof(*out), h_low);
	worldData->globalFog = nullptr;
	worldData->globalFogIndex = -1;
	out = worldData->fogs + 1;

	if ( !count ) {
		return;
	}

	brushes = (dbrush_t *)(fileBase + brushesLump->fileofs);
	if (brushesLump->filelen % sizeof(*brushes)) {
		ri.Error (ERR_DROP, "LoadMap: funny lump size in %s",worldData->name);
	}
	brushesCount = brushesLump->filelen / sizeof(*brushes);

	sides = (dbrushside_t *)(fileBase + sidesLump->fileofs);
	if (sidesLump->filelen % sizeof(*sides)) {
		ri.Error (ERR_DROP, "LoadMap: funny lump size in %s",worldData->name);
	}
	sidesCount = sidesLump->filelen / sizeof(*sides);

	for ( i=0 ; i<count ; i++, fogs++) {
		out->originalBrushNumber = LittleLong( fogs->brushNum );

		if ( out->originalBrushNumber == -1 )
		{
			out->bounds[0][0] = out->bounds[0][1] = out->bounds[0][2] = MIN_WORLD_COORD;
			out->bounds[1][0] = out->bounds[1][1] = out->bounds[1][2] = MAX_WORLD_COORD;
			firstSide = -1;

			worldData->globalFog = worldData->fogs + i + 1;
			worldData->globalFogIndex = i + 1;
		}
		else
		{
			if ( (unsigned)out->originalBrushNumber >= (unsigned)brushesCount ) {
				ri.Error( ERR_DROP, "fog brushNumber out of range" );
			}
			brush = brushes + out->originalBrushNumber;

			firstSide = LittleLong( brush->firstSide );

			if ( firstSide < 0 || firstSide > sidesCount - 6 ) {
				ri.Error( ERR_DROP, "fog brush sideNumber out of range" );
			}

			// brushes are always sorted with the axial sides first
			sideNum = firstSide + 0;
			planeNum = LittleLong( sides[ sideNum ].planeNum );
			out->bounds[0][0] = -worldData->planes[ planeNum ].dist;

			sideNum = firstSide + 1;
			planeNum = LittleLong( sides[ sideNum ].planeNum );
			out->bounds[1][0] = worldData->planes[ planeNum ].dist;

			sideNum = firstSide + 2;
			planeNum = LittleLong( sides[ sideNum ].planeNum );
			out->bounds[0][1] = -worldData->planes[ planeNum ].dist;

			sideNum = firstSide + 3;
			planeNum = LittleLong( sides[ sideNum ].planeNum );
			out->bounds[1][1] = worldData->planes[ planeNum ].dist;

			sideNum = firstSide + 4;
			planeNum = LittleLong( sides[ sideNum ].planeNum );
			out->bounds[0][2] = -worldData->planes[ planeNum ].dist;

			sideNum = firstSide + 5;
			planeNum = LittleLong( sides[ sideNum ].planeNum );
			out->bounds[1][2] = worldData->planes[ planeNum ].dist;
		}

		// get information from the shader for fog parameters
		shader = R_FindShader( fogs->shader, lightmapsNone, stylesDefault, qtrue );

		if (shader->defaultShader == qtrue || shader->fogParms.depthForOpaque == 0)
		{
			ri.Printf(PRINT_WARNING, "Couldn't find proper shader for bsp fog %i %s\n", i, fogs->shader);
			shader->fogParms.depthForOpaque = 65535.f;
		}

		out->parms = shader->fogParms;

		VectorSet4(out->color,
			shader->fogParms.color[0] * tr.identityLight,
			shader->fogParms.color[1] * tr.identityLight,
			shader->fogParms.color[2] * tr.identityLight,
			1.0);

		d = shader->fogParms.depthForOpaque < 1 ? 1 : shader->fogParms.depthForOpaque;
		out->tcScale = 1.0f / d;

		// set the gradient vector
		sideNum = LittleLong( fogs->visibleSide );

		out->hasSurface = (out->originalBrushNumber == -1) ? qfalse : qtrue;
		// a global fog has no brush, so no side to take the surface from
		if ( firstSide >= 0 && sideNum >= 0 && sideNum < sidesCount - firstSide ) {
			planeNum = LittleLong( sides[ firstSide + sideNum ].planeNum );
			VectorSubtract( vec3_origin, worldData->planes[ planeNum ].normal, out->surface );
			out->surface[3] = -worldData->planes[ planeNum ].dist;
		}

		out++;
	}

}


/*
================
R_LoadLightGrid

================
*/
void R_LoadLightGrid( world_t *worldData, lump_t *l, LightReconBspCapture& observations ) {
	int		i;
	vec3_t	maxs;
	float	*wMins, *wMaxs;

	worldData->lightGridInverseSize[0] = 1.0f / worldData->lightGridSize[0];
	worldData->lightGridInverseSize[1] = 1.0f / worldData->lightGridSize[1];
	worldData->lightGridInverseSize[2] = 1.0f / worldData->lightGridSize[2];

	wMins = worldData->bmodels[0].bounds[0];
	wMaxs = worldData->bmodels[0].bounds[1];

	for ( i = 0 ; i < 3 ; i++ ) {
		worldData->lightGridOrigin[i] = worldData->lightGridSize[i] * ceil( wMins[i] / worldData->lightGridSize[i] );
		maxs[i] = worldData->lightGridSize[i] * floor( wMaxs[i] / worldData->lightGridSize[i] );
		worldData->lightGridBounds[i] = (maxs[i] - worldData->lightGridOrigin[i])/worldData->lightGridSize[i] + 1;
	}

	int numGridDataElements = l->filelen / sizeof(*worldData->lightGridData);
	observations.GridLayout(worldData->lightGridOrigin, worldData->lightGridSize, worldData->lightGridBounds);

	worldData->lightGridData = (mgrid_t *)Hunk_Alloc( l->filelen, h_low );
	Com_Memcpy( worldData->lightGridData, (void *)(fileBase + l->fileofs), l->filelen );

	// deal with overbright bits
	for ( i = 0 ; i < numGridDataElements ; i++ )
	{
		for(int j = 0; j < MAXLIGHTMAPS; j++)
		{
			R_ColorShiftLightingBytes(
				worldData->lightGridData[i].ambientLight[j],
				worldData->lightGridData[i].ambientLight[j]);
			R_ColorShiftLightingBytes(
				worldData->lightGridData[i].directLight[j],
				worldData->lightGridData[i].directLight[j]);
		}
	}

	// load hdr lightgrid
	if (r_hdr->integer)
	{
		char filename[MAX_QPATH];
		float *hdrLightGrid;
		int size;

		Com_sprintf( filename, sizeof( filename ), "maps/%s/lightgrid.raw", worldData->baseName);
		//ri.Printf(PRINT_ALL, "looking for %s\n", filename);

		size = ri.FS_ReadFile(filename, (void **)&hdrLightGrid);
		// Original dense six-float tuples, before hunk copy/free. No style/index inference.
		observations.GridHdr(filename, hdrLightGrid, size);

		if (hdrLightGrid)
		{
			if ((unsigned)size != sizeof(float) * 6 * worldData->lightGridBounds[0] * worldData->lightGridBounds[1] * worldData->lightGridBounds[2])
			{
				// a sidecar of another build of the map: use the grid in the BSP
				ri.Printf(PRINT_WARNING, "Ignoring %s: bad size (%i, expected %i)\n", filename, size, (int)(sizeof(float)) * 6 * worldData->lightGridBounds[0] * worldData->lightGridBounds[1] * worldData->lightGridBounds[2]);
				ri.FS_FreeFile(hdrLightGrid);
				hdrLightGrid = NULL;
			}
		}

		if (hdrLightGrid)
		{
			worldData->hdrLightGrid = (float *)Hunk_Alloc(size, h_low);

			for (i = 0; i < worldData->lightGridBounds[0] * worldData->lightGridBounds[1] * worldData->lightGridBounds[2]; i++)
			{
				worldData->hdrLightGrid[i * 6    ] = hdrLightGrid[i * 6    ];
				worldData->hdrLightGrid[i * 6 + 1] = hdrLightGrid[i * 6 + 1];
				worldData->hdrLightGrid[i * 6 + 2] = hdrLightGrid[i * 6 + 2];
				worldData->hdrLightGrid[i * 6 + 3] = hdrLightGrid[i * 6 + 3];
				worldData->hdrLightGrid[i * 6 + 4] = hdrLightGrid[i * 6 + 4];
				worldData->hdrLightGrid[i * 6 + 5] = hdrLightGrid[i * 6 + 5];
			}
		}

		if (hdrLightGrid)
			ri.FS_FreeFile(hdrLightGrid);
	}
	else
		observations.GridHdrSidecar(worldData->baseName);
}

/*
================
R_LoadLightGridArray

================
*/
void R_LoadLightGridArray( world_t *worldData, lump_t *l ) {
	worldData->numGridArrayElements = worldData->lightGridBounds[0] * worldData->lightGridBounds[1] * worldData->lightGridBounds[2];

	if ( (unsigned)l->filelen != worldData->numGridArrayElements * sizeof(*worldData->lightGridArray) ) {
		Com_Printf (S_COLOR_YELLOW  "WARNING: light grid array mismatch\n" );
		worldData->lightGridData = NULL;
		return;
	}

	worldData->lightGridArray = (unsigned short *)Hunk_Alloc( l->filelen, h_low );
	memcpy( worldData->lightGridArray, (void *)(fileBase + l->fileofs), l->filelen );
}

/*
================
R_LoadEntities
================
*/
void R_LoadEntities( world_t *worldData, lump_t *l ) {
	const char *p;
	char *token, *s;
	char vertexRemapShaderText[] = "vertexremapshader";
	char remapShaderText[] = "remapshader";
	char keyname[MAX_TOKEN_CHARS];
	char value[MAX_TOKEN_CHARS];
	world_t	*w;

	w = worldData;
	w->lightGridSize[0] = 64;
	w->lightGridSize[1] = 64;
	w->lightGridSize[2] = 128;

	tr.distanceCull = 12000;//DEFAULT_DISTANCE_CULL;

	p = (char *)(fileBase + l->fileofs);

	// store for reference by the cgame
	w->entityString = (char *)Hunk_Alloc( l->filelen + 1, h_low );
	Com_Memcpy( w->entityString, p, l->filelen );
	w->entityString[l->filelen] = '\0';
	p = w->entityString;	// the lump itself need not be terminated
	w->entityParsePoint = w->entityString;

#ifdef REND2_SP
	COM_BeginParseSession();
#endif
	token = COM_ParseExt( &p, qtrue );
	if (!*token || *token != '{') {
#ifdef REND2_SP
		COM_EndParseSession();
#endif
		return;
	}

	// only parse the world spawn
	while ( 1 ) {
		// parse key
		token = COM_ParseExt( &p, qtrue );

		if ( !*token || *token == '}' ) {
			break;
		}
		Q_strncpyz(keyname, token, sizeof(keyname));

		// parse value
		token = COM_ParseExt( &p, qtrue );

		if ( !*token || *token == '}' ) {
			break;
		}
		Q_strncpyz(value, token, sizeof(value));

		// check for remapping of shaders for vertex lighting
		s = vertexRemapShaderText;
		if (!Q_strncmp(keyname, s, strlen(s)) ) {
			s = strchr(value, ';');
			if (!s) {
				ri.Printf( PRINT_WARNING, "WARNING: no semi colon in vertexshaderremap '%s'\n", value );
				break;
			}
			*s++ = 0;
			if (r_vertexLight->integer) {
				R_RemapShader(value, s, "0");
			}
			continue;
		}
		// check for remapping of shaders
		s = remapShaderText;
		if (!Q_strncmp(keyname, s, strlen(s)) ) {
			s = strchr(value, ';');
			if (!s) {
				ri.Printf( PRINT_WARNING, "WARNING: no semi colon in shaderremap '%s'\n", value );
				break;
			}
			*s++ = 0;
			R_RemapShader(value, s, "0");
			continue;
		}
 		if (!Q_stricmp(keyname, "distanceCull")) {
			sscanf(value, "%f", &tr.distanceCull );
			continue;
		}
		// check for a different grid size
		if (!Q_stricmp(keyname, "gridsize")) {
			sscanf(value, "%f %f %f", &w->lightGridSize[0], &w->lightGridSize[1], &w->lightGridSize[2] );
			continue;
		}

		// check for auto exposure
		if (!Q_stricmp(keyname, "autoExposureMinMax")) {
			if (sscanf(value, "%f %f", &tr.autoExposureMinMax[0], &tr.autoExposureMinMax[1]) == 2)
				tr.authoredExposureLimits = true;
			continue;
		}

		// check for volumetric fog scale
		if (!Q_stricmp(keyname, "volumetricFogScale")) {
			sscanf(value, "%f", &tr.volumetricFogScale);
			continue;
		}
	}
#ifdef REND2_SP
	COM_EndParseSession();
#endif
}

/*
=================
R_GetEntityToken
=================
*/
qboolean R_GetEntityToken( char *buffer, int size ) {
	char	*s;
	world_t *worldData = &s_worldData;

	if (size == -1)
	{ //force reset
		worldData->entityParsePoint = worldData->entityString;
		return qtrue;
	}

	s = COM_Parse( (const char **)&worldData->entityParsePoint );
	Q_strncpyz( buffer, s, size );
	if ( !worldData->entityParsePoint && !s[0] ) {
		worldData->entityParsePoint = worldData->entityString;
		return qfalse;
	} else {
		return qtrue;
	}
}

#ifndef MAX_SPAWN_VARS
#define MAX_SPAWN_VARS 64
#endif

// derived from G_ParseSpawnVars() in g_spawn.c
static qboolean R_ParseSpawnVars( char *spawnVarChars, int maxSpawnVarChars, int *numSpawnVars, char *spawnVars[MAX_SPAWN_VARS][2] )
{
	char    keyname[MAX_TOKEN_CHARS];
	char	com_token[MAX_TOKEN_CHARS];
	int		numSpawnVarChars = 0;

	*numSpawnVars = 0;

	// parse the opening brace
	if ( !R_GetEntityToken( com_token, sizeof( com_token ) ) ) {
		// end of spawn string
		return qfalse;
	}
	if ( com_token[0] != '{' ) {
		ri.Printf( PRINT_ALL, "R_ParseSpawnVars: found %s when expecting {\n",com_token );
		return qfalse;
	}

	// go through all the key / value pairs
	while ( 1 ) {
		int keyLength, tokenLength;

		// parse key
		if ( !R_GetEntityToken( keyname, sizeof( keyname ) ) ) {
			ri.Printf( PRINT_ALL, "R_ParseSpawnVars: EOF without closing brace\n" );
			return qfalse;
		}

		if ( keyname[0] == '}' ) {
			break;
		}

		// parse value
		if ( !R_GetEntityToken( com_token, sizeof( com_token ) ) ) {
			ri.Printf( PRINT_ALL, "R_ParseSpawnVars: EOF without closing brace\n" );
			return qfalse;
		}

		if ( com_token[0] == '}' ) {
			ri.Printf( PRINT_ALL, "R_ParseSpawnVars: closing brace without data\n" );
			return qfalse;
		}

		if ( *numSpawnVars == MAX_SPAWN_VARS ) {
			ri.Printf( PRINT_ALL, "R_ParseSpawnVars: MAX_SPAWN_VARS\n" );
			return qfalse;
		}

		keyLength = strlen(keyname) + 1;
		tokenLength = strlen(com_token) + 1;

		if (numSpawnVarChars + keyLength + tokenLength > maxSpawnVarChars)
		{
			ri.Printf( PRINT_ALL, "R_ParseSpawnVars: MAX_SPAWN_VAR_CHARS\n" );
			return qfalse;
		}

		strcpy(spawnVarChars + numSpawnVarChars, keyname);
		spawnVars[ *numSpawnVars ][0] = spawnVarChars + numSpawnVarChars;
		numSpawnVarChars += keyLength;

		strcpy(spawnVarChars + numSpawnVarChars, com_token);
		spawnVars[ *numSpawnVars ][1] = spawnVarChars + numSpawnVarChars;
		numSpawnVarChars += tokenLength;

		(*numSpawnVars)++;
	}

	return qtrue;
}

/*
=================
R_LoadEnvironmentJson

cubemaps/<map>/env.json: "Cubemaps" (only with r_cubeMapping or r_diffuseIBL,
as before) and the local fog volumes of the froxel fog, "FogVolumes"
(tr_fogvolume.cpp), read in any case. Both keys are optional.
=================
*/
void R_LoadEnvironmentJson(world_t *world, qboolean cubemaps)
{
	const char *baseName = world->baseName;
	char filename[MAX_QPATH];

	union {
		char *c;
		void *v;
	} buffer;
	char *bufferEnd;

	const char *environmentArrayJson;
	int filelen, i;

	Com_sprintf(filename, sizeof(filename), "cubemaps/%s/env.json", baseName);

	filelen = ri.FS_ReadFile(filename, &buffer.v);
	if (!buffer.c)
		return;
	bufferEnd = buffer.c + filelen;

	if (cubemaps)
		ri.Printf(PRINT_ALL, "Loaded Enviroment JSON: %s\n", filename);

	if (JSON_ValueGetType(buffer.c, bufferEnd) != JSONTYPE_OBJECT)
	{
		ri.Printf(PRINT_ALL, "Bad %s: does not start with a object\n", filename);
		ri.FS_FreeFile(buffer.v);
		return;
	}
	//-----------------------------FOG VOLUMES---------------------------------
	R_LoadFogVolumesJson(world, buffer.c, bufferEnd, filename);
	R_LoadLensWaterEmittersJson(world, buffer.c, bufferEnd, filename);
	R_WaterBodiesLoadJson(world, buffer.c, bufferEnd, filename);

	const char *heightFog = JSON_ObjectGetNamedValue(buffer.c, bufferEnd, "HeightFog");
	if (heightFog && JSON_ValueGetType(heightFog, bufferEnd) == JSONTYPE_OBJECT)
	{
		const char *keys[] = { "base", "opaqueDistance", "falloff", "top" };
		for (int k = 0; k < 4; k++)
		{
			const char *value = JSON_ObjectGetNamedValue(heightFog, bufferEnd, keys[k]);
			if (!value)
				continue;
			char text[64], *end;
			const unsigned int size = JSON_ValueGetString(value, bufferEnd, text, sizeof(text));
			const float number = (float)strtod(text, &end);
			// Reject NaN, infinities, wrong types and values outside the cvar ranges.
			const float lo = k == 0 ? -1e20f : (k == 2 ? 1.0f : 0.0f);
			const float hi = k == 0 ? 1e20f : (k == 1 ? 1000000.0f : 65536.0f);
			if (JSON_ValueGetType(value, bufferEnd) != JSONTYPE_VALUE || !size || size >= sizeof(text) ||
				end == text || *end != '\0' || !(number >= lo && number <= hi))
			{
				ri.Printf(PRINT_WARNING, "%s: invalid HeightFog.%s\n", filename, keys[k]);
				continue;
			}
			world->heightFogSettings[k] = number;
			world->heightFogSettingsMask |= 1 << k;
		}
	}
	else if (heightFog)
		ri.Printf(PRINT_WARNING, "%s: HeightFog must be an object\n", filename);

	if (!cubemaps)
	{
		ri.FS_FreeFile(buffer.v);
		return;
	}
	//-----------------------------CUBEMAPS------------------------------------
	environmentArrayJson = JSON_ObjectGetNamedValue(buffer.c, bufferEnd, "Cubemaps");
	if (!environmentArrayJson)
	{
		// a file with fog volumes only: the cubemap entities are used
		if (!world->numFogVolumes && !heightFog)
			ri.Printf(PRINT_ALL, "Bad %s: no Cubemaps\n", filename);
		ri.FS_FreeFile(buffer.v);
		return;
	}

	if (JSON_ValueGetType(environmentArrayJson, bufferEnd) != JSONTYPE_ARRAY)
	{
		ri.Printf(PRINT_ALL, "Bad %s: Cubemaps not an array\n", filename);
		ri.FS_FreeFile(buffer.v);
		return;
	}

	const int numEntries = JSON_ArrayGetIndex(environmentArrayJson, bufferEnd, NULL, 0);
	tr.numCubemaps = 0;
	if (numEntries <= 0)
	{
		ri.FS_FreeFile(buffer.v);
		return;
	}
	tr.cubemaps = (cubemap_t *)Hunk_Alloc(numEntries * sizeof(*tr.cubemaps), h_low);

	for (i = 0; i < numEntries; i++)
	{
		cubemap_t *cubemap = &tr.cubemaps[tr.numCubemaps];
		const char *cubemapJson, *keyValueJson, *indexes[3] = {};
		int j;

		cubemapJson = JSON_ArrayGetValue(environmentArrayJson, bufferEnd, i);

		keyValueJson = JSON_ObjectGetNamedValue(cubemapJson, bufferEnd, "Name");
		if (!JSON_ValueGetString(keyValueJson, bufferEnd, cubemap->name, MAX_QPATH))
			cubemap->name[0] = '\0';

		keyValueJson = JSON_ObjectGetNamedValue(cubemapJson, bufferEnd, "Position");
		if (!keyValueJson || JSON_ValueGetType(keyValueJson, bufferEnd) != JSONTYPE_ARRAY ||
			JSON_ArrayGetIndex(keyValueJson, bufferEnd, indexes, 3) < 3)
		{
			ri.Printf(PRINT_WARNING, "%s: cubemap %d has no Position, skipped\n", filename, i);
			continue;
		}
		tr.numCubemaps++;
		for (j = 0; j < 3; j++)
			cubemap->origin[j] = JSON_ValueGetFloat(indexes[j], bufferEnd);

		cubemap->parallaxRadius = 1000.0f;
		keyValueJson = JSON_ObjectGetNamedValue(cubemapJson, bufferEnd, "Radius");
		if (keyValueJson)
			cubemap->parallaxRadius = JSON_ValueGetFloat(keyValueJson, bufferEnd);
		keyValueJson = JSON_ObjectGetNamedValue(cubemapJson, bufferEnd, "WaterfallOnly");
		cubemap->waterfallOnly = keyValueJson && JSON_ValueGetInt(keyValueJson, bufferEnd) == 1;
		cubemap->waterSurfaceOnly = false;
	}

	ri.FS_FreeFile(buffer.v);
}

void R_LoadCubemapEntities(const char *cubemapEntityName)
{
	char spawnVarChars[2048];
	int numSpawnVars;
	char *spawnVars[MAX_SPAWN_VARS][2];
	int numCubemaps = 0;

	// count cubemaps
	numCubemaps = 0;
	while(R_ParseSpawnVars(spawnVarChars, sizeof(spawnVarChars), &numSpawnVars, spawnVars))
	{
		int i;

		for (i = 0; i < numSpawnVars; i++)
		{
			if (!Q_stricmp(spawnVars[i][0], "classname") && !Q_stricmp(spawnVars[i][1], cubemapEntityName))
				numCubemaps++;
		}
	}

	if (!numCubemaps)
		return;

	tr.numCubemaps = numCubemaps;
	tr.cubemaps = (cubemap_t *)Hunk_Alloc(tr.numCubemaps * sizeof(*tr.cubemaps), h_low);

	numCubemaps = 0;
	while(R_ParseSpawnVars(spawnVarChars, sizeof(spawnVarChars), &numSpawnVars, spawnVars))
	{
		int i;
		char name[MAX_QPATH];
		qboolean isCubemap = qfalse;
		qboolean originSet = qfalse;
		vec3_t origin;
		float parallaxRadius = 1000.0f;

		name[0] = '\0';
		for (i = 0; i < numSpawnVars; i++)
		{
			if (!Q_stricmp(spawnVars[i][0], "classname") && !Q_stricmp(spawnVars[i][1], cubemapEntityName))
				isCubemap = qtrue;

			if (!Q_stricmp(spawnVars[i][0], "name"))
				Q_strncpyz(name, spawnVars[i][1], MAX_QPATH);

			if (!Q_stricmp(spawnVars[i][0], "origin"))
			{
				sscanf(spawnVars[i][1], "%f %f %f", &origin[0], &origin[1], &origin[2]);
				originSet = qtrue;
			}
			else if (!Q_stricmp(spawnVars[i][0], "radius"))
			{
				sscanf(spawnVars[i][1], "%f", &parallaxRadius);
			}
		}

		if (isCubemap && originSet)
		{
			cubemap_t *cubemap = &tr.cubemaps[numCubemaps];
			Q_strncpyz(cubemap->name, name, MAX_QPATH);
			VectorCopy(origin, cubemap->origin);
			cubemap->parallaxRadius = parallaxRadius;
			cubemap->waterfallOnly = false;
			cubemap->waterSurfaceOnly = false;
			cubemap->image = nullptr;
			numCubemaps++;
		}
	}
	// entities without an origin were counted but not filled in
	tr.numCubemaps = numCubemaps;
}

/*
=================
R_SetHeightFogBase

The automatic fallback base of the froxel height fog follows the lowest floor
of every loaded map: the lowest point of the visible opaque
world surfaces, planar ones only when they face up (floors, not the underside
of platforms). Patches and triangle soups (terrain) count by their bounds.
Falls back to the bottom of the world bounds.
=================
*/
void R_SetHeightFogBase(world_t *worldData)
{
	const bmodel_t *world = &worldData->bmodels[0];
	float height = world->bounds[0][2];
	qboolean found = qfalse;

	for (int i = 0; i < world->numSurfaces; i++)
	{
		const msurface_t *surf = worldData->surfaces + world->firstSurface + i;
		const shader_t *shader = surf->shader;
		if (!shader || shader->isSky || shader->sort > SS_OPAQUE ||
			(shader->surfaceFlags & (SURF_NODRAW | SURF_SKY)))
			continue;
		if (!(surf->cullinfo.type & CULLINFO_BOX))
			continue;
		if ((surf->cullinfo.type & CULLINFO_PLANE) && surf->cullinfo.plane.normal[2] < 0.7f)
			continue;

		if (!found || surf->cullinfo.bounds[0][2] < height)
			height = surf->cullinfo.bounds[0][2];
		found = qtrue;
	}

	worldData->heightFogAutoBase = height;
	ri.Printf(PRINT_DEVELOPER, "Froxel height fog base: %g (%s)\n", height,
		found ? "lowest floor" : "world bounds");
}

static void R_AssignCubemapsToWorldSurfaces(world_t *worldData)
{
	world_t	*w;
	int i;

	w = worldData;
	int bounded = 0, assigned = 0;

	for (i = 0; i < w->numsurfaces; i++)
	{
		msurface_t *surf = &w->surfaces[i];
		vec3_t surfOrigin;

		if (surf->cullinfo.type & CULLINFO_SPHERE)
		{
			VectorCopy(surf->cullinfo.localOrigin, surfOrigin);
		}
		else if (surf->cullinfo.type & CULLINFO_BOX)
		{
			surfOrigin[0] = (surf->cullinfo.bounds[0][0] + surf->cullinfo.bounds[1][0]) * 0.5f;
			surfOrigin[1] = (surf->cullinfo.bounds[0][1] + surf->cullinfo.bounds[1][1]) * 0.5f;
			surfOrigin[2] = (surf->cullinfo.bounds[0][2] + surf->cullinfo.bounds[1][2]) * 0.5f;
		}
		else
		{
			//ri.Printf(PRINT_ALL, "surface %d has no cubemap\n", i);
			continue;
		}

		surf->cubemapIndex = R_CubemapForPoint(surfOrigin);
		++bounded;
		assigned += surf->cubemapIndex != 0;
	}

	// Before merging or material rejection. An index alone says nothing
	// about BRDF weight, screen visibility or even a specular texture.
	if (r_lightScene->integer == 2 && r_lightSceneReflections->integer)
		ri.Printf(PRINT_ALL, "LightScene BSP probes surfaces=%d unbounded=%d unmatched=%d assigned=%d\n",
			w->numsurfaces, w->numsurfaces - bounded, bounded - assigned, assigned);
}



static bool R_GlassProbeVisible(const vec3_t start, const vec3_t end)
{
	trace_t trace = {};
#ifdef REND2_SP
	ri.SV_Trace(&trace, start, vec3_origin, vec3_origin, end, ENTITYNUM_NONE, CONTENTS_SOLID, G2_NOCOLLIDE, 0);
#else
	ri.CM_BoxTrace(&trace, start, end, vec3_origin, vec3_origin, 0, CONTENTS_SOLID, 0);
#endif
	return !trace.startsolid && !trace.allsolid && trace.fraction >= .99f;
}

static void R_CreateGlassReflectionProbes(world_t *world)
{
	tr.glassFirstProbe = tr.numCubemaps;
	tr.glassProbeCount = 0;
	if (!r_glassSurface->integer) return;
	struct Candidate { vec3_t origin; };
	std::vector<Candidate> candidates;
	const int limit = MIN(8, MAX_RUNTIME_CUBEMAPS - tr.numCubemaps);
	for (int i = 0; i < world->numWorldSurfaces && (int)candidates.size() < limit; ++i)
	{
		const msurface_t& surface = world->surfaces[i];
		if (!surface.shader->glassProfile || !(surface.cullinfo.type & CULLINFO_BOX) ||
			!surface.data || (*surface.data != SF_FACE && *surface.data != SF_TRIANGLES))
			continue;
		const auto& mesh = *(const srfBspSurface_t *)surface.data;
		if (!mesh.numVerts) continue;
		vec3_t center, size, normal;
		VectorAdd(surface.cullinfo.bounds[0], surface.cullinfo.bounds[1], center);
		VectorScale(center, .5f, center);
		VectorSubtract(surface.cullinfo.bounds[1], surface.cullinfo.bounds[0], size);
		// Ignore small decorative pieces at map load as well as at draw time.
		if (size[0]*size[1] + size[1]*size[2] + size[0]*size[2] < 4096.0f) continue;
		VectorCopy(mesh.verts[0].normal, normal);
		if (VectorNormalize(normal) < .5f) continue;
		for (float side : { 1.0f, -1.0f })
		{
			if ((int)candidates.size() >= limit) break;
			vec3_t start, end;
			VectorMA(center, 2.0f * side, normal, start);
			VectorMA(center, 48.0f * side, normal, end);
			if (!R_GlassProbeVisible(start,end)) continue;
			bool covered = false;
			for (const Candidate& other : candidates)
			{
				vec3_t delta;
				VectorSubtract(end, other.origin, delta);
				if (VectorLengthSquared(delta) > 192.0f*192.0f) continue;
				if (R_GlassProbeVisible(end,other.origin)) { covered = true; break; }
			}
			if (covered) continue;
			Candidate candidate;
			VectorCopy(end, candidate.origin);
			candidates.push_back(candidate);
		}
	}
	if (candidates.empty()) return;
	cubemap_t *probes = (cubemap_t *)Hunk_Alloc((tr.numCubemaps + candidates.size()) * sizeof(cubemap_t), h_low);
	if (tr.numCubemaps) memcpy(probes, tr.cubemaps, tr.numCubemaps * sizeof(cubemap_t));
	for (size_t i = 0; i < candidates.size(); ++i)
	{
		cubemap_t& probe = probes[tr.numCubemaps + i];
		Com_Memset(&probe, 0, sizeof(probe));
		Com_sprintf(probe.name, sizeof(probe.name), "Glass %d", (int)i);
		VectorCopy(candidates[i].origin, probe.origin);
		probe.parallaxRadius = 384.0f;
		probe.glassOnly = true;
		ri.Printf(PRINT_ALL, "Glass reflection probe %d at %.0f %.0f %.0f\n",
			tr.numCubemaps + (int)i + 1, probe.origin[0], probe.origin[1], probe.origin[2]);
	}
	tr.cubemaps = probes;
	tr.glassProbeCount = (int)candidates.size();
	tr.numCubemaps += tr.glassProbeCount;
}

bool R_RoomProbeSupported()
{
	if (r_lightScene->integer != 2 || !r_lightSceneReflections->integer ||
		!r_cubeMapping->integer || !r_hdr->integer || !r_linearLighting->integer)
		return false;
	GLint fragment = 0, combined = 0;
	qglGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &fragment);
	qglGetIntegerv(GL_MAX_COMBINED_TEXTURE_IMAGE_UNITS, &combined);
	return fragment >= 32 && combined > TB_ROOM_CUBE;
}

// Pilot boxes measured against the solid world brushes of these exact BSPs.
// The anchor sits 56 units above the receiver. Keep the room probe separate
// from tr.cubemaps so it cannot affect merge keys, diffuse or special probes.
static void R_PrepareRoomProbe(const LightScene::Attempt &scene)
{
	tr.roomProbe = {};
	tr.roomShader = R_RoomProbeSupported();
	if (r_lightScene->integer == 2 && r_lightSceneReflections->integer)
		ri.Printf(PRINT_ALL, "LightScene room support=%d validated=%d linear=%d probes=%d\n",
			tr.roomShader, bool(scene.view), tr.linearLight, tr.numCubemaps);
	if (!tr.roomShader || !scene.view || !tr.linearLight || !tr.numCubemaps ||
		tr.numCubemaps >= MAX_RUNTIME_CUBEMAPS)
		return;

	struct Room { const char *sha; vec3_t origin; float halfWidth; };
	static const Room rooms[] = {
		// hoth3, t2_rogue, vjun3, taspir1
		{ "821e6413f10e1e4aca7b6a5fd1bc57a6731bce5d9075cb0175208915cee5cb32", {7752,-1076,308}, 144 },
		{ "f99457555d9119591e006b775cf1af22d6fc53b2f1ac39f548eb15e050af201e", {-68,196,-520}, 192 },
		{ "b64d53773082a5b4abe773b0857803accab9ec1b430996398692c9f0ef256181", {-9348,252,3776}, 136 },
		{ "42e022cc643416a6687c7cf2596b7f0d4353f0a072b958c224281790e1cfe263", {-768,-704,696}, 152 }
	};
	for (const Room &room : rooms)
		if (scene.world.bspSha256 == room.sha)
		{
			VectorCopy(room.origin, tr.roomProbe.origin);
			tr.roomProbe.parallaxRadius = room.halfWidth;
			return;
		}
}

static bool R_CaptureCubemap(const cubemap_t& probe, bool bounce)
{
	if (probe.glassOnly && bounce)
		return false;
	if (probe.waterSurfaceOnly)
		return r_waterBodyOptics->integer && r_waterSurface->integer && r_cubeMapping->integer && !bounce;
	if (probe.waterfallOnly)
		return r_waterfall->integer && r_waterfallEnvironmentReflection->integer && r_cubeMapping->integer && !bounce;
	return true;
}

static bool R_CaptureDiffuseCubemap(const cubemap_t& probe)
{
	return r_diffuseIBL->integer && !probe.glassOnly && !probe.waterfallOnly && !probe.waterSurfaceOnly;
}

namespace
{
constexpr uint32_t BakedCubemapMagic = 0x42433252; // R2CB
constexpr uint32_t BakedCubemapVersion = 1;
constexpr size_t ProbeTexelBytes = 4 * sizeof(uint16_t);

struct BakedCubemapHeader
{
	uint32_t magic, version;
	uint64_t key, payloadHash;
};
static_assert(sizeof(BakedCubemapHeader) == 24, "Baked cubemap header layout");

struct BakedProbe
{
	cubemap_t *probe;
	int index;
	bool specular, diffuse;
};

uint64_t CubemapHash(uint64_t hash, const void *data, size_t size)
{
	const auto *bytes = static_cast<const byte *>(data);
	for (size_t i = 0; i < size; ++i)
		hash = (hash ^ bytes[i]) * 1099511628211ull;
	return hash;
}

uint64_t CubemapHashFile(uint64_t hash, const char *path)
{
	void *data = nullptr;
	const long size = ri.FS_ReadFile(path, &data);
	hash = CubemapHash(hash, &size, sizeof(size));
	if (data)
	{
		if (size > 0)
			hash = CubemapHash(hash, data, size);
		ri.FS_FreeFile(data);
	}
	return hash;
}

// This is an authored asset for a fixed material set. The BSP, sidecars,
// probe layout and renderer configuration still have to match the bake.
uint64_t BakedCubemapKey(const cvar_t *mode, const std::vector<BakedProbe>& probes)
{
	const std::string settings = R_RendererCvarSnapshot(mode);
	uint64_t hash = CubemapHash(14695981039346656037ull, settings.data(), settings.size());
	const int layout[] = { CUBE_MAP_SIZE, CUBE_MAP_ROUGHNESS_MIPS, DIFFUSE_IRRADIANCE_SIZE, tr.numCubemaps };
	hash = CubemapHash(hash, layout, sizeof(layout));
	hash = CubemapHashFile(hash, tr.world->name);
	hash = CubemapHashFile(hash, va("cubemaps/%s/env.json", tr.world->baseName));
	hash = CubemapHashFile(hash, va("maps/%s.lightscene.json", tr.world->baseName));
	hash = CubemapHashFile(hash, va("maps/%s.arealights.json", tr.world->baseName));
	for (const BakedProbe& entry : probes)
	{
		const int flags[] = { entry.index, entry.specular, entry.diffuse };
		hash = CubemapHash(hash, flags, sizeof(flags));
		hash = CubemapHash(hash, entry.probe->origin, sizeof(entry.probe->origin));
		hash = CubemapHash(hash, &entry.probe->parallaxRadius, sizeof(entry.probe->parallaxRadius));
	}
	return hash;
}

size_t BakedCubeBytes(int size, int levels)
{
	size_t bytes = 0;
	for (int level = 0; level < levels; ++level, size /= 2)
		bytes += size * size * 6 * ProbeTexelBytes;
	return bytes;
}

// Renderer-owned textures are allocated with the same flags, dimensions
// and formats as the live convolution path. Faces keep OpenGL ordering.
void TransferBakedCube(image_t *image, int levels, byte *&pixels, bool upload)
{
	GL_Bind(image);
	for (int level = 0, size = image->width; level < levels; ++level, size /= 2)
	{
		for (int face = 0; face < 6; ++face)
		{
			const GLenum target = GL_TEXTURE_CUBE_MAP_POSITIVE_X + face;
			if (upload)
				qglTexSubImage2D(target, level, 0, 0, size, size, GL_RGBA, GL_HALF_FLOAT, pixels);
			else
				qglGetTexImage(target, level, GL_RGBA, GL_HALF_FLOAT, pixels);
			pixels += size * size * ProbeTexelBytes;
		}
	}
}

void TransferBakedProbes(const std::vector<BakedProbe>& probes, byte *pixels, bool upload)
{
	const int previousUnit = glState.currenttmu;
	GLint packBuffer = 0, unpackBuffer = 0;
	qglGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING, &packBuffer);
	qglGetIntegerv(GL_PIXEL_UNPACK_BUFFER_BINDING, &unpackBuffer);
	qglBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
	qglBindBuffer(GL_PIXEL_UNPACK_BUFFER, 0);

	const int cubeFlags = IMGFLAG_NO_COMPRESSION | IMGFLAG_CLAMPTOEDGE | IMGFLAG_CUBEMAP;
	std::array<uint16_t, MAX_RUNTIME_CUBEMAPS * 4> averages = {};
	if (!upload && tr.probeAverageImage)
	{
		GL_Bind(tr.probeAverageImage);
		qglGetTexImage(GL_TEXTURE_2D, 0, GL_RGBA, GL_HALF_FLOAT, averages.data());
	}
	for (const BakedProbe& entry : probes)
	{
		cubemap_t& probe = *entry.probe;
		if (entry.specular)
		{
			if (upload)
				probe.image = R_CreateImage(va("*cubeMap%d", entry.index), nullptr,
					CUBE_MAP_SIZE, CUBE_MAP_SIZE, IMGTYPE_COLORALPHA, cubeFlags | IMGFLAG_MIPMAP, GL_RGBA16F);
			TransferBakedCube(probe.image, CUBE_MAP_ROUGHNESS_MIPS + 1, pixels, upload);
		}
		if (entry.diffuse)
		{
			if (upload)
				probe.diffuseIrradianceImage = R_CreateImage(va("*diffuseIrradiance%d", entry.index), nullptr,
					DIFFUSE_IRRADIANCE_SIZE, DIFFUSE_IRRADIANCE_SIZE, IMGTYPE_COLORALPHA, cubeFlags, GL_RGBA16F);
			TransferBakedCube(probe.diffuseIrradianceImage, 1, pixels, upload);
			if (upload)
			{
				GL_Bind(tr.probeAverageImage);
				qglTexSubImage2D(GL_TEXTURE_2D, 0, entry.index, 0, 1, 1, GL_RGBA, GL_HALF_FLOAT, pixels);
			}
			else
				memcpy(pixels, averages.data() + entry.index * 4, ProbeTexelBytes);
			pixels += ProbeTexelBytes;
		}
	}
	qglBindBuffer(GL_PIXEL_PACK_BUFFER, packBuffer);
	qglBindBuffer(GL_PIXEL_UNPACK_BUFFER, unpackBuffer);
	GL_SelectTexture(previousUnit);
}
} // namespace

static void R_RenderAllCubemaps();

static bool R_UseBakedCubemaps(const cvar_t *mode)
{
	if (!mode->integer)
		return false;
	if (!tr.linearLight || !r_hdr->integer || r_cubeMappingBounces->integer)
	{
		ri.Printf(PRINT_WARNING, "Baked cubemaps require linear HDR and zero additional bounces\n");
		return false;
	}

	std::vector<BakedProbe> probes;
	for (int i = 0; i < std::min(tr.numCubemaps, MAX_RUNTIME_CUBEMAPS); ++i)
	{
		cubemap_t& probe = tr.cubemaps[i];
		if (R_CaptureCubemap(probe, false))
			probes.push_back({&probe, i, r_cubeMapping->integer != 0 || probe.glassOnly,
				R_CaptureDiffuseCubemap(probe)});
	}
	if (tr.roomProbe.parallaxRadius > 0)
		probes.push_back({&tr.roomProbe, tr.numCubemaps, true, false});

	size_t payloadSize = 0;
	for (const BakedProbe& entry : probes)
	{
		if (entry.specular)
			payloadSize += BakedCubeBytes(CUBE_MAP_SIZE, CUBE_MAP_ROUGHNESS_MIPS + 1);
		if (entry.diffuse)
			payloadSize += BakedCubeBytes(DIFFUSE_IRRADIANCE_SIZE, 1) + ProbeTexelBytes;
	}
	if (!payloadSize)
		return false;

	const uint64_t key = BakedCubemapKey(mode, probes);
	char path[MAX_QPATH];
	Com_sprintf(path, sizeof(path), "cubemaps/%s/baked.r2cube", tr.world->baseName);
	const int size = static_cast<int>(sizeof(BakedCubemapHeader) + payloadSize);

	if (mode->integer == 2)
	{
		R_RenderAllCubemaps();
		std::vector<byte> data(size);
		byte *payload = data.data() + sizeof(BakedCubemapHeader);
		TransferBakedProbes(probes, payload, false);
		const BakedCubemapHeader header = { BakedCubemapMagic, BakedCubemapVersion, key,
			CubemapHash(key, payload, payloadSize) };
		memcpy(data.data(), &header, sizeof(header));
		const fileHandle_t file = ri.FS_FOpenFileWrite(path, qtrue);
		if (file)
		{
			const bool written = ri.FS_Write(data.data(), size, file) == size;
			ri.FS_FCloseFile(file);
			if (written)
			{
				ri.Printf(PRINT_ALL, "Baked cubemaps: wrote %s (%d probes, %d bytes)\n",
					path, static_cast<int>(probes.size()), size);
				return true;
			}
		}
		ri.Printf(PRINT_WARNING, "Baked cubemaps: could not write %s\n", path);
		return true; // the live textures are already available
	}

	fileHandle_t file = 0;
	const long fileSize = ri.FS_FOpenFileRead(path, &file, qtrue);
	if (!file)
		return false;
	std::vector<byte> data(fileSize == size ? size : 0);
	const bool read = fileSize == size && ri.FS_Read(data.data(), size, file) == size;
	ri.FS_FCloseFile(file);
	BakedCubemapHeader header = {};
	if (read)
		memcpy(&header, data.data(), sizeof(header));
	if (!read || header.magic != BakedCubemapMagic || header.version != BakedCubemapVersion ||
		header.key != key || header.payloadHash != CubemapHash(key, data.data() + sizeof(header), payloadSize))
	{
		ri.Printf(PRINT_WARNING, "Baked cubemaps: %s does not match the map, settings or payload\n", path);
		return false;
	}

	R_IssuePendingRenderCommands();
	byte *payload = data.data() + sizeof(header);
	TransferBakedProbes(probes, payload, true);
	if (mode->integer == 3)
	{
		std::vector<byte> check(payloadSize);
		TransferBakedProbes(probes, check.data(), false);
		if (memcmp(check.data(), payload, payloadSize) != 0)
			ri.Error(ERR_DROP, "Baked cubemap GPU readback mismatch: %s", path);
		ri.Printf(PRINT_ALL, "Baked cubemaps: verified %d bytes by GPU readback\n", static_cast<int>(payloadSize));
	}
	ri.Printf(PRINT_ALL, "Baked cubemaps: loaded %s (%d probes, %d bytes)\n",
		path, static_cast<int>(probes.size()), size);
	return true;
}

static void R_RenderAllCubemaps()
{
	const bool profile = R_LoadProfileEnabled();
	long long facesUs = 0, convolveUs = 0;
	int renderedProbes = 0;
	R_IssuePendingRenderCommands();
	R_InitNextFrame();

	const int lastBounce = r_cubeMapping->integer ? r_cubeMappingBounces->integer : 0;
	for (int k = 0; k <= lastBounce; k++)
	{
		bool bounce = k != 0;
		// Limit number of Cubemaps per map
		int maxCubemaps = MIN(tr.numCubemaps, MAX_RUNTIME_CUBEMAPS);
		for (int i = 0; i < maxCubemaps; i++)
		{
			if (!R_CaptureCubemap(tr.cubemaps[i], bounce))
				continue;
			const auto facesStart = std::chrono::steady_clock::now();
			for (int j = 0; j < 6; j++)
			{
				GLimp_PumpLoadingEvents();
				R_RenderCubemapSide(tr.cubemaps[i], i, j, bounce);
			}
			if (profile) facesUs += std::chrono::duration_cast<std::chrono::microseconds>(
				std::chrono::steady_clock::now() - facesStart).count();

			const auto convolveStart = std::chrono::steady_clock::now();
			R_AddConvolveCubemapCmd(&tr.cubemaps[i], i,
				(r_cubeMapping->integer || tr.cubemaps[i].glassOnly) ? qtrue : qfalse,
				(R_CaptureDiffuseCubemap(tr.cubemaps[i]) && k == lastBounce) ? qtrue : qfalse);
			R_IssuePendingRenderCommands();
			if (profile) {
				convolveUs += std::chrono::duration_cast<std::chrono::microseconds>(
					std::chrono::steady_clock::now() - convolveStart).count();
				++renderedProbes;
			}
		}
	}
	if (tr.roomProbe.parallaxRadius > 0)
	{
		const int start = ri.Milliseconds();
		for (int side = 0; side < 6; ++side)
		{
			GLimp_PumpLoadingEvents();
			R_RenderCubemapSide(tr.roomProbe, tr.numCubemaps, side, false);
		}
		R_AddConvolveCubemapCmd(&tr.roomProbe, tr.numCubemaps, qtrue, qfalse);
		R_IssuePendingRenderCommands();
		ri.Printf(PRINT_ALL, "LightScene room probe ready=%d capture=%d ms\n",
			tr.roomProbe.image != nullptr, ri.Milliseconds() - start);
	}
	if (profile)
		ri.Printf(PRINT_ALL, "[map load] cubemap probes: %d renders over %d passes, faces %lld ms, convolve/flush %lld ms\n",
			renderedProbes, lastBounce + 1, facesUs / 1000, convolveUs / 1000);
}


void R_LoadWeatherZones(world_t *worldData, lump_t *brushesLump, lump_t *sidesLump)
{
	dbrush_t 	*brushes;
	dbrushside_t	*sides;
	int			brushesCount;

	brushes = (dbrush_t *)(fileBase + brushesLump->fileofs);
	if (brushesLump->filelen % sizeof(*brushes)) {
		ri.Error(ERR_DROP, "LoadMap: funny lump size in %s", worldData->name);
	}
	brushesCount = brushesLump->filelen / sizeof(*brushes);

	sides = (dbrushside_t *)(fileBase + sidesLump->fileofs);
	if (sidesLump->filelen % sizeof(*sides)) {
		ri.Error(ERR_DROP, "LoadMap: funny lump size in %s", worldData->name);
	}

	const int sidesCount = sidesLump->filelen / sizeof(*sides);
	bool warnedMixed = false;

	tr.weatherSystem->weatherBrushType = WEATHER_BRUSHES_NONE;

	for (int i = 0; i < brushesCount; i++, brushes++) {
		if ((unsigned)brushes->shaderNum >= (unsigned)worldData->numShaders)
			continue;
		dshader_t *currentShader = worldData->shaders + brushes->shaderNum;
		int contents = currentShader->contentFlags;
		if (!(contents & CONTENTS_INSIDE || contents & CONTENTS_OUTSIDE))
			continue;

		weatherBrushType_t currentBrushType = contents & CONTENTS_OUTSIDE ? WEATHER_BRUSHES_OUTSIDE : WEATHER_BRUSHES_INSIDE;
		if (tr.weatherSystem->weatherBrushType == WEATHER_BRUSHES_NONE)
			tr.weatherSystem->weatherBrushType = currentBrushType;

		if (tr.weatherSystem->weatherBrushType != currentBrushType)
		{
			// the first kind decides what the brushes mean
			if (!warnedMixed)
				ri.Printf(PRINT_WARNING, "Weather: both inside and outside brushes in %s, using the first kind\n", worldData->name);
			warnedMixed = true;
			continue;
		}

		vec4_t planes[64];
		if (brushes->numSides <= 0 || brushes->numSides > (int)ARRAY_LEN(planes) ||
			brushes->firstSide < 0 || brushes->firstSide > sidesCount - brushes->numSides)
		{
			ri.Printf(PRINT_WARNING, "Weather: brush %d of %s has %d sides, skipped\n", i, worldData->name, brushes->numSides);
			continue;
		}
		for (int j = 0; j < brushes->numSides; j++)
		{
			int currentSideIndex = brushes->firstSide + j;
			int currentPlaneIndex = sides[currentSideIndex].planeNum;
			planes[j][0] = worldData->planes[currentPlaneIndex].normal[0];
			planes[j][1] = worldData->planes[currentPlaneIndex].normal[1];
			planes[j][2] = worldData->planes[currentPlaneIndex].normal[2];
			planes[j][3] = worldData->planes[currentPlaneIndex].dist;
		}

		R_AddWeatherBrush((uint8_t)brushes->numSides, planes);
	}
}


/*
=================
R_MergeLeafSurfaces

Merges surfaces that share a common leaf
=================
*/
static void R_MergeLeafSurfaces(world_t *worldData)
{
	int i, j, k;
	int numWorldSurfaces;
	int mergedSurfIndex;
	int numMergedSurfaces;
	int numUnmergedSurfaces;
	VBO_t *vbo;

	msurface_t *mergedSurf;

	glIndex_t *iboIndexes, *outIboIndexes;
	int numIboIndexes;

	int startTime, endTime;

	startTime = ri.Milliseconds();

	numWorldSurfaces = worldData->numWorldSurfaces;

	// use viewcount to keep track of mergers
	for (i = 0; i < numWorldSurfaces; i++)
	{
		worldData->surfacesViewCount[i] = -1;
	}

	// mark matching surfaces
	for (i = 0; i < worldData->numnodes - worldData->numDecisionNodes; i++)
	{
		mnode_t *leaf = worldData->nodes + worldData->numDecisionNodes + i;

		for (j = 0; j < leaf->nummarksurfaces; j++)
		{
			msurface_t *surf1;
			shader_t *shader1;
			int fogIndex1;
			int cubemapIndex1;
			int surfNum1;

			surfNum1 = *(worldData->marksurfaces + leaf->firstmarksurface + j);
			if (R_FogBeamUniqueSurface(worldData, surfNum1))
				continue;

			if (worldData->surfacesViewCount[surfNum1] != -1)
				continue;

			surf1 = worldData->surfaces + surfNum1;

			if ((*surf1->data != SF_GRID) &&
				(*surf1->data != SF_TRIANGLES) &&
				(*surf1->data != SF_FACE))
			{
				continue;
			}

			shader1 = surf1->shader;
#ifdef REND2_SP
			const int shaftGroup = R_FogAtmosphereBspGroup(worldData, surfNum1);
#endif

			if(shader1->isSky)
				continue;

			// silhouette POM: drawn one by one (shell or base)
			if(surf1->pomShell)
				continue;

			if(shader1->isPortal)
				continue;

			if(ShaderRequiresCPUDeforms(shader1))
				continue;
			if (r_waterGeometry->integer && (surf1->waterKey & WATERKEY_INTERFACE))
				continue;

			fogIndex1 = surf1->fogIndex;
			cubemapIndex1 = surf1->cubemapIndex;

			worldData->surfacesViewCount[surfNum1] = surfNum1;

			for (k = j + 1; k < leaf->nummarksurfaces; k++)
			{
				msurface_t *surf2;
				shader_t *shader2;
				int fogIndex2;
				int cubemapIndex2;
				int surfNum2;

				surfNum2 = *(worldData->marksurfaces + leaf->firstmarksurface + k);
				if (R_FogBeamUniqueSurface(worldData, surfNum2))
					continue;

				if (worldData->surfacesViewCount[surfNum2] != -1)
					continue;

				surf2 = worldData->surfaces + surfNum2;

				if ((*surf2->data != SF_GRID) &&
					(*surf2->data != SF_TRIANGLES) &&
					(*surf2->data != SF_FACE))
					continue;

				shader2 = surf2->shader;

				if (shader1 != shader2 || surf1->waterKey != surf2->waterKey)
					continue;
#ifdef REND2_SP
				if (shaftGroup != R_FogAtmosphereBspGroup(worldData, surfNum2))
					continue;
#endif

				if (surf2->pomShell)
					continue;

				fogIndex2 = surf2->fogIndex;

				if (fogIndex1 != fogIndex2)
					continue;

				cubemapIndex2 = surf2->cubemapIndex;

				if (cubemapIndex1 != cubemapIndex2)
					continue;

				worldData->surfacesViewCount[surfNum2] = surfNum1;
			}
		}
	}

	// don't add surfaces that don't merge to any others to the merged list
	for (i = 0; i < numWorldSurfaces; i++)
	{
		qboolean merges = qfalse;

		if (worldData->surfacesViewCount[i] != i)
			continue;

		for (j = 0; j < numWorldSurfaces; j++)
		{
			if (j == i)
				continue;

			if (worldData->surfacesViewCount[j] == i)
			{
				merges = qtrue;
				break;
			}
		}

		if (!merges)
			worldData->surfacesViewCount[i] = -1;
	}

	// count merged/unmerged surfaces
	numMergedSurfaces = 0;
	numUnmergedSurfaces = 0;
	for (i = 0; i < numWorldSurfaces; i++)
	{
		if (worldData->surfacesViewCount[i] == i)
		{
			numMergedSurfaces++;
		}
		else if (worldData->surfacesViewCount[i] == -1)
		{
			numUnmergedSurfaces++;
		}
	}

	// Allocate merged surfaces
	worldData->mergedSurfaces =
		(msurface_t *)Hunk_Alloc(
			sizeof(*worldData->mergedSurfaces) * numMergedSurfaces, h_low);
	worldData->mergedSurfacesViewCount =
		(int *)Hunk_Alloc(
			sizeof(*worldData->mergedSurfacesViewCount) * numMergedSurfaces, h_low);
	worldData->mergedSurfacesDlightBits =
		(int *)Hunk_Alloc(
			sizeof(*worldData->mergedSurfacesDlightBits) * numMergedSurfaces, h_low);
	worldData->mergedSurfacesPshadowBits =
		(int *)Hunk_Alloc(
			sizeof(*worldData->mergedSurfacesPshadowBits) * numMergedSurfaces, h_low);
	worldData->numMergedSurfaces = numMergedSurfaces;

	// view surfaces are like mark surfaces, except negative ones represent merged surfaces
	// -1 represents 0, -2 represents 1, and so on
	worldData->viewSurfaces =
		(int *)Hunk_Alloc(
			sizeof(*worldData->viewSurfaces) * worldData->nummarksurfaces, h_low);

	// copy view surfaces into mark surfaces
	for (i = 0; i < worldData->nummarksurfaces; i++)
	{
		worldData->viewSurfaces[i] = worldData->marksurfaces[i];
	}

	// need to be synched here
	R_IssuePendingRenderCommands();

	// actually merge surfaces
	numIboIndexes = 0;
	mergedSurfIndex = 0;
	mergedSurf = worldData->mergedSurfaces;
	for (i = 0; i < numWorldSurfaces; i++)
	{
		msurface_t *surf1;

		vec3_t bounds[2];

		int numSurfsToMerge;
		int numIndexes;
		int numVerts;
		int firstIndex;

		srfBspSurface_t *vboSurf;

		if (worldData->surfacesViewCount[i] != i)
			continue;

		surf1 = worldData->surfaces + i;

		// retrieve vbo
		vbo = ((srfBspSurface_t *)(surf1->data))->vbo;

		// count verts, indexes, and surfaces
		numSurfsToMerge = 0;
		numIndexes = 0;
		numVerts = 0;
		for (j = i; j < numWorldSurfaces; j++)
		{
			msurface_t *surf2;
			srfBspSurface_t *bspSurf;

			if (worldData->surfacesViewCount[j] != i)
				continue;

			surf2 = worldData->surfaces + j;

			bspSurf = (srfBspSurface_t *) surf2->data;
			numIndexes += bspSurf->numIndexes;
			numVerts += bspSurf->numVerts;
			numSurfsToMerge++;
		}

		if (numVerts == 0 || numIndexes == 0 || numSurfsToMerge < 2)
		{
			continue;
		}

		// create ibo
		numIboIndexes = 0;

		// allocate indexes
   		iboIndexes = outIboIndexes = (glIndex_t*)Z_Malloc(numIndexes * sizeof(*outIboIndexes), TAG_BSP);

		// Merge surfaces (indexes) and calculate bounds
		ClearBounds(bounds[0], bounds[1]);
		firstIndex = numIboIndexes;
		for (j = i; j < numWorldSurfaces; j++)
		{
			msurface_t *surf2;
			srfBspSurface_t *bspSurf;

			if (worldData->surfacesViewCount[j] != i)
				continue;

			surf2 = worldData->surfaces + j;

			AddPointToBounds(surf2->cullinfo.bounds[0], bounds[0], bounds[1]);
			AddPointToBounds(surf2->cullinfo.bounds[1], bounds[0], bounds[1]);

			bspSurf = (srfBspSurface_t *) surf2->data;
			for (k = 0; k < bspSurf->numIndexes; k++)
			{
				*outIboIndexes++ = bspSurf->indexes[k] + bspSurf->firstVert;
				numIboIndexes++;
			}
		}

		vboSurf = (srfBspSurface_t *)Hunk_Alloc(sizeof(*vboSurf), h_low);
		memset(vboSurf, 0, sizeof(*vboSurf));
		vboSurf->surfaceType = SF_VBO_MESH;

		vboSurf->vbo = vbo;

		vboSurf->numIndexes = numIndexes;
		vboSurf->numVerts = numVerts;
		vboSurf->firstIndex = firstIndex;

		vboSurf->minIndex = *(iboIndexes + firstIndex);
		vboSurf->maxIndex = *(iboIndexes + firstIndex);

		for (j = 0; j < numIndexes; j++)
		{
			vboSurf->minIndex = MIN(vboSurf->minIndex, *(iboIndexes + firstIndex + j));
			vboSurf->maxIndex = MAX(vboSurf->maxIndex, *(iboIndexes + firstIndex + j));
		}

		VectorCopy(bounds[0], vboSurf->cullBounds[0]);
		VectorCopy(bounds[1], vboSurf->cullBounds[1]);

		VectorCopy(bounds[0], mergedSurf->cullinfo.bounds[0]);
		VectorCopy(bounds[1], mergedSurf->cullinfo.bounds[1]);

		mergedSurf->cullinfo.type = CULLINFO_BOX;
		mergedSurf->data          = (surfaceType_t *)vboSurf;
#ifdef REND2_SP
		R_FogAtmosphereAddMergedShaftSurface(worldData, i, mergedSurf->data);
#endif
		mergedSurf->fogIndex      = surf1->fogIndex;
		mergedSurf->cubemapIndex  = surf1->cubemapIndex;
		mergedSurf->shader        = surf1->shader;
		mergedSurf->waterKey      = surf1->waterKey;

		vboSurf->ibo = R_CreateIBO(
			(byte *)iboIndexes,
			numIboIndexes * sizeof(glIndex_t),
			VBO_USAGE_STATIC,
			va("Merged_%i", i) );

   		Z_Free(iboIndexes);

		// redirect view surfaces to this surf
		for (j = 0; j < numWorldSurfaces; j++)
		{
			if (worldData->surfacesViewCount[j] != i)
				continue;

			for (k = 0; k < worldData->nummarksurfaces; k++)
			{
				int *mark = worldData->marksurfaces + k;
				int *view = worldData->viewSurfaces + k;

				if (*mark == j)
					*view = -(mergedSurfIndex + 1);
			}
		}

		mergedSurfIndex++;
		mergedSurf++;
	}

	endTime = ri.Milliseconds();

	ri.Printf(PRINT_ALL, "Processed %d surfaces into %d merged, %d unmerged in %5.2f seconds\n",
		numWorldSurfaces, numMergedSurfaces, numUnmergedSurfaces, (endTime - startTime) / 1000.0f);

	// reset viewcounts
	for (i = 0; i < numWorldSurfaces; i++)
	{
		worldData->surfacesViewCount[i] = -1;
	}
	R_WaterUpdateMergedSurfaces(worldData);
}


static void R_CalcVertexLightDirs( world_t *worldData )
{
	int i, k;
	msurface_t *surface;

	for(k = 0, surface = &worldData->surfaces[0]; k < worldData->numsurfaces /* worldData->numWorldSurfaces */; k++, surface++)
	{
		srfBspSurface_t *bspSurf = (srfBspSurface_t *) surface->data;

		switch(bspSurf->surfaceType)
		{
			case SF_FACE:
			case SF_GRID:
			case SF_TRIANGLES:
				for(i = 0; i < bspSurf->numVerts; i++)
					R_LightDirForPoint(
							bspSurf->verts[i].xyz,
							bspSurf->verts[i].lightdir,
							bspSurf->verts[i].normal,
							worldData );

				break;

			default:
				break;
		}
	}
}

// Four RGBA32F texels, shared by instanced attributes and the GPU list path.
struct sprite_t
{
	vec4_t position;
	vec4_t normal;
	vec4_t color;
	vec2_t widthHeight;
	vec2_t skew;
};
static_assert(sizeof(sprite_t) == 64, "Surface sprite GPU record layout");

static uint32_t UpdateHash( const char *text, uint32_t hash )
{
	for ( int i = 0; text[i]; ++i )
	{
		char letter = tolower((unsigned char)text[i]);
		if (letter == '.') break;				// don't include extension
		if (letter == '\\') letter = '/';		// damn path names
		if (letter == PATH_SEP) letter = '/';		// damn path names

		hash += (uint32_t)(letter)*(i+119);
	}

	return (hash ^ (hash >> 10) ^ (hash >> 20));
}

static uint32_t R_CountSurfaceSprites(
	const srfBspSurface_t *bspSurf,
	float density,
	const shaderStage_t *stage)
{
	uint32_t numStageSprites = 0;

	const srfVert_t *verts = bspSurf->verts;
	const glIndex_t *indexes = bspSurf->indexes;

	for (int i = 0, numIndexes = bspSurf->numIndexes; i < numIndexes; i += 3)
	{
		const srfVert_t *v0 = verts + indexes[i + 0];
		const srfVert_t *v1 = verts + indexes[i + 1];
		const srfVert_t *v2 = verts + indexes[i + 2];

		vec3_t p0, p1, p2;
		VectorCopy(v0->xyz, p0);
		VectorCopy(v1->xyz, p1);
		VectorCopy(v2->xyz, p2);

		const vec2_t p01 = { p1[0] - p0[0], p1[1] - p0[1] };
		const vec2_t p02 = { p2[0] - p0[0], p2[1] - p0[1] };

		const float zarea = std::fabs(p02[0] * p01[1] - p02[1] * p01[0]);
		if (zarea <= 1.0)
		{
			// Triangle's area is too small to consider.
			continue;
		}

		const float step = density * Q_rsqrt(zarea);
		for (float a = 0.0f; a < 1.0f; a += step)
		{
			for (float b = 0.0f, bend = (1.0f - a); b < bend; b += step)
			{
				numStageSprites += 1;
			}
		}
	}
	return numStageSprites;
}

static int R_CreateSurfaceSpritesVertexData(
	const srfBspSurface_t *bspSurf,
	float density,
	const shaderStage_t *stage,
	std::vector<sprite_t> *sprites)
{
	const srfVert_t *verts = bspSurf->verts;
	const glIndex_t *indexes = bspSurf->indexes;

#if 0
	vec4_t color = { 1.0f, 1.0f, 1.0f, 1.0f };
	if (stage->rgbGen == CGEN_CONST)
	{
		color[0] = stage->constantColor[0];
		color[1] = stage->constantColor[1];
		color[2] = stage->constantColor[2];
	}
	bool vertexLit = (
		stage->rgbGen == CGEN_VERTEX ||
		stage->rgbGen == CGEN_EXACT_VERTEX ||
		stage->rgbGen == CGEN_VERTEX_LIT ||
		stage->rgbGen == CGEN_EXACT_VERTEX_LIT);
#else
	// Vanilla behaviour is always: color by vertex color of the emitting surface
	// even just the blue component used for all three color channels to be exact
	// in pseudo code: outVert.rgb = inVert.bbb;
	bool vertexLit = true;
	vec4_t color = { 1.0f, 1.0f, 1.0f, 1.0f };
#endif

	int numSprites = 0;
	for ( int i = 0, numIndexes = bspSurf->numIndexes; i < numIndexes; i += 3 )
	{
		const srfVert_t *v0 = verts + indexes[i + 0];
		const srfVert_t *v1 = verts + indexes[i + 1];
		const srfVert_t *v2 = verts + indexes[i + 2];

		vec3_t p0, p1, p2;
		VectorCopy(v0->xyz, p0);
		VectorCopy(v1->xyz, p1);
		VectorCopy(v2->xyz, p2);

		vec3_t n0, n1, n2;
		VectorCopy(v0->normal, n0);
		VectorCopy(v1->normal, n1);
		VectorCopy(v2->normal, n2);

		vec4_t c0, c1, c2;
		VectorCopy(v0->vertexColors[0], c0);
		VectorCopy(v1->vertexColors[0], c1);
		VectorCopy(v2->vertexColors[0], c2);

		const vec2_t p01 = {p1[0] - p0[0], p1[1] - p0[1]};
		const vec2_t p02 = {p2[0] - p0[0], p2[1] - p0[1]};

		const float zarea = std::fabs(p02[0]*p01[1] - p02[1]*p01[0]);
		if ( zarea <= 1.0 )
		{
			// Triangle's area is too small to consider.
			continue;
		}

		// Generate the positions of the surface sprites.
		//
		// Pick random points inside of each triangle, using barycentric
		// coordinates.
		const float step = density * Q_rsqrt(zarea);
		for ( float a = 0.0f; a < 1.0f; a += step )
		{
			for ( float b = 0.0f, bend = (1.0f - a); b < bend; b += step )
			{
				float x = flrand(0.0f, 1.0f)*step + a;
				float y = flrand(0.0f, 1.0f)*step + b;
				float z = 1.0f - x - y;

				// Ensure we're inside the triangle bounds.
				if ( x > 1.0f ) continue;
				if ( (x + y ) > 1.0f ) continue;

				// Calculate position inside triangle.
				// pos = (((p0*x) + p1*y) + p2*z)
				sprite_t sprite = {};
				VectorMA(sprite.position, x, p0, sprite.position);
				VectorMA(sprite.position, y, p1, sprite.position);
				VectorMA(sprite.position, z, p2, sprite.position);
				sprite.position[3] = flrand(0.0f, 1.0f);

				if (vertexLit)
				{
					VectorMA(sprite.color, x, c0, sprite.color);
					VectorMA(sprite.color, y, c1, sprite.color);
					VectorMA(sprite.color, z, c2, sprite.color);
					VectorScale(sprite.color, tr.identityLight, sprite.color);
				}
				else
					VectorCopy(color, sprite.color);

				// x*x + y*y = 1.0
				// => y*y = 1.0 - x*x
				// => y = -/+sqrt(1.0 - x*x)
				float nx = flrand(-1.0f, 1.0f);
				float ny = std::sqrt(1.0f - nx*nx);
				ny *= irand(0, 1) ? -1 : 1;

				VectorSet(sprite.normal, nx, ny, 0.0f);

				sprite.widthHeight[0] = stage->ss->width*(1.0f + (stage->ss->variance[0] * flrand(0.0f, 1.0f)));
				sprite.widthHeight[1] = stage->ss->height*(1.0f + (stage->ss->variance[1] * flrand(0.0f, 1.0f)));
				if (stage->ss->facing == SURFSPRITE_FACING_DOWN)
					sprite.widthHeight[1] *= -1.0f;

				sprite.skew[0] = stage->ss->height * stage->ss->vertSkew * flrand(-1.0f, 1.0f);
				sprite.skew[1] = stage->ss->height * stage->ss->vertSkew * flrand(-1.0f, 1.0f);

				sprites->push_back(sprite);
				++numSprites;
			}
		}
	}
	return numSprites;
}

static void R_GenerateSurfaceSprites(
	const srfBspSurface_t *bspSurf,
	const shader_t *shader,
	const shaderStage_t *stage,
	const int fogIndex,
	srfSprites_t *out,
	std::vector<sprite_t> *sprites)
{
	const surfaceSprite_t *surfaceSprite = stage->ss;
	const textureBundle_t *bundle = &stage->bundle[0];

	uint32_t hash = 0;
	for ( int i = 0; bundle->image[i]; ++i )
		hash = UpdateHash(bundle->image[i]->imgName, hash);

	out->baseVertex = sprites->size();
	out->surfaceType = SF_SPRITES;
	out->sprite = surfaceSprite;
	//R_CreateSurfaceSpritesVertexData(bspSurf, surfaceSprite->density, stage, sprites);
	out->numSprites = R_CreateSurfaceSpritesVertexData(bspSurf, surfaceSprite->density, stage, sprites);
	out->numIndices = out->numSprites * 6;
	out->fogIndex = fogIndex;

	// Anchor bounds padded by the largest card, used by legacy surface LOD.
	ClearBounds(out->spriteMins, out->spriteMaxs);
	float pad = 0.0f;
	for (size_t i = out->baseVertex; i < sprites->size(); ++i)
	{
		const sprite_t &sp = (*sprites)[i];
		AddPointToBounds(sp.position, out->spriteMins, out->spriteMaxs);
		pad = MAX(pad, MAX(sp.widthHeight[0], std::fabs(sp.widthHeight[1])) +
			MAX(std::fabs(sp.skew[0]), std::fabs(sp.skew[1])));
	}
	if (out->numSprites > 0)
	{
		for (int i = 0; i < 3; ++i)
		{
			out->spriteMins[i] -= pad;
			out->spriteMaxs[i] += pad;
		}
	}
	else
	{
		VectorClear(out->spriteMins);
		VectorClear(out->spriteMaxs);
	}

	out->vbo = NULL;
	out->ibo = NULL;

	// FIXME: Need a better way to handle this.
	out->shader = R_CreateShaderFromTextureBundle(va("*ss_%08x\n", hash),
			bundle, stage->stateBits);
	out->shader->spriteUbo = shader->spriteUbo;

	out->shader->cullType = shader->cullType;
	out->shader->stages[0]->glslShaderGroup = tr.spriteShader;
	out->alphaTestType = stage->alphaTestType;

	out->numAttributes = 4;
	out->attributes = (vertexAttribute_t *)Hunk_Alloc(
			sizeof(vertexAttribute_t) * out->numAttributes, h_low);

	out->attributes[0].vbo = out->vbo;
	out->attributes[0].index = ATTR_INDEX_POSITION;
	out->attributes[0].numComponents = 4;
	out->attributes[0].integerAttribute = qfalse;
	out->attributes[0].type = GL_FLOAT;
	out->attributes[0].normalize = GL_FALSE;
	out->attributes[0].stride = sizeof(sprite_t);
	out->attributes[0].offset = offsetof(sprite_t, position);
	out->attributes[0].stepRate = 0;

	out->attributes[1].vbo = out->vbo;
	out->attributes[1].index = ATTR_INDEX_NORMAL;
	out->attributes[1].numComponents = 3;
	out->attributes[1].integerAttribute = qfalse;
	out->attributes[1].type = GL_FLOAT;
	out->attributes[1].normalize = GL_FALSE;
	out->attributes[1].stride = sizeof(sprite_t);
	out->attributes[1].offset = offsetof(sprite_t, normal);
	out->attributes[1].stepRate = 0;

	out->attributes[2].vbo = out->vbo;
	out->attributes[2].index = ATTR_INDEX_COLOR;
	out->attributes[2].numComponents = 3;
	out->attributes[2].integerAttribute = qfalse;
	out->attributes[2].type = GL_FLOAT;
	out->attributes[2].normalize = GL_FALSE;
	out->attributes[2].stride = sizeof(sprite_t);
	out->attributes[2].offset = offsetof(sprite_t, color);
	out->attributes[2].stepRate = 0;

	out->attributes[3].vbo = out->vbo;
	out->attributes[3].index = ATTR_INDEX_POSITION2;
	out->attributes[3].numComponents = 4; // store width,height and skew
	out->attributes[3].integerAttribute = qfalse;
	out->attributes[3].type = GL_FLOAT;
	out->attributes[3].normalize = GL_FALSE;
	out->attributes[3].stride = sizeof(sprite_t);
	out->attributes[3].offset = offsetof(sprite_t, widthHeight);
	out->attributes[3].stepRate = 0;
}

static void R_GenerateSurfaceSprites( const world_t *world, int worldIndex )
{
	int numSpriteStages = 0;
	for (int i = 0; i < tr.numShaders; i++)
	{
		const shader_t *shader = tr.shaders[i];
		if (shader->spriteUbo != 0)
			continue;

		numSpriteStages += shader->numSurfaceSpriteStages;
	}

	if (numSpriteStages == 0)
		return;

	//TODO: put into backend
	const int alignment = glRefConfig.uniformBufferOffsetAlignment - 1;
	size_t spriteAlignedBlockSize = (sizeof(SurfaceSpriteBlock) + alignment) & ~alignment;

	if (glState.currentGlobalUBO != tr.spriteUbos[worldIndex])
	{
		qglBindBuffer(GL_UNIFORM_BUFFER, tr.spriteUbos[worldIndex]);
		if (glRefConfig.annotateResources) qglObjectLabel(GL_BUFFER, tr.spriteUbos[worldIndex], -1, va("SpriteUBO_%i", worldIndex));
		glState.currentGlobalUBO = tr.spriteUbos[worldIndex];
	}
	qglBufferData(
		GL_UNIFORM_BUFFER,
		numSpriteStages * spriteAlignedBlockSize,
		nullptr,
		GL_STATIC_DRAW);

	size_t alignedBlockSize = 0;
	for (int i = 0; i < tr.numShaders; i++)
	{
		shader_t *shader = tr.shaders[i];
		if (!shader->numSurfaceSpriteStages)
			continue;

		shader->spriteUbo = tr.spriteUbos[worldIndex];

		for (int j = 0, numStages = shader->numUnfoggedPasses;
			j < numStages; ++j)
		{
			const shaderStage_t *stage = shader->stages[j];
			if (!stage)
				break;

			if (!stage->ss || stage->ss->type == SURFSPRITE_NONE)
				continue;

			if (j > 0 && (stage->stateBits & GLS_DEPTHFUNC_EQUAL))
			{
				continue;
			}

			SurfaceSpriteBlock surfaceSpriteBlock = {};
			surfaceSprite_t *ss = stage->ss;

			surfaceSpriteBlock.fxGrow[0] = ss->fxGrow[0];
			surfaceSpriteBlock.fxGrow[1] = ss->fxGrow[1];
			surfaceSpriteBlock.fxDuration = ss->fxDuration;
			surfaceSpriteBlock.fadeStartDistance = ss->fadeDist;
			surfaceSpriteBlock.fadeEndDistance = MAX(ss->fadeDist + 250.f, ss->fadeMax);
			surfaceSpriteBlock.fadeScale = ss->fadeScale;
			surfaceSpriteBlock.wind = ss->wind;
			surfaceSpriteBlock.windIdle = ss->windIdle;
			surfaceSpriteBlock.fxAlphaStart = ss->fxAlphaStart;
			surfaceSpriteBlock.fxAlphaEnd = ss->fxAlphaEnd;

			ss->spriteUboOffset = alignedBlockSize;
			qglBufferSubData(
				GL_UNIFORM_BUFFER, ss->spriteUboOffset, sizeof(SurfaceSpriteBlock), &surfaceSpriteBlock);
			alignedBlockSize += spriteAlignedBlockSize;
		}
	}

	msurface_t *surfaces = world->surfaces;
	std::vector<sprite_t> sprites_data;
	sprites_data.reserve(65535);

    const uint16_t quadIndices[] = { 0, 1, 2, 0, 2, 3 };
    IBO_t *ibo = R_CreateIBO((byte *)quadIndices, sizeof(quadIndices), VBO_USAGE_STATIC, "SpriteQuad");

	std::vector<srfSprites_t *> currentBatch;
	currentBatch.reserve(65535); // worst case: one plant per surface
	int numSpriteVbos = 0;

	for ( int i = 0, numSurfaces = world->numsurfaces; i < numSurfaces; ++i )
	{
		msurface_t *surf = surfaces + i;
		const srfBspSurface_t *bspSurf = (srfBspSurface_t *)surf->data;
		switch ( bspSurf->surfaceType )
		{
			case SF_FACE:
			case SF_GRID:
			case SF_TRIANGLES:
			{
				const shader_t *shader = surf->shader;
				if ( !shader->numSurfaceSpriteStages )
					continue;

				surf->numSurfaceSprites = shader->numSurfaceSpriteStages;
				surf->surfaceSprites = (srfSprites_t *)Hunk_Alloc(
						sizeof(srfSprites_t) * surf->numSurfaceSprites, h_low);

				int surfaceSpriteNum = 0;
				for ( int j = 0, numStages = shader->numUnfoggedPasses;
						j < numStages; ++j )
				{
					const shaderStage_t *stage = shader->stages[j];
					if ( !stage )
						break;

					if ( !stage->ss || stage->ss->type == SURFSPRITE_NONE )
						continue;

					if (j > 0 && (stage->stateBits & GLS_DEPTHFUNC_EQUAL))
					{
						ri.Printf(PRINT_WARNING, "depthFunc equal is not supported on surface sprites in rend2. Skipping stage\n");
						continue;
					}

					srfSprites_t *sprite = surf->surfaceSprites + surfaceSpriteNum;
					int numCurrentSurfaceSprites = R_CountSurfaceSprites(bspSurf, stage->ss->density, stage);
					if (!sprites_data.empty() && (sprites_data.size() + numCurrentSurfaceSprites) > 65535)
					{
						VBO_t *vbo = R_CreateVBO((byte *)sprites_data.data(),
							sizeof(sprite_t) * sprites_data.size(), VBO_USAGE_STATIC, va("Sprites_%i", numSpriteVbos));
						numSpriteVbos++;
						image_t *spriteImage = R_CreateSpriteDataImage(vbo);
						for (srfSprites_t *sp : currentBatch)
						{
							sp->vbo = vbo;
							sp->ibo = ibo;
							sp->spriteDataImage = spriteImage;
							sp->attributes[0].vbo = vbo;
							sp->attributes[1].vbo = vbo;
							sp->attributes[2].vbo = vbo;
							sp->attributes[3].vbo = vbo;
						}

						sprites_data.clear();
						currentBatch.clear();
					}

					R_GenerateSurfaceSprites(bspSurf, shader, stage, surf->fogIndex, sprite, &sprites_data);
					currentBatch.push_back(sprite);

					++surfaceSpriteNum;
				}
				surf->numSurfaceSprites = surfaceSpriteNum;

				break;
			}

			default:
				break;
		}
	}

	if (sprites_data.size() == 0)
		return;

	VBO_t *vbo = R_CreateVBO((byte *)sprites_data.data(),
		sizeof(sprite_t) * sprites_data.size(), VBO_USAGE_STATIC, va("Sprites_%i", numSpriteVbos));
	numSpriteVbos++;
	image_t *spriteImage = R_CreateSpriteDataImage(vbo);

	for (srfSprites_t *sp : currentBatch)
	{
		sp->vbo = vbo;
		sp->ibo = ibo;
		sp->spriteDataImage = spriteImage;
		sp->attributes[0].vbo = vbo;
		sp->attributes[1].vbo = vbo;
		sp->attributes[2].vbo = vbo;
		sp->attributes[3].vbo = vbo;
	}
}

// Both fog and entity lighting use the same dense BSP light-grid coordinates.
// Entity values deliberately keep the two kinds of light separate; unlike the
// fog texture, they include every currently active LDR light style.
static const mgrid_t *R_DenseLightGridCell(const world_t *world, int denseIndex)
{
	return world->lightGridData + world->lightGridArray[denseIndex];
}

static void R_PackEntityLightGrid(world_t *world, uint16_t *ambient,
	uint16_t *directed, byte *direction)
{
	static_assert(MAX_LIGHT_STYLES <= 64, "Entity grid style mask is too small");
	const bool hdr = world->hdrLightGrid != NULL;
	if (direction)
		world->entityGridStylesUsed = 0;
	for (int i = 0; i < world->numGridArrayElements; i++)
	{
		const mgrid_t *cell = R_DenseLightGridCell(world, i);
		const bool valid = cell->styles[0] != LS_LSNONE;
		float a[3] = {}, d[3] = {};
		if (valid && hdr)
		{
			const float *source = world->hdrLightGrid + i * 6;
			for (int c = 0; c < 3; c++)
			{
				a[c] = source[c];
				d[c] = source[c + 3];
			}
		}
		else if (valid)
		{
			for (int styleSlot = 0; styleSlot < MAXLIGHTMAPS; styleSlot++)
			{
				const byte style = cell->styles[styleSlot];
				if (style == LS_LSNONE)
					break;
				if (direction && style < MAX_LIGHT_STYLES)
					world->entityGridStylesUsed |= uint64_t{1} << style;
				for (int c = 0; c < 3; c++)
				{
					const float styleFactor = styleColors[style][c] * (1.0f / (255.0f * 255.0f));
					a[c] += cell->ambientLight[styleSlot][c] * styleFactor;
					d[c] += cell->directLight[styleSlot][c] * styleFactor;
				}
			}
		}
		const int stride = hdr ? 4 : 3;
		for (int c = 0; c < 3; c++)
		{
			ambient[i * stride + c] = hdr ? FloatToHalf(a[c]) :
				(uint16_t)(Com_Clamp(0.0f, 1.0f, a[c] / MAXLIGHTMAPS) * 65535.0f + 0.5f);
			directed[i * stride + c] = hdr ? FloatToHalf(d[c]) :
				(uint16_t)(Com_Clamp(0.0f, 1.0f, d[c] / MAXLIGHTMAPS) * 65535.0f + 0.5f);
		}
		if (hdr)
		{
			ambient[i * 4 + 3] = FloatToHalf(1.0f);
			directed[i * 4 + 3] = FloatToHalf(1.0f);
		}

		if (direction)
		{
			if (valid)
			{
				const int lat = cell->latLong[1] * (FUNCTABLE_SIZE / 256);
				const int lng = cell->latLong[0] * (FUNCTABLE_SIZE / 256);
				const float normal[3] = {
					tr.sinTable[(lat + FUNCTABLE_SIZE / 4) & FUNCTABLE_MASK] * tr.sinTable[lng],
					tr.sinTable[lat] * tr.sinTable[lng],
					tr.sinTable[(lng + FUNCTABLE_SIZE / 4) & FUNCTABLE_MASK]
				};
				for (int c = 0; c < 3; c++)
					direction[i * 4 + c] = (byte)(Com_Clamp(0.0f, 1.0f, normal[c] * 0.5f + 0.5f) * 255.0f + 0.5f);
			}
			else
			{
				direction[i * 4 + 0] = 0;
				direction[i * 4 + 1] = 0;
				direction[i * 4 + 2] = 0;
			}
			direction[i * 4 + 3] = valid ? 255 : 0;
		}
	}
}

static void R_BuildEntityLightGridTextures(world_t *world, qboolean update)
{
	if (!world->lightGridData || !world->lightGridArray || world->numGridArrayElements <= 0)
		return;
	if (!update)
	{
		GLint maxUnits = 0, max3DSize = 0;
		qglGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &maxUnits);
		qglGetIntegerv(GL_MAX_3D_TEXTURE_SIZE, &max3DSize);
		if (maxUnits <= TB_ENTITYGRID_DIRECTION ||
			world->lightGridBounds[0] > max3DSize ||
			world->lightGridBounds[1] > max3DSize ||
			world->lightGridBounds[2] > max3DSize)
		{
			ri.Printf(PRINT_WARNING, "Entity light grid exceeds GPU texture limits; using legacy entity light\n");
			return;
		}
	}
	const bool hdr = world->hdrLightGrid != NULL;
	const int cells = world->numGridArrayElements;
	const int stride = hdr ? 4 : 3;
	uint16_t *ambient = (uint16_t *)Z_Malloc(cells * stride * sizeof(uint16_t), TAG_TEMP_WORKSPACE, qfalse);
	uint16_t *directed = (uint16_t *)Z_Malloc(cells * stride * sizeof(uint16_t), TAG_TEMP_WORKSPACE, qfalse);
	byte *direction = update ? NULL : (byte *)Z_Malloc(cells * 4, TAG_TEMP_WORKSPACE, qfalse);
	// Direction and validity are static BSP data. A style change only
	// requires the two color volumes to be uploaded again.
	R_PackEntityLightGrid(world, ambient, directed, direction);

	const int width = world->lightGridBounds[0], height = world->lightGridBounds[1], depth = world->lightGridBounds[2];
	const int format = hdr ? GL_RGB16F : GL_RGB16;
	if (!update)
	{
		// The shader uses hardware trilinear filtering for interior cells and
		// texelFetch for the legacy linear-index behavior at grid boundaries.
		const int flags = IMGFLAG_CLAMPTOEDGE;
		world->entityGridAmbient = R_CreateImage3D("*entityGridAmbient", (byte *)ambient, width, height, depth, format, flags);
		world->entityGridDirected = R_CreateImage3D("*entityGridDirected", (byte *)directed, width, height, depth, format, flags);
		world->entityGridDirection = R_CreateImage3D("*entityGridDirection", direction, width, height, depth, GL_RGBA8, flags);
	}
	else
	{
		const int externalFormat = hdr ? GL_RGBA : GL_RGB;
		const int externalType = hdr ? GL_HALF_FLOAT : GL_UNSIGNED_SHORT;
		qglPixelStorei(GL_UNPACK_ALIGNMENT, 1);
		GL_Bind(world->entityGridAmbient);
		qglTexSubImage3D(GL_TEXTURE_3D, 0, 0, 0, 0, width, height, depth, externalFormat, externalType, ambient);
		GL_Bind(world->entityGridDirected);
		qglTexSubImage3D(GL_TEXTURE_3D, 0, 0, 0, 0, width, height, depth, externalFormat, externalType, directed);
		qglPixelStorei(GL_UNPACK_ALIGNMENT, 4);
	}
	Com_Memcpy(world->entityGridStyleColors, styleColors, sizeof(world->entityGridStyleColors));
	Z_Free(ambient);
	Z_Free(directed);
	if (direction)
		Z_Free(direction);
}

// Optional original-grid L1 irradiance, one volume per colour: C0=A+D/4,
// C1=D/2*u with the original BSP direction u. Not a recovered source field.
static float R_EntityProbeSRGBToLinear(float c)
{
	return (c <= 0.04045f) ? c / 12.92f : powf((c + 0.055f) / 1.055f, 2.4f);
}

qboolean R_BuildEntityLightProbes(world_t *world)
{
	world->entityGridL1 = qfalse;
	world->entityGridEnergy = nullptr;
	if (!world->lightGridData || !world->lightGridArray || world->numGridArrayElements <= 0)
		return qfalse;
	GLint maxUnits = 0, max3DSize = 0;
	qglGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS, &maxUnits);
	qglGetIntegerv(GL_MAX_3D_TEXTURE_SIZE, &max3DSize);
	if (maxUnits <= TB_ENTITYGRID_DIRECTION || world->lightGridBounds[0] > max3DSize ||
		world->lightGridBounds[1] > max3DSize || world->lightGridBounds[2] > max3DSize)
	{
		ri.Printf(PRINT_WARNING, "Entity light probes exceed GPU texture limits; using legacy entity light\n");
		return qfalse;
	}
	const bool hdr = world->hdrLightGrid != NULL;
	const int cells = world->numGridArrayElements;
	const float ambientScale = r_ambientScale->value, directedScale = r_directedScale->value;
	// Retain the calibrated DC used to build the GPU probe, before minimum light.
	if (R_SceneGridRequested() && (r_lightSceneGridGuard->integer || R_SceneGridAuditEnabled()))
		world->entityGridEnergy = (float *)Hunk_Alloc(cells * sizeof(float), h_low);
	std::vector<uint16_t> sh[3];
	for (int c = 0; c < 3; c++)
		sh[c].assign(cells * 4, 0);
	for (int i = 0; i < cells; i++)
	{
		const mgrid_t *cell = R_DenseLightGridCell(world, i);
		if (cell->styles[0] == LS_LSNONE)
		{
			for (int c = 0; c < 3; c++)
				sh[c][i * 4 + 3] = FloatToHalf(-1.0f);
			continue;
		}
		float a[3] = {}, d[3] = {};
		if (hdr)
		{
			const float *source = world->hdrLightGrid + i * 6;
			for (int c = 0; c < 3; c++)
			{
				a[c] = source[c];
				d[c] = source[c + 3];
			}
		}
		else
		{
			for (int styleSlot = 0; styleSlot < MAXLIGHTMAPS; styleSlot++)
			{
				const byte style = cell->styles[styleSlot];
				if (style == LS_LSNONE)
					break;
				for (int c = 0; c < 3; c++)
				{
					const float styleFactor = styleColors[style][c] * (1.0f / (255.0f * 255.0f));
					a[c] += cell->ambientLight[styleSlot][c] * styleFactor;
					d[c] += cell->directLight[styleSlot][c] * styleFactor;
				}
			}
			if (tr.forcedLinearLight)
				for (int c = 0; c < 3; c++)
				{
					a[c] = R_EntityProbeSRGBToLinear(Com_Clamp(0.0f, 1.0f, a[c]));
					d[c] = R_EntityProbeSRGBToLinear(Com_Clamp(0.0f, 1.0f, d[c]));
				}
		}
		const int lat = cell->latLong[1] * (FUNCTABLE_SIZE / 256);
		const int lng = cell->latLong[0] * (FUNCTABLE_SIZE / 256);
		const float bspDir[3] = {
			tr.sinTable[(lat + FUNCTABLE_SIZE / 4) & FUNCTABLE_MASK] * tr.sinTable[lng],
			tr.sinTable[lat] * tr.sinTable[lng],
			tr.sinTable[(lng + FUNCTABLE_SIZE / 4) & FUNCTABLE_MASK]
		};
		for (int c = 0; c < 3; c++)
		{
			const float A = Q_max(a[c], 0.0f) * ambientScale, D = Q_max(d[c], 0.0f) * directedScale;
			const float *u = bspDir;
			const float c0 = A + 0.25f * D;
			vec3_t c1;
			VectorScale(u, 0.5f * D, c1);
			// de-ringing: |C1| <= C0 keeps the irradiance non-negative in every direction
			const float length = VectorLength(c1);
			if (length > c0 && length > 0.0f)
				VectorScale(c1, c0 / length, c1);
			for (int k = 0; k < 3; k++)
				sh[c][i * 4 + k] = FloatToHalf(c1[k]);
			sh[c][i * 4 + 3] = FloatToHalf(c0);
			if (world->entityGridEnergy)
			{
				const float y[] = { .2126f, .7152f, .0722f };
				if (!c) world->entityGridEnergy[i] = 0;
				world->entityGridEnergy[i] += y[c] * c0;
			}
		}
	}
	const int width = world->lightGridBounds[0], height = world->lightGridBounds[1], depth = world->lightGridBounds[2];
	const int flags = IMGFLAG_CLAMPTOEDGE | IMGFLAG_NEAREST_3D;
	// the same pointers (and texture units) as the legacy volumes: R, G, B
	world->entityGridAmbient = R_CreateImage3D("*entityGridSH_R", (byte *)sh[0].data(), width, height, depth, GL_RGBA16F, flags);
	world->entityGridDirected = R_CreateImage3D("*entityGridSH_G", (byte *)sh[1].data(), width, height, depth, GL_RGBA16F, flags);
	world->entityGridDirection = R_CreateImage3D("*entityGridSH_B", (byte *)sh[2].data(), width, height, depth, GL_RGBA16F, flags);
	world->entityGridL1 = qtrue;
	return qtrue;
}

qboolean R_EntityLightProbesWanted(void)
{
	// debug views 1-9 compare the legacy volumes, 10 / 11 show the probes
	const int debug = r_entityLightGridDebug->integer;
	return (qboolean)(r_entityLightGrid->integer == 2 && r_entityLightProbes->integer != 0 && (debug == 0 || debug >= 10));
}

void R_UpdateEntityLightGridTextures(world_t *world)
{
	// L1 probes and HDR grids do not respond to runtime LDR styles.
	if (!world || !world->entityGridAmbient || world->entityGridL1 || world->hdrLightGrid)
		return;

	// Only the RGB values of styles referenced by this grid affect the uploads.
	for (int style = 0; style < MAX_LIGHT_STYLES; ++style)
	{
		if ((world->entityGridStylesUsed & (uint64_t{1} << style)) &&
			memcmp(world->entityGridStyleColors[style], styleColors[style], 3) != 0)
		{
			R_BuildEntityLightGridTextures(world, qtrue);
			return;
		}
	}
}

// Merged (ambient + directed) light grid as one filterable 3D texture. Built
// at load for volumetric fog, and on demand for lit rain (tr_weather.cpp).
void R_BuildLightGridColorTexture(world_t *world)
{
	if (!world || world->volumetricLightMaps[0] || !world->lightGridData)
		return;

	// Upload light grid as a 3D texture
	// For volumetric fog, we don't need directionality, so just merge ambient and direct contributions
	// I tried using the directionality with phase function and it looked bad. Created like visable noodles in the air.
	// Potentiall add the seperated 3d images for other things, but currently there's no need.
	byte *lightBase = NULL;
	uint16_t *lightHDRBase = NULL;
	if (world->hdrLightGrid)
	{
		lightHDRBase = (uint16_t *)Z_Malloc(world->numGridArrayElements * sizeof(uint16_t) * 4, TAG_TEMP_WORKSPACE, qtrue);
	}
	else
	{
		lightBase = (byte *)Z_Malloc(world->numGridArrayElements * sizeof(byte) * 4, TAG_TEMP_WORKSPACE, qtrue);
	}

	if (world->lightGridData)
	{
		uint16_t *lightHDR = NULL;
		byte *light = NULL;
		if (world->hdrLightGrid)
		{
			lightHDR = lightHDRBase;
		}
		else
		{
			light = lightBase;
		}

		for (int i = 0; i < world->numGridArrayElements; i++)
		{
			if (world->hdrLightGrid)
			{
				float *hdrData = world->hdrLightGrid + (i * 6);

				lightHDR[0] = FloatToHalf(hdrData[0] + hdrData[3]);
				lightHDR[1] = FloatToHalf(hdrData[1] + hdrData[4]);
				lightHDR[2] = FloatToHalf(hdrData[2] + hdrData[5]);
				lightHDR[3] = FloatToHalf(1.0f);

				lightHDR += 4;
			}
			else
			{
				const mgrid_t *data = R_DenseLightGridCell(world, i);

				light[0] = MAX(data->ambientLight[0][0], data->directLight[0][0]);
				light[1] = MAX(data->ambientLight[0][1], data->directLight[0][1]);
				light[2] = MAX(data->ambientLight[0][2], data->directLight[0][2]);
				light[3] = 255;

				light += 4;
			}
		}

		if (world->hdrLightGrid)
		{
			world->volumetricLightMaps[0] = R_CreateImage3D(
				"*volumetricLightmap0", (byte*)lightHDRBase,
				world->lightGridBounds[0],
				world->lightGridBounds[1],
				world->lightGridBounds[2],
				GL_RGB16F);
		}
		else
		{
			world->volumetricLightMaps[0] = R_CreateImage3D(
				"*volumetricLightmap0", lightBase,
				world->lightGridBounds[0],
				world->lightGridBounds[1],
				world->lightGridBounds[2],
				tr.forcedLinearLight ? GL_SRGB8 : GL_RGB8);
		}
	}
	else
	{
		world->volumetricLightMaps[0] = NULL;
	}

	if (world->hdrLightGrid)
	{
		Z_Free(lightHDRBase);
	}
	else
	{
		Z_Free(lightBase);
	}

	return;
}

static void R_BuildLightGridTexture(world_t *world)
{
	// Independent legacy/per-fragment entity lighting, even with reconstruction disabled.
	if (R_EntityLightProbesWanted())
	{
		// As before, only the main world owns optional probes; MP sub-BSPs
		// must not replace their image-registry entries.
		if (world == &s_worldData)
			R_BuildEntityLightProbes(world);
	}
	else if (r_entityLightGrid->integer > 1 || r_entityLightGridDebug->integer)
		R_BuildEntityLightGridTextures(world, qfalse);
	if (r_volumetricFog->integer)
		R_BuildLightGridColorTexture(world);
}

#ifdef REND2_SP
static CachedBspSizeFn cachedBspSize;
extern "C" Q_EXPORT void SetRefCachedBspSizeV1(CachedBspSizeFn query)
{
	cachedBspSize = query;
}

// Restore the previous pin even on ERR_DROP or nested world loads.
struct BspPin {
	qboolean *flag = nullptr;
	qboolean previous = qfalse;
	void acquire() {
		flag = ri.gbUsingCachedMapDataRightNow();
		previous = *flag;
		*flag = qtrue;
	}
	~BspPin() { if (flag) *flag = previous; }
};
#endif

world_t *R_LoadBSP(const char *name, int *bspIndex, LightScene::Attempt *scene)
{
	const int loadStart = ri.Milliseconds();
	int stageStart = loadStart;
	union {
		byte *b;
		void *v;
	} buffer;

	world_t *worldData;
	int worldIndex = -1;
	if (bspIndex == nullptr)
	{
		worldData = &s_worldData;
	}
	else
	{
		if (tr.numBspModels >= MAX_SUB_BSP)
		{
			// too many
			return nullptr;
		}

		worldIndex = *bspIndex = tr.numBspModels;

		worldData = (world_t *)Hunk_Alloc(sizeof(*worldData), h_low);
		tr.bspModels[tr.numBspModels] = worldData;
		++tr.numBspModels;
	}

	// The collision loader retains the main BSP for the renderer. Sub-BSPs
	// must still be read independently, even if they happen to share a name.
	buffer.v = nullptr;
	bool usingCachedBsp = false;
	long sourceBytes = -1;
	std::vector<char> checkedBsp;
#ifdef REND2_SP
	BspPin pin;
	if (!bspIndex && ri.gpvCachedMapDiskImage() && !strcmp(name, ri.gsCachedMapDiskImage()))
	{
		pin.acquire();
		buffer.v = ri.gpvCachedMapDiskImage();
		if (cachedBspSize) sourceBytes = cachedBspSize(buffer.v);
		// Older engines lack a per-allocation size. Never guess from lump
		// offsets or the aggregate memory for TAG_BSP_DISKIMAGE.
		usingCachedBsp = !scene || sourceBytes > 0;
		if (usingCachedBsp && scene && !BspSource::validLength(sourceBytes, sizeof(dheader_t)))
			ri.Error(ERR_DROP, "Invalid cached BSP size for %s", name);
	}
#endif
	if (!usingCachedBsp && scene)
	{
		// The same verified buffer feeds the hash and the renderer.
		checkedBsp = R_LightSceneReadBsp(name);
		sourceBytes = static_cast<long>(checkedBsp.size());
		buffer.v = checkedBsp.data();
	}
	else if (!usingCachedBsp)
	{
		sourceBytes = ri.FS_ReadFile(name, &buffer.v);
	}
	if (scene)
		ri.Printf(PRINT_ALL, "LightScene BSP source=%s bytes=%ld\n",
			usingCachedBsp ? "collision" : "VFS", sourceBytes);
	R_LoadProfilePrint(usingCachedBsp ? "BSP cached handoff" : "BSP file read", stageStart);
	stageStart = ri.Milliseconds();
	if (!buffer.b)
	{
		if (bspIndex == nullptr)
		{
			ri.Error (ERR_DROP, "RE_LoadWorldMap: %s not found", name);
		}

		return nullptr;
	}

	// Exact original file bytes still exist here, before header byte swapping.
	if (scene) R_LightSceneCapture(*scene, buffer.b, sourceBytes);
	LightReconBspCapture observations(name, bspIndex == nullptr, buffer.b, sourceBytes);

	Com_Memset(worldData, 0, sizeof(*worldData));
	Q_strncpyz(worldData->name, name, sizeof(worldData->name));
	Q_strncpyz(worldData->baseName, COM_SkipPath(worldData->name), sizeof(worldData->name));
	COM_StripExtension(worldData->baseName, worldData->baseName, sizeof(worldData->baseName));

	Q_strncpyz(tr.worldName, worldData->name, sizeof(worldData->name));
	COM_StripExtension(tr.worldName, tr.worldName, sizeof(tr.worldName));

	const byte *startMarker = (const byte *)Hunk_Alloc(0, h_low);
	dheader_t *header = (dheader_t *)buffer.b;
	fileBase = (byte *)header;

	int bspVersion = LittleLong(header->version);
	if (bspVersion != BSP_VERSION)
	{
		ri.Error(
			ERR_DROP,
			"R_LoadBSP: %s has wrong version number (%i should be %i)",
			name,
			bspVersion,
			BSP_VERSION);
	}

	// swap all the lumps
	for (unsigned i = 0; i < sizeof(dheader_t) / 4; ++i)
	{
		((int *)header)[i] = LittleLong ( ((int *)header)[i]);
	}

	// A truncated or damaged file must stop the load, not read past its end.
	// The size is unknown (0 or less) with an engine that does not report it.
	if (sourceBytes > 0)
	{
		for (const lump_t &l : header->lumps)
		{
			if (l.filelen >= 0 && (l.filelen == 0 || (l.fileofs >= 0 && l.fileofs <= sourceBytes - l.filelen)))
				continue;
			if (!usingCachedBsp && !scene)
				ri.FS_FreeFile(buffer.v);
			ri.Error(ERR_DROP, "R_LoadBSP: %s is truncated or damaged", name);
		}
	}

	// load into heap
	R_LoadEntities(worldData, &header->lumps[LUMP_ENTITIES]);
	R_LoadShaders(worldData, &header->lumps[LUMP_SHADERS]);
	// r_loadPrefetch: start decoding the surface materials' images now
	if ( R_PrefetchWorldEnabled() )
	{
		for ( int s = 0; s < worldData->numShaders; s++ )
			R_PrefetchShader( worldData->shaders[s].shader );
		R_PrefetchPump();
	}
	R_LoadLightmaps(
		worldData,
		&header->lumps[LUMP_LIGHTMAPS],
		&header->lumps[LUMP_SURFACES], observations);
	// Copy original record/index lumps while the original BSP lease is alive.
	observations.GridEmbedded(header->lumps[LUMP_LIGHTGRID].fileofs, header->lumps[LUMP_LIGHTGRID].filelen,
		header->lumps[LUMP_LIGHTARRAY].fileofs, header->lumps[LUMP_LIGHTARRAY].filelen);
	observations.Surfaces(header->lumps[LUMP_SURFACES].fileofs, header->lumps[LUMP_SURFACES].filelen,
		header->lumps[LUMP_DRAWVERTS].fileofs, header->lumps[LUMP_DRAWVERTS].filelen,
		header->lumps[LUMP_DRAWINDEXES].fileofs, header->lumps[LUMP_DRAWINDEXES].filelen,
		header->lumps[LUMP_MODELS].fileofs, header->lumps[LUMP_MODELS].filelen,
		header->lumps[LUMP_SHADERS].fileofs, header->lumps[LUMP_SHADERS].filelen);
	observations.ReleaseSource(); // pixel copies survive; borrowed BSP/re-read scratch does not
	R_LoadProfilePrint("BSP entities/shaders/lightmaps", stageStart);
	stageStart = ri.Milliseconds();
	R_LoadPlanes(worldData, &header->lumps[LUMP_PLANES]);
	R_LoadFogs(
		worldData,
		&header->lumps[LUMP_FOGS],
		&header->lumps[LUMP_BRUSHES],
		&header->lumps[LUMP_BRUSHSIDES]);
	// BSP surface shader registration owns the world-material DDC policy.
	R_SetMaterialDdcWorldLoad(qtrue);
	R_LoadSurfaces(
		worldData,
		&header->lumps[LUMP_SURFACES],
		&header->lumps[LUMP_DRAWVERTS],
		&header->lumps[LUMP_DRAWINDEXES], observations);
	R_SetMaterialDdcWorldLoad(qfalse);
	R_LoadProfilePrint("BSP surfaces and patches", stageStart);
	stageStart = ri.Milliseconds();
	R_LoadMarksurfaces(worldData, &header->lumps[LUMP_LEAFSURFACES]);
	R_LoadNodesAndLeafs(worldData, &header->lumps[LUMP_NODES], &header->lumps[LUMP_LEAFS]);
	R_ExpandLeafBoundsToSurfaces(worldData);
	R_LoadSubmodels(worldData, worldIndex, &header->lumps[LUMP_MODELS]);
	if (bspIndex == nullptr)
		R_FogBeamLoadWorld(worldData, buffer.b, sourceBytes);
	if (bspIndex == nullptr)
		R_BevelLoadWorld(worldData);
	R_LoadVisibility(worldData, &header->lumps[LUMP_VISIBILITY]);
	R_LoadLightGrid(worldData, &header->lumps[LUMP_LIGHTGRID], observations);
	R_LoadLightGridArray(worldData, &header->lumps[LUMP_LIGHTARRAY]);

	// Add a plane to the volumetric fog to see skyboxes and stuff
	// This bascially makes it a height fog
	if (r_volumetricFog->integer && worldData->globalFog)
	{
		worldData->fogs[worldData->globalFogIndex].hasSurface = qtrue;
		
		VectorSet4(
			worldData->fogs[worldData->globalFogIndex].surface,
			0.0f,
			0.0f,
			-1.0f,
			-worldData->bmodels[0].bounds[1][2]
		);
	}

	// determine vertex light directions
	R_CalcVertexLightDirs(worldData);
	R_LoadProfilePrint("BSP remaining lumps/light dirs", stageStart);
	stageStart = ri.Milliseconds();

	if (bspIndex == nullptr)
		R_LoadWeatherZones(
			worldData,
			&header->lumps[LUMP_BRUSHES],
			&header->lumps[LUMP_BRUSHSIDES]);

	// liquid media of the froxel fog (r_volumetricWater, tr_liquid.cpp): the
	// water / slime / lava brushes of the world model, kept for every map
	if (bspIndex == nullptr)
		R_LoadLiquidBrushes(
			worldData,
			fileBase,
			&header->lumps[LUMP_MODELS],
			&header->lumps[LUMP_BRUSHES],
			&header->lumps[LUMP_BRUSHSIDES]);

	// modern water surface (r_waterSurface, tr_watersurface.cpp): which drawn
	// surfaces are water, from the BSP contents and the liquid brushes
	if (bspIndex == nullptr)
		R_WaterClassifySurfaces(
			worldData,
			fileBase,
			&header->lumps[LUMP_SURFACES],
			&header->lumps[LUMP_MODELS],
			&header->lumps[LUMP_BRUSHES],
			&header->lumps[LUMP_BRUSHSIDES]);

	R_LoadWeatherImages();
	R_GenerateSurfaceSprites(worldData, worldIndex + 1);
	R_BuildLightGridTexture(worldData);
	if (bspIndex == nullptr)
		R_SetHeightFogBase(worldData);

	// env.json: local fog volumes (always) and cubemaps (as below)
	if (bspIndex == nullptr)
		R_LoadEnvironmentJson(worldData,
			(r_cubeMapping->integer || r_diffuseIBL->integer) ? qtrue : qfalse);
#ifdef REND2_SP
	if (bspIndex == nullptr)
		R_LoadFogAtmosphere(worldData, scene ? scene->world.bspSha256.c_str() : "");
#endif
	if (bspIndex == nullptr)
		R_WaterfallEmittersFinalize(worldData);

	// load cubemaps
	if ((r_cubeMapping->integer || r_diffuseIBL->integer) && bspIndex == nullptr)
	{
		// the env.json cubemaps (above) come first

		const int numCubemapEntities = 5;
		const char *cubemapEntities[numCubemapEntities] =
		{
			"misc_cubemap",
			"info_player_deathmatch",
			"info_player_start",
			"info_player_duel",
			"info_player_intermission",
		};

		if (!tr.numCubemaps)
		{
			for (int i = 0; i < numCubemapEntities; i++)
			{
#ifdef REND2_SP
				COM_BeginParseSession();
#endif
				R_LoadCubemapEntities(cubemapEntities[i]);
#ifdef REND2_SP
				COM_EndParseSession();
#endif
				if (tr.numCubemaps)
					break;
			}

		}

		R_WaterBodyReflectionProbesFinalize(worldData);

		if (tr.numCubemaps)
		{
			R_AssignCubemapsToWorldSurfaces(worldData);
		}
	}
	if (bspIndex == nullptr)
		R_CreateGlassReflectionProbes(worldData);
	R_LoadProfilePrint("BSP environment/material setup", stageStart);
	stageStart = ri.Milliseconds();

	// create static VBOS from the world
	if (bspIndex == nullptr)
		R_RefineRockGeometry(worldData);
	R_CreateWorldVBOs(worldData);
	if (bspIndex == nullptr)
		R_WaterBuildGeometry(worldData);
	R_LoadProfilePrint("BSP world VBO and tangents", stageStart);
	stageStart = ri.Milliseconds();
	if (r_mergeLeafSurfaces->integer)
	{
		R_MergeLeafSurfaces(worldData);
	}
#ifdef REND2_SP
	R_FogAtmosphereFinalizeShaftSurfaces(worldData);
#endif
	R_LoadProfilePrint("BSP leaf surface merging", stageStart);

	worldData->dataSize = (const byte *)Hunk_Alloc(0, h_low) - startMarker;

	// make sure the VBO glState entries are safe
	R_BindNullVBO();
	R_BindNullIBO();

	if (scene && R_LocalSceneRequested())
		R_LocalSceneCheckBsp(worldData, header, sourceBytes);
	if (scene && R_LightSceneSkyRequested())
	{
		R_LightScenePrepare(*scene, worldData);
		R_LightSceneSkyLoad(worldData, header, sourceBytes, scene->view);
	}
	else if (bspIndex == nullptr && r_skyDiffuse->integer)
		R_SkyDiffuseWorldLoaded(worldData, header, sourceBytes);

	if (!usingCachedBsp && !scene)
		ri.FS_FreeFile(buffer.v);
	R_LoadProfilePrint("BSP total", loadStart);

	return worldData;
}

/*
=================
R_UpdateFixedExposureLevel

Fixed exposure (r_autoExposure 0) uses the log2 average luminance stored in
fixedLevelsImage, -1 by default. Under r_linearLighting the tone parameters
are converted to linear light (see RE_BeginScene), so convert it as well.
=================
*/
static void R_UpdateFixedExposureLevel(void)
{
	if (!tr.fixedLevelsImage || tr.fixedLevelsImage->internalFormat != GL_RGBA16F)
		return;

	const float logAvgLum = tr.forcedLinearLight ? -2.2f : -1.0f;
	uint16_t levels[4] = {
		FloatToHalf(0.0f),
		FloatToHalf((logAvgLum + 10.0f) / 20.0f),
		FloatToHalf(1.0f),
		FloatToHalf(1.0f)
	};

	R_UpdateSubImage(tr.fixedLevelsImage, (byte *)levels, 0, 0, 1, 1);
}

/*
=================
RE_LoadWorldMap

Called directly from cgame
=================
*/
void RE_LoadWorldMap( const char *name ) {
	// values set since the last frame (map configs) are read by the load
	R_CvarValidateAll();
	R_ClearFogHybridLights();
	GLSL_LevelProgressBegin();
	const bool validateScene = R_LightSceneEnabled();
	if (validateScene) R_LightSceneClear();
	LightScene::Attempt candidate;
	LightReconWorldLoad reconstructedWorld(name); // unwinds on ERR_DROP in SP and MP
	const int loadStart = ri.Milliseconds();
	R_ShadowCacheInvalidate();
	R_SetMaterialDdcWorldLoad(qfalse);
	if (R_LoadProfileEnabled())
		ri.Printf(PRINT_ALL, "[map load] profile module: Rend2 DLL v%d (%s %s)\n",
			MAP_LOAD_PROFILE_REND2_VERSION, __DATE__, __TIME__);
	R_ModelLoadProfileCheckpoint("before world map");
	R_ShaderLoadProfileEnd("pre-world media");
	if (tr.worldMapLoaded)
	{
		ri.Error(ERR_DROP, "ERROR: attempted to redundantly load world map");
	}

	// set default map light scale
	tr.mapLightScale  = 1.0f;
	tr.sunShadowScale = 0.5f;

	// set default sun color to be used if it isn't
	// overridden by a shader
	tr.sunLight[0] = 1.0f;
	tr.sunLight[1] = 1.0f;
	tr.sunLight[2] = 1.0f;

	// set default sun direction to be used if it isn't
	// overridden by a shader
	tr.sunDirection[0] = 0.45f;
	tr.sunDirection[1] = 0.3f;
	tr.sunDirection[2] = 0.9f;

	VectorNormalize(tr.sunDirection);
	tr.sunParsed = qfalse;

	// set default autoexposure settings
	tr.authoredExposureLimits = false;
	tr.autoExposureMinMax[0] = -3.0f;
	tr.autoExposureMinMax[1] = 1.0f;

	// set default tone mapping settings
	tr.toneMinAvgMaxLevel[0] = -8.0f;
	tr.toneMinAvgMaxLevel[1] = -1.0f;
	tr.toneMinAvgMaxLevel[2] = 0.0f;

	tr.volumetricFogScale = r_volumetricFogDefaultScale->value;

	world_t *world = R_LoadBSP(name, nullptr, validateScene ? &candidate : nullptr);
	if (world == nullptr)
	{
		// clear tr.world so the next/ try will not look at the partially
		// loaded version
		tr.world = nullptr;
		return;
	}

	tr.worldMapLoaded = qtrue;
	++tr.exposureWorldGeneration;
	tr.world = world;
	R_InvalidateSunShadowCache();
	const int postBspStart = ri.Milliseconds();

	// no colliders or persistent foliage bend of the previous map
	R_FoliageInteractionReset();
	// no fragments of the previous map (their models are gone)
	R_FractureReset(qtrue);

	// liquid media of this map: tells cgame which underwater tints the
	// renderer replaces (r_volumetricWaterActive)
	R_LiquidsWorldLoaded();
	// underwater particles: water bodies of the liquid brushes, env.json profiles
	R_WaterParticlesWorldLoaded();

	// LTC area lights: maps/<map>.arealights.json, else r_ltcAutoAreaLights
	// candidates from the emissive surfaces (used with r_ltcAreaLights)
	if (R_LocalSceneRequested())
		// Cubemap views run before Finish installs this map's lights and cvars.
		// Drop any previous map's selection history and local snapshot now.
		R_ClearAreaLights();
	else
		R_LoadAreaLights(world->baseName);
	R_LoadProfilePrint("world area lights", postBspStart);
	const int staticLightingStart = ri.Milliseconds();

	// Independent legacy/physical PBR calibration and ordinary fog input.
	R_PBRCalibrateLegacyMap(world);
	if (validateScene && !R_LightSceneSkyRequested()) R_LightScenePrepare(candidate, world);
	R_BuildBakedFogLighting(world);
	// r_entitySunLight: the sun of the light grid
	R_CalibrateEntitySun(world);
	// r_sunShadowMode 2 / r_dlightMode 3: the BVH of the static world
	R_RtSceneWorldLoaded();
	R_LightFieldWorldLoaded();
	R_LoadProfilePrint("world static lighting", staticLightingStart);
	R_LoadProfilePrint("world post-BSP and lighting", postBspStart);

	R_UpdateFixedExposureLevel();
	R_SetMapColorGrading(tr.worldName);

	R_PushDebugGroup(AL_SCENE, "World loading");
	R_PushDebugGroup(AL_VIEW, "Weather depth");
	R_InitWeatherForMap();

	// Render all cubemaps
	const int cubemapStart = ri.Milliseconds();
	if ((r_cubeMapping->integer || r_diffuseIBL->integer || r_glassSurface->integer) && tr.numCubemaps)
	{
		GLSL_PrewarmCubemapPrograms();
		R_PrepareRoomProbe(candidate);
		const cvar_t *bakedCubemaps = R_CvarInt("r_bakedCubemaps", "0", 0, 0, 3,
			"Authored cubemap asset for the matching renderer preset (0 live, 1 load, 2 bake, 3 load and verify)");
		if (!R_UseBakedCubemaps(bakedCubemaps))
			R_RenderAllCubemaps();
	}
	R_LoadProfilePrint("world cubemap rendering", cubemapStart);
	R_PrefetchFlush();
	R_LoadProfilePrint("world total", loadStart);
	R_ModelLoadProfileCheckpoint("world map");
	if (R_LoadProfileEnabled()) R_ShaderLoadProfileBegin();
	// All BSP geometry/materials, area lights and legacy initialization succeeded.
	// Canonical loading is independent of baked fog, entity and PBR initialization.
	reconstructedWorld.Finish(world->numsurfaces,
		world->lightGridData ? world->numGridArrayElements : 0, tr.numLightmaps);
	// Until this point an ERR_DROP destroys only the local candidate.
	if (validateScene) R_LightSceneFinish(std::move(candidate));
}
