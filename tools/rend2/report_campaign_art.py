"""Publish the campaign art review from native in-engine JPEGs."""
import csv
from html import escape
from pathlib import Path
import shutil
from PIL import Image, ImageChops, ImageStat

from build_campaign_look import MAPS, RAIN, profile
from campaign_art import CHOICE, TRIAL, VIEWS, NOTES, OMIT
from report_campaign_tuning import catalog, reason

ROOT = Path(__file__).resolve().parents[2] / "build"
OUT = ROOT / "maplook"
NAMES = dict(oasis="Рассеянное солнце", base="Опорный кадр", sun="Солнце", hard="Глубокая тень", shade="Мягкая тень",
             sky="Облака и дымка", aces="ACES", agx="AgX", glow="Свечение", open="Экспозиция +0,34",
             dim="Экспозиция −0,29", clear="Прозрачность", still="Гладь", ripple="Рябь",
             bronze="Тёмная вода", mist="Свет в тумане", whiteout="Метель", sand="Песок",
             ice="Лёд", ember="Угли", night="Ночь", jade="Нефрит", steel="Сталь",
             amethyst="Аметист", desert="Пустыня", canopy="Под кронами", fern="Лесной ручей",
             amber="Янтарное солнце", final="Профиль PK3")
PAGE = """<!doctype html><html lang=ru><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>Rend2 · Свет и цвет кампании</title>
<style>
*{box-sizing:border-box}body{background:#101416;color:#e6e9e7;font:16px/1.55 system-ui;margin:auto;max-width:1320px;padding:2vw}
a,summary{color:#90d9d1;cursor:pointer}nav{display:flex;flex-wrap:wrap;gap:5px}nav a,button{padding:6px 10px;background:#233033;color:white;border:0;border-radius:4px;text-decoration:none;cursor:pointer}
h1,h2{letter-spacing:-.03em;line-height:1.1}h2{font-size:32px;margin-bottom:12px}section{padding:18px 0;border-bottom:1px solid #536263}
h3{font-weight:500}small,code{color:#a5b8ba}code,pre{overflow-wrap:anywhere;white-space:pre-wrap}
figure{margin:18px 0}button{font-size:14px;margin:2px}button.active,button:hover,nav a:hover{background:#a5e1ca;color:#101616}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:6px}img{width:100%;display:block;aspect-ratio:16/9}
summary{padding:5px 0}p{max-width:90ch}details{margin:8px 0}.top{float:right;font-size:14px}
@media(max-width:760px){.pair{grid-template-columns:1fr}body{padding:14px}}
</style><body id=top>
<small>OPENJK  /  REND2  /  JEDI ACADEMY SP</small>
<h1>Свет и цвет кампании</h1>
<p>Слева опорный кадр, справа выбранная проба. Кнопки меняют правую половину. Снимок открывается в исходном размере. Звёздочка отмечает составляющую профиля. Полный результат комбинации показан только там, где есть кнопка «Профиль PK3».</p>
<p>Опора включает прежние плотности тумана, локальный пар и дождь, с исходной кривой, без LUT и принудительного солнца. В PK3 включены SSR и GTAO. При съёмке проб действовали старые исключения SSR на kor2 и t1_danger. Цветовые пробы используют 3D LUT после тональной кривой. Наборы меняют несколько параметров вместе. Движение воды, частиц и персонажей возможно даже при замедлении времени. Разница RGB показывает изменение кадра, а не качество.</p>
<p><a href="zz_campaign_look.pk3">Скачать PK3</a> · <a href="art.csv">Измерения CSV</a> · <a href="tuning.html">Предыдущий обзор</a></p>
<script>
function show(btn){
 let f=btn.closest('figure'),a=f.querySelector('.right')
 a.href=btn.dataset.url
 a.firstElementChild.src=a.href
 f.querySelector('code').textContent=btn.dataset.params
 f.querySelectorAll('button').forEach(b=>b.classList.toggle('active',b===btn))
}
</script>"""


