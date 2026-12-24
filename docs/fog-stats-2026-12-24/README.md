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
- CPU emitter extraction: hoth2 median 4.8 ms of 21 readings. One early reading of 73-96 ms was a spike.
- The `*-lights.json` breakdown of hoth2 ran at an unstable clock: use it only as a rough guide.
- kor2 and academy1 views build no volume.
