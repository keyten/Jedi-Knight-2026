# Characters and animation

[All rendering settings](../rendering-features.md)

How characters, NPCs and other models are lit, skin and hair materials, and how bodies move at joint limits.

## Light across the body

Characters aren't lit by the map's lightmaps. Instead the map stores a 3D grid of light samples (the light grid), each with an ambient color, a main light color and that light's direction. The original game picks **one** sample at the character's position and lights the whole body with it, so a character walking through a doorway changes brightness all at once, and an arm in a beam of light is no brighter than the rest.

**Cost:** light for mode 1, medium for mode 2.

- `r_entityLightGrid 0` *(restart)* — **0** one sample per character (original). **1** three samples at feet, waist and head height, blended up the body: a character standing in a shaft of light gets a lit head and dark legs. **2** every pixel takes its own smoothly interpolated grid sample: light changes across the body and along outstretched limbs.
- `r_entityLightProbes 1` *(restart)* — mode 2 only. The grid stores one main light direction plus flat ambient; this turns each sample into a smooth directional light, so the lit side wraps naturally around the body and the shadowed side isn't uniformly flat.

**Compare:** `r_entityLightGridCompare 2` — one sample per model. No split screen: a model takes its light one way for the whole body.

**Debug**

- `r_entityLightGridDebug 1..11` *(restart)* — ambient, main light, direction, validity, grid cell, the three modes, the difference between them, probe brightness and direction.

