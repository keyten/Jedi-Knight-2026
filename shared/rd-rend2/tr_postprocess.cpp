/*
===========================================================================
Copyright (C) 2011 Andrei Drexler, Richard Allen, James Canete

This file is part of Reaction source code.

Reaction source code is free software; you can redistribute it
and/or modify it under the terms of the GNU General Public License as
published by the Free Software Foundation; either version 2 of the License,
or (at your option) any later version.

Reaction source code is distributed in the hope that it will be
useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with Reaction source code; if not, write to the Free Software
Foundation, Inc., 51 Franklin St, Fifth Floor, Boston, MA  02110-1301  USA
===========================================================================
*/

#include "tr_local.h"
#include "tr_camera.h"

#include <climits>
#include <vector>

cvar_t *r_cameraHighlightRolloff;

/*
=============
RB_GetToneMapParams

u_ToneMapParams for the shared output transform (glsl/output_transform.glsl),
used by the tone map pass and by refractive surfaces.
=============
*/
void RB_GetToneMapParams(vec4_t params)
{
	const float ev = r_exposureCompensation->value;

	// r_toneMapCompare 2: the original operator without touching r_toneMapMode
	params[0] = R_CompareOff(RC_TONEMAP) ? 0.0f : (float)r_toneMapMode->integer;
	params[1] = (float)r_toneMapDebug->integer;

	// The legacy operator works directly on the HDR buffer, which holds
	// display-encoded values unless the map is lit in linear light, so convert
	// the stops to a gain in that domain. Exactly 1.0 when ev is 0.
	params[2] = powf(2.0f, tr.linearLight ? ev : ev / 2.2f);

	// Gain in scene-linear light for the scene-referred operators
	params[3] = powf(2.0f, ev);
}

/*
=============
RB_GetCameraParams

Physical camera state for the shared output transform.  overbrightBits is
represented only as a scene-buffer decoding correction; it is not part of
EV100 and does not alter the photographic camera settings.
=============
*/
void RB_GetCameraParams(vec4_t params, vec4_t autoParams)
{
	const int mode = Com_Clampi(Rend2Camera::CAMERA_LEGACY,
		Rend2Camera::CAMERA_PHYSICAL_AUTO, R_CameraMode());
	params[0] = (float)mode;
	params[1] = Rend2Camera::EV100(r_cameraISO->value,
		r_cameraAperture->value, r_cameraShutterSeconds->value);
	params[2] = r_pbrPhysicalToScene->value;
	params[3] = tr.linearLight ? (float)tr.overbrightBits :
		2.2f * (float)tr.overbrightBits;

	autoParams[0] = r_cameraAutoEVMin->value;
	autoParams[1] = r_cameraAutoEVMax->value;
	autoParams[2] = Rend2Camera::kSaturationCalibration;
	autoParams[3] = Rend2Camera::kReflectedLightMeterK;
}

float RB_GetCameraBufferGain(void)
{
	const float legacyCameraEV = R_CameraMode() == Rend2Camera::CAMERA_LEGACY ?
		r_cameraExposure->value : 0.0f;
	return powf(2.0f, legacyCameraEV + tr.overbrightBits);
}

// Keep the levels texture in the existing transform's encoding. The new
// meter and adaptation use linear-equivalent stops up to this boundary.
static float RB_ExposureStopScale()
{
	return tr.linearLight ? 1.0f : 2.2f;
}

void RB_GetExposureLimits(vec2_t limits)
{
	VectorCopy2(tr.refdef.autoExposureMinMax, limits);
	if (backEnd.gameplayExposure.active && backEnd.gameplayExposure.mode == Rend2Camera::CAMERA_LEGACY)
	{
		limits[0] = -backEnd.gameplayExposure.bounds[1] / RB_ExposureStopScale();
		limits[1] = -backEnd.gameplayExposure.bounds[0] / RB_ExposureStopScale();
	}
}

image_t *RB_GetExposureLevels(bool automatic)
{
	if (backEnd.gameplayExposure.active)
		return tr.exposureHistoryImages[backEnd.gameplayExposure.index];
	return automatic ? tr.calcLevelsImage : tr.fixedLevelsImage;
}

static void RB_ExposurePass(FBO_t *destination, int pass, image_t *source, const vec4_t params)
{
	FBO_Bind(destination);
	GL_SetViewportAndScissor(0, 0, destination->width, destination->height);
	GL_Cull(CT_TWO_SIDED);
	GL_State(GLS_DEPTHTEST_DISABLE);
	GLSL_BindProgram(&tr.gameplayExposureShader[pass]);
	GL_BindToTMU(source, TB_COLORMAP);
	GLSL_SetUniformVec4(&tr.gameplayExposureShader[pass], UNIFORM_COLOR, params);
}

