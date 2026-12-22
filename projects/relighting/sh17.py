"""Isolated SH build from a pinned scene profile. Never mount an installed lighting archive."""
import argparse
import copy
import hashlib
import io
import shutil
import tempfile
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from contextlib import ExitStack
from unittest.mock import patch

import numpy as np
from PIL import Image

from . import adaptive_grid as ag, tube_surface, alpha_review, alpha_visibility
from .campaign_points import bg, cpu, digest
from . import campaign_points as cp, grid_boundary_bake as lower, grid_occlusion, object_campaign as od
from . import strip_policy, rect_grid, support_refine, object_spot_pair
from .motion_repair import bake_vertices


SOURCE = "97fbf5f1fa86707f89be8f0e5c6c7f83514a3c40f45d5693a86ef083dd046b3b"


PROFILES = {"rooms15": SOURCE, "rooms17": "373488dae6a6427af4b41497feb5ed08dce3a5a5f40c6598ef0ae3b540f6cb1c"}
KOR1 = "6f70c0e44ed63ab8f73a4739e2697d4ed500b1d75bc46697a2e797a05e918223"


class Resources(dict):
    def __init__(self, directory, stack):
        super().__init__()
        packs = [f"assets{i}" for i in range(4)]
        if directory:
            packs += [f"improv_1{i}_materials" for i in range(4)] + ["improv_30_content"]
        self.shader_cache = None
        self.archives = {}
        for stem in packs:
            path = (directory or bg.bsp.BASE)/(stem+".pk3")
            z = self.archives[path] = stack.enter_context(ZipFile(path))
            for key in z.namelist():
                name = key.replace(chr(92), "/").lower()
                if not name.endswith(".lightscene.json") and "/lighting/" not in name:
                    self[name] = path, key

    def read(self, name):
        path, key = self[name]
        return self.archives[path].read(key)


def prepare(source, root, files, profile="rooms15"):
    cpu.require(digest(source/"manifest.json") == PROFILES[profile])
    manifest = ag.verify(source, files)
    cpu.require(len(manifest) == 34)
    if profile == "rooms17":
        cpu.require(files["maps/kor1.bsp"][0].name == "assets0.pk3" and
                    bg.sha(files.read("maps/kor1.bsp")) == KOR1)
        for name, item in manifest.items():
            scene = bg.load_scene((source/"maps"/(name+".lightscene.json")).read_bytes())
            bg.check(scene)
            cpu.require(len(scene["sources"]) == item["sources"])
            for source_light in scene["sources"]:
                cookie = source_light["emitter"].get("cookie")
                if cookie:
                    with Image.open(io.BytesIO(files.read(cookie["path"].lower()))) as image:
                        image.verify()
    row = manifest["t1_fatal"]
    old = row["tubeTransport"]
    settings = tube_surface.settings(old["ids"], old["glass"])
    cpu.require(len(set(old["ids"])) == len(old["ids"]) == 35 and
                dict(old, code=settings["code"], baker=settings["baker"]) == settings)
    glass = old["glass"]
    image = files.read("textures/common/sglass2.png")
    cpu.require(glass["shader"]=="textures/common/glass_security_chain" and
                glass["shaderHash"]==bg.sha(files.read("shaders/common.shader")) and
                glass["textureHash"]==bg.sha(image))
    with Image.open(io.BytesIO(image)) as im:
        cpu.require(glass["transmission"] == float(1-np.asarray(im.getchannel("A")).mean()/255))
    g = bg.Geometry(bg.bsp.Bsp("t1_fatal", files), np.ones((32, 3)))
    tube_surface.configure(g, bg.load_scene((source/"maps/t1_fatal.lightscene.json").read_bytes()), settings)
    cpu.require(len(g.walls) == 35)
    row["tubeTransport"] = settings
    if (root/"manifest.json").exists():
        cpu.require((root/"manifest.json").read_bytes() == cpu.encode(manifest))
    (root/"maps").mkdir(parents=True, exist_ok=True)
    for name in manifest:
        path = Path("maps")/(name+".lightscene.json")
        raw = (source/path).read_bytes()
        cpu.require(bg.sha(raw) == manifest[name]["sha256"])
        (root/path).write_bytes(raw)
    (root/"manifest.json").write_bytes(cpu.encode(manifest))
    cpu.require(ag.verify(root, files) == manifest)
    print("verified 34 scenes, 35 tubes", digest(root/"manifest.json"), flush=True)
    return manifest


