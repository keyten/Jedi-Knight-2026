# Foliage SSS: hidden in-game comparisons

Three native 1920 x 1080 before/after pairs on stock yavin1b: surface-sprite grass,
`fern3_b.md3` leaves, and low tree leaf cards. Only `r_foliageSSS` changes within
each pair. Before and repeat are pixel exact for all three subjects.
The process monitor recorded no visible windows and a clean game exit.

All engine, game and renderer binaries were built from revision `8708a55f7`.
The game ran from a private home with read-only stock assets0–3, no replacement
textures, no sound and no mouse capture. Camera positions were scouted in the
BSP and allowed to settle at normal game time before freezing. Camera checks
and the executed commands are in `capture-step.json`.

Display: fixed exposure +3 EV, ACES, 45 degree FOV, shader time 1300 ms, no
SSGI/SSR/AO/bloom/LUT. Wind and plant interaction are off. Cross-card grass is
on for the grass shot. Surface sprites are off for both model close-ups so the
actual fern and tree leaves are visible. The effect is subtle with these stock
materials; the photographs are not an exaggerated SSS strength demonstration.

The JPEGs are full-frame quality 94, 4:4:4 conversions; they have not been
cropped, resized, retouched or brightened after capture. The exposure is set in
the renderer, identically in both photographs.

`validation.json` records settings, hashes, repeat equality and measured image
differences. `launch.json` retains the original interactive launch; the executed
final route is `capture-step.json`. `capture.json` consolidates the final settings
and views into one fresh-session replay:

```
python tools/rend2/capture_feature_gallery.py --label foliage-sss-replay --stock-only --installation <stock-assets-root> --binaries <same-checkout-SP-binaries> --spec tools/rend2/feature_gallery/sessions/foliage-sss/capture.json
```

No synthetic light, added model or edited game texture is used.
