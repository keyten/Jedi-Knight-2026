"""Load stock maps plus both PBR packs using a separate base and user directory."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

def stage(source, target):
    if target.exists():
        if target.stat().st_size != source.stat().st_size:
            target.unlink()
        else:
            return
    try:
        os.link(source,target)
    except OSError:
        shutil.copyfile(source,target)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('install',type=Path)
    parser.add_argument('package',type=Path)
    parser.add_argument('run',type=Path)
    parser.add_argument('maps',nargs='+')
    parser.add_argument('--baseline',action='store_true')
    parser.add_argument('--convert',action='store_true')
    parser.add_argument('--report',type=Path)
    parser.add_argument('--timeout',type=int,default=240)
    parser.add_argument('--wait-frames',type=int,default=120)
    parser.add_argument('--quiet-engine',action='store_true')
    parser.add_argument('--image-list',action='store_true')
    args=parser.parse_args()
    args.install, args.package, args.run = (p.resolve() for p in (args.install,args.package,args.run))
    base = args.run/'base'
    base.mkdir(parents=True,exist_ok=True)
    for name in [f'assets{i}.pk3' for i in range(4)]+[f'assets8_pbr{i}.pk3' for i in range(1,4)]:
        stage(args.install/'base'/name,base/name)
    # Copy instead of hard-link so rerunning a build cannot change the package under the game.
    if not args.baseline:
        shutil.copyfile(args.package, base/args.package.name)
    executable = 'openjk_sp.x86_64.exe'
    renderer = 'rdsp-rend2'
    for name in (executable,renderer+'_x86_64.dll','SDL2.dll','OpenAL32.dll','rend2_glslc.exe'):
        shutil.copyfile(args.install/name,args.run/name)
    home = args.run/'home'/'base'
    home.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(args.install/'jagamex86_64.dll',args.run/'jagamex86_64.dll')
    options = dict(fs_basepath=args.run,fs_homepath=home.parent,
                   cl_renderer=renderer,r_hiddenWindow=1,r_fullscreen=0,
                   r_mode=3,r_shaderProgramCache=1,r_shaderProgramLazy=1,
                   s_initsound=0, in_nograb=1,logfile=2,developer=int(not args.quiet_engine),com_bootlogo=0,
                   r_specularMapping=1,r_normalMapping=1,r_autoPBR=0,r_autoPBRConvert=int(args.convert))
    (home/'openjk_sp.cfg').write_text('',encoding='ascii')
    commands=['wait 30']
    for map_name in args.maps:
        commands+=['devmap '+map_name,f'wait {args.wait_frames}','echo OVERHAUL_BEGIN_'+map_name,'mapname',
                   'r_pbrDumpMaterials all','echo OVERHAUL_END_'+map_name]
    if args.image_list:
        commands+=['imagelist','wait 10']
    commands+=['echo OVERHAUL_DONE','wait 10','quit']
    launch = [str(args.run/executable)]
    for key,val in options.items():
        launch+=['+set',key,str(val)]
    (home/'autoexec_sp.cfg').write_text('\n'.join(commands)+'\n',encoding='ascii')
    print('Starting engine for', ', '.join(args.maps),flush=True)
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    with (args.run/'process.log').open('wb') as log:
        result=subprocess.run(launch,cwd=args.run,stdout=log,stderr=subprocess.STDOUT,
                              creationflags=subprocess.CREATE_NO_WINDOW,startupinfo=startup,timeout=args.timeout)
    console=(home/'qconsole.log').read_text(encoding='utf-8',errors='replace')
    receipts={}
    for map_name in args.maps:
        match=re.search(r'OVERHAUL_BEGIN_'+re.escape(map_name)+r'\b(.*?)OVERHAUL_END_'+re.escape(map_name)+r'\b',console,re.S)
        if match:
            lines=match[1].splitlines()
            clean=re.sub(r'\^[0-9]','',match[1])
            loaded=re.search(r'Cvar mapname = "([^"]+)"',clean)
            if loaded and loaded[1].lower()==map_name.lower() and 'r_autoPBR ' in clean:
                receipts[map_name]=[line for line in lines if 'textures/' in line or 'models/' in line
                                    or 'mapname' in line]
    report=args.report or args.run/'receipts.json'
    report.parent.mkdir(parents=True,exist_ok=True)
    report.write_text(json.dumps(receipts,indent=2)+'\n',encoding='utf-8')
    print('Exit status',result.returncode,'map receipts',list(receipts.keys()))
    print('Shader overrides loaded:', sorted(set(re.findall(r"loading '([^']+\.mtr)'",console))))
    if result.returncode or len(receipts) != len(args.maps) or 'OVERHAUL_DONE' not in console:
        raise SystemExit(1)

if __name__=='__main__':
    main()
