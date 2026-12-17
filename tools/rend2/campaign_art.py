"""Display-referred campaign looks and map-specific trial settings."""
from itertools import product

# RGB bias in the shadows and lights, saturation and middle-grey lift.
PALETTES = {
    "sand": ((-.035, .005, .05), (.07, .023, -.06), 1.10, .035),
    "ice": ((-.035, .01, .065), (-.02, .012, .035), .88, .045),
    "ember": ((.015, -.01, -.005), (.085, .01, -.065), 1.13, .055),
    "night": ((-.008, .014, .052), (.025, .002, -.024), 1.15, .060),
    "jade": ((-.025, .025, .025), (.04, .025, -.044), 1.18, .055),
    "steel": ((-.015, .008, .032), (.022, .008, -.012), .80, .075),
    "amethyst": ((.014, -.01, .05), (.055, -.014, .035), 1.14, .08),
}


def cube(palette):
    low, high, saturation, lift = PALETTES[palette]
    rows = ["LUT_3D_SIZE 17"]
    for b, g, r in product(range(17), repeat=3):
        rgb = [r/16, g/16, b/16]
        y = sum(a*w for a, w in zip(rgb, (.2126, .7152, .0722)))
        out = []
        for x, lo, hi in zip(rgb, low, high):
            bias = lift + (1-y)*lo + y*hi
            value = y + (x-y)*saturation + 4*y*(1-y)*bias
            out.append(f"{min(1,max(0,value)):.5f}")
        rows.append(" ".join(out))
    return "\n".join(rows)+"\n"


def lut_path(name):
    return f"luts/campaign/{name}.cube"

# Each view has its own shortlist. A dash keeps the natural camera.
VIEWS = {
    "t2_trip": [
        ("basin", "12696 8512 1610 24 9", "clear ripple bronze still"),
        ("pillars", "-8900 1500 1690 55 6", "clear ripple bronze"),
        ("valley", "-", "sand aces mist amber")],
    "t3_rift": [
        ("crystals", "1144 6140 2370 270 3", "amethyst steel agx glow open"),
        ("stairs", "2400 2456 -2010 74 -5", "amethyst steel agx glow open")],
    "taspir2": [
        ("bridge", "-6808 1920 1740 0 3", "ember steel open aces"),
        ("coolant", "-320 352 -90 0 18", "still clear ripple steel"),
        ("forge", "320 1536 1100 185 4", "ember steel open aces")],
    "vjun2": [("sluice", "1350 710 260 90 14", "still clear ripple steel"),
              ("works", "-", "steel ember glow agx")],
    "vjun1": [("basin", "3100 5000 490 235 8", "bronze ripple clear"),
              ("storm", "-7000 6500 880 270 -7", "steel ember dim mist")],
    "t3_bounty": [("pool", "-5856 1232 80 180 15", "still clear bronze night"),
                  ("square", "-", "night amethyst agx dim")],
    "t3_hevil": [("lake", "384 200 -60 180 13", "jade steel clear ripple still bronze"),
                 ("falls", "512 -2208 -1840 90 8", "clear ripple jade"),
                 ("garden", "-1100 -500 1470 355 8", "sun shade jade canopy")],
    "yavin1b": [("stream", "690 -4303 188 349 0", "sun canopy shade jade clear ripple fern")],
    "yavin1": [("landing", "2100 3550 520 140 12", "sun canopy shade jade clear ripple fern"),
               ("trail", "-", "sun canopy shade jade"),
               ("brook", "1240 -4144 205 185 7", "sun canopy jade clear ripple fern")],
    "yavin2": [("grotto", "-1660 -4656 -432 85 18", "clear still jade"),
               ("pool", "-1504 1568 -434 0 16", "still clear jade"),
               ("temple", "-", "sun canopy shade jade")],
    "t1_danger": [("wreck", "-", "sun hard desert sand aces sky")],
    "t1_surprise": [("canyon", "-", "sun hard sand desert sky agx")],
    "t2_rogue": [("city", "-", "night steel glow open aces")],
    "t1_rail": [("train", "-1500 0 552 180 12", "night steel glow open")],
    "taspir1": [("pad", "-", "ember aces amber mist dim")],
    "hoth2": [("snow", "-", "ice aces dim whiteout")],
    "hoth3": [("hangar", "3808 -400 60 270 -10", "ice steel agx")],
    "t1_fatal": [("dock", "-", "ember steel open agx")],
    "t3_byss": [("deck", "-", "steel night open glow")],
    "vjun3": [("steam", "-", "jade steel open glow")],
    "kor1": [("tomb", "-", "ember sand glow open")],
    "t2_rancor": [("tunnel", "-", "steel sand agx dim")],
    "t1_sour": [("port", "6684 -3072 420 245 10", "sun hard desert oasis sand aces"),
                ("alley", "-", "oasis sand aces")],
    "t2_dpred": [("yard", "448 -2016 550 279 8", "steel ember night open agx"),
                 ("field", "2984 -3312 930 108 10", "steel ember open agx"),
                 ("cellblock", "-1102 -4317 110 20 4", "steel ember open agx"),
                 ("runway", "2256 -2344 630 30 3", "steel ember open agx")],
    "kor2": [("crypt", "-", "ember glow open aces sand oasis"), ("ruins","7968 5504 -1950 270 12","sun shade sand desert oasis aces")],
    "t3_stamp": [("bay", "1249 519 140 180 0", "steel night glow open")],
    "t1_inter": [("court", "-", "sand jade dim aces")],
    "t2_wedge": [("platform", "2560 1024 470 180 3", "ember steel agx dim sun shade")],
}
for i in range(1, 7):
    VIEWS[f"academy{i}"] = [("hall", "-", "sand jade steel aces")]

