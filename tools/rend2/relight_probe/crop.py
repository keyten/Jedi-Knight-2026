"""Crops: debug the blind solver on a box of a stock map instead of the whole map.

The map itself is not cut: q3map2 still bakes the whole BSP (about 17 s). What gets small is the solver's
problem. Luxels are sampled inside the box, candidates come from the box grown by a margin, and every
light of the frozen full-map reference solution outside that grown box is baked with each round as fixed
context, so the solver cannot explain the crop with lamps at its border. Suns stay global and are solved
again (their effect outside the crop is checked by the full-map rerun, plan section 9.3).

Scoring uses every luxel in the box that the solver did not fit on (disjoint from the fit sample), with the
same masks as compare.py, for the crop result and for the full-map reference bake on the same luxels.

usage:
  PYTHONPATH=. python -m tools.rend2.relight_probe.crop suggest <map> [cell]   worst cells of the reference bake
  PYTHONPATH=. python -m tools.rend2.relight_probe.crop run <crop id> [seed]   solve a crop, score, save json
Crops are defined in crops.json next to this file; results go to build/relight-probe/crops/.
"""
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

import numpy as np

from tools.rend2.relight_probe.bspdata import Bsp, ROOT
from tools.rend2.relight_probe.compare import baked_values

Y = np.array([0.3, 0.59, 0.11])
HERE = Path(__file__).parent
OUT = ROOT / "build/relight-probe/crops"
PROBE = ROOT / "build/relight-probe"


def crops():
    return {c["id"]: c for c in json.loads((HERE / "crops.json").read_text(encoding="utf-8"))}


def name_of(stock):
    return stock.replace("/", "_")


def reference_bsp(stock):
    """Best bake of the frozen survey for this map (or the earlier r4 bake of the source maps)."""
    sj = PROBE / "survey" / (name_of(stock) + ".json")
    row = json.loads(sj.read_text()) if sj.exists() else {}
    return PROBE / "compile" / (row.get("best_bsp") or "%s_oracle_blind_free_r4.bsp" % name_of(stock))


def frozen_reference(crop):
    """The reference light list is copied once per crop, so later full-map runs do not move the context."""
    OUT.mkdir(parents=True, exist_ok=True)
    ref = OUT / ("%s_ref.map" % crop["id"])
    if not ref.exists():
        shutil.copy2(PROBE / ("blind_%s_free.map" % name_of(crop["stock"])), ref)
    return ref.read_text(), reference_bake(crop, ref.read_text())


def reference_bake(crop, ref_text):
    """The frozen reference list baked with the current game assets (oracle.ASSETS_VERSION). A bake copied from
    an older survey would score the reference with the assets it was made with (v5 fixed white lava and models
    without shadows, 2026-11-14), so the crop and its reference would not be compared on the same compiler."""
    from tools.rend2.relight_probe.oracle import ASSETS_VERSION, RAVEN_OPTS, bake
    rb = OUT / ("%s_ref_a%s.bsp" % (crop["id"], ASSETS_VERSION))
    if rb.exists():
        return rb
    ents = ENT.findall(ref_text)
    lights = "".join(e if e.endswith(NL) else e + NL for e in ents if '"classname" "info_null"' not in e)
    extra = "".join(e if e.endswith(NL) else e + NL for e in ents if '"classname" "info_null"' in e)
    slot = "_cropref_" + crop["id"]
    out, rc, _ = bake(crop["stock"], lights, "cropref_" + crop["id"], RAVEN_OPTS, slot=slot, extra_ents=extra)
    if rc != 0:
        raise SystemExit("reference bake of %s failed (rc %d)" % (crop["id"], rc))
    shutil.move(str(out), str(rb))
    for d in ("oracle_%s%s" % (name_of(crop["stock"]), slot), "gdsun_%s%s" % (name_of(crop["stock"]), slot)):
        safe_rmtree(PROBE / "compile" / d)
    return rb


NL = chr(10)
ENT = re.compile(r"\{[^{}]*\}\n?")


def context(crop, ref_text):
    """Reference lights (not suns, not the worldspawn or sun targets) outside the box grown by the margin."""
    lo = np.array(crop["lo"], float) - crop["margin"]
    hi = np.array(crop["hi"], float) + crop["margin"]
    keep, inside = [], 0
    for e in ENT.findall(ref_text):
        if '"classname" "light"' not in e or '"_sun" "1"' in e:
            continue
        o = np.array([float(v) for v in re.search(r'"origin" "([^"]+)"', e).group(1).split()])
        if ((o >= lo) & (o <= hi)).all():
            inside += 1
            continue
        keep.append(e if e.endswith("\n") else e + "\n")
    return "".join(keep), inside


