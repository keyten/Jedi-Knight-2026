# Rend2 FX upgrades

Five opt-in upgrades of the legacy efx system (CPU sprite primitives with linear
start → end parameters). Every feature is **off by default**; with all four off
nothing is classified, no program is compiled and no resource is created, so the
image is the same as before. Soft particles and transparency sorting are separate
work (`docs/rend2-particles.md`).

| Cvar | Default | Meaning |
| --- | --- | --- |
| `r_fxLights` | 0 | Emissive FX sprites light the scene as Forward+ point lights (needs `r_forwardPlus 1`) |
| `r_fxLightsMax` | 16 | Most FX lights per frame (brightest merged clusters) |
| `r_fxLightsScale` | 7 | Light radius per √(sprite power) |
| `r_fxLightsMerge` | 64 | Sprites closer than this (units) share one light |
| `r_fxDistortion` | 0 | Heat haze / shock distortion of fire, explosions, muzzle flashes; latched |
| `r_fxDistortionStrength` | 1 | Refraction amount |
| `r_fxDistortionMax` | 96 | Most distorting sprites per frame |
| `r_fxGpuParticles` | 0 | GPU secondary sparks / embers (GL 4.3 compute, `r_gl43 1`); latched |
| `r_fxGpuParticlesDensity` | 1 | Secondary particle count multiplier |
| `r_fxLayering` | 0 | Missing layers of stock impacts / explosions; latched |
| `r_fxMotionBlur` | 0 | Fast FX particles stretched along their screen motion (CPU sprites + GPU sparks) |
| `r_fxMotionBlurShutter` | 0.5 | Streak = last frame's screen motion × shutter |
| `r_fxMotionBlurMax` | 64 | Longest streak, pixels |

Each has `r_<feature>Compare` (0 normal, 1 split screen, 2 off without
`vid_restart`): `r_fxDistortionCompare` and `r_fxGpuParticlesCompare` split the
screen; `r_fxLightsCompare` and `r_fxLayeringCompare` have no split (a light or a
decal belongs to the whole scene) and only switch off.

Code: `shared/rd-rend2/tr_fxupgrades.cpp`, `glsl/fx_distortion.glsl`,
`glsl/fx_particles.glsl`, `glsl/fx_particles_sim.glsl`,
`shared/fx/FxLayering.h` (event classification, shared by SP and MP).

## 1. FX lights (`r_fxLights`)

In `RE_RenderScene`, before the scene takes its lights, the world scene's FX
primitives (`RT_SPRITE`, `RT_ORIENTED_QUAD`, `RT_LINE`, `RT_ELECTRICITY`,
`RT_CYLINDER`, excluding first-person / depth-hack ones) are scanned:

- **Classification** per material (cached): additive blend (`ONE ONE` or
  `SRC_ALPHA ONE`) and not smoke / dust / steam / water / glass / blood. The
  radiance of stock fire materials comes from the fx_physicalization emission
  table (`FxPhysicalizationEmissionStock.h`); other hot materials (fire, flash,
  muzzle, spark, blaster, bolt, glow, flare) use 0.18, the rest 0.08.
- **Power** of a sprite = radiance × linear luminance of its RGB (additive
  sprites carry their fade in RGB) × size². White-tinted fire sprites get a
  flame chromaticity.
- **Merge**: brightest first, a sprite within `r_fxLightsMerge` of a cluster
  joins it (power-weighted position, summed colour).
- **Budget**: the `r_fxLightsMax` most powerful clusters. Clusters next to an
  authored scene light (efx `Light` primitive, saber, etc.) are skipped, so effects
  that already light the world are not doubled.
- **Intensity**: inverse-square falloff means the radius where the irradiance
  drops to the dlight threshold grows with √power:
  `radius = clamp(r_fxLightsScale·√power, 24, 512)`. The light goes through
  `R_AddSceneDynamicLight`, so `r_pbrPhysical` converts it to candela like any
  other dynamic light. Radii are smoothed with the previous frame's clusters
  against sprite birth/death flicker.
- **No shadows**: `dlight_t::noShadow` (new), honoured by `R_DlightCastsShadow`
  (Forward+ shadow budget, legacy and ray traced paths).

Only active with Forward+ (`R_ForwardPlusActive`), where many cheap lights are
affordable.

| Before | After |
| --- | --- |
| ![](rend2-fx-upgrades/lights-before.jpg) | ![](rend2-fx-upgrades/lights-after.jpg) |

