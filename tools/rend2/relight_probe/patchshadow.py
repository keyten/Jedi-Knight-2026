"""Did Raven's compiler let patches cast shadows?

q3map2 does so only with -patchshadows. This bakes the true Raven lights with and without the
option and compares both with the stock lightmap.
"""
import json
import sys

from tools.rend2.relight_probe.bspdata import ROOT
from tools.rend2.relight_probe.compare import compare
from tools.rend2.relight_probe.oracle import bake, lights_only_map, OPTS, PAIRS
from tools.rend2.relight_probe.sources import parse_map, SRC

if __name__ == "__main__":
    rows = []
    for stock in sys.argv[1:]:
        text, n = lights_only_map(parse_map(SRC / PAIRS[stock]))
        for tag, extra in (("truth_nopatch", []), ("truth_patch", ["-patchshadows"])):
            out, rc, dt = bake(stock, text, tag, list(OPTS.get(stock, ())) + extra, slot="_ps")
            r = compare(stock, out, n=12000, seed=0)
            row = dict(stock=stock, variant=tag, rc=rc, corr=round(r["corr"], 4), r2=round(r["r2_raw"], 4), gain=round(r["gain"], 3),
                       within8=round(r["within_8_codes"], 3))
            print(json.dumps(row), flush=True)
            rows.append(row)
        p = ROOT / "build/relight-probe/patchshadow.json"
        old = json.loads(p.read_text()) if p.exists() else []
        p.write_text(json.dumps([o for o in old if o["stock"] != stock] + [r for r in rows if r["stock"] == stock], indent=1))
