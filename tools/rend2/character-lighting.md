# Ghoul2 multi-light receivers

Use the following in a world view with the rend2 renderer. Apply latched
settings together with a renderer restart and reload the map.

```cfg
set r_forwardPlus 1
set r_dlightMode 2
set r_depthPrepass 1
set r_ltcAreaLights 1
set r_ltcAutoAreaLights 1
set r_ltcMaxLights 64
set r_ltcSaberAreaLights 1
set r_ltcSaberShadows 2
set r_sunlightMode 1
set r_cubeMapping 1
set r_diffuseIBL 1
set r_characterLightSources 31
set r_characterLighting 1
vid_restart
```

* `r_characterLighting 0` restores the original path (default).
* `1` gives each world Ghoul2 model three independent RGB L1 probes for
  emissive materials. Forward+ evaluates direct local lights and the finite
  LTC shape at the shaded pixel. This is the preferred close-up mode.
* `2` also routes diffuse from selected unshadowed rectangles and lines,
  and plain unshadowed Forward+ points, to the body probes. Specular stays
  per light. Projection is an approximation for nearby lights and can soften
  details. Shadowed rectangles, blades with saber shadows enabled, spots,
  traced point-light mode and the analytic sun keep per-pixel visibility.

`r_characterLightSources` is a latched sum of source bits.

| Bit | Contribution |
| --- | --- |
| 1 | Emissive materials from the existing live emitter collector |
| 2 | LTC lamps, API areas and saber lines |
| 4 | Point and spot lights, including FX submitted as lights |
| 8 | Directional sun when enabled by the map and renderer |
| 16 | Reflected SH, fallback ambient and environment maps |

With the master enabled the original BSP grid never seeds these receivers.
The separate reflected field is used when available with
`r_lightReconUse 1` and `r_lightReconEntities 1`. Without it,
`r_characterAmbient` supplies a live neutral fallback (default 0.14,
zero for no fill). Diffuse IBL can redistribute it by direction.
No bounced-light bake is generated. A glowing sprite alone need not
submit a light. Unlit effects and shaders outside lightingDiffuse keep
their original behaviour.

The material and LTC representations of an automatic lamp can overlap.
For matching names and nearby bounds the LTC owns the light. Existing
emitter selection, ray budgets and visibility switches still apply.
`r_emitterLightProbes` can remain off for other models. Grid debug views,
fullbright, goggles and menu scenes retain their existing behaviour.

## Verification

Run `r_emitterProbeTest` in a loaded development map. Use
`r_emitterProbeInfo` for receiver counts and projected point samples.
For an isolated test use `devmap t1_danger`, then
`r_forwardPlusSpawnTestLights 14 175`. Compare masks 0, 4 and 31 after
a restart in identical views. Restore with `r_forwardPlusSpawnTestLights 0`.
Check `r_ltcShadowStats` for selected map lights. A zero
`r_ltcMaxLights` disables map LTC selection. With saber shadows enabled,
toggle `r_ltcSaberLuminance` in physical mode for a separate blade check.

## Emitter performance checks

Two live controls work without restarting the renderer.

* `r_characterEmitterCache 0` disables reuse of the extra stage and posed UV
  results. Existing BSP and MD3 caches remain active.
* `r_characterEmitterCache 1` is the default. Reuse requires an exact match of
  evaluated stage inputs, transforms, triangle data and connected components.
  A moving skeletal surface can still reuse its sampled mask when the ordered
  triangle UVs and source image match. Projection, deformation and animated
  coordinates bypass this UV shortcut. Full integration is always available
  when the bounded caches fill up.
* `r_characterEmitterCache 2` checks stage hits against fresh integrations
  and replays posed meshes without either optimization. Look for
  `Character emitter cache mismatch` in the log. This mode adds work.
* `r_characterLightProfile 1` logs CPU microseconds per scene. `bsp` and
  `models` are inside `gather`, while `sh` is inside `constants`.
  `bones` covers early preparation. The count `posed` covers triangles
  processed with sparse UV masks. `reused` covers triangles replayed
  from the stage cache. The two counts exclude the older static BSP cache.
* `r_characterLightProfile 2` reports scene point-light counts and summed
  color, area counts and whether the map supplied a sun. These are scene
  inputs, not a measure of visibility at a receiver.

For frame intervals, turn profiling off and use `r_sunShadowBenchmark 220`
after warmup. Repeat in the same view with the cache off, on, then off.
Run GPU timers (`r_speeds 100`) separately as their readbacks can stall.
A fixed camera still has animated textures, particles and temporal filters.
Use the integration checks to distinguish these changes from light errors.

For gameplay checks on `t1_danger`, compare source masks 31 and 27 during
the same FX sequence. Mask 27 leaves the sprites and lighting on the world
intact. On `hoth2`, compare 31 and 23 to isolate sunlight on Ghoul2.

### Close point lights

`r_characterPointLimit 0.5` is live in character modes 1 and 2. Zero
restores the previous response. Each point light keeps its original hue
and full strength up to one quarter of the limit in linear incident RGB.
Above that level the peak channel approaches the limit smoothly. Scaling
precedes the material response or point SH projection, so this is not a
clamp on output pixels. Multiple lights and specular highlights can still
add up. This also affects other bright point lights on characters.
Spots, LTC, sun, world surfaces and the damage overlay are unchanged.

To compare, pause on a nearby shot or explosion, freeze FX, then toggle
between 0 and 0.5. Use `r_characterLightProfile 2` to verify matching
source counts and RGB. Camera shake may still move the image.
