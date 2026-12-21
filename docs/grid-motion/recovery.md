# Восстановление поддержки адаптивной SH в узких областях

Исходный коммит afdd5ca44. Входы из [контрольного прогона](coverage.md) и [набора OC01](occlusion-34.md). Проверены 34 пары BSP и сцен rooms5, manifest SHA-256 `23b01c72eb4de7364e1b95a83b4127cfaca6d6f304cd47ece5efad6509c12599`. Повторные измерения относятся к картам, перечисленным ниже. Во всех игровых запусках только скрытый SP с SW_HIDE с момента запуска, r_hiddenWindow 1, r_offscreenPresent 1, r_fullscreen 0, r_lightSceneGridGuard 0 и отдельные fs_homepath. MP только собран.

## Причины

В [предыдущей проверке](coverage-maps.csv) было 36 отказов в свободных точках запасных маршрутов. Это 12 коротких отрезков, на каждом два положения и повтор первого. Плюс четыре отдельные точки yavin1 из 1024 при seed 981402.

* В t1_rail и t2_rancor видимые углы имели суммарный трёхлинейный вес 0,2491 и 0,2173 соответственно. У трёх запросов yavin1 из независимой выборки вес на шаге 1 находился в диапазоне 0,032–0,126. Вес уменьшается при приближении к перекрытой грани даже при наличии близких видимых узлов.
* У трёх остальных групп запасных маршрутов и последней независимой позиции не видно углов ячейки. Например, на yavin1 расстояния до двух поверхностей по оси Y в запасной пробе равны примерно 0,94 и 0,20 единицы. Восемь углов с шагом 8 и соседние узлы пропускают прослойку. При шаге 4 внутри неё появляется плоскость узлов.
* В t3_stamp статическая офлайн-проверка видит четыре верхних угла, в игре совместная проверка OC01 и коллизии не пропускает ни одного луча к углам. Это объясняет, почему проверка только слабой поддержки в статической сцене недостаточна.

## Изменения и границы применимости

1. В генераторе `--interiors N` проверяет центр каждой свободной основной ячейки шага 8 по фактическим положениям узлов, коллизии и треугольникам. При менее чем N видимых углах добавляется полный блок 2×2×2 шага 4 с общей защитной окрестностью. Приоритет задают число видимых углов и координаты. Лимит 64 МиБ и 90 000 узлов с дополнительным ограничением OD02. Сохранены более глубокие уровни. N=2 соответствует четверти веса в центре. Для t3_stamp вручную выбран более консервативный профиль N=5, требующий большинства. Он распространяется на всю имеющуюся область уточнения карты. Все добавленные коэффициенты рассчитаны из сцены.
2. Новый latched cvar `r_lightSceneGridRecovery` по умолчанию 0. При 1 и загруженном OC01 после отказа всех уровней рендерер проходит доступные адаптивные уровни от самого мелкого до шага 8. Для каждой такой ячейки выполняется до 64 поисков в отсортированном массиве дополнительных узлов. Проверяется фактическая дистанция d до смещённого узла. При d < 2h вес равен (1 − d²/(4h²))². Вклад разрешён только при успешной обычной трассировке видимости. При сумме весов от 0,25 используется нормированное среднее. Здесь сумма измеряет массу радиального ядра и может превышать 1. Она отличается по смыслу от трёхлинейной поддержки. Для единственного источника поддержки допускается также защитное кольцо. Повторно используются пути SH, солнца, прямоугольного источника и ObjectDirect. Если данных нет, остаётся прежний отказ. Для ранее успешного запроса поиск не выполняется. Нет выделений памяти на запрос.
3. На пути поиска нет имён карт или координат маршрутов. В старых экспериментах были пилотные координаты и [коррекция по измерениям](physical-grid.md). Текущие слои наследуют границы прежних областей. Карты, профиль и область замеров выбирались вручную. Офлайн-reader в этом опыте проверяет штатную интерполяцию слоёв. Дополнительный поиск тестируется нативно и в игре.

## Измерения

