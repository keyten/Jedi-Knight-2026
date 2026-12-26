"""Author the factory gate as a pair of aimed task lamps and a blue field."""
import json
import math
from .stage07_grid import ROOT, SOURCE
from .export_lightscene import check


def gate(scene, field=1550):
    if scene['map']!='t3_stamp':
        raise ValueError('factory only')
    def add(key, face, rgb, radius, emitter, shadows):
        y=sum(a*b for a,b in zip(rgb,(.2126,.7152,.0722)))
        scene['sources'].append(dict(id=key, origin=dict(kind="manual",surface=face),
            channels=dict(direct=True,indirect=True,specular=True,objects=True,
                          fog=False,shadows=shadows), rangeWorld=radius,
            colorY1=[k/y for k in rgb],emitter=emitter))
    # The lit undersides flank the field. Aim at the two info_null markers
    # t143/t144, with a small forward tilt to clear the jamb.
    for face,x in [(2943,-4808),(2942,-4408)]:
        add("gate-task-"+str(face),face,[.79,.95,1],475,
            dict(kind="spot",center=[x,1141,799],radius=8,
                 direction=[0,-.12,-math.sqrt(1-.12**2)],peakCandela=435000,
                 cosInner=math.cos(math.radians(25)),cosOuter=math.cos(math.radians(46)),
                 falloff="smoothstep"),True)
    add("gate-field-6678",6678,[.07,.22,1],470,
        dict(kind="rect",center=[-4608,1164,742],direction=[0,-1,0],right=[1,0,0],
             size=[320,400],luminanceNits=field),True)
    check(scene)
    return scene


def fog(scene):
    # Remove local air scatter from repeated practical lights in these interiors.
    # Keep the materials, direct light, reflections and shadows intact.
    zones={
        'hoth2': [('textures/hoth/light_01b', [6096,-3040,1508], 620)],
        'taspir1': [('textures/taspir/light_ceiling',p,860) for p in
                    ([-1456,1960,1336],[-4800,840,1344],[-1624,1432,2616])],
        't1_rail': [('textures/impdetention/light_blue',[5792,0,200],680)]
    }
    for s in scene['sources']:
        for shader,p,radius in zones[scene['map']]:
            if s['origin'].get('shader')==shader and math.dist(s['emitter']['center'],p)<radius:
                s['channels']['fog']=False
    check(scene)
    return scene


if __name__=='__main__':
    for m in ('taspir1','hoth2','t1_rail'):
        src=SOURCE/(m+'.lightscene.json')
        target=ROOT/'mist/sources'/src.name
        target.parent.mkdir(exist_ok=True,parents=True)
        target.write_text(json.dumps(fog(json.loads(src.read_bytes())),separators=(',',':'),
                                     sort_keys=True,allow_nan=False),encoding='ascii')
    f=SOURCE/'t3_stamp.lightscene.json'
    for label, strength in (('gate',1550), ('blue',10500)):
        dst=ROOT/label/'sources'/f.name
        dst.parent.mkdir(exist_ok=True,parents=True)
        dst.write_text(json.dumps(gate(json.loads(f.read_bytes()),strength),separators=(',',':'),sort_keys=True,
                                  allow_nan=False),encoding='ascii')
