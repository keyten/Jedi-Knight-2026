"""Check full SH1 SunArea against dense geometric quadrature without starting SP."""
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import numpy as np

from .sun_report import dense_disk
from projects.relighting import campaign_points as cp
from projects.relighting.campaign_points import ag, bg, cpu, digest, write


def verify(payload):
    name, args, manifest = payload
    dest = args.output/name
    folder = args.output/"maps"/name/"lighting"
    path = folder/"grid.sh1"
    record = json.loads((dest/"full.json").read_bytes())
    cpu.require(digest(path)==record["layer"])
    data = json.loads(path.read_bytes())
    cpu.require(data["inputs"]["scene"]==manifest[name]["sha256"])
    if "edge" not in data:
        return name, "no edge"
    world = bg.bsp.Bsp(name,bg.bsp.archive_view())
    scene = SimpleNamespace(scene=bg.load_scene((args.root/"maps"/(name+".lightscene.json")).read_bytes()),
                            g=bg.Geometry(world,np.ones((32,3))))
    grid = json.loads((folder/"grid.json").read_bytes())
    keys = np.array([row[:3] for row in data["edge"]["cells"]])
    xyz = (keys+np.random.default_rng(2026).uniform(.01,7.99,keys.shape)).astype("f").astype(float)
    masks = ag.Scene.disk(scene,xyz) @ [1,2,4,8]
    cases = dest/"disk.txt"
    with cases.open("w") as f:
        print(grid["bspSha256"],grid["sceneSha256"],len(data["disk"]),len(keys),file=f)
        for axis in zip(grid["origin"],grid["step"],grid["dimensions"]):
            print(*axis,file=f)
        for start in range(0,len(keys),64):
            coverage,_ = dense_disk(scene,xyz[start:start+64],4096)
            for i,v in enumerate(coverage,start):
                print(*keys[i],*xyz[i],masks[i],v,file=f)
    result = subprocess.run([str(args.fixture),str(folder),str(cases),"sparse-area"],capture_output=True,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),timeout=180)
    write(dest/"disk-native.txt",result.stdout)
    result.check_returncode()
    out = np.loadtxt(dest/"disk-native.txt",ndmin=2)
    np.testing.assert_array_equal(out[:,0], np.arange(len(keys)))
    delta = abs(out[:,1]-out[:,2])
    cpu.require(np.isfinite(delta).all() and delta.max() <= .01)
    return name,len(keys),float(delta.max())


if __name__ == "__main__":
    parser = cp.options()
    parser.add_argument("--fixture",type=Path,default=Path("build/msvc/Release/rend2_grid_fixture.exe"))
    cp.dispatch(verify,parser.parse_args())
