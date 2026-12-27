"""Probe map entity locations in isolated, hidden Windows single player."""
import argparse
import csv
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
from zipfile import ZipFile


def positions(bsp):
    start, size = struct.unpack_from('<II', bsp, 8)
    seen = set()
    for entity in re.findall(rb'\{[^{}]*\}', bsp[start:start+size]):
        fields = dict(re.findall(rb'"([^"]+)"\s*"([^"]*)"', entity))
        if not fields.get(b'classname', b'').lower().startswith(
                (b'waypoint', b'info_player', b'npc_', b'item_')):
            continue
        p = tuple(map(float, fields.get(b'origin', b'').split()))
        if len(p) == 3 and p not in seen:
            seen.add(p)
            yield ' '.join('%g' % x for x in p)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('pack', type=Path)
    parser.add_argument('maps', nargs='*')
    parser.add_argument('--portraits', action='store_true')
    parser.add_argument('--renderer', type=Path)
    parser.add_argument('--live-styles', type=int, choices=(0,1))
    parser.add_argument('--failures', type=Path)
    parser.add_argument('--toggle', action='store_true', help='Also test BSP style fallback with the switch off')
    parser.add_argument('--hot', action='store_true', help='Also probe every node above unit DC')
    parser.add_argument('--overlay', type=Path, help='Verify a second PK3 under its actual filename')
    parser.add_argument('--patches', type=Path, help='Mount individual grid patches for testing before packaging')
    parser.add_argument('--game', type=Path, default=Path('../OpenJK/build-rend2'))
    args = parser.parse_args()
    root = args.run.resolve()
    home = root/'home/base'
    home.mkdir(parents=True)
    base = root/'data/base'
    base.mkdir(parents=True)
    exe = root/'openjk_sp.x86_64.exe'
    dll = root/'rdsp-rend2_x86_64.dll'
    for file in [exe, dll, root/'SDL2.dll', root/'rend2_glslc.exe', home/'jagamex86_64.dll']:
        shutil.copyfile(args.renderer if file == dll and args.renderer else args.game/file.name, file)
    if b'r_hiddenWindow' not in exe.read_bytes() or b'r_offscreenPresent' not in dll.read_bytes():
        raise ValueError('Hidden SP required')
    for path in (args.game/'base').glob('assets[0-3].pk3'):
        os.link(path, base/path.name)
    os.link(args.pack, base/'improv_20_lightscene.pk3')
    if args.overlay:
        os.link(args.overlay, base/args.overlay.name)
    if args.patches:
        for patch in args.patches.glob('*.zip'):
            os.link(patch, base/('zz_'+patch.stem+'.pk3'))
    cfg = dict(r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0, cl_renderer='rdsp-rend2',
               fs_basepath=base.parent, fs_homepath=home.parent, s_initsound=0, com_bootlogo=0,
               logfile=2, r_mode=-1, r_customwidth=480, r_customheight=270, r_picmip=3,
               r_shaderProgramLazy=1, r_shaderProgramCache=1, r_shaderCompileProcesses=0,
               r_swapInterval=0, in_mouse=0, in_nograb=1, com_maxfpsUnfocused=125,
               com_maxfpsMinimized=125, r_pbrPhysical=1, r_entityLightGrid=2, r_ltcAreaLights=1)
    settings = []
    for file in ['improv.cfg', 'improv-lighting.cfg']:
        for line in (Path(__file__).parent/'improv'/file).read_text().splitlines():
            if line.lower().startswith('set r_lightscene'):
                settings.append(line)
    if args.live_styles is not None:
        settings.append('set r_lightSceneGridLiveStyles '+str(args.live_styles))
    (home/'openjk_sp.cfg').write_text('\n'.join(settings)+'\n')
    with ZipFile(args.pack) as z:
        maps = args.maps or sorted(n.split('/')[1].split('.')[0] for n in z.namelist()
                                   if n.endswith('.lightscene.json'))
    cmds = ['wait 6']
    if args.failures:
        with args.failures.open() as f:
            failures = [r for r in csv.DictReader(f) if r['standing']=='1' and r['newStatus']!='accepted']
        maps = [m for m in maps if any(r['map']==m for r in failures)]
    with ZipFile(base/'assets0.pk3') as assets:
        for m in maps:
            if not re.fullmatch('[a-z0-9_]+', m):
                raise ValueError(m)
            points = list(positions(assets.read('maps/'+m+'.bsp')))
            if args.failures:
                points = [r['xyz'] for r in failures if r['map']==m]
            if args.hot:
                from .sh_repair import hot_positions
                with ZipFile(args.pack) as z:
                    hot = list(dict.fromkeys(' '.join('%g' % x for x in p)
                                             for p in hot_positions(z, m)))
                (root/(m+'.hot.json')).write_text(json.dumps(hot))
                points = list(dict.fromkeys(points+hot))
            lines = ['devmap '+m, 'wait 12', 'set helpUsObi 1', 'echo WALK_'+m,
                     'which maps/'+m+'/lighting/grid.bin', 'r_lightSceneGridTrace 1', 'r_lightSceneInfo']
            for i in range(0, len(points), 45):
                file = f'{m}_walk{i}.cfg'
                (home/file).write_text(''.join('r_lightSceneInfo '+p+'\n' for p in points[i:i+45]))
                lines += ['exec '+file, 'wait 1']
            lines += ['r_lightSceneGridTrace 0', 'echo DONE_'+m]
            if args.toggle and m in ('kor1','kor2','t1_fatal','t3_bounty','t3_stamp'):
                lines += ['r_lightSceneGridLiveStyles 0', 'r_lightSceneGridTrace 1',
                          'echo WALK_off_'+m]
                for i in range(0, len(points), 45):
                    lines += [f'exec {m}_walk{i}.cfg', 'wait 1']
                lines += ['r_lightSceneGridTrace 0', 'echo DONE_off_'+m,
                          'r_lightSceneGridLiveStyles 1']
            if args.portraits and m == 'kor1':
                lines += ['wait 140', 'cam_disable', 'lock_disable', 'exitview', 'notarget',
                          'god', 'noclip', 'cg_draw2D 0', 'cg_thirdPerson 1',
                          'cg_thirdPersonRange 65', 'cg_thirdPersonAngle 150']
                for i, x in enumerate([-4808, -4272]):
                    lines += [f'setviewpos {x} 1096 -2896 0 0', 'wait 65',
                              f'screenshot_tga corridor{i}', 'wait 4']
            (home/(m+'_walk.cfg')).write_text('\n'.join(lines)+'\n')
            cmds += ['exec '+m+'_walk.cfg', 'wait 2']
    (home/'autoexec_sp.cfg').write_text('\n'.join(cmds+['quit'])+'\n')
    command = [str(exe)]
    for k, v in cfg.items():
        command += ['+set', k, str(v)]
    (root/'command.json').write_text(json.dumps(command))
    si = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    subprocess.run(command, cwd=root, startupinfo=si, creationflags=subprocess.CREATE_NO_WINDOW,
                   timeout=150+60*len(maps), check=True)


if __name__ == '__main__':
    main()
