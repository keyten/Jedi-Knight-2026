# Yavin1b volumetric fog investigation — 2026-11-29

Follow-up to `rend2-yavin1b-performance.md`. All game launches are hidden,
offscreen and silent, using private binaries and a private home directory.
Measurements use the RTX 2060, the high-quality BC7/half-resolution SSR preset,
and the same 1779 × 1001 effective render size. Fog quality, slice count,
temporal history, water lighting and particle media remain enabled.

## Where the time goes

GPU timers identify froxel **injection**, rather than integration, as the
expensive pass. It evaluates the medium and lighting throughout the camera's
3D volume each frame: 223 × 126 × 48 = 1,348,704 froxels in this profile.
The existing implementation already caches the static
light grid at map load and reprojects temporal history. Caching the entire
injected volume across frames would need invalidation for camera motion,
animated particles, lights, water and weather; it is not a safe unconditional
replacement for that work.

Same-run ablations at the upper waterfall and upper pool showed little benefit
from disabling the underwater sunlight path or dynamic lights. Disabling
temporal history saved about 2–3 ms, but removes temporal reconstruction and
was rejected as a quality tradeoff.

The normal injection shader also carried all diagnostic views behind a runtime
uniform. Specializing that uniform to zero lets the compiler eliminate the
diagnostic paths and shorten live intermediate state. This is the main change;
it preserves the normal-view arithmetic. `r_volumetricFogSpecialize 0` retains
the general program for reproducible A/B comparisons (default: 1).

The compute workgroup changes from 4 × 4 × 4 to 8 × 8 × 1, still 64 threads.
Adjacent lanes now share a depth slice and access nearby history/light-grid
texels and the same slice lists. Dispatch bounds and partial groups follow
the new shape. A preliminary isolated run showed a smaller gain than shader
specialization; do not attribute the entire improvement to the group shape.

## Repeated A/B result

The `accepted-abab` run alternates general / specialized / general /
specialized in one process at each camera. Both modes use the new workgroup
shape. Each phase warms for 180 frames and samples 240, discarding its first
20 samples; the table averages the two phase medians for each mode.

| Camera / GPU timer | General (ms) | Specialized (ms) | Reduction |
| --- | ---: | ---: | ---: |
| Upper waterfall, injection | 17.696 | 14.866 | 16.0% |
| Upper pool, injection | 24.212 | 20.634 | 14.8% |
| Upper waterfall, main view | 56.620 | 53.666 | 5.2% |
| Upper pool, main view | 60.700 | 57.662 | 5.0% |

These are local GPU timer results, not a guaranteed whole-frame FPS gain.
Absolute times increased as the run progressed, which is why the colder
initial reference and separate-run exploratory results are excluded from
the improvement calculation. Both A/B pairs at each camera favor
specialization. Animated water/particles prevent an exact whole-scene image
subtraction; numerical shader tests provide the arithmetic comparison.

## Diagnostics, cache and memory

Changing between normal and diagnostic mode rebuilds a bounded set of fog
programs at a frame boundary. Nonzero diagnostic modes share the general
program. Disk shader binaries are temporarily hydrated for the switch, then
released again; shader compilation is excluded from timed frame samples.
The first unseen permutation can still require driver compilation (21.2 s
in this run). Subsequent fog rebuilds took 71–236 ms, without a permanent
second set of programs. These print timings exclude the preceding cache read
and are not end-to-end frame-stall measurements.

The diagnostic overlay had a pre-existing OpenGL error: its 3D media sampler
aliased the unsigned local-volume index sampler on texture unit 13. Active
samplers of different types cannot share a unit, even when the current branch
does not sample both. The media now uses its own unit 17 in both injection
and the overlay, including the self-shadow path. The diagnostic failure was
reproduced with the pre-optimization binary.

No new volume texture or full-frame cache is allocated by this change.
Fog images are allocated at resource creation/resizing, rather than per
frame, and freed during volumetric shutdown; light-list buffers use a bounded
set of frame slots. The preceding survey accounted for about 36.8 MiB of fog
texture storage, much less than the material textures.
The initial ablation run's stable private memory was approximately 2343 MiB
(2343.68 → 2342.62 MiB across measured phases), with no progressive growth.
Startup transient memory is higher. This is evidence against a per-frame leak
in this run, not an exhaustive lifetime/leak guarantee.

