# Rounded map edges

Reviewed native 1920 × 1080 before/after captures for
`materials/rounded-map-edges`, using stock assets, same-checkout SP engine,
game and renderer, and private hidden sessions.

## Location selection

Read the BSP geometry of `mp/ffa3`, `t1_fatal` and `t3_stamp` first. Rank
long convex planar edges, check their materials, verify free camera space
and nearby solid support. The crate corners on `mp/ffa3` were obstructed
or hidden by painted dark borders. The first `t1_fatal` views included
decorative bands and a complex notch; these exposed internal-diagonal and
shared-lightmap-UV problems, fixed before the final captures. The straight
`t3_stamp` support was clean but its response was too subtle for the gallery.

The selected shot shows the straight upper corner of a metal support on
`t1_fatal`. Move the camera sideways and narrow the FOV to keep the foreground
beam away from the central edge. A stationary first-person noclip camera is
intentional here: this is an architectural detail view, not a grounded gameplay
example. The player, weapon, HUD and player shadows are hidden.

- Console pose: `setviewpos 2870 1470 4658 112.62 0` after enabling noclip.
- Recorded eye position: `(2870, 1470, 4670)`, yaw 112.62, pitch 0; FOV 20.
- Default bevel radius 4 and atlas scale 4; only `r_bevelNormals` changes.
- Stock textures, Auto PBR 2, Forward+ lighting.
- Fixed white camera spotlight: range 512, outer/inner cone 45/30°, RGB 4/4/4.
- AO, SSR, SSGI, bloom, color grading, realtime sun and POM disabled in both.
- Renderer shader time held at 1300 ms; gameplay/FX frozen before capturing.

## Reproduce

```text
python tools/rend2/capture_feature_gallery.py --label bevel-before --stock-only --installation <asset-root> --binaries <same-checkout-SP-binaries> --spec tools/rend2/feature_gallery/sessions/bevel-normals/before.json
python tools/rend2/capture_feature_gallery.py --label bevel-after --stock-only --installation <asset-root> --binaries <same-checkout-SP-binaries> --spec tools/rend2/feature_gallery/sessions/bevel-normals/after.json
```

Both sessions write `bevel-final-after.tga`: the original filename is retained
in each independent runtime. `bevel-final-repeat.tga` must match that session's
first capture exactly. `bevel-no-spot.tga` is a negative control proving the
test light actually affects the scene. No running game or installed asset is
modified. The two published JPEGs are full-frame conversions at quality 94,
4:4:4, with no retouching or resizing.

The receipt in `../../bevel-normals.json` records settings, source paths,
SHA-256 hashes and validation results. Both repeats were pixel exact; 108,532
pixels changed by more than 8/255 between the selected before and after frames.