void RB_UpdateGameplayExposure(FBO_t *hdrFbo, const vec4i_t box, bool enabled)
{
	auto &history = backEnd.gameplayExposure;
	if (backEnd.viewParms.viewParmType != VPT_MAIN || backEnd.viewParms.isPortal ||
		(backEnd.refdef.rdflags & (RDF_NOWORLDMODEL | RDF_SKYBOXPORTAL | RDF_AUTOMAP)))
		return;

	if (!enabled || !r_gameplayAutoExposure->integer || !hdrFbo || !tr.exposureHistogramFbo ||
		!tr.gameplayExposureShader[0].program || box[2] <= 0 || box[3] <= 0 ||
		(backEnd.refdef.rdflags & RDF_HYPERSPACE))
	{
		history.active = false;
		return;
	}

	const int frame = tr.frameCount;
	if (history.active && history.frame == frame)
		return;
	const int mode = R_CameraMode();
	const bool physical = mode == Rend2Camera::CAMERA_PHYSICAL_AUTO;
	const int sceneTime = backEnd.refdef.time;
	const int elapsed = sceneTime - history.sceneTime;
	const int cinematic = backEnd.refdef.rdflags & RDF_CINEMATIC;
	const float scale = RB_ExposureStopScale();
	const float encodingRange = (physical ? 24.0f : 10.0f) * scale;
	const float bufferGain = scale * log2f(RB_GetCameraBufferGain());
	const float physicalScale = Rend2Camera::PositiveFinite(r_pbrPhysicalToScene->value, 1e-12f);
	float headroom = r_gameplayAutoExposureHeadroom->value;
	vec4_t toneMapParams, compareParams;
	RB_GetToneMapParams(toneMapParams);
	RB_GetOutputCompareParams(compareParams);
	if (toneMapParams[0] == 0.0f || compareParams[1] != 0.0f)
	{
		// The legacy filmic curve maps its map-defined white point to 1.
		// Leave a quarter stop before that limit for a broad bright area,
		// including when the legacy operator is shown in a comparison.
		const float white = std::max(1e-6f, backEnd.refdef.toneMinAvgMaxLinear[2]);
		const float grey = physical ?
			Rend2Camera::kReflectedLightMeterK / (100.0f * Rend2Camera::kSaturationCalibration) :
			std::max(1e-6f, backEnd.refdef.toneMinAvgMaxLinear[1]);
		const float whiteStops = (physical ? 1.0f : scale) * log2f(white / grey);
		headroom = std::min(headroom, whiteStops - 0.25f);
	}
	if (!physical)
		headroom -= bufferGain;
	float low, high, fallback;
	if (physical)
	{
		const float evOffset = bufferGain - log2f(physicalScale) +
			log2f(100.0f / Rend2Camera::kReflectedLightMeterK);
		low = r_cameraAutoEVMin->value - evOffset;
		high = r_cameraAutoEVMax->value - evOffset;
		fallback = Rend2Camera::EV100(r_cameraISO->value, r_cameraAperture->value,
			r_cameraShutterSeconds->value) - evOffset;
	}
	else
	{
		low = -backEnd.refdef.autoExposureMinMax[1] * scale;
		high = -backEnd.refdef.autoExposureMinMax[0] * scale;
		if (!backEnd.refdef.autoExposureLimitsSource)
			low -= r_gameplayAutoExposureBoost->value;
		fallback = tr.forcedLinearLight ? -2.2f : -scale;
	}
	if (!std::isfinite(low) || !std::isfinite(high))
	{
		low = -scale;
		high = 3.0f * scale;
	}
	if (low > high)
		std::swap(low, high);
	low = Com_Clamp(-encodingRange, encodingRange, low);
	high = Com_Clamp(-encodingRange, encodingRange, high);
	fallback = Com_Clamp(low, high, fallback);

	const bool reset = !history.active || history.frame != frame - 1 ||
		history.worldGeneration != backEnd.refdef.exposureWorldGeneration ||
		history.mode != mode || history.cinematic != cinematic || elapsed < 0 || elapsed > 250 ||
		history.stopScale != scale || history.bufferGain != bufferGain ||
		history.physicalScale != physicalScale || history.headroom != headroom ||
		history.bounds[0] != low || history.bounds[1] != high ||
		DistanceSquared(history.origin, backEnd.refdef.vieworg) > 256.0f * 256.0f ||
		DotProduct(history.forward, backEnd.refdef.viewaxis[0]) < 0.17f;

	if (!reset && elapsed == 0) // Paused or another draw of the same game tick.
	{
		history.frame = frame;
		return;
	}

	FBO_t *oldFbo = glState.currentFBO;
	const int timer = RB_ScreenBeginTimer("Gameplay exposure");
	if (reset || sceneTime - history.sampleTime >= 50)
	{
		const vec4_t meter = {scale, 0, 0, 0};
		const vec4_t viewport = {
			box[0] / (float)hdrFbo->width, box[1] / (float)hdrFbo->height,
			box[2] / (float)hdrFbo->width, box[3] / (float)hdrFbo->height
		};
		RB_ExposurePass(tr.exposureHistogramFbo, 0, hdrFbo->colorImage[0], meter);
		GLSL_SetUniformVec4(&tr.gameplayExposureShader[0], UNIFORM_VIEWINFO, viewport);
		RB_InstantTriangle();

		const vec4_t target = {headroom, 0, 0, fallback};
		RB_ExposurePass(tr.exposureTargetFbo, 1, tr.exposureHistogramImage, target);
		RB_InstantTriangle();
		// Keep the sampling clock aligned when a frame straddles 50 ms.
		history.sampleTime = reset ? sceneTime : sceneTime - (sceneTime - history.sampleTime) % 50;
	}

	const int next = history.index ^ 1;
	const vec4_t adapt = {reset ? 0.0f : 0.001f * elapsed, encodingRange, reset ? 1.0f : 0.0f, 0};
	const vec2_t bounds = {low, high};
	RB_ExposurePass(tr.exposureHistoryFbos[next], 2, tr.exposureTargetImage, adapt);
	GL_BindToTMU(tr.exposureHistoryImages[history.index], TB_LEVELSMAP);
	GLSL_SetUniformVec2(&tr.gameplayExposureShader[2], UNIFORM_AUTOEXPOSUREMINMAX, bounds);
	RB_InstantTriangle();
	RB_ScreenEndTimer(timer);
	FBO_Bind(oldFbo);
	GL_SetViewportAndScissor(box[0], box[1], box[2], box[3]);

	history.active = true;
	history.frame = frame;
	history.sceneTime = sceneTime;
	history.mode = mode;
	history.index = next;
	history.cinematic = cinematic;
	history.worldGeneration = backEnd.refdef.exposureWorldGeneration;
	history.headroom = headroom;
	history.bufferGain = bufferGain;
	history.physicalScale = physicalScale;
	history.stopScale = scale;
	VectorCopy2(bounds, history.bounds);
	VectorCopy(backEnd.refdef.vieworg, history.origin);
	VectorCopy(backEnd.refdef.viewaxis[0], history.forward);
}

// Screenshots can keep a pixel pack buffer bound across rendering commands.
class ExposureReadbackPack
{
public:
	ExposureReadbackPack()
	{
		qglGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING, &buffer);
		qglGetIntegerv(GL_PACK_ALIGNMENT, &alignment);
		qglBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
		qglPixelStorei(GL_PACK_ALIGNMENT, 4);
	}

	~ExposureReadbackPack()
	{
		qglPixelStorei(GL_PACK_ALIGNMENT, alignment);
		qglBindBuffer(GL_PIXEL_PACK_BUFFER, buffer);
	}

private:
	GLint buffer, alignment;
};

