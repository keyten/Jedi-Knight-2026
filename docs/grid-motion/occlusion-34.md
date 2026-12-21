# OC01 для 34 карт и стоимость проверки видимости

Исходный коммит 161f434b0. Продолжение [проверки t3_rift](occlusion-rift.md).
[По каждой карте](occlusion-34.csv) приведены SHA-256 BSP, сцены и OC01, размеры, треугольники, число узлов BVH, минимальный использованный шаг и результаты игровых запросов.

## Изменения рендерера

Проверка SV_Trace в SP и CM_BoxTrace в MP осталась на каждом луче. Если дверь или другая коллизия закрыла путь, решение принимается до обращения к статической геометрии.

* Для повторного открытого отрезка достаточно проверить точное совпадение шести float32 координат. Хеш выбирает одну из 8192 записей, совпадение ключа проверяется побайтно. Коллизия хешей вытесняет предыдущую запись. Кеш хранит только ответ пересечения с OC01 и живёт вместе с конкретной загруженной геометрией. В x64 Release полезный объём 224 КиБ.
* Для движущегося приёмника и отрезков с разницей координат до 16 по каждой оси дерево выдаёт консервативный список треугольников. Приёмник может отклониться до 16 от центра списка. Обе точки и весь отрезок остаются в кубе радиуса 32 по каждой оси. Для каждого отрезка проводится точная проверка пересечений. При выходе приёмника из области список перестраивается. Если кандидатов больше 32 или отрезок длиннее лимита по любой оси, используется полный обход BVH. Список занимает менее 0,5 КиБ, выделений памяти на запрос нет.

Новая логика действует только на ранее введённом пути `r_lightSceneGridOcclusion 1`. По умолчанию 0. Формат OC01 и проверки целостности не менялись. Сетка без слоя и путь без LightScene сохраняют прежнее поведение. Включать зависимости необходимо вручную. Для отката вернуть `r_lightSceneGridOcclusion 0` и перезапустить рендерер. Для отката только оптимизации можно собрать предыдущую версию рендерера с теми же OC01.

## Генерация и поставка

Сверены 34 авторские сцены rooms5 и BSP с manifest. Архив build/final/rooms5-oc01.zip содержит только maps/<карта>/lighting/grid.oc1 и receipts/occlusion.json. Его каталог maps дополняет согласованный комплект SH1/OD02, для t3_rift использовано [обновление с RX01](rect-rift.md). Установка не выполнялась. Все CRC и хеши слоёв проверены. OC01 для t3_rift воспроизведён побайтно.

| Показатель | Значение |
|---|---|
| Всего треугольников | 1 607 595 |
| Слои без сжатия | 57 877 908 байт |
| Архив | 9 784 316 байт |
| Минимум / максимум | 15 252 байта t1_inter / 4 745 400 байт t2_rancor |
| Сумма времени карт с упаковкой | 80,37 с, без общей проверки входа и перечитывания архива |
| SHA-256 manifest | 23b01c72eb4de7364e1b95a83b4127cfaca6d6f304cd47ece5efad6509c12599 |
| SHA-256 исходного архива кампании | 8fb64aa5359ac167eba3ba56e23231682a8dbc571edce25035f3f4aa14fe2223 |
| SHA-256 ZIP t3_rift с RX01 | 767ac805744624d0d336aa0d3c82206ccbf0c4a32e35fac8b58df80ee016bc2d |
| SHA-256 ZIP OC01 | 73e2c87619be2270c9b8d0dc302eefed2a823364b627e1e1cb5b5bfa262dcdaa |

## Игровая проверка

Собраны SP и MP x64 Release. Запускался только SP в SW_HIDE с создания процесса, r_hiddenWindow 1, r_offscreenPresent 1, r_fullscreen 0, r_lightSceneGridGuard 0, отдельные fs_homepath. Использована копия неизменённой jagamex86_64.dll предыдущей проверки. Архивы подключались для чтения через временные NTFS-ссылки в приватном профиле. Исходные PK3 и установленные файлы не менялись.

Все 34 карты загрузили OC01 с ожидаемым числом треугольников, адаптивный SH1 и ObjectDirect OD02. На t3_rift подтверждён RX01. На карте равномерно по списку самых мелких основных ячеек выбрано 24 ячейки. В каждой вызван r_lightSceneInfo в исходном положении, со смещением 0,03 шага по X и повторно в исходном положении. Запросы включают геометрически непригодные позиции. Это проверка маршрута вычисления, а не оценка абсолютной ошибки освещения всей карты.

