# Screen-space displacement mapping

SSDM is an opt-in alternative to POM. It displaces the visible surface in screen space,
expands its external silhouette, commits the displaced depth before screen-space lighting,
and re-samples the original material textures. It does not warp the already shaded scene.
The default configuration keeps SSDM disabled and preserves existing POM configurations.

## Analysis and mode architecture

The existing renderer is forward / Forward+, with a depth and velocity prepass and selected
material attachments for SSR / SSGI. It has no general deferred material table, primitive-ID
buffer, or bindless material sampling. A full visibility-buffer renderer would be a much
larger change. Ordinary POM already re-samples original material textures, but only changes UVs;
silhouette POM also changes coverage, world position and depth using planar material shells.

| Feature | Relationship | Setting |
|---|---|---|
| Normal mapping | Baseline shading; also used by POM and SSDM | `r_normalMapping` |
| Ordinary POM | Alternative surface intersection method to SSDM | relief mode 1 |
| SSDM | Alternative to POM; changes screen coverage and depth | relief mode 2 |
| Silhouette POM | POM coverage/intersection extension; not added on top of SSDM | `r_pomSilhouette`, POM mode only |
| SSDM silhouettes | Coverage extension of the SSDM result, enabled by default | `r_ssdmSilhouette` |
| POM self shadows | Extra direct-light height-field visibility; not a second view displacement | `r_pomSelfShadow`, POM mode only |
| SSAO/GTAO/contact shadows | Lighting consumers of the committed scene depth; can complement either geometry method | existing controls |
| Procedural Voronoi geometry | Another geometry displacement; excluded from SSDM to avoid double displacement | existing controls |

The single authoritative selector is `r_reliefMapping`, latched because it controls programs
and screen-resolution resources:

| Value | Meaning |
|---|---|
| -1 (default) | Compatibility: follow the existing live `r_parallaxMapping` toggle |
| 0 | Normal mapping, no height displacement |
| 1 | POM, with its existing optional silhouette and self-shadow controls |
| 2 | SSDM, without ordinary POM or POM shells on those surfaces |
| 3 | [Adaptive per-pixel displacement tracing](rend2-adaptive-displacement.md) |
| 4 | Silhouette POM, automatically enabled on eligible height-mapped surfaces |

`r_normalMapping 0` still disables normal mapping globally. Normal mapping is not a mutually
exclusive peer of POM/SSDM: both retain normal-map shading. Explicit modes override the legacy
POM toggle; the renderer does not modify the user's legacy cvars behind their back.
`r_reliefFadeStart` / `r_reliefFadeEnd` apply to POM and SSDM; their default -1 inherits the old
`r_pomFadeStart` / `r_pomFadeEnd`. End <= start disables the distance fade.

