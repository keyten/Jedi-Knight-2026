"""Map classes from blind features (features/<map>.json). Thresholds are round numbers at natural breaks,
not tuned to the solver results. usage: PYTHONPATH=. python -m tools.rend2.relight_probe.classes"""
import glob
import json
import statistics as st
from pathlib import Path
D = Path(__file__).resolve().parents[3] / "build/relight-probe"
CLASSES = [  # (id, name, rule)
    ("K1", "высокий пол, ровный свет", lambda f: f["flat"] >= 0.5 and f["lum_median"] >= 55),
    ("K2", "пересвет", lambda f: f["sat"] >= 0.2),
    ("K3", "много прожекторов", lambda f: f["spot_targets"] >= 300),
    ("K4", "сильный цвет", lambda f: f["colored"] >= 0.6),
    ("K5", "тёмные", lambda f: f["dark"] >= 0.35),
    ("K6", "открытые (небо)", lambda f: f["sky_frac"] >= 0.4),
    ("K7", "самосветящиеся поверхности", lambda f: f["surflight_surfs"] >= 100),
    ("K8", "крупные", lambda f: f["volume_k"] >= 400),
]
DEV = {"mp/duel8": 0.963, "t1_rail": 0.901, "mp/ffa5": 0.958, "kor1": 0.886, "mp/ctf4": 0.899}


def load():
    F = {json.load(open(f))["stock"]: json.load(open(f)) for f in glob.glob(str(D / "features/*.json"))}
    S = {}
    for f in glob.glob(str(D / "survey/*.json")):
        if "frozen" in f:
            continue
        r = json.load(open(f))
        if r.get("ok"):
            S[r["stock"]] = r
    corr = {m: (S[m]["corr"] if m in S else DEV.get(m)) for m in F}
    return F, S, corr


if __name__ == "__main__":
    F, S, corr = load()
    for cid, name, rule in CLASSES:
        ms = sorted([m for m in F if rule(F[m])], key=lambda m: corr[m] if corr[m] is not None else 9)
        cs = [corr[m] for m in ms if corr[m] is not None]
        print("%s %-28s n=%2d median %.3f | %s" % (cid, name, len(ms), st.median(cs) if cs else -1,
              ", ".join("%s %s" % (m, "%.2f" % corr[m] if corr[m] is not None else "—") for m in ms)))
    none = [m for m in F if not any(r(F[m]) for _, _, r in CLASSES)]
    print("K0 none n=%d: %s" % (len(none), ", ".join("%s %.2f" % (m, corr[m]) for m in none if corr[m] is not None)))