В основной сверке все координаты шести карт сохранены, включая запасные сегменты. Имена пяти карт с отказами и t3_byss как парный контроль расширенного поиска. Проверены порядок, совпадение признака solid, повторяемость SH и остатка при возврате, отсутствие потери поддержки. [Разбивка по картам](recovery-results.csv). В колонке kernel указано число ответов, для которых потребовался поиск по соседним ячейкам. changed учитывает ранее поддержанные запросы с изменением DC больше 0,000001.

В первой версии дополнительные ячейки участвовали и в обычной интерполяции. На t3_stamp изменилось 72 ранее принятых значения, средняя абсолютная ошибка на них выросла с 0,003369 до 0,003731. Поэтому при включённом поиске и отдельном пятом уровне с меткой interiors рендерер сохраняет прежнюю интерполяцию четырёх уровней и обращается к пятому только после их отказа. На картах с уже существующими глубокими уровнями новые ячейки входят в их обычную иерархию.

На финальной сборке из 6330 запросов 345 находятся в препятствиях, все ожидаемо отклонены. Остальные 5985 приняты, включая все прежние 36 отказов. Поиск в движке восстановил 18 запросов (по 9 на t1_rail и t2_rancor), запечённые узлы ещё 18 (3 на academy6, 9 на t3_stamp, 6 на yavin1). Для каждого из 36 прямой расчёт и игровой DC равны нулю. Это проверка покрытия тёмных полостей. Она не доказывает точность в произвольной освещённой области. В том числе не проверена непрерывность пересечения порога поддержки для яркого источника.

Потерь поддержки нет. На t3_stamp и academy6 максимальное изменение прежних DC равно нулю. На yavin1 изменились девять ранее принятых запросов, средняя ошибка на них снизилась с 0,002269 до 0,002245. Прямой расчёт делался на первом проходе. В финальной сверке для восстановленных запросов и yavin1 получены те же значения. Выбранные по коллизии свободные маршруты дали 432 из 432 ответов с уточнением.

На t3_stamp выполнена также отдельная проверка вокруг двух изначально заблокированных отрезков. Взяты 26 направлений решётки, смещения по осям 0,5, 1, 2, 4, 8, 16 и 32. Выбор только по коллизии, затем по расстоянию. Из 1098 запросов 1017 внутри препятствий. Остальные 81 приняты. Для индексов 8 и 22 ближайшие проверенные свободные отрезки находятся в 32 и 16 единицах, соответственно на шагах 64 и 8. Прежде поиск только по основным ячейкам давал 178,348 и 16. Это дискретная проверка концов и возврата, она не измеряет минимальный выход из препятствия для капсулы игрока.

### Независимая выборка yavin1 в SP

Группы по 512. Средняя абсолютная ошибка DC и p95 по общей поддержке. Сравнение прежней пары SH1/OD02 с выключенным поиском и новой с включённым. Для этого теста использован промежуточный архив двух карт с идентичными финальным хешами yavin1. Последующее изменение резервного режима касается только слоёв глубины 5, на yavin1 глубина 7.

| Seed и область | Принято до → после | MAE до → после | p95 до → после |
|---|---|---|---|
| 981402, шаг 1 | 509 → 512 | 0,000315 → 0,000315 | 0,001613 → 0,001613 |
| 981402, шаг 8 | 511 → 512 | 0,002513 → 0,002519 | 0,007013 → 0,007121 |
| 721946, шаг 1 | 512 → 512 | 0,000296 → 0,000296 | 0,001565 → 0,001565 |
| 721946, шаг 8 | 512 → 512 | 0,002386 → 0,002386 | 0,006865 → 0,006865 |

На старой выборке три отказа устраняются одним поиском, четвёртый требует запечённых узлов. Для всех четырёх прямой и восстановленный DC равны 0. На общих позициях максимальный рост ошибки старой выборки 0,0027253. В обеих выборках потерь и роста более 0,025 нет. Новая выборка целиком поддерживалась уже до изменения. Она позволяет проверить регрессии, но не даёт новой оценки доли устраняемых отказов.

### Стоимость

84 теста Python, нативные --rect и --recovery. Нативная сверка при генерации 1989 проб, максимальное расхождение SH 3,29×10⁻⁷. Запечка SH1 по картам заняла 63,20, 80,21 и 177,21 с для academy6, t3_stamp и yavin1 соответственно. OD02 15,56, 16,83 и 19,94 с. Добавлено 237, 2880 и 373 узла.

