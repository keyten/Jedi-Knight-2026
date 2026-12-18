# LightScene. Локальные отражения SP и MP

Пробы включаются только с r_lightScene 2 и r_lightSceneReflections 1.
Новая переменная имеет значение 0 по умолчанию, CVAR_LATCH, без архивации.
Профиль теста явно задаёт r_cubeMapping 1, r_hdr 1, r_linearLighting 1,
r_toneMap 1, r_specularMapping 1 и r_overBrightBits 0. Рендерер не меняет
зависимости. SSR и локальные лампы независимы. Для отката установите
r_lightSceneReflections 0 и выполните vid_restart. Для полного отключения
LightScene также установите r_lightScene 0. Перезагрузка JSON не выполняет
новый захват геометрии.

## Блокирующий сбой

18 декабря 2026 на feb9b22e4 воспроизведён AV 0xC0000005 по адресу 0
на hoth3. SHA-256 новой Release DLL с символами
E3051B906B4FB6672992FC006FB326D96A95C5612AE6B06902F65C4C69706512.
Стек DbgHelp, сверху вниз, полная запись в build/lsfix-stack.txt.

~~~text
R_LtcSelectionView+14f
R_AddAreaLightsToScene+f7
R_GatherFrameViews+546
RE_BeginScene+c33
R_RenderCubemapSide+1cb
R_RenderAllCubemaps+1b4
RE_LoadWorldMap+4a5
~~~

При готовом Forward+ флаг s_al.active уже истинен. Для локального адаптера
R_LoadAreaLights отложен до Finish. При первом вызове R_LtcSelectionView
ещё нет r_ltcMaxDistance, ниже также читается r_ltcCull. Даже пустой список
проходит построение frustum. Снимок и шейдеры не фигурируют в аварийном
чтении. Перед захватом сбрасываем старые списки, дерево, историю и снимок.
Пустое имя карты в этом интервале означает, что набор LTC ещё не установлен.
Пропускаем только его отбор, до чтения обеих переменных. После публикации
работает прежний выбор ламп, включая legacy fallback для отсутствующего JSON.
Порядок Prepare, захват, Finish сохранён. Кандидат не публикуется досрочно.

Финальная матрица после объединения с 7504626cc, отдельные процессы SP,
build/relighting/spec-review/lsfinal-*/home/OpenJK/qconsole.log.
SP SHA-256 5A7C4C215EB8CA0468BE5C5551A576E2B901C883587478448D0C43527B467CFE.
MP только собран, B15C175C3A487457D4615FBF24678E4ACD0F9E76883F9248B7A575A0D619226D.

| Случай | Кадры | Выход |
|---|---:|---:|
| cube, полный hoth3 | 12 | 0 |
| cubecheck, первым t2_rogue | 13 | 0 |
| emptycube | 12 | 0 |
| cubelegacy, родитель 0 | 12 | 0 |
| cubeoff, Local 0 | 12 | 0 |
| repeat, cubemap 0 | 12 | 0 |
| mode1, только проверка | 12 | 0 |
| reload, поколение 1 → 2 | 12 | 0 |
| pair, hoth3 → t2_rogue | 25 | 0 |

## Покрытие и границы

[Все 34 BSP](coverage.csv) проверены по SHA-256 из экспорта. Везде ровно
один info_player_start, ни одного misc_cubemap. В assets?.pk3 нет переопределений cubemaps/<map>/env.json.
Они имеют приоритет, затем R_LoadBSP ищет misc_cubemap, info_player_deathmatch,
info_player_start, info_player_duel, info_player_intermission до первого
непустого класса. Радиус без явного ключа равен 1000. При r_cubeMapping 0 и r_diffuseIBL 0 обычного захвата
нет. Для BSP индекс выбирается по центру сферы или коробки поверхности,
для моделей, включая Ghoul2, по точке объекта через R_CubemapForEntity.
Специальные пробы воды и стекла не являются общими. R_CubemapForPoint ищет ближайший центр в пределах WORLD_SIZE,
без проверки стен. Для MD3, IQM, Ghoul2 и скелетных моделей индекс
кешируется по сцене и точке. У персонажей при диагностике CHARACTER_SOURCES
маска 16 разрешает вклад окружения. Радиус используется для параллакса.
Наличие индекса ещё не означает вклад. Нужен подходящий проход lightall
с per-pixel specular, разрешённые флаги вида и ненулевой вес BRDF.

