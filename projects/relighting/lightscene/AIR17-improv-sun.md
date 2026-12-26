# Improv SP и восстановленное солнце

## Задача для движка

Добавь в SP rend2 отдельный отключаемый источник параметров солнца из уже загруженного LightScene. Предлагаемый cvar `r_lightSceneWorldSun 0|1`, по умолчанию 0. Сохрани поведение старых PK3 и режимов, включая `r_forceSun 2`. Движок должен работать с обычными BSP и исходными lightmaps. Ничего не перепекай.

Профиль Improv включает `r_lightScene 2`, `r_lightSceneDirectional 1`, `r_sunlightMode 2`. В mapcfg включён `r_forceSun 1` на 19 картах с `environment.directional.kind == "sun"` и положительным directNormalLux. Луна на t2_rogue и t3_bounty исключена. На t1_rail и пасмурных картах принудительное солнце выключено.

В shared/rd-rend2/tr_scene.cpp обычный путь начинает с tr.sunDirection и tr.sunLight из tr_bsp.cpp и tr_shader.cpp. В tr_lightrecon.cpp forceSun блокирует выбор canonical. LightRecon и авторская LightScene имеют разное происхождение. Не включай LightRecon для решения этой задачи.

При включённом cvar, r_forceSun 1 и валидном авторском солнце возьми нормализованный toEmitter, цвет colorY1, directNormalLux и diameterDegrees. Используй действующую калибровку физического света, проверив единицы на входе в PBR. Сохрани приоритет явных переопределений сцены. Не изменяй tr.sunDirection глобально между картами. Обеспечь один согласованный вектор для CSM/PCSS, диска, атмосферы, облаков, объёмных лучей и освещения объектов. Проверь все обращения к tr.sunDirection и флагу resolvedSun.canonical. Не суммируй два прямых солнца и не добавляй повторный diffuse к штатной lightmap или SH. Сохрани существующий контракт ObjectDirect по картам. При отсутствии сцены используй прежний путь.

Выведи в r_atmosphereInfo фактический источник, направление, цвет, яркость и причину отката. Прогони все 34 карты в скрытом SP, сравни угол с LightScene с допуском 0,1 градуса на 19 солнечных. Проверь переходы t1_fatal → t1_rail → t2_rogue → academy1, t1_sour → t1_surprise (общее небо, разный свет), а также выключение cvar и тестовую анимацию. Сохрани отчёт и парные кадры. После проверки включи новый cvar в improv-lighting.cfg.
