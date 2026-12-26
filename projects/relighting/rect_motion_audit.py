"""Compare old and experimental CPU interpolation against the same dense source reference."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from . import rect_integral as ri
from .physical_audit import ag,bg,load
from .rect_quadrature_audit import metrics,write


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("root","physical","pilot","audit","output"):
        parser.add_argument(k,type=Path)
    args = parser.parse_args()
    files = bg.bsp.archive_view()
    name = "t2_dpred"
    manifest = ag.verify(args.root,files)
    with (args.audit/"settings.json").open() as f:
        settings = json.load(f)
    # The receiver coordinates are from rooms6. Require the same scene as the pilot.
    rooms6 = args.root.parent/"rooms6"
    if (bg.sha((rooms6/"manifest.json").read_bytes()) != settings["manifest"]
            or bg.sha((rooms6/"maps"/(name+".lightscene.json")).read_bytes()) != manifest[name]["sha256"]):
        raise ValueError("scene mismatch")
    readers = []
    for path in (args.physical,args.pilot):
        scene = ag.Scene(name,args.root,path/"maps",files,None,manifest)
        readers.append(scene.reader(load(scene,path,name)))
    with (args.audit/"samples.csv").open() as f:
        samples = [r for r in csv.DictReader(f) if r["map"]==name and 25<=int(r["index"])<90]
    rows = []
    for key in sorted({r["id"] for r in samples}):
        source = next(s for s in scene.scene["sources"] if s["id"]==key)
        p = np.array([[float(r[k]) for k in "xyz"] for r in samples if r["id"]==key])
        old = metrics(bg.bake(scene.g,scene.scene,scene.cookies,p))
        truth = old+metrics(ri.integrate(scene.g,source,p,64))-metrics(ri.integrate(scene.g,source,p,2))
        scene.g.rect_correction = ri.correction
        new = metrics(bg.bake(scene.g,scene.scene,scene.cookies,p))
        del scene.g.rect_correction
        def sample(reader,q):
            v = reader.sample(q)
            return np.nan if v is None else ag.metrics(v)[0]
        isolated = dict(scene.scene,sources=[source],environment=dict(dome=None,directional=None))
        stencils = []
        for q in p:
            log = {}
            readers[1].sample(q,details=log)
            stencils.append([(tuple(c["end"]),s["finalWeight"]*c["normalized"])
                             for s in log["levels"] for c in s["corners"]
                             if c["normalized"] and s.get("finalWeight")])
        corners = sorted({xyz for stencil in stencils for xyz,_ in stencil})
        scene.g.rect_correction = ri.correction
        flux = metrics(bg.illuminate(scene.g,isolated,{},np.vstack((p,corners))))[:,0]
        del scene.g.rect_correction
        lookup = dict(zip(corners,flux[len(p):]))
        for i,q in enumerate(p):
            pair = [sample(reader,q) for reader in readers]
            baked = sum(lookup[xyz]*w for xyz,w in stencils[i])
            rows.append(dict(id=key,index=i,x=q[0],y=q[1],z=q[2],valid=int(scene.valid(q)),
                             reference=truth[i,0],old=old[i,0],adaptive=new[i,0],grid=pair[0],updated=pair[1],
                             lampGrid=baked,lampReceiver=flux[i],replaced=pair[1]-baked+flux[i]))
        for q,row in zip(p[::-1],reversed(rows[-len(p):])):
            np.testing.assert_equal([sample(reader,q) for reader in readers],[row["grid"],row["updated"]])
    write(args.output,rows)


if __name__=="__main__":
    main()
