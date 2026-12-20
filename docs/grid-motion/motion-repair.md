# Проверка и коррекция движения на 34 картах rooms5

Основа — 3b2fe942e, комплект [полной кампании](full-campaign.md).
SHA-256 манифеста rooms5 `23b01c72eb4de7364e1b95a83b4127cfaca6d6f304cd47ece5efad6509c12599`.
Исходный архив `7f354fa6856873204afceea1ef39e6c0050cf5dd3490f0cba625746a3f5a66b7`.
Проверены BSP и сцены, контрольные суммы v2, принадлежность слоёв и выборок.
Использована готовая сборка SP Release 32fd5f3f8 с тем же деревом исходников,
SHA-256 DLL `9a2342f3226912e6fd8ce3e12520786d7d42649f4bd5f089ca7e4ff64ebd0c7f`.
Движок не менялся. [CPU и хеши SH1](motion-cpu.csv) и [парный SP](motion-sp.csv)
содержат результаты по картам.

## Что было причиной

На 420 маршрутах пик означает две последовательные разности ошибки DC разных знаков
с модулем каждой строго выше 0,025. Пробелы разрывают сравнение. Реальный скачок
освещения, совпадающий с эталоном, сам по себе пиком не считается.

* 59 из 65 пиков приходились на academy1–6. Между соседними пробами с шагом 8
  диск мог целиком скрыться. Интерполяция с крупных шагов растягивала переход.
  Радиус уточнения только вокруг центра пика создавал новые пики в соседних
  проходах на краю защитного кольца.
* Другие шесть — hoth2, t1_danger, два на t1_inter, t1_surprise и t3_hevil.
  На hoth2 около (1132, −7997, 840) диск везде закрыт, прямой расчёт даёт
  0,153 → 0,077 → 0,166. Три оценки прежней сетки близки к 0,18.
  На t2_dpred и t2_rancor в отдельных местах перекрыт ближайший угол,
  оставшиеся веса на шаге 8 дают лишь 0,121 при пороге 0,25.
* Четырёхлучевая квадратура меняет оценку края. В игре с непрерывным диском
  и отдельным эталоном из 4096 лучей обнаружены 54 пика, из них 53 на тех же
  позициях и один дополнительный на academy2. Также отличаются доступность
  углов по игровой коллизии и по CPU-трассировке.

## Изменение выпечки

Сохранены исходные стили, v2, прежние ядра, бюджеты, кольца и формат SH1 v1.
К точкам ухудшения добавлены участки маршрутов с остатком DC выше 0,009,
на картах с несколькими близкими пересечениями проверяются также соседние
маршруты. Вокруг новых ядер шага 8 строится полный набор вершин и заново
собираются конусы без обрезания препятствий. При недостатке видимой опоры
добавляется промежуточный шаг 16.

Выпечка проецирует остаток 27 коэффициентов на видимые дополнительные вершины
с фактическими нормированными весами и затуханием по уровням. Солнечная
маска исключена из поправки. При конфликте общей вершины проверяются
допустимые интервалы соседних точек и ограничение на отрицательный DC.
Отдельный проход по трассам SP минимизирует сумму абсолютных изменений
относительной энергии с ограничением ±30% на вершину. Для этого масштабируется
остаток без прямого солнца, с сохранением углового распределения. Порог
видимости, маски, геометрия и правила во время кадра не меняются.
На 14 картах этот проход потребовал повторного запуска SP. Остальные 20
проверены по идентичным хешам уже запущенного слоя.

## Измерения

Игра запускалась только в скрытом single player с SW_HIDE при создании процесса,
r_hiddenWindow 1, r_offscreenPresent 1, r_fullscreen 0, личными fs_basepath
с копиями assets0–3 и fs_homepath на партию. Явно включены r_lightScene 2,
r_lightSceneGrid 1, r_lightSceneGridRefine 1, r_lightSceneGridSparseLevels 1,
r_lightSceneGridSunEdge 1, r_lightSceneGridSunArea 1. r_lightSceneGridGuard 0,
r_lightSceneObjectDirect 0. Через devmap и r_lightSceneInfo запрошены позиции
в игровом рендерере с реальной коллизией. Это координатный повтор в SP,
без прохождения кампании персонажем и без проверки FPS.