def box_luxels(stock, lo, hi):
    a = Bsp(stock)
    T = a.texels(slots=(0,))
    m = (T["style"] == 0) & ((T["pos"] >= lo) & (T["pos"] <= hi)).all(1)
    return a, {k: v[m] for k, v in T.items()}


_BURIED = {}


def buried(a, A):
    """Luxels of A whose point one unit off the surface is inside an opaque brush of the stock map."""
    key = (a.name, len(A["pos"]), float(np.asarray(A["pos"], np.float64).sum()))
    if key not in _BURIED:
        from tools.rend2.relight_probe.bspdata import archive_view, in_opaque_brush, read_member
        data = read_member(archive_view(), "maps/%s.bsp" % a.name)
        _BURIED[key] = in_opaque_brush(data, a.shader_cflags, np.asarray(A["pos"], np.float64) + A["nrm"])
    return _BURIED[key]


def score(a, A, bsp_path):
    b = Bsp(a.name, path=bsp_path)
    TB = b.texels(slots=(0,))
    mb = TB["style"] == 0
    vb = baked_values(A, a, b, {k: v[mb] for k, v in TB.items()})
    ok = ~np.isnan(vb).any(1)
    sa, sb = A["rgb"][ok].astype(np.float64), vb[ok].astype(np.float64)
    unsat = (sa.max(1) < 250) & (sb.max(1) < 250)
    la, lb = sa[unsat] @ Y, sb[unsat] @ Y
    ca = sa[unsat] / np.maximum(sa[unsat].sum(1, keepdims=True), 1)
    cb = sb[unsat] / np.maximum(sb[unsat].sum(1, keepdims=True), 1)
    # corr and the rest skip luxels the compiler clipped, which hides sun patches: stock clips them at 255
    # (all channels scaled, hue kept). clip_recall: share of stock-clipped luxels the bake clips as well;
    # corr_clip: luminance corr over all luxels with both sides capped at 255.
    sc, bc = sa.max(1) >= 250, sb.max(1) >= 245
    extra = dict(clipped=int(sc.sum()), clip_recall=round(float(bc[sc].mean()), 4) if sc.any() else None,
                 false_clip=round(float(bc[~sc].mean()), 4),
                 corr_clip=round(float(np.corrcoef(np.minimum(sa, 255) @ Y, np.minimum(sb, 255) @ Y)[0, 1]), 4))
    # *_vis: without the luxels buried in an opaque brush (luxel + normal inside it: hidden behind other
    # geometry, never seen in game). Raven's compiler filled them from the neighbours, q3map2 leaves them dark,
    # and no light list can match that: on academy3 they were 37% of the box and 83% of its error (2026-11-22).
    vis = ~buried(a, A)[ok][unsat]
    if vis.sum() > 2:
        extra.update(luxels_vis=int(vis.sum()), corr_vis=round(float(np.corrcoef(la[vis], lb[vis])[0, 1]), 4),
                     rmse_vis=round(float(np.sqrt(((la[vis] - lb[vis]) ** 2).mean())), 2),
                     bias_vis=round(float((lb[vis] - la[vis]).mean()), 2),
                     within8_vis=round(float((np.abs(la[vis] - lb[vis]) <= 8).mean()), 4))
    return dict(**extra, luxels=int(unsat.sum()), corr=round(float(np.corrcoef(la, lb)[0, 1]), 4),
                within8=round(float((np.abs(la - lb) <= 8).mean()), 4), rmse=round(float(np.sqrt(((la - lb) ** 2).mean())), 2),
                bias=round(float((lb - la).mean()), 2), chroma_err=round(float(np.median(np.abs(ca - cb).sum(1))), 4))