// PFM stores rows bottom-up, matching the resolved OpenGL attachment.
void RB_CaptureExposureInput(FBO_t *hdrFbo, const vec4i_t box)
{
	if (!hdrFbo || !r_hdr->integer || !tr.linearLight ||
		backEnd.viewParms.viewParmType != VPT_MAIN || backEnd.viewParms.isPortal ||
		(backEnd.refdef.rdflags & (RDF_NOWORLDMODEL | RDF_SKYBOXPORTAL | RDF_AUTOMAP | RDF_HYPERSPACE)) ||
		box[0] < 0 || box[1] < 0 || box[2] <= 0 || box[3] <= 0 ||
		box[2] > hdrFbo->width - box[0] || box[3] > hdrFbo->height - box[1])
		return;

	const int capture = r_cameraCaptureHDR->integer;
	ri.Cvar_Set("r_cameraCaptureHDR", "0");
	char name[MAX_QPATH];
	Com_sprintf(name, sizeof(name), "screenshots/exposure-%06d.pfm", capture);
	const size_t samples = size_t(box[2]) * box[3] * 3;
	if (samples > INT_MAX / sizeof(float) || ri.FS_FileExists(name))
	{
		ri.Printf(PRINT_WARNING, "ExposureCapture: cannot write %s (size or existing file)\n", name);
		return;
	}

	std::vector<float> pixels(samples);
	{
		ExposureReadbackPack pack;
		FBO_t *previous = glState.currentFBO;
		FBO_Bind(hdrFbo);
		qglReadPixels(box[0], box[1], box[2], box[3], GL_RGB, GL_FLOAT, pixels.data());
		FBO_Bind(previous);
	}
	// PFM uses the sign of its scale to identify the byte order.
	const unsigned short endian = 1;
	const bool littleEndian = *reinterpret_cast<const byte *>(&endian) == 1;
	char header[64];
	Com_sprintf(header, sizeof(header), "PF\n%d %d\n%s1.0\n", box[2], box[3], littleEndian ? "-" : "");
	const fileHandle_t file = ri.FS_FOpenFileWrite(name, qfalse);
	const int headerSize = static_cast<int>(strlen(header));
	const int dataSize = static_cast<int>(pixels.size() * sizeof(float));
	bool written = false;
	if (file)
	{
		written = ri.FS_Write(header, headerSize, file) == headerSize &&
			ri.FS_Write(pixels.data(), dataSize, file) == dataSize;
		ri.FS_FCloseFile(file);
	}
	if (!written)
	{
		ri.Printf(PRINT_WARNING, "ExposureCapture: write failed for %s\n", name);
		return;
	}
	ri.Printf(PRINT_ALL, "ExposureCapture id=%d frame=%d time=%d\n",
		capture, tr.frameCount, backEnd.refdef.time);
}

static void RB_CameraDebug(bool automatic, bool hasLegacyTarget)
{
	static int lastPrintTime;
	if (!r_cameraDebug->integer)
		return;
	const int now = ri.Milliseconds();
	if (r_cameraDebug->integer == 1 && now - lastPrintTime < 1000)
		return;
	lastPrintTime = now;

	const int mode = R_CameraMode();
	const bool physical = mode != Rend2Camera::CAMERA_LEGACY;
	const bool gameplay = backEnd.gameplayExposure.active;
	const float scale = RB_ExposureStopScale();
	const float range = physical ? 24.0f : 10.0f;
	const float buffer = log2f(RB_GetCameraBufferGain()) * scale;
	const float unitScale = Rend2Camera::PositiveFinite(r_pbrPhysicalToScene->value, 1e-12f);
	float adapted = (tr.forcedLinearLight ? -2.2f : -scale);
	float raw = adapted, requested = adapted;
	float p92 = 0.0f, black = -1.0f;
	FBO_t *oldFbo = glState.currentFBO;
	if (gameplay || hasLegacyTarget)
	{
		ExposureReadbackPack pack;
		float values[4] = {};
		FBO_Bind(gameplay ? tr.exposureTargetFbo : tr.targetLevelsFbo);
		qglReadPixels(0, 0, 1, 1, GL_RGBA, GL_FLOAT, values);
		raw = gameplay ? values[0] : (2.0f * values[1] - 1.0f) * range * scale;
		requested = gameplay ? values[1] : raw;
		if (gameplay)
		{
			p92 = values[2];
			black = values[3];
		}
		FBO_Bind(gameplay ? tr.exposureHistoryFbos[backEnd.gameplayExposure.index] : tr.calcLevelsFbo);
		qglReadPixels(0, 0, 1, 1, GL_RGBA, GL_FLOAT, values);
		adapted = (2.0f * values[1] - 1.0f) * range * scale;
		FBO_Bind(oldFbo);
	}

	const char *modeName = physical ? (automatic ? "physical-auto" : "physical-manual") :
		(automatic ? "legacy-auto" : "legacy-fixed");
	const char *source = "manual";
	float current, target, low, high, gain;
	if (physical)
	{
		source = automatic ? "camera-EV" : "manual";
		const float evOffset = buffer - log2f(unitScale) +
			log2f(100.0f / Rend2Camera::kReflectedLightMeterK);
		low = std::min(r_cameraAutoEVMin->value, r_cameraAutoEVMax->value);
		high = std::max(r_cameraAutoEVMin->value, r_cameraAutoEVMax->value);
		current = automatic ? Com_Clamp(low, high, adapted + evOffset) :
			Rend2Camera::EV100(r_cameraISO->value, r_cameraAperture->value, r_cameraShutterSeconds->value);
		target = automatic ? Com_Clamp(low, high, requested + evOffset) : current;
		gain = log2f(Rend2Camera::SceneExposure(current, unitScale, r_exposureCompensation->value));
	}
	else
	{
		const int limitsSource = backEnd.refdef.autoExposureLimitsSource;
		source = limitsSource == 2 ? "override" : (limitsSource == 1 ? "map" : "default");
		vec2_t limits;
		RB_GetExposureLimits(limits);
		low = -limits[1] * scale;
		high = -limits[0] * scale;
		current = Com_Clamp(low, high, adapted);
		target = Com_Clamp(low, high, requested);
		gain = scale * log2f(std::max(backEnd.refdef.toneMinAvgMaxLinear[1], 1e-10f)) -
			current + r_exposureCompensation->value;
	}

	const auto &ref = backEnd.refdef;
	ri.Printf(PRINT_ALL,
		"EXPOSURE|t=%d frame=%d dtMs=%.3f mode=%s meter=%s limits=%s low=%.4f high=%.4f "
		"raw=%.4f requested=%.4f adapted=%.4f target=%.4f applied=%.4f gain=%.4f bound=%d "
		"p92=%.4f weightedBlack=%.4f buffer=%.4f gamma=%.1f overbright=%d sceneScale=%.8g physicalLighting=%d "
		"comp=%.3f cinematic=%d origin=%.3f,%.3f,%.3f forward=%.5f,%.5f,%.5f\n",
		ref.time, tr.frameCount, ref.frameTime, modeName, gameplay ? "gameplay" : "old", source,
		low, high, raw, requested, adapted, target, current, gain,
		int(automatic && (current <= low + 0.001f || current >= high - 0.001f)),
		p92, black, buffer, scale, tr.overbrightBits, unitScale, r_pbrPhysical->integer,
		r_exposureCompensation->value, (ref.rdflags & RDF_CINEMATIC) != 0,
		ref.vieworg[0], ref.vieworg[1], ref.vieworg[2],
		ref.viewaxis[0][0], ref.viewaxis[0][1], ref.viewaxis[0][2]);
}

