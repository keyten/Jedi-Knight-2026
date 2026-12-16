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
