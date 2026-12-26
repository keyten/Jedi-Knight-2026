"""Finalize and verify the isolated rooms8/tube11 campaign, without installing it."""
import csv
import hashlib
import json
import zipfile
from .rooms8_campaign import WORK,ROOT,BASE,ag,bg,cpu,digest,object_package,write
from .rooms8_interiors import FINAL,LAYERS,SPLIT,rect_grid,audit


def publish():
    files=bg.bsp.archive_view()
    manifest=ag.verify(ROOT,files)
    cpu.require(len(manifest)==34 and (WORK/"full/campaign.json").exists())
    rows=[]
    target=WORK/"rooms8-tube11-interiors.zip"
    temp=target.with_suffix(".partial")
    with zipfile.ZipFile(WORK/"oc01.zip") as oc,zipfile.ZipFile(temp,"w",zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        proof=json.loads(oc.read("receipts/occlusion.json"))
        cpu.require(proof["manifest"]==digest(ROOT/"manifest.json"))
        z.writestr("receipts/occlusion.json",oc.read("receipts/occlusion.json"))
        z.write(ROOT/"manifest.json","manifest.json")
        for name in sorted(manifest):
            row=object_package.verify(name,ROOT,LAYERS,SPLIT,manifest)
            r="receipts/"+name+"/"
            rel="maps/"+name+"/lighting/"
            layer=json.loads((LAYERS/rel/"grid.sh1").read_bytes())
            cfg=layer["settings"]
            cpu.require(cfg["interiors"]==2)
            raw=oc.read(rel+"grid.oc1")
            geom=proof["maps"][name]
            cpu.require(cpu.sha(raw)==geom["sha256"] and all(geom[k]==layer["inputs"][k] for k in ("bsp","scene")))
            z.writestr(rel+"grid.oc1",raw)
            scene="maps/"+name+".lightscene.json"
            z.write(LAYERS/scene,scene)
            for ext in ("json","rho","bin","pos","sh1"):
                z.write(LAYERS/(rel+"grid."+ext),rel+"grid."+ext)
            z.write(SPLIT/name/"grid.od2",rel+"grid.od2")
            for base,f in [(SPLIT,"od.json"),(LAYERS,"full.json"),(LAYERS,"full-base.json"),(BASE/"physical","coverage.json")]:
                z.write(base/name/f,r+f)
            if "tubeTransport" in manifest[name]:
                receipt=LAYERS/rel/"grid.transport.json"
                transport=manifest[name]["tubeTransport"]
                cpu.require(json.loads(receipt.read_bytes())==dict(base=layer["inputs"]["base"],transport=transport)
                            and cfg["tubeTransport"]==cpu.sha(cpu.encode(transport)))
                z.write(receipt,r+receipt.name)
            rx=""
            if name=="t3_rift":
                folder=FINAL/"rect"/name
                data=(folder/"grid.rx1").read_bytes()
                rect_grid.decode(data,layer["inputs"],layer["sha256"],row["base"]+row["extra"])
                rx=cpu.sha(data)
                cpu.require(rx==json.loads((folder/"rect.json").read_bytes())["sha256"])
                z.writestr(rel+"grid.rx1",data)
                z.write(folder/"rect.json",r+"rect.json")
            row.update(scene=manifest[name]["sha256"],bsp=geom["bsp"],occlusion=geom["sha256"],rectangle=rx,
                       depth=cfg["depth"],blocks=cfg["interiorBlocks"],eligible=cfg["interiorCandidates"])
            rows.append(row)
            print("checked",name,row["extra"],flush=True)
        write(FINAL/"campaign.json",cpu.encode(dict(scope="rooms8-tube11-interiors",manifest=digest(ROOT/"manifest.json"),
                                                   maps={r["map"]:r for r in rows})))
        with (FINAL/"campaign.csv").open("w",newline="") as f:
            w=csv.DictWriter(f,fieldnames=sorted(set().union(*(r.keys() for r in rows))))
            w.writeheader()
            w.writerows(rows)
        for f in ("campaign.json","campaign.csv","controls.csv"):
            z.write(FINAL/f,"receipts/"+f)
    with zipfile.ZipFile(temp) as z:
        cpu.require(len(rows)==34 and len(set(z.namelist()))==len(z.namelist()) and z.testzip() is None)
        cpu.require(len([k for k in z.namelist() if k.startswith("maps/")])==34*8+1)
    temp.replace(target)
    with target.open("rb") as f:
        sha=hashlib.file_digest(f,"sha256").hexdigest()
    target.with_suffix(".sha256").write_text(sha+"  "+target.name+"\n")
    print(target,target.stat().st_size,sha,flush=True)


if __name__=="__main__":
    audit.BASE=FINAL
    audit.main()
    publish()
