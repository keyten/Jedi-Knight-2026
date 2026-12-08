# Live material receiver probes

Controlled hidden SP checks for `r_emitterLightProbes` and `r_emitterShadows`.
The [validation receipt](../../../emitter-probes-validation.json) records actual
settings, image differences and source/engine/game/renderer hashes. Stock
assets0–3 remain read-only; installed configs and binaries are not overwritten.
The renderer is built from this change; the harness reuses the existing SP
engine/game binaries, with their actual hashes retained.

## Scenes

- `native.json`: initialized-renderer fixtures without loading a map. Runs the
  real receiver/collector tests and the existing material-fog extractor tests.
- `character.json`: stock t1_danger monitor, one stationary spawned
  stormtrooper, fixed first-person camera. No fog, SSGI, IBL, sun or direct LTC
  surface lights. One selected source and one shadow source, model gain 4.
  Before/after changes the receiver Compare; the next diagnostic changes only
  shadow Compare. The last image restores the before state.
- `fog-shadow.json`: stock monitor with one stationary stormtrooper between
  the source and a predetermined analytically checked camera. Adds uniform
  haze, isotropic scattering and fog light gain 4. Receiver probes are off;
  source animation and intrinsic additive fog collection remain enabled.
  The effect is subtle and is not promoted as a strong gallery demonstration.

Cameras are set directly; there is no traversal. Gameplay/FX are frozen and
shader time is fixed at 1300 ms. Weapon 3 is selected in first person. The
character control is pixel exact. The fog control has small residual image
noise; its exact values are recorded rather than treated as pixel exact.

## Reproduce

```text
python tools/rend2/capture_feature_gallery.py --label emitter-character --stock-only --installation <stock-assets-root> --binaries <SP-binaries> --spec tools/rend2/feature_gallery/sessions/emitter-light-probes/character.json
```

Use a fresh label per run and choose another spec for the other cases. Every
launch is monitored with `r_hiddenWindow 1` and exits after the fixed commands.
Native images are 1920 × 1080; the three documentation JPEGs are full-frame
quality 94, 4:4:4 conversions with no resizing, cropping or retouching.

The independent GPU tests use known depth arrays to check fully lit, fully
blocked, partially occluded area sources and the no-shadow-slot fallback;
they do not infer correctness from a small photographic difference.