На t3_rift 24 NPC возле прямоугольного излучателя. В финальной серии d3, c3, c4, d4 буква d означает включённый поиск, c выключенный. По 256 полных кадров на режим, 12 актёров на шаге 1 и 12 на 0,5. Максимальная разница с CPU на контрольных пробах 5,26×10⁻⁷.

| Показатель, p50 / p95 / max | Выкл. | Вкл. |
|---|---|---|
| CPU на NPC, мкс | 137,15 / 226,9 / 305,1 | 154,45 / 227,89 / 2361,5 |
| CPU на 24 NPC, мс | 3,138 / 5,096 / 5,747 | 3,535 / 5,134 / 7,343 |
| CPU всей сетки, мс | 4,724 / 7,385 / 8,392 | 5,409 / 7,434 / 9,517 |
| Main View, мс | 4,101 / 4,740 / 5,012 | 4,459 / 5,040 / 8,152 |

Медиана группы выше на 0,398 мс (12,7%), p95 на 0,037 мс. Медианы отдельных запусков в порядке выполнения 3,300, 3,051, 3,232 и 3,788 мс. В первом прогоне на фоне других работ медианы выключенного и включённого режима 4,892 и 5,055 мс. Разброс велик. В трассировках актёров до и после профилирования не зафиксирован GridRecovery, основная интерполяция там уже работает. Приписывать всю разницу стоимости дополнительных лучей нельзя. Этот тест не измеряет худший случай с одновременным отказом у 24 NPC. На восстановленных маршрутах t1_rail поиск дал 22 дополнительных луча по медиане, максимум 25, на t2_rancor 32.

## Поставка

[Состав, версии входных областей, SHA-256 SH1 и OD02, размеры и время](recovery-layers.csv). Архив `build/release/interiors-object-direct.zip` размером 117 336 171 байт, SHA-256 `7b94acbf67f2cfce73d774232ffb0bd73a0af85f976e90346fe6f79b818b4338`. Накладывается поверх исходного комплекта с OC01, заменяет предыдущую поставку yavin1. Состав остальных карт не менялся. ZIP содержит временные метки файлов, для сравнения повторных сборок использовать хеши самих слоёв.

Форматы v1/v2 и SH1/OD02/OC01 без изменений. Для применения нужны существующие зависимости адаптивной сетки, включая r_lightSceneGridDetail 1 и r_lightSceneGridOcclusion 1. Включить r_lightSceneGridRecovery 1 отдельно. Установка в игру и изменение профилей не выполнялись. Для отката выключить cvar, убрать новый архив, вернуть предыдущую пару yavin1 и перезапустить рендерер. Выключение только cvar оставляет новые офлайн-узлы.

## Воспроизведение

PowerShell из отдельной worktree, пустой build на том же томе NTFS. Переменные из [предыдущего отчёта](coverage.md), V указывает на build из sh-valid, cm на cmake.exe. В повторной сборке запустить каждую команду после успешного завершения предыдущей.

