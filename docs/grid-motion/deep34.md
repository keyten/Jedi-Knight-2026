# Дочерние ячейки на 34 картах и пики выборки освещения NPC

База кода 9b74ed697, входы rooms5, SHA-256 manifest.json
`23b01c72eb4de7364e1b95a83b4127cfaca6d6f304cd47ece5efad6509c12599`.
Родители всех 34 карт взяты из [первой полной сборки интерьеров](interiors.md).
Проверены контрольные суммы BSP, сцен, родительских SH1, базовых файлов и настроек.
[Таблица слоёв и хешей](deep34-layers.csv) и [игровой отчёт](deep34-maps.csv)
содержат результаты по картам.

## Что построено

Критерий [пилота](children.md) применён ко всем 34 картам.
При отсутствии большинства видимых углов в свободном центре ячейки шага 4
добавляется блок с шагом 2. Учитываются смещения узлов. Карты, координаты
проверок и результаты профилирования не участвуют в решении.

На t3_rift первоначальный расчёт резервировал по 125 узлов на блок
и допускал 55 из 82 блоков. После фактического объединения узлов оставалось
888 736 байт. Теперь после каждой партии генератор вычитает стоимость реально
добавленных узлов и ячеек, затем заново резервирует полные кольца следующей партии.
Ограничения по памяти и узлам не увеличены. Все 82 блока поместились.

* На 29 картах построено 2053 из 2053 выбранных блоков. На academy1, hoth2,
  t1_inter, t2_rogue и t2_trip подходящих дочерних ячеек нет.
* SH1 и OD02 пересобраны на всех 34 картах. Для t3_rift пересобран RX01,
  SHA-256 `21bf5b394a0f5869444e08c0ec3058209a2a9ba05c0db7f0d6c7a98978899844`.
  OC01 проверен и перенесён без изменений. На t1_sour, t3_stamp и vjun2
  хеши новых SH1 и OD02 совпадают с [пилотом](children.md).
* В сравнении с предыдущим комплектом с тремя заменами число дополнительных
  узлов выросло с 1 073 122 до 1 122 831 при 8 855 262 базовых узлах.
  SH1 занимает 622 136 220 байт (+21 404 241), OD02 2 155 277 336 (+10 737 144).
  Это объёмы файлов. Сумма времени по квитанциям SH1 3737,32 с, OD02 370,93 с,
  RX01 37,62 с. Работали четыре процесса. Время суммируется по картам
  окончательного выпуска и не учитывает отброшенную первую версию t3_rift.
  Нативных проверок 23 607.

Окончательная папка build/publish, scope rooms5-children-v1.
Размер 3 977 731 786 байт без SHA256SUMS. SHA-256 самого SHA256SUMS
`8ca28069cb52187d4ee64cce2fcbadc8ae226786d0da7f6d97304e52cce3676f`.
Каталог build/release промежуточный. Файлы в build/publish связаны жёсткими
ссылками с рабочими данными, включая неизменяемые базовые файлы прежнего выпуска.
Для переноса использовать ZIP или независимую копию.


В build/rooms5-children.zip проверены 380 файлов по SHA256SUMS.
Размер архива 1 307 493 928 байт, SHA-256
`01b53904923c45f29f292d0de5a74afb334c64b7bfb42aebd874ea082c0be9e5`.

## Проверка в SP

На 34 картах воспроизведены прежние маршруты A/B/A. Из 27 702 запросов
1930 попали в solid. Приняты все 25 772 свободных запроса, включая семь
восстановленных в пилоте относительно sh-interiors. Абсолютное изменение DC
на общей выборке имеет p50 и p95 ноль. Максимум 0,10034802 на yavin1
в (4526.125, 3362, 306) проверен прямым расчётом Scene.trace и metrics.
Было 0,236641675, стало 0,136293655, эталон 0,136293660.

