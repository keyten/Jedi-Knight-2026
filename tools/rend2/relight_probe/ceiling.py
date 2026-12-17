"""Compiler settings of Raven's bakes: true lights baked on the stock BSP under several option sets.

For every map with a Raven source the true light list is baked with combinations of
-patchshadows, -filter, -bounce N and a soft sun, and each result is compared with the stock lightmap.
The best row is the map's ceiling; the options that win tell how Raven compiled.

usage: ceiling.py map... [-only variant,variant]
"""
import json
import sys

from tools.rend2.relight_probe.bspdata import ROOT
from tools.rend2.relight_probe.compare import compare
from tools.rend2.relight_probe.oracle import bake, lights_only_map, PAIRS
from tools.rend2.relight_probe.sources import parse_map, SRC

SCALE = {"kor1": ["-scale", "1.5"]}
VARIANTS = {
    "plain": ([], None),
    "patch": (["-patchshadows"], None),
    "filter": (["-filter"], None),
    "patch+filter": (["-patchshadows", "-filter"], None),
    "patch+filter+bounce1": (["-patchshadows", "-filter", "-bounce", "1"], None),
    "patch+filter+bounce2": (["-patchshadows", "-filter", "-bounce", "2"], None),
    "patch+filter+softsun10": (["-patchshadows", "-filter"], (10, 16)),
}

if __name__ == "__main__":
    args = sys.argv[1:]
    only = args[args.index("-only") + 1].split(",") if "-only" in args else list(VARIANTS)
    maps = [a for i, a in enumerate(args) if not a.startswith("-") and (i == 0 or args[i - 1] != "-only")]
    p = ROOT / "build/relight-probe/ceiling.json"
    for stock in maps:
        ents = parse_map(SRC / PAIRS[stock])
        text, n = lights_only_map(ents)
        has_sun = any(e.get("_sun") == "1" for e in ents)
        for name in only:
            opts, dev = VARIANTS[name]
            if dev and not has_sun:
                continue
            out, rc, dt = bake(stock, text, "ceil_" + name.replace("+", "_"), SCALE.get(stock, []) + opts, slot="_ceil", sun_deviance=dev)
            r = compare(stock, out, n=12000, seed=0)
            row = dict(stock=stock, variant=name, rc=rc, seconds=round(dt), corr=round(r["corr"], 4), r2=round(r["r2_raw"], 4),
                       gain=round(r["gain"], 3), within8=round(r["within_8_codes"], 3))
            print(json.dumps(row), flush=True)
            old = json.loads(p.read_text()) if p.exists() else []
            p.write_text(json.dumps([o for o in old if not (o["stock"] == stock and o["variant"] == name)] + [row], indent=1))
