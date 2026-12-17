"""Paired SP diagnostic captures and guarded journal replay for reviewed maps."""
import numpy as np
from .pipeline import Bsp, load, save, to_ltc, compose, export

def game(F,CHECK,label,version,limit=None,exposure="auto",dome=None,compact=False,small=False):
    name = F.name
    from . import capture as cap
    views = load(F/"survey/index.json")["views"]
    cap.WORK = F/"captures"
    cap.PILOT = {name:[list(map(int,views[i-1]["pose"])) for i in CHECK]}
    folder = cap.WORK/name
    doc = load(F/version/f"{name}.lighting.json")
    save(folder/f"{name}.lighting.json",doc)
    save(folder/f"{name}.arealights.json",dict(lights=[x for l in doc["lights"] if (x:=to_ltc(l))]))
    def capture():
        cap.capture([name],label,True,["lightmap","vertex","grid"],exposure=exposure,settle=32 if small else 100,small=small,
                    ltc_limit=int(limit) if limit is not None else None,dome=dome)
    if not compact:
        return capture()
    from tempfile import TemporaryDirectory
    from pathlib import Path
    import shutil
    root = cap.WORK
    sub = Path("runs")/label/"home/base"
    if not label.isalnum() or (root/sub).exists():
        raise ValueError("Use a fresh alphanumeric capture label")
    with TemporaryDirectory(dir=root) as tmp:
        cap.WORK = Path(tmp)
        try:
            (cap.WORK/name).mkdir()
            for suffix in ("lighting","arealights"):
                shutil.copy2(folder/f"{name}.{suffix}.json",cap.WORK/name)
            capture()
            (root/sub/"maps").mkdir(parents=True)
            for file in ("qconsole.log",f"maps/{name}.arealights.json"):
                shutil.copy2(cap.WORK/sub/file,root/sub/file)
            for path in (cap.WORK/name).glob(label+"-*"):
                shutil.copy2(path,folder/path.name)
        finally:
            cap.WORK = root


def game_sheet(F,CHECK,labels,result="route"):
    name = F.name
    from PIL import Image, ImageDraw
    sheet = Image.new("RGB",(680,len(CHECK)*198),"#0d1620")
    draw = ImageDraw.Draw(sheet)
    views = load(F/"survey/index.json")["views"]
    for col,(label,version) in enumerate(zip(labels,["reference",result],strict=True)):
        home = F/"captures/runs"/label/"home/base"
        actual = load(home/f"maps/{name}.arealights.json")["lights"]
        lights = load(F/version/f"{name}.lighting.json")["lights"]
        log = (home/"qconsole.log").read_text(errors="replace")
        if ([x["name"] for x in actual]!=[l["id"] for l in lights if to_ltc(l)]
            or f"{len(actual)} lights, r_ltcAreaLights active" not in log):
            raise ValueError(label)
        for row,i in enumerate(CHECK):
            path = F/f"captures/{name}"/f"{label}-{row}.tga"
            if load(path.with_suffix(".json"))["camera"]!=views[i-1]["pose"]:
                raise ValueError(i)
            x,y = col*340,row*198
            draw.text((x+5,y),f"{i:03}   {version}   /   {len(actual)} LTC",fill="white")
            with Image.open(path) as im:
                sheet.paste(im.resize((320,180)),(x+5,y+16))
    sheet.save(F/"game.png")


