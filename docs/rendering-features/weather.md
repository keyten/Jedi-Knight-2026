# Rain, wet surfaces and lens water

[All rendering settings](../rendering-features.md)

Better-looking rain, surfaces that get wet, puddles, splashes and drops on the camera. Everything here only shows while it rains. Rain comes from the map; to try it anywhere use `r_we rain` (or `lightrain`, `heavyrain`, `acidrain`) and `r_we clear` to stop.

Most of these features know where rain can't reach: the renderer keeps a top-down depth map of the level (the weather map), so roofs, overhangs and interiors stay dry.

## Rain streaks

Original rain is thin bright lines that look the same in a lit street and a dark alley. Modern streaks are shaped by fall speed and wind, lit by the sun and the map's light, fade naturally up close and in the distance, and stop at roofs.

**Cost:** light to medium in rain.

- `r_rainStreaks 0` — 1 modern streaks.
- `r_rainWindEffects 0` - blend from 0 (off) to 1 for moving rain bands, wind shear near exposed surfaces, directional spray and wet ripples. Uses the current weather wind. Edge turbulence is estimated from the weather depth map.
- Try [wind-rain.cfg](../samples/wind-rain.cfg) after loading any outdoor map. Enable `r_volumetricFog 2` and `r_weatherWetness 1` before `vid_restart` for mist and wet surfaces. The preset starts heavy rain at six times the base particle count. Lower `r_rainDensity` and reissue `r_we heavyrain` to reduce GPU load. Toggle `r_rainWindEffects` live to compare at fixed density.
- `r_rainStreakOpacity 1`, `r_rainStreakWidth 1`, `r_rainStreakLength 1` — opacity and size multipliers.
- `r_rainStreakLighting 1` — 0 fixed brightness, as originally; 1 lit by the sun and the map.
- `r_rainStreakProfiles 1` — use optional Columbia CAVE profiles for resolved modern streaks. Set to 0 to switch to the analytical profile at runtime.
- `r_rainDynamicLighting 1` — dynamic lights (sabers, blasters) on drops and splashes: **0** none, **1** the strongest nearby light, **2** several nearby lights.
- `r_rainDynamicMaxLights 4` — lights per drop in mode 2, 1–8.

**Compare:** `r_rainStreaksCompare 2` — the original rain lines. No split screen: each rain chunk is drawn as lines or as streaks, with its own blending.

**Debug**

- `r_rainStreakDebug 1..5` — coverage, distance fade, lighting, roof contact, variation.
- `r_rainDynamicDebug 1..3` — static light only, dynamic light only, number of lights used.

### Full rainstorm on Vjun and t1_rail

Both sides show the same heavy rain with the same camera, exposure, scene lights and matched particle steps. The left shows the streaks alone. The right adds wet surfaces, puddles and runoff, surface impacts, low spray mist and rain haze. Nearby streaks stay distinct, then gradually give way to the distant haze.

On Vjun, watch the lit ramp and the entrance beyond it. On `t1_rail`, use the closest roof seams and the successive cars to judge depth.

<!-- video:weather/rain-streaks -->

**Vjun landing pad.**

