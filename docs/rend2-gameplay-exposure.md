# Rend2 gameplay auto exposure

Set `r_gameplayAutoExposure 1` to opt in. Set it back to `0` to restore
the historical meter immediately. The shipped default is `0` in SP and MP.

| Setting | Default | Meaning |
| --- | --- | --- |
| `r_gameplayAutoExposure` | `0` | Use the gameplay meter for automatic cameras when HDR and tone mapping are active. |
| `r_gameplayAutoExposureBoost` | `1` | Add up to one linear stop at the dark end of the legacy default limits. Range 0–2 linear stops. |
| `r_gameplayAutoExposureHeadroom` | `3` | Maximum exposed 92nd-percentile luminance above the metered grey target, in linear stops. Range 1–6 stops. |
| `r_cameraDebug` | `0` | Exposure readback. Use 1 for one reading per second, 2 for every frame, or 3 to include HDR and display pixel statistics. |
| `r_cameraDebugRegion` | `0.4 0.4 0.6 0.6` | Normalized minimum and maximum ROI coordinates from the lower left, used by debug level 3. |

The existing HDR and tone-map gates apply first. Legacy camera mode 0 uses
`r_autoExposure`, with `r_forceAutoExposure` taking priority and supplying
its debug limits. An explicit `autoExposureMinMax` in the map, or the
equivalent shader directive, takes priority over the boost. The renderer
uses the limits after the existing forced-linear conversion and adds the
boost once in linear stops. For the usual display-encoded buffer, one linear
stop extends the legacy maximum by `1 / 2.2` buffer-log units. In a linear
buffer it extends it by one unit.

Physical manual mode 1 keeps ISO, aperture, and shutter in control. Physical
auto mode 2 always meters with HDR tone mapping on. Its limits
`r_cameraAutoEVMin` and `r_cameraAutoEVMax` are EV100. See
[the physical camera](rend2-physical-camera.md) for the buffer-to-scene
conversion and the meaning of `r_pbrPhysicalToScene`. Meter logs are
relative to the rendered buffer. Calibrated photometric values require the
map and lights to use the physical contract. `r_exposureCompensation` is
applied once, in the existing output transform.

The GPU samples a 64 × 64 grid across the primary HDR viewport. Central
weights range from 0.5 to 1, so large bright areas near the edges still
affect the result. A histogram applies a small-signal cutoff at
−15 linear-equivalent stops relative to the unscaled HDR buffer and averages
the 10th to 85th percentiles of the remaining signal. A second measurement,
the 92nd percentile including the dark coverage, can reduce the requested
gain to keep a broad bright region in range. The legacy filmic operator
also reserves a quarter stop below the map's white point for that percentile
when the active bounds allow it. Signal below 5% of weighted
coverage holds the last exposure. On a reset it starts from the fixed legacy
level or the physical manual EV, within the active limits.

The meter samples approximately every 50 ms of scene time. Adaptation
updates on each rendering tick using an exponential in log space. The
time constant is 0.20 s for reducing gain and 0.85 s for increasing gain.
Gain reduction is capped at eight linear stops per second during normal
movement. The first usable sample is used immediately after a reset.
Map loads, renderer restarts, time discontinuities, mode or limit changes,
cinematic entry/exit and large camera pose jumps invalidate history.
An unchanged scene time holds the exposure during a pause.

The source is scene HDR before motion blur, lens effects, bloom and the
output transform. Portal or mirror pixels composited into the main view can
contribute. Independent portal, automap and secondary views do not update
the meter. The main output and subsequent refraction consume the same
levels and bounds. HUD and cinematic bars draw after this stage. A zero
HDR signal remains zero after exposure. Dark art should be evaluated with
its intended lighting, including sky diffuse and bounces where applicable.

## In-game comparisons

[See the carriage, roof and stair screenshot pairs in the rendering guide](rendering-features/post-processing.md#gameplay-auto-exposure).

The SP comparisons used matched poses at horizontal FOV 80 after a 260-frame hold. The diagnostic previews remove the original baked lighting. The roof control uses `r_forceAutoExposure 1`, with debug limits of −3 and +3 in the legacy range.

| View | Original auto LDR Y | Gameplay auto LDR Y |
| --- | ---: | ---: |
| `t1_rail` 100, carriage door | 0.0259 | 0.0487 |
| `t3_rift` 149, stairs | 0.000638 | 0.001016 |

These are relative, linearized display luminances in the selected regions. The roof clipping check counts pixels with any RGB channel at 254 or higher. It measured 0.11% in original auto, 0.81% in gameplay auto and 49.69% with the extended debug range.

## Checking changes

Run `python tools/rend2/test_gameplay_exposure_gl.py` with SDL2 and NumPy
available. The test compiles the actual GLSL on a hidden GL 3.2 context and
checks fixed fields, both bounds, a small emitter, a large highlight, the
viewport crop, a black frame, a flash, a pause, a restart and 30/60/144 FPS
adaptation. `r_speeds 100` records the GPU time under *Gameplay exposure*.

The optional `tools/rend2/capture_gameplay_exposure.py` runner accepts
prepared relighting survey/route data and an explicit SP binary directory.
Use a fresh `--output` for each run. It records launch arguments, hashes,
effective camera positions, frame statistics, and comparison sheets. With
`--motion` it captures a sampled traverse and a hard cut. `--masked`
builds diagnostic fixture archives in its own profile from the stock assets.
For stock controls leave `--masked` off. Use `--sky-preview` for the paired
dome off/on test with the verified sky-diffuse profile and relative linear
lighting. Use `--metrics` only when
collecting profiles and statistics because it reads the framebuffers
synchronously. The program always launches SP muted and hidden.

In an `EXPOSURE` record, `raw`, `requested`, and `adapted` are relative
HDR buffer log2 luminances converted to linear-equivalent stops. The
`low`, `high`, `target`, and `applied` fields use those stops for
legacy and EV100 for physical cameras. `gain` is the exposure multiplier
in stops after the buffer decode, with the separately reported `buffer`
correction. The legacy display-encoded curve uses the same 2.2 convention.
`EXPOSURE_PIXELS` reports near-zero HDR coverage, half-float saturation
or non-finite HDR channels, near-white display clipping and mean linear
luminance in the selected ROI before and after the output transform. The
viewport starts in the lower left. Display samples precede refraction and HUD.
