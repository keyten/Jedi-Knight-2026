# 17 · Единый профиль SH для rooms15

Проверены **локальные** сетки 15 карт. Все 34 сцены прошли входной контроль. Архив содержит разреженные тестовые области и не предназначен для установки. Игровые данные и художественные источники не менялись.

## Запуск из корня отдельного дерева

Нужны Python 3.12, NumPy, SciPy, Pillow, embreex и доступ к каталогам исходных JSON и PK3. Для этого запуска использованы зависимости из основной папки и уже собранные там SP engine/game. Рендерер и glslc берутся только из новой сборки. При другом окружении укажите свои пути.

~~~powershell
$main = "C:/Users/Keyten/Desktop/projects/OpenJK-rend2"
$base = (Resolve-Path "$main/../OpenJK/build-rend2/base").Path
$py = "$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe"
$env:PYTHONPATH = "$main/build/relighting/rooms4-lib;$main/build/relighting/rooms5-lib"
$src = "$main/build/relighting/rooms15/after"
$cm = "$main/../OpenJK/build/toolchain/w64devkit/bin/cmake.exe"
& $cm -S . -B build/msvc -G "Visual Studio 16 2019" -A x64 -DBuildSPRend2=ON -DBuildMPRend2=ON -DBuildCharacterCullTests=ON
& $cm --build build/msvc --config Release --target rdsp-rend2_x86_64 rd-rend2_x86_64 rend2_grid_fixture --parallel 3
~~~

Одна команда для согласованного комплекта с выбранными картами. Для нового набора задайте новый Output. Без Maps используется список 15 карт из [скрипта](../../../tools/rend2/sh17.ps1).

~~~powershell
& ./tools/rend2/sh17.ps1 -Main $main -GameBase $base -Python $py -Output build/subset17 -Maps t2_dpred,t1_fatal,t3_rift
~~~

Для полной локальной проверки в чистых каталогах build/verified17, build/sh17 и build/sp17* используйте следующую команду. Без Review она только строит комплект. Replay использует приватные копии файлов, отдельный fs_homepath для каждого режима, SW_HIDE, CREATE_NO_WINDOW, r_hiddenWindow 1, r_offscreenPresent 1, r_fullscreen 0. Только SP. MP проверен компиляцией.

~~~powershell
& ./tools/rend2/sh17.ps1 -Main $main -GameBase $base -Python $py -Review
~~~

Низкоуровневая команда по умолчанию читает assets0…3 и оставляет маски и пилоты выключенными. Вместо point допустим bilinear. Для игрового профиля один открытый каталог ресурсов передаётся в проверку BSP, материалы, cookies, v2, SH1, OC01, splits и повторную проверку кэша. Пример восстановления в пустую папку и повторной упаковки с проверкой SHA-256 приведён ниже.

~~~powershell
$maps = 't3_stamp t2_dpred t1_inter hoth3 kor1 kor2 academy1 t2_wedge t1_fatal t3_rift t2_rancor t3_hevil taspir1 vjun2 hoth2'.Split(' ')
& $py -m projects.relighting.sh17 $src build/verified17-restored --game-base $base --alpha point --pilots --spot-pair --package --maps @maps --restore build/verified17/local.zip --sha256 c0fc7dcefb23afe1b207a91d211b50b4ff1fb9ec064d751234f365db7c32a5f1
~~~

**Будущая кампания.** Команда не проверена в режиме --full. Автоматическая проверка разрешений отклонила даже пробу с одной t1_inter из-за запрета запекать кампанию. До массового запуска проверить бюджеты и выбор целей на отдельных полных картах. В команде ниже нет экспериментальных support и field.

~~~powershell
$all = (Get-Content "$src/manifest.json" -Raw | ConvertFrom-Json).PSObject.Properties.Name
& $py -m projects.relighting.sh17 $src build/campaign17 --game-base $base --full --alpha point --package --maps @all
~~~

## Вход и подписи

