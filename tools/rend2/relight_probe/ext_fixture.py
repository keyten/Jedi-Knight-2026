"""Lamp candidates in front of fixture surfaces and over fire fx_runners (solve(ext_cands=["lampmodel", "fixture"])).

Fixture clusters: fixtures.clusters over the world surfaces fixtures.classify marks (q3map_surfacelight, glow
stage, light-named shader). Measured on the 8 Raven sources (build/relight-probe/xf_measure.py), general rules,
no per-shader table:
- surfacelight clusters: 81% have a light within 32; the light sits in front of the face, 8..24 along the
  normal (10/90%), laterally over the face (lateral median 0), ~2 lights per cluster.
- glow clusters: 30% within 32 (42% within 64), 4..48 in front (75%), large clusters (>= 2048 sq units) ~6
  lights spread over the face.
- light-named shaders: few clusters (31), 12..57 in front.
- env/*fire fx_runner: 97% have a light within 32, straight above it at +12..+24 (median +16).
Only 10% of the lights near a fixture are also within 32 of a flare or a lamp-named model.

Candidates: area-weighted points on each cluster's faces (one per `spacing`^2 of area, at least one, at most
max_per_cluster), each moved along its face normal by the offsets of its kind; fire runners: origin + z offsets.
"""
import numpy as np

from tools.rend2.relight_probe.fixtures import classify, clusters

OFFS = {"surfacelight": (8.0, 16.0, 24.0), "glow": (8.0, 16.0, 32.0, 48.0), "named": (12.0, 24.0, 48.0)}
BONUS = {"surfacelight": 1.5, "glow": 1.25, "named": 1.25, "fire": 1.5}
_CL = {}


def fixture_clusters(b):
    key = id(b)
    if key not in _CL:
        kinds = {}
        for s in range(b.world_first, b.world_first + b.world_surface_count):
            si = int(b.surfs[s]["shader"])
            if si not in kinds:
                kinds[si] = classify(b, si)
        _CL[key] = clusters(b, {k: v for k, v in kinds.items() if v})
    return _CL[key]


def fire_runners(b, pattern="fire"):
    out = []
    for e in b.entities:
        k = e["keys"]
        if k.get("classname") == "fx_runner" and pattern in k.get("fxfile", k.get("fxFile", "")).lower() and "origin" in k:
            out.append([float(v) for v in k["origin"].split()])
    return np.array(out).reshape(-1, 3)


def candidates(ctx, kinds=("surfacelight", "glow", "named"), fire=True, spacing=64.0, max_per_cluster=48,
               offs=None, bonus=None, fire_dz=(8.0, 16.0, 24.0)):
    scene, log = ctx["scene"], ctx["log"]
    offs = dict(OFFS, **(offs or {}))
    bonus = dict(BONUS, **(bonus or {}))
    lo, hi = np.asarray(ctx["lo"], float), np.asarray(ctx["hi"], float)
    rng = np.random.default_rng(int(ctx.get("seed", 1)) + 911)
    P, B = [], []
    ncl = 0
    for c in fixture_clusters(scene.b):
        if c["kind"] not in kinds:
            continue
        v = c["tri"].reshape(-1, 3)
        if (v.max(0) < lo - 64).any() or (v.min(0) > hi + 64).any():
            continue
        ncl += 1
        a = c["area"]
        k = int(np.clip(round(a.sum() / (spacing * spacing)), 1, max_per_cluster))
        pick = rng.choice(len(a), size=k, replace=True, p=a / a.sum())
        u, w = rng.random(k), rng.random(k)
        f = u + w > 1
        u[f], w[f] = 1 - u[f], 1 - w[f]
        t = c["tri"][pick]
        pts = t[:, 0] + u[:, None] * (t[:, 1] - t[:, 0]) + w[:, None] * (t[:, 2] - t[:, 0])
        nrm = c["nrm"][pick]
        for d in offs[c["kind"]]:
            P.append(pts + nrm * d)
            B.append(np.full(k, bonus[c["kind"]]))
    nf = 0
    if fire:
        fr = fire_runners(scene.b)
        if len(fr):
            fr = fr[((fr >= lo - 64) & (fr <= hi + 64)).all(1)]
            nf = len(fr)
            for dz in fire_dz:
                P.append(fr + np.array([0.0, 0.0, dz]))
                B.append(np.full(len(fr), bonus["fire"]))
    if not P:
        log("  fixture: no clusters or fire runners in reach")
        return np.zeros((0, 3)), np.zeros(0)
    p, bo = np.concatenate(P), np.concatenate(B)
    m = ctx["in_reach"](p)
    p, bo = p[m], bo[m]
    if len(p):
        m = scene.valid(p)
        p, bo = p[m], bo[m]
    log("  fixture: %d clusters, %d fire runners -> %d candidate positions" % (ncl, nf, len(p)))
    return p, bo
