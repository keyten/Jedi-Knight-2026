# kor1: эксперимент с Cycles lightmaps

Ровно одна карта — `kor1`. Геометрия и исходные UV берутся из установленного
лицензионного `maps/kor1.bsp`; 356 авторских источников — из выпущенного Raven
`kor1_sample.map`. Импорт выполняет [SomaZ/Blender_BSP_Importer](https://github.com/SomaZ/Blender_BSP_Importer),
зафиксированный на `0243a0d1d07413ddfc976c00ed319c9786eb4d3b`.
Исходник `.map` уже был в локальном кеше архива
`ja-example-maps-2005-01-16.tar.gz` из [GtkRadiant gamepacks](https://discourse.openal.org/projects/gtkradiant/downloads/1.5/gamepacks).
Содержимое `base/maps/kor1_sample.map` в архиве совпадает с используемым файлом:
SHA-256 `e75fd065d445db0d76906f141acb46b3a417001d5c7921085ee280361f8816db`.

## Результаты

Всё создаётся в игнорируемом Git каталоге `build/blender-kor1/`:

| Файл | Содержимое |
| --- | --- |
| `kor1_cycles.blend` | Сцена Cycles с упакованными текстурами, тремя камерами и редактируемым светом |
| `kor1_cycles_baked.blend` | Та же сцена с упакованным результатом запекания |
| `kor1_lightmap_atlas.exr` | Линейный HDR-атлас запечённого diffuse direct + indirect |
| `mod/base/maps/kor1/lm_0000.hdr` … `lm_0023.hdr` | 24 внешние lightmap, 256×256 каждая |
| `mod/base/maps/kor1/lm_*.tga` | LDR-экспорт страниц для внешнего lightmap-пайплайна |
| `zzzz_kor1_cycles_test.pk3` | Тестовый BSP с внутренними lightmaps 128×128 плюс внешние HDR/TGA 256×256 |
| `renders/*_cycles.png` | Полные Cycles-рендеры, включая отражения |
| `renders/*_stock.png` | Реконструкция исходных lightmap/lightgrid через PREVIEW импортера; это не скриншоты игры |
| `renders/01_baked.png` | Проверка фактически экспортированных HDR после повторного чтения |
| `inventory.json`, `scene-report.json`, `bake-report.json` | Источники данных, состав сцены и параметры/время запекания |
| `verification.json`, `hdr-readback.json`, `toolchain.json` | Проверки BSP, HDR roundtrip и хеши инструментария |

## Что участвует

- 268 отдельных MD3-размещений из BSP, включая `model2`: они затеняют карту,
  отражают свет и видны в Cycles.
- 41 `misc_model` уже встроен компилятором в BSP: его треугольники импортируются
  вместе с картой. Повторно размещать эти модели нельзя. Отсутствующий в PK3
  `ground_transformer.md3` относится именно к этой группе; для готовой геометрии
  BSP отдельный файл модели не требуется.
- Материалы карты **и** MD3 проходят один конвертер: glow, additive-стадии,
  `q3map_lightimage` и `q3map_surfacelight` обрабатываются конвертером эмиссии.
  Уточнение после визуального разбора: `env_crystal` в MD3 — это `tcGen environment`,
  имитация отражения. В первом проходе её emission Color был чёрным и фактического
  света она не давала. Первый текстовый отчёт ошибочно считал такой узел источником
  по одному Strength. В новом lookdev-проходе кристалл отражает/преломляет свет.
- Лава уже имела `q3map_surfacelight 1600` в оригинале. Девять `rift/symbol*`
  имеют glow, а такого compiler-light указания у них нет.
- У реально размещённых `small_fire.efx` и `chunks/chain.efx` нет `Light`
  primitive. Для 292 активных `small_fire` создан отдельный отключаемый слой
  текстурных площадных излучателей из `gfx/effects/fire2`. Это художественное
  добавление света пламени. STARTOFF/ONESHOT не фиксируются как постоянно горящие.
- Туман исключён из поверхностного bake: движок применяет его при рендеринге.

## Параметры и допущения

Blender 4.2.3 LTS, Cycles OptiX, RTX 2060, 128 samples; 6 diffuse bounces,
10 общих, 4 glossy. Камерные рендеры используют denoising и AgX. Сам texture bake
сохранён сырым, без обещания, что render-denoising применяется к lightmap.

Выбран `DIFFUSE` с `DIRECT + INDIRECT`, без `COLOR`: albedo не запекается
повторно в lightmap. Исходные UV и положение texel-страниц сохраняются; страницы
увеличены вдвое по каждой оси. EXR/HDR остаются линейными, без AgX.

Один game unit трактуется как 0.0254 м. Мощность point lights:
`light * scale * 750 * 0.0254² W` — масштабированная эвристика импортера.
Радиус 8 game units даёт мягкие тени. Усиление эмиссии — экспериментальные
художественные значения: glow 6, lava 12, fire 10. Это не восстановленная
фотометрическая калибровка исходной игры.

Лава, символы, кристаллы и пламя являются настоящими mesh area emitters с
текстурными масками. В исходных авторских lights этой карты нет target/spot
или назначенных projected cookies. Отдельные выдуманные проекторы не добавлены;
рамки MD3 и маски эмиссии участвуют в физическом затенении.

Три источника с style 1 фиксируются в выбранном статическом состоянии. У 139
lightmapped-поверхностей вторичный style отключается в тестовом BSP, чтобы
исходная анимированная lightmap не прибавлялась поверх нового полного bake.
Ещё 25 поверхностей со style 1 относятся к сохранённому vertex lighting.

Измеренный финальный bake занял 339.1 с. Временные приёмники 32 BSP-объектов
(42 366 полигонов) объединены в один проход; в сохранённой сцене исходные
объекты снова раздельны. У всех 24 экспортированных страниц есть ненулевой свет.
PK3 содержит 49 файлов и занимает около 10.7 МБ. Проверены неизменность
16 остальных BSP lumps, геометрии surface records и основных UV; изменены
lightmap-данные и перечисленные поля lightstyle.

## Ограничения эксперимента

В обычной diffuse lightmap нет зависящих от взгляда отражений: они присутствуют
в полных Cycles-кадрах, а в игре требуют своего runtime-рендеринга.

Сохранены исходные lightgrid и vertex lighting. MD3 учитываются в тенях и GI
карты, но отдельные runtime-MD3 в игре пока получают освещение из старого
lightgrid; vertex-lit BSP-поверхности тоже сохраняют исходные vertex colors.
Это следующий отдельный этап для точного соответствия Blender и игры.

Анимация материалов/пламени, скриптовое переключение эффектов и перемещения
дверей не могут полностью сохраняться в статической lightmap. Импортируются
исходные положения объектов, а неподдержанные анимированные shader-команды
приближены конвертером; сообщения остаются в `build-scene.log`.

## Повторный запуск

Из корня репозитория:

```powershell
./tools/rend2/blender_bake/run.ps1 -Tile 256 -Samples 128
```

`-Base` задаёт установленный `GameData/base`; `-Source` — `kor1_sample.map`.
Другие карты не обрабатываются. Portable Blender и importer загружаются в `build/`.
Конфигурация установленного Blender и файлы игры не меняются.
Для подписанных картинок сравнения нужен Python Pillow; основные import/bake
скрипты используют Python и numpy, уже входящие в portable Blender.

Открыть готовую сцену в portable Blender:

```powershell
./build/blender-kor1/blender-4.2.3-windows-x64/blender.exe ./build/blender-kor1/kor1_cycles_baked.blend
```

Для более дорогого следующего bake можно выбрать `-Tile 512 -Samples 256`.
Для повторного bake существующей сцены, без импорта и повторных рендеров:

```powershell
./build/blender-kor1/blender-4.2.3-windows-x64/blender.exe --background ./build/blender-kor1/kor1_cycles.blend --python-exit-code 1 --python ./tools/rend2/blender_bake/run_cycles.py -- --stage bake --tile 256 --samples 128
```

В адаптации headless отключено создание viewport GPU shaders импортера и
сделана CPU-конвертация его cubemap. Для JA используется `front_culling=False`,
как в интерфейсе импортера: изменение winding после импорта ломает custom normals.
Модели с parent не масштабируются повторно. VFS ограничена `assets0–3.pk3`,
посторонние установленные моды не участвуют.

## Второй проход: материалы и иерархия света

`lookdev.py` читает `assets8_pbr1–3.pk3` из указанной пользователем соседней
установки OpenJK. Сохраняет отдельные сцены в `build/blender-kor1/lookdev/`:
`kor1_pbr.blend`, `kor1_pbr_sun.blend`, `kor1_source_lighting.blend`.
Первая сцена и первый bake остаются отдельными результатами.

Применены 56 normal/height maps и 59 roughness/metalness maps; 61 material record
включает два варианта кристалла. Технические каналы читаются как Non-Color;
RMO означает R=roughness, G=metalness, B=occlusion. AO не умножается в albedo,
поскольку геометрическое затенение считает Cycles. Для preview текстуры ограничены
2048 по большей стороне. Green normal maps инвертирован: сверка normal и height
на трёх `_nh` дала +0.58…+0.92 между normal Y и dHeight/dV в координатах Blender,
что соответствует противоположному знаку требуемого normal Y.

Солнце обнаружено в `textures/skies/dos_up.jpg`: направление к источнику
`(-0.55538, -0.55655, 0.61790)`, примерно 38° над горизонтом. В sky shader
нет `q3map_sun`, поэтому в первом проходе отдельного Sun-light не было.
LDR-картинка определяет направление диска, но не его физическую яркость.
Глобальная художественная политика нового теста: sky strength 0.35,
Sun/sky irradiance ratio 8:1, solar angle 0.53°. Это допущения, записанные в отчёт.

292 авторских point lights автоматически сопоставлены существующим 292 огням
по расстоянию <=64 units. Их мощность перенесена на текстурные mesh emitters
пламени с учётом площади и средней яркости текстуры. 17 удалённых от огней lights
с группой `ambient` сохранены с множителем 0.2 как кандидаты на legacy fill;
их историческое назначение не доказано. Новых позиций источников, проекторов,
масок cookies или геометрических заслонок не добавлено. Тени солнца формирует
архитектура карты; рисунок локального света — исходные маски пламени и модели.

В `lookdev-report.json` записаны конкретные соответствия, карты материалов и
допущения. Эти сцены — Cycles look development; первый PK3 не следует считать
новым PBR-результатом. Для воспроизведения preview:

```powershell
./build/blender-kor1/blender-4.2.3-windows-x64/blender.exe --background ./build/blender-kor1/kor1_cycles.blend --python-exit-code 1 --python ./tools/rend2/blender_bake/lookdev.py -- --samples 48 --size 1000
```

## Проверка в игре

PK3 можно временно положить в отдельный тестовый mod с доступом к stock assets
или в `GameData/base`, затем загрузить `kor1` заново. Rend2 читает внешние
`maps/kor1/lm_*.hdr` при `r_hdr 1` и `r_floatLightmap 1`. Для LDR fallback используйте
`r_mapOverBrightBits 1` и `r_overBrightBits 0`; внутренний BSP содержит downsample
нового bake 128×128. При отключённом HDR этот BSP использует именно внутренние
страницы, а не внешние TGA 256×256. Удаление PK3 возвращает исходную карту.

Runtime light reconstruction/SSGI желательно отключить для первой оценки
именно запечённого света (`r_lightReconUse 0`, `r_ssgi 0`).
Автоматический запуск игры в первом проходе не выполнялся: при подготовке проверки
уже работала пользовательская сессия OpenJK. Проверки файлов и HDR readback
отдельны от проверки runtime-загрузки.

## Третий проход: сухой камень и раздельный diffuse

Готовый пакет: `build/blender-kor1/v3/zzzz_kor1_cycles_v3.pk3`.
Сцена: `build/blender-kor1/v3/kor1_refined.blend`.
Интеграция рендерера описана в
[`docs/rend2-blender-baked-runtime-lighting.md`](../../../docs/rend2-blender-baked-runtime-lighting.md)
и включена в PK3 как `docs/kor1_cycles_v3_runtime.md`. Сам рендерер этим проходом
не изменён.

Для 51 stone material record поднята и детализирована roughness, добавлена
детерминированная микроструктура normal. 38 height maps участвуют в ограниченном
inward displacement до 8 мм; 14 meshes получили фиксированное Simple subdivision.
Shader bevel 2 мм служит приближением для сглаженного shading, BSP не меняет.
Чтобы runtime совпадал с offline relief, требуется heightfield/POM с параметрами
из manifest. Глобальная политика солнца и исходных излучателей унаследована от v2;
новых вручную поставленных источников или cookie-масок нет.

128 samples, 256×256 на страницу. Запечены отдельно DIFFUSE DIRECT и INDIRECT
без COLOR. Блики, transmission, туман, bloom, экспозиция и кадры анимации не
запечены. Факелы дают среднее статическое освещение; изменение их direct и
specular должно происходить в runtime, изменение GI требует отдельной политики.

Потенциальные movers и их model2 исключены из статического transport. 31 BSP
model получает в compatibility-пакете изолированные копии старого света:
full-страницы 24–47. Неподвижная карта использует новые full-страницы 0–23,
а для hybrid подготовлены по 24 direct и indirect страницы. Исходные lightgrid
и vertex colors не перепечены. `sources.json` содержит параметры 357 источников;
текущий загрузчик автоматически этот файл не использует.

Воспроизведение из уже подготовленной v2 сцены:

```powershell
./tools/rend2/blender_bake/run_v3.ps1 -Samples 128 -Tile 256
```

Проверки: `verification.json` проверяет ZIP, сохранность BSP и 96 HDR страниц;
`hdr-readback.json` — обратное чтение HDR и preview запечённого diffuse.
`runtime_v3.py` отдельно загружает PK3 в скрытом частном OpenJK runtime,
не меняя установленную игру; отказывается работать поверх другой SP-сессии.
Результат записывается в `runtime-verification.json` только при успешной загрузке
внешних HDR и screenshot. Для ручной проверки использовать отдельный mod,
убрать предыдущий тестовый PK3, выполнить `exec kor1_cycles_v3`, перезапустить
рендерер и загрузить `kor1` заново. Два обязательных флага: `r_hdr 1` и
`r_floatLightmap 1`.

## Quality v4

`run_v4.ps1 -Tile 1024 -Samples 512 -Seed 23` builds a separate result under
`build/blender-kor1/v4/`. Preparation starts from the retained v3 material scene;
earlier PK3s remain separate. This is a resumable page-sized bake, followed by
UV-island HDR denoising, local paired refracted-transport estimation, packaging,
archive/HDR validation and an actual-lightmap preview.

The transport scene uses macro geometry normals; technical PBR maps are retained
for runtime. Texture-weighted finite flame sources replace high-variance crossed
emissive cards while their visible image remains separate. Sky/helper fill policy
is recorded in the scene report. Source positions are derived from authored data.

`docs/rend2-kor1-quality-v4.md` describes the quality changes, why SH/volumetrics
help different parts of the image, why a breakable grate needs dynamic shadows,
and the ownership of a separate static caustic contribution. Measurements in the
control folders are experiments; only the final verification reports describe
the delivered PK3. Use `runtime_v3.py --version 4` for a fresh private load test.
The resume cache is keyed by tile size, sample count and seed. After changing
source lighting/materials, choose a fresh seed/cache folder rather than mixing
pages from different scene revisions. Truncated/nonfinite generated pages are
recomputed automatically.
