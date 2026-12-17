# Реестр эффектов Jedi Academy

11 декабря 2026 г. · 379 путей EFX. Из них 376 есть в базовых архивах, три добавлены локальными PK3. Для 40 общих путей локальная версия отличается по SHA-256.

Направление указывает, с какого слоя начать разбор составного эффекта. Цифры в заголовках совпадают с разделами [основного отчёта](rend2-gameplay-fx-audit-2026-12-11.md). В строках общих путей состав примитивов взят из штатной версии. Изменённый локальный состав приведён в конце.

«Автокласс» — результат вызова `FxLayering::Classify` на полном пути. Он показывает действующую эвристику по имени для SP/MP. Фактические дополнительные слои зависят от примитивов, события и настроек рендера. `fxrunner` обозначает вызов дочернего эффекта. Счётчик размещений показывает экземпляры `fx_runner` в штатных BSP. Для добавленных путей показано число упоминаний в локальных BSP, если они есть.

## Покрытие направлений

| Направление | Штатные EFX | Локальные пути |
| --- | ---: | ---: |
| 01. Мгновенные выстрелы, снаряды и трассеры | 84 | 84 |
| 02. Попадания, рикошеты, искры и декали | 61 | 61 |
| 03. Взрывы, подрывы и ударные кольца | 37 | 38 |
| 04. Пламя, огнемёты и горячий выхлоп | 14 | 14 |
| 05. Дым, пар, газ и пыль в воздухе | 30 | 30 |
| 06. Вода, влага, водопады, кислота и лава | 19 | 19 |
| 07. Разрушение, осколки и контакт с грунтом | 31 | 31 |
| 08. Световые мечи | 8 | 8 |
| 09. Сила, молнии, щиты и особые способности | 30 | 32 |
| 10. Транспорт, турбины и постановочные лучи | 43 | 43 |
| 11. Респавн, телеграфы опасности и экранные сигналы | 19 | 19 |

## 01. Мгновенные выстрелы, снаряды и трассеры

