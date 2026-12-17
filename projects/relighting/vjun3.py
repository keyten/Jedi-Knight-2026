"""Vjun 3. Authored changes against the inherited Vjun 2 library."""
import sys
import numpy as np
from tools.rend2.relight_probe.bspdata import in_opaque_brush
from .pipeline import WORK, Bsp, load, save, compose, lamp, center, read_member, to_ltc, unit
from . import route_checks

F = WORK/"vjun3"
SKY = dict(sky=dict(state="overcast",dome=[.29,.207,.135],sun=None,provisional=True),reason="Vjun cloud deck through exterior openings, no direct sun.")
CHECK = [161,64,12,19,35,52,103,136]
NEW = set(["models/map_objects/imperial/archway_lights","textures/impdetention/lpanel6tuw","textures/vjun/redgrate_light","textures/vjun/redlight_strip","textures/vjun/redlight_vjun","textures/vjun/wall_saberroom","textures/vjun/wall9","textures/vjun/vader_floor2"])
POWER = {'ceiling_light.md3':28,'block_light_wall.md3':10,'block_light_ceiling.md3':16,'lamp.md3':2,'light.md3':16,'imp_light.md3':24}


def ensure_start():
    path = F/"survey/index.json"
    survey = load(path)
    if survey["bspHash"] != load(F/"inventory.json")["meta"]["bspHash"]:
        raise ValueError("Stale survey")
    views = survey["views"]
    pose = [-8218,-494,1276,180,0]
    if len(views)==160:
        zone = next(k for k,z in load(F/"coverage.json").items() if 568 in z["waypoints"])
        views.append(dict(id="161",pose=pose,waypoint=568,zone=zone))
        save(path,survey)
    elif len(views)!=161 or views[-1]["pose"]!=pose:
        raise ValueError("Check the Vjun 3 entry camera")


def design():
    ensure_start()
    b = Bsp("vjun3")
    inv = load(F/"inventory.json")
    edits = load(F/"panels/edits.json")+[SKY]
    base = [e for e in edits if "add" not in e or e["add"]["owner"]["shader"] not in NEW]
    save(F/"reference/edits.json",base)
    save(F/"reference/vjun3.lighting.json",compose(inv,base))
    for l in compose(inv,edits)["lights"]:
        g = l["geometry"]
        x,y,z = center(g)
        owner = l["owner"]
        key = owner.get("shader",owner.get("model")).split("/")[-1]
        def tune(value,why,**extra):
            edits.append(dict(id=l["id"],set=dict(flux=round(float(value),4),**extra),reason=why))
        power = l["flux"]
        if l["source"]=="model":
            tune(POWER[key],"White work lamps and cooler ceiling pools above the red trim.")
        elif owner["surface"] in (8384,8385,8403,8404):
            tune(23,"Fan the four high white lamps toward the edges of the raised floor.",
                 geometry=dict(g,direction=unit([g["direction"][0]*.28,0,-1])))
        elif owner["surface"] in (7887,7913,7883,7905):
            # Aim the existing low marker toward the turn, keeping the emitter on its face.
            target = [-10316,228,3736] if y>=0 else [-10308,-772,3736]
            aim = unit(np.subtract(target,center(g))*[1,1,0])
            tune(19,"Let paired red lamps meet at the vent corners.",color=[1,.18,.065],
                 geometry=dict(g,direction=aim,right=np.cross(aim,[0,0,1])))
        elif key=="redlight_vjun" and z>3700:
            tune(power*2.05,"Keep the gallery edge legible below the windows.",color=[1,.15,.055])
        elif key=="light_strip" and z<2300:
            tune(power*.78,"Keep long runs of amber trim secondary to the white work lights.")
        elif key=="light_vjun" and z>4000 and y<-1800:
            tune(power*1.45,"Cool overhead pools in the high hall.")
    # Keep the pipe's static spill separate from the animated discharge and steam.
    pipe = b.entities[232]["keys"]
    if not pipe["model"].endswith("electric_pipe_horizontal.md3"):
        raise ValueError("Wrong pipe anchor")
    origin = np.array(pipe["origin"].split(),float)
    g = dict(type="line",start=origin+[-15,44,-8],end=origin+[36,44,-8],radius=6)
    obj = lamp("service-pipe","manual",g,[.49,1,.81],5.6,
               dict(entity=232,model=pipe["model"],origin=origin,range=340),"fill")
    edits.append(dict(id=obj["id"],add=obj,reason="Pale green spill on the entry duct from the exposed conduit."))
    doc = compose(inv,edits)
    raw = read_member(b._files,"maps/vjun3.bsp")
    points = np.array([center(l["geometry"]) for l in doc["lights"]])
    blocked = in_opaque_brush(raw,b.shader_cflags,points)
    if blocked.any() or in_opaque_brush(raw,b.shader_cflags,np.array([g["start"],g["end"]])).any():
        raise ValueError([l["id"] for l,bad in zip(doc["lights"],blocked) if bad])
    save(F/"reviewed/edits.json",edits)
    save(F/"reviewed/vjun3.lighting.json",doc)
    save(F/"reviewed/vjun3.arealights.json",dict(lights=[x for l in doc["lights"] if (x:=to_ltc(l))]))
    print("Sources",len(doc["lights"]))


if __name__=="__main__":
    if sys.argv[1:]==["windows"]:
        from .art_review import scan
        for label,samples in [("control",10),("recheck",96)]:
            scan(F.name,64,4,2,label,F/"reviewed/vjun3.lighting.json",
                 [18,20,43,44,127,145,150,152],sky_samples=samples)
    else:
        route_checks.run(F,CHECK,design,sys.argv[1:],sky_samples=1024)
