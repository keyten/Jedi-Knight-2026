"""Run from repository root. Use a new label for every disposable SP home."""
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

BIN = Path("build/msvc/Release")
GAME = Path("C:/Program Files (x86)/Steam/steamapps/common/Jedi Academy/GameData")
POSES = dict(t2_dpred=(-1728, -2880, 312, 0, 12), vjun3=(-10356, 1684, 3776, 315, -12),
             taspir1=(-1456, 1960, 1336, 270, -12), t2_rogue=(6036, -364, -576, 180, -12),
             hoth3=(7168, 864, -64, 270, -12))


def capture(renderer, label, mode, maps):
    limit = int(os.environ.get('LTC_LIMIT', 0))
    selection = int(os.environ.get('LTC_SELECT', 0))
    assert limit in (0,64,256) and selection in (0,1,2)
    assert label.isalnum() and set(maps) <= POSES.keys()
    run = Path("build/ltc07d", label).resolve()
    home = run/'home/OpenJK'
    home.mkdir(parents=True)
    for name in ('openjk_sp.x86_64.exe','rdsp-rend2_x86_64.dll','rend2_glslc.exe','SDL2.dll','jagamex86_64.dll'):
        src = (renderer if name.startswith('rdsp') else BIN)/name
        if name == 'SDL2.dll':
            src = Path('build/ls-local-isolated2')/name
        shutil.copy2(src,run)
    shutil.copy2(run/'jagamex86_64.dll',home)
    with zipfile.ZipFile(home/'zz_budget.pk3','x',zipfile.ZIP_DEFLATED) as z:
        for m in maps:
            f = Path('build/relighting/rooms4/maps', m+'.lightscene.json')
            if mode == 'bad' and m == maps[-1]:
                z.writestr('maps/'+f.name, b'{')
            elif mode != 'missing' or m != maps[-1]:
                z.write(f,'maps/'+f.name)
    cfg = dict(r_mode=-1,r_customwidth=320,r_customheight=180,r_swapInterval=0,
        com_maxfps=60,com_maxfpsMinimized=60,com_maxfpsUnfocused=60,in_mouse=0,in_nograb=1,
        r_hdr=1,r_toneMap=1,r_linearLighting=1,r_overBrightBits=0,r_pbrPhysical=1,r_cameraMode=2,
        r_autoExposure=1,r_gameplayAutoExposure=1,r_specularMapping=1,r_cubeMapping=1,r_ssr=1,
        r_lightScene=2,r_lightSceneLocal=1,r_lightSceneCookies=1,
        r_lightSceneReflections=1,r_lightSceneFog=1,r_lightSceneShadows=1,r_lightSceneBackground=1,
        r_lightSceneDome=1,r_lightSceneDirectional=1,r_lightSceneGrid=int(mode == 'guard'),r_lightSceneGridGuard=int(mode == 'guard'),
        r_entityLightGrid=2,r_entityLightProbes=1,r_ltcAreaLights=1,r_ltcAutoAreaLights=1,
        r_ltcMaxLights=64,r_ltcStaticShadows=2,r_forwardPlus=1,r_dynamiclight=1,r_dlightMode=2,
        r_depthPrepass=1,r_drawfog=1,r_volumetricFog=2,r_volumetricAreaLights=1,
        r_volumetricFogDlightShadows=1,r_volumetricFogDlightScale=1,r_volumetricFogStaticScale=0,
        r_spotLights=1,r_spotLightCookies=2,r_motionBlur=0,r_picmip=2,r_shaderProgramLazy=1,
        r_shaderProgramCache=1,r_shaderCompileProcesses=0,con_notifytime=-1,cg_fov=80)
    if mode != 'auto':
        cfg.update(r_cameraMode=1,r_cameraAperture=8,r_cameraISO=100,r_cameraShutterSeconds=.016,
                   r_autoExposure=0,r_gameplayAutoExposure=0)
    cfg.update(r_forwardPlusMaxLightsPerCluster=255)
    if mode not in ('off', 'auto', 'perf'):
        cfg.update(r_volumetricFogTemporal=0)
    if mode == 'dry':
        cfg.update(r_lightSceneFog=0, r_lightSceneShadows=0)
    if mode == 'fog':
        cfg.update(r_lightSceneShadows=0)
    (home/'openjk_sp.cfg').write_text(''.join(f'set {k} "{v}"\n' for k,v in cfg.items()))
    intro = ['wait 15']
    for index,m in enumerate(maps):
        x,y,z,yaw,pitch = POSES[m]
        cmds=['developer 0','set helpUsObi 1','fixedtime 16','devmap '+m,'wait 103','set helpUsObi 1',
              'fixedtime 16','cam_disable','lock_disable','exitview','god','notarget','noclip',
              'cg_draw2D 0','cg_drawGun 0','fx_freeze 2','r_captureShaderTime 1000','wait 10',
              'developer 1','cg_thirdPerson 0','r_ltcMaxLights 64']
        if limit:
            cmds[-1] = f'r_ltcMaxLights {limit}'
        if selection:
            cmds += [f'r_lightSceneLocalSelection {selection}']
        pos = f'fxcam {x} {y} {z} {yaw} {pitch}'
        cmds += [pos,'wait 21',pos,'wait 18',pos,'wait 6','r_lightSceneInfo']
        if mode == 'perf':
            for n,rank in ((64,0),(64,1),(64,2),(256,0),(64,0)):
                cmds += [f'r_lightSceneLocalSelection {rank}',f'echo PERF_{m}_{n}_{rank}']
                cmds += [f'r_ltcMaxLights {n}', 'wait 190','r_forwardPlusStats','r_lightSceneInfo']
        elif mode == 'off':
            cmds += [f'screenshot_tga {m}','wait 4']
        else:
            path = [(0,0),(0,0),(0,15),(0,30),(0,0),(32,0),(64,0),(32,0),(0,0)]
            if mode in ('bad','missing','guard','smoke'):
                path = path[:1]
            for j,(dx,dyaw) in enumerate(path):
                camera = f'fxcam {x+dx} {y} {z} {yaw+dyaw} {pitch}'
                for n in ([limit] if limit else (64,256)):
                    k = 1000*(index+1)+10*j+int(n==256)
                    cmds += [f'r_ltcMaxLights {n}',camera,'wait 12',camera,'wait 4',
                             f'r_lightSceneLocalTrace {k}',f'r_lightSceneLocalHDR {k}',
                             f'screenshot_tga b{k}','wait 2','r_lightSceneLocalTrace 0',
                             'r_lightSceneLocalHDR 0','wait 2']
                    if j == 0:
                        cmds += ['r_forwardPlusStats','r_ltcShadowStats','r_lightSceneInfo']
            cmds += ['r_ltcMaxLights 64','r_lightSceneReload','wait 15','r_lightSceneInfo',
                     'r_forwardPlusSpawnTestLights 210','wait 5',f'r_lightSceneLocalTrace {k+1}',
                     'wait 2','r_lightSceneLocalTrace 0','r_forwardPlusStats','r_forwardPlusSpawnTestLights 0']
        (home/(m+'.cfg')).write_text('\n'.join(cmds)+'\n')
        intro += ['exec '+m+'.cfg','wait 6']
    (home/'autoexec_sp.cfg').write_text('\n'.join(intro+['echo BUDGET_DONE','quit'])+'\n')
    cmd=[str(run/'openjk_sp.x86_64.exe')]
    for key,v in dict(r_hiddenWindow=1,r_offscreenPresent=1,r_fullscreen=0,cl_renderer='rdsp-rend2',
                      fs_basepath=GAME,fs_homepath=home.parent,fs_game='OpenJK',
                      s_initsound=0,com_bootlogo=0,logfile=1).items():
        cmd+=['+set',key,str(v)]
    si=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,wShowWindow=subprocess.SW_HIDE)
    with (run/'console.txt').open('w') as log:
        subprocess.run(cmd,cwd=run,startupinfo=si,stdout=log,stderr=subprocess.STDOUT,timeout=1500,check=True)
    log=(home/'qconsole.log').read_text(errors='replace')
    assert 'BUDGET_DONE' in log
    for m in maps:
        f = Path('build/relighting/rooms4/maps',m+'.lightscene.json')
        if mode not in ('perf','off','missing','bad'):
            for j in range(1 if mode in ('guard','smoke') else 9):
                for n in ([limit] if limit else (64,256)):
                    key = 1000*(maps.index(m)+1)+10*j+int(n==256)
                    assert (home/'ltc'/f'{key}.txt').read_text().startswith(hashlib.sha256(f.read_bytes()).hexdigest())
                    assert (home/'ltc'/f'{key}-320x180.rgba').stat().st_size == 320*180*16
                    assert (home/'screenshots'/f'b{key}.tga').exists()
        assert (hashlib.sha256(f.read_bytes()).hexdigest() in log) == (mode not in ('missing','bad') or m != maps[-1])
    print(label,flush=True)


if __name__ == '__main__':
    capture(Path(sys.argv[1]),sys.argv[2],sys.argv[3],sys.argv[4:] or list(POSES))