| Путь под `effects/` | Примитивы | Автокласс | Размещения |
| --- | --- | --- | ---: |
| `atst/alt_muzzleflash.efx` | camerashake, light, line, orientedparticle, particle, sound | Выстрел | — |
| `atst/main_muzzleflash.efx` | camerashake, light, line, particle, sound | Выстрел | — |
| `atst/shot.efx` † | line ×2, particle | — | — |
| `atst/shot_red.efx` † | line ×2 | — | — |
| `atst/side_alt_shot.efx` | light, particle ×4, tail ×2 | — | — |
| `atst/side_main_shot.efx` | cylinder, line ×2, particle | — | — |
| `blaster/altmuzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | Выстрел | — |
| `blaster/muzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | Выстрел | — |
| `blaster/npcshot.efx` | line ×2 | — | — |
| `blaster/shot.efx` † | line ×2, particle | — | — |
| `bowcaster/altmuzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | Выстрел | — |
| `bowcaster/muzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | Выстрел | — |
| `bowcaster/shot.efx` † | cylinder, line ×2, particle | — | — |
| `bryar/altmuzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | Выстрел | — |
| `bryar/crackleshot.efx` | line, particle | — | — |
| `bryar/muzzle_flash.efx` | camerashake, light, line, particle, sound | Выстрел | — |
| `bryar/npcshot.efx` † | line ×2 | — | — |
| `bryar/shot.efx` † | line ×2, particle | — | — |
| `concussion/alt_miss.efx` | line, orientedparticle ×2, particle, sound, tail | — | — |
| `concussion/alt_ring.efx` | orientedparticle, particle ×2 | — | — |
| `concussion/altmuzzle_flash.efx` | light, line, orientedparticle, particle, sound | Выстрел | — |
| `concussion/muzzle_flash.efx` | light, line, orientedparticle, particle, sound | Выстрел | — |
| `concussion/shot.efx` † | line ×2, particle | — | — |
| `demp2/altmuzzle_flash.efx` | camerashake, forcefeedback, light, particle, sound | Выстрел | — |
| `demp2/muzzle_flash.efx` † | camerashake, forcefeedback, light, line, particle, sound | Выстрел | — |
| `demp2/projectile.efx` † | particle ×2 | — | — |
| `disruptor/alt_miss.efx` | cylinder ×2, decal, orientedparticle, particle ×2, sound | — | — |
| `disruptor/altmuzzle_flash.efx` | camerashake, forcefeedback, light, line, particle ×3, sound | Выстрел | — |
| `disruptor/line_cap.efx` | particle ×2 | — | — |
| `disruptor/muzzle_flash.efx` | camerashake, forcefeedback, light, line, particle ×3, sound | Выстрел | — |
| `disruptor/projectile.efx` | particle ×2 | — | — |
| `disruptor/rings.efx` | cylinder | — | — |
| `emplaced/muzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | Выстрел | — |
| `emplaced/shot.efx` † | line ×2, particle | — | — |
| `emplaced/shotnpc.efx` † | line ×2, particle | — | — |
| `env/hevil_bolt.efx` | line, particle | — | 1 |
| `env/ion_cannon.efx` | camerashake, light, line, particle, sound, tail | — | 1 |
| `env/lbolt1.efx` | line ×2, particle ×3 | — | 2 |
| `env/powerbolt.efx` | line ×2, particle ×3 | — | 46 |
| `env/powerbolt_long.efx` | line ×2, particle ×3 | — | 2 |
| `env/red_shot_spray.efx` | tail | — | 4 |
| `env/tasbolt.efx` | line ×2, particle ×2 | — | 1 |
| `env/tasbolt1.efx` | line ×2, particle ×2 | — | 1 |
| `env/vbolt.efx` | cylinder ×4, line ×2 | — | 1 |
| `eweb/muzzle_flash.efx` | camerashake, light, line, particle, sound | Выстрел | — |
| `eweb/shot.efx` † | line ×2, particle | — | — |
| `eweb/shotnpc.efx` † | line ×2, particle | — | — |
| `flechette/alt_shot.efx` † | particle ×2 | — | — |
| `flechette/altmuzzle_flash.efx` | camerashake, forcefeedback, light, line, particle ×2, sound, tail | Выстрел | — |
| `flechette/muzzle_flash.efx` | camerashake, forcefeedback, light, line, particle ×2, sound, tail | Выстрел | — |
| `flechette/shot.efx` † | particle | — | — |
| `noghri_stick/muzzle_flash.efx` | camerashake, light, line, particle, sound | Выстрел | — |
| `noghri_stick/shot.efx` † | line ×2, particle | — | — |
| `repeater/alt_projectile.efx` † | particle ×3 | — | — |
| `repeater/altmuzzle_flash.efx` | camerashake, forcefeedback, light, particle ×4, sound | Выстрел | — |
| `repeater/muzzle_flash.efx` † | camerashake, forcefeedback, light, line, particle, sound | Выстрел | — |
| `repeater/projectile.efx` † | particle ×3 | — | — |
| `rocket/altmuzzle_flash.efx` | camerashake, forcefeedback, light, line, orientedparticle, particle, sound | Выстрел | — |
| `rocket/muzzle_flash.efx` | camerashake, forcefeedback, light, line, orientedparticle, particle, sound | Выстрел | — |
| `rocket/muzzle_flash2.efx` | camerashake, forcefeedback, light, line, particle ×6, sound, tail ×4 | Выстрел | — |
| `rocket/shot.efx` | particle ×3, tail ×2 | Взрыв | — |
| `ships/conc_muzzleflash.efx` | camerashake, light, line, particle, sound | Выстрел | — |
| `ships/imp_blastermuzzleflash.efx` | light, line, particle, sound | Выстрел | — |
| `ships/imp_blastershot.efx` | line ×2, particle | — | — |
| `ships/imp_torpmuzzleflash.efx` | camerashake, light, line, particle, sound | Выстрел | — |
| `ships/imp_torpshot.efx` | particle ×2, tail | — | — |
| `ships/mine.efx` | particle ×2 | Взрыв | — |
| `ships/mine_launch.efx` | light, particle, sound | Взрыв | — |
| `ships/reb_blastermuzzleflash.efx` | light, line, particle, sound | Выстрел | — |
| `ships/reb_blastershot.efx` | line ×2, particle | — | — |
| `ships/reb_torpmuzzleflash.efx` | camerashake, light, line, particle, sound | Выстрел | — |
| `ships/reb_torpshot.efx` | particle ×2, tail | — | — |
| `ships/swoop_blastermuzzleflash.efx` | camerashake, light, line, particle, sound | Выстрел | — |
| `ships/swoop_blastershot.efx` | line ×2, particle | — | — |
| `ships/tiebomber_bomb_falling.efx` | particle ×2 | — | — |
| `ships/wedge_bomb.efx` | particle | — | 1 |
| `turret/hoth_muzzle_flash.efx` | camerashake, light, line, particle, sound | Выстрел | — |
| `turret/hoth_shot.efx` | line ×2, particle | — | — |
| `turret/muzzle_flash.efx` | forcefeedback, light, line, particle, sound | Выстрел | — |
| `turret/shot.efx` | line ×2 | — | — |
| `turret/turb_muzzle_flash.efx` | camerashake, light, line, particle, sound | Выстрел | — |
| `turret/turb_shot.efx` | line ×2, particle | — | — |
| `tusken/muzzle_flash.efx` | camerashake, light, line, particle ×4, sound | Выстрел | — |
| `tusken/shot.efx` | line ×2, particle | — | — |

## 02. Попадания, рикошеты, искры и декали

