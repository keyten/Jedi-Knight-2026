"""Load the actual PK3 in a private hidden OpenJK runtime and capture one view."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

from inventory import OUT,ROOT


def main():
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--version',type=int,choices=(3,4),default=3)
    parser.add_argument('--run-name',default='runtime-smoke-hdr');args=parser.parse_args()
    check=subprocess.run(['powershell.exe','-NoProfile','-Command',
        "Get-Process -Name 'openjk*' -ErrorAction SilentlyContinue | Select-Object -ExpandProperty ProcessName"],
        text=True,errors='replace',stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW)
    tasks=check.stdout
    if check.returncode and check.stderr.strip():raise RuntimeError(check.stderr)
    if 'openjk_sp' in tasks.lower():
        raise RuntimeError('An existing OpenJK SP session is active; no overlapping validation')
    out=OUT/('v%d'%args.version);runtime=out/args.run_name
    shot_name='kor1-cycles-v%d'%args.version
    marker='KOR1_V%d_RUNTIME_DONE'%args.version
    if runtime.exists():raise RuntimeError('Use a fresh private runtime directory')
    home=runtime/'home/OpenJK';home.mkdir(parents=True)
    binaries=ROOT/'build/offline-q3map2-final-runtime/run'
    base=ROOT/'build/offline-q3map2-final-runtime/stock-assets'
    for name in ('openjk_sp.x86_64.exe','rend2_glslc.exe','rdsp-rend2_x86_64.dll','SDL2.dll'):
        shutil.copy2(binaries/name,runtime/name)
    shutil.copy2(binaries/'home/OpenJK/jagamex86_64.dll',home/'jagamex86_64.dll')
    package=out/('zzzz_kor1_cycles_v%d.pk3'%args.version)
    tile=json.loads((out/'bake-report.json').read_text())['tile_size']
    try:os.link(package,home/package.name)
    except OSError:shutil.copy2(package,home/package.name)
    settings=dict(fs_basepath=str(base),fs_homepath=str(runtime/'home'),fs_game='OpenJK',
        cl_renderer='rdsp-rend2',r_fullscreen=0,r_mode=-1,r_customwidth=1200,r_customheight=840,
        r_swapInterval=0,com_maxfps=60,com_maxfpsUnfocused=60,com_maxfpsMinimized=60,
        s_initsound=0,in_mouse=0,com_bootlogo=0,logfile=2,developer=1,
        r_shaderCompileProcesses=0,r_shaderProgramCache=1,r_shaderProgramLazy=1,
        r_gl43=1,r_hdr=1,r_floatLightmap=1,r_normalMapping=1,r_specularMapping=1,r_autoPBR=0,r_pbrPhysical=0,
        r_mapOverBrightBits=1,r_overBrightBits=0,r_gamma=1,r_intensity=1,
        r_ssgi=0,r_ssr=0,r_cubeMapping=0,r_autoExposure=0,r_cameraExposure=0,
        r_motionBlur=0,r_volumetricFog=0,r_sunlightMode=0,r_lightReconBuild=0,r_lightReconUse=0,
        r_forwardPlus=0,r_ltcAreaLights=0,r_weatherWetness=0,r_entityLightProbes=0,
        r_smaa=0,r_ssao=0,r_contactShadows=0,cg_fov=80,cg_bobup=0,cg_bobpitch=0,cg_bobroll=0)
    (home/'openjk_sp.cfg').write_text(''.join('set %s "%s"\n'%(k,v) for k,v in settings.items()),encoding='ascii')
    (home/'ui').mkdir()
    (home/'ui/ingame.txt').write_text('loadmenu { "ui/bake-freeze.menu" }\n')
    (home/'ui/bake-freeze.menu').write_text('menuDef { name "bake_freeze" rect 0 0 0 0 fullScreen 0 visible 1 onOpen { setcvar "cl_paused" "1"; } }\n')
    commands=['wait 120','devmap kor1','wait 180','cam_disable','exitview','god','notarget','noclip',
        'cg_draw2D 0','cg_drawGun 0','cg_thirdPerson 0','con_notifytime 0','give all','wait 15','weapon 4','wait 15',
        'setviewpos 384 656 -920 225','wait 90','cam_disable','lock_disable','cg_thirdPerson 0',
        'setviewpos 384 656 -920 225','wait 15','uimenu bake_freeze','fx_freeze 1','wait 30',
        'viewpos','imagelist','screenshot_tga '+shot_name,'wait 8','echo '+marker,'wait 5','quit']
    (home/'autoexec_sp.cfg').write_text('\n'.join(commands)+'\n',encoding='ascii')
    command=[str(runtime/'openjk_sp.x86_64.exe')]
    for k in ('fs_basepath','fs_homepath','fs_game'):command+=['+set',k,settings[k]]
    startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
    env=os.environ.copy();env['SHIM_MCCOMPAT']='0x800000001'
    with (runtime/'launch.log').open('w') as log:
        process=subprocess.Popen(command,cwd=runtime,startupinfo=startup,env=env,stdout=log,stderr=subprocess.STDOUT)
        deadline=time.monotonic()+300
        while process.poll() is None and time.monotonic()<deadline:time.sleep(.5)
        if process.poll() is None:
            process.terminate();process.wait(timeout=20)
            raise TimeoutError('Private map-load smoke timed out')
    console=(home/'qconsole.log').read_text(errors='replace')
    errors=re.findall(r'[^\r\n]*(?:GL_INVALID|GL_OUT_OF_MEMORY|GLSL shader (?:compile|link) error|FBO.*incomplete)[^\r\n]*',console)
    shots=list(home.rglob(shot_name+'.tga'))
    if process.returncode or marker not in console or errors or not shots:
        raise RuntimeError('Incomplete runtime smoke: '+str((process.returncode,errors,shots))+'\n'+console[-2500:])
    launch=(runtime/'launch.log').read_text(errors='replace')
    assert package.name.lower() in launch.lower(),'Test PK3 not mounted'
    hdr_pages=re.findall(r'[^\r\n]*%dx\s*%d[^\r\n]*lightmap[^\r\n]*'%(tile,tile),console,re.I)
    assert len(hdr_pages)>=48,'External HDR page images were not observed: '+str(hdr_pages)
    result=dict(status='passed',returncode=process.returncode,package_mounted=True,screenshot=str(shots[0]),
        renderer=str(binaries/'rdsp-rend2_x86_64.dll'),mode='compatibility full diffuse, normal/spec maps enabled; new hybrid logic not implemented',
        shader_or_gl_errors=errors,external_hdr_page_images=len(hdr_pages),r_hdr=1,r_floatLightmap=1)
    (out/'runtime-verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2),flush=True)


if __name__=='__main__':main()