Отдельно взяты равномерно по списку до 48 новых ячеек шага 2 на карту.
Для каждой проверены центр, сдвиг +0,125 по X и повтор центра. Из 3888
запросов 1165 внутри solid, принято 2719 из 2723 свободных. При двух
видимых узлах суммарный вес остался ниже 0,25 и на грубых уровнях
достаточной поддержки тоже нет. Порог сохранён. Остались следующие отказы.

| Карта | XYZ | Вес | Запросов |
|---|---|---:|---:|
| t1_sour | 5643.125, −1363, 43 | 0,175111771 | 1 |
| vjun2 | 1711.125, 1829, 259 | 0,175111771 | 1 |
| taspir2 | −1883, 173, 949 | 0,1953125 | 2 |

Всего 31 590 запросов, 28 491 принято, 28 458 с уточнением, 3119 попыток
резервного поиска. Все 3095 в solid отклонены. Расхождений GridBaseMismatch нет.
Проверка маршрутов измеряет покрытие и воспроизводимость. Прямой эталон
по всем картам заново не рассчитывался.

На yavin1 приняты также 2048 независимых точек с Recovery 1 без нового
кеша лучей. Относительно sh-support-fix для seed 981402 и 721946 средняя
абсолютная ошибка DC против прямого расчёта снизилась с 0,001413336 до
0,001396645 и с 0,001340902 до 0,001335335. Максимальный рост ошибки
0,000887 и 0,003105 соответственно, случаев выше 0,025 нет.

## Время обработки 24 NPC

r_lightSceneGridRayCache по умолчанию 0. Для повторения включить его
вместе с r_lightSceneGridSearchCache 1, r_lightSceneGridVisibilityFirst 1,
OC01 и резервным поиском. Зависимости включаются явно. В существующей таблице
для каждого луча проверяются четыре слота с точным совпадением концов.
Запись занимает свободный слот или заменяет основной. Для базовых лучей
также используется отсечение по статическим препятствиям. Открытые пути
сохраняют проверки динамической геометрии. В диагностике результат базовых
проверок сверяется с исходным, включая entity и startsolid.

В Windows r_lightSceneGridProfile 2 записывает время steady_clock,
QueryThreadCycleTime и счётчики работы. Отдельный буфер GridWork занимает
393 216 байт на x64, форматирование вынесено за пределы замера.
r_lightSceneGridRecoveryAudit 5 чередует выключенный и включённый кеш
по ABBA, 6 сохраняет выбранный режим. Сравнивается сумма времени выборки
освещения у 24 NPC в кадре, в мс. Время полного кадра и FPS не измерялись.

| Сценарий | Кеш | p50 | p95 | p99 | max |
|---|---|---:|---:|---:|---:|
| t2_rancor | выкл | 2,854 | 4,681 | 5,383 | 5,732 |
| t2_rancor | вкл | 1,566 | 2,639 | 2,871 | 2,974 |
| t3_rift | выкл | 2,598 | 4,210 | 4,447 | 4,499 |
| t3_rift | вкл | 2,365 | 3,476 | 3,954 | 3,998 |

На t2_rancor все 9216 обращений требовали резервного поиска при плотной
расстановке с шагом 0,01. На t3_rift у излучателя все 6144 обошлись без него.
По 128 полных кадров в каждом из 3 и 2 запусков. Медиана (B1+B2−A1−A2)/2
для 93 и 62 полных групп равна −1,293 и −0,239 мс. На t2_rancor медиана
миллионов циклов потока снизилась с 7,371 до 4,066, вызовов коллизий
с 504 до 262, промахов с 350 до 140,5. После выделения отдельного буфера
повторены замеры на финальной DLL. Совпали 720 пар контрольных записей
с первым прогоном. Карты проходились с той же логикой видимости до отделения буфера.

### Редкие задержки

При одновременной фоновой генерации начальные ABBA дали следующие результаты.
Пики сохранены без отсечения.

