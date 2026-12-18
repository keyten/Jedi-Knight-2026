# LightScene 06. Видимость и рассеяние

Обе настройки по умолчанию равны 0, диапазон 0–1, CVAR_LATCH без ARCHIVE.
Нужны vid_restart, r_lightScene 2, r_lightSceneLocal 1 и успешно опубликованная сцена.
Режим 1 только проверяет вход. Режим 0 игнорирует дочерние флаги.
r_lightSceneShadows управляет видимостью прямоугольников, r_lightSceneFog
разрешает локальное рассеяние. Можно включать независимо.

## Настройка в отдельном профиле

Пример для загруженной через VFS карты с подходящим maps/<map>.lightscene.json.
Указанные ниже зависимости пользователь выбирает явно. Сохраните старые значения
зависимостей перед экспериментом, если используете постоянный профиль.

~~~cfg
set r_lightScene 2
set r_lightSceneLocal 1
set r_lightSceneShadows 1
set r_lightSceneFog 1
set r_forwardPlus 1
set r_ltcAreaLights 1
set r_ltcStaticShadows 2
set r_dynamiclight 1
set r_dlightMode 2
set r_depthPrepass 1
set r_drawfog 1
set r_volumetricFog 2
set r_volumetricAreaLights 1
set r_volumetricFogDlightShadows 1
set r_volumetricFogDlightScale 1
set r_volumetricFogStaticScale 0
vid_restart
~~~

Для spot нужны r_spotLights 1, а для масок также r_lightSceneCookies 1 и
r_spotLightCookies 1 (2 для RGB). Канал fog не создаёт среду.
Используйте существующий объём или явно включите r_volumetricFogHeight 1.
В devmap проверяйте r_lightSceneInfo, r_ltcShadowStats и r_vfogLightStats.

Откат адаптера с сохранением остальных настроек профиля

~~~cfg
set r_lightSceneFog 0
set r_lightSceneShadows 0
set r_lightSceneLocal 0
set r_lightScene 0
vid_restart
~~~

Чтобы вернуть исходное окружение вместе с настройками зависимостей, запустите
игру с исходным fs_homepath.

## Владение и ограничения

* До отбора источников адаптер фиксирует допуск fog и direct. На полном bake
  diffuse мира и объектов остаётся у прежнего тракта. Тень действует только на
  выделенный вклад LTC, включая блик. Для direct сохраняются ограничения
  проверенного unbaked-входа. Indirect, купол и диск этот адаптер не подменяет.
  В тумане солнце остаётся у исходного тракта. Ещё одного диска нет.
* Если r_volumetricFogStaticScale не ноль, в журнале появится
  «unsplit baked grid». Решение сохраняет базовый свет тумана и исключает
  локальную инъекцию LightScene. Нулевой масштаб отключает всю запечённую
  сетку тумана, включая её непрямую часть. Это экспериментальный режим.
  Активные ShaderAnimation, ShaderStages, CompilerLights, AdditiveLights или
  PatchLights дают «unsplit material emitters». Внешние динамические источники
  имеют приоритет при переполнении кластера. Сцена не восстанавливает лампы
  из статистики и не добавляет автоматический список карты.
* Отбор использует пересечение области влияния с видом, без запроса видимой
  поверхности. Источники только с fog занимают общий бюджет LTC или dlight.
  Кластер вмещает 32 света. Rect использует телесный угол и четыре выборки,
  tube приближён площадью проекции капсулы с фазой в ближайшей точке.
  Point и spot используют фотометрию адаптера, spot также профиль конуса и
  поворот cookie. Raster и compute используют общий volumetric_inject.glsl.
* Тени поддержаны только для rect. LTC 1 даёт статический мир, LTC 2 добавляет
  до четырёх динамических наложений для Ghoul2 и движущихся brush-моделей.
  До 64 статических слотов с учётом лимитов GL, один новый за кадр.
  Каждый слот занимает 4 × 6 × 128² × 2 байта = 768 КиБ глубины.
  Нужен существующий атлас. r_emitterShadows имеет собственную политику
  и исключает эти слоты. Тени в среде требуют также доступных карт dlight.
  При ожидании слота затеняемый прямоугольник пропускается в тумане.
  За пределами бюджета динамических наложений остаётся статическая видимость.
  Нет новых RT-теней и теней для tube, spot или point.
* Хеш включает полные ID и SHA-256 мира и сцены, геометрию проекции, параметры
  смещения, режим видимости и поколение кастеров. Маска видимых комнат
  камеры не используется для статических теней LightScene. Глубина мира
  отрисовывается без отсечения по этой маске. Подвижные объекты
  перерисовываются отдельно. Пустая грань получает команду очистки.
  Строки «LightScene id=…» показывают канал, недоступную форму, отбор и состояние
  слота. «LightScene fog history key changes» считает изменения ключа среды.

## Воспроизведение на Windows

PowerShell из корня рабочей копии. Нужны MSVC 2019, Python с numpy и w64devkit.
Внешняя рабочая копия содержит stock/base и позы survey. Тестовая DLL с seed
1705 описана в rend2-lightscene-grid.md. Выберите новый каталог для каждого прогона.

