# River foam visual review

**Review status: rejected.** The captures below record the previous implementation,
not an accepted visual target. See the updated
[river reference analysis](rend2-river-foam-references.md) for the diagnosis and
revised acceptance criteria.

The visual target is the attached fast rocky-stream reference: localized dense
foam at impacts, broken downstream clumps, fine bubbles, clear gaps and weak
plant/character disturbance. The comparison concerns foam structure and
placement in the stock map's geometry and lighting.

## Checked views

Seven stock yavin1b cameras were inspected at 1280 x 720 in a silent hidden
GL 4.3 runtime. Each camera also has a later capture after 80 timer frames.
No GL errors or visible windows were reported. The GL 3.2 production-shader
regression includes surface permutations, quiet banks, solid contacts, bends,
vegetation, local aeration, transport and decay. SP and MP Release builds pass.

| View | Visual decision |
| --- | --- |
| Waterfall landing | Dense near the column, with an attached footprint, fine porous detail and broken tails. |
| Middle bend | Local streaks follow the two sides of the rock, with clear gaps around quieter sides. |
| Middle reverse | Sparse remnants rather than a permanent outline on every edge. |
| Near water level | Fine detail stays filtered at grazing angles; no elongated bubble needles. |
| Lower outlet | A bank-driven tail with gaps and fine residual lace. |
| Upper stream | Quieter channel stays mostly clear; only local contact foam is visible. |
| Overview | Foam remains localized rather than whitening the full river. |

The final direction revision uses a cached channel guide and four blended
local orientations, shared with the scalar field transport. Concentration
controls smaller porous white clumps; fine detail supplies pores and weak
remnants. The previous body-wide diagonal clump orientation, connected net
coverage, and an intermediate hard-edged white-paint variant were rejected.

The waterfall has the strongest foam; ordinary downstream contacts stay
sparse. The reference guides placement and breakup, not a claim to reproduce
its long-exposure photography or change the stock map's water optics and
geometry. Detailed source research and routing limits are in the
[direction analysis](rend2-river-foam-direction.md).

## Captures

### Waterfall landing

![Waterfall landing](rend2-river-foam-captures/river.jpg)

[Same camera later](rend2-river-foam-captures/river-later.jpg)

### Middle bend

![Middle bend](rend2-river-foam-captures/middle_bend.jpg)

[Same camera later](rend2-river-foam-captures/middle_bend-later.jpg)

### Middle reverse

![Middle reverse](rend2-river-foam-captures/middle_reverse.jpg)

### Near water level

![Near water level](rend2-river-foam-captures/waterline.jpg)

### Lower outlet

![Lower outlet](rend2-river-foam-captures/outlet.jpg)

[Same camera later](rend2-river-foam-captures/outlet-later.jpg)

### Upper stream

![Upper stream](rend2-river-foam-captures/upper_stream.jpg)

### Overview

![Overview](rend2-river-foam-captures/overview.jpg)

## Direction diagnostics and previous version

The arrows visualize the cached local velocities, not the final foam material.
They verify that the channel turns and the rock splits the current.

[Waterfall flow arrows](rend2-river-foam-captures/river-flow.jpg) В·
[Rock flow arrows](rend2-river-foam-captures/middle_bend-flow.jpg) В·
[Outlet flow arrows](rend2-river-foam-captures/outlet-flow.jpg)

[Previous waterfall foam](rend2-river-foam-captures/river-before-direction.jpg) В·
[Previous rock foam](rend2-river-foam-captures/middle_bend-before-direction.jpg)

## Reproduce

Use `tools/rend2/capture_river_foam.py --views river middle_bend middle_reverse
waterline outlet upper_stream overview` with its required binaries,
installation, output and variant arguments. All camera coordinates and
settings are in that runner; the installed game is read-only. Add
`--flow-arrows` for the local directions, or `--movement` for the wading path.

The small-field timing excludes the rest of water rendering. Scene-run
whole-frame differences include fog/shadow visibility and GPU clock variance.

## Recorded GPU timings

RTX 2060, 1280 x 720, GL 4.3; median of 30 records after discarding 10
warm-up records. The previous commit (`600a2c896`) and current build ran
sequentially with the same cameras and rendering settings, both with river
foam enabled. Both runs exited cleanly with no visible windows or GL errors.
The final run also exercised wading with `r_waterInteraction 0`.

| View | Previous water (ms) | Current water (ms) | Difference (ms) | Current foam field (ms) |
| --- | ---: | ---: | ---: | ---: |
| river | 1.8805 | 2.0040 | +0.1235 | 0.0480 |
| middle_bend | 2.3155 | 2.4195 | +0.1040 | 0.0490 |
| middle_reverse | 2.4015 | 2.3940 | -0.0075 | 0.0490 |
| waterline | 2.0625 | 2.0325 | -0.0300 | 0.0490 |
| outlet | 1.6850 | 1.5445 | -0.1405 | 0.0490 |
| upper_stream | 1.2840 | 1.1825 | -0.1015 | 0.0480 |
| overview | 0.9170 | 0.8455 | -0.0715 | 0.0490 |

The river and middle-bend views show approximately 0.10вЂ“0.12 ms additional
water draw time. Negative differences in other views are **not evidence of a
speedup**: GPU clocks, shader/cache warm-up, fog and shadow work vary across
separate process runs. This is not a controlled whole-frame FPS guarantee.
The new directional lookup has seven additional texture reads; the geometric
routing adds no per-frame CPU work, GPU memory, draw or simulation pass.
The small field remains around 0.05 ms. Raw medians, sample counts and hidden
launch status are preserved in
[direction timing records](rend2-river-foam-direction-timings.json).
