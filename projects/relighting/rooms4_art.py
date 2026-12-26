"""Fourth interior pass. Apply to the FX-free rooms3-unified data in rooms4.publish."""
import copy
import json
import numpy as np
from .rooms4 import ROOT, BASE, publish
from .rooms2_art import reflectance
from .room_scan import bg, Y, ROOT as SCAN
from .grid_positions import Space

VIEWS={'t3_bounty':[1,2,3,4,6,7], 'yavin2':[1,2,3,4,6,8],
       't1_surprise':[1,2,3,5,6,8], 't1_sour':[2,3,4,5,6,8],
       't3_hevil':[1,2,3,4,5,6,7]}


def edit(scene):
    m=scene['map']
    if m not in VIEWS:return False
    lamps={s['id']:s for s in scene['sources']}

    def gain(prefix,ids,factor):
        for i in ids:
            key=f'model-{i}-0' if prefix=='model' else f'fixture-{i}'
            lamps[key]['emitter']['luminanceNits']*=factor

    if m=='t3_bounty':
        # Two formerly approximated pools now have actual BSP fixtures.
        for key in ('return-arch','return-west-grille'):
            assert lamps.pop(key)['bounceProxy']
        def strip(face,part,center,size,nits,template='fixture-14508'):
            l=copy.deepcopy(lamps[template])
            l['id']=f'ceiling-{face}-{part}'
            l['origin']['surface']=face
            l['emitter'].update(center=center,size=size,luminanceNits=nits,
                                direction=[0,0,-1],right=[1,0,0])
            l['rangeWorld']=620
            lamps[l['id']]=l
        # 14507 is a T and 14537 has two 90 degree turns. No overlapping corners.
        strip(14507,0,[-5315,1440,146],[386,32],4800)
        strip(14507,1,[-5344,1227,146],[32,394],4800)
        strip(14537,0,[-9020,-724,174],[16,168],11800)
        strip(14537,1,[-9278,-816,174],[532,16],11800)
        strip(14537,2,[-9536,-956,174],[16,264],11800)
        for i,x in enumerate([-3200,-3704,-3912],14022):
            strip(i,0,[x,1264,290],[16,16],315000,'downlight-14025')
    if m=='yavin2':
        # Stone crosswalk, landing, then the long approach. Reserve orange for live fire.
        gain('fixture',[5073,5075,5080,5084,5085],1.55)
        gain('fixture',[5076,5077,5078,5082,5083],1.85)
    if m=='t1_surprise':
        # Paired high lights around the grating. Keep lower machinery subordinate.
        gain('fixture',[4770,4771,4772,4784,4785],1.6)
        gain('model',[671,372,373],1.35)
    if m=='t1_sour':
        # Wall sconces at the two mouths of the shaded arcades.
        gain('model',[1181,1182,1183,1184,492,493,494,1192],1.45)
    if m=='t3_hevil':
        # Mirror the rhythm on both sides of the bridge. Leave sun and lower door intact.
        gain('fixture',[7259],2.5)
        gain('fixture',[7179,7187,7337,7345,7148,7156,7374,7382],1.65)
    scene['sources']=list(lamps.values())
    return True


def review(m,files):
    path=m+'.lightscene.json'
    old=json.loads((BASE/'maps'/path).read_bytes())
    old['sources']=[x for x in old['sources'] if 'effect' not in x['origin']]
    new=json.loads((ROOT/'maps'/path).read_bytes())
    a=np.load(SCAN/(m+'.npz'))
    p=a['p']
    w=bg.bsp.Bsp(m,files)
    raw=bg.bsp.read_member(files,'maps/'+m+'.bsp')
    space=Space(bg.bsp.bsp_lumps(raw),w.shader_cflags)
    g=bg.Geometry(w,reflectance())
    orig={s['id']:s for s in old['sources']}
    changed=[s for s in new['sources'] if s!=orig.get(s['id'])]
    for s in changed:
        if s['id'] in orig:continue
        e=s['emitter']
        c=np.array(e['center'],float)
        n=np.array(e['direction'],float)
        q=c+np.array([[x,y,0] for x in [-.4,0,.4] for y in [-.4,0,.4]])*[*e['size'],0]
        _,d=g.trace(q,np.tile(n,(len(q),1)))
        if any(space.leaf(x)[0]<0 or any(max(v)<=0 for _,v in space.nearby(x,.125)) for x in q) or d.min()<16:
            raise ValueError((s['id'],d))
    assert not any('cookie' in x['emitter'] for x in new['sources'])
    def evaluate(scene):
        return bg.bake(g,scene,{},p)[:,0]@Y*.282094792e-4
    before=evaluate(old)
    after=evaluate(new)
    delta=after-before
    idx=a['clusters'][np.array(VIEWS[m])-1]
    print(m,len(p),len(changed),sum(delta>.001),sum(delta<-.001),
          np.round([delta.min(),delta.max()],4),np.column_stack([before,after])[idx].round(4).tolist(),flush=True)
    np.savez(ROOT/(m+'.npz'),p=p,before=before,after=after)


if __name__=='__main__':
    publish(edit=edit)
    files=bg.bsp.archive_view()
    for m in VIEWS:review(m,files)
