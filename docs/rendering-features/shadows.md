# Shadows

[All rendering settings](../rendering-features.md)

Realtime shadows from the sun and from dynamic lights, and the small contact shadows between them. The map's baked shadows are always there; these settings add shadows that move.

## Sun shadows

Characters, props and the world cast realtime sun shadows that move with them. Shadows are sharp where an object touches the ground and soften with distance, like real sunlight, and they no longer crawl and flicker when the camera moves.

*Original Rend2 feature, improved here:* `r_sunShadowMode 0` keeps Rend2's own sun shadows, mode 1 is this build's stable soft shadows.

**Stock maps don't get realtime sun shadows by default.** Rend2 only draws them on maps whose sky shader has the Rend2 keyword `q3gl2_sun`, and stock JKA maps don't. `r_forceSun 1` turns them on with the map's own sun direction. Many other features use the sun too — character sun lighting, sun light in fog, atmosphere, clouds — and need the same.

**Cost:** medium; wide, high-quality soft shadows can be heavy.

- `r_forceSun 0` — 1 realtime sun on maps without `q3gl2_sun`. (2 is a test mode: the sun circles the sky.)
- `r_forceSunAmbientScale 0.5` — with `r_forceSun`: brightness left in shadow; 0 black shadows, 1 no shadows.
- `r_sunShadowMode 0` *(restart)* — **0** Rend2's original shadows, **1** the improved ones described here. Everything below in this section needs 1.
- `r_shadowPCSS 1` — soft shadows that harden near contact; 0 uniformly soft edges.
- `r_shadowPCSSQuality 1` — 0 low, 1 high, 2 ultra.
- `r_sunShadowAlphaCasters 1` *(restart)* — leaves, grates, grass and other see-through textures cast shadows with holes, not solid blocks.
- `r_sunShadowCache 1` *(restart)* — reuse static world shadows instead of redrawing them every frame: **0** off, **1** exact reuse (default), **2** scrolling cache, **3** scrolling cache with saved pages. 2 and 3 are experimental.

**Compare:** `r_shadowPCSSCompare` — 1 split screen (uniformly soft edges left), 2 uniformly soft edges. The improved shadows themselves have no compare cvar: the two kinds use different shadow maps, so only `vid_restart` switches `r_sunShadowMode`.

**How it works.** The sun's view is rendered into several shadow maps (cascades), each covering a larger area farther from the camera. Their position is snapped so the shadow texels don't swim, and neighbouring cascades are blended. PCSS (percentage-closer soft shadows) finds how far each shadowed point is from its blocker and widens the blur accordingly.

- `r_shadowSunAngularDiameter 0.53` — apparent size of the sun in degrees; larger gives softer shadows.
- `r_shadowPCSSMaxPenumbra 32` — upper limit of the softness, in world units.
- `r_shadowCascadeBlend 0.10` — width of the blend between cascades.
- `r_forceSunLightScale 1.0`, `r_forceSunMapLightScale 1.0` — with `r_forceSun`: sun and lightmap brightness.

Bias settings fix two opposite artifacts: dark speckles on lit surfaces ("acne") when too low, and shadows detached from their objects ("peter-panning") when too high.

- `r_shadowDepthBias 0.15` — constant offset, in world units.
- `r_shadowNormalBias 0.75` — offset along the surface normal, in shadow-map texels.
- `r_shadowSlopeBias 1.0` — extra offset on surfaces at a steep angle to the sun.
- `r_shadowReceiverBiasClamp 4.0` — limit on that slope correction.

**Debug**

- `r_shadowDebug 1..13` — cascades, depth, filtering, blockers, penumbra, PCSS, contact, final, bias, point shadows, character receivers, model sun split, character layers.
- `r_sunShadowVerify 1` — compare cached sun shadows with a full redraw on the next frame; 2 every frame (slow).
- `r_sunShadowBenchmark <frames>` — time that many frames without debug readbacks.

Design notes: [rend2-shadows2.md](../rend2-shadows2.md), [cache validation](../rend2-sun-shadow-cache-validation.md).

<!-- gallery:shadows/sun-shadows -->
**Before / after:** vjun1, Standing beside the RavenвЂ™s Claw, looking across its landing gear. r_forceSun 0 / 1 demonstrates the stock-map opt-in, including direct lighting and shadows together. Improved shadow mode 1 stays selected in both images; this is not a comparison of shadow-map implementations. Puddles disabled.