| Проверка | До | После |
|---|---:|---:|
| Пики CPU, 404 028 наблюдений | 65 | 0 |
| Хуже полной v2 по DC, порог 10⁻⁶ | 1934 | 0 |
| Лучше полной v2 по DC | 8436 | 11 099 |
| Пропуски CPU | 34 714 | 34 714 |
| Пики SP, плотный диск | 54 | 0 |
| Пропуски SP | 1815 | 1810 |
| Шаг 8 в SP | 515 | 3454 |
| Средняя абсолютная ошибка DC в SP | 0,022115 | 0,013460 |
| p50 / p95 / max в SP | 0,005198 / 0,122184 / 1,724279 | 0,002948 / 0,061382 / 1,709010 |

В SP проверены 18 910 позиций, из них 7032 на маршрутах. Среди 17 095
пар с ответом у обоих слоёв ошибка относительно плотного эталона уменьшилась
в 2995 и выросла в 0 при пороге 10⁻⁶. Доступность не потеряна ни в одной
из проверенных точек. На первом проходе после CPU-коррекции оставалось
22 ухудшения в SP. Подстройка по игровым весам устранила 20, для двух
оставшихся на taspir1 в переходном кольце 64 понадобились дополнительные
ядра шага 8. Это были (4703,5, −2208,5, 1208) и (4831,5, −2208,5, 1208).
Карта повторно прошла весь набор запросов. Цифры относятся к ошибке
интерполяции DC. Большие абсолютные ошибки и отказы вне области
коррекции требуют отдельной проверки.

## Независимая проверка и стоимость

Основные точки участвовали в подборе параметров. Нулевое число пиков
описывает эту регрессионную выборку. Отдельно проверены 2777 доступных
пар по смещению (2,125, −1,625, 1,375) от целей вне исходных проб.
В расчёте с четырьмя лучами 2628 точек стали точнее по DC, 145 хуже,
4 без заметной разницы, наибольшее ухудшение 0,011292. Эти точки не
используются для подгонки. Показатели абсолютной ошибки ниже идут
от предыдущего SH1 к итоговому.

| Метрика | Средняя | p50 | p95 | Максимум |
|---|---|---|---|---|
| DC | 0,05181 → 0,00392 | 0,01433 → 0,00172 | 0,23267 → 0,01543 | 1,91472 → 0,35801 |
| Максимум RGB | 0,05927 → 0,00466 | 0,01729 → 0,00221 | 0,26342 → 0,01788 | 1,98777 → 0,39546 |
| Максимум шести нормалей | 0,17089 → 0,01339 | 0,04857 → 0,00677 | 0,75396 → 0,04720 | 5,26779 → 1,43643 |

Размеры SH1 выросли со 117 415 928 до 189 841 093 байт на диске.
Дополнительные узлы 185 447 → 313 434, ячейки SunArea 10 783 → 51 250.
Суммарное время обработчиков в итоговых записях 3519 с без запусков
игры, упаковки, проверочных пересборок и промежуточных экспериментов.
Отдельный нативный fixture проверил 13 975 проб, из них 13 456 с уточнением.
Максимальное расхождение коэффициентов с CPU 4,86×10⁻⁷.
Пройдено 42 модульных теста. Повтор полной цепочки на t1_inter дал
побайтное совпадение SH1. В ходе сборки дорабатывалась обработка
ограничений, в поставке присутствуют версии constraintPass 1 и 2.
При новой сборке используется последняя версия и SHA этих файлов может
отличаться. Для точной передачи использовать архив и хеши из CSV.

## Воспроизведение

