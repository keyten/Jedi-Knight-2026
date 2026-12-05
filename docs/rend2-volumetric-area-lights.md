# Surface area lights in volumetric fog

`r_volumetricAreaLights 1` enables scattering from scene rectangle lights in
froxel fog (`r_volumetricFog 2`). Default: `0`. This is an archived live boolean:
light buffers are rebuilt every frame, so changing it needs no `vid_restart`.
SP and MP use the same implementation, in both raster and compute injection.

## Sources and setup

Enable the existing source pipeline first:

```cfg
seta r_forwardPlus 1
seta r_ltcAreaLights 1
vid_restart
seta r_volumetricAreaLights 1
```

`r_ltcAreaLights` is latched. Rectangles come from `maps/<map>.arealights.json`,
scene API calls, or the existing automatic extraction of `glow`, `emissive`, and
`q3map_surfacelight`/`surfacelight` surfaces. With no area-light file,
`r_ltcAutoAreaLights 1` selects confident emitters; `2` admits looser fits.
Use `r_ltcReloadLights` after changing extraction settings. Existing selection,
intensity, range, and `r_ltcMaxLights` budgets apply. This switch does not create
lights from arbitrary bright pixels or animate extracted texture emission.

There must be a scattering medium: BSP fog, height fog, local volumes, particles,
or liquid media. `r_volumetricFogDlightScale` scales these lights together with
other local lights. `r_volumetricEmission` remains the separate glowing-gas term.
Saber lines retain their existing fog behaviour independently of this switch.

## Compare

`r_volumetricAreaLightsCompare`: `0` normal, `1` split at `r_compareSplit`
(left without rectangle scattering), `2` rectangle scattering disabled.
The comparison changes fog and the shared particle-light field, while retaining
surface lighting. The feature also respects `r_ltcAreaLightsCompare`.

## Lighting model and limits

Incident radiance uses the rectangle's exact solid angle divided by 4 pi,
multiplied by emitted radiance and the smooth finite influence-range fade.
Four Gauss samples resolve the medium's phase lobes and light visibility;
their weights are normalised to the solid angle to keep near-field energy
bounded. One-sided and two-sided emitters are supported. Surface-only
`static_specular` flags do not suppress scattering in a volume.

Available cached rectangle shadow cubes and character overlays are sampled at
the same four emitter positions as surface lighting. They obey the existing
volumetric dynamic-shadow switch (`r_volumetricFogDlightShadows` and
`r_dlightMode >= 2`). Sources without cached shadows remain unshadowed, as in
the area-light surface path. Media self-shadow, multiple scattering, and liquid
absorption use the same paths as other local lights. The four-sample phase and
visibility integration is an approximation for large, nearby emitters.

Contributions go into the current-frame dynamic volume, avoiding light trails
and allowing immediate enable/compare changes. The five-texel light-buffer ABI
and conservative emitter influence spheres are shared by CPU/GPU light binning.

## Validation

- `python tools/rend2/test_volumetric_area_lights.py`: real GPU injection against
  analytic on-axis solid angle; near/far, cutoff, backface, coplanar and compare.
- `python tools/rend2/test_volumetric_compute.py`: scalar/RGB, raster/compute,
  media pass and specialised normal-view shader permutations and regressions.
- Build both `rd-rend2_x86_64` and `rdsp-rend2_x86_64`.
