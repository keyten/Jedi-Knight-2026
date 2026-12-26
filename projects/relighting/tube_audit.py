"""Receivers, fixed-exposure diffuse previews and numerical comparisons for task 11."""
import json
import time
from functools import partial
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from .rooms8_audit import AUDIT, load, reflectance, table
from .tube_migrate import NAME, ROOT, bg, migrate, policy
from . import tube_surface as ts
from .tube_reference import area

OUT = ROOT/"tube11"
Y = np.array([.2126, .7152, .0722])
MODES = {"axis": None, "rooms8": None, "fixed": partial(ts.integrate, fixed=(1, 4)),
         "surface": ts.integrate, "dense": area, "double": partial(area, nx=12, nz=128)}


def setup():
    doc, ids, removed = migrate()
    files = bg.bsp.archive_view()
    w = bg.bsp.Bsp(NAME, files)
    g = bg.Geometry(w, reflectance())
    ts.configure(g, doc, ts.settings(ids, policy(files)))
    old = load(NAME, ROOT/"rooms8")
    sources = {s["id"]: s for s in doc["sources"] if s["id"] in ids}
    for archive in ("rooms6", "rooms7"):
        earlier = {s["id"]: s for s in load(NAME, ROOT/archive)["sources"]}
        for key, s in sources.items():
            if (280 <= s["origin"]["surface"] <= 286) == (archive == "rooms6"):
                if earlier[key] != s:
                    raise ValueError(key)
    env = dict(directional=None, dome=None)
    scenes = [dict(doc, sources=list(sources.values()), environment=env),
              dict(old, sources=[s for s in old["sources"] if s["id"] in removed], environment=env)]
    (OUT/"filters.json").write_text(json.dumps(g.filter.materials, indent=2))
    return g, scenes, np.load(AUDIT/(NAME+".npz"))["p"].astype(float)


def evaluate(g, scenes, mode, p, normals=None, bounce=False, preview=False):
    fn = MODES[mode]
    if preview and mode == "dense":
        fn = partial(area, nx=3, nz=24)
    with patch.object(g, "walls", g.walls if fn else {}), patch.object(ts, "integrate", fn):
        scene = scenes[int(mode == "rooms8")]
        return bg.bake(g, scene, {}, p) if bounce else bg.illuminate(g, scene, {}, p, normals)


def dc(v):
    return v[:, 0]@Y*.2820947918e-4


def radial_checks(g, scenes):
    # Geometric diagnostics, not necessarily reachable positions.
    rows = []
    for s in scenes[0]["sources"]:
        w = g.walls[s["id"]]
        e = s["emitter"]
        center = np.add(e["start"], e["end"])/2
        p = center+w.normal[::2]*(e["radius"]*2+10)
        test = [dict(scenes[0], sources=[s])]
        v = evaluate(g, test, "surface", p)
        ref = evaluate(g, test, "dense", p)
        rows.append(dict(id=s["id"], count=len(p), lit=int(sum(dc(v)>0)),
                         peak=dc(v).max(), reference=dc(ref).max(), worst=abs(dc(v)-dc(ref)).max()))
    table(OUT/"radial.csv", rows)


