# Material and moving sources in volumetric fog

The seven source switches in [the player reference](rendering-features/fog.md#material-and-moving-lights-in-fog)
are archived live booleans, default `0`, shared by SP and MP. Source geometry and
light lists are rebuilt each frame, so no resource allocation or latched cvar is
needed. Each has a temporary `<name>Compare` cvar: 0 normal, 2 off. Mode 1 is not
supported because extraction and source budgets apply to the entire view.

## Sources and setup

```cfg
seta r_volumetricFog 2
vid_restart
seta r_volumetricShaderAnimation 1
seta r_volumetricShaderStages 1
seta r_volumetricCompilerLights 1
seta r_volumetricModelLights 1
seta r_volumetricBrushLights 1
seta r_volumetricPatchLights 1
seta r_volumetricAdditiveLights 1
```

A scattering medium is required. No LTC or Forward+ surface-light switch is
required for these additional sources. `r_volumetricFogDlightScale` scales their
fog contribution. `r_ltcIntensityScale` applies to the existing static lamp path,
not these independently extracted material sources.

| Switch | Source coverage |
| --- | --- |
| `r_volumetricShaderAnimation` | `rgbGen wave`, `animMap`/one-shot frames, `tcMod` scroll/scale/transform/rotate/stretch/turbulent/entityTranslate, entity and vertex tint, wave/move/bulge geometry deforms. |
| `r_volumetricShaderStages` | Each active glow/emissive stage, rather than the first eligible stage. |
| `r_volumetricCompilerLights` | Numeric `surfacelight`/`q3map_surfacelight`, plus `lightColor`/`q3map_lightRGB`, with or without a marked emitting stage. Both parenthesized and bare RGB are parsed. |
| `r_volumetricModelLights` | MD3 frame interpolation; Ghoul2 enabled surfaces, skins, custom/remapped shaders, current bone matrices, linear/DQ/CoR skinning. First-person/depth-hack entities are excluded. |
| `r_volumetricBrushLights` | Brush-model surfaces transformed by the current scene entity, including its rotation and draw scale. |
| `r_volumetricPatchLights` | Tessellated `SF_GRID` geometry, grouped into oriented local rectangles. |
| `r_volumetricAdditiveLights` | Unmarked ONE/ONE and SRC_ALPHA/ONE stages. Reflection tcGen and lightmap stages are excluded. |

Geometry switches admit their own simple static glow stages. Combining them
with animation, all-stage or compiler switches extends the admitted material
behaviour. They do not invent emission on an ordinary diffuse material.

## Lighting model and limits

The CPU samples 64 area-weighted points per triangle using the selected texture
frame, local texture coordinates, stage tint and world-space deformed geometry.
Decoded texture masks share the existing LTC image cache (a mip no larger than
128 by 128 where available). Video textures are skipped. Normal-only and
camera-facing/text deforms retain their original emitting geometry.

Points are grouped by quantized normal and plane, then fitted with the shared
emission rectangle fitter. The integrated sampled power is divided by fitted
rectangle area. A two-sided material produces a two-sided light. Explicit
emissive amplitudes use the existing canonical scene-radiance conversion;
legacy glow/additive stages use the current legacy reference scale in physical
mode. Compiler magnitude is multiplied by `r_volumetricCompilerScale` (default
0.001); these legacy compiler units are artistic hints, not photometric units.

The rectangles enter a private fog light list, using the existing solid-angle,
phase, media self-shadow and liquid-absorption paths in raster and compute
injection. They do not consume scene dlight slots or change Forward+ surface
lighting. Five-texel records use marker -3000 for these fog-only rectangles;
existing LTC rectangles retain -2000 and their own split comparison. This keeps
LTC and `r_volumetricAreaLightsCompare` independent from the new source switches.

Only automatic static lamps whose material has an admitted replacement are
suppressed in fog; authored/API lights remain independent. Source families can
share a material, and the replacement is a material-level approximation.
New rectangles have no cached geometry shadows and may shine through walls.
They are evaluated in the current-frame dynamic field, without temporal light
history. Existing baked lighting can already include compiler/emissive energy;
`r_volumetricFogStaticScale` can rebalance that baseline deliberately.

Budgets: `r_volumetricEmitterMaxLights` defaults to 64 (1–256), with a 2048-unit
selection/influence limit (`r_volumetricEmitterDistance`, 64–8192). At most 32768
triangle-stage samples are visited per view, 8192 triangles per surface/model
mesh and 4096 emitting fit points per planar group. Budget exhaustion can omit
sources. Importance selects the brightest nearby additional rectangles; the
existing froxel light-list limits still apply. The CPU cost is not measured.

SSGI/IBL, sky illumination and relighting from emissive fog/particles are not
implemented here. The existing `r_volumetricEmission` self-glow term is unchanged.

## Analytical stock-map examples

These are source matches from stock assets0–3 shader/BSP/model data, without
running the maps. They identify candidate objects, not verified screenshots or
claims that the contribution is visible from a particular camera.

| Family | Example objects |
| --- | --- |
| Animated emission | t3_stamp track lights; t1_rail `neon_ad_1` animated signs; kor1 lava materials. |
| Moving coordinates / tint | t3_stamp wall-liner strips; t2_rancor `rocky_ruins/screen2`; t2_rogue `rooftop/screen1`. |
| Multiple emitting stages | t2_rogue `trafficd`; t2_rogue `building_ext2test`; t1_fatal `pillar_light`. |
| Compiler hints | t1_danger yellow `engine_end_rotated`; t2_dpred `dpred_striplight` (surfacelight 1700); t1_rail `lightnewglow2` (4000). |
| Separate models | `models/map_objects/hoth/light_wall.md3`; imperial `imp_light.md3`; vjun `block_light_wall.md3`. |
| Moving brushes | hoth2 `door_02_onoff`, model *46; t2_dpred `door_1new_locked`, *65; t1_rail `tunnel_lights`, rail_mover *59. |
| Curved patches | t3_byss `kejim/lightpanel`; vjun3 `redlight_vjun`; vjun1 `grate_light_amber`. |
| Unmarked additive stages | taspir1 `landing_pad`; `hevil/elecgrid`; t1_danger `guts_glowing`. |

## Validation

2026-12-07: SP and MP Release builds passed; the initialized-renderer fixture
passed 26 checks with zero failures. Intel UHD OpenGL 4.3 passed the rectangle
regression and all 28 scalar/RGB raster/compute/media shader permutations.


- Build both `rdsp-rend2_x86_64` and `rd-rend2_x86_64`.
- `r_volumetricEmitterTest` runs the production CPU extractor on synthetic white
  geometry in the initialized renderer, without loading a map. It checks source
  power, stage selection, compare, wave phases, UV motion, animation frames,
  additive/reflection classification, compiler hints, transformed scale and
  position, patch opt-in and sky exclusion; cvars are restored afterward.
- `python tools/rend2/test_volumetric_area_lights.py` checks real GPU rectangle
  scattering, including fog-only sources remaining active when the older LTC
  rectangle comparison is disabled.
- `python tools/rend2/test_volumetric_compute.py` checks actual raster/compute
  shader permutations and integration regressions.

The earlier [static lamp before/after captures](rend2-volumetric-area-lights.md#capture-analysis-hoth-storage-room-2026-12-05)
remain evidence for the original area-light feature. They do not demonstrate
these additional source families. Animated/model/mover scene captures and their
performance measurements have not been made for this extension.
