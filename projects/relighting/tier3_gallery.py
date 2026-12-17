"""Game checks and interactive inspection for the Tier 3 set."""
from .pipeline import WORK,save
from .tier3 import MAPS
from .yavin_gallery import collect

SP=WORK/"tier3-sp"
OUT=WORK/"tier3-gallery"
RUN=dict(zip(MAPS,["tvc0","tvc1","tvb2","tvc3"]))
NOTES=[
    "Синий лунный свет в каньоне и тёплые решётки в переходах. В зале с голограммой свет привязан к потолочным бликам. Камера 262 над крышей показывает границу декорации.",
    "Белые панели в шахте и холодная подсветка проходов. Ступени выделены отдельными синими полосами.",
    "Солнце ориентировано по шейдеру неба. Тёплые фонари на камне и слабый холодный отсвет под мостом.",
    "У карты нет видимого неба. Высокие прожекторы, синие энергетические трубы и подсветка пультов освещают цех."
]


def publish():
    OUT.mkdir(exist_ok=True)
    rows=[]
    for m in MAPS:
        row=collect(m,runs=RUN,out=OUT,sp=SP)
        rows.append(row)
        print(row,flush=True)
    save(OUT/"tier3.json",rows)
    html=["""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Tier 3 · Свет</title><style>
body{max-width:1130px;margin:auto;padding:30px 4%;background:#10161e;color:#eaf0fa;font:16px/1.55 system-ui}
a{color:#8bd9ff;text-underline-offset:4px}nav,.links{display:flex;flex-wrap:wrap;gap:16px}strong{color:#ffd287}
h1{font-size:clamp(30px,5vw,54px);margin:.2em 0}h2{margin:0;font-size:28px}
section{border-top:1px solid #384655;padding:25px 0}nav,p{margin:18px 0;max-width:90ch}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:12px;margin:18px 0}
figure{margin:0}img{display:block;width:100%}figcaption,small{color:#adc1d6}
</style><strong>JEDI ACADEMY / TIER 3</strong><h1>Четыре карты третьего этапа</h1>
<p>Снимки из игры с автоматической экспозицией и новым освещением. Старые лайтмапы, световая сетка и вершинный свет отключены. В интерактивных сравнениях показана трассировка с двумя отражениями. В игре нет запечённых переотражений. В сравнении слева и справа используется одно и то же небо.</p>"""]
    html.append("<nav>"+"".join(f'<a href="#{m}">{m}</a>' for m in MAPS)+"</nav>")
    for r,note in zip(rows,NOTES):
        m=r["name"]
        floor=f' · Точки пола ниже 0,002 после двух отражений · {r["before"]} → {r["after"]} из {r["floor"]}' if "floor" in r else ""
        html.append(f'<section id="{m}"><h2>{m}</h2><small>Источники · {r["lights"]} · Ракурсы · {r["views"]}{floor}</small><p>{note}</p><div class="grid">')
        for i in r["checks"]:
            src=f"{m}-sp-{i:03}.png"
            html.append(f'<figure><a href="{src}"><img loading="lazy" src="{src}" alt="{m} · {i:03}"></a><figcaption>SP · {i:03}</figcaption></figure>')
        links=[("-appearance.html","Сравнение"),(".lighting.json","Источники"),(".arealights.json","LTC"),(".edits.json","Журнал"),("-meter.json","Экспозиция")]
        if "floor" in r:
            links.extend([("-floor.json","Пол"),("-glow.html","Материалы")])
        html.append('</div><div class="links">'+''.join(f'<a href="{m}{end}">{title}</a>' for end,title in links)+"</div></section>")
    (OUT/"tier3.html").write_text("\n".join(html)+"</html>",encoding="utf8")


if __name__=="__main__":
    publish()
