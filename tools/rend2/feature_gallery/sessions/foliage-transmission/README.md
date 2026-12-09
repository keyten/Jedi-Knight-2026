# Thin-leaf sunlight transmission captures

Three before/after pairs from stock yavin1b, native 1920 x 1080. Only
`r_foliageTransmission 0` / `1` changes within a pair. `r_forceSun 1`, sunlight
mode 1, +2.5 EV and shader time 1300 ms stay fixed; legacy SSS is off. The hidden
RTX 2060 game processes exited cleanly without visible windows. Ghoul2 characters
are hidden to keep the player out of the close-ups. Wind and interaction are off.

The grass pair uses the riverbank blades (`transmission-grass-water`), 20 degree
FOV. Water spray remains visible and unchanged. The fern pair uses 30 degrees;
the tree close-up uses 20 degrees. Surface sprites are hidden in model close-ups.
Cameras use noclip and the scene is paused before each comparison. JPEGs are
quality 94, 4:4:4 full-frame conversions: no cropping, resizing, retouching or
post-capture brightness changes.

## Subject verification

The production classifier's separate diagnostic images identify grass (cyan),
fern leaves (orange) and tree leaves (green). Masks exclude background and erode
three pixels at boundaries. The checker requires at least 1000 interior pixels,
10% changing by >= 3/255 and mean maximum-channel change >= 1/255. All three
subjects pass: grass 47.98%, fern 17.52%, tree 11.52%. Every before/repeat pair is
pixel exact. The near grass under scenery is an additional unchanged negative
control. These are readability checks, not a physical accuracy score.

`validation.json` records raw hashes, JPEG hashes, exact measurements, settings,
renderer revision and same-checkout engine/game/renderer binary hashes.

## Reproduce

Build the SP engine, game and SP/MP renderers at the recorded revision. Run each
capture route with a fresh label and the original stock assets0-3:

```text
python tools/rend2/capture_feature_gallery.py --label transmission-review-replay --stock-only --installation <stock-assets-root> --binaries <same-checkout-SP-binaries> --spec tools/rend2/feature_gallery/sessions/foliage-transmission/capture-reviewed.json
python tools/rend2/capture_feature_gallery.py --label transmission-tree-replay --stock-only --installation <stock-assets-root> --binaries <same-checkout-SP-binaries> --spec tools/rend2/feature_gallery/sessions/foliage-transmission/capture-trees.json
```

For each selected raw stem, `verify_foliage_sss_capture.verify_pair(directory,
stem, subject)` applies the unchanged subject checker. Real GPU shader checks:

```text
python tools/rend2/test_foliage_transmission_gl.py
python tools/rend2/test_foliage_sss_gl.py
```

No game frame-time benchmark was taken. The documentation reports texture and
pass costs instead of an unmeasured FPS claim.