| Путь под `effects/` | Примитивы | Автокласс | Размещения |
| --- | --- | --- | ---: |
| `atst/droid_impact.efx` | particle ×2 | Удар: металл | — |
| `atst/flesh_impact.efx` | particle ×3 | — | — |
| `atst/side_main_impact.efx` | camerashake, decal, light, particle ×3, sound | Удар: энергия | — |
| `atst/wall_impact.efx` † | decal, fxrunner, line, particle, sound, tail | Удар: энергия | — |
| `blaster/deflect.efx` | forcefeedback, fxrunner, line, particle, sound, tail | — | — |
| `blaster/droid_impact.efx` | particle ×2 | Удар: металл | — |
| `blaster/flesh_impact.efx` | particle ×2 | — | — |
| `blaster/sparks.efx` | fxrunner, line, tail | Искры | — |
| `blaster/wall_impact.efx` † | decal, fxrunner, sound | Удар: металл | — |
| `bowcaster/bounce.efx` | orientedparticle | — | — |
| `bowcaster/bounce_wall.efx` | decal, orientedparticle | — | — |
| `bowcaster/deflect.efx` | forcefeedback, fxrunner, particle, sound, tail | — | — |
| `bryar/droid_impact.efx` | particle ×2 | Удар: металл | — |
| `bryar/flesh_impact.efx` | particle ×2 | — | — |
| `bryar/wall_impact.efx` † | decal, fxrunner, sound | Удар: металл | — |
| `bryar/wall_impact2.efx` † | decal, line, orientedparticle, particle ×2, sound, tail | Удар: металл | — |
| `bryar/wall_impact3.efx` † | decal, line, orientedparticle, particle ×2, sound, tail | Удар: металл | — |
| `concussion/alt_hit.efx` | line, orientedparticle ×2, particle, sound, tail | Удар: металл | — |
| `demp2/flesh_impact.efx` | particle ×2, sound | — | — |
| `demp2/wall_impact.efx` † | decal, orientedparticle ×3, particle, sound | Удар: металл | — |
| `disruptor/alt_hit.efx` | cylinder ×2 | Удар: металл | — |
| `disruptor/flesh_impact.efx` | particle ×3, sound | — | — |
| `disruptor/wall_impact.efx` | cylinder, decal, orientedparticle ×2, particle, sound | Удар: металл | — |
| `emplaced/wall_impact.efx` † | decal, fxrunner, line, particle, sound, tail | Удар: энергия | — |
| `eweb/flesh_impact.efx` | fxrunner, line, particle, sound, tail | — | — |
| `eweb/wall_impact.efx` † | decal, fxrunner, line, particle, sound, tail | Удар: энергия | — |
| `flechette/flesh_impact.efx` | decal, fxrunner, line, sound | — | — |
| `flechette/ricochet.efx` | decal, forcefeedback, sound | — | — |
| `flechette/wall_impact.efx` | decal, particle ×2, sound | Удар: металл | — |
| `melee/kick_impact.efx` | particle ×4, sound | Удар: энергия | — |
| `melee/kick_impact_silent.efx` | particle ×4 | Удар: энергия | — |
| `melee/punch_impact.efx` | particle, sound | Удар: энергия | — |
| `misc/glass_impact.efx` | particle, sound | — | — |
| `mp/test_sparks.efx` | particle ×2, tail | Искры | — |
| `mp/test_wall_impact.efx` | decal, fxrunner, sound | Удар: энергия | — |
| `noghri_stick/flesh_impact.efx` † | particle ×3, sound | — | — |
| `repeater/flesh_impact.efx` | orientedparticle ×3, sound | — | — |
| `repeater/wall_impact.efx` † | decal, orientedparticle ×3, sound | Удар: металл | — |
| `ships/conc_impact.efx` | camerashake, decal, flash ×2, light, particle ×3, sound | Удар: энергия | — |
| `ships/imp_blasterimpact.efx` | camerashake, decal, orientedparticle ×4, particle ×2, sound | Удар: металл | — |
| `ships/mine_impact.efx` | camerashake, decal, flash ×2, light, particle ×3, sound | Взрыв | — |
| `ships/proton_impact.efx` | camerashake, cylinder ×3, decal, light, orientedparticle, particle ×2, sound | Удар: энергия | — |
| `ships/reb_blasterimpact.efx` | decal, line, orientedparticle, particle ×3, sound, tail | Удар: металл | — |
| `ships/scrape_sparks.efx` | particle ×3, sound, tail | Искры | — |
| `ships/swoop_blasterhit.efx` | decal, fxrunner, sound | — | — |
| `sparks/blood_sparks.efx` | fxrunner | — | — |
| `sparks/blood_sparks2.efx` | particle ×4 | — | — |
| `sparks/bluesparks.efx` | particle ×2, tail | Искры | 15 |
| `sparks/bluesparks_w_sound.efx` | particle ×2, sound, tail | Искры | 11 |
| `sparks/spark.efx` | line, particle, sound, tail | Искры | 18 |
| `sparks/spark_exp_nosnd.efx` | line, particle, tail ×2 | Искры | — |
| `sparks/spark_explosion.efx` | fxrunner, line, particle, sound, tail | Взрыв | — |
| `sparks/spark_light.efx` | camerashake, light, line, particle, sound, tail | Искры | 3 |
| `sparks/spark_nosnd.efx` | line, particle, tail | Искры | 10 |
| `stunbaton/flesh_impact.efx` | camerashake, forcefeedback, particle ×3, sound | — | — |
| `turret/flesh_impact.efx` | particle ×2 | — | — |
| `turret/hoth_impact.efx` | line, particle ×3, sound, tail | Удар: энергия | — |
| `turret/turb_impact.efx` | camerashake, orientedparticle ×3, sound | Удар: энергия | — |
| `turret/wall_impact.efx` | decal, line, particle ×2, sound, tail | Удар: энергия | — |
| `tusken/hit.efx` | particle ×2, sound | Удар: энергия | — |
| `tusken/hitwall.efx` | decal, fxrunner, sound | Удар: энергия | — |

## 03. Взрывы, подрывы и ударные кольца

