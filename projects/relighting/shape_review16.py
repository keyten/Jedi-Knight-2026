"""Review rooms16 and test isolated shape changes on fixed SH8 field receivers."""
import csv, hashlib, json, math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from . import bake_grid as bg

ROOT = Path("build/relighting")
BASE = ROOT / "rooms16/after"
OUT = ROOT / "shapes16"
LIB = json.loads(Path(__file__).with_name("model-lights.json").read_bytes())["models"]


def save(name, rows):
    with (OUT / (name + ".csv")).open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def variant(s, template, units):
    # Match far-field intensity on the broadside / optical axis.
    e = s["emitter"]
    if e["kind"] == "tube":
        area = math.dist(e["start"], e["end"]) * 2 * e["radius"]
        new = dict(kind="point", center=np.mean([e["start"], e["end"]], axis=0).tolist(),
                   radius=e["radius"])
    else:
        area = math.prod(e["size"])
        angle = math.radians(template["coneDegrees"] / 2)
        new = dict(kind="spot", center=e["center"], radius=template["radius"],
                   direction=e["direction"], cosOuter=math.cos(angle),
                   cosInner=.7 * math.cos(angle) + .3, falloff="linearCosine")
    new["peakCandela"] = area * e["luminanceNits"] / units**2
    return dict(s, emitter=new)


def trace(m, doc, groups, files):
    raw = bg.bsp.read_member(files, "maps/" + m + ".bsp")
    assert bg.sha(raw) == doc["bspSha256"]
    w = bg.bsp.Bsp(m, files)
    g = bg.Geometry(w, np.ones((32, 3)))
    field = ROOT / "sh8/field"
    p = np.load(field / (m + ".npz"))["p"]
    p = np.unique(p[np.load(field / "near" / (m + ".npz"))["clear"]], axis=0)
    for family, pairs in groups.items():
        before, after = zip(*pairs)
        keep = np.zeros(len(p), bool)
        for s in after:
            keep |= np.linalg.norm(p - s["emitter"]["center"], axis=1) < s["rangeWorld"]
        q = p[keep]

        def dc(lamps):
            local = dict(doc, sources=lamps, environment=dict(directional=None, dome=None))
            return bg.illuminate(g, local, {}, q)[:, 0] @ [.2126,.7152,.0722] * .2820947918e-4

        a, b = dc(before), dc(after)
        assert np.isfinite(a+b).all()
        e = after[0]["emitter"]
        # Cylinder lateral emission vs sphere, Lambertian panel vs linear cosine spot.
        gain = math.pi/4 if e["kind"] == "point" else 1/(2-e["cosOuter"]-e["cosInner"])
        balanced = b * gain
        yield dict(map=m, family=family, lamps=len(pairs), samples=len(q),
                   litBefore=int(sum(a >= .001)), litAfter=int(sum(b >= .001)),
                   lost=int(sum((a >= .001) & (b < .001))), gained=int(sum((a < .001) & (b >= .001))),
                   fluxScale=gain, fluxSum=balanced.sum(), fluxLit=int(sum(balanced >= .001)),
                   fluxLost=int(sum((a >= .001) & (balanced < .001))),
                   fluxGained=int(sum((a < .001) & (balanced >= .001))),
                   sumBefore=a.sum(), sumAfter=b.sum(), peakGain=(b-a).max(initial=0),
                   peakLoss=(a-b).max(initial=0))


def main():
    OUT.mkdir(exist_ok=True)
    files = bg.bsp.archive_view()
    rows, summary, tests = [], [], []
    for m, record in sorted(json.loads((BASE / "manifest.json").read_bytes()).items()):
        raw = (BASE / "maps" / (m + ".lightscene.json")).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == record["sha256"]
        doc = json.loads(raw)
        groups = defaultdict(list)
        counts = Counter()
        geometry = set()
        for s in doc["sources"]:
            e, o = s["emitter"], s["origin"]
            kind = e["kind"]
            active = any(s["channels"].values())
            flags = []
            template = None
            if kind == "rect":
                lo, hi = sorted(e["size"])
                n, r = e["direction"], e["right"]
                assert lo > 0 and abs(np.dot(n,r)) < .002
                assert max(abs(np.linalg.norm(v)-1) for v in (n,r)) < .002
                if hi <= 12: flags.append("small")
                if hi > 20 * lo: flags.append("strip")
            elif kind == "tube":
                length = math.dist(e["start"],e["end"])
                assert length > 0 and e["radius"] > 0
                if length <= 2 * e["radius"]: flags.append("short")
            elif kind == "spot":
                assert -1 <= e["cosOuter"] < e["cosInner"] <= 1
                assert abs(np.linalg.norm(e["direction"])-1) < .002
            else:
                assert kind == "point"
            if o["kind"] == "model":
                lamps = LIB[o["model"]]["lights"]
                if len({v["type"] for v in lamps}) == 1:
                    template = lamps[0]
                else:
                    template = lamps[int(s["id"].split("-")[-1])]
                pair = template["type"] + "_" + kind
                if pair in ("point_tube","spot_rect"):
                    flags.append(pair)
                    if active:
                        groups[o["model"]].append((s, variant(s, template, doc["worldUnitsPerMeter"])))
            if active:
                encoded = json.dumps(e, sort_keys=True)
                assert encoded not in geometry, (m, s["id"])
                geometry.add(encoded)
                counts.update([kind]+flags)
            else:
                counts.update(["inactive"])
            rows.append(dict(map=m,id=s["id"],active=int(active),shape=kind,
                             template=template["type"] if template else "",
                             origin=o.get("model",o.get("shader",o["kind"])),flags=" ".join(flags)))
        summary.append(dict(map=m, **{k:counts[k] for k in
                       "rect tube spot point inactive small strip short point_tube spot_rect".split()}))
        if groups:
            print(m, flush=True)
            tests.extend(trace(m,doc,groups,files))
    assert len(summary)==34 and len(rows)==10566
    save("sources", rows)
    save("maps", summary)
    save("direct", tests)


if __name__ == "__main__":
    main()
