"""Smoke-test an Improv installation in hidden single-player with an isolated home."""
import argparse
import json
import math
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile


PRIORITY = ('hoth2 t3_stamp taspir1 vjun1 t3_bounty vjun3 academy6 hoth3 '
            't2_wedge t1_fatal t1_rail t2_rogue t3_rift').split()


def camera(emitter):
    # Stay inside the cone with a small sideways offset to see its penumbra.
    d, c = emitter['direction'], emitter['center']
    v = [-d[1], d[0], 0] if abs(d[2]) < .98 else [1, 0, 0]
    pos = [c[i] + d[i]*55 + v[i]*30/math.hypot(*v) for i in range(3)]
    aim = [c[i] + d[i]*180 - pos[i] for i in range(3)]
    yaw = math.degrees(math.atan2(aim[1], aim[0]))
    pitch = -math.degrees(math.atan2(aim[2], math.hypot(*aim[:2])))
    return 'fxcam ' + ' '.join(f'{x:.3f}' for x in [*pos, yaw, pitch])


def commands(name, spots, next_cfg):
    cfg = ['developer 0', 'con_notifytime -1', 'cg_draw2D 0', 'cg_drawGun 0',
           'echo C_START_' + name, 'devmap ' + name, 'wait 40']
    if name != 't1_inter':
        cfg += ['fixedtime 100', 'wait 20', 'exitview', 'wait 25', 'fixedtime 0']
    cfg += ['wait 10', 'r_forceSun', 'r_lightSceneWorldSun', 'r_lightSceneSpotMasks',
            'r_atmosphereInfo', 'r_lightSceneInfo', 'r_vfogStatus']
    if name == 't2_wedge':
        cfg.append('r_vfogBeamStatus')
    if spots:
        cfg += ['developer 1', 'wait 2', 'fixedtime 16', 'r_gameplayAutoExposure 0',
                'r_autoExposure 0', 'r_volumetricFogTemporal 0']
        for j, spot in enumerate((spots[0], spots[len(spots)//2])):
            cfg += [camera(spot['emitter']), 'wait 10', f"echo TESTPOSE {name} {spot['id']}",
                    'r_lightSceneInfo']
            for tag, switch, debug in [('off', 0, 0), ('on', 1, 0), ('debug', 1, 2)]:
                cfg += [f'r_lightSceneSpotMasks {switch}', f'r_spotLightCookieDebug {debug}',
                        'wait 16', f'screenshot c02-{name}-{j}-{tag}', 'wait 8']
                if tag == 'off' and j == 0:
                    cfg.append('r_lightSceneInfo')
            cfg.append('r_spotLightCookieDebug 0')
        cfg += ['fixedtime 0', 'r_lightSceneSpotMasks 1', 'exec improv.cfg',
                f'exec mapcfg/{name}.cfg', 'wait 5']
    return cfg + ['echo C_DONE_' + name, next_cfg]


def verify(home, counts):
    text = (home/'qconsole.log').read_bytes().decode('utf8', 'replace')
    if 'C_COMPLETE' not in text or 'offscreen present buffer: on' not in text:
        raise RuntimeError('Missing SP completion or offscreen receipt')
    failures = []
    for name, count in counts.items():
        block = text.partition('C_START_'+name)[2]
        block, done, _ = block.partition('C_DONE_'+name)
        ok = (done and f'LightScene mode=2 map={name} status=ready' in block
              and re.search(r'LightScene grid world=.*? valid=[1-9]', block)
              and 'dependency hash mismatch' not in block)
        if count:
            ok = (ok and f'loaded bindings={count} assigned={count} ' in block
                  and re.search(fr' active={count} submitted=[1-9]', block)
                  and 'Spot masks status=disabled' in block and block.count('FX_CAMERA|') >= 2
                  and all((home/'screenshots'/f'c02-{name}-{j}-{tag}.jpg').is_file()
                          for j in range(2) for tag in ('off', 'on', 'debug')))
        else:
            ok = ok and 'Spot masks status=missing bindings=0' in block
        if not ok:
            failures.append(name)
        print(name, count, 'OK' if ok else 'CHECK')
    if failures:
        raise RuntimeError('Inspect captures and log for ' + ', '.join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('maps', nargs='*')
    args = parser.parse_args()
    stage, out = args.stage.resolve(), args.out.resolve()
    if out.exists():
        parser.error('Use a fresh output directory to avoid stale screenshots')
    exe = stage/'Improv-SP-Air17/openjk_sp.x86_64.exe'
    if b'Spot masks status=' not in (exe.parent/'rdsp-rend2_x86_64.dll').read_bytes():
        parser.error('Renderer has no spot-mask support')
    with ZipFile(stage/'base/improv_30_content.pk3') as profile:
        if b'r_lightSceneSpotMasks 1' not in profile.read('improv-lighting.cfg'):
            parser.error('Expected an updated Improv configuration')
    with ZipFile(stage/'base/improv_20_lightscene.pk3') as archive:
        scenes = {Path(p).name.split('.')[0]: json.loads(archive.read(p))
                  for p in archive.namelist() if p.endswith('.lightscene.json')}
    levels = args.maps or PRIORITY + sorted(set(scenes) - set(PRIORITY))
    if len(levels) != len(set(levels)) or not set(levels) <= scenes.keys():
        parser.error('Unknown or duplicate campaign level')
    home = out/'improv'
    home.mkdir(parents=True)
    counts = {}
    for i, name in enumerate(levels):
        spots = [s for s in scenes[name]['sources'] if s['emitter']['kind'] == 'spot']
        counts[name] = len(spots)
        next_cfg = f'exec c02test{i+1}.cfg' if i+1 < len(levels) else 'echo C_COMPLETE\nquit'
        cfg = commands(name, spots, next_cfg)
        (home/f'c02test{i}.cfg').write_text('\n'.join(cfg)+'\n', encoding='ascii')
    cmd = [str(exe)]
    settings = dict(fs_basepath=stage, fs_homepath=out, fs_game='improv', cl_renderer='rdsp-rend2',
                    r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0, logfile=2, s_initsound=0,
                    com_bootlogo=0, r_mode=-1, r_customwidth=640, r_customheight=360,
                    in_mouse=0, in_nograb=1, com_maxfpsUnfocused=85, com_maxfpsMinimized=85)
    for key, value in settings.items():
        cmd += ['+set', key, str(value)]
    info = subprocess.STARTUPINFO()
    info.dwFlags = subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    with (out/'stdout.txt').open('w') as log:
        subprocess.run(cmd+['+exec', 'c02test0.cfg'], cwd=exe.parent, stdout=log,
                       stderr=subprocess.STDOUT, timeout=1200+120*len(levels), check=True,
                       creationflags=subprocess.CREATE_NO_WINDOW, startupinfo=info)
    verify(home, counts)


if __name__ == '__main__':
    main()
