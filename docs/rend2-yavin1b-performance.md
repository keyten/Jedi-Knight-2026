# Yavin1b performance and memory investigation

2026-11-28, baseline `f8aed3ce4`, branch `codex/yavin1b-performance`.
All changes were developed and tested in a separate worktree. The installed
game/assets were read only; launches used private homes, `s_initsound 0`,
`r_hiddenWindow 1`, `r_offscreenPresent 1` and monitored hidden windows.

## Reproduction and scene coverage

Build SP and MP Release renderers with CMake. The SP runtime also requires the
matching `openjk_sp.x86_64.exe`, `jagamex86_64.dll`, `rend2_glslc.exe` and SDL2.

```powershell
python tools/rend2/profile_yavin1b.py --binaries <Release-directory> --installation <GameData-directory> --output <new-private-output>
```

The runner looks in four absolute yaw directions at the BSP-authored spawn,
then visits both waterfalls facing towards/away, both directions along the
lower stream, and the upper pool. It saves screenshots, manifests with binary
hashes, GPU timestamps, process memory samples and allocation summaries. There
are 180 warm-up frames and 160 measured frames per view; analysis discards the
first 20 timer records. Quality settings and coordinates are in the manifest.

Hardware: NVIDIA GeForce RTX 2060 6 GiB, driver 616.92, Windows, GL 4.3. Requested
1920×1080 windowed mode fitted to 1779×1001 on this desktop; that actual render
size is recorded by `gfxinfo`. Full-resolution materials, anisotropy 16, PBR,
HDR, SMAA, GTAO, SSGI, volumetric fog/water, tessellated water, interaction, foam
and quality-2 waterfalls were enabled. The initial reference used ultra SSR
(`r_ssrQuality 3`) and uncompressed material textures.

Another pre-existing hidden game remained running and was never modified or
terminated. GPU temperature reached 86°C and clocks changed between runs.
Subpass timings establish where the cost lies; small total-frame differences
are not a controlled FPS guarantee. Cache warm-up is excluded from timing.

## Findings and fixes

* **Broken multi-body atlas initialization:** creating a body's GPU state,
  source and depth-contact textures changed the active texture binding. The
  following body's atlas upload then targeted that small texture, producing
  four `GL_INVALID_VALUE` errors on this map. Bind the shared atlas before
  **each** body's upload. Strict GL error checking now completes the map.
* **Unnecessary CPU simulation memory:** the GPU solver also allocated its
  unused CPU next-step grid, contact next-step grid and neighbour table;
  disabled bathymetry allocated a four-float-per-cell array. Allocate these
  only when needed. Yavin1b saves **5,686,304 bytes (5.42 MiB)** of persistent
  CPU buffers. Remaining interaction buffers total 8,910,920 bytes. Preserve
  the CPU state needed by waterline/developer queries and the CPU fallback.
* **Volume shader overhead:** replace the dynamically indexed local array of
  three scattering accumulators with three explicitly selected `vec4`
  values. Keep the original phase grouping, weighted means and nearest-phase
  overflow merging. A direct GPU probe checks the mixtures against a double
  precision CPU reference. This avoids a driver-dependent scratch-storage
  opportunity; no hardware scratch counter was collected.
* **Incorrect memory accounting:** pooled image metadata was uninitialized
  for some image kinds, and 3D dimensions/formats were not populated. The old
  `imagelist` also treated floating-point targets as one byte per pixel,
  omitted depth/layers and guessed mip sizes. Initialize image records and
  query allocated levels, component sizes and compressed storage. Accumulate
  totals in 64 bits. Queries are diagnostic only, outside measured frames.
* **Hidden presentation readback error:** SP's transition capture read a window
  front buffer while offscreen presentation was active, producing
  `GL_INVALID_OPERATION`. Read the presentation FBO, with client-memory pack
  state, then restore the read framebuffer/buffer and pack state.

The map's water render mesh is only 550,752 bytes; interactive GPU fields are
about 5 MiB. The larger water allocations are the HDR scene/depth/glow copies
and six reflection/history targets. Most texture storage belongs to full-size,
uncompressed PBR material images, not the waterfall mesh.

Approximate allocation groups at the reference quality (rounded per-image
sizes; excludes driver alignment, shader code, buffers and other processes):

| Texture group | MiB |
|---|---:|
| Material textures (`textures/`, `models/`) | 1258.27 |
| Water images, including scene copies and SSR histories | 129.54 |
| Froxel images | 36.80 |
| Other images | 376.30 |
| Total, exact allocated texture-byte sum | 1801.07 |

