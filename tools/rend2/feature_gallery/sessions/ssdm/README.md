# Screen-space relief (SSDM)

Reviewed native 1920 × 1080 before/after captures for
`materials/screen-space-relief-ssdm`, using a hidden private session and
same-checkout SP engine, game and renderer. The stock BSP is unchanged.

## Location selection

Read Yavin2's BSP and installed texture archives before scouting. The map has
12,900 surfaces and 70 shader references. Seven material names directly match
existing normal-height images. The strongest candidate is
`textures/yavin/temple_interiorsmallwb`: 1,300 surfaces, with height alpha
52–248/255 and standard deviation 42.1. It occurs on large planar stone walls,
piers and ruined openings. At ordinary UV density and default
`r_baseParallax 0.05`, a full height unit is roughly 6.4 world units.

| Material | BSP surfaces | Height standard deviation | Decision |
|---|---:|---:|---|
| temple_interiorsmallwb | 1300 | 42.1 | Best block/joint separation; repeated convex corners |
| supports | 592 | 6.2 | Mostly constant height; weak relief despite many occurrences |
| stone_walk | 198 | 13.9 | Useful grazing floor candidate; less readable outline |
| trim_stone02 | 78 | 27.8 | Narrow trim; many undersides and small projected features |
| door_stone01 | 47 | 11.3 | Some moving brush doors fall outside SSDM support |
| paved | 29 | 6.3 | Shallow height range; weak comparison |
| bounty/basic1_dark_b | 2 | 17.8 | Ceiling material; poor showcase view |

Many other common Yavin2 materials use vertex-lit shaders or lack matching
height maps. Surface counts alone do not identify good SSDM shots. The seven
direct matches do not include every possible shader texture alias.

Check free camera space and solid floor support from the BSP before teleporting.
Eight supported views were scouted, followed by three oblique comparisons and
four additional edge views. Frontal close-ups hid the UV movement; several
views were too dark or filled with grass. The elevated wall against the sky
showed only a small outline change at that distance. The stone-pier corner
beside the northern grass-lined path was clearer at native size and was kept.
Other candidates and measurements are recorded in `location-analysis.json`.

## Capture controls

- Console command: `setviewpos -538 4316 70 124.992 0`.
- Recorded eye: `(-538, 4316, 66)`, yaw 124.992, pitch 0; FOV 65.
- Solid support at z = 6, brush 3924, normal `(0, 0, 1)`. Noclip stays off;
  120 normal-time frames let the player land before gameplay is frozen.
- Original assets0–3 supply the map. Selected color, normal-height and material
  images are copied from installed PBR packs into the private home; the pictured
  stone images are from assets8_pbr2. No installed file is edited.
- No test lights. Exposure compensation +2.5 stays fixed for this shaded spot.
  Baked lighting and existing scene lights are identical in both captures.
- GTAO stays enabled. SSR, SSGI, bloom, color grading, weather, procedural stone
  displacement, bevel normals and POM are disabled in both frames.
- Default height scale 0.05, SSDM strength 0 before / 1 after, four pyramid
  levels, six refinement iterations, 32px offset bound, MSAA off.
- `r_forceParallaxBias 0.5` in both frames centres the existing height field
  around the base plane. Default material bias 0 recesses everything and gives
  a much weaker external silhouette. This calibration is explicit: these are
  not presented as untouched-default settings.
- Player, weapon, HUD and player shadows are hidden. Gameplay, FX and shader
  time (1300 ms) are frozen. Both before and after repeats are pixel exact.

The main pair changes only `r_ssdmStrength`. A third control keeps SSDM on and
sets only `r_ssdmSilhouette 0`; compare it with the after image to isolate the
outline extension. 602,055 pixels change by more than 8/255 in the main pair;
20,723 change by more than 8/255 in the silhouette control.

## Reproduce

```text
python tools/rend2/capture_feature_gallery.py --interactive --stock-only --installation <asset-root> --binaries <same-checkout-SP-binaries> --label ssdm-review --spec tools/rend2/feature_gallery/sessions/ssdm/session.json
python tools/rend2/queue_feature_gallery.py build/feature-gallery/ssdm-review ssdm tools/rend2/feature_gallery/sessions/ssdm/capture.json
```

Before queuing the map, copy the material files named in `asset_receipt` inside
`../../ssdm.json` from their recorded installed archives into the new private
`home/OpenJK`, keeping their paths. The receipt records source hashes;
replacement textures themselves are not added to the repository.

The five original TGA names (before, after, silhouette-off, before repeat and
after repeat) stay in the source session. The three published JPEGs are
full-frame conversions at quality 94, 4:4:4, without resizing, cropping or
retouching. Documentation and site media are byte-identical mirrors.

The reviewed receipt in `../../ssdm.json` records settings, original paths,
SHA-256 hashes, support evidence and comparison results.