SSDM is based on the screen-space projected-displacement / coarse-to-fine inverse mapping
approach in [Robin Lobel's SSDM paper](https://www.divideconcept.net/papers/SSDM-RL08.pdf).
This implementation retains foreground representatives at mixed mip cells, validates owners,
checks nearer occluders, and reconstructs original triangle attributes instead of warping colour.
It does not implement texture-space hierarchical POM under a different name.

## Pipeline and ownership

1. The existing depth prepass rasterizes the flat scene. SSDM forces this prepass when needed.
2. `tr_ssdm.cpp` copies flat depth into a separate texture and re-draws eligible static surfaces
   with the production lightall vertex shader and `ssdm_capture.glsl`. A pixel stores projected
   displacement in pixels, displaced hardware depth, and material owner in RGBA32F. The height
   scale in world units comes from position/UV derivatives and material `parallaxDepth`.
3. `ssdm.glsl` builds the mip pyramid. Uniform cells average vectors; mixed cells retain a real
   foreground sample and its original screen coordinate in a separate RG32F seed hierarchy.
   Thin surfaces therefore remain discoverable. It never averages material identifiers.
4. Inverse mapping runs coarse to fine into alternating textures. Parent roots are transported
   to the destination pixel before local refinement. Distinct roots compete by depth; duplicate
   converged roots are skipped. Owner changes, out-of-view sources, excessive residuals and
   nearer geometry reject a root. Invalid roots keep flat depth and the original surface.
5. A separate depth-only pass writes the result and copies it into the shared scene depth.
   This occurs before AO, contact shadows, traced shadow preparation and volumetric building.
   Static relief motion vectors are reconstructed with the previous camera transform.
   The colour pass uses a two-D24-unit comparison bias without depth writes, so rounding cannot
   open holes and the shared depth remains unbiased.
6. For the material draw, `ssdm_geometry.glsl` conservatively expands raster coverage.
   It carries the original triangle's clip coordinates and attributes as flat outputs.
   A fragment follows the resolved source coordinate, checks its barycentrics and flat depth,
   and reconstructs UV, lightmap UV, normal, tangent, colour and baked-light direction.
   Original diffuse, normal, specular/ORMS and emissive textures are sampled with explicit
   gradients. No lit colour, roughness or normal-buffer pixel is stretched to fill the silhouette.
7. The common lightall path receives the reconstructed world hit. PBR, Forward+ clusters,
   shadow receivers, IBL, and SSR/SSGI material outputs therefore use that surface.
   Explicit height-only materials synthesize shading normals from the reconstructed geometry;
   authored normal maps retain their original normal detail.

There is no global primitive/material lookup: the second geometry draw already binds the right
material and carries its triangle attributes. This implements the material re-sampling idea with
bounded per-triangle data on GL 3.2. Conservative coverage has an overdraw / geometry-stage cost;
it is not a free fullscreen material reconstruction.

Sampling and draw attachments are separated. Downsampling restricts accessible mip ranges;
the first seed mip never samples itself. Inverse passes alternate textures; the depth write
reads a hit texture with that colour attachment detached. Colour masks and view scissors are restored.

`r_ssdmTightBounds` (default 1): step 6 extends each triangle by the distance its own height field can
move a pixel on screen (plus 2 px), at most `r_ssdmMaxDisplacement`. 0 extends every triangle by the full
maximum, which costs much more fill (yavin1b fall, RTX 2060, 1280x720: about 8 ms).

## Existing height maps

Priority is unchanged: explicit `heightMap` > `normalHeightMap` / automatically found `_nh` alpha.
`R_BuildNormalHeightImage` packs explicit height into the existing normal-height texture;
no second material sampler or new authoring asset is required. On the GPU its red component
is depth below the relief top: 0 is high, 1 is low. `parallaxDepth`, `parallaxBias`, and
`r_forceParallaxBias` retain their existing meaning.
A `heightMap` without a normal map works with the existing synthesized flat normal.
A normal map without height is not interpreted as height: its channels contain directions,
and do not uniquely determine displacement. Materials without height remain normal mapped.

## Screen-space effects

| Consumer | Integration |
|---|---|
| SSAO / GTAO | Already reads scene depth after SSDM commit; cavities contribute to AO |
| Contact shadows | Already traces the same committed depth before material lighting |
| SSR | Existing Hi-Z is built from displaced depth; material normal / roughness / radiance are freshly shaded |
| SSGI | Existing tracing uses displaced depth and the newly shaded source and receiver material buffers |
| PBR | Common lighting receives reconstructed world position, normal and original texture samples |
| Temporal effects | Static relief writes camera motion from the displaced world point |

No separate per-effect SSDM cvar is required. Existing ray resolution, step size, bias, thickness,
AO radius and temporal filtering still set how much subpixel / small-scale relief each effect
can resolve. Changing depth does not turn SSGI into a multiple-bounce microgeometry solver,
or provide screen-space rays with hidden geometry.

## Controls

```
r_normalMapping 1
r_ext_framebuffer_multisample 0
r_reliefMapping 2
vid_restart
```

| Cvar | Default | Meaning |
|---|---|---|
| `r_ssdmSilhouette` | 1 | Extend external silhouette; 0 restricts roots to the original footprint (triangle proxies still cover internal UV movement) |
| `r_ssdmLevels` | 4 | 1-6 pyramid levels, latched; maximum supported displacement is `4 * 2^(levels-1)` pixels |
| `r_ssdmIterations` | 6 | 1-8 maximum local refinement iterations per level; converged roots stop early |
| `r_ssdmStrength` | 1 | 0-2 height multiplier; 0 skips the SSDM pass |
| `r_ssdmMaxDisplacement` | 32 | Maximum screen displacement in pixels, 1-128; runtime value is clamped to pyramid capacity; increase levels and restart for a larger radius |
| `r_ssdmDebug` | 0 | 1 source offset, 2 hit depth, 3 accepted green / fallback red |
| `r_reliefFadeStart/End` | -1/-1 | Common distance fade; inherit legacy POM fade when negative |

Use `r_speeds 100` for the existing GPU timer labelled `SSDM`. It includes capture, hierarchy,
inverse mapping, depth and velocity work. Material draw overhead is part of main lighting.

## Supported surfaces and limits

The current path accepts opaque, single-pass world surfaces with lightmap or vertex lighting
and rigid level MD3 props with entity lighting. Eligible materials need genuine height, ordinary
texture coordinates and no animated tcMods, deformation, legacy fog-volume pass or procedural
Voronoi relief. Static props use a dedicated lightall variant with separate texture units for
the entity light grid and SSDM. Copies of a shared prop material have independent displacement
owners. Vertex-lit world surfaces hold their flat depth where recessed relief crosses a depth discontinuity.
Main perspective views are supported. Shadows, mirrors, portals, animated entities and
transparent materials retain their existing geometry. POM mode supports a wider range of materials.

SSDM requires normal mapping, at least 19 fragment texture units, at least 96 geometry output /
fragment input components, and MSAA disabled. Unsupported configurations print a warning and
retain normal mapping. The implementation uses geometry shaders already available in GL 3.2;
no compute, bindless, tessellation or conservative-rasterization extension is required.

SSDM expands the external silhouette of the visible layer. It cannot invent a hidden backface,
reveal a fully occluded surface, or shade a source outside the original camera view. High-frequency
folds can have several roots; only the bounded coarse-to-fine candidate set is searched. Rejected
roots fall back to the flat surface; very large displacements can expose that approximation.
At mixed-material edges the source neighbourhood is conservatively rejected rather than blended.
The colour pass validates source triangles, preventing UV seams or coplanar material reuse from
turning into a different material. Camera-near clipping and original visibility remain constraints.

Memory at 1920x1080 and four levels is approximately 147 MiB, excluding existing scene buffers:
three RGBA32F pyramids, an RG32F seed pyramid, copied flat depth and writable depth. Resources
are absent with SSDM disabled. Full-precision hit coordinates preserve subpixel material addressing.

## Validation

- Release MSVC SP and MP renderer builds.
- `tools/rend2/test_ssdm_gl.py`: production GLSL compiles/links on GL 3.2; identity at even,
  odd and small resolutions; exact committed depth within depth-buffer precision; silhouette
  expansion and its disable control; nearer occluders; three-pixel-wide surfaces across mip
  counts; real lightall material replay with original 512px texture beyond the old silhouette.
- The material replay compares with a directly rendered translated reference. UV errors are
  around 2e-6 texture units, interior colour error around 6e-5, and depth error below 2e-7.
  Coverage-border filtering can differ from the direct rasterization.
- `tools/rend2/test_ssdm_runtime.py` compiles an owned room/slab fixture with JA q3map2 and runs
  SP offscreen against installed read-only assets, with GTAO, contact shadows, SSR and SSGI
  enabled. It saves shaded, diagnostic, silhouette-off and displacement-off captures.

```
python tools/rend2/test_ssdm_gl.py
python tools/rend2/test_ssdm_gl.py --bench
python tools/rend2/test_ssdm_runtime.py --installation <GameData> --engine-binaries <bin> --renderer-binaries <bin> --compiler <q3map2.exe> --label ssdm --run
```

Synthetic Intel UHD measurements at 1280x720, four levels: approximately 14-19 ms for the
hierarchy/inverse/depth passes depending on coverage and run. These exclude capture and material
replay, and are not game frame times or evidence that SSDM is faster than POM. The implementation
is intended as a separately selectable quality/performance tradeoff; compare `r_speeds 100` on
representative target GPUs and scenes before choosing it as a default.

## Reviewed Yavin2 comparison

The [feature gallery](rendering-features/materials.md#screen-space-relief-ssdm) includes
native 1920x1080 normal-mapping / SSDM captures and an external-silhouette-off control.
The selected view is a supported player position beside a stone pier at
`(-538, 4316, 66)`, yaw 124.992, pitch 0, FOV 65. Its `temple_interiorsmallwb`
normal-height image comes from installed assets8_pbr2; stock geometry is retained.
Both frames use bias 0.5, default height scale and fixed exposure +2.5. Only SSDM strength
changes. Both before and after repeats are pixel exact. No test lights are used.
See the [analytical selection and capture recipe](../tools/rend2/feature_gallery/sessions/ssdm/README.md)
for material counts, rejected viewpoints, settings and source receipts.

## Optional Yavin bark materials

`tools/rend2/build_yavin_bark_pk3.py` reads from a local game installation with NumPy and Pillow.
Place the resulting PK3 in the active game directory.

```text
python tools/rend2/build_yavin_bark_pk3.py <GameData/base> zzzz_rend2_yavin_bark.pk3
```

`tree09`, `tree06` and `treebarkstump` have tangent-space normals and shallow height.
The root atlases `tree09c`, `tree2b` and `tree05`, and the spiky `tree08` strip, have
tangent-space normals. The pack also sets spatial roughness and dielectric reflectance through
seven RMO maps. The height is an estimate from the diffuse texture's local contrast.
Set `r_reliefMapping 1` for POM or `2` for SSDM and run `vid_restart`. The bark normal and
roughness maps apply with either mode. A distance fade such as `r_reliefFadeStart 240` and
`r_reliefFadeEnd 750` limits displacement to nearby trunks.

An audit of the 57 distinct stock BSPs found the same Yavin tree assets on `yavin1`,
`yavin2`, `t2_dpred`, `mp/duel6` and `mp/ctf3`, in addition to `yavin1b`.
The assets appear as MD3 props or baked BSP triangles. The lightmapped `treebarkstump`
brush material occurs on `yavin1` and `yavin1b`.
