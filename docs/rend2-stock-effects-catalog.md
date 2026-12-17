# Поимённый каталог стоковых эффектов Jedi Academy

Все 376 штатных `.efx` из `assets0–3.pk3`, по одному разу. Основной вывод и очередность работ описаны в [разборе](rend2-stock-effects-review.md).

- **Сток** перечисляет группы в исходном EFX. `forcefeedback` здесь означает группу из файла.
- **Улучшения сейчас** описывают содержимое последнего PK3 для этого пути в модели, где локальный пакет дыма добавлен в порядке имён. Указаны новые световые и объёмные группы и сохранённые исходные `Light`. Для изменённых файлов приведён победивший PK3.
- **Где встречается** показывает число размещений `fx_runner` в штатных BSP, до двух карт с наибольшим числом размещений, совпадения строк в исходниках SP/MP и до двух родительских EFX. Пустая отметка означает отсутствие этих статических признаков.

| Семейство | Файлов | Размещений в стоковых BSP | EFX с изменённым содержимым в модели с новым дымом |
| --- | ---: | ---: | ---: |
| [Выстрелы, снаряды и трассеры](#01) | 79 | 5 | 27 |
| [Попадания, рикошеты, искры и декали](#02) | 61 | 57 | 13 |
| [Взрывы, подрывы и ударные кольца](#03) | 37 | 104 | 28 |
| [Пламя, огнемёты и горячий выхлоп](#04) | 13 | 614 | 12 |
| [Дым, пар, газ и пыль в воздухе](#05) | 32 | 183 | 10 |
| [Вода, влага, водопады, кислота и лава](#06) | 17 | 82 | 0 |
| [Разрушение, осколки и контакт с грунтом](#07) | 31 | 21 | 1 |
| [Световые мечи](#08) | 8 | 0 | 0 |
| [Сила, щиты и электрические разряды](#09) | 34 | 65 | 8 |
| [Транспорт, турбины и постановочные лучи](#10) | 45 | 14 | 2 |
| [Респавн, телеграфы опасности и экранные сигналы](#11) | 19 | 39 | 0 |

<a id="01"></a>

## 01. Выстрелы, снаряды и трассеры

| EFX под `effects/` | Сток | Улучшения сейчас | Где встречается | Что ещё улучшить |
| --- | --- | --- | --- | --- |
| `atst/alt_muzzleflash.efx` | camerashake, light, line, orientedparticle, particle, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `atst/main_muzzleflash.efx` | camerashake, light, line, particle, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `atst/shot.efx` | line ×2, particle | light · `GGDynamicWeapons.pk3` | SP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `atst/shot_red.efx` | line ×2 | light · `GGDynamicWeapons.pk3` | — | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `atst/side_alt_shot.efx` | light, particle ×4, tail ×2 | light | SP | **Тяжёлый снаряд.** Сохранить силуэт снаряда. Вывести выхлоп и подвижную ленту в отдельные слои. |
| `atst/side_main_shot.efx` | cylinder, line ×2, particle | filllight · `zzzz_rend2_authored_fx.pk3` | SP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `blaster/altmuzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `blaster/muzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | light, haze · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `blaster/npcshot.efx` | line ×2 | filllight · `zzzz_rend2_authored_fx.pk3` | SP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `blaster/shot.efx` | line ×2, particle | light · `GGDynamicWeapons.pk3` | SP/MP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `bowcaster/altmuzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `bowcaster/muzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | light | MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `bowcaster/shot.efx` | cylinder, line ×2, particle | light · `GGDynamicWeapons.pk3` | SP/MP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `bryar/altmuzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `bryar/crackleshot.efx` | line, particle | — | SP/MP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `bryar/muzzle_flash.efx` | camerashake, light, line, particle, sound | light, haze · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `bryar/npcshot.efx` | line ×2 | light · `GGDynamicWeapons.pk3` | SP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `bryar/shot.efx` | line ×2, particle | light · `GGDynamicWeapons.pk3` | SP/MP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `concussion/alt_miss.efx` | line, orientedparticle ×2, particle, sound, tail | — | SP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `concussion/alt_ring.efx` | orientedparticle, particle ×2 | — | SP/MP | **Конец луча.** Согласовать толщину конца луча и кольца с кодовым лучом. Привязать к точке трассировки. |
| `concussion/altmuzzle_flash.efx` | light, line, orientedparticle, particle, sound | light | SP/MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `concussion/muzzle_flash.efx` | light, line, orientedparticle, particle, sound | light | MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `concussion/shot.efx` | line ×2, particle | light · `GGDynamicWeapons.pk3` | SP/MP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `demp2/altmuzzle_flash.efx` | camerashake, forcefeedback, light, particle, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `demp2/muzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | light · `GGDynamicWeapons.pk3` | MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `demp2/projectile.efx` | particle ×2 | light · `GGDynamicWeapons.pk3` | SP/MP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `disruptor/alt_miss.efx` | cylinder ×2, decal, orientedparticle, particle ×2, sound | — | SP/MP | **Конец луча.** Согласовать толщину конца луча и кольца с кодовым лучом. Привязать к точке трассировки. |
| `disruptor/altmuzzle_flash.efx` | camerashake, forcefeedback, light, line, particle ×3, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `disruptor/line_cap.efx` | particle ×2 | — | SP | **Конец луча.** Согласовать толщину конца луча и кольца с кодовым лучом. Привязать к точке трассировки. |
| `disruptor/muzzle_flash.efx` | camerashake, forcefeedback, light, line, particle ×3, sound | light | MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `disruptor/projectile.efx` | particle ×2 | — | MP | **Конец луча.** Согласовать толщину конца луча и кольца с кодовым лучом. Привязать к точке трассировки. |
| `disruptor/rings.efx` | cylinder | — | MP | **Конец луча.** Согласовать толщину конца луча и кольца с кодовым лучом. Привязать к точке трассировки. |
| `emplaced/muzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | light | MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `emplaced/shot.efx` | line ×2, particle | light · `GGDynamicWeapons.pk3` | SP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `emplaced/shotnpc.efx` | line ×2, particle | light · `GGDynamicWeapons.pk3` | SP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `env/hevil_bolt.efx` | line, particle | — | 1: t3_hevil | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `env/ion_cannon.efx` | camerashake, light, line, particle, sound, tail | light | 1: mp/siege_hoth · SP | **Тяжёлый снаряд.** Сохранить силуэт снаряда. Вывести выхлоп и подвижную ленту в отдельные слои. |
| `env/tasbolt.efx` | line ×2, particle ×2 | — | 1: taspir1 | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `env/tasbolt1.efx` | line ×2, particle ×2 | — | 1: taspir1 | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `eweb/muzzle_flash.efx` | camerashake, light, line, particle, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `eweb/shot.efx` | line ×2, particle | light · `GGDynamicWeapons.pk3` | SP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `eweb/shotnpc.efx` | line ×2, particle | light · `GGDynamicWeapons.pk3` | SP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `flechette/alt_shot.efx` | particle ×2 | light · `GGDynamicWeapons.pk3` | SP/MP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `flechette/altmuzzle_flash.efx` | camerashake, forcefeedback, light, line, particle ×2, sound, tail | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `flechette/muzzle_flash.efx` | camerashake, forcefeedback, light, line, particle ×2, sound, tail | light | MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `flechette/shot.efx` | particle | light · `GGDynamicWeapons.pk3` | SP/MP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `noghri_stick/muzzle_flash.efx` | camerashake, light, line, particle, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `noghri_stick/shot.efx` | line ×2, particle | light · `GGDynamicWeapons.pk3` | SP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `repeater/alt_projectile.efx` | particle ×3 | light · `GGDynamicWeapons.pk3` | SP/MP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `repeater/altmuzzle_flash.efx` | camerashake, forcefeedback, light, particle ×4, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `repeater/muzzle_flash.efx` | camerashake, forcefeedback, light, line, particle, sound | light, haze · `zzzz_rend2_authored_fx.pk3` | MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `repeater/projectile.efx` | particle ×3 | light · `GGDynamicWeapons.pk3` | SP/MP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `rocket/altmuzzle_flash.efx` | camerashake, forcefeedback, light, line, orientedparticle, particle, sound | light | MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `rocket/muzzle_flash.efx` | camerashake, forcefeedback, light, line, orientedparticle, particle, sound | light, haze · `zzzz_rend2_authored_fx.pk3` | MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `rocket/muzzle_flash2.efx` | camerashake, forcefeedback, light, line, particle ×6, sound, tail ×4 | light | MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `rocket/shot.efx` | particle ×3, tail ×2 | — | SP/MP | **Ракетный выхлоп.** Отделить горячий шлейф у сопла от холодных клубов дыма по траектории. |
| `ships/conc_muzzleflash.efx` | camerashake, light, line, particle, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `ships/imp_blastermuzzleflash.efx` | light, line, particle, sound | light | SP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `ships/imp_blastershot.efx` | line ×2, particle | — | SP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `ships/imp_torpmuzzleflash.efx` | camerashake, light, line, particle, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `ships/imp_torpshot.efx` | particle ×2, tail | — | — | **Тяжёлый снаряд.** Сохранить силуэт снаряда. Вывести выхлоп и подвижную ленту в отдельные слои. |
| `ships/mine.efx` | particle ×2 | — | — | **Тяжёлый снаряд.** Сохранить силуэт снаряда. Вывести выхлоп и подвижную ленту в отдельные слои. |
| `ships/mine_launch.efx` | light, particle, sound | light | — | **Тяжёлый снаряд.** Сохранить силуэт снаряда. Вывести выхлоп и подвижную ленту в отдельные слои. |
| `ships/reb_blastermuzzleflash.efx` | light, line, particle, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `ships/reb_blastershot.efx` | line ×2, particle | — | — | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `ships/reb_torpmuzzleflash.efx` | camerashake, light, line, particle, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `ships/reb_torpshot.efx` | particle ×2, tail | — | — | **Тяжёлый снаряд.** Сохранить силуэт снаряда. Вывести выхлоп и подвижную ленту в отдельные слои. |
| `ships/swoop_blastermuzzleflash.efx` | camerashake, light, line, particle, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `ships/swoop_blastershot.efx` | line ×2, particle | — | — | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `ships/tiebomber_bomb_falling.efx` | particle ×2 | — | SP | **Тяжёлый снаряд.** Сохранить силуэт снаряда. Вывести выхлоп и подвижную ленту в отдельные слои. |
| `ships/wedge_bomb.efx` | particle | — | 1: t2_wedge | **Тяжёлый снаряд.** Сохранить силуэт снаряда. Вывести выхлоп и подвижную ленту в отдельные слои. |
| `turret/hoth_muzzle_flash.efx` | camerashake, light, line, particle, sound | light | MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `turret/hoth_shot.efx` | line ×2, particle | filllight · `zzzz_rend2_authored_fx.pk3` | MP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `turret/muzzle_flash.efx` | forcefeedback, light, line, particle, sound | light | SP/MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `turret/shot.efx` | line ×2 | filllight · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `turret/turb_muzzle_flash.efx` | camerashake, light, line, particle, sound | light | SP/MP | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `turret/turb_shot.efx` | line ×2, particle | filllight · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |
| `tusken/muzzle_flash.efx` | camerashake, light, line, particle ×4, sound | light | — | **Вспышка.** Настроить длительность и яркость ядра у дула. Короткое марево только у достаточно крупного выстрела. |
| `tusken/shot.efx` | line ×2, particle | — | SP | **Энергоболт.** Собрать выразительные ядро и короткий хвост. Сохранить цвет оружия и положение головки. |

<a id="02"></a>

## 02. Попадания, рикошеты, искры и декали

| EFX под `effects/` | Сток | Улучшения сейчас | Где встречается | Что ещё улучшить |
| --- | --- | --- | --- | --- |
| `atst/droid_impact.efx` | particle ×2 | — | SP | **Металлический контакт.** Направить узкий веер искр по нормали, сохранить попадание по дроиду и оставить декаль у поверхности. |
| `atst/flesh_impact.efx` | particle ×3 | — | SP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `atst/side_main_impact.efx` | camerashake, decal, light, particle ×3, sound | light | SP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `atst/wall_impact.efx` | decal, fxrunner, line, particle, sound, tail | light · `GGDynamicWeapons.pk3` | SP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `blaster/deflect.efx` | forcefeedback, fxrunner, line, particle, sound, tail | — | SP/MP | **Рикошет.** Подчинить искры и короткий хвост направлению отражения. Отделить их от эффекта прямого попадания. |
| `blaster/droid_impact.efx` | particle ×2 | — | SP/MP | **Металлический контакт.** Направить узкий веер искр по нормали, сохранить попадание по дроиду и оставить декаль у поверхности. |
| `blaster/flesh_impact.efx` | particle ×2 | — | SP/MP · доч. `sparks/blood_sparks` | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `blaster/sparks.efx` | fxrunner, line, tail | — | доч. `blaster/wall_impact`, `bryar/wall_impact` | **Искры.** Согласовать живые искры, короткую ленту и затухание. У связанных эффектов сохранить различия по звуку. |
| `blaster/wall_impact.efx` | decal, fxrunner, sound | light · `GGDynamicWeapons.pk3` | SP/MP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `bowcaster/bounce.efx` | orientedparticle | — | — | **Рикошет.** Подчинить искры и короткий хвост направлению отражения. Отделить их от эффекта прямого попадания. |
| `bowcaster/bounce_wall.efx` | decal, orientedparticle | — | SP | **Рикошет.** Подчинить искры и короткий хвост направлению отражения. Отделить их от эффекта прямого попадания. |
| `bowcaster/deflect.efx` | forcefeedback, fxrunner, particle, sound, tail | — | SP/MP | **Рикошет.** Подчинить искры и короткий хвост направлению отражения. Отделить их от эффекта прямого попадания. |
| `bryar/droid_impact.efx` | particle ×2 | — | MP | **Металлический контакт.** Направить узкий веер искр по нормали, сохранить попадание по дроиду и оставить декаль у поверхности. |
| `bryar/flesh_impact.efx` | particle ×2 | — | SP/MP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `bryar/wall_impact.efx` | decal, fxrunner, sound | light · `GGDynamicWeapons.pk3` | SP/MP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `bryar/wall_impact2.efx` | decal, line, orientedparticle, particle ×2, sound, tail | light · `GGDynamicWeapons.pk3` | SP/MP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `bryar/wall_impact3.efx` | decal, line, orientedparticle, particle ×2, sound, tail | light · `GGDynamicWeapons.pk3` | SP/MP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `concussion/alt_hit.efx` | line, orientedparticle ×2, particle, sound, tail | — | SP/MP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `demp2/flesh_impact.efx` | particle ×2, sound | — | SP/MP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `demp2/wall_impact.efx` | decal, orientedparticle ×3, particle, sound | light · `GGDynamicWeapons.pk3` | SP/MP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `disruptor/alt_hit.efx` | cylinder ×2 | — | SP/MP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `disruptor/flesh_impact.efx` | particle ×3, sound | — | SP/MP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `disruptor/wall_impact.efx` | cylinder, decal, orientedparticle ×2, particle, sound | — | SP/MP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `emplaced/wall_impact.efx` | decal, fxrunner, line, particle, sound, tail | light · `GGDynamicWeapons.pk3` | SP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `eweb/flesh_impact.efx` | fxrunner, line, particle, sound, tail | — | SP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `eweb/wall_impact.efx` | decal, fxrunner, line, particle, sound, tail | light · `GGDynamicWeapons.pk3` | SP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `flechette/flesh_impact.efx` | decal, fxrunner, line, sound | — | SP/MP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `flechette/ricochet.efx` | decal, forcefeedback, sound | — | SP | **Рикошет.** Подчинить искры и короткий хвост направлению отражения. Отделить их от эффекта прямого попадания. |
| `flechette/wall_impact.efx` | decal, particle ×2, sound | gpusparks · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `melee/kick_impact.efx` | particle ×4, sound | — | SP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `melee/kick_impact_silent.efx` | particle ×4 | — | SP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `melee/punch_impact.efx` | particle, sound | — | SP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `misc/glass_impact.efx` | particle, sound | — | SP | **Стекло.** Согласовать короткий контакт и блеск осколков со штатным разрушением стекла. |
| `mp/test_sparks.efx` | particle ×2, tail | — | MP | **Тестовый путь.** Сначала подтвердить использование в игре. Подходит для диагностических сцен. |
| `mp/test_wall_impact.efx` | decal, fxrunner, sound | — | MP · доч. `mp/test_sparks` | **Тестовый путь.** Сначала подтвердить использование в игре. Подходит для диагностических сцен. |
| `noghri_stick/flesh_impact.efx` | particle ×3, sound | light · `GGDynamicWeapons.pk3` | SP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `repeater/flesh_impact.efx` | orientedparticle ×3, sound | — | SP/MP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `repeater/wall_impact.efx` | decal, orientedparticle ×3, sound | light, gpusparks · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `ships/conc_impact.efx` | camerashake, decal, flash ×2, light, particle ×3, sound | light | — | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `ships/imp_blasterimpact.efx` | camerashake, decal, orientedparticle ×4, particle ×2, sound | — | — | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `ships/mine_impact.efx` | camerashake, decal, flash ×2, light, particle ×3, sound | light | — | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `ships/proton_impact.efx` | camerashake, cylinder ×3, decal, light, orientedparticle, particle ×2, sound | light | — | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `ships/reb_blasterimpact.efx` | decal, line, orientedparticle, particle ×3, sound, tail | — | — | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `ships/scrape_sparks.efx` | particle ×3, sound, tail | — | — | **Искры.** Согласовать живые искры, короткую ленту и затухание. У связанных эффектов сохранить различия по звуку. |
| `ships/swoop_blasterhit.efx` | decal, fxrunner, sound | — | — | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `sparks/blood_sparks.efx` | fxrunner | — | — | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `sparks/blood_sparks2.efx` | particle ×4 | — | SP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `sparks/bluesparks.efx` | particle ×2, tail | — | 15: vjun2 | **Искры.** Согласовать живые искры, короткую ленту и затухание. У связанных эффектов сохранить различия по звуку. |
| `sparks/bluesparks_w_sound.efx` | particle ×2, sound, tail | — | 11: t3_byss, vjun2 | **Искры.** Согласовать живые искры, короткую ленту и затухание. У связанных эффектов сохранить различия по звуку. |
| `sparks/spark.efx` | line, particle, sound, tail | gpusparks · `zzzz_rend2_authored_fx.pk3` | 18: t1_rail, t2_wedge · SP/MP | **Искры.** Согласовать живые искры, короткую ленту и затухание. У связанных эффектов сохранить различия по звуку. |
| `sparks/spark_exp_nosnd.efx` | line, particle, tail ×2 | — | SP/MP | **Искры.** Согласовать живые искры, короткую ленту и затухание. У связанных эффектов сохранить различия по звуку. |
| `sparks/spark_explosion.efx` | fxrunner, line, particle, sound, tail | — | MP | **Дочерний дым.** Проверить две отсутствующие ссылки на дым. После сверки подставить отдельный слой пыли или дыма и сохранить искры. Ссылки `black_smoke`, `smoke`. |
| `sparks/spark_light.efx` | camerashake, light, line, particle, sound, tail | light | 3: vjun1, vjun3 | **Искры.** Согласовать живые искры, короткую ленту и затухание. У связанных эффектов сохранить различия по звуку. |
| `sparks/spark_nosnd.efx` | line, particle, tail | gpusparks · `zzzz_rend2_authored_fx.pk3` | 10: t1_danger, t2_rogue · SP/MP | **Искры.** Согласовать живые искры, короткую ленту и затухание. У связанных эффектов сохранить различия по звуку. |
| `stunbaton/flesh_impact.efx` | camerashake, forcefeedback, particle ×3, sound | — | SP/MP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `turret/flesh_impact.efx` | particle ×2 | — | SP | **Попадание по персонажу.** Сохранить различие органики, брони и дроида. Локализовать короткий контакт в точке попадания. |
| `turret/hoth_impact.efx` | line, particle ×3, sound, tail | — | MP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `turret/turb_impact.efx` | camerashake, orientedparticle ×3, sound | — | SP/MP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `turret/wall_impact.efx` | decal, line, particle ×2, sound, tail | — | SP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `tusken/hit.efx` | particle ×2, sound | — | SP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |
| `tusken/hitwall.efx` | decal, fxrunner, sound | — | SP | **Удар о поверхность.** Разделить металл, камень и стекло по материалу. Синхронизировать искры, пыль и след. |

<a id="03"></a>

## 03. Взрывы, подрывы и ударные кольца

| EFX под `effects/` | Сток | Улучшения сейчас | Где встречается | Что ещё улучшить |
| --- | --- | --- | --- | --- |
| `atst/side_alt_explosion.efx` | camerashake, decal, flash ×2, light, particle ×4, sound | light, shockwave, gpuembers · `zzzz_rend2_authored_fx.pk3` | SP | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `bowcaster/explosion.efx` | camerashake, decal, orientedparticle ×3, sound | light · `GGDynamicWeapons.pk3` | SP/MP | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `concussion/explosion.efx` | camerashake, flash, orientedparticle, particle ×5, sound, tail | light, shockwave · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `demp2/altdetonate.efx` | decal, electricity ×4, flash | — · `GGDynamicWeapons.pk3` | SP/MP | **EMP.** Сохранить контур разряда и границу воздействия. Проверить краткий отклик на ближайшей технике. |
| `detpack/explosion.efx` | camerashake, decal, light, particle ×3, sound, tail | light, shockwave, gpuembers · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `emplaced/explode.efx` | camerashake, emitter, light, particle ×4, sound | light, haze, gpuembers · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `env/ion_cannon_explosion.efx` | camerashake, decal, light, particle ×4, sound ×2 | light, shockwave, gpuembers · `zzzz_rend2_authored_fx.pk3` | SP | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `env/med_explode.efx` | particle ×4 | light, gpuembers · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `env/med_explode2.efx` | particle ×5, sound | light, gpuembers · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `env/small_explode.efx` | particle ×4 | light, gpusparks · `zzzz_rend2_authored_fx.pk3` | SP/MP · доч. `env/huge_lightning` | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `explosions/droidexplosion1.efx` | camerashake, light, particle ×5, sound, tail ×2 | light, haze, gpuembers · `zzzz_rend2_authored_fx.pk3` | 6: t1_fatal · SP/MP | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `explosions/explosion1.efx` | camerashake, light, particle ×4 | light, shockwave, gpuembers · `zzzz_rend2_authored_fx.pk3` | 19: vjun2, kor2 | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `explosions/explosion1_console.efx` | camerashake, light, particle ×4, sound | light, haze, gpuembers · `zzzz_rend2_authored_fx.pk3` | — | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `explosions/explosion2.efx` | camerashake, light, particle ×4, sound | light, shockwave, gpuembers · `zzzz_rend2_authored_fx.pk3` | 3: mp/siege_desert | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `explosions/fighter_explosion2.efx` | decal, emitter, particle ×7, sound, tail ×2 | light, gpuembers · `zzzz_rend2_authored_fx.pk3` | 4: t1_fatal · SP | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `explosions/hugeexplosion1.efx` | decal, particle ×6, sound, tail ×2 | light, shockwave, gpuembers · `zzzz_rend2_authored_fx.pk3` | 46: t3_bounty, t1_rail | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `explosions/hugeexplosion3.efx` | camerashake, emitter, light, particle ×6, sound, tail ×2 | light, shockwave, gpuembers · `zzzz_rend2_authored_fx.pk3` | 1: t3_bounty | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `explosions/probeexplosion1.efx` | camerashake, emitter, light, particle ×6, sound, tail ×2 | light, haze, gpuembers · `zzzz_rend2_authored_fx.pk3` | 2: t1_fatal · SP/MP | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `explosions/wedge_explosion1.efx` | camerashake, cylinder ×2, emitter, light, particle ×7, sound, tail | light | 7: t2_wedge | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `flechette/alt_blow.efx` | camerashake, decal, light, particle ×4, sound, tail | light, shockwave, gpuembers · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `repeater/concussion.efx` | camerashake, cylinder ×3, decal, light, orientedparticle, particle ×2, sound | light, shockwave · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `rocket/explosion.efx` | camerashake, decal, flash ×2, light, particle ×3, sound | light, shockwave, gpuembers, объём, атлас, вихри · `zzzzz_rend2_stock_smoke.pk3` | SP/MP | **Остаточный дым.** Дым уже обновлён. Следующая задача — форма огненного фронта и переход от вспышки к дыму. |
| `ships/dest_destroyed.efx` | camerashake, cylinder ×2, emitter, light, particle ×7, sound, tail | light | SP/MP | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `ships/ls_explosion.efx` | camerashake, emitter ×3, light, orientedparticle, particle ×7, sound, tail | light | — | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `ships/sd_explosion.efx` | camerashake, light, particle ×4, sound ×4 | light | — | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `ships/ship_explosion2.efx` | camerashake, cylinder ×2, emitter, light, particle ×7, sound, tail | light, shockwave, gpuembers · `zzzz_rend2_authored_fx.pk3` | 12: t3_stamp, t1_rail | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `ships/ship_explosion_mark.efx` | decal, particle ×2 | — | SP/MP | **След взрыва.** Проверить читаемость и затухание проекции на материале. Синхронизировать со взрывом-источником. |
| `ships/swoop_explosion.efx` | camerashake, cylinder, light, particle ×6, sound, tail | light, shockwave, gpuembers · `zzzz_rend2_authored_fx.pk3` | — | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `ships/tb_explosion.efx` | camerashake, emitter ×3, light, orientedparticle, particle ×7, sound, tail | light | — | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `ships/tf_explosion.efx` | camerashake, emitter ×3, light, orientedparticle, particle ×7, sound, tail | light | — | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `ships/tiebomber_explosion2.efx` | camerashake, orientedparticle, particle ×4, sound | filllight · `zzzz_rend2_authored_fx.pk3` | 4: vjun1 · SP | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `ships/xw_explosion.efx` | camerashake, emitter ×3, light, orientedparticle, particle ×7, sound, tail | light | — | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `ships/z95_explosion.efx` | camerashake, emitter ×3, light, orientedparticle, particle ×7, sound, tail | light | — | **Взрыв.** Развести вспышку, огненный фронт и поздний слой. Подбирать плотность дыма по масштабу сцены. |
| `thermal/explosion.efx` | camerashake, decal, light, particle ×3, sound | light, gpuembers, объём, атлас, вихри · `zzzzz_rend2_stock_smoke.pk3` | SP/MP | **Остаточный дым.** Дым уже обновлён. Следующая задача — форма огненного фронта и переход от вспышки к дыму. |
| `thermal/shockwave.efx` | cylinder ×2 | shockwave · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Ударное кольцо.** Сохранить скорость и радиус сигнала. Подстроить затухание и силу искажения под вспышку. |
| `tripmine/explosion.efx` | camerashake, decal, light, particle ×4, sound, tail | light, shockwave, gpuembers · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |
| `turret/explode.efx` | camerashake, decal, light, particle ×4, sound, tail | light, haze, gpuembers · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Поздний дым.** Перенести проверенный дымовой материал на LingeringSmoke, настроив размер, цвет и плотность под этот взрыв. |

<a id="04"></a>

## 04. Пламя, огнемёты и горячий выхлоп

| EFX под `effects/` | Сток | Улучшения сейчас | Где встречается | Что ещё улучшить |
| --- | --- | --- | --- | --- |
| `bespin/flamejet.efx` | particle | filllight, haze · `zzzz_rend2_authored_fx.pk3` | 4: t1_surprise | **Огненная струя.** Отделить струю, следующую за соплом, от отпущенных дымовых частиц. Согласовать дальность марева. |
| `boba/fthrw.efx` | particle | filllight, haze · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Огненная струя.** Отделить струю, следующую за соплом, от отпущенных дымовых частиц. Согласовать дальность марева. |
| `env/fire.efx` | particle ×3 | filllight, haze, gpuembers · `zzzz_rend2_authored_fx.pk3` | 1: t1_fatal | **Открытое пламя.** Сделать анимированные горячее ядро и края, затем согласовать дым и мерцание с уже имеющейся подсветкой. |
| `env/fire_wall.efx` | particle ×2 | filllight, haze · `zzzz_rend2_authored_fx.pk3` | 26: t3_bounty, t1_fatal | **Открытое пламя.** Сделать анимированные горячее ядро и края, затем согласовать дым и мерцание с уже имеющейся подсветкой. |
| `env/flame_jet.efx` | particle ×3, sound | filllight, haze · `zzzz_rend2_authored_fx.pk3` | 3: t1_fatal | **Огненная струя.** Отделить струю, следующую за соплом, от отпущенных дымовых частиц. Согласовать дальность марева. |
| `env/mini_flamejet.efx` | particle | filllight, haze · `zzzz_rend2_authored_fx.pk3` | SP | **Огненная струя.** Отделить струю, следующую за соплом, от отпущенных дымовых частиц. Согласовать дальность марева. |
| `env/small_fire.efx` | particle ×4 | filllight, haze · `zzzz_rend2_authored_fx.pk3` | 405: kor1, kor2 · MP | **Открытое пламя.** Сделать анимированные горячее ядро и края, затем согласовать дым и мерцание с уже имеющейся подсветкой. |
| `env/small_fire_blue.efx` | particle ×3 | filllight, haze · `zzzz_rend2_authored_fx.pk3` | 2: mp/siege_korriban | **Открытое пламя.** Сделать анимированные горячее ядро и края, затем согласовать дым и мерцание с уже имеющейся подсветкой. |
| `env/small_fire_green.efx` | particle ×4 | filllight, haze · `zzzz_rend2_authored_fx.pk3` | 2: mp/siege_korriban | **Открытое пламя.** Сделать анимированные горячее ядро и края, затем согласовать дым и мерцание с уже имеющейся подсветкой. |
| `env/small_fire_lod.efx` | particle ×4 | filllight, haze · `zzzz_rend2_authored_fx.pk3` | 169: mp/siege_korriban | **Дальний огонь.** Сохранить силуэт огня и общий ритм, проверяя повторяемость и заполнение в плотной группе. |
| `env/small_fire_red.efx` | particle ×4 | filllight, haze · `zzzz_rend2_authored_fx.pk3` | 2: mp/siege_korriban | **Открытое пламя.** Сделать анимированные горячее ядро и края, затем согласовать дым и мерцание с уже имеющейся подсветкой. |
| `ships/dest_burning.efx` | particle ×3 | — | SP/MP | **Открытое пламя.** Сделать анимированные горячее ядро и края, затем согласовать дым и мерцание с уже имеющейся подсветкой. |
| `ships/fire.efx` | particle ×3 | filllight, haze · `zzzz_rend2_authored_fx.pk3` | SP/MP | **Открытое пламя.** Сделать анимированные горячее ядро и края, затем согласовать дым и мерцание с уже имеющейся подсветкой. |

<a id="05"></a>

## 05. Дым, пар, газ и пыль в воздухе

| EFX под `effects/` | Сток | Улучшения сейчас | Где встречается | Что ещё улучшить |
| --- | --- | --- | --- | --- |
| `bespin/dust.efx` | particle | — | 3: t3_hevil, vjun2 | **Мелкая пыль.** Разделить близкую взвесь и дальний фон, настроить контакт и плотность по поверхности и масштабу. |
| `blaster/smoke_bolton.efx` | particle | — | SP/MP | **Короткий дым.** Добавить плавный выход из дула и короткий след, контролируя пересечение с оружием от первого лица. |
| `chunks/dustfall.efx` | particle ×2, sound | — | 74: mp/duel6 · SP | **Мелкая пыль.** Разделить близкую взвесь и дальний фон, настроить контакт и плотность по поверхности и масштабу. |
| `disruptor/death_smoke.efx` | particle ×2 | — | SP/MP | **Дым техники.** Добавить разные фазы завихрений и медленное рассеивание. Проверить уже имеющийся объёмный слой. |
| `emitter/small_smoke_trail.efx` | particle ×2 | — | доч. `chunks/r5d2head_veh`, `chunks/r5headsmall_chunks` | **Дым техники.** Добавить разные фазы завихрений и медленное рассеивание. Проверить уже имеющийся объёмный слой. |
| `emitter/smoke_trail.efx` | particle | — | доч. `chunks/probehead` | **Дым техники.** Добавить разные фазы завихрений и медленное рассеивание. Проверить уже имеющийся объёмный слой. |
| `emitter/smoke_trail_fire.efx` | particle ×2 | — | доч. `ships/ls_explosion`, `ships/tb_explosion` | **Дым техники.** Добавить разные фазы завихрений и медленное рассеивание. Проверить уже имеющийся объёмный слой. |
| `emplaced/dead_smoke.efx` | particle | — | SP/MP | **Дым техники.** Добавить разные фазы завихрений и медленное рассеивание. Проверить уже имеющийся объёмный слой. |
| `env/impact_dust.efx` | particle ×4 | — | 8: t3_rift | **Мелкая пыль.** Разделить близкую взвесь и дальний фон, настроить контакт и плотность по поверхности и масштабу. |
| `env/impact_dustonly.efx` | particle ×3 | — | SP | **Мелкая пыль.** Разделить близкую взвесь и дальний фон, настроить контакт и плотность по поверхности и масштабу. |
| `env/mini_gasjet.efx` | tail ×2 | — | SP | **Газ.** Сохранить цвет и границу зоны. Сделать полупрозрачный край и лёгкие вихри вокруг плотного ядра. |
| `env/slide_dust.efx` | particle ×4 | — | SP | **Мелкая пыль.** Разделить близкую взвесь и дальний фон, настроить контакт и плотность по поверхности и масштабу. |
| `env/tgas_4emit.efx` | particle ×4 | — | 2: t2_wedge, taspir1 | **Газ.** Сохранить цвет и границу зоны. Сделать полупрозрачный край и лёгкие вихри вокруг плотного ядра. |
| `env/water_steam2.efx` | particle, tail | объём, атлас, вихри · `zzzzz_rend2_stock_smoke.pk3` | доч. `env/water_drops_steam` | **Обновлённый пар.** Уже есть анимация, плотность и свет. Дальше — проверка контактов, переходов и бюджета на реальных картах. |
| `env/water_steam3.efx` | particle, tail | объём, атлас, вихри · `zzzzz_rend2_stock_smoke.pk3` | доч. `env/waterspray` | **Обновлённый пар.** Уже есть анимация, плотность и свет. Дальше — проверка контактов, переходов и бюджета на реальных картах. |
| `misc/breath.efx` | particle | — | SP | **Дыхание.** Синхронизировать с позой головы, использовать короткую прозрачную анимацию и плавное исчезновение. |
| `mrancor/breath.efx` | particle ×4 | — | SP | **Дыхание.** Синхронизировать с позой головы, использовать короткую прозрачную анимацию и плавное исчезновение. |
| `noghri_stick/gas_cloud.efx` | particle ×2 | — | SP | **Газ.** Сохранить цвет и границу зоны. Сделать полупрозрачный край и лёгкие вихри вокруг плотного ядра. |
| `repeater/muzzle_smoke.efx` | particle ×2 | — | SP | **Короткий дым.** Добавить плавный выход из дула и короткий след, контролируя пересечение с оружием от первого лица. |
| `ships/swoop_dust.efx` | particle | — | SP/MP | **Мелкая пыль.** Разделить близкую взвесь и дальний фон, настроить контакт и плотность по поверхности и масштабу. |
| `volumetric/black_smoke.efx` | particle | объём · `zz_volumetric_media_test.pk3` | SP/MP · доч. `atst/wall_impact`, `blaster/deflect` | **Дым техники.** Добавить разные фазы завихрений и медленное рассеивание. Проверить уже имеющийся объёмный слой. |
| `volumetric/black_smoke2.efx` | particle | — | 1: t1_danger | **Дым техники.** Добавить разные фазы завихрений и медленное рассеивание. Проверить уже имеющийся объёмный слой. |
| `volumetric/byss_air.efx` | particle | — | 10: t3_byss | **Лёгкая взвесь.** Проверить плотность в контровом свете. Коротким маленьким клубам оставить лёгкое представление. |
| `volumetric/droid_smoke.efx` | particle | объём · `zz_volumetric_media_test.pk3` | 10: t1_fatal, t2_rogue · SP/MP | **Дым техники.** Добавить разные фазы завихрений и медленное рассеивание. Проверить уже имеющийся объёмный слой. |
| `volumetric/dust_cloud.efx` | particle | — | 1: kor2 | **Мелкая пыль.** Разделить близкую взвесь и дальний фон, настроить контакт и плотность по поверхности и масштабу. |
| `volumetric/large_fast_steam2.efx` | particle | объём, атлас, вихри · `zzzzz_rend2_stock_smoke.pk3` | 4: t2_dpred | **Обновлённый пар.** Уже есть анимация, плотность и свет. Дальше — проверка контактов, переходов и бюджета на реальных картах. |
| `volumetric/large_steam.efx` | particle | объём, атлас, вихри · `zzzzz_rend2_stock_smoke.pk3` | 20: t3_hevil, t1_danger | **Обновлённый пар.** Уже есть анимация, плотность и свет. Дальше — проверка контактов, переходов и бюджета на реальных картах. |
| `volumetric/pressurized_steam.efx` | particle | объём, атлас, вихри · `zzzzz_rend2_stock_smoke.pk3` | 16: hoth3, vjun2 | **Обновлённый пар.** Уже есть анимация, плотность и свет. Дальше — проверка контактов, переходов и бюджета на реальных картах. |
| `volumetric/smoke.efx` | particle | — | доч. `atst/wall_impact`, `blaster/deflect` | **Дым техники.** Добавить разные фазы завихрений и медленное рассеивание. Проверить уже имеющийся объёмный слой. |
| `volumetric/steam.efx` | particle ×2 | объём ×2, атлас ×2, вихри ×2 · `zzzzz_rend2_stock_smoke.pk3` | 5: t1_fatal | **Обновлённый пар.** Уже есть анимация, плотность и свет. Дальше — проверка контактов, переходов и бюджета на реальных картах. |
| `volumetric/steam_jet.efx` | particle, tail | объём, атлас, вихри · `zzzzz_rend2_stock_smoke.pk3` | 27: taspir2 | **Обновлённый пар.** Уже есть анимация, плотность и свет. Дальше — проверка контактов, переходов и бюджета на реальных картах. |
| `volumetric/t3_rift_steam1.efx` | camerashake, particle | объём, атлас, вихри · `zzzzz_rend2_stock_smoke.pk3` | 2: t3_rift | **Обновлённый пар.** Уже есть анимация, плотность и свет. Дальше — проверка контактов, переходов и бюджета на реальных картах. |

<a id="06"></a>

## 06. Вода, влага, водопады, кислота и лава

| EFX под `effects/` | Сток | Улучшения сейчас | Где встречается | Что ещё улучшить |
| --- | --- | --- | --- | --- |
| `env/acid_splash.efx` | particle, sound, tail ×2 | — | SP/MP | **Кислота.** Сохранить сигнальный цвет поверхности. Выделить пузырьки, контактные капли и небольшую взвесь. |
| `env/lava_flow2.efx` | particle ×3, sound | — | 5: taspir2 | **Горячая жидкость.** Раздельно настроить горячее ядро, остывающую кромку и короткое локальное марево. |
| `env/lava_splash.efx` | particle ×4, sound | — | SP/MP | **Горячая жидкость.** Раздельно настроить горячее ядро, остывающую кромку и короткое локальное марево. |
| `env/lava_splurt.efx` | particle ×4, sound | — | 1: t1_surprise | **Горячая жидкость.** Раздельно настроить горячее ядро, остывающую кромку и короткое локальное марево. |
| `env/lavacool.efx` | particle ×5 | — | 1: t1_surprise | **Горячая жидкость.** Раздельно настроить горячее ядро, остывающую кромку и короткое локальное марево. |
| `env/spout.efx` | particle | — | 16: t3_hevil | **Водяной контакт.** Привязать капли и кольцо к одной точке и уровню воды. Выбирать масштаб по скорости. |
| `env/water_drops.efx` | particle | — | 5: yavin2, vjun2 | **Капли и пузыри.** Согласовать капли, контактный всплеск и дочерний эффект. Сохранить разницу между воздухом и водой. |
| `env/water_drops_steam.efx` | tail ×2 | — | 1: t1_surprise | **Капли и пузыри.** Согласовать капли, контактный всплеск и дочерний эффект. Сохранить разницу между воздухом и водой. |
| `env/water_impact.efx` | particle, sound, tail ×2 | — | SP/MP | **Водяной контакт.** Привязать капли и кольцо к одной точке и уровню воды. Выбирать масштаб по скорости. |
| `env/water_mist.efx` | particle | — | 6: t2_rancor | **Водопадная взвесь.** Согласовать существующее облако с местом удара воды и боковыми брызгами. Проверить один источник плотности. |
| `env/water_splash.efx` | orientedparticle ×2, particle ×2 | — | доч. `env/water_drops` | **Водяной контакт.** Привязать капли и кольцо к одной точке и уровню воды. Выбирать масштаб по скорости. |
| `env/waterfall_mist.efx` | particle | — | 43: yavin1b, yavin1 · SP/MP | **Водопадная взвесь.** Согласовать существующее облако с местом удара воды и боковыми брызгами. Проверить один источник плотности. |
| `env/waterfall_splash.efx` | orientedparticle ×2 | — | 2: yavin1, yavin1b | **Водяной контакт.** Привязать капли и кольцо к одной точке и уровню воды. Выбирать масштаб по скорости. |
| `env/waterspray.efx` | particle ×3, tail ×3 | — | 1: t1_surprise | **Водяной контакт.** Привязать капли и кольцо к одной точке и уровню воды. Выбирать масштаб по скорости. |
| `misc/waterbreath.efx` | particle | — | SP | **Капли и пузыри.** Согласовать капли, контактный всплеск и дочерний эффект. Сохранить разницу между воздухом и водой. |
| `world/acid_fizz.efx` | particle, sound | — | SP/MP | **Кислота.** Сохранить сигнальный цвет поверхности. Выделить пузырьки, контактные капли и небольшую взвесь. |
| `world/waterfall3.efx` | tail | — | 1: yavin2 | **Лист воды.** Совместить движение поверхности с местом удара, пеной и отрывом капель от кромки. |

<a id="07"></a>

## 07. Разрушение, осколки и контакт с грунтом

| EFX под `effects/` | Сток | Улучшения сейчас | Где встречается | Что ещё улучшить |
| --- | --- | --- | --- | --- |
| `chunks/chain.efx` | particle ×4 | — | 2: kor1 | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `chunks/glassbreak.efx` | particle ×2 | — | SP/MP | **Стекло.** Согласовать короткий контакт и блеск осколков со штатным разрушением стекла. |
| `chunks/grateexplode.efx` | emitter, particle ×3 | — | SP/MP | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `chunks/metalexplode.efx` | particle ×2 | — | SP/MP | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `chunks/probehead.efx` | emitter, sound | — | SP/MP | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `chunks/r5d2head.efx` | emitter, sound | — | SP/MP | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `chunks/r5d2head_veh.efx` | emitter ×2, sound ×2 | — | MP | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `chunks/r5d2headland.efx` | sound | — | доч. `chunks/probehead` | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `chunks/r5headsmall_chunks.efx` | emitter, sound | — | доч. `chunks/probehead` | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `chunks/rock_falling.efx` | emitter | — | 1: t2_rancor | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `chunks/rockbreaklg.efx` | camerashake, particle ×2 | — | SP/MP | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `chunks/rockbreakmed.efx` | camerashake, particle ×2 | — | SP/MP | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `chunks/rockimpact.efx` | particle ×2, sound | — | доч. `chunks/rock_falling` | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `chunks/ropebreak.efx` | particle ×2 | — | SP/MP | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `chunks/sparkexplode.efx` | particle ×2, tail | — | SP/MP | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `env/rock_smash.efx` | particle ×2, sound | — | доч. `env/rockfall_noshake` | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `env/rockfall_noshake.efx` | emitter ×2, sound | — | 14: t3_rift | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `env/sand_dive.efx` | particle ×4, sound | — | 3: t3_bounty · SP | **След по грунту.** Выбирать форму, цвет и длину выброса по типу грунта и направлению движения. |
| `env/sand_move.efx` | orientedparticle ×2, particle | — | SP | **След по грунту.** Выбирать форму, цвет и длину выброса по типу грунта и направлению движения. |
| `env/sand_move_breach.efx` | orientedparticle, particle, sound, tail | — | SP | **След по грунту.** Выбирать форму, цвет и длину выброса по типу грунта и направлению движения. |
| `env/sand_spray.efx` | particle, sound, tail | — | SP | **След по грунту.** Выбирать форму, цвет и длину выброса по типу грунта и направлению движения. |
| `explosions/wall_break.efx` | particle ×4 | gpudust · `zzzz_rend2_authored_fx.pk3` | 1: kor2 | **Осколки.** Крупным осколкам придать вращение и контакт с миром. Мелким оставить бюджетный короткий слой. |
| `materials/dirt_large.efx` | particle ×4, sound | — | SP/MP | **След по грунту.** Выбирать форму, цвет и длину выброса по типу грунта и направлению движения. |
| `materials/gravel.efx` | particle ×3 | — | SP/MP | **След по грунту.** Выбирать форму, цвет и длину выброса по типу грунта и направлению движения. |
| `materials/gravel_large.efx` | particle ×5, sound | — | SP/MP | **След по грунту.** Выбирать форму, цвет и длину выброса по типу грунта и направлению движения. |
| `materials/mud.efx` | line ×2, particle ×2 | — | SP/MP | **След по грунту.** Выбирать форму, цвет и длину выброса по типу грунта и направлению движения. |
| `materials/mud_large.efx` | line ×2, particle ×2, sound | — | SP/MP | **След по грунту.** Выбирать форму, цвет и длину выброса по типу грунта и направлению движения. |
| `materials/sand.efx` | particle ×2 | — | SP/MP | **След по грунту.** Выбирать форму, цвет и длину выброса по типу грунта и направлению движения. |
| `materials/sand_large.efx` | particle ×4, sound | — | SP/MP | **След по грунту.** Выбирать форму, цвет и длину выброса по типу грунта и направлению движения. |
| `materials/snow.efx` | particle ×2 | — | SP/MP | **След по грунту.** Выбирать форму, цвет и длину выброса по типу грунта и направлению движения. |
| `materials/snow_large.efx` | particle ×3, sound | — | SP/MP | **След по грунту.** Выбирать форму, цвет и длину выброса по типу грунта и направлению движения. |

<a id="08"></a>

## 08. Световые мечи

| EFX под `effects/` | Сток | Улучшения сейчас | Где встречается | Что ещё улучшить |
| --- | --- | --- | --- | --- |
| `saber/blood_sparks_25_mp.efx` | particle ×2 | — | MP | **Контакт сабли.** Отдельно настроить веер искр и горячий след. Сохранить читаемое белое ядро клинка. |
| `saber/blood_sparks_50_mp.efx` | particle ×2 | — | MP | **Контакт сабли.** Отдельно настроить веер искр и горячий след. Сохранить читаемое белое ядро клинка. |
| `saber/blood_sparks_mp.efx` | particle ×2 | — | SP/MP | **Контакт сабли.** Отдельно настроить веер искр и горячий след. Сохранить читаемое белое ядро клинка. |
| `saber/boil.efx` | orientedparticle, particle ×4, sound | — | SP | **Сабля в воде.** Связать короткие пузыри или пар с точкой входа клинка в жидкость. |
| `saber/fizz.efx` | particle ×3, sound | — | SP | **Сабля в воде.** Связать короткие пузыри или пар с точкой входа клинка в жидкость. |
| `saber/saber_block.efx` | fxrunner, particle, tail ×2 | — | SP/MP | **Контакт сабли.** Отдельно настроить веер искр и горячий след. Сохранить читаемое белое ядро клинка. |
| `saber/saber_clash.efx` | fxrunner, particle, sound, tail ×2 | — | — | **Контакт сабли.** Отдельно настроить веер искр и горячий след. Сохранить читаемое белое ядро клинка. |
| `saber/saber_cut.efx` | fxrunner, line, particle, sound, tail | — | SP/MP | **Контакт сабли.** Отдельно настроить веер искр и горячий след. Сохранить читаемое белое ядро клинка. |

<a id="09"></a>

## 09. Сила, щиты и электрические разряды

| EFX под `effects/` | Сток | Улучшения сейчас | Где встречается | Что ещё улучшить |
| --- | --- | --- | --- | --- |
| `env/electricity.efx` | electricity, particle | filllight · `zzzz_rend2_authored_fx.pk3` | 1: t2_rancor | **Электрическая дуга.** Дать дуге меняющиеся ветви, читаемое ядро и устойчивые концы. Привязать свет к уже существующей фазе. |
| `env/huge_lightning.efx` | electricity | — | SP | **Электрическая дуга.** Дать дуге меняющиеся ветви, читаемое ядро и устойчивые концы. Привязать свет к уже существующей фазе. |
| `env/lbolt1.efx` | line ×2, particle ×3 | — | 2: t3_hevil | **Электрическая дуга.** Дать дуге меняющиеся ветви, читаемое ядро и устойчивые концы. Привязать свет к уже существующей фазе. |
| `env/powerbolt.efx` | line ×2, particle ×3 | filllight · `zzzz_rend2_authored_fx.pk3` | 46: t1_rail, t2_wedge | **Электрическая дуга.** Дать дуге меняющиеся ветви, читаемое ядро и устойчивые концы. Привязать свет к уже существующей фазе. |
| `env/powerbolt_long.efx` | line ×2, particle ×3 | filllight · `zzzz_rend2_authored_fx.pk3` | 2: t1_fatal, t3_hevil | **Электрическая дуга.** Дать дуге меняющиеся ветви, читаемое ядро и устойчивые концы. Привязать свет к уже существующей фазе. |
| `env/small_electricity.efx` | electricity ×2 | filllight · `zzzz_rend2_authored_fx.pk3` | 4: taspir2 | **Электрическая дуга.** Дать дуге меняющиеся ветви, читаемое ядро и устойчивые концы. Привязать свет к уже существующей фазе. |
| `env/small_electricity2.efx` | electricity ×2 | filllight · `zzzz_rend2_authored_fx.pk3` | 6: t1_rail | **Электрическая дуга.** Дать дуге меняющиеся ветви, читаемое ядро и устойчивые концы. Привязать свет к уже существующей фазе. |
| `env/vbolt.efx` | cylinder ×4, line ×2 | — | 1: vjun2 | **Электрическая дуга.** Дать дуге меняющиеся ветви, читаемое ядро и устойчивые концы. Привязать свет к уже существующей фазе. |
| `env/veryelectric.efx` | electricity, sound | filllight · `zzzz_rend2_authored_fx.pk3` | 1: vjun2 | **Электрическая дуга.** Дать дуге меняющиеся ветви, читаемое ядро и устойчивые концы. Привязать свет к уже существующей фазе. |
| `force/confusion.efx` | particle ×2 | — | SP/MP | **Состояние способности.** Сохранить различимость команды и статуса. Подстроить интенсивность, масштаб и длительность ореола. |
| `force/confusion_old.efx` | particle | — | MP | **Состояние способности.** Сохранить различимость команды и статуса. Подстроить интенсивность, масштаб и длительность ореола. |
| `force/drain_hand.efx` | particle ×3 | — | SP | **Луч способности.** Развести ядро, оболочку и всплеск в точке цели. Исключить дрейф концов относительно источника и цели. |
| `force/force_touch.efx` | particle, sound | — | SP/MP | **Состояние способности.** Сохранить различимость команды и статуса. Подстроить интенсивность, масштаб и длительность ореола. |
| `force/heal.efx` | particle ×7 | — | SP | **Состояние способности.** Сохранить различимость команды и статуса. Подстроить интенсивность, масштаб и длительность ореола. |
| `force/heal2.efx` | particle | — | SP | **Состояние способности.** Сохранить различимость команды и статуса. Подстроить интенсивность, масштаб и длительность ореола. |
| `force/kothos_beam.efx` | particle, tail | — | SP | **Луч способности.** Развести ядро, оболочку и всплеск в точке цели. Исключить дрейф концов относительно источника и цели. |
| `force/kothos_recharge.efx` | particle ×4 | — | SP | **Состояние способности.** Сохранить различимость команды и статуса. Подстроить интенсивность, масштаб и длительность ореола. |
| `force/lightning.efx` | electricity, particle | light · `GGDynamicWeapons.pk3` | 2: vjun3 · SP/MP | **Электрическая дуга.** Дать дуге меняющиеся ветви, читаемое ядро и устойчивые концы. Привязать свет к уже существующей фазе. |
| `force/lightningwide.efx` | electricity, particle | light · `GGDynamicWeapons.pk3` | SP/MP | **Электрическая дуга.** Дать дуге меняющиеся ветви, читаемое ядро и устойчивые концы. Привязать свет к уже существующей фазе. |
| `force/pushblur.efx` | particle | — | — | **Рефракция.** Согласовать импульс с моментом применения и корректно отсечь через непрозрачные стены. |
| `force/rage2.efx` | particle ×3 | — | SP | **Состояние способности.** Сохранить различимость команды и статуса. Подстроить интенсивность, масштаб и длительность ореола. |
| `howler/sonic.efx` | particle ×2 | — | SP | **Рефракция.** Согласовать импульс с моментом применения и корректно отсечь через непрозрачные стены. |
| `mp/drain.efx` | electricity, particle | — | SP/MP | **Луч способности.** Развести ядро, оболочку и всплеск в точке цели. Исключить дрейф концов относительно источника и цели. |
| `mp/drainhit.efx` | orientedparticle, particle ×2, sound | — | SP/MP | **Луч способности.** Развести ядро, оболочку и всплеск в точке цели. Исключить дрейф концов относительно источника и цели. |
| `mp/drainwide.efx` | electricity, particle | — | SP/MP | **Луч способности.** Развести ядро, оболочку и всплеск в точке цели. Исключить дрейф концов относительно источника и цели. |
| `mp/drainwide_new.efx` | electricity ×2, particle | — | — | **Луч способности.** Развести ядро, оболочку и всплеск в точке цели. Исключить дрейф концов относительно источника и цели. |
| `scepter/beam.efx` | line ×2, particle ×3 | — | SP/MP | **Луч способности.** Развести ядро, оболочку и всплеск в точке цели. Исключить дрейф концов относительно источника и цели. |
| `scepter/beam_warmup.efx` | light, line ×2, particle ×2 | light | SP | **Луч способности.** Развести ядро, оболочку и всплеск в точке цели. Исключить дрейф концов относительно источника и цели. |
| `scepter/impact.efx` | decal, orientedparticle, particle ×2, sound | — | SP | **Состояние способности.** Сохранить различимость команды и статуса. Подстроить интенсивность, масштаб и длительность ореола. |
| `scepter/invincibility.efx` | particle ×2 | — | SP | **Состояние способности.** Сохранить различимость команды и статуса. Подстроить интенсивность, масштаб и длительность ореола. |
| `scepter/recharge.efx` | electricity, particle | — | SP | **Состояние способности.** Сохранить различимость команды и статуса. Подстроить интенсивность, масштаб и длительность ореола. |
| `scepter/slam.efx` | camerashake, cylinder ×3, decal, light, orientedparticle, particle ×2, sound | light | SP | **Состояние способности.** Сохранить различимость команды и статуса. Подстроить интенсивность, масштаб и длительность ореола. |
| `scepter/slam_warmup.efx` | light, line ×2, particle ×2 | light | SP | **Состояние способности.** Сохранить различимость команды и статуса. Подстроить интенсивность, масштаб и длительность ореола. |
| `scepter/sword.efx` | electricity, particle | — | SP | **Состояние способности.** Сохранить различимость команды и статуса. Подстроить интенсивность, масштаб и длительность ореола. |

<a id="10"></a>

## 10. Транспорт, турбины и постановочные лучи

| EFX под `effects/` | Сток | Улучшения сейчас | Где встречается | Что ещё улучшить |
| --- | --- | --- | --- | --- |
| `boba/jet.efx` | particle ×3, tail ×2 | — | MP | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `boba/jetsp.efx` | particle ×3, tail ×2 | haze · `zzzz_rend2_authored_fx.pk3` | SP | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `cinematics/takeoff.efx` | orientedparticle ×9 | — | 3: taspir1 | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `cinematics/tiny_tractor_beam.efx` | cylinder | — | 3: t1_sour, t3_byss | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `env/beam.efx` | emitter, line ×2 | — | 1: vjun2 | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `env/beam_bolts.efx` | electricity ×2 | — | доч. `env/beam_lights` | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `env/beam_lights.efx` | fxrunner, light | light | доч. `env/beam`, `mp/jedispawn` | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `env/btend.efx` | orientedparticle | — | доч. `env/hevil_bolt`, `env/lbolt1` | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `env/dome.efx` | cylinder ×6 | — | 1: mp/siege_korriban | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `env/red_cyc.efx` | cylinder ×2, line ×8 | — | 1: mp/siege_korriban | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `env/red_shot_spray.efx` | tail | — | 4: t1_rail | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `env/targ_beam.efx` | line ×2, particle ×2 | — | SP | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `env/targ_beam_impact.efx` | orientedparticle, particle ×3, sound, tail | — | SP | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `env/thruster_spray.efx` | particle | — | доч. `ships/swoop_dust` | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `env/tractor_beam.efx` | line ×9 | — | 1: t3_byss | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `rockettrooper/flamenew.efx` | particle ×2, tail | haze · `zzzz_rend2_authored_fx.pk3` | SP | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `rockettrooper/light_cone.efx` | cylinder, orientedparticle, particle ×4 | — | SP | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `ships/burner.efx` | cylinder | — | — | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `ships/heavydmg.efx` | electricity, particle ×2 | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |
| `ships/hyperspace_stars.efx` | tail ×4 | — | SP/MP | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `ships/jet.efx` | particle ×4, tail ×2 | — | — | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `ships/lightdmg.efx` | electricity, line, particle, tail ×2 | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |
| `ships/sd_exhaust.efx` | particle | — | — | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `ships/shuttle_exhaust.efx` | particle ×2 | — | — | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `ships/swoop_turbo_start.efx` | particle ×3, sound | — | — | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `ships/tb_lwing.efx` | emitter | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |
| `ships/tb_nose.efx` | emitter | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |
| `ships/tb_rwing.efx` | emitter | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |
| `ships/tf_lwing.efx` | emitter | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |
| `ships/tf_nose.efx` | emitter | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |
| `ships/tf_rwing.efx` | emitter | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |
| `ships/tiebomber_exhaust.efx` | particle ×3 | — | — | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `ships/tiebomber_exhaust_turbo.efx` | particle ×3 | — | — | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `ships/tiefighter_exhaust.efx` | particle ×2 | — | — | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `ships/tiefighter_exhaust_turbo.efx` | particle ×3 | — | — | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `ships/tractor_beam.efx` | cylinder | — | — | **Постановочный луч.** Согласовать контур, видимый источник и конечную точку. Световой конус проверять вместе с дымкой карты. |
| `ships/vehicle_wake.efx` | particle, sound, tail ×2 | — | — | **Кильватерный след.** Развести след на водной поверхности и капли. Связать интенсивность со скоростью. |
| `ships/xw_lwing.efx` | emitter | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |
| `ships/xw_nose.efx` | emitter | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |
| `ships/xw_rwing.efx` | emitter | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |
| `ships/xwing_exhaust.efx` | particle ×2 | — | — | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `ships/xwing_exhaust_turbo.efx` | particle ×2 | — | — | **Транспортный выхлоп.** Тянуть ядро вдоль сопла, а дым отпускать в мир. Менять форму по состоянию тяги. |
| `ships/z95_lwing.efx` | emitter | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |
| `ships/z95_nose.efx` | emitter | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |
| `ships/z95_rwing.efx` | emitter | — | — | **Повреждённый узел.** Сохранить привязку к крылу или корпусу. Искры и дым разделить по длительности. |

<a id="11"></a>

## 11. Респавн, телеграфы опасности и экранные сигналы

| EFX под `effects/` | Сток | Улучшения сейчас | Где встречается | Что ещё улучшить |
| --- | --- | --- | --- | --- |
| `detpack/muzzle_flash.efx` | forcefeedback, sound | — | — | **Сигнал опасности.** Сохранить границу и время предупреждения, уменьшить ореол при засветке ядра. |
| `env/quake_small.efx` | camerashake | — | 12: t3_rift | **Камера и экран.** Настроить спад и совместное накопление вспышек или тряски с сохранением исходных событий. |
| `env/quake_smaller.efx` | camerashake | — | — | **Камера и экран.** Настроить спад и совместное накопление вспышек или тряски с сохранением исходных событий. |
| `misc/genrings.efx` | cylinder ×2 | — | 22: taspir2, t1_rail | **Камера и экран.** Настроить спад и совместное накопление вспышек или тряски с сохранением исходных событий. |
| `misc/possession.efx` | particle ×3 | — | 1: kor2 | **Камера и экран.** Настроить спад и совместное накопление вспышек или тряски с сохранением исходных событий. |
| `mp/bluecrystalrespawn.efx` | electricity, particle | — | — | **Респавн и предметы.** Сохранить цвет, длительность и различимость в MP. Лишние световые слои нужны только для конкретной сцены. |
| `mp/crystalbeamred.efx` | line ×2 | — | 4: mp/siege_korriban | **Респавн и предметы.** Сохранить цвет, длительность и различимость в MP. Лишние световые слои нужны только для конкретной сцены. |
| `mp/greencrystalrespawn.efx` | electricity, particle | — | — | **Респавн и предметы.** Сохранить цвет, длительность и различимость в MP. Лишние световые слои нужны только для конкретной сцены. |
| `mp/itemcone.efx` | cylinder, orientedparticle, particle ×4 | — | MP | **Респавн и предметы.** Сохранить цвет, длительность и различимость в MP. Лишние световые слои нужны только для конкретной сцены. |
| `mp/jedispawn.efx` | emitter, line ×2 | — | MP | **Респавн и предметы.** Сохранить цвет, длительность и различимость в MP. Лишние световые слои нужны только для конкретной сцены. |
| `mp/redcrystalrespawn.efx` | electricity, particle | — | — | **Респавн и предметы.** Сохранить цвет, длительность и различимость в MP. Лишние световые слои нужны только для конкретной сцены. |
| `mp/scepterrespawn.efx` | electricity ×2, particle | — | — | **Респавн и предметы.** Сохранить цвет, длительность и различимость в MP. Лишние световые слои нужны только для конкретной сцены. |
| `mp/spawn.efx` | emitter, line ×2 | — | MP | **Респавн и предметы.** Сохранить цвет, длительность и различимость в MP. Лишние световые слои нужны только для конкретной сцены. |
| `thermal/muzzle_flash.efx` | forcefeedback, sound | — | — | **Сигнал опасности.** Сохранить границу и время предупреждения, уменьшить ореол при засветке ядра. |
| `tripmine/glowbit.efx` | particle ×3 | — | SP/MP | **Сигнал опасности.** Сохранить границу и время предупреждения, уменьшить ореол при засветке ядра. |
| `tripmine/laser.efx` | line ×2, particle ×2 | — | SP/MP | **Сигнал опасности.** Сохранить границу и время предупреждения, уменьшить ореол при засветке ядра. |
| `tripmine/laserimpactglow.efx` | orientedparticle ×2 | — | SP · доч. `tripmine/lasermp` | **Сигнал опасности.** Сохранить границу и время предупреждения, уменьшить ореол при засветке ядра. |
| `tripmine/lasermp.efx` | line ×2, particle ×2 | — | MP | **Сигнал опасности.** Сохранить границу и время предупреждения, уменьшить ореол при засветке ядра. |
| `tripmine/muzzle_flash.efx` | forcefeedback, sound | — | — | **Сигнал опасности.** Сохранить границу и время предупреждения, уменьшить ореол при засветке ядра. |

## Дополнительные локальные файлы

Эти четыре пути встречаются в установленной `base` и помогают определить, что увидит игрок с модами.

| Путь | PK3 | Содержимое |
| --- | --- | --- |
| `atst/side_alt_explosion2.efx` | `GGDynamicWeapons.pk3` | camerashake, decal, light, particle ×4, sound |
| `env/small_fire_kor1.efx` | `zzzz_rend2_authored_fx.pk3` | haze, particle ×4 |
| `misc/mp/drain.efx` | `GGDynamicWeapons.pk3` | electricity, light, particle |
| `misc/mp/drainwide_new.efx` | `GGDynamicWeapons.pk3` | electricity ×2, light, particle |
