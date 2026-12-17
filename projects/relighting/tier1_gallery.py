"""Game checks and interactive inspection for the Tier 1 set."""
from PIL import Image
import numpy as np
from .pipeline import WORK, ROOT, load, save, digest, read_member
from .tier1 import MAPS,CHECK,PROBES
from .yavin_gallery import collect

SP=WORK/"tier1-sp"
OUT=WORK/"tier1-gallery"
RUN=dict(zip(MAPS,["trwreck","trfactory","trintro","trport","trcaves"]))
NOTES=[
    "Дюны и два отсека разбитого корабля. Вместо маршрутных точек взяты игровые объекты. Вдали видны чёрные силуэты декораций неба.",
    "Холодный свет цехов и красно-синие трубы. На виде 001 обратите внимание на цвет отражений возле реактора.",
    "Комната в Академии. Солнце проходит через три окна, два мягких источника имитируют свет от камня.",
    "Тёплые настенные лампы и подсветка поворотов. Во дворе основной источник света — небо.",
    "Дневной свет в каньоне, янтарные пещеры, холодные прожекторы и раскалённые баки.",
    "Ранее принятый список сохранён. Виды вагона, крыши и грузового отсека проверены повторно. На крыше камера сдвинулась менее чем на половину игровой единицы."
]


def rail():
    from tools.rend2.relight_probe.bspdata import archive_view
    m="t1_rail"
    f=WORK/m
    home=SP/"runs/trrail/home/base"
    log=(home/"qconsole.log").read_text(errors="replace")
    doc=load(f/"t1_rail.lighting.json")
    assert doc==load(ROOT/"projects/relighting/maps/t1_rail.lighting.json")==load(f/"route/t1_rail.lighting.json")
    assert doc["bspHash"]==digest(read_member(archive_view(),"maps/t1_rail.bsp"))
    assert load(home/"maps/t1_rail.arealights.json")==load(f/"t1_rail.arealights.json")
    assert "maps/t1_rail.arealights.json: 94 lights, r_ltcAreaLights active" in log
    assert "sky diffuse: ready; overcast; source maps/t1_rail.skydiffuse.json; mode 1" in log
    poses=load(f/"survey/index.json")["views"]
    shots=[]
    for j,i in enumerate(CHECK[m]):
        section=log.split(f"METER_{m}_{j}\n",1)[1].split("METER_")[0]
        raw=[s.split("EXPOSURE|")[1] for s in section.splitlines() if "EXPOSURE|" in s][-1]
        meter=dict(t.split("=",1) for t in raw.split() if "=" in t)
        pose=poses[i-1]["pose"]
        delta=np.linalg.norm(np.array(meter["origin"].split(","),float)-pose[:3])
        assert meter["meter"]=="gameplay" and delta<.5
        shots.append(dict(view=i,camera=pose,positionError=delta,meter=meter))
        with Image.open(home/"screenshots"/f"{m}-{j}.tga") as im:
            im.save(OUT/f"{m}-sp-{i:03}.png")
    save(OUT/"t1_rail-meter.json",shots)
    return dict(name=m,lights=len(doc["lights"]),views=len(poses),checks=CHECK[m])


def add_checks(m,r):
    extra=PROBES.get(m,[])
    shots=load(OUT/f"{m}-meter.json")
    start=len(shots)
    for j,pose in enumerate(extra,start):
        path=SP/m/f"{RUN[m]}-{j}.tga"
        row=load(path.with_suffix(".json"))
        assert row["camera"]==pose and row["meter"]["meter"]=="gameplay" and row["dome"]
        number=901+j-start
        shots.append(dict(view=number,**row))
        r["checks"].append(number)
        with Image.open(path) as im:
            im.save(OUT/f"{m}-sp-{number:03}.png")
    save(OUT/f"{m}-meter.json",shots)


def publish():
    OUT.mkdir(exist_ok=True)
    rows=[]
    for m in MAPS:
        row=collect(m,runs=RUN,out=OUT,sp=SP)
        add_checks(m,row)
        rows.append(row)
        print(row,flush=True)
    rows.append(rail())
    save(OUT/"tier1.json",rows)
    html=["""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Tier 1 · Свет</title><style>
body{max-width:1130px;margin:auto;padding:30px 4%;background:#10161e;color:#eaf0fa;font:16px/1.55 system-ui}
a{color:#8bd9ff;text-underline-offset:4px}nav,.links{display:flex;flex-wrap:wrap;gap:16px}strong{color:#ffd287}
h1{font-size:clamp(30px,5vw,54px);margin:.2em 0}h2{margin:0;font-size:28px}
section{border-top:1px solid #384655;padding:25px 0}nav,p{margin:18px 0;max-width:90ch}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:12px;margin:18px 0}
figure{margin:0}img{display:block;width:100%}figcaption,small{color:#adc1d6}
</style><strong>JEDI ACADEMY / TIER 1</strong><h1>Шесть карт первого этапа</h1>
<p>Снимки из игры с автоматической экспозицией и новым освещением. Старые лайтмапы, световая сетка и вершинный свет отключены. В интерактивных сравнениях показана трассировка с двумя отражениями. Номера от 901 обозначают дополнительные игровые камеры.</p>"""]
    html.append("<nav>"+"".join(f'<a href="#{m}">{m}</a>' for m in MAPS+["t1_rail"])+"</nav>")
    for r,note in zip(rows,NOTES):
        m=r["name"]
        floor=f' · Точки пола ниже 0,002 после двух отражений · {r["before"]} → {r["after"]} из {r["floor"]}' if "floor" in r else ""
        html.append(f'<section id="{m}"><h2>{m}</h2><small>Источники · {r["lights"]} · Ракурсы · {r["views"]}{floor}</small><p>{note}</p><div class="grid">')
        # Lead with clear sightlines. Keep obstructed shots in the measurements.
        order={
            "t1_danger":[183,901,185,186,902,163,37,109],
            "t1_fatal":[1,89,82,143,28,55,109,136,901],
            "t1_sour":[101,55,37,1,28,73,82,42,901,903],
            "t1_surprise":[265,253,169,1,37,73,109,145,181,217,3,95,170],
        }.get(m,r["checks"])
        assert set(order).issubset(r["checks"])
        for i in order:
            src=f"{m}-sp-{i:03}.png"
            html.append(f'<figure><a href="{src}"><img loading="lazy" src="{src}" alt="{m} · {i:03}"></a><figcaption>SP · {i:03}</figcaption></figure>')
        links=[("-appearance.html","Сравнение"),(".lighting.json","Источники"),(".arealights.json","LTC"),(".edits.json","Журнал"),("-meter.json","Экспозиция")]
        if "floor" in r:
            links.extend([("-floor.json","Пол"),("-glow.html","Материалы")])
        html.append('</div><div class="links">'+''.join(f'<a href="{m}{end}">{title}</a>' for end,title in links)+"</div></section>")
    (OUT/"tier1.html").write_text("\n".join(html)+"</html>",encoding="utf8")


if __name__=="__main__":
    publish()