| Путь под `effects/` | Примитивы | Автокласс | Размещения |
| --- | --- | --- | ---: |
| `atst/side_alt_explosion.efx` † | camerashake, decal, flash ×2, light, particle ×4, sound | Взрыв | — |
| `atst/side_alt_explosion2.efx` ◇ | camerashake, decal, light, particle ×4, sound | Взрыв | — |
| `bowcaster/explosion.efx` † | camerashake, decal, orientedparticle ×3, sound | Взрыв | — |
| `concussion/explosion.efx` † | camerashake, flash, orientedparticle, particle ×5, sound, tail | Взрыв | — |
| `demp2/altdetonate.efx` † | decal, electricity ×4, flash | — | — |
| `detpack/explosion.efx` | camerashake, decal, light, particle ×3, sound, tail | Взрыв | — |
| `emplaced/explode.efx` | camerashake, emitter, light, particle ×4, sound | Взрыв | — |
| `env/ion_cannon_explosion.efx` | camerashake, decal, light, particle ×4, sound ×2 | Взрыв | — |
| `env/med_explode.efx` | particle ×4 | Взрыв | — |
| `env/med_explode2.efx` | particle ×5, sound | Взрыв | — |
| `env/small_explode.efx` | particle ×4 | Взрыв | — |
| `explosions/droidexplosion1.efx` | camerashake, light, particle ×5, sound, tail ×2 | Взрыв | 6 |
| `explosions/explosion1.efx` | camerashake, light, particle ×4 | Взрыв | 19 |
| `explosions/explosion1_console.efx` | camerashake, light, particle ×4, sound | Взрыв | — |
| `explosions/explosion2.efx` | camerashake, light, particle ×4, sound | Взрыв | 3 |
| `explosions/fighter_explosion2.efx` | decal, emitter, particle ×7, sound, tail ×2 | Взрыв | 4 |
| `explosions/hugeexplosion1.efx` | decal, particle ×6, sound, tail ×2 | Взрыв | 46 |
| `explosions/hugeexplosion3.efx` | camerashake, emitter, light, particle ×6, sound, tail ×2 | Взрыв | 1 |
| `explosions/probeexplosion1.efx` | camerashake, emitter, light, particle ×6, sound, tail ×2 | Взрыв | 2 |
| `explosions/wedge_explosion1.efx` | camerashake, cylinder ×2, emitter, light, particle ×7, sound, tail | Взрыв | 7 |
| `flechette/alt_blow.efx` | camerashake, decal, light, particle ×4, sound, tail | — | — |
| `repeater/concussion.efx` † | camerashake, cylinder ×3, decal, light, orientedparticle, particle ×2, sound | — | — |
| `rocket/explosion.efx` † | camerashake, decal, flash ×2, light, particle ×3, sound | Взрыв | — |
| `ships/dest_destroyed.efx` | camerashake, cylinder ×2, emitter, light, particle ×7, sound, tail | — | — |
| `ships/ls_explosion.efx` | camerashake, emitter ×3, light, orientedparticle, particle ×7, sound, tail | Взрыв | — |
| `ships/sd_explosion.efx` | camerashake, light, particle ×4, sound ×4 | Взрыв | — |
| `ships/ship_explosion2.efx` | camerashake, cylinder ×2, emitter, light, particle ×7, sound, tail | Взрыв | 12 |
| `ships/ship_explosion_mark.efx` | decal, particle ×2 | Взрыв | — |
| `ships/swoop_explosion.efx` | camerashake, cylinder, light, particle ×6, sound, tail | Взрыв | — |
| `ships/tb_explosion.efx` | camerashake, emitter ×3, light, orientedparticle, particle ×7, sound, tail | Взрыв | — |
| `ships/tf_explosion.efx` | camerashake, emitter ×3, light, orientedparticle, particle ×7, sound, tail | Взрыв | — |
| `ships/tiebomber_explosion2.efx` | camerashake, orientedparticle, particle ×4, sound | Взрыв | 4 |
| `ships/xw_explosion.efx` | camerashake, emitter ×3, light, orientedparticle, particle ×7, sound, tail | Взрыв | — |
| `ships/z95_explosion.efx` | camerashake, emitter ×3, light, orientedparticle, particle ×7, sound, tail | Взрыв | — |
| `thermal/explosion.efx` | camerashake, decal, light, particle ×3, sound | Взрыв | — |
| `thermal/shockwave.efx` † | cylinder ×2 | Взрыв | — |
| `tripmine/explosion.efx` | camerashake, decal, light, particle ×4, sound, tail | Взрыв | — |
| `turret/explode.efx` | camerashake, decal, light, particle ×4, sound, tail | Взрыв | — |

## 04. Пламя, огнемёты и горячий выхлоп

