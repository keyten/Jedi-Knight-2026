import sys,json,csv,time
from pathlib import Path
import numpy as np
from . import bake_grid as bg
from .alpha_visibility import Masks

def escape(root,out):
    out.mkdir(parents=True,exist_ok=True)
    files=bg.bsp.archive_view()
    w=bg.bsp.Bsp("t2_rancor",files)
    g=bg.Geometry(w,np.ones((32,3)))
    with (root/"recess.csv").open() as f:
        ref=list(csv.DictReader(f))
    sources={s["id"]:s for s in json.loads((root/"after/maps/t2_rancor.lightscene.json").read_bytes())["sources"]}
    assert {r["id"] for r in ref}=={"fixture-"+str(i) for i in range(11437,11449)}
    for mode in ("opaque","point","bilinear"):
        if mode!="opaque":
            g.masks=Masks(g,files,mode)
            print(g.masks.signature,flush=True)
        start=time.perf_counter()
        for row in ref:
            e=sources[row["id"]]["emitter"]
            a,b=np.meshgrid((np.arange(8)+.5)/8-.5,(np.arange(4)+.5)/4-.5)
            basis=np.array([e["right"],np.cross(e["direction"],e["right"])])
            p=e["center"]+(np.c_[a.ravel(),b.ravel()]*e["size"])@basis
            d=bg.sphere(2048)
            d=d[d@e["direction"]>0]
            _,t=bg.visibility(g,np.repeat(p,len(d),0),np.tile(d,(len(p),1)))
            assert len(t)==32768
            for n in (15,32,64,128):
                row[mode+str(n)]=np.mean(t>=n)
                if mode != "bilinear":
                    key = ("reach" if mode=="opaque" else "alpha")+str(n)
                    assert row[mode+str(n)] == float(row[key])
        print(mode,time.perf_counter()-start,getattr(getattr(g,"masks",None),"stats",None))
        if mode!="opaque":
            assert g.masks.stats["exhausted"]==0
        for n in ("64","128"):
            v=[r[mode+n] for r in ref]
            print(n,min(v),max(v),max(abs(r[mode+n]-float(r[("reach" if mode=="opaque" else "alpha")+n]))*32768 for r in ref))
    with (out/"recess16.csv").open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=ref[0])
        writer.writeheader()
        writer.writerows(ref)

if __name__=="__main__":
    escape(*map(Path,sys.argv[1:]))
