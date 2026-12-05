# Cached BSP shading bevels

`r_bevelNormals` defaults to **0** in SP and MP. Enable it before loading a map:

```text
seta r_bevelNormals 1
vid_restart
```

All three settings are archived and latched. `vid_restart` applies pending
values and reloads the current map. `r_bevelRadius` defaults to **4 map units**
and controls the width of the shading transition (range 0.25–32).
`r_bevelAtlasScale` defaults to **4** and requests 1–8 times the lightmap
resolution in each dimension. The loader reduces this multiplier if needed to
fit the GPU texture-size limit and a 256 MiB base-atlas budget. Bake scratch
coverage adds up to 64 MiB, plus topology and the normal renderer allocations.
Narrow bevels need enough texels; increasing radius can help low-density charts.

At main-map load the renderer collects eligible static planar lightmapped faces,
fingerprints their positions, UVs, normals, chart assignment and bake settings,
and tries `fs_homepath/<active game>/cache/bevel/<map basename>.bnc`. The default
active game is `base`. A matching, checksum-verified cache is uploaded directly;
otherwise the loader finds convex edges, rasterizes a new atlas and saves it.
Changed geometry/settings, unknown versions, truncated files and corrupt data
cause a rebuild. Cache files are generated data, read directly from the writable
home directory rather than from PK3 archives. Publication uses a temporary file
and atomic replacement. An unwritable cache still permits the in-memory effect.

Delete the current map's saved atlas with:

```text
r_bevelCacheDelete
```

Or name a map explicitly, even with the effect disabled or no map loaded:

```text
r_bevelCacheDelete t1_fatal
```

The argument is a plain map basename, without `maps/` or `.bsp`. This removes
the saved atlas and its temporary file in the active game's writable home.
The currently uploaded atlas remains until map reload; the next enabled load
regenerates it. No search or bake runs during ordinary frame rendering.

## Rendering and scope

The separate linear RGBA8 atlases reuse lightmap UVs and leave surface positions,
indices, collision, silhouette, depth and batching intact. One additional texture
lookup rotates the shading normal before lighting, retaining material normal-map
detail. The shader path is absent when the master cvar is 0. Fragment texture
unit 17 is shared with the mutually exclusive entity-grid light-vector path;
at least 18 fragment texture units and normal or specular mapping are required.

Only the main world's opaque, solid, planar, lightall/lightmapped faces qualify.
Sky, portals, two-sided/transparent/deforming materials, patches, models and
moving BSP submodels are excluded. Coplanar seams and concave edges are ignored.
Collinear overlapping segments support split edges/T-junctions, subject to
position and line-bucket tolerances. Numerically awkward matches can be missed;
this is a shading enhancement rather than a watertight geometry operation.
Internal triangulation diagonals are removed before matching neighboring faces.
Atlas padding uses true UV distance, including for thin triangles. When unrelated
faces share RGB-lightmap UVs but need different normal corrections, conflicting
texels remain neutral instead of applying one face's bevel to another. Cache
version 3 invalidates atlases generated before these safeguards.
Extremely crowded supporting-line buckets are skipped to bound pathological
search work. Very low-resolution lightmaps can under-resolve small bevels.
Atlas filtering is linear without mipmaps to avoid cross-chart mip bleeding.

Legacy RGB lightmaps retain their original baked illumination. Bevel normals
affect normal-dependent lighting/specular/reflections and exported screen normals;
they cannot reconstruct directional lighting or change baked shadows.

## Verification

Configure with `-DBuildBevelTests=ON` and run `rend2_bevel_test` (also registered
with CTest). It checks convex profiles, flat and concave rejection, disconnected
surfaces, T-junctions, atlas isolation and cache round-trip, invalidation,
corruption, truncation, dimension validation and failed writes.

For the production GLSL test:

```text
rend2_bevel_test atlas.rgba
python tools/rend2/test_bevel_gl.py --atlas atlas.rgba
```

This consumes the actual CPU-baked atlas and compiles normal, screen-output,
POM, sun-shadow and no-local-light variants. It checks off/neutral equivalence,
visible localized lighting changes, preserved normal-map detail, finite screen
outputs and identical depth. These checks do not measure whole-game performance.

Validated on 2026-12-05: MSVC Release builds of both SP and MP renderers, the
CPU/cache suite, and all five production GLSL cases on Intel UHD Graphics passed.
The GPU screen case also retained the material's normal-map detail. Subsequent
private, hidden SP captures loaded `mp/ffa3`, `t1_fatal` and `t3_stamp` using stock
assets and same-checkout engine/game/renderer binaries. The current-map disk-delete
command removed its saved atlas successfully. Before/after views use a fixed
camera and controlled white spotlight; repeated stills are checked for exact
pixel equality. Installed assets and other running games remain untouched.
