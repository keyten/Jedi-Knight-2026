# Adaptive per-pixel displacement tracing

Set `r_reliefMapping 3` and run `vid_restart`. Set `r_reliefMapping 4` for
ordinary Silhouette POM on the same set of eligible materials, or
`r_reliefMapping 2` for the standalone SSDM pipeline. Modes 3 and 4
automatically use shells on eligible materials with a height map. Existing
per-shader overrides still apply.

| `r_reliefMapping` | Rendering mode |
| --- | --- |
| `-1` (default) | Follow `r_parallaxMapping` and the legacy silhouette controls |
| `0` | Normal mapping, with no height displacement |
| `1` | POM, with optional silhouettes through `r_pomSilhouette` |
| `2` | Full screen-space displacement mapping (SSDM) |
| `3` | Adaptive per-pixel displacement tracing |
| `4` | Silhouette POM |

`r_normalMapping` remains the global normal map switch. Shells use the existing
distance, fade, height, bias, step and shadow settings. Use
`r_pomSilhouetteDebug 12` in mode 3 to see local reconstruction in green,
the shell trace in orange, and the subpixel normal-map path or fade base in blue.
View 8 shows the height reads issued by a shell fragment.

## Implementation

Rend2's Forward+ path already has conservative planar shells. Their top caps
and side walls carry the original material coordinates and the footprint of
the coplanar group. The rasterized shell provides a candidate at each covered
pixel, including pixels outside the flat silhouette. GPU depth testing resolves
occluders using the resulting intersection depth.

- **Subpixel.** A cap ray that reaches the floor within the same footprint and
  travels under one eighth of a pixel through the volume uses the base plane
  and normal-map shading. It needs no height lookup or height-field self shadow.
- **Local displacement.** On short, interior cap rays, the height at the shell
  entry predicts a source point. A secant update and a fresh height sample
  check the inverse projection. For a linear-filtered, unit-range height map
  the depth function is monotonic when total travel is below one texel measured
  along the two texture axes. The shader uses a tighter bound of 0.75 texels
  and scales accepted residual by that bound. This avoids accepting a later
  intersection after a thin, near crest. The material is sampled at the
  reconstructed UV with explicit gradients.
- **Shell trace.** Boundary crossings, walls, long rays and failed checks
  use the ordered SPOM march. Two independent reads are issued per iteration
  and checked in distance order. Rectangular groups can clip against their UV
  bounds. After the same linear bracket is found, cap rays can end binary
  refinement once the remaining interval is small relative to the projected
  pixel and material footprint. The full footprint and refinement are retained
  for silhouettes and orthographic shadows.

The candidate solver is the local form of the SSDM inverse: it finds the source
whose displaced position projects to the destination pixel. Mode 3 avoids the
fullscreen capture, pyramids and material replay of mode 2. The depth, velocity,
fog and lightall programs use the same trace. Depth is available to GTAO,
contact shadows, SSR and SSGI through the existing prepass.

The footprint and limits are those of the planar SPOM shell builder. Unsupported
materials use ordinary POM when available or normal mapping, and nearest-filter
height textures use the shell trace. At grazing angles and at the edge of a
group, most of the speedup comes from overlapping height reads. An isolated
wall or sharp crest can have similar cost to SPOM.

The design follows the use of source geometry references and conservative prism
coverage. Here the material draw already has the bound textures and the original
planar mapping. [Visibility Buffer](https://www.jcgt.org/published/0002/02/04/) and
[Prism Parallax Occlusion Mapping](https://citeseerx.ist.psu.edu/document?doi=d78ec8a2b13e3df2576655eca62fd4e35e60&repid=rep1&type=pdf).

## Validation

On an RTX 2060 at 1600×900, GPU timestamps around the in-game main view gave
the following medians in the slab fixture. The two adaptive and two SPOM
runs used the same materials and shell settings, with FPS caps disabled.
Each run contributed 100 steady-state samples per view. The main-view
timer includes the depth prepass and the SSDM passes when enabled.

| Camera | SSDM | SPOM | Adaptive | Adaptive vs. SPOM |
| --- | ---: | ---: | ---: | ---: |
| Near normal | 4.963 ms | 1.186 ms | 1.067 ms | 10% less GPU time |
| Oblique | 2.779 ms | 0.781 ms | 0.650 ms | 17% less GPU time |
| Slab edge | 3.327 ms | 0.810 ms | 0.704 ms | 13% less GPU time |

At the Yavin2 stone pier, the main view took 5.57 ms with SPOM, 5.31 ms with
adaptive and 5.62 ms with SSDM in a separate capped capture. In the slab
images, adaptive preserves the shell silhouettes and resolves visible breaks
at the tile edges in the SSDM captures. At the Yavin2 pier the stone contour
is consistent with SPOM. Small differences remain on the background at
individual pixels. Strong relief sends most pixels to the shell trace in
these scenes. The local and subpixel paths are exercised independently by
short-ray and minification cases in the GL test.

Run the focused GLSL checks, including narrow ridges, material outlines and
the subpixel path:

```
python tools/rend2/test_adaptive_displacement_gl.py
python tools/rend2/test_adaptive_displacement_gl.py --bench
python tools/rend2/test_ssdm_gl.py
```

Repeat the in-game benchmark with a Release SP build and an existing JA asset
installation. The script saves timings, captures and the settings for each run
under `build/ssdm-runtime`. Add `--modes 3 --effects` to exercise GTAO, contact
shadows, SSR, SSGI and depth velocity with adaptive displacement.

```
python tools/rend2/test_adaptive_displacement_runtime.py --label relief --installation <GameData> --engine-binaries <bin> --renderer-binaries <bin> --compiler <q3map2.exe>
```
