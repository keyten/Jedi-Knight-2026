"""Hand-picked emitters for industrial rooms. Record transfer approximations explicitly."""
import csv
import json
import sys
import numpy as np
from .rooms3 import ROOT,BASE,SOURCE,VIEWS
from .rooms2_art import analyse,bg,Y,check
from .rooms2_check import examine

ICE=[.62,.82,1]
WARM=[1,.73,.46]
WHITE=[.85,.9,1]

def art(m,roles):
    f=json.loads((BASE/'atlas'/m/'faces.json').read_bytes())
    scene=json.loads((SOURCE/(m+'.lightscene.json')).read_bytes())
    lights=scene['sources']
    index={s['id']:s for s in lights}

    def scale(name,gain):
        index[name]['emitter']['luminanceNits']*=gain

    def panel(i,name,p,size,nits,rgb,reach,n,right,*,bounce=False):
        key=f'{name}-{i}'
        if bounce:roles[key]={'bounceProxy':True}
        lights.append(dict(id=key,origin=dict(kind='manual',surface=i,shader=f[str(i)][0]),
            rangeWorld=reach,colorY1=(np.array(rgb)/(rgb@Y)).tolist(),
            channels=dict(direct=True,objects=True,indirect=not bounce,specular=not bounce,
                          shadows=not bounce,fog=False),
            emitter=dict(kind='rect',center=p,size=size,luminanceNits=nits,direction=n,right=right)))

    def floor(i,p,size,nits,rgb,reach=290,name='deck'):
        panel(i,name,p,size,nits,rgb,reach,[0,0,1],[1,0,0],bounce=True)

    if m=='taspir1':
        for i in [770,771,762,765,782,783,656,657]:scale(f'model-{i}-0',2.2)
        for key in index:
            if key.startswith('ore-28-'):scale(key,2.35)
        panel(9358,'display',[-1792,1032,992],[222,46],8700,ICE,415,[0,1,0],[1,0,0])
        panel(9441,'display',[-1912,1152,992],[222,46],8700,ICE,415,[1,0,0],[0,1,0])
        panel(9408,'display',[-1472,1032,704],[104,104],3900,WARM,236,[0,1,0],[1,0,0])
        floor(9082,[-2052,2114,646],[236,236],7750,[1,.49,.31])
        floor(9059,[-1824,1126,646],[214,188],8750,WHITE)
        floor(9092,[-4656,-2600,1926],[213,194],7500,WARM)
        floor(2562,[-2592,3570,198],[172,134],8400,[1,.39,.18])
        floor(9187,[-5324,716,2182],[96,92],6800,WHITE)
    if m=='taspir2':
        # The hot disk is visible under the central press through a circular aperture.
        scale('lava-8287-0',15)
        for i in range(1024,1028):scale(f'model-{i}-0',5.2)
        for i,x,y in [(143,0,400),(141,0,-400),(142,-400,0),(144,400,0)]:
            floor(i,[x,y,646],[214,214],8550,[1,.79,.62],254)
        scale('panel-8034-0',3)
        floor(7584,[1410,0,1026],[186,212],5150,WARM)
    if m=='vjun1':
        scale('panel-11436-0',4)
        scale('panel-12858-0',3.6)
        for i in [0,1]:scale(f'model-527-{i}',5)
        floor(5888,[6050,4358,710],[148,140],9250,WHITE)
        floor(8704,[5824,1376,742],[90,90],12200,ICE,196)
        floor(12808,[-3778,-1600,710],[236,241],8600,WARM)
        floor(12792,[7354,2632,902],[214,228],6900,WHITE)
        floor(4817,[128,-1784,1030],[88,232],8520,WARM,231)
        floor(6799,[-2952,-2208,710],[130,168],7600,WHITE)
    if m=='t2_dpred':
        # Two identical stacks. Keep existing lights on both sides of the grates.
        for i in [9317,9318,9338,9339]:scale(f'fixture-{i}',8.5)
        for i in [9307,9308,9334,9335]:scale(f'fixture-{i}',3.6)
        for x in [2528,3624]:
            scale(f'return-grating-{x}',6)
            floor(4463,[x,-2752,-122],[310,371],9350,WHITE,376,f'lower-{x}')
        # Keep the upper walkway clear of the two solid equipment housings.
    if m=='hoth3':
        floor(10337,[5896,-962,326],[199,216],6650,ICE)
        floor(11459,[2032,-161,-186],[248,169],6300,[1,.69,.45])
        floor(11792,[7476,-2094,174],[213,169],6550,ICE)
        floor(11453,[4490,-1660,422],[188,208],6450,ICE)
        floor(10148,[9908,-1366,-182],[276,232],6800,ICE)
        floor(10147,[9032,-3134,-182],[272,246],6100,ICE)
        for i in [1274,1275,1292]:scale(f'model-{i}-0',2.2)
    check(scene)
    return scene

if __name__=='__main__':
    label=sys.argv[1]
    assert label.isalnum()
    out=ROOT/label
    (out/'sources').mkdir(exist_ok=True,parents=True)
    files=bg.bsp.archive_view()
    for m in sys.argv[2:] or VIEWS:
        roles={}
        if analyse(m,files,out,source=SOURCE,make=lambda name:art(name,roles),views=VIEWS):
            (out/(m+'.roles.json')).write_text(json.dumps(roles,indent=2))
        else:raise ValueError(m)
    with (out/'quadrature.csv').open('w',newline='') as h:
        w=csv.writer(h)
        w.writerow(['map','group','deltaDirect2','deltaDirect8','proxy8'])
        for m in sys.argv[2:] or VIEWS:w.writerows(examine(m,label,files,source=SOURCE,root=ROOT,views=VIEWS))
