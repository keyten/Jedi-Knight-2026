# Поддержка видимых соседей и локальные уровни SH1

Исходная ревизия `ef348331e`. Проверены все 34 записи manifest rooms5
(`23b01c72eb4de7364e1b95a83b4127cfaca6d6f304cd47ece5efad6509c12599`),
байты сцен и соответствующих BSP, SHA файлов v2 и исходных physical-v1.
В сборке изменены только десять карт с 17 существенными ухудшениями.
Остальные 24 берутся из предыдущего физического комплекта. Исходники сцен,
PK3, профили и опубликованные ранее сборки остались на месте.

## Причина и метод

Критерий из предыдущего отчёта — прирост абсолютной ошибки DC более 0,025
относительно калиброванного слоя. DC измеряется как яркость RGB нулевого
коэффициента SH с множителем 0,28209479 × 10⁻⁴. В двух случаях на t3_hevil
и трёх на vjun2 вес видимых углов на шаге 8 был от 0,359 до 0,813.
Обычная нормировка могла дать яркой стороне весь вес. Ещё у 12 точек
вес равнялся единице. В этих ячейках перепады света проходили между узлами.

* На шаге 8 и ниже считаем среднее смещение видимых соседей от приёмника
  по реальным, включая перенесённые, позициям. Пусть d — максимальный
  модуль компоненты этого смещения в единицах шага, s — видимая сумма
  весов, t — поддержка последнего использованного родителя. Умножаем
  вес уровня на `1 - smoothstep(4(t-s)) × (1-smoothstep(2-4d))`,
  где smoothstep ограничен от 0 до 1. Без доступного родителя сохраняем
  единственную поддержку. Проверки solid, startsolid, видимости и стилей
  остаются обязательными. Нормировка SH, остатка и ObjectDirect общая.
  В первом варианте без сравнения с t на t2_rancor хороший уровень с
  поддержкой 0,568 уступал родителю с 0,398. Это вызывало лишнюю ошибку 0,069.
* SH1 с `settings.detail=1`, `depth=7` добавляет шаги 4, 2, 1 после 64/32/16/8.
  Внутри ячейки берём размах несолнечного DC, при недостающих углах
  также учитываем четверть максимального DC. Порог 0,025. Порядок убывания
  оценки, при равенстве — координаты. Добавляются полные восьмёрки с общими
  узлами и кольцом плавного перехода. Точки аудита, старая grid игры и
  lightmaps в отборе не участвуют. Расчёт узлов идёт из сцены.
  Для дочерних ячеек и их колец обязательна родительская ячейка шага 8.
  Диск вычисляется один раз для приёмника по её геометрии. Офлайн сверка
  использует четыре луча, SP использует непрерывную площадь диска.
* Лимиты новых ячеек 2400/4000/5600, до 90 000 дополнительных узлов с учётом
  лимита OD02 192 МиБ, SH1 до 64 МиБ. Если весь последний уровень помещается
  в бюджет, достраиваем в том числе пологие участки. На hoth2 ошибка пика
  маршрута 22900 была +0,0486273. Один отбор по углам оставил +0,0380467.
  Яркости на концах ребра шага 2 почти одинаковы (0,11555 и 0,11393),
  между ними 0,07669. Полный последний уровень занял 13 504 ячейки.
  На t2_dpred дополнительно применили увеличенный бюджет для всей карты
  (`--extend`). Первый проход оставлял ошибку 0,03468 на шаге 4.
  Выбор этой карты сделан после диагностики. Независимая выборка учитывается
  отдельно.

## Результаты

[17 точек](detail-outliers.csv) и [стоимость, SHA и замеры по картам](detail-maps.csv).
Проверено 69 тестов Python, собраны Release SP и MP, обе библиотеки rend2
и нативный стенд. Сверено 8739 запросов C++ с CPU на десяти картах.
Выбор уровня совпал, максимальное отклонение SH после умножения на 10⁻⁴
составило 2,08 × 10⁻⁶ или меньше. Стенд также проверяет отказ при выключенном
флаге. Первичная сверка t2_dpred не прошла, потому что процесс запечки
загрузил Python до изменения весов, а стенд уже был пересобран.
При повторе на тех же байтах совпали все 904 решения. В архиве у девяти карт
поле native в full.json относится к проверке при запечке. Числа в отчёте
получены на последней сборке.

