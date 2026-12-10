# River foam visual review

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
| Middle bend | Separate active patches at the rock; clear gaps around the quieter sides. |
| Middle reverse | Sparse remnants rather than a permanent outline on every edge. |
| Near water level | Fine detail stays filtered at grazing angles; no elongated bubble needles. |
| Lower outlet | A bank-driven tail with gaps and fine residual lace. |
| Upper stream | Quieter channel stays mostly clear; only local contact foam is visible. |
| Overview | Foam remains localized rather than whitening the full river. |

The final design separates stretched clumps from nearly isotropic bubbles,
uses two unequal fine scales and moving clump coverage, and varies contact
emission smoothly on the small simulation field. Large UV folds were rejected
because they made foam look like wavy fabric. Large membrane weight and
anisotropic microbubbles were rejected because they produced nets and needles.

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

## Reproduce

Use `tools/rend2/capture_river_foam.py --views river middle_bend middle_reverse
waterline outlet upper_stream overview` with its required binaries,
installation, output and variant arguments. All camera coordinates and
settings are in that runner; the installed game is read-only.

The small-field timing excludes the rest of water rendering. Scene-run
whole-frame differences include fog/shadow visibility and GPU clock variance.

## Recorded GPU timings

RTX 2060, 1280 x 720, GL 4.3; median of 30 records after discarding 10
warm-up records. Both runs preserve the same rendering settings and cameras.

| View | Field off (ms) | Field on (ms) | Water surface on (ms) |
| --- | ---: | ---: | ---: |
| river | 0.0010 | 0.0500 | 1.6335 |
| middle_bend | 0.0000 | 0.0505 | 2.3370 |
| middle_reverse | 0.0010 | 0.0510 | 2.3570 |
| waterline | 0.0010 | 0.0540 | 2.1650 |
| outlet | 0.0010 | 0.0610 | 1.9195 |
| upper_stream | 0.0010 | 0.0550 | 1.3195 |
| overview | 0.0010 | 0.0570 | 0.9535 |