```powershell
& $cm -S . -B build/msvc -G "Visual Studio 16 2019" -A x64
& $cm --build build/msvc --config Release --target rend2_grid_fixture rdsp-rend2_x86_64 rd-rend2_x86_64 openjk_sp.x86_64 openjk.x86_64 --parallel 4
Copy-Item "$env:O/msvc/Release/jagamex86_64.dll" build/msvc/Release
& build/msvc/Release/rend2_grid_fixture.exe --rect
& build/msvc/Release/rend2_grid_fixture.exe --recovery
& $py -m unittest tools.rend2.test_coverage_routes tools.rend2.test_occlusion_campaign tools.rend2.test_rect_crowd projects.relighting.test_rect_grid projects.relighting.test_half_grid projects.relighting.test_detail_grid projects.relighting.test_physical_grid projects.relighting.test_local_field projects.relighting.test_campaign_od projects.relighting.test_object_direct projects.relighting.test_motion_repair projects.relighting.test_full_grid projects.relighting.test_adaptive projects.relighting.test_adaptive_sun projects.relighting.test_sh_campaign tools.rend2.test_sun_crowd tools.rend2.test_sun_area tools.rend2.test_sun_report
& $py -m projects.relighting.detail_grid --source "$env:P/physical" --interiors 2 --root $env:ROOM --fixture build/msvc/Release/rend2_grid_fixture.exe --output build/interior --workers 2 --maps academy6
& $py -m projects.relighting.detail_grid --source "$env:V/covered" --interiors 2 --root $env:ROOM --fixture build/msvc/Release/rend2_grid_fixture.exe --output build/interior --workers 1 --maps yavin1
& $py -m projects.relighting.detail_grid --source "$env:P/physical" --interiors 5 --root $env:ROOM --fixture build/msvc/Release/rend2_grid_fixture.exe --output build/side --workers 2 --maps t3_stamp
& $py -m projects.relighting.object_campaign --root $env:ROOM --source build/interior --output build/split --workers 2 --maps academy6 yavin1
& $py -m projects.relighting.object_package $env:ROOM build/interior build/split build/pair --patch-maps academy6 yavin1
& $py -m projects.relighting.object_campaign --root $env:ROOM --source build/side --output build/split --workers 1 --maps t3_stamp
New-Item -ItemType Directory -Force build/assembled/maps|Out-Null
foreach ($n in 'academy6','t3_stamp','yavin1'){
 $dir=if($n -eq 't3_stamp'){'build/side'}else{'build/interior'}
 Copy-Item "$dir/$n" build/assembled -Recurse
 Copy-Item "$dir/maps/$n" build/assembled/maps -Recurse
 Copy-Item "$dir/maps/$n.lightscene.json" build/assembled/maps
}
& $py -m projects.relighting.object_package $env:ROOM build/assembled build/split build/release --patch-maps academy6 t3_stamp yavin1
& $py -m tools.rend2.occlusion_campaign "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" "$env:O/final/rooms5-oc01.zip" "$env:H/sp/assets" build/msvc/Release build/retest --coverage build/release/interiors-object-direct.zip --recovery --neighbors 26 --names t3_byss t3_stamp
if($LASTEXITCODE){exit 1}
& $py -m tools.rend2.occlusion_campaign "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" "$env:O/final/rooms5-oc01.zip" "$env:H/sp/assets" build/msvc/Release build/retest --coverage build/release/interiors-object-direct.zip --recovery --batch 5 --names academy6 t1_rail t2_rancor yavin1
& $py -m tools.rend2.recovery_report $env:V build/retest build/result.csv
& $py -m tools.rend2.recovery_direct $env:ROOM "$env:P/physical" "$env:S/release/rooms5-object-direct.zip" $env:V build/retest
& $py -m tools.rend2.recovery_local "$env:S/release/rooms5-object-direct.zip" "$env:O/final/rooms5-oc01.zip" build/release/interiors-object-direct.zip "$env:H/sp/assets" build/msvc/Release "$env:V/near" build/close t3_stamp
& $py -m projects.relighting.coverage_audit $env:ROOM "$env:P/physical" "$env:V/covered" yavin1 --seed 721946 --output build/fresh.npy
& $py -m tools.rend2.coverage_holdout "$env:S/release/rooms5-object-direct.zip" "$env:O/final/rooms5-oc01.zip" build/pair/interiors-object-direct.zip "$env:H/sp/assets" build/msvc/Release "$env:V/hold.npy" build/verified yavin1 --recovery --previous "$env:V/final/yavin1-object-direct.zip"
& $py -m tools.rend2.coverage_holdout "$env:S/release/rooms5-object-direct.zip" "$env:O/final/rooms5-oc01.zip" build/pair/interiors-object-direct.zip "$env:H/sp/assets" build/msvc/Release build/fresh.npy build/new yavin1 --recovery --previous "$env:V/final/yavin1-object-direct.zip"
& $py -m tools.rend2.rect_crowd $env:H $env:R "$env:O/oc" build/msvc/Release build/crowd d3 c3 c4 d4 *>build/crowd2.log
if($LASTEXITCODE){Get-Content build/crowd2.log -Tail 9;exit 1}
& $py -m tools.rend2.rect_crowd_report build/crowd $env:R d3 c3 c4 d4
```
