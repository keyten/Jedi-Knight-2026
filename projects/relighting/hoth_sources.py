"""Hoth 3 appearance review. Compare emitter groups before committing the ledger."""
from .hoth3 import F,ICE
from .pipeline import Bsp, load, save, lamp, compose, digest, center, unit, read_member
from .review import camera,Scene
from .appearance import Appearance
from .albedo import Materials
import numpy as np
from tools.rend2.relight_probe.bspdata import in_opaque_brush

PRIOR = "0f69aa72db5f1fb54d7b555a97e838da9256f221ff018337170bda4ee9452876"


def control_lamps(b,fx):
    # Mean linear radiance of the actual additive layer. Do not add an emitter
    # for indicators, already represented models or the tank's own blue column.
    name = "textures/hoth/h_control_04"
    maps = fx.maps[fx.mat.names[name]]
    color = sum(fx.textures[k].mean((0,1))*gain for k,gain in maps.items())
    for i in np.flatnonzero(b.surfs["shader"]==b.shader_names.index(name)):
        s = b.surfs[i]
        verts = b.verts[s["fv"]:s["fv"]+s["nv"]]
        n = unit(verts["n"][0])
        p = verts["xyz"].astype(float)
        right = unit([0,1,0] if abs(n[0])>.5 else [1,0,0])
        size = np.ptp(p@np.stack([right,np.cross(n,right)]).T,axis=0)
        g = dict(type="rect",center=p.mean(0)+n*.6,direction=n,right=right,size=size)
        yield lamp("controls-"+str(i),"shader",g,color/max(color),float(max(color)*np.prod(size)/512),
                   dict(shader=name,surface=int(i),mask=list(maps)),"fill")


def propose(b,fx,lights):
    edits = []
    def add(l,why):
        edits.append(dict(id=l["id"],add=l,reason=why))
    for l in control_lamps(b,fx):
        add(l,"Radiance from the additive medical console texture.")
    for l in lights:
        p = center(l["geometry"])
        if l["owner"].get("shader")=="textures/hoth/lights_tube" and 1650<p[0]<2400 and 0<p[2]<30:
            why = "Existing angled banks need to reach the lower bridge walkway."
            edits.append(dict(id=l["id"],active=False,reason=why))
            add(dict(l,id="bridge-"+l["id"],owner=dict(l["owner"],range=580,original=l["id"]),flux=9),why)
    for i,pos,size,flux in [(274,[7680,0,-45],[40,30],3),(12070,[10296,-560,16],[106,72],15)]:
        p = np.array(pos,float)
        ray = np.array([0.,-1.,0.] if i==274 else [0.,0.,1.])
        h,t = fx.scene.cast(p-ray*45,ray[None])
        assert fx.scene.ids[h[0]]==i
        n = fx.scene.normal[h[0]].astype(float)
        if n@ray>0:
            n = -n
        p += ray*(t[0]-45)
        geo = dict(type="rect",center=p+n*6,direction=n,right=unit(np.cross(n,[0,1,0])),size=size)
        add(lamp("frost-turn-"+str(i),"manual",geo,ICE,flux,dict(surface=i),"fill"),
            "Cold transmitted fill at the ice opening, keeping the corridor side darker.")
    edits.append(dict(id="model-639-0",set=dict(flux=4.8),reason="Warm landmark under the walkway."))
    return edits


def setup():
    b = Bsp("hoth3")
    path = F/"appearance/previous.lighting.json"
    doc = load(path)
    assert digest(path.read_bytes())==PRIOR
    scene = Scene(b,Materials())
    fx = Appearance(b,scene,doc)
    edits = propose(b,fx,doc["lights"])
    change = [e["add"] for e in edits if "add" in e]
    raw = read_member(b._files,"maps/hoth3.bsp")
    blocked = in_opaque_brush(raw,b.shader_cflags,np.array([center(l["geometry"]) for l in change]))
    print("Blocked",[l["id"] for l,bad in zip(change,blocked) if bad],flush=True)
    assert not any(blocked)
    save(F/"appearance/proposed.json",edits)
    return scene,doc,edits


def candidate():
    scene,doc,edits = setup()
    # Evaluate tiny console contributions in the viewer, keep the baking list sparse.
    edits = [e for e in edits if not e["id"].startswith("controls-")]
    for l in doc["lights"]:
        if l["id"].startswith("display-"):
            edits.append(dict(id=l["id"],set=dict(flux=.22),
                              reason="Local monitor spill. Keep green detail in the additive texture."))
    current = load(F/"appearance/previous.edits.json")
    inventory = load(F/"inventory.json")
    assert compose(inventory,current)==doc
    result = compose(inventory,current+edits)
    save(F/"appearance/candidate.edits.json",current+edits)
    save(F/"appearance/candidate.lighting.json",result)


def compare():
    scene,doc,edits = setup()
    views = load(F/"survey/index.json")["views"]
    lights = doc["lights"]
    for i in [28,48,67,68,69,89,92,93,94,103,105,133,134,135,136]:
        o,d,_ = camera(views[i-1]["pose"],96,54)
        p,n,ok,_,_ = scene.surface(o,d)
        group = "display-" if i>=133 else "controls-" if i>=89 else "bridge-" if i>=67 else "frost-turn-"
        sample = [l for l in lights+[e["add"] for e in edits if "add" in e] if l["id"].startswith(group)]
        def y(rows):
            return sum(scene.lighting(dict(lights=rows,sky=doc["sky"]),p[ok],n[ok]).values())@[.2126,.7152,.0722]
        delta = y(sample)
        baseline = y(lights)
        print(i,group,round(float(delta.mean()/max(baseline.mean(),1.e-9)),4),round(float((delta>.002).mean()),4),
              round(float(delta.max()),4),flush=True)


if __name__=="__main__":
    compare()
