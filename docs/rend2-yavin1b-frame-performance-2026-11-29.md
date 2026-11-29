# Yavin1b frame profiling follow-up — 2026-11-29

Baseline: `438ae1c12`, following the volumetric investigation in
`rend2-volumetric-performance-2026-11-29.md`. Runs use private binaries/home,
hidden offscreen presentation, disabled audio, strict GL errors and an
explicit NVIDIA renderer check. Effective render size is 1779 × 1001.
Texture compression and SSR settings match the preceding high-quality
profile: BC7, full material resolution, SSR quality 2 and half-resolution
reflection tracing. SSGI retains its existing preset 1 (half resolution,
two denoise passes). No visual-quality setting is reduced by this change.

## Where GPU time goes

Fresh unchanged-binary reference (`build/yavin2-baseline`), medians in ms:

| View | Main view | Fog injection | Water total | SSGI denoise | Sky portal |
| --- | ---: | ---: | ---: | ---: | ---: |
| Spawn yaw 90 | 24.714 | 7.319 | 0.781 | 1.847 | 2.118 |
| Upper waterfall | 24.085 | 7.293 | 1.244 | 2.095 | 2.587 |
| River | 32.585 | 9.802 | 7.118 | 2.495 | 2.332 |
| Upper pool | 28.097 | 10.879 | 1.941 | 2.513 | 2.287 |

These timers overlap: the main-view timer includes fog, water and SSGI;
water shading / reflection-prepass timers are children of water total. The
sky-portal view is separate. Do not sum all timer labels as independent work
or treat the main-view timer as an entire presented frame.

Fog injection remains the largest individual pass. Near the river, water
shading costs 5.196 ms and its reflection prepass 1.715 ms. These remain
important bottlenecks after the preceding fog optimization. SSGI filtering
is a smaller but repeatable target: it costs substantially more than SSGI
ray tracing and repeats the same geometry work within a frame.

## Current-frame SSGI geometry cache

The original 5 × 5 a-trous filter rechecks receiver validity, reads geometry
attachments and decodes the normal for every tap in every pass (up to 26
geometry evaluations per output pixel per pass, counting the center).

The new guide pass evaluates receiver validity / normal / depth once at
trace resolution. It stores world-space normal.xyz and positive view depth
in RGBA32F; depth zero marks a nonreceiver. Every denoise pass reads this
guide instead of repeating the geometry work. The plane, normal and luma
weights, 25 taps, spacing, trace resolution and temporal GI remain unchanged.
The cache is rebuilt for every view every frame; camera, geometry and material
changes do not require a cross-frame invalidation policy.

`r_ssgiDenoiseCache 1` is the default. Setting it to 0 selects the original
filter live, without rebuilding shaders. Both paths share the same images
and GI input; the unused guide remains allocated to allow live comparisons.

The guide adds exactly 7,134,240 bytes (6.804 MiB) at 890 × 501, bringing all
renderer texture storage from 850,218,305 to 857,352,545 bytes. It is allocated
with SSGI resources and reused, rather than allocated per frame. FP32 avoids
introducing the normal/depth quantization of the existing half-float temporal
geometry buffer. At full trace resolution the additional storage is
`width * height * 16` bytes; with SSGI disabled no guide is allocated.

The `SSGI denoise` GPU timer includes guide construction as well as filtering.
Thus the measurements include the cost of producing the cache.

## Measurements and validation

The first same-process ABAB run (`build/yavin2-ssgi-abab`) confirms the filter
gain, but also contains large whole-frame outliers as the GPU warms to 86 °C.
A shorter repeated ABBA protocol and GPU clock/temperature telemetry are used
to check the result separately. No guaranteed FPS gain is inferred from a
single subpass or from the cold initial view.

The balanced run uses three ABBA groups per view: 30 warmup frames and 100
sample frames per phase, with the first 20 timer samples discarded. Values
below average the six phase medians of each mode. Guide construction is
included.

