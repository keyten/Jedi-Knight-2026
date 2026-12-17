# kor1 v3: запечённый diffuse и освещение в рендерере

Этот документ задаёт интеграцию нового тестового PK3. Он описывает необходимые
изменения рендерера; сам прототип не включает реализацию этих изменений.
Информация об источниках считается доступной. Повторное восстановление lights
из светлых пикселей lightmap здесь не требуется.

## 1. Какие данные что означают

В PK3 находятся три RGB HDR-слоя с одинаковыми исходными lightmap UV:

| Путь | Смысл | Использование |
| --- | --- | --- |
| `maps/kor1/lm_XXXX.hdr` | Полный неподвижный diffuse: direct + indirect | Совместимость с существующим загрузчиком |
| `maps/kor1/lighting/direct_XXXX.hdr` | Только неподвижный direct diffuse | Диагностика и проверка разделения |
| `maps/kor1/lighting/indirect_XXXX.hdr` | Только indirect diffuse | Основной слой нового смешанного режима |

Новые статические страницы имеют номера 0000–0023. Полный compatibility-набор
дополнительно содержит страницы 0024–0047 с исходным освещением движущихся BSP
моделей. Их lightmap indices переназначены на эти отдельные копии; сами UV,
вершины, collision и gameplay entities не изменены. Direct/indirect-наборы
содержат по 24 новые страницы. Такой layout защищает неподвижные charts и их
padding от вмешательства старого mover fallback.

Это Cycles DIFFUSE passes с выключенным COLOR. Base color не запечён в RGB
повторно. Glossy, transmission, собственное изображение emissive-поверхностей,
блики, bloom, туман, экспозиция и тональная кривая не записаны в lightmaps.
Свет, отразившийся от материалов и попавший на другую diffuse-поверхность,
относится к GI и может присутствовать в indirect. Это не изображение зеркального
блика с определённой камеры. Каустики в этом bake отключены.

Формат RGB здесь не представляет полное распределение света по направлениям.
Indirect-слой остаётся приближением для исходных shading normals и материалов.
Это не SH/RNM и не измерение lux. При дальнейшем переходе на универсальную
irradiance-lightmap нужно явно сменить версию контракта и нормировку.

Параметры и ограничения находятся в `maps/kor1/lighting/manifest.json`.
`sources.json` содержит фактические параметры Cycles-источников и геометрию
текстурных излучателей; это вход для интеграции, текущий движок автоматически
этот JSON не загружает. `material_overrides` задаёт, среди прочего, диапазон
нормализации height и максимальную глубину для сопоставления с runtime-POM.
Совместимый full-слой содержит явно отмеченный исходный fallback на UV-участках
движущихся BSP-моделей: новое неподвижное освещение на них не запекалось.
В hybrid-режиме эти модели должны получать свет по текущему положению из
источников/проб и игнорировать этот fallback.
Загрузчик hybrid не должен искать `indirect_0024.hdr`–`indirect_0047.hdr`:
этих страниц нет. Он маршрутизирует mover surfaces по списку manifest на
освещение моделей, а неподвижные surfaces — на страницы 0000–0023.

## 2. Выбрать владельца прямого diffuse — один раз

Нужны два взаимоисключающих режима материала/карты:

1. **CompatibilityFullDiffuse.** Читается полный `lm_XXXX.hdr`. Для источников,
   уже учтённых в bake, рендерер добавляет только specular. Их direct diffuse
   повторно не добавляется. Новые источники, которых в bake не было, дают
   diffuse + specular.
2. **HybridIndirectOnly — предпочтительный.** Читается `indirect_XXXX.hdr`.
   Direct diffuse и direct specular всех действующих источников вычисляются
   рендерером. Они получают текущие тени, normal mapping и cookies.

Флаг режима должен входить в shader permutation/material contract, сохранённую
идентичность карты и debug view. Общий runtime light с неизвестной принадлежностью
к bake нельзя молча складывать с CompatibilityFullDiffuse как новый diffuse.
Нужны source ID и `includedInBake`/`indirectMeanIncluded`.

Нельзя одновременно взять полный bake и добавить заново весь direct diffuse:
поверхность будет освещена дважды. Умножение полного bake на новую общую тень тоже
некорректно: при этом исчезнут отражённый свет и свет остальных источников.

## 3. Согласовать единицы, linear RGB и экспозицию

- HDR читать как linear RGB. Не применять к нему sRGB-decode, gamma или AgX.
  В текущем Rend2 внешние HDR поверх embedded BSP выбираются при **обоих**
  `r_hdr 1` и `r_floatLightmap 1`. После latched изменений нужны перезапуск
  рендерера и повторная загрузка карты. Иначе сработает внутренний LDR fallback.