Из корня новой worktree, Python 3.12 и зависимости предыдущей сборки.
ROOM, C8, D8 и BIN задают пути к rooms5, campaign08c, rooms5-control из 08D
и каталогу Release SP с rend2_grid_fixture.exe. FULL указывает на исходный
build/campaign из sh-full с полными записями по картам.
Для нового прогона нужны свободные имена каталогов в build.

```powershell
$maps=(Import-Csv docs/grid-motion/full-maps.csv).map
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$common=@('--root',$env:ROOM,'--fixture',"$env:BIN/rend2_grid_fixture.exe",'--workers','3')
$history=@('--original',$env:C8,'--changed',$env:D8)
python -m projects.relighting.motion_repair @common @history --source $env:FULL --output build/fixed --maps @maps
python -m projects.relighting.motion_constraints @common @history --original_grid $env:FULL --source build/fixed --output build/package --maps @maps
python -m tools.rend2.grid_peaks_reference $env:ROOM build/package build/dense
function Invoke-MotionProbes($campaign,$case,$names) {
  for($i=0;$i -lt $names.Count;$i+=6) {
    $batch=@($names[$i..([Math]::Min($i+5,$names.Count-1))])
    python -m tools.rend2.grid_peaks_sp $campaign $env:BIN build/package build/sp "$case$i" --maps @batch
    if($LASTEXITCODE){throw "$case$i"}
  }
}
Invoke-MotionProbes $env:FULL old $maps
Invoke-MotionProbes build/package new $maps
python -m tools.rend2.grid_peaks_report build/package build/dense build/sp build/paired.csv
python -m tools.rend2.grid_peaks_fit @common --original_grid $env:FULL --source build/package --sp build/sp --dense build/dense --output build/final --maps @maps
$rerun=@((Import-Csv build/paired.csv | Where-Object { [int]$_.worse -gt 0 }).map)
Invoke-MotionProbes build/final final $rerun
python -m tools.rend2.grid_peaks_report build/final build/dense build/sp build/final-sp.csv --cases old final
$extra=@((Import-Csv build/final-sp.csv | Where-Object { [int]$_.worse -gt 0 }).map)
if ($extra.Count) {
  python -m projects.relighting.motion_constraints @common @history --original_grid $env:FULL --source build/final --disagreement build/sp --dense build/dense --output build/patch --maps @extra
  foreach ($name in $maps) {
    if ($name -in $extra) { continue }
    Copy-Item build/final/$name build/patch/$name -Recurse
    Copy-Item build/final/maps/$name build/patch/maps/$name -Recurse
    Copy-Item build/final/maps/$name.lightscene.json build/patch/maps/
  }
  Invoke-MotionProbes build/patch check $extra
  python -m tools.rend2.grid_peaks_report build/patch build/dense build/sp build/ship-sp.csv --cases old final --recheck check
  python -m projects.relighting.motion_package build/patch $env:ROOM
} else {
  python -m projects.relighting.motion_package build/final $env:ROOM
}
python -m unittest projects.relighting.test_motion_repair projects.relighting.test_full_grid projects.relighting.test_adaptive projects.relighting.test_adaptive_sun projects.relighting.test_sh_campaign tools.rend2.test_sun_crowd tools.rend2.test_sun_area tools.rend2.test_sun_report
```

## Комплект

`build/patch/rooms5-motion.zip`, 535 744 294 байта, 274 записи, проверен CRC.
SHA-256 `84d3025985b10a0a6963cf2fc3c31a110e379a0172c55168edd7e67430a8076f`.
Для каждой карты переданы сцена, полная база, уточнение и записи проверки.
Промежуточные каталоги package и final относятся к предыдущим проходам.

Откат — вернуть предыдущий комплект целиком. Слои ObjectDirect, привязанные
к старым SH1, требуют отдельной пересборки перед совместным использованием.
Установленная игра, PK3, профили и авторские файлы не менялись.
