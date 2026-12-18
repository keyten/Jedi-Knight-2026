"""Verify the collision envelope, matched trajectories and weight/energy accounting."""
import csv
import json
from pathlib import Path
import re
import numpy as np

from projects.relighting import bake_grid as bg
from projects.relighting.grid_positions import Space, open_segment

ROOT = Path("build/relighting/motion")


def clear(space, p, delta):
    # Default standing player hull. Shrink by the BSP trace epsilon to tolerate
    # contact with the floor and rounded log coordinates.
    center = p+[0,0,8]
    brushes = [(n,d-abs(n)@np.array([15.875,15.875,31.875]))
               for n,d in space.nearby(center,41+np.linalg.norm(delta))]
    return open_segment(brushes,delta)


def walk():
    files = bg.bsp.archive_view()
    logs = {}
    for path in sorted(ROOT.glob("walk??.csv")):
        with path.open() as f:
            logs[path.stem] = list(csv.DictReader(f))
    ref = logs["walk20"]
    assert len(logs)==6
    for case,rows in logs.items():
        assert len(rows)==len(ref)
        for a,b in zip(ref,rows):
            assert all(a[k]==b[k] for k in ("zone","frame","x","y","z"))
            if case[-2]!="0":
                rays = json.loads(b["rays"])
                assert abs(sum(r[-1] for r in rays)-1)<1e-5
                assert abs(sum(r[-1]*r[-2] for r in rays)-float(b["L2"]))<1e-6
        s = (ROOT/(case+".log")).read_text(errors="replace")
        assert set(re.findall(r"generation=(\d+) bsp=",s))==set("123456")
        assert s.count("noclip OFF")==4
    for m in ("t3_hevil","t3_stamp"):
        w = bg.bsp.Bsp(m,files)
        space = Space(bg.bsp.bsp_lumps(bg.bsp.read_member(files,"maps/"+m+".bsp")),w.shader_cflags)
        for i in range(2):
            rows = [r for r in ref if r["zone"]==m+str(i)]
            xyz = np.array([[float(r[k]) for k in "xyz"] for r in rows])
            axis = 0 if m=="t3_hevil" else 1
            x = xyz[:,axis]
            plane = 512 if axis==0 else (1088 if i else 0)
            assert x.min()<plane<x.max() and np.ptp(x[-8:])<.1
            assert len(set(r["key"] for r in rows))==1
            assert np.linalg.norm(np.diff(xyz,axis=0),axis=1).max()<8
            blocked = [j for j,(a,b) in enumerate(zip(xyz,xyz[1:])) if not clear(space,a,b-a)]
            print(m,i,"blocked",len(blocked),"/",len(x)-1,"at",blocked[:4])
    with (ROOT/"matched.csv").open("w",newline="") as f:
        fields = list(ref[0])+[case+suffix for case in logs for suffix in ("Key","Choice","Y")]
        out = csv.DictWriter(f,fieldnames=fields)
        out.writeheader()
        for j,r in enumerate(ref):
            row = dict(r)
            for case,v in logs.items():
                row.update({case+"Key":v[j]["key"],case+"Choice":v[j]["choice"],case+"Y":v[j]["Y"]})
            out.writerow(row)



def probes():
    """Match by relocated position because NumPy numbers the corner axes in reverse."""
    rows = []
    for part in (ROOT/"walk20.log").read_text(errors="replace").split("PROBE_")[1:]:
        zone = part.splitlines()[0].strip()
        m = zone[:-1]
        data = np.load(ROOT.parent/"grid05c"/(m+".npz"))
        probe = part.split("Grid probe")[0]
        pos = np.fromstring(re.search(r"GridStart \d+ \w+ 0 (.*)",probe)[1],sep=" ")
        n = int(data["receivers"])
        i = np.flatnonzero((data["points"][:n]==pos).all(1))[0]
        corners = n+data["lookup"][i]
        pilot = data["weights"][i]
        step = json.loads((ROOT/"maps"/m/"lighting/grid.json").read_bytes())["step"]
        frac = (pos/step)%1
        total = float(re.search(r"GridSum (\S+)",probe)[1])
        matched = 0.
        for ray in re.findall(r"GridRay (.*)",probe):
            mask,x,y,z,w,t,start,solid,entity,dc = map(float,ray.split())
            index = int(f"{int(mask):03b}"[::-1],2)
            original = np.prod(np.where(int(mask)&np.array([1,2,4]),frac,1-frac))
            assert abs(w-original)<1e-6
            old = pilot[index]
            prev = None
            if old:
                assert np.allclose(data["points"][corners[index]],[x,y,z])
                prev = data["v2"][corners[index],0]@np.array([.2126,.7152,.0722])*.282094792
                matched += old
            rows.append(dict(zone=zone,mask=int(mask),x=x,y=y,z=z,raw=w,fraction=t,
                             entity=int(entity),support=total,weight=w/total if t==1 and not(start or solid) else 0,
                             pilotWeight=old,dc=dc,pilotDC=prev))
        assert abs(matched-1)<1e-6
    with (ROOT/"probes.csv").open("w",newline="") as f:
        out = csv.DictWriter(f,fieldnames=rows[0])
        out.writeheader()
        out.writerows(rows)

if __name__=="__main__":
    walk()
    probes()
