# Smoke and effects

[All rendering settings](../rendering-features.md)

Smoke, dust and explosions from game effects: softer contact and better transparency, optional 3D volume and lighting, light, heat haze and extra sparks, and objects that break apart. Glowing gas is on [Fog](fog.md#glowing-gas). Volumetric smoke and lit smoke build on [volumetric fog](fog.md#volumetric-fog) (`r_volumetricFog 2`); soft contact and ordering work without it.

## Soft smoke contact

Smoke fades into walls and floors instead of ending in a hard rectangle, and disappears smoothly near the camera. Simple smoke billboards get rounded view-depth thickness while retaining their stock texture. This is already enabled; it does not simulate a 3D cloud or change effect assets.

**Cost:** light to medium; large overlapping clouds cost more.

All settings in this section need `vid_restart`:

- `r_softParticles 1` — **0** hard intersections, **1** soften alpha sprites, **2** also additive sprites.
- `r_softParticleDistance 8` — maximum contact-fade distance in world units; 0 disables contact fading.
- `r_particleVolume 1` — rounded thickness on supported alpha billboards; 0 flat contact fading. Oriented quads and complex materials keep the flat fallback.
- `r_particleSoftScale 0.1` — flat-fallback fade distance as a fraction of sprite radius, capped by `r_softParticleDistance`; 0 uses that fixed distance.
- `r_particleNearFade 1` — smooth fading near the camera.
- `r_particleCulling 1` — conservative near-camera FX bounds; 0 restores legacy culling independently of the shader fade.

**Compare:** `r_softParticlesCompare 2` — the original hard intersections and no near-camera fade. No split screen: sprites are drawn by programs without the split test. For the culling and batching changes as well, use the [modern](../samples/particles-modern.cfg) and [legacy](../samples/particles-legacy.cfg) presets, then `vid_restart`.

**How it works.** Alpha sprites read opaque scene depth and fade over their visible thickness. Simple billboards use a rounded depth interval; complex or modified materials retain their existing UVs and flat fallback. It cannot solve collisions or arbitrary intersecting transparent meshes.

Design notes: [particle rendering](../rend2-particles.md), [smoke benchmark and screenshots](../rend2-smoke-volume-benchmark.md).

<!-- gallery:effects/soft-smoke-contact -->
**Before / after:** t2_rogue, Standing on the lower industrial floor, looking down at the intersecting smoke plane. Controlled renderer smoke sprite, distance 118 and radius 64. Particle lighting and SSR bypassed in both images. Legacy soft-particle settings (soft particles, rounded volume and near fade off) compared with the enabled preset, using a renderer restart. The same unobstructed BSP floor is used in both captures.

![Smoke sprite ends at a hard floor intersection](../rendering-gallery/effects/soft-smoke-contact-before.jpg)

![Soft depth contact removes the hard intersection](../rendering-gallery/effects/soft-smoke-contact-after.jpg)
<!-- /gallery:effects/soft-smoke-contact -->

## Smoke and glass ordering

Supported smoke, glass and translucent surface passes draw in depth order, so nearer smoke no longer disappears behind the reflection pass of stock glass. Each material's passes stay together. Compatible adjacent sprites also share draw calls. These settings are already enabled.

All four settings need `vid_restart`:

- `r_transparencySort 1` — depth-order compatible translucent world/model surfaces and particles within each authored render layer.
- `r_particleSort 1` — particle-only depth ordering when `r_transparencySort 0`.
- `r_particleBatching 1` — batch adjacent compatible single-pass sprites after sorting.
- `r_particleDepthOnDemand 1` — copy scene depth only when a particle draw needs it.

**Compare:** `r_transparencySortCompare 2` — the original shader-sort order. No split screen: the draw order is one list for the whole view. The legacy preset above switches all particle changes off. Center-depth sorting cannot correctly order every intersecting mesh; refraction, depth-writing, deformed and other special materials retain their existing paths.

**Debug**

- `r_particleProfile 1` — main-pass CPU and sorting/submission records. Mode 2 buffers records until `r_particleTest profile-dump` to keep log output outside measured frames.
- `r_particleTest` — controlled smoke fixtures with `developer 1`; `r_particleTest 0` removes them.

Design notes: [particle rendering](../rend2-particles.md), [measured costs and limitations](../rend2-smoke-volume-benchmark.md).

## Animated explosion smoke and steam

The optional `zzzzz_rend2_stock_smoke.pk3` updates the lingering smoke from rockets and thermal detonators, plus eight steam effects. The puffs curl, rise and disperse. Each material blends between the 16 frames of its smoke or vapor atlas and uses six baked light responses to shade the animated shape. Existing flashes, sparks, sounds and scorch marks are kept.

Copy the PK3 into `base` or the active mod directory. Run `exec rend2_stock_smoke.cfg`, then `vid_restart`. The preset enables motion, flipbooks, six-way sprite lighting, `r_volumetricFog 2`, `r_volumetricParticles 1` and `r_volumetricSelfShadow 2`. Set `r_volumetricParticles 0` for lit sprites alone, or `r_fxFlipbook 0` for a still image. To restore the original effect definitions, remove the PK3 and restart the game.

**Lighting and light shafts.** The animated layer uses camera-facing sprites that pick up the direction, color and shadows of scene lighting. The same puffs contribute density to the [fog grid](#volumetric-smoke). Each volume is a soft ellipsoid that follows its sprite's motion, size and alpha fade. The existing rocket volume is carried forward, thermal smoke has denser and darker media, and steam has lighter, cooler media with more forward scattering.

With [media self-shadowing](fog.md#shadows-inside-thick-fog), that density can dim light traveling through it. `r_volumetricSelfShadow 1` handles sunlight, and mode `2` also handles a limited set of dynamic lights. Apply the mode with `vid_restart`. A visible shaft needs a suitable light, scattering medium along the beam and contrast from a shadow or a narrow beam. Smoke density attenuates light within the fog pass.

For shadows cast by these puffs onto walls and floors, see [spotlight smoke shadows](#smoke-shadows-from-spotlights) and [sun smoke shadows](#smoke-shadows-from-the-sun).

**Measured cost.** Hidden SP on Hoth3 at 960×540 on an RTX 2060. Each load froze eight instances of one effect and collected 85 frames per run, with two runs per preset. The previous PK3 used lit sprites. The updated preset adds particle media and mode-2 self-shadowing. Combined fog GPU passes took 0.329–0.332 → 0.467–0.475 ms for rockets, 0.338–0.351 → 0.531–0.533 ms for thermal detonators, and 0.363–0.367 → 0.574–0.582 ms for steam. The eight steam emitters hit the 128-volume upload limit in both runs.

The newer [stock FX pack](#stock-fire-exhaust-and-explosions) includes these assets. [Dense volumetric steam](#dense-volumetric-steam) covers the expanded upload path.

<!-- gallery:effects/animated-explosion-smoke-and-steam -->
**Before / after, animated sprites:** Hoth3, with the same camera and effect seed for the rocket and thermal detonator. The third pair shows the map's running pressurized steam emitter. Volumetric FX particle injection was disabled in these captures.

![Original lingering rocket smoke](../rendering-gallery/effects/stock-rocket-smoke-before.jpg)

![Animated rocket smoke curls away from the blast](../rendering-gallery/effects/stock-rocket-smoke-after.jpg)

![Original lingering thermal detonator smoke](../rendering-gallery/effects/stock-thermal-smoke-before.jpg)

![Animated thermal detonator smoke rises and disperses](../rendering-gallery/effects/stock-thermal-smoke-after.jpg)

![Original pressurized steam on Hoth3](../rendering-gallery/effects/stock-pressurized-steam-before.jpg)

![Animated pressurized steam on Hoth3](../rendering-gallery/effects/stock-pressurized-steam-after.jpg)

**Before / after, light shafts:** Hoth3 in hidden SP with a fixed test spotlight and a thin background haze. Each pair holds the same animated puffs, camera, light, and media self-shadowing setting while FX particle density switches off and on. Three overlapping rocket bursts, one thermal blast and one steam jet illuminate the near side of the volume and dim the beam beyond it. A separate control switches self-shadowing with and without particle density to account for attenuation by the background haze. The spotlight and haze are test fixtures.

![Rocket smoke sprites in the spotlight](../rendering-gallery/effects/stock-rocket-light-shaft-before.jpg)

![Rocket smoke with particle volume in the spotlight](../rendering-gallery/effects/stock-rocket-light-shaft-after.jpg)

![Thermal detonator smoke sprites in the spotlight](../rendering-gallery/effects/stock-thermal-light-shaft-before.jpg)

![Thermal detonator smoke with particle volume in the spotlight](../rendering-gallery/effects/stock-thermal-light-shaft-after.jpg)

![Steam sprites in the spotlight](../rendering-gallery/effects/stock-steam-light-shaft-before.jpg)

![Steam with particle volume in the spotlight](../rendering-gallery/effects/stock-steam-light-shaft-after.jpg)
<!-- /gallery:effects/animated-explosion-smoke-and-steam -->

## Volumetric smoke

Original smoke is a stack of flat transparent pictures. It doesn't block what is behind it in proportion to its thickness, lamps don't color it, and sun beams don't enter it. With this, smoke from effects also becomes real fog in the volumetric fog grid: it is lit and shadowed like the rest of the fog, hides the background according to its depth, and sabers glow inside it. The original sprites are still drawn on top.

Stock effects have no volume data, so the game recognizes known smoke effects automatically. Mods can also give their effects volume directly.

**Cost:** medium; heavy when large clouds overlap.

- `r_volumetricParticles 0` — 1 on. Without it nothing below is shown.
- `fx_physicalization 0` — automatic volume for stock smoke: **0** off, **1** every recognized effect, **2** only effects in `fx_physicalizationOptIn`, **3** every recognized effect except `fx_physicalizationOptOut`.
- `fx_physicalizationStrength 1` — density of the automatic smoke, 0–16.
- `fx_physicalizationOptIn ""`, `fx_physicalizationOptOut ""` — effect names for modes 2 and 3, separated by spaces, commas or semicolons, e.g. `"volumetric/black_smoke;rocket/explosion"`. A list only picks among recognized effects; it can't turn an unknown effect into smoke.
- `fx_physicalizationComposite 0` — 1: also smoke inside composite explosions.
- `fx_physicalizationEmission 0` — 1: known stock flames and fireballs [glow](fog.md#glowing-gas).
- `fx_physicalizationAdaptive 0` — 1: fit size, softness and density of automatic smoke to each effect.

**Compare:** `r_volumetricParticlesCompare` — 1 split screen (flat sprites only left), 2 off. It covers the automatic smoke too.

**Mod authors:** add this to an EFX `Particle` or `OrientedParticle`; it works even with `fx_physicalization 0`:

~~~text
volumetricMedia
{
    extinction 0.04 0.06
    albedo 0.07 0.07 0.07
    radiusScale 1
    aspect 1 1 0.8
    softness 0.7
}
~~~

`extinction` sets how much light the smoke blocks, `albedo` its color (dark here), the rest its shape.

**How it works.** Each accepted particle adds a soft 3D blob of density to the fog cells it covers, every frame. Authored data wins; automatic matching is conservative and only accepts effects it recognizes. The most important particles are uploaded first, up to a limit.

- `r_volumetricParticlesMax 128` controls the upload budget. With [expanded storage](#dense-volumetric-steam), 128 selects the expanded budget and lower values set an explicit cap.
- `r_volumetricParticlesScale 1` — density multiplier.
- `r_volumetricParticlesHistory 0.3` — how much frame averaging is kept where smoke changes; lower reduces smearing behind moving smoke.
- `fx_physicalizationAggregate 0` — experimental: merge exactly overlapping automatic clouds.

**Debug**

- `r_volumetricFogDebug 26..28` — particle density, history reduction, bounds.
- `r_volumetricParticlesDebug 1` — print culling statistics.
- `r_volparticles` — submission, culling and upload limits.
- `fx_physicalizationDebug 1` — classification and submitted smoke.
- `fxaudit <efx>` — whether an effect qualifies (SP, `developer 1`).
- `fx_physicalizationSources 0` — 1: track which effect each particle belongs to, for `fxsources` (SP/MP, `developer 1`). No visual change.

Design notes: [legacy-fx-physicalization.md](../legacy-fx-physicalization.md).

<!-- gallery:effects/volumetric-smoke -->
**Before / after:** t3_stamp, Standing on the factory floor beside the cargo container. Authored stationary fixture, not automatic stock classification: radius 48, alpha 0.15, extinction 0.03, albedo 0.7, volume radius scale 1.5, softness 0.7. Three stationary test point lights, spread 1. Fog sun scale 0 and baked scale 1. Sprite retained in both images.

![Smoke sprite without a fog-grid volume](../rendering-gallery/effects/volumetric-smoke-before.jpg)

![Authored smoke scatters light in the fog grid](../rendering-gallery/effects/volumetric-smoke-after.jpg)
<!-- /gallery:effects/volumetric-smoke -->

## Smoke shadows from spotlights

A cloud of smoke in front of a spotlight dims the light that reaches the floor and walls behind it. A cloud outside the camera's view can still cast a shadow. Rend2 selects one projected spotlight whose cone overlaps the smoke.

Set `r_smokeShadows 1`, `r_spotLights 1`, `r_spotLightShadows 1`, `r_dlightMode 2` (or `3`), and `r_volumetricParticles 1`, then run `vid_restart`. The effect defaults to off and requires OpenGL 4.3 and a particle effect with [volumetric media](#volumetric-smoke). The spotlight's 256 × 256 map records the accumulated optical depth at 16 distances so a surface in front of the smoke still receives the light.

<!-- gallery:effects/smoke-shadows-from-spotlights -->
The two frames come from the same SP test room at 800 × 450 with one fixed spotlight and a stationary smoke volume outside the view. Submitting the smoke volume darkens the wall and floor. The fog pass was disabled to isolate surface lighting.

![Spotlight on the wall and floor with smoke volume submission disabled](../rendering-gallery/effects/smoke-shadows-from-spotlights-before.png)

![The same spotlight with a soft shadow from smoke outside the frame](../rendering-gallery/effects/smoke-shadows-from-spotlights-after.png)
<!-- /gallery:effects/smoke-shadows-from-spotlights -->

## Smoke shadows from the sun

Smoke casts a soft shadow onto surfaces lit by the realtime sun. The sun uses a separate orthographic optical-depth map, so it can cast smoke shadows in the same frame as a [spotlight](#smoke-shadows-from-spotlights). The map covers a 2,048-unit square around the camera in light space and fades out at the edges.

Set `r_smokeSunShadows 1` and `r_volumetricParticles 1`, then run `vid_restart`. The effect defaults to off and requires OpenGL 4.3 and [realtime sunlight](shadows.md#sun-shadows). On a stock map without a realtime sun, enable `r_forceSun 1` to use the map's sun direction.

**Stock-map replay.** Load `devmap t3_hevil` in SP. The stock thermal detonator effect submits smoke with `fx_physicalization 1` and `fx_physicalizationComposite 1`. The comparison uses `r_sunlightMode 2` and `r_volumetricFog 0`, both set before `vid_restart`. Run the commands below after loading the map. The brighter sun and denser smoke make the shadow easy to see against the stone tiles.

~~~text
developer 1
r_forceSun 1
r_forceSunLightScale 4
r_forceSunMapLightScale 0.55
fx_physicalization 1
fx_physicalizationComposite 1
fx_physicalizationStrength 7
fixedtime 16
fxcam 650 -907 2468 0
wait 16
fxplay thermal/explosion 70 93
fxcam 817 -734 2524 245 23
wait 92
fx_freeze 1
~~~

Toggle `r_volumetricParticles 0` and `1` to compare the shadow on the frozen frame. The smoke sprites stay visible. Set `fx_freeze 0` to resume the effect.

<!-- gallery:effects/smoke-shadows-from-the-sun -->
The first pair shows the same frozen thermal detonator blast on the stock `t3_hevil` tower terrace, captured from the same camera. The shadow falls across the stone tiles below and to the right of the smoke.

![Stock thermal detonator smoke above the sunlit terrace with volume submission disabled](../rendering-gallery/effects/smoke-shadows-from-the-sun-thermal-before.jpg)

![A soft smoke shadow crosses the terrace tiles in the same frame](../rendering-gallery/effects/smoke-shadows-from-the-sun-thermal-after.jpg)

The two frames come from the same SP test room at 800 × 450. The camera and sun stay fixed while smoke volume submission changes. The cloud is outside the view and the lighting comes from the sun with dynamic lights and volumetric fog disabled.

![Sunlight on the far wall and floor with smoke volume submission disabled](../rendering-gallery/effects/smoke-shadows-from-the-sun-before.png)

![The same sunlight with an off-camera smoke shadow crossing the wall and floor](../rendering-gallery/effects/smoke-shadows-from-the-sun-after.png)
<!-- /gallery:effects/smoke-shadows-from-the-sun -->

## Dense volumetric steam

Many overlapping jets can exhaust the uniform-buffer budget of 128 uploaded smoke volumes. Set `r_volumetricParticlesStorage 1` and run `vid_restart` to use expanded shader storage on the OpenGL 4.3 compute fog path. It can hold up to 1,024 live submissions and the history required for recently expired particles. The renderer retains each particle's ellipsoid, density and lighting. The default setting is `0`. OpenGL 3.2 and configurations without the compute fog path use the uniform-buffer path.

The default `r_volumetricParticlesMax 128` admits the expanded budget when expanded storage is active. An explicit value below 128 still lowers the budget. `r_volparticles` reports uploaded and capped volumes and the per-slice list pool.

In hidden SP on Hoth3, twelve jets produced 257 live volumes. Expanded storage uploaded all 257 and dropped none. The uniform path uploaded 128. The same 96-volume budget produced pixel-identical frames in the checked region. Combined fog passes took 4.000 → 4.022 ms on the equal-budget comparison and 4.298–4.310 → 5.363 ms with 129 additional volumes. These RTX 2060 runs used a fixed spotlight and a thin background haze at 960 × 540. The GPU reported its P8 power state. [Storage details](../rend2-volumetric-fog.md#expanded-particle-storage) · [Smoke and steam light shafts](#animated-explosion-smoke-and-steam).

<!-- gallery:effects/dense-volumetric-steam -->
Hoth3 with the same camera, scene, puffs and spotlight. Only the volume budget and storage mode vary between the two pairs.

![Before: Twelve steam jets with 128 volumes uploaded.](../rendering-gallery/effects/fx-public-steam-storage-before.jpg)

![After: The same jets with all 257 volumes uploaded.](../rendering-gallery/effects/fx-public-steam-storage-after.jpg)

![Before: Uniform storage with a 96-volume budget.](../rendering-gallery/effects/fx-public-steam-equal-budget-before.jpg)

![After: Expanded storage with the same 96 volumes. The checked image region matched exactly.](../rendering-gallery/effects/fx-public-steam-equal-budget-after.jpg)
<!-- /gallery:effects/dense-volumetric-steam -->

## Lit smoke sprites

Ordinary smoke sprites keep their painted color everywhere: bright white smoke in a dark room. With this, they take the light around them: dark in the dark, orange next to fire, blue next to a saber. Glowing additive effects (sparks, flames) stay unlit. Works on stock effects.

**Cost:** medium.

- `r_particleLighting 0` *(restart)* — 1 on.
- `r_particleLightingMix 1` — 0 the painted color … 1 fully lit.
- `r_particleLightingScale 1` — brightness of the light; 1 leaves smoke in average map light unchanged.
- `r_particleLightingFloor 0.03` — minimum brightness, so smoke never goes fully black.

**Compare:** `r_particleLightingCompare` — 1 split screen (painted color left), 2 off.

**How it works.** Each sprite samples baked, sun and dynamic light from the volumetric fog's light grid at its position. Only the color changes, not shape or motion.

**Debug**

- `r_particleLightingDebug 1..5` — light field, baked only, sun only, dynamic only, which sprites are lit.

<!-- gallery:effects/lit-smoke-sprites -->
**Before / after:** t3_stamp, Standing on the factory floor beside the cargo container. Controlled renderer sprite: distance 120, radius 36, count 1. Particle lighting mix 1, scale 1, floor 0.03. Fog grid enabled. Small background effect differences remain in the repeat control (mean 0.041/255), compared with a lighting change of 16.39/255.

![Smoke with its painted color](../rendering-gallery/effects/lit-smoke-sprites-before.jpg)

![Smoke sampling the surrounding light field](../rendering-gallery/effects/lit-smoke-sprites-after.jpg)
<!-- /gallery:effects/lit-smoke-sprites -->

## Light from sparks and fire

Fire and sparks can illuminate nearby floors, walls and characters through authored lights in the EFX file. Standard `Light` handles brief flashes. `FillLight` gives repeated fires a separate per-scene budget and combines coincident submissions. The stock overrides give fire lights `shadows 1`.

- `r_fxLights 1` enables `FillLight`. `r_fxLightsMax 16` sets its scene budget.
- `r_dlightMode 2` enables dynamic light shadows. Apply the setting with `vid_restart`.
- `r_fxLightsCompare 2` suppresses `FillLight` for comparison.

[Design and authoring reference](../rend2-fx-upgrades.md#1-fx-lights-r_fxlights).

<!-- gallery:effects/light-from-sparks-and-fire -->
**Historical before / after:** t3_stamp, Standing on the factory floor beside the cargo container. Authored stationary sprite with the stock fire2 shader, radius 24, color 1/0.25/0.05. Effect-light scale 28 (default 7), maximum 32, exposure +1. Area lights, SSGI and volumetric fog bypassed.

![Fire sprite without an extracted light](../rendering-gallery/effects/light-from-sparks-and-fire-before.jpg)

![Fire lights nearby surfaces](../rendering-gallery/effects/light-from-sparks-and-fire-after.jpg)
<!-- /gallery:effects/light-from-sparks-and-fire -->

## Heat haze

An EFX file can add `Haze` to fire, explosions or flashes, and `Shockwave` for an expanding ripple. The renderer draws authored fields at half resolution and uses scene depth when compositing them.

- `r_fxDistortion 1` enables the pass after `vid_restart`.
- `r_fxDistortionStrength 1` sets the global strength. `r_fxDistortionMax 96` caps the number of fields per scene.
- `r_fxDistortionCompare` supports 1 for a split screen and 2 to suppress the effect.

[Design and authoring reference](../rend2-fx-upgrades.md#2-heat-haze--distortion-r_fxdistortion).

<!-- gallery:effects/heat-haze -->
**Historical before / after:** t2_rogue, Standing on the lower industrial walkway, looking toward the floor below the lit wall panels. Controlled stationary authored sprite using the stock fire2 shader. Distortion strength 4 for visibility; all additional FX layers, GPU particles and extracted lights bypassed. Camera and effect are frozen for the comparison.

![Fire sprite without heat distortion](../rendering-gallery/effects/heat-haze-before.jpg)

![Heat distortion bends the sprite and background](../rendering-gallery/effects/heat-haze-after.jpg)
<!-- /gallery:effects/heat-haze -->

## Extra sparks and embers

An EFX file can add `GpuSparks`, `GpuEmbers` or `GpuDust`. These bursts use a GPU pool with gravity, turbulence and contacts against visible geometry. The original effect supplies its regular sprites and other primitives on hardware without compute support.

- `r_fxGpuParticles 1` enables the pool with GL 4.3 and `r_gl43 1`. Apply changes with `vid_restart`.
- `r_fxGpuParticlesDensity 1` multiplies authored burst counts.
- `r_fxGpuParticlesCompare` supports 1 for a split screen and 2 to suppress the effect.

[Design and authoring reference](../rend2-fx-upgrades.md#3-gpu-secondary-particles-r_fxgpuparticles).

<!-- gallery:effects/extra-sparks-and-embers -->
**Historical before / after:** t2_rogue, Standing on the lower industrial walkway, looking toward the floor below the lit wall panels. Stock thermal/explosion effect spawned at distance 130. Secondary-particle density 4; additional FX layers, distortion and extracted sprite lights bypassed. Frozen at 35 frames after the event.

![Stock thermal explosion only](../rendering-gallery/effects/extra-sparks-and-embers-before.jpg)

![Secondary GPU sparks and embers](../rendering-gallery/effects/extra-sparks-and-embers-after.jpg)
<!-- /gallery:effects/extra-sparks-and-embers -->

## Fuller impacts and explosions

The stock override PK3 adds chosen layers directly to the relevant EFX files. Brief flashes use `Light`, and secondary particles and shockwaves use explicit GPU and distortion primitives. Most stock impacts already include a decal or child spark effect. The archive preserves those layers.

Install `zzzz_rend2_authored_fx.pk3` with the updated engine, Rend2 and SP game DLL. Compare the relevant layer settings or run with the original PK3s.

[Build the stock override](../rend2-fx-upgrades.md#4-auto-layering-r_fxlayering).

<!-- gallery:effects/fuller-impacts-and-explosions -->
**Historical before / after:** t2_rogue, Standing on the lower industrial walkway, looking toward the floor below the lit wall panels. Two replays of stock thermal/explosion at distance 130, captured 10 frames after each trigger. Additional GPU detail and standalone distortion bypassed; the layering supplies its own missing layers. Effect randomness and timing can differ between the replays.

![Stock thermal explosion](../rendering-gallery/effects/fuller-impacts-and-explosions-before.jpg)

![Missing effect layers added](../rendering-gallery/effects/fuller-impacts-and-explosions-after.jpg)
<!-- /gallery:effects/fuller-impacts-and-explosions -->

## Motion-blurred sparks

A spark, ember or bit of debris that crosses the screen in one frame used to show as a dot jumping from place to place. With this, fast particles are drawn as short streaks along the way they moved since the last frame, counting both their own speed and the camera's turn, so they look like a camera saw them. A streak is as bright in total as the dot it replaces, so nothing gets brighter, and particles still fade softly where they touch walls. Slow particles and smoke stay as they were. Works on the effect sprites and on the [extra sparks](#extra-sparks-and-embers).

**Cost:** light.

- `r_fxMotionBlur 0` — 1 on.
- `r_fxMotionBlurShutter 0.5` — streak length as a fraction of the last frame's motion, 0–1.
- `r_fxMotionBlurMax 64` — longest streak in pixels.

**Compare:** `r_fxMotionBlurCompare` — 1 split screen, 2 off.

**How it works.** The game tells the renderer where each sprite was last frame; the renderer projects both positions with this and last frame's camera and stretches the sprite between them, dimming it by how much longer it got.

Design notes: [rend2-fx-upgrades.md](../rend2-fx-upgrades.md#5-particle-motion-blur-r_fxmotionblur).

<!-- gallery:effects/motion-blurred-sparks -->
**Before / after:** t2_rogue, Standing on the industrial floor, observing a thermal explosion. Stock thermal/explosion at distance 160, secondary-particle density 4, fixedtime 16. Particle shutter 1 and maximum stretch 96 pixels. Still images are adjacent frames; the animation uses the same-frame split comparison (before left, after right). Whole-camera motion blur and additional effect layers bypassed.

![Particle motion blur bypassed](../rendering-gallery/effects/motion-blurred-sparks-before.jpg)

![Particle motion blur enabled](../rendering-gallery/effects/motion-blurred-sparks-after.jpg)

![Animated before / after](../rendering-gallery/effects/motion-blurred-sparks-comparison.gif)
<!-- /gallery:effects/motion-blurred-sparks -->

## Smoke reacts to Force Push and Pull

With fx_modernMotion 1, use fx_smokeForce 1 (default) to scatter swirling smoke with Push
or draw it inward with Pull. This works independently of fx_fireForce. It affects animated soot
from the stock packs and the modern smoke sample. Steam and ordinary smoke sprites keep their existing motion.
Set fx_smokeForce 0 to restore the previous behaviour, including any response built into fire effects.

Fire and smoke respond up to 90 degrees from the cast direction, above, below and to either side.
At 60 degrees the gust has half strength. At 90 degrees it fades to zero. Gameplay targeting is unchanged.

## Fire reacts to Force Push and Pull

Force Push bends the flame away from the caster. Force Pull draws it toward the caster. The base stays close to the burner while loose smoke and sparks travel with the gust. A strong cast at close range can briefly put out the flame and its dynamic light. The flame relights on its own while the emitter is running.

`fx_fireForce 1` enables this by default with the updated [stock FX pack](#stock-fire-exhaust-and-explosions). Set it to `0` for a live comparison. In single player, both the player and NPCs can affect fire. Mod authors can enable the response per flame, smoke, spark or light primitive using [`fireResponse`](../rend2-stock-fx-upgrade.md#force-push-and-pull).

<!-- gallery:effects/fire-reacts-to-force-push-and-pull -->
The first two screenshots show level 2 Push and Pull from the same NPC in a controlled SP scene on `hoth3`. The NPC casts from the left of the frame. The last two show blowout and relight after a level 3 player Push on a stock `kor1` brazier.

![Force Push from an NPC bends the flame to the right.](../rendering-gallery/effects/force-fire-push.jpg)

![Force Pull from the same NPC bends the flame to the left.](../rendering-gallery/effects/force-fire-pull.jpg)

![A strong player Push snuffs out a brazier on kor1.](../rendering-gallery/effects/force-fire-blowout.jpg)

![The same brazier after the flame and its dynamic light recover.](../rendering-gallery/effects/force-fire-relight.jpg)

<!-- /gallery:effects/fire-reacts-to-force-push-and-pull -->

## Stock fire, exhaust and explosions

The optional `~rend2_stock_fx.pk3` updates 66 stock effect definitions and includes the earlier [smoke and steam pack](#animated-explosion-smoke-and-steam). Warm and cool torches have distinct flame shapes and rising smoke. The early fireball uses its own atlas. Mines, detpacks and large scripted blasts have separately tuned lingering smoke. An additive hot trail and detached smoke puffs give rocket and jetpack exhaust different lifetimes. Ship exhaust and swoop boost use tuned age curves.

Put the PK3 in `GameData/base` or the active mod directory and keep the `~` prefix for load priority. Run `exec rend2_stock_fx.cfg` and `vid_restart` to enable the render and client switches. The original authored pack supplies the Korriban entity override that selects the baked-light torch variant.

In the hidden SP stress test with 24 emitters, main-view GPU time for the mini flame jet went from 3.31–3.34 to 2.97–3.03 ms. Rocket exhaust reduced recorded draw-list entries from 120–127 to 79–91. Its GPU ranges overlapped. [Installation, pack coverage and all four stress tests](../rend2-stock-fx-upgrade.md).

<!-- gallery:effects/stock-fire-exhaust-and-explosions -->
Hoth3 with the previous authored FX and stock smoke packages on the left, and the new package on the right.

![Before: Warm torch using the previous authored pack.](../rendering-gallery/effects/fx-public-torch-before.jpg)

![After: The updated flame silhouette and rolling smoke.](../rendering-gallery/effects/fx-public-torch-after.jpg)

![Before: Blue torch using the previous authored pack.](../rendering-gallery/effects/fx-public-blue-torch-before.jpg)

![After: Blue flame atlas and a separately fading plume.](../rendering-gallery/effects/fx-public-blue-torch-after.jpg)

![Before: A staged mini flame jet using the previous pack.](../rendering-gallery/effects/fx-public-mini-jet-before.jpg)

![After: The same jet with an animated hot core and fewer particles.](../rendering-gallery/effects/fx-public-mini-jet-after.jpg)

![Before: A stress bank of staged rocket exhaust emitters.](../rendering-gallery/effects/fx-public-exhaust-before.jpg)

![After: The same bank with detached soot puffs and a shorter hot trace.](../rendering-gallery/effects/fx-public-exhaust-after.jpg)

![Before: Detpack explosion with the previous authored effects.](../rendering-gallery/effects/fx-public-detpack-before.jpg)

![After: Detpack explosion with the updated fireball and lingering smoke.](../rendering-gallery/effects/fx-public-detpack-after.jpg)
<!-- /gallery:effects/stock-fire-exhaust-and-explosions -->

## Stock arcs, sparks, water and dust

Power bolts keep their bright core and add short electric forks. Blue sparks use fewer redundant sprites and can use the GPU spark pool. The spark explosion's smoke children now point to their stock files.

Water splashes pair short-lived spray with a ring aligned to the contact plane. Projectile impacts reuse the water entry event and ripple impulse. Waterfall contact spray works alongside the existing mist. Acid and lava retain their own color and fading. Rock impacts, falling dust and cold breath use animated puffs.

With 24 emitters in hidden SP on Hoth3, main-view GPU time for blue sparks went from 3.13–3.80 to 2.90–2.99 ms on an RTX 2060. The water scene went from 3.05–3.11 to 3.31–3.44 ms with the new ring and animated spray cloud. [Stock effect pack and test setup](../rend2-stock-fx-upgrade.md).

<!-- gallery:effects/stock-arcs-sparks-water-and-dust -->
Hoth3 with the same effect paths staged with the previous and updated packages.

![Before: Staged power bolt with its previous light and two lines.](../rendering-gallery/effects/fx-public-powerbolt-before.jpg)

![After: Short electrical forks along the same core.](../rendering-gallery/effects/fx-public-powerbolt-after.jpg)

![Before: A stress bank of 24 blue spark emitters.](../rendering-gallery/effects/fx-public-blue-sparks-before.jpg)

![After: The same bank with fewer redundant CPU sprite particles.](../rendering-gallery/effects/fx-public-blue-sparks-after.jpg)

![Before: Staged stock water impact.](../rendering-gallery/effects/fx-public-water-impact-before.jpg)

![After: Shorter spray and an aligned expanding ring.](../rendering-gallery/effects/fx-public-water-impact-after.jpg)

![Before: Staged dustfall effect with its stock smoke texture.](../rendering-gallery/effects/fx-public-falling-dust-before.jpg)

![After: The same effect with animated drifting dust.](../rendering-gallery/effects/fx-public-falling-dust-after.jpg)
<!-- /gallery:effects/stock-arcs-sparks-water-and-dust -->

## Material impacts and weapon effects

The impact trace selects directional metal sparks, a mineral dust puff or a short glass glint. Weapon-specific contact flashes, sounds and marks still play. The pack also updates saber contact sparks and steam, Force Lightning and Drain accents, and the Disruptor impact ring.

- `fx_stockMaterialImpacts 1` adds material-specific details to supported blaster and projectile wall hits.
- `fx_stockSaberTrail 1` fades the older edge, avoids stretched segments after large steps, and clips the SP blade to a solid hit.
- `fx_stockSaberCore 1` stabilizes the glow and core width during ignition.
- `fx_stockDisruptor 1` adds a brief warm halo between the existing start and impact positions of primary and charged shots.

The four client controls default to off and apply live. Hidden SP captured live saber swings and Disruptor shots. Material-specific sprites were also staged directly for inspection. Both SP and MP client modules built in Release x64. [Compatibility and supported wall hits](../rend2-stock-fx-upgrade.md#client-controls).

<!-- gallery:effects/material-impacts-and-weapon-effects -->
Hoth3 live and staged captures. The last three images show direct previews of the individual material recipes.

![Before: Live Disruptor shot at a console.](../rendering-gallery/effects/fx-public-disruptor-before.jpg)

![After: The same shot with the warm halo on the traced beam.](../rendering-gallery/effects/fx-public-disruptor-after.jpg)

![Before: Live swing with the legacy blade and trail.](../rendering-gallery/effects/fx-public-saber-before.jpg)

![After: Live swing with the revised blade and trail settings.](../rendering-gallery/effects/fx-public-saber-after.jpg)

![Before: Staged saber block using the original effects.](../rendering-gallery/effects/fx-public-saber-contact-before.jpg)

![After: Revised spark trails and soft contact smoke.](../rendering-gallery/effects/fx-public-saber-contact-after.jpg)

![Directional metal sparks. Direct EFX preview on Hoth3.](../rendering-gallery/effects/fx-public-impact-metal.jpg)

![Mineral impact dust. Direct EFX preview on Hoth3.](../rendering-gallery/effects/fx-public-impact-stone.jpg)

![Short glint for glass impacts. Direct EFX preview on Hoth3.](../rendering-gallery/effects/fx-public-impact-glass.jpg)
<!-- /gallery:effects/material-impacts-and-weapon-effects -->

## Authored particle motion and materials

An EFX can give a smoke puff its own drag, curl, lift and wind response. Age curves control its size, opacity and brightness. The renderer blends adjacent frames of an authored sprite atlas. Six baked direction maps make the changing smoke shape respond to the scene's main light direction.

- `fx_modernMotion 1` enables the authored forces and age curves.
- `r_fxFlipbook 1` plays and blends the atlas. With the switch off the material uses its still frame.
- `r_fxSixWay 1` enables directional shading when the material supplies the maps.
- `fx_modernWorld 1` lets particles with `worldResponse` react to nearby motion and a Force Push. It also enables the separate surface-aware blaster detail.
- `r_fxGpuParticleRange 1` lets the existing OpenGL 4.3 GPU spark, ember and dust pool skip inactive blocks at its ends. Overlapping bursts and pool wrap can keep the range wide.

These switches default to off. The sample PK3 contains opt-in recipes and original art. The separate stock FX pack applies selected techniques to the stock effect paths. [Authoring syntax and SP preview commands](../rend2-modern-vfx.md) · [Stock FX pack](#stock-fire-exhaust-and-explosions).

<!-- gallery:effects/authored-particle-motion-and-materials -->
Controlled single-player Hoth3 captures of the sample PK3. Each pair isolates one switch.

![Before: Sample smoke with stock particle motion.](../rendering-gallery/effects/fx-public-motion-before.jpg)

![After: The same sample recipe with authored flow and age curves enabled.](../rendering-gallery/effects/fx-public-motion-after.jpg)

![Before: Still fallback on the sample smoke material.](../rendering-gallery/effects/fx-public-flipbook-before.jpg)

![After: Age-driven flipbook playback on the same effect.](../rendering-gallery/effects/fx-public-flipbook-after.jpg)

![Before: Sample smoke under the fixed test light, directional masks off.](../rendering-gallery/effects/fx-public-six-way-before.jpg)

![After: Six-way shading enabled under the same light.](../rendering-gallery/effects/fx-public-six-way-after.jpg)

![Before: Sample smoke without world response.](../rendering-gallery/effects/fx-public-force-field-before.jpg)

![After: The same sample smoke responding to a staged Force Push field.](../rendering-gallery/effects/fx-public-force-field-after.jpg)

![Before: Sample sparks with particle history trails off.](../rendering-gallery/effects/fx-public-trail-shape-before.jpg)

![After: The same sparks with their authored trails enabled.](../rendering-gallery/effects/fx-public-trail-shape-after.jpg)
<!-- /gallery:effects/authored-particle-motion-and-materials -->

## Particle ribbon batching

An authored trail connects recent particle positions into a tapered ribbon. With batching enabled, compatible additive ribbons share a vertex pair between adjacent segments and send each ribbon as one indexed surface. The original UVs, colors, widths and triangles are retained.

Set `fx_modernTrails 1` to draw authored ribbons and `r_fxTrailBatching 1` to batch them. Both default to off and apply live. Alpha-blended, depth-writing, multi-pass and cross-fog ribbons keep segment submission. Each batched ribbon sorts as one surface. The existing 192-segment budget still applies.

On Hoth3 at 960 × 540 on an RTX 2060, 24 staged trails filled that budget with 192 segments from 18 ribbons. Two runs per mode collected 118 frames per run. Total draw-list items fell from 334 to 160. CPU main-view record and submission fell from 3.830–4.051 ms to 2.323–2.351 ms. Main-view GPU time fell from 4.793–5.056 ms to 3.202–3.249 ms.

Six pixels in the trail region changed by one display code. The alpha fallback matched exactly. In a separate OpenGL 3.2 run with per-surface transparency sorting off, the original additive draws were already coalesced. In that case total draw items stayed at 120 and polygon submissions dropped from 197 to 23. [Benchmark and capture commands](../rend2-modern-vfx.md#ribbon-draw-batching).

<!-- gallery:effects/particle-ribbon-batching -->
Hoth3 with the same frozen trail history, camera and shader in each image.

![Before: 24 staged ribbons with segment submission.](../rendering-gallery/effects/fx-public-ribbon-batch-before.jpg)

![After: The same frozen ribbons with one indexed surface per compatible ribbon.](../rendering-gallery/effects/fx-public-ribbon-batch-after.jpg)
<!-- /gallery:effects/particle-ribbon-batching -->

## Breaking objects (fracture)

Breakable crates, rocks, barrels and glass used to vanish and throw out a handful of ready-made chunk models that had nothing to do with their shape. With this, the object itself breaks: it is cut into pieces of its own surface, so the pieces keep its textures, and each piece falls, tumbles, bounces and comes to rest on the ground. How it breaks depends on the material: stone cracks into chunks that are smaller near the hit, wood splits into long splinters, metal tears into a few dented pieces, and glass cracks out from the hit into shards. Works for `func_breakable`, `misc_model_breakable` and `func_glass`, in SP and MP.

**Cost:** light. Breaking takes a few milliseconds of CPU once; after that the pieces cost about as much as the same number of small models.

- `r_fracture 0` — 1 on.
- `r_fractureDetail 1` — how many pieces, 0.25–4.
- `r_fractureMaxPieces 160` — the most pieces at a time; the oldest go first.
- `r_fractureLifetime 25` — seconds before pieces sink into the ground and vanish.
- `r_fractureMaterial 1` — also tell the material from the surface's texture, not only from the map; 0 uses the map's setting only.
- `r_fractureSelfCollision 1` — pieces bump into each other; 0 lets them pass through.

**Compare:** `r_fractureCompare 2` — the stock chunks. No split screen: an object breaks one way.

**How it works.** When a breakable dies, the game tells the renderer which model broke, where it was hit and from which side. The renderer cuts the model into cells (a Voronoi split, with a pattern chosen by the material), wraps each cell in the original surface and caps the cut faces with the object's main texture. The pieces are rigid bodies with mass and spin, thrown by the hit, and they roll and slide on the level with friction and come to rest. They hit the level and solid objects such as doors, not players or NPCs, and they never hurt or push anything: they are only drawn. Anything that can't be broken this way breaks the stock way.

**Debug**

- `r_fractureInfo` — pieces on screen and the cost of the last break.
- `r_fractureDebug 1` — why a break was refused, and every piece in `r_fractureInfo`.
- `r_fractureProp <model> [material]`, `r_fractureProp pane`, then `r_fractureProp break` — place a model or a glass pane in front of you and break it (cheat).
- `r_fractureTest [material]` — break a copy of the breakable in front of you (cheat).
- `r_fractureClear` — remove all pieces.

Design notes: [rend2-fracture.md](../rend2-fracture.md).

<!-- gallery:effects/breaking-objects-fracture -->
**Before / after:** ffa3, first person on the sandy floor. Each object is placed with `r_fractureProp` and broken with a blow from the camera; fixedtime 16, frames 48 ms apart, so the animations play in real time. Before: the object whole; after: its pieces at rest two seconds later.

![Stone rock, whole](../rendering-gallery/effects/breaking-objects-fracture-stone-before.jpg)

![Stone rock, broken into chunks](../rendering-gallery/effects/breaking-objects-fracture-stone-after.jpg)

![Stone: A desert rock: 29 pieces, finer near the hit](../rendering-gallery/effects/breaking-objects-fracture-stone.gif)

![Wood: An Imperial crate: 12 long splinters](../rendering-gallery/effects/breaking-objects-fracture-wood.gif)

![Metal: Imperial barrels: 3 dented pieces](../rendering-gallery/effects/breaking-objects-fracture-metal.gif)

![Glass: A 64x80 frosted-glass pane: 46 shards, cracks spread out from the hit](../rendering-gallery/effects/breaking-objects-fracture-glass.gif)
<!-- /gallery:effects/breaking-objects-fracture -->

## Effects before and after

Grounded examples on t2_rogue and t3_stamp; breaking objects on ffa3. Controlled fixtures and capture settings are noted in the sections above. The motion-blur animation compares both modes within each frame.

| | Before | After |
| --- | --- | --- |
| [Light from sparks and fire](#light-from-sparks-and-fire) | ![](../rendering-gallery/effects/light-from-sparks-and-fire-before.jpg) | ![](../rendering-gallery/effects/light-from-sparks-and-fire-after.jpg) |
| [Heat haze](#heat-haze) | ![](../rendering-gallery/effects/heat-haze-before.jpg) | ![](../rendering-gallery/effects/heat-haze-after.jpg) |
| [Extra sparks and embers](#extra-sparks-and-embers) | ![](../rendering-gallery/effects/extra-sparks-and-embers-before.jpg) | ![](../rendering-gallery/effects/extra-sparks-and-embers-after.jpg) |
| [Fuller impacts and explosions](#fuller-impacts-and-explosions) | ![](../rendering-gallery/effects/fuller-impacts-and-explosions-before.jpg) | ![](../rendering-gallery/effects/fuller-impacts-and-explosions-after.jpg) |

| Motion-blurred sparks |
| --- |
| ![](../rendering-gallery/effects/motion-blurred-sparks-comparison.gif) |

| Breaking stone | Breaking wood |
| --- | --- |
| ![](../rendering-gallery/effects/breaking-objects-fracture-stone.gif) | ![](../rendering-gallery/effects/breaking-objects-fracture-wood.gif) |

| Breaking metal | Breaking glass |
| --- | --- |
| ![](../rendering-gallery/effects/breaking-objects-fracture-metal.gif) | ![](../rendering-gallery/effects/breaking-objects-fracture-glass.gif) |
