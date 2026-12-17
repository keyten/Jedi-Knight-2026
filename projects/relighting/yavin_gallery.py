"""Publish a local gallery with game captures verified against the reviewed files."""
import shutil
from PIL import Image
from .pipeline import WORK, load, save, compose, digest
from .yavin import MAPS
from .appearance_viewer import build

RUN=dict(zip(MAPS,["yasp4","yasp5","yasp5","yasp1","yasp1","yasp3","yasp3","yasp3","yasp4"]))
NOTES=[
    "Солнечный лес, янтарные настенные лампы и холодный свет в салоне. Две совпадающие лампы убраны.",
    "Тот же солнечный свет на маршруте по лесу. Отдельно освещён проход в корабле. В трассировке листья частично перекрывают свет сплошными полигонами.",
    "Дождливый тренировочный маршрут. Свет очагов и потолочных вставок дополнен четырьмя мягкими отсветами на поворотах и под сводами.",
    "Солнечные полосы в зале и отдельная декорация кабины.",
    "Встреча у ступеней. Встречный свет из верхних окон смягчает тени.",
    "Вид с возвышения и обратный ракурс из зала.",
    "Группа перед окнами. Свет согласован с другими сценами Академии.",
    "Центральная лестница и фигуры на фоне светлых окон.",
    "Основной зал и ангар. Холодный верхний свет, напольные светильники и шесть стоек с парными лампами."
]
OUT=WORK/"yavin-gallery"
SP=WORK/"yavin-sp"


def collect(m, *, runs=RUN, out=OUT, sp=SP):
    f=WORK/m
    label=runs[m]
    home=sp/"runs"/label/"home/base"
    log=(home/"qconsole.log").read_text(errors="replace")
    doc=load(f/"reviewed"/(m+".lighting.json"))
    ltc=load(f/"reviewed"/(m+".arealights.json"))
    assert ltc==load(home/"maps"/(m+".arealights.json"))
    assert compose(load(f/"inventory.json"),load(f/"reviewed/edits.json"))==doc
    assert len(ltc["lights"])==len(doc["lights"])
    assert f'maps/{m}.arealights.json: {len(doc["lights"])} lights, r_ltcAreaLights active' in log,m
    if doc["sky"]["state"]=="absent":
        assert doc["sky"]["dome"]==[0,0,0] and doc["sky"]["sun"] is None
        assert f'sky diffuse: BSP has no drawable SURF_SKY triangles; overcast; source maps/{m}.skydiffuse.json; mode 1' in log
    else:
        assert f'sky diffuse: ready; {doc["sky"]["state"]}; source maps/{m}.skydiffuse.json; mode 1' in log
    if doc["sky"]["sun"]:
        assert 'sun explicit, enabled 1' in log
    poses=load(f/"survey/index.json")["views"]
    for version in ["reference","reviewed"]:
        index=load(f/version/"index.json")
        assert index["lightingHash"]==digest((f/version/(m+".lighting.json")).read_bytes())
        assert [(v["id"],v["pose"]) for v in poses]==[(v["id"],v["pose"]) for v in index["views"]]
    checks=load(f/"checks.json")
    shots=[]
    extra = {"yavin1b":[43,44,52],"yavin2":[48]}.get(m,[])
    if extra:
        more = sp/"runs/yaprobe/home/base"
        assert load(more/"maps"/(m+".arealights.json"))==ltc
    frames = [(label,j,i) for j,i in enumerate(checks)]+[("yaprobe",j,i) for j,i in enumerate(extra)]
    for label,j,i in frames:
        path=sp/m/f"{label}-{j}.tga"
        row=load(path.with_suffix(".json"))
        assert row["camera"]==poses[i-1]["pose"] and row["meter"]["meter"]=="gameplay"
        assert row["dome"] and set(row["remove"])=={"lightmap","vertex","grid"}
        with Image.open(path) as im:
            im.save(out/f"{m}-sp-{i:03}.png")
        shots.append(dict(view=i,**row))
    save(out/f"{m}-meter.json",shots)
    build(f/"reviewed")
    for src,name in [(f/"reviewed"/(m+"."+suffix+".json"),m+"."+suffix+".json") for suffix in ("lighting","arealights")]+[
        (f/"reviewed/edits.json",m+".edits.json"),(f/"reviewed/review.html",m+"-appearance.html"),
        (f/"reviewed/floor.json",m+"-floor.json"),(f/"glow.html",m+"-glow.html"),(f/"glow.json",m+"-glow.json")]:
        shutil.copyfile(src,out/name)
    a,b=[load(f/v/"floor.json")["tested"] for v in ("reference","reviewed")]
    assert [t["entity"] for t in a]==[t["entity"] for t in b]
    return dict(name=m,lights=len(doc["lights"]),views=len(poses),checks=checks+extra,
                floor=len(b),before=sum(t["total"]<.002 for t in a),after=sum(t["total"]<.002 for t in b))


def publish():
    OUT.mkdir(exist_ok=True)
    rows=[]
    for m in MAPS:
        rows.append(collect(m))
        print(rows[-1],flush=True)
    save(OUT/"yavin-academy.json",rows)
    html=["""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Явин и Академия · Свет</title><style>
body{max-width:1100px;margin:auto;padding:32px 4vw;background:#10151a;color:#eaf0f6;font:16px/1.55 system-ui}
h1{font-size:clamp(32px,5vw,60px);margin:.25em 0}h2{font-size:29px;margin:0}strong{color:#ffc57a}
a{color:#92d5ff;text-underline-offset:4px}nav,.links{display:flex;gap:14px;flex-wrap:wrap}
nav{margin:24px 0}section{border-top:1px solid #405260;padding:28px 0}p{max-width:82ch}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:12px;margin:18px 0}
figure{margin:0}img{width:100%;display:block}figcaption,small{color:#abbfcf;font-size:14px}
</style><strong>JEDI ACADEMY / ОСВЕЩЕНИЕ</strong><h1>Явин и Академия</h1>
<p>Кадры из игры с автоматической экспозицией. Старые лайтмапы, световая сетка и вершинный свет отключены. В сравнении по ссылкам показана трассировка с двумя переотражениями. Оба варианта используют одинаковое небо.</p>"""]
    html.append("<nav>"+"".join(f'<a href="#{m}">{m}</a>' for m in MAPS)+"</nav>")
    for r,note in zip(rows,NOTES):
        m=r["name"]
        html.append(f'<section id="{m}"><h2>{m}</h2><small>Источники · {r["lights"]} &nbsp; Ракурсы · {r["views"]} &nbsp; Точки пола ниже порога 0,002 · {r["before"]} → {r["after"]} из {r["floor"]}</small><p>{note}</p><div class="grid">')
        for i in r["checks"]:
            src=f"{m}-sp-{i:03}.png"
            html.append(f'<figure><a href="{src}"><img loading="lazy" src="{src}" alt="{m} · {i:03}"></a><figcaption>SP · {i:03}</figcaption></figure>')
        html.append('</div><div class="links">'+''.join(f'<a href="{m}{end}">{title}</a>' for end,title in [
            ("-appearance.html","Сравнить ракурсы"),(".lighting.json","Источники"),(".arealights.json","LTC"),(".edits.json","Журнал"),("-floor.json","Пол"),("-glow.html","Материалы"),("-meter.json","Экспозиция")])+"</div></section>")
    (OUT/"yavin-academy.html").write_text("\n".join(html)+"</html>",encoding="utf8")


if __name__=="__main__":
    publish()