- Base color декодировать из sRGB ровно один раз. Normal, height, RMO — технические
  линейные каналы. RMO: R=perceptual roughness, G=metalness, B=occlusion.
- Все суммы света и отражений выполнять в одном scene-linear пространстве.
  Экспозицию и tone mapping применять один раз после сложения.
- Параметры Blender имеют радиометрические единицы. Старый `light * scale`
  переведён в Cycles watts эвристически; абсолютная мощность не восстановлена
  из исходников. Направление солнца получено из диска LDR-скайбокса, его мощность
  выбрана явным отношением к небу. Слово «watts» не делает эти оценки измерениями.
- В Rend2 уже есть фотометрический контракт: point/spot в candela, sun в lux,
  площади в m², общий `physicalToScene`. Radiant watts нельзя переименовывать
  в candela/lux без спектрального предположения или явной калибровки.
- Для этого пакета нужен явный `bakeToSceneRGB` и соответствующая шкала известных
  источников. Проверить обе на контрольной белой матовой плоскости с известными
  расстоянием, нормалью и одним источником. Не подгонять отдельно каждую комнату.

Текущий bake использует 0.0254 м на game unit. Runtime по умолчанию в репозитории
использует 0.03 м; при физическом сопоставлении это различие нужно учесть явно.
Документировать выбранный масштаб, а не прятать поправку в каждом шейдере.

## 4. PBR-материал должен участвовать в вычислении света

Восстановить tangent frame, прочитать normal map и вычислить shading normal `Ns`.
Отдельно сохранить geometric normal `Ng` для culling, shadow bias и horizon checks.
В Cycles green был исправлен под Blender UV. В PK3 normal maps сохраняют исходную
игровую конвенцию green; дополнительный глобальный flip в Rend2 не нужен.

Roughness является perceptual roughness. В GGX использовать принятую в проекте
функцию преобразования в microfacet alpha. Не возводить значение в квадрат дважды.
Стандартный dielectric F0 сохранить около 0.04; делать сухой камень убедительнее
следует roughness/микроструктурой, а не обнулением всех отражений.

Base color умножается на diffuse lighting один раз. Metalness и разделение энергии
между diffuse/specular должны соответствовать bake contract. Текущие Cycles
diffuse coefficients материалозависимы; нельзя без проверки назвать их чистым
`E/pi` и второй раз применить уже учтённое ослабление diffuse. Для canonical
irradiance-версии контракт должен отдельно объявить `quantity=E_over_pi` и то,
какие BRDF-веса ещё применяет runtime.

Height `_nh` нужен для POM/displacement и micro-self-shadow. Normal map сама по
себе не создаёт геометрических углублений и не перекрывает падающий луч.
В офлайн-сцене добавлен ограниченный inward relief до 8 мм; BSP и collision
остались исходными. Точное совпадение параллакса/тонких силуэтов требует
соответствующего runtime heightfield/POM либо изменения render mesh.

## 5. Прямой блик затеняется конкретным источником

Для каждого источника определить направление/форму, радианс, расстояние,
видимость и cookie. Затем вычислить specular BRDF от `Ns`, направления взгляда
и этого источника. Схематически:

```text
sourceTerm = sourceRadiance * attenuation * cookieTransmission
visibleTerm = sourceTerm * sourceVisibility
directSpecular += evaluateSpecularBRDF(Ns, view, light) * visibleTerm * positiveCosine
if modeAllowsDirectDiffuse(source):
    directDiffuse += evaluateDiffuseBRDF(Ns, view, light) * visibleTerm * positiveCosine
```

Солнце за колонной не должно давать прямой солнечный блик. При этом поверхность
может продолжать отражать видимое небо, соседний факел или стену. Один общий
множитель «пиксель тёмный в lightmap» не описывает эти разные ситуации.

Для area light требуется интеграл по видимой части площади. LTC подходит для
формы BRDF, но сам по себе не решает visibility. Центральный shadow ray — только
грубое приближение и даёт неверные края теней у больших источников.

## 6. Соединить неподвижные и движущиеся occluders

Для sun/spot/point shadow maps учитывать архитектуру, статические MD3, двери,
Ghoul2, разрушаемые модели и alpha-tested материалы.

При кэшировании можно держать статическую и динамическую глубину отдельно.
На каждом shadow sample объединять ближайшую глубину обеих групп, а затем
делать PCF/PCSS. Перемножение двух независимо отфильтрованных soft-shadow
коэффициентов не эквивалентно такому объединению и может затемнять полутень.

Static cache инвалидировать при изменении источника, геометрии, alpha mask,
cookie/проектора или выбранного состояния карты. Dynamic cache обновляется
по действующим объектам. Shadow bias считать через `Ng`; сильно возмущённая
normal map не должна двигать поверхность в shadow map.

