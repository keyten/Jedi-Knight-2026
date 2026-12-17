"""Portable contact sheet of the direct-light review. Run after panel_check."""
import base64
import zipfile
from io import BytesIO
from html import escape
from PIL import Image
import numpy as np
from .pipeline import WORK,load,compose,validate,to_ltc,LIB


def build(names=("t1_rail","hoth3","t3_rift","hoth2")):
    html = ["""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>Светильники BSP</title>
<style>
body{margin:auto;max-width:1120px;background:#0c151f;color:#e8f2ff;font:16px/1.55 system-ui;padding:2%}
h1,h2{letter-spacing:-.03em;margin-bottom:8px}h2{color:#8edcc7}a{color:#91c9ff}nav{display:flex;gap:22px}
p,small{color:#b3c7db}table{width:100%;border-collapse:collapse;text-align:left}td,th{padding:6px;border-bottom:1px solid #33445a}
summary{cursor:pointer;color:#9ee4d4;margin:14px 0}section{padding-bottom:28px}
figure{background:#172536;padding:10px;margin:12px 0;border-radius:8px}figcaption,header{display:flex;justify-content:space-between;gap:6px}
header{margin:4px 0;text-align:center;color:#bad2e9}header span{flex:1}
img{width:100%;display:block;image-rendering:pixelated}b{color:#8edcc7}
</style><h1>Автоматическая сборка светильников</h1>
<p>Одинаковые камеры и небо. Прямой свет с тенями, нейтральная поверхность, экспозиция +3 EV.
Без текстур, самосвечения, старой запечки, переотражений и динамических эффектов. Порог 0,002 измерен до экспозиции.
Чернота за границей геометрии в статистику не входит.</p>
<p>Середина показывает стартовый список из инвентаря с заменой групп материалов. Справа — весь художественный вариант,
включая доработанные модели и ручное заполнение. На Hoth и в разломе разница включает и эти правки.</p>"""]
    html.append("<nav>"+"".join(f'<a href="#{m}">{m}</a>' for m in names)+"</nav>")
    for name in names:
        root = WORK/name/"panels"
        report = load(root/"report.json")
        counts = report["accepted"]
        html.append(f'<section id="{name}"><h2>{name} · {sum(counts.values())} панелей</h2>')
        html.append("<p>"+" · ".join(f"{escape(k.split('/')[-1])} ×{v}" for k,v in counts.items())+"</p>")
        if not (root/"comparison.json").exists():
            html.append("<p>Автоматические кандидаты. Отдельного сравнения в этом отчёте нет.</p></section>")
            continue
        data = load(root/"comparison.json")
        hybrid = "hybrid" in data["summary"]
        keys = ["initial","grouped","authored"]
        titles = ["Исходный","Автоматический","Ручной"]
        if hybrid:
            keys.insert(2,"hybrid")
            titles.insert(2,"Только панели")
            html.append("<p>«Только панели» заменяет в ручном варианте семейства шейдеров, для которых найдены автоматические панели. Остальные источники сохранены.</p>")
        if (root/"check.png").exists():
            check = base64.b64encode((root/"check.png").read_bytes()).decode()
            html.append(f'<details open><summary>С материалами и двумя переотражениями · отдельная проверка</summary><p>Слева исходный список, в центре автоматический, справа ручной. Цифры на этих кадрах учитывают переотражения.</p><img alt="Проверка с материалами" src="data:image/png;base64,{check}"></details>')
        html.append("<table><tr><th>Список</th><th>Источники</th><th>Ниже порога</th><th>Кадры темнее 50%</th></tr>")
        for k,title in zip(keys,titles):
            s = data["summary"][k]
            html.append(f"<tr><td>{title}</td><td>{s['lights']}</td><td>{s['dark']:.1%}</td><td>{s['overHalf']} / {len(data['views'])}</td></tr>")
        html.append("</table>")
        def card(v):
            raw = (root/(v["id"]+".png")).read_bytes()
            if hybrid:
                with Image.open(BytesIO(raw)) as src, Image.open(root/(v["id"]+"-hybrid.png")) as extra:
                    w,h = extra.size
                    combined = Image.new("RGB",(4*w,h))
                    combined.paste(src,(0,0))
                    combined.paste(src.crop((2*w,0,3*w,h)),(3*w,0))
                    combined.paste(extra,(2*w,0))
                    buf = BytesIO()
                    combined.save(buf,"PNG")
                    raw = buf.getvalue()
            image = base64.b64encode(raw).decode()
            values = "".join(f"<span>{title} · {v[k]['dark']:.1%}</span>" for k,title in zip(keys,titles))
            pose = " ".join(f"{x:g}" for x in v["pose"])
            return (f'<figure><figcaption><b>Камера {v["id"]}</b><small>fxcam {pose}</small></figcaption>'
                    f'<header>{values}</header><img loading="lazy" alt="Камера {v["id"]}" src="data:image/png;base64,{image}"></figure>')
        rows = data["views"]
        delta = np.array([v[keys[-2]]["dark"]-v["authored"]["dark"] for v in rows])
        html.append(f"<p>В двух правых столбцах средняя абсолютная разница {100*np.mean(abs(delta)):.2f} п. п. "
                    f"Расхождение больше 5 п. п. на {int(sum(abs(delta)>.05))} из {len(rows)} камер.</p>")
        best = max(rows,key=lambda v:v["initial"]["dark"]-v["grouped"]["dark"])
        worst = max(rows,key=lambda v:v[keys[-2]]["dark"]-v["authored"]["dark"])
        html.extend(["<p>Наибольший выигрыш относительно исходного списка</p>",card(best),
                     "<p>Наибольшее отставание от ручного прохода в двух правых столбцах</p>",card(worst)])
        html.append(f'<details><summary>Все камеры по порядку · {len(rows)}</summary>')
        html.extend(map(card,rows))
        html.append("</details></section>")
    (WORK/"panels.html").write_text("\n".join(html)+"</html>",encoding="utf8")


