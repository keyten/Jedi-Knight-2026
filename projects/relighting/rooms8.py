"""Curated changes on top of immutable rooms7. Keep cosmetic and baked channels distinct."""
from .rooms8_audit import *
from .rooms6 import Y,compile_scene,check
from .proxy_roles import FLAGS
import shutil

def patch(key,i,shader,c,n,right,size,color,power,radius,spec=True):
    return dict(id=key,origin=dict(kind='shader',surface=i,shader=shader),
                channels=dict(objects=True,direct=True,indirect=True,fog=False,shadows=False,specular=spec),
                colorY1=(np.asarray(color)/(np.asarray(color)@Y)).tolist(),rangeWorld=radius,
                emitter=dict(kind='rect',center=c.tolist(),direction=n.tolist(),right=right.tolist(),
                             size=list(map(float,size)),luminanceNits=power))

def options(m,doc):
    ls={s['id']:s for s in doc['sources']}
    proposals=[]
    f=json.loads((SCAN/'atlas'/m/'faces.json').read_bytes())
    if m=='hoth3':
        for i in [9658,9664]:
            e=ls[f'store-{i}']['emitter']
            e['center'][2]=536
            e['size']=[138,6]
            e['luminanceNits']=64000
    if m=='t3_rift':
        e=ls['model-151-0']['emitter']
        # Clear both the web triangle and the mounting clip behind the crystal.
        for p in ['start','end']:
            e[p][0]-=8
            e[p][1]+=4
    if m=='t2_rancor':
        # Rear faces of a two-sided neon strip look directly into its metal holder.
        for i in [17830,17834,17841]:
            s=ls[f'fixture-{i}']
            s['channels']={k:False for k in s['channels']}
    if m=='t1_fatal':
        for x in rows(ROOT/'escape.csv'):
            if x['map']!=m or x['active']!='1' or float(x['own'])<=.8:continue
            s=ls[x['id']]
            e=s['emitter']
            i=s['origin']['surface']
            shader,lo,hi,_=f[str(i)]
            axis=bg.unit(np.subtract(e['end'],e['start']))
            size=np.subtract(hi,lo)
            radius=min(size)/2
            length=np.linalg.norm(np.subtract(e['end'],e['start']))
            parts=int(np.ceil(length/310))
            if i in (116,118,197,199):
                parts=int(np.ceil(length/140))
            sleeve=i in (171,173,225,227)
            if sleeve:length*=.68
            # Disjoint tangent panels. Side length approximates the projected cylinder width.
            for j,n in enumerate(np.vstack([np.eye(3),-np.eye(3)])):
                if abs(n@axis)>.01:continue
                for k in range(parts):
                    c=center(e)+n*(radius+(3.5 if sleeve else 1.5))+axis*length*((k+.5)/parts-.5)
                    proposals.append(patch(f'r8-pipe-{i}-{j}-{k}',i,shader,c,n,axis,
                        [length/parts*.88,radius*1.28],s['colorY1'],e['luminanceNits']*.85,s['rangeWorld'],False))
    for key,(name,lo,hi,normal) in f.items():
        i=int(key)
        rule=choose(m,i,name,lo,hi,normal)
        if not rule:continue
        color,power,radius,frac,spec=rule
        n=bg.unit(np.array(normal))
        if abs(n[2])>.999:
            right=np.eye(3)[int(np.argmax(np.subtract(hi,lo)))]
        else:right=bg.unit(np.cross([0,0,1],n))
        span=abs(np.stack([right,np.cross(n,right)]))@np.subtract(hi,lo)
        c=np.mean([lo,hi],0)+n*2
        proposals.append(patch('r8-face-'+key,i,name,c,n,right,span*np.array(frac),color,power,radius,spec))
    return proposals