static float RB_ExposureDecode(float value)
{
	if (!std::isfinite(value) || value <= 0.0f)
		return 0.0f;
	return value <= 0.04045f ? value / 12.92f : powf((value + 0.055f) / 1.055f, 2.4f);
}

void RB_ExposureDebugPixels(FBO_t *hdrFbo, const vec4i_t box)
{
	if (r_cameraDebug->integer < 3 || !hdrFbo || box[2] <= 0 || box[3] <= 0)
		return;

	const int width = box[2], height = box[3];
	const size_t pixels = size_t(width) * height;
	std::vector<float> hdr(pixels * 4);
	std::vector<byte> ldr(pixels * 4);
	ExposureReadbackPack pack;
	FBO_Bind(hdrFbo);
	qglReadPixels(box[0], box[1], width, height, GL_RGBA, GL_FLOAT, hdr.data());
	FBO_Bind(NULL);
	qglReadPixels(box[0], box[1], width, height, GL_RGBA, GL_UNSIGNED_BYTE, ldr.data());

	vec4_t roi;
	if (sscanf(r_cameraDebugRegion->string, "%f %f %f %f", &roi[0], &roi[1], &roi[2], &roi[3]) != 4 ||
		!std::isfinite(roi[0]) || !std::isfinite(roi[1]) || !std::isfinite(roi[2]) || !std::isfinite(roi[3]))
		VectorSet4(roi, 0.4f, 0.4f, 0.6f, 0.6f);
	const int x0 = int(Com_Clamp(0.0f, 1.0f, roi[0]) * (width - 1));
	const int y0 = int(Com_Clamp(0.0f, 1.0f, roi[1]) * (height - 1));
	const int x1 = int(Com_Clamp(0.0f, 1.0f, roi[2]) * (width - 1));
	const int y1 = int(Com_Clamp(0.0f, 1.0f, roi[3]) * (height - 1));
	const float blackLevel = exp2f(-15.0f / RB_ExposureStopScale());
	size_t black = 0, hdrClipped = 0, ldrClipped = 0, roiCount = 0;
	double hdrRoi = 0.0, ldrRoi = 0.0;
	const vec3_t luminance = {0.2126f, 0.7152f, 0.0722f};
	for (int y = 0; y < height; ++y)
	{
		for (int x = 0; x < width; ++x)
		{
			const size_t i = 4 * (size_t(y) * width + x);
			const float *rgb = &hdr[i];
			const byte *display = &ldr[i];
			black += !(DotProduct(rgb, luminance) > blackLevel);
			hdrClipped += !std::isfinite(rgb[0]) || !std::isfinite(rgb[1]) || !std::isfinite(rgb[2]) ||
				std::max(rgb[0], std::max(rgb[1], rgb[2])) >= 65504.0f;
			ldrClipped += std::max(display[0], std::max(display[1], display[2])) >= 254;
			if (x < x0 || x > x1 || y < y0 || y > y1)
				continue;

			for (int channel = 0; channel < 3; ++channel)
			{
				const float input = std::isfinite(rgb[channel]) ? std::max(rgb[channel], 0.0f) : 0.0f;
				hdrRoi += luminance[channel] * (tr.linearLight ? input : RB_ExposureDecode(input));
				ldrRoi += luminance[channel] * RB_ExposureDecode(display[channel] / 255.0f);
			}
			++roiCount;
		}
	}
	ri.Printf(PRINT_ALL,
		"EXPOSURE_PIXELS|t=%d frame=%d black=%.7f hdrClip=%.7f ldrClip=%.7f roi=%d,%d,%d,%d hdrY=%.8g ldrY=%.8g\n",
		backEnd.refdef.time, tr.frameCount, double(black) / pixels, double(hdrClipped) / pixels,
		double(ldrClipped) / pixels, x0, y0, x1, y1, hdrRoi / std::max<size_t>(1, roiCount),
		ldrRoi / std::max<size_t>(1, roiCount));
}

/*
=============
RB_GetColorGrading

LUT and u_ColorGradingParams for the shared output transform. Without a LUT
the identity LUT is bound and grading is off.
=============
*/
void RB_GetColorGrading(image_t **lut, vec4_t params)
{
	image_t *image = tr.colorGradingLutImage;
	const float intensity = r_colorGradingIntensity->value;

	if (!image || !r_colorGrading->integer || intensity <= 0.0f || R_CompareOff(RC_COLORGRADING))
	{
		*lut = tr.identityLutImage;
		VectorSet4(params, 0.0f, 0.0f, 2.0f, 0.0f);
		return;
	}

	// r_colorGradingCompare 1: ungraded left of the split line (w)
	const float splitX = R_CompareSplitX(RC_COLORGRADING);
	*lut = image;
	params[0] = splitX >= 0.0f ? 2.0f : 1.0f;
	params[1] = intensity;
	params[2] = (float)image->width;
	params[3] = splitX;
}

/*
=============
RB_GetOutputCompareParams

u_CompareParams of the output transform (tonemap, refraction): x = split
line, y = r_toneMapCompare (1 split, 2 strips, 0 none), z = highlight rolloff, w = split
line of r_smaaCompare (-1 none)
=============
*/
void RB_GetOutputCompareParams(vec4_t params)
{
	const int toneMap = R_CompareMode(RC_TONEMAP);
	// w: r_smaaCompare 1 (SMAA 1x programs), not T2x: its jitter moves the whole view
	VectorSet4(params, backEnd.refdef.compareSplitX,
		toneMap == COMPARE_SPLIT ? 1.0f : (toneMap == COMPARE_OFF + 1 ? 2.0f : 0.0f),
		(float)r_cameraHighlightRolloff->integer,
		R_SMAAMode() == 1 ? R_CompareSplitX(RC_SMAA) : -1.0f);
	if (toneMap == COMPARE_SPLIT && backEnd.refdef.compareSplitX < 0.0f)
		params[1] = 0.0f;
}

/*
=============
R_BloomMode

r_bloom as drawn: r_bloomCompare 2 turns HDR bloom (1) back into the original
dynamic glow (-1) without touching r_bloom
=============
*/
int R_BloomMode(void)
{
	if (r_bloom->integer == 1 && R_CompareOff(RC_BLOOM))
		return -1;
	return r_bloom->integer;
}