Средняя абсолютная ошибка 17 исходных точек упала с 0,131866 до 0,004223.
Шаг 1 использован в 14 точках, шаг 2 в трёх. У всех 17 ошибка меньше 0,025,
хотя в отдельных точках прежняя калибровка была точнее. Сравнение рабочих
физических слоёв до и после изменения приведено ниже. В каждой паре сначала
исходный слой. Покрытие совпадает, для первых двух строк использован
прямой расчёт из той же сцены. Случайные запросы охватывают исходные
восьмиединичные ячейки и их кольца. Вторая выборка исключает известные
координаты, включая первую выборку. Порог изменения 10⁻⁶.

| Выборка | p50 DC | p95 DC | max DC | Лучше / хуже | Рост >0,025 |
|---|---|---|---|---|---:|
| 4928, seed 320127 | 0,000958 / 0,000821 | 0,008082 / 0,006126 | 0,727647 / 0,139016 | 673 / 191 | 1 |
| 5005, seed 713441 | 0,002958 / 0,002777 | 0,078854 / 0,074838 | 1,017443 / 1,017443 | 365 / 75 | 0 |
| 64 515, маршруты и прочие пробы | 0,003946 / 0,003943 | 0,048475 / 0,048461 | 1,791886 / 1,791886 | 137 / 40 | 0 |

На второй выборке максимальный рост 0,01603. MAE RGB снизилась
с (0,01563, 0,01592, 0,01430) до (0,01488, 0,01502, 0,01334).
Для шести направлений в порядке BASIS прежние MAE
(0,01598, 0,01402, 0,03050, 0,01330, 0,03444, 0,01139),
новые (0,01475, 0,01271, 0,02877, 0,01219, 0,03357, 0,01019).

Относительно прежнего калиброванного слоя число существенных ухудшений
на первой выборке изменилось с 17 до 1. Единственный новый случай
на t3_rift, индекс 53, (38,2454, −1630,1415, −2757,9670). Прямое DC
1,49393, на шаге 8 было 1,39332, затем 1,15719, 1,26495 и 1,35491
на шагах 4, 2, 1. Все восемь углов последнего уровня видимы.
Большая кривизна поля внутри единичной ячейки оставляет ошибку 0,13902
вместо 0,10061. Для дальнейшего улучшения нужно исследовать восстановление
поля внутри ячейки или дробный шаг с изменением целочисленного формата.
Гарантии улучшения каждой точки нет. Никаких исключений для координат
или коррекций коэффициентов по тестовым значениям в слое нет.

## Игровые проверки и цена

Запускался только скрытый SP с SW_HIDE при создании процесса, r_hiddenWindow 1,
r_offscreenPresent 1, r_fullscreen 0, GridGuard 0, изолированными fs_homepath,
копиями assets в build и настройками od2 из grid_09b_sp. Загружены 10 пар
SH1/OD02, проверены SHA файлов из игровых каталогов. В SP на 17 точках
средняя ошибка 0,004222, максимум 0,018555. На hoth2 в трёх последовательных
точках 0,15298216 / 0,07668938 / 0,16574706, расхождение с прямым расчётом
менее 2 × 10⁻⁸. Пиков знакопеременной ошибки с обоими скачками более
0,025 осталось 0 из 1. Физический провал яркости сохранён.
В 480 кадрах стартовых сцен CPU всех запросов сетки за кадр p50/p95
0,520/1,423 мс, GPU Main View 3,318/4,354 мс. Эти прогоны шли одновременно
с офлайн-проверками и служат проверкой загрузки и порядка затрат.

