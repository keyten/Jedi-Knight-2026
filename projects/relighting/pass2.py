"""Curated specular-only overlays from static emissive texels. Never edit installed assets."""
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np

from .spec_capture import ROOT
from .spec_candidates import windows
from .export_lightscene import check
from tools.rend2.relight_probe import bspdata as bsp

OUT=ROOT/'pass2'
# Select material families by setting. Exclude FX, door panels, switches and moving trains.
FAMILIES={
 'hoth2':'lights_tube light_01b','hoth3':'lights_tube light_ceiling light_blue',
 'kor2':'control4','t1_fatal':'lights3 trimlight','t1_rail':'windows_new brasspanel railtrim4_blue',
 't1_sour':'panel_monitor','t2_dpred':'archway_lights control4 light_tie',
 't2_rancor':'screen2 screen3 screen4 screen5 neon_purple',
 't2_wedge':'ceiling_light_new w_btrim light_prison tank_lamp',
 't3_bounty':'rocky_light light_white','t3_byss':'byss_light2 brace_light biglight_2',
 't3_hevil':'crawl_frame_lights light4','t3_stamp':'light_hanger trimlight',
 'taspir1':'mapd1 light_ceiling','taspir2':'panellong circle_light',
 'vjun1':'control5 lightground','vjun2':'hangar_console2 light_vjun_amber',
 'vjun3':'hangar_console hangar_console2 archway_lights'
}


def unit(v):
    return v/np.linalg.norm(v)


def signature(b):
    return hashlib.sha256(b).hexdigest()


def rect_match(w,allowed):
    by=defaultdict(list)
    for i in range(w.world_first,w.world_first+w.world_surface_count):
        surface=w.surfs[i]
        name=w.shader_names[surface['shader']]
        if name not in allowed or surface['type']!=1:
            continue
        v=w.verts['xyz'][surface['fv']:surface['fv']+surface['nv']]
        if len(v)>=3:
            by[name].append((i,v.min(0),v.max(0),surface['lmvecs'][2],v[0]))
    return {k:tuple(map(np.asarray,zip(*items))) for k,items in by.items()}


def covered(p,sources):
    for s in sources:
        e=s['emitter']
        if e['kind']=='rect':
            v=p-e['center']
            n=np.array(e['direction'])
            if abs(v@n)>20:continue
            a,b=e['size']
            r=e['right']
            if abs(v@r)<a*.5+12 and abs(v@np.cross(n,r))<b*.5+12:return True
        elif e['kind']=='tube':
            v=np.subtract(e['end'],e['start'])
            q=p-e['start']
            if np.linalg.norm(q-v*np.clip(q@v/(v@v),0,1))<e['radius']+12:return True
        elif np.linalg.norm(p-e['center'])<24:return True
    return False


def select(m,scene,files):
    if m=='t2_rogue':
        return list(windows())
    if m not in FAMILIES:return []
    path=ROOT/m
    families=FAMILIES[m].split()
    candidates=[l for l in json.loads((path/'ltc.json').read_bytes())['lights']
                if l['type']=='rect' and l['name'].split('/')[-1] in families
                and l['mode']=='static_specular' and not any(l.get(k) for k in ['animated','twoSided','review'])
                and l['confidence']>=.83 and l.get('fittedToTexels') and l['range']>=60]
    if not candidates:return []
    w=bsp.Bsp(m,files)
    world=rect_match(w,{l['name'] for l in candidates})
    eyes=np.unique([v['pose'][:3] for v in json.loads((path/'survey/index.json').read_bytes())['views']],axis=0)
    taken={j for s in scene['sources'] for j in [s['origin'].get('surface'),*s['origin'].get('surfaces',[])]}
    shortlist=[]
    for l in candidates:
        if l['name'] not in world:continue
        p=np.array(l['center'])
        d=np.linalg.norm(eyes-p,axis=1)
        if min(d)>min(640,l['range']+150):continue
        right=unit(np.array(l['right']))
        n=unit(np.cross(right,l['up']))
        ids,lo,hi,normals,origins=world[l['name']]
        ok=((p>=lo-.6)&(p<=hi+.6)).all(1)&(normals@n>.995)&(np.abs(((p-origins)*normals).sum(1)-.25)<.12)
        if ok.sum()!=1:continue
        face=int(ids[ok][0])
        if face in taken:continue
        # Require a surveyed position in front. Windows on a distant skyline are not local lights.
        front=(eyes-p)@n>0
        if not front.any() or min(d[front])>min(640,l['range']+150):continue
        size=[2*l['halfWidth'],2*l['halfHeight']]
        if min(size)<1 or max(size)>240:continue
        rgb=np.array(l['color'])*l['intensity']
        y=rgb@[.2126,.7152,.0722]
        if y<.025:continue
        score=y*math.prod(size)/(64+min(d[front]))**2
        shortlist.append((score,face,p,n,right,size,rgb,y,l))
    result=[]
    count=Counter()
    for _,i,p,n,r,size,rgb,y,l in sorted(shortlist,key=lambda item:-item[0]):
        if len(result)>=32:break
        zone=tuple(np.floor(p/512))
        if count[zone]>=6 or covered(p,scene['sources']+result):continue
        count[zone]+=1
        key=signature(json.dumps([i,list(p),size]).encode())[:12]
        result.append(dict(id='glint-'+key,origin=dict(kind='shader',shader=l['name'],surface=i),
             channels=dict(direct=False,indirect=False,objects=True,specular=True,fog=False,shadows=False),
             colorY1=(rgb/y).tolist(),rangeWorld=l['range'],emitter=dict(kind='rect',center=p.tolist(),
             direction=n.tolist(),right=r.tolist(),size=size,luminanceNits=y*10000)))
    return result


def run():
    (OUT/'maps').mkdir(exist_ok=True,parents=True)
    manifest={}
    files=bsp.archive_view()
    for f in sorted((ROOT/'lightscene/maps').glob('*.lightscene.json')):
        raw=f.read_bytes()
        scene=json.loads(raw)
        m=scene['map']
        assert signature(bsp.read_member(files,'maps/'+m+'.bsp'))==scene['bspSha256']
        edits=json.loads((Path(__file__).parent/'maps'/(m+'.edits.json')).read_bytes())
        reasons={x['add']['id']:x['reason'] for x in edits if 'add' in x}
        muted=[]
        for s in scene['sources']:
            reason=reasons.get(s['id'],'').lower()
            if s['origin']['kind']=='manual' and any(key in reason for key in
                ('architectural return','bounce proxy','reflected light','reflected spill','chasm fill')):
                s['channels']['specular']=False
                muted.append(s['id'])
        add=select(m,scene,files)
        scene['sources'].extend(add)
        check(scene)
        data=(json.dumps(scene,separators=(',',':'),sort_keys=True,allow_nan=False)+'\n').encode() if add or muted else raw
        (OUT/'maps'/f.name).write_bytes(data)
        manifest[m]=dict(sha256=signature(data),original=signature(raw),added=len(add),muted=muted,
                         families=Counter(s['origin']['shader'] for s in add))
        print(m,len(add),flush=True)
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2))


if __name__=='__main__':
    run()
