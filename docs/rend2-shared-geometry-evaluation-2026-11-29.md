# Shared geometry work and global SDF evaluation — Yavin1b

Baseline: `543e363e4`. All game runs use private binaries/configs, hidden
offscreen presentation, no sound, strict GL errors and an NVIDIA adapter
guard. Settings match the preceding performance reports.

## What is already shared

`tr_screenspace.cpp` resolves geometry and builds one Hi-Z pyramid for SSR
and SSGI per view. Static world vertex/index buffers and baked fog lighting
are prepared at map load. `tr_rtscene.cpp` already provides a static-world
BVH for optional ray-traced shadows. SSGI denoise geometry is now cached per
frame by the preceding optimization. These operations should not be
duplicated by a new global cache.

GTAO has its own depth representation/filter, so sharing that with Hi-Z
would require preserving different reduction semantics. Its depth pass is
small compared with fog injection. The repeated liquid queries are a more
valuable target: camera-ray coverage in fog and point/sun/local-light
queries in underwater surface lighting use the same convex BSP geometry.

## Global SDF: feasible, but not a universal replacement

The stock BSP world bounds are (-3520, -5952, -320) to (6848, 7632, 2624),
an extent of 10368 × 13584 × 2944 units. A dense R16F distance-only grid,
including one boundary sample, would require:

| Cell width (units) | Dimensions | Storage (MiB) |
| ---: | --- | ---: |
| 4 | 2593 × 3397 × 737 | 12382.14 |
| 8 | 1297 × 1699 × 369 | 1550.92 |
| 16 | 649 × 850 × 185 | 194.65 |
| 32 | 325 × 426 × 93 | 24.56 |

