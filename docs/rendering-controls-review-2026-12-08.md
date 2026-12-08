# Rendering cvars and commands review (2026-12-08)

A pass over every rend2 feature cvar, compare cvar and console command, made together with the player-oriented restructure of [the rendering pages](rendering-features.md). This file lists what was fixed and what is left as open decisions.

## Fixed in this pass

- **Compare cvars that were missing.** Every visible feature, and every culling speed-up, now has a `r_<feature>Compare`. `2` always turns the feature off without `vid_restart`, including features with no split screen. The new ones:
  - `r_bevelNormalsCompare` (split)
  - `r_detailTextureSynthesisCompare` (split)
  - `r_reliefMappingCompare` (SSDM, no split)
  - `r_softParticlesCompare`
  - `r_transparencySortCompare`
  - `r_waterSplashesCompare` (cgame, SP and MP)
  - `r_characterCullCompare`
  - `r_skyPortalCullCompare`
  - `r_weatherCullCompare`
- **`r_compare` command.** Every compare cvar has a short key and a section, both in `tr_compare.inc`:
  - `r_compare` lists the keys by section. Grey means the feature is off; green means a compare is set.
  - `r_compare <key> <0|1|2>` sets a compare cvar.
  - `r_compare <key>` prints what the cvar compares, its value and its help.
  - `r_compare list [section]` prints the full table.
  - `r_compare reset` sets every compare cvar back to 0.
  - The key may also be the compare cvar or the feature's own cvar, with or without the `r_` prefix.
- **Sections match the site and the docs.** There are 10 groups: lighting, materials, characters, effects, fog, weather, water, vegetation, image, hood.
- **Pages.** Changes you can't see in the picture moved to [Under the hood](rendering-features/under-the-hood.md): material classification, plant recognition, character, sky portal and rain culling, loading, and OpenGL. Glowing surfaces and physical light units moved to Lighting. Glowing gas moved to Fog. Rend2's original volumetric fog is now a subsection of Volumetric fog instead of a card of its own.

Verified in a hidden SP run on `t1_fatal`:

- listing
- details
- set by key and by the feature's own cvar
- `1` refused for a feature with no split (reset to 0 with the reason)
- out-of-range values refused
- unknown key or section
- `r_compare reset`

## Features with no runtime off

These are decided when the map or the shaders load, so a compare cvar can't turn them off without a restart. Each one's doc section says how to compare it with a restart:

- `r_linearLighting`
- `r_autoPBRConvert` (shiny stock models)
- `r_pbrPhysical` (physical light units)
- `r_sunShadowMode 1` as a whole (its softness has `r_shadowPCSSCompare`)
- `r_ssrStochastic` (`SSR_STOCHASTIC` is compiled in; SSR as a whole has `r_ssrCompare`)

Rend2's own features (exposure, POM, dynamic-light shadows) are the baseline, so they have none.

Possible later work: `r_ssrStochastic` could become a uniform branch, which would give it a compare cvar. Its cost on Intel needs measuring first.

## Naming inconsistencies (not changed: renames break saved configs)

1. **Compare cvars named differently from their feature cvar:**

   | Compare cvar | Feature cvar |
   |---|---|
   | `r_ltcSaberCompare` | `r_ltcSaberAreaLights` |
   | `r_volumetricFogRGBCompare` | `r_volumetricFogRGBExtinction` |
   | `r_grassCardCompare` | `r_grassCardMode` |
   | `r_rtShadowsCompare` | `r_sunShadowMode 2` |
   | `r_acidRainCompare` | `r_acidRainVisuals` |
   | `r_waterFoamCompare` | `r_waterFoamField` |
   | `r_waterCausticsCompare` | `r_waterCausticsMode` |
   | `r_cameraCompare` | `r_cameraMode` |
   | `r_aoCompare` | `r_aoMode` |

   `r_compare` hides this, because the short keys and the feature cvar names both work. A rename is not worth breaking configs for.
