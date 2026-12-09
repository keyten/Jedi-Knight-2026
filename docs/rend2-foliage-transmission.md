# Sunlight through thin leaves

`r_foliageTransmission 1` enables thin-surface sunlight transmission for grass,
fern fronds and tree leaf cards in SP and MP rend2. The archived boolean defaults
to **0** and changes immediately. It takes precedence over `r_foliageSSS` when both
are enabled. Wind and plant simulation are independent.

The back of a leaf receives tinted sunlight from its opposite side. This is a
local BTDF approximation: a rear-hemisphere cosine and a broad forward lobe,
with an absorption colour. It preserves the diffuse texture's silhouette alpha,
opaque depth testing and existing sorting. It does not use alpha blending,
refraction, screen-space diffusion or an extra rendering pass.

## Lighting and coverage

The contribution uses the scene's direct sun colour independently of baked
vertex colour or lightmaps. Even grass with black baked lighting can receive
sunlight. Mode 1 uses the legacy unit solar source; forced sun also respects
`r_forceSunLightScale`. Physical mode applies the world's legacy calibration
once. Use `r_sunlightMode 1` or `2` with an available map sun, or `r_forceSun 1`.

Model leaves reuse their cascade, contact, parallax and liquid sun visibility.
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

There are no new render targets, geometry, blur passes or additional sun shadow
renders. Models reuse already computed visibility. Backlit grass fragments use
up to four raw depth fetches (or one hardware comparison lookup in legacy mode).
An authored transmission map adds one texture lookup. Disabled mode skips these
lookups; the programs retain a uniform branch and a few sprite varyings.
Cost scales with visible foliage overdraw. No game frame-time improvement or
fixed performance percentage is claimed.

`python tools/rend2/test_foliage_transmission_gl.py` exercises the production
sprite fragment and shared transmission function in real OpenGL: zero source,
black baked lighting, front/rear light, blocked sunlight, cascade coverage,
transmission colour/opaque veins, both depth texture modes and unchanged alpha.
`test_foliage_sss_gl.py` also checks the existing vegetation permutations and
legacy scattering. SP and MP Release renderers are built from the same checkout.

See the [controlled comparisons](rendering-features/foliage.md#sunlight-through-thin-leaves)
and [capture receipt](../tools/rend2/feature_gallery/sessions/foliage-transmission/validation.json).