void RB_ToneMap(FBO_t *hdrFbo, vec4i_t hdrBox, FBO_t *ldrFbo, vec4i_t ldrBox, int autoExposure)
{
	vec4i_t srcBox, dstBox;
	vec4_t color;
	static int lastFrameCount = 0;
	static int lastMeterCameraMode = -1;
	static qboolean warnedCameraExposure = qfalse;
	const qboolean physicalCamera = (qboolean)(R_CameraMode() !=
		Rend2Camera::CAMERA_LEGACY);
	const bool gameplay = backEnd.gameplayExposure.active;
	const bool meterScene = !gameplay && (autoExposure ||
		(physicalCamera && r_cameraDebug->integer));
	static bool usedGameplay;
	if (usedGameplay && !gameplay)
	{
		// Force a fresh legacy sample instead of resuming its dormant target.
		lastFrameCount = 0;
		lastMeterCameraMode = -2;
	}
	usedGameplay = gameplay;

	if (physicalCamera && r_cameraExposure->value != 0.0f && !warnedCameraExposure)
	{
		ri.Printf(PRINT_WARNING,
			"r_cameraExposure is legacy-only and is ignored in physical camera modes; use r_exposureCompensation for an artistic EV bias\n");
		warnedCameraExposure = qtrue;
	}

	if (meterScene)
	{
		if (lastFrameCount == 0 || tr.frameCount < lastFrameCount || tr.frameCount - lastFrameCount > 5)
		{
			// determine average log luminance
			FBO_t *srcFbo, *dstFbo, *tmp;
			int size = 256;

			lastFrameCount = tr.frameCount;

			VectorSet4(dstBox, 0, 0, size, size);

			vec4_t meterParams = {physicalCamera ? 24.0f : 10.0f, 1.0f, 1.0f, 1.0f};
			FBO_Blit(hdrFbo, hdrBox, NULL, tr.textureScratchFbo[0], dstBox,
				&tr.calclevels4xShader[0], meterParams, 0);

			srcFbo = tr.textureScratchFbo[0];
			dstFbo = tr.textureScratchFbo[1];

			// downscale to 1x1 texture
			while (size > 1)
			{
				VectorSet4(srcBox, 0, 0, size, size);
				size >>= 1;
				VectorSet4(dstBox, 0, 0, size, size);

				if (size == 1)
					dstFbo = tr.targetLevelsFbo;

				FBO_Blit(srcFbo, srcBox, NULL, dstFbo, dstBox, &tr.calclevels4xShader[1], NULL, 0);

				tmp = srcFbo;
				srcFbo = dstFbo;
				dstFbo = tmp;
			}
		}

		// blend with old log luminance for gradual change
		VectorSet4(srcBox, 0, 0, 0, 0);

		color[0] =
		color[1] =
		color[2] = 1.0f;

		// The two modes deliberately use different levels encodings (+/-10 for
		// exact legacy behavior, +/-24 for the physical meter). Do not blend
		// incompatible encodings across a live mode switch.
		const qboolean resetMeter = (qboolean)(
			(lastMeterCameraMode >= 0 && lastMeterCameraMode != R_CameraMode()) ||
			(lastMeterCameraMode == -1 && physicalCamera) || lastMeterCameraMode == -2);
		color[3] = resetMeter ? 1.0f :
			Com_Clamp(0.0f, 1.0f, 0.001f * backEnd.refdef.frameTime);
		FBO_Blit(tr.targetLevelsFbo, srcBox, NULL, tr.calcLevelsFbo, NULL,  NULL, color, GLS_SRCBLEND_SRC_ALPHA | GLS_DSTBLEND_ONE_MINUS_SRC_ALPHA);
		lastMeterCameraMode = R_CameraMode();

	}

	RB_CameraDebug(autoExposure != 0, meterScene);

	// tonemap
	color[0] =
	color[1] =
	color[2] = RB_GetCameraBufferGain();
	color[3] = 1.0f;

	GL_BindToTMU(RB_GetExposureLevels(autoExposure != 0), TB_LEVELSMAP);

	vec4_t toneMapParams;
	RB_GetToneMapParams(toneMapParams);
	vec4_t cameraParams, cameraAutoParams;
	RB_GetCameraParams(cameraParams, cameraAutoParams);

	image_t *colorGradingLut;
	vec4_t colorGradingParams;
	RB_GetColorGrading(&colorGradingLut, colorGradingParams);
	GL_BindToTMU(colorGradingLut, TB_COLORGRADINGLUT);

	bool srgbTransform = tr.linearLight == qtrue;
	shaderProgram_t *shader = srgbTransform ? &tr.tonemapShader[1] : &tr.tonemapShader[0];

	if (r_smaa->integer == 1)
	{
		// r_smaaCompare 2 with the r_smaa 1 program: black blend weights
		// blend nothing (RB_SMAAEdgesAndWeights is skipped)
		if (R_SMAAMode() != 1)
		{
			FBO_Bind(tr.smaaBlendFbo);
			GL_SetViewportAndScissor(0, 0, tr.smaaBlendFbo->width, tr.smaaBlendFbo->height);
			qglClearBufferfv(GL_COLOR, 0, colorBlack);
		}
		GL_BindToTMU(tr.smaaBlendImage, 2);
	}

	FBO_Bind(NULL);
	GL_SetViewportAndScissor(ldrBox[0], ldrBox[1], ldrBox[2], ldrBox[3]);
	GL_Cull(CT_TWO_SIDED);
	GL_State(GLS_DEPTHTEST_DISABLE);
	GLSL_BindProgram(shader);
	GL_BindToTMU(hdrFbo->colorImage[0], TB_COLORMAP);
	// y: r_bloomCompare 1, no HDR bloom left of this window x
	vec4_t bloomParams = {0, -1, 0, 0};
	if (RB_ModernBloomActive())
	{
		bloomParams[0] = r_bloomIntensity->value;
		bloomParams[1] = R_CompareSplitX(RC_BLOOM);
		GL_BindToTMU(tr.glowFboScaled[1]->colorImage[0], TB_SPECULARMAP);
	}
	GLSL_SetUniformVec4(shader, UNIFORM_BLOOMPARAMS, bloomParams);
	vec4_t compareParams;
	RB_GetOutputCompareParams(compareParams);
	GLSL_SetUniformVec4(shader, UNIFORM_COMPAREPARAMS, compareParams);
	GLSL_SetUniformVec4(shader, UNIFORM_COLOR, color);
	vec2_t limits;
	RB_GetExposureLimits(limits);
	GLSL_SetUniformVec2(shader, UNIFORM_AUTOEXPOSUREMINMAX, limits);
	GLSL_SetUniformVec3(shader, UNIFORM_TONEMINAVGMAXLINEAR, tr.refdef.toneMinAvgMaxLinear);
	GLSL_SetUniformVec4(shader, UNIFORM_TONEMAPPARAMS, toneMapParams);
	GLSL_SetUniformVec4(shader, UNIFORM_CAMERAPARAMS, cameraParams);
	GLSL_SetUniformVec4(shader, UNIFORM_CAMERAAUTOPARAMS, cameraAutoParams);
	GLSL_SetUniformVec4(shader, UNIFORM_COLORGRADINGPARAMS, colorGradingParams);
	RB_InstantTriangle();
}

