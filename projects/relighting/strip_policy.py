"""Versioned, direct-only 10B policy for long strips in SH17."""
import json
from unittest.mock import patch

from . import adaptive_reader as cpu, bake_grid as bg, rect_integral as ri

RULE = dict(version=1, aspectGreaterThan=100, integral=ri.SETTINGS)
PREFIX = "offline-rect-strip-v1-"
SIGNATURE = cpu.sha(cpu.encode(RULE))


def correction(g, s, p):
    sizes = s["emitter"]["size"]
    if max(sizes) <= RULE["aspectGreaterThan"]*min(sizes):
        return 0.
    return ri.correction(g,s,p)


class Geometry(bg.Geometry):
    rect_correction = staticmethod(correction)


def generate(name, files, **kwargs):
    # The legacy baker and alpha/tube signatures include bake_grid.py verbatim.
    # Use its existing geometry hook only within this single-process staged bake.
    with patch.object(bg, "Geometry", Geometry):
        bg.generate(name, files, **kwargs)
    folder = kwargs["output"]/name/"lighting"
    path = folder/"grid.json"
    previous = bg.sha(path.read_bytes())
    meta = json.loads(path.read_bytes())
    meta["generator"] = PREFIX+SIGNATURE
    path.write_bytes(json.dumps(meta, separators=(",", ":")).encode())
    for ext in ("alpha","transport"):
        receipt = folder/("grid."+ext+".json")
        if receipt.exists():
            proof = json.loads(receipt.read_bytes())
            cpu.require(proof["base"] == previous)
            proof["base"] = bg.sha(path.read_bytes())
            receipt.write_bytes(cpu.encode(proof))


def signature(meta):
    if meta["generator"].startswith("offline-rect-strip-"):
        cpu.require(meta["generator"] == PREFIX+SIGNATURE)
        return SIGNATURE
    return None

