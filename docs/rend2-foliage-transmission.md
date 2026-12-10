# Sunlight through thin leaves

`r_foliageTransmission 1` enables thin-surface sunlight transmission for grass,
fern fronds and tree leaf cards in SP and MP rend2. The archived boolean defaults
to **0** and changes immediately. It takes precedence over `r_foliageSSS` when both
are enabled. Wind and plant simulation are independent.

The back of a leaf receives tinted sunlight from its opposite side. This is a
local BTDF approximation: a continuous two-sided wrapped diffuse response and a broad forward lobe,
with an absorption colour. Reversing the normal or exchanging the light/view
hemispheres preserves the response. A grazing view no longer flips the shading
normal abruptly. It preserves the diffuse texture's silhouette alpha,
opaque depth testing and existing sorting. It does not use alpha blending,
refraction, screen-space diffusion or an extra rendering pass.

## Lighting and coverage

The contribution uses the scene's direct sun colour independently of baked
vertex colour or lightmaps. Even grass with black baked lighting can receive
sunlight. Mode 1 uses the legacy unit solar source; forced sun also respects
`r_forceSunLightScale`. Physical mode applies the world's legacy calibration
once. Use `r_sunlightMode 1` or `2` with an available map sun, or `r_forceSun 1`.

Model leaves reuse their cascade, contact, parallax and liquid sun visibility.
Their shading side is selected from the interpolated authored normal and view,
not the triangle front-face bit: a facing change across a fold must not invert
an otherwise continuous authored normal field.
Their shadow receiver normal is oriented toward the light, including on the
underside: biasing it away caused false self-shadowing along triangles.
Surface sprites read the existing sun cascade array, using a receiver bias and
a bilinear 2x2 depth comparison. The contribution fades to zero at the edge of
cascade distance coverage; it does not become unshadowed outside coverage.
A receiver outside the fitted near cascade tries the wider cascades first.
Legacy comparison textures (`r_sunShadowMode 0`) and modern raw depth textures
(`r_sunShadowMode 1`) are both supported. Shadows are opaque occlusion: this
feature does not propagate coloured light through several layers of leaves.
Grass under a roof or dense canopy can therefore remain dark.
Sprite transmission is disabled while ray traced sun is active: its residual
cascade layers alone cannot provide complete visibility. Model leaves reuse
their existing traced visibility.

Only conservatively classified vegetation qualifies, including with
`r_autoFoliage 0`. Broader classification follows `r_autoFoliage 2`. Bark, trunks,
skin and specialized materials are excluded. Effect, additive, face-up and
flattened sprites are excluded. Fast vertex lighting and local point/spot/area
lights retain their existing response; this mode adds sunlight transmission.
Fog is applied after the lighting contribution.

## Ambient transmission (new, independent setting)

`r_foliageAmbientTransmission 1` enables ambient diffuse transmission. Default
**0**, archived boolean, immediate; it can be used independently of the sun mode.
Models use their actual light-grid ambient irradiance and AO. With diffuse IBL,
the back hemisphere is sampled from the existing cosine-convolved probe and
normalized by its average, retaining the grid energy scale. Reconstructed entity
irradiance uses its existing SH evaluation on the opposite side. Hemispheres
blend continuously near a grazing view.

The leaf repartitions its ambient diffuse response: 60% reflected diffuse and
40% tinted transmission for a fully thin texel. Zero transmission-map alpha keeps
the original reflection; zero incident ambient stays black. No artificial sun
ambient or emission is added. Stock grass sprites have only combined baked
irradiance, so they use its isotropic estimate; this is an approximation rather
than a separate back-hemisphere probe. Both sides use the same material budget.

## Filtered sunlight through the canopy (new, optional setting)

`r_foliageShadowTransmission 1` enables the optional solid-occluder cascade set.
Default **0**, archived boolean, **latched: requires `vid_restart`**. It requires
`r_sunlightMode 1` or `2`, `r_sunShadowMode 1`, and `r_foliageTransmission 1`.

Three additional depth views omit classified leaves/fronds/grass but retain
terrain, buildings, trunks and ordinary model occluders. Each dimension is half
the normal sun shadow-map size (minimum 128). The original shadow cascades,
model layers and their static cache remain unchanged. The new views are drawn
only while direct leaf transmission is enabled.

Where the complete cascade is blocked by foliage but the solid-only cascade is
clear, at most 30% of the sun remains available for the leaf's transmission lobe.
A solid blocker still cuts this contribution to zero. The four-tap comparison
uses the original cascade projection and fades at the coverage limit. Clouds,
parallax and liquid attenuation remain part of model transmission.

