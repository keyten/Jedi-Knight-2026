# Уточнение дочерних ячеек и стоимость резервного поиска

Основа ccb8852b5 и [интерьеры rooms5](interiors.md), SHA-256 manifest.json
`23b01c72eb4de7364e1b95a83b4127cfaca6d6f304cd47ece5efad6509c12599`.
Базовые файлы, сцены, BSP, контрольные суммы SH1 и настроек проверяются при построении.
Входы для трёх карт и исходные маршруты относятся к одной версии.
OC01 остался прежним, из комплекта sh-oc34. На этих картах нет RX01.

## Причина и решение

Восьмиугловая проверка при построении уровня 4 проводилась только в центре родителя.
На t1_sour и t3_stamp в центрах проблемных дочерних ячеек офлайн доступны четыре
угла одной грани. На vjun2 доступны два угла. В SP геометрия OC01 и проверки
коллизий отсекают даже эти связи. До исправления радиальный поиск оставлял
на первых двух картах вес около 0,185 и 0,195 при минимуме 0,25.
На vjun2 вес был нулевым.

Флаг генератора `--children` обходит весь уровень 4, пропускает полностью
разделённые блоки и центры внутри препятствий. Для остальных проверяет
видимость фактических смещённых узлов. При отсутствии большинства (менее пяти)
строит октавное деление до шага 2 со стандартным кольцом и общими узлами.
Новые узлы проходят обычное размещение и прямой расчёт по сцене.
Сначала обрабатываются ячейки с наименьшим числом видимых углов, затем
по координатам. Ограничение на блок учитывает 125 узлов по 160 байт и
8 ячеек по 2048 байт. Неполный блок при исчерпании бюджета не добавляется.
Точки маршрутов в генератор не передаются. Порог принятия и проверки стен сохранены.

Маркер reserveParent в слое глубины 6 сохраняет прежний пропуск резервной
ветви при уже достаточной опоре на шаге 8 и включённом Recovery.
Слой глубины 7 сохраняет существующие уровни вплоть до шага 1.
Базовые форматы v1/v2, структура узлов SH1 и формат OD02 не менялись.

## Проверка маршрутов и выпуск

[Квитанции, хеши и стоимость](children-layers.csv) · [Пробы в SP](children-maps.csv).
Комплект для трёх карт `build/release/interiors-object-direct.zip`, 80 962 062 байта.
SHA-256 `d3b60ea493fa2b5d9bc406c8cf748b25bbdb746aee69535ae4d77fdba5c9566c`.
Используется поверх [основного комплекта](interiors.md). Содержит новые SH1 и
OD02, прежние базовые файлы и сцены, квитанции с настройками. Другие карты не пересобирались.

| Карта | Блоков | Узлов до → после | Запросов SP | Внутри препятствий | Принято | Восстановлено |
|---|---:|---:|---:|---:|---:|---:|
| t1_sour | 112 | 27 746 → 31 599 | 792 | 27 | 765 | 1 |
| t3_stamp | 214 | 28 575 → 35 114 | 2088 | 182 | 1906 | 3 |
| vjun2 | 92 | 58 412 → 60 918 | 789 | 55 | 734 | 3 |

Все 418 блоков поместились в бюджет, добавлено 3344 ячейки шага 2.
Сумма времени расчёта SH1 по картам 497,56 с, OD02 42,47 с.
Нативным считывателем проверено 2342 запроса. Пройдены 89 Python-тестов
и проверки fixture --recovery, --rect, включая смену позиции, замену записи
по совпавшему слоту и изменение препятствия между обращениями.

Параметр --parents фиксирует прежние пробы по хешу родителя до построения.
В предыдущем наборе семь отказов соответствовали пяти разным позициям из-за повторов A/B/A.
Все семь восстановлены на шаге 2. Сохранены 3398 ранее принятых запросов.
Все 264 запроса с solid/startsolid на всех базовых лучах остались закрыты.
На общих позициях p50 и p95 абсолютного изменения DC нулевые, максимумы
0,019767 на t1_sour, 0 на t3_stamp и 0,001651 на vjun2. Это изменение относительно
прежней интерполяции. Новый эталон прямого освещения для этого теста не считался.
Результат относится к зафиксированным маршрутам. Отсутствие отказов в каждой
точке новых дочерних ячеек не проверялось.

