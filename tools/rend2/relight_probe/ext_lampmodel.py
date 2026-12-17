"""Lamp candidates at lamp-like model entities of the stock BSP (solve(ext_cands=["lampmodel"])).

misc_model_static / misc_model_breakable entities stay in the stock BSP with their model, origin, angles and
modelscale. On the 8 Raven source maps (build/relight-probe/xl_rule.py, 2026-11-23) 578 models whose name says
light / lamp / torch / brazier / ... have a true light within 32 units of their bounding box in 98% of cases
(within 16: 62%), median 18 units from the box centre (90th percentile 36), mostly along the model's up axis;
2.4 lights within 32 per model. Models with a glowing shader but no such name: 22%; other models 35% (by
chance: lights are everywhere). The rule is the name pattern only, no per-model table, so nothing is learned
from the source maps' lights.

Candidates per model: the box centre and offsets along the model's axes (point lamps), a greedy bonus.
"""
import re

import numpy as np

from tools.rend2.relight_probe.bspdata import read_member, md3_surfaces, entity_transform

LAMPY = r"light|lamp|torch|bulb|fixture|candle|brazier|lantern|flare|glow|beacon|chandel"
_MD3 = {}


def lamp_models(b, pattern=LAMPY):
    """[(centre, rotation 3x3 with scale, half extent in model axes)] of model entities whose model path matches."""
    rx = re.compile(pattern, re.I)
    out = []
    for e in b.entities:
        k = e["keys"]
        m = k.get("model", "").lower().replace("\\", "/")
        if not m or m.startswith("*") or not rx.search(m.rsplit("/", 1)[-1]):
            continue
        if m not in _MD3:
            try:
                s = md3_surfaces(read_member(b._files, m))
                _MD3[m] = np.concatenate([t.reshape(-1, 3) for _, t in s]).astype(np.float64) if s else None
            except Exception:
                _MD3[m] = None
        rot, org = entity_transform(k)
        v = _MD3[m]
        if v is None:
            out.append((org, rot, np.zeros(3)))
            continue
        lo, hi = v.min(0), v.max(0)
        out.append((org + rot @ ((lo + hi) / 2), rot, (hi - lo) / 2))
    return out


def candidates(ctx, pattern=LAMPY, bonus=1.5, up=(-32.0, -16.0, 16.0, 32.0), side=(-16.0, 16.0)):
    scene, log = ctx["scene"], ctx["log"]
    pts = []
    for c, rot, half in lamp_models(scene.b, pattern):
        ax = rot / np.maximum(np.linalg.norm(rot, axis=0), 1e-9)[None]        # unit model axes (columns)
        pts.append(c)
        pts += [c + ax[:, 2] * u for u in up]
        pts += [c + ax[:, i] * s for i in (0, 1) for s in side]
    if not pts:
        return np.zeros((0, 3)), np.zeros(0)
    p = np.array(pts)
    p = p[ctx["in_reach"](p)]
    if len(p):
        p = p[scene.valid(p)]
    log("  lampmodel: %d candidate positions" % len(p))
    return p, np.full(len(p), float(bonus))
