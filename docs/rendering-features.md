# Rendering settings

How to set up the graphics of this build's Rend2 renderer: what each feature changes in the game, how to turn it on, what it costs and which settings are worth touching.

Most visual features are **off by default**: enable the ones you want. Soft smoke intersections, near-camera fading and transparency ordering are already on, as are distant offscreen character culling and the reviewed rendering optimizations. Shader caching and faster map-loading options still need enabling. Existing saved settings take priority over new defaults. See [Smoke and effects](rendering-features/effects.md), [Under the hood](rendering-features/under-the-hood.md) for the switches and fallbacks. Type the commands in the console (`~`), or put them in a `.cfg` file and `exec` it.

Reviewed against committed source through `2c4004f3f` (2026-11-26). The [live material-light probes and selective shadows](rendering-features/lighting.md#material-lights-on-characters-and-moving-objects) documentation was updated through `40455109d` (2026-12-08); the page structure and the compare commands through 2026-12-08. Settings inside an optional feature keep their recommended values, so turning it on gives its intended look.

## Reading the pages

- Each feature starts with what you will see in the game. If that doesn't interest you, skip to the next one.
- Settings are shown with their **default** value: `r_gtaoRadius 32`. In Debug lists the number is the view to pick instead.
- *(restart)* — takes effect after `vid_restart`.
- **Cost** — rough frame-time cost: light, medium or heavy. No cost line means no noticeable cost.
- **Compare** — the feature's compare cvar, see below.
- **How it works** — a short technical explanation, followed by the settings that only make sense after it.
- **Debug** — diagnostic views and commands. Set a view back to 0 for the normal image. Debug cvars only show debug views; comparing is the compare cvars' job.
- *Original Rend2 feature* — the feature itself comes from Rend2; the section says what this build adds to it. Everything else is new in this build.
- **Mod authors** — map and asset keywords; players can skip them. Sections marked *(mod authors)* only do something with authored content.

## Comparing with the original

Every feature you can see has one compare cvar named after it: `r_ssrCompare`, `r_volumetricFogHeightCompare`, `r_waterWavesCompare`… They are not saved, and none needs `vid_restart`.

- `0` — normal: the feature as its own settings configure it.
- `1` — split screen: left of the line the original Rend2 picture, right the feature. `r_compareSplit 0.5` moves the line (0 left edge … 1 right edge of the view).
- `2` — the feature off, the original everywhere, while its own setting stays on. This is always `2`, also for features without a split screen. Use it to switch features whose setting needs `vid_restart`: `r_ssr 1`, `vid_restart`, then flip `r_ssrCompare` between 0 and 2.
- `3` and up — extra views of some features, for example `r_toneMapCompare 3`.

A compare cvar does something only while its feature is on; otherwise it says so. A few features can't be split, because they move geometry, simulate the world or are decided once per frame for the whole view (plants, ragdolls, exposure…). Their `1` prints why and stays at 0; `2` works as everywhere else.

The `r_compare` command does the same with short names:

- `r_compare` — every feature by section, the same sections as these pages: `Lighting, shadows and reflections: ao, ssgi, ssr, …`. A feature that is off is grey, a compare that is set is green with its value.
- `r_compare ssr 1` — split screen for SSR; `r_compare ssr 2` — SSR off; `r_compare ssr 0` — back to normal. The name can also be the compare cvar or the feature's own cvar (`r_compare r_ssr 2`).
- `r_compare ssr` — what it compares, its value and its help.
- `r_compare list [section]` — the full table: name, cvar, value, what it compares, whether it can split and whether its feature is on. Sections: `lighting`, `materials`, `characters`, `effects`, `fog`, `weather`, `water`, `vegetation`, `image`, `hood`.
- `r_compare reset` — all compare cvars back to 0.
- `r_help <cvar>` — what a renderer cvar does, its values, default and an example. `r_help <text>` lists the renderer cvars whose name contains the text, e.g. `r_help puddle`.

A few features have no compare cvar, because they are decided when the map or the shaders load: [linear lighting](rendering-features/post-processing.md#linear-lighting-experimental), [shiny stock models](rendering-features/materials.md#shiny-stock-models-troopers-droids-weapons), [physical light units](rendering-features/lighting.md#physical-light-units), [snow in low sun](rendering-features/materials.md#snow-in-low-sun), the improved [sun shadows](rendering-features/shadows.md#sun-shadows) as a whole (their softness has `r_shadowPCSSCompare`), [rough reflections](rendering-features/reflections.md#rough-reflections) (SSR as a whole has `r_ssrCompare`) and the recognition, loading and OpenGL options of [Under the hood](rendering-features/under-the-hood.md). Their sections say how to compare them with a restart. Original Rend2 features (exposure, POM, dynamic-light shadows) are the original, so they have none either.

A value a renderer cvar can't take — a word where it needs a number, a value out of range, a fraction where it needs a whole number, the wrong count of numbers for a color — is refused: the previous value stays and the cvar's help is printed, the way `r_vfog` prints its usage.

## Before you start

- **HDR** (`r_hdr 1` and `r_toneMap 1`, both on by default) is needed for tone mapping, exposure, color grading, HDR bloom, motion blur, skin scattering and lens water. If you turned them off, these features do nothing.
- **Realtime sun.** Stock maps get no realtime sun shadows unless you set `r_forceSun 1`. Sun shadows, sun beams in fog and the sun on characters depend on it. See [Shadows](rendering-features/shadows.md#sun-shadows).
- **Forward+** (`r_forwardPlus 1`) is needed for lamp-shaped lights and blade-shaped saber light.
- **Volumetric fog** (`r_volumetricFog 2`) is needed for ground haze, rain haze, volumetric smoke, underwater fog and fog in reflections.
- **Modern water** (`r_waterSurface 1`) is needed for almost everything on the water page.

## Sections

### Lighting, shadows and reflections

- [Lighting](rendering-features/lighting.md)
  - *Shading and bounced light:* ambient occlusion (GTAO), bounced light (SSGI)
  - *Light sources:* many dynamic lights (Forward+), lamp-shaped lights, saber light along the blade, glowing surfaces, material lights on characters and moving objects; for mod authors: spot lights, projected patterns, physical light units
- [Shadows](rendering-features/shadows.md) — sun shadows *(Rend2, improved)*, character sun shadows, contact shadows, dynamic-light shadows *(Rend2)*, ray traced shadows
- [Reflections](rendering-features/reflections.md) — screen-space reflections, rough reflections, fog in reflections

### Materials and surfaces

- [Materials and surface detail](rendering-features/materials.md)
  - *Materials:* automatic materials from stock textures (Auto PBR), shiny stock models, roughness variation, matte surfaces, snow in low sun, stable highlights
  - *Surface detail and relief:* rounded map edges, fine material detail, stone joints and relief, relief detail (POM, *Rend2*), screen-space relief (SSDM), shadows inside relief, relief silhouettes

### Characters

- [Characters and animation](rendering-features/characters.md)
  - *Look:* light across the body, sun on characters, ambient light from the surroundings, skin, hair and eyes, smoother cinematic characters
  - *Movement:* feet on the ground (foot IK), joint volume (dual quaternion skinning), softer ragdolls, softer animation

### Effects and destruction

- [Smoke and effects](rendering-features/effects.md)
  - *Smoke:* soft smoke contact, smoke and glass ordering, volumetric smoke, lit smoke sprites, [spotlight smoke shadows](rendering-features/effects.md#smoke-shadows-from-spotlights), [sun smoke shadows](rendering-features/effects.md#smoke-shadows-from-the-sun)
  - *Fire, sparks and explosions:* light from sparks and fire, [fire reacts to Force Push and Pull](rendering-features/effects.md#fire-reacts-to-force-push-and-pull), heat haze, extra sparks and embers, fuller impacts and explosions, motion-blurred sparks
  - *Destruction:* breaking objects (fracture)
  - *Stock FX:* [fire, exhaust and explosions](rendering-features/effects.md#stock-fire-exhaust-and-explosions), [arcs, sparks, water and dust](rendering-features/effects.md#stock-arcs-sparks-water-and-dust), [material impacts and weapon effects](rendering-features/effects.md#material-impacts-and-weapon-effects)
  - *Authoring and performance:* [particle motion and materials](rendering-features/effects.md#authored-particle-motion-and-materials), [ribbon batching](rendering-features/effects.md#particle-ribbon-batching), [dense volumetric steam](rendering-features/effects.md#dense-volumetric-steam)

### Fog, sky and atmosphere

- [Fog and light beams](rendering-features/fog.md)
  - *Fog and haze:* volumetric fog (with Rend2's original fog), ground haze, uneven fog
  - *Light in fog:* lamps lighting the fog, material and moving lights in fog
  - *Dense fog and smoke:* shadows inside thick fog, light bouncing inside fog, colored fog absorption, glowing gas
  - *Fog volumes (mod authors):* local fog volumes, different kinds of fog
- [Sky](rendering-features/sky.md) — diffuse skylight preview, atmosphere and volumetric clouds

### Weather

- [Rain, wet surfaces and lens water](rendering-features/weather.md)
  - *Rain:* rain streaks, rain haze, distant rain, rain splashes, water on the camera lens, acid rain
  - *Wet world:* wet surfaces, wet after the rain, puddles, rain rings in puddles, water running down walls; for mod authors: weather on specific materials

### Water

- [Water, waves and waterfalls](rendering-features/water.md)
  - *Surface:* modern water, waves, wave geometry, flowing water, foam, shorelines
  - *Interaction:* ripples from movement and impacts, splashes, wakes and rain on water
  - *Underwater:* underwater fog, looking up from underwater, underwater light patterns, underwater specks and bubbles
  - *Waterfalls:* waterfalls and rapids

### Vegetation

- [Grass, plants and wind](rendering-features/foliage.md)
  - *Grass:* fuller grass, wind through grass
  - *Plants:* leaf flutter, ferns and fronds
  - *Interaction:* walking through vegetation, Force push and pull, cutting plants with a saber

### Image and camera

- [Image and camera](rendering-features/post-processing.md) — tone mapping, brightness and exposure, [gameplay auto exposure](rendering-features/post-processing.md#gameplay-auto-exposure), bloom, color grading, motion blur, anti-aliasing, distortion color fringes, linear lighting (experimental)

### Under the hood

Changes you don't see in the picture.

- [Under the hood](rendering-features/under-the-hood.md)
  - *Recognition systems:* material classification, recognizing stock plants
  - *Culling:* distant offscreen bodies, sky portal speed-up, rain culling, rendering fast paths
  - *Loading and shaders:* shader compilation, map loading
  - *OpenGL:* modern OpenGL (4.3 compute paths); testing and internal flags
- [Lighting reconstruction](rendering-features/lighting-tools.md) — offline research, gated sun and model-lighting consumers

### Reference

- [Changes since the 2026-10-28 audit](rendering-features/changes.md) — feature additions, current defaults, renamed and removed controls
- [Cvar and command provenance](rendering-cvar-audit.md)
- [Cvar and command review, merge candidates (2026-12-08)](rendering-controls-review-2026-12-08.md)