def package(names=("t1_rail","hoth3","t3_rift","hoth2")):
    """Package the proposals without changing any reviewed map or game profile."""
    with zipfile.ZipFile(WORK/"panels.zip","w",compression=zipfile.ZIP_DEFLATED) as z:
        z.write(LIB.with_name("panel_rules.json"),"panel_rules.json")
        z.writestr("README.txt","Предложения по светильникам. Не применять поверх ручных правок. "
                   "Журналы рассчитаны от чистого inventory.json. "
                   "Назначение и команды см. в WORKBENCH.md.")
        for name in names:
            root = WORK/name
            out = root/"panels"
            report = load(out/"report.json")
            lights = load(out/"candidates.json")
            if len({l["id"] for l in lights})!=len(lights) or len(lights)!=sum(report["accepted"].values()):
                raise ValueError(name)
            files = ["candidates.json","report.json"]
            if report["inventory"]:
                doc = load(out/(name+".lighting.json"))
                inv = load(root/"inventory.json")
                if compose(inv,load(out/"edits.json"))!=doc:
                    raise ValueError("Cannot replay "+name)
                validate(doc)
                if not set(l["id"] for l in lights).issubset({l["id"] for l in doc["lights"]}):
                    raise ValueError("Incomplete export "+name)
                ltc = load(out/(name+".arealights.json"))["lights"]
                if [l["name"] for l in ltc]!=[l["id"] for l in doc["lights"] if to_ltc(l)]:
                    raise ValueError("Wrong adapter list "+name)
                files += ["edits.json",name+".lighting.json",name+".arealights.json"]
                if (out/"comparison.json").exists():
                    files.append("comparison.json")
            for file in files:
                z.write(out/file,name+"/"+file)


if __name__=="__main__":
    build()
    package()
