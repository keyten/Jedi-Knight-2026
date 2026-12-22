"""Full, resumable v2 bake. No validation or pilot stencils."""
import json
from pathlib import Path
import time
from unittest.mock import patch

from . import campaign_points as cp, grid_positions
from .campaign_points import bg, cpu, digest, write


def bake(payload):
    name, args, manifest = payload
    start = time.perf_counter()
    dest = args.output / name
    dest.mkdir(exist_ok=True)
    maps = args.output / "maps"
    folder = maps / name / "lighting"
    receipt = dest / "full-base.json"
    identity = dict(scope="full-v2", scene=manifest[name]["sha256"],
                    code=[digest(Path(p)) for p in (__file__, bg.__file__, grid_positions.__file__)])
    files = bg.bsp.archive_view()
    transport = manifest[name].get("tubeTransport")
    if transport is not None:
        from .tube_surface import settings
        cpu.require(transport == settings(transport["ids"], transport["glass"]))
        identity["tubeTransport"] = transport
    bsp = bg.sha(bg.bsp.read_member(files, "maps/"+name+".bsp"))
    alpha = getattr(args, "alpha", None)
    if alpha:
        identity["alpha"] = alpha
    if not receipt.exists():
        with patch.object(bg, "ROOT", args.root / "maps"):
            bg.generate(name, files, relocate=True, output=maps, transport=transport, alpha=alpha)
    layout, nodes, inputs = cpu.base(folder, bsp, identity["scene"])
    data = dict(identity=identity, inputs=inputs, count=len(nodes),
                files={k: digest(folder/("grid."+k)) for k in ("json","bin","rho","pos")})
    if alpha:
        from .alpha_visibility import Masks
        import numpy as np
        masks = Masks(bg.Geometry(bg.bsp.Bsp(name, files), np.ones((32,3))), files, alpha)
        proof = folder/"grid.alpha.json"
        record = json.loads(proof.read_bytes())
        cpu.require(record["signature"] == masks.signature and record["inputs"] == masks.inputs
                    and record["base"] == inputs["base"])
        identity["alphaVisibility"] = masks.signature
        data["files"]["alpha.json"] = digest(proof)
    if receipt.exists():
        old = json.loads(receipt.read_bytes())
        old.pop("seconds")
        if old != data:
            raise ValueError("stale full base "+name)
    else:
        write(receipt, cpu.encode(dict(data, seconds=time.perf_counter()-start)))
    return name, "full", len(nodes)


def options():
    parser = cp.options()
    parser.add_argument("--alpha", choices=("point", "bilinear"))
    args = parser.parse_args()
    if not args.maps or len(set(args.maps)) != len(args.maps) or args.workers < 1:
        parser.error("provide unique --maps and positive --workers")
    args.output = args.output.resolve()
    if Path("build").resolve() not in args.output.parents or args.root.resolve() in [args.output,*args.output.parents]:
        parser.error("use a separate build subdirectory")
    return args


if __name__ == "__main__":
    cp.dispatch(bake, options())
