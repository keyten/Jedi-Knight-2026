"""Verify the local light templates against stock JA and build the review catalogue."""
import base64
import csv
import html
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .inspect_models import files, mesh, models, out, projection, read, render
from tools.rend2.stock_lights.extract import bsp_lumps, entities

root = Path(__file__).parent
lib = json.loads((root/"model-lights.json").read_text(encoding="utf8"))
rules = lib["models"]
rows = json.loads((out/"inventory.json").read_text())
assert [x["path"] for x in rows] == models and len(set(models)) == len(models) == 722
assert set(rules) <= set(models)


def usage():
    result = defaultdict(Counter)
    for key in sorted(files):
        if key.endswith(".bsp"):
            for entity in entities(bytes(bsp_lumps(read(key))[0])):
                path = entity["keys"].get("model","").lower().replace("\\","/")
                if path in rules:
                    result[path][key[5:-4]] += 1
    return result


def policy(row):
    path = row["path"]
    if path in rules:
        return rules[path]["role"]
    if not row["materials"]:
        return "empty"
    if path.split("/")[1] in ("players","weapons2","weaphits","items","flags"):
        return "runtime"
    if path.startswith("models/map_objects/mp/") and Path(path).stem.startswith(
            ("lt_", "force_", "dk_", "saber_", "jedi_", "crystal_", "mp_scepter", "shield","sphere")):
        return "runtime"
    if path.endswith("/vjun/window.md3"):
        return "sky_check"
    if any(glow for base,glow in row["materials"].values()):
        return "material"
    return "none"


def endpoints(light):
    if light["type"] == "line":
        return np.array([light["start"],light["end"]])
    return np.array([light["center"]])


def validate(row, rule):
    assert rule["role"] in ("key","fill","fx","check")
    assert rule["strength"]>0 and rule["tint"] in lib["palette"] and rule["lights"]
    lo,hi = np.array(row["bounds"])
    for light in rule["lights"]:
        kind = light["type"]
        assert kind in ("line","rect","spot","point")
        p = endpoints(light)
        margin = 12 if rule["tint"]=="flame" else 2
        assert (p>=lo-margin).all() and (p<=hi+margin).all(), (row["path"],p,lo,hi)
        if kind in ("rect","spot"):
            assert abs(np.linalg.norm(light["direction"])-1)<1e-5
        if kind=="rect":
            assert abs(np.dot(light["direction"],light["right"]))<1e-5
            assert abs(np.linalg.norm(light["right"])-1)<1e-5 and min(light["size"])>0
        else:
            assert light["radius"]>0
        if kind=="spot":
            assert 0<light["coneDegrees"]<180
        if kind=="line":
            assert np.linalg.norm(p[0]-p[1])>0


def preview(path, rule):
    parts = [p for p in mesh(path) if "minelamp" not in p[0]]
    n = 184
    canvas = Image.new("RGB",(n*3,n))
    for k,view in enumerate(([.85,-1,.48],[-.85,1,-.52],[0,-1,0])):
        frame = projection(parts,view,n,[endpoints(light) for light in rule["lights"]],padding=24)
        im,_ = render(parts,view,n,frame)
        rot,center,scale = frame
        def xy(point):
            return tuple(((np.array(point)@rot-center)*scale+n/2)[:2])
        pen = ImageDraw.Draw(im)
        for light in rule["lights"]:
            p = endpoints(light)
            x,y = xy(p.mean(0))
            if len(p)==2:
                pen.line([xy(p[0]),xy(p[1])],fill="#ffb335",width=3)
            if "direction" in light:
                dest = xy(p[0]+np.array(light["direction"])*21/scale)
                pen.line([(x,y),dest],fill="#36edce",width=2)
                pen.ellipse((dest[0]-2,dest[1]-2,dest[0]+2,dest[1]+2),fill="#36edce")
            pen.ellipse((x-4,y-4,x+4,y+4),fill="#ffb335",outline="black")
        canvas.paste(im,(n*k,0))
    data = io.BytesIO()
    canvas.save(data,format="JPEG",quality=90)
    return base64.b64encode(data.getvalue()).decode()


def main():
    for row in rows:
        if row["path"] in rules:
            validate(row,rules[row["path"]])
    use = usage()
    counts = Counter(map(policy,rows))
    print(counts)
    cards = []
    with (root/"model-index.csv").open("w",encoding="utf8",newline="") as f:
        writer = csv.writer(f,lineterminator="\n")
        writer.writerow(["path","policy","templates","glow_materials","preview","stock_entity_refs","maps"])
        for i,row in enumerate(rows):
            path = row["path"]
            rule = rules.get(path)
            refs = use[path]
            count = sum(refs.values()) if rule else ""
            glow = [k for k,(base,g) in row["materials"].items() if g]
            writer.writerow([path,policy(row),len(rule["lights"]) if rule else 0,
                             "|".join(glow),i,count,"|".join(refs)])
            if not rule:
                continue
            lights = rule["lights"]
            color = "#%02x%02x%02x"%tuple(lib["palette"][rule["tint"]])
            details = "\n".join(json.dumps(l,ensure_ascii=False) for l in lights)
            places = " · ".join(f"{k} × {v}" for k,v in refs.items()) or "Нет прямых ссылок в BSP"
            cards.append(f'''<article data-role="{rule['role']}">
<h2>{html.escape(path.removeprefix('models/map_objects/'))}</h2><img width="552" height="184" src="data:image/jpeg;base64,{preview(path,rule)}">
<p><b style="background:{color}"></b> {rule["tint"]} · {rule["strength"]} × · {rule["role"]} · {' + '.join(l["type"] for l in lights)}</p>
<p>{html.escape(rule["note"])}</p><details><summary>Координаты и карты ({count})</summary>
<pre>{html.escape(details)}</pre>{html.escape(places)}</details></article>''')
    page = '''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Светильники Jedi Academy</title><style>
body{background:#12161c;color:#e8edf3;font:16px/1.45 system-ui;margin:3vw}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,560px),1fr));gap:16px}
article{padding:18px;background:#1e242c;border-radius:10px}img{max-width:100%;height:auto}
h2{font:600 17px monospace;color:#98e6d7;margin-top:0}
b{display:inline-block;width:14px;height:14px;border-radius:50%}
summary{cursor:pointer;color:#97b4d2}pre{white-space:pre-wrap}
input,select{padding:10px;font-size:16px;border:0;border-radius:6px;margin:4px 4px 16px 0}
</style><h1>Светильники Jedi Academy</h1>
<p>Три вида модели. Оранжевый маркер показывает центр или ось источника, бирюзовый штрих — направление света.
Маркеры наложены поверх геометрии. Мощность относительная, на каждый источник.</p>
<input placeholder="Модель или карта" id="query"><select id="role"><option value="">Все роли</option>
<option value="key">Основной свет</option><option value="fill">Местный свет</option>
<option value="fx">Зависит от FX</option><option value="check">Нужна проверка</option></select>
<span id="total"></span><main>''' + "\n".join(cards) + '''</main><script>
const q=document.querySelector('#query'), r=document.querySelector('#role');
function filter(){let n=0;for(const a of document.querySelectorAll('article')){
a.hidden=(r.value && a.dataset.role!==r.value)||!a.textContent.toLowerCase().includes(q.value.toLowerCase());
if(!a.hidden)n++}document.querySelector('#total').textContent=n}
q.oninput=r.onchange=filter;filter()</script></html>'''
    (out/"catalog.html").write_text(page,encoding="utf8")


if __name__ == "__main__":
    main()
