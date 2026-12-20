# rooms5 SH1 calibration and ObjectDirect campaign

## Inputs and scope

Start from 75785e76d and the full-v2 rooms5 campaign. Manifest SHA-256
`23b01c72eb4de7364e1b95a83b4127cfaca6d6f304cd47ece5efad6509c12599`.
The generator checks the mounted BSP, exported scene, grid metadata, positions,
coefficients, materials and SH1 payload. The archive includes the manifest,
original scene files, v2 grid, SH1, OD02 and per-map receipts. See
[files and hashes](od-campaign.csv) and [SP measurements](od-sp.csv).
The 343 entries passed ZIP CRC checks. This particular archive is 1,052,151,709
bytes, SHA-256 `6b1c21bad5c18c71146d611c93731d32d6ec7f11cdee1fecfe517f4f3011df79`.
Timings and archive metadata vary across runs. Compare layer hashes.

## Calibration

The 08E layer is the original comparator. PRE is the subsequent motion repair.
The former holdout (+2.125, −1.625, +1.375) is now calibration data. We replay
its saved errors before fitting. The sparse LP changes the non-disk component
of 307 shared SH vertices, retaining their chromatic and angular proportions.
Constraints use the actual visible weights, including mixed levels, CPU probes
and recorded SP stencils. Disk visibility, placement and topology stay fixed.
The solver tries neighbour constraints and progressively larger vertex bounds
when needed. Packaging rejects outstanding DC regressions on the calibration set.
Tolerance is 1e-6 in scene units.

* 2,777 points with original and PRE values, 145 regressions against 08E before,
  zero after and no losses. Across 2,778 PRE/current pairs, 158 improved and
  zero worsened. Mean absolute DC error 0.003918 → 0.003835, p50 0.001724 →
  0.001634, p95 0.015429 and maximum 0.358011 unchanged. CPU motion audit
  against v2 found zero peaks and zero regressions.
* Separate jittered points (seed 451 per map, uniform ±6 on each axis, excluding
  training and calibration positions) never enter the LP. These measure local
  generalization around problem areas. 2,748 paired of 2,781 valid positions,
  77 better, 76 worse, 2,595 within tolerance versus PRE. DC MAE 0.0155573 →
  0.0155597, p50 0.003107 → 0.003102, p95 0.078963, max 1.560819.
  Largest increase 0.013068. Mean max-channel error 0.017876 → 0.017881,
  mean max six-direction error 0.051716 → 0.051723. This does not establish
  improvement outside the corrected probes. The reference here is the scene
  tracer with its bake quadrature. The SP comparison uses dense disk references.

## ObjectDirect

OD02 still splits one emitter. Use a nonzero directional source first, then
the designated pilot if available, shadow-enabled object spots by cone-weighted
candela and finally object rectangles by luminance times area, with stable IDs.
There are 18 suns, 2 moons, 6 spots and 8 rectangles. t3_rift has zero sampled
sun contribution and uses a rectangle. Residual = corrected full SH − isolated
direct. The builder checked all 8,855,262 base + 313,434 adaptive nodes, including
relocated samples, and reevaluated 7,548 direct samples in separate batches.
Max scaled reconstruction error 3.91e-7. Total OD02 1,980,447,584 bytes.
Largest file t1_rail 198,341,624 bytes. Resident residual payload is 108 bytes
per node, plus the transient file at load. Calibration and OD generation took
1,250 s and 237 s summed over map jobs, excluding exploratory builds.

Set latched r_lightSceneObjectDirectCampaign 1 for the 192 MiB file cap,
moon and rectangle support. Default 0 retains the 128 MiB cap and old source
rules. Explicitly enable LightScene/grid, GridRefine, GridSparseLevels,
ObjectDirect and ObjectDirectAdaptive as in grid_09b_sp.settings("od2").
No dependency is switched on by the renderer. Rectangles reuse integrated
baked visibility and approximate per-pixel cosine with four weighted directions.
They have no dynamic occluder test. Spots need a projected slot and directionals
need matching cascade coverage. Full SH remains available for fallback.
The separate sparse spot pair pilot stays off in these tests. To roll back,
disable ObjectDirect and ObjectDirectCampaign, restore the previous matched
loose SH1 set and restart. No installed data or profiles were replaced.

## Measurements

Hidden SP only, SW_HIDE at creation, private stock assets and home per case,
hiddenWindow and offscreenPresent 1, fullscreen and GridGuard 0. Each map
loaded its expected SH1 and OD02 and reported the matching source and count.
17,101 residual traces verify the CPU path. This does not prove every pixel
used projected visibility. Across 18,910 probes including 7,032 route samples,
17,095 paired with historical 08E SP, 6 gained, 0 lost, 1,809 unavailable.
Paired DC MAE 0.022115 → 0.013461, 54 peaks → 0. The raw CSV has 2,993 better
and one worse. On t3_hevil (−1376.5, −224.5, 1176), the earlier capture was
64 frames sooner and GridSum support changed from 0.984619 to 0.996155.
Replaying 08E with the same warmup gives the identical signed error −0.00092224
on both layers and 42 better, zero worse across 698 pairs.