| Путь под `effects/` | Примитивы | Автокласс | Размещения |
| --- | --- | --- | ---: |
| `bespin/flamejet.efx` | particle | Огонь | 4 |
| `boba/fthrw.efx` | particle | — | — |
| `env/fire.efx` | particle ×3 | Огонь | 1 |
| `env/fire_wall.efx` | particle ×2 | Огонь | 26 |
| `env/flame_jet.efx` | particle ×3, sound | Огонь | 3 |
| `env/mini_flamejet.efx` | particle | Огонь | — |
| `env/small_fire.efx` | particle ×4 | Огонь | 405 |
| `env/small_fire_blue.efx` | particle ×3 | Огонь | 2 |
| `env/small_fire_green.efx` | particle ×4 | Огонь | 2 |
| `env/small_fire_lod.efx` | particle ×4 | Огонь | 169 |
| `env/small_fire_red.efx` | particle ×4 | Огонь | 2 |
| `rockettrooper/flamenew.efx` | particle ×2, tail | Огонь | — |
| `ships/dest_burning.efx` | particle ×3 | Огонь | — |
| `ships/fire.efx` | particle ×3 | Огонь | — |

## 05. Дым, пар, газ и пыль в воздухе

| Путь под `effects/` | Примитивы | Автокласс | Размещения |
| --- | --- | --- | ---: |
| `bespin/dust.efx` | particle | — | 3 |
| `blaster/smoke_bolton.efx` | particle | — | — |
| `chunks/dustfall.efx` | particle ×2, sound | — | 74 |
| `disruptor/death_smoke.efx` | particle ×2 | — | — |
| `emitter/small_smoke_trail.efx` | particle ×2 | — | — |
| `emitter/smoke_trail.efx` | particle | — | — |
| `emitter/smoke_trail_fire.efx` | particle ×2 | Огонь | — |
| `emplaced/dead_smoke.efx` | particle | — | — |
| `env/impact_dust.efx` | particle ×4 | Удар: камень | 8 |
| `env/impact_dustonly.efx` | particle ×3 | Удар: камень | — |
| `env/mini_gasjet.efx` | tail ×2 | — | — |
| `env/slide_dust.efx` | particle ×4 | — | — |
| `env/tgas_4emit.efx` | particle ×4 | — | 2 |
| `misc/breath.efx` | particle | — | — |
| `mrancor/breath.efx` | particle ×4 | — | — |
| `noghri_stick/gas_cloud.efx` | particle ×2 | — | — |
| `repeater/muzzle_smoke.efx` | particle ×2 | Выстрел | — |
| `ships/swoop_dust.efx` | particle | — | — |
| `volumetric/black_smoke.efx` † | particle | — | — |
| `volumetric/black_smoke2.efx` | particle | — | 1 |
| `volumetric/byss_air.efx` | particle | — | 10 |
| `volumetric/droid_smoke.efx` † | particle | — | 10 |
| `volumetric/dust_cloud.efx` | particle | — | 1 |
| `volumetric/large_fast_steam2.efx` | particle | — | 4 |
| `volumetric/large_steam.efx` | particle | — | 20 |
| `volumetric/pressurized_steam.efx` | particle | — | 16 |
| `volumetric/smoke.efx` | particle | — | — |
| `volumetric/steam.efx` | particle ×2 | — | 5 |
| `volumetric/steam_jet.efx` | particle, tail | — | 27 |
| `volumetric/t3_rift_steam1.efx` | camerashake, particle | — | 2 |

## 06. Вода, влага, водопады, кислота и лава

| Путь под `effects/` | Примитивы | Автокласс | Размещения |
| --- | --- | --- | ---: |
| `env/acid_splash.efx` | particle, sound, tail ×2 | — | — |
| `env/lava_flow2.efx` | particle ×3, sound | — | 5 |
| `env/lava_splash.efx` | particle ×4, sound | — | — |
| `env/lava_splurt.efx` | particle ×4, sound | — | 1 |
| `env/lavacool.efx` | particle ×5 | — | 1 |
| `env/spout.efx` | particle | — | 16 |
| `env/water_drops.efx` | particle | — | 5 |
| `env/water_drops_steam.efx` | tail ×2 | — | 1 |
| `env/water_impact.efx` | particle, sound, tail ×2 | — | — |
| `env/water_mist.efx` | particle | — | 6 |
| `env/water_splash.efx` | orientedparticle ×2, particle ×2 | — | — |
| `env/water_steam2.efx` | particle, tail | — | — |
| `env/water_steam3.efx` | particle, tail | — | — |
| `env/waterfall_mist.efx` | particle | — | 43 |
| `env/waterfall_splash.efx` | orientedparticle ×2 | — | 2 |
| `env/waterspray.efx` | particle ×3, tail ×3 | — | 1 |
| `misc/waterbreath.efx` | particle | — | — |
| `world/acid_fizz.efx` | particle, sound | — | — |
| `world/waterfall3.efx` | tail | — | 1 |

## 07. Разрушение, осколки и контакт с грунтом