В каждой первой позе survey сняты r_ssrDebug 8 и 11 при выключенных объектах.
Второй проход даёт фон без отражений эффектов на приёмниках. В CSV показаны
число пикселей с положительной разницей хотя бы по одному каналу, число
выше 2/255, максимум и разность линейного hdrY в центральной области.
На всех картах она положительна. На kor1, t3_rift, taspir2, vjun3 пик
после тонмаппинга всего 1–2/255. Это выборка одного вида, не процент
покрытия всей карты. Столбец room указывает наличие пилота на карте.
Все шесть групп tour0…tour30 пересняты одной сборкой EA2D165F.
Столбцы surfaces, unbounded, unmatched и assigned измерены в
R_AssignCubemapsToWorldSurfaces до слияния и отбора материалов.
Из 281561 поверхности 1441 без сферы или коробки пропущена, 0 ограниченных
остались без кандидата, 280120 получили индекс. Счётчики относятся к
общей пробе. Локальная подмешивается по позиции фрагмента, без переназначения.
В остальных 30 BSP нет проверенной коробки и SHA в таблице пилота.

Четыре комнаты в tr_bsp.cpp привязаны к полному хешу BSP. Геометрическая
проверка в report_lightscene_reflections.py отделяет каждый статический
solid brush плоскостью от внутренней коробки до 55,99 единицы по вертикали.
Пол в 56 единицах от центра, затухание заканчивается на 57. Боковая полоса
плавного смешивания занимает 32 единицы. Верхний переход занимает 24
единицы от +32 до +56, нижний от −56 до −57 сохраняет вес пола.
При длине скорректированного луча меньше 0,05 вклад плавно снижается
до нуля. Неположительная опорная яркость в alpha возвращает штатную пробу. Это консервативная область, без
трассировки движущихся дверей, моделей и патчей. Вне неё остаётся штатная
проба. Неизвестный BSP, отсутствующий снимок, отключённый HDR, недостаток
текстурных блоков или лимита проб оставляют прежний путь. Для проверки
использованы kor2 и отдельная загрузка hoth3 без JSON.

Локальная cubemap хранится отдельно от массива назначения, не меняет
слияние поверхностей и diffuse irradiance. Шесть граней снимаются на загрузке
перед публикацией ламп, со статическим освещением BSP и видимыми материалами.
Вызов R_RenderCubemapSide использует нулевой refdef, FOV 90, цветовой масштаб 1,
отключённое сравнение, VPF_NOVIEWMODEL, VPF_NODIFFUSEIBL и VPF_NOCUBEMAPS.
Без HUD, оружия, дополнительных отражённых проходов и экранной экспозиции.
Каждая грань завершает сцену и синхронизирует кадр. Изображение становится
доступно после свёртки. RB_PrefilterEnvMap строит исходные mip и фильтрует уровни 0…6,
сохраняя опорную яркость из существующего R_LightForPoint в alpha.
Локальная выборка использует те же roughness mips
и нормализацию по освещённости, смешивается до BRDF. В SSR записан именно
смешанный вклад C. Композит добавляет SSR.rgb × W × strength и вычитает
C × confidence × strength. SSR.rgb уже содержит confidence. Аналитический
блик в C не входит. Отдельный член эффектов сохранён.

## Измерения

Ручная камера, 480×270, f/12, ISO 100, 16 мс, r_captureShaderTime 1000.
Центр HDR x=191…287, y=107…161. Линейная яркость до тонмаппинга.
В каналах debug возможен фон от других проходов.

