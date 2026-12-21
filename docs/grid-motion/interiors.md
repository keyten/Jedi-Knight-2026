# Узкие полости на 34 картах и нагрузка на 24 NPC

Исходный код 7baa1e365, rooms5, SHA-256 manifest.json
`23b01c72eb4de7364e1b95a83b4127cfaca6d6f304cd47ece5efad6509c12599`.
[Хеши SH1, OD02, OC01, RX01 и стоимость по картам](interior-layers.csv).
[Хеши BSP, сцен и результат SP](interior-maps.csv).
В build/release находятся maps, manifest.json, receipts и SHA256SUMS.
SHA-256 самого SHA256SUMS `4f3c6b9300c690d7e30c709f8d3ad7b771a97bf4f1c8c0a755bc5de7ae2c8276`.
В перечень входят также файлы с временами сборки, при повторе сравнивать хеши слоёв отдельно.
Часть файлов связана жёсткими ссылками с промежуточными результатами этой же сборки. Для редактирования сначала сделать независимую копию.

## Сборка

Проверены manifest, BSP, сцены, базовые сетки и хеши родительских слоёв.
Родители взяты до пилотных доработок полостей. К каждому применён один проход
`--interiors 5` (settings.interiors = 2). Для допустимого центра 8-ячейки считаем
видимые углы по фактическим смещённым концам лучей. При числе углов меньше пяти
достраиваем блок из восьми 4-ячеек. Полный блок пропускаем, частичный дополняем.
Порядок определяется числом видимых углов и координатами. В бюджет каждого блока
заранее заложены 125 узлов с кольцом по 160 байт и 8 ячеек по 2048 байт.
Сохраняются более мелкие уровни до 0,25. Пустой результат допустим.
Координаты проб и имена карт не участвуют в выборе полостей.

* Принято 700 из 700 блоков на 30 картах. На hoth2, t1_inter, t2_rogue, t2_trip дополнительных блоков нет.
* Пересобраны SH1 и OD02 на 34 картах, RX01 на t3_rift. OC01 проверен и перенесён без изменений. Базовых узлов 8 855 262. Проверок native по квитанциям 21 257.
* Относительно sh-support с заменами sh-half и sh-support-fix число дополнительных узлов выросло с 1 034 631 до 1 060 224. SH1 занимает 594 948 742 байта (+11 627 772), OD02 2 141 754 224 (+5 528 088). Комплект без SHA256SUMS занимает 3 937 019 622 байта. Это размеры файлов. Память процесса выше из-за распаковки и рабочих структур.
* Сумма времени по картам 4779,06 с для SH1 и 644,73 с для OD02 при четырёх процессах, отдельно 68,27 с для RX01. Карты считались параллельно, эти суммы нельзя считать временем ожидания.

## Игровая проверка

Скрытый SP с SW_HIDE от создания процесса, r_hiddenWindow 1, r_offscreenPresent 1,
r_fullscreen 0, отдельные fs_homepath, r_lightSceneGridGuard 0. Включены Recovery,
Occlusion, Detail, Half, Rect и ObjectDirectCampaign явно. Проверка 34 карт идёт
с выключенными RecoveryAudit и VisibilityFirst. Загрузка проверяется по числу узлов,
составу слоёв и ответам игры. В начале проверки использована сборка до добавления
VisibilityFirst, затем новая сборка с тем же порядком проверок по умолчанию.
Маршруты A/B/A включают повторы, сравниваются видимость, веса и SH двух проходов A.
Дополнительно до 48 центров новых 4-ячеек на карту и смещение по X на 0,125.
Это направленная проверка покрытия, из неё нельзя вывести частоту отказов во всей игре.

Все 34 карты загрузились. Из 27 702 запросов принято 25 765, из них с уточнением 25 738.
Резервный проход потребовался в 1955 запросах. Сверены все 380 записей SHA256SUMS.