vjun2, stock `effects/env/fire`, `r_fxLightsCompare 2` / 0 in the same frozen frame (`timescale 0.02`): the walls take the fire's light.


## 2. Heat haze / distortion (`r_fxDistortion`)

Front end: FX primitives whose material name marks them as fire / flame / burn
/ heat (strength 0.6), explosion / blast (1.0), muzzle / flash (0.45) or shock /
ring / wave (a ring) become distortion sources (centre, radius = 1.6 × size,
strength × visibility). The `r_fxDistortionMax` best by strength × radius /
distance are kept. `r_fxLayering` adds timed sources (explosion shock rings,
muzzle heat puffs).

Back end (`RB_FxUpgradesView`, end of the main pass of the main view, after
every transparent surface):

1. the scene depth is copied (resolves MSAA) for soft occlusion;
2. **offset buffer**: half resolution RGBA16F, instanced camera-facing quads
   added together. Heat = two octaves of value noise scrolling upward × a radial
   mask; shock = a Gaussian ring travelling out with the age. The amplitude
   scales with the projected size of the source and fades when the source is
   behind the depth (sources behind walls refract nothing);
3. **composite**: one full-screen pass reads a resolved copy of the scene at
   `uv + offset`; pixels without offset are discarded (MSAA edges and the glow
   attachment elsewhere stay untouched).

The existing `RF_DISTORTION` / `useDistortion` refraction fill path is left as
it is: it refracts per surface (glass, force effects); this pass is a
screen-space field for FX without geometry.

| Before | After |
| --- | --- |
| ![](rend2-fx-upgrades/distortion-before.jpg) | ![](rend2-fx-upgrades/distortion-after.jpg) |

Stock `effects/env/small_fire` over a floor seam, `r_fxDistortionCompare 2` / on with `r_fxDistortionStrength 2.5` (the default 1 is subtler): the seam wobbles through the heat. The flames differ because the effect kept animating.


## 3. GPU secondary particles (`r_fxGpuParticles`)

A pool of 8192 particles in an SSBO, simulated by one compute dispatch per frame
(`fx_particles_sim`, GL 4.3: `r_gl43 1`, compute + SSBO + image load/store).
Without those the programs are not built, the pool is never created, a line is
printed, and the feature does nothing.

- **Spawning**: the FX scheduler posts one event per played effect
  (`GetRefFxEventAPI`, below). Impacts on metal (12 sparks), energy impacts (6),
  explosions (40 sparks + 12 embers), spark showers (16) and fires (1 ember per
  play, fires replay continuously) add secondary particles × density. The CPU
  owns the ring head: this frame's particles are uploaded and the kernel writes
  them into slots `[head, head + count)`, no atomics.
- **Motion**: gravity (sparks 1 g = 800 u/s², embers slightly buoyant, dust
  floating), exponential drag, divergence-free curl noise (curl of a two-octave
  sine potential).
- **Collision**: the particle is projected into the depth copy; when it is just
  behind the visible surface, the surface position and normal are reconstructed
  from three depth taps (inverse view-projection), the velocity is reflected
  with the particle's bounce (tangent friction 0.7) and the particle is placed
  on the surface. Embers lose life on contact, dust settles.
- **Draw**: one instanced quad per slot from the state image. Sparks / embers
  are velocity-stretched capsules with HDR emission (energy conserved over the
  streak length), added; dust is a round premultiplied puff lit once at its
  spawn from the light grid. Soft depth fade against the same depth copy (as
  the soft particles do). Dispatch and draw are skipped once every spawned
  particle has died.

| Before | After |
| --- | --- |
| ![](rend2-fx-upgrades/gpu-particles-before.jpg) | ![](rend2-fx-upgrades/gpu-particles-after.jpg) |

Stock `effects/explosions/explosion1`, `r_fxGpuParticlesCompare 2` / 0, a few frames after the blast: embers rising around the fireball.


## 4. Auto layering (`r_fxLayering`)

`shared/fx/FxLayering.h` classifies an effect by its path (impact metal / stone
/ energy, explosion, muzzle, fire, sparks; screen, water, rain, saber, force and
blood, flesh and glass effects are never touched) and records what its template already contains:
a `Light`, a `Decal`, spark streaks (`Line` / `Tail` / `Electricity` or a
`spark` group), dust / smoke / debris groups, a `Cylinder` or shock group. Only
missing layers are added:

