# Grass, plants and wind

[All rendering settings](../rendering-features.md)

Grass and plants that look fuller, sway in a shared breeze, bend when you walk through them, and react to the Force and to sabers. Features that move geometry or simulate plants apply to the whole world, so their compare cvars have no split screen: `2` switches a feature off without touching its setting. Two kinds of vegetation exist in JKA:

- **Grass** (Yavin and similar maps) is made of "surface sprites": small flat pictures scattered over the ground by the map's shaders.
- **Plants** — ferns, bushes, vines, leaf cards — are ordinary 3D models (MD3). The renderer has to recognize them first ([below](under-the-hood.md#recognizing-stock-plants)).

## Sunlight through thin leaves

Grass blades, fern fronds and tree leaves transmit tinted light from either
side. Sunlight and the softer light of the surroundings both contribute, so
leaves inside a crown can receive light without turning into glowing objects.
Leaf cards keep their authored smooth lighting normals as the camera moves,
avoiding normal-sign seams at grazing views. This does not alter model geometry. Bark and ordinary opaque objects keep their own materials.

- `r_foliageTransmission 0` - **0** off (default), **1** corrected two-sided sun transmission. Saved; changes immediately.
- `r_foliageAmbientTransmission 0` - **0** off (default), **1** ambient light through leaves. Saved; changes immediately; independent of the sun mode.
- `r_foliageShadowTransmission 0` - **0** off (default), **1** optional filtered sun through the canopy. Saved; needs `r_sunShadowMode 1` and **`vid_restart`**.

**Recommended inexpensive setup:** enable the first two settings. Add the third
for filtered sunlight behind other leaves. Solid scenery still blocks it; this
is a canopy approximation, not light transport through every individual leaf.
Sunlight needs a map sun or `r_forceSun 1` and `r_sunlightMode 1` or `2`.
Direct transmission takes precedence over the older `r_foliageSSS` approximation.
Wind and plant interaction are independent.

**Cost:** direct and ambient modes add no geometry, render targets or blur passes.
Ambient models use their existing grid/probe lighting; stock grass uses its baked
irradiance estimate. The optional canopy mode adds three reduced-resolution
shadow views and receiver lookups, so it has a higher cost. With ray traced sun,
models reuse its visibility and grass retains ambient transmission only.

Details, material maps and limits: [foliage lighting](../rend2-foliage-transmission.md).

<!-- gallery:foliage/sunlight-through-thin-leaves -->
**Controlled in-game before / after:** stock yavin1b, native 1920 x 1080, hidden
window and strict OpenGL error checking. Sun, +2.5 EV and frozen scene stay the
same. Before: direct and ambient transmission off. After: both on, with the
optional canopy mode enabled. FOV: grass 45, fern 30, tree 20 degrees. No wind,
interaction, legacy SSS, bloom or grading. Characters are hidden; grass sprites
are hidden in model close-ups. Every repeated off control is pixel exact.

**Grass.** Two-sided leaf lighting and ambient illumination.

![Before: Grass, leaf lighting off](../rendering-gallery/foliage/foliage-lighting-v3-grass-before.jpg)

![After: Grass, two-sided leaf lighting on](../rendering-gallery/foliage/foliage-lighting-v3-grass-after.jpg)

**Fern.** Camera-independent authored normals, sun transmission and softer ambient light.
Original leaf intersections and texture boundaries remain visible.

![Before: Fern, leaf lighting off](../rendering-gallery/foliage/foliage-lighting-v3-ferns-before.jpg)

![After: Fern, two-sided leaf lighting on](../rendering-gallery/foliage/foliage-lighting-v3-ferns-after.jpg)

**Tree leaves.** Ambient light and filtered sun reach the foliage inside the crown.

![Before: Tree leaves, leaf lighting off](../rendering-gallery/foliage/foliage-lighting-v3-trees-before.jpg)

![After: Tree leaves, two-sided leaf lighting on](../rendering-gallery/foliage/foliage-lighting-v3-trees-after.jpg)

Settings, mode controls, normal diagnostics and GPU timings:
[foliage lighting validation](../../tools/rend2/feature_gallery/sessions/fern-shading-root-cause/README.md).
<!-- /gallery:foliage/sunlight-through-thin-leaves -->

## Light through leaves and grass

For sunlight independent of baked brightness, use [Sunlight through thin leaves](#sunlight-through-thin-leaves).

Leaves can transmit a little light instead of appearing like solid, opaque cards.
SSS softens their diffuse lighting and adds a tinted glow when light is behind
the leaf. Works on grass sprites, fern fronds and recognized tree leaves;
trunks and bark keep their original shading.

- `r_foliageSSS 0` — **0** off (default), **1** on. Saved setting; changes immediately.
- Works independently of wind and plant interaction. Models are recognized by
  the conservative vegetation classifier automatically; `r_autoFoliage 2` also
  admits its broader leaf-card classification.

**Cost:** light; a local thin-leaf approximation with no extra render targets or
blur passes. Grass uses its existing baked illumination. Model SSS uses per-pixel
lighting; fast vertex lighting and LTC area-light integrals keep their existing response.

**Sunny stock-map test:** enable `r_forceSun 1` before comparing. Keep the sun
and exposure identical in both views. Transmission now also works on baked-lit
ferns in the default `r_sunlightMode 1`.

Design notes and limitations: [rend2-foliage-sss.md](../rend2-foliage-sss.md).

<!-- gallery:foliage/light-through-leaves-and-grass -->
**Sunlit in-game before / after:** stock yavin1b, native 1920 x 1080,
`r_forceSun 1` in **both** images. Fixed exposure +2.5 EV, 45 degree FOV and
shader time 1300 ms. The only change within a pair is `r_foliageSSS 0` / `1`.
Surface-sprite grass is hidden in both model close-ups. Every repeated off
capture is pixel exact. The original comparisons have been replaced after
fixing transmission on baked-lit ferns and back-facing leaves.

**Grass.** Sun on; SSS off / on.

![Before: Grass, sun on, SSS off (yavin1b)](../rendering-gallery/foliage/foliage-sss-sun-grass-before.jpg)

![After: Grass, sun on, SSS on (yavin1b)](../rendering-gallery/foliage/foliage-sss-sun-grass-after.jpg)


**Fern leaves.** Sun on; SSS off / on.

![Before: Fern leaves, sun on, SSS off (yavin1b)](../rendering-gallery/foliage/foliage-sss-sun-ferns-before.jpg)

![After: Fern leaves, sun on, SSS on (yavin1b)](../rendering-gallery/foliage/foliage-sss-sun-ferns-after.jpg)


**Tree leaves.** Sun on; SSS off / on.

![Before: Tree leaves, sun on, SSS off (yavin1b)](../rendering-gallery/foliage/foliage-sss-sun-trees-before.jpg)

![After: Tree leaves, sun on, SSS on (yavin1b)](../rendering-gallery/foliage/foliage-sss-sun-trees-after.jpg)

Capture settings, subject masks and checks: [foliage SSS validation](../../tools/rend2/feature_gallery/sessions/foliage-sss/README.md).
<!-- /gallery:foliage/light-through-leaves-and-grass -->

## Fuller grass

Original grass sprites always turn to face the camera, so they swivel as you walk and look thin from above. This draws each tuft as two or three fixed, crossing cards, so grass stays put and looks like a clump of blades from every angle.

**Cost:** medium in dense grass (more geometry and overdraw).

- `r_grassCardMode 0` — **0** original camera-facing sprites, **1** two crossed cards, **2** three cards, **3** three near, two far.
- `r_grassCardWidth 1` — card width.
- `r_grassCardLodDist 600` — mode 3: distance where the third card fades out.

**Compare:** `r_grassCardCompare 2` — the original sprites.

**Debug**

- `r_grassCardDebug 1..6` — color by card or direction, force 1/2/3 cards, distance level.

<!-- gallery:foliage/fuller-grass -->
**Before / after:** yavin1b, Grass on the walkable bank beside the crashed ship, viewed at normal standing height. Reached from the spawn by turning and walking; the camera is the player view.

![Original camera-facing sprites](../rendering-gallery/foliage/fuller-grass-before.jpg)

![Fixed crossed grass cards](../rendering-gallery/foliage/fuller-grass-after.jpg)
<!-- /gallery:foliage/fuller-grass -->

## Wind through grass

Original grass sways each tuft in its own small circle, all in step. With this, gusts roll across a field: neighbouring grass leans together and waves of wind travel downwind. Works on stock grass.

**Cost:** light.

- `r_foliageWind 0` — 1 on.
- `r_foliageWindStrength 1` — sway strength.
- `r_foliageWindSpeed 1` — gust speed.
- `r_foliageWindDirection 30` — wind direction in degrees (0 = world +X). Plants use the same direction and speed.

**Compare:** `r_foliageWindCompare 2` — the original sway.

**Debug**

- `r_foliageWindDebug 1..4` — exaggerated motion, color by bend, freeze time, show large gusts.

Design notes: [rend2-foliage-wind.md](../rend2-foliage-wind.md).

<!-- gallery:foliage/wind-through-grass -->
**Before / after:** yavin1b, Grass beside the crashed ship on a bank reached by normal player movement. The paired animation shows the native motion from the same standing player position.

![Original individual sway](../rendering-gallery/foliage/wind-through-grass-before.jpg)

![Shared wind and gusts, default strength](../rendering-gallery/foliage/wind-through-grass-after.jpg)

![Animated before / after](../rendering-gallery/foliage/wind-through-grass-comparison.gif)
<!-- /gallery:foliage/wind-through-grass -->

## Leaf flutter

Leaves and vines on plant models tremble slightly in the air while trunks and branches stay still. Needs `r_autoFoliage 1` or `2`.

**Cost:** light.

- `r_leafFlutter 0` — 1 on.
- `r_leafFlutterStrength 1` — amplitude; 1 is about 1.5 units.
- `r_leafFlutterSpeed 1` — speed.
- `r_leafFlutterNormal 0.25` — let lighting flicker with the motion; 0 motion only.

**Compare:** `r_leafFlutterCompare 2` — still leaves.

**Debug**

- `r_leafFlutterDebug <bits>` — 1 exaggerate, 2 freeze, 4 highlight fluttering surfaces, 8 color by displacement.

Design notes: [rend2-leaf-flutter.md](../rend2-leaf-flutter.md).

<!-- gallery:foliage/leaf-flutter -->
**Before / after:** yavin1b, Low tree leaves on the hillside, viewed upward from the shallow stream beside the crashed ship. 45 degree field of view; default flutter strength. Exposure compensation +1.5.

![Leaf flutter disabled](../rendering-gallery/foliage/leaf-flutter-before.jpg)

![Leaf flutter at default strength](../rendering-gallery/foliage/leaf-flutter-after.jpg)

![Animated before / after](../rendering-gallery/foliage/leaf-flutter-comparison.gif)
<!-- /gallery:foliage/leaf-flutter -->

## Ferns and fronds

Ferns and similar plants bend frond by frond in the wind and swing back naturally after being pushed, instead of moving as one rigid model. Needs `r_autoFoliage 1` or `2`.

**Cost:** light to medium (CPU) near many plants.

- `r_plantWind 0` — 1 wind on fronds.
- `r_plantWindStrength 1` — wind strength, 0–4.
- `r_plantStiffness 1` — higher is stiffer, with a faster swing.

**Compare:** `r_plantWindCompare 2` — no wind on fronds.

**How it works.** Each recognized plant gets a short chain of segments per frond, simulated on the CPU like a springy rod and used to bend the model and its shadow. Near plants get a full simulation, farther ones a coarse one, distant ones stay still.

- `r_plantSimDistance 1500` — full simulation within this distance.
- `r_plantWindDistance 3000` — beyond this, plants don't move.
- `r_plantSimMaxPlants 96` — plants simulated per frame (touched plants always are).

**Debug**

- `r_plantDebug <bits>` — 1 frond lines, 2 color by segment, 4 by bone, 8 by contact side, 16 print cost, 32 saber cut steps.
- `r_plantSimInfo` — list simulated plants, cut plants and fallen pieces.

<!-- gallery:foliage/ferns-and-fronds -->
**Before / after:** yavin1b, The stock fern on the walkable bank beyond the crashed ship; the whole plant is framed from the path. Grass motion is frozen to make the separate fern motion easier to inspect. The player camera stays on the ground.

![Frond wind disabled](../rendering-gallery/foliage/ferns-and-fronds-before.jpg)

![Frond wind at its default strength](../rendering-gallery/foliage/ferns-and-fronds-after.jpg)

![Animated before / after](../rendering-gallery/foliage/ferns-and-fronds-comparison.gif)
<!-- /gallery:foliage/ferns-and-fronds -->

## Walking through vegetation

Grass and ferns bend where your body or an NPC touches them and spring back after you pass. Grass you stood on stays a little flattened for a few seconds. Plants need `r_autoFoliage`; grass works as is.

**Cost:** light to medium in dense nearby vegetation.

- `r_foliageInteraction 0` — 1 on.
- `r_foliageInteractionStrength 1` — how far stems bend; 1 is about 45° at full contact.
- `r_foliageInteractionNPCs 1` — 0 only you, 1 also nearby NPCs and players.
- `r_grassTrample 0.25` — how much bend trampled grass keeps; 0 none.
- `r_grassTrampleRecovery 6` — seconds for trampled grass to stand up.

**Compare:** `r_foliageInteractionCompare 2` — plants that don't react.

**How it works.** The game sends simple capsule shapes for nearby characters. Plants push their frond chains away from them. Grass uses a small texture around the player that stores how far each spot is bent and lets it spring back; near grass is split into curved blades so it can bend smoothly.

- `r_foliageInteractionRadius 1` — size of the character shapes.
- `r_foliageInteractionMaxInteractors 8` — characters per frame, you first.
- `r_grassBendSegments 4` — segments per nearby grass blade; 1 flat cards.
- `r_grassBendLodDist 800` — distance where curved blades become flat cards.
- `r_foliageBendFieldSize 256` *(restart)* — grass bend texture resolution (64, 128, 256).
- `r_foliageBendFieldExtent 1024` — area it covers around you.
- `r_foliageBendFieldStrength 1` — grass bend strength; 0 grass doesn't react.
- `r_foliageBendFieldRecoveryTime 0.8` — seconds for grass to come back.
- `r_foliageBendFieldDamping 0.6` — 1 no overshoot, lower more sway.
- `r_foliageBendFieldImpulse 1` — extra drag when running through.

**Debug**

- `r_foliageInteractionDebug <bits>` — 1 shapes, 2 exaggerate, 4 interaction only, 8 contact heat, 16 freeze, 32 player only.
- `r_foliageBendFieldDebug <bits>` — 1 bend overlay, 2 covered area, 4 freeze, 8 exaggerate.
- `r_foliageBendFieldClear` — reset grass.
- `r_foliageInteractionList` — characters sent, grass state, active Force waves.

Design notes: [rend2-foliage-interaction.md](../rend2-foliage-interaction.md).

<!-- gallery:foliage/walking-through-vegetation -->
**Before / after:** yavin1b, The character standing among fern fronds on the bank beyond the crashed ship. Frond wind is disabled to isolate character contact. Exposure compensation +1.5.

![Character contact disabled](../rendering-gallery/foliage/walking-through-vegetation-before.jpg)

![Fronds bending away from the character](../rendering-gallery/foliage/walking-through-vegetation-after.jpg)
<!-- /gallery:foliage/walking-through-vegetation -->

## Force push and pull

A Force push or pull, by you or an NPC, sweeps a wave through plants, grass and leaves in front of the caster: away for push, toward for pull, then they settle. Plants behind the caster or out of reach don't move. Needs `r_foliageInteraction 1`.

**Cost:** light.

- `r_foliageForceWaves 0` — 1 on.

**Compare:** `r_foliageForceWavesCompare 2` — plants ignore the Force.
- `r_foliageForceWaveStrength 1` — strength, 0–4.

**Debug**

- `r_foliageInteractionDebug 1` — wave front and reach: orange push, magenta pull.

<!-- gallery:foliage/force-push-and-pull -->
**Before / after:** yavin1b, A normal Force push toward the fern beside the path beyond the crashed ship. Both sides cast the same gameplay power; the animation shows the extra movement of the fronds.

![Force push with plant response disabled](../rendering-gallery/foliage/force-push-and-pull-before.jpg)

![Force push with plant response enabled](../rendering-gallery/foliage/force-push-and-pull-after.jpg)

![Animated before / after](../rendering-gallery/foliage/force-push-and-pull-comparison.gif)
<!-- /gallery:foliage/force-push-and-pull -->

## Cutting plants with a saber

Attacking with a saber cuts fern fronds and plant cards it sweeps through. A partial cut stays attached; a severed piece falls, lies on the ground and sinks away. A blade simply resting in a plant doesn't cut. Cuts last until the map changes. Needs moving plants (`r_autoFoliage` with `r_plantWind 1` or `r_foliageInteraction 1`).

**Cost:** medium while cutting, limited by the piece count.

- `r_foliageSaberCut 0` — 1 on.

**Compare:** `r_foliageSaberCutCompare 2` — no new cuts (cut plants stay cut until `r_foliageSaberCutReset`).
- `r_foliageSaberCutPieces 48` — fallen pieces at once; 0 makes cut parts vanish.
- `r_foliageSaberCutPieceTime 20` — seconds a piece lies on the ground.

**Debug**

- `r_foliageSaberCutReset` — restore all cut plants.
- `r_foliageSaberCutTest [height] [partial]` — cut the nearest plant; height is a fraction, default 0.5.
- `r_plantDebug 32` — recent blade sweeps; red ones cut.

<!-- gallery:foliage/cutting-plants-with-a-saber -->
**Before / after:** yavin1b, A normal saber combo through the fern on the bank beyond the crashed ship. The normal saber combo starts crouched and finishes standing. Exposure compensation +1.5.

![The same attacks with plant cuts disabled](../rendering-gallery/foliage/cutting-plants-with-a-saber-before.jpg)

![Cut fronds and fallen pieces](../rendering-gallery/foliage/cutting-plants-with-a-saber-after.jpg)

![Animated before / after](../rendering-gallery/foliage/cutting-plants-with-a-saber-comparison.gif)
<!-- /gallery:foliage/cutting-plants-with-a-saber -->
