"""Korriban FX art pass. Offline sight lines and test-only asset overlay."""
import csv
import hashlib
import json
import re
import struct
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import numpy as np
from . import sh17
from .grid_positions import Space
from .sh8_styles import entities

BASE = Path('../OpenJK/build-rend2/base').resolve()
OUT = Path('build/relighting/rooms19')
CONTENT = BASE / 'improv_30_content.pk3'
MAPS = {'kor2':30, 'kor1':292}
ORIGINAL = 'env/small_fire'
PACK = 'zz_rooms19_korriban_fx.pk3'


def inputs(m):
    with ZipFile(BASE / 'assets0.pk3') as z:
        bsp = z.read('maps/'+m+'.bsp')
    path = 'maps/'+m+'.ent'
    pos, size = struct.unpack_from('<ii',bsp,8)
    with ZipFile(CONTENT) as z:
        ent = z.read(path) if path in z.namelist() else bsp[pos:pos+size].rstrip(b'\0')
    fires = {i: list(map(float,e['origin'].split())) for i,e in enumerate(entities(ent))
             if e.get('fxFile')==ORIGINAL and e['classname']=='fx_runner'
             and not e.get('targetname') and e.get('spawnflags')=='4'}
    assert len(fires)==MAPS[m]
    return bsp, ent, fires


def views(m, files):
    bsp, _, fires = inputs(m)
    w = sh17.bg.bsp.Bsp(m, files)
    geo = sh17.bg.Geometry(w,np.ones((32,3)))
    space = Space(sh17.bg.bsp.bsp_lumps(bsp), w.shader_cflags)
    lights = np.array(list(fires.values()))+[0,0,10]
    offsets = np.array([[np.cos(a)*r,np.sin(a)*r,h] for r in [160,224,115,280,84,340]
                       for h in [24,-36,92,-108] for a in np.arange(16)*np.pi/8])
    ans = {}
    for idx,f in zip(fires, lights):
        starts = f+offsets
        _,depth = geo.trace(starts,np.tile([0.,0.,-1.],(len(starts),1)))
        cams = starts.copy()
        cams[:,2] += np.where(depth<350,52-depth,0)
        cams = np.unique(np.round(np.vstack([cams,starts]),1),axis=0)
        target = f+[0,0,12]
        rays = target-cams
        far = np.linalg.norm(rays,axis=1)
        _,depth = geo.trace(cams,rays/far[:,None])
        _,ground = geo.trace(cams,np.tile([0.,0.,-1.],(len(cams),1)))
        _,back = geo.trace(cams,-rays/far[:,None])
        score = abs(far-188)*.55+abs(rays[:,2])*.7+np.minimum(90,abs(ground-52))*.8+np.maximum(0,64-back)*3
        score += 1e4*(depth<far-2)
        for k in score.argsort():
            cam = cams[k]
            if min(space.leaf(cam)[:2])>=0 and all(d.max()>16 for _,d in space.nearby(cam,16)):
                break
        else:
            raise ValueError(idx)
        x,y,z = rays[k]
        yaw,pitch = np.degrees([np.arctan2(y,x),np.arctan2(-z,np.hypot(x,y))])
        delta = lights-cam
        ds = np.linalg.norm(delta,axis=1)
        _,walls=geo.trace(np.tile(cam,(len(ds),1)),delta/np.maximum(ds[:,None],.01))
        visible = (walls>=ds-1)
        ans[idx] = dict(view=[*cam,round(yaw,1),round(pitch,1)],distance=round(far[k]),
                        clear=bool(depth[k]>=far[k]-2), nearby=int(sum((ds<360)&visible)),
                        nearest=round(sorted(np.linalg.norm(lights-f,axis=1))[1]))
    return ans


def survey():
    OUT.mkdir(parents=True,exist_ok=True)
    with ExitStack() as stack:
        files=sh17.Resources(BASE,stack)
        data={m:views(m,files) for m in MAPS}
    (OUT/'views.json').write_text(json.dumps(data,indent=2))
    for m,v in data.items():
        print(m,len(v),[i for i,s in v.items() if not s['clear']])