* Из 2448 запросов принято 2379, все с уточнением. На каждой карте приняты и исходные, и смещённые пробы. Все 816 пар при возврате совпали по трассам, выбранному уровню, поддержке и напечатанным коэффициентам SH9 RGB и остатка, включая одинаковые отказы.
* У 66 отклонённых запросов все трассы базовых соседей начинаются в solid или проходят целиком внутри него. Остальные 3 запроса относятся к одной ячейке yavin1. У первой позиции (−220,72 / −4716,24 / 724,24) поддержка на шаге 8 составляет 0,192688 при минимуме 0,25. Штатный отказ сохранён. Пробы не отбрасывались из статистики.
* Нативный тест на 34 наборах треугольников проверил 767 088 отрезков с изменением позиции и повтором каждого запроса. Из них 530 302 пересекают геометрию. Оба ответа каждого запроса совпали с исходным обходом BVH, в том числе для длин 16 и 16,001. Для исходного full replay без слоя результат не изменился. Пройдены 80 Python-тестов и нативные тесты --rect и edge.

## Стоимость для 24 NPC

Восемь запусков с теми же позициями и настройками, что [в предыдущем отчёте](occlusion-rift.md). В отдельном тестовом профиле используются 24 замороженных NPC с моделью stormtrooper, классом CLASS_REMOTE и нулевой шириной коллизии. Это плотная синтетическая нагрузка без боя. Вариант old использует прежний рендерер 161f434b0, оба слоя активны. B — новая сборка только с RX01, A — только с OC01, C — с обоими слоями. Порядок old B A C C A B old, OD02 включён везде. До и после каждого участка три кадра с трассировкой. Сами замеры выполнялись без неё, профилирование по идентификаторам Ghoul2 через r_lightSceneGridProfile 2.

Для каждого варианта получено по 256 полных кадров, 6144 запроса NPC. Все 24 идентификатора стабильны, у 12 выбран шаг 1, у 12 — 0,5. При RX01 у каждого gain выше 0,99. При включённых OC01 и RX01 сигнатуры всех 547 контрольных запросов и 144 трасс NPC в каждом запуске совпали у старой и новой версии. Максимум абсолютного расхождения DC с CPU 5,26e-7. В варианте B повторились ожидаемые семь расхождений.

p50 / p95 / max в мс, кроме строки одного NPC.

| Измерение | old | B | A | C |
|---|---:|---:|---:|---:|
| CPU на NPC, мкс | 169,6 / 242,8 / 587,2 | 99,8 / 188,3 / 572,5 | 105,5 / 210,8 / 571,9 | 113,1 / 234,4 / 1454,8 |
| CPU на 24 NPC | 4,123 / 5,022 / 7,356 | 2,494 / 4,264 / 4,669 | 2,619 / 4,809 / 5,216 | 2,891 / 5,367 / 7,396 |
| CPU всей сетки | 5,512 / 6,690 / 9,384 | 4,045 / 6,460 / 7,546 | 4,080 / 7,036 / 8,478 | 4,421 / 7,737 / 10,230 |
| GPU Main View | 4,201 / 4,673 / 4,873 | 4,145 / 4,717 / 4,956 | 4,069 / 4,890 / 65,595 | 4,226 / 5,230 / 19,502 |

Медиана группы C относительно old снизилась на 29,9%, всей сетки на 19,8%. p95 группы вырос на 0,345 мс. В отдельных запусках медианы группы old составили 3,854 и 4,480 мс, C — 2,210 и 4,222 мс. Во время серии машина использовалась и другими задачами. Данные не позволяют обещать улучшение каждого кадра.

Из-за разброса проведена отдельная серия old C C old с теми же условиями. На 256 кадрах каждой версии p50 / p95 / max CPU группы составили 4,469 / 7,905 / 9,842 мс и 2,579 / 4,360 / 4,685 мс соответственно. В обеих сериях вместе, без смешивания с A и B, на каждую версию пришлось 512 кадров и 12 288 запросов NPC.

| CPU, мс | Прежняя версия p50 / p95 / max | Новая версия p50 / p95 / max |
|---|---:|---:|
| 24 NPC | 4,202 / 7,528 / 9,842 | 2,595 / 4,946 / 7,396 |
| Вся сетка | 5,596 / 9,648 / 12,371 | 3,961 / 7,205 / 10,230 |

По объединённой выборке медиана группы снизилась на 38,2%. Измерялось время CPU внутри освещения, без вывода о росте FPS. Сохранялись редкие выбросы, в том числе пик GPU Main View 64,237 мс на новой версии.

