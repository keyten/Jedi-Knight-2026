# Materials and surface detail

[All rendering settings](../rendering-features.md)

How surfaces reflect light: metal vs cloth vs plastic, glossy highlights, glowing parts and depth in flat textures.

## Automatic materials from stock textures (Auto PBR)

Stock JKA textures are only color pictures: nothing tells the renderer whether a surface is metal, leather or cloth. Rend2 therefore lights them all as the same fully matte, non-metallic material. Auto PBR guesses the material from texture and model names — `metal`, `leather`, `cloth`, `helmet`, droids, stormtroopers, weapons and so on — and gives each kind its own glossiness and metalness. Armor then shines differently from a robe under the same lamp.

Textures that already come with material maps (PBR texture packs) are never changed.

- `r_autoPBR 0` — **0** original Rend2: everything fully matte, non-metal. **1** everything slightly less matte, still non-metal. **2** guess the material per texture.

**Compare:** `r_autoPBRCompare` — 1 split screen (Rend2's material left), 2 Rend2's material.

**How it works.** When a material loads, its shader and texture names are split into words and matched against lists: material words (`steel`, `leather`, `robe`…), `models/weapons2` (metal), whole characters (droids → metal, troopers and vehicles → painted plastic, Wookiees → fur) and body parts (`head`, `hands` → skin; `torso`, `legs` → cloth). Each class has a fixed roughness and metalness. Nothing is computed per frame.

**Debug**

- `r_autoPBRDebug 1` — color by guessed class: yellow metal, salmon skin, blue cloth, brown leather, green plastic, purple hair, grey generic, white authored.
- `r_autoPBRDebug 2` — where the values came from: authored map, automatic guess, converted legacy shine. Red means the surface is still drawn with the old vertex lighting (see [shiny models](#shiny-stock-models-troopers-droids-weapons)).
- `r_pbrDumpMaterials [used|all|auto|authored|gouraud|<class>]` — list materials with their class and values.

Design notes: [rend2-auto-pbr.md](../rend2-auto-pbr.md).

<!-- gallery:materials/automatic-materials-from-stock-textures-auto-pbr -->
**Before / after:** t3_stamp, Standing beside the corrugated metal feeds under a factory tank. Stock textures, with a fixed camera-attached white test spotlight (range 512, cone 45/30 degrees, color 2/2/2). Auto PBR changes the response of the metal-tagged pipe material; exposure compensation +1. FOV 60.

![Uniform non-metallic stock-material response](../rendering-gallery/materials/automatic-materials-from-stock-textures-auto-pbr-before.jpg)

![Automatically classified metal response](../rendering-gallery/materials/automatic-materials-from-stock-textures-auto-pbr-after.jpg)
<!-- /gallery:materials/automatic-materials-from-stock-textures-auto-pbr -->

## Material classification

The renderer can identify rock, masonry, metal, wood, fabric and other surface types from shader tags, authored material maps and conservative name hints. This is metadata: classification alone does not change the picture or replace Auto PBR. It lets the detail features below choose a suitable pattern. Uncertain surfaces stay unknown.

- `r_materialClassification 0` *(restart)* — 1 classify materials.

**Mod authors:** `surfaceMaterial <type>` at shader scope overrides inference, including `surfaceMaterial unknown`. It is separate from the lit-stage `materialType hair|eye` keyword.

**Debug**

- `r_materialClassificationDebug 1` — colors by surface type.
- `r_materialClassificationDump` — list the result and its evidence.

Design notes: [rend2-material-classification.md](../rend2-material-classification.md).

## Rounded map edges

Small sharp corners on walls, pillars and steps catch a soft band of light, making old brush-built architecture look less razor-edged. The shape and collision stay the same: the outline of a corner is still sharp. The effect is clearest in highlights and directional light; existing baked shadows stay as they were.

**Cost:** light on eligible surfaces; extra map-loading time and texture memory.

- `r_bevelNormals 0` *(restart)* — 1 bake and use rounded-edge normals on static planar map surfaces.
- `r_bevelRadius 4` *(restart)* — width of the shading transition in map units, 0.25–32.
- `r_bevelAtlasScale 4` *(restart)* — requested texture resolution relative to the lightmaps, 1–8. Thin bevels need more texels; large maps automatically reduce the scale to fit the texture-size limit and a 256 MiB atlas budget.

Needs normal or specular mapping and at least 18 fragment texture units. Curves, models, doors, transparent/two-sided surfaces and deforming materials keep their original shading. Shared lightmap texels that would need different bevels are left unchanged.

No compare cvar: change `r_bevelNormals` with `vid_restart`.

**How it works.** At map load, the renderer finds convex edges between neighboring faces and bakes the normal changes into separate textures using the map's lightmap coordinates. Subsequent loads reuse the saved atlas after checking the geometry, settings and checksum. In the material shader, one additional texture lookup rotates the lighting normal while retaining normal-map detail. Positions, triangles and depth are unchanged; no edge search runs during gameplay.

**Debug**

- `r_bevelCacheDelete [map basename]` — delete the current or named map's atlas from the active mod's writable `cache/bevel` directory. Use a plain name such as `t1_fatal`, without `maps/` or `.bsp`. The loaded atlas remains until map reload; the next enabled load generates a new one.

Design notes: [rend2-bevel-normals.md](../rend2-bevel-normals.md).

<!-- gallery:materials/rounded-map-edges -->
**Before / after:** t1_fatal, Close view of the straight outer corner of a metal support. Stationary noclip camera; player, weapon, HUD and player shadows are hidden. FOV 20, stock textures with Auto PBR 2. A fixed camera-attached white test spotlight uses range 512, outer/inner cone 45/30 degrees and color 4/4/4, with Forward+ enabled. Radius 4 and atlas scale 4; only r_bevelNormals changes between sessions. Inspect the vertical edge near the centre: the lighting transition softens while the outline stays sharp.

![Sharp original corner shading](../rendering-gallery/materials/rounded-map-edges-before.jpg)

![Rounded corner shading from the cached normal atlas](../rendering-gallery/materials/rounded-map-edges-after.jpg)
<!-- /gallery:materials/rounded-map-edges -->

## Fine material detail

Close walls, armor, cloth and wood gain small pits, brushing, scratches, pores or weave selected by their material. The original texture keeps its larger pattern. Needs `r_materialClassification 1` and per-pixel lighting (normal or specular mapping enabled); unsupported materials and cards without enough texture units keep their original look.

**Cost:** light to medium on close surfaces.

- `r_detailTextureSynthesis 0` *(restart)* — 1 on.
- `r_detailTextureMicro 0` *(restart)* — extra detail for very close views, strength 0–2.
- `r_detailTexturePBR 1` — strength of the small roughness changes, 0–2.

No compare cvar: change the enable switch with `vid_restart`.

**How it works.** Seamless material tiles add normal and roughness detail near the camera and fade out with distance. Optional analytic microdetail adds finer shapes when magnifying the surface. Unknown, water, sky, effect and blended materials are skipped; uncertain classifications weaken the detail.

Design notes: [detail synthesis](../rend2-material-classification.md#detail-texture-synthesis).

<!-- gallery:materials/fine-material-detail -->
**Before / after:** t1_sour, Close side-lit plaster/stone corridor reveals pores and normal/roughness detail.

![Synthesized detail off](../rendering-gallery/materials/fine-material-detail-before.jpg)

![Synthesized detail on](../rendering-gallery/materials/fine-material-detail-after.jpg)
<!-- /gallery:materials/fine-material-detail -->

## Stone joints and relief

Rock and masonry get shallow cracks and recessed painted joints. The pattern follows the existing texture instead of cutting an unrelated grid across it. Needs `r_materialClassification 1` and `r_gl43 1`.

**Cost:** medium nearby; heavier with geometry displacement.

- `r_voronoiFracturing 0` *(restart)* — 1 on.
- `r_voronoiFracturingGeometry 0` — 1 also displaces close stone geometry (experimental).

**Compare:** `r_voronoiFracturingCompare` — 1 split screen, 2 off.

**How it works.** A relief map derived at material load supplies small normal changes and cavity shading. Optional tessellation displaces the mesh near the camera, fading along original triangle edges and with distance. Collision geometry is unchanged. Eligible opaque single-pass BSP rock/masonry is supported; mixed materials, marble, silhouette POM and special stages keep their original path.

**Mod authors:** `stoneRelief auto|masonry|strata|rock|off` at shader scope chooses the relief profile; eligibility checks still apply.

Design notes: [rend2-voronoi-fracturing.md](../rend2-voronoi-fracturing.md).

## Shiny stock models (troopers, droids, weapons)

In Rend2, about 130 stock shaders that use the original "shiny" effect are still drawn the old way, with lighting computed only at mesh vertices: every stormtrooper and droid, Boba Fett, most weapons, vehicles and some map objects. They get no normal maps, no sun shadows on themselves and no reflections, which is why they look flat next to everything else. This option converts them to the modern per-pixel path, and their old highlight mask decides which parts are glossy or metallic.

**Cost:** light.

- `r_autoPBRConvert 0` *(restart)* — 1 convert.

Combine it with `r_autoPBR 2` so the converted parts get the right material class.

No compare cvar: the shaders are rebuilt when they load, so only `vid_restart` switches it.

**How it works.** The old shaders draw a lit color layer plus an additive "specular" layer masked by a `_spec` texture, and sometimes a fake chrome layer. The conversion removes those layers and turns the `_spec` mask into a per-pixel glossiness/metal map: bright areas of the mask become glossier and, on metal classes, metallic. With `r_cubeMapping 1`, the fake chrome layer is dropped because real reflections replace it.

<!-- gallery:materials/shiny-stock-models-troopers-droids-weapons -->
**Before / after:** t2_rogue, Standing on the lower industrial walkway in front of a frozen stormtrooper. Controlled white spotlight at the camera, range 512, outer/inner cone 30/20 degrees, color 2/2/2. FOV 40 and exposure +1. SSR and SSGI bypassed in both images, with the same stochastic-SSR resource setting. Inspect the helmet and shoulder highlights at native resolution; the conversion is a subtle material change, not a replacement texture pack.

![Legacy vertex-lit shiny shader](../rendering-gallery/materials/shiny-stock-models-troopers-droids-weapons-before.jpg)

![Converted per-pixel material](../rendering-gallery/materials/shiny-stock-models-troopers-droids-weapons-after.jpg)
<!-- /gallery:materials/shiny-stock-models-troopers-droids-weapons -->

## Roughness variation

With Auto PBR, a whole texture gets one glossiness value, so a wall or armor plate shines evenly. This adds subtle dull and glossy patches derived from the texture's own detail. It does not turn bright pixels into metal.

- `r_autoPBRRoughness 0` — 1 on. Turning it on needs `vid_restart`; needs `r_autoPBR 1` or `2`.

**Compare:** `r_autoPBRRoughnessCompare` — 1 split screen (one roughness per texture left), 2 off.

**How it works.** At load time the renderer measures local contrast in each color texture — creases, scratches, painted detail — and turns it into a glossiness map that varies about ±0.1 around the class value. Materials with authored maps or converted shine are left alone. This adds loading time, not frame time.

**Debug**

- `r_autoPBRDebug 3` — final roughness in grey; blue means the surface doesn't use auto roughness.

## Glowing surfaces

Stock lamps, screens, lava and control panels are drawn with "glow" layers that the newer features don't see as light. This option marks them as light-emitting surfaces, so HDR [bloom](post-processing.md#bloom), [bounced light](lighting.md#bounced-light-ssgi) and [area lights](lighting.md#lamp-shaped-lights-ltc) can use them.

**Cost:** light, on glowing surfaces only.

- `r_autoEmissive 0` — 1 on.

**Compare:** `r_autoEmissiveCompare 2` — glow layers as plain added color. No split screen: a layer is drawn one way or the other for the whole surface.

**Mod authors:** give a stage its own glow map; black parts don't glow.

~~~text
emissiveMap textures/example/panel_e
emissiveColor 1 0.25 0.05
emissiveScale 4
~~~

`emissiveMap` is the glow image, `emissiveColor` tints it, `emissiveScale` sets brightness (or `emissiveNits` for real units with `r_pbrPhysical 1`).

**How it works.** Shader stages with the legacy `glow` keyword, and standalone unlit additive stages, are exported as emission instead of plain added color. Emission is a brightness of its own, added after lighting and shadows, and written to the bloom buffer.

**Debug**

- `r_emissiveDebug 1..3` — where the emission comes from, its brightness in false color, and classification confidence.

Design notes: [rend2-emissive-materials.md](../rend2-emissive-materials.md).

## Stable highlights

Fine normal-map detail on glossy surfaces makes highlights sparkle and crawl when you move. Specular anti-aliasing widens highlights that are too small for a pixel, so armor and polished floors stay calm. Energy compensation keeps rough metal from looking too dark, and takes the light a surface reflects off its diffuse part so it isn't counted twice.

**Cost:** light.

- `r_specularAA 0` *(restart)* — 1 on.
- `r_brdfEnergyCompensation 0` — 1 on: multiple-scattering compensation and the diffuse / specular energy split. 0 is Rend2's original BRDF.

**Compare:** `r_specularAACompare`, `r_brdfEnergyCompensationCompare` — 1 split screen (original left), 2 off.

**How it works.** The renderer estimates how much the surface normal varies inside one pixel (from screen derivatives and the normal map's mip levels) and raises the roughness of that pixel to match. The simple reflection model loses light on rough surfaces that would really bounce more than once inside the surface; energy compensation adds that light back.

- `r_specularAAStrength 0.15` — how much normal variation widens highlights.
- `r_specularAAMaxAdded 0.25` — limit on the added roughness.
- `r_pbrLegacyRoughness 1` — convert older glossiness conventions (Auto PBR, spec-gloss maps) to one roughness scale; 0 is a comparison mode.

**Debug**

- `r_specularAADebug 1..6` — material roughness, material alpha, effective roughness, added roughness, normal variation, effective alpha.
- `r_pbrEnergyDebug 1..4` — diffuse, specular and total energy, lost energy.

Design notes: [rend2-specular-aa.md](../rend2-specular-aa.md).

<!-- gallery:materials/stable-highlights -->
**Before / after:** t3_stamp, Standing on the factory floor beside the striped loading bay. Demonstrates the energy-compensation setting. A fixed white test spotlight uses range 512, cone 45/30 degrees and color 2/2/2. Other material settings remain fixed.

![Original diffuse/specular energy split](../rendering-gallery/materials/stable-highlights-before.jpg)

![Energy-conserving PBR response](../rendering-gallery/materials/stable-highlights-after.jpg)
<!-- /gallery:materials/stable-highlights -->

## Matte surfaces

Changes how rough matte surfaces — cloth, plaster, stone — catch light. With the Burley model rough surfaces brighten a little toward grazing angles and smooth ones darken slightly at their edges, which looks less like plastic. The difference is subtle.

- `r_diffuseBRDF 0` — 0 Lambert (the classic model), 1 Burley/Disney.

**Compare:** `r_diffuseBRDFCompare` — 1 split screen (Lambert left), 2 Lambert.

Use a per-pixel-lit surface for the comparison. On stock maps, `r_forceSun 2` with `r_sunlightMode 2` *(restart)* supplies a bright test sun. Mode 1 only modulates baked lighting with shadows, which can hide the difference.

<!-- gallery:materials/matte-surfaces -->
**Before / after:** t3_hevil, Crouching on the upper tower gallery, looking along the tiles and angled wall. Controlled fixture: three stationary renderer point lights, spread 1, close to the floor at approximately (1000,-432,2446). Realtime sun disabled and exposure compensation -1. Replacement color and normal-height textures from assets8_pbr1. The response difference is subtle and strongest on the angled wall. POM silhouette and self-shadows bypassed.

![Lambert diffuse response](../rendering-gallery/materials/matte-surfaces-before.jpg)

![Burley diffuse response at grazing angles](../rendering-gallery/materials/matte-surfaces-after.jpg)
<!-- /gallery:materials/matte-surfaces -->

## Physical light units

Mostly for mod authors. Normally every light, the sun and glowing surfaces use the game's own unrelated brightness scales. This mode puts them on one real-world scale (lux, candela, nits), so authored lights and materials can be given real values. Stock content is converted to keep its look, but the image can change a little. Leave it at 0 if you only play stock content.

- `r_pbrPhysical 0` *(restart)* — 1 physical units.

No compare cvar: every light is converted when the map loads.

**How it works.** Game distances are converted to metres and legacy light values to physical units around a reference brightness, then scaled to the renderer's internal range. These are calibration settings; they don't recover the real brightness of the lamps the original mappers imagined.

- `r_pbrWorldUnitsPerMeter 33.333333` *(restart)* — game units per metre, used for light falloff and emitter size.
- `r_pbrLegacyReference 1` *(restart)* — reference brightness for converting legacy lights.
- `r_pbrPhysicalToScene 0.0001` *(restart)* — physical units to internal brightness.
- `r_pbrSunIlluminance 0` — sun brightness in lux; 0 converts the map's own sun.
- `r_emissiveLegacyNits 1000` *(restart)* — nits labelled for a legacy `emissiveScale 1` in debug views.

**Debug**

- `r_pbrInfo` — print the calibration.
- `r_pbrLight` — inspect or test calibrated lights; run without arguments for syntax.

Design notes: [rend2-physical-pbr.md](../rend2-physical-pbr.md).

## Relief detail (POM)

Makes cracks, brick joints and panel grooves look recessed instead of painted on, and shift correctly as you move. It only works on textures that come with a height map (`_nh` images from texture packs, or the `heightMap` shader keyword). Stock JKA textures have none, so without such a pack nothing changes.

**Cost:** medium on large surfaces close to the camera.

- `r_parallaxMapping 0` — 1 on.
- `r_pomAdaptiveSteps 0` — 1: spend fewer samples when looking straight at a surface and more at shallow angles, where steps would show. Usually better quality for the same cost.
- `r_pomFadeStart 0`, `r_pomFadeEnd 0` — distances where relief starts to flatten and where it switches off (plain normal mapping). 0 = never.

**How it works.** For each pixel the shader walks a short ray into the texture's height map until it hits the surface, then draws the texture from that point. More steps remove stair-step artifacts at shallow angles.

- `r_pomMinSteps 8`, `r_pomMaxSteps 32` — ray steps when looking straight at a surface / along it (adaptive mode).
- `r_pomBinarySteps 8` — final refinement of the hit point.

**Debug**

- `r_pomDebug 1..8` — height, displaced texture coordinates, ray depth, sun / local-light self-shadow, view steps, shadow steps, distance fade. Turning it on needs `vid_restart`.

Design notes: [rend2-pom.md](../rend2-pom.md).

<!-- gallery:materials/relief-detail-pom -->
**Before / after:** t3_hevil, Standing on the reachable upper tower gallery, looking across the stone tiles. Replacement color and normal-height textures from the installed assets8_pbr1 pack, copied only into the private capture home. Stock textures have no height maps. Silhouette and relief self-shadows bypassed in both images; only r_parallaxMapping changes.

![Normal mapping without POM](../rendering-gallery/materials/relief-detail-pom-before.jpg)

![POM shifts the height-mapped tile surface](../rendering-gallery/materials/relief-detail-pom-after.jpg)
<!-- /gallery:materials/relief-detail-pom -->

## Screen-space relief (SSDM)

Stone blocks can project beyond the original flat outline, while their joints affect ambient occlusion and other effects that read scene depth. SSDM is an alternative to POM. It re-samples the original material textures at the reconstructed surface, so the image keeps its texture detail.

Needs height-mapped textures (`normalHeightMap`, `_nh`, or `heightMap`). Stock JKA textures do not supply height maps. Currently supports opaque static lightmapped world surfaces in the main view; hidden surfaces and animated models keep their existing geometry. MSAA must be off.

**Cost:** heavy at high resolutions and on large nearby surfaces. Screen buffers use about 147 MiB at 1080p; SSDM is off by default.

- `r_reliefMapping -1` *(restart)* — compatibility with the old `r_parallaxMapping` setting; **0** normal mapping, **1** POM, **2** SSDM.
- `r_normalMapping 1`, `r_ext_framebuffer_multisample 0` — required for SSDM; restart after changing them.
- `r_ssdmSilhouette 1` — 0 keeps displacement inside the original visible footprint.
- `r_ssdmStrength 1` — height multiplier, 0 disables SSDM live. Normal mapping remains on.

**How it works.** The renderer builds a mip pyramid of projected surface displacement and searches from coarse levels to fine ones. It writes the reconstructed depth before screen-space lighting, then samples the original material using the source triangle's coordinates. SSAO/GTAO, contact shadows, SSR and SSGI read that shared depth.

- `r_ssdmLevels 4` *(restart)* — pyramid levels, 1–6. More levels support larger screen offsets.
- `r_ssdmIterations 6` — maximum refinement steps per level, 1–8; converged pixels stop early.
- `r_ssdmMaxDisplacement 32` — maximum offset in pixels, limited by the allocated pyramid.
- `r_reliefFadeStart -1`, `r_reliefFadeEnd -1` — shared POM/SSDM distance fade; -1 inherits the older POM fade controls.

**Debug**

- `r_ssdmDebug 1`, `2`, `3` — source offset, reconstructed depth, accepted surface / flat fallback.
- `r_speeds 100` — GPU timings, including the SSDM pass. Material shading is measured with the main pass.

Design notes: [rend2-ssdm.md](../rend2-ssdm.md). [Location analysis and capture recipe](../../tools/rend2/feature_gallery/sessions/ssdm/README.md).

<!-- gallery:materials/screen-space-relief-ssdm -->
**Before / after:** yavin2, standing beside the stone pier on the northern grass-lined temple path. Look at the foreground corner and block edges against the grass. Color, normal-height and material maps from the installed assets8_pbr2 pack are copied only into the private capture home; the BSP is stock. Both frames use the same exposure compensation +2.5, GTAO and centered relief bias (`r_forceParallaxBias 0.5`), with the standard material height scale. Gameplay, FX and renderer shader time are frozen. No test lights are added. Only `r_ssdmStrength` changes from 0 to 1; both before and after repeats are pixel exact.

![Normal-mapped stone with flat geometry](../rendering-gallery/materials/screen-space-relief-ssdm-before.jpg)

![SSDM reconstructs stone relief and the external silhouette](../rendering-gallery/materials/screen-space-relief-ssdm-after.jpg)

**Silhouette control:** SSDM remains on below, with only `r_ssdmSilhouette` set to 0. Compare its clipped outer edge with the after image above.

![SSDM with external silhouette expansion disabled](../rendering-gallery/materials/screen-space-relief-ssdm-silhouette-off.jpg)
<!-- /gallery:materials/screen-space-relief-ssdm -->

## Shadows inside relief

Raised parts of a POM texture cast shadows into its grooves, so brick and carved stone show depth when a light moves across them. Needs `r_parallaxMapping 1` and height-mapped textures, as above.

**Cost:** medium to heavy with many local lights.

- `r_pomSelfShadow 0` *(restart)* — 1 on.
- `r_pomSelfShadowLightMode 1` — which lights cast relief shadows: **0** sun only, **1** sun + the strongest nearby light, **2** sun + the strongest few (`r_pomSelfShadowMaxLocalLights`), **3** all lights.
- `r_pomSelfShadowStrength 1` — 0 none … 1 full.

**Compare:** `r_pomSelfShadowCompare` — 1 split screen (no relief shadows left), 2 off.

**How it works.** After finding the visible point in the height map, the shader walks a second short ray toward each light and checks whether higher relief blocks it. Every extra light costs another ray.

- `r_pomSelfShadowMaxLocalLights 2` — lights for mode 2.
- `r_pomSelfShadowSteps 12` — samples per shadow ray.
- `r_pomSelfShadowSoftness 4` — edge hardness; higher is harder.
- `r_pomSelfShadowBias 0.02` — start offset of the shadow ray; raise it if grooves get speckled shadow.

**Debug**

- `r_pomDebug 4`, `5` — sun / local-light self-shadow.
- `r_pomDebugFreezeLight 1` — freeze the sun direction for comparisons.

## Relief silhouettes

Ordinary POM only fakes depth inside a surface; its outline stays flat. This draws the relief as a thin shell, so rocks and broken panels look uneven at their edges too, and the shell casts sun shadows. Far away it falls back to ordinary POM. Needs `r_parallaxMapping 1` and height-mapped textures.

**Cost:** heavy on large surfaces close to the camera.

- `r_pomSilhouette 0` *(restart)* — 1 on, for materials that ask for it (`pomSilhouette` keyword).
- `r_autoPOMSilhouette 1` — console command: also use it on every material that has an ordinary POM height map. Run after `r_pomSilhouette 1` and a map load; saved in `r_autoPOMSilhouetteMode`.
- `r_pomSilhouetteDistance 512` — shells are drawn this close; farther surfaces use ordinary POM.

**Compare:** `r_pomSilhouetteCompare` — 1 split screen (ordinary POM left), 2 ordinary POM.

**Mod authors:** add the shader keyword `pomSilhouette` and a stage with `normalHeightMap`, `parallaxDepth` and `parallaxBias`. Optional `pomSilhouetteDistance` and `pomSilhouetteSteps` override range and quality per shader. Use it for deep edge relief and keep ordinary POM for flat detail.

**How it works.** The renderer extrudes a shell above the mesh, traces the height map through it and discards empty parts. Unlike ordinary POM this can change the visible outline.

- `r_pomSilhouetteFade 96` — width of the crossfade to ordinary POM.
- `r_pomSilhouetteSteps 12`, `r_pomSilhouetteMaxSteps 48` — ray steps looking straight / along the surface.
- `r_pomSilhouetteViewDependence 1` — how fast steps grow toward shallow angles.
- `r_pomSilhouetteBinarySteps 6` — hit refinement.
- `r_pomSilhouetteShadows 1` — shells cast into the sun shadows.
- `r_pomSilhouetteContactShadows 0` — 1: apply contact shadows to shell pixels (tends to blacken grooves).
- `r_autoPOMSilhouette <shader> 0|1|default`, `r_autoPOMSilhouette clear` — per-shader override (a trailing `*` matches a prefix) and clearing them.
- `r_autoPOMSilhouetteMode 0` — stores the global choice of `r_autoPOMSilhouette`; set it with the command.

**Debug**

- `r_pomSilhouetteDebug 1..8`, `10`, `11` — shell, wireframes, walls, discarded pixels, hit depth, step count, depth, normal (the old split view 9 is `r_pomSilhouetteCompare 1`).
- `r_pomSilhouetteInfo` — shell counts, memory, fallbacks, last-frame statistics.
- `r_autoPOMSilhouette list` — candidates and why others were rejected; `r_autoPOMSilhouette <shader>` — one shader's state.

Design notes: [rend2-silhouette-pom.md](../rend2-silhouette-pom.md).
