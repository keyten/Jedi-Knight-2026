# Dual quaternion skinning for Ghoul2 (`r_g2DualQuat`)

Ghoul2 models are skinned on the GPU. The original path blends the four bone
matrices of a vertex linearly, which shrinks the limb where the bones disagree
(bent knees and hips, twisted forearms; a 160° twist split 50/50 leaves 3% of
the volume). Dual quaternion skinning (Kavan et al. 2007) blends rigid
transforms instead and keeps the bend round. Renderer only
(`shared/rd-rend2/tr_ghoul2.cpp`, `tr_glsl.cpp`); SP and MP.

| cvar | default | meaning |
|---|---|---|
| `r_g2DualQuat` | 0 | 1 on; latched, needs `vid_restart` (compile-time shader define) |
| `r_g2DualQuatCompare` | 0 | 2 = the linear blend without `vid_restart` (no split screen) |

## Is it faster?

No. Per vertex the dual quaternion blend (4 × 8 floats, antipodal sign
checks, a normalize, a matrix rebuild) costs about 1.5x the arithmetic of the
linear blend (4 × 12 floats). It is a small part of a skinned vertex shader
and negligible per frame. The bone data per bone is unchanged (12 floats:
real and dual quaternion plus a scale), so uniform bandwidth is the same. The
gain is quality, not speed.

## How it works

- **CPU** (`RB_TransformBones`): with the feature active, each bone matrix is
  converted by `R_G2BoneToDualQuat` before the upload. The 3x3 part is split
  into a rotation and a scale along the rest-pose axes (column lengths; a
  mirror is folded into the x scale), so `M v = R (s * v) + t`. Slot layout
  in the existing `mat3x4` of the Bones block: real quaternion, dual part
  `0.5 (t, 0) q`, scale. `bc->boneMatrices` stays matrices for bolts,
  collision and the CPU users.
- **GLSL**: the shader header of vertex stages (only with `r_g2DualQuat 1`)
  defines `USE_G2_DUAL_QUAT` and `G2_DualQuatMatrix`: align the four
  quaternions to the first one's hemisphere, blend, normalize, rebuild a
  `mat4x3` with the blended scale. Every skinned program (lightall, generic,
  fogpass, refraction, velocity current and previous, shadowvolume) uses it in
  place of the matrix sum, so everything after the blend is shared.
- **Compare**: the header uniform `r_g2SkinLinear` (set in
  `GLSL_BindProgram` when it differs) makes `G2_DualQuatMatrix` return the
  linear blend of matrices, and the upload writes matrices again. The first
  frame after a switch drops the previous-frame bones of the velocity pass,
  whose slot format differs.
- **Ray traced shadows**: the CPU skinning of `tr_rtscene.cpp` uses the same
  blend (`R_G2BlendDualQuat`) while the feature is active.

Known look: stock weights were painted for linear skinning, so the outside of
a strongly bent joint can bulge slightly.

## Tests

`tools/rend2/test_g2_dual_quat_gl.py` (SDL + GL, Intel and NVIDIA with
`SHIM_MCCOMPAT=0x800000001`): one bone reproduces its matrix (rotation,
translation, non-uniform scale, mirror); q and -q blend the same; a 160°
twist stays rigid; the GLSL blend matches the CPU one; `r_g2SkinLinear 1` is
the matrix blend; every skinned production program compiles with and without
the define.

Gallery capture: `tools/rend2/feature_gallery/g2-dual-quat.json` with
`capture_feature_gallery.py --spec` (its `latched` list passes
`r_g2DualQuat` on the command line).
