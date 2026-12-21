# Доступность маршрутов и покрытие yavin1

Исходный коммит 2e8442f52, входы и 2448 исходных запросов из [проверки OC01](occlusion-34.md). Сверены manifest rooms5, 34 авторские сцены и BSP. Авторские данные, исходные PK3, установка и чужие сборки не изменялись. Изменены офлайн-генератор и инструменты проверки. Движок, форматы данных и значения cvar не менялись.

## Разбор 69 отказов

[Исходные и проверочные позиции](coverage-controls.csv) сохраняют идентичность старых проб. Индекс отсчитывается от нуля в пределах карты. Показаны шаг и вес фактически принятого уровня. Ноль веса при отказе означает, что ни один уровень не прошёл минимальный порог.

* 66 запросов — 22 отрезка с повтором первой точки. Все базовые трассы указывают на startsolid или allsolid. Из них 51 совпадает с проверкой статических объёмов BSP. В остальных 15 игровой журнал указывает на сущности карты. Для таких координат невозможно однозначно выбрать сторону препятствия. Они остаются отрицательным контролем, проверяется отсутствие выдачи SH.
* На yavin1 обе позиции одного отрезка находятся в свободном объёме. На шаге 8 видны только два из восьми соседей. Исходная поддержка 0,192688 и 0,206787 ниже 0,25. Родительские уровни не дали поддержки. Порог и запрет прохождения через поверхность сохранены.

## Исправление

Новый параметр запечки `detail_grid --coverage` применим к физическому SH1 с четырьмя уровнями. Для каждой основной ячейки шага 8 проверяются восемь внутренних положений на долях 3/8 и 5/8 по каждой оси. Пакетная трассировка к фактическим положениям узлов отбирает случаи недостаточной поддержки по треугольникам и отсутствующим узлам. Затем независимый reader проверяет объёмы, стили и возможность использовать родительский уровень. Первый проход не выявляет все возможные отказы, например препятствие только в коллизионной модели. Игровые маршруты, их оценки и независимая выборка в генератор не передаются.

Найдено 57 случаев в 13 из 3444 ячеек yavin1. Приоритет определяется числом отказов, при равенстве координатами ячейки. В пределах лимита 64 МиБ и 90 000 узлов резервируется полный блок с защитным кольцом и общими узлами. Построены 104, 832 и 6656 основных ячеек шагов 4, 2 и 1. Всего 42 964 дополнительных узла вместо 30 800. Пересобран парный OD02 для солнца. Повторная запечка дала идентичный SH1. Нативная сверка 916 проб, максимум расхождения SH 2,91e-7. Генерация SH1 76,14 с, OD02 6,98 с. SH1 22 925 886 байт, OD02 120 304 928 байт.

В игровом аудите координаты исходных отрезков строятся по прежнему архиву независимо от нового уровня. Для каждого берутся также до восьми ближайших основных ячеек, полученный набор объединяется без повторений. Если на исходном отрезке есть startsolid/allsolid, выбирается ближайший свободный отрезок из этого набора без переиспользования. При выборе не учитываются цвет, величина поддержки и факт получения освещения. Изначальные подходящие позиции не заменяются даже при отказе сетки. Доступность проверена в двух концах короткого смещения и при возврате. Это тест точек освещения, а не проходимости капсулы игрока по пути между ними.

## Игровая сверка

[Сводка по 34 картам](coverage-maps.csv). Скрытый SP из sh-oc34, SW_HIDE с момента запуска, отдельные fs_homepath, r_hiddenWindow 1, r_offscreenPresent 1, r_fullscreen 0, r_lightSceneGridGuard 0. Прошли 83 теста Python.

На прежних координатах принято 2382 из 2448, ранее 2379. Потерь нет. Три запроса yavin1 получили вес 1 на шаге 1, DC равен нулю и совпадает с прямым расчётом. Остальные 66 ожидаемо отклонены внутри препятствий. С заменой 22 отрезков принято 2448 из 2448, все с активным уточнением.

На t3_byss и t3_stamp из-за больших расстояний поиск расширен до 26 ближайших основных ячеек. В итоговых CSV для этих двух карт использован расширенный прогон. Максимальное смещение на t3_byss составило 16 единиц. На t3_stamp один отрезок пришлось перенести на 178,348 единицы. Это отдельная проверка свободной позиции, она не подтверждает освещение вблизи исходной. В эксперименте с поиском также в защитном кольце на t3_byss ближайший свободный отрезок в 8 единицах не получил поддержки во всех трёх пробах. Этот эксперимент не входит в CSV основных ячеек.

С учётом резервных позиций проверено 23 766 запросов, принято 22 914, внутри препятствий 816. Среди резервных запросов вне препятствий остались 36 отказов на 12 отрезках (academy6 — 3, t1_rail — 9, t2_rancor — 9, t3_stamp — 9, yavin1 — 6). Полное покрытие произвольной точки не гарантировано.

## Независимая выборка

Seed 981402, 512 случайных позиций внутри новых ячеек шага 1 и ещё 512 по исходным ячейкам шага 8. Позиции проверяются на уровне BSP, без критерия по освещению. Ошибка — абсолютная ошибка DC относительно прямого расчёта той же сцены. Сравнение ошибки проводится по общей поддержке. Появившиеся значения учитываются в покрытии.

| CPU | Поддержка до → после | Средняя ошибка до → после | p95 до → после |
|---|---|---|---|
| Уточнённая область | 419 → 509 | 0,001796 → 0,000377 | 0,005312 → 0,001745 |
| Основные ячейки | 511 → 511 | 0,002367 → 0,002374 | 0,006704 → 0,006751 |

