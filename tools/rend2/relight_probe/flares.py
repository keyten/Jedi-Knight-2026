"""Check what MST_FLARE surfaces and info_null LIGHT targets say about the removed lights.

Survey of every stock BSP, then ground truth from the 8 Raven .map sources:
which source entity or shader produced each flare, and what each info_null LIGHT is targeted by.
"""
import json
import re
import sys
from collections import Counter

import numpy as np

from tools.rend2.relight_probe.bspdata import Bsp, archive_view, ROOT
from tools.rend2.relight_probe.sources import parse_map, SRC, vec
from tools.rend2.relight_probe.outdoor import SAMPLE

MST_FLARE = 4


def flares(b):
    s = b.surfs
    idx = np.flatnonzero(s["type"] == MST_FLARE)
    out = []
    for i in idx:
        r = s[i]
        out.append(dict(surf=int(i), shader=b.shader_names[r["shader"]], origin=r["lmorigin"].astype(float),
                        color=r["lmvecs"][0].astype(float), normal=r["lmvecs"][2].astype(float),
                        world=bool(b.world_first <= i < b.world_first + b.world_surface_count)))
    return out


def flare_shaders(files):
    """Shaders with q3map_flare / q3map_flareShader (surface-emitted flares)."""
    out = set()
    for n in files:
        if n.startswith("shaders/") and n.endswith(".shader"):
            from tools.rend2.relight_probe.bspdata import read_member
            t = read_member(files, n).decode("latin1")
            for m in re.finditer(r"(?m)^\s*([^\s{}/][^\s{}]*)[ \t]*\r?\n\s*\{(.*?)^\}", t, re.S):
                if re.search(r"(?i)q3map_flare", m.group(2)):
                    out.add(m.group(1).lower())
    return out


def survey(files):
    maps = sorted(n[5:-4] for n in files if n.startswith("maps/") and n.endswith(".bsp"))
    rows = []
    for m in maps:
        try:
            b = Bsp(m, files)
        except Exception as e:  # noqa
            rows.append(dict(map=m, error=str(e)))
            continue
        f = flares(b)
        ents = [e["keys"] for e in b.entities]
        inull = [e for e in ents if e.get("classname") == "info_null"]
        rows.append(dict(map=m, flares=len(f), flare_shaders=Counter(x["shader"] for x in f).most_common(4),
                         flare_normal_zero=sum(1 for x in f if np.linalg.norm(x["normal"]) < 1e-3),
                         info_null=len(inull), info_null_light=sum(1 for e in inull if int(e.get("spawnflags", "0") or 0) & 1),
                         info_null_with_light_key=sum(1 for e in inull if "light" in e),
                         light_entities=sum(1 for e in ents if e.get("classname", "").startswith("light"))))
    return rows


def ground_truth(stock, files, fsh):
    b = Bsp(stock, files)
    f = flares(b)
    src = parse_map(SRC / SAMPLE[stock])
    names = {}
    for e in src:
        if "targetname" in e:
            names.setdefault(e["targetname"], []).append(e)
    lights = [e for e in src if e.get("classname") == "light"]
    flare_lights = [e for e in lights if "_flare" in e or "_flareshader" in e]
    res = dict(map=stock, flares=len(f), source_lights=len(lights), source_flare_lights=len(flare_lights))
    # each flare: nearest source light origin and whether its shader is a surface-flare shader
    lo = np.array([vec(e["origin"]) for e in lights]) if lights else np.zeros((0, 3))
    d_light, by_shader, normal_ok, normal_n = [], 0, 0, 0
    for x in f:
        if x["shader"] in fsh:
            by_shader += 1
        if len(lo):
            d = np.linalg.norm(lo - x["origin"], axis=1)
            k = int(d.argmin())
            d_light.append(float(d[k]))
            e = lights[k]
            if d[k] < 1 and e.get("target") in names:
                t = vec(names[e["target"]][0]["origin"]) - vec(e["origin"])
                normal_n += 1
                normal_ok += float(np.dot(t / np.linalg.norm(t), x["normal"])) > 0.99
    d_light = np.array(d_light)
    res.update(flares_at_light_origin=int((d_light < 1).sum()) if len(d_light) else 0,
               flares_with_surface_flare_shader=by_shader,
               flare_normal_equals_target_dir=f"{normal_ok}/{normal_n}",
               flare_shader_names=Counter(x["shader"] for x in f).most_common(5))
    # info_null LIGHT in the BSP: who targets them in the source, and is that light recoverable?
    bents = [e["keys"] for e in b.entities]
    inl = [e for e in bents if e.get("classname") == "info_null" and int(e.get("spawnflags", "0") or 0) & 1]
    targeted_by = Counter()
    recoverable = 0
    flare_pos = np.array([x["origin"] for x in f]) if f else np.zeros((0, 3))
    for e in inl:
        tn = e.get("targetname")
        srcs = [l for l in src if l.get("target") == tn and tn]
        kinds = sorted({l.get("classname") for l in srcs}) or ["none"]
        targeted_by["+".join(kinds) + ("x%d" % len(srcs) if len(srcs) > 1 else "")] += 1
        if srcs and len(flare_pos):
            if any(np.linalg.norm(flare_pos - vec(l["origin"]), axis=1).min() < 1 for l in srcs if "origin" in l):
                recoverable += 1
    spot_lights = [l for l in lights if "target" in l]
    res.update(bsp_info_null_light=len(inl), info_null_targeted_by=targeted_by.most_common(6),
               info_null_whose_light_has_a_flare=recoverable, source_spotlights=len(spot_lights),
               source_spotlights_whose_target_survives=sum(1 for l in spot_lights if any(e.get("targetname") == l["target"] for e in inl)))
    # info_null with a "light" key: what are they in the source?
    lk = [e for e in bents if e.get("classname") == "info_null" and "light" in e]
    res["info_null_with_light_key"] = [dict(keys={k: v for k, v in e.items() if k != "origin"},
                                            targeted_by=sorted({l.get("classname") for l in src if l.get("target") == e.get("targetname")}))
                                       for e in lk][:5]
    # lightstyles: switched lights in source vs entities in bsp
    res["source_switched_lights"] = sum(1 for l in lights if "targetname" in l)
    res["source_style_keys"] = Counter(l.get("style") for l in lights if "style" in l).most_common(5)
    res["bsp_light_entities"] = sum(1 for e in bents if e.get("classname", "").startswith("light"))
    res["bsp_lm_styles"] = sorted({int(v) for v in np.unique(b.surfs["lmstyles"]) if v != 255})
    return res


if __name__ == "__main__":
    files = archive_view()
    fsh = flare_shaders(files)
    out = dict(flare_shaders=sorted(fsh), survey=survey(files))
    tot = sum(r.get("flares", 0) for r in out["survey"])
    print("surface-flare shaders:", len(fsh), "total flares:", tot, flush=True)
    for r in out["survey"]:
        if r.get("flares") or r.get("info_null_light") or r.get("info_null_with_light_key"):
            print(json.dumps(r), flush=True)
    out["ground_truth"] = []
    for stock in SAMPLE:
        g = ground_truth(stock, files, fsh)
        print(json.dumps(g, default=str), flush=True)
        out["ground_truth"].append(g)
    (ROOT / "build/relight-probe/flares.json").write_text(json.dumps(out, indent=1, default=str))
