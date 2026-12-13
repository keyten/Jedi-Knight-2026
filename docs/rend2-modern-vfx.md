# Modern EFX for Jedi Academy

[In-game comparisons for the authoring controls](rendering-features/effects.md#authored-particle-motion-and-materials) · [Indexed ribbon benchmark](rendering-features/effects.md#particle-ribbon-batching).

These extensions use the SP and MP EFX schedulers and the shared Rend2 renderer. The sample PK3 contains original procedural art and new effect names. Copy it to the active game directory to try the effects.

| Switch | Default | Effect |
| --- | ---: | --- |
| `fx_modernMotion` | 0 | Use flow forces and age curves on authored primitives |
| `fx_modernWind` | `0 0 0` | World acceleration vector weighted by the primitive's wind response |
| `r_fxFlipbook` | 0 | Interpolate and warp authored sprite atlases |
| `r_fxSixWay` | 0 | Apply directional smoke masks to eligible flipbooks |
| `fx_modernWorld` | 0 | Apply authored world response and surface-specific blaster layers |
| `fx_modernTrails` | 0 | Submit connected camera-facing particle ribbons |
| `r_fxTrailBatching` | 0 | Draw each compatible additive ribbon as one indexed mesh |
| `r_fxGpuParticleRange` | 0 | Limit dispatch and draw to occupied groups in the existing GPU pool |

The controls apply live. The GPU range control uses the existing GPU particle mode on OpenGL 4.3. Each new sprite shader has a regular stage for the fallback image. The supplied EFX append no layers to stock files. With the pack installed, the surface impact hook adds a separate effect for supported surfaces while its cvar is enabled.

## 1. Flow and age curves

Niagara's [particle update modules](https://dev.epicgames.com/documentation/unreal-engine/particle-update-group-reference-for-niagara-effects-in-unreal-engine) combine a coherent velocity field, gravity and drag. The CPU implementation adds a divergence-free field, buoyancy, wind response and exponential drag to opted-in world-space particles. Bolt-relative trajectories keep their existing update formula. The three piecewise linear curves multiply the existing size, alpha and RGB channels. Use up to eight increasing age and value pairs with age normalized to 0–1.

```text
flow .8 87 46 .65
lifeSize 0 .8 .22 1 .66 1.3 1 1.6
lifeAlpha 0 .1 .15 1 .6 .85 1 0
lifeIntensity 0 1 .2 1.25 1 .75
```

The four flow fields are drag per second, turbulence strength, vertical acceleration and wind gain. Wind parsing is cached until the cvar changes. Curl evaluation happens only on particles with explicit nonzero turbulence.

## 2. Animation and material

The [Niagara Flipbook Baker](https://dev.epicgames.com/documentation/unreal-engine/niagara-flipbook-baker-quick-start-guide-in-unreal-engine) records a simulation as an atlas. The sample pack ray-integrates an evolving smoke density and stores 16 frames. In Rend2 the shader samples adjacent atlas cells, blends them in premultiplied space, and applies a bounded UV warp to the body of the sprite. Atlases use a half-texel inset. The fallback image is the normal shader stage's map. Use a single straight-alpha stage on a sprite.

```text
fxFlipbook gfx/rend2/modern_fx/smoke_atlas.tga 4 4 .065
fxSixWay gfx/rend2/modern_fx/smoke_pos.tga gfx/rend2/modern_fx/smoke_neg.tga
```

On the EFX primitive use `atlasRate 1 .16`. The first value controls playback across the particle's lifetime and the second adds stable per-particle variation. Values beyond the final frame hold that frame. Per-sprite atlas time disables batch merging for these materials. The next useful profiling target at much higher sprite counts is a vertex or instance attribute for frame time.

## 3. Directional smoke

[Unity VFX Graph's six-way lighting](https://docs.unity.cn/Packages/com.unity.visualeffectgraph%4017.4/manual/six-way-lighting.html) uses baked response maps. The sample generator integrates transmittance from six axes for each density frame and packs positive and negative XYZ into two RGB atlases. Rend2 chooses a dominant local direction from the light grid and nearby dynamic lights. It evaluates the masks in billboard space and uses the existing froxel light path for local light color and shadows when enabled. This path approximates the shape's appearance from one main light direction. Large directional variations through a cloud still favor a true volume. On fill-heavy scenes, a distance threshold for the four extra mask fetches would be the next place to measure.

## 4. Interaction

Epic's [impact data example](https://dev.epicgames.com/documentation/unreal-engine/niagara-systems-as-a-service) sends surface context with each impact. JA uses a short trace at the existing blaster impact to choose an original dust or metal effect. With `worldResponse 1.7`, a particle responds to the local movement wake and a short directional Force Push field. SP uses the actual push. MP uses the local push input and matching snapshot pose. An eight-slot ring, a short lifetime, and a range test limit the interaction work. The test command `fxpulse <distance> <radius> <strength>` stages a pulse in front of the camera.

## 5. Ribbons and GPU capacity

The [Niagara ribbon renderer](https://dev.epicgames.com/documentation/en-us/unreal-engine/niagara-renderers?application_version=4.27) connects ordered particles and can tile by distance. An EFX sprite with `trailHistory 4 280` keeps up to 12 positions and emits connected, tapered, camera-facing segments with distance-based UVs. The values are half-width in world units and maximum age in milliseconds. The subdivision budget caps submission at 192 segments per FX update. First-person sprites are excluded. The trail holds no separate state once its parent particle expires.

The existing GPU simulator already provides gravity, curl, drag and scene-depth collision for sparks, embers and dust. The new range mode records conservative expiration per block of 64 slots and dispatches and draws the same ascending slot interval after trimming empty groups at both ends. This preserves the dust blending order. Interleaved bursts can keep an interval broad through ring wrap. Depth copy, per-pixel overdraw and expensive materials remain separate costs. [Niagara scalability](https://dev.epicgames.com/documentation/en-us/unreal-engine/scalability-and-best-practices-for-niagara) discusses the tradeoffs of GPU simulation and effect budgets.

### Ribbon draw batching

[Niagara's ribbon renderer](https://dev.epicgames.com/documentation/en-us/unreal-engine/render-module-reference-for-niagara-effects-in-unreal-engine) uses ordered ribbon points and supports distance-based UVs. [Godot's particle trail mesh](https://docs.godotengine.org/en/stable/tutorials/3d/particles/trails.html) connects consecutive sections. Rend2 keeps the existing points, width, UVs, colors and per-quad triangles. Adjacent segments share a vertex pair and go through the normal indexed draw path as one world surface.

Set `fx_modernTrails 1` and `r_fxTrailBatching 1` for authored ribbons. The batching switch applies live and works on OpenGL 3.2. The optional renderer export and SP capability check preserve the old polygon submission route with older builds. Multi-pass, alpha-blended and depth-writing materials, unsupported render modes, and ribbons spanning different BSP fog volumes keep their segment draws. The existing 192-segment budget still applies. When enabled, a batched ribbon sorts as a single surface. Interactions with alpha surfaces in the same sort layer can therefore change compared with segment-by-segment sorting.

```powershell
python tools/fx/capture_trail_batches.py --native <release> --base <stock-base-dir> --out <evidence-dir>
```

The benchmark renders 24 trails, freezes their history, and alternates the switch off/on/off/on without moving the camera. It records render items and mesh counts, CPU main-pass time and GPU main-view time. It also checks the ordinary alpha-blended fallback and captures an empty control. Use `--gl32 --ordered 0` to exercise the baseline OpenGL policy with per-surface transparency sorting disabled.

Measured on Hoth3 at 960×540 on an RTX 2060, with 118 sampled frames
per mode. The segment budget admitted 192 segments from 18 of the 24
spawned ribbons. The table shows the range of medians across the two
runs in each mode.

| Main view metric | Segment draws | Ribbon draws |
| --- | ---: | ---: |
| Total draw items | 334 | 160 |
| Scene polygon submissions | 197 | 23 |
| CPU record and submit | 3.830–4.051 ms | 2.323–2.351 ms |
| GPU main view | 4.793–5.056 ms | 3.202–3.249 ms |

On the fixed ribbon region, six pixels differed by one display code,
the two repeated controls matched exactly, and the alpha fallback
matched exactly. With OpenGL 3.2 and per-surface transparency sorting
disabled, Rend2 already coalesced the original additive draws. Polygon
submissions still went from 197 to 23, while draw items stayed at 120.

## Preview in SP

### Stock explosions and steam

`zzzzz_rend2_stock_smoke.pk3` upgrades the lingering smoke in `rocket/explosion`
and `thermal/explosion`, six `volumetric` steam effects, and the mist in
`env/water_steam2` and `env/water_steam3`. It replaces the smoke sprites with
straight-alpha soot and vapor materials, each with an original 16-frame atlas
and six directional light masks. The EFX keep their existing emission counts and
timing. Other primitives stay intact, including stock sounds and the authored
layers already present in the input PK3s. The archive includes a source manifest.

Copy the PK3 to the active `base` or mod directory, start the game, run
`exec rend2_stock_smoke.cfg` in the console, then run `vid_restart`. The config
enables motion, animated atlases, directional masks, froxel particle lighting,
particle media and mode-2 media self-shadowing.
With `r_fxFlipbook 0` the materials use a still frame. Remove the archive and
restart the game to restore the input EFX. This pack overrides entire `.efx`
files by name, so a mod that changes the same files should be part of the inputs
when rebuilding it. The generator stops if it cannot identify the intended layers.

```powershell
python tools/fx/build_stock_smoke_pk3.py --base <installed-base> --baseline build/stock-smoke/qa-baseline.pk3
python tools/fx/capture_stock_smoke.py --native <release> --base <stock-base> --baseline build/stock-smoke/qa-baseline.pk3 --pack build/stock-smoke/zzzzz_rend2_stock_smoke.pk3 --out build/stock-smoke/review
```

Add `--stock-only` to the build if the inputs should come exclusively from the
four retail archives. The optional baseline is for local verification. The
capture helper exercises the normal EFX scheduler on Hoth3 and freezes 12
concurrent instances per workload to compare rendering costs under a fixed load.

See [in-game comparisons and lighting behavior](rendering-features/effects.md#animated-explosion-smoke-and-steam)
for both explosions and a stock Hoth3 steam emitter. Six-way masks shade the
billboards. A `volumetricMedia` block adds separate fog-grid density for both
explosions and all eight steam effects. The pack retains any authored density
blocks and supplies the rocket block when built from retail archives alone. The
media self-shadow pass attenuates direct light along its path through the density.

For spotlight validation, use `capture_stock_smoke_rays.py` with the same
`--native` and `--base` inputs. Pass the previous sprite pack as `--before` and
the current PK3 as `--pack`. The harness checks density upload and captures
four matched states with FX density and media self-shadowing switched separately.
`--quick` runs the visual checks without a timing pass or a previous pack.

### Sample effects

With the included test pack in the active game directory, use the following commands on a loaded map.

```text
developer 1
fx_modernMotion 1
r_fxFlipbook 1
fxplay rend2/modern_smoke 126 93
fxstep 96
fxcurve size "0 1 .1 1.8 1 1"
fxcurve size reset
fx_freeze 0
```

The optional nonzero seed isolates the RNG used for the immediate and scheduled primitive spawn. It does not reset existing live effects or scene animations. `fxstep` freezes CPU FX time and advances it by the requested 1–100 ms once. `fxcurve` overrides an age curve live on modern particles started with a seed. Use `rend2/modern_light` to compare the same smoke next to an authored light.

## Reproduce the visual checks and timings

Generate the pack with Pillow, build SP Release, and point the capture helper at a stock-only base directory and the Release binaries.

```powershell
python tools/fx/build_modern_fx_pk3.py tools/fx/zz_modern_vfx_sample.pk3
python tools/fx/capture_modern_fx.py --native <release> --base <stock-base-dir> --pack tools/fx/zz_modern_vfx_sample.pk3 --out <evidence-dir> --stage atlas
```

Run `motion`, `atlas`, `light`, `world`, `trail`, `gpu` and `preview` sequentially. The helper launches a hidden SP window with audio disabled, uses an isolated home, and captures on/off/off-repeat frames. Review the images alongside `profile.json`, which separates CPU main-pass submission, GPU main view and the FX-upgrade GPU timer. Main-pass timings include map work and frame-to-frame variation. The dedicated GPU timer includes the depth copy used by GPU particles.

### Recorded SP run

Hoth3, stock PK3s plus the sample pack, 960x540, RTX 2060. Each column
lists the medians for off / on / off repeat in milliseconds. Each control
contains 56 timing records. The figures are for this fixture and include
normal map rendering.

| Isolated control | CPU main pass | GPU main view |
| --- | ---: | ---: |
| Motion and curves | 2.179 / 2.180 / 1.948 | 3.428 / 3.498 / 3.187 |
| Flipbook | 2.198 / 2.217 / 2.065 | 3.529 / 3.580 / 3.444 |
| Six-way masks | 2.704 / 2.625 / 2.702 | 4.597 / 4.476 / 4.503 |
| World pulse | 2.037 / 2.145 / 2.225 | 3.417 / 3.365 / 3.492 |
| Trail | 2.281 / 2.372 / 1.979 | 3.334 / 3.422 / 3.002 |
| GPU pool range | 2.200 / 2.059 / 2.029 | 3.391 / 3.148 / 3.126 |
| Preview curve | 2.119 / 1.992 / 1.990 | 3.414 / 3.507 / 3.290 |

The specific GPU FX pass was 0.0905 / 0.0630 / 0.0860 ms around the
small metal impact. Its two unchanged controls bound a 27–30% reduction
for the measured pass in this scene.
The ribbon submits a polygon per segment and shows the largest observed
increase in CPU submission relative to both controls. A packed ribbon draw
would be the next optimization to try under many concurrent trails.
