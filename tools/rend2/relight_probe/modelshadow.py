"""Did Raven's compiler cast shadows from model entities (misc_model_static and the like)?

q3map2's light stage loads the model of every entity left in the BSP and lets it cast shadows.
This bakes the true Raven lights twice, with those models and with their "model" keys removed,
and compares both with the stock lightmap.
"""
import json
import re
import struct
import sys

from tools.rend2.relight_probe.bspdata import ROOT
from tools.rend2.relight_probe.compare import compare
from tools.rend2.relight_probe.oracle import bake, lights_only_map, stock_opts, PAIRS
from tools.rend2.relight_probe.sources import parse_map, SRC


def strip_models(data):
    """Drop "model" keys that name a file (not *N brush models) from the BSP entity lump."""
    off, ln = struct.unpack_from("<ii", data, 8)
    text = bytes(data[off:off + ln]).rstrip(b"\x00").decode("latin1")
    text, n = re.subn(r'"model"\s+"[^*"][^"]*"\s*\n', "", text)
    ents = text.encode("latin1") + b"\x00"
    out = bytearray(data) + ents
    struct.pack_into("<ii", out, 8, len(data), len(ents))
    return bytes(out)


if __name__ == "__main__":
    rows = []
    for stock in sys.argv[1:]:
        text, n = lights_only_map(parse_map(SRC / PAIRS[stock]))
        for tag, edit in (("truth_models", None), ("truth_nomodels", strip_models)):
            out, rc, dt = bake(stock, text, tag, stock_opts(stock), slot="_ms", edit=edit)
            r = compare(stock, out, n=12000, seed=0)
            row = dict(stock=stock, variant=tag, rc=rc, corr=round(r["corr"], 4), r2=round(r["r2_raw"], 4), gain=round(r["gain"], 3),
                       within8=round(r["within_8_codes"], 3))
            print(json.dumps(row), flush=True)
            rows.append(row)
    p = ROOT / "build/relight-probe/modelshadow.json"
    old = json.loads(p.read_text()) if p.exists() else []
    p.write_text(json.dumps([o for o in old if o["stock"] not in sys.argv[1:]] + rows, indent=1))