def receivers(world, g, space, scene, files):
    if world.name in ("vjun2", "hoth2", "t2_rancor"):
        return alpha_review.points(world, g, space, scene)
    masks = alpha_visibility.Masks(g, files, "point")
    ids = np.flatnonzero(masks.index[:-1] >= 0)
    rows = []
    for i in ids[np.linspace(0, len(ids)-1, min(len(ids), 96), dtype=int)]:
        for side in (-32, 32):
            p = g.tri[i].mean(0) + side*g.normal[i]
            if min(space.leaf(p)[:2]) >= 0 and all(d.max()>1 for _, d in space.nearby(p, 1)):
                rows.append(("mask", *p))
    cpu.require(len(rows) > 0)
    return rows


def excluded(world, g, points):
    # Diagnostic only. Count rays crossing an excluded triangle BEFORE the
    # current first blocker. Never feed that intersection back to transport.
    import copy
    w = copy.copy(world)
    w.shader_cflags = [0]*len(world.shader_cflags)
    w.shader_sflags = [0x200000 if not (c & bg.bsp.CONTENTS_TRANSLUCENT) or
                       f & bg.bsp.SURF_SKY else f for c, f in zip(world.shader_cflags, world.shader_sflags)]
    extra = bg.Geometry(w, np.ones((32, 3)))
    d = bg.sphere(2048)
    origins = np.repeat(points, len(d), axis=0)
    dirs = np.tile(d, (len(points), 1))
    hits, t = extra.trace(origins, dirs)
    _, stop = g.trace(origins, dirs)
    ids = hits[t < stop]
    counts = {}
    for lo, hi, shader in extra.faces.values():
        count = int(((ids >= lo) & (ids < hi)).sum())
        if count:
            counts[shader] = counts.get(shader, 0) + count
    return dict(rays=len(hits), crossings=len(ids), materials=counts)


def measure(name, root, out, files, manifest, strip_direct=False):
    import csv
    w = bg.bsp.Bsp(name, files)
    space = alpha_review.Space(bg.bsp.bsp_lumps(files.read("maps/"+name+".bsp")), w.shader_cflags)
    geom = bg.Geometry(w, np.ones((32, 3)))
    doc = bg.load_scene((root/"maps"/(name+".lightscene.json")).read_bytes())
    rows = receivers(w, geom, space, doc, files)
    p = np.array([r[1:] for r in rows])
    folder = out/name
    folder.mkdir(parents=True)
    if name == "vjun2":
        audit = excluded(w, geom, p)
        print(audit, flush=True)
        (folder/"excluded.json").write_bytes(cpu.encode(audit))
    for mode in ["opaque", "point"] + (["bilinear"] if name == "t2_rancor" else []):
        maps = folder/mode/"maps"
        with patch.object(bg, "ROOT", root/"maps"):
            generate = strip_policy.generate if strip_direct else bg.generate
            generate(name, files, relocate=True, output=maps, pilot_points=p,
                     alpha=None if mode=="opaque" else mode, transport=manifest[name].get("tubeTransport"))
        scene = ag.Scene(name, root, maps, files, None, manifest)
        values, stats = alpha_review.evaluate(scene.g, doc, scene.cookies, p, mode)
        if strip_direct:
            stats["rectIntegral"] = scene.strip_signature
        with (folder/(mode+".csv")).open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["receiver","x","y","z","direct","bounce","DC"])
            writer.writerows([*row, *v] for row, v in zip(rows, values))
        grid = maps/name/"lighting"
        stats.update(mean=values.mean(0).tolist(), grid=digest(grid/"grid.bin"), pos=digest(grid/"grid.pos"))
        (folder/(mode+".json")).write_bytes(cpu.encode(stats))
        cpu.require(stats["pos"] == digest(folder/"opaque/maps"/name/"lighting/grid.pos"))
        if name in ("vjun2", "hoth2"):
            cpu.require(stats["grid"] == digest(folder/"opaque/maps"/name/"lighting/grid.bin"))


