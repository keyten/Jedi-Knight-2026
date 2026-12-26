"""Sparse SP review, separate from shipping grids. Run as a module from repo root."""
from pathlib import Path
import csv,json,sys,math
from .pass2_tour import route
from . import bake_grid as bg

root=Path('build/relighting')
out=root/'rooms8-sp'
peaks={r['map']:list(map(float,r['peakAt'].split())) for r in csv.DictReader((root/'rooms8/summary.csv').open())}
names=sorted(p.name.split('.')[0] for p in (root/'rooms8/maps').glob('*.lightscene.json'))
order=['t3_rift']+sorted(set(peaks)-{'t3_rift'})+sorted(set(names)-set(peaks))
def poses(m):
    v=[p[:5] for _,p in route(m)]
    if m in peaks:
        a=peaks[m]
        v.insert(0,a+[{'t1_fatal':270,'t3_rift':45,'hoth3':90}.get(m,0),5,'actor'])
    if m=='t3_rift': v.insert(1,[2271.5,6751.5,2963, -47,-22])
    if m=='t1_fatal': v.insert(1,[-160.5,223.5,4807.5,-90,33])
    return v
if __name__=='__main__' and sys.argv[1]=='bake':
    files=bg.bsp.archive_view()
    for m in order:
        for label in (['rooms8','rooms7'] if m in peaks else ['rooms8']):
            bg.ROOT=root/label/'maps'
            folder=out/label/'maps'
            if (folder/m/'lighting/grid.json').exists(): continue
            try:
                bg.generate(m,files,True,pilot_points=[[x,y,z+h] for x,y,z,*_ in poses(m) for h in (-48,-24,0,24,48)],output=folder)
            except Exception as exc:
                print('FAILED',m,label,repr(exc),flush=True)

if __name__=='__main__' and sys.argv[1]=='targets':
    from .rooms8_views import VIEWS,camera,AUDIT,SCAN,reflectance,np
    cameras={}
    files=bg.bsp.archive_view()
    for m in peaks:
        g=bg.Geometry(bg.bsp.Bsp(m,files),reflectance())
        faces=json.loads((SCAN/'atlas'/m/'faces.json').read_bytes())
        points=np.load(AUDIT/(m+'.npz'))['p']
        cameras[m]=[]
        for i in VIEWS[m]:
            _,_,p,f=camera(m,i,faces,points,g)
            cameras[m].append([round(float(a),3) for a in [*p,math.degrees(math.atan2(f[1],f[0])),-math.degrees(math.asin(f[2]))]])
    (out/'targets.json').write_text(json.dumps(cameras,indent=2))

def pair(home,maps):
    """Stage 7 at map load. Replace only the isolated loose inputs during warmup."""
    import threading,time,shutil
    def stage(m,label):
        folder=out/label/'maps'
        for f in [*(folder/m/'lighting').glob('grid.*'),folder/(m+'.lightscene.json')]:
            dst=home/f.relative_to(folder.parent)
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,dst)
    for m in maps: stage(m,'rooms7')
    def watch():
        log=home/'qconsole.log'
        while not log.exists(): time.sleep(.1)
        with log.open('rb') as stream:
            pending=b''
            for m in maps:
                marker=('CHECK_'+m+'-0').encode()
                while marker not in pending:
                    time.sleep(.01)
                    pending=pending[-100:]+stream.read()
                stage(m,'rooms8')
                pending=b''
    threading.Thread(target=watch,daemon=True).start()

if __name__=='__main__' and sys.argv[1]=='capture':
    from . import stage07_capture as sp
    import os
    sp.GAME=Path('../OpenJK/build-rend2').resolve()
    sp.BIN=Path(os.environ.get('SP_BIN',Path.home()/'.codex/worktrees/sh-half/OpenJK-rend2/build/msvc/Release'))
    label,variant,*maps=sys.argv[2:]
    assert variant in ('rooms7','rooms8') and set(maps)<=set(names)
    assert b'r_hiddenWindow' in (sp.BIN/'openjk_sp.x86_64.exe').read_bytes()
    for m in maps:
        f=Path('maps',m+'.lightscene.json')
        assert (out/variant/f).read_bytes()==(root/variant/f).read_bytes()
    tour={m:poses(m) for m in maps}
    for m,v in tour.items():
        if m not in peaks:
            v.insert(0,v[0][:5]+['actor'])
    if label.startswith('retry') and 't3_stamp' in maps:
        tour['t3_stamp']=[[-4836,1088,560,315,-12,'actor'],[-4836,1088,600,0,-20],
                          [-4608,740,600,90,-12],[-4380,1088,584,180,0]]
    points={}
    if 't1_inter' in maps:
        points={m:[] for m in maps}
        points['t1_inter']=[[x,y,z] for x,y,*_ in poses('t1_inter') for z in (120,127,128,132)]
    compare=label.startswith('pair')
    if compare:
        assert variant=='rooms8' and set(maps)<=set(peaks)
        targets=json.loads((out/'targets.json').read_bytes())
        for m in maps:
            tour[m]=[poses(m)[0],*targets[m],*poses(m)[-3:]]
    extras={}
    if 'kor1' in maps:
        import hashlib
        path='maps/kor1.bsp'
        data=bg.bsp.read_member(bg.bsp.archive_view(),path)
        assert hashlib.sha256(data).hexdigest()==json.loads((root/variant/'maps/kor1.lightscene.json').read_bytes())['bspSha256']
        extras[path]=data
    sp.capture(label,variant,maps,extras=extras,points=points,inspect=compare,paired=pair if compare else None,root=out,mod='RoomsReview',tour=tour,settle=120,
        after_load=['r_volumetricFogStaticScale 0','r_lightSceneFogScaleEnable 1','r_lightSceneGridGuard 0',
                    'cg_thirdPersonVertOffset -12',
                    *(['r_cameraMode 1','r_autoExposure 0','r_gameplayAutoExposure 0',
                       'r_cameraAperture 8','r_cameraISO 100','r_cameraShutterSeconds 0.016'] if compare else []),
                    'wait 70','r_cameraMode','r_autoExposure','r_volumetricFogStaticScale','r_lightSceneFogScaleEnable','r_lightSceneGridGuard'],
        settings=dict(r_lightSceneGridGuard=0,r_lightSceneFogScaleEnable=1,r_lightSceneGridRefine=0,
            r_customwidth=480,r_customheight=270,com_maxfps=150,com_maxfpsUnfocused=150,com_maxfpsMinimized=150))
