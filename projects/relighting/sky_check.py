"""Isolate diffuse skylight in matched camera traces without changing map exports."""
import sys
import numpy as np
from .art_review import inspect, Appearance, Scene, Materials
from .pipeline import WORK, Bsp, load, save, validate, digest, read_member

CAMERAS = {"t1_rail":[17,5,13,14,32,49,60,87,93,100],
           "t3_rift":[133,119,26,149]}


def compare(name,width=96,spp=3):
    f = WORK/name
    path = f/(name+".lighting.json")
    doc = load(path)
    validate(doc)
    b = Bsp(name)
    atlas = load(f/"survey/index.json")
    assert digest(read_member(b._files,"maps/"+name+".bsp"))==atlas["bspHash"]==doc["bspHash"]
    out = f/"sky"
    off = out/"off"
    off.mkdir(parents=True,exist_ok=True)
    scene = Scene(b,Materials())
    no_dome = dict(doc,sky=dict(doc["sky"],dome=[0.,0.,0.]))
    on_fx,off_fx = Appearance(b,scene,doc),Appearance(b,scene,no_dome)
    rows = []
    for idx in CAMERAS[name]:
        v = atlas["views"][idx-1]
        row,_ = inspect(scene,doc,on_fx,v,width,spp,2,out)
        baseline,_ = inspect(scene,no_dome,off_fx,v,width,spp,2,off)
        file = v["id"]+".npz"
        with np.load(out/file) as full,np.load(off/file) as local:
            valid = full["valid"]
            assert np.array_equal(valid,local["valid"])
            isolated = {}
            for k in ("base","gloss","scatter"):
                delta = full[k]-local[k]
                assert np.isfinite(delta).all() and delta.min()>=-1e-5
                # Keep the visible sky constant when toggling its lighting.
                delta[~valid] = 0
                isolated[k] = np.maximum(delta,0)
            np.savez_compressed(out/(v["id"]+"-sky.npz"),**isolated)
            row["domeShare"] = float(isolated["base"][valid].sum()/max(1e-12,full["base"][valid].sum()))
            row["darkWithoutDome"] = baseline["illumination"][-1]["dark"]
        rows.append(row)
        print(name,v["id"],round(row["domeShare"],4),flush=True)
    save(out/"index.json",dict(map=name,lightingHash=digest(path.read_bytes()),views=rows,
         width=width,spp=spp,bounces=2,component="sky",sky=doc["sky"]))
    from .appearance_viewer import build
    build(out)


if __name__=="__main__":
    for name in sys.argv[1:] or CAMERAS:
        compare(name)
