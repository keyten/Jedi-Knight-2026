# Lighting

[All rendering settings](../rendering-features.md)

Soft shading in corners, bounced light, dynamic lights from sabers and blasters, lights with a real shape, and glowing surfaces that light their surroundings. How characters are lit is on [Characters](characters.md); shadows are on [Shadows](shadows.md).

## Ambient occlusion (GTAO)

Darkens corners, wall joints, the ground under feet and crates, and small recesses, so objects look grounded instead of evenly lit. The map's baked lighting already has some of this, but it can't follow moving characters or props. GTAO is a more accurate replacement for Rend2's original SSAO, with fewer halos.

**Cost:** medium.

- `r_aoMode -1` — **-1** follow the original `r_ssao` setting (off unless `r_ssao 1`). **0** off. **1** original SSAO. **2** GTAO. Turning it on from off needs `vid_restart`.
- `r_gtaoQuality 2` — 0 low, 1 medium, 2 high, 3 ultra.
- `r_gtaoRadius 32` — how far an object reaches to darken its surroundings, in world units (a player is about 64 tall).
- `r_gtaoPower 1.5` — strength; higher is darker.

**Compare:** `r_aoCompare` — 1 split screen (left the original AO: Rend2's SSAO with `r_ssao 1`, none with `r_ssao 0`), 2 the original AO.

**How it works.** For each pixel the shader looks around in the depth image to estimate how much of the surrounding sky of light is blocked by nearby geometry. It only knows what is on screen, so occlusion from objects just outside the view is missing. GTAO darkens only indirect light (ambient light, the indirect share of baked light and reflections), not direct sun or lamps, as in reality.

- `r_gtaoHalfRes 1` *(restart)* — compute at half resolution; 0 full resolution, sharper and slower.
- `r_gtaoFalloff 0.6` — how quickly occlusion fades toward the radius.
- `r_gtaoThickness 0.2` — treat objects as thin, so things in front of a wall don't darken it as much (fewer dark halos around characters).
- `r_gtaoDenoise 2` — smoothing passes, 0–3.
- `r_gtaoBentNormals 1` — also tilt ambient light toward the open direction; 0 off, up to 1 full.
- `r_aoApply -1` — **-1** automatic. **0** original: darken ambient light and reflections. **1** physically based: darken only indirect light.
- `r_aoMultiBounce 1` — bright surfaces keep more light in creases, as light bounces inside them.
- `r_aoLightmapFraction 0.5` — share of baked lighting treated as indirect and therefore darkened by AO.
- `r_aoSpecOcclusion -1` — how AO darkens reflections: **-1** automatic, **0** plain AO, **1** from AO, roughness and view angle, **2** from the bent-normal cone.

**Debug**

- `r_aoDebug 1..12` — original SSAO, raw / denoised GTAO, normals, depth, contact shadows, cascade shadows, sun visibility, ambient visibility, final AO, bent normals, reflection occlusion.

Design notes: [rend2-ambient-occlusion.md](../rend2-ambient-occlusion.md).

<!-- gallery:lighting/ambient-occlusion-gtao -->
**Before / after:** yavin1b, Rock contacts and the bank beside the shallow stream show local occlusion. Other fog and color grading are disabled for this comparison. Exposure compensation +1. Ordinary player camera on a bank reached on foot.

![Ambient occlusion disabled](../rendering-gallery/lighting/ambient-occlusion-gtao-before.jpg)

![GTAO enabled](../rendering-gallery/lighting/ambient-occlusion-gtao-after.jpg)
<!-- /gallery:lighting/ambient-occlusion-gtao -->

## Bounced light (SSGI)

A saber or explosion near a wall lights the wall — and with this, the wall also throws a weaker, colored glow onto the floor and characters next to it. Glowing materials can light their surroundings the same way. The map's own baked lighting already contains bounced light, so by default only dynamic lights and glowing surfaces bounce. Works best with `r_hdr 1`; without it bright sources are clipped.

**Cost:** medium to heavy.

- `r_ssgi 0` *(restart)* — 1 on.
- `r_ssgiIntensity 1` — strength of the bounce.
- `r_ssgiQuality 1` — 0 low, 1 medium, 2 high, 3 ultra.
- `r_ssgiSource 0` — what bounces: **0** dynamic lights and glowing materials, **1** glowing materials only, **2** everything, including baked lighting (experimental: baked bounce is counted twice).

**Compare:** `r_ssgiCompare` — 1 split screen (no bounce left), 2 off.

**How it works.** For each pixel the shader traces a few short rays through the on-screen depth image and picks up the light of the surfaces they hit. It only sees what is on screen, and the noisy result is averaged over several frames and smoothed.

- `r_ssgiMaxDistance 256` — how far light bounces, in world units.
- `r_ssgiEmissiveScale 1` — strength of materials with their own glow maps as sources.
- `r_ssgiGlowScale 0` — strength of stock glow layers (and [auto-emissive](#glowing-surfaces)) as sources; 0 ignores them.
- `r_ssgiRays 0`, `r_ssgiSteps 0` — rays per pixel and steps per ray; 0 takes them from the quality.
- `r_ssgiThickness 12` — assumed thickness of surfaces on screen.
- `r_ssgiTemporal 1`, `r_ssgiHistoryWeight 0.9` — averaging over frames and how much history to keep.
- `r_ssgiDenoise -1` — smoothing passes 0–4; -1 from the quality.
- `r_ssgiHalfRes -1` — trace at half resolution: -1 from the quality, 0 full, 1 half (applied at `vid_restart`).
- `r_ssgiHiZ -1` — faster hierarchical tracing: -1 from the quality, 0 off, 1 on.

**Debug**

- `r_ssgiDebug 1..10` — hit mask, hit distance, raw / averaged / smoothed GI, history weight, dynamic and glow sources, final light, receiver color.
- `r_ssgiFreezeHistory 1` — stop updating the frame history.

Design notes: [rend2-ssgi.md](../rend2-ssgi.md).

<!-- gallery:lighting/bounced-light-ssgi -->
**Before / after:** t3_stamp, Standing beside the painted wall and cargo container in the factory entrance. Controlled fixture: three stationary renderer test point lights near the wall, spread 1. Source 0 (dynamic light and emission), stock glow source disabled; baked light is not traced. Intensity 2 makes the subtle bounce easier to see; trace distance 128 and thickness 4. The additional diagnostic isolates indirect diffuse light.

![Dynamic direct lighting without SSGI](../rendering-gallery/lighting/bounced-light-ssgi-before.jpg)

![Screen-space light bounced onto the adjacent floor](../rendering-gallery/lighting/bounced-light-ssgi-after.jpg)

![Indirect diffuse light only (SSGI debug 6); lamp sprites remain visible.](../rendering-gallery/lighting/bounced-light-ssgi-indirect-light.jpg)
<!-- /gallery:lighting/bounced-light-ssgi -->

## Many dynamic lights (Forward+)

Rend2 allows at most 32 dynamic lights per frame — sabers, blaster bolts, explosions, muzzle flashes. In big fights the extra lights are simply dropped. Forward+ raises the limit to 256 and makes every pixel check only the lights that actually reach it. [Lamp-shaped lights](#lamp-shaped-lights-ltc) and [blade-shaped saber light](#saber-light-along-the-blade) need it.

**Cost:** light; it can be faster than the original in busy scenes.

- `r_forwardPlus 0` — 1 on.
- `r_forwardPlusMaxShadowLights 4` — with dynamic-light shadows (`r_dlightMode 2`, see [Shadows](shadows.md#dynamic-light-shadows)), how many of the strongest lights cast them.

**Compare:** `r_forwardPlusCompare 2` — the original 32-light path. No split screen: one frame uses one light path (and the picture only differs with more than 32 lights).

**How it works.** The view is split into screen tiles and depth slices (clusters). Each frame every light is added to the clusters it touches, and each pixel loops only over its cluster's list.

- `r_forwardPlusTileSize 64` — tile size in pixels.
- `r_forwardPlusSlices 16` — depth slices.
- `r_forwardPlusNearSlice 48` — depth covered by the first slice.
- `r_forwardPlusMaxLightsPerCluster 64` — lights kept per cluster; the least important ones are dropped.

**Debug**

- `r_forwardPlusDebug 1..9` *(restart)* — tiles, slices, clusters, lights per cluster, overflow, shadowed and unshadowed lights, light spheres, one light (`r_forwardPlusDebugLight <index>`).
- `r_forwardPlusStats` — print cluster statistics.
- `r_forwardPlusBenchmark [frames]` — time the lighting path.
- `r_forwardPlusSpawnTestLights <count> [spread]` — spawn test lights.

Design notes: [rend2-forward-plus.md](../rend2-forward-plus.md).

<!-- gallery:lighting/many-dynamic-lights-forward -->
**Before / after:** t3_stamp, Standing in the factory hall, looking toward the Rancor and loading-bay wall. Controlled renderer fixture: 64 stationary colored test lights within spread 512, plus the existing scene light. This demonstrates the visible light-count limit; it is not a performance screenshot. Exposure compensation -1.

![Legacy path limited to 32 dynamic lights](../rendering-gallery/lighting/many-dynamic-lights-forward-before.jpg)

![Forward+ keeps the complete test-light set](../rendering-gallery/lighting/many-dynamic-lights-forward-after.jpg)
<!-- /gallery:lighting/many-dynamic-lights-forward -->

## Lamp-shaped lights (LTC)

A dynamic light in JKA is a point. Real lamps have size and shape: a long ceiling strip should leave a long highlight on a glossy floor, not a round spot. Area lights give lights a rectangle or line shape. On stock maps, glowing lamp surfaces are detected automatically and turned into rectangle lights that add only highlights, since the lightmap already has their light. Needs `r_forwardPlus 1`.

**Cost:** medium where many shaped lights overlap.

- `r_ltcAreaLights 0` *(restart)* — 1 on.
- `r_ltcAutoAreaLights 1` — find lamps on maps without a light file: **0** off, **1** clear lamp shapes, **2** also doubtful ones (more lamps, more mistakes). Applied at map load.
- `r_ltcIntensityScale 1` — brightness of map area lights. In [fog](fog.md#lamps-lighting-the-fog), enable `r_volumetricAreaLights 1` to let the same lamps light the air.
- `r_ltcStaticShadows 0` — shadows of map area lights: **0** off, **1** world shadows (cached), **2** also characters near up to four lights.

**Compare:** `r_ltcAreaLightsCompare` — 1 split screen (no map area lights left), 2 off (sabers fall back to their point light).

**Mod authors:** a map's own `maps/<map>.arealights.json` replaces auto-detection. A warm rectangle lamp:

~~~json
{"lights":[{"type":"rect","center":[0,0,128],"right":[1,0,0],"up":[0,1,0],
"halfWidth":64,"halfHeight":8,"color":[1,0.85,0.7],"intensity":4,"mode":"static_specular"}]}
~~~

A line light uses `start`, `end` and `radius`. `static_specular` adds only highlights over the baked light; `static_full` and `dynamic` also light surfaces. `r_ltcExtractLights` writes the auto-detected lamps to `maps/<map>.arealights.generated.json` as a starting point.

**How it works.** LTC (linearly transformed cosines) computes the light from a whole polygon exactly in one step, instead of summing many point lights, so there is no quality setting.

- `r_ltcMaxLights 64` — map lights used per scene, most important first.
- `r_ltcCull 1` — select only lights whose influence can reach a view, including portals and mirrors.
- `r_ltcMaxDistance 0` — use the camera's view range. A positive value caps the distance to the light's influence in world units.
- `r_ltcStaticDiffuse 0` — 1: auto-detected and `static_specular` lamps also light surfaces, although the lightmap usually contains that light already.

**Debug**

- `r_ltcDebug 1..14` *(restart)* — specular/diffuse, light source, cluster counts, bounds, outlines, axes, strongest light, shadow and saber views. `r_ltcDebugLight <id>` picks the highlighted light; -1 the nearest.
- `r_ltcList`, `r_ltcNearest` — list loaded lights / print the nearest.
- `r_ltcReloadLights` — reload the light file or rerun detection.
- `r_ltcShadowStats` — shadow selection and cache statistics.

Design notes: [rend2-ltc-area-lights.md](../rend2-ltc-area-lights.md).

<!-- gallery:lighting/lamp-shaped-lights-ltc -->
**Before / after:** t3_stamp, Standing on the factory floor beside the cargo container. Controlled authored light, not an automatically detected stock lamp: rectangle centered at (1000,850,180), half width 80, half height 12, color 1/0.8/0.55, intensity 12, two-sided static_full mode. Static shadowing disabled. The fixture demonstrates an area emitter; it intentionally adds diffuse lighting over the stock lightmap.

![Authored rectangular area light disabled](../rendering-gallery/lighting/lamp-shaped-lights-ltc-before.jpg)

![Warm rectangular light illuminates the floor](../rendering-gallery/lighting/lamp-shaped-lights-ltc-after.jpg)
<!-- /gallery:lighting/lamp-shaped-lights-ltc -->

## Saber light along the blade

The saber light normally comes from one point at the middle of the blade, so floors and walls get a round spot. With this, the whole blade lights its surroundings: a long, even glow along the floor and long reflections in armor. Works with stock sabers. Needs `r_forwardPlus 1` and `r_ltcAreaLights 1`.

**Cost:** medium near lit surfaces.

- `r_ltcSaberAreaLights 0` — **0** point light (original). **1** blade-shaped light on surfaces and in fog. **2** blade-shaped light on surfaces, point light with shadow in fog.
- `r_ltcSaberShadows -1` — saber shadows: **-1** from a point at the blade middle (original), **0** off, **1** stretched along the blade, **2** plus screen-space blade visibility, **3** precise three-point shadows for up to two sabers (slow).
- `r_ltcSaberIntensityScale 1` — brightness.
- `r_ltcSaberLuminance 40000` — blade brightness in nits with `r_pbrPhysical 1`.

**Compare:** `r_ltcSaberCompare 2` — the original point light. No split screen: a saber gives the frame either its blade light or its point light.

## Glowing surfaces

Stock lamps, screens, lava and control panels are drawn with "glow" layers that the newer features don't see as light. This option marks them as light-emitting surfaces, so HDR [bloom](post-processing.md#bloom), [bounced light](#bounced-light-ssgi) and [area lights](#lamp-shaped-lights-ltc) can use them.

**Cost:** light, on glowing surfaces only.

- `r_autoEmissive 0` — 1 on.

**Compare:** `r_autoEmissiveCompare 2` — glow layers as plain added color. No split screen: a layer is drawn one way or the other for the whole surface.

**Mod authors:** give a stage its own glow map; black parts don't glow.

~~~text
emissiveMap textures/example/panel_e
emissiveColor 1 0.25 0.05
emissiveScale 4
~~~

`emissiveMap` is the glow image, `emissiveColor` tints it, `emissiveScale` sets brightness (or `emissiveNits` for real units with `r_pbrPhysical 1`).

**How it works.** Shader stages with the legacy `glow` keyword, and standalone unlit additive stages, are exported as emission instead of plain added color. Emission is a brightness of its own, added after lighting and shadows, and written to the bloom buffer.

**Debug**

- `r_emissiveDebug 1..3` — where the emission comes from, its brightness in false color, and classification confidence.

Design notes: [rend2-emissive-materials.md](../rend2-emissive-materials.md).

## Material lights on characters and moving objects

Glow surfaces, animated signs, emitting models and scene area lights can add directional diffuse light to characters and moving objects through three live L1 SH receiver probes. Moving doors and animated emission update every scene. This is separate from the fog source switches and works with the original lightgrid or the prepared reflected-light path.

**Cost:** potentially heavy CPU source sampling and visibility; selected rectangle shadow maps also add render views. Both switches default to **0** and require `vid_restart`.

- `r_emitterLightProbes 0` — additional model and lightmapped-mover SH lighting.
- `r_emitterShadows 0` — geometry visibility for selected sources, including their enabled fog contribution.
- `r_emitterProbeMaxLights 64`, `r_emitterProbeMaxEntities 128`, `r_emitterProbeSamples 16` — source, receiver and integration limits.
- `r_emitterShadowMaxLights 4` — shadow-source budget. Area, intensity and area × intensity must each pass their own floor: `r_emitterShadowMinArea 256`, `r_emitterShadowMinIntensity 0.05`, `r_emitterShadowMinPower 64`.

**Compare:** `r_emitterLightProbesCompare` and `r_emitterShadowsCompare`: 0 normal, 2 disabled; scene-wide, without split screen. Gains and budgets are live. Sharp per-pixel self-shadowing and new static-world diffuse lighting are outside the receiver-probe path. Historical baked light is retained, so this opt-in addition is not an energy-equivalent rebake.

Enable both paths with:

~~~text
set r_emitterLightProbes 1
set r_emitterShadows 1
vid_restart
~~~

**How it works.** Each selected object has three moving light probes at lower, middle and upper body height. The renderer integrates the emitting area into L1 spherical harmonics (SH), then blends these directional light samples across the model. These are additional live receiver probes, separate from the map's baked lightgrid. No map recompilation is needed. `r_entityLightProbes` changes how the original grid is evaluated; `r_lightReconEntities` reads the prepared reflected-light field. Neither must be enabled for this direct shader-light contribution. SSGI, IBL and glowing-smoke relighting are not enabled by it.

Glow/emissive stages, animated frames and UVs, tint, extra stages, compiler surfacelight hints, emitting MD3/Ghoul2 models, moving brush doors, BSP patches and intrinsic additive emission are included. Reflections and lighting-driven highlights are not inferred as emission. Submitted rectangle and line/tube area lights also contribute when their existing source path is enabled. Source transforms, shader time, interpolated MD3 frames and current skeletal poses are updated every scene.

**Limits and brightness**

- `r_emitterProbeDistance 2048` — source/receiver selection distance and material-light influence cap, in map units.
- `r_emitterProbeScale 1` — extra model diffuse brightness; does not change baked light or fog.
- `r_emitterProbeMaxTriangles 32768` — source triangle-stage budget.
- `r_emitterProbeCompilerScale 0.001` — conversion of legacy compiler brightness to relative scene radiance.
- `r_emitterShadowMaxRays 32768` — visibility-ray budget per scene.
- `r_emitterShadowMaxCasters 128`, `r_emitterShadowMaxTriangles 65536` — moving-occluder budgets.

Light priority uses area times luminance divided by distance squared. Shadow admission requires all three thresholds, then a free shadow-source slot. Area means the fitted emitting shape, not an exact bright-texel count; intensity is measured before the model gain. Budgets and gains change live and are saved.

**Shadow behavior**

Probe rays test opaque world geometry and moving doors, MD3 models and posed characters before light enters SH. A receiver does not block its own probes. The result is soft diffuse occlusion across three body samples. Exhausted ray budgets fall back to unshadowed samples; excess moving casters are omitted. Alpha/translucent/deforming geometry follows the existing opaque-tracer limitations.

Selected rectangles also render four source cubemaps with world and model occluders, refreshed each scene, for enabled fog contributions and submitted LTC surface lights. This replaces legacy rectangle-shadow selection while active: a rectangle rejected by the new thresholds does not obtain a legacy shadow map. Up to 24 shadow-face views per selected rectangle can be expensive. Tube receivers use probe-ray visibility; tube/saber fog keeps its existing proxy/reference shadow controls. The SH path adds no new static-floor diffuse light and therefore cannot create a new sharp character shadow on that floor by itself.

Submitted area-light diffuse is counted once on selected SH receivers, while LTC specular stays active. Historical light baked into the map cannot be uniquely subtracted; extra shader illumination can overlap it. Video textures and unsupported camera-facing/text deforms retain the existing extraction limitations.

**Debug**

- `r_emitterProbeInfo` — selected lights/receivers, shadow sources, moving geometry, ray counts and fallbacks.
- `r_emitterProbeTest` — initialized-renderer checks for the collector, receiver probes, movement, visibility, budgets and comparisons.

Configuration, independent limits, shadow behavior and validation: [rend2-emitter-light-probes.md](../rend2-emitter-light-probes.md).

<!-- gallery:lighting/material-lights-on-characters-and-moving-objects -->
**Controlled before / after:** t1_danger, one stationary spawned stormtrooper near the stock monitor. Fixed first-person noclip camera; gameplay/FX frozen, shader time 1300 ms. One source and one shadow-source slot; model light gain 4. Fog, SSGI, IBL, sun and LTC surface lights disabled. The pair changes only `r_emitterLightProbesCompare` 2 → 0, with selected visibility enabled; the third frame disables only `r_emitterShadowsCompare`. The before/repeat control is pixel exact. These are controlled settings, not default lighting.

![Before: original model lighting](../rendering-gallery/lighting/material-probes-character-before.jpg)

![After: additional shader light through model SH probes](../rendering-gallery/lighting/material-probes-character-after.jpg)

![Diagnostic: additional probe light without geometry visibility](../rendering-gallery/lighting/material-probes-character-no-shadow.jpg)
<!-- /gallery:lighting/material-lights-on-characters-and-moving-objects -->

## Spot lights (mod authors)

Flashlight-like cones instead of lights that shine in every direction. Stock effects have no cones; a mod adds them in EFX files. Cones can cast shadows (`r_dlightMode 2`) and show a beam in [volumetric fog](fog.md).

**Cost:** light; shadows and fog beams medium.

- `r_spotLights 0` — 1 on; 0 draws authored spots as ordinary point lights.
- `r_spotLightShadows 1` — 0 no spot shadows.

**Compare:** `r_spotLightsCompare 2` — spots as point lights. No split screen: a spot's shadow is a cone or a cube for the whole frame.

Add a `spot` block inside an EFX `Light`; its size and color still set range and color:

~~~text
spot
{
    innerAngle 16
    outerAngle 26
    direction 1 0 0
    shadows 1
}
~~~

**Debug**

- `r_spotLightDebug 1..4` — cones, shadow frustums, surfaces lit by spots only, fog lit by spots only.
- `r_spot add|attach|spin|noshadow|list|clear` — place test spots.
- `fxplay <efx> [distance|muzzle]` — play an EFX for testing (developer).

Design notes: [rend2-spot-lights.md](../rend2-spot-lights.md).

<!-- gallery:lighting/spot-lights-mod-authors -->
**Before / after:** t2_rogue, Standing on the rooftop starting platform, looking across its stone floor. Authored test spotlight, not a stock map light: range 512, outer/inner angles 32/22 degrees, white. Placed at the player camera before moving to this supported viewpoint.

![Test light rendered as a point light](../rendering-gallery/lighting/spot-lights-mod-authors-before.jpg)

![The same test light restricted to a cone](../rendering-gallery/lighting/spot-lights-mod-authors-after.jpg)
<!-- /gallery:lighting/spot-lights-mod-authors -->

## Projected patterns (mod authors)

A spot light can project an image — a grate, a window frame, colored glass — onto walls and through fog. Needs an authored spot.

**Cost:** light.

- `r_spotLightCookies 0` — **0** off, **1** pattern brightness only, **2** in color.

**Compare:** `r_spotLightCookiesCompare` — 1 split screen (no pattern left, also in fog), 2 off.

Inside the EFX `spot` block add `cookie textures/imperial/grate02`; `cookieRoll <degrees>` rotates it.

**Debug**

- `r_spotLightCookieDebug 1..3` — projected coordinates, pattern, pattern × shadow.
- `r_spot cookie <index> <image|none>` — put a pattern on a test spot.

<!-- gallery:lighting/projected-patterns-mod-authors -->
**Before / after:** t2_rogue, Standing on the rooftop platform, looking at an attached test spotlight’s footprint. Authored demonstration, not a stock map effect. Range 512, outer/inner angles 30/24 degrees, white light, color cookie mode 2. The simple window mask is included in the capture fixtures.

![Plain spotlight](../rendering-gallery/lighting/projected-patterns-mod-authors-before.jpg)

![Four-pane window pattern projected onto the floor](../rendering-gallery/lighting/projected-patterns-mod-authors-after.jpg)
<!-- /gallery:lighting/projected-patterns-mod-authors -->

## Physical light units

Mostly for mod authors. Normally every light, the sun and glowing surfaces use the game's own unrelated brightness scales. This mode puts them on one real-world scale (lux, candela, nits), so authored lights and materials can be given real values. Stock content is converted to keep its look, but the image can change a little. Leave it at 0 if you only play stock content.

- `r_pbrPhysical 0` *(restart)* — 1 physical units.

No compare cvar: every light is converted when the map loads.

**How it works.** Game distances are converted to metres and legacy light values to physical units around a reference brightness, then scaled to the renderer's internal range. These are calibration settings; they don't recover the real brightness of the lamps the original mappers imagined.

- `r_pbrWorldUnitsPerMeter 33.333333` *(restart)* — game units per metre, used for light falloff and emitter size.
- `r_pbrLegacyReference 1` *(restart)* — reference brightness for converting legacy lights.
- `r_pbrPhysicalToScene 0.0001` *(restart)* — physical units to internal brightness.
- `r_pbrSunIlluminance 0` — sun brightness in lux; 0 converts the map's own sun.
- `r_emissiveLegacyNits 1000` *(restart)* — nits labelled for a legacy `emissiveScale 1` in debug views.

**Debug**

- `r_pbrInfo` — print the calibration.
- `r_pbrLight` — inspect or test calibrated lights; run without arguments for syntax.

Design notes: [rend2-physical-pbr.md](../rend2-physical-pbr.md).