This is a bounded canopy approximation: a single depth map cannot count every
leaf layer or transport each caster's colour. The receiver supplies the tint.
It does not transmit light through an opaque roof. Dense multi-layer foliage
is not simulated with deep opacity maps or path tracing.

## Fern normals and per-pixel shading

The stock `fern3_b.md3` has 95 vertices with 88 distinct authored normals;
`plant_b.md3` has 112 vertices and 110 normals. The lightall fragment shader
interpolates and normalizes those normals, with the existing PBR response when
enabled. It does not shade each triangle with a single constant colour.
`r_autoFoliageDebug 3` shows the shading normals directly (existing modes 1
and 2 retain their classifier views). Enable `r_autoFoliage 1` for these diagnostics.
Additional Phong tessellation is not required to correct the transmission
formula or the direction of the shadow receiver bias. The low-polygon silhouette
and details painted into the original albedo remain asset properties.

## Optional material map

A stage may declare:

```text
{
    map textures/plants/leaf
    alphaFunc GE128
    foliageTransmissionMap textures/plants/leaf_transmission
}
```

The RGBA map uses the diffuse stage UVs. RGB is transmitted colour; alpha is
transmitted amount (0 opaque, 1 thin). Paint veins and stems with zero alpha.
This alpha does not replace the diffuse cutout alpha. Without a map the colour
comes from the square root of clamped diffuse albedo and amount is 1. Stock
assets use this fallback; no vein detail or thickness texture is synthesized.
The map keyword does not bypass vegetation classification.

## Cost and verification

The corrected direct mode and ambient mode add no geometry, render targets or
blur passes. Direct models reuse already computed visibility. Backlit grass fragments use
up to four raw depth fetches (or one hardware comparison lookup in legacy mode).
An authored map adds one texture lookup per evaluated direct/ambient lobe
(up to two when both run; stock fallback needs none). Disabled mode skips these
lookups; the programs retain a uniform branch and a few sprite varyings.
Ambient transmission adds local arithmetic; directional diffuse IBL adds a
back-hemisphere irradiance lookup. The optional canopy mode adds three reduced
resolution solid depth renders and four comparison taps at foliage receivers.
A 1024 sun map uses three 512 x 512 depth layers, approximately 3 MiB at four
bytes per texel. This mode has a materially higher cost than the ambient fix.
Cost scales with scene occluders and foliage overdraw; it is not a free change.

`python tools/rend2/test_foliage_transmission_gl.py` exercises the production
sprite fragment and shared transmission function in real OpenGL: zero source,
black baked lighting, front/rear light, blocked sunlight, cascade coverage,
transmission colour/opaque veins, both depth texture modes and unchanged alpha.
`test_foliage_sss_gl.py` also checks the existing vegetation permutations and
legacy scattering. SP and MP Release renderers are built from the same checkout. The model normal
regression renders adjacent triangles with opposite winding using the production
normal-side block: enabled direct or ambient leaf lighting removes the sign seam;
the disabled path retains its original result. Captures use `r_ignoreGLErrors 0`
and reject renderer errors, dispatch fallback and non-exact repeated controls.

The bulk UBO binder now skips blocks absent from the active program and handles
its unsigned -1 offset sentinel. Binding the unused temporal block of sprite
colour/depth permutations previously caused a GL error and disabled GPU culling.

See the [controlled comparisons](rendering-features/foliage.md#sunlight-through-thin-leaves)
and [capture receipt](../tools/rend2/feature_gallery/sessions/foliage-lighting-v2/validation.json).

## Design references

- [Epic: two-sided foliage shading](https://dev.epicgames.com/documentation/unreal-engine/shading-models-in-unreal-engine)
- [Kusternig: Real-time Rendering of Dynamic Vegetation](https://old.cescg.org/CESCG-2008/papers/VUT-Kusternig-Alexander.pdf)

These motivate a thin-leaf material with direct and indirect transmission,
rather than applying a skin diffusion blur to vegetation. The implementation
here uses the renderer's existing scene sources and a bounded optional canopy
visibility approximation, not the paper's precomputed leaf-transfer textures.

## Recorded normal-side diagnostic

These are the same fern camera with `r_autoFoliageDebug 3`: before uses the
original triangle-facing rule, after enables corrected direct leaf lighting.
The colours show the interpolated shading normal, not illumination intensity.
Separate overlapping cards can have different normals.

![Original normal-side selection](rendering-gallery/foliage/foliage-lighting-v2-ferns-normals-before.jpg)

![Corrected leaf-side selection](rendering-gallery/foliage/foliage-lighting-v2-ferns-normals-after.jpg)

Measured GPU scopes and exact controls are in the [v2 capture receipt](../tools/rend2/feature_gallery/sessions/foliage-lighting-v2/README.md).