48 timed frames per map, 59,856 queries, 2,544 refined. GridCpu sums per frame
exclude tracing. Main View is GPU time for that pass. The 24 stormtroopers on
t3_hevil were checked in six trace frames per run. These production positions
missed refinement throughout (5,337 queries/run). ABBA order, 128 frames/run,
then one OD02 run. Values are p50 / p95.

| Layer | grid CPU µs/frame | Main View ms |
| --- | ---: | ---: |
| 08E | 511 / 581 | 1.620 / 1.682 |
| enlarged | 419 / 645 | 1.622 / 1.687 |
| enlarged + OD02 | 433 / 560 | 1.664 / 1.725 |

SH1 grew from 117,415,928 to 189,842,253 bytes. Native replay isolates
refine() with recorded blocked endpoints, 64 hot iterations per position,
excluding file IO, BSP traces and OD02. Of 13,975 queries, 12,648 hit on
both layers and 13,456 on the enlarged one. On common hits p50 rose from
0.561 to 0.708 µs and p95 from 1.681 to 1.978 µs. The extra CPU cost is
measurable. Neither benchmark estimates worst-case frame time for 24 actors
inside fine penumbra cells. Campaign measurements preceded integration with
6ad500ec7. Both renderers and executables were rebuilt afterwards. A post-integration SP run loaded OD02 on t3_hevil,
t3_stamp, t1_rail and t2_rogue, including all four emitter types.

## Reproduction

Use fresh output directories, the existing rooms5 Python dependencies plus
SciPy and ModernGL, the stock game assets read-only and a private SP game DLL
in build/msvc/Release. PRE and OLD refer to the archived worktrees.
The tests use the existing sun-fixture generated by the sun-area workflow.

```powershell
cmake -S . -B build/msvc -G "Visual Studio 16 2019" -A x64
cmake --build build/msvc --config Release --target rdsp-rend2_x86_64 rd-rend2_x86_64 openjk_sp.x86_64 openjk.x86_64 rend2_grid_fixture --parallel 3
$bin="build/msvc/Release"
$root="C:/Users/Keyten/Desktop/projects/OpenJK-rend2/build/relighting/rooms5"
$pre="../../sh-peaks/OpenJK-rend2/build/patch"
$old="../../sh-full/OpenJK-rend2/build/campaign"
$maps=(Import-Csv docs/grid-motion/full-maps.csv).map
$env:OPENBLAS_NUM_THREADS=1
$env:OMP_NUM_THREADS=1
python -m projects.relighting.grid_calibration --source $pre --original $old --root $root --sp "$pre/../sp" --dense "$pre/../dense" --fixture "$bin/rend2_grid_fixture.exe" --output build/release --workers 4 --maps @maps
python -m projects.relighting.object_campaign --root $root --source build/release --output build/split --workers 2 --maps @maps
python -m projects.relighting.object_package $root build/release build/split build/handoff
foreach ($i in 0,7,14,21,28) {
  $batch=$maps[$i..([Math]::Min(33,$i+6))]
  python -m tools.rend2.campaign_profile build/release build/release $bin build/sp "od$i" --maps @batch --od build/split
}
python -m tools.rend2.campaign_profile build/release build/release $bin build/sp integrated --maps t3_hevil t3_stamp t1_rail t2_rogue --od build/split
foreach ($case in 'small1','big1','big2','small2','split1') {
  $src=if ($case.StartsWith('small')) {$old} else {'build/release'}
  $extra=if ($case -eq 'split1') {@('--od','build/split')} else {@()}
  python -m tools.rend2.campaign_profile $src build/release $bin build/sp $case --maps t3_hevil --crowd @extra
}
python -m tools.rend2.campaign_profile $old build/release $bin build/sp timing --maps t3_hevil
python -m tools.rend2.campaign_profile_report build/sp "$pre/.." build/release build/split build/sp.csv
python -m tools.rend2.campaign_profile_report build/sp "$pre/.." build/release build/split build/sp.csv --crowd
foreach ($name in $maps) {
  foreach ($src in $old,'build/release') {
    & "$bin/rend2_grid_fixture.exe" "$src/maps/$name/lighting" "build/release/$name/replay.txt" bench
  }
}
python -m unittest projects.relighting.test_campaign_od projects.relighting.test_object_direct projects.relighting.test_motion_repair projects.relighting.test_full_grid projects.relighting.test_adaptive projects.relighting.test_adaptive_sun projects.relighting.test_sh_campaign tools.rend2.test_sun_crowd tools.rend2.test_sun_area tools.rend2.test_sun_report
& "$bin/rend2_grid_fixture.exe" build/sun-fixture edge
```

The delivered build reused byte-identical trial files and rechecked eight
updated maps in the fresh session. The report matches receipts by hash.
Bench columns are hit count, average µs and checksum. 56 Python tests and the
native edge fixture passed after integration.