/*
=============
RB_BokehBlur


Blurs a part of one framebuffer to another.

Framebuffers can be identical.
=============
*/
void RB_BokehBlur(FBO_t *src, vec4i_t srcBox, FBO_t *dst, vec4i_t dstBox, float blur)
{
//	vec4i_t srcBox, dstBox;
	vec4_t color;

	blur *= 10.0f;

	if (blur < 0.004f)
		return;

	// bokeh blur
	if (blur > 0.0f)
	{
		vec4i_t quarterBox;

		quarterBox[0] = 0;
		quarterBox[1] = tr.quarterFbo[0]->height;
		quarterBox[2] = tr.quarterFbo[0]->width;
		quarterBox[3] = -tr.quarterFbo[0]->height;

		// create a quarter texture
		//FBO_Blit(NULL, NULL, NULL, tr.quarterFbo[0], NULL, NULL, NULL, 0);
		FBO_FastBlit(src, srcBox, tr.quarterFbo[0], quarterBox, GL_COLOR_BUFFER_BIT, GL_LINEAR);
	}

#ifndef HQ_BLUR
	if (blur > 1.0f)
	{
		// create a 1/16th texture
		//FBO_Blit(tr.quarterFbo[0], NULL, NULL, tr.textureScratchFbo[0], NULL, NULL, NULL, 0);
		FBO_FastBlit(tr.quarterFbo[0], NULL, tr.textureScratchFbo[0], NULL, GL_COLOR_BUFFER_BIT, GL_LINEAR);
	}
#endif

	if (blur > 0.0f && blur <= 1.0f)
	{
		// Crossfade original with quarter texture
		VectorSet4(color, 1, 1, 1, blur);

		FBO_Blit(tr.quarterFbo[0], NULL, NULL, dst, dstBox, NULL, color, GLS_SRCBLEND_SRC_ALPHA | GLS_DSTBLEND_ONE_MINUS_SRC_ALPHA);
	}
#ifndef HQ_BLUR
	// ok blur, but can see some pixelization
	else if (blur > 1.0f && blur <= 2.0f)
	{
		// crossfade quarter texture with 1/16th texture
		FBO_Blit(tr.quarterFbo[0], NULL, NULL, dst, dstBox, NULL, NULL, 0);

		VectorSet4(color, 1, 1, 1, blur - 1.0f);

		FBO_Blit(tr.textureScratchFbo[0], NULL, NULL, dst, dstBox, NULL, color, GLS_SRCBLEND_SRC_ALPHA | GLS_DSTBLEND_ONE_MINUS_SRC_ALPHA);
	}
	else if (blur > 2.0f)
	{
		// blur 1/16th texture then replace
		int i;

		for (i = 0; i < 2; i++)
		{
			vec2_t blurTexScale;
			float subblur;

			subblur = ((blur - 2.0f) / 2.0f) / 3.0f * (float)(i + 1);

			blurTexScale[0] =
			blurTexScale[1] = subblur;

			color[0] =
			color[1] =
			color[2] = 0.5f;
			color[3] = 1.0f;

			if (i != 0)
				FBO_Blit(tr.textureScratchFbo[0], NULL, blurTexScale, tr.textureScratchFbo[1], NULL, &tr.bokehShader, color, GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE);
			else
				FBO_Blit(tr.textureScratchFbo[0], NULL, blurTexScale, tr.textureScratchFbo[1], NULL, &tr.bokehShader, color, 0);
		}

		FBO_Blit(tr.textureScratchFbo[1], NULL, NULL, dst, dstBox, &tr.textureColorShader[TEXCOLORDEF_USE_VERTICES], NULL, 0);
	}
#else // higher quality blur, but slower
	else if (blur > 1.0f)
	{
		// blur quarter texture then replace
		int i;

		src = tr.quarterFbo[0];
		dst = tr.quarterFbo[1];

		VectorSet4(color, 0.5f, 0.5f, 0.5f, 1);

		for (i = 0; i < 2; i++)
		{
			vec2_t blurTexScale;
			float subblur;

			subblur = (blur - 1.0f) / 2.0f * (float)(i + 1);

			blurTexScale[0] =
			blurTexScale[1] = subblur;

			color[0] =
			color[1] =
			color[2] = 1.0f;
			if (i != 0)
				color[3] = 1.0f;
			else
				color[3] = 0.5f;

			FBO_Blit(tr.quarterFbo[0], NULL, blurTexScale, tr.quarterFbo[1], NULL, &tr.bokehShader, color, GLS_SRCBLEND_SRC_ALPHA | GLS_DSTBLEND_ONE_MINUS_SRC_ALPHA);
		}

		FBO_Blit(tr.quarterFbo[1], NULL, NULL, dst, dstBox, &tr.textureColorShader, NULL, 0);
	}
#endif
}


static void RB_RadialBlur(FBO_t *srcFbo, FBO_t *dstFbo, int passes, float stretch, float x, float y, float w, float h, float xcenter, float ycenter, float alpha)
{
	vec4i_t srcBox, dstBox;
	vec4_t color;
	const float inc = 1.f / passes;
	const float mul = powf(stretch, inc);
	float scale;

	{
		vec2_t texScale;

		texScale[0] =
		texScale[1] = 1.0f;

		alpha *= inc;
		VectorSet4(color, alpha, alpha, alpha, 1.0f);

		VectorSet4(srcBox, 0, 0, srcFbo->width, srcFbo->height);
		VectorSet4(dstBox, x, y, w, h);
		FBO_Blit(srcFbo, srcBox, texScale, dstFbo, dstBox, &tr.textureColorShader[TEXCOLORDEF_USE_VERTICES], color, 0);

		--passes;
		scale = mul;
		while (passes > 0)
		{
			float iscale = 1.f / scale;
			float s0 = xcenter * (1.f - iscale);
			float t0 = (1.0f - ycenter) * (1.f - iscale);
			float s1 = iscale + s0;
			float t1 = iscale + t0;

			if (srcFbo)
			{
				srcBox[0] = s0 * srcFbo->width;
				srcBox[1] = t0 * srcFbo->height;
				srcBox[2] = (s1 - s0) * srcFbo->width;
				srcBox[3] = (t1 - t0) * srcFbo->height;
			}
			else
			{
				srcBox[0] = s0 * glConfig.vidWidth;
				srcBox[1] = t0 * glConfig.vidHeight;
				srcBox[2] = (s1 - s0) * glConfig.vidWidth;
				srcBox[3] = (t1 - t0) * glConfig.vidHeight;
			}

			FBO_Blit(srcFbo, srcBox, texScale, dstFbo, dstBox, &tr.textureColorShader[TEXCOLORDEF_USE_VERTICES], color, GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE );

			scale *= mul;
			--passes;
		}
	}
}


