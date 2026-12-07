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
For animation, extra shader stages, models, movers and patches, see the separate
[fog-only material emitters](rend2-volumetric-material-lights.md).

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

## Capture analysis: Hoth storage room (2026-12-05)

The player-facing [fog page](rendering-features/fog.md#lamps-lighting-the-fog)
and its website card contain two native 1920 x 1080 comparisons: a labelled
showcase and the same view with stock fog and lamp brightness. No test area-light
file, replacement texture pack or image relighting was used.

### Finding the scene

The search read the original assets0–3 shader scripts and BSP surfaces, matching
`glow`, `emissive` and `surfacelight` materials to their geometry. Large emitting
area, a front hemisphere open to a reachable floor, an existing scattering
medium and a nearby camera make a useful candidate. Glow alone is insufficient:
texture masks, extraction confidence, light budgets and source distance still
limit the contribution.

| Candidate | Analytical evidence | Capture result |
| --- | --- | --- |
| **hoth3 storage room** | Two `textures/hoth/lights_tube` surfaces centred near (3572,-836,216) and (4052,-836,216), each 72 x 304 units, downward BSP normals. Original whole-map `hoth_fog`, opaque distance 4900. Free floor at z=0. | Chosen: both luminaires and the air below them are visible from the same supported player camera. |
| hoth3 clinic | Small display emitters around the existing gallery camera at (3464,700,40). Much smaller solid angles and ranges than the storage-room lamps. | Initial scale-1 trial had no changed pixels. Rejected for this feature. |
| vjun1 cargo hall | Large `textures/rocky_ruins/grate_light` surfaces at z=864 above the z=640 floor; original whole-map fog, opaque distance 5190. | Extraction splits the glow into many small sources: 3720 accepted map lights share a 64-light scene budget. The nearest extracted source to (5912,1130,700) is a 5.4 x 3.2-unit fragment with range 21, 300 units from the camera. This tested view remained below one mean display-code difference even with the showcase settings. Rejected. |
| t3_stamp | Many glow surfaces, including animated track lights. | No BSP fog: a new medium would be required, so the existing Hoth atmosphere was a better starting point. |

The Hoth texture mask yields two rectangles per hanging fixture. Near the
right-hand lamp, the exported rectangles are centred at (4050.90,-760,215.75)
and (4050.90,-912,215.75), half sizes about 65.88 x 27.59, relative linear
radiance (0.424,0.580,0.658), influence range 692 and confidence 0.97. Their
cross(right, up) points down. The selected view is (3808,-400,60), yaw 270,
pitch -10. It lies in BSP cluster 441, outside solid brushes, with a floor at
z=0; noclip was turned off and the player settled before freezing the scene.

### Orientation correction found during scouting

The first runtime export pointed the hanging lamps **up**, opposite the BSP
surface normals. Its glow accumulated above the fixture. The geometric cross
product of BSP indexes was being used without reconciling index winding with
surface normals. `R_FindAreaLightCandidates` now aligns that geometric normal
with the summed source vertex normals before grouping and fitting rectangles.
Emitter area, UV sampling, colour and intensity are unchanged.

`test_area_light_orientation_runtime.py` compares actual `r_ltcExtractLights`
exports with planar normals read independently from the stock BSP. It failed
on the original Hoth export, then passed for all **62** accepted tube-light
rectangles on Hoth and **632** grate-light rectangles on Vjun. Both published
pairs use the corrected build on both sides; the only A/B switch is the new
volumetric compare cvar. This correction also benefits ordinary LTC lighting.

### Capture controls and measured difference

| Control | Showcase pair | Stock-atmosphere pair |
| --- | --- | --- |
| Added haze | `r_vfog uniform 3000 0.8 0.85 0.9` | Off; original Hoth fog only |
| Lamp multiplier | `r_ltcIntensityScale 16` | `1` |
| Baked light in fog | `r_volumetricFogStaticScale 0.25` | `1` |
| Shared settings | Quality 2; temporal filtering off; 64 map lights; auto extraction mode 1; static lamp shadows 1; dynamic-light mode 2; exposure +1; bloom, SSGI and SSR off | Same |
| Changed pixels, maximum RGB delta > 3/255 | 2,073,597 of 2,073,600 | 80,091 of 2,073,600 |
| Mean absolute channel difference, display codes | 21.025 | 0.738 |
| A/B/A repeat difference | Exactly zero | Exactly zero |

Camera, surface lighting, density, lamp intensity, baked-light scale and exposure
are fixed within each pair. `r_volumetricAreaLightsCompare 2` is the before
image; `0` is after. These are actual game screenshots, converted from TGA to
JPEG at quality 94 with no resizing or colour edits. The showcase deliberately
makes the effect easier to read; it is not presented as a stock-map default.
A denser opaque-distance-1200 trial obscured the room and was not published.

The reproducible settings/command streams, source TGA SHA-256 hashes, camera,
scene choices and image measurements are recorded in
[`tools/rend2/feature_gallery/volumetric-area-lights.json`](../tools/rend2/feature_gallery/volumetric-area-lights.json).
The hidden capture runs completed normally, with no visible game windows and
no shader compilation, link, OpenGL or framebuffer errors. SP and MP renderers
were rebuilt with the orientation correction.

To reproduce the published view, use stock assets, the settings in the receipt,
`devmap hoth3`, `setviewpos 3808 -400 80 270 -10`, turn noclip off, and let the
player land (the final eye height is 60). Freeze the simulation before taking
A/B/A with compare values 2, 0, 2. For the supplemental stock pair disable added
haze and restore the two scales to 1. See the receipt for the exact waits and
capture controls.