The exact reference total is 1,888,560,189 bytes. Driver allocation/eviction
counters are global and do not identify this game's private VRAM use. No
increasing eviction counter was observed during the view survey; this is not
an exhaustive long-duration leak test.

## Results and high quality profile

See [measured JSON](rend2-yavin1b-profile-2026-11-28.json) for per-view medians,
sample counts, settings and renderer binary hashes.
The waterfall water slot costs roughly 2.7–2.9 ms in the close views; a water
pool view costs about 5 ms. The froxel injection pass, when active, costs about
12–21 ms and dominates these views. Disabling the waterfall drawing alone
does not remove that volume cost.

`demo-cfg/rend2-yavin-high.cfg` keeps full texture resolution and modern water
features, enables the existing BPTC/BC7 compression mode, and uses high SSR
quality 2 instead of ultra 3, with `r_ssrHalfRes 1`. Its existing bilateral
reflection resolve supports the lower trace resolution. The texture/SSR profile is a separately
identified quality choice, not an unchanged-quality code benchmark. The config
performs `vid_restart` because resource-affecting settings must latch at startup.

Measured allocation totals:

| Configuration | Texture storage (MiB) | Process peak private commit (MiB) |
|---|---:|---:|
| Fixed code, uncompressed / ultra reference | 1801.07 | 3943.48 |
| BC7, high SSR, full trace resolution | 894.00 | 3017.87 |
| Final BC7 / high / half-resolution trace profile | 810.83 | 2840.70 |

The final profile reduces texture storage by **55.0%**. Private commit includes
the engine and graphics driver, not just physical RAM; working-set peaks vary
with Windows residency and did **not** fall consistently. This is a resource
allocation reduction, not a claim of fixing a proven runaway leak.

Water-slot GPU medians, fixed code at reference quality versus final profile:

| View | Reference (ms) | High profile (ms) |
|---|---:|---:|
| Spawn, yaw 90 | 1.285 | 0.902 |
| Lower waterfall | 2.673 | 2.064 |
| Upper waterfall | 2.874 | 1.788 |
| Upper pool | 5.075 | 2.520 |

The upper-pool water slot roughly halves. Its complete main-view median changes
from 47.347 to 44.011 ms; the still-expensive froxel pass limits the total gain.
These are local medians under the thermal limitations above, not guaranteed FPS.

At **unchanged** texture/SSR settings, the original repeat versus the scattering
optimization gives froxel injection 13.959 → 12.811 ms at spawn yaw 90 and
18.666 → 17.570 ms at the upper waterfall. Whole-view medians do not establish
a consistent improvement (35.867 → 34.925 and 42.754 → 42.900 ms respectively).
Do not attribute the much larger memory/profile savings to the shader rewrite.

Do not change `r_volumetricWater` or `r_volumetricFog` mid-run to measure their
allocation/compile cost: they are latched. Exploratory controls which attempted
this were rejected as ineffective and excluded from conclusions. An interval-list
shader experiment did not show a repeatable improvement and was discarded.

## Validation and local artifacts

* SP and MP Release renderer builds.
* Full 11-view SP runs at reference and BC7/full-trace quality, plus four key
  final half-trace views, with `r_ignoreGLErrors 0`, clean exits and no visible windows.
* 22 raster/compute/media volumetric permutations, integration, history,
  reprojection, RGB extinction and partial-workgroup GPU checks.
* 201 GPU scattering mixtures, maximum CPU-reference error 5.96e-7.
* CPU interaction invariants, flow, intersection foam and waterfall-impact checks.
* Liquid shader/coverage/sun checks ran before the generic/weather stage of the
  broader suite stopped on a missing optional NumPy dependency; that complete
  suite is not reported as passed.

Artifacts are under `build/yavin1b-profile-*` in the original workspace:
`before`, `controls`, `baseline-repeat2`, `lobes-fixed`, and `high` are the
relevant launches; `high-half` validates the final preset. The final comparison
contact sheet is `build/yavin1b-final-comparison.png`. `candidate` is the discarded interval-list experiment;
`debug*`, `stack`, `baseline-repeat` and `lobes` contain diagnostic failures,
not accepted benchmarks. Initial controls also contain ineffective attempts
to toggle latched volume settings, excluded above. The original baseline
requires its original `r_ignoreGLErrors 1` to run past the now-fixed errors.
