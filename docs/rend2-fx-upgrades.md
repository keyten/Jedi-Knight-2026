# Rend2 EFX layers

Jedi Academy SP and MP support six explicit EFX primitives: `FillLight`,
`Haze`, `Shockwave`, `GpuSparks`, `GpuEmbers` and `GpuDust`. The renderer
receives these layers from the FX scheduler. Existing EFX `Light`, `Decal` and
other primitives remain available for stock and custom effects.

## 1. FX lights (`r_fxLights`)

`Light` is the standard EFX dynamic point light. It supports EFX `size` and
`rgb` curves, plus the optional `spot` cone. Both it and the former inferred
lights reach `R_AddSceneDynamicLight` and share the same physical-light
conversion, lighting and shadow paths.

`FillLight` uses the regular EFX point-light curves. It has a separate per-scene
budget and merges coincident submissions with matching colors, which keeps
overlapping repeats of a map fire from doubling its light. The light can
follow a Ghoul2 bolt. The optional field `shadows 1` admits it to the regular
dynamic-shadow budget. Omitting `shadows` leaves it unshadowed. The fire
overrides in the pack explicitly set `shadows 1`. Set `r_dlightMode 2` or
`r_dlightMode 3` and run `vid_restart` to draw dynamic shadows. Forward+
draws shadows for lights selected by its existing shadow budget. Use
`r_forwardPlus 1` when testing a scene with several light sources.

```text
FillLight
{
    shadows 1
    life 290
    origin 0 0 10
    spawnFlags cheapOrgCalc
    size
    {
        start 104
    }
    rgb
    {
        start 1 0.59 0.34
    }
}
```

| Cvar | Default | Purpose |
| --- | ---: | --- |
| `r_fxLights` | 1 | Draw authored `FillLight` layers |
| `r_fxLightsMax` | 16 | Number of `FillLight` sources submitted per scene |
| `r_fxLightsCompare` | 0 | Set to 2 to suppress authored fill lights for comparison |

## 2. Heat haze / distortion (`r_fxDistortion`)

`Haze` is a stationary volume of animated heat shimmer. `Shockwave` makes a
ring that expands towards its configured radius. Both use `radius` in world
units, `intensity` for relative distortion strength and `life` in milliseconds.
`origin`, `delay` and standard spawn placement are processed by the FX
scheduler. Bolted events start at the world-space bolt at spawn time. A
repeated heat field with identical placement and parameters extends its
lifetime and maintains its noise phase.

The main-view pass renders the selected fields into a half-resolution offset
buffer with scene-depth fading and refracts a resolved copy of the scene.
Authored material refraction (`RF_DISTORTION` or `useDistortion`) retains its
own path.

```text
Haze
{
    radius 32
    intensity 0.42
    life 290
    origin 0 0 18
    spawnFlags cheapOrgCalc
}
Shockwave
{
    radius 144
    intensity 0.53
    life 270
}
```

| Cvar | Default | Purpose |
| --- | ---: | --- |
| `r_fxDistortion` | 1 | Draw authored haze and shockwaves. Latched |
| `r_fxDistortionStrength` | 1 | Strength multiplier |
| `r_fxDistortionMax` | 96 | Distortion fields rendered per scene |
| `r_fxDistortionCompare` | 0 | 1 for split, 2 for off |

## 3. GPU secondary particles (`r_fxGpuParticles`)

`GpuSparks`, `GpuEmbers` and `GpuDust` spawn one burst at the scheduled
origin. `density` is the number of particles in that burst. `count` is the
usual EFX scheduler field for the number of repetitions of the entire
primitive. `GpuSparks` also takes `intensity`, which controls spark heat.

```text
GpuEmbers
{
    density 8
}
GpuSparks
{
    density 5
    intensity 0.65
}
GpuDust
{
    density 8
    delay 35
}
```