Отдельная проверка движения изолирует статическую часть. Взяты 1313 отрезков GridRay и RefineRay первого кадра прошлой трассы (координаты округлены игровым логом). На каждом из 264 шагов начала сдвигаются на 1/2048 единицы по X. Концы остаются фиксированными. Исходный обход BVH и новая функция проверяются на одинаковых входах в чередующемся порядке. Каждое решение совпало. После восьми разогревочных проходов получено p50 / p95 / max 1,996 / 3,500 / 3,905 мс для исходной функции и 0,951 / 1,672 / 1,877 мс для новой. Снижение медианы на 52,4% относится только к геометрическому тесту, без SV_Trace, пересчёта весов и отрисовки.

## Повторение

PowerShell из корня новой worktree, пустые выходные каталоги. ROOM указывает на rooms5, S, R, Q и H на каталоги build в sh-support, sh-rect, sh-rect24 и sh-half. Архивы и тестовый build для подключения NTFS-ссылок должны быть на одном томе. py — Python с зависимостями запечки.

```powershell
cmake -S . -B build/msvc -G 'Visual Studio 16 2019' -A x64
cmake --build build/msvc --config Release --target rend2_grid_fixture rdsp-rend2_x86_64 rd-rend2_x86_64 openjk_sp.x86_64 openjk.x86_64 --parallel 2
Copy-Item "$env:Q/msvc/Release/jagamex86_64.dll" build/msvc/Release
& $py -m unittest tools.rend2.test_occlusion_campaign tools.rend2.test_rect_crowd projects.relighting.test_rect_grid projects.relighting.test_half_grid projects.relighting.test_detail_grid projects.relighting.test_physical_grid projects.relighting.test_local_field projects.relighting.test_campaign_od projects.relighting.test_object_direct projects.relighting.test_motion_repair projects.relighting.test_full_grid projects.relighting.test_adaptive projects.relighting.test_adaptive_sun projects.relighting.test_sh_campaign tools.rend2.test_sun_crowd tools.rend2.test_sun_area tools.rend2.test_sun_report
& build/msvc/Release/rend2_grid_fixture.exe --rect
& $py -m projects.relighting.occlusion_campaign $env:ROOM build/final/rooms5-oc01.zip
& $py -m projects.relighting.occlusion_campaign $env:ROOM build/final/rooms5-oc01.zip --check-only build/msvc/Release/rend2_grid_fixture.exe
& $py -m tools.rend2.occlusion_campaign "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" build/final/rooms5-oc01.zip "$env:H/sp/assets" build/msvc/Release build/play --names academy1 t3_rift
$remaining = (Get-Content "$env:ROOM/manifest.json" -Raw | ConvertFrom-Json).PSObject.Properties.Name | Where-Object { $_ -notin 'academy1','t3_rift' } | Sort-Object
& $py -m tools.rend2.occlusion_campaign "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" build/final/rooms5-oc01.zip "$env:H/sp/assets" build/msvc/Release build/play --batch 6 --names $remaining
& $py -m tools.rend2.occlusion_report build/play build/occlusion-34.csv
& $py -m projects.relighting.grid_occlusion $env:ROOM t3_rift build/oc
$env:OC=(Resolve-Path build/oc)
foreach($case in "cold1","b1","a1","c1","c2","a2","b2","cold2"){
 $bin=if($case.StartsWith("cold")){"$env:Q/msvc/Release"}else{"build/msvc/Release"}
 & $py -m tools.rend2.rect_crowd $env:H $env:R $env:OC $bin build/sp $case >>build/crowd.log 2>&1
 if($LASTEXITCODE){Get-Content build/crowd.log -Tail 8;exit 1}
}
& $py -m tools.rend2.rect_crowd_report build/sp $env:R cold1 cold2
& $py -m tools.rend2.rect_crowd_report build/sp $env:R b1 a1 c1 c2 a2 b2
$env:OC=(Resolve-Path build/oc)
foreach($case in "cold3","c3","c4","cold4"){
 $bin=if($case.StartsWith("cold")){"$env:Q/msvc/Release"}else{"build/msvc/Release"}
 & $py -m tools.rend2.rect_crowd $env:H $env:R $env:OC $bin build/sp $case >>build/crowd.log 2>&1
 if($LASTEXITCODE){Get-Content build/crowd.log -Tail 8;exit 1}
}
& $py -m tools.rend2.rect_crowd_report build/sp $env:R cold1 cold2 cold3 cold4
& $py -m tools.rend2.rect_crowd_report build/sp $env:R c1 c2 c3 c4
& $py -m tools.rend2.occlusion_report build/play build/recheck.csv --crowd build/sp
& $py -m tools.rend2.occlusion_bench "$env:Q/sp/c8/home/base/qconsole.log" "$env:Q/oc/grid.oc1" build/msvc/Release/rend2_grid_fixture.exe
```
