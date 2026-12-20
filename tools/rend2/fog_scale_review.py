"""Disposable sparse grids and hidden SP runs for the fogScale review."""
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path('build/fog').resolve()
MAPS = {'hoth2':[6096,-3040,1508,0,-12], 'taspir1':[-1624,1432,2616,180,-12],
        't1_rail':[5792,0,200,0,-12]}
SCALES = [0,.05,.15,.3,1]
def bake(repo):
    from projects.relighting import bake_grid as bg
    files = bg.bsp.archive_view()
    manifest = json.loads((repo/'build/relighting/stage07/review/manifest.json').read_bytes())
    for m,p in MAPS.items():
        name = m+'.lightscene.json'
        raw = (repo/'build/relighting/rooms4/maps'/name).read_bytes()
        ids = manifest[m]['fogOff']
        for iso in ([False,True] if m=='hoth2' else [False]):
            baseline = None
            for k in [*SCALES,None]:
                tag = ('i' if iso else 's')+str(k)
                bg.ROOT = ROOT/tag/'maps'
                bg.ROOT.mkdir(parents=True,exist_ok=True)
                scene = json.loads(raw)
                lamps = [s for s in scene['sources'] if s['id'] in ids]
                assert len(ids)==len(lamps)
                if iso:
                    scene['sources'] = lamps[:1]
                    lamps[0]['channels'].update(specular=False,shadows=False)
                for s in lamps:
                    s['channels']['fog'] = k is not None
                    if k is not None:
                        s['fogScale'] = k
                (bg.ROOT/name).write_bytes(raw if k is None and not iso else json.dumps(scene).encode())
                bg.generate(m,files,True,pilot_points=[p[:3]],output=bg.ROOT)
                grid = json.loads((bg.ROOT/m/'lighting/grid.json').read_bytes())
                assert grid['sceneSha256']==hashlib.sha256((bg.ROOT/name).read_bytes()).hexdigest()
                assert baseline in (None,grid['arraySha256'])
                baseline = grid['arraySha256']
                print(tag,m,grid['sceneSha256'],baseline,flush=True)

if __name__=='__main__' and sys.argv[1]=='bake':
    bake(Path(sys.argv[2]))

def settings(tag, label, auto=False, enable=True, vol=2, guard=0, perf=False):
    inspect=not auto
    cfg = dict(r_mode=-1,r_customwidth=416,r_customheight=234,r_swapInterval=0,
        com_maxfps=60,com_maxfpsMinimized=60,com_maxfpsUnfocused=60,in_mouse=0,in_nograb=1,
        r_hdr=1,r_toneMap=1,r_linearLighting=1,r_overBrightBits=0,r_pbrPhysical=1,r_cameraMode=2,
        r_autoExposure=1,r_gameplayAutoExposure=1,r_specularMapping=1,r_cubeMapping=1,r_ssr=1,
        r_lightScene=2,r_lightSceneLocal=1,r_lightSceneCookies=1,
        r_lightSceneReflections=1,r_lightSceneFog=1,r_lightSceneShadows=1,r_lightSceneBackground=1,
        r_lightSceneDome=1,r_lightSceneDirectional=1,r_lightSceneGrid=1,r_lightSceneGridGuard=0,
        r_entityLightGrid=2,r_entityLightProbes=1,r_ltcAreaLights=1,r_ltcAutoAreaLights=1,
        r_ltcMaxLights=64,r_ltcStaticShadows=2,r_forwardPlus=1,r_dynamiclight=1,r_dlightMode=2,
        r_depthPrepass=1,r_drawfog=1,r_volumetricFog=2,r_volumetricAreaLights=1,
        r_volumetricFogDlightShadows=1,r_volumetricFogDlightScale=1,r_volumetricFogStaticScale=0,
        r_spotLights=1,r_spotLightCookies=2,r_motionBlur=0,r_picmip=2,r_shaderProgramLazy=1,
        r_shaderProgramCache=1,r_shaderCompileProcesses=0,con_notifytime=-1,cg_fov=80)
    if inspect:
        cfg.update(r_cameraMode=1,r_cameraAperture=8,r_cameraISO=100,r_cameraShutterSeconds=.016,
                   r_autoExposure=0,r_gameplayAutoExposure=0)

    cfg.update(r_lightSceneGridGuard=guard,r_volumetricFog=vol,r_lightSceneMeter=0,r_lightSceneGridTrace=0)
    if label!='base':
        cfg.update(r_lightSceneFogScaleEnable=int(enable))
    if tag.startswith('i'):
        cfg.update(r_volumetricFogTemporal=0,r_volumetricFogHeight=1,r_volumetricFogHeightBase=1600)
    if perf:
        cfg.update(com_maxfps=0,com_maxfpsMinimized=0,com_maxfpsUnfocused=0)
    return cfg


def command(run,home,logfile=1):
    cmd=[str(run/'openjk_sp.x86_64.exe')]
    game=Path('C:/Program Files (x86)/Steam/steamapps/common/Jedi Academy/GameData')
    for k,v in dict(r_hiddenWindow=1,r_offscreenPresent=1,r_fullscreen=0,cl_renderer='rdsp-rend2',
                    fs_basepath=game,fs_homepath=home.parent,fs_game='OpenJK',
                    s_initsound=0,com_bootlogo=0,logfile=logfile).items():
        cmd+=['+set',k,str(v)]
    si=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,wShowWindow=subprocess.SW_HIDE)
    return cmd,si


