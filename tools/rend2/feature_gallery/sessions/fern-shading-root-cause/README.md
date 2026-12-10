# Fern hard-edge root cause

The stock `fern3_b.md3` is a runtime `misc_model_breakable` at
`1368 -3584 296` in yavin1b. The diagnostic camera is
`1220 -3680 272 50 -5` (model-space eye `-148 -96 -24`).

## Evidence and decision

`model-audit.json` records 95 vertices, 98 triangles, 104 shared edges,
no inconsistent shared-edge winding, and no normal disagreement at duplicated
positions. The normals are interpolated; this is not per-face constant lighting.
41 triangles straddle sign(N.V) for this eye. A shader which changes N to -N
at N.V=0 creates a discontinuity inside the continuous field. Its tangent-space
normal frame changes with it. Averaging the asset normals cannot fix this rule.

The production GPU regression renders a continuous normal field across N.V=0
on adjacent triangles. Reinstating the previous sign rule in memory reproduces
a full normal-sign jump (blue diagnostic channel 0 versus 1). The fix passes,
including reversed triangle winding and mirrored portal winding. Direct-only
and ambient-only enable paths are tested, and the disabled path is retained.
`validation.json` includes the old-rule failure and exact renderer/capture hashes.

The fix preserves the authored foliage lighting frame before normal mapping.
The existing thin-sheet transmission remains two-sided and reciprocal. Opaque
materials keep their original facing behavior. No normal averaging, geometry
changes, extra setting, draw, texture fetch or allocation is introduced.

## Visual controls

The full session uses stock assets, forced sun, fixed exposure and paused cameras.
All grass/fern/tree before-repeat controls and opaque control rectangles are
pixel exact; the classified-interior checker is unchanged. JPEGs are native
1920x1080, quality 94, 4:4:4, with no crop, grading or retouching.

The normal comparison in the technical document uses the old enabled normal
view versus the fixed enabled normal view. The unlit material control separately
shows texture/overlap edges: these are not claimed to disappear. Mesh silhouettes,
card intersections and painted texture variation remain original asset detail.
The diagnostic material view was taken with a temporary unlit output override,
not with a new public cvar. Renderer source for the final session contains none
of these temporary overrides.

SP/MP Release renderers built successfully. Real Intel GL 3.2 passed 91 vegetation
and 7 model permutations plus transmission/ambient/occlusion/alpha pixel tests.
Hidden NVIDIA RTX 2060 GL 4.3 capture exited cleanly with strict GL errors and
no sprite compute fallback. This change removes a dot/sign operation from the
normal selection; no timing or FPS improvement is asserted.

## Reproduce

```text
python tools/rend2/audit_foliage_normals.py <fern3_b.md3> --view -148 -96 -24
python tools/rend2/test_foliage_transmission_gl.py
python tools/rend2/test_foliage_sss_gl.py
python tools/rend2/capture_feature_gallery.py --label fern-root-replay --stock-only --installation <stock-root> --binaries <SP-binaries> --spec tools/rend2/feature_gallery/sessions/fern-shading-root-cause/capture.json
python tools/rend2/verify_foliage_sss_capture.py <runtime> --prefix foliage-v2
```

The separate standard `r_shadowDebug 8` control (canopy mode off) shows
86.8210% of the classified fern
interior with every display channel >=250. Its recipe and hash are included;
this independently excludes a sun-shadow boundary as the source of the large
normal sign cuts in this fixture.
