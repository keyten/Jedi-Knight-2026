# SunArea на rooms5 и нагрузка от 24 персонажей

## Комплект

Вход — OpenJK-rend2 81fe1e5c1, rooms5 (34 BSP, SHA-256 manifest
`23b01c72eb4de7364e1b95a83b4127cfaca6d6f304cd47ece5efad6509c12599`).
Проверены manifest, сцены и BSP. Для десяти изменившихся сцен пересчитаны точки
и v2. Для 24 совпавших сцен взяты проверенные точки и v2 из 08C.
Все совместимые SH1 пересчитаны с учётом полного конуса и окрестностей пилотов.
Это выборки кампании 08C, покрытие ограничено тестовыми зонами.
Для установки в игру они не предназначены.

[По картам](sun-layers.csv) приведены шаги осей, SHA BSP, сцены, базы, настроек
и слоя, размеры, время и результаты. Сумма длительностей отдельных задач
bake/refresh — 1178,33 с, включая переиспользование, без подготовки точек и проверки.
При параллельном запуске она отличается от времени по часам.
28 SH1 содержат 37 043 дополнительных узла, всего 20 567 104 байта на диске.

- 16 карт содержат SunArea, 2300 ячеек с кольцом, 1053 треугольника.
- На 10 картах отсутствует направленный диск. На t1_inter и t2_dpred отбор не дошёл до ядра шага 8.
- hoth2, t1_rail, t2_rogue, t2_trip, t2_wedge и vjun1 остаются на v2 из-за осей, не кратных 64.

Нативный fixture проверяет маску четырёх лучей и площадь по четырём случайным
позициям на ячейку (seed 2026). У 1033 из 9200 позиций диск частично закрыт.
На шести картах с SunArea выборка захватила только крайние значения.
Абсолютная разность долей с Embree 4096 лучей p50/p95/max равна
0 / 0,00040276 / 0,00185448. Эталон тоже имеет погрешность квадратуры.
Это проверка вычисления диска, без оценки ошибок RGB или переноса на всю карту.

Локальный `build/rooms5-sh/rooms5-pilots.zip` содержит maps и layers.csv,
45 428 887 байт, SHA-256 `34d6aa4acd0e6cf971badd8277e23180795a833462d67fc67520823a2e091d7f`.
Время генерации в CSV меняется между запусками, сравнивать следует SHA слоёв.

## Воспроизведение

PowerShell, Python 3.12 с зависимостями relighting и Embree, OPENBLAS_NUM_THREADS
и OMP_NUM_THREADS равны 1. В build/msvc/Release использованы Release SP, renderer,
glslc, jagame и rend2_grid_fixture от указанной ревизии.
SHA-256 rdsp-rend2_x86_64.dll `09bf94cb7145a5cc761447662b617e1ee6a1c9e69608e47cd55510e7d90ffd15`.
ROOM, ROOM5 и C8 указывают на каталоги rooms4, rooms5 и campaign08c соответственно,
каждый содержит maps. Начинать с нового build для результатов.

```powershell
$changed = 'taspir2','yavin2','t3_bounty','kor1','hoth2','taspir1','t2_rogue','kor2','t2_wedge','t1_rail'
python -m projects.relighting.campaign_points --root $env:ROOM5 --output build/rooms5-sh --workers 3 --maps @changed
python -m projects.relighting.campaign_bake --root $env:ROOM5 --output build/rooms5-sh --workers 3 --maps @changed
python -m tools.rend2.sun_layers refresh $env:ROOM $env:ROOM5 $env:C8 build/rooms5-sh
python -m tools.rend2.sun_layers verify $env:ROOM $env:ROOM5 $env:C8 build/rooms5-sh
python -m tools.rend2.sun_crowd build/rooms5-sh/maps build/stress/maps --prepare $env:ROOM5
python -m tools.rend2.sun_crowd build/stress/maps build/run0 area fine edge
python -m tools.rend2.sun_crowd build/stress/maps build/run1 fine edge area
python -m tools.rend2.sun_crowd build/stress/maps build/run2 edge area fine
python -m tools.rend2.sun_crowd_report build/run0 build/run1 build/run2
```

## Нагрузка в SP

Только скрытый SP с SW_HIDE при старте, r_hiddenWindow 1, r_offscreenPresent 1,
r_fullscreen 0, r_lightSceneGridGuard 0, отдельный fs_homepath на запуск.
i7-10750H, RTX 2060, 416×234, fixedtime 16, ограничение 90 кадров/с.
В t3_hevil заморожены 24 штурмовика вдоль одной границы тени.
Для замера принудительно выбраны их ячейки на всех четырёх уровнях.
Обычный расчёт коэффициентов, кольца, видимости и диска сохранён.
Тестовый SH1 SHA-256 `0daa754a0c4c36d669bcb4ec47d07b2b199cfb2e885697cfcb2a65c5b6ed032a2`
содержит 2667 узлов, занимает 1 444 643 байта, счётчик GridRefine показывает
460 023 байта с геометрией и 430 236 без неё. В архив карт этот слой не входит.

Три запуска на режим с перестановкой порядка. До и после измерения по три кадра
с 24 разными Ghoul2, шагом 8, mix=1, успешным GridEnd. В area все 432 значения
видимой доли равны 0,203053191. Во время профилирования трассировка отключена.
На режим получено 384 кадра, из них 375 с 24 уточнёнными запросами, остальные
девять с 18. В GridCpu нет идентификатора объекта, поэтому стоимость группы
оценена суммой 24 уточнённых запросов в полных кадрах. Всего 9000 на режим.
Общие показатели учитывают и неполные кадры.

| Режим | CPU группы мс p50/p95/p99/max | CPU на запрос мкс p50/p95 | CPU всей сетки мс p50/p95 | GPU Main View мс p50/p95 |
|---|---|---|---|---|
| SH шаг 8 | 0,632 / 1,060 / 1,223 / 1,734 | 26,5 / 49,6 | 1,150 / 1,867 | 1,860 / 1,920 |
| SunEdge, 4 луча | 0,694 / 1,165 / 1,313 / 1,401 | 28,3 / 53,2 | 1,288 / 2,035 | 1,857 / 1,917 |
| SunArea | 0,851 / 1,278 / 1,422 / 4,066 | 33,9 / 62,1 | 1,471 / 2,138 | 1,856 / 1,920 |

Медианы CPU группы по запускам в мс составили 0,597 / 0,626 / 0,920 для SH,
0,690 / 0,824 / 0,623 для SunEdge и 0,742 / 0,989 / 1,001 для SunArea.
Разность объединённых медиан +0,157 мс относительно SunEdge зависит от условий
запуска. В run1/area на кадре 812 из 11,451 мс всей сетки на группу пришлось
4,066 мс, а один запрос без уточнения занял 6,498 мс. Причина всплеска
не установлена. На кадре 784 также был запрос без уточнения длительностью 4,256 мс.
Выбросы сохранены. Замер ограничен одной статичной группой и одним силуэтом
тени. Он не определяет FPS в бою или стоимость сложных перекрытий диска.

## Проверки и откат

```powershell
python -m unittest tools.rend2.test_sun_crowd tools.rend2.test_sun_area tools.rend2.test_sun_report projects.relighting.test_adaptive projects.relighting.test_adaptive_sun projects.relighting.test_sh_campaign
```

24 теста пройдены. Проверено совпадение всех 199 файлов архива с результатами сборки.
Откат данных — прекратить использование нового build. Для отката инструментов
использовать git revert коммита задачи. Исполняемый код игры и значения cvar
по умолчанию не менялись. Установленная игра и пользовательские профили не затронуты.