def accept(F,result="route"):
    name = F.name
    from pathlib import Path
    from .pipeline import digest
    path = F/result/f"{name}.lighting.json"
    doc = load(path)
    edits = load(F/result/"edits.json")
    if compose(load(F/"inventory.json"),edits)!=doc:
        raise ValueError("Stale journal")
    for version in ["reference",result]:
        index = load(F/version/"index.json")
        if index["lightingHash"]!=digest((F/version/path.name).read_bytes()):
            raise ValueError("Stale images")
        rows = index["views"]
        if [(v["id"],v["pose"]) for v in rows]!=[(v["id"],v["pose"]) for v in load(F/"survey/index.json")["views"]]:
            raise ValueError("Incomplete survey")
        for j in [0,-1]:
            values = np.array([v["illumination"][j]["dark"] for v in rows])
            print(version,j,len(rows),values.mean(),sum(values>.5),values.max(),rows[values.argmax()]["id"])
    folder = Path(__file__).parent/"maps"
    if (load(F/"edits.json") not in ([],edits) or load(F/path.name) not in (doc,load(F/"before"/path.name))
        or load(folder/path.name) not in (None,doc) or load(folder/f"{name}.edits.json") not in (None,edits)):
        raise ValueError("Local edits in the way")
    save(F/"edits.json",edits)
    if export(name)!=doc:
        raise ValueError("Replay failed")
    save(folder/path.name,doc)
    save(folder/f"{name}.edits.json",edits)


def modes(F,CHECK,labels):
    from PIL import Image, ImageDraw
    folder = F/"captures"/F.name
    expected = load(F/"reviewed"/f"{F.name}.arealights.json")
    controls = [(False,"gameplay"),(True,"gameplay"),(True,"old")]
    sheet = Image.new("RGB",(984,198*len(CHECK)),"#101720")
    draw = ImageDraw.Draw(sheet)
    rows = [dict(view=i,readings=[]) for i in CHECK]
    views = load(F/"survey/index.json")["views"]
    for col,(label,(sky,meter)) in enumerate(zip(labels,controls,strict=True)):
        home = F/"captures/runs"/label/"home/base"
        if load(home/"maps"/f"{F.name}.arealights.json")!=expected:
            raise ValueError("Mismatched lights in "+label)
        log = (home/"qconsole.log").read_text(errors="replace")
        if f"sky diffuse: ready; overcast; source maps/{F.name}.skydiffuse.json; mode {int(sky)}," not in log:
            raise ValueError("Wrong sky mode in "+label)
        for j,i in enumerate(CHECK):
            path = folder/f"{label}-{j}.tga"
            info = load(path.with_suffix(".json"))
            m = info["meter"]
            if info["camera"]!=views[i-1]["pose"] or m["meter"]!=meter or info["dome"]!=sky:
                raise ValueError(path)
            with Image.open(path) as src:
                rgb = src.convert("RGB")
                y = np.asarray(rgb)@[.2126,.7152,.0722]
                rows[j]["readings"].append(dict(sky=sky,meter=m,median=float(np.median(y)),
                                               black=float((y<12).mean())))
                x,y0 = col*328,j*198
                draw.text((x+4,y0),f"{i:03}   sky {int(sky)}   {meter}   gain {float(m['gain']):+.2f}",fill="white")
                sheet.paste(rgb.resize((320,180)),(x+4,y0+16))
    sheet.save(F/"modes.png")
    save(F/"modes.json",rows)
    for r in rows:
        print(r["view"],[(round(a["median"],1),a["meter"]["gain"],a["meter"]["bound"]) for a in r["readings"]])


def run(F,CHECK,design,args,sky_samples=256,compact=False,small=False):
    if not args:
        design()
    elif args[0]=="game":
        game(F,CHECK,args[1],args[2],exposure="auto" if "old" in args else "gameplay",
                          dome="no-sky" not in args,compact=compact,small=small)
    elif args[0]=="sheet":
        game_sheet(F,CHECK,args[1:],"reviewed")
    elif args[0]=="modes":
        modes(F,CHECK,args[1:])
    elif args[0]=="accept":
        accept(F,"reviewed")
    elif args[0]=="floor":
        from .rift import floor_check
        floor_check(Bsp(F.name),args[1:] or ["reference","reviewed"],F,sky_samples)
    elif args[0]=="scan":
        from .art_review import scan
        for version in args[1:] or ["reference","reviewed"]:
            scan(F.name,48,2,2,version,F/version/f"{F.name}.lighting.json")
    elif args[0]=="detail":
        from .art_review import scan
        scan(F.name,128,3,2,"detail",F/"reviewed"/f"{F.name}.lighting.json",CHECK,sky_samples=96)
    else:
        raise SystemExit("Use scan, detail, floor, game, modes, sheet or accept.")
