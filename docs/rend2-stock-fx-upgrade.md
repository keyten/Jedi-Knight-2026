# Stock effects upgrade

[In-game comparisons for the stock FX upgrade](rendering-features/effects.md#stock-fire-exhaust-and-explosions) · [Stock arcs, sparks, water and dust](rendering-features/effects.md#stock-arcs-sparks-water-and-dust) · [Material impacts and weapon effects](rendering-features/effects.md#material-impacts-and-weapon-effects).

`~rend2_stock_fx.pk3` overrides stock EFX paths and supplies their render materials. Put it in the same `base` directory as the game PK3s. Keep the tilde prefix. Jedi Academy compares PK3 names after converting ASCII letters to uppercase, so the tilde places this pack after the existing `zzzz_rend2_authored_fx.pk3` and `zzzzz_rend2_stock_smoke.pk3`.

The pack includes the previous smoke and steam assets. The existing authored FX pack supplies the entity overrides and the other authored effects on the installation. In particular, its `maps/kor1.ent` routes the baked torches to the updated `env/small_fire_kor1` without an extra light. The new pack preserves the waterfall mist EFX and its existing volume recognition.

Run `exec rend2_stock_fx.cfg` to enable flipbooks, six-way shading, volume settings, additive ribbon batching, projectile splashes and the opt-in client effects. Restart the renderer for latched graphics settings. The atlas shaders have a static TGA fallback when flipbook rendering is disabled. Remove the PK3 to return the asset overrides to the previously installed versions.

## Client controls

The new controls default to off and apply live in SP and MP.

| Cvar | Effect |
| --- | --- |
| `fx_stockMaterialImpacts` | Uses the impact trace to add directional sparks on metal, dust on mineral surfaces and a short glint on glass. Covers pistol, blaster, bowcaster, primary repeater and primary flechette wall events, plus the MP emplaced blaster. The gun's existing contact flash, sounds and decals still play. |
| `fx_stockSaberTrail` | Avoids stretched ribbons across large steps. Blends the old edge of the energy trail into the current blade and ends the SP blade at the solid impact point. |
| `fx_stockSaberCore` | Reduces glow and core width flicker and limits the width increase during ignition. |
| `fx_stockDisruptor` | Adds a short warm halo along the primary and charged shot's existing start and end positions. |

## Force Push and Pull

Use the updated pack and client together. The archived switch `fx_fireForce` defaults to 1.
Set it to 0 for a live comparison. Fire reacts independently of the foliage and modern world switches.
Visual gusts reach 90 degrees from the cast axis in every direction. Strength falls smoothly to zero
at the edge and at maximum range. In SP, player and NPC casts use the game range and power level.
With fx_modernMotion enabled, fx_smokeForce (archived, default 1) carries turbulent soot and modern smoke
toward or away from the caster. This also covers turbulent fireResponse smoke, without stacking gusts.
Switching it off restores the original fireResponse and worldResponse paths. Steam is unaffected.
In MP, remote casts use the existing snapshot estimate of level 2.

Set `fireResponse` inside each participating EFX primitive. Omitted or unknown roles are inert.

| Primitive | Value | Response |
| --- | --- | --- |
| Particle | base | Holds the flame close to its source |
| Particle | flame | Older tongues bend further and briefly shrink in a strong gust |
| Particle | smoke | Carries the plume along the gust |
| Particle | spark | Gives loose sparks a faster kick |
| Light or FillLight | light | Shifts and dims the dynamic light through blowout and recovery |

A sufficiently strong gust suppresses the hot sprites and dynamic light together. A continuously running
emitter relights within 820 ms of the front passing. Baked lighting and the damage radius are independent.
The client tracks up to eight waves and shares static world visibility checks within 16 units of an emitter.
It issues at most eight new rays per FX update. Moving doors are outside that visibility test.

See the [in-game Push, Pull and relight screenshots](rendering-features/effects.md#fire-reacts-to-force-push-and-pull).

## Content and rendering

- Torches and flame jets use separate flipbook and motion profiles for the hot sprite and the rising smoke. Colored flames keep their original hue cues. The compact jet uses fewer overlapping sprites.
- Rocket exhaust and both jetpack variants use the world-space puffs and the existing additive trail path. Transport exhaust and swoop boost use adjusted age curves. Mines, detpacks and large staged explosions use their own smoke opacity while preserving the original ignition light, sounds and decals.
- Power bolts keep their two stock lines and add two short arcs. Blue sparks retain their stock generator and sound variants, backed by the existing GPU spark system where enabled. The package also specifies an explicit GPU layer for builds with authored GPU primitives. The two smoke references in `sparks/spark_explosion` point at their full stock paths.
- Water uses shorter-lived spray and plane-aligned foam. Projectile splashes use their existing entry event and water impulse. Acid and lava retain separate colors and material responses. Rock impact and falling dust use tuned smoke animation and fewer redundant sprites.
- Cold breath keeps the stock effect: its puffs are nearly transparent, and yelling repeats them every 300 ms. Saber steam and the water spout stay thin for the same reason. In the other stock explosions the lingering smoke uses the soot animation with a flow scaled to the puff size.
- Saber EFX refine clash, wall contact and steam when the blade meets water. Force Lightning and Drain keep their authored origin and cone with revised electric accents. The Disruptor impact uses a soft contact ring.

The art uses age-driven sprite flipbooks with a still fallback, separates hot emissive sprites from smoke, and assigns contact effects by a collision surface ID. Stock particle counts were reduced on several effects with high translucent overlap. [Niagara Flipbook Baker](https://dev.epicgames.com/documentation/en-us/unreal-engine/niagara-flipbook-baker-quick-start-guide-in-unreal-engine) · [Niagara surface filtering](https://dev.epicgames.com/documentation/en-us/unreal-engine/combining-collision-effects-in-niagara-data-channels?application_version=5.6) · [Niagara scalability](https://dev.epicgames.com/documentation/en-us/unreal-engine/scalability-and-best-practices-for-niagara).

## Rebuilding the PK3

The builder needs Python with Pillow, your four retail PK3s, and the previously built smoke and steam PK3. Pass the authored pack if available so the builder can preserve its light and haze blocks. The output records the source archive and CRC for each override.

```powershell
python tools/fx/build_stock_fx_pk3.py `
  --base "path/to/Jedi Academy/GameData/base" `
  --authored "path/to/zzzz_rend2_authored_fx.pk3" `
  --smoke "path/to/zzzzz_rend2_stock_smoke.pk3" `
  --output "output/stock-effects/~rend2_stock_fx.pk3"
```

## Validation

The SP and MP game modules built in Release x64. A hidden, silent SP session on `hoth3` compared the existing authored and smoke packs with the upgraded pack. The comparison covered torches, a mini-jet, rocket exhaust, the rocket and detpack blasts, power bolts, blue sparks, water, dust and saber and Disruptor contacts. Live play exercised saber swings, blaster fire and the Disruptor event handler. MP was build-checked.

GPU figures are the ranges of two median Main View measurements on an RTX 2060 at 800 × 450. Each scene fired 24 emitters at fixed positions and seeds. Each median has 48 sampled frames after warm-up. The item counts are the renderer's recorded draw-list entries, which can include non-particle draws.

| Effect | Main View before, ms | Main View after, ms | Draw-list items before → after |
| --- | ---: | ---: | ---: |
| Blue sparks | 3.13–3.80 | 2.90–2.99 | 67–81 → 65–67 |
| Water impact | 3.05–3.11 | 3.31–3.44 | 68 → 78 |
| Mini flame jet | 3.31–3.34 | 2.97–3.03 | 69 → 66 |
| Rocket exhaust | 3.04–3.61 | 3.02–3.55 | 120–127 → 79–91 |

The water effect adds a separate surface-aligned ring and uses an animated spray cloud. It cost 0.25–0.33 ms more in this stress test. The rocket exhaust reduced draw-list entries and its GPU measurements overlapped. The three new material recipes loaded in SP. Their direct-preview shots and the in-game weapon shots exercise different paths.
