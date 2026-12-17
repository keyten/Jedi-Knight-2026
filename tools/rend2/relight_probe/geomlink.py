"""Check BSP-side clues to removed light positions against the Raven sources.

1. Lights whose origin sits exactly on a BSP vertex / patch control point (or patch centre).
2. Named info_null with no incoming reference from surviving entities: are they light targets?
"""
import json
import zipfile
from collections import Counter

import numpy as np

from tools.rend2.relight_probe.bspdata import Bsp, BASE, ROOT, archive_view
from tools.rend2.relight_probe.outdoor import SAMPLE
from tools.rend2.relight_probe.sources import parse_map, SRC, vec


def bsp_versions(stock):
    out = []
    for pk in sorted(BASE.glob("assets*.pk3"), key=lambda p: p.name.lower()):
        with zipfile.ZipFile(pk) as z:
            names = {i.filename.replace("\\", "/").lower(): i.filename for i in z.infolist()}
            n = "maps/%s.bsp" % stock
            if n in names:
                p = ROOT / "build/relight-probe/scratch" / ("%s_%s.bsp" % (stock.replace("/", "_"), pk.stem))
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(z.read(names[n]))
                out.append((pk.name, p))
    return out


def geometry_points(b):
    """Vertex positions, patch control points and patch centres, with the shader of each."""
    pts, kind, shader = [], [], []
    for s, surf in enumerate(b.surfs):
        t = int(surf["type"])
        fv, nv = int(surf["fv"]), int(surf["nv"])
        if t not in (1, 2, 3) or nv <= 0:
            continue
        xyz = b.verts["xyz"][fv:fv + nv].astype(np.float64)
        sh = b.shader_names[surf["shader"]]
        pts.append(xyz); kind += ["patch_ctrl" if t == 2 else "vertex"] * nv; shader += [sh] * nv
        if t == 2:
            w, h = int(surf["pw"]), int(surf["ph"])
            g = xyz[:w * h].reshape(h, w, 3)
            pts.append(g[h // 2, w // 2][None]); kind.append("patch_centre"); shader.append(sh)
    return np.concatenate(pts), np.array(kind), np.array(shader)


def exact_link(stock, path):
    b = Bsp(stock, path=path)
    src = parse_map(SRC / SAMPLE[stock])
    lights = [e for e in src if e.get("classname") == "light" and "origin" in e]
    lo = np.array([vec(e["origin"]) for e in lights])
    P, K, S = geometry_points(b)
    key = {}
    for i, p in enumerate(np.round(P, 3)):
        key.setdefault(tuple(p), []).append(i)
    hits = Counter()
    shaders = Counter()
    for p in np.round(lo, 3):
        idx = key.get(tuple(p))
        if idx:
            hits[K[idx[0]]] += 1
            shaders[S[idx[0]]] += 1
    # chance level: same lights shifted by 1 unit along x
    chance = sum(1 for p in np.round(lo + [1, 0, 0], 3) if tuple(p) in key)
    return dict(lights=len(lights), exact_on_geometry=sum(hits.values()), by_kind=dict(hits),
                top_shaders=shaders.most_common(5), shifted_control=chance)


def unreferenced_nulls(stock, path):
    b = Bsp(stock, path=path)
    ents = [e["keys"] for e in b.entities]
    refs = set()
    for e in ents:
        for k, v in e.items():
            if k.lower().startswith("target") and k.lower() != "targetname" or k.lower() in ("killtarget", "target2", "target3", "target4", "paintarget", "opentarget", "closetarget", "fxfile"):
                refs.add(v)
    cand = [e for e in ents if e.get("classname") == "info_null" and e.get("targetname") and e["targetname"] not in refs]
    out = dict(candidates=len(cand))
    if stock in SAMPLE:
        src = parse_map(SRC / SAMPLE[stock])
        lt = {e.get("target") for e in src if e.get("classname") == "light"}
        out["light_targets"] = sum(1 for e in cand if e["targetname"] in lt)
    return out


if __name__ == "__main__":
    res = []
    for stock in SAMPLE:
        for pk, path in bsp_versions(stock):
            r = dict(stock=stock, pk3=pk, exact=exact_link(stock, path), nulls=unreferenced_nulls(stock, path))
            print(json.dumps(r, default=str), flush=True)
            res.append(r)
    # other maps: candidate counts only
    files = archive_view()
    other = Counter()
    for n in sorted(files):
        if n.startswith("maps/") and n.endswith(".bsp") and n[5:-4] not in SAMPLE:
            stock = n[5:-4]
            for pk, path in bsp_versions(stock)[-1:]:
                other[stock] = unreferenced_nulls(stock, path)["candidates"]
    print("other maps candidates", sum(other.values()), "on", sum(1 for v in other.values() if v), "maps")
    (ROOT / "build/relight-probe/geomlink.json").write_text(json.dumps(dict(sample=res, other=other), indent=1, default=str))