def truth_score(crop, map_text):
    """Lights of a list against the Raven source lights in the crop box (source maps only; never seen by the
    solver). recall: share of the true energy in the box with a listed light within 64/128 units; precision:
    share of the listed energy in the box within 64/128 of a true light (anywhere); counts in the box.
    dist_true / dist_found: energy-weighted median distance from a true light to the nearest listed one and
    back (the 64/128 shares jump when one bright lamp crosses the threshold: t1_rail precision_64 0.54 vs
    0.06 from three lamps at 57-160 units); energy_ratio: listed / true light values in the box. The
    list's lights outside the box (the frozen context) are matched too, so a true lamp in the box that the
    context already holds is not missed."""
    from tools.rend2.relight_probe.oracle import PAIRS
    from tools.rend2.relight_probe.sources import parse_map, SRC, vec, num
    if crop["stock"] not in PAIRS:
        return None
    lo, hi = np.array(crop["lo"], float), np.array(crop["hi"], float)
    ents = parse_map(SRC / PAIRS[crop["stock"]])
    tl = [e for e in ents if e.get("classname") == "light" and "origin" in e and e.get("_sun") != "1"]
    to = np.array([vec(e["origin"]) for e in tl])
    ti = np.array([num(e.get("light"), 300) * num(e.get("scale"), 1.0) for e in tl])
    fo, fi = [], []
    for e in ENT.findall(map_text):
        if '"classname" "light"' not in e or '"_sun" "1"' in e:
            continue
        fo.append([float(v) for v in re.search(r'"origin" "([^"]+)"', e).group(1).split()])
        fi.append(float(re.search(r'"light" "([^"]+)"', e).group(1)))
    fo, fi = np.array(fo).reshape(-1, 3), np.array(fi)
    tin = ((to >= lo) & (to <= hi)).all(1)
    fin = ((fo >= lo) & (fo <= hi)).all(1) if len(fo) else np.zeros(0, bool)
    row = dict(true_lights=int(tin.sum()), found_lights=int(fin.sum()))

    def wmed(d, w):
        o = np.argsort(d)
        return round(float(d[o][min(np.searchsorted(np.cumsum(w[o]), w.sum() / 2), len(d) - 1)]), 1)
    if tin.any() and fin.any():
        row["energy_ratio"] = round(float(fi[fin].sum() / ti[tin].sum()), 2)
    if tin.any() and len(fo):
        d_t = np.array([np.linalg.norm(fo - p, axis=1).min() for p in to[tin]])
        for r in (64, 128):
            row["recall_%d" % r] = round(float(ti[tin][d_t <= r].sum() / ti[tin].sum()), 3)
        row["dist_true"] = wmed(d_t, ti[tin])
    if fin.any():
        d_f = np.array([np.linalg.norm(to - p, axis=1).min() for p in fo[fin]])
        for r in (64, 128):
            row["precision_%d" % r] = round(float(fi[fin][d_f <= r].sum() / fi[fin].sum()), 3)
        row["dist_found"] = wmed(d_f, fi[fin])
    return row


def safe_rmtree(path):
    """Delete a tree without following junctions (Python 3.8 rmtree would recurse into their targets)."""
    import os
    if not os.path.lexists(path):
        return
    for e in os.scandir(path):
        st = e.stat(follow_symlinks=False)
        if getattr(st, "st_file_attributes", 0) & 0x400:          # reparse point: junction or link
            os.rmdir(e.path) if e.is_dir(follow_symlinks=False) or os.path.isdir(e.path) else os.remove(e.path)
        elif e.is_dir(follow_symlinks=False):
            safe_rmtree(e.path)
        else:
            os.remove(e.path)
    os.rmdir(path)


def cleanup(stock, tag, keep):
    """Remove a crop run's intermediates (disk is short): game dirs, trace files, all bakes but the best."""
    work, name = PROBE / "compile", name_of(stock)
    for d in ("oracle_%s%s" % (name, tag), "gdsun_%s%s" % (name, tag)):
        safe_rmtree(work / d)
    for f in list(work.glob("%s_oracle_blind_free%s_r*.bsp" % (name, tag))) + list(work.glob("%s_oracle_bg[01].bsp" % name)):
        if f.name != keep:
            f.unlink()
    for f in (PROBE / "scratch").glob("s3_%s_free_*" % name):
        f.unlink()


def run_crop(cid, seed=1, n_lux=6000, rounds=4, label="", **kw):
    c = crops()[cid]
    OUT.mkdir(parents=True, exist_ok=True)
    lock = OUT / ("%s.lock" % name_of(c["stock"]))      # bakes and trace files of one map share names
    try:
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SystemExit("another crop run of %s holds %s" % (c["stock"], lock))
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    try:
        return _run_crop(c, cid, seed, n_lux, rounds, label, **kw)
    finally:
        lock.unlink()


