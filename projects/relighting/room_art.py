"""Hand-authored deltas for the interior survey. Inputs stay immutable."""
import json
import numpy as np
from .room_scan import ROOT,SOURCE,bg,Y
from .room_tour import VIEWS
from .export_lightscene import check
from .grid_positions import Space

ICE=[.67,.82,1]
WHITE=[.88,.94,1]
WARM=[1,.83,.57]

def revise(m):
    name=m+'.lightscene.json'
    data=(SOURCE/name).read_bytes()
    assert bg.sha(data)==str(np.load(ROOT/(m+'.npz'))['sha'])
    scene=json.loads(data)
    index={s['id']:s for s in scene['sources']}
    faces=json.loads((ROOT/'atlas'/m/'faces.json').read_bytes())

    def rect(i,role,c,size,nits,reach,rgb,axis=(0,0,-1),right=(1,0,0),proxy=False):
        scene['sources'].append(dict(id=f'{role}-{i}',rangeWorld=reach,
            origin=dict(kind='manual',surface=i,shader=faces[str(i)][0]),
            channels=dict(objects=True,direct=True,indirect=not proxy,specular=not proxy,
                          shadows=not proxy,fog=False),
            colorY1=(np.array(rgb)/(rgb@Y)).tolist(),
            emitter=dict(kind='rect',center=list(c),direction=bg.unit(np.array(axis,float)).tolist(),
                         right=list(right),size=size,luminanceNits=nits)))

    def floor(i,c,size,nits,reach,rgb):
        rect(i,'room-return',c,size,nits,reach,rgb,(0,0,1),proxy=True)

    if m=='t3_stamp':
        rect(2941,'cage',[-4280,-3648,179],[12,12],790000,168,[1,.78,.34])
    if m=='t3_byss':
        # Two banks of five hanging luminaires. Keep the central aisle softer.
        for i in range(5577,5587):
            s=index[f'fixture-{i}']
            s['rangeWorld']=1360
            s['emitter']['center'][2]=548
            s['emitter']['luminanceNits']=[34700,35100,42600,53000,82000,
                                           29400,33200,46900,46900,46900][i-5577]
            s['colorY1']=(np.array(WHITE)/(WHITE@Y)).tolist()
    if m=='t1_fatal':
        for i in (231,233,197,199):
            index[f'coolant-{i}']['emitter']['luminanceNits']*=3.6
        # Warm daylight reflected by the gallery deck between the coloured pipes.
        for y in (-1152,-896,-640):
            rect(8547,f'deck-{abs(y)}',[-3712,y,4690],[216,244],14700,340,
                 [1,.92,.81],(0,0,1),proxy=True)
        floor(8524,[512,-944,4806],[228,235],11200,300,WHITE)
    if m=='hoth3':
        # Retain the existing tubes and fog. Snow and the pale deck scatter upward.
        floor(10332,[9776,-672,-178],[350,346],10300,370,ICE)
        floor(10148,[9460,-1215,-182],[306,402],7400,352,ICE)
        floor(10147,[10070,-3184,-182],[288,338],5800,334,ICE)
        floor(11453,[4460,-1232,422],[236,308],11300,295,ICE)
    if m=='vjun1':
        # Vertical pair on opposite sides of the console. Keep the blue local.
        for i,x,sign in [(12424,6298,-1),(12431,6118,1)]:
            rect(i,'monitor',[x,4072,784],[54,76],13400,231,[.18,.39,1],
                 (sign,0,-.124),(0,1,0))
        floor(5885,[7320,5280,646],[288,345],12500,304,WARM)
    if m=='vjun2':
        # Green spill from the rectangular portal on the shiny landing.
        floor(13563,[-64,1024,5062],[120,116],12400,182,[.55,1,.66])
        floor(9175,[1490,476,198],[206,48],16200,220,[.73,1,.92])
    if m=='vjun3':
        for i,x,sign in [(375,-7740,1),(446,-7900,-1)]:
            rect(i,'arch',[x,600,3545],[94,15],74500,264,WHITE,
                 (sign*.48,0,-1),(0,1,0))
        # A segmented annulus. The two concentric red steps read as a single band.
        for j in range(8):
            x,y=np.cos(j*np.pi/4),np.sin(j*np.pi/4)
            rect(21,f'egg-rim-{j}',[-10368+118*x,-3456+118*y,4044],
                 [86,19],23500,232,[1,.072,.05],(.65*x,.65*y,1),(-y,x,0))
    if m=='t2_dpred':
        for x,i in [(2528,9006),(3624,8995)]:
            rect(i,'through-grid',[x,-2740,318],[152,255],10600,320,WHITE,proxy=True)
        for i,y in [(10436,-3936),(10438,-4064)]:
            rect(i,'chart',[-466,y,830],[83,88],11200,373,[.5,.66,1],(1,0,-.25),(0,1,0))
    if m=='taspir2':
        for i in (8166,8169,8170):
            s=index[f'panel-{i}-0']
            s['emitter']['center'][2]=-230
            s['emitter']['luminanceNits']*=2.5
    check(scene)
    return scene


def verify(m,scene,files):
    w=bg.bsp.Bsp(m,files)
    raw=bg.bsp.read_member(files,'maps/'+m+'.bsp')
    space=Space(bg.bsp.bsp_lumps(raw),w.shader_cflags)
    geom=bg.Geometry(w,np.ones((32,3)))
    old=json.loads((SOURCE/(m+'.lightscene.json')).read_bytes())
    original={s['id']:s for s in old['sources']}
    changes=[s for s in scene['sources'] if original.get(s['id'])!=s]
    rects=[s for s in changes if s['emitter']['kind']=='rect']
    p=np.array([s['emitter']['center'] for s in rects])
    d=np.array([s['emitter']['direction'] for s in rects])
    _,t=geom.trace(p,d)
    blocked=[]
    for point,dist,s in zip(p,t,rects):
        if space.leaf(point)[0]<0 or any(max(b)<=0 for _,b in space.nearby(point,.125)) or dist<32:
            blocked.append((s['id'],round(float(dist),2)))
    print(m,len(changes),'blocked',blocked,flush=True)
    return not blocked


if __name__=='__main__':
    import sys
    dst=ROOT/'final/sources'
    dst.mkdir(parents=True,exist_ok=True)
    files=bg.bsp.archive_view()
    for m in sys.argv[1:] or list(VIEWS):
        scene=revise(m)
        if m!='t1_inter' and not verify(m,scene,files):raise ValueError(m)
        (dst/(m+'.lightscene.json')).write_bytes(json.dumps(scene,sort_keys=True,
            separators=(',',':'),allow_nan=False).encode('ascii'))