def targets(w, space, doc):
    name = w.name
    if name in lower.PILOTS:
        return np.array(lower.PILOTS[name]).tolist()
    fixed = dict(kor1=[[-2016,2848,-2728],[-3052.75,2451.25,-2760]],
                 kor2=[[14035.25,1363.25,-3128],[14483.25,-492.75,-3108.75]],
                 t2_dpred=[[-1728,-2880,312]], t2_rancor=[[-1464,3346,1504],[-1464,3118,1504]])
    if name in fixed:
        return fixed[name]
    if name == "t1_fatal":
        e = next(s["emitter"] for s in doc["sources"] if s["emitter"]["kind"] == "tube")
        return [((np.array(e["start"])+e["end"])*.5+[0,0,-32]).tolist()]
    if name == "t3_rift":
        emitters = [s["emitter"] for s in doc["sources"] if s["emitter"]["kind"] == "rect"
                    and s["channels"]["objects"] and s["channels"]["direct"]]
        return [(np.array(e["center"])+np.array(e["direction"])*4).tolist() for e in emitters[:3]]
    if name == "t3_stamp":
        # Cover both lintel spots in addition to the SH regression points.
        return ag.PILOTS[name]+[[-7168,-4104,96],[-7252,-4036,156]]
    if name in ag.PILOTS:
        return ag.PILOTS[name]
    return cp.limit(cp.anchors(w, space), 5, 17).tolist()


def add_cells(scene, data, points, steps):
    origin, step, dims = scene.layout
    for h in steps:
        level = next(l for l in data["levels"] if l[0] == h)
        cells = set(map(tuple, level[1]))
        for point in points:
            q = np.clip(point, origin, origin+step*(dims-1))
            cells.add(support_refine.cell_key(scene, q, h))
        level[1] = sorted(cells)
        bake_vertices(scene, data, level[1], h)


def dependents(scene, name, folder, dest, data, pair=False):
    path = dest/"grid.sh1"
    path.write_bytes(ag.pack(data))
    layer = cpu.load(path, scene.identity, scene.layout, scene.coarse, bg.sha(cpu.encode(data["settings"])))
    cpu.require(layer is not None and layer[1])
    sha = json.loads(path.read_bytes())["sha256"]
    count, p, full = od.arrays(folder, json.loads((folder/"grid.json").read_bytes()), data)
    pairs = np.empty((len(p),2,9,3), "<f4")
    for index, key, direct in od.candidates(name, scene.scene):
        for start in range(0,len(p),8192):
            batch = slice(start,start+8192)
            pairs[batch,1] = bg.illuminate(scene.g,direct,scene.cookies,p[batch])[:,:9]
        if pairs[:,1].any():
            break
    else:
        raise ValueError("no lit OD02 source "+name)
    pairs[:,0] = full.reshape(-1,9,3)-pairs[:,1]
    error = abs(pairs.sum(1).reshape(-1,27)-full)
    cpu.require(np.all(error<=2e-5*(1+abs(pairs).sum(1).reshape(-1,27))))
    blob = od.encode_adaptive(scene.identity["base"],sha,key,index,count,pairs,budget=od.CAMPAIGN_LIMIT)
    (dest/"grid.od2").write_bytes(blob)
    if name in lower.PILOTS:
        deps = [digest(f/("grid."+ext)) for f,ext in
                [(folder,"json"),(dest,"sh1"),(folder,"oc1"),(dest,"od2")]]
        raw, _, _ = lower.bake(scene,lower.PILOTS[name],dict(index=index,key=key),deps)
        (dest/"grid.lb1").write_bytes(raw)
    if name == "t3_rift":
        rect_grid.emit(scene, folder, data, sha, dest, None)
    if pair:
        entries = []
        for idx, source, direct in od.candidates(name,scene.scene):
            if idx < 0 or scene.scene["sources"][idx]["emitter"]["kind"] != "spot":
                continue
            values = np.concatenate([bg.illuminate(scene.g,direct,scene.cookies,p[i:i+8192])[:,:9]
                                     for i in range(0,len(p),8192)]).astype("<f4")
            ids = np.flatnonzero(values.any((1,2)))
            if len(ids):
                rows = np.empty(len(ids),object_spot_pair.ROWS)
                rows["index"],rows["sh"] = ids,values[ids]
                entries.append((idx,source,rows))
                if len(entries)==2:
                    packet = object_spot_pair.encode(scene.identity["base"],sha,count,len(p)-count,entries)
                    (dest/"grid.od3").write_bytes(packet)
                    break
    print(name, dest.name, key, len(p), sha, flush=True)
    return scene.reader(layer)


def inventory(folder):
    return {p.relative_to(folder).as_posix():digest(p) for p in sorted(folder.rglob("grid.*"))}


