"""Plan view and DC graph of a held-out crossing, for the field15 report."""
import json
import numpy as np

from .field_blocks_cache import OUT, bg
from .field_motion import halo


def plot():
    # First completely accepted t1_surprise crossing through a chosen seed.
    with np.load(OUT/"t1_surprise.routes.npz") as a:
        p = a["p"][4]
        b,f,t = [a[k][:,0].reshape(-1,len(p))[4] for k in ("b","f","t")]
        ramp = a["r"].reshape(-1,len(p))[4]
    plan = json.loads((OUT/"t1_surprise.plan").read_bytes())["96"]
    z = np.array([2688,4672,400])
    def curve(mode):
        dist = bg.cKDTree(np.array(plan[mode])+8).query(p,p=np.inf)[0]
        return b+halo(dist)*ramp*(f-b)
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 980 385" '
           'font-family="Segoe UI, sans-serif" font-size="14" fill="#21354a">',
           '<title>t1_surprise · расширение ядра с одной до шести ячеек</title>',
           '<rect width="980" height="385" fill="white"/>']
    def text(x,y,s):
        svg.append(f'<text x="{x}" y="{y}">{s}</text>')
    def line(coords,color,width=1):
        points = " ".join(f"{x:.2f},{y:.2f}" for x,y in coords)
        svg.append(f'<polyline points="{points}" stroke="{color}" stroke-width="{width}" fill="none"/>')
    text(24,32,"t1_surprise  /  Z = 401,75  /  вид сверху")
    text(404,32,"DC на том же отрезке")
    svg.append('<rect x="120" y="72" width="128" height="160" fill="#e2f0fc"/>')
    for q in plan["bridge"]:
        x,y,h = q-z
        if max(abs(x),abs(y),abs(h))<=32:
            color = "#ed884d" if x==y==0 else "#529ad6"
            svg.append(f'<rect x="{184+2*x}" y="{168-2*y}" width="32" height="32" '
                       f'fill="{color}" stroke="white"/>')
    line([(184+2*(x-z[0]),200-2*(y-z[1])) for x,y,_ in p],"#172f49",2)
    text(26,271,"Оранжевый квадрат — стартовая ячейка.")
    text(26,293,"Голубая полоса — новое кольцо шириной 16.")
    text(26,315,"Линия — маршрут длиной 136.")
    for i in range(6):
        y = 60+i*48
        line([(410,y),(954,y)],"#e1e7ef")
        text(374,y+5,f"{.5-.1*i:.1f}".replace(".",","))
    for i in range(5):
        text(405+136*i,322,str(34*i))
    series = [(b,"#66788a","SH1"),(curve("seedsOnly"),"#c25215","Одна ячейка"),
              (curve("bridge"),"#186ac3","Блок"),(t,"#00865d","Трасса")]
    for (v,color,title),x in zip(series,[410,514,683,825]):
        line([(410+j*2,300-a*480) for j,a in enumerate(v)],color,2)
        line([(x,353),(x+24,353)],color,3)
        text(x+31,358,title)
    (OUT/"block.svg").write_text("\n".join(svg+["</svg>"])+"\n",encoding="utf8")


if __name__=="__main__":
    plot()