# Inclusive ranges of BSP entity indices. Only the checked fire runners are processed.
PLAN = {
    'kor2': [
        (143,144,'hall','Broken stair landings'),
        (472,475,'pair','Twin entrance niches'),
        (476,477,'hall','Outer gate statues'),
        (478,481,'vault','Four high bowls above player start'),
        (482,483,'hall','Portal landing with two bowls'),
        (484,488,'close','Bright floor at the statue bases'),
        (489,494,'vault','Red gallery high wall sconces'),
        (496,497,'pair','Statues flanking the rear arch'),
        (504,504,'close','Bright floor at the statue bases'),
        (505,506,'hall','Isolated outer lights'),
    ],
    'kor1': [
        (45,51,'pair','Gold panel corner pairs'),
        (53,55,'row','Twin suspended lamps'),
        (100,102,'pair','Lower entrance gallery'),
        (235,242,'pair','Outer column row'),
        (243,250,'row','Inner column row with existing floor fill'),
        (252,257,'pair','Stair landing'),
        (260,265,'hall','Tall recessed statues at stairs'),
        (266,271,'pair','Lit niches above crossing'),
        (273,274,'row','Lower arch pair'),
        (276,279,'hall','High central pendants'),
        (280,303,'row','Stacked wall lights in vertical shaft'),
        (304,307,'hall','Lower statue hall'),
        (308,311,'pair','Chain lamps over open floor'),
        (313,314,'pair','Upper arch'),
        (317,327,'row','Rows by stone tombs'),
        (330,338,'row','Burial niche level'),
        (339,341,'pair','Bright upper stair statues'),
        (342,345,'hall','Four corners of dark stairs'),
        (346,349,'hall','Upper stair landing'),
        (350,355,'row','Narrow steps between pairs'),
        (356,358,'hall','High statue alcoves'),
        (359,364,'close','Bright stone returns'),
        (365,365,'hall','Isolated chain lamp'),
        (366,367,'pair','Stair foot'),
        (368,369,'row','Low passage statues'),
        (370,377,'pair','Lower passage corners'),
        (378,381,'pair','Four low gallery lamps'),
        (382,385,'row','Bright passage exit'),
        (386,387,'pair','Partitioned side gallery'),
        (388,389,'close','Very bright doorway'),
        (390,393,'pair','Upper suspended pair and gallery ends'),
        (394,401,'close','Eight dense aisle lights with existing floor fill'),
        (402,403,'row','Aisle returns'),
        (404,417,'pair','Mirrored stair towers'),
        (418,427,'pair','Intermediate stair hall'),
        (429,435,'pair','Upper stone passages'),
        (436,438,'hall','Open hall niches'),
        (439,442,'pair','Wall and plinth pairs'),
        (443,450,'row','Dense upper sanctuary'),
        (451,458,'pair','Atrium and suspended pairs'),
        (459,466,'row','Twin clusters of four plinths'),
        (467,472,'pair','Upper gallery'),
        (473,480,'row','Entry chamber plinths'),
        (481,490,'pair','Open courtyard wall lights'),
        (649,651,'row','Burial niche ends'),
        (654,671,'row','Upper burial gallery'),
        (673,673,'hall','Isolated statue at gallery end'),
        (675,704,'row','Lower burial gallery'),
        (707,718,'row','Pairs along vaulted shelf'),
        (722,723,'pair','Dark threshold'),
        (725,729,'pair','Suspended crossing'),
        (730,731,'row','Inner sanctuary pair'),
        (732,739,'pair','Stair side passages'),
        (740,747,'hall','High chain lamps'),
        (749,755,'row','Bright cellar openings'),
        (757,760,'pair','Stone shaft'),
        (763,773,'row','Low lava passages'),
        (774,785,'pair','Vertical chain over lava'),
        (786,792,'row','Red hall floor plinths'),
        (794,799,'pair','Red hall statues'),
    ]
}

# The second value scales luminous intensity relative to the installed light.
# LegacyRadiusToSceneCandela in physical mode already contributes radius squared.
PRESETS = {'close':(104,1.), 'row':(192,.55), 'pair':(256,.76), 'hall':(320,.87), 'vault':(360,1.)}


def effect(role):
    return ORIGINAL if role=='close' else 'env/kor_fire_'+role


def variant(raw, role):
    r,gain = PRESETS[role]
    if role=='close':
        return raw
    pre,body=raw.split(b'FillLight')
    assert body.count(b'start 104')==body.count(b'start 1 0.59 0.34')==1
    scale=gain*(104/r)**2
    rgb=' '.join(f'{k*scale:.7f}' for k in (1,.59,.34)).encode()
    return pre+b'FillLight'+body.replace(b'start 104',f'start {r}'.encode()).replace(
        b'start 1 0.59 0.34',b'start '+rgb)


def package():
    files={}
    rows=[]
    views=json.loads((OUT/'views.json').read_bytes())
    with ZipFile(CONTENT) as z:
        raw=z.read('effects/'+ORIGINAL+'.efx')
        for m in MAPS:
            _,ent,fires=inputs(m)
            plan={}
            for lo,hi,role,reason in PLAN[m]:
                for i in fires:
                    if lo<=i<=hi:
                        assert i not in plan,(m,i)
                        plan[i]=(role,reason)
            assert set(plan)==set(fires),(m,set(fires)-set(plan))
            old=entities(ent)
            matches=list(re.finditer(rb'("fxFile"\s*")env/small_fire(")',ent))
            assert len(matches)==len(fires)
            it=iter(fires)
            def replace(hit):
                return hit[1]+effect(plan[next(it)][0]).encode()+hit[2]
            result=re.sub(rb'("fxFile"\s*")env/small_fire(")',replace,ent)
            new=entities(result)
            for i,(x,y,h) in fires.items():
                role,reason=plan[i]
                view=views[m][str(i)]
                old[i]['fxFile']=effect(role)
                rows.append([m,i,x,y,h,role,*PRESETS[role],effect(role),reason,view['nearby'],*view['view']])
            assert old==new
            files['maps/'+m+'.ent']=result
            cfg='mapcfg/'+m+'.cfg'
            source=z.read(cfg)
            owner=b'set r_removeLightsFromFx "env/small_fire"'
            assert source.count(owner)==1
            names=[effect(k) for k in PRESETS if k=='close' or any(role==k for role,_ in plan.values())]
            files[cfg]=source.replace(owner,b'set r_removeLightsFromFx "'+','.join(names).encode()+b'"')
            print(m,Counter(role for role,_ in plan.values()))
        for role in PRESETS:
            if role!='close' and any(q[5]==role for q in rows):
                files['effects/'+effect(role)+'.efx']=variant(raw,role)
    with (OUT/'braziers.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow('map entity x y z preset radius gain effect group visibleWithin360 viewX viewY viewZ yaw pitch'.split())
        w.writerows(rows)
    path=OUT/PACK
    with ZipFile(path,'w') as z:
        for key,value in sorted(files.items()):
            z.writestr(ZipInfo(key),value,compress_type=ZIP_DEFLATED)
    with ZipFile(path) as z:
        assert z.testzip() is None and all(z.read(k)==v for k,v in files.items())
    print(hashlib.sha256(path.read_bytes()).hexdigest(),path)


if __name__=='__main__':
    OUT.mkdir(parents=True,exist_ok=True)
    survey()
    package()