def build(name, root, out, files, manifest, args):
    w = bg.bsp.Bsp(name,files)
    raw = files.read("maps/"+name+".bsp")
    space = alpha_review.Space(bg.bsp.bsp_lumps(raw),w.shader_cflags)
    doc = bg.load_scene((root/"maps"/(name+".lightscene.json")).read_bytes())
    probes = targets(w,space,doc)
    if args.profile == "rooms17" and name == "t2_rogue":
        probes = [[-1260.75,3347.25,772.75], *probes]
    cpu.require(len(probes)>0)
    out = out/("campaign" if args.full else "local")
    out.mkdir(exist_ok=True)
    final = out/name
    inputs = dict(manifest=digest(root/"manifest.json"), probes=np.asarray(probes).tolist(), alpha=args.alpha,
                  full=args.full, pilots=args.pilots, pair=args.spot_pair, game=bool(args.game_base),
                  code={p:digest(Path(__file__).with_name(p+".py")) for p in (
                      "sh17","bake_grid","tube_surface","alpha_visibility","adaptive_grid","adaptive_reader",
                      "campaign_points","grid_positions","grid_occlusion","grid_boundary_bake","object_campaign",
                      "object_direct_adaptive","object_spot_pair","support_refine","motion_repair","rect_grid",
                      "adaptive_sun","full_grid","export_lightscene")},
                  shaderParser=digest(Path(bg.bsp.__file__).parents[1]/"stock_lights/extract.py"),
                  bspReader=digest(Path(bg.bsp.__file__)))
    include_empty_styles = getattr(args, "include_empty_styles", False)
    if include_empty_styles:
        inputs["includeEmptyStyles"] = True
    if args.profile == "rooms17":
        inputs["source"] = PROFILES[args.profile]
        inputs["scene"] = manifest[name]["sha256"]
    if args.strip_direct:
        inputs["code"]["rect_integral"] = digest(Path(strip_policy.ri.__file__))
        inputs["rectIntegral"] = strip_policy.SIGNATURE
        inputs["code"]["strip_policy"] = digest(Path(strip_policy.__file__))
    if args.alpha:
        masks = alpha_visibility.Masks(bg.Geometry(w,np.ones((32,3))),files,args.alpha)
        inputs["mask"] = masks.signature
    inputs["resources"] = {k:[files[k][0].name,bg.sha(files.read(k))] for k in
                           ["maps/"+name+".bsp"]+[s["emitter"]["cookie"]["path"].lower()
                           for s in doc["sources"] if "cookie" in s["emitter"]]}
    if "tubeTransport" in manifest[name]:
        for key in ("shaders/common.shader","textures/common/sglass2.png"):
            inputs["resources"][key] = [files[key][0].name,bg.sha(files.read(key))]
    if args.restore:
        cpu.require(not final.exists())
        with tempfile.TemporaryDirectory(dir=out) as tmp, ZipFile(args.restore) as archive:
            stage = Path(tmp)/name
            stage.mkdir()
            cpu.require(archive.read("manifest.json") == (root/"manifest.json").read_bytes())
            receipt = archive.read("receipts/"+name+".json")
            # The published rooms15 ZIP attests the older producer's exact code.
            # Keep its original receipts when restoring it. Compare every other
            # input (including active masks, resource winners and run options).
            if (args.profile == "rooms15" and args.sha256 ==
                    "c0fc7dcefb23afe1b207a91d211b50b4ff1fb9ec064d751234f365db7c32a5f1"):
                old_code = json.loads(receipt)["inputs"]["code"]
                for module in ("sh17","adaptive_grid","object_campaign","rect_grid"):
                    inputs["code"][module] = old_code[module]
            (stage/"receipt.json").write_bytes(receipt)
            for rel in [name+".lightscene.json", *[name+"/lighting/"+k for k in json.loads(receipt)["files"]]]:
                target = (stage/"maps"/rel).resolve()
                cpu.require((stage/"maps").resolve() in target.parents)
                target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes(archive.read("maps/"+rel))
            verify(stage,name,inputs)
            stage.rename(final)
    if final.exists():
        verify(final, name, inputs)
        cached = ag.Scene(name, root, final/"maps", files, None, manifest,
                          include_empty_styles=include_empty_styles)
        cpu.require(cached.alpha_hash == inputs.get("mask"))
        print("verified cache", name)
        return final
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)/name
        maps = stage/"maps"
        folder = maps/name/"lighting"
        offsets = np.indices((3,3,3)).reshape(3,-1).T-1
        points = (np.array(probes)[:,None]+offsets*[64,64,128]).reshape(-1,3)
        with patch.object(bg,"ROOT",root/"maps"):
            generate = strip_policy.generate if args.strip_direct else bg.generate
            generate(name,files,relocate=True,output=maps,alpha=args.alpha,
                        transport=manifest[name].get("tubeTransport"), pilot_points=None if args.full else points,
                        include_empty_styles=include_empty_styles)
        scene = ag.Scene(name, root, maps, files, None, manifest, include_empty_styles=include_empty_styles)
        cpu.require(scene.alpha_hash == inputs.get("mask"))
        (folder/"grid.oc1").write_bytes(grid_occlusion.pack(scene.identity["bsp"],scene.g.tri))
        cfg = dict(depth=4,nodes=50000,memory=64<<20,sparseLevels=True,generator="rooms4-adaptive-1",
                   targets=np.floor(probes).astype(int).tolist(),radius=0,error=.025,disk=.25)
        if args.strip_direct:
            cfg["rectIntegral"] = strip_policy.SIGNATURE
        if args.full:
            from . import full_grid
            cfg["targets"], _, _ = full_grid.survey(name,scene,w,argparse.Namespace(samples=4096,targets=256))
            ag.build(scene,folder/"grid.sh1",cfg)
            data = json.loads((folder/"grid.sh1").read_bytes())
            data.pop("sha256")
        else:
            data = dict(version=1, inputs=scene.identity, settings=cfg, levels=[[h,[]] for h in (64,32,16,8)],
                        nodes=[],disk=scene.masks)
        if scene.alpha_hash:
            data["settings"]["alphaVisibility"] = scene.alpha_hash
        if hasattr(scene,"transport_hash"):
            data["settings"]["tubeTransport"] = scene.transport_hash
        if name == "t3_rift":
            data["settings"].update(depth=8,half=1,detail=1)
            data["levels"].extend([[h,[]] for h in (4,2,1,.5)])
            add_cells(scene,data,probes,[8,4,2,1,.5])
        elif not data["nodes"]:
            anchors = cp.anchors(w,space)
            seeds = anchors[:2] if name == "t2_dpred" and len(anchors) else probes
            add_cells(scene,data,seeds,[16])
        reader = dependents(scene,name,folder,folder,data,args.spot_pair)
        if args.pilots:
            if name == "t2_dpred":
                extra = copy.deepcopy(data)
                votes, counts = support_refine.candidate_votes(scene, reader, np.array(probes,float),64)
                result = support_refine.add_support(scene,extra,votes,counts,8<<20,cfg["nodes"])
                print(result)
                if result["cores"]:
                    dest = folder/"support"
                    dest.mkdir()
                    dependents(scene,name,folder,dest,extra,args.spot_pair)
            if name in ("academy1","t2_wedge"):
                extra = copy.deepcopy(data)
                accepted = [np.array(q) for q in probes if reader.sample(np.array(q)) is not None]
                cpu.require(accepted)
                block = [p+[x,0,0] for p in accepted for x in (-16,16)]
                add_cells(scene,extra,block,[16])
                dest = folder/"field"
                dest.mkdir()
                dependents(scene,name,folder,dest,extra)
                probes += [(p+[x,0,0]).tolist() for p in accepted for x in (-24,-16,-8,8,16,24)]
        receipt = dict(inputs=inputs, files=inventory(folder), scene=manifest[name]["sha256"], queries=probes)
        (stage/"receipt.json").write_bytes(cpu.encode(receipt))
        verify(stage,name,inputs)
        stage.rename(final)
    return final


