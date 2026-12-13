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

With [media self-shadowing](fog.md#shadows-inside-thick-fog), that density can dim light traveling through it. `r_volumetricSelfShadow 1` handles sunlight, and mode `2` also handles a limited set of dynamic lights. Apply the mode with `vid_restart`. A visible shaft needs a suitable light, scattering medium along the beam and contrast from a shadow or a narrow beam. Smoke density attenuates light within the fog pass. Solid surfaces still use their geometry shadow maps.

**Measured cost.** Hidden SP on Hoth3 at 960×540 on an RTX 2060. Each load froze eight instances of one effect and collected 85 frames per run, with two runs per preset. The previous PK3 used lit sprites. The updated preset adds particle media and mode-2 self-shadowing. Combined fog GPU passes took 0.329–0.332 → 0.467–0.475 ms for rockets, 0.338–0.351 → 0.531–0.533 ms for thermal detonators, and 0.363–0.367 → 0.574–0.582 ms for steam. The eight steam emitters hit the 128-volume upload limit in both runs.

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

- `r_volumetricParticlesMax 128` — particles uploaded per frame.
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

Sparks, blaster bolts, fire and flashes in stock effects are bright on screen, but most of them light nothing around them. With this, glowing effect sprites become short-lived lights: a fire tints the wall next to it, a shower of sparks flickers on the floor. Nearby sprites share one light, only the brightest are kept, and these lights cast no shadows, so they stay cheap. Effects that already carry their own light are left alone. Needs `r_forwardPlus 1`.

**Cost:** light (a few extra lights in the Forward+ list).

- `r_fxLights 0` — 1 on.
- `r_fxLightsMax 16` — most effect lights at once.
- `r_fxLightsScale 7` — how far the light reaches for a given glow.
- `r_fxLightsMerge 64` — sprites closer than this (in units) share one light.

**Compare:** `r_fxLightsCompare` — 2 off (no split screen: a light reaches both sides).

**How it works.** Every frame the glowing (additive) effect sprites are collected, their brightness is estimated from color and size (stock fires use measured values from the effect tables), sprites close to each other are merged, and the brightest groups become point lights whose reach grows with the square root of their power.

Design notes: [rend2-fx-upgrades.md](../rend2-fx-upgrades.md#1-fx-lights-r_fxlights).

<!-- gallery:effects/light-from-sparks-and-fire -->
**Before / after:** t3_stamp, Standing on the factory floor beside the cargo container. Authored stationary sprite with the stock fire2 shader, radius 24, color 1/0.25/0.05. Effect-light scale 28 (default 7), maximum 32, exposure +1. Area lights, SSGI and volumetric fog bypassed.

![Fire sprite without an extracted light](../rendering-gallery/effects/light-from-sparks-and-fire-before.jpg)

![Fire lights nearby surfaces](../rendering-gallery/effects/light-from-sparks-and-fire-after.jpg)
<!-- /gallery:effects/light-from-sparks-and-fire -->

## Heat haze

Hot air above fire, explosions and muzzle flashes bends what is behind it, and explosions with a shock ring push a ripple through the scene. Stock effects have no such layer; this adds it to effects recognized as fire, explosions, flashes and shock waves. The haze is weaker far away and doesn't show through walls.

**Cost:** light (one half-resolution pass and one full-screen pass when such effects are on screen).

- `r_fxDistortion 0` — 1 on; needs `vid_restart`.
- `r_fxDistortionStrength 1` — amount of distortion.
- `r_fxDistortionMax 96` — most distorting sprites at once.

**Compare:** `r_fxDistortionCompare` — 1 split screen, 2 off.

**How it works.** The recognized sprites draw a field of small screen offsets (rising noise for heat, an expanding ring for shock waves) into a half-resolution buffer; one pass then shifts the image by that field.

Design notes: [rend2-fx-upgrades.md](../rend2-fx-upgrades.md#2-heat-haze--distortion-r_fxdistortion).

<!-- gallery:effects/heat-haze -->
**Before / after:** t2_rogue, Standing on the lower industrial walkway, looking toward the floor below the lit wall panels. Controlled stationary authored sprite using the stock fire2 shader. Distortion strength 4 for visibility; all additional FX layers, GPU particles and extracted lights bypassed. Camera and effect are frozen for the comparison.

![Fire sprite without heat distortion](../rendering-gallery/effects/heat-haze-before.jpg)

![Heat distortion bends the sprite and background](../rendering-gallery/effects/heat-haze-after.jpg)
<!-- /gallery:effects/heat-haze -->

## Extra sparks and embers

Blaster impacts on metal, explosions and spark showers throw extra sparks that fly, fall, bounce off floors and walls and stretch with their speed; explosions and fires release glowing embers that drift up and swirl. The original effect is still drawn as before; this adds detail on top. The particles run on the graphics card, so thousands cost little. Needs a GL 4.3 card and `r_gl43 1`; otherwise the setting does nothing.

**Cost:** light.

- `r_fxGpuParticles 0` — 1 on; needs `vid_restart`.
- `r_fxGpuParticlesDensity 1` — amount of extra particles, 0–4.

**Compare:** `r_fxGpuParticlesCompare` — 1 split screen, 2 off.

**How it works.** When an effect is played, the game tells the renderer what kind of effect it is. The renderer adds new particles to a pool of 8192 on the graphics card, which moves them with gravity, drag and swirling turbulence and bounces them off whatever is visible on screen.

Design notes: [rend2-fx-upgrades.md](../rend2-fx-upgrades.md#3-gpu-secondary-particles-r_fxgpuparticles).

<!-- gallery:effects/extra-sparks-and-embers -->
**Before / after:** t2_rogue, Standing on the lower industrial walkway, looking toward the floor below the lit wall panels. Stock thermal/explosion effect spawned at distance 130. Secondary-particle density 4; additional FX layers, distortion and extracted sprite lights bypassed. Frozen at 35 frames after the event.

![Stock thermal explosion only](../rendering-gallery/effects/extra-sparks-and-embers-before.jpg)

![Secondary GPU sparks and embers](../rendering-gallery/effects/extra-sparks-and-embers-after.jpg)
<!-- /gallery:effects/extra-sparks-and-embers -->

## Fuller impacts and explosions

Many stock impacts and explosions are missing parts a modern game would show: a blaster hit on metal has no sparks, a hit on stone raises no dust, an explosion lights nothing and leaves no mark. This recognizes stock impacts and explosions and adds only what each one lacks: sparks, dust kicked up from the surface, a short flash of light, a shock ripple and a scorch mark. Flesh, water, glass, saber and Force effects are never changed. Sparks and dust need a GL 4.3 card (`r_gl43 1`), the light needs `r_forwardPlus 1`.

**Cost:** light.

- `r_fxLayering 0` — 1 on; needs `vid_restart`. Works in single player and multiplayer.

**Compare:** `r_fxLayeringCompare` — 2 off (no split screen: lights and marks belong to the whole scene).

**How it works.** Effects are recognized by their file names (for example `blaster/wall_impact` or `explosions/explosion1`), and the effect's own parts are checked, so a layer is added only when the effect doesn't have one already. The added parts use the same systems as [extra sparks](#extra-sparks-and-embers), [heat haze](#heat-haze), [light from sparks and fire](#light-from-sparks-and-fire) and the game's decals.

Design notes: [rend2-fx-upgrades.md](../rend2-fx-upgrades.md#4-auto-layering-r_fxlayering).

<!-- gallery:effects/fuller-impacts-and-explosions -->
**Before / after:** t2_rogue, Standing on the lower industrial walkway, looking toward the floor below the lit wall panels. Two replays of stock thermal/explosion at distance 130, captured 10 frames after each trigger. Additional GPU detail and standalone distortion bypassed; the layering supplies its own missing layers. Effect randomness and timing can differ between the replays.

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