| Карта | Debug 8 штатный | Debug 8 пилот | Diffuse в обоих | Изменено пикселей debug 8 |
|---|---:|---:|---:|---:|
| hoth3 | 0.00266122 | 0.00416180 | 0.30827308 | 118753 |
| t2_rogue | 0.00039550 | 0.00026072 | 0.06244822 | 78626 |
| vjun3 | 0.00007106 | 0.00031628 | 0.03965874 | 112575 |
| taspir1 | 0.00543712 | 0.00528480 | 0.04314124 | 92123 |

В pilot/control кадры diffuse совпали побайтно на всех четырёх картах.
В pilot повтор и reload совпали с первым основным кадром на каждой
карте после завершения экранного перехода. В lamp/base на hoth3
изменилось 91096 пикселей итогового вида, в соседнем тестовом помещении
(10218, −2904, −126) 0 в итоговом виде и 0 в debug 8. При повороте камеры
через границу в edge0, edge3 и edge6 изменялось 78745, 59091 и 43091 пикселей.
При r_lightScene 0 с дочерними флагами и при их отключении
совпали основной кадр, debug 8 и 9. В предыдущей матрице родители 0 и 1
дали идентичные основной кадр и debug 8.

На hoth3 без IBL и SSR specular равен 0.01573538, итог 0.32307940.
SSR без cubemap дал тот же итог на этом матовом участке. С одной локальной
cubemap и с гибридом итог 0.32630942, specular 0.01896772. Добавка к
specular 0.00323234. На мокром полу vjun1 в полосе y=76…264 из 10426
пикселей ненулевой confidence изменилось 9994, из 80294 нулевой только 16,
максимум на один уровень. Это разные кадры с дождём. В области y=100…259
код roughness равен 25/255 против 235/255 на металлическом полу hoth3
в испытании с AutoPBR. В vjun1 работает обычная запасная проба.

| Прямой specular без IBL | Штатная IBL | Локальная IBL | Итог |
|---|---|---|---|
| ![](noibl-specular.png) | ![](rollback-cube.png) | ![](transition-cube.png) | ![](transition-final.png) |
| ![](transition-diffuse.png) | ![](metal-grazing.png) | ![](armor-final.png) | ![](transition-otherroom.png) |
| Diffuse | Металл | Броня | Другая комната |

| Мокрый пол | Roughness | Confidence |
|---|---|---|
| ![](wet-grazing.png) | ![](wet-grazingrough.png) | ![](wet-grazingconfidence.png) |
| ![](wet-grazingcube.png) | ![](wet-grazingraw.png) | ![](wet-grazinghybrid.png) |
| Cubemap | SSR radiance | Гибрид |

## Потолочный светильник и предел идентификации

Контроль hoth3, ltc-341e9e8c63c26240, textures/hoth/light_ceiling.
Центр (7764.67, −1060, 399.75), направление (0,0,−1), правая ось (0,1,0),
размер 50.66 × 49.34, цвет Y1 (1.084700, 0.987077, 0.878607), 10261.61 нит.
В build/lsr3/lamp и masked использован один экспорт из 430 источников.
В отдельной диагностической DLL в сгенерированных generic и lightall только
для glow-слоя обнулялись out_Color.rgb и out_Glow.rgb в пределах
abs(worldPosition − center) < (24.67,25.33,2) по всем осям. Условие
u_EnableTextures.x > 0.5. Никакие файлы материалов или списки не менялись.
Маска не входит в поставляемый рендерер. Скрипт tools/rend2/build_lightscene_lamp_test.py сверяет
ID, форму и материал. Он временно меняет только сгенерированный
glsl_shaders.cpp в отдельной сборке MSVC, собирает rdsp-lamp-test.dll
и восстанавливает исходный файл. Использовать в одноразовой сборке без
параллельной компиляции. Для теста нужен отдельный профиль, только hoth3.
Маска удаляет glow-слой, базовый материал остаётся виден.
Камера в начале коробки hoth3, yaw 51, pitch −77 на светильник и 84 на пол.