| Путь под `effects/` | Примитивы | Автокласс | Размещения |
| --- | --- | --- | ---: |
| `chunks/chain.efx` | particle ×4 | — | 2 |
| `chunks/glassbreak.efx` | particle ×2 | — | — |
| `chunks/grateexplode.efx` | emitter, particle ×3 | Взрыв | — |
| `chunks/metalexplode.efx` | particle ×2 | Взрыв | — |
| `chunks/probehead.efx` | emitter, sound | — | — |
| `chunks/r5d2head.efx` | emitter, sound | — | — |
| `chunks/r5d2head_veh.efx` | emitter ×2, sound ×2 | — | — |
| `chunks/r5d2headland.efx` | sound | — | — |
| `chunks/r5headsmall_chunks.efx` | emitter, sound | — | — |
| `chunks/rock_falling.efx` | emitter | — | 1 |
| `chunks/rockbreaklg.efx` | camerashake, particle ×2 | — | — |
| `chunks/rockbreakmed.efx` | camerashake, particle ×2 | — | — |
| `chunks/rockimpact.efx` | particle ×2, sound | Удар: камень | — |
| `chunks/ropebreak.efx` | particle ×2 | — | — |
| `chunks/sparkexplode.efx` | particle ×2, tail | Взрыв | — |
| `env/rock_smash.efx` | particle ×2, sound | — | — |
| `env/rockfall_noshake.efx` | emitter ×2, sound | — | 14 |
| `env/sand_dive.efx` | particle ×4, sound | — | 3 |
| `env/sand_move.efx` | orientedparticle ×2, particle | — | — |
| `env/sand_move_breach.efx` | orientedparticle, particle, sound, tail | — | — |
| `env/sand_spray.efx` | particle, sound, tail | — | — |
| `explosions/wall_break.efx` | particle ×4 | Взрыв | 1 |
| `materials/dirt_large.efx` | particle ×4, sound | — | — |
| `materials/gravel.efx` | particle ×3 | — | — |
| `materials/gravel_large.efx` | particle ×5, sound | — | — |
| `materials/mud.efx` | line ×2, particle ×2 | — | — |
| `materials/mud_large.efx` | line ×2, particle ×2, sound | — | — |
| `materials/sand.efx` | particle ×2 | — | — |
| `materials/sand_large.efx` | particle ×4, sound | — | — |
| `materials/snow.efx` | particle ×2 | — | — |
| `materials/snow_large.efx` | particle ×3, sound | — | — |

## 08. Световые мечи

| Путь под `effects/` | Примитивы | Автокласс | Размещения |
| --- | --- | --- | ---: |
| `saber/blood_sparks_25_mp.efx` | particle ×2 | — | — |
| `saber/blood_sparks_50_mp.efx` | particle ×2 | — | — |
| `saber/blood_sparks_mp.efx` | particle ×2 | — | — |
| `saber/boil.efx` | orientedparticle, particle ×4, sound | — | — |
| `saber/fizz.efx` | particle ×3, sound | — | — |
| `saber/saber_block.efx` | fxrunner, particle, tail ×2 | — | — |
| `saber/saber_clash.efx` | fxrunner, particle, sound, tail ×2 | — | — |
| `saber/saber_cut.efx` | fxrunner, line, particle, sound, tail | — | — |

## 09. Сила, молнии, щиты и особые способности

| Путь под `effects/` | Примитивы | Автокласс | Размещения |
| --- | --- | --- | ---: |
| `env/electricity.efx` | electricity, particle | — | 1 |
| `env/huge_lightning.efx` | electricity | — | — |
| `env/small_electricity.efx` | electricity ×2 | — | 4 |
| `env/small_electricity2.efx` | electricity ×2 | — | 6 |
| `env/veryelectric.efx` | electricity, sound | — | 1 |
| `force/confusion.efx` | particle ×2 | — | — |
| `force/confusion_old.efx` | particle | — | — |
| `force/drain_hand.efx` | particle ×3 | — | — |
| `force/force_touch.efx` | particle, sound | — | — |
| `force/heal.efx` | particle ×7 | — | — |
| `force/heal2.efx` | particle | — | — |
| `force/kothos_beam.efx` | particle, tail | — | — |
| `force/kothos_recharge.efx` | particle ×4 | — | — |
| `force/lightning.efx` † | electricity, particle | — | 2 |
| `force/lightningwide.efx` † | electricity, particle | — | — |
| `force/pushblur.efx` | particle | — | — |
| `force/rage2.efx` | particle ×3 | — | — |
| `howler/sonic.efx` | particle ×2 | — | — |
| `misc/mp/drain.efx` ◇ | electricity, light, particle | — | — |
| `misc/mp/drainwide_new.efx` ◇ | electricity ×2, light, particle | — | — |
| `mp/drain.efx` | electricity, particle | — | — |
| `mp/drainhit.efx` | orientedparticle, particle ×2, sound | — | — |
| `mp/drainwide.efx` | electricity, particle | — | — |
| `mp/drainwide_new.efx` | electricity ×2, particle | — | — |
| `scepter/beam.efx` | line ×2, particle ×3 | — | — |
| `scepter/beam_warmup.efx` | light, line ×2, particle ×2 | — | — |
| `scepter/impact.efx` | decal, orientedparticle, particle ×2, sound | Удар: энергия | — |
| `scepter/invincibility.efx` | particle ×2 | — | — |
| `scepter/recharge.efx` | electricity, particle | — | — |
| `scepter/slam.efx` | camerashake, cylinder ×3, decal, light, orientedparticle, particle ×2, sound | — | — |
| `scepter/slam_warmup.efx` | light, line ×2, particle ×2 | — | — |
| `scepter/sword.efx` | electricity, particle | — | — |

## 10. Транспорт, турбины и постановочные лучи

