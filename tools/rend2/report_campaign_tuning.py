"""Build a per-map comparison and decision log from the campaign tuning captures."""
import argparse
import csv
from html import escape
import os
from pathlib import Path
import re
import statistics
from zipfile import ZipFile

from PIL import Image, ImageChops, ImageStat

from build_campaign_look import FOG, GRASS, KEEP_SKY, MAPS, PACK_NAME, RAIN, START_CONFIG, WATER, profile
from capture_campaign_tuning import ROOT, SMOKE_EFX, fog_light_variants, variants

REASONS = {
    "characters": "Нужны крупные планы лиц и кожи при нескольких источниках света. Общий кадр уровня для этого недостаточен.",
    "effects": "Эффекты зависят от события, источника и материала. Для выпуска нужны повторяемые боевые сцены и авторские EFX.",
    "lighting": "Для выбора нужны дополнительные ракурсы с динамическими источниками или сравнение стартовых режимов. Настройки материалов и освещения могут влиять на другие помещения.",
    "materials": "Тонкие детали и рельеф требуют близкого кадра под скользящим светом. Один обзорный кадр не позволяет выбрать общий масштаб.",
    "post-processing": "Эти параметры меняют весь кадр. Нужны светлая и тёмная сцены, чтобы оценить диапазон, читаемость и переходы экспозиции.",
    "reflections": "Отражения зависят от шероховатости и объектов в кадре. Для изменения внутренних настроек нужна серия ракурсов.",
    "shadows": "Для выбора фильтра и разрешения нужны движения камеры, разные дистанции и измерения GPU. Режимы, требующие запуска, проверяются отдельно.",
    "fog": "Цвет местных объёмов и параметры штатных fog-шейдеров привязаны к карте. Случайное переопределение меняет видимость, цвет среды и дальний план.",
    "sky": "Для выбора неба, облаков и их теней нужны кадры с открытым горизонтом и движение во времени.",
    "water": "Для этих параметров нужны отдельные кадры у берега, под водой и при движении. Тест современной поверхности покрывает лишь надводный ракурс.",
    "weather": "Качество дождя, брызг и линзы зависит от движения, времени и ракурса. Нужны последовательности кадров.",
    "foliage": "Реакция травы и листвы требует движения, взаимодействия и измерений на дальних дистанциях.",
}
NOTES = {
    "academy1": "Проём уже даёт читаемый рисунок на полу. Принудительное солнце затемняет боковые стены; экспозицию оставил общей.",
    "academy2": "Луч через проём и швы пола видны в исходном кадре. Повышенная экспозиция сильнее засвечивает окно.",
    "academy3": "Сохранил светлую полосу на полу и читаемость опор. Режим с усиленной тенью снижает детализацию камня.",
    "academy4": "Не повышал яркость всего зала ради стартовой позиции. Окно и дорожка света уже задают направление.",
    "academy5": "Оставил исходный контраст прохода. Вариант с принудительным солнцем затемняет соседние каменные секции.",
    "academy6": "Стартовый зал использует тот же рисунок света, что и остальные академии. Общий тонмаппинг сохраняет сходный вид между посещениями.",
    "hoth2": "Самозатенение штатного солнца добавляет объём снежной дымке у склонов. Плотность 0,25 сохраняет дальний контур.",
    "hoth3": "У ламп уменьшен bloom, а вклад запечённого света в туман поднят до 0,75. При 1,45 проход становится слишком светлым.",
    "kor1": "В зале сохранены тёплые островки света и рисунок плит. Повышение общей экспозиции стоит перепроверить у факелов и снаружи.",
    "kor2": "Свет от факелов остаётся главным ориентиром. Принудительное солнце притемняет пол и торец коридора.",
    "t1_danger": "Сохранён контраст песка, металла и голубого неба. С AgX небо мягче, но выбранный стартовый кадр не даёт основания менять тонмаппинг всей пустыни.",
    "t1_fatal": "У корпуса корабля локальный свет держит читаемую кромку. Принудительное солнце сильнее затемняет площадку.",
    "t1_inter": "Сохранены запечённый свет ангара и отражения транспорта. При усилении экспозиции светлая стена отвлекает от техники.",
    "t1_sour": "Штатный жёлтый свет сохраняет характер коридора. Подъём экспозиции осветляет проём сильнее, чем теневой передний план.",
    "t1_surprise": "Солнечная тень в ущелье выразительна, но принудительный режим перекрывает часть тёплого песка. Сохранён исходный баланс.",
    "t2_dpred": "В тесном проходе важны локальные светильники и отражение металла. Добавление общей дымки закроет отделку возле камеры.",
    "t2_rancor": "Яркий торец туннеля и затенённые стены задают глубину. Увеличение вклада запечённого света мало меняет этот кадр.",
    "t2_rogue": "Сохранены холодный мост, голубой дальний свет и авторский силуэт города. Принудительное солнце приглушает настил.",
    "t2_trip": "Выбраны плотность 0,35 и вклад запечённого света 0,75. При 0,1 дымка почти чёрная, при 1,45 теряются края башен и скал.",
    "t2_wedge": "Сохранена тёплая окраска неба на выходе и холодный металл внутри. Повышенная экспозиция выбеливает светлую стену.",
    "t3_bounty": "Синий свет пола и тёплые стены читаются без дополнительного рассеяния. Волны и течение остаются отключёнными на спокойной воде.",
    "t3_byss": "В ангаре сохранены тёмный фон и редкие яркие вывески. По кадру с порога нельзя надёжно выбрать яркость всего уровня.",
    "t3_hevil": "В бассейне вклад запечённого света 0,45 подчёркивает цвет воды. Жёсткая солнечная тень скрывает камень у берега.",
    "t3_rift": "Голубой свет скал остаётся локальным. В серии тумана камера сместилась, поэтому значения не менял по разнице кадров.",
    "t3_stamp": "Сохранены холодные полосы и рабочие светильники фабрики. Пробный дым локален; постоянный объём на карте не добавлен.",
    "taspir1": "Принудительное солнце усиливает золотую дымку, но дальние башни теряют края. Штатный профиль оставляет башни и корпус читаемыми.",
    "taspir2": "В выбранном ракурсе доминирует блестящая панель. Повышение светового вклада тумана мало влияет на неё; подводный ракурс нужен отдельно.",
    "vjun2": "В ангаре сохранён рисунок потолочных ламп. Увеличение запечённого вклада в туман мало меняет снимок с порога.",
    "vjun3": "Штатный пар форсунок включён в объёмный туман. Освещение частиц подхватывает зелёный свет помещения. Палитра и экстинкция EFX сохранены.",
    "yavin1": "В лесу сохранены тени между камнями. Больший вклад запечённого света в дымку мало меняет стартовый кадр.",
    "yavin1b": "Дистанция до непрозрачности увеличена до 11 000, вклад запечённого света поднят до 0,45. У ручья остаётся тонкий светлый слой.",
    "yavin2": "Сохранён контраст тёплой стены и светлого внутреннего двора. Солнечная тень уменьшает читаемость пола у входа.",
    "vjun1": "Тёплый цвет площадки задают свет и дождевой пресет. Для статических и динамических источников проверены отдельные варианты.",
    "t1_rail": "Синие огни на крыше и диагональный дождь сохранены. Случайное добавление широкого облака дыма скрывает ориентиры.",
}