Для heightfield самозатенение проверяется вдоль каждого нужного направления.
Оно дополняет shadow map на мелком масштабе. Большие колонны и маленькие поры
не должны дважды учитываться одинаковым AO-множителем.

## 7. Что происходит с запечённой тенью, когда мимо идёт персонаж

В HybridIndirectOnly солнечный direct вычисляется заново. Персонаж перекрывает
солнце — одновременно исчезают direct diffuse и солнечный блик. Indirect GI
сохраняется, поэтому тень остаётся освещённой отражённым светом.

В CompatibilityFullDiffuse можно правильно убрать runtime солнечный блик,
но direct diffuse уже записан в full lightmap. Чтобы корректно убрать и его,
нужно отделить вклад солнца от GI и остальных источников. Пакет содержит
indirect-слой именно для перехода к hybrid. Суммарный direct reference не
содержит вклад каждого отдельного факела; восстановить их однозначно нельзя.

Не использовать деление `newShadow / bakedShadow`: возле нулевой видимости оно
неустойчиво, а смешанный RGB bake вообще не является bakedShadow.

## 8. Indirect specular и отражения вычислять отдельно

Для отражений нужны reflection probes/IBL, SSR, ray tracing или их сочетание.
Кубическая карта должна быть локальной, согласованной по яркости с bake,
с roughness-prefiltering и подходящей коррекцией параллакса.

SSR заменяет соответствующую долю probe contribution по confidence; нельзя
добавлять оба отражения в полной силе. При отсутствии screen-space данных
нужен стабильный fallback. Отражённый движущийся объект не должен навсегда
оставаться в статическом probe.

Нужен ownership также для самих излучателей в отражениях. Если probe/SSR уже
содержит изображение яркого источника, его analytic direct-specular нельзя
безусловно прибавлять второй раз в той же области. Разделить direct-source и
environment contributions либо выполнять replacement с учётом source ID.
Та же проверка нужна у offline light proxies: видимая emissive-геометрия не
должна повторно добавлять diffuse GI, уже представленный аналитическим light.

Specular occlusion для indirect отражений оценивает доступность отражённых
направлений: bent normal, локальная геометрия, depth/SSR/RT visibility, roughness
и micro-cavity. AO для diffuse не является готовой маской всех отражений.
При сильных normal maps нужен horizon check относительно `Ng`, чтобы отражения
не проникали с обратной стороны поверхности.

## 9. AO и контактные тени не должны второй раз затемнять GI

Bake уже содержит неподвижное крупное затенение. Повторное умножение всего
кадра на stock AO/SSAO создаст грязные чёрные швы.

Micro-occlusion из height может добавить отсутствующий мелкий масштаб. Dynamic
AO может описать перекрытие персонажем, которого не было в bake. Условия их
применения и области влияния нужно разделить. Direct source visibility,
indirect diffuse accessibility и indirect specular accessibility — три разных
величины. Их стоит иметь в отдельных debug views.

## 10. Cookies, стекло, огонь и меняющиеся источники

В этом опыте не добавлены придуманные вручную проекторы или cookie-маски.
Используются исходная архитектура, alpha/цветовые текстуры излучателей огня
и обнаруженное в скайбоксе направление солнца. Текстурный area emitter и
projector cookie имеют разную геометрию распределения света; при переносе
нельзя автоматически считать их одним и тем же.

Cookie — transmission mask конкретного источника в его системе координат.
Она модулирует его diffuse и specular до общего tone mapping. Alpha-текстуры
решёток/рам должны также работать в shadow passes. Для окрашенного стекла
нужна цветная transmission, а не одна бинарная depth shadow.

Горящее изображение факела рисуется emissive-материалом в runtime. Его свет на
других поверхностях — отдельный transport contribution. Собственное изображение
пламени/блик/ореол в lightmap не записывается. Пакет запекает среднее статическое
освещение от факелов; runtime flicker должен менять прямой свет вокруг этого
состояния, без прибавления среднего direct поверх полного bake.

Выключение источника в hybrid убирает его direct, но его запечённый indirect
может остаться. Для точного переключения нужны GI-состояния, отдельные вклады
групп источников, обновляемые probes или runtime GI. То же относится к большой
двери, меняющей доступ света в комнату. Нельзя обещать решить это одним shadow map.

## 11. Движущиеся поверхности, MD3 и световые пробы

Неподвижные MD3 участвовали в transport/тенях bake. Потенциально движущиеся
`func_static`, двери и разрушаемые объекты исключены из неподвижных occluders.
Консервативный список находится в manifest; он не доказывает, что каждый
`func_static` реально перемещается во всех сценариях.