| Class | Added when missing |
| --- | --- |
| impact metal | sparks, light, scorch |
| impact stone | dust, light, scorch |
| impact energy | sparks, dust, light, scorch |
| explosion | sparks, dust, light (380 u, 450 ms), shock ring (260 u, 550 ms), scorch (40 u) |
| muzzle | light (160 u, 70 ms), heat puff |

Sparks and dust use the GPU pool (GL 4.3), lights the Forward+ list
(unshadowed, quadratic fade), the ring the distortion pass, scorch marks the
renderer's decal system (`gfx/damage/burnmark4`, else `burnmark1`).

| Before | After |
| --- | --- |
| ![](rend2-fx-upgrades/layering-before.jpg) | ![](rend2-fx-upgrades/layering-after.jpg) |

Stock `effects/blaster/wall_impact`, separate runs with `r_fxLayering 0` / 1: the impact gets a spray of sparks and a light.


## 5. Particle motion blur (`r_fxMotionBlur`)

Fast FX particles are stretched along their screen motion of the last frame,
which includes the camera's motion, so a spark, an ember or a debris sprite
reads as a streak instead of a dot strobing across the screen. Not latched;
default 0 changes nothing (the cgame does not touch the refEntity, the
renderer path is skipped on the first flag test).

| Cvar | Default | Meaning |
| --- | --- | --- |
| `r_fxMotionBlur` | 0 | 1 on |
| `r_fxMotionBlurShutter` | 0.5 | Fraction of the frame the shutter is open: streak = screen motion Г— shutter |
| `r_fxMotionBlurMax` | 64 | Longest streak, pixels |
| `r_fxMotionBlurCompare` | 0 | 1 split screen (left unstretched), 2 off |

**CPU efx sprites** (`CParticle`, SP `code/cgame` and MP `codemp/client`
`FxPrimitives.cpp`): with the cvar on, `CParticle::SetMotionBlurOrigin` puts
the position the sprite was drawn at last frame into `refEntity_t::oldorigin`
(unused by `RT_SPRITE`) and sets the new `RF_FX_PREVPOS` renderfx bit
(`0x40000000`, SP and MP `tr_types.h`). On the first drawn frame the previous
position is extrapolated back along the particle velocity; this also covers
particles attached to a moving bolt (`FX_RELATIVE`). Depth-hack (first person)
particles are never flagged. Lines, tails, electricity and cylinders are already
geometric streaks and are left alone.

`RB_SurfaceSprite` asks `RB_FxMotionBlurSprite` (`tr_fxupgrades.cpp`):

1. main view only (no mirrors, portals, sky portal, shadow or 2D views);
2. current position Г— current view projection, `oldorigin` Г— last frame's
   view projection (own one-frame history, so it works without `r_motionBlur`;
   reset on a skipped frame or a camera jump above 256 units);
3. NDC delta Г— shutter, clamped to `r_fxMotionBlurMax` pixels; below one pixel
   or below 0.2 Г— the sprite radius the sprite stays round (no pop on slow
   particles, rotation kept);
4. the delta goes back to a world vector at the sprite's depth (rows 0/1 of the
   view projection scaled to unit response), with its view-axis part removed;
5. the quad runs from the previous apparent position to the current one:
   half length `radius + streak / 2`, width `radius`, texture `s` along the
   streak;
6. **energy**: the quad covers `halfLength / radius` times the area, so the
   colour is scaled by `radius / halfLength`: alpha for `SRC_ALPHA` /
   `ONE_MINUS_SRC_ALPHA` stages, RGB for additive (`ONE ONE`) stages.

Soft particles still apply: the soft-particle fade is per pixel against the
scene depth and the radius it uses is still in `texCoords[1]`.

**GPU sparks** (`r_fxGpuParticles` pool, `fx_particles.glsl`): the draw
already stretched emissive sparks by their own velocity (12 ms of travel).
With motion blur on, `u_FxMatrix[1]` (otherwise unused by the draw) carries
last frame's world-to-clip, `u_FxParams[1].zw` the shutter and the clamp,
`u_FxParams[3].yzw` aspect, split and frame time. The vertex shader projects the
particle now and `pos - vel Г— dt` last frame, turns the clamped delta into a
world streak the same way as the CPU path and uses it when it is longer than
the velocity streak. The existing energy rule (`size / halfLength`) and the
soft depth fade are unchanged. Dust puffs are never stretched. With the
uniform at 0 the original path runs unchanged.