| Карта и режим | Кеш | p50 | p95 | p99 | max |
|---|---|---:|---:|---:|---:|
| t2_rancor ABBA | выкл | 5,097 | 8,521 | 15,911 | 17,903 |
| t2_rancor ABBA | вкл | 2,775 | 4,775 | 7,198 | 18,788 |
| t3_rift ABBA | выкл | 4,912 | 6,588 | 7,792 | 8,249 |
| t3_rift ABBA | вкл | 4,375 | 6,307 | 9,992 | 13,135 |
| t2_rancor фиксированный | выкл | 5,188 | 6,856 | 8,665 | 10,149 |
| t2_rancor фиксированный | вкл | 2,740 | 3,752 | 6,903 | 12,317 |

В четырёх отдельных запусках с фиксированным режимом по 256 кадров на режим
число вызовов и промахов постоянно, 504 и 350 без кеша, 255 и 119 с кешем.
В on2 на кадре 751 за 12,317 мс поток набрал 6,956 млн циклов при типичных
6,983 млн. Один NPC занял 9,686 мс против обычных 0,120 мс, 489 162 цикла
против 312 040, те же 12 вызовов и 7 промахов. Рост времени без соразмерного
роста работы согласуется с ожиданием или вытеснением потока. Для точного
разделения причин нужна трасса планировщика. В старом пике 25,252 мс
один NPC занял 12,571 мс, но циклы тогда не записывались. Причина именно
того кадра неизвестна. Гарантии снижения максимума под нагрузкой нет.

## Повторение и откат

PowerShell, Python с зависимостями rooms5 и VS 2019 x64 Release.
ROOM указывает на build/relighting/rooms5 основной копии, $py на Python,
$cm на CMake. I и D указывают на каталоги build worktree sh-interiors
и sh-children соответственно. H, O, R, S и V — на build из sh-half,
sh-oc34, sh-rect, sh-support и sh-valid. Проверяемые входные архивы и
контрольные суммы описаны в [базовом отчёте](interiors.md).
Во всех запусках SP задан SW_HIDE с момента создания процесса, r_hiddenWindow 1,
r_offscreenPresent 1, r_fullscreen 0, отдельный fs_homepath, r_lightSceneGridGuard 0.
MP собран без запуска. Сборка и измерения разделены по целям и группам карт.
92 Python-теста и нативные проверки --rect и --recovery прошли.

Команды для чистой worktree с окончательной версией алгоритма

