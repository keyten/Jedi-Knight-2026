# Fog and light beams

[All rendering settings](../rendering-features.md)

Fog that fills the air with light: sun beams through windows, glowing haze around sabers, mist on the ground, thick smoke. Smoke from effects is on [Smoke and effects](effects.md), rain haze on [Weather](weather.md#rain-haze), underwater fog on [Water](water.md#underwater-fog).

## Volumetric fog

The original fog only fades surfaces toward a color with distance. Volumetric fog fills the space itself: sun beams fall through windows and are cut by shadows, sabers and blaster bolts glow in the haze around them, and lamps light the fog near them.

It lights the fog a map already has (its fog volumes). **A map without fog shows nothing new** until you add a fog source: [ground haze](#ground-haze), [rain haze](weather.md#rain-haze) or authored [local fog](#local-fog-volumes-mod-authors). Sun beams need realtime sun ([`r_forceSun 1`](shadows.md#sun-shadows) on stock maps).

**Cost:** medium; fine grids and the extra options below can make it heavy.

- `r_volumetricFog 0` *(restart)* — **0** off. **1** Rend2's original volumetric fog: fog lit only by the map's baked light, no sun beams or dynamic lights (see *Original Rend2 fog* below). **2** the volumetric fog described here.
- `r_volumetricFogQuality 1` *(restart)* — 0 low, 1 medium, 2 high: the size of the 3D grid the fog is computed in.
- `r_volumetricFogSunScale 1` — strength of sunlight in fog (beams).
- `r_volumetricFogDlightScale 1` — strength of dynamic lights in fog.
- `r_volumetricFogStaticScale 1` — strength of the map's baked light in fog.
- `r_volumetricFogAnisotropy 0.2` — how much fog glows when you look toward a light: 0 the same from every side, higher brighter toward the light (stronger beams against the sun), negative brighter with the light behind you.
- `r_volumetricFogDlightShadows 1` — dynamic lights cast shadows into fog (needs `r_dlightMode 2`).
- `r_volumetricFogBloom 0` — let bright fog glow add to bloom.

**Compare:** `r_volumetricFogCompare 2` — no fog grid: surfaces get their own fog again (as with `r_volumetricFog 1`). No split screen: opaque surfaces get their fog either from one composite of the whole view or from their own fog passes.

The features below build on the fog grid and can be split: their compare cvars split the grid by screen column, so the line is about one fog cell wide.

**How it works.** The space in front of the camera is divided into a 3D grid of small cells shaped to the view (froxels: frustum voxels). Every frame each cell gets its fog density and the light that reaches it — baked light from the map's light grid, the sun with its shadow maps, dynamic lights with theirs — and then light and fog are summed along each view ray. Where the map's baked light includes the sun, that part is replaced by the realtime sun, so it can cast beams. The grid is coarse, so results are jittered and averaged over frames.

- `r_volumetricFogGridScale 0` *(restart)* — screen pixels per cell; 0 from the quality.
- `r_volumetricFogSlices 0` *(restart)* — depth slices; 0 from the quality.
- `r_volumetricFogFar 0` — how far the grid reaches; 0 automatic (4096). Beyond it, the last slice is extended.
- `r_volumetricFogTemporal 1` — jitter and average over frames; 0 is noisier but reacts instantly.
- `r_volumetricFogHistoryWeight 0.9` — how much history to keep.
- `r_volumetricFogReset 0` — set by the game to clear history after a camera cut.

**Debug**

- `r_volumetricFogDebug 1..29` — density, sun (unshadowed / shadowed), dynamic lights, baked light, scattering, transmittance, history, slices, density by source (map fog, ground haze, noise, local volumes, effects), dynamic lights per cell. Later numbers are listed in the sections below.
- `r_volumetricFogFreeze 1` — freeze the current fog volume and camera.
- `r_vfog` — inspect or change the fog state.

### Original Rend2 fog (`r_volumetricFog 1`)

*Original Rend2 feature.* `r_volumetricFog 1` keeps Rend2's own volumetric fog: the map's fog volumes are lit by its baked light only, with no sun beams, shadows or dynamic lights. It is still used for views without the new fog grid (portals, mirrors, sky portals).

**Cost:** medium.

- `r_volumetricFogSamples 48` *(restart)* — samples per ray; fewer is faster but banded.
- `r_volumetricFogDefaultScale 1.0` *(restart)* — density of fog volumes that don't set their own scale.
- `r_volumetricFogScale 1.0` — temporary density multiplier (not saved).

Design notes: [rend2-volumetric-fog.md](../rend2-volumetric-fog.md).

<!-- gallery:fog/volumetric-fog -->
**Before / after:** vjun1, Standing on the lower entrance ramp with a long view into the canyon. Volumetric mode 2, quality 2 and realtime sun enabled. Rain haze and local test volumes disabled; the camera and simulation remain fixed.

![Original surface fog](../rendering-gallery/fog/volumetric-fog-before.jpg)

![Volumetric fog grid with sun lighting](../rendering-gallery/fog/volumetric-fog-after.jpg)
<!-- /gallery:fog/volumetric-fog -->

## Ground haze

Low mist that is thick near the ground and thins with height, on any map, without fog brushes. A simple way to get visible beams on maps without fog. Needs `r_volumetricFog 2`.

**Cost:** light.

- `r_volumetricFogHeight 0` — 1 on.
- `r_volumetricFogHeightOpaqueDistance 3000` — at ground level, the distance where the haze becomes opaque. Lower is thicker.
- `r_volumetricFogHeightFalloff 256` — how quickly it thins with height; larger means a taller layer.
- `r_volumetricFogHeightColor "0.7 0.75 0.8"` — haze color.
- `r_volumetricFogHeightBase auto` — world height of the ground; auto picks the lowest floor (a map's `env.json` can override it).
- `r_volumetricFogHeightMaxDensity 1` — density cap below the base height.
- `r_volumetricFogHeightTopHeight 0` — height where the haze fades out completely; 0 never.

**Compare:** `r_volumetricFogHeightCompare` — 1 split screen, 2 off.

**Debug**

- `r_volumetricFogDebug 12` — ground-haze density.

<!-- gallery:fog/ground-haze -->
**Before / after:** yavin1b, Low mist gathers over the stream beneath the bank. Illustrative height fog: base 180, opaque distance 6000; stock yavin1b does not enable this atmosphere. Ordinary player camera on a bank reached on foot.

![Height fog disabled](../rendering-gallery/fog/ground-haze-before.jpg)

![Height fog enabled](../rendering-gallery/fog/ground-haze-after.jpg)
<!-- /gallery:fog/ground-haze -->

## Uneven fog

Breaks uniform fog into drifting patches and wisps, so mist looks less like a smooth wall. Choose which fog sources get it.

**Cost:** light to medium.

- `r_volumetricFogNoise 0` — add bits: **1** ground haze, **2** map fog volumes, **4** whole-map fog, **8** local volumes marked for noise. Example: `3` for ground haze and map fog.
- `r_volumetricFogNoiseScale 4096` — size of the large patches, in world units.
- `r_volumetricFogNoiseContrast 1` — patchiness: 0 uniform, 1 between none and double density, higher sparser clumps. Average density stays the same.
- `r_volumetricFogNoiseWind "0 0 0"` — drift speed and direction, world units per second.
- `r_volumetricFogNoiseDetailScale 900`, `r_volumetricFogNoiseDetailContrast 0` — a second, finer noise layer; 0 contrast turns it off (cheaper).

**Compare:** `r_volumetricFogNoiseCompare` — 1 split screen (uniform fog left), 2 off.

**Debug**

- `r_volumetricFogDebug 13..15` — noise, density without and with noise.

<!-- gallery:fog/uneven-fog -->
**Before / after:** vjun1, Looking from the landing deck toward the canyon entrance and neighboring building. Noise mask 4, scale 900, contrast 1, wind 0; rain haze is held off.

![Uniform map fog](../rendering-gallery/fog/uneven-fog-before.jpg)

![Spatial patches in the map fog](../rendering-gallery/fog/uneven-fog-after.jpg)
<!-- /gallery:fog/uneven-fog -->

## Lamps lighting the fog

Glowing ceiling panels and light strips can light the air beneath them, instead of only glowing on their own surface. Needs [volumetric fog](#volumetric-fog), [Forward+ and lamp-shaped lights](lighting.md#lamp-shaped-lights-ltc): `r_forwardPlus 1`, `r_ltcAreaLights 1` (restart), then `r_volumetricAreaLights 1`.

**Cost:** medium; depends on how many lamps reach the fog. Cached area-light shadows and fog self-shadowing add cost.

- `r_volumetricAreaLights 0` — **0** off, **1** area lights scatter in fog. Changes live; no restart.
- `r_ltcAutoAreaLights 1` — use confident lamp shapes from glow, emissive and surfacelight shaders when the map has no area-light file; **2** also accepts looser shapes. Use `r_ltcReloadLights` after changing this.
- `r_ltcIntensityScale 1` — brightness of these lamps, on surfaces and in fog.
- `r_volumetricFogDlightScale 1` — strength of all local lights in fog, including these lamps.

**Compare:** `r_volumetricAreaLightsCompare` — 1 split screen (no area-light scattering left), 2 off. Surface lighting, fog density and the baked-light baseline stay the same.

The feature needs air to scatter in. A clear room may show very little; add [ground haze](#ground-haze) or a local fog volume for a dusty interior. Legacy glow textures carry relative brightness, so stock lamps at scale 1 can be subtle beside the baked light. The examples below explicitly state any showcase settings. `r_volumetricEmission` is separate: it makes the gas itself glow. Saber fog keeps its existing behaviour.

**How it works.** The same rectangles used for surface lighting enter the fog's local-light lists. The rectangle's size, emitting side and distance set its contribution; four samples account for the scattering direction and available area-light shadows. Cached world and character shadows need `r_ltcStaticShadows`, `r_volumetricFogDlightShadows 1` and `r_dlightMode 2`. Lights without cached visibility remain unshadowed. Results are evaluated each frame, so switching the light leaves no temporal trail.

The optional [material-light shadow policy](lighting.md#material-lights-on-characters-and-moving-objects), `r_emitterShadows 1` *(restart)*, instead selects rectangles using separate area, intensity, power and source-count limits. Its current world/model cubemaps are also used by enabled fog sources; the new pool does not require the legacy `r_ltcStaticShadows`/`r_dlightMode 2` path. It does not enable area-light scattering or material fog families by itself. Tube/saber fog keeps its existing shadow controls.

Design notes and capture analysis: [rend2-volumetric-area-lights.md](../rend2-volumetric-area-lights.md).

<!-- gallery:fog/lamps-lighting-the-fog -->
**Before / after:** hoth3, standing on the storage-room floor at (3808,-400,60), looking toward the two hanging ceiling lamps (yaw 270, pitch -10). Real glow-texture lamps extracted from stock surfaces, not authored test lights. Showcase settings in both images: added uniform haze with opaque distance 3000 and color 0.8/0.85/0.9, lamp intensity scale 16, baked fog light scale 0.25, quality 2, cached lamp shadows, exposure +1. Only `r_volumetricAreaLightsCompare` changes (2 before, 0 after); fixed camera and simulation, no bloom, noclip off.

![Extracted ceiling lamps do not light the fog](../rendering-gallery/fog/lamps-lighting-the-fog-before.jpg)

![The same glow lamps illuminate the air below them](../rendering-gallery/fog/lamps-lighting-the-fog-after.jpg)

**Stock fog and lamp brightness:** the same supported camera with added haze off, lamp intensity scale 1 and baked fog light scale 1. The contribution is subtler against the original baked lighting; exposure stays +1 in both frames.

![Original map fog without area-light scattering](../rendering-gallery/fog/lamps-lighting-the-fog-stock-before.jpg)

![Original map fog with area-light scattering](../rendering-gallery/fog/lamps-lighting-the-fog-stock-after.jpg)
<!-- /gallery:fog/lamps-lighting-the-fog -->

## Material and moving lights in fog

Animated signs, additional glow layers, curved light strips and glowing models can light [volumetric fog](#volumetric-fog). These sources are selected separately from the static [lamp lights](#lamps-lighting-the-fog). Needs `r_volumetricFog 2` and a scattering medium. All switches below default to **0**, change live and need no restart.

**Cost:** potentially heavy; animated texture sampling and skinned models add CPU work every frame. Enable the source families needed by the map.

- `r_volumetricShaderAnimation 0` — wave brightness, animated textures, moving texture coordinates, entity/vertex color and wave/move/bulge deforms of emitting surfaces.
- `r_volumetricShaderStages 0` — sum all glow/emissive layers of a material.
- `r_volumetricCompilerLights 0` — use `surfacelight` brightness and `lightColor` / `q3map_lightRGB` color hints, including materials without a glow stage.
- `r_volumetricModelLights 0` — glowing MD3 and Ghoul2 models, following their current pose, skins and shader overrides.
- `r_volumetricBrushLights 0` — glowing brush models, following doors and other movers.
- `r_volumetricPatchLights 0` — glowing curved BSP patches.
- `r_volumetricAdditiveLights 0` — additive material stages without a glow marker; environment reflection stages are excluded.
- `r_volumetricEmitterMaxLights 64` — additional light budget, 1–256 per view.
- `r_volumetricEmitterDistance 2048` — selection and maximum influence distance in map units.
- `r_volumetricCompilerScale 0.001` — conversion of old compiler brightness to relative light intensity. Compiler units are not nits.

**Compare:** each source switch has a matching `Compare` cvar, for example `r_volumetricModelLightsCompare 2`: 0 normal, 2 disables that family. No split screen: source selection and budgets belong to the whole view. Animation, extra stages and compiler hints also apply to models, movers and patches when those geometry families are enabled.

**How it works.** Each frame, emitting texture regions are sampled and fitted to small rectangles, grouped by connected geometry and surface orientation. These rectangles enter only the fog lighting lists; surface lighting keeps its existing sources. A successfully selected replacement suppresses the matching automatic static lamp in fog to avoid counting it twice. The new switches work independently of `r_volumetricAreaLights` and the LTC surface-light switches.

These switches light the fog; they do not add direct light to characters or walls and do not update light probes. The new sources have no geometry-shadow cache, so they can leak through walls; media self-shadow and liquid absorption still apply. Texture sampling and planar fits approximate fine details. Video textures and camera-facing/text deforms are not reconstructed. Compiler sources may overlap light already baked into the map. SSGI, IBL and light emitted by glowing smoke are outside this feature; `r_volumetricEmission` keeps its existing self-glow behaviour.

Design notes, map examples and validation: [rend2-volumetric-material-lights.md](../rend2-volumetric-material-lights.md).

<!-- gallery:fog/material-and-moving-lights-in-fog -->
**Controlled before / after:** stock textures, fixed first-person noclip cameras, weapon 3 selected, gameplay/FX frozen and shader time fixed at 1300 ms. Added uniform haze makes the light field visible; these are not stock-map fog settings. Bloom, flares, SSGI, IBL, sun and LTC lamps are disabled. Each pair changes only its named Compare cvar. The two monitor pairs keep the other prerequisite enabled.

**Animated shader: wave and scrolling UV вЂ” t1_danger.** r_volumetricShaderAnimationCompare 2 в†’ 0; fog-light scale 1, opaque distance 800, g 0.7.

![Before: Animated shader: wave and scrolling UV](../rendering-gallery/fog/material-fog-animation-before.jpg)

![After: Animated shader: wave and scrolling UV](../rendering-gallery/fog/material-fog-animation-after.jpg)

**Multiple glow stages вЂ” t2_rancor.** r_volumetricShaderStagesCompare 2 в†’ 0; fog-light scale 4, opaque distance 1600, g 0.7.

![Before: Multiple glow stages](../rendering-gallery/fog/material-fog-stages-before.jpg)

![After: Multiple glow stages](../rendering-gallery/fog/material-fog-stages-after.jpg)

**Compiler surfacelight вЂ” t2_dpred.** r_volumetricCompilerLightsCompare 2 в†’ 0; fog-light scale 1, opaque distance 800, g 0.7.

![Before: Compiler surfacelight](../rendering-gallery/fog/material-fog-compiler-before.jpg)

![After: Compiler surfacelight](../rendering-gallery/fog/material-fog-compiler-after.jpg)

**Emissive MD3 model вЂ” t2_dpred.** r_volumetricModelLightsCompare 2 в†’ 0; fog-light scale 4, opaque distance 800, g 0.85.

![Before: Emissive MD3 model](../rendering-gallery/fog/material-fog-models-before.jpg)

![After: Emissive MD3 model](../rendering-gallery/fog/material-fog-models-after.jpg)

**Emissive brush door вЂ” t2_dpred.** r_volumetricBrushLightsCompare 2 в†’ 0; fog-light scale 4, opaque distance 200, g 0.85.

![Before: Emissive brush door](../rendering-gallery/fog/material-fog-brushes-before.jpg)

![After: Emissive brush door](../rendering-gallery/fog/material-fog-brushes-after.jpg)

**Tessellated BSP patch вЂ” t2_rogue.** r_volumetricPatchLightsCompare 2 в†’ 0; fog-light scale 1, opaque distance 800, g 0.7.

![Before: Tessellated BSP patch](../rendering-gallery/fog/material-fog-patches-before.jpg)

![After: Tessellated BSP patch](../rendering-gallery/fog/material-fog-patches-after.jpg)

**Unmarked additive stage вЂ” t1_danger.** r_volumetricAdditiveLightsCompare 2 в†’ 0; fog-light scale 1, opaque distance 800, g 0.7.

![Before: Unmarked additive stage](../rendering-gallery/fog/material-fog-additive-before.jpg)

![After: Unmarked additive stage](../rendering-gallery/fog/material-fog-additive-after.jpg)
<!-- /gallery:fog/material-and-moving-lights-in-fog -->

## Shadows inside thick fog

In thick smoke or dense mist, the side facing the light should be bright and the far side dark, because the fog itself blocks light. Plain volumetric fog lets light through every cell unhindered, so dense clouds glow evenly. This makes the fog shadow itself.

**Cost:** heavy.

- `r_volumetricSelfShadow 0` *(restart)* — **0** off, **1** from the sun, **2** from the sun and the strongest dynamic lights.
- `r_volumetricSelfShadowMaxLights 2` — dynamic lights for mode 2 (0–4).

**Compare:** `r_volumetricSelfShadowCompare` — 1 split screen, 2 off (light bouncing below turns off with it).

**How it works.** For each fog cell the renderer samples density along a short ray toward the light and dims the light by what it passes through. More samples, longer rays and more lights cost more.

- `r_volumetricSelfShadowSamples 6` — samples along the sun ray (dynamic lights use half).
- `r_volumetricSelfShadowDistance 768` — length of that ray, in world units.
- `r_volumetricSelfShadowOutsideHeightFog 1` — beyond the ray, count ground haze analytically; 0 ignore it.

**Debug**

- `r_volumetricFogDebug 40..45` — density, optical depth toward the sun, fog shadow, geometry shadow, both.

<!-- gallery:fog/shadows-inside-thick-fog -->
**Before / after:** t3_hevil, Standing on the reachable upper tower gallery, looking toward the sea. Authored ellipsoid (radii 100/80/100, opaque distance 300) over the sea beside the tower. Three stationary renderer test point lights at approximately (1100,-1000,2492). Sun lighting disabled in the fog, baked-light scale 0.05; camera supported on the gallery, noclip off. Self-shadow mode 2, three selected lights, 12 samples; multiple scattering bypassed.

![Unattenuated light through the fog](../rendering-gallery/fog/shadows-inside-thick-fog-before.jpg)

![Dense fog blocks light inside itself](../rendering-gallery/fog/shadows-inside-thick-fog-after.jpg)
<!-- /gallery:fog/shadows-inside-thick-fog -->

## Light bouncing inside fog

Real clouds and steam are white inside because light bounces around in them many times. With self-shadowing alone thick white fog gets unnaturally dark at its core. This adds back the light those bounces would bring, while dark smoke stays dark. Needs `r_volumetricSelfShadow 1` or `2`.

**Cost:** medium.

- `r_volumetricMultiScatter 0` — **0** off, **1** for the sun, **2** for the sun and self-shadowed dynamic lights.

**Compare:** `r_volumetricMultiScatterCompare` — 1 split screen, 2 off.

**How it works.** A few cheap extra scattering steps ("octaves") each let light penetrate deeper, with less energy and more evenly in all directions — an approximation of many bounces without tracing them.

- `r_volumetricMultiScatterOctaves 2` — extra steps, 1–3.
- `r_volumetricMultiScatterAttenuation 0.25` — how much deeper each step reaches; lower is deeper.
- `r_volumetricMultiScatterContribution 0.5` — light returned per step.
- `r_volumetricMultiScatterPhase 0.5` — how quickly the steps lose their direction.
- `r_volumetricMultiScatterLength 64` — typical size of a dense cloud; thin fog gets almost none.
- `r_volumetricMultiScatterShadowFill 0.25` — how far it may brighten geometry shadows inside thick fog (0–0.5).

**Debug**

- `r_volumetricFogDebug 46..50` — single, multiple and combined scattering, their ratio, optical depth.

<!-- gallery:fog/light-bouncing-inside-fog -->
**Before / after:** t3_hevil, Standing on the reachable upper tower gallery, looking toward the sea. Authored ellipsoid (radii 100/80/100, opaque distance 300) over the sea beside the tower. Three stationary renderer test point lights at approximately (1100,-1000,2492). Sun lighting disabled in the fog, baked-light scale 0.05; camera supported on the gallery, noclip off. Self-shadow mode 2 remains enabled; multiple-scattering mode 2.

![Self-shadowed fog with single scattering](../rendering-gallery/fog/light-bouncing-inside-fog-before.jpg)

![Approximate multiple scattering brightens the cloud](../rendering-gallery/fog/light-bouncing-inside-fog-after.jpg)
<!-- /gallery:fog/light-bouncing-inside-fog -->

## Colored fog absorption

Normally fog dims everything behind it evenly, so it can only darken or tint by its own glow. With this, fog can absorb colors differently: deep water swallows red first and turns things blue-green, colored smoke tints the scene behind it.

**Cost:** heavy (memory and time).

- `r_volumetricFogRGBExtinction 0` *(restart)* — 1 on.
- `r_volumetricFogHeightExtinction "1 1 1"` — ground haze: relative absorption of red, green and blue.

**Compare:** `r_volumetricFogRGBCompare` — 1 split screen (gray absorption left), 2 gray absorption.

Underwater fog and water/slime/lava already define their colors; this lets the fog keep them. Effect smoke stays neutral.

**Mod authors:** `fogExtinctionColor 3 0.5 0.5` in a map fog shader, `"Extinction": [3,0.5,0.5]` in a local volume.

**How it works.** Each fog cell stores three transparencies, one per color channel, instead of one; compositing then needs two draws.

**Debug**

- `r_volumetricFogDebug 51..56` — absorption, transparency, color shift, difference, chroma, far transparency.

<!-- gallery:fog/colored-fog-absorption -->
**Before / after:** t3_hevil, Standing on the reachable upper tower gallery, looking toward the sea. Authored ellipsoid (radii 100/80/100, opaque distance 300) over the sea beside the tower. Three stationary renderer test point lights at approximately (1100,-1000,2492). Sun lighting disabled in the fog, baked-light scale 0.05; camera supported on the gallery, noclip off. RGB extinction enabled; authored relative extinction 3/0.5/0.5. Multiple scattering stays enabled.

![Scalar extinction](../rendering-gallery/fog/colored-fog-absorption-before.jpg)

![Per-channel extinction changes the fog and background colors](../rendering-gallery/fog/colored-fog-absorption-after.jpg)
<!-- /gallery:fog/colored-fog-absorption -->

## Glowing gas

Lets fog and smoke glow by themselves: luminous gas, a fireball volume, hot smoke. It glows even with no lamp nearby, and adds to bloom, but doesn't light the surfaces around it. Stock content doesn't glow unless `fx_physicalizationEmission 1`; mods can author it.

**Cost:** light.

- `r_volumetricEmission 0` — global glow strength; 0 off, 1 as authored.

**Compare:** `r_volumetricEmissionCompare` — 1 split screen, 2 off.

**Mod authors:** local fog volumes take `"Emissive": [r,g,b]` and `"EmissiveDensity": value`. In EFX `volumetricMedia` add `emissive 6 3 1.2`, `emissiveDensity 0.02` and optionally `emissiveTint 1`.

**Debug**

- `r_volumetricFogDebug 30..34` — scattered light, glow, both, integrated glow, history.

<!-- gallery:effects/glowing-gas -->
**Before / after:** t3_hevil, Standing on the reachable upper tower gallery, looking toward the sea. Authored ellipsoid (radii 100/80/100, opaque distance 300), albedo 0.15/0.15/0.15, emission 0.5/0.1/0.02 and global emission strength 1. Sun and dynamic fog lighting disabled, baked-light scale 0.1. The test lamps are removed for both images; the volume supplies its own glow.

![Local fog without emission](../rendering-gallery/effects/glowing-gas-before.jpg)

![Warm light emitted inside the fog](../rendering-gallery/effects/glowing-gas-after.jpg)
<!-- /gallery:effects/glowing-gas -->

## Local fog volumes (mod authors)

Place a pocket of steam, a low smoke bank or a box of dusty air on a map without recompiling it. Volumes are lit and shadowed like any other fog. Needs `r_volumetricFog 2`.

**Cost:** light for a few small volumes; many overlapping ones medium.

Add a `FogVolumes` array to `cubemaps/<map>/env.json`:

~~~json
{"FogVolumes":[{"Shape":"sphere","Origin":[0,0,128],"Radius":96,
"Opaque":250,"Color":[0.55,0.55,0.58],"Softness":0.6}]}
~~~

`Origin` and `Radius` place it, `Opaque` is the distance at which it becomes opaque, `Color` its color. Boxes use `Size` and optional `Angles`; ellipsoids are also supported.

**Compare:** `r_fogVolumesCompare` — 1 split screen (no local volumes left), 2 off.

**Debug**

- `r_volumetricFogDebug 16..19` — local density, share, bounds, volumes per slice.
- `r_fogvol` — print volumes and statistics. `r_fogvol add ...` adds a test volume, `r_fogvol test <count> [spread]` a stress test, `r_fogvol remove <index> | clear` removes them, `r_fogvol slices` shows per-slice lists, `r_fogvol dump` prints test volumes as a `FogVolumes` array to paste into `env.json`.

<!-- gallery:fog/local-fog-volumes-mod-authors -->
**Before / after:** vjun1, Standing beside the ship, looking at a shallow fog bank on the pad. Authored demonstration volume, not a stock map effect: size 160 / 90 / 32, opaque distance 700, softness 0.8, centered at -6640 / 7000 / 850.

![Local fog volume disabled](../rendering-gallery/fog/local-fog-volumes-mod-authors-before.jpg)

![Soft ellipsoidal fog bank](../rendering-gallery/fog/local-fog-volumes-mod-authors-after.jpg)
<!-- /gallery:fog/local-fog-volumes-mod-authors -->

## Different kinds of fog (mod authors)

Steam, dust and dark smoke scatter light differently: steam is bright and glows toward the light, smoke absorbs. Fog sources can set this individually; without it the global `r_volumetricFogAnisotropy` applies.

- Map fog shaders: `fogAlbedo 0.9 0.4 0.3` (share of light scattered rather than absorbed, per color) and `fogAnisotropy 0.6` (how strongly it glows toward the light), next to `fogParms`.
- Local volumes: `"Anisotropy": 0.6`. Effect media: `anisotropy 0.6`.

**Debug**

- `r_volumetricFogDebug 35..39` — absorption, albedo, scattering lobes, mixed anisotropy, sun phase.

<!-- gallery:fog/different-kinds-of-fog-mod-authors -->
**Before / after:** vjun1, Standing beside the ship, looking across two shallow fog banks. Authored demonstration volumes, not stock content. Geometry and opaque distance 700 stay fixed. One bank uses dark brown scattering; the other uses pale scattering and anisotropy 0 instead of 0.2.

![Both banks use the same neutral medium](../rendering-gallery/fog/different-kinds-of-fog-mod-authors-before.jpg)

![Dark and pale media with separate scattering settings](../rendering-gallery/fog/different-kinds-of-fog-mod-authors-after.jpg)
<!-- /gallery:fog/different-kinds-of-fog-mod-authors -->
