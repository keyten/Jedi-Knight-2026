"""Contact sheets of physical anchors, only hidden SP with a private profile."""
import json, sys, math, shutil, subprocess
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from . import bake_grid as bg

OUT=Path('build/relighting/rooms9')
BASE=OUT.parent/'sh8/input'
TARGETS={
't3_stamp':'lift-2932 lift-2953 cage-2941 lintel-2901 fixture-6595 fixture-2994 model-689-0 gate-task-2943',
't2_dpred':'fixture-9307 fixture-9334 fixture-9327 fixture-9147 model-2060-0 model-985-0 model-1671-0 fixture-9235',
't3_hevil':'fixture-7554 fixture-7555 fixture-7530 fixture-7485 fixture-7568 fixture-7637 fixture-7572 model-809-0',
't1_surprise':'model-1305-0 fixture-4699 fixture-4714 fixture-4702 model-629-0 model-378-0 model-387-0 model-358-0',
't1_rail':'rail-4671 rail-6977 aisle-9019-3 rail-4635 rail-8925 rail-4766 rail-6968 rail-184'}

def views(m):
    doc=json.loads((BASE/'maps'/(m+'.lightscene.json')).read_bytes())
    src={s['id']:s for s in doc['sources']}
    files=bg.bsp.archive_view()
    g=bg.Geometry(bg.bsp.Bsp(m,files),np.ones((32,3)))
    data=OUT.parent/'sh8/field'
    p=np.load(data/(m+'.npz'))['p'][np.load(data/'near'/(m+'.npz'))['clear']]
    tour=[]
    for key in TARGETS[m].split():
        e=src[key]['emitter']
        c=np.array(e['center']) if 'center' in e else np.add(e['start'],e['end'])/2
        n=np.array(e.get('direction',[0,0,-.2]))
        dirs=bg.sphere(768)
        a=np.vstack([p,np.vstack([c+r*dirs for r in (65,120,190,260)])])
        d=a-c
        lengths=np.linalg.norm(d,axis=1)
        score=abs(lengths-190)+85*abs(bg.unit(d)@n-.68)+40*abs(bg.unit(d)[:,2])
        score[len(p):]+=39
        ids=np.argsort(score)[:2700]
        _,t=g.trace(a[ids],bg.unit(-d[ids]))
        _,s=g.trace(np.broadcast_to(c,d[ids].shape),bg.unit(d[ids]))
        j=ids[np.argmin(score[ids]+(lengths[ids]-t>5)*1e4+(s<lengths[ids]+14)*500)]
        f=bg.unit(c-a[j])
        tour.append([*a[j].round(2),round(math.degrees(math.atan2(f[1],f[0])),2),round(-math.degrees(math.asin(f[2])),2)])
    return tour

def capture(label,variant,names):
    from . import stage07_capture as sp
    sp.GAME=Path('../OpenJK/build-rend2').resolve()
    sp.BIN=Path.home()/'.codex/worktrees/sh-interiors/OpenJK-rend2/build/msvc/Release'
    assert b'r_hiddenWindow' in (sp.BIN/'openjk_sp.x86_64.exe').read_bytes()
    cam=OUT/'tour.json'
    if not cam.exists():
        cam.write_text(json.dumps({m:views(m) for m in TARGETS},indent=2))
    if variant=='before':
        (OUT/'before/maps').mkdir(exist_ok=True,parents=True)
        for m in names:
            path=Path('maps')/(m+'.lightscene.json')
            shutil.copyfile(BASE/path,OUT/'before'/path)
    run=subprocess.run
    def hidden(cmd,**kw):
        si=kw['startupinfo']
        if (Path(cmd[0]).name!='openjk_sp.x86_64.exe' or not si.dwFlags&subprocess.STARTF_USESHOWWINDOW
            or si.wShowWindow!=subprocess.SW_HIDE or kw['creationflags']!=subprocess.CREATE_NO_WINDOW
            or any(cmd[cmd.index(k)+1]!=v for k,v in [('r_hiddenWindow','1'),('r_offscreenPresent','1'),('r_fullscreen','0')])):
            raise RuntimeError('hidden SP required')
        return run(cmd,**kw)
    from unittest.mock import patch
    with patch.object(sp.subprocess,'run',hidden):
        sp.capture(label,variant,names,root=OUT,mod='RoomsNine',tour=json.loads(cam.read_text()),
                   settings=dict(r_lightSceneGrid=0,r_lightSceneFogScaleEnable=1,r_customwidth=640,r_customheight=360),
                   after_load=['r_lightSceneGrid 0','r_lightSceneFogScaleEnable 1','wait 20'])
def sheet(label,m):
    shots=OUT/label/'home/RoomsNine/screenshots'
    tiles=Image.new('RGB',(4*298,2*190))
    for i,key in enumerate(TARGETS[m].split()):
        pic=Image.open(shots/(m+'-'+str(i)+'.tga')).convert('RGB')
        x,y=i%4*298,i//4*190
        tiles.paste(pic.resize((298,168)),(x,y+21))
        ImageDraw.Draw(tiles).text((x+2,y+2),m+' '+key)
    tiles.save(OUT/(label+'-'+m+'.jpg'),quality=94)
if __name__=='__main__':
    label,variant,*names=sys.argv[1:]
    OUT.mkdir(exist_ok=True)
    if not names:names=list(TARGETS)
    if variant!='sheet':capture(label,variant,names)
    for m in names:sheet(label,m)
