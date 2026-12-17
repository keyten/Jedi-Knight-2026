"""Verify that an installed Rend2 loads the generated maps on stock SP maps."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from zipfile import ZipFile


def stage(src, dest):
    if dest.exists():
        if os.path.samefile(src, dest) or src.stat().st_size == dest.stat().st_size:
            return
        dest.unlink()
    try:
        os.link(src, dest)
    except OSError:
        shutil.copy2(src, dest)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('install', type=Path)
    cli.add_argument('package', type=Path)
    cli.add_argument('pbr9', type=Path)
    cli.add_argument('run', type=Path)
    cli.add_argument('maps', nargs='+')
    args = cli.parse_args()
    install, package, pbr9, run = (p.resolve() for p in (args.install, args.package, args.pbr9, args.run))
    base = run/'base'
    home = run/'home'/'base'
    home.mkdir(parents=True, exist_ok=True)
    base.mkdir(parents=True, exist_ok=True)
    for src in sorted((install/'base').glob('*.pk3')):
        if src.name.lower() not in {package.name.lower(), pbr9.name.lower()}:
            stage(src, base/src.name)
    for src in (pbr9, package):
        stage(src, base/src.name)
    executable = 'openjk_sp.x86_64.exe'
    renderer = 'rdsp-rend2'
    for name in (executable, renderer+'_x86_64.dll', 'SDL2.dll', 'OpenAL32.dll',
                 'rend2_glslc.exe', 'jagamex86_64.dll'):
        stage(install/name, run/name)
    settings = dict(fs_basepath=run, fs_homepath=home.parent, cl_renderer=renderer,
                    r_hiddenWindow=1, r_fullscreen=0, r_mode=3, s_initsound=0, logfile=2,
                    in_nograb=1, developer=1, com_bootlogo=0, r_normalMapping=1,
                    r_genNormalMaps=0, r_specularMapping=1, r_autoPBRConvert=1,
                    r_parallaxMapping=1, r_reliefMapping=1, r_pomDebug=1,
                    r_shaderProgramCache=1, r_shaderProgramLazy=1, r_loadProfile=1)
    (home/'openjk_sp.cfg').write_text('', encoding='ascii')
    commands = ['wait 30']
    for name in args.maps:
        commands += ['devmap '+name, 'wait 65', 'echo RELIEF_BEGIN_'+name,
                     'mapname', 'r_reliefMapping', 'imagelist', 'glslusage all', 'r_pbrDumpMaterials all',
                     'echo RELIEF_END_'+name]
    commands += ['echo RELIEF_DONE', 'wait 10', 'quit']
    (home/'autoexec_sp.cfg').write_text('\n'.join(commands)+'\n', encoding='ascii')
    launch = [str(run/executable)]
    for key, value in settings.items():
        launch.extend(('+set', key, str(value)))
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    with (run/'process.log').open('wb') as stream:
        result = subprocess.run(launch, cwd=run, stdout=stream, stderr=subprocess.STDOUT,
                                creationflags=subprocess.CREATE_NO_WINDOW, startupinfo=startup,
                                timeout=480)
    log = (home/'qconsole.log').read_text(encoding='utf8', errors='replace')
    with ZipFile(package) as archive:
        lookup = {n[:-4].lower(): n for n in archive.namelist() if n.endswith('.png')}
    report = {}
    for name in args.maps:
        result_block = re.search(r'RELIEF_BEGIN_'+re.escape(name)+r'\b(.*?)RELIEF_END_'+re.escape(name)+r'\b',
                                 log, re.S)
        if not result_block:
            raise RuntimeError('No console receipt for '+name)
        block = re.sub(r'\^[0-9]', '', result_block[1])
        loaded = set()
        for line in block.splitlines():
            row = re.search(r'\d+:\s+\d+x\s*\d+x\d+\s+0x[0-9a-f]+\s+\d+\.\d+\w*\s+(\S+)', line)
            if row:
                key = row[1].lower()
                if key.endswith('_orms'):
                    key = key[:-5]
                if key in lookup:
                    loaded.add(lookup[key])
        counts = Counter(n.rsplit('_', 1)[-1][:-4] for n in loaded)
        lightall = sorted(set(re.findall(r'\blightall_\w+', block)))
        report[name] = dict(map_confirmed=f'Cvar mapname = "{name}"' in block,
                            image_count=len(loaded), counts=dict(counts), images=sorted(loaded),
                            lightall_programs=lightall)
    output = dict(exit_code=result.returncode, complete='RELIEF_DONE' in log, r_pomDebug=1,
                  fallback_genNormalMaps=0, relief_mapping=1, maps=report)
    (run/'runtime.json').write_text(json.dumps(output, indent=2)+'\n', encoding='utf8')
    print(json.dumps({name: data['counts'] for name,data in report.items()}, indent=2))
    if result.returncode or not output['complete'] or not all(d['map_confirmed'] for d in report.values()):
        raise SystemExit(1)
    if not any(d['counts'].get('n') for d in report.values()) or not any(d['counts'].get('nh') for d in report.values()):
        raise RuntimeError('No evidence of both generated map types loading')


if __name__ == '__main__':
    main()
