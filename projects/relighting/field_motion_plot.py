"""Plot the first archived t2_dpred crossing with unchanged placement."""
import numpy as np

from .field_motion import OUT, halo, bg


def plot():
    with np.load(OUT/"t2_dpred.npz") as d:
        k = int(d["tested"])
        sl = slice(k,k+101)
        p = d["points"][sl]
        dist = bg.cKDTree(d["cells"][:int(d["count"])]+8).query(p,p=np.inf)[0]
        b,f,t = [d[key][sl,0] for key in ("base","fine","reference")]
        wide = b+halo(dist,22,"rounded")*d["ramp"][sl]*(f-b)
        old = d["original"][:101]
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 940 570" '
             'font-family="Segoe UI, sans-serif" font-size="15" fill="#243646">',
             '<title>t2_dpred · первый маршрут по X</title>',
             '<rect width="940" height="570" fill="#fff"/>']
    def text(x,y,s,extra=""):
        lines.append(f'<text x="{x}" y="{y}" {extra}>{s}</text>')
    def line(x1,y1,x2,y2,color,width=1):
        lines.append(f'<path d="M{x1} {y1}L{x2} {y2}" stroke="{color}" stroke-width="{width}"/>')
    series = [(b,"SH1","#637489"),(old,"16 · smooth","#cb5125"),
              (wide,"22 · rounded","#1860b6"),(t,"Трасса","#008566")]
    text(36,36,"t2_dpred  /  X при Y = −2037,125 и Z = 614,75",'font-size="21" font-weight="600"')
    for (v,label,color),x in zip(series,[80,245,485,745]):
        line(x,71,x+30,71,color,3)
        text(x+40,76,label)
    for top,limit,label in [(125,1,"DC"),(345,.04,"Абсолютная ошибка шага 0,5")]:
        text(80,top-11,label,'font-weight="600"')
        for start in (112,144):
            x = 80+(start-p[0,0])*16
            lines.append(f'<rect x="{x}" y="{top}" width="256" height="160" fill="#fff3e8"/>')
        for j in range(5):
            y = top+j*40
            text(68,y+5,f"{limit*(4-j)/4:.2f}".replace(".",","),'text-anchor="end"')
            line(80,y,880,y,"#dee5eb")
        for v,_,color in series:
            if top==345 and v is t:
                continue
            values = v if top==125 else abs(np.diff(v-t))
            coords = " ".join(f"{80+8*i+(4 if top==345 else 0)},{top+160-160*a/limit:.2f}"
                              for i,a in enumerate(values))
            lines.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="2.5"/>')
    for x in range(112,161,8):
        text(80+(x-p[0,0])*16,529,x,'text-anchor="middle"')
    text(80,555,"Заливка показывает кольцо шириной 16. Область уточнения у обеих кривых одна.")
    (OUT/"crossing.svg").write_text("\n".join(lines+["</svg>"])+"\n",encoding="utf8")


if __name__ == "__main__":
    plot()