| Маршруты | Запросов | solid/startsolid | Принято вне препятствий | Отказов вне препятствий |
|---|---:|---:|---:|---:|
| Исходные | 23 766 | 816 | 22 950 | 0 |
| Дополнительные | 3936 | 1114 | 2815 | 7 |

Потерь на исходных маршрутах нет. Столбец gained сравнивает с sh-valid до
[предыдущей доработки](recovery.md). Все 36 ранее восстановленных ответов сохранены.
Точки с признаками solid/startsolid на всех базовых лучах исключены из оценки доступности.
Ни одна такая точка не принята.

На новых пробах зафиксированы отказы в пяти разных позициях.

| Карта | Координаты запроса | В чём ограничение |
|---|---|---|
| t1_sour | 5642,125 / −1366 / 54 | Два видимых узла шага 4 дают 0,18537 при минимуме 0,25 |
| t3_stamp | 150 и 150,125 / −606 / 298 | Два узла шага 4 дают 0,19531 и 0,19513. На шаге 8 поддержка ещё ниже |
| vjun2 | 1710 и 1710,125 / 1838 / 262 | Нет поддержки ни на шаге 4, ни на 8 |

Это новые пробы без парного замера до достройки. Они не показывают потери прежнего покрытия.
Порог 0,25 сохранён, веса разных уровней не складываются. На t1_sour и t3_stamp
отдельно включён VisibilityFirst. Во всех 2880 запросах двух карт совпали базовые
и адаптивные лучи, выбор уровня, суммы и SH, в том числе при отказе.
Для дальнейшего улучшения покрытия стоит проверять доступность опоры уже
в дочерних ячейках после построения, включая случаи с полностью закрытыми углами.

На yavin1 слой вырос с 43 337 до 45 300 узлов уточнения по сравнению с пилотом.
Сравнение SP с журналами пилота на независимых наборах по 1024 позиции
(seed 981402 и 721946) дало 2048 из 2048 ответов. Средняя абсолютная ошибка DC
относительно прямого расчёта снизилась с 0,001413 до 0,001402 и с 0,001341
до 0,001336. Максимальный локальный рост ошибки 0,001017 и 0,003135
соответственно, случаев роста более 0,025 нет.

## Почему изменилось время NPC

Прежняя оценка +12,7% на t3_rift сравнивала разные запуски.
Теперь внутри одного процесса r_lightSceneGridRecoveryAudit 2 чередует
выкл/вкл/вкл/выкл по номеру кадра при GridProfile 2 и явно включённом Recovery.
Режим 1 только записывает счётчики. Режим 3 при включённом VisibilityFirst чередует
порядок проверки, при этом Recovery всегда включён. Режимы 2 и 3 — только для замеров.
На x64 запись буфера профиля выросла с 24 до 40 байт, для 16 384 записей это
дополнительные 256 КиБ статического адресного пространства на модуль.
Форматирование GridSearch и GridActor отложено до окончания измерения.

Для каждой строки два запуска по 128 последовательных кадров, итого по 128 кадров на вариант.
Проверяются все 24 ID в каждом кадре и три кадра трассировки до и после.
Сумма CPU-времени выборки освещения 24 NPC за кадр в мс, без спавна, AI и отрисовки.
Парная разница для 62 полных четвёрок равна (B+C−A−D)/2.
Это отдельные серии, их абсолютные времена меняются с фоновой нагрузкой.
Параллельно шли проверки карт. Значения не предсказывают FPS.

| Карта и переключатель | Выкл p50 / p95 / max | Вкл p50 / p95 / max | Парная разница p5 / p50 / p95 |
|---|---|---|---|
| t3_rift Recovery | 4,990 / 6,245 / 10,403 | 5,098 / 6,296 / 13,525 | −0,972 / +0,025 / +1,010 |
| t2_rancor Recovery | 10,090 / 12,241 / 18,023 | 17,119 / 20,154 / 42,039 | +3,543 / +7,082 / +9,300 |
| t3_rift VisibilityFirst | 4,690 / 5,398 / 5,689 | 4,383 / 4,923 / 5,115 | −1,838 / −0,199 / +0,990 |
| t2_rancor VisibilityFirst | 17,930 / 20,369 / 22,914 | 9,783 / 10,963 / 11,600 | −9,308 / −8,094 / −7,030 |

