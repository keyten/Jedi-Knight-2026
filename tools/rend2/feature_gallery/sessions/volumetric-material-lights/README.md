# Material lights in fog

Seven reviewed native 1920 × 1080 before/after pairs for
`fog/material-and-moving-lights-in-fog`. These use stock assets0–3, the current
SP renderer, existing SP engine/game binaries and private hidden sessions.
The receipt records actual binary hashes; it does not assume that the engine
and renderer came from the same checkout.

## Location selection

Read the stock shader stages, BSP surfaces and entities, and MD3 materials
before launching the game. Check candidate camera leaves against solid BSP
brushes. Those checks cannot establish visibility past every model or mover:
occluded lamps, foreground machinery, near-invisible differences and the
oversaturated blue-panel test were rejected during image review.

| Spec | Map and source | What to inspect |
| --- | --- | --- |
| `animation.json` | t1_danger, monitor surface 3440 | Orange halo from the wave-modulated, scrolling additive stage; additive collection remains enabled. |
| `stages.json` | t2_rancor, screen4 surface 11376 | Additional yellow scattering around the suspended display; static LTC collection is disabled. |
| `compiler.json` | t2_dpred, dpred_striplight surface 9241 | White haze alongside the vertical light strip; surfacelight 1700 is converted with scale 0.001. |
| `models.json` | t2_dpred, imperial archway MD3 | Separate soft white halos around the two lamp arrays, with a darker gap between them. |
| `brushes.json` | t2_dpred, door_1new_locked surface 12480, inline model *65 | Small red halos around the locked-door indicators; deliberately a dark close detail. |
| `patches.json` | t2_rogue, neon_circle patch surface 44 | Pale halo beyond the circular sign. This tessellated BSP patch is planar; it is not evidence of a bent emitting plane. |
| `additive.json` | t1_danger, monitor surface 3440 | Orange halo from an additive stage without a glow marker; animation remains enabled. |

## Reproduce

```text
python tools/rend2/capture_feature_gallery.py --label material-animation --stock-only --installation <asset-root> --binaries <SP-binaries> --spec tools/rend2/feature_gallery/sessions/volumetric-material-lights/animation.json
```

Choose the other spec names from the table and a fresh runtime label. Each
process loads one map, sets one predetermined camera, captures and quits;
there is no traversal. The harness monitors the hidden window. Specs select
weapon 3 after waiting for the inventory update, disable third person, freeze
gameplay/FX and fix shader time at 1300 ms. Noclip is intentional for these
source details; the recorded eye is 12 units above the setviewpos Z.

Every pair changes only its named Compare cvar: 2 → 0 → 2. The last state is a
repeat control. A fourth debug-4 capture isolates dynamic in-scattering for
review. No renderer test lights are used. Bloom, flares, SSGI, IBL, sun and
static LTC lamps are disabled. Uniform added haze and phase g 0.7/0.85 make
the light field readable; this is not a default-map-fog demonstration.
Light scale is 1, except the extra-stage screen, model and door at 4. Density,
baked-fog scale, FOV and exact settings are retained per session.

The [receipt](../../volumetric-material-lights.json) preserves all seven
manifests, binary/source/output SHA-256 hashes and image statistics. Five
repeat controls are pixel exact; animation and compiler repeats have maximum
channel differences 2 and 1 respectively. JPEGs are native full-frame
conversions at quality 94, 4:4:4, without retouching or resizing.
