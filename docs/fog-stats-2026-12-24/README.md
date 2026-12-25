# Froxel fog work counters, 2026-12-24

`r_vfogStats` prints one frame of counters (cells, 8x8 blocks, depth, particles, lights). It is CPU
work on data the frame already has: no fog shader or pass changes. The frame that runs it stalls on
readbacks, do not time it. `tools/rend2/profile_fog_stats.py` runs it next to live GPU ablations.

RTX 2060 laptop at about 1005 MHz (thermal limit), player config, 160x90x48 grid (that of 1280x720),
640x360 render target, median of 30 frames. Frames below full clock are dropped, using the constant
work of the integration pass. Repeated references of one view differ by up to about 12%.

| View | Inject ms | without lights | Medium cells | Behind depth (2 slice margin) | Active blocks' cells | Light refs/cell |
|---|---|---|---|---|---|---|
| yavin1b spawn | 33.5-34.5 | 18.2 | 98% | 25% | 75% | 1.5 |
| yavin1b spawn_back | 29.4-32.9 | 15.6 | 98% | 28% | 72% | 1.1 |
| yavin1b lower_fall | 24.5-27.3 | 11.9 | 97% | 28% | 72% | 1.1 |
| yavin1b river | 32.1 | 15.7 | 100% | 37% | 63% | 1.0 |
| yavin1b upper_pool | 45.3-47.5 | 16.9 | 100% | 46% | 54% | 3.7-5.2 |
| hoth2 yard | 124.7-125.0 | 6.8 | 97% | 36% | 64% | 27.7 |
| hoth2 yard_back | 108.2-108.7 | 6.7 | 99% | 54% | 46% | 25.5 |
| taspir1 gate | 96.4-96.9 | 10.2 | 100% | 29% | 71% | 29.4 |
| vjun3 roof | 44.6 | 6.8 | 0% | 47% | 0% | 10.9 |

- Particles: per-block lists would remove 94-99% of the density tests, but switching the particles
  off saves at most about 10% of the injection on yavin1b.
- Sprite light field (`r_particleLighting`): lights every cell, medium or not. vjun3 builds the whole
  volume only for it. t3_hevil: 74.2 ms with it, 17.3 ms without (same camera, height fog off).
- Empty volume: t3_hevil spent 5.6 ms in a view with no medium and no sprite field.
- Height fog off on yavin1b: 0.3-10% medium cells still cost 6.5-20 ms.
- CPU emitter extraction: hoth2 took a steady 80-170 ms wherever its animated materials
  (`ion_nut`, `dark_dust`) were in range. An earlier note here called the 73-96 ms reading a spike: wrong.
- The `*-lights.json` breakdown of hoth2 ran at an unstable clock: use it only as a rough guide.
- kor2 and academy1 views build no volume.

## 2026-12-25: work that no pixel reads, CPU emitters, lamps

Same machine and settings. The clock moves with the temperature, so compare only neighbouring runs;
percentages use the constant media pass as the clock.

**Block lists** (`r_volumetricFogBlocks 1`, default; 0 = every block, 2 = also under reflected fog).
Blocks behind the depth buffer skip lamps and emission, blocks without sprites skip the sprite light.
`r_vfogBlockVerify` compares the volumes of one frame made both ways: no differing value on hoth2, yavin1b,
taspir1, t3_hevil and t1_rail (8 fixture beams active), standing and turning.

| View | Inject, all blocks | Inject, lists | Change |
|---|---|---|---|
| hoth2 yard | 111 ms | 87-88 ms | -20% |
| hoth2 yard_back | 93 ms | 60 ms | -35% |
| yavin1b spawn, spawn_back, lower_fall, river | 18-23 ms | 16-22 ms | -6 to -13% |
| yavin1b upper_pool | 34-35 ms | 24 ms | -30% |
| vjun3 roof | 327 ms (300 MHz) | 186 ms (300 MHz) | -43% |
| taspir1 gate | 93 ms | 77 ms | -8 to -17% |
| t3_hevil hall | - | - | none expected (all blocks are lit), readings too noisy |

The two hoth2 rows and taspir1 are from a hot GPU, the yavin1b rows from a cooler one.
The lists cost 0.1-0.2 ms.

**CPU emitters.** Unchanged stages are kept, the others are sampled on the worker threads and summed in
the serial order. The lights are identical byte for byte. hoth2 yard: 169 -> 32 ms (average of 20
frames, both ways in one run). Small sets (1-10 ms) gain little or nothing.

**Where the lamp time goes**, hoth2 yard, about 23 lamps per lit cell, 14.2 million lamp visits:

| Step | ms of 48.5 |
|---|---|
| everything but lamps | 3.7 |
| cluster lists | 2.8 |
| lamp records | 3.7 |
| range test | 2.6 |
| solid angle | 5.4 |
| phase and geometry of 1 tap | 6.5 |
| the other 3 taps | 12.2 |
| shadows of 4 taps | 11.8 |

- The cost is the number of lamps times four taps. No single step is out of line.
- Copying the lamp buffers to GPU-only storage changes nothing. The media self-shadow and
  `r_volumetricFogRectLOD` do not matter in this view either.
- yavin1b river: lamps are 5.8 of 14.5 ms, and about 2.4 of those are left with every lamp skipped (the second
  medium sample at the cell center and the lists).
- taspir1 has the same shape, but its clock drifted too much for a table.

Not implemented, all change the picture a little (upper bounds from the table):

1. One tap for lamps that look small from the cell, also for shadowed ones: up to -20 ms. RectLOD does this
   only for lamps without shadows.
2. Lamps that do not move or animate into a world-space light field, refreshed rarely: most of the 45 ms. an L2 light field
   exists (`u_FogL2Field`), the material emitters are not in it.
3. Half of the cells per frame with reprojection for the lamps: about -22 ms, ghosting risk on moving lamps.

`profile_fog_stats.py --lamps` needs a `volumetric_inject.glsl` with ablation branches in `--glsl` and a
renderer that passes the `tmp_fog` cvar to `u_ShadowDebug.z`; neither is in the tree. `--blocks`,
`--block-images`, `--verify` and the cvar phases of `--lamps` work as they are.
