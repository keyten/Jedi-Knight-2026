"""Surface and fixture choices for the five-map pass. No global gain."""
import json
import sys
import numpy as np
from .rooms2 import ROOT,BASE,SOURCE,VIEWS
from .room_scan import bg,Y
from .export_lightscene import check
from .grid_positions import Space

def art(m):
    f=json.loads((BASE/'atlas'/m/'faces.json').read_bytes())
    scene=json.loads((SOURCE/(m+'.lightscene.json')).read_bytes())
    lights=scene['sources']
    index={s['id']:s for s in lights}
    def scale(name,gain):
        index[name]['emitter']['luminanceNits']*=gain

    def panel(i,role,p,wh,nits,rgb,reach,n=(0,0,-1),right=(1,0,0),bounce=False):
        lights.append(dict(id=f'{role}-{i}',origin=dict(kind='manual',surface=i,shader=f[str(i)][0]),
            rangeWorld=reach,colorY1=(np.array(rgb)/(rgb@Y)).tolist(),
            channels=dict(direct=True,objects=True,indirect=not bounce,specular=not bounce,
                          shadows=not bounce,fog=False),
            emitter=dict(kind='rect',center=p,size=wh,luminanceNits=nits,direction=bg.unit(np.array(n,float)).tolist(),right=list(right))))

    def stone(i,p,size,nits,color,reach=280,role='stone-return'):
        panel(i,role,p,size,nits,color,reach,(0,0,1),bounce=True)

    if m=='kor1':
        # The procession has lower-output braziers than the galleries.
        # Match their flame cores and let the deck, not a second FX, return light.
        for i in range(394,402):
            if f'fire-{i}' in index:scale(f'fire-{i}',2.15)  # Archived scenes only.
        gold=[1,.67,.32]
        for x in [-256,-480,-704]:
            stone(7142,[x,-32,-3050],[216,152],11700,gold,260,f'aisle{abs(x)}')
        for i,x,y in [(884,-2624,-454),(883,-2624,390)]:
            stone(i,[x,y,-3034],[234,226],12000,gold,292)
        for i,x in [(6475,-4288),(6763,-4800)]:
            stone(i,[x,1792,-2458],[258,240],11600,gold,290)
        stone(6831,[633,771,-1626],[315,320],7300,[1,.78,.48])
        stone(6852,[165,-32,-2042],[266,269],8750,gold)
    if m=='vjun2':
        # The four sloped light strips face up. Warm return from the landing.
        for i in (13447,13530,13479,13481):scale(f'panel-{i}-0',1.65)
        for i,(x,y) in enumerate([(900,1024),(124,1024),(512,1412),(512,636)]):
            stone(6657,[x,y,5510],[195,195],11500,[1,.78,.56],246,f'rotunda{i}')
        stone(9243,[1890,1024,198],[248,288],8300,[1,.69,.45])
        stone(13556,[1248,1024,5062],[188,214],7800,[1,.84,.61])
    if m=='vjun3':
        scale('model-349-0',11.6)
        panel(436,'arch',[-9408,363,3873],[94,15],362000,[.86,.93,1],275,(0,-.48,-1))
        # One luminous band above the workbench, not its whole bounding box.
        panel(7777,'bench',[-8840,1920,3866],[178,33],71200,[1,.35,.26],262)
        for i in [8354,8361]:scale(f'panel-{i}-0',3.6)
        stone(5450,[-9364,-824,3726],[236,245],9700,[.73,.82,1])
        stone(8023,[-10368,-2696,4006],[116,217],9350,[1,.42,.32],225)
    if m=='t2_rancor':
        panel(11370,'map',[-1712,5056,1668],[80,68],13300,[1,.45,.12],201,(-1,0,0),(0,1,0))
        for i,y in [(11374,2824),(11373,3128)]:
            panel(i,'switch',[-1244,y,1595],[24,98],21200,[.35,1,.16],186,(1,0,.067),(0,1,0))
        for i in (11386,11387,11421,11422):scale(f'fixture-{i}',3.8)
        stone(9590,[-370,3104,1590],[232,282],13300,[1,.83,.7],298,'east')
        stone(9590,[-869,3380,1590],[240,222],10800,[1,.83,.7],281,'west')
        stone(9604,[-1176,2872,1494],[160,232],10700,[.66,1,.53],214)
        stone(3151,[-2992,2592,1086],[154,153],7500,[1,.56,.25])
        stone(11311,[-4580,4768,1618],[180,182],6500,[1,.74,.56])
        for i in [110,111,163]:scale(f'model-{i}-0',3.2)
    if m=='t3_rift':
        # Two rear pairs on the pylons and two low sentinels near the stair.
        for i in (595,598,602,603,626,545,546,608,56,57):scale(f'model-{i}-0',3.5)
        cyan=[.35,.78,1]
        stone(4581,[1872,-2260,-2906],[285,262],9200,cyan)
        stone(4604,[-462,3470,694],[132,128],6100,[.56,.66,1])
        stone(9269,[248,1712,-362],[120,120],7400,cyan,190)
        stone(4568,[2260,6150,2886],[264,229],6400,[.5,.67,1])
        stone(2785,[2400,336,-2314],[269,229],8200,cyan)
        stone(2784,[2400,-48,-2378],[237,88],8100,cyan)
        stone(147,[634,3424,966],[242,270],7200,cyan)
    check(scene)
    return scene


