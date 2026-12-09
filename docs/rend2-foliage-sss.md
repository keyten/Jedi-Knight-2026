# Thin-leaf subsurface scattering

`r_foliageSSS 1` enables an inexpensive thin-sheet scattering approximation for
plants, leaf cards and grass in SP and MP rend2. Default: **0** (off), archived,
boolean, changes immediately without `vid_restart`.

Model surfaces use the existing conservative vegetation classifier, even with
`r_autoFoliage 0`. Setting `r_autoFoliage 2` also admits its broader leaf-card
classification. SSS does not enable wind, interaction or plant simulation.
Bark, trunks, ordinary opaque objects and unclassified materials do not qualify.

Per-pixel lightall adds a soft diffuse terminator and a forward transmission
lobe, strongest when looking toward light behind a leaf. Texture colour provides
an absorption tint. Both sides of a card use the normal facing the viewer.
Directed/grid lights, point/spot dynamic lights (including Forward+) and the
analytic sun use their existing attenuation and visibility. The existing physical
sun diffuse policy is retained. Specular, alpha, depth and velocity are unchanged.
Fast vertex lighting and LTC area-light integrals retain their existing response.

Surface-sprite grass uses the primary light direction and its actual deformed
card normal. Its existing baked vertex illumination supplies the scattered energy:
a black/unlit sprite stays black. This path has no new shadow-map or dynamic-light
sampling; its illumination and occlusion remain those of the original sprites.
Effects, weather, additive, face-up and flattened sprites are excluded.
Fog is applied after scattering. Classification and material debug colours remain
available. There are no thickness maps, extra render targets or blur passes.

This is a local thin-leaf approximation, not volumetric or screen-space diffusion.

## Validation

`python tools/rend2/test_foliage_sss_gl.py` checks shader permutations, the actual
sprite fragment output (off, front light, back light, darkness, alpha), and the
production model scattering function on a real GL context. Requires NumPy and SDL2
as for the other rend2 GPU tests. `SHIM_MCCOMPAT=0x800000001` selects NVIDIA Optimus.

Verified: MSVC 2019 Release SP/MP renderer builds; Intel UHD OpenGL 3.2 shader
compilation/linking and pixel checks. In-game visual validation now includes three native yavin1b pairs: grass, fern
leaves and tree leaves. The hidden process exited cleanly with no visible windows,
and every before/repeat image is pixel exact. Fixed exposure +3 EV and 45 degree
FOV are shared within all pairs; grass sprites are hidden in the model close-ups.
See the [gallery](rendering-features/foliage.md#light-through-leaves-and-grass) and
[capture receipt](../tools/rend2/feature_gallery/sessions/foliage-sss/validation.json).
