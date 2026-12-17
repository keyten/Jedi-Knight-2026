"""Stock Hoth 2. Camera pass only, never invoke a baker."""
import sys
import numpy as np
from tools.rend2.relight_probe.bspdata import in_opaque_brush
from .pipeline import WORK, Bsp, load, save, compose, export, lamp, center, read_member, to_ltc
from .review import Scene

F = WORK/"hoth2"
SKY = dict(sky=dict(state="overcast",dome=[.23,.29,.41],sun=None,provisional=True),reason="Diffuse snow sky, no shader sun.")
# Survey anchor, flux. Approximate diffuse transmission through snowy roofs.
ICE = {13:21,29:57,49:75,51:44,53:84,69:126,71:64,73:48,83:65,
       81:36,95:44,103:30,105:42,109:34,123:26}


def design(b,scene):
    edits = load(F/"panels/edits.json")+[SKY]
    for l in load(F/"panels/hoth2.lighting.json")["lights"]:
        x,y,z = center(l["geometry"])
        material = l["owner"].get("shader","")
        if material=="textures/hoth/light_01b" and x>5800 and y<-5400 and z>1200:
            edits.append(dict(id=l["id"],set=dict(flux=45 if z<1260 else 30),
                              reason="Paired fixtures share a pool. Limit haze around the central lift."))
        if material=="textures/hoth/lights_tube" and z>1450:
            edits.append(dict(id=l["id"],set=dict(flux=round(l["flux"]*.72,3)),
                              reason="Reduce overlapping banks over the ion controls."))
        model = l["owner"].get("model","").split("/")[-1]
        tune = {"light_wall.md3":(7,[1,.76,.51]),"heater_coil.md3":(2.4,[1,.205,.038]),
                "floorlight.md3":(3.2,[1,.86,.65])}.get(model)
        if tune:
            edits.append(dict(id=l["id"],set=dict(flux=tune[0],color=tune[1]),
                              reason="Warm practical against blue-white overheads and snow."))
    views = {int(v["id"]):v for v in load(F/"survey/index.json")["views"]}
    p = np.array([views[i]["pose"][:3] for i in ICE])
    pts,n,valid,ids,t = scene.surface(p,np.tile([0.,0.,1.],(len(p),1)))
    for i,q,d,ok,s in zip(ICE,pts,n,valid,ids):
        if not ok or d[2]>-.5:
            raise ValueError(i)
        key = f"ice-{i:03}"
        geom = dict(type="rect",center=q+[0,0,-36],direction=[0,0,-1],right=[1,0,0],
                    size=[184,108] if i>=81 and i!=83 else [248,146])
        owner = dict(roofSurface=int(s),anchor=q,range=1350)
        obj = lamp(key,"manual",geom,[.35,.67,1] if i%4==1 else [.53,.8,1],ICE[i],owner,"fill")
        edits.append(dict(id=key,add=obj,reason="Sky transmission proxy at ice roof."))
    doc = compose(load(F/"inventory.json"),edits)
    raw = read_member(b._files,"maps/hoth2.bsp")
    blocked = in_opaque_brush(raw,b.shader_cflags,np.array([center(l["geometry"]) for l in doc["lights"]]))
    print("blocked",[l["id"] for l,bad in zip(doc["lights"],blocked) if bad])
    save(F/"route/edits.json",edits)
    save(F/"route/hoth2.lighting.json",doc)
    save(F/"route/hoth2.arealights.json",dict(lights=[x for l in doc["lights"] if (x:=to_ltc(l))]))


CHECK = [49,71,105,231,239,269,271,1]


def game(label,version):
    from . import route_checks
    route_checks.game(F,CHECK,label,version)


def reference():
    # Freeze the automatic pass as it was before reviewing the Imperial trim.
    from .panels import propose, RULES
    b = Bsp("hoth2")
    rules = load(RULES)
    rules.pop("textures/imperial/light_prison")
    inv = load(F/"inventory.json")
    base = compose(inv,[])["lights"]
    lamps,_ = propose(b,read_member(b._files,"maps/hoth2.bsp"),load(F/"ltc.json")["lights"],
                      [l for l in base if l["source"]=="model"],rules)
    edits = [dict(id=l["id"],active=False,reason="Replaced by grouped world fixtures.")
             for l in base if l["source"]=="shader" and l["owner"]["shader"] in rules]
    edits.extend(dict(id=l["id"],add=l,reason="Static fixture from BSP material profile.") for l in lamps)
    save(F/"reference/edits.json",edits+[SKY])
    save(F/"reference/hoth2.lighting.json",compose(inv,edits+[SKY]))


def game_sheet(labels):
    from . import route_checks
    route_checks.game_sheet(F,CHECK,labels)


def accept():
    from . import route_checks
    route_checks.accept(F)


if __name__=="__main__":
    if sys.argv[1:2]==["sheet"]:
        game_sheet(sys.argv[2:])
        sys.exit()
    if sys.argv[1:2]==["accept"]:
        accept()
        sys.exit()
    if sys.argv[1:2]==["game"]:
        game(*sys.argv[2:])
        sys.exit()
    if sys.argv[1:2]==["scan"]:
        from .art_review import scan
        for label in sys.argv[2:] or ["reference","route"]:
            scan("hoth2",48,2,2,label,F/label/"hoth2.lighting.json")
        sys.exit()
    from .rift import floor_check
    reference()
    b = Bsp("hoth2")
    design(b,Scene(b))
    floor_check(b,["reference","route"],F)
