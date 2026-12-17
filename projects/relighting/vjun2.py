"""Vjun 2. Paired material pass and in-engine checks with the verified sky profile."""
import sys
import numpy as np
from tools.rend2.relight_probe.bspdata import in_opaque_brush
from .pipeline import WORK, Bsp, load, save, compose, lamp, center, read_member, to_ltc
from . import route_checks

F = WORK/"vjun2"
SKY = dict(sky=dict(state="overcast",dome=[.29,.207,.135],sun=None,provisional=True),reason="Continue the Vjun cloud deck through the hangar opening. No direct sun.")
CHECK = [41,14,55,9,24,69,44,90]
NEW = {"textures/impdetention/light_white","textures/impdetention/light_red",
       "textures/vjun/circle_light","textures/vjun/light2"}


def design():
    b = Bsp("vjun2")
    inv = load(F/"inventory.json")
    edits = load(F/"panels/edits.json")+[SKY]
    base = [e for e in edits if "add" not in e or e["add"]["owner"]["shader"] not in NEW]
    save(F/"reference/edits.json",base)
    save(F/"reference/vjun2.lighting.json",compose(inv,base))
    for l in compose(inv,edits)["lights"]:
        x,y,z = center(l["geometry"])
        owner = l["owner"]
        key = owner.get("shader",owner.get("model")).split("/")[-1]
        def tune(value,why):
            edits.append(dict(id=l["id"],set=dict(flux=round(float(value),4)),reason=why))
        power = l["flux"]
        if l["source"]=="model":
            tune({"utilitylight.md3":2.2,"archway.md3":5,"imp_light.md3":32,"mech2.md3":.5}[key],
                 "Give the white utility lamps reach, keep machinery local.")
        elif key=="light2" and abs(x-512)<1 and abs(z-310)<1:
            tune(power*1.65,"Overhead blue panels reach the compactor floor.")
        elif key=="light_strip" and z<150 and abs(y-681)<2:
            tune(power*2,"Keep the two low amber corner strips visible beside the press.")
        elif key=="light_strip" and 5000<z<5240:
            tune(power*4.2,"Carry the warm frame lights across the upper passage.")
        elif key=="grate_light" and z>5450:
            tune(power*3.8,"Grazing white rim at the upper catwalk.")
        elif key=="light_strip" and z>5400:
            tune(power*2.8,"Trace the inner edge of the ring.")
        elif key=="light_prison" and z<1000:
            tune(power*.58,"Keep stacked cyan frames from washing out the bridge.")
        elif key=="grate_light" and 3000<z<3320:
            tune(power*2.4,"Side light at the lower gallery.")
    # Four luminous faces around the coolant cap, located by the authored green flare.
    flare = 13887
    s = b.surfs[flare]
    assert s["type"]==4 and b.shader_names[s["shader"]]=="textures/flares/vjun2_green_flare"
    for j,d in enumerate(np.array([[1,0,0],[0,1,0],[-1,0,0],[0,-1,0]],float)):
        key = f"coolant-{j}"
        g = dict(type="rect",center=s["lmorigin"]+d*36,direction=d,right=[0,0,1],size=[42,38])
        obj = lamp(key,"manual",g,[.38,1,.22],32,dict(surface=flare,range=820,anchor=s["lmorigin"]),"fill")
        edits.append(dict(id=key,add=obj,reason="Green spill around the coolant cap, matching the existing flare."))
    doc = compose(inv,edits)
    blocked = in_opaque_brush(read_member(b._files,"maps/vjun2.bsp"),b.shader_cflags,
                              np.array([center(l["geometry"]) for l in doc["lights"]]))
    if blocked.any():
        raise ValueError([l["id"] for l,bad in zip(doc["lights"],blocked) if bad])
    save(F/"reviewed/edits.json",edits)
    save(F/"reviewed/vjun2.lighting.json",doc)
    save(F/"reviewed/vjun2.arealights.json",dict(lights=[to_ltc(l) for l in doc["lights"] if to_ltc(l)]))
    print("Sources",len(doc["lights"]))


if __name__=="__main__":
    route_checks.run(F,CHECK,design,sys.argv[1:])
