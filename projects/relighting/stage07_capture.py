"""Integrated, hidden SP only. Run in disposable home paths."""
import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from .stage07_grid import ROOT, MAPS, SPECIAL, SOURCE, poses

BIN = Path('build/msvc/Release')
GAME = Path('C:/Program Files (x86)/Steam/steamapps/common/Jedi Academy/GameData')


def capture(label, variant, maps, inspect=False, *, tour=None, points=None, root=ROOT, settings=None, mod="OpenJK", settle=0, after_load=(), paired=None, extras=None, shader_cache=None, package="zz_stage07.pk3"):
    assert label.isalnum() and variant.isalnum() and set(maps)<=set(MAPS)
    run = (root/label).resolve()
    home = run/'home'/mod
    home.mkdir(parents=True)
    if shader_cache and shader_cache.is_dir():
        shutil.copytree(shader_cache, home/"glslcache")
    for name in ('openjk_sp.x86_64.exe','rdsp-rend2_x86_64.dll','rend2_glslc.exe','SDL2.dll','jagamex86_64.dll'):
        src = BIN/name if name!='SDL2.dll' else Path('build/ls-local-isolated2')/name
        shutil.copy2(src,run)
    shutil.copy2(run/'jagamex86_64.dll',home)
    enabled = variant!='legacy'
    def inputs(m):
        return root/(variant if enabled and (variant!='gate' or m=='t3_stamp') else 'pass2')/'maps'
    if paired:
        paired(home,maps)
    elif package is None:
        for m in maps:
            source=inputs(m)
            target=home/"maps"/m/"lighting"
            target.mkdir(parents=True)
            shutil.copyfile(source/(m+".lightscene.json"),home/"maps"/(m+".lightscene.json"))
            for f in (source/m/"lighting").glob("grid.*"):
                shutil.copyfile(f,target/f.name)
    else:
        if Path(package).name != package or not package.endswith(".pk3"):
            raise ValueError(package)
        with zipfile.ZipFile(home/package,'x',zipfile.ZIP_DEFLATED) as z:
            for path,data in (extras or {}).items():
                z.writestr(path,data)
            for m in maps:
                source=inputs(m)
                if m in ('kor1','kor2','yavin2') and not (source/m/'lighting/grid.json').exists():
                    scene=source/(m+'.lightscene.json')
                    z.write(scene if scene.exists() else SOURCE/scene.name,'maps/'+scene.name)
                else:
                    for f in [source/(m+'.lightscene.json'),*(source/m/'lighting').glob('grid.*')]:
                        z.write(f,f.relative_to(source.parent))
    cfg = dict(r_mode=-1,r_customwidth=416,r_customheight=234,r_swapInterval=0,
        com_maxfps=60,com_maxfpsMinimized=60,com_maxfpsUnfocused=60,in_mouse=0,in_nograb=1,
        r_hdr=1,r_toneMap=1,r_linearLighting=1,r_overBrightBits=0,r_pbrPhysical=1,r_cameraMode=2,
        r_autoExposure=1,r_gameplayAutoExposure=1,r_specularMapping=1,r_cubeMapping=1,r_ssr=1,
        r_lightScene=2 if enabled else 0,r_lightSceneLocal=1,r_lightSceneCookies=1,
        r_lightSceneReflections=1,r_lightSceneFog=1,r_lightSceneShadows=1,r_lightSceneBackground=1,
        r_lightSceneDome=1,r_lightSceneDirectional=1,r_lightSceneGrid=1,r_lightSceneGridGuard=1,
        r_entityLightGrid=2,r_entityLightProbes=1,r_ltcAreaLights=1,r_ltcAutoAreaLights=1,
        r_ltcMaxLights=64,r_ltcStaticShadows=2,r_forwardPlus=1,r_dynamiclight=1,r_dlightMode=2,
        r_depthPrepass=1,r_drawfog=1,r_volumetricFog=2,r_volumetricAreaLights=1,
        r_volumetricFogDlightShadows=1,r_volumetricFogDlightScale=1,r_volumetricFogStaticScale=0,
        r_spotLights=1,r_spotLightCookies=2,r_motionBlur=0,r_picmip=2,r_shaderProgramLazy=1,
        r_shaderProgramCache=1,r_shaderCompileProcesses=0,con_notifytime=-1,cg_fov=80)
    if inspect:
        cfg.update(r_cameraMode=1,r_cameraAperture=8,r_cameraISO=100,r_cameraShutterSeconds=.016,
                   r_autoExposure=0,r_gameplayAutoExposure=0)
    if settings: cfg.update(settings)
    (home/'openjk_sp.cfg').write_text(''.join(f'set {k} "{v}"\n' for k,v in cfg.items()))
    intro=['wait 15']
    shots=[]
    for m in maps:
        cmds=['developer 0','set helpUsObi 1','fixedtime 16','devmap '+m,'wait 103','set helpUsObi 1',
              'fixedtime 16',*after_load,'cam_disable','lock_disable','exitview','god','notarget','noclip',
              'cg_draw2D 0','cg_drawGun 0','fx_freeze 2','r_captureShaderTime 1000','wait 10',
              *(['cg_thirdPerson 1'] if m in SPECIAL else ['developer 1','cg_thirdPerson 0']),
              'cg_thirdPersonRange 90','r_pbrInfo','r_ssr','r_cubeMapping']
        views=tour[m] if tour else poses(m)
        if not tour and inspect and m=='t3_stamp':
            views=views+[
                [-4608,740,600,90,-12],[-4608,780,860,90,20],
                [-4836,1088,600,0,-20],[-4380,1088,584,180,0],
                [-4608,920,180,90,-36],[-4608,1030,700,270,-15]]
        for i,p in enumerate(views):
            x,y,z,yaw,pitch=p[:5]
            actor=(not tour and m in SPECIAL and i<len(poses(m))) or (tour and len(p)>5 and p[5]=='actor')
            if actor and tour: cmds+=['cg_thirdPerson 1','cg_thirdPersonRange 60']
            if not actor: cmds+=['developer 1','cg_thirdPerson 0']
            pos=('setviewpos '+' '.join(map(str,[x,y,z+24,yaw,pitch])) if actor else
                 'fxcam '+' '.join(map(str,p)))
            stem=m+'-'+str(i)
            cmds+=['echo CHECK_'+stem,'cam_disable',pos,'wait 21',pos,'wait 18',pos,'wait '+str(settle if actor and settle else 5),
                   'r_lightSceneInfo','screenshot_tga '+stem,'wait 4']
            if paired and actor:
                point='r_lightSceneInfo '+' '.join(map(str,[x,y,z]))
                cmds+=['r_lightSceneGridTrace 1','wait 3',point,'r_lightSceneGridTrace 0',
                       'wait 20','screenshot_tga '+m+'-control','wait 8','r_lightSceneReload','wait 24',
                       'r_lightSceneGridTrace 1','wait 3',point,'r_lightSceneGridTrace 0','screenshot_tga '+m+'-new','wait 5']
                shots.extend([m+'-control',m+'-new'])
            if actor:
                cmds+=['r_lightSceneInfo '+' '.join(map(str,[x,y,z]))]
            shots.append(stem)
        if points and points[m]:
            if settle: cmds+=['r_lightSceneGridTrace 1']
            cmds+=['r_lightSceneInfo '+' '.join(map(str,p)) for p in points[m]]
            if settle: cmds+=['r_lightSceneGridTrace 0']
        if not tour and m=='t3_stamp':
            cmds += [f'r_lightSceneInfo {x} {y} 560' for x in (-4836,-4780,-4608,-4436,-4380)
                     for y in (960,1024,1088,1120)]
            if inspect:
                cmds += ['developer 0','r_speeds 100','wait 65','r_speeds 0',
                         'r_lightSceneReload','wait 12','r_lightSceneInfo']
        if settle:
            cmds+=['r_lightSceneGridTrace 1']+['r_lightSceneInfo '+' '.join(map(str,p[:3])) for p in views]+['r_lightSceneGridTrace 0']
        cmds+=['fx_freeze 0','cg_thirdPerson 0']
        (home/(m+'.cfg')).write_text('\n'.join(cmds)+'\n')
        intro+=['exec '+m+'.cfg','wait 6']
    (home/'autoexec_sp.cfg').write_text('\n'.join(intro+['echo STAGE07_DONE','quit'])+'\n')
    cmd=[str(run/'openjk_sp.x86_64.exe')]
    for k,v in dict(r_hiddenWindow=1,r_offscreenPresent=1,r_fullscreen=0,cl_renderer='rdsp-rend2',
                    fs_basepath=GAME,fs_homepath=home.parent,fs_game=mod,
                    s_initsound=0,com_bootlogo=0,logfile=2).items():
        cmd+=['+set',k,str(v)]
    si=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,wShowWindow=subprocess.SW_HIDE)
    with (run/'console.txt').open('w') as log:
        subprocess.run(cmd,cwd=run,startupinfo=si,creationflags=subprocess.CREATE_NO_WINDOW,stdout=log,stderr=subprocess.STDOUT,timeout=1500,check=True)
    log=(home/'qconsole.log').read_text(errors='replace')
    assert 'STAGE07_DONE' in log and all((home/'screenshots'/(s+'.tga')).exists() for s in shots)
    if enabled:
        for m in maps:
            f=inputs(m)/(m+'.lightscene.json')
            assert hashlib.sha256((f if f.exists() else SOURCE/f.name).read_bytes()).hexdigest() in log, m
    print(label,len(shots),flush=True)


if __name__=='__main__':
    args=sys.argv[3:]
    manual='--manual' in args
    if manual: args.remove('--manual')
    capture(sys.argv[1],sys.argv[2],MAPS[3:] if args==['tour'] else args or MAPS,manual)