def untouched(m, tested, groups):
    for group, keys in groups.items():
        rest = [k for k in keys if k.lower() not in tested]
        if not rest:
            continue
        why = reason(group, m)
        if group in ("materials", "reflections", "shadows", "effects"):
            why = "Базовое качество рельефа, отражений, теней и мягких частиц не варьировали. Настройки событий и материалов сохранены."
        if group == "sky" and "r_forcesun" not in tested:
            why = "Сохранили исходное освещение сцены и фон. Выбор обусловлен характером уровня, описанным выше."
        if group == "water" and m == "t2_rancor":
            why = "Мелкие участки 64×64 не определяют вид тоннелей и камер."
        if group == "weather" and m in RAIN:
            why = "Дождь задаёт исходный z_wind_rain.pk3. Сохранили его интенсивность, направление и анимацию."
        yield f"<details><summary>{group} · {len(rest)}</summary>{why}<p><code>{', '.join(rest)}</code></p></details>"


def publish():
    groups = catalog()
    html = [PAGE, "<nav>"+"".join(f'<a href="#{m}">{m}</a>' for m in MAPS)+"</nav>"]
    rows = []
    for m in MAPS:
        chosen = CHOICE[m].split()
        html.append(f'<section id="{m}"><a class=top href="#top">К картам ↑</a><h2>{m}</h2><p>{NOTES[m]}</p>')
        html.append("<b>Выбор</b> · "+" + ".join(NAMES[k] for k in chosen or ["base"]))
        tested = set()
        for view, pose, variants in VIEWS[m]:
            if (m, view) in OMIT:
                continue
            buttons = []
            keys = ["base"] + variants.split()
            stem = f"{m}--{view}--"
            if (ROOT / "art-final/home/base/screenshots" / (stem+"final.jpg")).exists():
                keys.append("final")
            active = next((k for k in reversed(keys) if k=="final" or k in chosen),keys[1])
            for key in keys:
                fname = stem+key+".jpg"
                folder = "art-final" if key=="final" else "campaign-art"
                file = ROOT / folder / "home/base/screenshots" / fname
                frame = Image.open(file).convert("RGB")
                if key == "base":
                    original = frame
                diff = sum(ImageStat.Stat(ImageChops.difference(frame,original)).mean)/3
                params = TRIAL.get(key,{})
                tested.update("r_"+k.lower() for k in params)
                info = " · ".join(f"r_{k} {v}" for k,v in params.items()) or NAMES[key]
                rows.append((m,view,pose,key,round(diff,3),info, key in chosen))
                url = f"art/{fname}"
                shutil.copyfile(file,OUT/url)
                caption = ("★ " if key in chosen else "")+NAMES[key]
                style = 'class=active' if key==active else ''
                buttons.append(f'<button {style} data-url="{url}" data-params="{escape(info)}" onclick="show(this)">{caption}</button>')
                if key == active:
                    label = info
            html.append(f'<figure><h3>{view}　<small>{pose if pose!="-" else "Штатная камера"}</small></h3><div class=pair>')
            for cls,key in [("left","base"),("right",active)]:
                url = f"art/{stem}{key}.jpg"
                html.append(f'<a class={cls} target=_blank href="{url}"><img loading=lazy src="{url}" alt="{m} {view} {key}"></a>')
            html.append('</div>'+''.join(buttons)+f'<br><code>{label}</code></figure>')
        html.append(f'<details><summary>mapcfg/{m}.cfg</summary><pre>{escape(profile(m))}</pre></details>')
        html.append('<details><summary>Что не варьировали в этой серии и почему</summary>')
        html.extend(untouched(m,tested,groups))
        html.append('</details></section>')
    (OUT/"art.html").write_text("\n".join(html)+"</body></html>",encoding="utf8")
    with (OUT/"art.csv").open("w",newline="",encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(("map","view","setviewpos","variant","mean_abs_rgb_255","settings","selected_component"))
        writer.writerows(rows)
    print(len(rows),"frames",len(set(row[:2] for row in rows)),"views")


if __name__=="__main__":
    (OUT/"art").mkdir(exist_ok=True)
    publish()