The A/B run settled around 2342–2361 MiB private bytes after initial shader
compilation; later switches did not show unbounded growth. The transient
private-byte peak was 3481.7 MiB at 13:47:14, during the first uncached
general/debug shader compilation, and subsided afterward. Texture
storage remains exactly 850,218,305 bytes (all renderer textures), and water
CPU interaction buffers remain 8,910,920 bytes. Thus this change improves GPU
execution, rather than claiming another large steady-state memory reduction.

The final compute survey also records `zone_stats` / `zone_details`: tagged
engine allocations total 109.22 MiB, led by the hunk (57.37 MiB), animation
data (17.17 MiB), BSP disk image (10.45 MiB), model meshes (9.16 MiB) and BSP
runtime data (9.06 MiB). These tags exclude native C++/graphics-driver heaps
and cannot explain all process private bytes; the report does not assign
that untracked remainder to fog or claim a complete CPU heap attribution.
For scale, the final compute upper-pool phase measured 2322.98 MiB private
commit and 923.64 MiB resident working set. Private commit, resident memory,
engine tags and GPU texture storage describe different, overlapping scopes.

## Hybrid-GPU startup

During final verification, the normal executable repeatedly selected Intel
despite the preference exported by the renderer DLL. The Windows host EXE now
also exports the existing NVIDIA/AMD high-performance request, before loading
any renderer. The ordinary executable then selected the RTX 2060 and restored
131 shader-cache hits with zero startup compilations. This is a request to the
hybrid-GPU driver, consistent with its process-start selection policy;
see [NVIDIA's Optimus rendering policies](https://developer.download.nvidia.com/devzone/devcenter/gamegraphics/files/OptimusRenderingPolicies.pdf).
No system GPU settings or installed game files were changed.

The temporary `jasp.exe` filename workaround selected NVIDIA but also produced
a framebuffer error before map load. It was rejected. The final runner keeps
the ordinary executable name and can enforce `--expect-renderer NVIDIA` so an
unexpected adapter aborts before expensive shader compilation.

## Validation

* SP and MP Release renderer and client builds.
* 28 raster/compute/media shader permutations and GPU numeric checks: RGB and
  scalar extinction, history/reprojection, integration, local volumes,
  particles, noise and partial workgroups. Specialized compute agrees with
  the general raster reference and specialized raster path.
* 201 GPU phase mixtures, maximum reference error 5.96e-7.
* Final RTX compute build: all 11 camera views, live diagnostic/normal round
  trip, strict `r_ignoreGLErrors 0`, clean exit, and zero visible windows.
  Screenshots were visually checked together in
  `build/yavin1b-fog-final-survey.png`.
* Final RTX raster fallback (OpenGL 3.2), with `r_volumetricSelfShadow 1`:
  upper waterfall, live diagnostic/normal round trip, strict GL errors,
  clean exit and zero visible windows. This exercises the media sampler's
  distinct unit in the raster injection, media and diagnostic paths.

Final runtime artifacts are `build/yavin1b-fog-final-compute` and
`build/yavin1b-fog-final-raster`. These shorter correctness surveys use 30
warmup / 60 sample frames; their timings are excluded from the A/B table.
Validation runs use the isolated worktree; pre-existing local edits are
preserved separately when merging.

Focused timer data is in `rend2-volumetric-profile-2026-11-29.json`.
Raw private-run artifacts remain under `build/yavin1b-fog-*` in the original
workspace. `ablation`, `planar`, and `specialize` are exploratory measurements;
`final-abab` exposed the old diagnostic overlay error and is not a complete
accepted run. `accepted-abab-archive` contains the completed RTX A/B and two
successful diagnostic round trips. The similarly named non-archive directory,
`final-survey` and `final-survey-nv` are aborted adapter-selection checks,
excluded from measurements. `final-compat` is an aborted Intel compile/load
check, and `jasp-adapter` / `final-raster-survey` are the rejected filename
workaround; none contributes to the reported performance numbers.