* Основа c18436742. Снимок 10b65ac3c содержит рабочие зависимости пекаря. В 754f5cc3f перенос, включая прямоугольники и трубы, проходит через visibility. Размещение, поиск пола, связность и OC01 продолжают читать геометрию без масок. Локальные правки основной папки, в частности отдельная коррекция rectIntegral, эксперимент GridReceiver и правки художественных карт, не перенесены поверх снимка. Новый профиль не использует старые grid или rooms15-alpha16-input.zip.
* Зафиксирован SHA-256 исходного manifest, проверены размеры, имена, SHA-256 JSON и BSP. Для t1_fatal сверены 35 уникальных ids, алгоритм facet-solid-angle-v1, glass, байты common.shader и sglass2.png, пропускание 0,8043294270833333. Проверены все 35 привязок через configure. В новом manifest изменяются только code и baker по байтам текущих файлов. После изменения этих файлов заново выпустить вход через sh17.
* Разрешены assets0…3, improv_10…13_materials и improv_30_content по возрастанию приоритета. Нет improv_20_lightscene и zz_t1_fatal_caps. Ни одна сцена и ни один grid не берутся из PK3. Проверка which в SP подтвердила shaders/hiddenevil.shader, rocky_ruin.shader и taspir.shader из assets1.pk3. Шесть PNG blue_grate, frameblue_grate, grating, floorgrate, grate2, newgrate пришли из improv_10_materials.pk3. Полные пути и SHA-256 в grid.alpha.json. Контроль SP сверяет приоритет файлов с измерениями.
* При несовпадении зависимостей кэш отклоняется. Используйте свежий Output. Для восстановления требуется доверенная сумма ZIP. Входной manifest со всеми сценами находится в build/verified17/input, внутри локального ZIP лежат manifest и только 15 выбранных сцен с файлами и квитанциями. Хеши SHA-256 контролируют целостность, цифровой подписи издателя нет.

| Файл | SHA-256 |
|---|---|
| rooms15/after/manifest.json | 97fbf5f1fa86707f89be8f0e5c6c7f83514a3c40f45d5693a86ef083dd046b3b |
| verified17/input/manifest.json | e1a5a5a5408727e97de33bbf2a6634499ce955ae7429f8969deef351246f0089 |
| tube_surface.py | e2d0b9f2757ed01ea668bc9e4422491ae3180a036eb65db91088065b1daeca4f |
| bake_grid.py | 13913cea8a0358086df39025e8358fe4925d5d43a9bf49370fc1bf8f4cd0c456 |
| local.zip и восстановленный local.zip | c0fc7dcefb23afe1b207a91d211b50b4ff1fb9ec064d751234f365db7c32a5f1 |
| SP rdsp-rend2_x86_64.dll | 439a3a8be3c2e41e9547ac0ccb7ed9abffab8e03933cf3e791b3a430dfc75531 |
| MP rd-rend2_x86_64.dll | 78ccb9830a87aa248bb47796a7e1234523c9f21ead91ffae7ff91c9e86f41034 |

## Измерения

Среднее линейное Y для коэффициента 0 до масштаба 0,0001. Один bounce. Одинаковые источники, cookies и позиции в каждом сравнении. Время относится к bake на точках, исключает чтение ресурсов и загрузку карты. Память представляет накопительный пик рабочего набора одного процесса Windows, поэтому по ней нельзя судить о разнице в цене фильтров. [Исходные значения и хеши](17-measure.csv).

| Карта | N | Режим | direct | bounce | DC | МиБ | с |
|---|---:|---|---:|---:|---:|---:|---:|
| hoth2 | 72 | opaque | 1080.80 | 1201.05 | 2281.84 | 437.30 | 0.06 |
| hoth2 | 72 | point | 1080.80 | 1201.05 | 2281.84 | 437.30 | 0.04 |
| t2_dpred | 180 | opaque | 366.93 | 49.45 | 416.38 | 437.30 | 6.04 |
| t2_dpred | 180 | point | 417.76 | 62.33 | 480.09 | 437.30 | 4.76 |
| t2_rancor | 216 | bilinear | 723.68 | 266.72 | 990.40 | 437.30 | 3.79 |
| t2_rancor | 216 | opaque | 585.96 | 210.74 | 796.70 | 364.70 | 3.23 |
| t2_rancor | 216 | point | 722.66 | 266.98 | 989.65 | 437.30 | 4.21 |
| t3_hevil | 170 | opaque | 388.25 | 78.53 | 466.78 | 437.30 | 4.32 |
| t3_hevil | 170 | point | 432.12 | 91.19 | 523.32 | 437.30 | 5.17 |
| taspir1 | 119 | opaque | 102.19 | 18.56 | 120.75 | 437.30 | 0.91 |
| taspir1 | 119 | point | 103.03 | 19.22 | 122.25 | 437.30 | 0.91 |
| vjun2 | 18 | opaque | 877.82 | 40.26 | 918.08 | 203.40 | 0.58 |
| vjun2 | 18 | point | 877.82 | 40.26 | 918.08 | 255.00 | 0.48 |

