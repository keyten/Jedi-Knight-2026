# Dual quaternion skinning for Ghoul2 (`r_g2DualQuat`)

Ghoul2 models are skinned on the GPU. The original path blends the four bone
matrices of a vertex linearly, which shrinks the limb where the bones disagree
(bent knees and hips, twisted forearms; a 160° twist split 50/50 leaves 3% of
the volume). Dual quaternion skinning (Kavan et al. 2007) blends rigid
transforms instead and keeps the bend round, but bulges the outside of a
bend with weights painted for the linear blend. Mode 2, optimized centers of
rotation (Le & Hodgins 2016), keeps the volume with less bulge. Renderer only
(`shared/rd-rend2/tr_ghoul2.cpp`, `tr_glsl.cpp`); SP and MP.

| cvar | default | meaning |
|---|---|---|
| `r_g2DualQuat` | 0 | 1 dual quaternions, 2 optimized centers of rotation; latched, needs `vid_restart` (compile-time shader define, mode 2 also a vertex stream) |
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

## Optimized centers of rotation (`r_g2DualQuat 2`)

Le & Hodgins, "Real-time Skeletal Skinning with Optimized Centers of
Rotation" (SIGGRAPH 2016). A vertex x with center c turns by the
normalized blend of its bones' quaternions (aligned to the first one's
hemisphere), and c moves with the linear blend:
`x' = R s (x - c) + LBS(c)`, with s the blended scale.

- **Centers** (`R_G2ComputeRotationCenters`, at load in `R_LoadMDXM`, per
  LOD over all its surfaces except caps and bolt tags, the ones off by
  default): c = sum of triangle centroids weighted by area and by the
  paper's weight similarity (sigma 0.1) to the vertex's weights. The
  similarity needs two bones shared by both, so triangles are found
  through a sorted (bone pair, cluster) list. It depends on weights only:
  triangles with the same mean weights are merged into one cluster (total
  area at the area weighted centroid), and vertices with the same
  quantized weights share one center. Weight sets run on the job workers
  (`R_ParallelFor`). A one bone vertex, or one without similar triangles,
  keeps c = x (exact, or the linear blend).
- **Load cost**, t3_stamp hidden SP run, 18 player models, 42 LODs: 361 ms
  (1660 ms before merging triangles and using the workers); the largest
  LOD (jedi_hf, 12.5k vertices) 59 ms. `developer 1` prints each LOD.
- **Vertex stream**: `ATTR_INDEX_G2_CENTER` / `attr_G2Center`, 3 floats in
  a separate stream of the Ghoul2 buffer (the vertex stride is unchanged);
  the attribute is bound in every program that binds bone indexes. A CPU
  copy stays on `mdxmVBOModel_t::rotationCenters` for the ray traced shadow
  skinning (`R_RtGhoulExtract`, `R_G2BlendRotationCenter`).
- **Bone slot** (`R_G2BoneToRotationSlot`): quaternion, translation, x
  scale | y z scale. `G2_DualQuatMatrix` of the mode 2 header builds the
  same `mat4x3` as the other modes, so the shaders are unchanged;
  `r_g2DualQuatCompare 2` (linear blend) works as in mode 1.

What it changes in game: next to mode 1, on Kyle at t3_stamp (same frozen
poses, two sessions) the silhouette moves by 1-2 pixels and the normals of
thighs and torso shade a little differently. At a hinge with a short blend
(the knees) both modes rotate about the joint axis and give nearly the same
shape: the boxy kneeling knee is the mesh (few edge loops), not the
skinning. In the test's bent limb with a wide blend (+-15 units, radius 6),
mode 2 sits between the linear blend and mode 1 on the outside of the bend
(outer line distance from the joint: linear 165, dual quaternions 218,
centers 190).

## Tests

`tools/rend2/test_g2_dual_quat_gl.py` (SDL + GL, Intel and NVIDIA with
`SHIM_MCCOMPAT=0x800000001`): one bone reproduces its matrix (rotation,
translation, non-uniform scale, mirror); q and -q blend the same; a 160°
twist stays rigid; the GLSL blend matches the CPU one; `r_g2SkinLinear 1` is
the matrix blend; every skinned production program compiles with and without
the define. Mode 2: one bone is exact for any center; center = vertex
gives the linear blend; q and -q; a bent cylinder's joint ring gets its
centers on the joint axis, keeps radius 6, and bulges less than dual
quaternions with a wide blend; the GLSL blend with `attr_G2Center` matches
the CPU; every skinned program compiles with the mode 2 header.

Gallery capture: `tools/rend2/feature_gallery/g2-rotation-centers.json`
(the published pair, mode 2) and `g2-dual-quat.json` (mode 1) with
`capture_feature_gallery.py --spec` (its `latched` list passes
`r_g2DualQuat` on the command line).