To add current shader and area-light emission, see [Material lights on characters and moving objects](lighting.md#material-lights-on-characters-and-moving-objects). Its separate live SH probes work with any grid mode or the prepared reflected-light path. They do not replace the baked grid or require recompiling the map.

Design notes: [rend2-grid-reconstruction-removal.md](../rend2-grid-reconstruction-removal.md).

<!-- gallery:characters/light-across-the-body -->
A stock Jedi stands in the doorway of t3_stamp. The fixed pose and doorway lighting make it possible to compare the shoulders, sleeves and boots. The prop in the foreground also responds to the per-entity light grid.

![Single light-grid sample for the whole character](../rendering-gallery/characters/light-across-the-body-before.jpg)

![Light-grid shading varies across the torso, sleeves and boots](../rendering-gallery/characters/light-across-the-body-after.jpg)
<!-- /gallery:characters/light-across-the-body -->

## Multiple lights on characters

A trooper next to a glowing panel can catch warm light on one arm and blue light from a passing saber on the other. Each character samples the lights around their own body. A blaster bolt or explosion contributes when the game effect submits a light. A bright sprite alone may have no light attached.

**Getting started**

Use a build with the character lighting controls. Enable Forward+, the depth prepass and local lights together. Reload the map after the restart.

```cfg
set r_forwardPlus 1
set r_depthPrepass 1
set r_dlightMode 2
set r_ltcAreaLights 1
set r_ltcAutoAreaLights 1
set r_ltcSaberAreaLights 1
set r_sunlightMode 1
set r_characterLightSources 31
set r_characterLighting 1
vid_restart
```

- `r_characterLighting 0` *(restart)* — **0** keeps the existing grid settings. **1** samples emissive materials at three heights on each Ghoul2 model. Forward+ shades local lights and the extended shape of area lights per pixel. Start here for close views.
- **2** also blends diffuse light from eligible unshadowed points, rectangles and lines through those three directional samples (L1 spherical harmonics). Nearby light can look softer. Specular highlights stay separate per light. Spotlights, the sun and shadowed blades retain per-pixel visibility.

**Choose the sources**

Add the values for the sources you want in `r_characterLightSources 31` *(restart)*.

- **1** — emissive surfaces such as wall panels.
- **2** — area lights (LTC), including ceiling lamps and saber blades.
- **4** — points and spotlights, including blaster fire and explosions.
- **8** — direct sunlight on maps with a sun.
- **16** — reflected light, environment maps and fallback fill.

Modes 1 and 2 bypass the original baked light grid for these characters. To use a prepared reflected field, enable `r_lightReconUse 1` and `r_lightReconEntities 1`. Without it, `r_characterAmbient 0.14` supplies neutral fill. Set it to 0 to inspect individual sources. Enabling this feature does not bake a new field. Unlit surfaces and menu models keep their existing appearance.

**Compare** — use mask 27 to remove point lights and spots from characters, or 23 to remove the sun. Return to 31 for all five groups. See [Armor detail in bright flashes](#armor-detail-in-bright-flashes) to adjust intense nearby lights.

**Cost and diagnostics**

- `r_characterEmitterCache 1` reuses unchanged emitter calculations and sampled texture masks. Moving models still update light positions and directions. Use 0 for a timing baseline or 2 to verify cached results against a fresh calculation.
- `r_characterLightProfile 0` — 1 logs CPU timings in microseconds. Mode 2 logs scene light counts, summed point colors and sun availability. Turn profiling off for frame benchmarks.

In a fixed t1_danger view with 43 character receivers at 960 × 540, the sum of the median CPU times for collecting level and model emitters fell from 3.06 to 0.89 ms with caching. A second comparison gave 4.44 to 1.03 ms. Total frame times varied substantially. These figures cover only emitter collection.

<!-- gallery:characters/multiple-lights-on-characters -->

![Before — Original character lighting on t1_danger (mode 0).](../rendering-gallery/characters/multiple-lights-on-characters-saber-before.png)

![After — Mode 1, mask 31. Compare the blue edge of the left arm and the warmer right side.](../rendering-gallery/characters/multiple-lights-on-characters-saber-after.png)

![Before — Hoth with direct sun disabled on characters (mask 23).](../rendering-gallery/characters/multiple-lights-on-characters-sun-before.png)

![After — Mask 31 restores highlights on the helmet, shoulder and thighs. Snow moves between captures.](../rendering-gallery/characters/multiple-lights-on-characters-sun-after.png)

<!-- /gallery:characters/multiple-lights-on-characters -->

## Armor detail in bright flashes

Look at the rectangular panel on the trooper’s back during a shot. A nearby light can turn the whole plate white. A soft limit keeps the red tint while revealing the panel edge, belt and shoulder seams.

- `r_characterPointLimit 0.5` works immediately in `r_characterLighting` modes 1 and 2. Set it to **0** to disable the limit. Try **0.95** for brighter peaks.

The renderer scales all three color channels together before shading the material or projecting light into the body probes. Light below one quarter of the limit keeps its original intensity. Brighter point lights gradually approach the limit. This applies to each point light on the character, including lights unrelated to combat. Several lights and glossy highlights can still add up.

The blade, spotlights, sunlight, level lighting and full-screen damage flash keep their original brightness. The bright core of the bolt is still visible.

**Compare** — both pairs use [Multiple lights on characters](#multiple-lights-on-characters) in mode 1 with mask 31 on t1_danger. Each pair holds the game time and light inputs fixed while the limit changes from 0 to 0.5. Camera shake can shift the explosion view slightly.

<!-- gallery:characters/armor-detail-in-bright-flashes -->

![Before — Blaster shot with the limit off. The back plate washes out.](../rendering-gallery/characters/armor-detail-in-bright-flashes-blaster-before.png)

![After — Limit 0.5. Red light still reaches the belt and shoulders. The bolt stays bright.](../rendering-gallery/characters/armor-detail-in-bright-flashes-blaster-after.png)

![Before — Explosion with the limit off. Large areas of armor turn white.](../rendering-gallery/characters/armor-detail-in-bright-flashes-explosion-before.png)

![After — Limit 0.5. The plates remain distinct through the damage flash. Camera shake shifts the view slightly.](../rendering-gallery/characters/armor-detail-in-bright-flashes-explosion-after.png)

<!-- /gallery:characters/armor-detail-in-bright-flashes -->

## Sun on characters

Needs realtime sun shadows ([`r_forceSun 1`](shadows.md#sun-shadows) on stock maps). The sky shader must also declare a sun direction and brightness (`sun`, `q3map_sun` or `q3gl2_sun`), and the light grid must contain enough samples aligned with it. Otherwise the renderer keeps the original grid lighting; `r_forceSun` alone does not supply this calibration. Stock examples with sun metadata include `t1_rail`, `t3_hevil`, `hoth2` and `t3_rift`.

The light grid merges the sun and every lamp into one main light whose direction is an average, rarely where the sun really is. When a character steps into a sun shadow, Rend2 just darkens that merged light, so the shading still comes from the wrong side and doesn't match the shadow on the ground.

**Cost:** light.

- `r_entitySunLight 0` *(restart)* — 1: take the sun out of the grid light and light models from the real sun direction, with per-pixel sun shadows. Only with `r_entityLightGrid 0`.
- `r_entityShadowAmbient 0` — in sun shadow the world loses its ambient light too, but characters keep theirs and look too bright. 0 darkens only the main light (original), 1 also the whole ambient, like the world, values in between partly.

**Compare:** `r_entitySunLightCompare 2` — the grid's merged light (no split screen: a model's light is split once per model). `r_entityShadowAmbientCompare` — 1 split screen, 2 off.

**Debug**

- `r_shadowDebug 12` — sun on characters.

<!-- gallery:characters/sun-on-characters -->
**Before / after:** t3_hevil, Standing on the middle tower walkway beside a frozen Kyle at the edge of sunlight. Sun mode 2, entity sun lighting enabled with the default light-grid mode 0. Exposure compensation +1; the map supplies sun metadata for light-grid calibration. Weapon and HUD hidden. The effect is subtle: inspect the upper body and face.

![Merged light-grid direction on the character](../rendering-gallery/characters/sun-on-characters-before.jpg)

![Calibrated sun direction and per-pixel sun visibility](../rendering-gallery/characters/sun-on-characters-after.jpg)
<!-- /gallery:characters/sun-on-characters -->

## Ambient light from the surroundings

A character's ambient light from the grid is one color from every side. With this, the side facing a bright wall or an open door gets more light and the side facing a dark corridor less. Uses the map's cubemaps, which are built at map load.

**Cost:** light; longer map loading.

- `r_diffuseIBL 0` *(restart)* — 1 on.
- `r_diffuseIBLStrength 1` — how strongly the direction modulates the ambient.

**Compare:** `r_diffuseIBLCompare` — 1 split screen (flat grid ambient left), 2 off.

**How it works.** For each cubemap the renderer computes how much light arrives from each direction. Models use that to vary the original grid ambient around the body; it modulates, rather than replaces, the map's lighting.

**Debug**

- `r_diffuseIBLDebug 1..5` — incoming light, modulation, old and new ambient, selected cubemap.

<!-- gallery:characters/ambient-light-from-the-surroundings -->
In the same t3_stamp doorway, ambient light changes the upper body and the top of the foreground prop. Per-pixel light-grid shading, the camera spotlight and exposure stay constant.

![Flat ambient from the light grid](../rendering-gallery/characters/ambient-light-from-the-surroundings-before.jpg)

![Directional ambient softens the transition across the lit shoulder and prop](../rendering-gallery/characters/ambient-light-from-the-surroundings-after.jpg)
<!-- /gallery:characters/ambient-light-from-the-surroundings -->

## Skin (subsurface scattering)

In real life light enters skin, scatters under it and comes out a few millimetres away, often reddened by blood. That's why faces have soft light-to-shadow transitions, and why ears and fingers glow red against a bright light. Without it skin looks like painted plastic. This works on existing characters: faces and hands of organic characters are recognized automatically. Droids, armor and fur are left alone.

**Cost:** light for mode 1, medium for mode 2.

- `r_skinSSS 0` *(restart)* — **0** off. **1** cheap soft falloff: light wraps a little further around the face, reds more than blues. An approximation, not real scattering. **2** real screen-space scattering: the skin's lighting is blurred over a few millimetres around each pixel, so pores and hard shadow edges soften while highlights stay sharp. Needs `r_hdr 1`.
- `r_skinSSSStrength 1` — mode 2: how much of the skin lighting is replaced by the scattered version.
- `r_skinSSSWidth 8` — mode 2: scattering distance in millimetres; 8 matches real skin.
- `r_skinSSSTransmission 0` — light shining through thin parts (ears, fingers) from behind; 0 off.
- `r_skinSSSMixedHeads 0` *(restart)* — 1: also scatter `*_head` textures, which mix face, hair and ears in one image. Eyes and hair may then blur.

**Compare:** `r_skinSSSCompare` — 1 split screen (no scattering left), 2 off.

**Mod authors:** `skinScatter <0..1>` sets a material's scattering strength (0 turns it off); `skinMask <image>` limits it to skin on a mixed texture (red channel).

**How it works.** Mode 2 renders the scene, then blurs only the diffuse light of skin pixels with a skin-shaped profile, in two passes, stopping at depth and normal edges so the blur doesn't leak onto the background. Mode 1 just changes the shading falloff per color channel.

- `r_skinSSSQuality 1` — blur taps per pass: 0 = 11, 1 = 17, 2 = 25.
- `r_skinSSSFollowSurface 1` — how strongly depth and normal edges stop the blur.
- `r_skinSSSWrap 0.3` — mode 1: how far light wraps.

**Debug**

- `r_skinSSSDebug 1..8` — classification, skin mask, raw skin lighting, blur passes, final change, everything but skin, blur radius.
- `r_skinSSSList [used|all|skin]` — which materials scatter and why.
- `r_skinSSSKernel` — print the blur profile.

Design notes: [rend2-skin-sss.md](../rend2-skin-sss.md).

<!-- gallery:characters/skin-subsurface-scattering -->
**Before / after:** t3_stamp, Standing on the factory floor in front of a frozen Kyle. Controlled fixture: three stationary point lights behind the character. Skin mode 2, strength 1, width 8 and optional transmission 1. This deliberately isolates the approximate transmission response; it is not a demonstration of the default diffusion blur alone.

![Skin scattering and transmission bypassed](../rendering-gallery/characters/skin-subsurface-scattering-before.jpg)

![Optional approximate backlight transmission enabled](../rendering-gallery/characters/skin-subsurface-scattering-after.jpg)
<!-- /gallery:characters/skin-subsurface-scattering -->

## Hair and eyes

Hair gets a stretched highlight shaped by the strand direction, like real hair, and eyes a smooth wet shine, where a material supports it. On stock models that is only the few hair surfaces named exactly `hair`/`hairs` (some Jedi, Ugnaught and Weequay heads). Most stock hair is painted into the head texture, and eyes share textures with the face, so they need modded assets.

**Cost:** light, on these materials only.

- `r_materialModels 0` — 1 on.

**Compare:** `r_materialModelsCompare` — 1 split screen (the standard material left), 2 off.

**Mod authors:** declare `materialType hair` or `materialType eye` inside a lit stage; `materialType standard` opts out. `materialMap` holds hair direction in RG and coverage in B. On a mixed skin/eye texture use the same image as `skinMask`.

**How it works.** Hair reflects light differently along and across the strand direction, which stretches the highlight. Eyes use a smooth, non-metallic surface — a wet highlight, not a simulated eyeball.

**Debug**

- `r_materialModelDebug 1..7` — type, tangent, bitangent, hair direction, hair highlight, eye highlight, mask.

Design notes: [rend2-hair-eye-materials.md](../rend2-hair-eye-materials.md).

## Smoother cinematic characters

Close player and NPC bodies in scripted SP cinematics get smoother outlines, reducing visible triangle corners on heads and shoulders. It follows the original normals; it adds no sculpted detail and changes no collision or animation. Needs `r_gl43 1` and GPU tessellation support.

**Cost:** medium to heavy; grows quickly with the subdivision level and number of selected characters.

- `r_phongTessellation 0` — 1 on.
- `r_phongTessMaxCharacters 1` — nearest visible bodies to smooth; 0 disables selection.
- `r_phongTessDistance 160` — maximum camera distance in game units; fades over the last quarter.
- `r_phongTessGameplay 0` *(restart)* — 1 also during gameplay. MP needs this because it has no SP scripted-camera signal.
- `r_phongTessLevel 4` — subdivisions per edge, 2–16.
- `r_phongTessStrength 0.5`, `r_phongTessMaxDisplacement 1` — smoothing strength and displacement limit in world units.

**Compare:** `r_phongTessellationCompare` — 1 split screen, 2 off.

**How it works.** Triangles are subdivided after skinning and projected toward their vertex tangent planes. Creases and material seams are preserved. Color, depth and motion use the same shape; shadow maps keep the original mesh. Unsupported material effects and view models keep their original path. SP needs the updated game DLL as well as the renderer; MP needs the updated cgame.

**Debug**

- `r_phongTessDebug 1..3` — selection statistics, selected bodies, displacement.

Design notes: [rend2-phong-tessellation.md](../rend2-phong-tessellation.md).

<!-- gallery:characters/smoother-cinematic-characters -->
**Before / after:** t3_stamp, Standing on the factory floor for a close three-quarter portrait of Kyle. Kyle is spawned and frozen for this controlled portrait, with a fixed white side light. Gameplay tessellation enabled, level 4, strength 0.5; FOV 50. Both the camera and NPC stand on the floor at Z 64.

![Original character triangles](../rendering-gallery/characters/smoother-cinematic-characters-before.jpg)

![Phong-smoothed head and shoulder silhouette](../rendering-gallery/characters/smoother-cinematic-characters-after.jpg)
<!-- /gallery:characters/smoother-cinematic-characters -->

## Feet on the ground (foot IK)

The original animations are made for flat floors. On stairs, slopes and ledges the lower foot hangs in the air and the upper one sinks into the ground, and feet always stay level, even on a steep hillside. With foot IK each foot finds the ground under it: the hips drop to the lower foot, the other knee bends, and a foot standing on the ground tilts along the slope. Works for the player and every human NPC, in SP and MP.

**Cost:** light (CPU): three short traces per visible character per frame.

- `r_footIK 0` — 1 on.
- `r_footIKLock 0` — 1: a foot standing on the ground sticks to its spot while the character moves, so feet don't slide when the walk animation is slower or faster than the movement. The foot lets go when the animation lifts it.
- `r_footIKLockSlide 12` — with locking: a held foot lets go when the animated foot is this many units away.
- `r_footIKMaxStep 18` — the largest height difference a foot follows, up or down, in game units (18 = one stair step).
- `r_footIKAlign 35` — the largest tilt of a foot onto a slope, in degrees; 0 keeps feet level.

**Compare:** `r_footIKCompare 2` — the feet as animated. No split screen: a pose is computed one way.

**How it works.** Once per frame the renderer finds what each character stands on, then traces the ground under each animated foot. The hips drop by the lowest foot's offset, each leg is bent with two-bone IK so its ankle reaches the ground, and a planted foot is turned to the ground's slope. Everything is smoothed over a few frames and fades out while jumping or falling. Only the displayed pose changes, and things attached to the body, such as a saber in the hand, follow it; collision, movement and animation choice don't. Needs the standard humanoid skeleton; ragdolls are left alone.

**Debug**

- `r_footIKDebug 1` — ground heights, hip drop and foot locks per character, twice a second.

Design notes: [rend2-foot-ik.md](../rend2-foot-ik.md).

<!-- gallery:characters/feet-on-the-ground-foot-ik -->
**Before / after:** yavin1b, A frozen Kyle standing across a 27° grass slope, seen from downhill. Foot IK on, foot locking off; first person with the weapon hidden so the player stays out of frame. Exposure compensation +1, FOV 65. Watch the feet: as animated they hang above the slope at different heights; with foot IK the hips drop, the downhill foot reaches the ground and the uphill knee bends.

![Feet as animated, hanging above the slope](../rendering-gallery/characters/feet-on-the-ground-foot-ik-before.jpg)

![Both feet on the slope, uphill knee bent](../rendering-gallery/characters/feet-on-the-ground-foot-ik-after.jpg)
<!-- /gallery:characters/feet-on-the-ground-foot-ik -->

<!-- video:characters/feet-on-the-ground-foot-ik -->
<!-- Reserved: a walking comparison of r_footIKLock 0 / 1 (feet sliding vs held). -->
<!-- /video:characters/feet-on-the-ground-foot-ik -->

## Joint volume (dual quaternion skinning)

Bent and twisted joints keep their volume. The original skinning blends the bone matrices at each vertex, so a knee or hip bent far, or a forearm twisted, pinches thin, and a twist near 180° collapses the limb to a sliver (the "candy wrapper" look). Dual quaternion skinning keeps the joint's volume, but with the stock weights (painted for the original skinning) the outside of a bend bulges. Optimized centers of rotation (mode 2) keep the volume with less of that bulge where a joint's weights spread wide, such as hips, seat and shoulders. On a hinge with a short blend, like Kyle's knee, both modes give nearly the same shape: the boxy knee there comes from the model's few edge loops, which no skinning method can add. It applies to every Ghoul2 model: players, NPCs, creatures. Works in SP and MP.

**Cost:** light while playing. The vertex shader does more math per vertex for skinned models; bone data stays the same size. Mode 2 adds one vertex stream and computes the centers when a model loads: about 20 ms per player model (t3_stamp: 18 models, 0.36 s).

- `r_g2DualQuat 0` *(restart)* — 1 dual quaternions, 2 optimized centers of rotation.

**Compare:** `r_g2DualQuatCompare 2` — the original linear skinning, without `vid_restart`. No split screen: a vertex is skinned one way.

**How it works.** Each bone's matrix is turned into a rotation (quaternion), a translation and a scale along each axis. Mode 1 blends the four bones of a vertex as dual quaternions, which keeps the result a rigid rotation instead of an average of matrices that shrinks. Mode 2 (Le & Hodgins 2016) gives every vertex a center of rotation, computed at load from the triangles whose skinning weights resemble its own: the vertex turns by the blended rotation about that center, and the center moves the way the original skinning moves it. Either way the blend is turned back into a matrix, so normals, tangents, motion vectors and shadow passes use it unchanged. Ray traced shadows skin their copy of the model the same way. Bolted items, collision and animation are not affected.

Design notes: [rend2-g2-dual-quat.md](../rend2-g2-dual-quat.md).

<!-- gallery:characters/joint-volume-dual-quaternion-skinning -->
**Before / after:** t3_stamp, Kyle (the player, third person) kneeling, seen from the side with the bent knees and hips in front. `r_g2DualQuat 2`; one frozen pose, the pair switches `r_g2DualQuatCompare` live. Exposure compensation +2, FOV 50. Watch the raised thigh, the seat and the kneeling leg: as originally skinned they pinch thin; with centers of rotation they stay full. The knee on the floor keeps its box shape in every mode; that is the mesh.

![Original linear skinning: the bent thigh and hip pinch](../rendering-gallery/characters/joint-volume-dual-quaternion-skinning-before.jpg)

![Optimized centers of rotation: the bent thigh, seat and kneeling leg keep their volume](../rendering-gallery/characters/joint-volume-dual-quaternion-skinning-after.jpg)
<!-- /gallery:characters/joint-volume-dual-quaternion-skinning -->

## Softer ragdolls

When a character dies, the ragdoll swings its limbs until each joint hits its hard limit and stops dead, so bodies look stiff and snap. With soft limits a limb slows down as it nears the end of its range and springs back a little. Works in SP and MP.

**Cost:** light (CPU), only while ragdolls are active.

- `r_ragSoftLimits 0` — 1 on.
- `r_ragSoftLimitZone 0.18` — how much of the end of each joint range is springy.
- `r_ragSoftLimitStiffness 0.25` — spring strength.
- `r_ragNeutralPull 0.0002` — weak pull toward the joint's middle position.

The original hard limit stays as the final stop.

**Compare:** `r_ragSoftLimitsCompare 2` — the hard limits only. No split screen: a ragdoll is simulated one way.

## Softer animation (SP)

Animated limbs ease in and rebound slightly when they reach the end of their usual movement, instead of stopping abruptly. Works with the existing animations; single player only.

**Cost:** light (CPU), plus a one-time scan of the animation files.

- `r_animSoftLimits 0` — **0** off, **1** all characters, **2** everyone except the player.
- `r_animSoftLimitBounce 0.35` — how much a stopped motion bounces back.
- `r_animSoftLimitZone 0.18` — width of the soft zone at each end of the range.
- `r_animSoftLimitMargin 0.1` — extra range allowed beyond the measured motion; applied when the animations are scanned.

**Compare:** `r_animSoftLimitsCompare 2` — the unmodified animation. No split screen: a pose is computed one way.

**How it works.** The renderer scans each animation file once to measure how far every joint moves, then eases motion near those limits. Only the displayed pose changes; gameplay and animation choice don't.

**Debug**

- `developer 1` — print the range-scan results.