На t2_rancor объединены 108 точек персонажа и 108 поверхности. Повторён игровой результат REVIEW15 989,65, штатные текстуры в той ревизии давали 979,90. Рост связан с альфой фактических PNG. На t2_dpred, t3_hevil, taspir1 использованы локальные точки с обеих сторон маски на расстоянии 32, отфильтрованные по свободному пространству. В ревизии free64 описывал выход лучей ламп. Средние DC этих проб нельзя распространить на всю карту. На hoth2 и vjun2 совпали также байты grid.bin. grid.pos одинаков внутри каждого сравнения.

До сравнения vjun2 отдельная диагностическая трасса 18 × 2048 направлений нашла 1193 пересечения исключённых CONTENTS_TRANSLUCENT раньше штатного препятствия. Из них 1192 dark_dust, одно glass_security_hex. Решётки в этой выборке не встретились. Это счётчик пересечений, а не оценка светопропускания стекла. Исключённые поверхности не добавлялись в рабочую BVH.

Дополнительно проверены все 32 641 луч переноса тех же 18 точек. На 4141 луче до штатного препятствия либо конца сегмента встретился только dark_dust. Из них 3757 имели свободный путь до источника, неба либо промаха. Вычисленные DC не изменились. Пересечения с исключёнными решётками не обнаружены и на этих лучах.

~~~powershell
& $py -m tools.rend2.sh17_vjun build/verified17/input build/sh17/measure/vjun2 $base
~~~

## Совместимость и скрытый SP

| Выбор | Зависимости и поведение |
|---|---|
| Основной v2 + SH1 | SHA-256 сцены, BSP, базы, payload SH1. Маски офлайн, их квитанция связана с базой и настройками SH1. Форматы движка сохранены. |
| 12, 8bbde8453 и cb9f232b4 | GridLowerBoundary проверяет LB01 по v2, SH1, OC01 и при split по OD02. Не применяется вместе с активным RX01 или парой. |
| 13, 5a1593403 | GridSupportField выбирает support/ при загрузке SH1 и зависимых файлов. Старый runtime recovery остаётся отдельным. |
| 14, 9bc26abd7 | GridEmptyStyles допускает только пустые каналы с достаточным DC. Порог 0,001. |
| 15, bbc0ce5c8 и b1f4d2d22 | Первая ревизия уже в основной ветке. GridField в SP выбирает field/, отключает sparse spot pair и сообщает об этом. В локальном опыте добавлены соседние ячейки шага 16 для принятых точек. |
| Оба пилота | Предупреждение и основной SH1 со своим OD02. Никакого последовательного наложения. |
| Отказ пилота | При отказе SH1 или запрошенной зависимости очищается состояние и повторяется загрузка основного набора. Основные дополнительные слои сохраняют прежний независимый fallback. |

Все имена Grid… имеют префикс r_lightScene. Все новые режимы выключены по умолчанию. GridGuard оставался 0, planes и tail не включались. Recovery не использовался для улучшения статистики.