def capture(repo,label,tag,auto=False,enable=True,vol=2,guard=0,perf=False):
    run = ROOT/label
    home = run/'home/OpenJK'
    home.mkdir(parents=True)
    for name in ('openjk_sp.x86_64.exe','rdsp-rend2_x86_64.dll','rend2_glslc.exe','SDL2.dll','jagamex86_64.dll'):
        src = Path('build/vs/Release')/name
        if name=='SDL2.dll':
            src=repo/'build/ls-local-isolated2'/name
        if label=='base' and name.startswith('rdsp'):
            src=Path('build/original.dll')
        shutil.copy2(src,run/name)
    shutil.copy2(run/'jagamex86_64.dll',home)
    cache = ROOT/'base/home/OpenJK/glslcache'
    if label!='base' and cache.exists():
        shutil.copytree(cache,home/'glslcache')
    maps = ['hoth2'] if tag.startswith('i') else list(MAPS)
    source = ROOT/tag/'maps'
    if label.startswith('rooms'):
        maps=['taspir1']
        source=ROOT/'rooms'/tag/'maps'
    hashes=[]
    with zipfile.ZipFile(home/'zz_fog.pk3','x',zipfile.ZIP_DEFLATED) as z:
        for m in maps:
            scene=source/(m+'.lightscene.json')
            if label=='broken' and m!='hoth2':
                if m=='taspir1':
                    z.writestr('maps/'+scene.name,scene.read_bytes().replace(b'"fogScale": 0.15',b'"fogScale": null',1))
                continue
            hashes.append(hashlib.sha256(scene.read_bytes()).hexdigest())
            for f in [scene,*(source/m/'lighting').glob('grid.*')]:
                z.write(f,f.relative_to(source.parent))
    cfg=settings(tag, label, auto, enable, vol, guard, perf)
    (home/'openjk_sp.cfg').write_text(''.join(f'set {k} "{v}"\n' for k,v in cfg.items()))
    intro=['wait 15']
    for m in maps:
        pos='fxcam '+' '.join(map(str,MAPS[m]))
        cmds=['developer 0','set helpUsObi 1','fixedtime 16','devmap '+m,'wait 103','set helpUsObi 1',
              'fixedtime 16','cam_disable','lock_disable','exitview','god','notarget','noclip',
              'cg_draw2D 0','cg_drawGun 0','fx_freeze 2','r_captureShaderTime 1000','wait 10',
              'developer 1','cg_thirdPerson 0',pos,'wait 21',pos,'wait 18',pos,'wait 20','echo SAMPLE_'+m]
        if perf:
            cmds+=['developer 0','wait 100','echo PROFILING']
            cmds+=['wait 16','r_vfogLightStats']*32
        else:
            if label=='verify':
                cmds+=['r_vfogLightVerify','wait 8']
            cmds+=['r_lightSceneInfo','r_vfogLightStats','r_lightSceneMeter 50','wait 3',
                   'screenshot_tga '+m,'wait 4','r_lightSceneMeter 0']
            if guard or label=='broken':
                cmds+=['r_lightSceneReload','wait 20','r_lightSceneInfo','r_vfogLightStats']
        if label.startswith('rooms'):
            for i,view in enumerate(ROOMS):
                cam='fxcam '+' '.join(map(str,view))
                cmds+=['cam_disable',cam,'wait 21',cam,'wait 18',cam,'wait 20',
                       'echo ROOM_'+str(i),'r_lightSceneMeter 50','wait 3',
                       'screenshot_tga room'+str(i),'wait 4','r_lightSceneMeter 0']
        cmds+=['fx_freeze 0','echo END_'+m]
        (home/(m+'.cfg')).write_text('\n'.join(cmds)+'\n')
        intro+=['exec '+m+'.cfg','wait 6']
    (home/'autoexec_sp.cfg').write_text('\n'.join(intro+['echo FOG_DONE','quit'])+'\n')
    cmd,si=command(run,home)
    with (run/'console.txt').open('w') as log:
        subprocess.run(cmd,cwd=run,startupinfo=si,stdout=log,stderr=subprocess.STDOUT,timeout=480,check=True)
    log=(home/'qconsole.log').read_text(errors='replace')
    assert 'FOG_DONE' in log and all(h in log for h in hashes)
    assert perf or all((home/'screenshots'/(m+'.tga')).exists() for m in maps)
    print(label,flush=True)

if __name__=='__main__' and sys.argv[1]=='run':
    cases=dict(finaloff=('s0.15',False,False),finalzero=('s0',),verify=('s0.15',),
               cpu0=('s0.15',False,False,2,0,True),cpu1=('s0.15',False,True,2,0,True),
               base=('s0.15',False,False),off=('s0.15',False,False),aa=('s0',),guard=('s0.15',False,True,2,1),
               broken=('s0.15',),dry0=('s0',False,True,0),dry1=('s1',False,True,0))
    for k in map(str,[*SCALES,None]):
        cases['manual'+k]=('s'+k,)
        cases['auto'+k]=('s'+k,True)
        cases['iso'+k]=('i'+k,)
    for label in sys.argv[3:] or [key for key in cases if key!='autoNone']:
        capture(Path(sys.argv[2]),label,*cases[label])

ROOMS=[[-1456,1960,1336,270,-12],[-4800,840,1344,180,-12]]
if __name__=='__main__' and sys.argv[1]=='rooms':
    from projects.relighting import bake_grid as bg
    files=bg.bsp.archive_view()
    grids=set()
    for k in SCALES:
        tag='s'+str(k)
        bg.ROOT=ROOT/tag/'maps'
        output=ROOT/'rooms'/tag/'maps'
        bg.generate('taspir1',files,True,pilot_points=[p[:3] for p in [MAPS['taspir1'],*ROOMS]],output=output)
        grids.add(bg.sha((output/'taspir1/lighting/grid.bin').read_bytes()))
        assert len(grids)==1
        capture(Path(sys.argv[2]),'rooms'+str(k),tag,auto=True)