def reason(scope, name):
    if scope == "water" and name not in WATER:
        return "В таблице материалов BSP нет поверхностей с CONTENTS_WATER."
    if scope == "weather":
        return ("Карта использует пользовательский дождевой пресет. Для правки анимации нужна серия кадров."
                if name in RAIN else "Дождевой профиль кампании здесь не включён.")
    if scope == "foliage" and name not in GRASS:
        return "Профиль травы кампании здесь не используется. Отдельные модели растений требуют собственного ракурса."
    if scope == "sky" and name in KEEP_SKY:
        return "Профиль сохраняет авторское небо или освещение интерьера."
    if scope == "fog" and name not in FOG and name not in RAIN:
        return "Профиль использует штатный туман поверхностей. Цвет и плотность локального тестового дыма не повод включать сетку по всей карте."
    return REASONS[scope]


def catalog():
    names = {}
    for scope in REASONS:
        source = (ROOT / "docs/rendering-features" / f"{scope}.md").read_text(encoding="utf-8", errors="replace")
        names[scope] = sorted(set(re.findall(r"\b(?:r|fx|cg)_[A-Za-z]\w*", source)), key=str.lower)
    return names


def delta(first, second):
    with Image.open(first) as image_a, Image.open(second) as image_b:
        if image_a.size != image_b.size:
            return None
        return round(sum(ImageStat.Stat(ImageChops.difference(
            image_a.convert("RGB"), image_b.convert("RGB"))).mean) / 3, 2)


