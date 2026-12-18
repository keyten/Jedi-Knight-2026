"""Direct DC holdout experiment. No engine assets are generated."""
from functools import partial
from itertools import product
from unittest.mock import patch
import json
import time
import csv

import numpy as np
from projects.relighting import bake_grid as bg
from projects.relighting.grid_positions import Space, place, open_segment

ROOT = bg.ROOT.parents[1]/"motion"
XYZ = np.array(list(product(range(2), repeat=3)))
Y = np.array([.2126, .7152, .0722])*.282094792e-4


def main():
    files = bg.bsp.archive_view()
    name = "t3_hevil"
    raw = bg.bsp.read_member(files, "maps/"+name+".bsp")
    scene = json.loads((ROOT/"maps/t3_hevil.lightscene.json").read_bytes())
    assert scene["bspSha256"] == bg.sha(raw)
    world = bg.bsp.Bsp(name, files)
    lumps = bg.bsp.bsp_lumps(raw)
    space = Space(lumps,world.shader_cflags)
    g = bg.Geometry(world, np.full((32,3),.25))
    step = np.array(world.worldspawn["gridsize"].split(),float)
    origin = np.ceil(world.models[0]["mins"]/step)*step
    dims = (np.floor(world.models[0]["maxs"]/step)-origin/step+1).astype(int)
    styles = np.frombuffer(lumps[15],"u1").reshape(-1,30)[np.frombuffer(lumps[17],"<u2"),24:28]
    disk = dict(scene,sources=[],environment=dict(scene["environment"],dome=None))

    def light(p):
        return np.column_stack([bg.illuminate(g,s,{},p)[:,0]@Y for s in (scene,disk)])

    def interpolate(p, spacing):
        start = time.perf_counter()
        x = (p-origin)/spacing
        corners = np.floor(x).astype(int)[:,None]+XYZ
        nodes,inv = np.unique(corners.reshape(-1,3),axis=0,return_inverse=True)
        inv = inv.reshape(-1,8)
        q = origin+nodes*spacing
        keep,delta = place(space,g,q)
        regular = ((q-origin)%step == 0).all(1)
        ids = np.ravel_multi_index(((q[regular]-origin)/step).astype(int).T[::-1],dims[::-1])
        keep[regular] &= (styles[ids] == [0,255,255,255]).all(1)
        q += delta["delta"]
        a = np.zeros((len(q),2))
        a[keep] = light(q[keep])
        w = np.prod(1-abs(corners-x[:,None]),axis=2)*keep[inv]
        d = q[inv]-p[:,None]
        _,t = g.trace(np.repeat(p,8,axis=0),bg.unit(d.reshape(-1,3)))
        w *= t.reshape(-1,8) >= np.linalg.norm(d,axis=2)-.01
        # Test convex brushes too. Triangle-only rays miss the partition upstairs.
        for i in range(len(p)):
            brushes = list(space.nearby(p[i],np.linalg.norm(spacing)+2))
            for j in np.flatnonzero(w[i]):
                if not open_segment(brushes,d[i,j]):
                    w[i,j] = 0
        support = w.sum(1)
        value = np.einsum("ij,ijk->ik",w,a[inv])/np.maximum(support[:,None],1e-12)
        value[support < .25] = np.nan
        print(spacing, "valid/total",keep.sum(),len(q),"seconds",round(time.perf_counter()-start,2),flush=True)
        return value,support

    rows = []
    for zone,pos in enumerate(([512,-704,-758],[512,448,1802])):
        base = origin+np.floor((pos-origin)/step)*step
        # Both sides of the X face. No holdout is an edge midpoint or center.
        points = [("target",pos)]
        for b in (base,base-[step[0],0,0]):
            for u in product((0,.5,1),repeat=3):
                if u.count(.5) in (1,3):
                    points.append(("train",b+step*u))
            for u in product((.07,.31,.61,.93),repeat=3):
                points.append(("hold",b+step*u))
            for u,v in product((.17,.43,.79),repeat=2):
                for axis in range(3):
                    for edge in (.0001,.9999):
                        if axis==0 and (edge<.5)==(b[0]==base[0]):
                            continue
                        points.append(("seam",b+step*np.insert([u,v],axis,edge)))
        valid = [(k,p) for k,p in points if min(space.leaf(p)[:2])>=0 and
                 all(d.max()>.125 for _,d in space.nearby(p,1))]
        p = np.array([v for _,v in valid],float)
        truth = light(p)
        estimates = [interpolate(p,np.where(step==256,h,step)) for h in (256,128,64)]
        train = np.array([k=="train" for k,_ in valid])
        coarse = estimates[0][0]
        # Pick by direct residual alone, never by support count or holdout brightness.
        for sign in (1,-1):
            sel = train & ((p[:,0]-base[0])*sign>=0)
            residual = abs(truth[sel,0]-coarse[sel,0])
            print("train",zone,sign,len(residual),np.nanmax(residual),flush=True)
            assert np.nanmax(residual)>.05
        for i,(kind,q) in enumerate(valid):
            v = np.array(q)-pos
            hidden = not open_segment(list(space.nearby(np.array(pos),np.linalg.norm(v)+1)),v)
            row = dict(zone=zone,kind=kind,x=q[0],y=q[1],z=q[2],occluded=int(hidden),
                       direct=truth[i,0],sun=truth[i,1])
            for h,(a,w) in zip((256,128,64),estimates):
                row.update({f"direct{h}":a[i,0],f"sun{h}":a[i,1],f"support{h}":w[i]})
            local = (q-base)/step
            margin = min(1-abs(local[0]),local[1],1-local[1],local[2],1-local[2])
            t = np.clip(margin*4,0,1)
            row["fade"] = t*t*(3-2*t)
            for h in (128,64):
                fine = row[f"direct{h}"]
                row[f"blend{h}"] = row["direct256"]+row["fade"]*(fine-row["direct256"])
            rows.append(row)
    with (ROOT/"refined.csv").open("w",newline="") as f:
        out = csv.DictWriter(f,fieldnames=rows[0])
        out.writeheader()
        out.writerows(rows)


if __name__ == "__main__":
    with patch.object(bg,"samples",partial(bg.samples,rect_steps=8)):
        main()
