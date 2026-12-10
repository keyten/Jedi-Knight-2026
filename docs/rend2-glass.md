# Glass optics

Optional glass optics use Rend2's transparent draw queue and existing environment-capture and specular-prefilter infrastructure. Clear panes blend Fresnel reflection over the current scene. Frosted glass filters the background; curved glass adds a small refraction offset with foreground depth rejection.

Set `r_glassSurface 1`, then `vid_restart`. Default is **0**. `r_glassMinCoverage 0.25` controls the minimum projected surface bounds as a fraction of the view and changes immediately. Supported stock materials include common clear/frosted glass and the Hoth infirmary tubes and bacta tanks. Custom security overlays retain their authored stages.

## Local reflections and surface detail

At map load the renderer creates up to eight dedicated 256×256 cubemap probes beside sufficiently large stock glass faces. Nearby positions are deduplicated with visibility traces. These probes reuse the existing capture and roughness-prefilter path, work with `r_cubeMapping 0`, and are excluded from ordinary world reflection/irradiance selection. They capture once, without diffuse bounces or per-frame updates. With HDR, eight complete RGBA16F mip chains occupy approximately 32 MiB, plus shared capture targets; maps may create fewer probes. This adds map-load work even when the player later views the glass from afar.

The glass shader samples the local reflection with spherical parallax correction and dielectric Fresnel (IOR 1.5, accounting for the pane's two interfaces). A deterministic, mipmapped 256×256 RGBA texture packs fine normal slopes, uneven wipe roughness and sparse short abrasions into one texture lookup. Detail follows the material UVs. Clear panes retain a faint neutral attenuation; defects subtly broaden and disturb reflections rather than drawing opaque scratch decals. Up to four nearby ordinary point lights contribute direct specular highlights. Spot and area-light fixtures appear through the static reflection capture instead.

The projected bounds threshold is clipped against the near plane and viewport; it estimates coverage rather than counting covered pixels. Below the threshold, the authored material runs. Clear glass needs no scene copy. Frosted/curved glass allocate copy targets on demand and copy only their projected rectangle plus a 16-pixel sampling margin, immediately before the sorted transparent draw. Probe captures and portal views retain the original materials.

There is no screen-space reflection march, ray tracing, or per-frame environment capture. Small or distant objects do not run the new glass shader, although CPU eligibility checks remain.

## Intact flat window on Byss

The main comparison now uses an intact window on stock `t3_byss`, without adding geometry. Captures use hidden **single-player** runs at 1280×720, fixed shader time and exposure, paused simulation/FX, `r_cubeMapping 0` and the default coverage threshold. Before/after are separate launches with `r_glassSurface 0` / 1.

Front camera: `fxcam 1100 768 2352 0`.

![Before, original Byss window](rendering-gallery/materials/glass-byss-window-before.png)

![After, local room reflection and surface detail](rendering-gallery/materials/glass-byss-window-after.png)

Angled camera: `fxcam 1300 600 2352 59`. The reflected ceiling and interior fixtures become easier to see at this angle.

![Before, Byss window at an angle](rendering-gallery/materials/glass-byss-grazing-before.png)

![After, Byss window at an angle](rendering-gallery/materials/glass-byss-grazing-after.png)

Far camera: `fxcam 750 768 2352 0`. These two images are pixel-identical; the new pass is absent.

![Before, distant Byss window](rendering-gallery/materials/glass-byss-far-before.png)

![After, distant Byss window](rendering-gallery/materials/glass-byss-far-after.png)

## Curved Hoth glass

The existing `hoth3` bacta tank uses camera `fxcam 3334 760 90 90`. The liquid and bubbles are authored map effects. This pair is captured within one hidden SP launch with simulation and FX frozen: coverage 1 retains original stages, then 0.25 activates the new optics. Far camera is `fxcam 3334 620 90 90`.

![Before, original Hoth bacta tank](rendering-gallery/materials/glass-hoth3-near-before.png)

![After, curved glass with local reflection](rendering-gallery/materials/glass-hoth3-near-after.png)

## GPU measurement

Measured 10 December 2026 on NVIDIA GeForce RTX 2060, 1280×720, HDR, `r_cubeMapping 0`, default 25% coverage. `r_speeds 100` exposes GPU timestamps. Each block has 200 warm-up frames and 120 timer samples. The table measures the complete new pass, not its incremental cost relative to replaced stock stages.

| View | MSAA | Glass pass median | p95 |
| --- | --- | --- | --- |
| Byss front | Off | 0.031 ms | 0.045 ms |
| Byss angled | Off | 0.027 ms | 0.029 ms |
| Byss front | 4× | 0.032 ms | 0.036 ms |
| Byss angled | 4× | 0.027 ms | 0.028 ms |
| Byss far, both modes | Off / 4× | No glass draws | No glass draws |
| Hoth tank near | Off | 0.117 ms | 0.120 ms |
| Hoth tank far | Off | No glass draws | No glass draws |

**Glass optics** includes bindings, scene copying when needed, and drawing. **Glass scene copy** is nested inside it: never add the timers. Clear Byss panes submit no scene copy. Separate-launch whole-view medians are affected by run-to-run variation and do not establish a controlled net frame-cost delta.

[Current sample arrays, cameras and settings](rend2-glass-evidence/local-reflections-gpu.json). [Earlier refraction-only measurements](rend2-glass-evidence/gpu.json) measured 0.101–0.102 ms for the tank; those are historical runs, not a controlled incremental comparison.

## Correction to the earlier Hoth window example

The previous flat-window comparison used `hoth3`, `textures/common/env_glass`, camera `fxcam 4180 -2272 542 180`. Inspection of the BSP vertices showed that this window has a large authored broken opening: the central area contains no glass geometry. It is unsuitable as the main demonstration of an intact pane. The earlier captures are retained as historical evidence, and the Byss window above replaces them in the website gallery.

![Earlier original Hoth window, with a broken opening](rendering-gallery/materials/glass-hoth3-window-before.png)

![Earlier first glass implementation on the same broken window](rendering-gallery/materials/glass-hoth3-window-after.png)

## Limits

Reflections represent the room at map load: moving characters, doors and later lighting changes are not refreshed in these probes. A hard probe budget and distance limit mean some panes use an existing probe or the authored environment texture. Spherical projection is approximate. Refraction only samples visible scene color and opaque depth; intersecting transparent layers retain the existing ordering limits. The coverage threshold can visibly switch appearance when approaching glass.