def review(args):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    inputs = [arg / "home/base" for arg in args.runs]
    catalog_names = catalog()
    with ZipFile(ROOT / "build/maplook" / PACK_NAME) as package:
        startup = set(re.findall(r"(?m)^set (\w+)", package.read(START_CONFIG).decode("ascii")))
    rain_keys = {}
    with ZipFile(ROOT.parent / "OpenJK/build-rend2/base/z_wind_rain.pk3") as rain:
        for name in RAIN:
            rain_keys[name] = set(re.findall(r"(?m)^(r_\w+)", "\n".join(
                rain.read(f"demo-cfg/wind-rain/{part}.cfg").decode("ascii") for part in ("settings", name))))
    body = []
    rows, timings = [], []
    summary = []
    sections = []
    for name in MAPS:
        tests = {label: changes for label, changes, _ in variants(name)}
        tests.update({
            "ssgi-off": ("r_ssgiCompare 2",), "clouds-off": ("r_cloudsCompare 2",),
            "clouds-on": ("r_cloudsCompare 0",), "relief-off": ("r_reliefMappingCompare 2",),
            "skin-off": ("r_skinSSSCompare 2",), "ao-contact-off": ("r_contactShadowsCompare 2",),
            "ao-contact-on": ("r_contactShadowsCompare 0",),
        })
        tests.update({label: changes for label, changes, _ in fog_light_variants(name)})
        tests.update({f"efx-{label}": (f"albedo {color}", f"extinction {extinction}")
                      for label, (color, extinction) in SMOKE_EFX.items()})
        tests.update({
            "steam-sprite": ("r_volumetricParticlesCompare 2", "r_particleLightingCompare 2"),
            "steam-volume": ("r_volumetricParticlesCompare 0", "r_particleLightingCompare 2"),
            "steam-lit": ("r_volumetricParticlesCompare 0", "r_particleLightingCompare 0"),
        })
        applied = {line.split()[0] for line in profile(name).splitlines()} | startup | rain_keys.get(name, set())
        baseline_count = 0
        slate = [f'<section id="{name}"><h2>{name}</h2>']
        if name in NOTES:
            slate.append(f"<p>{NOTES[name]}</p>")
        tested = set()
        count = 0
        for location in inputs:
            pictures = location / "screenshots"
            baseline = pictures / f"{name}--baseline.jpg"
            if not baseline.exists():
                continue
            log_path = location / "qconsole.log"
            log = log_path.read_text(encoding="utf-8", errors="replace")
            segment = log.split(f"execing tuning-{name}.cfg", 1)[-1].split("execing tuning-", 1)[0]
            smoke_ok = "opaque 250 color (0.5 0.5 0.5)" in segment
            repeat = pictures / f"{name}--repeat.jpg"
            drift = delta(baseline, repeat) if repeat.exists() else None
            baseline_count += 1
            run_label = location.parents[1].name
            prefix = f"{name}-{baseline_count}"
            slate += [f"<h3>{escape(run_label)}</h3>",
                      f"<p>Разница между повторами A/A — {drift if drift is not None else 'кадр отсутствует'}.</p>"]
            def href(path):
                return escape(os.path.relpath(path.resolve(), output).replace(os.sep, "/"), quote=True)
            slate += [f'<div class="pair"><img loading="lazy" id="{prefix}-ref" src="{href(baseline)}" alt="Исходный кадр">',
                      f'<img loading="lazy" id="{prefix}" src="{href(baseline)}" alt="Выбранный вариант"></div>']
            for label in tests:
                picture = pictures / f"{name}--{label}.jpg"
                if not picture.exists() or (label.startswith("smoke-") and not smoke_ok):
                    continue
                reference = baseline
                if label.startswith("smoke-") and label != "smoke-neutral":
                    reference = pictures / f"{name}--smoke-neutral.jpg"
                if label.startswith("efx-") and label != "efx-neutral":
                    reference = pictures / f"{name}--efx-neutral.jpg"
                if label in ("steam-volume", "steam-lit"):
                    reference = pictures / f"{name}--steam-sprite.jpg"
                if label in ("fog-shadow-on", "fog-shadow-bounce"):
                    reference = pictures / f"{name}--fog-shadow-off.jpg"
                if not reference.exists():
                    continue
                score = delta(reference, picture)
                controls = tests.get(label, ())
                blocked = any(re.search(re.escape(command.split()[0]) + r"(?: is cheat protected|: .*nothing to compare)",
                                        segment) for command in controls)
                tested.update(command.split()[0] for command in controls if not blocked)
                if controls and not blocked:
                    count += 1
                rows.append((name, run_label, label, score, drift, "blocked" if blocked else "captured",
                             " | ".join(controls)))
                hint = escape(" | ".join(controls), quote=True)
                status = " · не активен" if blocked else ""
                slate.append(f'<button data-image="{href(picture)}" data-ref="{href(reference)}" data-target="{prefix}" title="{hint}">'
                             f'{label} · {score}{status}</button>')
            fog_timers = re.findall(
                r"FOG_TIMING " + re.escape(name) + r" ([^\r\n]+)\n([\s\S]*?)FOG_TIMING_END", segment)
            for label, frames in fog_timers:
                values = [float(value) for value in re.findall(r"Froxel fog inject: ([\d.]+)ms", frames)]
                if values:
                    median = round(statistics.median(values), 3)
                    timings.append((name, label, len(values), median))
                    slate.append(f"<p>{escape(label)} · Froxel fog inject {median:.3f} мс · {len(values)} кадров</p>")
        if not baseline_count:
            slate.append("<p>Расширенный прогон для этой карты ещё не дал кадров.</p>")
        slate.append("<h3>Что оставлено без изменений</h3>")
        slate.append("<p><code>r_forceSun</code> и его множители остаются настройками теста. "
                     "Они защищены режимом cheats. <code>r_forceSun 2</code> двигает солнце и годится для диагностики. "
                     "Цвет и <code>Opaque</code> тестовой сферы не применяются к штатным эффектам.</p>")
        slate.append("<p>Игровой дым наследует цвет слоя EFX. У объёмного EFX цвет задаёт "
                     "<code>albedo</code>, поглощение задаёт <code>extinction</code>. "
                     "Менять их для карты имеет смысл при подтверждённом источнике дыма в её сцене.</p>")
        slate.append("<details><summary>Настройки итогового профиля</summary><pre>"
                     + escape(profile(name)) + "</pre></details>")
        for scope, parameters in catalog_names.items():
            untouched = [key for key in parameters if key not in applied and key not in tested
                         and "Debug" not in key and "Info" not in key]
            compared = [key for key in parameters if key in tested and key not in applied]
            slate.append(f'<details><summary>{scope} · {len(untouched)} без отдельного теста</summary>'
                         f'<p>{reason(scope, name)}</p><div class="keys">{", ".join(untouched)}</div>')
            if compared:
                slate.append("<p>Есть кадры сравнения. Значения оставлены в глобальных настройках "
                             "или исходном профиле.</p><div class='keys'>" + ", ".join(compared) + "</div>")
            slate.append("</details>")
        slate.append("</section>")
        sections += slate
        summary.append(f'<a href="#{name}">{name} <small>{count}</small></a>')
    body.append("""<!doctype html><html lang="ru"><meta charset="utf-8"><title>Rend2 · расширенный подбор</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;padding:28px;max-width:1300px;background:#111b20;color:#e7edf0;font:16px system-ui}
a,summary{color:#90dfd1;cursor:pointer}nav{display:grid;grid-template-columns:repeat(auto-fit,minmax(142px,1fr));gap:9px}
nav a{padding:8px;background:#1a2b33;text-decoration:none}small{color:#aab8bd}.pair{display:grid;grid-template-columns:1fr 1fr;gap:8px}
img{width:100%;background:#263840}button{cursor:pointer;color:#e7edf0;background:#264450;border:1px solid #416473;
padding:7px;margin:4px}button:hover,button:focus{background:#396679}section{padding:14px 0 30px;border-top:1px solid #52616a}
details{padding:7px 0}.keys,pre{font:14px monospace;overflow-wrap:anywhere;color:#bed9dc}
@media(max-width:650px){body{padding:12px}.pair{grid-template-columns:1fr}}
</style><h1>Расширенный подбор Rend2</h1>
<p>Цифра у названия карты — число выполненных вариантов. Слева контрольный кадр, справа выбранный.
Δ — средняя абсолютная разница RGB от 0 до 255. Сравнивайте Δ с повтором A/A.
Для вариантов цвета и плотности дыма контроль — нейтральный цвет. Для вариантов самозатенения с солнцем
контроль снят с тем же солнцем при выключенном самозатенении. Кадр меняют анимация, камера и сжатие.
В колонке GPU измеряется проход впрыска тумана при 640×360. Соседние тесты иногда шли одновременно.
Часть вариантов меняет сразу два параметра. Документированные настройки без отдельного теста перечислены
по каждой карте. Команды Info и Debug и общие стартовые cvar исключены из этого списка.</p>
<nav>""")
    body += summary + ["</nav>"] + sections
    body.append("""<script>document.addEventListener('click', event => {
  const button = event.target.closest('button[data-image]');
  if (button) {
    document.getElementById(button.dataset.target).src = button.dataset.image;
    document.getElementById(button.dataset.target + '-ref').src = button.dataset.ref;
  }
});</script></html>""")
    (output / "tuning.html").write_text("\n".join(body), encoding="utf-8")
    with (output / "tuning.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("map", "run", "variant", "delta", "repeat_delta", "status", "controls"))
        writer.writerows(rows)
    with (output / "tuning-fog-gpu.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("map", "variant", "frames", "fog_inject_median_ms"))
        writer.writerows(timings)
    captured_maps = {row[0] for row in rows}
    print(f"{len(captured_maps)} maps, {len(rows)} captured frames")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("runs", type=Path, nargs="+")
    review(parser.parse_args())
