"""Review glow stages and list unclassified materials on each new BSP."""
import base64
from collections import Counter
from html import escape
import io
import sys
from PIL import Image
from .appearance import glow_maps
from .panels import RULES
from .pipeline import WORK, Bsp, load, save, read_member


def classify(name,rules,roles):
    if name in rules:
        rule = rules[name]
        if rule.get("defer"):
            return "effect","Учитывается вместе с соседним светильником."
        return "lamp",f'Один профиль на светильник. Поток {rule["flux"]}, RGB {rule["color"]}.'
    return roles.get(name,("review","Требует ручной проверки."))


def catalog(name):
    b = Bsp(name)
    rules = load(RULES)
    roles = load(RULES.with_name("glow_roles.json"))
    if roles.keys() & rules.keys():
        raise ValueError("Conflicting material profiles")
    count = Counter(b.shader_names[s["shader"]] for s in b.surfs)
    rows = {}
    labels = dict(lamp="Светильники",accent="Пульты и индикаторы",effect="Эффекты",
                  dynamic="Меняются в игре",review="Без решения")
    for key in sorted(set(b.shader_names)):
        text = b._defs.get(key,[{}])[0].get("text","")
        maps = glow_maps(text,b._files)
        if not maps and key not in rules and "q3map_surfacelight" not in text.lower():
            continue
        role,note = classify(key,rules,roles)
        rows[key] = dict(role=role,note=note,stages=maps,surfaces=count[key],profile=rules.get(key))
    save(WORK/name/"glow.json",rows)
    html = ['<!doctype html><html lang="ru"><meta charset="utf-8"><title>Материалы · '+escape(name)+'</title>',
            '<style>body{max-width:1000px;margin:40px auto;background:#101925;color:#e2ecff;font:16px/1.5 system-ui}small{color:#8ec8ff}section{display:grid;grid-template-columns:1fr 1fr;gap:10px}article{background:#1c2c40;padding:18px;border-radius:9px}img{max-height:88px;max-width:128px;margin:3px;vertical-align:middle}div{background:#05090e;margin:9px 0}</style>',
            f'<h1>{escape(name)} · светящиеся материалы</h1>',
            '<p>Маски и первые кадры анимаций из BSP и связанных шейдеров. Наведите курсор на маску, чтобы увидеть файл. Число поверхностей включает подмодели BSP. Поток указан до поправок на размер, высоту и соседние лампы.</p>']
    for role,title in labels.items():
        members = [(k,v) for k,v in rows.items() if v["role"]==role]
        if not members:
            continue
        html.append(f"<h2>{title} · {len(members)}</h2><section>")
        for key,v in members:
            html.append(f'<article><b>{escape(key)}</b> <small>× {v["surfaces"]}</small><div>')
            for path in v["stages"]:
                with Image.open(io.BytesIO(read_member(b._files,path))) as im:
                    pic = im.convert("RGB")
                    pic.thumbnail((128,88))
                    buf = io.BytesIO()
                    pic.save(buf,"PNG")
                    encoded = base64.b64encode(buf.getvalue()).decode()
                html.append(f'<img alt="{escape(path)}" title="{escape(path)}" src="data:image/png;base64,{encoded}">')
            html.append("</div>"+escape(v["note"])+"</article>")
        html.append("</section>")
    (WORK/name/"glow.html").write_text("\n".join(html)+"</html>",encoding="utf8")
    print(Counter(v["role"] for v in rows.values()))
    print([k for k,v in rows.items() if v["role"]=="review"])


if __name__=="__main__":
    catalog(sys.argv[1])