def measure(g, scenes, pool):
    rng = np.random.default_rng(117)
    chosen, bindings = [], []
    for s in scenes[0]["sources"]:
        e = s["emitter"]
        w = g.walls[s["id"]]
        center = np.add(e["start"], e["end"])/2
        near = pool[np.argsort(np.linalg.norm(pool-center, axis=1))[:48]]
        p = near[rng.choice(len(near), 6, replace=False)]
        chosen.extend(p)
        v = dc(bg.illuminate(g, dict(scenes[0], sources=[s]), {}, near))
        r = np.linalg.norm(w.vertices, axis=1)
        bindings.append(dict(id=s["id"], radius=e["radius"], minR=r.min(), maxR=r.max(),
                             length=w.length, scale=w.scale, lit=int(sum(v > 0)), peak=v.max()))
    table(OUT/"bindings.csv", bindings)
    path = np.array([[-768., 128+x, 4848.] for x in np.linspace(-16, 16, 65)])
    p = np.vstack([chosen, path, [-768, 128, 4700], [-768, 128, 4900], [4000, 0, 4900]])
    summary = []
    for label, q in [("direct", p), ("total", p[list(range(0, 210, 12))+[242, 275, 276, 277]])]:
        results = {}
        times = {}
        for mode in MODES:
            start = time.perf_counter()
            results[mode] = evaluate(g, scenes, mode, q, bounce=label == "total")
            times[mode] = time.perf_counter()-start
            print(label, mode, times[mode], dc(results[mode]).max(), flush=True)
        np.savez(OUT/(label+".npz"), p=q, **results)
        ref = results["double"]
        for mode, v in results.items():
            diff = abs(dc(v)-dc(ref))
            summary.append(dict(sample=label, mode=mode, seconds=times[mode], count=len(q),
                                lit=int(sum(dc(v)>0)), mean=dc(v).mean(), mae=diff.mean(),
                                p95=np.percentile(diff, 95), worst=diff.max(), at=q[diff.argmax()].tolist(),
                                rgbMax=abs(v[:, 0]-ref[:, 0]).max()*.2820947918e-4,
                                axesMax=abs((v[:, 9:]-ref[:, 9:])@Y).max()*1e-4))
        table(OUT/(label+".csv"), [dict(x=x, y=y, z=z, **{k:dc(v)[i] for k,v in results.items()})
                                  for i, (x,y,z) in enumerate(q)])
        table(OUT/"errors.csv", summary)


def frames(g, scenes, pool):
    width, height = 96, 54
    cameras = [([-768, 128, 4848], [-660, 200, 4928])]
    for key in ["coolant-109", "coolant-225"]:
        e = next(s["emitter"] for s in scenes[0]["sources"] if s["id"] == key)
        c = np.add(e["start"], e["end"])/2
        q = pool[np.argsort(np.linalg.norm(pool-c, axis=1))[:384]]
        dist = np.linalg.norm(q-c, axis=1)
        _, t = g.trace(q, bg.unit(c-q))
        cameras.append((q[np.argmin(abs(dist-170)+20*np.maximum(0, dist-t-20))], c))
    sheet = Image.new("RGB", (width*3*3+85, height*3*4))
    draw = ImageDraw.Draw(sheet)
    for col, (p, c) in enumerate(cameras):
        print("view", p, c, flush=True)
        f = bg.unit(np.subtract(c, p))
        right = bg.unit(np.cross(f, [0, 0, 1]))
        up = np.cross(right, f)
        y, x = np.indices((height,width)).reshape(2,-1)
        d = bg.unit(f*48+(x-width/2)[:,None]*right+(height/2-y)[:,None]*up)
        hit, t = g.trace(np.broadcast_to(p, d.shape), d)
        keep = (hit >= 0) & (t > 0) & ~g.sky[hit]
        n = g.normal[hit[keep]].astype(float)
        n[bg.dot(n, d[keep]) > 0] *= -1
        q = p+d[keep]*t[keep,None]+n*.25
        for row, mode in enumerate(("axis","rooms8","surface","dense")):
            rgb = np.zeros_like(d)
            light = evaluate(g, scenes, mode, q, n, preview=True)
            rgb[keep] = .018*(1+.5*n[:,2:])+.008*light
            display = (255*(rgb/(1+rgb))**(1/2.2)).astype("u1")
            img = Image.fromarray(display.reshape(height,width,3))
            sheet.paste(img.resize((width*3,height*3)), (85+col*width*3,row*height*3))
            draw.text((8,row*height*3+70),mode)
        sheet.save(OUT/"views.png")


if __name__ == "__main__":
    args = setup()
    radial_checks(*args[:2])
    measure(*args)
    frames(*args)