~~~powershell
$env:PATH = "C:/Users/Keyten/Desktop/projects/OpenJK/build/toolchain/w64devkit/bin;$env:PATH"
$py = "$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe"
& $py -m projects.relighting.export_lightscene
cmake -S . -B build/msvc -G "Visual Studio 16 2019" -A x64 -DBuildSPRend2=ON -DBuildMPRend2=ON -DBuildSPRdVanilla=OFF -DBuildMPRdVanilla=OFF
cmake --build build/msvc --config Release --target rdsp-rend2_x86_64 rd-rend2_x86_64 --parallel 3
& $py tools/rend2/test_volumetric_area_lights.py
& $py tools/rend2/test_volumetric_compute.py
& $py tools/rend2/test_rt_shadows_gl.py
$ref = "$HOME/Desktop/projects/OpenJK-rend2"
$seed = "$HOME/.codex/worktrees/sh-grid/OpenJK-rend2/build/grid-accept/scene0-grid0-pbr0-missing0/home/base/jagamex86_64.dll"
python tools/rend2/capture_lightscene_visibility.py $ref build/visibility4 $seed
~~~

Второй прогон с обычным PBR и выключенной сценой

~~~powershell
python tools/rend2/capture_lightscene_visibility.py $ref build/visibility-legacy $seed --legacy
~~~

## Результаты проверки 18 декабря 2026

Экспортировано 34 файла, 9920 источников в previewEquivalent. Оба рендерера
собраны в Release x64. MP не запускался. В скрытом SP на hoth2 тестовый PK3
в отдельном профиле содержит 65 совпадающих rect в обратном порядке ID.
Включены только fog и shadows. Скриншоты 384 × 216 при fixedtime 16,
r_captureShaderTime 0, ISO 100, f/8, 0,016 с. Камера (-437, -7386, 986),
yaw 45°, pitch 12°. При переключениях r_volumetricAreaLights 1 → 0 → 1

| Показатель | Включено | Выключено | Возврат |
| --- | ---: | ---: | ---: |
| Отобрано rect | 65 | 0 | 65 |
| Светов в объёме до лимита кластера | 64 | 0 | 64 |
| Изменений ключа истории | 66 | 67 | 68 |
| MAE RGB8 относительно первого кадра | 0 | 19,219 | 0,079 |
| MAE с обоими новыми флагами 0 | 0 | 0,054 | 0,059 |

64 построения, 64/64 занятых слота, «atlas or build budget» для лишнего
источника. При обоих новых флагах 0 построений нет. Выборка на CPU с
повторным использованием ранжирования заняла 0,007–0,011 мс,
подготовка и загрузка списка 0,027–0,044 мс в двух контрольных кадрах.
Это отдельные замеры, полная стоимость GPU не измерялась.

После перехода на t3_stamp получено generation=2, period=interior, DHI=0,
DNI=0. Для hoth3 тест намеренно передал нулевой хеш BSP и получил
«BSP hash mismatch active=no», Local owner=legacy.

GPU-тесты проверили окклюзию прямоугольника, закрытие и открытие динамического
слоя, асимметричную cookie, дальность tube, четыре локальных варианта шейдера,
28 обычных комбинаций raster/compute/media и RT-видимость. В тесте двери
переключается содержимое слоя глубины. Отдельный прогон штатной двери описан ниже. Численная проверка локальных форм выполнена в compute,
для raster проверены сборка вариантов и общая регрессия переноса.
Экспортированные сцены не калиброваны для физических измерений.

При r_lightScene 0 на обычном PBR переключение дочерних флагов в двух
отдельных запусках дало MAE 0,00244, 0,00066 и 0,00023 RGB8. Побитового
совпадения нет. Журнал обоих запусков показывает ownership=legacy,
без LightScene BSP source и счётчика истории. Тест допускает MAE ниже 1.

## Дверь Hall_Entrance на Hoth2

~~~powershell
python tools/rend2/capture_lightscene_visibility.py $ref build/visibility-door $seed --door
~~~

Скрытый SP, исходный BSP, все 153 записи LightScene карты, бюджет 32 лампы
LTC, 4 динамических слота. Камера (6352, −2550, 663), yaw −90°, pitch 1°,
640 × 360, ISO 100, f/5,6, 0,016 с, fixedtime 16. Включён высотный туман.
Команда use Hall_Entrance снимает блокировку. Игрок входит в область
срабатывания и отходит, створки *67 и *68 перемещает игра. Индикаторы
на створках позволяют определить состояние независимо от яркости тумана.

На участке x=248…391, y=135…244 от левого верхнего угла средняя яркость
RGB8 (веса 0,2126 / 0,7152 / 0,0722) составила 31,18 → 54,22 → 31,18.
До исправления после закрытия она кратковременно падала до 8,31.
Смена areamask сбрасывала статические кубы всех ламп. Пока шла их повторная
постройка с лимитом одна лампа за кадр, вклад в туман пропадал.
После исправления максимум MAE RGB8 в области двери среди записанных кадров
после закрытия снизился с 22,20 до 0,00. За интервал от открытой двери
до закрытой счётчик построений изменялся с 65 до 100 до исправления
и остался равен 38 после. Динамическая видимость панели panel-5891-0
обновлялась во всех трёх состояниях. Режимы 1 и 2 r_ltcStaticShadows
сравнивались отдельно с одной этой панелью при усилении света в тумане ×3.
При закрытой двери яркость составила 38,14 без динамической тени и 8,03
с ней. При открытой двери оба режима дали 67,03.
