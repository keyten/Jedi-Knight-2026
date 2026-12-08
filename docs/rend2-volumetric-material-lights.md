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

## Surface lighting, probes and shadows

The volumetric switches remain fog-only. The separate opt-in [live model-probe path](rend2-emitter-light-probes.md) can add shader/area direct diffuse to models and movers, with selected geometry shadows. These fog switches neither update `r_entityLightProbes`
(the directional reconstruction of the baked light grid) nor add direct diffuse
or specular light to characters or walls. The fog composite can change a
character's displayed color without lighting its material. Static compiler
emission may already be present in the baked light grid; captured glowing
surfaces may also be present in cubemaps. Neither is a live update from these
new cvars.

Existing LTC scene lights remain a separate surface-lighting path. Automatic
static lamps default to specular-only to avoid adding their baked diffuse light
a second time; authored `static_full` / `dynamic` lights can add diffuse light.
Their optional `r_ltcStaticShadows` cache supports world shadows (1), and nearby
Ghoul2 casters (2). The new fog-only sources have no such geometry-shadow cache.

Existing SSGI can illuminate visible surfaces and characters from dynamic
surface radiance and explicit emission. Stock glow stages need
`r_ssgiGlowScale` (default 0). Screen-space visibility cannot recover every
hidden or off-screen source. Diffuse IBL uses cubemaps built at map load to
modulate the direction of model ambient lighting. Neither is a new shadowed
lamp or an update of the baked light grid. Feeding SSGI/IBL into volumetric fog,
and illuminating other media from emissive smoke, remain excluded.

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

2026-12-08: SP and MP Release builds passed; the initialized-renderer fixture
passed 29 checks with zero failures. Intel UHD OpenGL 4.3 passed the rectangle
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
these additional source families. The [controlled seven-family gallery](rendering-features/fog.md#material-and-moving-lights-in-fog) and [capture receipts](../tools/rend2/feature_gallery/volumetric-material-lights.json) demonstrate the new sources. Performance measurements have not been made for this extension.

## Capture review and halo visibility — 2026-12-08

The first capture attempts were rejected: several had a numerical difference
without a readable halo, and the large blue panel became a nearly uniform blue
wash at fog dynamic-light scale 16. Those frames are not published as examples.
The selected gallery uses light scale 1, except the extra-stage screen, model
and brush indicator at 4. It retains the stock source textures and adds haze;
it does not claim to show original map fog or default settings.

A volumetric halo needs a scattering medium and visible air between the
source and camera. Its width and strength depend on emitter extent, relative
radiance, fog density, viewing direction and phase anisotropy. It is not a
screen-space bloom radius. A small indicator can produce only a small, dim
halo, while a long strip illuminates a band of air. Stock glow texture values
are relative display amplitudes, not calibrated lamp luminance; enabling
collection does not make every fixture equally powerful. Raising the shared
fog light gain can overwhelm large screens before small lamps become obvious.

Review exposed and fixed three extraction problems: inline brush entities with
map-space vertices were culled against origin zero; an empty Ghoul2 container
hid ordinary models/brushes; and disconnected coplanar fixtures were fitted
into one rectangle across the empty gap. Fits now preserve connected geometry
islands. Influence distance uses the existing area-light range contract,
including its source-size floor and physical-unit cutoff. Fine disconnected
bright regions inside one connected textured polygon can still share a fit.

`r_volumetricEmitterTest scene` reports the next collected view once: candidate
and selected counts, material, position, normal, fitted area, relative radiance
and influence range (first 16 selected sources). For example, the original dim
imperial wall-lamp test produced a 27-unit influence range and almost black
light-only debug view; it was not a convincing gallery example.

The final seven pairs use a fixed first-person camera with weapon 3 selected,
freeze gameplay and effects, and alternate the matching Compare cvar 2/0/2.
All hidden-window monitors report clean exit and no visible windows. Five
pairs have pixel-exact before/repeat controls; the other two have maximum
RGB differences of only 1 or 2 display levels. The receipts preserve exact
statistics, binary hashes, source hashes, camera checks and settings. Native
1920 × 1080 images are converted to JPEG quality 94, 4:4:4, with no resizing,
cropping, color adjustment or retouching. The initialized CPU fixture passes
29 checks, including disconnected-source power conservation and dim-source
range coverage. See the [session notes](../tools/rend2/feature_gallery/sessions/volumetric-material-lights/README.md)
for reproduction and source selection.