def verify(stage,name,inputs):
    receipt = json.loads((stage/"receipt.json").read_bytes())
    folder = stage/"maps"/name/"lighting"
    cpu.require(receipt["inputs"] == inputs and receipt["files"] == inventory(folder))
    cpu.require({"grid.sh1","grid.od2","grid.oc1","grid.json","grid.bin","grid.rho","grid.pos"} <= receipt["files"].keys())
    cpu.require(receipt["scene"] == digest(stage/"maps"/(name+".lightscene.json")))
    cpu.require((folder/"grid.alpha.json").exists() == bool(inputs["alpha"]))
    if inputs["alpha"]:
        proof = json.loads((folder/"grid.alpha.json").read_bytes())
        cpu.require(proof["base"] == digest(folder/"grid.json") and
                    proof["signature"] == inputs["mask"] == alpha_visibility.digest(proof["inputs"]))
    if "scene" in inputs:
        cpu.require(receipt["scene"] == inputs["scene"])
    policy = strip_policy.signature(json.loads((folder/"grid.json").read_bytes()))
    cpu.require(policy == inputs.get("rectIntegral"))
    for layer in folder.rglob("grid.sh1"):
        data = json.loads(layer.read_bytes())
        sha = data.pop("sha256")
        cpu.require(data["settings"].get("rectIntegral") == policy)
        cpu.require(sha == bg.sha(cpu.encode(data)) and data["settings"].get("alphaVisibility")==inputs.get("mask"))
        cpu.require(data["inputs"]["base"] == digest(folder/"grid.json"))
        for ext, magic in ((".od2",b"OD02"),(".od3",b"OD03")):
            path = layer.with_suffix(ext)
            if ext==".od3" and not path.exists():
                continue
            packet = path.read_bytes()
            cpu.require(packet[:196]==magic+data["inputs"]["base"].encode()+sha.encode()+bg.sha(packet[196:]).encode())
        lb = layer.with_suffix(".lb1")
        if lb.exists():
            packet = lb.read_bytes()
            deps = [digest(f) for f in (folder/"grid.json",layer,folder/"grid.oc1",layer.with_suffix(".od2"))]
            cpu.require(packet[:324]==b"LB01"+("".join(deps)+bg.sha(packet[324:])).encode())
        rx = layer.with_suffix(".rx1")
        if rx.exists():
            rect_grid.decode(rx.read_bytes(),data["inputs"],sha,len(data["disk"])+len(data["nodes"]))


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def package(path, root, stages):
    def emit(archive, src, name):
        info = ZipInfo(name)
        info.compress_type = ZIP_DEFLATED
        with archive.open(info,"w",force_zip64=True) as target, src.open("rb") as stream:
            shutil.copyfileobj(stream,target)

    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        temp = Path(tmp)/path.name
        with ZipFile(temp,"x") as archive:
            emit(archive,root/"manifest.json","manifest.json")
            for stage in sorted(stages):
                emit(archive,stage/"receipt.json","receipts/"+stage.name+".json")
                for f in sorted((stage/"maps").rglob("*")):
                    if f.is_file():
                        emit(archive,f,f.relative_to(stage).as_posix())
        with ZipFile(temp) as archive:
            cpu.require(archive.testzip() is None)
        sha = file_hash(temp)
        if path.exists():
            cpu.require(file_hash(path)==sha)
        else:
            temp.rename(path)
        print(path,sha)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--strip-direct", action="store_true", help="10B near direct for aspect ratio >100")
    parser.add_argument("--profile", choices=PROFILES, default="rooms15")
    parser.add_argument("--game-base", type=Path)
    parser.add_argument("--measure", action="store_true")
    parser.add_argument("--alpha", choices=["point","bilinear"])
    parser.add_argument("--maps", nargs="+", default=[])
    parser.add_argument('--full',action='store_true')
    parser.add_argument('--pilots',action='store_true')
    parser.add_argument('--package',action='store_true')
    parser.add_argument("--restore",type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--spot-pair",action="store_true")
    parser.add_argument("--include-empty-styles", action="store_true")
    args = parser.parse_args()
    if args.strip_direct and args.profile != "rooms17":
        parser.error("--strip-direct requires --profile rooms17")
    if args.include_empty_styles and (args.measure or args.restore):
        parser.error("--include-empty-styles requires a new bake")
    if args.restore:
        cpu.require(not args.measure and file_hash(args.restore)==args.sha256)
    out = args.output.resolve()
    cpu.require(Path("build").resolve() in out.parents and args.source.resolve() not in [out,*out.parents])
    if args.game_base:
        cpu.require(args.game_base.resolve() not in [out,*out.parents])
    with ExitStack() as stack:
        files = Resources(args.game_base, stack)
        if args.profile != "rooms15":
            out = out/args.profile/("strip-v1" if args.strip_direct else "area4")
        if args.include_empty_styles:
            out /= "empty-styles"
        root = out/"input"
        manifest = prepare(args.source, root, files, args.profile)
        stages = []
        cpu.require(len(set(args.maps))==len(args.maps) and not (args.measure and args.package))
        for name in args.maps:
            cpu.require(name in manifest)
            if args.measure:
                measure(name, root, out/"measure", files, manifest, args.strip_direct)
            else:
                stages.append(build(name, root, out, files, manifest, args))
        if args.package:
            cpu.require(stages)
            path = out/("campaign.zip" if args.full else "local.zip")
            package(path,root,stages)


if __name__ == "__main__":
    main()