BASE = dict(forceSun=0, forceSunAmbientScale=.5, atmosphereCompare=2, cloudsCompare=2,
            cloudShadowsCompare=2, atmosphereAerialScale=1, cloudCoverage=.5,
            colorGrading=0, colorGradingIntensity=1, colorGradingLUT="*identity",
            toneMapMode=0, exposureCompensation=0, waterSurfaceNormal=1,
            waterSurfaceReflection=1, waterSurfaceRefraction=1, waterSurfaceAbsorption=1,
            waterSurfaceRoughness=.06, bloomThreshold=2)
TRIAL = {
    "sun": dict(forceSun=1),
    "hard": dict(forceSun=1, forceSunAmbientScale=.34),
    "shade": dict(forceSun=1, forceSunAmbientScale=.72),
    "sky": dict(forceSun=1, atmosphereCompare=0, atmosphereAerialScale=9,
                cloudsCompare=0, cloudCoverage=.32),
    "aces": dict(toneMapMode=1),
    "agx": dict(toneMapMode=2),
    "glow": dict(bloomIntensity=.24, bloomThreshold=1.45),
    "open": dict(exposureCompensation=.34),
    "dim": dict(exposureCompensation=-.29),
    "clear": dict(waterSurfaceAbsorption=.46, waterSurfaceRefraction=.78, waterSurfaceNormal=.65),
    "still": dict(waterSurfaceNormal=.38, waterSurfaceRoughness=.032, waterSurfaceReflection=1.28),
    "ripple": dict(waterSurfaceNormal=1.45, waterSurfaceRoughness=.105, waterWaveAmplitude=2.4),
    "bronze": dict(waterSurfaceAbsorption=1.65, waterSurfaceReflection=1.32, waterSurfaceRoughness=.09),
    "mist": dict(volumetricFogStaticScale=.93),
    "whiteout": dict(volumetricFogScale=.34, volumetricFogStaticScale=1.13),
}
for key in PALETTES:
    TRIAL[key] = dict(colorGrading=1, colorGradingLUT=lut_path(key), colorGradingIntensity=.72)
TRIAL["desert"] = dict(TRIAL["sand"], forceSun=1, forceSunAmbientScale=.45, atmosphereCompare=0,
                       atmosphereAerialScale=6, colorGradingIntensity=.46)
TRIAL["oasis"] = dict(TRIAL["desert"], forceSunAmbientScale=.78)
TRIAL["canopy"] = dict(TRIAL["jade"], forceSun=1, forceSunAmbientScale=.68,
                       colorGradingIntensity=.6, volumetricFogSunScale=.48)
