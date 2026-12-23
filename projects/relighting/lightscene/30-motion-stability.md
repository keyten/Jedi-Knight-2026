# RC30 · Стабильность света в движении

## Воспроизведение

В `projects/relighting/rc30_capture.py` есть короткие проходы `hevil-upper`,
`hevil-lower`, `rail`, `hoth`, `dpred`, `kor1`, `taspir`, `kor2-entrance` и
`kor2-portal`. `setviewpos` задаёт только старт. Затем персонажа перемещают
обычные команды ходьбы с игровой коллизией. Перед ходьбой камера обходит
стоящего персонажа, а после ходьбы есть пауза для контроля.

Запуск использует SP executable, game DLL и SDL2 из `build/campaign19/sp/main`,
девять архивов из `build/campaign19/sp/install/base`, пакет из `build/lighting-rc`
и явно переданный Release `rdsp-rend2_x86_64.dll`. Создаются отдельные
`fs_basepath` и `fs_homepath`. PK3 подключаются жёсткими ссылками для чтения.
Старт требует `SW_HIDE`, `CREATE_NO_WINDOW`, `r_hiddenWindow 1`,
`r_offscreenPresent 1` и `r_fullscreen 0`. После загрузки каждой карты проверяются
фактические cvar, источник BSP и пары LightScene, а также статус offscreen present.
Отсутствующий `.ent` означает, что карта использует сущности из BSP.

Из нового checkout с Python 3.10+ и Pillow для сборки склеек:

```powershell
$repo = 'C:/Users/Keyten/Desktop/projects/OpenJK-rend2'
$renderer = 'C:/path/to/Release/rdsp-rend2_x86_64.dll'
$revision = 'de56784dd'
python -B projects/relighting/rc30_capture.py --repo $repo --renderer $renderer --revision $revision --out build/rc30 --cases auto --repeats 2
python -B projects/relighting/rc30_analyze.py build/rc30 build/rc30-review
```

`--cases fixed` задаёт ручную экспозицию. `shadow` также включает `r_shadowDebug 8`
для отдельного контроля маски. `perf`, `perfvis` и `perfabba` убирают
скриншоты, HDR readback и трассировку. Они измеряют штатный путь, раннее
отбрасывание закрытых проб OC01 и чередование двух путей на соседних кадрах.
Входные хеши и профиль находятся в `inputs.json`, отдельные настройки и
командная строка каждого прогона лежат рядом с `base/qconsole.log.gz`.

Для `kor2-full` можно передать `--waypoints projects/relighting/rc30_kor2_path.json`.
Список получен по статическим кистям BSP, с учётом высоты пола и размеров
персонажа. Контроллер двигает игрока обычными командами и записывает результат
в `nav.txt`. Коллизия в игре имеет приоритет над офлайн-маршрутом.

## Как читать результат

- `GridStart`, `GridRay`, `RefineRay`, `RefineStep`, `GridResult` и `GridAudit`
  показывают точку освещения, веса, выбранный шаг и переход на запасной путь.
- `MotionLights` и `MotionLight` показывают список, загруженный в Forward+, и
  слоты теней. Список на экране шире набора, который влияет на конкретный пиксель.
- `MotionFog` показывает, использовал ли froxel предыдущий кадр и совпал ли
  ключ среды. Отсутствие строки означает, что этот путь тумана не дал отсчёта.
- `SceneMeter` считывает центральный квадрат 7×7 на высоте 39% до тонмаппинга.
  Он помогает найти скачок и кадр для просмотра. При повороте или анимации в
  квадрат могут попасть другой участок одежды или фон. `EXPOSURE` содержит
  фактически применённый EV отдельно от этого измерения.
- Скрипт считает `abs(log2(Y[t]/Y[t−k]))` для `k = 1, 3` внутри одного этапа.
  События дополнены соседними кадрами, шагом SH, набором ламп, историей тумана и EV.

Новая диагностика выключена по умолчанию. `r_lightSceneMotionTrace 0`
выключает её. Для обычной игры также оставьте `r_lightSceneGridTrace`,
`r_lightSceneGridAudit`, `r_lightSceneMeter` и `r_cameraDebug` равными 0.