| Среднее HDR Y | Видимый glow | Без glow |
|---|---:|---:|
| Светильник | 1.49113330 | 1.21727570 |
| Пол, светильник за кадром | 0.46238694 | 0.46214541 |
| Debug 8 на полу | 0.00501948 | 0.00477738 |
| Diffuse, стандартный ракурс | 0.30827308 | 0.30827308 |
| Прямой specular пола без IBL и SSR | 0.018175888 | 0.018175888 |
| Итог пола без IBL и SSR | 0.45787289 | 0.45787289 |
| Debug 7 на полу | 0.00049859812 | 0.00049859812 |

| Видимый glow | Маска glow | Итог на полу |
|---|---|---|
| ![](lamp-lamp.png) | ![](masked-lamp.png) | ![](lamp-mirror.png) |
| Прямой блик | IBL | SSR |
| ![](direct-mirrorspec.png) | ![](lamp-mirrorcube.png) | ![](lamp-mirrorraw.png) |

[Код roughness пола](lamp-mirrorrough.png) равен 255 в центре, SSR там
не замещает IBL. Малый фон debug 7 не доказывает попадание луча.
Разность HDR Y на полу 0.00024153, в IBL 0.00024210.
Изменение видимой эмиссии действительно попадает в IBL. Маска геометрическая.
После фильтрации texel не содержит ID. По этим данным нельзя отделить
вклад именно этого LTC от других выбранных ламп и отражённого окружения.
Уникальный дубль не доказан. Коррекция не применяется, эмиссия основного
вида и отражённый свет на стенах сохранены.

Результаты выше получены со встроенными GLSL.

## Загрузка внешних GLSL

На SP до исправления (b4b114130) с r_externalGLSL 1 и r_cubeMapping 0
процесс падал до чтения BSP. При отсутствии glsl/generic.glsl
FS_ReadFile вернул −1 и нулевой указатель. LoadProgramSource принял
ненулевой размер за успех. Первое чтение text[i] дало 0xC0000005
по адресу 0. Стек рендерера с символами от места сбоя

```text
ParseProgramSource+0x54
LoadProgramSource+0x9d
GLSL_LoadGPUProgramGeneric+0x7f
GLSL_RunStartupLoaders+0x89
GLSL_LoadGPUShaders+0x3a9
R_Init+0x3f5
RE_BeginRegistration+0xe
```

Если файл программы отсутствует, пуст или содержит неполный набор стадий,
загрузчик использует встроенную программу. Полные внешние исходники
с CRLF приводятся к LF перед разбором маркеров. В режиме 1 выделяем
2 МиБ временной памяти для исходников, поскольку одновременные копии
lightall и его локального варианта превышают 512 КиБ. Ошибки компиляции
GLSL по-прежнему обрабатывает штатный компилятор.

В скрытом SP на hoth3 проверены 105 файлов из shared/rd-rend2/glsl.
Для LF и CRLF все 12 кадров с cubemap совпали побайтно с режимом 0.
Без cubemap пустой lightall.glsl и generic.glsl только с вершинной
стадией дали те же 12 кадров, что и профиль без внешних файлов.
После обновления базы до 227040b4a повторный запуск без файлов
завершился с кодом 0. В двух запусках с полным набором файлов
совпали все 11 кадров между режимами 0 и 1, включая diffuse, specular
и кадр после r_lightSceneReload. В режиме 1 журнал подтвердил разбор
внешнего lightall.glsl. MP проверен только компиляцией.

Для повторения из корня репозитория нужны экспорт hoth3 и папка SP
в $bin. Каждому запуску нужен новый каталог. Первый случай воспроизводит
условия сбоя, следующие два сравнивают одинаковый набор файлов при
выключенной и включённой загрузке внешних программ.