static qboolean RB_UpdateSunFlareVis(void)
{
	GLuint sampleCount = 0;

	tr.sunFlareQueryIndex ^= 1;
	if (!tr.sunFlareQueryActive[tr.sunFlareQueryIndex])
		return qtrue;

	/* debug code */
	if (0)
	{
		int iter;
		for (iter=0 ; ; ++iter)
		{
			GLint available = 0;
			qglGetQueryObjectiv(tr.sunFlareQuery[tr.sunFlareQueryIndex], GL_QUERY_RESULT_AVAILABLE, &available);
			if (available)
				break;
		}

		ri.Printf(PRINT_DEVELOPER, "Waited %d iterations\n", iter);
	}

	qglGetQueryObjectuiv(tr.sunFlareQuery[tr.sunFlareQueryIndex], GL_QUERY_RESULT, &sampleCount);
	return (qboolean)(sampleCount > 0);
}

void RB_SunRays(FBO_t *srcFbo, vec4i_t srcBox, FBO_t *dstFbo, vec4i_t dstBox)
{
	vec4_t color;
	float dot;
	const float cutoff = 0.25f;
	qboolean colorize = qtrue;

//	float w, h, w2, h2;
	matrix_t mvp;
	vec4_t pos, hpos;

	dot = DotProduct((backEnd.refdef.resolvedSun.canonical ? backEnd.refdef.sunDir : tr.sunDirection), backEnd.viewParms.ori.axis[0]);
	if (dot < cutoff)
		return;

	if (!RB_UpdateSunFlareVis())
		return;

	// From RB_DrawSun()
	{
		float dist;
		matrix_t trans, model;

		Matrix16Translation( backEnd.viewParms.ori.origin, trans );
		Matrix16Multiply( backEnd.viewParms.world.modelViewMatrix, trans, model );
		Matrix16Multiply(backEnd.viewParms.projectionMatrix, model, mvp);

		dist = backEnd.viewParms.zFar / 1.75;		// div sqrt(3)

		VectorScale( (backEnd.refdef.resolvedSun.canonical ? backEnd.refdef.sunDir : tr.sunDirection), dist, pos );
	}

	// project sun point
	//Matrix16Multiply(backEnd.viewParms.projectionMatrix, backEnd.viewParms.world.modelViewMatrix, mvp);
	Matrix16Transform(mvp, pos, hpos);

	// transform to UV coords
	hpos[3] = 0.5f / hpos[3];

	pos[0] = 0.5f + hpos[0] * hpos[3];
	pos[1] = 0.5f + hpos[1] * hpos[3];

	// initialize quarter buffers
	{
		float mul = 1.f;
		vec2_t texScale;
		vec4i_t rayBox, quarterBox;

		texScale[0] =
		texScale[1] = 1.0f;

		VectorSet4(color, mul, mul, mul, 1);

		if (srcFbo)
		{
			rayBox[0] = srcBox[0] * tr.sunRaysFbo->width  / srcFbo->width;
			rayBox[1] = srcBox[1] * tr.sunRaysFbo->height / srcFbo->height;
			rayBox[2] = srcBox[2] * tr.sunRaysFbo->width  / srcFbo->width;
			rayBox[3] = srcBox[3] * tr.sunRaysFbo->height / srcFbo->height;
		}
		else
		{
			rayBox[0] = srcBox[0] * tr.sunRaysFbo->width  / glConfig.vidWidth;
			rayBox[1] = srcBox[1] * tr.sunRaysFbo->height / glConfig.vidHeight;
			rayBox[2] = srcBox[2] * tr.sunRaysFbo->width  / glConfig.vidWidth;
			rayBox[3] = srcBox[3] * tr.sunRaysFbo->height / glConfig.vidHeight;
		}

		quarterBox[0] = 0;
		quarterBox[1] = tr.quarterFbo[0]->height;
		quarterBox[2] = tr.quarterFbo[0]->width;
		quarterBox[3] = -tr.quarterFbo[0]->height;

		// first, downsample the framebuffer
		if (colorize)
		{
			FBO_FastBlit(srcFbo, srcBox, tr.quarterFbo[0], quarterBox, GL_COLOR_BUFFER_BIT, GL_LINEAR);
			FBO_Blit(tr.sunRaysFbo, rayBox, NULL, tr.quarterFbo[0], quarterBox, NULL, color, GLS_SRCBLEND_DST_COLOR | GLS_DSTBLEND_ZERO);
		}
		else
		{
			FBO_FastBlit(tr.sunRaysFbo, rayBox, tr.quarterFbo[0], quarterBox, GL_COLOR_BUFFER_BIT, GL_LINEAR);
		}
	}

	// radial blur passes, ping-ponging between the two quarter-size buffers
	{
		const float stretch_add = 2.f/3.f;
		float stretch = 1.f + stretch_add;
		int i;
		for (i=0; i<2; ++i)
		{
			RB_RadialBlur(tr.quarterFbo[i&1], tr.quarterFbo[(~i) & 1], 5, stretch, 0.f, 0.f, tr.quarterFbo[0]->width, tr.quarterFbo[0]->height, pos[0], pos[1], 1.125f);
			stretch += stretch_add;
		}
	}

	// add result back on top of the main buffer
	{
		float mul = 1.f;
		vec2_t texScale;

		texScale[0] =
		texScale[1] = 1.0f;

		VectorSet4(color, mul, mul, mul, 1);

		FBO_Blit(tr.quarterFbo[0], NULL, texScale, dstFbo, dstBox, &tr.textureColorShader[TEXCOLORDEF_USE_VERTICES], color, GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE);
	}
}