* t1_inter и hoth3 дали 11/11 и 1/1 принятых запросов с LB01 вместо support/bounds. Для hoth3 DC 0,113884.
* t2_dpred (−1728, −2880, 312) перешёл с поддержки 0,195312 и отказа на 1 и DC 0,0184163. Основной OD02 на 142 узла, support на 185. При обоих cvar снова 142 и исходный отказ.
* На kor1 и kor2 все четыре контрольные точки сохранили legacy. Три получили style-dark, одна style. Это не демонстрация новых принятых точек.
* На academy1 и t2_wedge проверено по 35 запросов поперёк ячеек. Все приняты в обоих вариантах. Изменились 21 и 22 ответа соответственно. Максимум |ΔDC| 0,141318 и 0,029116. Это сравнение двух сеток на выбранных маршрутах, выигрыш в точности не установлен.
* t1_fatal (532, −2552, 4988) дал 0,0538577. Для t3_rift RX01 загрузил 222 записи и 5 треугольников. У второй пробы DC с RX01 0,0478055 против 0,0478017. На t3_stamp загружен OD03 для источников 150 и 192, 77 и 21 ненулевой узел.
* Все 20 строк Grid probe совпали с OD02 on/off на t3_rift, t1_inter, hoth3, kor1, kor2 и t1_fatal при остальных равных настройках. Это проверка ответов проб, не равенства пикселей. [Ответы SP](17-sp.csv) и [контрольные суммы](17-checks.json).

## Проверки и ограничения

Прошли 135 Python-тестов. Для двух тестов pipeline использован локальный build/relighting/trace.dll основной папки (SHA-256 6d378210445fd32b5b5d6dc4353a7b86f56dcf579c812df7fcc20cb1179711ed). Отдельно прошли 10 тестов test_tube_surface и test_rect_integral из рабочей папки с модулями нового дерева. Стенд rend2_grid_fixture прошёл синтетическую проверку OD02/OD03 и режимы --recovery и --rect.

~~~powershell
& build/msvc/Release/rend2_grid_fixture.exe --recovery
& build/msvc/Release/rend2_grid_fixture.exe --rect
& $py -m unittest -v projects.relighting.test_sh17 projects.relighting.test_adaptive projects.relighting.test_detail_grid projects.relighting.test_half_grid projects.relighting.test_alpha_visibility projects.relighting.test_grid projects.relighting.test_grid_boundary projects.relighting.test_support_refine projects.relighting.test_field_blocks projects.relighting.test_field_grid projects.relighting.test_field_motion projects.relighting.test_field_tail projects.relighting.test_full_grid projects.relighting.test_object_direct projects.relighting.test_physical_grid projects.relighting.test_pipeline projects.relighting.test_sh_campaign
& $py -m projects.relighting.test_sh17 build/verified17/local
~~~

Ветка использует изменённый Python reader, но старое поведение архивов без явного выбора профиля сохранено. Сведения о пакетах для каждого материала можно получить в build/sh17/measure/<карта>/point/maps/<карта>/lighting/grid.alpha.json. Проверки SP выполнялись отдельными командами скрипта Review, затем общий отчёт был построен по сохранённым журналам. Для повторения всего цикла нужны свежие каталоги сессий.

Сравнение нативных стендов c18436742 и текущей ветки через tools.rend2.sh17_native дало 114 побайтово одинаковых ответов. Максимальное отклонение от Python 1,85×10⁻⁶ после масштаба. На kor1 и kor2 подходящих строк для стенда нет, их проверял SP. Нативный стенд сравнивает интерполяцию, а не весь исходный исполняемый файл. Подготовленные ранее наборы для SP сверены с финальными по хешам всех grid-файлов.

Проверены отсутствие и усечение 17 видов файлов, включая квитанции и варианты пилотов, замена OD02 с пересчитанной внешней квитанцией и смена пакета с идентичной PNG. В SP принудительно проверены отсутствующие или испорченные SH1, OD02, OD03, RX01, LB01. На отказах повторно загрузился основной комплект. Общий checkLayer для некоторых ошибок RX01 печатает malformed grid.sh1. Вид отказа в этих тестах установлен по подменённому файлу и последующей успешной загрузке GridRect.

Остаются проверка полного объёма, оценка ошибок и швов на независимых маршрутах, прозрачные решётки vjun2 вне выборки, а также отдельная проверка совместимости с незакоммиченным GridReceiver. Перенос результатов planes и tail на всю кампанию не обоснован.