These are dense-grid estimates, rather than a lower bound for sparse SDFs.
Sparse bricks, narrow bands and clipmaps can reduce memory considerably.
They require a baker, residency/update policy and accuracy/fallback rules.
Epic's Global Distance Field combines lower-resolution fields in clipmaps;
per-mesh fields are separate, with limitations for thin geometry and mesh
deformation. See [Epic's Mesh Distance Fields documentation](https://dev.epicgames.com/documentation/unreal-engine/mesh-distance-fields-in-unreal-engine).

A static distance value cannot supply reflected radiance, albedo, emissive
source, velocity, moving characters, animated foliage or water waves.
Replacing screen traces requires retaining those inputs and dynamic
fallbacks. Collision-only BSP would also include invisible collision
surfaces; using visible geometry requires handling cutouts, patches and
nonclosed meshes. Coarse fields need conservative stepping/refinement to
avoid losing thin walls. Exact water absorption additionally needs lengths
through overlapping media, rather than just distance to the nearest solid.

An SDF could improve offscreen occlusion/collisions or enable new lighting
features. The current default profile's largest costs are not static mesh
ray intersections: fog injection and water shading dominate, while SSR/GI
screen traces already use shared depth. A large new SDF subsystem therefore
has less direct, demonstrated speed benefit for this workload than removing
repeated liquid-query work. No quality-changing SDF substitution is enabled.

## Selected implementation

The renderer retains eight water brushes / 58 planes on this map. In the
measured views, river selects one and upper pool two. Two exact paths share
the same geometry metadata:

* A small cached bounds hierarchy of the selected brushes supplies
  conservative candidate masks to point and ray queries across the liquid
  library. It keeps original brush order, plane clipping, interval unions,
  optical classes and caustic calculations. The hierarchy is reused until
  the selected brush IDs/order or world changes; animated waves update
  independently. Data adds 3024 bytes to the Liquids block, keeping it below
  the 16 KiB GL 3.2 minimum block limit. No image or SDF texture is added.
* For fog views with at most two selected brushes, an exact bounded program
  removes unreachable long-hit-list code. CPU selection uses the brush count
  belonging to the currently installed backend-view block. Larger views and
  diagnostic modes retain the complete implementation. The small program
  preserves the full UBO layout and every selected brush; it is not a cap on
  map geometry or a reduction of samples.

`r_liquidSpatialCache 0` selects the reference queries/program;
1 selects the adaptive paths. Programs are prepared/cached before live
comparison, so mode changes do not include compilation in timed samples.
The new programs participate in normal/debug reload and renderer shutdown.
Map loading invalidates both the cached hierarchy and the uploaded plane
buffer explicitly: the engine may reuse the same `world_t` address for a
different map, so pointer equality alone cannot identify a geometry generation.

The bounds-only prototype showed a small upper-pool gain and no river gain.
A naive bounded-loop prototype regressed and was rejected. Explicitly
removing the provably unreachable hit-list branches produced the substantial
fog gain; this is why compiler-loop clamping alone was not selected.

## Validation protocol

The production CPU hierarchy builder is compiled as a native test bridge
(also checked with C++11). Production GLSL is compared with the original
library at `543e363e4`: 28,920 general queries plus 7,860 bounded queries,
covering 0–32 brushes, bit 31, overlap/touching, sloped planes, boundary
epsilon, axial/nearly parallel rays, masks, classes and optical paths. An
additional 4,096 comparisons cover baked-light transmittance/caustics with
waves and interaction fields independently enabled and disabled. All 40,876
comparisons match the original shader exactly (maximum difference 0.0 on
the tested NVIDIA driver).
The tests use no optional NumPy dependency.

From the worktree, with the C++ compiler on PATH:

```text
g++ -std=c++11 -O2 -shared -static-libstdc++ -static-libgcc tools/rend2/test_liquid_spatial_native.cpp -o liquid-spatial-test.dll
python tools/rend2/test_liquid_spatial_gl.py --native liquid-spatial-test.dll
```

The test reads the original GLSL oracle from Git, so history through
`543e363e4` must be available. For measurements, use `profile_yavin1b.py`
with `--views river upper_pool --liquid-cache-balanced --ssgi-cache-groups 2`
and the same binary/assets/cache paths and overrides as the saved manifests.

## Accepted measurements

RTX 2060, actual framebuffer 1779 × 1001, the same high preset, BC7 textures
and half-resolution SSR quality 2. Each view uses two ABBA groups, with four
phases per mode, 30 warmup frames and 100 sampled frames per phase. The
first 20 timer samples are discarded; the table averages phase medians.
Both shader variants are prepared before timing. The reference uses
`r_liquidSpatialCache 0` in the same executable.

| View / GPU scope | Reference (ms) | Optimized (ms) | Time reduction |
| --- | ---: | ---: | ---: |
| River / fog injection | 8.047 | 3.984 | 50.5% |
| Upper pool / fog injection | 10.260 | 4.820 | 53.0% |
| River / Main View 1 | 25.349 | 21.673 | 14.5% |
| Upper pool / Main View 1 | 24.946 | 19.226 | 22.9% |

Main View 1 is inclusive of its child passes, not total frame time; these
figures are not an FPS guarantee. SSGI denoise changes by -0.6% / +1.4%
and water shading by -1.2% / +1.6% in the two views, useful controls showing
that the large gain is concentrated in fog. No sampling or optical quality
setting is reduced. This demonstrates a benefit from removing unreachable
compiled code; native register/spill counters were not collected.

Raw experiments live under `build/yavin3-*`; the accompanying
`rend2-shared-geometry-profile-2026-11-29.json` retains phase medians,
binary hashes, rejected prototypes and memory figures. SP and MP renderer
Release builds pass. The final runtime survey checks 11 views including
four spawn directions, both waterfall areas and river directions, then
Yavin1b → Yavin2 → Yavin1b and a fog diagnostic/normal round trip. It exits
cleanly with strict GL checking, no visible window and sound disabled.
Selected brush counts span 1–6, exercising both bounded and general paths.
Additional OpenGL 3.2 raster and GL 4.3 compute runs enable RGB extinction
and self-shadowing, including the diagnostic/normal round trip. Both exit
cleanly; the compute check exercises the separate bounded media program.

Texture storage remains 857,352,545 bytes, matching the preceding baseline.
The new 3,024-byte block tail, small CPU cache and extra cached shader
programs are additional memory; image accounting does not include driver
shader allocations. The survey's peak process memory includes map loading
and diagnostic recompilation and is not a leak test. No new image allocation
or persistent per-frame geometry growth is introduced by this cache.
