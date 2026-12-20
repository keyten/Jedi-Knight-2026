"""Bake the union of validation/training stencils, never install these subsets."""
import json
from pathlib import Path
import time
from unittest.mock import patch

import numpy as np

from . import campaign_points as cp
from .campaign_points import ag, bg, cpu, digest, write


def inputs(dest, manifest):
    meta = json.loads((dest/"points.json").read_bytes())
    if (digest(dest/"points.npz") != meta["points"] or
            manifest[dest.name]["sha256"] != meta["identity"]["scene"]):
        raise ValueError("sampling/input mismatch")
    return meta


def checked(dest, manifest, settings=None):
    folder = dest.parent/"maps"/dest.name/"lighting"
    meta = json.loads((dest/"bake.json").read_bytes())
    src = inputs(dest, manifest)
    if (src["points"] != meta["points"] or (settings and meta["parameters"] != settings)
            or any(digest(folder/f) != v for f,v in meta["files"].items())):
        raise ValueError("grid or configuration mismatch")
    return meta


def bake(payload):
    name, args, manifest = payload
    start = time.perf_counter()
    dest = args.output/name
    params = dict(depth=args.depth, anchors=args.train, code=[digest(Path(p)) for p in
                  (__file__, bg.__file__, ag.__file__, cpu.__file__, Path(__file__).with_name("adaptive_sun.py"), Path(__file__).with_name("grid_positions.py"))])
    historical = getattr(args, "control_08c", False)
    if historical:
        params["control08c"] = True
    shadow_children = getattr(args, "shadow_children", False)
    if shadow_children:
        params["shadowChildren"] = True
    if (dest/"bake.json").exists():
        checked(dest, manifest, params)
        return name, "verified"
    src = inputs(dest, manifest)
    files = bg.bsp.archive_view()
    w = bg.bsp.Bsp(name, files)
    step = np.fromstring(w.worldspawn.get("gridsize","64 64 128"), sep=" ", dtype=int)
    compatible = not (step%64).any()
    data = np.load(dest/"points.npz")
    p = data["points"]
    raw = bg.bsp.read_member(files, "maps/"+name+".bsp")
    space = ag.Space(bg.bsp.bsp_lumps(raw), w.shader_cflags)
    extra = cp.limit(cp.anchors(w, space), args.train, 829)
    targets = np.unique(np.vstack([data["targets"], extra.round().astype(int)]), axis=0)
    # Generate() floors positions. Include the preceding cell at closed maximum bounds.
    origin = np.ceil(w.models[0]["mins"]/step)*step
    end = np.floor(w.models[0]["maxs"]/step)*step
    stencil = np.minimum(p, end-.001)
    if compatible:
        offsets = np.array(list(ag.product(range(-160,161,64), repeat=3)))
        stencil = np.vstack([stencil, (targets[:,None]+offsets).reshape(-1,3)])
    maps = args.output/"maps"
    with patch.object(bg, "ROOT", args.root/"maps"):
        bg.generate(name, files, relocate=True, pilot_points=stencil, output=maps)
    folder = maps/name/"lighting"
    outputs = ["grid."+s for s in ("json","bin","pos","rho")]
    stats, settings = [], None
    if compatible:
        scene = ag.Scene(name, args.root, maps, files, None, manifest)
        cfg = dict(targets=targets.tolist(), radius=0, sunEdges=True,
                   neighborhoods=ag.PILOTS.get(name, []), error=.025, disk=.25, depth=args.depth,
                   nodes=8000, memory=12582912, generator="rooms4-adaptive-1")
        if historical:
            del cfg["neighborhoods"], cfg["sunEdges"]
        if shadow_children:
            cfg["shadowChildren"] = True
        settings = bg.sha(cpu.encode(cfg))
        _, stats = ag.build(scene, folder/"grid.sh1", cfg)
        outputs.append("grid.sh1")
    receipt = dict(parameters=params, points=src["points"], grid=step.tolist(),
                   nodes=(folder/"grid.bin").stat().st_size//112, settings=settings, stats=stats,
                   seconds=time.perf_counter()-start, files={f:digest(folder/f) for f in outputs})
    write(dest/"bake.json", cpu.encode(receipt))
    return name, "baked", receipt["nodes"], len(p), round(receipt["seconds"], 2)


if __name__ == "__main__":
    parser = cp.options()
    parser.add_argument("--depth", type=int, choices=[1,2,3,4], default=4)
    parser.add_argument("--train", type=int, default=20)
    parser.add_argument("--control-08c", action="store_true",
                        help="Rebuild the original radius-zero layer, without disk correction")
    parser.add_argument("--shadow-children", action="store_true",
                        help="Choose extra 8-unit disk cells inside selected 16-unit cores")
    args = parser.parse_args()
    if args.control_08c and args.shadow_children:
        parser.error("historical control excludes shadow children")
    cp.dispatch(bake, args)
