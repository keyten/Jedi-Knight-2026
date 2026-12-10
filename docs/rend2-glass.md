# Glass optics

Optional glass optics use the transparent draw queue and Rend2's existing cubemap probes. Clear glass blends Fresnel reflection over the current scene. Frosted glass filters the background. Curved glass uses a small per-pixel refraction offset with foreground depth rejection.

Set `r_glassSurface 1`, then `vid_restart`. Default is 0. `r_glassMinCoverage 0.25` controls the minimum projected surface bounds as a fraction of the view and changes immediately. Supported stock materials include common clear/frosted glass and the Hoth infirmary glass tubes and bacta tanks. Custom security overlays retain their authored stages.

The threshold uses projected bounds, clipped against the near plane and viewport. It is an estimate of screen coverage. Clear glass needs no scene copy. Frosted and curved surfaces allocate copy targets on demand and copy only their projected rectangle plus a 16-pixel sampling margin, immediately before the sorted transparent draw. Off-screen probe captures and portal views use the original materials.

## Flat window on Hoth 3

The existing flat medical-room window uses `textures/common/env_glass`. The fixed camera is `fxcam 4180 -2272 542 180`, captured at 1280x720 in hidden single-player runs. Before and after use separate renderer launches with `r_glassSurface 0` and 1 respectively. Both use the default `r_glassMinCoverage 0.25`, fixed shader time and exposure, and `r_cubeMapping 0` to show the authored environment-map fallback.

![Before, Hoth 3 flat window](rendering-gallery/materials/glass-hoth3-window-before.png)

![After, Hoth 3 flat window](rendering-gallery/materials/glass-hoth3-window-after.png)

The new glass reduces the broad bright environment-map overlay while retaining the view of the room and its frame. The difference is confined to x=101..1177, y=141..578 of the 1280x720 frame. This comparison exercises clear-glass blending, which requires no scene-color copy.

The capture exposed a bounds issue on ordinary unmerged BSP faces. Their populated vertex positions now supply the coverage bounds. Merged VBO surfaces continue to use their existing culling bounds. This makes the coverage threshold work for both map windows and model glass.

## Hoth 3 comparison

Captured on the map's existing bacta tank, without adding geometry. Both images use the same fixed camera, exposure and shader time. Game simulation and FX are paused. The existing liquid and bubbles remain part of the map.

Near camera uses `fxcam 3334 760 90 90`.

![Before, Hoth 3 near](rendering-gallery/materials/glass-hoth3-near-before.png)

![After, Hoth 3 near](rendering-gallery/materials/glass-hoth3-near-after.png)

The changed pixels are confined to x=372..907 of the 1280x720 frame. The new surface reveals more of the room through the tank and applies a curved refraction offset.

Far camera uses `fxcam 3334 620 90 90`.

![Before, Hoth 3 far](rendering-gallery/materials/glass-hoth3-far-before.png)

![After, Hoth 3 far](rendering-gallery/materials/glass-hoth3-far-after.png)

The far images are pixel-identical. The default coverage threshold retains the original material at this distance.

## GPU measurement

Measured 10 December 2026 on NVIDIA GeForce RTX 2060, 1280x720, HDR, no MSAA, `r_cubeMapping 0`, default 25% glass coverage threshold. GPU timestamp queries are exposed through `r_speeds 100`. Each camera ran before/after/before/after, with warm-up before each 90-sample block. The baseline uses `r_glassMinCoverage 1` to keep the original stages, and the candidate uses 0.25 with the same loaded renderer.

| View | New glass pass, median | p95 | Scene copy within pass, median |
| --- | --- | --- | --- |
| Near, first enabled block | 0.101 ms | 0.104 ms | 0.054 ms |
| Near, second enabled block | 0.102 ms | 0.104 ms | 0.054 ms |
| Far, both enabled blocks | No glass draws | No glass draws | No copies |

The **Glass optics** timer encloses the scene copy, bindings and glass draw. **Glass scene copy** is nested inside it, so the two values must not be added. These values measure the full new pass. The net frame cost also depends on the original stages it replaces.

Total Main View medians drifted from 2.642 to 5.419 ms between the two near baseline blocks. This run therefore does not establish a reliable net whole-frame delta. The direct pass timer stayed between 0.101 and 0.102 ms across enabled blocks. The far view executes no new GPU pass, while CPU coverage checks remain.

[Per-block sample counts, medians and p95](rend2-glass-evidence/gpu.json).

## Limits

Refraction samples visible scene color and opaque depth. Intersecting transparent layers still depend on the existing transparency ordering. Reflection uses a valid existing cubemap, with the authored environment texture as fallback. The captured Hoth scene exercises the fallback. The coverage threshold can visibly switch material appearance when approaching glass.
