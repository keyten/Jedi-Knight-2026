# Foliage SSS: controlled sunlit comparisons

Three native 1920 x 1080 before/after pairs on stock yavin1b: surface-sprite
grass, `fern3_b.md3` leaves, and low tree leaf cards. `r_forceSun 1` stays on in
both images. Only `r_foliageSSS` changes within each pair. Every before/repeat
control is pixel exact. The game monitor recorded no visible windows and a
clean exit. The renderer contains the correction at `97f0d3d85`.

The previous fern photographs were misleading: the changed pixels mostly
belonged to trees in the background. The fern was classified correctly but
had no sun-scattering path in baked-shadow mode. Primary sun transmission also
used the front-facing cosine, eliminating light through a back-facing leaf.
The corrected path uses visibility without that cosine, handles baked-lit
plants, and broadens the leaf transmission lobe (including grass).

## Subject-specific verification

A separate `r_autoFoliageDebug 1` photograph identifies grass (cyan), fern
leaves (orange) and tree leaves (green). The checker erodes their masks by
three pixels to remove antialiased boundaries and excludes the background.
The fraction changing by at least 3/255 in one channel is 92.83% for grass,
65.26% for fern leaves and 33.68% for tree leaves. These are fixture readability
checks, not a physical accuracy score. Raw image and diagnostic hashes,
settings and measured changes are in `validation.json`.

```
python tools/rend2/verify_foliage_sss_capture.py <runtime>
```

## Capture

The game uses a private home and read-only stock assets0-3. No replacement
texture, synthetic light or added model is used. The original scene sky is
retained; `r_forceSun 1` enables its test sun/shadows. Display: fixed +2.5 EV,
ACES, 45 degree FOV, shader time 1300 ms, no SSGI/SSR/AO/bloom/LUT. Sun shadow
mode 1, sunlight mode 1 and entity sun lighting are enabled in both controls.
Wind and interaction are off; cross-card grass is on. Surface sprites are off
in both model close-ups. The selected final views use standing player cameras.

The JPEGs are full-frame quality 94, 4:4:4 conversions without cropping,
resizing, retouching or post-capture brightness changes. Exposure is set in the
renderer identically in both images. `launch.json` and `capture-step.json`
retain the actual monitored launch and executed route. Replay with fresh label:

```
python tools/rend2/capture_feature_gallery.py --label foliage-sss-sun-replay --stock-only --installation <stock-assets-root> --binaries <same-checkout-SP-binaries> --spec tools/rend2/feature_gallery/sessions/foliage-sss/capture.json
```

The superseded receipt is retained as `validation-before-sun-fix.json`; its
whole-frame difference was not sufficient evidence for the fern itself.