Для десяти карт суммарный размер SH1 изменился с 103 211 732 до 290 077 692
байт, OD02 с 290 652 536 до 367 629 752 байт. Дополнительных узлов 531 829.
Сумма времён рабочих процессов запечки с проверками около 2446 с, включая
оба прохода t2_dpred. Это оценка без очередей, отладочных повторов,
создания OD02 и архива. Верхняя граница запросов видимости на уточнение
выросла с 32 до 56, кольца и пустые уровни могут уменьшить число трассировок.

### 24 NPC в полутени t3_hevil

Для воспроизводимой нагрузки отдельные тестовые слои принудительно
покрывают позиции NPC. Эти слои исключены из поставки. Порядок ABBA,
A — прежний шаг 8, B — новый шаг 1. Включены ObjectDirect и SunArea,
GridGuard 0. Профилирование не включает трассировочные кадры.
По три контрольных кадра с каждой стороны окна подтвердили все 24
приёмника с полным весом и одинаковой видимой долей диска 0,20305.
Пока шла упаковка, CPU группы p50/p95 составили 0,809/1,172 мс на A
и 1,048/1,777 мс на B. Ниже повтор после завершения упаковки.

| Метрика p50 / p95 | A | B |
|---|---:|---:|
| CPU 24 NPC, мс | 0,760 / 1,191 | 0,807 / 1,034 |
| CPU один NPC, мкс | 31,5 / 54,4 | 32,9 / 51,2 |
| CPU сетка целиком, мс | 1,235 / 1,945 | 1,196 / 1,553 |
| GPU Main View, мс | 1,530 / 1,589 | 1,529 / 1,589 |

По 256 кадров на вариант, из них 250 с ровно 24 уточнёнными запросами
для метрики группы, 6000 запросов NPC и 288 контрольных значений диска.
Медианная добавка CPU группы 0,046 мс (6,1%). Разброс между сериями велик,
снижение p95 нельзя считать доказанным ускорением. Main View измеряет
отдельный GPU-проход. Это не полное время кадра.

### Поставка

`build/release/rooms5-object-direct.zip`, 1 251 111 092 байта,
SHA-256 `8fb64aa5359ac167eba3ba56e23231682a8dbc571edce25035f3f4aa14fe2223`.
Внутри 343 записи, включая manifest, файлы карт, SHA и протоколы сборки.
Проверены CRC, соответствие исходным хешам, размеры и суммы пар SH
в OD02. Файлы из build в Git не включены.

## Воспроизведение

PowerShell, VS 2019 x64 Release. P — build предыдущей sh-physical,
L — build sh-local, ROOM — верифицированный каталог rooms5, py — Python
с зависимостями запечки. Использовать свежий build, ранее собранный
совместимый jagamex86_64.dll для SP и локальный доступ к исходным assets.
Для краткости команды объединяют последовательные пакеты.