На t3_rift все 24 актёра получают обычную поддержку, попыток восстановления ноль.
Устойчивую надбавку 12,7% воспроизвести не удалось. Медианы парной разницы по
запускам +0,099 и −0,006 мс. В контрольной сцене эффект оптимизации тоже невелик на фоне разброса.

На t2_rancor 24 замороженных NPC размещены с интервалом 0,01 у одной границы.
Это синтетический тест одновременных отказов, он не моделирует 24 разных помещения.
Для плотной расстановки заданы ширина 0 и g_npcProfileNonSolid 1 в SP при d_npcfreeze 1.
Тестовый флаг относится только к команде создания NPC без транспорта.
Алгоритм освещения не получает сведений об этой расстановке.
При отключённом поиске все 3072 обращения провалились, с ним все 3072 восстановлены.
В серии VisibilityFirst оба варианта успешно восстановили все 6144 обращения.

В первой трассировке edge1 из 87 адаптивных лучей закрыты 75, уникальных ссылок 71.
Резервный проход повторно проверял уже встречавшиеся узлы и вызывал проверку
столкновений для лучей, которые отсекает статическая геометрия OC01.
`r_lightSceneGridVisibilityFirst 1` сначала проверяет OC01, а для незакрытых лучей
сохраняет проверку коллизий. Точный результат по положительной ссылке хранится
только внутри данного запроса (128 int, 512 байт на стеке). Совпадение слота
без совпадения ссылки ведёт к новой проверке. Базовые лучи сохраняют диагностику startsolid.
Нет повторного использования между актёрами или кадрами. Обе новые переменные
рендерера и тестовый флаг SP по умолчанию равны нулю. Зависимости автоматически не включаются.

Выигрыш на плотной группе около 45% по медианам. В каждом из двух запусков
парная медиана отрицательна (−8,303 и −7,681 мс). Стоимость 9,78 мс остаётся заметной.
Сравнение 576 пар трассировок в четырёх запусках не выявило различий
в лучах, весах, выбранном уровне и выводимых значениях освещения.

## Воспроизведение в чистой worktree

PowerShell, Python с зависимостями rooms5, CMake, VS 2019 x64 Release, один том NTFS.
Переменные P,S,H,V,U,R,O указывают на каталоги build прошлых worktree
sh-physical, sh-support, sh-half, sh-valid, sh-support-fix, sh-rect, sh-oc34 соответственно.
ROOM указывает на build/relighting/rooms5 основной копии. В H/sp/assets уже подготовлены ресурсы SP.
Нужны прежние журналы V/play, V/near, U/verified, U/new и выборки V/hold.npy и U/fresh.npy. Контрольные ZIP проверяются по SHA-256 в interior_replay.py.
$py и $cm обозначают пути Python и CMake.