Движущимся моделям нужна indirect irradiance по текущему положению: новые SH/light
probes, irradiance volume или согласованный lightgrid. Прямой свет они получают
из тех же известных lights, что и мир, с той же visibility. Исходный lightgrid
в этом пакете не перепечён и не должен незаметно смешиваться с новым GI как
вторая добавка. Это отдельная обязательная часть полной runtime-интеграции.

## 12. Порядок проходов

```text
readMaterialAndGeometry()
chooseBakeModeAndDecodeLinearCoefficients()
bakedDiffuse = applyDeclaredBakeMaterialContract()
directDiffuse, directSpecular = shadeKnownSourcesWithCurrentVisibility()
indirectSpecular = resolveProbesSSRorRTWithDirectionalOcclusion()
sceneLinear = bakedDiffuse + directDiffuse + directSpecular + indirectSpecular + surfaceEmission
sceneLinear = integrateRuntimeVolumes(sceneLinear)
display = toneMapAndExposeOnce(sceneLinear)
```

Рекомендуются отдельные diffuse/specular buffers или хотя бы раздельные
промежуточные суммы. Это упрощает SSR, отладку, SSR replacement и проверку
двойного освещения. Экспозиция может адаптироваться между двором и интерьером;
она не является новым источником света и не должна менять сами lightmaps.

## 13. Куда интегрировать в текущем Rend2

В проекте уже есть строительные блоки; нужна согласованная политика их включения:

- `shared/rd-rend2/tr_bsp.cpp`: загрузка внешних HDR, выбор full/indirect, чтение
  manifest, проверка версии и UV/layout/hash. Новые коэффициенты не должны пройти
  повторную legacy-калибровку или overbright без объявленной конверсии.
- `shared/rd-rend2/tr_shader.cpp`: material contract, обнаружение `_nh`, `_n`,
  `_rmo`, packed layout, normal/height scale и поддержка нового bake mode.
- `shared/rd-rend2/glsl/lightall.glsl`: раздельные direct diffuse/specular,
  source visibility, POM self-shadow, indirect-only sampling. Ветка physical sun
  уже содержит запрет повторного diffuse без exclusion policy; расширить её
  источниками и контрактом нового пакета.
- `shared/rd-rend2/glsl/pbr_common.glsl`: общие BRDF, roughness conventions и
  сохранение энергии. Использовать этот же контракт для света на мире и моделях.
- Существующие shadow/probe/Forward+/LTC passes: объединение static/dynamic
  occluders, shadowed specular и стабильный reflection fallback.

Документ не предписывает имена новых cvars как уже реализованные команды.
Файл настроек PK3 включает только существующие параметры для оценки bake.

## 14. Минимальные проверки перед включением по умолчанию

| Сценарий | Ожидаемое поведение |
| --- | --- |
| Камера движется вдоль пола | Блик перемещается, рисунок статической тени остаётся |
| Колонна перекрывает солнце | Солнечные diffuse/specular отсутствуют, GI и доступные отражения сохраняются |
| Факел виден из солнечной тени | Его собственный блик может оставаться |
| Персонаж проходит по солнечному пятну | В hybrid его тень убирает direct diffuse и direct specular, сохраняя GI |
| Поменять roughness | Меняются ширина/сила блика; яркость bake не удваивается |
| Повернуть normal map | Реакция direct меняется по направлениям, shadow bias остаётся стабильным |
| Metalness = 1 | Нет второго полного diffuse под металлическим отражением |
| Cookie движется | Меняются вклады только её источника |
| SSR теряет экранные данные | Плавный переход к probe, без скачка в два отражения |
| Дверь открывается | Direct и visibility обновляются; ограничение статического indirect явно видно |
| Источник выключен | Direct исчезает; выбранная политика обновления indirect проверяется отдельно |
| Переключить full/hybrid на контрольной сцене | Сопоставимая яркость при одинаковой калибровке, без двойного direct |

Обязательные debug layers: raw full/direct/indirect, runtime direct diffuse,
direct specular, indirect specular, visibility выбранного source ID, cookie,
AO scopes, normals, roughness, active bake mode и calibration scale.

## Источники и границы

Разделение diffuse/glossy direct/indirect соответствует
[описанию Cycles passes](https://docs.blender.org/manual/en/4.2/render/layers/passes.html).
Различие настоящего displacement и bump описано в
[настройках материала Cycles](https://docs.blender.org/manual/en/4.2/render/cycles/material_settings.html).
Практики раздельной diffuse/specular occlusion и horizon visibility приведены в
[Filament](https://google.github.io/filament/Filament.html).
Единицы runtime заданы локальным [контрактом PBR](rend2-physical-pbr.md).
