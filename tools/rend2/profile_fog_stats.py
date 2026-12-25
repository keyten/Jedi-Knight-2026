"""Froxel fog work counters (r_vfogStats) next to live GPU ablations, hidden Windows SP.

Uses a copy of a player config, so the counted fog is the one that is played.
Every timed phase of a view is bracketed by reference phases of the same process.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture_smoke_volume import run_hidden

FXCAM = 'fxcam'
VIEWS = {
    'yavin1b': {'spawn': 'setviewpos 296 -4848 482 0', 'spawn_back': 'setviewpos 296 -4848 482 180',
                'lower_fall': 'setviewpos -80 -4240 620 205', 'river': 'setviewpos 160 -4400 220 180 15',
                'upper_pool': 'setviewpos -1200 2200 430 90 15'},
    'hoth2': {'yard': FXCAM + ' 6096 -3040 1508 0 -12', 'yard_back': FXCAM + ' 6096 -3040 1508 180 0'},
    'taspir1': {'gate': FXCAM + ' -1456 1960 1336 270 -12'},
    'vjun3': {'roof': FXCAM + ' -9516.75 723.25 2232 31.79 19.01'},
    'kor2': {'tomb': FXCAM + ' 3240 3032 -2527.875 0 0'},
    't3_hevil': {'hall': FXCAM + ' -640 -448 -72 0 -12'},
    't1_rail': {'lamps': FXCAM + ' 4662.827 0 274.866 180 -12.953', 'passage': FXCAM + ' 6801 0 327.09 180 -12.953'},  # fixture beams
    'academy1': {'start': None},
}
REFERENCE = 'reference'
FULL_CLOCK_INTEGRATE_MS = 0.08
PHASES = [
    (REFERENCE, [], []),
    ('no_particles', ['r_volumetricParticles 0'], ['r_volumetricParticles 1']),
    ('no_lights', ['r_volumetricFogDlightScale 0'], ['r_volumetricFogDlightScale 1']),
    ('no_sprite_light', ['r_particleLightingMix 0'], ['r_particleLightingMix 1']),
    (REFERENCE, [], []),
    ('no_height', ['r_volumetricFogHeight 0'], ['r_volumetricFogHeight 1']),
    ('no_height_no_sprite_light', ['r_volumetricFogHeight 0', 'r_particleLightingMix 0'],
     ['r_volumetricFogHeight 1', 'r_particleLightingMix 1']),
    (REFERENCE, [], []),
]

BLOCKS = [(REFERENCE, [], []), ('all_blocks', ['r_volumetricFogBlocks 0'], ['r_volumetricFogBlocks 1'])] * 2 + [
    (REFERENCE, [], [])]

# parts of the lamp cost. ablate_* need --glsl and a renderer that passes tmp_fog 10-17 to u_ShadowDebug.z
LAMPS = [(REFERENCE, [], []),
    ('no_lights', ['r_volumetricFogDlightScale 0'], ['r_volumetricFogDlightScale 1']),
    ('no_shadows', ['r_volumetricFogDlightShadows 0'], ['r_volumetricFogDlightShadows 1']),
    ('no_media_march', ['r_volumetricSelfShadow 1'], ['r_volumetricSelfShadow 2']),
    ('rect_lod', ['r_volumetricFogLampLOD 1'], ['r_volumetricFogLampLOD 0']),
    ('emitters_16', ['r_volumetricEmitterMaxLights 16'], ['r_volumetricEmitterMaxLights 64']),
    (REFERENCE, [], [])] + [(f'ablate_{name}', [f'set tmp_fog {value}'], ['set tmp_fog 0'])
    for value, name in ((10, 'cheap_solid_angle'), (11, 'one_tap'), (12, 'four_phases_no_shadow'),
                        (13, 'one_phase_no_shadow'), (14, 'solid_angle_only'), (15, 'list_only'),
                        (16, 'records_only'), (17, 'range_test_only'))] + [(REFERENCE, [], [])]

# lamps from the precomputed light field, one tap for the lamps that look small
FIELD_CVARS = {'field': ('r_volumetricFogLightField', 1), 'one_tap': ('r_volumetricFogLampLOD', 2)}
def field_phase(name, *parts):
    on = [f'{cvar} {value}' for part, (cvar, value) in FIELD_CVARS.items() if part in parts]
    off = [f'{cvar} 0' for part, (cvar, value) in FIELD_CVARS.items() if part in parts]
    return name, on, off
FIELD = [field_phase(REFERENCE), field_phase('one_tap', 'one_tap'), field_phase('field', 'field'),
         field_phase('field_one_tap', 'field', 'one_tap'), field_phase(REFERENCE),
         ('no_lights', ['r_volumetricFogDlightScale 0'], ['r_volumetricFogDlightScale 1']), field_phase(REFERENCE)]


def summarize(timers):
    # A hot laptop GPU alternates between clocks. The integration does constant
    # work, so it marks the frames that ran at the full clock.
    clock = timers.get('Froxel fog integrate', [])
    frames = min((len(v) for v in timers.values()), default=0)
    keep = [i for i in range(10, frames) if clock[i] < FULL_CLOCK_INTEGRATE_MS]
    return {k: dict(median=statistics.median(v[i] for i in keep), samples=len(keep), throttled=frames - 10 - len(keep))
            for k, v in timers.items()} if len(keep) >= 8 else {}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--binaries', type=Path, required=True)
    ap.add_argument('--installation', type=Path, required=True)
    ap.add_argument('--config', type=Path, required=True, help='player openjk_sp.cfg, copied')
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--maps', nargs='+', default=['yavin1b'])
    ap.add_argument('--override', action='append', default=[])
    ap.add_argument('--smoke', help='effect spawned and frozen in an extra view of the first map')
    ap.add_argument('--image-check', action='store_true', help='fixed-time screenshots instead of timing')
    ap.add_argument('--no-stats', action='store_true', help='binary without r_vfogStats')
    ap.add_argument('--blocks', action='store_true', help='time r_volumetricFogBlocks 1 against 0 only')
    ap.add_argument('--lamps', action='store_true', help='time parts of the lamp cost')
    ap.add_argument('--glsl', type=Path, help='external GLSL files (r_externalGLSL 1)')
    ap.add_argument('--field', action='store_true', help='time r_volumetricFogLightField and r_volumetricFogLampLOD 2')
    ap.add_argument('--field-images', action='store_true', help='paused screenshots of the same phases')
    ap.add_argument('--bake', type=int, metavar='STEP', help='r_lightFieldBake STEP on every map first')
    ap.add_argument('--lamp-report', action='store_true', help='with --field-images: list the fog lamps')
    ap.add_argument('--cutoff', type=float, default=5e-5, help='of --bake')
    ap.add_argument('--bake-only', action='store_true')
    ap.add_argument('--timeout', type=int, default=1500, help='seconds for the whole run')
    ap.add_argument('--light-field', type=Path, help='lightfield directory of an earlier bake, copied')
    ap.add_argument('--camera', action='append', default=[], metavar='MAP:NAME:COMMAND', help='extra view')
    ap.add_argument('--phases', nargs='*', help='only these phases')
    ap.add_argument('--block-images', action='store_true',
                    help='paused screenshots with r_volumetricFogBlocks 0, 0, 1, 2 (0 against 0 is the noise)')
    ap.add_argument('--verify', action='store_true', help='r_vfogBlockVerify in every view, still and turning')
    ap.add_argument('--views', nargs='+', help='only these views of the maps')
    ap.add_argument('--cache-from', type=Path)
    ap.add_argument('--settle', type=int, default=40)
    ap.add_argument('--samples', type=int, default=80)
    args = ap.parse_args()
    for camera in args.camera:
        name, view, command = camera.split(':', 2)
        VIEWS.setdefault(name, {})[view] = command
    root = args.output.resolve()
    home = root / 'home/base'
    home.mkdir(parents=True, exist_ok=True)
    if args.cache_from:
        shutil.copytree(args.cache_from / 'glslcache', home / 'glslcache', dirs_exist_ok=True)
    for name in ('openjk_sp.x86_64.exe', 'rdsp-rend2_x86_64.dll', 'rend2_glslc.exe'):
        shutil.copy2(args.binaries / name, root / name)
    shutil.copy2(args.binaries / 'jagamex86_64.dll', home / 'jagamex86_64.dll')
    shutil.copy2(Path(__file__).resolve().parents[2] / 'lib/SDL2/bin/x64/SDL2.dll', root / 'SDL2.dll')

    fixed = dict(cl_renderer='rdsp-rend2', r_hiddenWindow=1, r_offscreenPresent=1, s_initsound=0, in_mouse=0,
        in_nograb=1, r_fullscreen=0, r_mode=-1, r_customwidth=640, r_customheight=360,
        r_volumetricFogGridScale=4,  # the froxel grid of 1280x720 at 8 pixels, with a quarter of the pixel heat
        r_gl43=1, r_volumetricFogLightField=0, r_volumetricFogLampLOD=0,  # the phases switch them on
        r_swapInterval=0, com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0, com_bootlogo=0,
        logfile=2, developer=0, r_picmip=2, r_ssr=0, r_ssgi=0, r_aoMode=0, r_pomSelfShadow=0, r_autoExposure=0,
        r_motionBlur=0, cg_draw2D=0, cg_drawGun=0, cg_thirdPerson=0, con_notifytime=-1,
        # not fog: fewer shader permutations and less heat, the injection does not read them
        r_bevelNormals=0, r_md3Instancing=0, r_parallaxMapping=0, r_phongTessellation=0, r_skinSSS=0,
        r_specularAA=0, r_waterTessellation=0, r_autoGrass=0, r_cubeMapping=0, r_bloom=0, r_smaa=0,
        r_foliageTransmission=0, r_foliageWind=0, r_foliageInteraction=0, r_foliageForceWaves=0,
        r_foliageSaberCut=0, r_materialDDCWorld=0, r_materialDDCObjects=0, r_waterSurface=0, r_weatherWetness=0, r_clouds=0)
    if args.light_field:
        shutil.copytree(args.light_field, home / 'lightfield')
    if args.glsl:
        shutil.copytree(args.glsl, home / 'glsl')
        fixed['r_externalGLSL'] = 1
    fixed.update(item.split('=', 1) for item in args.override)
    user = [line for line in args.config.read_text(errors='replace').splitlines()
            if line.startswith('seta ') and line.split()[1] not in fixed]
    settings = [f'set {k} "{v}"' for k, v in fixed.items()]
    (home / 'openjk_sp.cfg').write_text('\n'.join(user + settings) + '\n')

    commands = settings + ['wait 60']
    stats = [] if args.no_stats else ['r_vfogStats', 'wait 4']
    for index, name in enumerate(args.maps):
        views = {} if args.bake_only else {k: v for k, v in VIEWS[name].items() if not args.views or k in args.views}
        if args.smoke and index == 0:
            views['smoke'] = next(iter(views.values()))
        commands += [f'devmap {name}', 'wait 200', 'exitview', 'cam_disable', 'lock_disable', 'god', 'notarget',
                     'noclip', 'cg_thirdPerson 0', 'cg_draw2D 0', 'developer 1', 'wait 30']
        if args.bake:
            commands += [f'r_lightFieldBake {args.bake} {args.cutoff}', 'wait 5']
        for view, camera in views.items():
            case = f'{name}.{view}'
            commands += ([camera] if camera else []) + ['wait 120']
            if view == 'smoke':
                commands += [f'fxplay {args.smoke}', 'wait 150', 'fx_freeze 1', 'wait 30']
            if args.image_check:
                commands += ['fixedtime 16', 'wait 60'] + stats + [f'screenshot_tga {name}_{view}', 'wait 10',
                                                                   'fixedtime 0']
                continue
            if args.field_images:
                commands += ['d_npcfreeze 1', 'fx_freeze 1', 'wait 10', 'set cl_paused 1', 'wait 20']
                for number, (phase, enter, leave) in enumerate(FIELD):
                    if args.phases and phase not in args.phases:
                        continue
                    commands += enter + ['wait 90', f'screenshot_tga {name.replace("/", "_")}_{view}_{number}_{phase}', 'wait 5']
                    if args.lamp_report:
                        commands += ['r_ltcNearest 6', 'r_ltcList', 'r_volumetricEmitterTest scene', 'wait 3', 'r_vfogLightStats', 'wait 3']
                    if any('LightField' in line for line in enter):
                        commands += ['r_lightFieldStats']
                    commands += leave
                commands += ['set cl_paused 0', 'fx_freeze 0', 'wait 5']
                continue
            if args.block_images:
                commands += ['set cl_paused 1', 'wait 20']
                for number, blocks in enumerate((0, 0, 1, 2)):
                    commands += [f'r_volumetricFogBlocks {blocks}', 'wait 90',
                                 f'screenshot_tga {name}_{view}_{number}{blocks}', 'wait 5']
                commands += ['set cl_paused 0', 'r_volumetricFogBlocks 1', 'wait 5']
                continue
            if args.verify:
                commands += ['r_vfogStatus', 'wait 4']  # which lamps and beams the comparison covers
                # wait 3: another phase of the temporal jitter every time
                commands += [f'echo FOGVERIFY {case} still'] + ['r_vfogBlockVerify', 'wait 3'] * 3
                commands += [f'echo FOGVERIFY {case} turning', '+left'] + ['r_vfogBlockVerify', 'wait 3'] * 4 + [
                    '-left', f'echo FOGVERIFY {case} end']
                continue
            commands += ['r_vfogLightStats', 'r_volparticles']
            for number, (phase, enter, leave) in enumerate(FIELD if args.field else LAMPS if args.lamps else BLOCKS if args.blocks else PHASES):
                if args.phases and phase not in args.phases:
                    continue
                commands += enter + [f'wait {args.settle}', f'echo FOGPHASE_BEGIN {case} {number} {phase}'] + stats
                commands += ['wait 4', 'r_speeds 100', f'wait {args.samples}', 'r_speeds 0',
                             f'echo FOGPHASE_END {case} {number}'] + leave
            commands += [f'screenshot_tga {name}_{view}', 'wait 10']
            if view == 'smoke':
                commands += ['fx_freeze 0']
    commands += ['gfxinfo', 'echo FOGSTATS_DONE', 'wait 20', 'quit']
    (home / 'autoexec_sp.cfg').write_text('\n'.join(commands) + '\n')
    launch = [str(root / 'openjk_sp.x86_64.exe')]
    # the engine takes at most 32 command line commands: only what must precede the configs
    early = ('cl_renderer', 'r_hiddenWindow', 'r_offscreenPresent', 's_initsound', 'in_mouse', 'in_nograb',
             'r_fullscreen', 'r_mode', 'r_customwidth', 'r_customheight', 'r_gl43', 'com_bootlogo', 'logfile')
    for key, value in dict({k: fixed[k] for k in early}, fs_basepath=args.installation.resolve(),
                           fs_homepath=root / 'home').items():
        launch += ['+set', key, str(value)]
    (home / 'qconsole.log').unlink(missing_ok=True)
    clocks = (root / 'gpu.csv').open('w')
    monitor = subprocess.Popen(['nvidia-smi', '--query-gpu=timestamp,clocks.gr,temperature.gpu,utilization.gpu',
                                '--format=csv,noheader,nounits', '-l', '2'], stdout=clocks)
    try:
        run_hidden(launch, root, timeout=args.timeout)
    finally:
        monitor.terminate()
        clocks.close()
    log = (home / 'qconsole.log').read_text(errors='replace')
    assert 'FOGSTATS_DONE' in log, log[-3000:]
    errors = re.findall(r'.*(?:GL_INVALID|GL_OUT_OF_MEMORY|shader (?:compile|link) error).*', log)
    result = dict(renderer=re.findall(r'GL_RENDERER: ([^\r\n]+)', log)[-1:], gl_errors=errors[:5], cases={})
    for case, number, phase, body in re.findall(
            r'FOGPHASE_BEGIN (\S+) (\d+) (\w+)(.*?)FOGPHASE_END', log, re.S):
        timers = {}
        for key, value in re.findall(r'(Froxel fog [a-z ]+?): ([0-9.]+)ms', body):
            timers.setdefault(key, []).append(float(value))
        counters = {}
        for line in re.findall(r'FOGSTATS (\S.*)', body):
            words = line.split()
            group = words[0] if '=' not in words[0] else 'grid'
            counters[group] = {k: v for k, v in (w.split('=', 1) for w in words if '=' in w)}
        result['cases'].setdefault(case, []).append(dict(phase=phase, counters=counters,
            timers=summarize(timers)))
    for line in re.findall(r'(?:FOG(?:VERIFY|BLOCKS)|LIGHTFIELD(?:STATS)?|Light field:) .*', log):
        print(line)
    (root / 'results.json').write_text(json.dumps(result, indent=1))
    print(root.name, result['renderer'], errors[:3], len(result['cases']), 'views')


if __name__ == '__main__':
    main()