| Путь под `effects/` | Примитивы | Автокласс | Размещения |
| --- | --- | --- | ---: |
| `boba/jet.efx` | particle ×3, tail ×2 | — | — |
| `boba/jetsp.efx` | particle ×3, tail ×2 | — | — |
| `cinematics/takeoff.efx` | orientedparticle ×9 | — | 3 |
| `cinematics/tiny_tractor_beam.efx` | cylinder | — | 3 |
| `env/beam.efx` | emitter, line ×2 | — | 1 |
| `env/beam_bolts.efx` | electricity ×2 | — | — |
| `env/beam_lights.efx` | fxrunner, light | — | — |
| `env/btend.efx` | orientedparticle | — | — |
| `env/dome.efx` | cylinder ×6 | — | 1 |
| `env/red_cyc.efx` | cylinder ×2, line ×8 | — | 1 |
| `env/targ_beam.efx` | line ×2, particle ×2 | — | — |
| `env/targ_beam_impact.efx` | orientedparticle, particle ×3, sound, tail | Удар: энергия | — |
| `env/thruster_spray.efx` | particle | — | — |
| `env/tractor_beam.efx` | line ×9 | — | 1 |
| `rockettrooper/light_cone.efx` | cylinder, orientedparticle, particle ×4 | — | — |
| `ships/burner.efx` | cylinder | Огонь | — |
| `ships/heavydmg.efx` | electricity, particle ×2 | — | — |
| `ships/hyperspace_stars.efx` | tail ×4 | — | — |
| `ships/jet.efx` | particle ×4, tail ×2 | — | — |
| `ships/lightdmg.efx` | electricity, line, particle, tail ×2 | — | — |
| `ships/sd_exhaust.efx` | particle | — | — |
| `ships/shuttle_exhaust.efx` | particle ×2 | — | — |
| `ships/swoop_turbo_start.efx` | particle ×3, sound | — | — |
| `ships/tb_lwing.efx` | emitter | — | — |
| `ships/tb_nose.efx` | emitter | — | — |
| `ships/tb_rwing.efx` | emitter | — | — |
| `ships/tf_lwing.efx` | emitter | — | — |
| `ships/tf_nose.efx` | emitter | — | — |
| `ships/tf_rwing.efx` | emitter | — | — |
| `ships/tiebomber_exhaust.efx` | particle ×3 | — | — |
| `ships/tiebomber_exhaust_turbo.efx` | particle ×3 | — | — |
| `ships/tiefighter_exhaust.efx` | particle ×2 | — | — |
| `ships/tiefighter_exhaust_turbo.efx` | particle ×3 | — | — |
| `ships/tractor_beam.efx` | cylinder | — | — |
| `ships/vehicle_wake.efx` | particle, sound, tail ×2 | — | — |
| `ships/xw_lwing.efx` | emitter | — | — |
| `ships/xw_nose.efx` | emitter | — | — |
| `ships/xw_rwing.efx` | emitter | — | — |
| `ships/xwing_exhaust.efx` | particle ×2 | — | — |
| `ships/xwing_exhaust_turbo.efx` | particle ×2 | — | — |
| `ships/z95_lwing.efx` | emitter | — | — |
| `ships/z95_nose.efx` | emitter | — | — |
| `ships/z95_rwing.efx` | emitter | — | — |

## 11. Респавн, телеграфы опасности и экранные сигналы

| Путь под `effects/` | Примитивы | Автокласс | Размещения |
| --- | --- | --- | ---: |
| `detpack/muzzle_flash.efx` | forcefeedback, sound | Выстрел | — |
| `env/quake_small.efx` | camerashake | — | 12 |
| `env/quake_smaller.efx` | camerashake | — | — |
| `misc/genrings.efx` | cylinder ×2 | — | 22 |
| `misc/possession.efx` | particle ×3 | — | 1 |
| `mp/bluecrystalrespawn.efx` | electricity, particle | — | — |
| `mp/crystalbeamred.efx` | line ×2 | — | 4 |
| `mp/greencrystalrespawn.efx` | electricity, particle | — | — |
| `mp/itemcone.efx` | cylinder, orientedparticle, particle ×4 | — | — |
| `mp/jedispawn.efx` | emitter, line ×2 | — | — |
| `mp/redcrystalrespawn.efx` | electricity, particle | — | — |
| `mp/scepterrespawn.efx` | electricity ×2, particle | — | — |
| `mp/spawn.efx` | emitter, line ×2 | — | — |
| `thermal/muzzle_flash.efx` | forcefeedback, sound | Выстрел | — |
| `tripmine/glowbit.efx` | particle ×3 | Взрыв | — |
| `tripmine/laser.efx` | line ×2, particle ×2 | Взрыв | — |
| `tripmine/laserimpactglow.efx` | orientedparticle ×2 | Взрыв | — |
| `tripmine/lasermp.efx` | line ×2, particle ×2 | Взрыв | — |
| `tripmine/muzzle_flash.efx` | forcefeedback, sound | Выстрел | — |

## Локальные версии

† — заменённый EFX. ◇ — добавленный EFX. Здесь показан состав версии с наивысшим приоритетом в проверенном наборе PK3. Порядок архивов приведён в основном отчёте.

