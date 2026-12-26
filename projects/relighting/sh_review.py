"""08C spatial findings. Legacy and lightmaps are artistic context only."""
import base64
import csv
import gzip
import io
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from . import campaign_points as cp, campaign_bake as cb, campaign_measure as cm
from .campaign_points import ag, bg, cpu, digest, write

KINDS = ["regular","shift","opening","step","drop","route"]
FLAGS = ["ok","support","interpolation","design","source","fx"]
METRICS = ["dc","r","g","b","px","py","pz","nx","ny","nz"]
DARK = .01


def csv_bytes(rows, fields=None):
    f = io.StringIO(newline="")
    writer = csv.DictWriter(f, fieldnames=fields or list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return f.getvalue().encode("utf-8-sig")


def load_rows(dest):
    index = json.loads((dest/"audit.json").read_bytes())
    chunks = []
    for file, expected in sorted(index["chunks"].items()):
        path = dest/"chunks"/file
        if digest(path) != expected:
            raise ValueError("chunk hash mismatch "+file)
        with np.load(path) as arrays:
            chunks.append(dict(arrays))
    data = {k:np.concatenate([c[k] for c in chunks]) for k in chunks[0] if chunks[0][k].ndim}
    if len(data["points"]) != index["rows"] or not np.array_equal(
            data["points"], np.load(dest/"points.npz")["points"]):
        raise ValueError("incomplete "+dest.name)
    data.update(maxRepeat=max(float(c["maxRepeat"]) for c in chunks),
                seconds=sum(float(c["seconds"]) for c in chunks))
    return data


def fx_list(root, name):
    if (root/"instances.csv").exists():
        with (root/"catalog.csv").open(encoding="utf-8-sig") as f:
            lit = {r["effect"] for r in csv.DictReader(f) if r["direct"] or r["nested"]}
        with (root/"instances.csv").open(encoding="utf-8-sig") as f:
            return [dict(map=name, entity=r["entity"], fx=r["effect"], xyz=r["origin"])
                    for r in csv.DictReader(f)
                    if r["map"] == name and r["origin"] and r["effect"] in lit]
    # Archived runs predating the PK3 catalog.
    excluded = {"kor1":"env/small_fire", "kor2":"env/small_fire", "yavin2":"env/small_fire",
                "taspir2":"env/lava_flow2"}
    with (root/"effects.csv").open(encoding="utf-8-sig") as f:
        return [dict(map=name, entity=r["entity"], fx=r["fx"], xyz=r["origin"]) for r in csv.DictReader(f)
                if r["map"] == name and excluded.get(name) == r["fx"].lower().removesuffix(".efx")]


def nearest_fx(items, p):
    result = np.full(len(p), -1)
    if items:
        tree = cKDTree([np.fromstring(r["xyz"],sep=" ") for r in items])
        d, ix = tree.query(p)
        result[d <= 96] = [int(items[j]["entity"]) for j in ix[d <= 96]]
    return result


def quant(values):
    finite = values[np.isfinite(values)]
    return np.percentile(finite,[50,95,100]).round(7).tolist() if len(finite) else [None]*3


def classify(ref, fine, old, lm, fx):
    dc = ref[:,0]
    difference = abs(ref-fine)
    unsupported = ~np.isfinite(fine[:,0])
    interpolation = (difference > .025+.2*abs(ref)).any(1)
    context = (old[:,4] > 0) & (old[:,5] == 0)
    mismatch = context & (abs(dc-old[:,0]) > .05) & (np.maximum(dc,old[:,0]) >
                                                       2*np.maximum(DARK,np.minimum(dc,old[:,0])))
    source = (dc < .025) & context & (old[:,0] > .08) & (lm[:,0] > .08) & (lm[:,4] >= 6)
    flags = np.select([unsupported, interpolation, fx >= 0, source, mismatch],[1,2,5,4,3],0)
    return flags, np.column_stack([unsupported, interpolation, mismatch, source, fx>=0])


def jump_summary(name, labels, p, fields):
    rows = []
    for j in np.unique(labels[labels[:,0]==5,2]):
        idx = np.flatnonzero((labels[:,0]==5)&(labels[:,2]==j))
        ref = fields["ref"][idx,0]
        for k,m in fields.items():
            x = m[idx,0]
            d = np.diff(x)
            # Signed errors in a single step and a return toward the previous value.
            e = np.diff(x-ref)
            reversal = np.where(e[1:]*e[:-1] < 0, np.minimum(abs(e[1:]),abs(e[:-1])),0)
            ok = np.isfinite(x)
            row = dict(map=name, route=int(j), field=k, n=len(idx), valid=int(ok.sum()),
                       switches=int((ok[1:] != ok[:-1]).sum()), start=xyz(p[idx[0]]), end=xyz(p[idx[-1]]))
            for tag,values in (("forward",d),("reverse",np.diff(x[::-1])),
                               ("stepError",e),("returnError",reversal),
                               ("normal",np.max(abs(np.diff(m[idx,4:10],axis=0)),axis=1))):
                row.update({tag+s:v for s,v in zip(("50","95","Max"),quant(abs(values)))})
            row.update(up=int((e > .025).sum()), down=int((e < -.025).sum()),
                       spike=int((reversal > .025).sum()))
            rows.append(row)
    return rows


def summarize(name, data, fields, flags, tags):
    ref = fields["ref"]
    labels = data["labels"]
    rows = []
    for i in range(-1,6):
        mask = np.ones(len(labels),bool) if i < 0 else labels[:,0] == i
        if not mask.any():
            continue
        row = dict(map=name, sample="all" if i < 0 else KINDS[i], n=int(mask.sum()),
                   dark=int((ref[mask,0] < DARK).sum()), refined=int((data["level"][mask]>0).sum()),
                   legacyEmpty=int(((fields["old"][mask,0] == 0) | (data["legacy"][mask,3]==0)).sum()),
                   noLM=int((data["lm"][mask,3]==0).sum()))
        for j,k in enumerate(FLAGS[1:]):
            row[k] = int(tags[mask,j].sum())
            row[k+"Rate"] = round(float(tags[mask,j].mean()),7)
        for key in ("base","fine"):
            a = fields[key][mask]
            err = abs(a-ref[mask])
            valid = np.isfinite(a[:,0])
            row[key+"Valid"] = int(valid.sum())
            for metric,x in (("DC",err[:,0]),("RGB",err[:,1:4].max(1)),("N",err[:,4:10].max(1))):
                row.update({key+metric+q:v for q,v in zip(("50","95","Max"),quant(x))})
        both = mask & np.isfinite(fields["base"][:,0]) & np.isfinite(fields["fine"][:,0])
        delta = abs(fields["fine"][both,0]-ref[both,0])-abs(fields["base"][both,0]-ref[both,0])
        row.update(common=int(both.sum()), better=int((delta < -1e-6).sum()), worse=int((delta > 1e-6).sum()),
                   recovered=int((mask & ~np.isfinite(fields["base"][:,0]) &
                                  np.isfinite(fields["fine"][:,0])).sum()))
        rows.append(row)
    return rows


def xyz(p):
    return " ".join(f"{x:.3f}" for x in p)


def connected(scene, packet, p, step):
    # A 2D projection alone would merge different storeys. Scale z separately
    # and test every link against both solid brushes and the render geometry.
    if len(p) < 2:
        return np.zeros(len(p),int)
    edges = cKDTree(p/[step*1.1,step*1.1,64]).query_pairs(1,output_type="ndarray")
    a,b = (np.ascontiguousarray(p[col],float) for col in edges.T)
    if packet:
        blocked = np.empty(len(a),"u1")
        packet.call(len(a), *(v.ctypes.data for v in (a,b,*packet.tree,blocked)))
        _,t = scene.g.trace(a,bg.unit(b-a))
        valid = (blocked == 0) & (t >= np.linalg.norm(b-a,axis=1))
    else:
        valid = np.array([scene.visible(x,y) for x,y in zip(a,b)],bool)
    graph = coo_matrix((np.ones(valid.sum()),edges[valid].T),shape=(len(p),len(p)))
    return connected_components(graph,directed=False)[1]


def candidates(scene, points):
    sources = [s for s in scene.scene["sources"] if s["channels"]["objects"] and s["channels"]["direct"]]
    if not sources:
        return [("", "", 0.)]*len(points)
    centers = []
    for s in sources:
        e = s["emitter"]
        centers.append(e["center"] if "center" in e else np.add(e["start"],e["end"])*.5)
    tree = cKDTree(points)
    best = np.zeros(len(points))
    ids = [""]*len(points)
    for s,center in zip(sources,centers):
        e = s["emitter"]
        extra = np.linalg.norm(np.subtract(e["start"],center)) if "start" in e else np.linalg.norm(e.get("size",[0]))/2
        i = np.array(tree.query_ball_point(center, s["rangeWorld"]+extra),int)
        if not len(i):
            continue
        single = dict(scene.scene, sources=[s], environment=dict(directional=None,dome=None))
        value = bg.illuminate(scene.g,single,scene.cookies,points[i])[:,0]@ag.Y*.2820947918e-4
        for j,v in zip(i,value):
            if v > best[j]:
                best[j],ids[j] = v,s["id"]
    index = cKDTree(centers).query(points)[1]
    return [(ids[i],sources[j]["id"],round(float(best[i]),7)) for i,j in enumerate(index)]


def zones(name, scene, packet, step, data, fields, flags, fx, tags):
    p = data["points"]
    result = []
    zone = np.zeros(len(p),int)
    for flag in range(1,6):
        # Keep the art queue independent of grid failures. Never suggest a
        # lamp correction at an intentionally excluded FX.
        if flag == 3:
            membership = tags[:,2] & ~tags[:,3] & ~tags[:,4]
        elif flag == 4:
            membership = tags[:,3] & ~tags[:,4]
        elif flag == 5:
            membership = tags[:,4]
        else:
            membership = flags == flag
        idx = np.flatnonzero(membership)
        if not len(idx):
            continue
        labels = connected(scene,packet,p[idx],step)
        order = np.argsort(labels,kind="stable")
        for members in np.split(idx[order],np.flatnonzero(np.diff(labels[order]))+1):
            size = len(members)
            dc = fields["ref"][members,0]
            if flag == 2:
                severity = abs(fields["fine"][members]-fields["ref"][members]).max(1)
            elif flag in (3,4):
                severity = abs(dc-fields["old"][members,0])
            else:
                severity = dc
            rep = members[severity.argmax()]
            priority = 1 if flag in (1,2,4) and size >= 4 and severity.max() >= .08 else 2 if flag != 3 else 3
            point = p[rep]
            zone[members[flags[members]==flag]] = len(result)+1
            def value(key):
                v = fields[key][rep,0]
                return round(float(v),6) if np.isfinite(v) else None
            result.append(dict(map=name,zone=len(result)+1,kind=FLAGS[flag],priority=priority,
                               count=size,xyz=xyz(point),lo=xyz(p[members].min(0)),hi=xyz(p[members].max(0)),
                               score=round(float(severity.max()),6),base=value("base"),fine=value("fine"),
                               ref=value("ref"),old=value("old"),lm=value("lm"),fx=int(fx[rep]),
                               step=int([0,64,32,16,8][data["level"][rep]]) if data["level"][rep]>=0 else -1,
                               point=int(rep)))
    if result:
        sources = candidates(scene,p[[z["point"] for z in result]])
        for z,(direct,near,power) in zip(result,sources):
            z.update(directID=direct,nearestID=near,directDC=power)
    return result, zone


def preview(g, point):
    # Small geometric locator from the actual receiver; face the clearest azimuth.
    angle = np.arange(12)*np.pi/6
    dirs = np.stack([np.cos(angle),np.sin(angle),np.zeros_like(angle)],axis=1)
    _,length = g.trace(np.broadcast_to(point, dirs.shape), dirs)
    i = np.argmax(np.minimum(length, 1024))
    forward = dirs[i]
    x,y = np.meshgrid(np.linspace(-1,1,144),np.linspace(.53,-.72,90))
    rays = bg.unit(forward+np.outer(x.ravel(),np.cross(forward,[0,0,1]))+
                   np.outer(y.ravel(),[0,0,1]))
    hit, t = g.trace(np.broadcast_to(point,rays.shape),rays)
    depth = np.clip(np.nan_to_num(t,nan=2000),0,2000)
    c = (20+145*np.exp(-depth/500)*(.35+.65*abs(g.normal[hit,2]))).reshape(y.shape)
    edge = np.hypot(*np.gradient(np.log1p(depth.reshape(y.shape)))) > .12
    c[edge] = 230
    c[((hit < 0)|g.sky[hit]).reshape(y.shape)] = 12
    f = io.BytesIO()
    Image.fromarray(np.nan_to_num(c).astype("u1")).save(f,format="PNG")
    return int(i*30), base64.b64encode(f.getvalue()).decode()


def point_csv(dest,data,fields,flags,tags,fx,zone):
    names = ["x","y","z","kind","height","route","level","zone","category","fxEntity"]
    names.extend(FLAGS[1:]+["outlier","independent"])
    for key in ("base","fine","ref"):
        names.extend(key+"_"+m for m in METRICS)
    names.extend("old_"+m for m in ["dc","r","g","b","weight","style"])
    names.extend("lm_"+m for m in ["dc","r","g","b","count","nearest"])
    names.extend(["disk","dome","local","bounce","proxyOverlap"])
    names.extend(k+str(i) for i in range(5) for k in ("support","count","blocked","alpha"))
    table = np.column_stack([data["points"],data["labels"],data["level"],zone,flags,fx,tags,
                             data["outlier"],data["independent"],fields["base"],fields["fine"],fields["ref"],
                             fields["old"],fields["lm"],data["parts"],data["weights"].reshape(-1,20)])
    with gzip.GzipFile(str(dest/"positions.csv.gz"),"wb",compresslevel=2,mtime=0) as f:
        np.savetxt(f,table,delimiter=",",fmt="%.8g",header=",".join(names),comments="")


def review(payload):
    name,args,manifest = payload
    start = time.perf_counter()
    dest = args.output/name
    baked = cb.checked(dest,manifest)
    sample = json.loads((dest/"points.json").read_bytes())
    step = sample["identity"]["settings"]["step"]
    data = load_rows(dest)
    scene = ag.Scene(name,args.root,args.output/"maps",bg.bsp.archive_view(),None,manifest)
    packet = cm.Packet(scene,args.dll) if args.dll else None
    fields = dict(base=ag.metrics(data["grid"][:,0])[:,:10],fine=ag.metrics(data["grid"][:,1])[:,:10],
                  ref=ag.metrics(data["ref"])[:,:10])
    for key,source in (("old","legacy"),("lm","lm")):
        v = data[source]
        fields[key] = np.column_stack([v[:,:3]@ag.Y,v])
        fields[key][v[:,3]==0,:4] = np.nan
    p = data["points"]
    items = fx_list(args.root,name)
    fx = nearest_fx(items,p)
    flags,tags = classify(fields["ref"],fields["fine"],fields["old"],fields["lm"],fx)
    summary = summarize(name,data,fields,flags,tags)
    jumps = jump_summary(name,data["labels"],p,{k:fields[k] for k in ("ref","base","fine")})
    found, ids = zones(name,scene,packet,step,data,fields,flags,fx,tags)
    point_csv(dest,data,fields,flags,tags,fx,ids)
    found.sort(key=lambda z:(z["priority"],-z["count"],-z["score"],z["zone"]))
    cover = {}
    for k in FLAGS[1:]:
        for row in [z for z in found if z["kind"]==k][:3]:
            cover[row["zone"]] = preview(scene.g,p[row["point"]])
    # Store a compact floor plan with both layer and design discrepancies.
    mask = (data["labels"][:,0] == 0) & (data["labels"][:,1] == 24)
    plan = np.column_stack([p[mask].round(),flags[mask],tags[mask,2]]).astype(int).tolist()
    seconds = time.perf_counter()-start
    meta = dict(reportCode=digest(Path(__file__)),map=name,step=step,grid=xyz(baked["grid"]),baseNodes=baked["nodes"],
                fineNodes=baked["stats"][-1]["nodes"] if baked["stats"] else 0,
                state="SH1" if baked["settings"] else "unsupported-grid",
                columns=sample["counts"][0]["columns"],floors=sample["counts"][0]["clear"],
                shifted=sample["counts"][1]["clear"],rows=len(p),zones=len(found),
                replay=int((data["outlier"] | data["independent"]).sum()),
                independent=int(data["independent"].sum()),repeatMax=data["maxRepeat"],
                prepareS=round(sample["seconds"],2),bakeS=round(baked["seconds"],2),
                scanS=round(data["seconds"],2),reviewS=round(seconds,2),
                scene=sample["identity"]["scene"],bsp=sample["identity"]["bsp"],
                base=baked["files"]["grid.json"],adaptive=baked["files"].get("grid.sh1",""),
                points=sample["points"],csv=digest(dest/"positions.csv.gz"))
    write(dest/"review.json",cpu.encode(dict(meta=meta,summary=summary,routes=jumps,zones=found,
                                              fx=items,plan=plan,cover=cover)))
    return name, len(found), round(seconds,2)


if __name__ == "__main__":
    parser = cp.options()
    parser.add_argument("--dll",type=Path)
    cp.dispatch(review,parser.parse_args())