def analyse(m,files,out,*,source=SOURCE,make=art,views=VIEWS):
    name=m+'.lightscene.json'
    base=(source/name).read_bytes()
    old=json.loads(base)
    scene=make(m)
    data=json.dumps(scene,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    w=bg.bsp.Bsp(m,files)
    raw=bg.bsp.read_member(files,'maps/'+m+'.bsp')
    assert bg.sha(raw)==old['bspSha256']
    space=Space(bg.bsp.bsp_lumps(raw),w.shader_cflags)
    geom=bg.Geometry(w,reflectance())
    a=np.load(BASE/(m+'.npz'))
    b=a
    for candidate in BASE.glob('*/'+m+'.npz'):
        if str(b['sha'])==bg.sha(base):break
        b=dict(np.load(candidate))
    assert str(b['sha'])==bg.sha(base)
    original={s['id']:s for s in old['sources']}
    changed=[s for s in scene['sources'] if s!=original.get(s['id'])]
    bad=[]
    for s in changed:
        if s['id'] in original:continue
        e=s['emitter']
        p=np.array(e['center'],float)
        d=np.array(e['direction'])
        _,t=geom.trace(p[None],d[None])
        if space.leaf(p)[0]<0 or any(max(b)<=0 for _,b in space.nearby(p,.125)) or t[0]<32:
            bad.append((s['id'],round(float(t[0]),1)))
    def contribution(sources):
        local=dict(scene,sources=sources,environment=dict(directional=None,dome=None))
        return bg.bake(geom,local,{},a['p'])[:,0]@Y*.282094792e-4
    delta=contribution(changed)-contribution([original[s['id']] for s in changed if s['id'] in original])
    cur=b['cur']+delta
    ids=a['clusters'][[v[0]-1 for v in views[m]]]
    print(m,len(changed),'blocked',bad,'before/after/old',np.round(np.column_stack([b['cur'],cur,a['old']])[ids],3).tolist(),flush=True)
    print('gain',sum(delta>.01),'over',sum((delta>.015)&(cur>2*a['old'])&~a['style']&(a['total']>=.5)),flush=True)
    if bad:return False
    (out/'sources'/name).write_bytes(data)
    np.savez(out/(m+'.npz'),before=b['cur'],cur=cur,sha=bg.sha(data),base=bg.sha(base))
    return True


def reflectance():
    rho=np.full((32,3),.25)
    rho[[1,2]]=[.32,.18,.09]
    rho[[3,4,10,13,18,29,30]]=.05
    rho[[5,6,20]]=[.12,.25,.08]
    rho[[8,12,28]]=.5
    rho[14]=.8
    return rho


if __name__=='__main__':
    label=sys.argv[1]
    assert label.isalnum()
    out=ROOT/label
    (out/'sources').mkdir(exist_ok=True,parents=True)
    files=bg.bsp.archive_view()
    if not all([analyse(m,files,out) for m in sys.argv[2:] or VIEWS]):sys.exit(1)
