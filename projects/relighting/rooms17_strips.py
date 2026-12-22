"""Pointwise direct quadrature audit on the pinned rooms17 after input."""
import argparse
import csv
import io
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image

from . import rect_integral as ri, sh17
from .sh17 import ag, bg, cpu
from .alpha_review import peak
from .alpha_visibility import Masks

CASES = {"t2_rogue": ["fixture-5616", "fixture-5593"], "t2_rancor": ["fixture-17832"],
         "taspir2": ["panel-8116-0"]}
WITNESS = [-1260.75, 3347.25, 772.75]


def receivers(e):
    r, n = np.array(e["right"]), np.array(e["direction"])
    u = np.cross(n, r)
    w, h = e["size"]
    if h > w:
        w, h, r, u = h, w, u, r
    for f, side, height in [(-.52, .4, 14), (-.47, -.6, 21), (-.31, .2, 35),
                             (-.12, 1.2, 12), (.08, -.8, 28), (.23, .9, 18),
                             (.41, -.2, 25), (.495, .6, 16), (.51, -.7, 10)]:
        yield e["center"] + f*w*r + side*h*u + height*n


def metrics(v):
    return v[0] @ ag.Y * 1e-4


def measure(g, doc, s, p, label, cookies):
    q = np.array(p, float).reshape(1,3)
    isolated = dict(doc, sources=[s], environment=dict(dome=None, directional=None))
    row = dict(map=doc["map"], source=s["id"], sample=label, x=q[0,0], y=q[0,1], z=q[0,2])
    start = perf_counter()
    baseline = bg.illuminate(g,isolated,cookies,q)
    row["msStock"] = 1000*(perf_counter()-start)
    vectors = {}
    for mode in (2, 32, 64, 128, 256, "corrected"):
        start = perf_counter()
        if mode == "corrected":
            v = baseline + ri.correction(g,s,q)
        else:
            stats = {}
            v = ri.integrate(g,s,q,mode,stats=stats)
            if mode == 2:
                np.testing.assert_allclose(v,baseline,atol=2e-7,rtol=2e-6)
        row["ms"+str(mode)] = 1000*(perf_counter()-start)
        vectors[mode] = metrics(v)
        row["dc"+str(mode)] = vectors[mode][0]*.2820947918
        if mode == 256:
            row["open256"] = stats["open"][0]*np.dot(s["colorY1"],ag.Y)*.2820947918**2*1e-4
    for mode in (2,128,"corrected"):
        row["shError"+str(mode)] = max(abs(vectors[mode][:9]-vectors[256][:9]))
    row.update(scene="",sceneReplace256="",peakMiB=peak(), alphaSkips=g.masks.stats["skipped"])
    if label == "witness":
        np.testing.assert_allclose([row["dc"+k] for k in ("2","32","128","corrected")],
                                   [.0561789,.0101760,.00853504,.00853511],atol=1e-7)
        row["scene"] = metrics(bg.bake(g,doc,cookies,q))[0]*.2820947918
        row["sceneReplace256"] = row["scene"]-row["dc2"]+row["dc256"]
    g.rect_correction = sh17.strip_policy.correction
    try:
        start = perf_counter()
        actual = bg.illuminate(g,isolated,cookies,q)
        row["msStrip"] = 1000*(perf_counter()-start)
        np.testing.assert_allclose(metrics(actual),vectors["corrected"],atol=1e-9)
        row["sceneStrip"] = metrics(bg.bake(g,doc,cookies,q))[0]*.2820947918 if label=="witness" else ""
    finally:
        del g.rect_correction
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("source","game_base","output"):
        parser.add_argument(arg,type=Path)
    args = parser.parse_args()
    cpu.require(sh17.digest(args.source/"manifest.json")==sh17.PROFILES["rooms17"])
    cpu.require(Path("build").resolve() in args.output.resolve().parents)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with ExitStack() as stack, args.output.open("x",newline="") as output:
        files = sh17.Resources(args.game_base,stack)
        manifest = ag.verify(args.source,files)
        writer = None
        for name,keys in CASES.items():
            raw = (args.source/"maps"/(name+".lightscene.json")).read_bytes()
            cpu.require(bg.sha(raw)==manifest[name]["sha256"])
            doc = bg.load_scene(raw)
            rho = np.full((32,3),.25)
            rho[[1,2]] = [.32,.18,.09]
            rho[[3,4,10,13,18,29,30]] = .05
            rho[[5,6,20]] = [.12,.25,.08]
            rho[[8,12,28]] = .5
            rho[14] = .8
            g = bg.Geometry(bg.bsp.Bsp(name,files),rho)
            g.masks = Masks(g,files,"point")
            cookies = {}
            for source in doc["sources"]:
                cookie = source["emitter"].get("cookie")
                if cookie and cookie["path"] not in cookies:
                    with Image.open(io.BytesIO(files.read(cookie["path"].lower()))) as image:
                        cookies[cookie["path"]] = np.array(image.convert("RGB"))/255
            for key in keys:
                s = next(s for s in doc["sources"] if s["id"]==key)
                positions = list(enumerate(receivers(s["emitter"])))
                if key=="fixture-5616":
                    positions.insert(0,("witness",WITNESS))
                for label,p in positions:
                    row = measure(g,doc,s,p,label,cookies)
                    if writer is None:
                        writer = csv.DictWriter(output,fieldnames=row)
                        writer.writeheader()
                    writer.writerow(row)
                print(name,key,flush=True)


if __name__=="__main__":
    main()