static void RB_BlurAxis(FBO_t *srcFbo, FBO_t *dstFbo, float strength, qboolean horizontal)
{
	float dx, dy;
	float xmul, ymul;
	float weights[3] = {
		0.227027027f,
		0.316216216f,
		0.070270270f,
	};
	float offsets[3] = {
		0.f,
		1.3846153846f,
		3.2307692308f,
	};

	xmul = horizontal;
	ymul = 1.f - xmul;

	xmul *= strength;
	ymul *= strength;

	{
		vec4i_t srcBox, dstBox;
		vec4_t color;
		vec2_t texScale;

		texScale[0] =
		texScale[1] = 1.0f;

		VectorSet4(color, weights[0], weights[0], weights[0], 1.0f);
		VectorSet4(srcBox, 0, 0, srcFbo->width, srcFbo->height);
		VectorSet4(dstBox, 0, 0, dstFbo->width, dstFbo->height);
		FBO_Blit(srcFbo, srcBox, texScale, dstFbo, dstBox, &tr.textureColorShader[TEXCOLORDEF_USE_VERTICES], color, 0 );

		VectorSet4(color, weights[1], weights[1], weights[1], 1.0f);
		dx = offsets[1] * xmul;
		dy = offsets[1] * ymul;
		VectorSet4(srcBox, dx, dy, srcFbo->width, srcFbo->height);
		FBO_Blit(srcFbo, srcBox, texScale, dstFbo, dstBox, &tr.textureColorShader[TEXCOLORDEF_USE_VERTICES], color, GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE );
		VectorSet4(srcBox, -dx, -dy, srcFbo->width, srcFbo->height);
		FBO_Blit(srcFbo, srcBox, texScale, dstFbo, dstBox, &tr.textureColorShader[TEXCOLORDEF_USE_VERTICES], color, GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE );

		VectorSet4(color, weights[2], weights[2], weights[2], 1.0f);
		dx = offsets[2] * xmul;
		dy = offsets[2] * ymul;
		VectorSet4(srcBox, dx, dy, srcFbo->width, srcFbo->height);
		FBO_Blit(srcFbo, srcBox, texScale, dstFbo, dstBox, &tr.textureColorShader[TEXCOLORDEF_USE_VERTICES], color, GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE );
		VectorSet4(srcBox, -dx, -dy, srcFbo->width, srcFbo->height);
		FBO_Blit(srcFbo, srcBox, texScale, dstFbo, dstBox, &tr.textureColorShader[TEXCOLORDEF_USE_VERTICES], color, GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE );
	}
}

void RB_HBlur(FBO_t *srcFbo, FBO_t *dstFbo, float strength)
{
	RB_BlurAxis(srcFbo, dstFbo, strength, qtrue);
}

void RB_VBlur(FBO_t *srcFbo, FBO_t *dstFbo, float strength)
{
	RB_BlurAxis(srcFbo, dstFbo, strength, qfalse);
}

void RB_GaussianBlur(FBO_t *srcFbo, FBO_t *intermediateFbo, FBO_t *dstFbo, float spread)
{
	// Blur X
	vec2_t scale;
	VectorSet2 (scale, spread, spread);

	FBO_Blit (srcFbo, NULL, scale, intermediateFbo, NULL, &tr.gaussianBlurShader[0], NULL, GLS_SRCBLEND_ONE | GLS_DSTBLEND_ZERO);

	// Blur Y
	FBO_Blit (intermediateFbo, NULL, scale, dstFbo, NULL, &tr.gaussianBlurShader[1], NULL, GLS_SRCBLEND_ONE | GLS_DSTBLEND_ZERO);
}

void RB_BloomDownscale(image_t *sourceImage, FBO_t *destFBO, qboolean rainLensFieldActive)
{
	vec2_t invTexRes = { 1.0f / sourceImage->width, 1.0f / sourceImage->height };

	FBO_Bind(destFBO);
	GL_State(GLS_DEPTHTEST_DISABLE);
	GL_SetViewportAndScissor(0, 0, destFBO->width, destFBO->height);
	qglClearBufferfv(GL_COLOR, 0, colorBlack);

	GLSL_BindProgram(&tr.dglowDownsample);
	GLSL_SetUniformVec2(&tr.dglowDownsample, UNIFORM_INVTEXRES, invTexRes);
	vec4_t lensParams = {rainLensFieldActive ? 1.0f : 0.0f, 0.0f,
		R_RainLensRefractionScale(), 0.0f};
	GLSL_SetUniformVec4(&tr.dglowDownsample, UNIFORM_RAINLENSPARAMS, lensParams);
	GL_BindToTMU(sourceImage, 0);
	GL_BindToTMU(rainLensFieldActive ? tr.rainLensFieldImage : tr.whiteImage, TB_LIGHTMAP);

	// Draw fullscreen triangle
	qglDrawArrays(GL_TRIANGLES, 0, 3);
}

void RB_BloomDownscale(FBO_t *sourceFBO, FBO_t *destFBO)
{
	RB_BloomDownscale(sourceFBO->colorImage[0], destFBO);
}

void RB_BloomUpscale(FBO_t *sourceFBO, FBO_t *destFBO)
{
	image_t *sourceImage = sourceFBO->colorImage[0];
	vec2_t invTexRes = { 1.0f / sourceImage->width, 1.0f / sourceImage->height };

	FBO_Bind(destFBO);
	GL_State(GLS_DEPTHTEST_DISABLE);
	GL_SetViewportAndScissor(0, 0, destFBO->width, destFBO->height);
	qglClearBufferfv(GL_COLOR, 0, colorBlack);

	GLSL_BindProgram(&tr.dglowUpsample);
	GLSL_SetUniformFloat(&tr.dglowUpsample, UNIFORM_BLOOMSTRENGTH, 1.0f);
	GLSL_SetUniformVec2(&tr.dglowUpsample, UNIFORM_INVTEXRES, invTexRes);
	GL_BindToTMU(sourceImage, 0);

	// Draw fullscreen triangle
	qglDrawArrays(GL_TRIANGLES, 0, 3);
}

/*
=============
R_CameraMode

r_cameraMode as drawn: r_cameraCompare 2 is the original exposure (0)
=============
*/
int R_CameraMode(void)
{
	return R_CompareOff(RC_CAMERA) ? 0 : r_cameraMode->integer;
}

/*
=============
R_SMAAMode

r_smaa as drawn: r_smaaCompare 2 turns it off without vid_restart (no
jitter, no edges, no blending). Resources and programs follow r_smaa.
=============
*/
int R_SMAAMode(void)
{
	return R_CompareOff(RC_SMAA) ? 0 : r_smaa->integer;
}

bool RB_ModernBloomActive()
{
	return R_BloomMode() == 1 && r_hdr->integer &&
		(r_toneMap->integer || r_forceToneMap->integer) && r_bloomIntensity->value > 0.0f;
}

void RB_BloomUpscaleModern(FBO_t *sourceFBO, FBO_t *destFBO, float scatter)
{
	image_t *sourceImage = sourceFBO->colorImage[0];
	vec2_t invTexRes = { 1.0f / sourceImage->width, 1.0f / sourceImage->height };

	FBO_Bind(destFBO);
	GL_State(GLS_DEPTHTEST_DISABLE | GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE);
	GL_SetViewportAndScissor(0, 0, destFBO->width, destFBO->height);
	GLSL_BindProgram(&tr.dglowUpsample);
	GLSL_SetUniformVec2(&tr.dglowUpsample, UNIFORM_INVTEXRES, invTexRes);
	GLSL_SetUniformFloat(&tr.dglowUpsample, UNIFORM_BLOOMSTRENGTH, scatter);
	GL_BindToTMU(sourceImage, 0);
	qglDrawArrays(GL_TRIANGLES, 0, 3);
}
