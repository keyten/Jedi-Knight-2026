"""Isolated hidden SP, stock BSP, fixed exposure. Run from repository root."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path('build/relighting')
MAPS = ['hoth3', 'taspir1', 'vjun3', 't2_rogue']
MODES = ['scene','empty','auto','repeat','nodeluxe','cube','ssr','both','emptyboth','debug','emptydebug','trial','cubelegacy','emptyssr','emptydeluxe','cubecheck','emptycube']


def route(m):
    views = json.loads((ROOT/m/'survey/index.json').read_bytes())['views']
    ids = {'kor2':[109,97,98,99,100,110],'vjun2':[15,16,9,20,19,10],
           't1_surprise':[28,47,68,7,8,263]}.get(m,[1, 5, 23, 45, 55, 76, 95, 122, 136, 146])
    for i in ids:
        if i <= len(views):
            yield i, views[i-1]['pose']
    if m not in MAPS:
        return
    p = list(views[min(44,len(views)-1)]['pose'])
    for i in range(1,4):
        p[3] += 5
        yield 900+i, list(p)


def capture(args, mode):
    tour=getattr(args,'tour',None)
    run = (ROOT/'spec-review'/(mode+args.suffix)).resolve()
    home = run/'home/OpenJK'
    (home/'maps').mkdir(parents=True, exist_ok=False)
    for f in ['rdsp-rend2_x86_64.dll','openjk_sp.x86_64.exe','jagamex86_64.dll','SDL2.dll','rend2_glslc.exe']:
        shutil.copy2(args.bin/f,run)
    shutil.copy2(run/'jagamex86_64.dll',home)
    cfg = dict(r_mode=-1,r_customwidth=480,r_customheight=270,r_swapInterval=0,
        com_maxfps=0,com_maxfpsMinimized=0,com_maxfpsUnfocused=0,in_mouse=0,in_nograb=1,
        r_hdr=1,r_linearLighting=1,r_pbrPhysical=1,r_cameraMode=1,r_cameraAperture=4,
        r_cameraISO=100,r_cameraShutterSeconds=.016,r_autoExposure=0,r_gameplayAutoExposure=0,
        r_specularMapping=1,r_deluxeSpecular=int(mode not in ('nodeluxe','emptydeluxe')),
        r_cubeMapping=int('cube' in mode or 'both' in mode),r_ssr=int('ssr' in mode or 'both' in mode),
        r_lightScene=0 if mode in ('auto','cubelegacy') else 2,r_lightSceneLocal=int(mode!='cubeoff'),r_lightSceneCookies=1,
        r_ltcAreaLights=1,r_ltcAutoAreaLights=1,r_ltcMaxLights=64,r_forwardPlus=1,
        r_spotLights=1,r_spotLightCookies=2,r_volumetricFog=0,r_ssgi=0,r_diffuseIBL=0,
        r_motionBlur=0,r_picmip=1,r_shaderProgramLazy=1,r_shaderCompileProcesses=0,
        r_captureShaderTime=1000,con_notifytime=-1,cg_fov=80)
    if mode.endswith('debug') or mode=='trial':
        cfg.update(r_pbrEnergyDebug=2,r_cameraAperture=12)
    if tour:
        cfg.update(r_pbrEnergyDebug=2,r_cameraAperture=9,r_customwidth=320,r_customheight=180,r_picmip=2)
    cmds = [f'set {k} {v}' for k,v in cfg.items()] + ['set helpUsObi 1','fixedtime 16','wait 30']
    shots = []
    if tour:
        intro=cmds
    for m in args.maps:
        if tour:
            cmds=[]
        name = m+'.lightscene.json'
        src = ROOT/'lightscene/maps'/name
        if tour and mode.startswith('art'):
            src=ROOT/'pass2/maps'/name
        if mode in ('trial','window'):
            src = ROOT/'spec-review/candidates'/name
        dst = home/'maps'/name
        if mode.startswith('empty'):
            doc = json.loads(src.read_bytes())
            doc['sources'] = []
            dst.write_text(json.dumps(doc))
        else:
            shutil.copy2(src,dst)
        cmds += ['developer 0','devmap '+m,'wait 160','set helpUsObi 1','fixedtime 16','developer 1',
                 'cam_disable','lock_disable','exitview','god','notarget','noclip','cg_draw2D 0',
                 'cg_drawGun 0','cg_thirdPerson 0','fx_freeze 2','r_drawentities 0','wait 10',
                 'r_forceSun 0','r_atmosphere 0','r_pbrInfo','r_ssr','r_cubeMapping','r_deluxeSpecular','r_cameraMode']
        if mode.endswith('debug') or mode=='trial':
            cmds += ['r_cameraAperture 12','r_pbrEnergyDebug 2','wait 20']
        if args.settle:
            cmds += ['wait '+str(args.settle),'cam_disable','exitview','lock_disable']
        if args.actor:
            cmds += ['r_drawentities 1','cg_thirdPerson 1','cg_thirdPersonRange 84',
                     'playermodel stormtrooper','wait 60']
        if getattr(args,'paired',False):
            from .pass2_pairs import sequence
            sequence(cmds,shots,m,tour[m],args.changed)
            cmds += ['r_drawentities 1','fx_freeze 0']
            (home/(m+'.cfg')).write_text('\n'.join(cmds)+'\n')
            intro += ['exec '+m+'.cfg','wait 10']
            continue
        for i,p in (tour[m] if tour else route(m)):
            stem = f'{m}-{i}'
            shots.append(stem)
            pos = 'fxcam '+' '.join(map(str,p))
            if args.actor:
                pos='setviewpos '+' '.join(str(round(x)) for x in [*p[:2],p[2]-26,p[3]])
            cmds += ['echo POSE_'+stem,'cam_disable','wait 2',pos,'wait 12',pos,'wait 10',pos,
                     'wait 2','r_lightSceneInfo','screenshot_tga '+stem,'wait 4']
            if mode.endswith('debug') or mode=='trial':
                for channel in [1]:
                    tag = stem+'-c'+str(channel)
                    shots.append(tag)
                    cmds += ['r_pbrEnergyDebug '+str(channel),pos,'wait 6','screenshot_tga '+tag,'wait 6']
                cmds += ['r_pbrEnergyDebug 2']
        cmds += ['r_drawentities 1','fx_freeze 0']
        if tour:
            (home/(m+'.cfg')).write_text('\n'.join(cmds)+'\n')
            intro += ['exec '+m+'.cfg','wait 10']
    if tour:
        cmds=intro
    (home/'autoexec_sp.cfg').write_text('\n'.join(cmds+['echo SPEC_DONE','wait 30','quit'])+'\n')
    cmd = [str(run/'openjk_sp.x86_64.exe')]
    for k,v in dict(r_hiddenWindow=1,r_offscreenPresent=1,r_fullscreen=0,cl_renderer='rdsp-rend2',
                    fs_basepath=args.install.resolve(),fs_homepath=home.parent,fs_game='OpenJK',
                    s_initsound=0,com_bootlogo=0,logfile=2).items():
        cmd += ['+set',k,str(v)]
    print(mode,len(shots),flush=True)
    si = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,wShowWindow=0)
    with (run/'console.txt').open('w') as out:
        if getattr(args,'paired',False):
            from .pass2_pairs import monitor
            monitor(cmd,run,si,out,home,args.changed)
        else:
            subprocess.run(cmd,cwd=run,startupinfo=si,stdout=out,stderr=out,timeout=900,check=True)
    log = (home/'qconsole.log').read_text(errors='replace')
    if 'SPEC_DONE' not in log or any(not (home/'screenshots'/(s+'.tga')).exists() for s in shots):
        raise ValueError(run)
    if cfg['r_lightScene'] and cfg['r_lightSceneLocal'] and any('localDirect=legacy' not in block or 'Local owner=LightScene' not in block
                           for block in log.split('POSE_')[1:]):
        raise ValueError('ownership '+mode)


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('modes',nargs='+',choices=MODES+['shapedebug','cubeoff','window'])
    p.add_argument('--maps',nargs='+',default=MAPS,choices=MAPS+['kor2','vjun2','t1_surprise'])
    p.add_argument('--bin',type=Path,default=Path('build/ls-local-isolated2'))
    p.add_argument('--suffix',default='',choices=['','-settled','-actor'])
    p.add_argument('--actor',action='store_true')
    p.add_argument('--settle',type=int,default=0)
    p.add_argument('--install',type=Path,default=Path('C:/Program Files (x86)/Steam/steamapps/common/Jedi Academy/GameData'))
    args = p.parse_args()
    for mode in args.modes:
        capture(args,mode)