```powershell
cmake -S . -B build/msvc -G 'Visual Studio 16 2019' -A x64 *>build/config.log
if ($LASTEXITCODE) { exit 1 }
cmake --build build/msvc --config Release --target rend2_grid_fixture rdsp-rend2_x86_64 rd-rend2_x86_64 openjk_sp.x86_64 openjk.x86_64 --parallel 3 *>build/compile.log
& $py -m unittest projects.relighting.test_detail_grid projects.relighting.test_physical_grid projects.relighting.test_local_field projects.relighting.test_campaign_od projects.relighting.test_object_direct projects.relighting.test_motion_repair projects.relighting.test_full_grid projects.relighting.test_adaptive projects.relighting.test_adaptive_sun projects.relighting.test_sh_campaign tools.rend2.test_sun_crowd tools.rend2.test_sun_area tools.rend2.test_sun_report
$batch='hoth2 t3_hevil academy1 vjun2 t3_rift t2_dpred t2_rancor academy2 academy3 academy4'.Split(' ')
& $py -m projects.relighting.detail_grid --source "$env:P/physical" --root $env:ROOM --fixture build/msvc/Release/rend2_grid_fixture.exe --output build/final --workers 3 --maps @batch
& $py -m projects.relighting.detail_grid --source build/final --extend --root $env:ROOM --fixture build/msvc/Release/rend2_grid_fixture.exe --output build/expanded --workers 3 --maps t2_dpred
foreach ($n in $batch) {
    if ($n -eq 't2_dpred') { continue }
    Copy-Item "build/final/$n" "build/expanded/$n" -Recurse
    Copy-Item "build/final/maps/$n" "build/expanded/maps/$n" -Recurse
    Copy-Item "build/final/maps/$n.lightscene.json" build/expanded/maps
}
& $py -m projects.relighting.object_campaign --root $env:ROOM --source build/expanded --output build/split2 --workers 2 --maps @batch
& $py -m projects.relighting.detail_audit --root $env:ROOM --base $env:P --history "$env:L/field" --layers build/expanded --output build/verified --workers 2 --maps @batch --fixture build/msvc/Release/rend2_grid_fixture.exe --csv build/details.csv
& $py -m projects.relighting.object_package $env:ROOM build/expanded build/split2 build/release --previous $env:P
& $py -m tools.rend2.detail_sp build/testpoints --prepare build/verified "$env:L/field"
$i=0
foreach($group in 'academy1 hoth2 t3_hevil','vjun2 t3_rift t2_rancor','academy2 academy3 academy4','t2_dpred'){
$i++;$batch=$group.Split(' ')
& $py -m tools.rend2.campaign_profile build/expanded build/testpoints build/msvc/Release build/sp "real$i" --maps @batch --od build/split2 --detail *>"build/real$i.log"
if ($LASTEXITCODE) { exit 1 }
}
& $py -m tools.rend2.detail_sp build/testpoints --report build/sp --prefix real
& $py -m tools.rend2.campaign_crowd build/base8 --prepare $env:ROOM "$env:P/physical" *>build/base8.log
if ($LASTEXITCODE) { exit 1 }
& $py -m projects.relighting.object_campaign --root $env:ROOM --source build/base8 --output build/od8 --maps t3_hevil *>build/od8.log
& $py -m tools.rend2.campaign_crowd build/base1 --prepare $env:ROOM build/expanded *>build/base1.log
if ($LASTEXITCODE) { exit 1 }
& $py -m projects.relighting.object_campaign --root $env:ROOM --source build/base1 --output build/od1 --maps t3_hevil *>build/od1.log
foreach($case in 'parent1','deep1','deep2','parent2'){
$h=if($case.StartsWith('deep')){1}else{8}
$opts=@();if($h -eq 1){$opts+= '--detail'}
& $py -m tools.rend2.campaign_profile "build/base$h" "$env:L/field" build/msvc/Release build/sp $case --maps t3_hevil --crowd --od "build/od$h" @opts *>"build/$case.log"
if ($LASTEXITCODE) { exit 1 }
}
& $py -m tools.rend2.detail_sp build/sp --crowd
foreach($case in 'parent3','deep3','deep4','parent4'){
$h=if($case.StartsWith('deep')){1}else{8}
$opts=@();if($h -eq 1){$opts+= '--detail'}
& $py -m tools.rend2.campaign_profile "build/base$h" "$env:L/field" build/msvc/Release build/sp $case --maps t3_hevil --crowd --od "build/od$h" @opts *>"build/$case.log"
if ($LASTEXITCODE) { exit 1 }
}
& $py -m tools.rend2.detail_sp build/sp --crowd --first 3
```

## Совместимость и откат

Новый latched cvar `r_lightSceneGridDetail` в SP и MP по умолчанию 0.
Он не включает LightScene, уточнение, sparse levels, SunEdge, SunArea
или ObjectDirect. При выключенном флаге расширенный SH1 отклоняется,
остаётся базовая сетка. Для возврата прежнего уточнения восстановить
согласованную пару SH1/OD02 из physical-v1, выставить 0 и перезапустить
рендерер. Четырёхуровневые файлы сохраняют старую интерполяцию и при 1.
Загрузчики v1/v2 и путь без LightScene не менялись.
