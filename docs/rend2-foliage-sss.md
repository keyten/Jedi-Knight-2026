# Thin-leaf subsurface scattering

For sunlight independent of baked brightness, use the newer
[`r_foliageTransmission`](rend2-foliage-transmission.md). It takes precedence
when both modes are enabled.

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

Verified: MSVC Release SP/MP renderer builds and 96 Intel UHD GL shader
permutations, plus fragment pixel checks. Controlled hidden RTX 2060 captures
now use `r_forceSun 1`, sunlight mode 1, fixed +2.5 EV and 45 degree FOV.
The game exited cleanly with no visible windows, and all off/repeat controls
are pixel exact. Diagnostic subject masks verify the grass and fern themselves,
not just trees in their background. See the [gallery](rendering-features/foliage.md#light-through-leaves-and-grass)
and [capture receipt](../tools/rend2/feature_gallery/sessions/foliage-sss/validation.json).

## Back-facing and baked-lit leaves

The corrected sun path uses cascade/contact visibility without multiplying it
by the front-facing cosine. Otherwise a leaf facing away from the sun receives
zero transmission. In sunlight mode 1, the sun colour is a shadow modulator;
its scattering is scaled by the retained authored baked irradiance. Mode 2
uses the direct sun radiance. The existing physical direct-sun policy is retained.
A wider forward lobe and a small broad transmission component keep thin grass
and fern cards responsive away from exact view/light alignment. Occluder shadows
still attenuate model transmission. Grass retains its baked-light approximation.