2. **Mixed prefixes within one system:**
   - `r_volumetricFog*` vs `r_volumetric*`: self-shadow, multiscatter, emission.
   - `r_weather*` vs `r_rain*`: wetness and runoff vs streaks, haze, splashes and lens.
   - `r_foliage*` vs `r_plant*` vs `r_leaf*` vs `r_grass*`.

   Recommendation: keep the old names and add no aliases. The pages and `r_compare` sections already group them.
3. **Compare or verify modes inside feature or debug cvars**, against the rule that comparing is the compare cvars' job:
   - `r_worldSurfaceList 2`
   - `r_shadowCache 2`
   - `r_shadowStaticCache 2`
   - `r_modelOcclusion 2`
   - `r_sunShadowVerify`

   These are internal exactness checks (cache vs no cache), not picture comparisons. They belong under Under the hood → testing flags, which is where the docs put them. Leave them.
4. The legacy `r_noserverghoul2` `Cvar_Get` is harmless and stays.

## Systems that could be merged

From strongest case to weakest. None of these were merged in this pass: each one changes saved configs or code structure, so each needs your decision.

1. **Material lights in fog: 7 compare cvars → 1.**
   - The 7: `fogshaderanim`, `fogshaderstages`, `fogcompilerlights`, `fogmodellights`, `fogbrushlights`, `fogpatchlights`, `fogadditivelights`.
   - They are source filters of one feature. Players want one switch; the per-source views could become `r_volumetricMaterialLightsCompare 3..9`.
2. **Wet surfaces + wet after the rain.**
   - `r_weatherWetness` and the persistence (`wetpersist`) are one wetness state over time.
   - Persistence could become a setting of wetness, with one compare.
3. **Puddles + rain rings in puddles.**
   - Rings only exist on puddles.
   - Rings could be a sub-setting of `r_puddles`, with `r_puddlesCompare 3` = puddles without rings.
4. **Rain streaks + distant rain (`rainlod`).** Distant rain is the far LOD of the streaks. One card already reads that way; the compares could fold.
5. **Relief family.**
   - The members: POM (Rend2), SSDM (`r_reliefMapping 2`), relief self-shadows, relief silhouettes and stone relief.
   - They are all `r_reliefMapping`-related. One "Relief" system with modes and sub-switches would be clearer than five cvars.
   - The docs already group them under *Surface detail and relief*.
6. **Auto PBR + roughness variation + shiny conversion.** One "materials from stock textures" system. Shiny conversion (`r_autoPBRConvert`) is load-time and the others are runtime, so a merge would only be on the docs/UI side.
7. **Material classification vs Auto PBR classes.**
   - Two classifiers over the same stock textures. One may be a superset of the other.
   - Worth checking whether Auto PBR can read the material classification instead of its own table. Not verified in this pass.
8. **Wind.**
   - The three: grass wind (`r_foliageWind`), plant wind and leaf flutter.
   - One breeze field drives all three. One `r_wind` switch with per-kind strengths would read better; the coherent breeze is already shared in code.
9. **Fog self-shadow + multiple scattering.** Multiscatter needs the self-shadow optical depth, so it is a quality level of it, e.g. `r_volumetricSelfShadow 2`.
10. **Emitter extraction.**
    - Four places find glowing surfaces: LTC lamp detection, auto emissive, volumetric material lights and emitter probes.
    - A shared emitter registry would avoid four scans with four thresholds. Not verified whether their criteria really differ.
11. **Softer ragdolls + softer animation.** Same soft-limit tables (`r_ragSoftLimits`, `r_animSoftLimits`). They could share one cvar with modes, but they are SP vs both, so keep them apart unless asked.

### The split that stays

- **Shadows vs lighting.** Kept apart. Players look for "shadows" by name.
- **Sky vs fog.** Kept apart in the docs, but both sit in one site section, "Fog, sky and atmosphere".
- **Reflections.** Kept as its own page under Lighting.
- **Water vs weather.** Kept apart. Rain on water sits on the water page because it is drawn by the water surface.