TRIAL["fern"] = dict(TRIAL["canopy"], **TRIAL["clear"], waterSurfaceReflection=1.18)
TRIAL["amber"] = dict(TRIAL["ember"], colorGradingIntensity=.4, forceSun=1,
                      forceSunAmbientScale=.68, volumetricFogSunScale=.14)


# Labels refer to the exact trials above. Independent water and grading
# choices compose in order. Omit rejected scout cameras from the gallery.
OMIT = {("yavin1","landing"), ("yavin2","grotto"), ("t2_dpred","yard"), ("t2_dpred","runway")}
CHOICE = {
    "academy1": "sand",
    "academy2": "sand",
    "academy3": "sand",
    "academy4": "sand",
    "academy5": "sand",
    "academy6": "sand",
    "hoth2": "ice",
    "hoth3": "steel",
    "kor1": "ember",
    "kor2": "oasis",
    "t1_danger": "desert",
    "t1_fatal": "ember",
    "t1_inter": "sand",
    "t1_rail": "steel",
    "t1_sour": "oasis",
    "t1_surprise": "desert",
    "t2_dpred": "steel",
    "t2_rancor": "agx",
    "t2_rogue": "night",
    "t2_trip": "amber still",
    "t2_wedge": "agx",
    "t3_bounty": "night still",
    "t3_byss": "night",
    "t3_hevil": "jade clear",
    "t3_rift": "amethyst",
    "t3_stamp": "steel",
    "taspir1": "amber",
    "taspir2": "ember still",
    "vjun1": "ripple",
    "vjun2": "steel clear",
    "vjun3": "steel",
    "yavin1": "fern",
    "yavin1b": "fern",
    "yavin2": "canopy still",
}


def selected(name):
    settings = BASE.copy()
    for label in CHOICE[name].split():
        settings.update(TRIAL[label])
    return settings