![Stock baked lighting, realtime sun disabled](../rendering-gallery/shadows/sun-shadows-before.jpg)

![Realtime sunlight and landing-gear shadows](../rendering-gallery/shadows/sun-shadows-after.jpg)
<!-- /gallery:shadows/sun-shadows -->

## Character sun shadows

A soft shadow that suits a building makes a character's shadow look blurry and detached, and broad scenery shadows wash out a character's own contact shadow. Characters and other models can be drawn into a separate sharp shadow layer and combined with the softer scenery shadows. Needs `r_sunShadowMode 1`.

- `r_sunShadowModelLayer 0` *(restart)* — **0** one shared shadow. **1** a separate sharp layer for models (characters, NPCs, MD3 props). **2** the older variant: harder edges where character shadows meet scenery.
- `r_shadowCasterLod 0` — 1: characters cast shadows with the same detail level you see. By default the shadow uses the detail level for its own distance, which can make it look simpler than the model.

**Compare:** `r_sunShadowModelLayerCompare 2` — one shared shadow. No split screen: a model is drawn into one shadow map or the other.

**Debug**

- `r_shadowDebug 11`, `12`, `13` — character receivers and casters, sun on characters (`r_entitySunLight`), model layer.
- `r_shadowCasterStats 1` — print character shadow casters and their detail levels once per second.

Design notes: [rend2-character-shadows.md](../rend2-character-shadows.md).

<!-- gallery:shadows/character-sun-shadows -->
Kyle stands on the snow at the Hoth mission entrance. An 8-degree test sun softens the scenery shadow so the difference is readable at the boots. Contact shadows, GTAO and SSGI are bypassed throughout.

![Kyle and the scenery share a soft sun shadow map](../rendering-gallery/shadows/character-sun-shadows-before.jpg)

![Kyle casts a sharper shadow in the separate model layer](../rendering-gallery/shadows/character-sun-shadows-after.jpg)
<!-- /gallery:shadows/character-sun-shadows -->

## Contact shadows

Adds small sun shadows where the shadow maps are too coarse: under feet, behind small props, in carved detail. Needs realtime sun (see above).

**Cost:** light to medium.

- `r_contactShadows 0` — 1 on. Turning it on from off needs `vid_restart`.
- `r_contactShadowLength 16` — how far a contact shadow reaches, in world units.
- `r_contactShadowStrength 0.85` — darkness.
- `r_contactShadowSoft 0` — 1 softer edges.

**Compare:** `r_contactShadowsCompare` — 1 split screen (none left), 2 off.

**How it works.** For each pixel the shader steps a short way toward the sun through the on-screen depth image and checks whether something is in front. It can't see objects outside the screen.

- `r_contactShadowSteps 12` — steps per ray.
- `r_contactShadowThickness 6` — assumed thickness of what blocks the ray.

**Debug**

- `r_aoDebug 6` — contact shadows only.

<!-- gallery:shadows/contact-shadows -->
A close view of Kyle’s boots shows the narrow contact shadow on the snow. Contact length is 32 and strength is 1. The shared soft sun shadow, snow, camera and lighting are held constant.

![Soft shadow map around Kyle’s boots](../rendering-gallery/shadows/contact-shadows-before.jpg)

![Screen-space contact darkens the boot-to-snow junction](../rendering-gallery/shadows/contact-shadows-after.jpg)
<!-- /gallery:shadows/contact-shadows -->

## Dynamic light shadows

Sabers, explosions and other dynamic lights can cast realtime shadows.

*Original Rend2 feature:* this build adds the caches and faster submission below; several features here build on it.

**Cost:** medium to heavy, depending on how many lights cast shadows.