| View / timer | Reference (ms) | Cached (ms) | Reduction |
| --- | ---: | ---: | ---: |
| River, SSGI denoise | 2.608 | 0.789 | 69.7% |
| Upper pool, SSGI denoise | 3.450 | 1.016 | 70.6% |
| River, main view | 33.179 | 31.003 | 6.6% |
| Upper pool, main view | 36.255 | 34.591 | 4.6% |

Telemetry records 76–87 °C and SM clocks of 1005–1665 MHz during the timed
window; software thermal slowdown is active in 71 of 150 telemetry samples
(including load/startup). The unchanged fog timer differs by -2.1% / +1.5%
between cached and reference mode at these views. The subpass gain is strong;
whole-view numbers retain clock/thermal uncertainty. These are local GPU
measurements, not a promised presented FPS increase.

Full-resolution check (`ssgi-full`, upper pool): SSGI quality 3, explicit
full-resolution trace and four denoise passes, two ABBA groups with the same
30/100 frame protocol. Denoise improves **11.853 → 6.286 ms (47.0%)** and main
view **49.499 → 43.992 ms (11.1%)**. The unchanged fog timer is 13.748 →
13.703 ms (0.3% difference); the 5.57 ms filter saving closely matches the
5.51 ms main-view saving. This heavier profile is separate from the default
profile above. Its guide costs 28,492,464 bytes (27.173 MiB).

## Avoid work for inactive particle lighting

The injection builds the incident-light field throughout the froxel grid
when its image exists. Generic sprites sample that field only with positive
`r_particleLightingMix`; debug views 1–4 can sample it independently.
Previously zero mix still incurred all field calculations with
`r_particleLighting 1`. The new gate skips field construction at zero mix,
while retaining the diagnostic override and the original enabled behavior.
The main profile has `r_particleLighting 0`, so this conditional fix is
separate from the SSGI improvement and contributes no gain to that table.

An explicit `r_particleLighting 1` runtime control (`particle-enabled`)
measured injection 11.679 ms at zero mix, 16.184 ms with diagnostic 1 forcing
the field, then 11.770 ms after restoring diagnostic 0. The diagnostic image
shows a populated light field, and returning to the regular view works.
These are diagnostic controls, rather than an unchanged-quality default
before/after FPS claim. The image remains allocated for live re-enabling.

## CPU-side wall-time cross-check

The final survey also enables `com_speeds 1`. Median wall counters for
spawn / river / upper pool are: all 31 / 39.5 / 35 ms, render frontend
20 / 14.5 / 24 ms, remaining client 10.5 / 24.5 / 10.5 ms, backend 1 ms,
and game VM / server 0 ms at millisecond granularity. These instrumented
wall counters can include driver synchronization and logging overhead.
They provide coarse context; CPU function-level attribution requires a
separate sampling trace. The GPU timers above provide the pass attribution
used for this optimization.

* SP and MP Release renderer builds.
* Hidden GL 3.2 GPU regression compares the cached production shader with
  the original shader at `438ae1c12`: 24 comparisons, four filter spacings,
  full/half resolution, odd dimensions, viewport offsets, rotated camera,
  HDR input, normal/depth seams, invalid receivers, sky and viewmodel depths.
  Observed maximum output difference on RTX 2060: **0.0**.
* 28 volumetric shader permutations / existing numerical regressions, plus
  targeted scalar/RGB checks that disabling the particle field preserves
  fog source, dynamic scattering, RGB extinction and analytic tail, leaving
  a sentinel-filled inactive field target untouched.
* Final build: all 11 views with strict GL errors, clean exit, no visible
  windows and sound disabled. Full-resolution/four-pass and particle-debug
  controls also exit cleanly. SP and MP builds include the final gate fix.
  The final screenshots were visually reviewed together in
  `build/yavin2-final-views.png`.

Raw logs, manifests, screenshots, memory snapshots and timers are under
`build/yavin2-*` in the original workspace. Focused results are in
`rend2-yavin1b-frame-profile-2026-11-29.json`. The first `particle-controls`
run omitted the latched field enable and did not exercise the new gate;
it is excluded and replaced by `particle-enabled`. Validation runs use
the isolated worktree; pre-existing local edits are preserved when merging.