| Путь под `effects/` | Победивший PK3 | Локальные примитивы |
| --- | --- | --- |
| `atst/shot.efx` | `GGDynamicWeapons.pk3` | light, line ×2, particle |
| `atst/shot_red.efx` | `GGDynamicWeapons.pk3` | light, line ×2 |
| `atst/side_alt_explosion.efx` | `GGDynamicWeapons.pk3` | camerashake, decal, light, particle ×4, sound |
| `atst/side_alt_explosion2.efx` | `GGDynamicWeapons.pk3` | camerashake, decal, light, particle ×4, sound |
| `atst/wall_impact.efx` | `GGDynamicWeapons.pk3` | decal, fxrunner, light, line, particle, sound, tail |
| `blaster/shot.efx` | `GGDynamicWeapons.pk3` | light, line ×2, particle |
| `blaster/wall_impact.efx` | `GGDynamicWeapons.pk3` | decal, fxrunner, light, sound |
| `bowcaster/explosion.efx` | `GGDynamicWeapons.pk3` | camerashake, decal, light, orientedparticle ×3, sound |
| `bowcaster/shot.efx` | `GGDynamicWeapons.pk3` | cylinder, light, line ×2, particle |
| `bryar/npcshot.efx` | `GGDynamicWeapons.pk3` | light, line ×2 |
| `bryar/shot.efx` | `GGDynamicWeapons.pk3` | light, line ×2, particle |
| `bryar/wall_impact.efx` | `GGDynamicWeapons.pk3` | decal, fxrunner, light, sound |
| `bryar/wall_impact2.efx` | `GGDynamicWeapons.pk3` | decal, light, line, orientedparticle, particle ×2, sound, tail |
| `bryar/wall_impact3.efx` | `GGDynamicWeapons.pk3` | decal, light, line, orientedparticle, particle ×2, sound, tail |
| `concussion/explosion.efx` | `GGDynamicWeapons.pk3` | camerashake, light, orientedparticle, particle ×5, sound, tail |
| `concussion/shot.efx` | `GGDynamicWeapons.pk3` | light, line ×2, particle |
| `demp2/altdetonate.efx` | `GGDynamicWeapons.pk3` | decal, electricity ×4 |
| `demp2/muzzle_flash.efx` | `GGDynamicWeapons.pk3` | camerashake, light, line, particle, sound |
| `demp2/projectile.efx` | `GGDynamicWeapons.pk3` | light, particle ×2 |
| `demp2/wall_impact.efx` | `GGDynamicWeapons.pk3` | decal, light, orientedparticle ×3, particle, sound |
| `emplaced/shot.efx` | `GGDynamicWeapons.pk3` | light, line ×2, particle |
| `emplaced/shotnpc.efx` | `GGDynamicWeapons.pk3` | light, line ×2, particle |
| `emplaced/wall_impact.efx` | `GGDynamicWeapons.pk3` | decal, fxrunner, light, line, particle, sound, tail |
| `eweb/shot.efx` | `GGDynamicWeapons.pk3` | light, line ×2, particle |
| `eweb/shotnpc.efx` | `GGDynamicWeapons.pk3` | light, line ×2, particle |
| `eweb/wall_impact.efx` | `GGDynamicWeapons.pk3` | decal, fxrunner, light, line, particle, sound, tail |
| `flechette/alt_shot.efx` | `GGDynamicWeapons.pk3` | light, particle ×2 |
| `flechette/shot.efx` | `GGDynamicWeapons.pk3` | light, particle |
| `force/lightning.efx` | `GGDynamicWeapons.pk3` | electricity, light, particle |
| `force/lightningwide.efx` | `GGDynamicWeapons.pk3` | electricity, light, particle |
| `misc/mp/drain.efx` | `GGDynamicWeapons.pk3` | electricity, light, particle |
| `misc/mp/drainwide_new.efx` | `GGDynamicWeapons.pk3` | electricity ×2, light, particle |
| `noghri_stick/flesh_impact.efx` | `GGDynamicWeapons.pk3` | light, particle ×3, sound |
| `noghri_stick/shot.efx` | `GGDynamicWeapons.pk3` | light, line ×2, particle |
| `repeater/alt_projectile.efx` | `GGDynamicWeapons.pk3` | light, particle ×3 |
| `repeater/concussion.efx` | `GGDynamicWeapons.pk3` | camerashake, cylinder ×3, decal, light, orientedparticle, particle ×2, sound |
| `repeater/muzzle_flash.efx` | `GGDynamicWeapons.pk3` | camerashake, light, line, particle, sound |
| `repeater/projectile.efx` | `GGDynamicWeapons.pk3` | light, particle ×3 |
| `repeater/wall_impact.efx` | `GGDynamicWeapons.pk3` | decal, light, orientedparticle ×3, sound |
| `rocket/explosion.efx` | `zz_volumetric_media_test.pk3` | camerashake, decal, flash ×2, light, particle ×3, sound |
| `thermal/shockwave.efx` | `GGDynamicWeapons.pk3` | cylinder ×2 |
| `volumetric/black_smoke.efx` | `zz_volumetric_media_test.pk3` | particle |
| `volumetric/droid_smoke.efx` | `zz_volumetric_media_test.pk3` | particle |

Подробные поля, ссылки на дочерние EFX, шейдеры, альтернативы и размещения доступны в [штатной инвентаризации](../build/fx-report-2026-12-11/stock/inventory.md) и [инвентаризации локальных PK3](../build/fx-report-2026-12-11/installed/inventory.md). Команды для повторного сбора приведены в основном отчёте.