```powershell
$test = 'tools/rend2/capture_lightscene_reflections.py'
python $test build/glsl-missing --bin $bin --external-glsl 1 --cube 0 --room 0 --energy
python $test build/glsl-off --bin $bin --external-glsl 0 --shader-dir shared/rd-rend2/glsl --energy --reload
python $test build/glsl-on --bin $bin --external-glsl 1 --shader-dir shared/rd-rend2/glsl --energy --reload
```

## Мокрый пол без кубмап и матовая стена

| vjun1 | SSR 0 | SSR 1 |
|---|---|---|
| cube 0 | ![](wetOff-grazing.png) | ![](nocube-grazing.png) |
| cube 1 | ![](wetCube-grazing.png) | ![](wetBoth-grazing.png) |

В полосе y=76…264 без кубмап debug 8 совпал с фоновым debug 11
побайтно. При сравнении [гибрида без кубмап](nocube-grazinghybrid.png)
с debug 8 изменилось 9834 из 10426 пикселей с ненулевым confidence.
При нулевом confidence изменились три пикселя на один уровень.
Центральный HDR Y равен 0.0298678 без кубмап и 0.067630518 с ними
при обоих значениях SSR. Эта область пропускает экранный блик,
поэтому для проверки использована вся полоса.

[Стена hoth3](wall.png) справа от двери, x=410…449, y=95…165.
В AutoPBR код roughness 235/255, confidence 0, debug 8 от 21 до 38
по RGB. В этих кадрах roughness и confidence измерены по отдельным
экранным debug 2 и 6, не по HDR Y, который для них хранит обычный вид.

## Стоимость

Одна дополнительная RGBA16F 256² × 6 с полной цепочкой mip занимает
4194288 байт без учёта драйвера. Временные цели общие со штатным захватом.
В build/lsr3/pilot время команд захвата и свёртки 1386, 74, 66 и 271 мс по порядку карт.
Предыдущий замер в build/ls-photo/finalrooms дал 726, 24, 18 и 15 мс.
В повторных запусках hoth3 39 и 40 мс. Первый запуск может включать
компиляцию. Это время CPU до отправки команд, не изолированный GPU-таймер.

Новая сборка, hoth3, RTX 2060, 480×270, SSR включён, по 480 интервалов.
В build/lsr3/time0…time3 порядок выкл/вкл/вкл/выкл. Средние
1.8043 / 1.7346 / 1.9295 / 1.6930 мс, p95 2.9157 / 2.3768 / 3.3467 /
2.3458 мс. Разность средних +0.0834 мс меньше разброса повторов.
В обоих тёплых запусках захват занял 41 мс. Это не гарантия для других GPU.

Предыдущая версия пилота, RTX 2060, 480×270, hoth3, SSR включён. По 480 полных интервалов кадра
r_sunShadowBenchmark, порядок выкл/вкл/вкл/выкл, каталоги time0…time3.
Средние 1.6395 / 1.6606 / 1.6791 / 1.6547 мс, p95 1.8182 / 1.8342 /
1.9055 / 1.8259 мс. Разность средних около +0.023 мс. Это оценка на этом
виде с шумом от CPU и драйвера. Дополнительная выборка cubemap только
внутри коробки, проверка границы выполняется и за её пределами.

## Повторение

В корне репозитория нужны build/relighting/lightscene/maps и survey/index.json
для обхода. Папка bin содержит openjk_sp.x86_64.exe, rdsp-rend2_x86_64.dll,
jagamex86_64.dll, SDL2.dll и rend2_glslc.exe. Используйте новый каталог
результатов. Скрипт откажется перезаписывать старый. SW_HIDE задаётся
при создании процесса, r_hiddenWindow 1 и r_offscreenPresent 1 передаются
в командной строке вместе с собственным fs_homepath. MP не запускается.