[![Wide comparison on vjun1](../rendering-gallery/weather/rainstorm-vjun-preview.webp)](https://keyten.github.io/Jedi-Knight-2026/assets/media/gallery/weather/rainstorm-vjun.mp4)

[Play the 5-second MP4](https://keyten.github.io/Jedi-Knight-2026/assets/media/gallery/weather/rainstorm-vjun.mp4)

**Train roofs on t1_rail.**

[![Wide comparison on t1_rail](../rendering-gallery/weather/rainstorm-t1-rail-preview.webp)](https://keyten.github.io/Jedi-Knight-2026/assets/media/gallery/weather/rainstorm-t1-rail.mp4)

[Play the 5-second MP4](https://keyten.github.io/Jedi-Knight-2026/assets/media/gallery/weather/rainstorm-t1-rail.mp4)

<!-- /video:weather/rain-streaks -->

To try the effect on either map, put [full-rainstorm.cfg](../samples/full-rainstorm.cfg) in your game or mod directory, run `exec full-rainstorm.cfg` and `vid_restart`, then use `r_we heavyrain` on the loaded map. The recordings use fixed test lights and reduce the map's original fog density on both sides.

The train shot uses a splash radius of 10 world units, a 420 ms lifetime, 1.28 opacity and 1.4 metal response to make the roof impacts readable at this scale.

### Columbia rain streak profiles

The optional pack adds highlights that change with the viewing angle and the
direction of the sun and dominant local light. Each particle keeps its
oscillation variant as it falls. Short streaks smoothly return to the
analytical profile. The analytical profile is also the fallback when the
pack is absent.

Download `databases.zip` from the [Columbia CAVE Rain Streak Database](https://www.cs.columbia.edu/CAVE/databases/rain_streak_db/rain_streak.php)
and build a local pack with Python and Pillow.

```sh
python tools/rend2/build_rain_streak_profiles.py databases.zip z_rend2_columbia_rain.pk3
```

Place the PK3 in your game or mod directory and restart the game. Enable
`r_rainStreaks 1` to use modern streaks. The importer uses the original
intensity coefficients and integrates the 16-bit images across their width.
Rend2 handles the transverse pixel filter and the scene's light intensity.

**In motion**

Each 3.2-second comparison uses the same camera, point light and moving drops on both sides. The left side uses the analytical profile and the right side uses Columbia. Each pair captures one state of the rain simulation, then the rain advances between pairs. The lower panel amplifies the absolute pixel difference 48 times on Vjun and 12 times on `t1_rail` to make small highlights visible.

<!-- video:weather/rain-streaks -->

**Vjun entrance ramp (`vjun1`).**

[![Synchronized rain comparison on vjun1](../rendering-gallery/weather/columbia-vjun-motion-preview.webp)](https://keyten.github.io/Jedi-Knight-2026/assets/media/gallery/weather/columbia-vjun-motion.mp4)

[Play the MP4 at 25 fps](https://keyten.github.io/Jedi-Knight-2026/assets/media/gallery/weather/columbia-vjun-motion.mp4)

**Train roof (`t1_rail`).**

[![Synchronized rain comparison on t1_rail](../rendering-gallery/weather/columbia-t1-rail-motion-preview.webp)](https://keyten.github.io/Jedi-Knight-2026/assets/media/gallery/weather/columbia-t1-rail-motion.mp4)

[Play the MP4 at 25 fps](https://keyten.github.io/Jedi-Knight-2026/assets/media/gallery/weather/columbia-t1-rail-motion.mp4)

<!-- /video:weather/rain-streaks -->

**Vjun and t1_rail under a local light**

These cropped frames keep the camera, particles, exposure and scene lighting fixed. Streak size and opacity use their defaults. The left frames use the analytical profile with dynamic rain lighting off. The right frames use Columbia profiles and enable the local light's contribution to the rain. The test light illuminates the scene in both frames.

<!-- gallery:weather/rain-streaks -->

**Vjun entrance ramp (`vjun1`).**

| Before · analytical streaks | After · Columbia with local rain lighting |
| --- | --- |
| ![Vjun entrance ramp with analytical streaks and local rain lighting off](../rendering-gallery/weather/columbia-vjun-local-before.webp) | ![Vjun entrance ramp with Columbia streaks and local rain lighting on](../rendering-gallery/weather/columbia-vjun-local-after.webp) |

**Train roof (`t1_rail`).**

| Before · analytical streaks | After · Columbia with local rain lighting |
| --- | --- |
| ![Train roof with analytical streaks and local rain lighting off](../rendering-gallery/weather/columbia-t1-rail-local-before.webp) | ![Train roof with Columbia streaks and local rain lighting on](../rendering-gallery/weather/columbia-t1-rail-local-after.webp) |

<!-- /gallery:weather/rain-streaks -->

**Profile only, enlarged**

The test light contributes to rain in both close-ups. The comparison switches `r_rainStreakProfiles` from 0 to 1. Compare the two bright vertical streaks left of the entrance on Vjun, and the bright segments near the lower tips of the long diagonal streaks on the train roof.

<!-- gallery:weather/rain-streaks -->

**Vjun entrance ramp (`vjun1`).**

| Before · analytical profile | After · Columbia profile |
| --- | --- |
| ![Enlarged vjun1 streaks with the analytical profile](../rendering-gallery/weather/columbia-vjun-profile-before.webp) | ![The same enlarged vjun1 streaks with the Columbia profile](../rendering-gallery/weather/columbia-vjun-profile-after.webp) |

**Train roof (`t1_rail`).**

| Before · analytical profile | After · Columbia profile |
| --- | --- |
| ![Enlarged t1_rail streaks with the analytical profile](../rendering-gallery/weather/columbia-t1-rail-profile-before.webp) | ![The same enlarged t1_rail streaks with the Columbia profile](../rendering-gallery/weather/columbia-t1-rail-profile-after.webp) |

<!-- /gallery:weather/rain-streaks -->

## Rain haze

Heavy rain hides the distance: courtyards fade into grey, and lamps glow through the downpour. This adds that haze where rain falls; covered interiors stay clear instead of getting a screen-wide grey tint. Needs `r_volumetricFog 2`.

**Cost:** light.

- `r_rainVolume 0` — 1 on.
- `r_rainVolumeStrength 0.00018` — haze density in normal rain.
- `r_rainVolumeHeavyMultiplier 4` — extra density in heavy rain.
- `r_rainVolumeGroundStrength 0` — splash mist close to the ground in heavy rain; 0 off.
- `r_rainVolumeGroundHeight 96` — height of that mist layer.
- `r_rainVolumeMaxDistance 6000` — how far the haze reaches.
- `r_rainVolumeAnisotropy 0.72` — how strongly rain glows when you look toward a light.

**Compare:** `r_rainVolumeCompare` — 1 split screen, 2 off.

**Debug**

- `r_volumetricFogDebug 71..74` — rain density, weather exposure, unshadowed light, final rain haze.

<!-- gallery:weather/rain-haze -->
**Before / after:** vjun1, Standing on the lower entrance ramp, looking into the canyon. Heavy rain, rain-volume density 0.00018 and density multiplier 4. Realtime sun enabled; distance thinning disabled for this pair.

![Rain without volumetric rain haze](../rendering-gallery/weather/rain-haze-before.jpg)

![Heavy-rain haze across the canyon](../rendering-gallery/weather/rain-haze-after.jpg)
<!-- /gallery:weather/rain-haze -->

## Distant rain

Nearby rain is drawn as individual drops; farther away the drops thin out and the [rain haze](#rain-haze) takes over. This removes the wall of tiny distant lines and the cost of drawing them. Without rain haze, the ordinary streaks stay.

- `r_rainLOD 0` — 1 on.

**Compare:** `r_rainLODCompare 2` — full density at every distance. No split screen: the drops are thinned for the whole view.
- `r_rainLODNear 1200` — full drop density up to this distance.
- `r_rainLODMid 3600` — drops are gone beyond this distance.
- `r_rainLODDensityFloor 0.25` — lowest drop density between the two.
- `r_rainLODFarVolumeCoupling 1` — 1 rain haze fades in as drops fade out; 0 haze at every distance (the earlier behaviour).

**Debug**

- `r_rainLODDebug 1` — distance bands: green near, yellow middle, blue far.
- `r_speeds 100` — print the current rain distance state and weather counts.

<!-- gallery:weather/distant-rain -->
**Before / after:** vjun1, Standing on the entrance ramp, looking past the near building. Shows the visible haze transition rather than a performance claim. Near 1200, mid 3600, density floor 0.25 and haze coupling 1. The simulation is paused for matching frames.

![Uniform rain density and haze](../rendering-gallery/weather/distant-rain-before.jpg)

![Distance thinning with near-haze coupling](../rendering-gallery/weather/distant-rain-after.jpg)
<!-- /gallery:weather/distant-rain -->

## Rain splashes

Small splashes where drops hit the ground, roofs and puddles.

**Cost:** light; medium in very heavy rain.

- `r_rainSplashes 0` — 1 on.
- `r_rainSplashSize 6`, `r_rainSplashLifetime 350`, `r_rainSplashOpacity 0.5` — radius, lifetime in ms, opacity.
- `r_rainSplashSurfaceResponse 0` *(restart)* — 1: splashes depend on the surface: metal, soil, plants, puddles and real water each react differently.
- `r_rainSplashHardDryStrength 1`, `r_rainSplashHardWetStrength 1`, `r_rainSplashMetalStrength 1`, `r_rainSplashSoilStrength 1`, `r_rainSplashVegetationStrength 1`, `r_rainSplashPuddleStrength 1`, `r_rainSplashWaterStrength 1` — splash strength per surface type.

**Compare:** `r_rainSplashesCompare` — 1 split screen (no splashes left), 2 off.

**How it works.** The GPU follows the falling drops and detects where they cross the weather map's surface; each crossing spawns a short-lived splash.

**Debug**

- `r_rainSplashDebug 1..3` — impact points, crossing test, drop paths.
- `r_rainSplashSurfaceDebug 1` — surface-type map.

Design notes: [rend2-rain-splashes.md](../rend2-rain-splashes.md).

<!-- gallery:weather/rain-splashes -->
**Before / after:** t1_rail, Crouching on the upper train roof, looking down the walkway. Splash size 12 and opacity 1 make the short-lived rings readable (defaults 6 and 0.5). The animation uses live shader time; background scenery moves with the train.

![Rain splashes disabled](../rendering-gallery/weather/rain-splashes-before.jpg)

![Small impact splashes on the metal roof](../rendering-gallery/weather/rain-splashes-after.jpg)

![Animated before / after](../rendering-gallery/weather/rain-splashes-comparison.gif)
<!-- /gallery:weather/rain-splashes -->

## Water on the camera lens

Beads, running drops and a wet film on the screen when you stand in rain or come out of water. Under cover the water keeps running down and dries instead of vanishing. Needs `r_hdr 1`.

**Cost:** light while wet; nothing when dry.

- `r_rainLens 0` *(restart)* — 1 on.
- `r_rainLensQuality 1` *(restart)* — 0–2: resolution, number of drops, blur quality.
- `r_rainLensFilmModel 0` — **0** long-lived beads and drops. **1** mostly a draining film with short-lived small drops.
- `r_rainLensDensity 1.0` — how much rain reaches the lens.
- `r_rainLensDropSize 1.0` — drop size (not the amount of water).
- `r_rainLensRefraction 1.0` — how strongly drops bend the image.
- `r_rainLensBlur 1.0` — drop blur.
- `r_rainLensFilm 1.0` — visibility of the film and trails.
- `r_rainLensReflection 1.0` — reflections and glints of the sun and lights in drops; 0 bending only.
- `r_rainLensInertia 0` — water lags behind sharp camera movement.
- `r_rainLensPeripheralBias 1.0` — keep big drops and flows away from the screen center.

**Compare:** `r_rainLensCompare` — 1 split screen (dry lens left), 2 a dry lens (the water keeps running, so it is there when you switch back).

Film model (`r_rainLensFilmModel 1`):

- `r_rainLensEmergeTime 1.0`, `r_rainLensEmergeWater 1.0` — how long the lens drains and how much water stays after leaving water.
- `r_rainLensFilmMicro 1.0` — fine distortion in the film.
- `r_rainLensImpactSplat 0` — slanted drops splat and smear along their direction; 0 off.
- `r_rainLensMist 0.04` — mist reaching the lens when not facing the rain.

**Mod authors:** add `LensWaterEmitters` to `cubemaps/<map>/env.json` or an EFX `lensWater` primitive to wet the lens near a waterfall or spray. Scripts can call `r_we lenswater splash 1`.

**How it works.** A small simulation of drops and film produces a distortion map, and the final image is bent, blurred and given reflections through it.

**Debug**

- `r_rainLensDebug 1..3`, `5..9` — blur weight, normal, offset, drops, film, sticking, transient state, control panel. Forces the effect on. (The old before/after split 4 is `r_rainLensCompare 1`.)
- `rainlens_event splash|spray|emerge`, `rainlens_profile light|rain|heavy|acid|auto`, `rainlens_clear`, `rainlens_stats` — test commands.
- `r_rainLensFieldHeight`, `r_rainLensAgentLimit`, `r_rainLensPinning`, `r_rainLensMerge`, `r_rainLensFilmDecay`, `r_rainLensWetDecay`, `r_rainLensHeavyFlow` — tuning of resolution, drop budget, sticking, merging, drying and flows.
- `r_rainLensPBO`, `r_rainLensMipBlur` — compare upload and blur methods for profiling.

Design notes: [rend2-rain-lens.md](../rend2-rain-lens.md).

<!-- gallery:weather/water-on-the-camera-lens -->
**Before / after:** vjun1, Standing on the exposed landing pad, facing the shipвЂ™s engines. Uses the documented rainlens_event splash 1 command to demonstrate a splash. Drop size 1.5 and peripheral bias 0.5; rain, refraction, blur and reflection enabled. The animation shows droplet motion.

![Dry lens](../rendering-gallery/weather/water-on-the-camera-lens-before.jpg)

![Splash droplets refracting the engine and sky](../rendering-gallery/weather/water-on-the-camera-lens-after.jpg)

![Animated before / after](../rendering-gallery/weather/water-on-the-camera-lens-comparison.gif)
<!-- /gallery:weather/water-on-the-camera-lens -->

## Acid rain

Gives acid rain one consistent sickly tint across streaks, haze, puddles, runoff, wet surfaces and lens water, instead of each using its own color. Only affects looks, not damage.

**Cost:** light.

- `r_acidRainVisuals 0` — 1 on.
- `r_acidRainTint "0.78 1.00 0.62"` — the tint.
- `r_acidRainStrength 1` — its strength.

**Compare:** `r_acidRainCompare 2` — each effect's own color. No split screen: the tint is chosen once per frame for all rain effects.

**Debug**

- `r_precipitationInfo` — print the current precipitation type, intensity and what uses it.

Design notes: [rend2-acid-rain-profile.md](../rend2-acid-rain-profile.md).

<!-- gallery:weather/acid-rain -->
**Before / after:** t1_rail, Standing on the train roof, looking along the powered rails. Acid-rain visuals at strength 1. Rain haze enabled; the shader clock is held for a matching background. Camera shake disabled in both images.

![Separate rain-effect colors](../rendering-gallery/weather/acid-rain-before.jpg)

![Unified acid-rain optical tint](../rendering-gallery/weather/acid-rain-after.jpg)
<!-- /gallery:weather/acid-rain -->

## Continuous rain wetness

Set `r_weatherWetnessFilm 1` and run `vid_restart` to enable the continuous rain response in Rend2. It defaults to 0. It uses the existing rain occlusion map on world surfaces, props and NPCs. Fully exposed surfaces reach the maximum configured wetness while it rains. Under cover, surfaces stay dry. This mode uses a continuous film and bypasses procedural puddles, runoff and the persistent wetness field.

`r_weatherWetnessStrength` scales the whole response from absorption to film. `weatherResponse` still controls whether each shader or stage accepts wetness. `weatherPorosity <0–1>` optionally controls darkening at either scope. The stage value overrides the shader value. The automatic response uses the material's dry roughness and class.

`r_weatherWetnessCompare 1` compares dry and wet shading side by side. Use 2 for dry and 0 for film. `r_weatherSurfaceDebug 1`, `2`, `3`, and `20` show rain exposure, wetness, effective roughness, and the final shading normal.

**Close-ups on Vjun.** The landing-pad floor catches the amber lamps as rain forms a film across the panels. A stationary rectangular test light brings out the change in the stormtrooper’s helmet and breastplate highlights. Each dry/wet pair keeps the same camera, lights, exposure and active rain. The only setting changed within a pair is `r_weatherWetnessCompare` (2 for dry, 0 for wet).

<!-- gallery:weather/continuous-rain-wetness -->
**Landing-pad floor**

![Dry landing-pad floor under amber lights](../rendering-gallery/weather/continuous-rain-floor-before.jpg)

![Water film reflecting amber lights on the same landing-pad floor](../rendering-gallery/weather/continuous-rain-floor-after.jpg)

**Stormtrooper armor**

![Stormtrooper helmet and breastplate with dry shading](../rendering-gallery/weather/continuous-rain-npc-before.jpg)

![Highlights on the same stormtrooper helmet and breastplate under rain](../rendering-gallery/weather/continuous-rain-npc-after.jpg)
<!-- /gallery:weather/continuous-rain-wetness -->

## Wet surfaces

Rain-exposed surfaces darken and become glossy: armor and metal gain sharp reflections, stone darkens, fabric mostly just darkens. Areas under roofs stay dry. Each surface reacts according to its [material class](materials.md#automatic-materials-from-stock-textures-auto-pbr), so it works best with `r_autoPBR 2`.

**Cost:** light.

- `r_weatherWetness 0` *(restart)* — 1 on.
- `r_weatherWetnessStrength 1` — overall wetness, 0–1.
- `r_weatherWetnessEntityFacing 0.85` — wetness of the vertical sides of characters and props.

**Compare:** `r_weatherWetnessCompare` — 1 split screen (dry left, puddles and runoff too), 2 dry.

**How it works.** The weather map tells how exposed each point is; the material class decides how much wetness darkens it, smooths it and flattens fine bumps.

- `r_weatherWetnessRoughness 1`, `r_weatherWetnessDarkening 1`, `r_weatherWetnessNormal 1` — scale the per-class smoothing, darkening and bump flattening.
- `r_weatherWetnessBias 2` — tolerance of the roof test; raise it if exposed edges stay dry.

**Debug**

- `r_weatherSurfaceDebug 1..3` — exposure, wetness, roughness (the old dry/wet split 4 is `r_weatherWetnessCompare 1`).
- `r_weatherSurfaceDebug 16`, `21` — detected material class, surface normal.

Design notes: [rend2-weather-material.md](../rend2-weather-material.md).

<!-- gallery:weather/wet-surfaces -->
**Before / after:** vjun1, Crouched on the metal landing deck, looking toward its amber lamps. Puddles are held off to isolate the wet material response. Exposure +0.5. The repeated dry frame is unchanged apart from sub-code-value fog history.

![Dry metal, weather wetness disabled](../rendering-gallery/weather/wet-surfaces-before.jpg)

![Rain-darkened wet metal](../rendering-gallery/weather/wet-surfaces-after.jpg)
<!-- /gallery:weather/wet-surfaces -->

## Wet after the rain

Surfaces get wet gradually when rain starts and dry slowly after it stops, instead of switching instantly. Steep surfaces dry faster. Needs `r_weatherWetness 1`.

**Cost:** light.

- `r_weatherWetnessPersistence 0` *(restart)* — 1 on.
- `r_weatherWetnessAccumulationRate 0.20` — how fast surfaces get wet.
- `r_weatherWetnessDryRate 0.02` — how fast they dry; 0.02 is about 50 seconds.
- `r_weatherWetnessSteepDryScale 2` — steep surfaces dry this much faster.
- `r_weatherWetnessAcidAccumulationScale 1`, `r_weatherWetnessAcidDryScale 1` — the same rates in acid rain.

**Compare:** `r_weatherWetnessPersistenceCompare 2` — wetness that follows the rain at once (the stored water keeps being simulated). No split screen: without the stored water the shader can't tell drying ground from dry ground.

**How it works.** A world-space texture over the level stores how much water each spot holds; rain adds to it and time removes it.

- `r_weatherWetnessResolution 256` *(restart)* — resolution of that texture (64–1024).
- `r_weatherWetnessUpdateHz 10` — updates per second.

**Debug**

- `r_weatherWetnessPersistenceDebug 1` — stored water.

Design notes: [rend2-weather-wetness-persistence.md](../rend2-weather-wetness-persistence.md).

<!-- gallery:weather/wet-after-the-rain -->
**Before / after:** vjun1, Standing on the landing pad immediately after rain stops. The animation compresses about 50 seconds of simulated drying into a short loop. Puddle coverage 0.6, height-map shaping disabled; realtime sun enabled.

![Surfaces dry immediately when rain stops](../rendering-gallery/weather/wet-after-the-rain-before.jpg)

![Stored wetness remains after rain stops](../rendering-gallery/weather/wet-after-the-rain-after.jpg)

![Animated before / after](../rendering-gallery/weather/wet-after-the-rain-comparison.gif)
<!-- /gallery:weather/wet-after-the-rain -->

## Puddles

Glossy puddles form on flat exposed floors and ground, with no map changes. On textures with a height map (texture packs), water fills cracks and low spots first. Needs `r_weatherWetness 1`.

**Cost:** light.

- `r_weatherPuddles 0` — 1 on.
- `r_weatherPuddleCoverage 0.35` — share of flat exposed ground covered.
- `r_weatherPuddleScale 192` — size of the puddle pattern.
- `r_weatherPuddleEdgeModel 0` — 1: realistic edges, going from dry ground through a dark damp fringe and a thin film to standing water.
- `r_weatherPuddleUseHeightMap 1` — follow texture height maps where available.

**Compare:** `r_weatherPuddlesCompare` — 1 split screen, 2 off.

**How it works.** A world-space noise pattern, limited to flat (`r_weatherPuddleSlope`) and rain-exposed surfaces, decides where water stands. With a height map, a virtual water level fills the relief from the bottom.

- `r_weatherPuddleRoughness 0.04` — smoothness of standing water.
- `r_weatherPuddleSlope "0.90 0.98"` — how flat a surface must be (surface normal Z where puddles begin and reach full size).
- `r_weatherPuddleHeightSoftness 0.08` — sharpness of the water line in relief.
- `r_weatherPuddleWaterLevelBias 0` — above 0 floods more of the relief, below 0 only the deepest cracks.
- `r_weatherPuddleFringeDarkening 0.18`, `r_weatherPuddleFilmRoughness 0.18` — edge model: darkening of the damp fringe, smoothness of the thin film.

**Debug**

- `r_weatherSurfaceDebug 5..15` — slope, noise, exposure, mask, roughness, eligibility, height, low/high areas, pattern layers, final mask.
- `r_weatherSurfaceDebug 33..36` — edge model: zones (grey dry, brown damp, cyan film, blue water), roughness, darkening, normal.

<!-- gallery:weather/puddles -->
**Before / after:** vjun1, Standing on the landing pad beside the RavenвЂ™s Claw. Coverage 0.6, height-map shaping disabled; realtime sun enabled in both images. Player feet rest on the pad at Z 832.

![Wet surface without puddles](../rendering-gallery/weather/puddles-before.jpg)

![Puddles reflecting the ship and landing gear](../rendering-gallery/weather/puddles-after.jpg)
<!-- /gallery:weather/puddles -->

## Rain rings in puddles

Raindrops make spreading rings in puddles that distort reflections. Needs [puddles](#puddles).

**Cost:** light to medium.

- `r_weatherPuddleRipples 0` — **0** off. **1** a repeating pattern of rings. **2** rings where drops actually land. **3** real rings nearby, pattern farther away.

**Compare:** `r_weatherPuddleRipplesCompare` — 1 split screen (still puddles left), 2 off.
- `r_weatherPuddleRippleStrength 0.35` — how much rings bend reflections.
- `r_weatherPuddleRippleScale 20` — ring size.
- `r_weatherPuddleRippleRate 1.1` — rings per second (mode 1).
- `r_weatherPuddleRippleDistance 1500` — modes 2–3: how far real rings are drawn.

**How it works.** In modes 2 and 3 every rain impact pushes a small water-height field, which spreads and settles like waves.

- `r_weatherPuddleRippleImpulse 0.45` — push per drop.
- `r_weatherPuddleRipplePropagation 10` — wave speed.
- `r_weatherPuddleRippleDamping 2.5` — how fast waves die out.
- `r_weatherPuddleRippleFieldScale 1` — area covered by the field.
- `r_weatherPuddleRippleResolution 256` *(restart)* — field resolution (64–1024).

**Debug**

- `r_weatherSurfaceDebug 17..20` — ring height, normal offset, masking, final normal.
- `r_weatherPuddleRippleDebug 1..4` — impacts, height, velocity, final normal.

Design notes: [rend2-puddle-ripples.md](../rend2-puddle-ripples.md).

<!-- gallery:weather/rain-rings-in-puddles -->
**Before / after:** vjun1, Crouched on the deck with the low lamps reflected in the puddles. Pattern mode 1, ripple strength 0.35, coverage 0.6, height-map shaping off, exposure +0.5.

![Still puddle reflections](../rendering-gallery/weather/rain-rings-in-puddles-before.jpg)

![Rain-ring pattern bending the reflections](../rendering-gallery/weather/rain-rings-in-puddles-after.jpg)

![Animated before / after](../rendering-gallery/weather/rain-rings-in-puddles-comparison.gif)
<!-- /gallery:weather/rain-rings-in-puddles -->

## Water running down walls

Thin streams of water run down exposed slopes and walls in the direction of gravity. Needs `r_weatherWetness 1`.

**Cost:** light.

- `r_weatherRunoff 0` — 1 on.
- `r_weatherRunoffStrength 1` — visibility of the streaks.
- `r_weatherRunoffSpeed 24` — flow speed.
- `r_weatherRunoffScale 48` — streak size.
- `r_weatherRunoffEntities 0` — 1: also on characters, props and moving objects.
- `r_weatherRunoffTrailPersistence 0` — seconds that trails stay dark and glossy after the water passes; needs [wet after the rain](#wet-after-the-rain).

**Compare:** `r_weatherRunoffCompare` — 1 split screen, 2 off.

**How it works.** Gravity projected onto each surface gives the flow direction; an animated pattern of thin streaks moves along it and changes color and gloss. Walls check for rain a little in front of them.

- `r_weatherRunoffProbe 1.5` — that distance; 0 off.

**Debug**

- `r_weatherSurfaceDebug 22..26` — slope class, gravity direction, mask, flow, roughness.
- `r_weatherRunoffTrailDebug 1..2` — stored trails, final trail mask.

Design notes: [rend2-weather-runoff.md](../rend2-weather-runoff.md).

<!-- gallery:weather/water-running-down-walls -->
Across the Vjun landing pad, animated water trails brighten the metal railing and the exposed vertical trim. The underlying wetness and heavy rain are identical. Runoff strength is 3 and streak scale is 28.

![Wet railing with runoff bypassed](../rendering-gallery/weather/water-running-down-walls-before.jpg)

![Water trails brighten the metal facing](../rendering-gallery/weather/water-running-down-walls-after.jpg)

![Animated comparison. Before on the left, after on the right.](../rendering-gallery/weather/water-running-down-walls-comparison.gif)
<!-- /gallery:weather/water-running-down-walls -->

## Weather on specific materials (mod authors)

Keep a roof wet but free of puddles, a cloth dry of standing water, or an indoor shader completely dry. Without an override every material reacts automatically.

Add `weatherResponse <wetness> [<puddle> [<runoff>]]` to a shader or stage, values 0–4, 1 normal:

~~~text
weatherResponse 1.3 1 0.3
~~~

A single `weatherResponse 0` disables all three.

**Debug**

- `r_weatherSurfaceDebug 27..31` — on/off, wetness, puddle and runoff scale, why a surface is excluded.
- `r_weatherMaterialList` — print the drawn shaders with an override or automatic exclusion.