def choose(m,i,name,lo,hi,normal):
    tag=name.split('/')[-1]
    dims=np.subtract(hi,lo)
    blue=[.085,.29,1]
    ice=[.52,.77,1]
    amber=[1,.48,.10]
    if m=='hoth2' and (349<=i<=356 or 363<=i<=365):
        return (amber if i in (353,354,355,356) else blue),2400,140,[.77,.62],True
    if m=='t1_sour' and tag=='deathconlight':
        return ice,4250,195,[.89,.55],True
    if m=='t2_rancor' and (i==1005 or 11375<=i<=11384):
        tint={'screen1':[.04,.59,1],'screen2':[.04,.81,.93],'screen3':[1,.055,.48],
              'screen4':amber,'screen5':[.25,1,.22]}[tag]
        return tint,2850 if tag!='screen2' else 2050,200,[.85,.7],True
    if m=='t2_rogue' and i in (44,4272,4273,5001,5002,5003,5004,5005,5006):
        tint={'neon_circle':[.4,1,.61],'screen1':[.57,.075,1],'screen2':[1,.23,.08],'screen5':[.27,1,.24]}[tag]
        return tint,2100,240,[.8,.65],tag!='neon_circle'
    if m=='t3_byss' and i in (710,711,712,713,714):
        return [.06,.85,1],2350,128,[.81,.58],True
    if m=='t3_hevil' and tag=='light5' and normal[2]<-.99 and sorted(dims)==[0,32,64]:
        return [.45,.42,1],4500,175,[.67,.48],True
    if m in ('taspir1','taspir2') and tag=='panelling2' and i not in (2789,2791) and dims[2]>=120 and abs(normal[2])<.3:
        return [.64,.77,1],1900,225,[.48,.49],True
    if m=='vjun1' and tag=='light_vjunamber2' and max(dims)<1100:
        return amber,3600,255,[.85,.46],False
    if m=='vjun2' and tag=='tech' and abs(normal[2])>.99:
        return blue,2700,145,[.90,.50],True
    if m in ('vjun2','vjun3') and tag in ('hangar_console','hangar_console2') and normal[2]>=0:
        return (ice if tag=='hangar_console' else amber),1650,132,[.69,.48],False
    if m in ('kor2','t2_dpred','t2_wedge') and tag=='control4' and normal[2]>.65:
        return blue,1380,105,[.76,.63],False

def check_map(m):
    doc=load(m)
    proposals=options(m,doc)
    before=load(m)
    if not proposals and before==doc:return [],[],[]
    files=bg.bsp.archive_view()
    w=bg.bsp.Bsp(m,files)
    g=bg.Geometry(w,reflectance())
    ids,_=attributes(w,g)
    raw=bg.bsp.read_member(files,'maps/'+m+'.bsp')
    space=Space(bg.bsp.bsp_lumps(raw),w.shader_cflags)
    # Reject a face on a moving brush, over empty space, behind a trim, or
    # representing a source already linked to the same BSP surface.
    src={s['id']:s for s in doc['sources']}
    linked={s['origin'].get('surface') for s in src.values()}
    test=[]
    accept=[]
    for l in proposals:
        e=l['emitter']
        i=l['origin']['surface']
        pipe=l['id'].startswith('r8-pipe-')
        n=np.array(e['direction'])
        right=np.array(e['right'])
        a,b=e['size']
        q=np.array([e['center']+x*right*a+y*np.cross(n,right)*b for x in [-.45,0,.45] for y in [-.45,0,.45]])
        hit,t=g.trace(q,-np.tile(n,(9,1)))
        _,forward=g.trace(q,np.tile(n,(9,1)))
        anchors=int(sum((hit>=0)&(ids[hit]==i)&(t<6)))
        solid=sum(int(space.leaf(p)[0]<0 or any(max(v)<=0 for _,v in space.nearby(p,.125))) for p in q)
        reason=('linked' if not pipe and i in linked else 'brush' if not w.world_first<=i<w.world_first+w.world_surface_count
                else 'solid' if solid else 'trim' if min(forward)<8 else 'anchor' if anchors<(3 if pipe else 9) else 'ok')
        test.append(dict(map=m,id=l['id'],face=i,shader=l['origin']['shader'],solid=solid,anchors=anchors,
                         clearance=round(float(min(forward)),2),decision=reason))
        if reason=='ok':accept.append(l)
    for l in accept:
        if l['id'].startswith('r8-pipe-'):
            s=src['coolant-'+str(l['origin']['surface'])]
            s['channels'].update(direct=False,indirect=False)
    doc['sources'].extend(accept)
    old={s['id']:s for s in before['sources']}
    changed=[s for s in doc['sources'] if old.get(s['id'])!=s]
    rays=escape(m,changed,g,w,ids,space)
    if changed:
        check(doc)
        compile_scene(doc)
        (ROOT/'draft').mkdir(exist_ok=True)
        (ROOT/'draft'/(m+'.json')).write_text(json.dumps(doc,allow_nan=False,sort_keys=True,separators=(',',':')))
    print(m,len(accept),len(proposals),flush=True)
    return test,rays,[m] if changed else []

def prepare():
    with ProcessPoolExecutor(3) as pool:results=list(pool.map(check_map,MAPS))
    for k,file in enumerate(('placement','after')):
        table(ROOT/(file+'.csv'),[x for result in results for x in result[k]])
    (ROOT/'changes.json').write_text(json.dumps([m for result in results for m in result[2]]))

if __name__=='__main__':prepare()