~~~powershell
$build = 'build/room-build'
cmake -S . -B $build -G "Visual Studio 16 2019" -A x64 -DBuildMPRend2=ON -DBuildSPRend2=ON -DUseInternalSDL2=ON
cmake --build $build --config Release --target rdsp-rend2_x86_64 rd-rend2_x86_64
$bin = "$build/Release"
# В тесте использованы существующие SP exe, game DLL и SDL2
Copy-Item build/lsfix/Release/openjk_sp.x86_64.exe,build/lsfix/Release/jagamex86_64.dll,build/lsfix/Release/SDL2.dll $bin
python tools/rend2/build_lightscene_lamp_test.py $build
$run = 'tools/rend2/capture_lightscene_reflections.py'
$out = 'build/room-review'
python $run --bin $bin "$out/pilot" --maps hoth3 t2_rogue vjun3 taspir1 --reload --energy
python $run --bin $bin "$out/control" --maps hoth3 t2_rogue vjun3 taspir1 --room 0 --energy
python $run --bin $bin "$out/base" --room 0 --energy --motion
python $run --bin $bin "$out/lamp" --energy --motion --lamp
python $run --bin $bin "$out/direct" --energy --cube 0 --ssr 0 --lamp
python $run --bin "$build/lamp-test" "$out/masked" --energy --lamp
python $run --bin "$build/lamp-test" "$out/maskdirect" --energy --lamp --cube 0 --ssr 0
python $run --bin $bin "$out/cube" --ssr 0
python $run --bin $bin "$out/ssr" --cube 0
python $run --bin $bin "$out/empty" --empty --room 0 --ssr 0
python $run --bin $bin "$out/off" --local 0 --room 0 --ssr 0
python $run --bin $bin "$out/legacy" --scene 0
python $run --bin $bin "$out/validate" --scene 1
python $run --bin $bin "$out/missing" --missing
python $run --bin $bin "$out/rollback" --scene 0 --room 0 --local 0
python $run --bin $bin "$out/wall" --materials --wall
python $run --bin $bin "$out/metal" --materials --wet
python $run --bin $bin "$out/wetOff" --maps vjun1 --materials --wet --cube 0 --ssr 0
python $run --bin $bin "$out/nocube" --maps vjun1 --materials --wet --cube 0
python $run --bin $bin "$out/wetCube" --maps vjun1 --materials --wet --ssr 0
python $run --bin $bin "$out/wetBoth" --maps vjun1 --materials --wet
python $run --bin $bin "$out/armor" --actor
python tools/rend2/check_lightscene_reflections.py $out
foreach ($i in 0..3) {
    $room = @(0,1,1,0)[$i]
    python $run --bin $bin "$out/time$i" --benchmark --room $room
}
$maps = @(Get-ChildItem build/relighting/lightscene/maps -Filter '*.lightscene.json' | Sort-Object Name | ForEach-Object { $_.Name.Split('.')[0] })
for ($i=0; $i -lt $maps.Count; $i+=6) {
    $group=$maps[$i..([Math]::Min($i+5,$maps.Count-1))]
    python $run --bin $bin "$out/tour$i" --survey --maps $group
}
python tools/rend2/report_lightscene_reflections.py 'C:/Program Files (x86)/Steam/steamapps/common/Jedi Academy/GameData/base' $out
~~~

Отчёт требует Pillow. Для измерений без мокрых материалов и персонажей
статические позы четырёх пилотов проверяются на побайтный A/A после паузы
для завершения dissolve. Новый прогон в build/lsr3, предыдущие в build/ls-photo.
Сборка от b4b114130 с изменениями отражений, до независимой правки
tr_ltcshadow.cpp задачи 06 и исправления внешних GLSL. SHA-256 SP EA2D165FBDB3EBD6E6100D007C826C92DA01A5298BF564CE849F607B3031672E,
MP FF85EF2EFEE65A6FE458A12128A500B5BB98D043FF76E1913E7DC8073D96C31C.
MP только собран. В каждом home/OpenJK сохранены autoexec_sp.cfg, qconsole.log
и screenshots. Скрипт исходной расширенной матрицы лежит в build/replay-ls.py.