Потерь поддержки и увеличений абсолютной ошибки больше 0,025 не обнаружено. В группе шага 8 зафиксировано небольшое увеличение средней ошибки. У четырёх проб поддержки всё ещё недостаточно. В трёх случаях у самой поверхности видны четыре угла, но на шаге 1 их суммарный вес 0,032–0,126. В четвёртом нет ни одного видимого угла шага 8. Эти случаи не использованы для изменения разбиения.

Повтор тех же координат в SP до и после дал те же числа поддержки, без потерь и ухудшений свыше 0,025.

| SP | Средняя ошибка до → после | p95 до → после |
|---|---|---|
| Уточнённая область | 0,001779 → 0,000382 | 0,005164 → 0,001745 |
| Основные ячейки | 0,002507 → 0,002513 | 0,006958 → 0,007013 |

## Поставка и откат

Архив build/final/yavin1-object-direct.zip содержит согласованный комплект одной карты и квитанции. Применить его карты поверх прежнего комплекта кампании, сохранив отдельный слой OC01. Необходим прежний путь уточнения с r_lightSceneGridDetail 1. Автоматического включения зависимостей нет. Для отката убрать наложение yavin1, восстановив исходные SH1 и OD02 вместе. Остальные 33 карты используют прежние слои.

| Вход или результат | SHA-256 |
|---|---|
| manifest rooms5 | 23b01c72eb4de7364e1b95a83b4127cfaca6d6f304cd47ece5efad6509c12599 |
| SH1 до | 788dca382643c4b1eb9c853fbf757095acc22e9dcc2b99465727e797e00c4b93 |
| Настройки | deee74f96f27e952028bb0a4e26541f4059df3fa5547183475c279815cf20109 |
| SH1 | 97bb3c46135b6987cee23529f813a696cc055ab8ae6db208607ce3d73f175db9 |
| OD02 | 7fb07b3aa370fcf6727788ff5e3d72db8d704087b5e23446c264c804195dbc3e |
| ZIP 63 429 558 байт | 2f9157b085520e3651b3d77ce4ed5e2c62e98f5b229196dd3d7cbccfd1c87c43 |

## Воспроизведение

PowerShell в отдельном build на одном NTFS-томе с комплектами. Переменные P, O, S, R и H указывают на каталоги build из sh-physical, sh-oc34, sh-support, sh-rect и sh-half. ROOM указывает на rooms5, py на Python с зависимостями запечки. Для проверки воспроизводимости повторить первую команду с выходом build/repro.

```powershell
& $py -m projects.relighting.detail_grid --source "$env:P/physical" --coverage --root $env:ROOM --fixture "$env:O/msvc/Release/rend2_grid_fixture.exe" --output build/covered --workers 1 --maps yavin1 *>build/covered.log
& $py -m projects.relighting.object_campaign --root $env:ROOM --source build/covered --output build/split --workers 1 --maps yavin1 *>build/od.log;if($LASTEXITCODE){Get-Content build/od.log -Tail 10;exit 1}
& $py -m projects.relighting.object_package $env:ROOM build/covered build/split build/final --map-name yavin1 *>build/package.log;Get-Content build/package.log -Tail 7
& $py -m projects.relighting.coverage_audit $env:ROOM "$env:P/physical" build/covered yavin1 --seed 981402 --output build/hold.npy *>build/audit2.log
& $py -m unittest tools.rend2.test_coverage_routes tools.rend2.test_occlusion_campaign tools.rend2.test_rect_crowd projects.relighting.test_rect_grid projects.relighting.test_half_grid projects.relighting.test_detail_grid projects.relighting.test_physical_grid projects.relighting.test_local_field projects.relighting.test_campaign_od projects.relighting.test_object_direct projects.relighting.test_motion_repair projects.relighting.test_full_grid projects.relighting.test_adaptive projects.relighting.test_adaptive_sun projects.relighting.test_sh_campaign tools.rend2.test_sun_crowd tools.rend2.test_sun_area tools.rend2.test_sun_report
$names=@((Get-Content "$env:ROOM/manifest.json" -Raw|ConvertFrom-Json).PSObject.Properties.Name|Where-Object {$_ -ne "yavin1" -and !(Test-Path "build/play/$_.json")}|Sort-Object);& $py -m tools.rend2.occlusion_campaign "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" "$env:O/final/rooms5-oc01.zip" "$env:H/sp/assets" "$env:O/msvc/Release" build/play --coverage build/final/yavin1-object-direct.zip --batch 5 --names $names *>build/game.log;Get-Content build/game.log -Tail 10
& $py -m tools.rend2.occlusion_campaign "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" "$env:O/final/rooms5-oc01.zip" "$env:H/sp/assets" "$env:O/msvc/Release" build/play --coverage build/final/yavin1-object-direct.zip --batch 5 --names yavin1
& $py -m tools.rend2.coverage_holdout "$env:S/release/rooms5-object-direct.zip" "$env:O/final/rooms5-oc01.zip" build/final/yavin1-object-direct.zip "$env:H/sp/assets" "$env:O/msvc/Release" build/hold.npy build/holdout yavin1 *>build/hold.log;Get-Content build/hold.log -Tail 10
& $py -m tools.rend2.occlusion_campaign "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" "$env:O/final/rooms5-oc01.zip" "$env:H/sp/assets" "$env:O/msvc/Release" build/near --coverage build/final/yavin1-object-direct.zip --batch 5 --neighbors 26 --names t3_byss t3_stamp *>build/near.log;Get-Content build/near.log -Tail 8
& $py -m tools.rend2.coverage_report "$env:O/play" build/play "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" build/session-controls.csv --local build/near --maps build/session-maps.csv
```