**Velocity buffer**: not written. FX are blended and are not in the depth
prepass that writes `tr.velocityImage` (`docs/rend2-motion-blur.md`); writing
them would blur the opaque surface behind a translucent sprite. The stretch is
geometric only, and it composes with `r_motionBlur` (which blurs the scene
behind).

| Split screen (left original, right `r_fxMotionBlur 1`) | Moving camera |
| --- | --- |
| ![](images/fx-upgrades/motion-blur-split.jpg) | ![](images/fx-upgrades/motion-blur-split.gif) |

vjun2, stock `effects/env/fire` and `effects/explosions/explosion1` (with
`r_fxGpuParticles 1`), the camera panning about 3 degrees per frame with
`r_fxMotionBlurCompare 1`: sparks and embers on the right are streaks, on the
left dots.

## Before / after gallery

Hidden SP runs on vjun2 (NVIDIA RTX 2060, 960x540, `r_hdr 1`, other
features at their defaults), stock effects played with `fxplay` from a fixed
`fxcam` camera. Stills compare the same frozen frame (`timescale 0.02`) with
the feature's compare cvar at 2 and 0, except layering (latched: two runs of
the same script). GIFs are split screens: left of the line the original,
right the feature. All files: `docs/images/fx-upgrades/`.

| Feature | Before | After |
| --- | --- | --- |
| `r_fxLights` | ![](images/fx-upgrades/lights-before.jpg) | ![](images/fx-upgrades/lights-after.jpg) |
| `r_fxDistortion` (strength 2.5) | ![](images/fx-upgrades/distortion-before.jpg) | ![](images/fx-upgrades/distortion-after.jpg) |
| `r_fxGpuParticles` | ![](images/fx-upgrades/gpu-particles-before.jpg) | ![](images/fx-upgrades/gpu-particles-after.jpg) |
| `r_fxLayering` | ![](images/fx-upgrades/layering-before.jpg) | ![](images/fx-upgrades/layering-after.jpg) |

| `r_fxDistortion` (explosion shock + heat, split) | `r_fxGpuParticles` (split) | `r_fxMotionBlur` (split) |
| --- | --- | --- |
| ![](images/fx-upgrades/distortion-split.gif) | ![](images/fx-upgrades/gpu-particles-split.gif) | ![](images/fx-upgrades/motion-blur-split.gif) |


### Event API

`refFxEvent_t` / `GetRefFxEventAPI` (`tr_types.h`, `tr_public.h`, SP and MP):
`AddFxEvent(event)` and `FxEventsWanted()`. MP: the client FX scheduler
(`codemp/client/FxScheduler.cpp`) calls it directly. SP: the cgame
(`code/cgame/FxScheduler.cpp`) uses the new syscall `CG_R_ADDFXEVENT`, appended
to `cgameImport_t`, and only when the engine set `cl_rendererFxEvents 1` and
`r_fxGpuParticles` or `r_fxLayering` is on (older engines and other renderers
are unaffected).

## Validation

- SP + MP engines, SP game and both rend2 DLLs build with the w64devkit
  toolchain.
- `python tools/rend2/test_fx_upgrades_gl.py` (hidden SDL context): compiles and
  links every program on Intel UHD and on the NVIDIA RTX 2060
  (`SHIM_MCCOMPAT=0x800000001`), and runs the simulation kernel: ring spawn
  writes only its slots, a spark falling onto a depth-buffer plane is reflected
  and stays in front of it, gravity, life countdown.
- Defaults: every path is gated by the cvars; the only always-present change is
  the zero-initialised `dlight_t::noShadow` and two uniform table entries.
- Hidden SP runs on vjun2 (NVIDIA, 1280x720, all four on): every program compiled,
  no GL errors, the screenshots above. A first run found a false "could not create
  the particle pool" warning (a stale `glGetError`); fixed. Flesh and glass impacts
  are excluded from layering (they would have got sparks and scorch marks).
- Not done: MP run, Intel in-game run, tuning of the default amounts by play.
- `r_fxMotionBlur` (2026-12-03): SP + MP engines, SP game and both rend2 DLLs
  build (w64devkit, C++14); `test_fx_upgrades_gl.py` compiles and links the
  changed `fx_particles` on Intel UHD and on the RTX 2060; hidden vjun2 runs on
  NVIDIA with all five features on: no GLSL or GL errors, the gallery above.
  Not done: MP run, Intel in-game run, frame timing; the stretch was judged
  only from the captures.
