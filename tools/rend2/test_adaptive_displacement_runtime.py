"""Compare SSDM, Silhouette POM and adaptive GPU timings and captures on the owned slab."""
import argparse
import json
from pathlib import Path
import re
import shutil
from statistics import median

from capture_smoke_volume import run_hidden
from make_spom_test import height_blocks, height_bumps
from test_ssdm_runtime import prepare

VIEWS = {'headon': '0 -165 131 90 0', 'oblique': '180 -280 140 125 0',
         'edge': '260 -130 130 150 0'}
EARLY = ('fs_basepath', 'fs_homepath', 'fs_game', 'r_hiddenWindow', 's_initsound',
         'in_mouse', 'in_nograb', 'r_fullscreen', 'r_noborder', 'cl_renderer', 'r_mode',
         'r_customwidth', 'r_customheight', 'r_gl43', 'r_offscreenPresent', 'r_hdr',
         'r_shaderProgramCache', 'r_shaderProgramLazy', 'r_shaderCompileProcesses',
         'r_reliefMapping', 'r_pomSilhouette', 'logfile', 'com_bootlogo')


def measure(runtime, template, seed, mode, effects):
    home = runtime / 'home' / 'ssdm_test'
    shutil.copytree(seed, home, ignore=shutil.ignore_patterns('autoexec_sp.cfg'))
    for filename in ('openjk_sp.x86_64.exe', 'jagamex86_64.dll', 'rdsp-rend2_x86_64.dll',
                     'rend2_glslc.exe', 'SDL2.dll'):
        shutil.copy2(seed.parents[1] / filename, runtime / filename)
    settings = dict(template)
    settings.update(fs_homepath=str(home.parent), r_reliefMapping=mode, r_hiddenWindow=1,
                    r_noborder=1, in_nograb=1, r_gl43=1, r_customwidth=1600, r_customheight=900,
                    r_shaderProgramCache=1, r_textureMode='GL_LINEAR_MIPMAP_LINEAR',
                    developer=1,
                    r_pomSilhouette=0, r_pomSilhouetteDistance=1200, r_pomSilhouetteFade=0,
                    r_pomSilhouetteShadows=0, r_sunShadows=0, r_sunlightMode=0,
                    r_aoMode=2 if effects else 0, r_contactShadows=int(effects),
                    r_ssr=int(effects), r_ssgi=int(effects), r_motionBlur=int(effects),
                    r_forceParallaxBias=0.5, r_captureShaderTime=1300)
    commands = ['wait 40', 'devmap ssdm_test', 'wait 180', 'exitview', 'cam_disable',
                'lock_disable', 'god', 'notarget', 'noclip', 'cg_draw2D 0', 'cg_drawGun 0',
                'give weapons', 'wait 20', 'weapon 3', 'wait 20', 'cg_thirdPerson 0',
                'cg_thirdPersonRange 0', 'cg_thirdPersonVertOffset 0', 'cg_thirdPersonCameraDamp 1',
                'cg_thirdPersonTargetDamp 1', 'r_drawentities 0', 'con_notifytime -1',
                'r_pomSilhouetteInfo', 'r_reliefMapping']
    for name, position in VIEWS.items():
        # Let game and client camera updates settle at 60 FPS before captures.
        # Run GPU queries uncapped to keep GPU clocks out of the idle range.
        commands.extend(['setviewpos ' + position, 'wait 90', 'viewpos', 'screenshot_tga ' + name, 'wait 20',
                         'com_maxfps 0', 'com_maxfpsUnfocused 0', 'com_maxfpsMinimized 0', 'wait 100',
                         'echo RELIEF_BEGIN_' + name, 'r_particleTest profile-reset', 'r_particleProfile 2',
                         'r_speeds 100', 'wait 240', 'r_speeds 0', 'r_particleTest profile-dump',
                         'r_particleProfile 0', 'echo RELIEF_END_' + name, 'viewpos',
                         'com_maxfps 60', 'com_maxfpsUnfocused 60', 'com_maxfpsMinimized 60', 'wait 10'])
        if mode == 3:
            commands.extend(['r_pomSilhouetteDebug 12', 'wait 15', 'screenshot_tga ' + name + '_path',
                             'r_pomSilhouetteDebug 0', 'wait 15'])
    commands.extend(['echo RELIEF_DONE', 'wait 10', 'quit'])
    (home / 'autoexec_sp.cfg').write_text(''.join(f'set {key} "{value}"\n' for key, value in settings.items())
                                         + '\n'.join(commands) + '\n')
    launch = [str(runtime / 'openjk_sp.x86_64.exe')]
    for key in EARLY:
        launch.extend(['+set', key, str(settings[key])])
    (runtime / 'launch.json').write_text(json.dumps(launch, indent=2))
    run_hidden(launch, runtime, timeout=300)
    console = (home / 'qconsole.log').read_text(errors='replace')
    assert 'RELIEF_DONE' in console and not re.search(
        r'Framebuffer incomplete|GL_INVALID|GL_OUT_OF_MEMORY|GLSL shader (?:compile|link) error', console), runtime
    assert mode == 2 or re.search(r'\.\.\.silhouette POM: [1-9]\d* surfaces', console), runtime
    gpu = re.findall(r'GL_RENDERER: (.*)', console)[-1]
    poses = [tuple(map(int, match)) for match in re.findall(
        r'maps/ssdm_test\.bsp \((-?\d+) (-?\d+) (-?\d+)\) : (-?\d+)', console)]
    assert len(poses) == 2 * len(VIEWS), (runtime, poses)
    result = dict(mode=mode, gpu=gpu, camera={}, views={})
    for index, name in enumerate(VIEWS):
        before, after = poses[2 * index:2 * index + 2]
        assert max(abs(a - b) for a, b in zip(before, after)) <= 1, (runtime, name, before, after)
        result['camera'][name] = before
        assert (home / 'screenshots' / (name + '.tga')).is_file()
        body = re.search(fr'RELIEF_BEGIN_{name}(.*?)RELIEF_END_{name}', console, re.S)[1]
        timers = {}
        for label, value in re.findall(r'(Main View \d+|Depth prepass|SSDM): ([0-9.]+)ms', body):
            timers.setdefault(label, []).append(float(value))
        assert any(label.startswith('Main View') for label in timers)
        assert mode != 2 or 'SSDM' in timers
        assert all(len(values) > 20 for values in timers.values())
        result['views'][name] = {label: dict(ms=median(values[20:]), samples=len(values[20:]))
                                 for label, values in timers.items()}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('installation', 'engine-binaries', 'renderer-binaries', 'compiler'):
        parser.add_argument('--' + option, type=Path, required=True)
    parser.add_argument('--label', required=True)
    parser.add_argument('--modes', type=int, choices=[2, 3, 4], nargs='+', default=[4, 3, 3, 4, 2])
    parser.add_argument('--surface', choices=['blocks', 'bumps'], default='blocks')
    parser.add_argument('--effects', action='store_true', help='Run with GTAO, contact shadows, SSR, SSGI and velocity')
    args = parser.parse_args()
    assert re.fullmatch('[A-Za-z0-9_-]+', args.label)
    args.mode = 0
    root, home, launch = prepare(args, height={'blocks': height_blocks, 'bumps': height_bumps}[args.surface])
    template = dict(zip(launch[2::3], launch[3::3]))
    results = []
    for i, mode in enumerate(args.modes):
        target = root / f'run-{i}-mode-{mode}'
        print('Running', target, flush=True)
        result = measure(target, template, home, mode, args.effects)
        if results:
            for name in VIEWS:
                a, b = results[0]['camera'][name], result['camera'][name]
                assert max(abs(x - y) for x, y in zip(a, b)) <= 1, (target, name, a, b)
        results.append(result)
        (root / 'adaptive-displacement-timing.json').write_text(json.dumps(results, indent=2))
        print(json.dumps(results[-1]), flush=True)


if __name__ == '__main__':
    main()