def _run_crop(c, cid, seed, n_lux, rounds, label, **kw):
    from tools.rend2.relight_probe.solve import run
    ref_text, ref_bsp = frozen_reference(c)
    ctx, inside = context(c, ref_text)
    tag = "_crop_%s_s%d%s" % (cid, seed, label)
    roi = dict(lo=c["lo"], hi=c["hi"], margin=c["margin"], context='{\n"classname" "worldspawn"\n}\n' + ctx,
               context_ents=ctx, tag=tag, out_map=str(OUT / ("%s_s%d%s.map" % (cid, seed, label))))
    t = time.time()
    row = run(c["stock"], "free", tag, rounds=rounds, roi=roi, seed=seed, n_lux=n_lux, **kw)
    a, A = box_luxels(c["stock"], np.array(c["lo"], float), np.array(c["hi"], float))
    # Both sides as float64: rounding the float32 fit positions kept float32 scalars, which never equal the
    # float64 box positions unless binary-exact, so fit luxels leaked into the score (k4_ctf5 0.966 -> 0.945).
    fit = {tuple(p) for p in np.round(np.asarray(row.pop("fit_pos"), np.float64), 2)}
    m = np.array([tuple(p) not in fit for p in np.round(A["pos"].astype(np.float64), 2)])
    A_all = A
    A = {k: v[m] for k, v in A.items()}
    # crop_all: every luxel of the box, fit luxels included. The fit takes the visible luxels first, so on a small
    # box the held-out set is almost all buried (t1_rail: 48 of 1,408 held-out luxels visible, 1,531 of 2,894 in
    # the box); compare variants by crop_all corr_vis there (2026-11-26, review 7.14)
    res = dict(id=cid, stock=c["stock"], seed=seed, label=label, n_lux=n_lux, params=kw, seconds=round(time.time() - t),
               reference_lights_in_reach=inside, context_lights=ctx.count('"classname"'),
               crop=score(a, A, row["bsp"]), reference=score(a, A, ref_bsp),
               crop_all=score(a, A_all, row["bsp"]), reference_all=score(a, A_all, ref_bsp), solver=row)
    tr = truth_score(c, Path(roi["out_map"]).read_text())
    if tr is not None:
        res.update(truth=tr, reference_truth=truth_score(c, ref_text))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / ("%s_s%d%s.json" % (cid, seed, label))).write_text(json.dumps(res, indent=1, default=str))
    cleanup(c["stock"], tag, Path(row["bsp"]).name)
    print(json.dumps({k: res[k] for k in ("id", "seed", "seconds", "crop", "reference")}), flush=True)
    return res


def suggest(stock, cell=384.0, top=8):
    """Worst cells of the reference bake (compare.py's cmp_<map>.npy: pos, stock rgb, bake rgb)."""
    d = np.load(PROBE / ("cmp_%s.npy" % name_of(stock))).astype(np.float64)
    pos, la, lb = d[:, :3], d[:, 3:6] @ Y, d[:, 6:9] @ Y
    key = np.floor(pos / cell).astype(np.int64)
    u, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    sse = np.bincount(inv, weights=(la - lb) ** 2)
    n = np.bincount(inv)
    print("%s: %d luxels, total sse %.3g" % (stock, len(la), sse.sum()))
    for k in np.argsort(-sse)[:top]:
        m = inv == k
        print("  cell lo %s hi %s: %4d luxels, %4.1f%% of sse, stock %5.1f bake %5.1f rmse %5.1f"
              % ((u[k] * cell).tolist(), ((u[k] + 1) * cell).tolist(), n[k], 100 * sse[k] / sse.sum(), la[m].mean(), lb[m].mean(),
                 np.sqrt(sse[k] / n[k])))


if __name__ == "__main__":
    if sys.argv[1] == "suggest":
        suggest(sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 384.0)
    elif sys.argv[1] == "rescore":
        # rescore <result json>...: recompute crop and reference scores of finished runs (kept bakes) in place
        for f in sys.argv[2:]:
            res = json.loads(Path(f).read_text())
            c = crops()[res["id"]]
            a, A = box_luxels(c["stock"], np.array(c["lo"], float), np.array(c["hi"], float))
            fit = set()
            st = PROBE / ("state_%s_free_crop_%s_s%d%s.npz" % (name_of(c["stock"]), res["id"], res["seed"], res.get("label", "")))
            if st.exists():
                fit = {tuple(q) for q in np.round(np.load(st)["pos"].astype(np.float64), 2)}
            m = np.array([tuple(q) not in fit for q in np.round(A["pos"].astype(np.float64), 2)])
            A = {k: v[m] for k, v in A.items()}
            res["crop"] = score(a, A, res["solver"]["bsp"])
            res["reference"] = score(a, A, reference_bake(c, (OUT / ("%s_ref.map" % res["id"])).read_text()))
            Path(f).write_text(json.dumps(res, indent=1, default=str))
            print(Path(f).name, res["crop"], flush=True)
    elif sys.argv[1] == "run":
        # run <crop id> [seed] [label] [solver kwargs as JSON, e.g. '{"sun_scan": [8, 1]}']
        kw = json.loads(sys.argv[5]) if len(sys.argv) > 5 else {}
        kw = {k: tuple(v) if isinstance(v, list) else v for k, v in kw.items()}
        run_crop(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1, label=sys.argv[4] if len(sys.argv) > 4 else "", **kw)