При дефиците дискового пространства два запуска завершились с 0xC00000FD.
Повторные запуски исходной DLL после освобождения места прошли, в том числе
загрузка трёх карт подряд. Однозначной причины аварии по этим данным установить
нельзя. В финальной сборке массив индексов выделяется при загрузке слоя вне стека.
Все 3669 сравнений лучей, весов, выбора уровня и SH совпали при включённом
и выключенном SearchCache. Финальная DLL также прошла пакетную проверку.

## Резервный поиск

`r_lightSceneGridSearchCache 1` применяется только при явно включённом
`r_lightSceneGridVisibilityFirst 1` и загруженной OC01. По умолчанию 0.
Зависимости, включая `r_lightSceneGridRecovery 1`, автоматически не включаются.

* На каждом уровне хранится набор из 64 индексов ближайшей к последнему запросу ячейки.
  Ключ включает уровень и точное начало ячейки, данные принадлежат слою.
  Повторный поиск пропускает двоичные поиски узлов. Расстояния, смещения,
  веса и видимость для каждой новой позиции вычисляются заново. На x64
  дополнительная память для девяти уровней максимум 9 × 272 = 2448 байт.
* В существующем кэше OC01 добавлен бит результата по неподвижной геометрии.
  Учитывается полное побитовое совпадение обоих концов. При замещении записи
  бит сбрасывается. В SP используется только укороченная трасса с ENTITYNUM_WORLD,
  в MP только столкновение с миром. Динамические препятствия и открытые пути
  между запросами не кэшируются. Базовая трассировка с диагностикой startsolid не менялась.

Профилирование GridProfile 2 и RecoveryAudit 4 чередует выключенный и включённый
SearchCache внутри одного запуска в порядке ABBA. VisibilityFirst и Recovery постоянно включены.
Сравнение относится к прежнему оптимизированному варианту. На t3_rift 24 NPC возле
излучателя, на t2_rancor 24 замороженных NPC с интервалом 0,01 в одной ячейке.
Плотная расстановка синтетическая, см. [методику](interiors.md). В каждом режиме
два запуска по 64 кадра на вариант, опознание 24 ID и проверка запроса на каждого актёра.
Время CPU в мс за 24 выборки освещения на кадр. Фоновая нагрузка менялась.
Сравнивать следует парные замеры внутри этой серии. Тест не измеряет FPS.

| Группа | Выкл p50 / p95 / max | Вкл p50 / p95 / max | Парная разница p5 / p50 / p95 |
|---|---|---|---|
| t2_rancor | 9,326 / 12,226 / 15,070 | 5,053 / 7,370 / 25,252 | −5,580 / −4,244 / −2,088 |
| t3_rift | 3,728 / 4,970 / 6,838 | 3,464 / 4,959 / 7,066 | −0,977 / −0,059 / +0,942 |

На t2_rancor приняты все 6144 запроса, у каждого был резервный поиск.
Парные медианы по запускам −4,264 и −4,158 мс. По объединённым медианам
экономия 45,8%. Для движущейся группы точные совпадения лучей будут реже.
На t3_rift попыток восстановления нет, парная медиана −0,059 мс при заметном шуме.
На t2_rancor максимальное время с кэшем выросло до 25,252 мс. В предыдущей
полной серии до переноса массива со стека медиана снизилась с 9,425 до 4,993 мс,
а максимум с 20,500 до 15,677 мс. Устойчивого выигрыша по максимуму нет. Для каждой строки 128 кадров на вариант
и 62 полные четвёрки. Сверены 576 пар трассировок до и после профилирования
с предыдущим выпуском при активном VisibilityFirst, различий не обнаружено.

## Воспроизведение

В чистой worktree из [предыдущего этапа](interiors.md) нужны те же переменные
окружения и Python с зависимостями rooms5. I указывает на sh-interiors/OpenJK-rend2/build.
Сборка VS 2019 x64 Release выполнялась по целям. MP только собран.
Все прогоны SP запускались через grid_runtime с SW_HIDE от создания процесса,
r_hiddenWindow 1, r_offscreenPresent 1, r_fullscreen 0, отдельным fs_homepath
и r_lightSceneGridGuard 0. OC01, Recovery, Detail, Half, Rect и ObjectDirectCampaign
включались явно. Первая проверка по одной карте и повтор в одном процессе
проводились до переноса массива со стека. Затем выполнен контроль на финальной DLL.

