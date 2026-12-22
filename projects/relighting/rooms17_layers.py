"""Independent spot/point energy and stored split checks on short local builds."""
import argparse
import json
import struct
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import sh17
from .sh17 import ag, bg, cpu, od


def check_photometry(root):
    # Open transport fixture. Evaluate each enabled punctual source on-axis;
    # include real colours, range, candela, softening and policy selection.
    g = SimpleNamespace(trace=lambda p,d: (np.full(len(p),-1), np.full(len(p),np.inf)))
    g.rect_correction = sh17.strip_policy.correction
    counts = dict(point=0,spot=0)
    for path in sorted((root/"maps").glob("*.lightscene.json")):
        doc = bg.load_scene(path.read_bytes())
        for s in doc["sources"]:
            e = s["emitter"]
            kind = e["kind"]
            if kind not in counts or not (s["channels"]["objects"] and s["channels"]["direct"]):
                continue
            axis = np.array(e.get("direction",[1.,0.,0.]))
            d = min(32.,s["rangeWorld"]*.5)
            p = np.array([e["center"]+d*axis])
            # A white cookie isolates the geometric and photometric terms.
            cookies = {e["cookie"]["path"]:np.ones((4,4,3))} if "cookie" in e else {}
            single = dict(doc,sources=[s],environment=dict(dome=None,directional=None))
            value = bg.illuminate(g,single,cookies,p)[0,0]
            expected = np.array(s["colorY1"])*.2820947918*doc["worldUnitsPerMeter"]**2*e["peakCandela"]
            np.testing.assert_allclose(value,expected/(d*d+max(8,e["radius"])**2),rtol=2e-5)
            counts[kind] += 1
    cpu.require(min(counts.values())>0)
    print("open source DC",counts)


def check_spot_pair(scene,packet,p,full):
    n,m = struct.unpack_from("<II",packet,196)
    cpu.require(n+m==len(p))
    selected = np.zeros_like(full.reshape(-1,9,3))
    offset = sh17.object_spot_pair.HEADER
    sources = []
    for header in (204,276):
        idx,size = struct.unpack_from("<iI",packet,header)
        s = scene.scene["sources"][idx]
        cpu.require(s["emitter"]["kind"]=="spot" and s["id"] not in sources)
        cpu.require(packet[header+8:header+72]==bg.sha(s["id"].encode()).encode())
        sources.append(s["id"])
        single = dict(scene.scene,sources=[s],environment=dict(directional=None,dome=None))
        term = bg.illuminate(scene.g,single,scene.cookies,p)[:,:9].astype("<f4")
        rows = np.frombuffer(packet,sh17.object_spot_pair.ROWS,count=size,offset=offset)
        offset += rows.nbytes
        np.testing.assert_array_equal(rows["index"],np.flatnonzero(term.any((1,2))))
        np.testing.assert_allclose(rows["sh"],term[rows["index"]],atol=2e-6,rtol=2e-6)
        selected += term
    cpu.require(offset==len(packet))
    ids = np.unique([0,n-1,n,len(p)-1,int(selected[:,0].sum(1).argmax())])
    rest = dict(scene.scene,sources=[s for s in scene.scene["sources"] if s["id"] not in sources])
    independent = bg.bake(scene.g,scene.scene,scene.cookies,p[ids],direct_scene=rest)[:,:9]
    actual = full[ids].reshape(-1,9,3)
    cpu.require(np.all(abs(independent+selected[ids]-actual)<=5e-5*(1+abs(independent)+abs(selected[ids]))))
    print("OD03",sources)


def check_stage(root,stage,files,manifest):
    name = stage.name
    receipt = json.loads((stage/"receipt.json").read_bytes())
    sh17.verify(stage,name,receipt["inputs"])
    scene = ag.Scene(name,root,stage/"maps",files,None,manifest)
    folder = stage/"maps"/name/"lighting"
    for path in folder.rglob("grid.od2"):
        data = json.loads(path.with_suffix(".sh1").read_bytes())
        count,p,full = od.arrays(folder,json.loads((folder/"grid.json").read_bytes()),data)
        packet = path.read_bytes()
        index,n,m = struct.unpack_from("<iII",packet,196)
        cpu.require(n==count and n+m==len(p))
        pairs = np.frombuffer(packet,"<f4",offset=272).reshape(-1,2,9,3)
        for idx,key,single in od.candidates(name,scene.scene):
            term = bg.illuminate(scene.g,single,scene.cookies,p)[:,:9]
            if term.any():
                break
        cpu.require(idx==index and bg.sha(key.encode()).encode()==packet[208:272])
        np.testing.assert_allclose(pairs[:,1],term,rtol=2e-6,atol=2e-6)
        error = abs(pairs.sum(1)-full.reshape(-1,9,3))
        cpu.require(np.all(error<=2e-5*(1+abs(pairs).sum(1))))
        if index < 0:
            rest = dict(scene.scene,environment=dict(scene.scene["environment"],directional=None))
        else:
            rest = dict(scene.scene,sources=[s for s in scene.scene["sources"] if s["id"]!=key])
        ids = np.unique([0,count-1,count,len(p)-1,int(term[:,0].sum(1).argmax())])
        ref = bg.bake(scene.g,scene.scene,scene.cookies,p[ids],direct_scene=rest)[:,:9]
        # Compare after float32 storage of the split coefficients.
        cpu.require(np.all(abs(ref-pairs[ids,0])<=5e-5*(1+abs(pairs[ids]).sum(1))))
        pair = path.with_suffix(".od3")
        if pair.exists():
            check_spot_pair(scene,pair.read_bytes(),p,full)
        print(name,path.parent.name,key,"nodes",len(p),"split max",error.max())


def resources(root,files,manifest):
    rows = {}
    for name in sorted(manifest):
        scene = bg.load_scene((root/"maps"/(name+".lightscene.json")).read_bytes())
        g = bg.Geometry(bg.bsp.Bsp(name,files),np.ones((32,3)))
        masks = sh17.alpha_visibility.Masks(g,files,"point")
        keys = {"maps/"+name+".bsp"}
        keys.update(s["emitter"]["cookie"]["path"].lower() for s in scene["sources"] if "cookie" in s["emitter"])
        if name == "t1_fatal":
            keys.update(("shaders/common.shader","textures/common/sglass2.png"))
        rows[name] = dict(files={k:[files[k][0].name,bg.sha(files.read(k))] for k in sorted(keys)},
                          alpha=masks.signature,materials=masks.inputs["materials"],fallback=masks.inputs["fallback"])
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile",type=Path)
    parser.add_argument("game_base",type=Path)
    parser.add_argument("--resources",type=Path,help="write all 34 point-filter mask and resource inventories")
    args = parser.parse_args()
    root = args.profile/"input"
    check_photometry(root)
    with ExitStack() as stack:
        files = sh17.Resources(args.game_base,stack)
        manifest = ag.verify(root,files)
        if args.resources:
            cpu.require(Path("build").resolve() in args.resources.resolve().parents)
            with args.resources.open("xb") as stream:
                stream.write(cpu.encode(resources(root,files,manifest)))
        for stage in sorted((args.profile/"local").iterdir()):
            check_stage(root,stage,files,manifest)


if __name__=="__main__":
    main()

