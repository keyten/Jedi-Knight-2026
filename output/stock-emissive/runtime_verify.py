"""Launch both renderers against an isolated copy of the local PK3 search path."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stock-relief'))
from runtime_verify import stage


def check(install, assets, binaries, package, out, multiplayer, maps, control):
    home = out/'home'/'base'
    home.mkdir(parents=True, exist_ok=True)
    if not control:
        stage(package, home/package.name)

    renderer = 'rd-rend2' if multiplayer else 'rdsp-rend2'
    engine = 'openjk.x86_64.exe' if multiplayer else 'openjk_sp.x86_64.exe'
    stage(binaries/(renderer+'_x86_64.dll'), out/(renderer+'_x86_64.dll'))
    names = [engine, 'SDL2.dll', 'OpenAL32.dll', 'rend2_glslc.exe']
    names.extend(['jampgamex86_64.dll', 'cgamex86_64.dll', 'uix86_64.dll'] if multiplayer else ['jagamex86_64.dll'])
    for name in names:
        search = [binaries, install] if multiplayer else [install, binaries]
        source = next(p/name for p in search if (p/name).is_file())
        destination = home if name in {'jampgamex86_64.dll', 'cgamex86_64.dll', 'uix86_64.dll'} else out
        stage(source, destination/name)

    suffix = '' if multiplayer else '_sp'
    (home/f'openjk{suffix}.cfg').write_text('', encoding='ascii')
    commands = ['wait 20']
    for name in maps:
        commands.extend([f'echo EMISSIVE_BEGIN_{name}', f'devmap {name}', 'wait 75', 'mapname',
                         'r_ltcList', f'echo EMISSIVE_END_{name}'])
    commands.extend(['echo EMISSIVE_DONE', 'wait 10', 'quit'])
    (home/f'autoexec{suffix}.cfg').write_text('\n'.join(commands)+'\n', encoding='ascii')
    settings = dict(fs_basepath=assets, fs_homepath=home.parent, cl_renderer=renderer, r_hiddenWindow=1,
                    r_mode=3, r_fullscreen=0, s_initsound=0, logfile=2, in_nograb=1, developer=1,
                    com_bootlogo=0, r_genNormalMaps=0, r_pbrPhysical=1, r_hdr=1, r_bloom=1,
                    r_forwardPlus=1, r_ltcAreaLights=1, r_ltcAutoAreaLights=1,
                    r_shaderProgramLazy=1, r_shaderProgramCache=1)
    if multiplayer:
        settings.update(net_enabled=0, sv_pure=0, g_gametype=0)
    launch = [str(out/engine)]
    for key, value in settings.items():
        launch += ['+set', key, str(value)]
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    with (out/'process.log').open('wb') as stream:
        result = subprocess.run(launch, cwd=out, stdout=stream, stderr=subprocess.STDOUT, timeout=480,
                                creationflags=subprocess.CREATE_NO_WINDOW, startupinfo=startup)
    log = (home/'qconsole.log').read_text(encoding='utf8', errors='replace')
    receipts = {}
    for name in maps:
        match = re.search(r'EMISSIVE_BEGIN_'+re.escape(name)+r'\b(.*?)EMISSIVE_END_'+re.escape(name)+r'\b', log, re.S)
        if match:
            block = re.sub(r'\^[0-9]', '', match[1])
            bindings = sorted(set(re.findall(r'surface emission: (\S+) (\S+) (\d+) nits', block)))
            bound = {binding[0] for binding in bindings}
            ltc = sorted(set(re.findall(r'static_specular auto centre .*? (\S+)$', block, re.M)) & bound)
            receipts[name] = dict(confirmed=f'Cvar mapname = "{name}"' in block, bindings=bindings, ltc_materials=ltc)
    report = dict(exit_code=result.returncode, complete='EMISSIVE_DONE' in log, maps=receipts,
                  errors=re.findall(r'(?:Missing surface emission map|Invalid surface emission)[^\r\n]+', log))
    (out/'verification.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
    print(json.dumps({name: dict(confirmed=row['confirmed'], bindings=len(row['bindings']))
                      for name, row in receipts.items()}, indent=2), flush=True)
    if result.returncode or not report['complete'] or report['errors'] or len(receipts) != len(maps):
        raise SystemExit(1)
    bound = any(row['bindings'] for row in receipts.values())
    if not all(row['confirmed'] for row in receipts.values()) or bound == control:
        raise SystemExit(1)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ('installation', 'binaries', 'package', 'out'):
        cli.add_argument(name, type=lambda p: Path(p).resolve())
    cli.add_argument('--mp', action='store_true')
    cli.add_argument('--control', action='store_true', help='Run the same renderer without staging the package')
    cli.add_argument('--assets', type=lambda p: Path(p).resolve(), help='Alternate directory containing base/')
    cli.add_argument('maps', nargs='+')
    args = cli.parse_args()
    check(args.installation, args.assets or args.installation, args.binaries, args.package,
          args.out, args.mp, args.maps, args.control)