```powershell
$env:OPENBLAS_NUM_THREADS=1
$env:OMP_NUM_THREADS=1
& $cm -S . -B build/msvc -G "Visual Studio 16 2019" -A x64
& $cm --build build/msvc --config Release --target rend2_grid_fixture rdsp-rend2_x86_64 rd-rend2_x86_64 openjk_sp.x86_64 openjk.x86_64 jagamex86_64 --parallel 2
& build/msvc/Release/rend2_grid_fixture.exe --recovery
& build/msvc/Release/rend2_grid_fixture.exe --rect
& $py -m unittest tools.rend2.test_grid_tail tools.rend2.test_interiors tools.rend2.test_coverage_routes tools.rend2.test_occlusion_campaign tools.rend2.test_rect_crowd projects.relighting.test_rect_grid projects.relighting.test_half_grid projects.relighting.test_detail_grid projects.relighting.test_physical_grid projects.relighting.test_local_field projects.relighting.test_campaign_od projects.relighting.test_object_direct projects.relighting.test_motion_repair projects.relighting.test_full_grid projects.relighting.test_adaptive projects.relighting.test_adaptive_sun projects.relighting.test_sh_campaign tools.rend2.test_sun_crowd tools.rend2.test_sun_area tools.rend2.test_sun_report
& $py -m projects.relighting.interior_campaign $env:ROOM build/layers build/split "$env:D/msvc/Release/rend2_grid_fixture.exe" --sources "$env:I/layers" --receipts "$env:I/release/receipts/campaign.json" --children --workers 4
& $py -m projects.relighting.rect_grid --root $env:ROOM --source build/layers --output build/rect --map t3_rift
& $py -m projects.relighting.interior_package $env:ROOM build/layers build/split "$env:O/final/rooms5-oc01.zip" build/rect build/publish --children
& $py -m tools.rend2.interior_replay "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" "$env:O/final/rooms5-oc01.zip" build/layers build/split build/rect $env:V "$env:H/sp/assets" build/msvc/Release build/play --batch 5 --parents "$env:I/layers" --cache --child-reference "$env:I/play" --rays
& $py -m tools.rend2.deep_campaign_report build/publish "$env:I/play" build/play build/summary.csv
& $py -m tools.rend2.interior_holdout "$env:H/sp/assets" build/msvc/Release build/hold "$env:O/final/rooms5-oc01.zip" build/layers build/split --previous "$env:U/verified" "$env:U/new" --holdouts "$env:V/hold.npy" "$env:U/fresh.npy"
foreach($case in "off1","on1","on2","off2"){
 $policy=if($case.StartsWith("on")){"--rays"}else{"--cache"}
 & $py -m tools.rend2.interior_crowd "$env:H/sp/assets" build/msvc/Release build/steady t2_rancor $case build/layers build/split build/rect "$env:O/final/rooms5-oc01.zip" --steady $policy *>>build/steady.log
 if($LASTEXITCODE){Get-Content build/steady.log -Tail 6;exit 1}
}
& $py -m tools.rend2.grid_tail build/steady off1 on1 on2 off2 --edge --steady *>build/steady.txt
Get-Content build/steady.txt
foreach($pair in @("t2_rancor edge1","t3_rift control1","t2_rancor edge2","t3_rift control2","t2_rancor edge3")){
 $n,$case=$pair.Split(" ")
 & $py -m tools.rend2.interior_crowd "$env:H/sp/assets" build/msvc/Release build/crowd $n $case build/layers build/split build/rect "$env:O/final/rooms5-oc01.zip" --rays *>>build/bench.log
 if($LASTEXITCODE){Get-Content build/bench.log -Tail 8;exit 1}
}
& $py -m tools.rend2.grid_tail build/crowd edge1 edge2 edge3 --edge *>build/edge.txt
& $py -m tools.rend2.grid_tail build/crowd control1 control2 *>build/control.txt
Get-Content build/edge.txt,build/control.txt
```

Фактически все 34 карты сначала считались параллельно с разработкой
повторного учёта бюджета. Единственный изменившийся слой t3_rift был
пересчитан из того же родителя и проверен в отдельном профиле.
Данные финальной сборки для него взяты из build/fill. Для остальных
33 карт сохранены исходные результаты этого прогона. При воспроизведении
по командам выше дополнительный проход не нужен. Для сверки раздельных
прогонов использовались следующие команды.

```powershell
& $py -m projects.relighting.interior_campaign $env:ROOM build/fill/layers build/fill/split "$env:D/msvc/Release/rend2_grid_fixture.exe" --sources "$env:I/layers" --receipts "$env:I/release/receipts/campaign.json" --children --workers 1 --maps t3_rift
& $py -m projects.relighting.rect_grid --root $env:ROOM --source build/fill/layers --output build/fill/rect --map t3_rift
& $py -m projects.relighting.interior_package $env:ROOM build/layers build/split "$env:O/final/rooms5-oc01.zip" build/rect build/publish --children --update build/fill
& $py -m tools.rend2.interior_replay "$env:S/release/rooms5-object-direct.zip" "$env:R/final/t3_rift-rect.zip" "$env:O/final/rooms5-oc01.zip" build/fill/layers build/fill/split build/fill/rect $env:V "$env:H/sp/assets" build/msvc/Release build/rift --batch 1 --parents "$env:I/layers" --cache --child-reference "$env:I/play" --rays --names t3_rift
& $py -m tools.rend2.deep_campaign_report build/publish "$env:I/play" build/play build/summary.csv --update build/rift
```

Для отката выключить r_lightSceneGridRayCache и r_lightSceneGridRecoveryAudit.
Чтобы откатить данные, вернуть комплект sh-interiors с тремя заменами sh-children.
Не смешивать слои разных выпусков одной карты. Для отката кода использовать
git revert -m 1 с коммитом слияния и пересобрать SP и MP.
Авторские сцены, установленная игра, PK3 и профили не менялись.
