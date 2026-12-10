# Two-sided foliage lighting validation

Native 1920 x 1080 images of stock yavin1b on a hidden RTX 2060 GL 4.3 game.
Both core and optional canopy sessions exited cleanly with no visible windows.
`r_ignoreGLErrors 0` is enforced. There are no renderer errors, dropped sessions
or surface-sprite compute fallback; the actual GPU-culling statistics are logged.
Same-checkout SP engine/game/renderer binary hashes are in `validation.json`.

## Controlled pictures

The full session supplies the published images. Before has direct transmission
and ambient transmission both off; after has both on. The latched canopy setting
is 1 throughout; its extra views run only while direct transmission is on.
Separate direct-only and ambient-only images are retained as source controls.
They are mode comparisons, not an additive decomposition, because both modes
also select the corrected two-sided shading normal.

Sun stays forced on, sunlight mode 1, sun shadow mode 1, exposure +2.5 EV, shader
time 1300 ms. FOV: grass 45, fern 30, tree 20 degrees. Noclip cameras and the game
are frozen. Wind, interactions, SSS, bloom, SSGI, SSR and LUT grading are off.
Ghoul2 characters are hidden. Surface sprites are hidden in model close-ups.
There are no replacement assets or lights. JPEGs are native full-frame quality
94, 4:4:4 conversions without crops, retouching or post-capture exposure changes.

The unchanged classified-subject checker erodes boundaries by 3 pixels. Every
subject passes the original 10% / 3-level / mean >= 1 readability thresholds;
all before/repeat images are pixel exact. Opaque roof, rock and building control
rectangles are also exact before/after. The receipt includes measurements and
hashes for every source control. These thresholds are visibility checks, not a
physical accuracy score.

## Triangle seams

`r_autoFoliageDebug 3` is a new mode of the existing classifier debug cvar. The
fern normal pictures compare the original side selection and corrected direct
mode. The renderer already interpolates per-vertex normals and uses per-pixel
lightall/PBR shading: the defect was triangle-facing side selection across
folded cards, plus a back-facing sun receiver bias. Existing geometry and the
original diffuse texture are retained.

The GPU regression extracts the actual normal-side block from lightall.glsl,
renders two adjacent triangles with opposite winding, and checks that enabled
direct or ambient lighting removes the normal sign seam. The disabled path is
unchanged. Other checks cover both light/view hemispheres, continuous grazing
response, zero source, ambient energy partition, opaque veins, solid blockers,
raw/legacy depth textures, cascade coverage/fade and silhouette alpha.

## Cost

`performance.json` records median GPU timestamp scopes over 57 samples per view,
after dropping 3 initial samples. The three extra solid-only shadow views total
0.098-0.140 ms in this fixed RTX 2060 fixture. This excludes their CPU traversal
and the extra receiver lookups. GPU clocks were not locked and core/full were
separate sessions: differences in main-view timers are not a total overhead or
FPS claim. The optional canopy mode renders three half-resolution solid depth
maps; the cheaper direct/ambient preset allocates none of these maps.

## Reproduce

```text
python tools/rend2/capture_feature_gallery.py --label foliage-v2-core-replay --stock-only --installation <stock-assets-root> --binaries <same-checkout-SP-binaries> --spec tools/rend2/feature_gallery/sessions/foliage-lighting-v2/capture-core.json
python tools/rend2/capture_feature_gallery.py --label foliage-v2-full-replay --stock-only --installation <stock-assets-root> --binaries <same-checkout-SP-binaries> --spec tools/rend2/feature_gallery/sessions/foliage-lighting-v2/capture-full.json
python tools/rend2/verify_foliage_sss_capture.py <full-runtime> --prefix foliage-v2
python tools/rend2/test_foliage_transmission_gl.py
python tools/rend2/test_foliage_sss_gl.py
```