```powershell
$env:OPENBLAS_NUM_THREADS=1
$env:OMP_NUM_THREADS=1
& $cm -S . -B build/msvc -G "Visual Studio 16 2019" -A x64
& $cm --build build/msvc --config Release --target rend2_grid_fixture rdsp-rend2_x86_64 rd-rend2_x86_64 openjk_sp.x86_64 openjk.x86_64 jagamex86_64 --parallel 2
& build/msvc/Release/rend2_grid_fixture.exe --recovery
& build/msvc/Release/rend2_grid_fixture.exe --rect
& $py -m unittest tools.rend2.test_interiors tools.rend2.test_coverage_routes tools.rend2.test_occlusion_campaign tools.rend2.test_rect_crowd projects.relighting.test_rect_grid projects.relighting.test_half_grid projects.relighting.test_detail_grid projects.relighting.test_physical_grid projects.relighting.test_local_field projects.relighting.test_campaign_od projects.relighting.test_object_direct projects.relighting.test_motion_repair projects.relighting.test_full_grid projects.relighting.test_adaptive projects.relighting.test_adaptive_sun projects.relighting.test_sh_campaign tools.rend2.test_sun_crowd tools.rend2.test_sun_area tools.rend2.test_sun_report
& $py -m projects.relighting.interior_campaign $env:ROOM build/layers build/split "$env:U/msvc/Release/rend2_grid_fixture.exe" --sources "$env:P/physical" "$env:S/expanded" "$env:H/quarter" "$env:V/covered" --receipts "$env:S/release/campaign.json" "$env:H/final/campaign.json" "$env:V/final/campaign.json" --workers 4
& $py -m projects.relighting.rect_grid --root $env:ROOM --source build/layers --output build/rect --map t3_rift
& $py -m projects.relighting.interior_package $env:ROOM build/layers build/split "$env:O/final/rooms5-oc01.zip" build/rect build/release
& $py -m tools.rend2.interior_replay "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" "$env:O/final/rooms5-oc01.zip" build/layers build/split build/rect $env:V "$env:H/sp/assets" build/msvc/Release build/play --batch 4
& $py -m tools.rend2.interior_replay "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" "$env:O/final/rooms5-oc01.zip" build/layers build/split build/rect $env:V "$env:H/sp/assets" build/msvc/Release build/recheck --batch 2 --names t1_sour t3_stamp --compare build/play
& $py -m tools.rend2.interior_holdout "$env:H/sp/assets" build/msvc/Release build/hold "$env:O/final/rooms5-oc01.zip" build/layers build/split --previous "$env:U/verified" "$env:U/new" --holdouts "$env:V/hold.npy" "$env:U/fresh.npy"
foreach($pair in @("t3_rift control1","t2_rancor edge1","t2_rancor edge2","t3_rift control2")){
 $n,$case=$pair.Split(" ")
 & $py -m tools.rend2.interior_crowd "$env:H/sp/assets" build/msvc/Release build/profile $n $case build/release *>>build/profile.log
 if($LASTEXITCODE){Get-Content build/profile.log -Tail 6;exit 1}
}
& $py -m tools.rend2.interior_profile build/profile control1 control2 *>build/control.txt
& $py -m tools.rend2.interior_profile build/profile edge1 edge2 --edge *>build/edge.txt
Get-Content build/control.txt,build/edge.txt
foreach($pair in @("t3_rift control1","t2_rancor edge1","t2_rancor edge2","t3_rift control2")){
 $n,$case=$pair.Split(" ")
 & $py -m tools.rend2.interior_crowd "$env:H/sp/assets" build/msvc/Release build/visible $n $case build/release --visibility *>>build/visible.log
 if($LASTEXITCODE){Get-Content build/visible.log -Tail 6;exit 1}
}
& $py -m tools.rend2.interior_profile build/visible edge1 edge2 --edge --visibility --reference build/profile
& $py -m tools.rend2.interior_profile build/visible control1 control2 --visibility --reference build/profile
```

Сборка выполнена по целям в несколько проходов. Для конвейера генерации использована
проверенная утилита U. В SP карты запускались частями через --names по мере готовности.
MP собран, не запускался. Пройдены 88 Python-тестов и обе native-проверки.
В частности, повторное обращение к закрытому узлу экономит трассировку, а при
изменении препятствия в новом запросе прежняя видимость не сохраняется.

## Откат

Вернуть r_lightSceneGridVisibilityFirst, r_lightSceneGridRecoveryAudit и
g_npcProfileNonSolid в 0, снять тестовые профили. Для возврата к прежней кампании
целиком заменить новый набор прежним комплектом с патчами из [прошлой проверки](recovery.md).
SH1 и зависимые OD02/RX01 разных выпусков не смешивать. Для отката кода
выполнить git revert -m 1 для коммита слияния и пересобрать SP/MP.
Установленная игра, авторские сцены, PK3 и пользовательские настройки не изменялись.