- `r_dlightMode 1` *(restart)* — 2 dynamic lights cast shadows. With [Forward+](lighting.md#many-dynamic-lights-forward), `r_forwardPlusMaxShadowLights` limits how many.
- `r_dlightShadowBias 0` — 1 a more consistent offset, with less shadow acne and fewer detached shadows.

The scene-walk and layered-submission optimizations below are enabled by default. Both point-shadow caches remain opt-in after fresh exact-depth checks reported unresolved differences. Their capability checks retain the per-face/full-redraw fallback. Switch them directly; none needs a restart. A saved explicit 0 in an existing config is preserved. See the [2026-11-23 audit](../rend2-optimization-defaults.md) for coverage and limitations:

- `r_shadowCache 0` — 1: reuse a light's shadow while nothing in it changes; 2 compares one frame with a full redraw.
- `r_shadowStaticCache 0` — 1: keep the static world part and redraw only moving objects over it. Needs OpenGL 4.3 or `ARB_copy_image`.
- `r_shadowPointCull 1` — 1: skip the shadows of point lights that reach nothing in view.
- `r_shadowSinglePass 1` — 1: walk the scene once per light instead of once per cube face.
- `r_shadowLayered 1` — 1: share submission and a layered target across cube faces where supported. The geometry is still drawn once per covered face.

**How it works.** Each shadowed light renders the scene into a cube of six depth images. The caches above skip redrawing parts that haven't changed.

**Debug**

- `r_shadowDebug 10` — point-light shadow visibility.
- `r_shadowCache 2`, `r_shadowStaticCache 2` — compare full-slot reuse or static-world split with a full redraw in the same scene (slow). Both reset to 1 after the check; set them back to 0 to return to the default.
- `r_shadowVerify 1` — draw every cube both ways on the next frame and print differences.
- `r_shadowStats 1` — CPU cost of shadow and camera views, once per second.

<!-- gallery:shadows/dynamic-light-shadows -->
Three stationary renderer point lights illuminate Kyle from the right. The Forward+ shadow budget switches between 0 and 4 with dynamic-light mode 2 active throughout. Sunlight and screen-space contact shadows are bypassed.

![Three fixed test point lights cast light across the snow with a shadow budget of zero](../rendering-gallery/shadows/dynamic-light-shadows-before.jpg)

![The same lights cast Kyle’s shadow across the snow](../rendering-gallery/shadows/dynamic-light-shadows-after.jpg)
<!-- /gallery:shadows/dynamic-light-shadows -->

## Ray traced shadows

Sun and selected dynamic lights can trace the scene's real triangles for shadow edges, including rigid props and skinned characters. This is a software BVH tracer using OpenGL shaders; it does not need an RTX card. Shadow maps still cover fog, water and unsupported casters. Enable realtime sun first for sun shadows (`r_forceSun 1` on stock maps).

**Cost:** heavy; depends on resolution, scene complexity, character count and traced lights.

- `r_sunShadowMode 0` *(restart)* — 2 ray traced sun; 1 is the stabilized shadow-map mode above.
- `r_dlightMode 1` *(restart)* — 3 ray traced dynamic-light shadows; unselected lights retain shadow cubes.
- `r_rtShadowsSoft 1` — soft edges with frame accumulation/filtering; 0 hard shadows.
- `r_rtShadowsHybrid 1` — sun: trace near shadow-map edges and let cascades decide clear areas. Faster, but very thin casters can be missed there; 0 traces every pixel.
- `r_rtShadowsCompute 1` — use compacted GL 4.3 compute work where available; 0 uses the GL 3.2 full-screen path.
- `r_rtShadowsHalfRes 0` *(restart)* — 1 trace one pixel per 2×2 block; soft mode rotates samples over frames.
- `r_rtShadowsResidual 1` — retain shadow-map shadows for cutouts, plants, moving shaders and characters outside tracing limits. 0 removes those surface shadows.
- `r_rtShadowsMaxCharacters 8`, `r_rtShadowsCharacterDistance 2048` — nearest characters traced and their camera distance limit.
- `r_rtShadowsMaxLights 4` — most important dynamic lights to trace, 0–4.
- `r_rtShadowsLightRadius 4` — light-source radius for soft dynamic shadows. Sun softness uses `r_shadowSunAngularDiameter`.
- `r_rtShadowsBias 1` — ray-origin offset scale; raise against speckles, lower against detached contact shadows.

**Compare:** `r_rtShadowsCompare 2` — use sun shadow maps instead of traced sun shadows. `r_rtLightShadowsCompare 2` — use dynamic-light shadow cubes instead of tracing. Neither supports split screen; both switch live while their traced mode stays enabled.

**Debug**

- `r_rtShadowsStats 1` — traced instances, skinned triangles, dropped models and CPU cost.
- `r_rtShadowsDebug 1..5` — sun visibility, light visibility, this frame's rays, BVH traversal, hybrid decisions.