NOTES = {
    "hoth2": "В метель на перевале сильнее всего работает холодная палитра. Более густая завеса скрывает гребень, ACES делает снег сумеречным. Оставил самозатенение и исходный свет без дополнительного солнца.",
    "hoth3": "Под лампами базы оставил слабое свечение 0,07. Стальная коррекция даёт нейтральные белые светильники и холодные стены. Ледяной вариант слишком близок к цвету открытого снега.",
    "kor1": "В глубине гробницы выбрал тёплый свет на рельефах. Светлый проём остаётся ориентиром. Повышение экспозиции даёт меньше цветового разделения огня и камня.",
    "kor2": "Сопоставил факелы в склепе и светлые руины. Солнце с мягкой тенью оставляет читаемой кладку внутри, а снаружи отделяет выступы от песчаника. ACES слишком сильно затемняет гробницу.",
    "t1_danger": "Над обломками оставил голубое небо. Контраст солнечных теней отделяет корпус от песка, слабая дымка уводит гряду вдаль. Второй слой облаков здесь избыточен.",
    "t1_fatal": "На фоне космоса тёплое отражение отделяет обшивку от пустоты. Увеличение экспозиции ярче подсвечивает лампы, но мало помогает дальней стене. Сохранил тёмный фон.",
    "t1_inter": "В учебном зале песочный оттенок смягчает серый камень и поддерживает цвет пола. ACES скрывает нижнюю часть стен. Для верхних проёмов оставил запечённый рисунок.",
    "t1_rail": "В дождь над поездом сохранил плотное штатное небо. Приглушил насыщенность синих лучей стальной коррекцией. На светлом металле видны отдельные капли. Солнце и облака отключены.",
    "t1_sour": "Во дворе космопорта важна тень под кораблём. В крытом проходе заполнение 0,45 скрывает стены. Поднял его до 0,78 и сохранил тёплое солнце снаружи.",
    "t1_surprise": "Тень на песке обозначает выход в освещённую часть ущелья. При заполнении 0,34 передний план слишком тёмный. Выбрал 0,45, тёплый камень и лёгкую воздушную перспективу.",
    "t2_dpred": "На дворе у посадочной площадки и у мостков стальная коррекция приглушает желтизну бетона. Увеличение экспозиции выбеливает световые полосы. Сохранил пасмурное освещение.",
    "t2_rancor": "В тоннеле AgX сглаживает переход между ярким выходом и влажными стенками. Вода на этой карте занимает несколько крошечных участков. Не менял оптику по виду коридора.",
    "t2_rogue": "Ночной город освещён точками на перилах и голубым порталом. ACES почти стирает дорожку, прибавка экспозиции высветляет фон. Холодная коррекция оставляет различимым край моста.",
    "t2_trip": "В долине сохранил плотность 0,35 и запечённый свет 0,75. При включённом солнце ограничил его вклад в туман до 0,14, чтобы сохранить контуры монолитов. В чаше у ступеней гладь даёт длинные отражения. В мелководье у столбов по-прежнему видно дно.",
    "t2_wedge": "На платформе AgX смягчает жёлтое небо, сохраняя оранжевые полосы башни. Обе пробы направленного света сильнее затемняют уже тёмную обшивку. Оставил рассеянное освещение газовой планеты.",
    "t3_bounty": "В ночной площади синий свет отделяет фасады от тёплых ниш. В маленьком бассейне оставил гладкие блики без фоновых волн. Сохранил рисованное ночное небо.",
    "t3_byss": "На палубе холодные полутона отделяют гладкий настил от чёрных ниш, красные индикаторы остаются акцентами. Солнечный свет внутри корабля не добавлял.",
    "t3_hevil": "В затопленном дворе у ворот и у нижнего слива уменьшил поглощение и искажение дна. Зеленоватый тон связывает воду и влажные скалы. В верхнем дворе принудительное солнце слишком сильно затемняет башни и дорожку, поэтому оставил рассеянный свет.",
    "t3_rift": "У кристалла и в нижнем зале фиолетовые грани отделяются от голубого камня. Аметист проявляет фактуру за источником света. Повышение bloom почти ничего не меняет на лестнице. Прямой солнечный свет в глубине комплекса не нужен.",
    "t3_stamp": "В проходе жёлтые стойки задают ритм, а свет в конце ведёт вперёд. Стальная палитра уменьшает желтизну и проявляет тёмные панели. Внутри ангара нет неба.",
    "taspir1": "У посадочной площадки дымка уже жёлтая. Слабое прямое рассеяние 0,14 даёт мягкое свечение, башня за кораблём остаётся различима. ACES проваливает чёрный настил.",
    "taspir2": "После вступления видны мост и площадка над лавой. ACES прячет фермы в темноте. Тёплая коррекция поддерживает цвет металла в свете лавы, а у холодного резервуара сглажены мелкие блики.",
    "vjun1": "На открытом водоёме разбил длинные отражения фонарей рябью. Под дождём сохранил медный оттенок скал и грязный воздух. При усилении света в тумане пропадает глубина ущелья. Солнце и облака отключены.",
    "vjun2": "У движущейся заслонки важен рисунок воды под белыми лампами. Уменьшил поглощение и мелкую рябь. Стальная палитра приглушает оранжевый отсвет в цехе и сохраняет читаемость тёмных пролётов.",
    "vjun3": "Пар получает зелёный свет от помещения. Слегка снизил насыщенность всего кадра, чтобы он не превращался в одно зелёное пятно. Сохранил авторские цвет и плотность пара.",
    "yavin1": "На тропе и у водопада выбрал мягкую солнечную тень и зелёные полутона. В ручье видны песчаное дно и светлая струя. Усиление ряби дробит отражение.",
    "yavin1b": "Поток у корабля остаётся светлым в тени деревьев. Снизил прямой вклад солнца в дымку до 0,48. Дистанцию непрозрачности оставил 11 000, иначе теряется дальний борт.",
    "yavin2": "Во дворе жёсткая тень скрывает дорожку у храма. Сохранил солнце с заполнением 0,68. В бассейне под аркой спокойная поверхность собирает отражение светлого проёма.",
}
for i in range(1, 7):
    NOTES[f"academy{i}"] = "Тот же зал во всех шести эпизодах Академии. Выбрал единый тёплый тон для непрерывности. У решётки ACES теряет камень в тенях, зелёная коррекция окрашивает плиты. Оставил запечённую полосу света на полу."
