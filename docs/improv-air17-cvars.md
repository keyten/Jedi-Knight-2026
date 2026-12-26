# Настройки Improv Air17

Все настройки из установленного `improv_30_content.pk3` на 26 декабря 2026 года. Если настройка задана несколько раз, показано итоговое значение.

- Сначала действуют [общие настройки](#общие-настройки), затем при загрузке карты поверх них ложатся настройки уровня.
- Одинаковое для всех уровней вынесено в [отдельную таблицу](#одинаково-на-всех-уровнях). В таблицах уровней стоит только то, что между уровнями различается.
- `…Compare 0` значит, что эффект работает, `…Compare 2` — что на этом уровне он выключен.

**Уровни:** [academy1](#academy1) · [academy2](#academy2) · [academy3](#academy3) · [academy4](#academy4) · [academy5](#academy5) · [academy6](#academy6) · [hoth2](#hoth2) · [hoth3](#hoth3) · [kor1](#kor1) · [kor2](#kor2) · [t1_danger](#t1_danger) · [t1_fatal](#t1_fatal) · [t1_inter](#t1_inter) · [t1_rail](#t1_rail) · [t1_sour](#t1_sour) · [t1_surprise](#t1_surprise) · [t2_cot](#t2_cot) · [t2_dpred](#t2_dpred) · [t2_port](#t2_port) · [t2_rancor](#t2_rancor) · [t2_rogue](#t2_rogue) · [t2_trip](#t2_trip) · [t2_wedge](#t2_wedge) · [t3_bounty](#t3_bounty) · [t3_byss](#t3_byss) · [t3_hevil](#t3_hevil) · [t3_rift](#t3_rift) · [t3_stamp](#t3_stamp) · [taspir1](#taspir1) · [taspir2](#taspir2) · [vjun1](#vjun1) · [vjun2](#vjun2) · [vjun3](#vjun3) · [yavin1](#yavin1) · [yavin1b](#yavin1b) · [yavin2](#yavin2)

## Общие настройки

### Освещение, тени и солнце

| Настройка | Что делает |
|---|---|
| `r_hdr 1` | картинка считается в HDR |
| `r_floatLightmap 1` | запечённый свет карты хранится в HDR |
| `r_linearLighting 1` | свет карты считается в линейном пространстве |
| `r_overBrightBits 0` | аппаратное усиление яркости выключено |
| `r_deluxeMapping 1` | для запечённого света учитывается его направление |
| `r_sunlightMode 1` | солнце в реальном времени: его тени затемняют запечённый свет (2 = полностью живое солнце) |
| `r_forceSun 0` | солнце не включается принудительно; уровни задают это сами |
| `r_lightSceneWorldSun 1` | направление солнца берётся из данных освещения карты (работает при `r_forceSun 1`) |
| `r_sunShadowMode 1` | мягкие стабилизированные тени от солнца |
| `r_contactShadows 1` | мелкие контактные тени от солнца |
| `r_dynamiclight 1` | динамический свет от мечей, выстрелов и взрывов включён |
| `r_dlightMode 2` | динамический свет отбрасывает тени |
| `r_forwardPlus 1` | до 256 динамических источников света вместо 32 |
| `r_forwardPlusMaxShadowLights 8` | тени отбрасывают до 8 самых важных динамических источников |
| `r_spotLights 1` | прожекторы светят конусом |
| `r_spotLightShadows 1` | прожекторы отбрасывают тени |
| `r_spotLightCookies 2` | прожекторы проецируют цветные узоры |
| `r_shadowCache 1` | неизменившиеся тени от ламп не перерисовываются |
| `r_shadowStaticCache 1` | тень неподвижного мира хранится отдельно, перерисовываются только движущиеся объекты |
| `r_ltcAreaLights 1` | лампы светят всей площадью, а не точкой |
| `r_ltcIntensityScale 1` | яркость площадных ламп обычная |
| `r_ltcAutoAreaLights 1` | площадные лампы создаются из светящихся поверхностей карты |
| `r_ltcSaberAreaLights 1` | световой меч светит как линия, а не как точка |
| `r_ltcSaberRange 240` | свет меча доходит до 240 единиц (раньше около 56); яркость клинка та же |
| `r_ltcStaticShadows 2` | площадные лампы дают тени от мира и персонажей |
| `r_ltcMaxLights 64` | до 64 площадных ламп в кадре |
| `r_aoMode 2` | затенение в углах и щелях методом GTAO |
| `r_depthPrepass 1` | предварительный проход глубины; нужен для затенения, отражений и тумана |
| `r_ssgi 0` | отскок динамического света от поверхностей выключен |
| `r_lightReconUse 0` | старое восстановление источников света выключено |

### Данные освещения карт (LightScene)

| Настройка | Что делает |
|---|---|
| `r_lightScene 2` | включено освещение по восстановленным источникам света карты |
| `r_lightSceneLocal 1` | включены местные лампы |
| `r_lightSceneCookies 1` | узоры прожекторов из данных карты |
| `r_lightSceneSpotMasks 1` | SP, отдельная библиотека Improv 21. Значение 0 убирает проекции без отключения прожекторов. Требует `r_lightSceneCookies 1` и `r_spotLightCookies 1` или `2`. |
| `r_lightSceneDome 1` | рассеянный свет неба (для карт без запечённого света) |
| `r_lightSceneDirectional 1` | солнце или луна (для карт без запечённого света) |
| `r_lightSceneBackground 1` | яркость видимого неба подогнана под освещение |
| `r_lightSceneReflections 1` | отражения комнат, пробный режим |
| `r_lightSceneShadows 1` | тени от местных прямоугольных ламп |
| `r_lightSceneFog 1` | местные лампы подсвечивают туман. При `r_vfogMix 1` вклад задаёт `r_vfogScene`, а он 0 |
| `r_lightSceneFogScaleEnable 1` | учитывается сила подсветки тумана у каждой лампы. При `r_vfogMix 1` учитывается всегда |
| `r_lightSceneFogOwner 0` | лампы не заменяют запечённую подсветку тумана |
| `r_lightSceneLocalSelection 0` | лампы отбираются прежним способом |
| `r_lightSceneGrid 1` | персонажи и предметы освещаются по сетке SH |
| `r_lightSceneGridRefine 1` | сетка SH уточняется там, где это нужно |
| `r_lightSceneGridRecovery 1` | дыры в сетке заполняются из соседних видимых точек |
| `r_lightSceneGridSparseLevels 1` | неподходящие грубые уровни сетки пропускаются |
| `r_lightSceneGridSunArea 1` | на границах тени солнце считается диском, а не точкой |
| `r_lightSceneGridSunEdge 1` | граница солнечной тени уточняется внутри ячеек |
| `r_lightSceneGridRect 1` | свет прямоугольных ламп на персонажах считается точнее |
| `r_lightSceneGridHalf 1` | разрешены ячейки в 1/2 и 1/4 шага |
| `r_lightSceneGridDetail 1` | разрешены ячейки мельче 8 единиц |
| `r_lightSceneGridOcclusion 1` | проверяется, не закрыта ли точка сетки стеной |
| `r_lightSceneGridLowerBoundary 1` | используются отдельные ячейки у нижней границы сетки |
| `r_lightSceneGridEmptyStyles 1` | сетка работает и там, где у мигающего света карты нет данных |
| `r_lightSceneGridAuthoritative 0` | данные сетки не принимаются в обход проверки яркости |
| `r_lightSceneGridGuard 0` | защита от расхождения яркости со старой сеткой выключена |
| `r_lightSceneObjectDirect 1` | главный источник света на персонажах считается отдельно, с тенью |
| `r_lightSceneObjectDirectCampaign 1` | то же для луны и прямоугольных ламп на картах кампании |
| `r_lightSceneObjectDirectAdaptive 1` | то же вместе с уточнённой сеткой |
| `r_lightSceneObjectShadowStabilize 1` | тень на персонажах плавно переходит в запечённый свет |
| `r_lightSceneObjectSunDisk 1` | мягкость тени на персонажах соответствует размеру солнца |
| `r_lightSceneObjectSpotPCSS 1` | мягкие тени от прожекторов на персонажах, быстрый вариант |
| `r_lightSceneFxGrid 3` | постоянный свет эффектов (например, огня) запечён в сетку: прямой и отражённый |
| `r_lightSceneLiveFxGrid 1` | живой свет эффектов добавляется в сетку, только прямой |
| `r_fxLights 1` | эффекты подсвечивают всё вокруг |
| `r_entityLightGrid 2` | свет на персонажах считается для каждого пикселя |
| `r_entityLightProbes 1` | учитывается направление света из сетки карты |

### Материалы и поверхности

| Настройка | Что делает |
|---|---|
| `r_pbrPhysical 1` | физически корректный расчёт материалов |
| `r_normalMapping 1` | карты нормалей включены |
| `r_specularMapping 1` | карты блеска включены |
| `r_parallaxMapping 1` | объёмный рельеф текстур включён |
| `r_reliefMapping 1` | рельеф рисуется методом POM |
| `r_pomAdaptiveSteps 1` | точность рельефа зависит от угла взгляда |
| `r_pomSelfShadow 1` | рельеф отбрасывает тень сам на себя |
| `r_pomSilhouette 0` | рельеф не меняет контур поверхности |
| `r_bevelNormals 1` | острые рёбра стен выглядят слегка скруглёнными |
| `r_rockGeometry 1` | сглаженные контуры скал |
| `r_autoPBR 2` | материал старых текстур (металл, камень и т. д.) определяется автоматически |
| `r_autoPBRConvert 1` | старые блестящие шейдеры переводятся на попиксельный блеск |
| `r_materialClassification 1` | поверхности делятся по типам для эффектов |
| `r_materialModels 1` | отдельный расчёт для волос и глаз |
| `r_modelSpecularFit 1` | ослаблен лишний блеск на персонажах (одежда и тёмная кожа) |
| `r_brdfEnergyCompensation 1` | шероховатый металл не теряет яркость |
| `r_specularAA 1` | блики не мерцают |
| `r_skinSSS 1` | мягкое рассеяние света на коже, простой вариант |
| `r_skinSSSTransmission 1` | уши и пальцы просвечивают против света |
| `r_skinSSSMixedHeads 1` | рассеяние работает и на текстурах голов с волосами |
| `r_snowMaterial 0` | блеск снега при низком солнце выключен: на картах со снегом (Хот) солнце стоит высоко, и эффект не срабатывал |
| `r_glassSurface 1` | современное стекло с отражениями и преломлением |
| `r_pbrDecals 1` | следы на стенах используют свои материалы |
| `r_marksOnTriangleMeshes 1` | следы попаданий видны и на сложной геометрии |
| `r_g2DualQuat 0` | обычное сглаживание сгибов тела; сглаживание по кватернионам выключено |

### Отражения

| Настройка | Что делает |
|---|---|
| `r_ssr 1` | отражения того, что видно на экране |
| `r_cubeMapping 1` | отражения окружения из кубических карт |
| `r_cubeMappingBounces 0` | отражений внутри отражений нет |

### Камера и постобработка

| Настройка | Что делает |
|---|---|
| `r_toneMap 1` | перевод HDR в яркость монитора включён |
| `r_autoExposure 1` | автоэкспозиция включена |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_gameplayAutoExposure 1` | автоэкспозиция измеряет яркость особым игровым способом |
| `r_bloom 1` | свечение вокруг ярких мест |
| `r_motionBlur 0` | размытие в движении выключено |
| `r_smaa 1` | сглаживание краёв SMAA 1x |
| `r_smaaQuality 3` | качество сглаживания максимальное |
| `r_ext_multisample 0` | сглаживание MSAA выключено |

### Туман и атмосфера

| Настройка | Что делает |
|---|---|
| `r_drawfog 1` | туман карт рисуется |
| `r_volumetricFog 2` | объёмный туман с лучами, светом и тенями |
| `r_volumetricFogStaticScale 1` | сброс старого значения из личных настроек |
| `r_volumetricFogSunScale 1` | сброс старого значения из личных настроек |
| `r_volumetricFogDlightScale 1` | сброс старого значения из личных настроек |
| `r_volumetricFogHeight 0` | дымка у земли выключена; на yavin1b её включает сам уровень |
| `r_volumetricFogHeightBase auto` | дымка начинается от самого низкого пола |
| `r_volumetricFogHeightFalloff 256` | через каждые 256 единиц высоты дымка редеет примерно в 2,7 раза |
| `r_volumetricFogHeightOpaqueDistance 6000` | дымка становится непрозрачной на расстоянии 6000 единиц |
| `r_volumetricFogHeightColor "0.70 0.76 0.72"` | цвет дымки: светлый серо-зелёный |
| `r_volumetricSelfShadow 2` | густой туман затеняет сам себя: от солнца и самых ярких ламп |
| `r_volumetricMultiScatter 1` | свет многократно рассеивается внутри густого тумана |
| `r_volumetricEmission 1` | светящийся газ виден в тумане |
| `r_volumetricAreaLights 1` | площадные лампы подсвечивают туман. При `r_vfogMix 1` их вклад задают веса `r_vfog*` |
| `r_volumetricFogDlightShadows 1` | динамический свет отбрасывает тени в тумане |
| `r_atmosphere 1` | физическая атмосфера: небо и воздушная дымка вдали |
| `r_clouds 1` | объёмные облака разрешены, но на всех уровнях отключены сравнением |
| `r_cloudShadows 1` | тени облаков разрешены, но на всех уровнях отключены сравнением |
| `r_volumetricFogCompare 0` | туман показывается целиком, без сравнения |
| `r_volumetricFogHeightCompare 0` | сравнение дымки у земли выключено |

### Источники света в тумане (r_vfog)

| Настройка | Что делает |
|---|---|
| `r_vfogMix 1` | каждый источник света в тумане настраивается отдельно |
| `r_vfogMapMode 1` | туман уровней берётся из пакета атмосферы |
| `r_vfogArtDensity 1` | густота тумана из пакета обычная |
| `r_vfogArtScatter 1` | яркость тумана из пакета обычная |
| `r_vfogBsp 1` | туман подсвечен запечённым светом карты |
| `r_vfogSun 1` | туман подсвечен солнцем, отсюда лучи |
| `r_vfogAccent 1` | выбранные светильники дополнительно подсвечивают туман |
| `r_vfogAccentLibrary 1` | список этих светильников свой для каждой карты |
| `r_vfogLocalLights 1` | местным лампам и лучам разрешено светить в тумане |
| `r_vfogFx 1` | туман подсвечивают эффекты |
| `r_vfogGameplay 1` | туман подсвечивают мечи и другой игровой свет |
| `r_vfogPlaced 1` | туман подсвечивают лампы, поставленные вручную |
| `r_vfogFixtureBeams 1` | от проверенных светильников идут лучи |
| `r_vfogFixtureBeamScale 1` | яркость лучей от светильников обычная |
| `r_vfogFixtureBeamMix 2` | у каждого луча своя форма, тень и пыль |
| `r_vfogFixtureStandalone 1` | светильник может светить в тумане сам, без готовой записи |
| `r_vfogFixtureAttached 1` | форма луча добавляется и к уже светящим в тумане лампам |
| `r_vfogFixtureBspBindings 1` | форма луча берётся из геометрии карты |
| `r_vfogFixtureModelApertures 1` | лучи идут и от моделей с несколькими лампами |
| `r_vfogFixtureCompactBulbs 1` | лучи идут и от маленьких лампочек |
| `r_vfogFixtureMedium 1` | вокруг светильников есть своя пыль |
| `r_vfogFixtureDirectional 1` | светильники могут рассеивать свет направленно |
| `r_vfogFixtureHalo 1` | вокруг светильников есть ореол |
| `r_vfogModelBeams 1` | нарисованные в игре лучи ламп светят в тумане |
| `r_vfogReplaceBspBeams 1` | нарисованные лучи карты заменены объёмными |
| `r_vfogShaftIntegration 1` | края объёмных лучей сглажены |
| `r_vfogModelBeamHideOnly 0` | отладка: старые лучи не прячутся без замены |
| `r_vfogSh 0` | свет из сетки SH в тумане выключен |
| `r_vfogScene 0` | прямой свет ламп LightScene в тумане выключен |
| `r_vfogAutoLtc 0` | автоматические площадные лампы не подсвечивают туман |
| `r_vfogMap 0` | лампы из файла `arealights.json` не подсвечивают туман |
| `r_vfogGlow 0` | светящиеся текстуры не подсвечивают туман |
| `r_vfogEmissive 0` | излучающие материалы не подсвечивают туман |
| `r_vfogSurfaceLight 0` | поверхности с `surfacelight` не подсвечивают туман |
| `r_vfogAdditive 0` | аддитивные текстуры не подсвечивают туман |

### Эффекты: дым, огонь, выстрелы, мечи

| Настройка | Что делает |
|---|---|
| `r_particleLighting 1` | дым и пыль освещаются окружением |
| `r_volumetricParticles 1` | дым из эффектов становится частью объёмного тумана |
| `r_smokeSunShadows 1` | дым отбрасывает тень от солнца |
| `r_smokeShadows 1` | дым отбрасывает тень от одного прожектора |
| `fx_physicalization 1` | обычные эффекты дыма получают настоящий объём |
| `fx_physicalizationOptIn "volumetric/pressurized_steam"` | объём дополнительно включён для струй пара под давлением |
| `fx_physicalizationComposite 1` | объёмный дым есть и внутри сложных взрывов |
| `fx_physicalizationAdaptive 1` | размер и густота дыма подбираются автоматически |
| `fx_physicalizationEmission 1` | пламя и огненные шары сами светятся |
| `fx_physicalizationSources 1` | объём получают и эффекты из отдельного списка источников |
| `fx_fireForce 1` | огонь реагирует на Силу |
| `fx_modernMotion 1` | частицы движутся с учётом потоков воздуха |
| `fx_modernTrails 1` | следы частиц рисуются цельной лентой |
| `r_fxTrailBatching 1` | такая лента рисуется за один вызов, это быстрее |
| `r_fxFlipbook 1` | плавная покадровая анимация дыма и огня |
| `r_fxSixWay 1` | дым освещается с шести сторон |
| `fx_stockMaterialImpacts 1` | искры, пыль или блеск при попадании, в зависимости от материала |
| `fx_stockSaberTrail 1` | ровный след светового меча |
| `fx_stockSaberCore 1` | клинок не мерцает по толщине и яркости |
| `fx_stockDisruptor 1` | тёплое свечение вдоль луча дизраптора |

### Вода

| Настройка | Что делает |
|---|---|
| `r_waterSurface 1` | современная вода с отражениями и преломлением |
| `r_volumetricWater 1` | под водой видна толща воды |
| `r_waterGeometry 1` | поверхность воды — настоящая сетка, а не плоскость |
| `r_waterTessellation 1` | вблизи сетка воды подробнее |
| `r_waterWaves 1` | волны |
| `r_waterWind 1` | ветер влияет на воду под открытым небом |
| `r_waterFlow 1` | вода течёт |
| `r_waterFlowField 1` | у берегов вода течёт медленнее и огибает стены |
| `r_waterFlowImpact 1` | поток пенится и плещется у стен |
| `r_waterInteraction 1` | персонажи оставляют волны на воде |
| `r_waterInteractionVariableDepth 1` | скорость этих волн зависит от глубины |
| `r_waterBathymetry 1` | рассчитывается глубина водоёмов |
| `r_waterIntersectionFoam 1` | пена вокруг предметов в воде |
| `r_waterFoamField 1` | пена держится на воде и плывёт |
| `r_waterFoamSteepness 1` | пена на крутых волнах |
| `r_waterFoamRelief 1` | пена выглядит объёмной |
| `r_waterWhitewater 1` | белая вода на быстрых потоках |
| `r_waterShoreline 1` | волны и пена у берега |
| `r_waterBodyOptics 1` | муть и пузырьки в воде, местные отражения |
| `r_waterSnell 1` | из-под воды поверхность выглядит правильно |
| `r_waterCausticsMode 2` | световые узоры на дне повторяют форму волн |
| `r_waterCausticsQuality 2` | качество этих узоров максимальное |
| `r_waterCausticsBakedMode 1` | узоры есть и от запечённого света |
| `r_waterReflectionCaustics 0` | блики воды на стенах и потолке выключены |
| `r_waterSSRWaveReprojection 0` | точный учёт волн при сглаживании отражений выключен |
| `r_waterSplashes 1` | брызги при входе в воду и выходе из неё |
| `r_waterSplashProjectiles 1` | брызги от выстрелов и брошенного меча |
| `r_waterfall 1` | современные водопады |
| `r_waterfallMist 1` | водяная пыль у водопадов |
| `r_waterfallImpact 1` | рябь и пена там, где падает водопад |
| `r_waterfallEnvironmentReflection 1` | водопады отражают окружение |

### Дождь и мокрые поверхности

| Настройка | Что делает |
|---|---|
| `r_weatherWetness 1` | поверхности под дождём мокрые |
| `r_weatherWetnessFilm 1` | тонкая плёнка воды на поверхностях и персонажах |
| `r_weatherPuddles 1` | лужи |
| `r_weatherRunoff 1` | вода стекает по стенам |
| `r_rainStreaks 1` | современные капли дождя |
| `r_rainStreakLighting 1` | капли освещаются окружением |
| `r_rainDynamicLighting 1` | каплю освещает ближайший сильный динамический источник |
| `r_rainSplashes 1` | брызги от капель |
| `r_rainVolume 1` | дождевая дымка вдали |
| `r_acidRainVisuals 1` | особый вид кислотного дождя |
| `r_rainLightScene 0` | лампы карты не освещают дождь |
| `r_rainLightSceneLibrary 1` | список ламп для дождя свой для каждой карты. Работает только при `r_rainLightScene 1` |

### Растения

| Настройка | Что делает |
|---|---|
| `r_autoFoliage 1` | растения распознаются автоматически, осторожный режим |
| `r_foliageTransmission 1` | солнце просвечивает сквозь листья |
| `r_foliageAmbientTransmission 1` | рассеянный свет тоже просвечивает сквозь листья |
| `r_foliageShadowTransmission 1` | тень от листвы пропускает часть солнца |
| `r_foliageSSS 1` | рассеяние света внутри листьев |
| `r_foliageWind 1` | трава колышется от порывов ветра |
| `r_plantWind 1` | папоротники и кусты колышутся на ветру |
| `r_leafFlutter 1` | листья слегка дрожат |
| `r_foliageInteraction 1` | персонажи раздвигают траву и папоротники |
| `r_foliageForceWaves 1` | толчок и притяжение Силы качают растения |
| `r_foliageSaberCut 1` | световой меч срезает растения |
| `r_grassCardMode 1` | кустик травы состоит из двух скрещённых картинок |

### Текстуры, запуск и скорость

| Настройка | Что делает |
|---|---|
| `r_picmip 0` | текстуры в полном разрешении |
| `r_textureMode GL_LINEAR_MIPMAP_LINEAR` | трилинейная фильтрация текстур |
| `r_ext_texture_filter_anisotropic 16` | анизотропная фильтрация 16x |
| `r_gl43 1` | используются возможности OpenGL 4.3 |
| `r_shaderProgramLazy 1` | шейдеры собираются по мере надобности, а не все сразу |
| `r_shaderProgramCache 1` | собранные шейдеры сохраняются на диск |
| `r_shaderCompileProcesses 3` | шейдеры собирают три дополнительных процесса |

## Одинаково на всех уровнях

| Настройка | Что делает |
|---|---|
| `r_bloomThreshold 2` | светятся только места ярче 2 |
| `r_volumetricFog 2` | объёмный туман с лучами, светом и тенями |
| `r_volumetricFogHeightCompare 0` | сравнение дымки у земли выключено |
| `r_ssrCompare 0` | отражения с экрана: включено |
| `r_grassCardCompare 0` | густая трава: включено |
| `r_volumetricSelfShadowCompare 0` | тени внутри густого тумана: включено |
| `r_volumetricMultiScatterCompare 0` | многократное рассеяние света в тумане: включено |
| `r_particleLightingCompare 0` | освещение дыма и пыли: включено |
| `r_volumetricParticlesCompare 0` | объёмный дым: включено |
| `r_cloudsCompare 2` | объёмные облака: **выключено** |
| `r_cloudShadowsCompare 2` | тени облаков: **выключено** |
| `r_volumetricFogCompare 0` | объёмный туман: включено |

## Настройки уровней

### academy1

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.5` | в тени от солнца остаётся 50% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.25` | кадр темнее на 0,25 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/sand.cube` | палитра: песочная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### academy2

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.5` | в тени от солнца остаётся 50% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.25` | кадр темнее на 0,25 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/sand.cube` | палитра: песочная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### academy3

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.5` | в тени от солнца остаётся 50% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.25` | кадр темнее на 0,25 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/sand.cube` | палитра: песочная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### academy4

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.5` | в тени от солнца остаётся 50% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.25` | кадр темнее на 0,25 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/sand.cube` | палитра: песочная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### academy5

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.5` | в тени от солнца остаётся 50% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.25` | кадр темнее на 0,25 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/sand.cube` | палитра: песочная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### academy6

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.5` | в тени от солнца остаётся 50% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.25` | кадр темнее на 0,25 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/sand.cube` | палитра: песочная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### hoth2

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/ice.cube` | палитра: ледяная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### hoth3

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/steel.cube` | палитра: стальная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.07` | сила свечения вокруг ярких мест: примерно вдвое слабее обычной |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### kor1

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.35` | кадр темнее на 0,35 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/ember.cube` | палитра: тёплая, как угли |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_removeLightsFromFx "env/small_fire,env/kor_fire_row,env/kor_fire_pair,env/kor_fire_hall"` | у этих эффектов огня убран собственный свет |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### kor2

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/sand.cube` | палитра: песочная |
| `r_colorGradingIntensity 0.46` | сила цветокоррекции 46% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_atmosphereAerialScale 6` | воздушная дымка вдали усилена в 6 раз |
| `r_removeLightsFromFx "env/small_fire,env/kor_fire_pair,env/kor_fire_hall,env/kor_fire_vault"` | у этих эффектов огня убран собственный свет |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 0` | физическая атмосфера: включено |

### t1_danger

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.45` | в тени от солнца остаётся 45% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/sand.cube` | палитра: песочная |
| `r_colorGradingIntensity 0.46` | сила цветокоррекции 46% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_atmosphereAerialScale 6` | воздушная дымка вдали усилена в 6 раз |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 0` | физическая атмосфера: включено |

### t1_fatal

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.5` | в тени от солнца остаётся 50% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.45` | кадр темнее на 0,45 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/ember.cube` | палитра: тёплая, как угли |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### t1_inter

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.5` | в тени от солнца остаётся 50% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.25` | кадр темнее на 0,25 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/sand.cube` | палитра: песочная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### t1_rail

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/steel.cube` | палитра: стальная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 0` | мокрые поверхности: включено |
| `r_weatherPuddlesCompare 0` | лужи: включено |
| `r_weatherPuddleRipplesCompare 0` | круги от капель в лужах: включено |
| `r_weatherRunoffCompare 0` | потёки воды на стенах: включено |
| `r_rainVolumeCompare 0` | дождевая дымка: включено |
| `r_rainSplashesCompare 0` | брызги от капель: включено |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |
| `r_rainLODCompare 0` | упрощение дождя вдали: включено |
| `r_rainStreaksCompare 0` | современные капли дождя: включено |

Дождь на этом уровне:

| Настройка | Что делает |
|---|---|
| `r_we heavyrain` | идёт сильный дождь |
| `r_rainStreaks 1` | современные капли дождя |
| `r_rainStreakProfiles 1` | форма капель взята с настоящих снимков |
| `r_rainStreakLighting 1` | капли освещаются окружением |
| `r_rainStreakWidth 0.5` | капли вдвое тоньше обычных |
| `r_rainStreakLength 1.95` | капли почти вдвое длиннее |
| `r_rainStreakOpacity 1.9` | капли почти вдвое заметнее |
| `r_rainDynamicLighting 2` | каплю освещают несколько динамических источников |
| `r_rainDynamicMaxLights 4` | не больше четырёх на каплю |
| `r_rainDensity 6` | дождь в 6 раз гуще, это максимум |
| `r_rainWindEffects 1` | ветер влияет на дождь, брызги и мокрую плёнку |
| `r_rainVolume 1` | дождевая дымка включена |
| `r_rainVolumeStrength 0.000045` | густота дождевой дымки: вчетверо ниже обычной |
| `r_rainVolumeHeavyMultiplier 4` | при сильном дожде дымка вчетверо гуще |
| `r_rainVolumeAnisotropy 0.48` | дымка рассеивает свет в основном вперёд |
| `r_rainVolumeGroundStrength 0.00055` | водяная пыль у земли включена |
| `r_rainVolumeGroundHeight 62` | высота слоя этой пыли: 62 единицы |
| `r_rainVolumeMaxDistance 7200` | дальность дождевой дымки: 7200 единиц |
| `r_rainLOD 1` | вдали капли постепенно заменяются дымкой |
| `r_rainLODNear 800` | до 800 единиц капли рисуются все |
| `r_rainLODMid 3150` | дальше 3150 единиц остаётся только дымка |
| `r_rainLODDensityFloor 0.28` | в промежутке остаётся не меньше 28% капель |
| `r_rainLODFarVolumeCoupling 0.2` | дымка почти не зависит от этой замены |
| `r_rainSplashes 1` | брызги от капель включены |
| `r_rainSplashSurfaceResponse 1` | брызги зависят от материала поверхности |
| `r_rainSplashSize 3` | брызги вдвое меньше обычных |
| `r_rainSplashOpacity 0.45` | брызги чуть прозрачнее обычных |
| `r_rainSplashLifetime 200` | брызги живут 0,2 секунды |
| `r_rainSplashMetalStrength 1.4` | брызги на металле в 1,4 раза сильнее |
| `r_ssr 1` | отражения с экрана включены |
| `r_drawfog 1` | туман карты рисуется |
| `r_weatherWetness 1` | поверхности под дождём мокрые |
| `r_weatherWetnessPersistence 0` | после дождя поверхности не остаются мокрыми |
| `r_weatherWetnessStrength 1` | намокание полное |
| `r_weatherWetnessRoughness 1.3` | мокрые поверхности глаже обычного в 1,3 раза |
| `r_weatherWetnessDarkening 1.5` | мокрые поверхности темнеют в 1,5 раза сильнее |
| `r_weatherPuddles 1` | лужи включены |
| `r_weatherPuddleCoverage 0.47` | лужи занимают 47% ровных открытых мест |
| `r_weatherPuddleUseHeightMap 0` | лужи не учитывают рельеф текстуры |
| `r_weatherPuddleRipples 1` | круги от капель в лужах |
| `r_weatherRunoff 1` | вода стекает по стенам |
| `r_weatherRunoffStrength 1.5` | потёки в 1,5 раза сильнее |

### t1_sour

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.78` | в тени от солнца остаётся 78% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/sand.cube` | палитра: песочная |
| `r_colorGradingIntensity 0.46` | сила цветокоррекции 46% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_atmosphereAerialScale 6` | воздушная дымка вдали усилена в 6 раз |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 0` | физическая атмосфера: включено |

### t1_surprise

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.45` | в тени от солнца остаётся 45% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.25` | кадр темнее на 0,25 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/sand.cube` | палитра: песочная |
| `r_colorGradingIntensity 0.46` | сила цветокоррекции 46% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_atmosphereAerialScale 6` | воздушная дымка вдали усилена в 6 раз |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 0` | физическая атмосфера: включено |

### t2_cot

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/sand.cube` | палитра: песочная |
| `r_colorGradingIntensity 0.35` | сила цветокоррекции 35% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 0` | дальность подробного тумана автоматическая (4096 единиц) |
| `r_atmosphereAerialScale 6` | воздушная дымка вдали усилена в 6 раз |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 0` | физическая атмосфера: включено |

### t2_dpred

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.5` | в тени от солнца остаётся 50% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.35` | кадр темнее на 0,35 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/steel.cube` | палитра: стальная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### t2_port

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.15` | кадр темнее на 0,15 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/steel.cube` | палитра: стальная |
| `r_colorGradingIntensity 0.35` | сила цветокоррекции 35% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 0` | дальность подробного тумана автоматическая (4096 единиц) |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### t2_rancor

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.5` | в тени от солнца остаётся 50% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 2` | кривая яркости в стиле AgX: мягче яркие места |
| `r_colorGrading 0` | цветокоррекция выключена |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterWaveAmplitude 0.75` | высота волн: ×0,75 от обычной |
| `r_waterSurfaceNormal 1` | сила мелкой ряби обычная |
| `r_waterSurfaceReflection 1` | сила отражений в воде обычная |
| `r_waterSurfaceRefraction 1` | сила преломления в воде обычная |
| `r_waterSurfaceAbsorption 1` | мутность воды обычная |
| `r_waterSurfaceRoughness 0.06` | шероховатость воды обычная |
| `r_waterSurfaceCompare 0` | современная вода: включено |
| `r_volumetricWaterCompare 0` | толща воды при взгляде из-под воды: включено |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 0` | волны: включено |
| `r_waterGeometryCompare 0` | объёмная поверхность воды: включено |
| `r_waterFlowCompare 0` | течение воды: включено |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### t2_rogue

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/night.cube` | палитра: ночная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### t2_trip

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.68` | в тени от солнца остаётся 68% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/ember.cube` | палитра: тёплая, как угли |
| `r_colorGradingIntensity 0.4` | сила цветокоррекции 40% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterWaveAmplitude 1` | высота волн обычная |
| `r_waterSurfaceNormal 0.38` | сила мелкой ряби: ×0,38 от обычной |
| `r_waterSurfaceReflection 1.28` | сила отражений в воде: ×1,28 от обычной |
| `r_waterSurfaceRefraction 1` | сила преломления в воде обычная |
| `r_waterSurfaceAbsorption 1` | мутность воды обычная |
| `r_waterSurfaceRoughness 0.032` | шероховатость воды ниже обычной: отражения чётче |
| `r_waterSurfaceCompare 0` | современная вода: включено |
| `r_volumetricWaterCompare 0` | толща воды при взгляде из-под воды: включено |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 0` | волны: включено |
| `r_waterGeometryCompare 0` | объёмная поверхность воды: включено |
| `r_waterFlowCompare 0` | течение воды: включено |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### t2_wedge

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.5` | в тени от солнца остаётся 50% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 2` | кривая яркости в стиле AgX: мягче яркие места |
| `r_colorGrading 0` | цветокоррекция выключена |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0008` | пыль в лучах ламп: гуще, чем на других уровнях |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### t3_bounty

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/night.cube` | палитра: ночная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceNormal 0.38` | сила мелкой ряби: ×0,38 от обычной |
| `r_waterSurfaceReflection 1.28` | сила отражений в воде: ×1,28 от обычной |
| `r_waterSurfaceRefraction 1` | сила преломления в воде обычная |
| `r_waterSurfaceAbsorption 1` | мутность воды обычная |
| `r_waterSurfaceRoughness 0.032` | шероховатость воды ниже обычной: отражения чётче |
| `r_waterSurfaceCompare 0` | современная вода: включено |
| `r_volumetricWaterCompare 0` | толща воды при взгляде из-под воды: включено |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### t3_byss

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.35` | кадр темнее на 0,35 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/night.cube` | палитра: ночная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### t3_hevil

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.5` | в тени от солнца остаётся 50% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.4` | кадр темнее на 0,4 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/jade.cube` | палитра: нефритово-зелёная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterWaveAmplitude 2` | высота волн: ×2 от обычной |
| `r_waterSurfaceNormal 0.65` | сила мелкой ряби: ×0,65 от обычной |
| `r_waterSurfaceReflection 1` | сила отражений в воде обычная |
| `r_waterSurfaceRefraction 0.78` | сила преломления в воде: ×0,78 от обычной |
| `r_waterSurfaceAbsorption 0.46` | мутность воды: ×0,46 от обычной |
| `r_waterSurfaceRoughness 0.06` | шероховатость воды обычная |
| `r_waterSurfaceCompare 0` | современная вода: включено |
| `r_volumetricWaterCompare 0` | толща воды при взгляде из-под воды: включено |
| `r_waterfallCompare 0` | современные водопады: включено |
| `r_waterWavesCompare 0` | волны: включено |
| `r_waterGeometryCompare 0` | объёмная поверхность воды: включено |
| `r_waterFlowCompare 0` | течение воды: включено |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### t3_rift

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.25` | кадр темнее на 0,25 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/amethyst.cube` | палитра: аметистовая |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### t3_stamp

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/steel.cube` | палитра: стальная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### taspir1

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/ember.cube` | палитра: тёплая, как угли |
| `r_colorGradingIntensity 0.4` | сила цветокоррекции 40% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### taspir2

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/ember.cube` | палитра: тёплая, как угли |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterWaveAmplitude 0.75` | высота волн: ×0,75 от обычной |
| `r_waterSurfaceNormal 0.38` | сила мелкой ряби: ×0,38 от обычной |
| `r_waterSurfaceReflection 1.28` | сила отражений в воде: ×1,28 от обычной |
| `r_waterSurfaceRefraction 1` | сила преломления в воде обычная |
| `r_waterSurfaceAbsorption 1` | мутность воды обычная |
| `r_waterSurfaceRoughness 0.032` | шероховатость воды ниже обычной: отражения чётче |
| `r_waterSurfaceCompare 0` | современная вода: включено |
| `r_volumetricWaterCompare 0` | толща воды при взгляде из-под воды: включено |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 0` | волны: включено |
| `r_waterGeometryCompare 0` | объёмная поверхность воды: включено |
| `r_waterFlowCompare 0` | течение воды: включено |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### vjun1

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 0` | цветокоррекция выключена |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterWaveAmplitude 2.4` | высота волн: ×2,4 от обычной |
| `r_waterSurfaceNormal 1.45` | сила мелкой ряби: ×1,45 от обычной |
| `r_waterSurfaceReflection 1` | сила отражений в воде обычная |
| `r_waterSurfaceRefraction 1` | сила преломления в воде обычная |
| `r_waterSurfaceAbsorption 1` | мутность воды обычная |
| `r_waterSurfaceRoughness 0.105` | шероховатость воды выше обычной: отражения размытее |
| `r_waterSurfaceCompare 0` | современная вода: включено |
| `r_volumetricWaterCompare 0` | толща воды при взгляде из-под воды: включено |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 0` | волны: включено |
| `r_waterGeometryCompare 0` | объёмная поверхность воды: включено |
| `r_waterFlowCompare 0` | течение воды: включено |
| `r_weatherWetnessCompare 0` | мокрые поверхности: включено |
| `r_weatherPuddlesCompare 0` | лужи: включено |
| `r_weatherPuddleRipplesCompare 0` | круги от капель в лужах: включено |
| `r_weatherRunoffCompare 0` | потёки воды на стенах: включено |
| `r_rainVolumeCompare 0` | дождевая дымка: включено |
| `r_rainSplashesCompare 0` | брызги от капель: включено |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |
| `r_rainLODCompare 0` | упрощение дождя вдали: включено |
| `r_rainStreaksCompare 0` | современные капли дождя: включено |

Дождь на этом уровне:

| Настройка | Что делает |
|---|---|
| `r_we heavyrain` | идёт сильный дождь |
| `r_rainStreaks 1` | современные капли дождя |
| `r_rainStreakProfiles 1` | форма капель взята с настоящих снимков |
| `r_rainStreakLighting 1` | капли освещаются окружением |
| `r_rainStreakWidth 0.5` | капли вдвое тоньше обычных |
| `r_rainStreakLength 1.95` | капли почти вдвое длиннее |
| `r_rainStreakOpacity 1.9` | капли почти вдвое заметнее |
| `r_rainDynamicLighting 2` | каплю освещают несколько динамических источников |
| `r_rainDynamicMaxLights 4` | не больше четырёх на каплю |
| `r_rainDensity 6` | дождь в 6 раз гуще, это максимум |
| `r_rainWindEffects 1` | ветер влияет на дождь, брызги и мокрую плёнку |
| `r_rainVolume 1` | дождевая дымка включена |
| `r_rainVolumeStrength 0.000045` | густота дождевой дымки: вчетверо ниже обычной |
| `r_rainVolumeHeavyMultiplier 4` | при сильном дожде дымка вчетверо гуще |
| `r_rainVolumeAnisotropy 0.48` | дымка рассеивает свет в основном вперёд |
| `r_rainVolumeGroundStrength 0.00055` | водяная пыль у земли включена |
| `r_rainVolumeGroundHeight 62` | высота слоя этой пыли: 62 единицы |
| `r_rainVolumeMaxDistance 7200` | дальность дождевой дымки: 7200 единиц |
| `r_rainLOD 1` | вдали капли постепенно заменяются дымкой |
| `r_rainLODNear 800` | до 800 единиц капли рисуются все |
| `r_rainLODMid 3150` | дальше 3150 единиц остаётся только дымка |
| `r_rainLODDensityFloor 0.28` | в промежутке остаётся не меньше 28% капель |
| `r_rainLODFarVolumeCoupling 0.2` | дымка почти не зависит от этой замены |
| `r_rainSplashes 1` | брызги от капель включены |
| `r_rainSplashSurfaceResponse 1` | брызги зависят от материала поверхности |
| `r_rainSplashSize 3` | брызги вдвое меньше обычных |
| `r_rainSplashOpacity 0.45` | брызги чуть прозрачнее обычных |
| `r_rainSplashLifetime 200` | брызги живут 0,2 секунды |
| `r_rainSplashMetalStrength 1` | брызги на металле обычные |
| `r_ssr 1` | отражения с экрана включены |
| `r_drawfog 1` | туман карты рисуется |
| `r_weatherWetness 1` | поверхности под дождём мокрые |
| `r_weatherWetnessPersistence 0` | после дождя поверхности не остаются мокрыми |
| `r_weatherWetnessStrength 1` | намокание полное |
| `r_weatherWetnessRoughness 1.3` | мокрые поверхности глаже обычного в 1,3 раза |
| `r_weatherWetnessDarkening 1.5` | мокрые поверхности темнеют в 1,5 раза сильнее |
| `r_weatherPuddles 1` | лужи включены |
| `r_weatherPuddleCoverage 0.47` | лужи занимают 47% ровных открытых мест |
| `r_weatherPuddleUseHeightMap 0` | лужи не учитывают рельеф текстуры |
| `r_weatherPuddleRipples 1` | круги от капель в лужах |
| `r_weatherRunoff 1` | вода стекает по стенам |
| `r_weatherRunoffStrength 1.5` | потёки в 1,5 раза сильнее |

### vjun2

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation -0.5` | кадр темнее на 0,5 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/steel.cube` | палитра: стальная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterWaveAmplitude 0.75` | высота волн: ×0,75 от обычной |
| `r_waterSurfaceNormal 0.65` | сила мелкой ряби: ×0,65 от обычной |
| `r_waterSurfaceReflection 1` | сила отражений в воде обычная |
| `r_waterSurfaceRefraction 0.78` | сила преломления в воде: ×0,78 от обычной |
| `r_waterSurfaceAbsorption 0.46` | мутность воды: ×0,46 от обычной |
| `r_waterSurfaceRoughness 0.06` | шероховатость воды обычная |
| `r_waterSurfaceCompare 0` | современная вода: включено |
| `r_volumetricWaterCompare 0` | толща воды при взгляде из-под воды: включено |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 0` | волны: включено |
| `r_waterGeometryCompare 0` | объёмная поверхность воды: включено |
| `r_waterFlowCompare 0` | течение воды: включено |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### vjun3

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/steel.cube` | палитра: стальная |
| `r_colorGradingIntensity 0.72` | сила цветокоррекции 72% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterSurfaceCompare 2` | современная вода: **выключено** |
| `r_volumetricWaterCompare 2` | толща воды при взгляде из-под воды: **выключено** |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 2` | волны: **выключено** |
| `r_waterGeometryCompare 2` | объёмная поверхность воды: **выключено** |
| `r_waterFlowCompare 2` | течение воды: **выключено** |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### yavin1

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.68` | в тени от солнца остаётся 68% яркости |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/jade.cube` | палитра: нефритово-зелёная |
| `r_colorGradingIntensity 0.6` | сила цветокоррекции 60% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterWaveAmplitude 1.5` | высота волн: ×1,5 от обычной |
| `r_waterSurfaceNormal 0.65` | сила мелкой ряби: ×0,65 от обычной |
| `r_waterSurfaceReflection 1.18` | сила отражений в воде: ×1,18 от обычной |
| `r_waterSurfaceRefraction 0.78` | сила преломления в воде: ×0,78 от обычной |
| `r_waterSurfaceAbsorption 0.46` | мутность воды: ×0,46 от обычной |
| `r_waterSurfaceRoughness 0.06` | шероховатость воды обычная |
| `r_waterSurfaceCompare 0` | современная вода: включено |
| `r_volumetricWaterCompare 0` | толща воды при взгляде из-под воды: включено |
| `r_waterfallCompare 0` | современные водопады: включено |
| `r_waterWavesCompare 0` | волны: включено |
| `r_waterGeometryCompare 0` | объёмная поверхность воды: включено |
| `r_waterFlowCompare 0` | течение воды: включено |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### yavin1b

| Настройка | Что делает |
|---|---|
| `r_forceSun 1` | солнце в реальном времени включено принудительно |
| `r_forceSunAmbientScale 0.68` | в тени от солнца остаётся 68% яркости |
| `r_cameraMode 0` | обычная камера rend2; работает её прежняя автоэкспозиция (`r_autoExposure 1`) |
| `r_exposureCompensation -0.45` | кадр темнее на 0,45 ступени экспозиции |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/jade.cube` | палитра: нефритово-зелёная |
| `r_colorGradingIntensity 0.6` | сила цветокоррекции 60% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 1` | дымка у земли включена |
| `r_volumetricFogHeightOpaqueDistance 11000` | дымка непрозрачна на расстоянии 11000 единиц |
| `r_volumetricFogScale 0.5` | густота тумана ×0,5 от обычной |
| `r_volumetricFogFar 0` | дальность подробного тумана автоматическая (4096 единиц) |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterWaveAmplitude 1.5` | высота волн: ×1,5 от обычной |
| `r_waterSurfaceNormal 0.65` | сила мелкой ряби: ×0,65 от обычной |
| `r_waterSurfaceReflection 1.18` | сила отражений в воде: ×1,18 от обычной |
| `r_waterSurfaceRefraction 0.78` | сила преломления в воде: ×0,78 от обычной |
| `r_waterSurfaceAbsorption 0.46` | мутность воды: ×0,46 от обычной |
| `r_waterSurfaceRoughness 0.06` | шероховатость воды обычная |
| `r_waterSurfaceCompare 0` | современная вода: включено |
| `r_volumetricWaterCompare 0` | толща воды при взгляде из-под воды: включено |
| `r_waterfallCompare 0` | современные водопады: включено |
| `r_waterWavesCompare 0` | волны: включено |
| `r_waterGeometryCompare 0` | объёмная поверхность воды: включено |
| `r_waterFlowCompare 0` | течение воды: включено |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |

### yavin2

| Настройка | Что делает |
|---|---|
| `r_forceSun 0` | солнце принудительно не включается |
| `r_cameraMode 2` | физическая камера с автоэкспозицией |
| `r_exposureCompensation 0` | яркость кадра без поправки |
| `r_toneMapMode 0` | обычная плёночная кривая яркости rend2 |
| `r_colorGrading 1` | цветокоррекция включена |
| `r_colorGradingLUT luts/campaign/jade.cube` | палитра: нефритово-зелёная |
| `r_colorGradingIntensity 0.6` | сила цветокоррекции 60% |
| `r_bloomIntensity 0.15` | сила свечения вокруг ярких мест обычная |
| `r_volumetricFogHeight 0` | дымка у земли выключена |
| `r_volumetricFogScale 1` | густота тумана обычная |
| `r_volumetricFogFar 6400` | дальность подробного тумана 6400 единиц |
| `r_vfogModelBeamDust 0.0005` | пыль в лучах ламп обычная для этого набора |
| `r_waterWaveAmplitude 1` | высота волн обычная |
| `r_waterSurfaceNormal 0.38` | сила мелкой ряби: ×0,38 от обычной |
| `r_waterSurfaceReflection 1.28` | сила отражений в воде: ×1,28 от обычной |
| `r_waterSurfaceRefraction 1` | сила преломления в воде обычная |
| `r_waterSurfaceAbsorption 1` | мутность воды обычная |
| `r_waterSurfaceRoughness 0.032` | шероховатость воды ниже обычной: отражения чётче |
| `r_removeLightsFromFx "env/small_fire"` | у этих эффектов огня убран собственный свет |
| `r_waterSurfaceCompare 0` | современная вода: включено |
| `r_volumetricWaterCompare 0` | толща воды при взгляде из-под воды: включено |
| `r_waterfallCompare 2` | современные водопады: **выключено** |
| `r_waterWavesCompare 0` | волны: включено |
| `r_waterGeometryCompare 0` | объёмная поверхность воды: включено |
| `r_waterFlowCompare 0` | течение воды: включено |
| `r_weatherWetnessCompare 2` | мокрые поверхности: **выключено** |
| `r_weatherPuddlesCompare 2` | лужи: **выключено** |
| `r_weatherPuddleRipplesCompare 2` | круги от капель в лужах: **выключено** |
| `r_weatherRunoffCompare 2` | потёки воды на стенах: **выключено** |
| `r_rainVolumeCompare 2` | дождевая дымка: **выключено** |
| `r_rainSplashesCompare 2` | брызги от капель: **выключено** |
| `r_atmosphereCompare 2` | физическая атмосфера: **выключено** |