```powershell
$env:OPENBLAS_NUM_THREADS=1
$env:OMP_NUM_THREADS=1
& $cm -S . -B build/msvc -G "Visual Studio 16 2019" -A x64
& $cm --build build/msvc --config Release --target rend2_grid_fixture rdsp-rend2_x86_64 rd-rend2_x86_64 openjk_sp.x86_64 openjk.x86_64 jagamex86_64 --parallel 2
& build/msvc/Release/rend2_grid_fixture.exe --recovery
& build/msvc/Release/rend2_grid_fixture.exe --rect
& $py -m unittest tools.rend2.test_interiors tools.rend2.test_coverage_routes tools.rend2.test_occlusion_campaign tools.rend2.test_rect_crowd projects.relighting.test_rect_grid projects.relighting.test_half_grid projects.relighting.test_detail_grid projects.relighting.test_physical_grid projects.relighting.test_local_field projects.relighting.test_campaign_od projects.relighting.test_object_direct projects.relighting.test_motion_repair projects.relighting.test_full_grid projects.relighting.test_adaptive projects.relighting.test_adaptive_sun projects.relighting.test_sh_campaign tools.rend2.test_sun_crowd tools.rend2.test_sun_area tools.rend2.test_sun_report
& $py -m projects.relighting.detail_grid --source "$env:I/layers" --children --link-base --root $env:ROOM --fixture "$env:I/msvc/Release/rend2_grid_fixture.exe" --output build/deep --workers 1 --maps t1_sour t3_stamp vjun2
& $py -m projects.relighting.object_campaign --root $env:ROOM --source build/deep --output build/split --workers 1 --maps t1_sour t3_stamp vjun2
& $py -m projects.relighting.object_package $env:ROOM build/deep build/split build/release --patch-maps t1_sour t3_stamp vjun2
& $py -m tools.rend2.interior_replay "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" "$env:O/final/rooms5-oc01.zip" build/deep build/split "$env:I/rect" $env:V "$env:H/sp/assets" build/msvc/Release build/check --batch 1 --parents "$env:I/layers" --cache --names t1_sour t3_stamp vjun2
& $py -m tools.rend2.interior_replay "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" "$env:O/final/rooms5-oc01.zip" build/deep build/split "$env:I/rect" $env:V "$env:H/sp/assets" build/msvc/Release build/combined --batch 3 --parents "$env:I/layers" --compare build/check --names t1_sour t3_stamp vjun2
& $py -m tools.rend2.interior_replay "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" "$env:O/final/rooms5-oc01.zip" build/deep build/split "$env:I/rect" $env:V "$env:H/sp/assets" build/msvc/Release build/verified --batch 3 --parents "$env:I/layers" --cache --compare build/check --names t1_sour t3_stamp vjun2
& $py -m tools.rend2.child_report "$env:I/play" build/verified
foreach($pair in @("t3_rift control1","t2_rancor edge1","t2_rancor edge2","t3_rift control2")){
 $n,$case=$pair.Split(" ")
 & $py -m tools.rend2.interior_crowd "$env:H/sp/assets" build/msvc/Release build/finish $n $case "$env:I/release" --cache
 if($LASTEXITCODE){exit 1}
}
& $py -m tools.rend2.interior_profile build/finish control1 control2 --visibility --reference "$env:I/visible" *>build/fcontrol.txt
& $py -m tools.rend2.interior_profile build/finish edge1 edge2 --edge --visibility --reference "$env:I/visible" *>build/fedge.txt
Get-Content build/fcontrol.txt,build/fedge.txt
```

После прерываний из-за заполнения диска сборка возобновлялась по картам.
t1_sour использует копию базовых файлов, t3_stamp и vjun2 используют
`--link-base` на одном томе. Такие файлы открывать только для чтения.
В ZIP все файлы независимы. Распакованный комплект не требуется устанавливать
для тестов. Игра, её профили, сцены и прежние слои не менялись.

## Откат

Вернуть SearchCache и RecoveryAudit в 0. Для отката слоёв убрать комплект трёх карт
и вернуть согласованные SH1 и OD02 из sh-interiors, сохранив OC01. Для полного
отката кода выполнить git revert -m 1 для коммита слияния и пересобрать SP и MP.