The existing compute pool integrates gravity, drag, curl noise and
screen-depth collisions. It draws emissive sparks and embers, and softly
blended dust. This requires `r_gl43 1` and a GL 4.3 driver with the required
compute features. The original EFX sprites and other stock primitives
provide the visual on less capable renderers.

| Cvar | Default | Purpose |
| --- | ---: | --- |
| `r_fxGpuParticles` | 1 | Enable authored GPU bursts. Latched |
| `r_fxGpuParticlesDensity` | 1 | Count multiplier |
| `r_fxGpuParticlesCompare` | 0 | 1 for split, 2 for off |

## 4. Auto layering (`r_fxLayering`)

The automatic feature and its cvars were retired. Layer selection now lives in
the EFX file. Use ordinary `Light` and `Decal` in places that call for the
standard flash and scorch mark. Keep existing stock lights and decals when
adding a secondary layer.

Build the selected overrides from the Jedi Academy installation and its `base`
PK3s.

```powershell
python tools/fx/build_authored_fx_pk3.py --base 'C:\path\to\GameData\base'
```

The default output is `build/authored-fx/zzzz_rend2_authored_fx.pk3`. Copy it
to the `base` or active mod directory of a matching Jedi Academy build with
the rebuilt engine, Rend2 and the SP game DLL for single-player. The generator
preserves the effective base PK3 version of each EFX byte for byte as a prefix,
including light and other layers from installed packs. It skips the added light
when that EFX already contains `Light` or `FillLight`. Rebuild after changing
asset packs. Later archives or active mod files can replace the same paths.

With the `kor1` Cycles lightmaps installed, the generated `maps/kor1.ent` routes
the matched baked torch placements to `env/small_fire_kor1`. They retain the
original particles and haze. The baked `kor1` profile supplies their lighting
with `r_hdr 1` and `r_floatLightmap 1`. Other maps still use the regular dynamic
`env/small_fire`.

Examples include small fires and their LODs, flame jets, map arcs, selected NPC
and turret bolts, the rocket explosion and the separate thermal shockwave event.
`rocket/shot` and `tripmine/laser` create their normal effects. The separate
thermal ring is the only new distortion layer for the thermal detonation.
Use `r_fxLayers` to report runtime counts and `r_forwardPlusStats` to inspect
actual shadow slots.

The optional renderer export is `GetRefFxLayerAPI`. MP submits from the
client FX scheduler. SP uses `CG_R_ADDFXLAYER`, guarded by the
`cl_rendererFxLayers` engine capability. Other renderer modules continue to
display supported standard EFX primitives.

Historical captures of the preceding renderer experiments are stored in
[the FX gallery](rend2-fx-upgrades/).

## 5. Particle motion blur (`r_fxMotionBlur`)

Fast FX particles are stretched along their screen motion of the last frame,
which includes the camera's motion, so a spark, an ember or a debris sprite
reads as a streak instead of a dot strobing across the screen. Not latched;
default 0 changes nothing (the cgame does not touch the refEntity, the
renderer path is skipped on the first flag test).

| Cvar | Default | Meaning |
| --- | --- | --- |
| `r_fxMotionBlur` | 0 | 1 on |
| `r_fxMotionBlurShutter` | 0.5 | Fraction of the frame the shutter is open: streak = screen motion × shutter |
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
2. current position × current view projection, `oldorigin` × last frame's
   view projection (own one-frame history, so it works without `r_motionBlur`;
   reset on a skipped frame or a camera jump above 256 units);
3. NDC delta × shutter, clamped to `r_fxMotionBlurMax` pixels; below one pixel
   or below 0.2 × the sprite radius the sprite stays round (no pop on slow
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
particle now and `pos - vel × dt` last frame, turns the clamped delta into a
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

Historical vjun2 capture with the fire and explosion effect, the camera
panning about 3 degrees per frame with
`r_fxMotionBlurCompare 1`: sparks and embers on the right are streaks, on the
left dots.
