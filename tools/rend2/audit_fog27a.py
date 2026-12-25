"""Capture and profile RC froxel fog in a disposable hidden Windows SP install."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import zipfile


CONTENT = (
    'assets0.pk3', 'assets1.pk3', 'assets2.pk3', 'assets3.pk3',
    'improv_10_materials.pk3', 'improv_11_materials.pk3',
    'improv_12_materials.pk3', 'improv_13_materials.pk3', 'improv_30_content.pk3',
)
RC = 'improv_20_lightscene.pk3'
POSES = {
    'hoth2': (6096, -3040, 1508, 0, -12),
    'taspir1': (-1456, 1960, 1336, 270, -12),
    't1_rail': (5792, 0, 200, 0, -12),
    'vjun3': (-9516.75, 723.25, 2232, 31.79, 19.01),
    't3_stamp': (-4836, 1088, 600, 335, 5),
    'kor2': (3240, 3032, -2527.875, 0, 0),
    't3_hevil': (-640, -448, -72, 0, -12),
    'academy2': (-1408, -1620, 800, 90, 10),
    'academy1': None,
    'kor1': (-480, -32, -3024, 0, 0),
}
EMITTERS = ('ShaderAnimation', 'ShaderStages', 'CompilerLights', 'AdditiveLights',
            'PatchLights', 'ModelLights', 'BrushLights')
CASES = {
    'baseline': (0, 1, 0), 'repeat': (0, 1, 0),
    'owner': (1, 0, 0), 'guarded': (1, 1, 0), 'nostatic': (0, 1, 3),
}
LOCKED = {'r_hiddenWindow': 1, 'r_offscreenPresent': 1, 'r_fullscreen': 0}
SENSITIVE = re.compile(rb'(?i)\b(r_hiddenWindow|r_offscreenPresent|r_fullscreen|'
                       rb'fs_basepath|fs_homepath|fs_game|vid_restart|cl_renderer)\b')
VALID_VALUE = re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?', re.I)


def settings(values):
    return [f'set {key} "{value}"' for key, value in values.items()]


def apply_case(label):
    owner, models, isolation = CASES[label]
    return settings(dict(r_lightSceneFogOwner=owner, r_volumetricModelLights=models,
                         r_volumetricBrushLights=models, r_volumetricFogLightIsolation=isolation))


def camera(map_name):
    pose = POSES[map_name]
    if pose is None:
        return []
    return ['cam_disable', 'lock_disable', 'exitview', 'noclip',
            'fxcam ' + ' '.join(map(str, pose))]


def relock(name):
    pose = POSES[name]
    return ['developer 1', 'fxcam ' + ' '.join(map(str, pose)), 'developer 0'] if pose else []


def shot(map_name, label, debug=0, isolation=None, wait=16):
    commands = [f'r_volumetricFogDebug {debug}']
    if isolation is not None:
        commands.append(f'r_volumetricFogLightIsolation {isolation}')
    # Reassert fxcam without toggling noclip or producing a new exposure cut.
    pose = POSES[map_name]
    move = ['fxcam ' + ' '.join(map(str, pose))] if pose else []
    return commands + move + [f'wait {wait}'] + move + [
        'wait 2', f'echo FOG27_SHOT {map_name} {label}', 'viewpos',
        'r_vfogLightStats', f'screenshot_tga {map_name}-{label}', 'wait 2',
    ]


def start_map(name, grid_cvars, force_height, force_sun, warmup, static_scale):
    return [
        'r_volumetricFogDebug 0', 'set fx_freeze 0', *apply_case('baseline'),
        f'r_volumetricFogStaticScale {static_scale}', 'r_volumetricFogHeight 0',
        'echo FOG27_LOAD ' + name, 'devmap ' + name, 'wait 85', 'set helpUsObi 1', 'developer 1',
        'echo FOG27_MAPCFG ' + name,
        *['which ' + x for x in (f'maps/{name}.bsp', f'maps/{name}.lightscene.json',
                                  f'maps/{name}/lighting/grid.bin', f'mapcfg/{name}.cfg')],
        *grid_cvars, *LOCKED, 'r_volumetricFog', 'r_drawfog', 'r_depthPrepass',
        'r_volumetricFogCompare', 'r_volumetricFogHeight', 'r_volumetricFogHeightCompare',
        'r_volumetricFogStaticScale', 'r_volumetricFogSunScale', 'r_volumetricFogDlightScale',
        'r_forceSun', 'r_sunlightMode',
        'r_volumetricModelLights', 'r_volumetricBrushLights', 'r_ltcMaxLights',
        'r_swapInterval', 'com_maxfps', 'com_maxfpsMinimized', 'com_maxfpsUnfocused',
        'r_autoExposure', 'r_gameplayAutoExposure', 'r_cameraMode',
        'echo FOG27_CAMERA ' + name, *(['r_volumetricFogCompare 0', 'r_volumetricFogHeight 1',
                                      'r_volumetricFogHeightCompare 0',
                                      'r_volumetricFogHeightBase auto'] if force_height else []),
        *(['r_forceSun 1', 'r_forceSun'] if force_sun else []),
        'cg_draw2D 0', 'cg_drawGun 0', 'cg_thirdPerson 0',
        'god', 'notarget', *camera(name), 'fx_freeze 2', 'r_captureShaderTime 1000',
        f'wait {warmup}', 'echo FOG27_READY ' + name, 'r_lightSceneInfo', 'r_ltcShadowStats',
    ]


def timing_windows(name, label, frames):
    commands = []
    # The script wait counter advances twice per measured engine frame. Break
    # the sample into windows to check and re-establish the camera between them.
    chunk = (2 * frames + 7) // 8
    for tag, timer, value in (('CPU', 'com_speeds', 1), ('GPU', 'r_speeds', 100)):
        for window in range(1, 9):
            sample = f'{name} {label} {window}'
            commands += relock(name) + ['wait 4', f'{timer} {value}', 'wait 6',
                                         f'echo FOG27_{tag} {sample}', 'viewpos',
                                         f'wait {chunk}', f'{timer} 0',
                                         'viewpos', f'echo FOG27_END {sample}']
    return commands


def visual_sequence(name, mode, statuses):
    cmds = []
    for label in statuses:
        cmds += apply_case(label) + [f'echo FOG27_CASE {name} {label}', 'wait 24',
                                     'r_lightSceneInfo', 'r_vfogLightStats']
        if mode == 'fixed' and label in ('baseline', 'guarded'):
            cmds += ['r_volumetricEmitterTest scene', 'wait 4']
        cmds += shot(name, f'{mode}-{label}', wait=32 if mode == 'game' else 16)
        if mode == 'fixed':
            for view, suffix in ((3, 'sun'), (4, 'list'), (5, 'baked')):
                cmds += shot(name, f'{mode}-{label}-{suffix}', debug=view)
            if label == 'owner':
                cmds += shot(name, 'fixed-owner-authored', debug=4, isolation=1)
                cmds += shot(name, 'fixed-owner-gameplay', debug=4, isolation=2)
    return cmds


def fx_sequence(name):
    # Exercise a real EFX Light separately from the matched visual / timing series.
    cmds = apply_case('owner') + ['developer 1', 'fx_freeze 0', 'r_volumetricFogDebug 4']
    pose = POSES[name]
    move = ['fxcam ' + ' '.join(map(str, pose)), 'wait 2'] if pose else []
    for isolation in (0, 1, 2, 3):
        if isolation == 3:
            cmds += apply_case('nostatic')
        # The longest particle group in the replay effect lives for up to 2.8 s.
        cmds += [f'r_volumetricFogLightIsolation {isolation}', 'wait 400', *move,
                 'fxplay atst/side_alt_explosion 96 18', 'wait 3',
                 f'echo FOG27_SHOT {name} fx-{isolation}', 'viewpos', 'r_vfogLightStats',
                 f'screenshot_tga {name}-fx-{isolation}', 'wait 4']
    return cmds + ['r_volumetricFogDebug 0', 'r_volumetricFogLightIsolation 0']


def digest(file):
    sha = hashlib.sha256()
    with file.open('rb') as source:
        for block in iter(lambda: source.read(2**20), b''):
            sha.update(block)
    return sha.hexdigest()


def verify_cfg(archives):
    for archive in archives:
        with zipfile.ZipFile(archive) as pack:
            for name in pack.namelist():
                if not name.lower().endswith('.cfg'):
                    continue
                # Only launch commands or configs reached by the SP/profile startup.
                stem = Path(name).name.lower()
                if name.lower().startswith('mapcfg/') or stem in {
                        'autoexec.cfg', 'autoexec_sp.cfg', 'default.cfg', 'improv.cfg',
                }:
                    for line in pack.read(name).splitlines():
                        if SENSITIVE.search(line.partition(b'//')[0]):
                            raise RuntimeError(f'Unsafe window/path setting in {archive.name}:{name}')


def run(args, map_sequence=None, renderer_markers=(), minimum_free=1024**3, seed_overrides=None,
        game_override=None, shader_cache=True, prepare_home=None, engine_override=None,
        renderer_name="rdsp-rend2", link_binaries=False):
    main, out = args.main.absolute().resolve(), args.output.absolute().resolve()
    if not main.is_absolute() or not out.is_absolute():
        raise RuntimeError("Hidden SP requires absolute isolated paths")
    renderer = args.renderer.resolve()
    src = main / 'build/campaign19/sp'
    rc = main / 'build/lighting-rc/improv_20_lightscene.pk3'
    pack_files = [src / 'install/base' / name for name in CONTENT]
    if args.profile != 'stock':
        pack_files.append(rc)
    exe = Path(engine_override).resolve() if engine_override else src / 'main/openjk_sp.x86_64.exe'
    dll = renderer
    game = Path(game_override).resolve() if game_override else src / 'main/home/base/jagamex86_64.dll'
    binaries = [exe, dll, game, src / 'main/SDL2.dll', src / 'main/rend2_glslc.exe']
    if os.name != 'nt' or exe.name != 'openjk_sp.x86_64.exe':
        raise RuntimeError('This replay requires Windows SP')
    if out.exists() or shutil.disk_usage(out.parent).free < minimum_free:
        raise RuntimeError(f'Replay needs a new directory and {minimum_free // 1024**2} MiB free')
    if b'r_hiddenWindow' not in exe.read_bytes():
        raise RuntimeError('SP must support hidden SDL windows')
    if renderer_name != 'rdsp-rend2' and (renderer_name != 'rdsp-vanilla' or args.profile != 'stock'):
        raise RuntimeError('The vanilla reference requires the stock profile')
    required_markers = (b'r_offscreenPresent', *renderer_markers)
    if renderer_name == 'rdsp-rend2':
        required_markers += (b'r_volumetricFogLightIsolation', b'r_lightSceneFogOwner', b'r_lightSceneGrid')
    dll_bytes = dll.read_bytes()
    if any(marker not in dll_bytes for marker in required_markers):
        raise RuntimeError('Missing requested renderer features or offscreen support')
    verify_cfg(pack_files)
    home, base = out / 'home/base', out / 'data/base'
    home.mkdir(parents=True)
    base.mkdir(parents=True)
    for archive in pack_files:
        os.link(archive, base / archive.name)
    if prepare_home:
        prepare_home(home)
    for file in binaries:
        target = home / 'jagamex86_64.dll' if file == game else out / file.name
        if link_binaries:
            os.link(file, target)
        else:
            shutil.copy2(file, target)
    if args.cache:
        shutil.copytree(args.cache, home / 'glslcache')
    seed = json.loads(args.seed.read_text(encoding='utf-8-sig'))
    seed.update(seed_overrides or {})
    if any(not re.fullmatch(r'[a-z][a-zA-Z0-9_]*', k) or not VALID_VALUE.fullmatch(str(v)) or
           SENSITIVE.search(k.encode()) for k, v in seed.items()):
        raise RuntimeError('Seed must contain numeric cvars and no window or path overrides')
    scene = args.profile not in ('stock', 'mounted-off')
    width, height = args.size
    seed.update(LOCKED, r_mode=-1, r_customwidth=width, r_customheight=height,
                r_lightScene=2 if scene else 0, r_lightSceneLocal=1 if scene else 0,
                r_lightSceneGrid=1 if scene else 0, r_ltcAutoAreaLights=1,
                r_lightSceneDirectLayers=0, r_lightSceneObjectSunProjection=0,
                r_lightSceneGridAuthoritative=0, r_shadowStats=0, r_lightSceneObjectSpotPair=0,
                r_lightSceneGridGuard=0, r_volumetricEmission=1, r_volumetricMultiScatter=1,
                r_volumetricFogStaticScale=.1, r_volumetricFogLightIsolation=0,
                r_shaderProgramLazy=1, r_shaderProgramCache=int(shader_cache), r_shaderCompileProcesses=0,
                r_volumetricFogDebug=0, r_lightSceneFogOwner=0, r_motionBlur=0, r_loadProfile=1,
                r_picmip=2, r_swapInterval=0, com_maxfps=125, com_maxfpsUnfocused=125,
                com_maxfpsMinimized=125, in_mouse=0, in_nograb=1, con_notifytime=-1)
    seed.update({f'r_volumetric{k}': 1 for k in EMITTERS})
    (home / 'openjk_sp.cfg').write_text('\n'.join(settings(seed)) + '\n', encoding='ascii')
    grid_cvars = ['r_lightScene', 'r_lightSceneLocal', 'r_lightSceneGrid', 'r_lightSceneGridRefine',
                  'r_entityLightGrid', 'r_ltcAutoAreaLights']
    cmds = [*settings(seed), 'developer 1', 'helpUsObi 1', 'fixedtime 16', 'wait 12']
    fixed_exp = dict(r_autoExposure=0, r_gameplayAutoExposure=0, r_cameraMode=1,
                     r_cameraISO=100, r_cameraAperture=8, r_cameraShutterSeconds=.016)
    game_exp = dict(r_autoExposure=1, r_gameplayAutoExposure=1, r_cameraMode=2)
    startup = cmds
    for index, name in enumerate(args.maps):
        cmds = []
        if args.mode == 'perf' and not map_sequence:
            cmds += settings(fixed_exp) + start_map(
                name, grid_cvars, args.force_height, args.force_sun, args.warmup, seed['r_volumetricFogStaticScale'])
            cmds += settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
            cmds += ['com_maxfps', 'com_maxfpsUnfocused', 'com_maxfpsMinimized', 'fixedtime 1', 'wait 24']
            order = ('baseline', 'owner', 'owner', 'baseline', 'baseline', 'owner') if args.paired else (
                'owner' if args.profile == 'local' else 'baseline',
            ) * args.repeats
            for index_in_map, label in enumerate(order, 1):
                sample = f'{label}-{index_in_map}'
                cmds += apply_case(label) + relock(name) + [f'wait {args.warmup}', 'r_lightSceneInfo',
                                                            'r_vfogLightStats', 'r_ltcShadowStats', 'r_forwardPlusStats']
                cmds += timing_windows(name, sample, args.frames)
            cmds += ['fixedtime 16', *settings(dict(com_maxfps=125, com_maxfpsUnfocused=125,
                                                    com_maxfpsMinimized=125))]
        else:
            cmds += settings(fixed_exp) + start_map(
                name, grid_cvars, args.force_height, args.force_sun, args.warmup, seed['r_volumetricFogStaticScale'])
            if map_sequence:
                cmds += map_sequence(args, name, game_exp)
            elif args.mode == 'scout':
                cmds += shot(name, 'scout')
            else:
                cmds += visual_sequence(name, 'fixed', CASES)
                if args.profile == 'rc' and name in ('hoth2', 'taspir1', 'academy2'):
                    cmds += apply_case('owner') + ['r_vfogLightVerify', 'wait 8']
                cmds += settings(game_exp)
                cmds += visual_sequence(name, 'game', CASES)
        if args.fx:
            cmds += fx_sequence(name)
        cfg = f'fog27a_{index}_{name}.cfg'
        # Screenshot readback is asynchronous across frames. Let it finish before the
        # next devmap tears down renderer resources, or quit closes the file system.
        (home / cfg).write_text('\n'.join(cmds + ['wait 16']) + '\n', encoding='ascii')
        startup.extend([f'exec {cfg}', 'wait 3'])
    startup += ['echo FOG27_COMPLETE', 'quit']
    (home / 'autoexec_sp.cfg').write_text('\n'.join(startup) + '\n', encoding='ascii')
    flags = dict(LOCKED, fs_basepath=base.parent, fs_homepath=home.parent,
                 cl_renderer=renderer_name, logfile=1 if args.mode == 'perf' else 2, com_bootlogo=0, s_initsound=0,
                 r_mode=-1, r_customwidth=width, r_customheight=height)
    launch = [str(out / exe.name)]
    for key, val in flags.items():
        launch += ['+set', key, str(val)]
    si = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,
                                wShowWindow=subprocess.SW_HIDE)
    manifest = {
        'command': launch, 'cwd': str(out), 'SW_HIDE': si.wShowWindow,
        'STARTF_USESHOWWINDOW': si.dwFlags, 'CREATE_NO_WINDOW': subprocess.CREATE_NO_WINDOW,
        'assets': {str(p): digest(p) for p in pack_files + binaries},
        'seed': seed, 'mode': args.mode, 'profile': args.profile, 'size': args.size,
        'force_height': args.force_height, 'force_sun': args.force_sun, 'warmup': args.warmup, 'frames': args.frames,
        'commit': args.commit, 'poses': {name: POSES[name] for name in args.maps},
        'paired': args.paired, 'repeats': args.repeats, 'fx': args.fx, 'cache': str(args.cache) if args.cache else None,
    }
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    with (out / 'stdout.txt').open('w') as log:
        subprocess.run(launch, cwd=out, startupinfo=si, creationflags=subprocess.CREATE_NO_WINDOW,
                       stdout=log, stderr=subprocess.STDOUT, timeout=args.timeout, check=True)
    log = (home / 'qconsole.log').read_text(errors='replace')
    if 'FOG27_COMPLETE' not in log or 'offscreen present buffer: on' not in log:
        raise RuntimeError(f'Incomplete or unconfirmed offscreen replay at {out}')
    for name in args.maps:
        if f'FOG27_READY {name}' not in log:
            raise RuntimeError(f'Missing map checkpoint {name}')
    if scene:
        with zipfile.ZipFile(rc) as pack:
            for name in args.maps:
                path = f'maps/{name}.lightscene.json'
                result = digest_bytes(pack.read(path))
                if f'scene={result}' not in log:
                    raise RuntimeError(f'RC publication not confirmed for {name}')
    elif re.search(r'generation=\d+ bsp=[a-f0-9]+ scene=[a-f0-9]+', log):
        raise RuntimeError('Legacy comparison unexpectedly opened a LightScene')
    shots = re.findall(r'FOG27_SHOT (\w+) ([\w-]+)', log)
    missing = [f'{name}-{label}' for name, label in shots
               if not (home / 'screenshots' / f'{name}-{label}.tga').is_file()]
    if missing:
        raise RuntimeError('Missing screenshots: ' + ', '.join(missing))


def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('main', type=Path)
    parser.add_argument('renderer', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('maps', nargs='+', choices=tuple(POSES))
    parser.add_argument('--seed', type=Path, required=True)
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--mode', choices=('visual', 'perf', 'scout'), default='visual')
    parser.add_argument('--profile', choices=('stock', 'mounted-off', 'rc', 'local'), default='rc')
    parser.add_argument('--size', type=int, nargs=2, default=(640, 360))
    parser.add_argument('--force-height', action='store_true')
    parser.add_argument('--force-sun', action='store_true', help='Force realtime sun after mapcfg in a separate control')
    parser.add_argument('--paired', action='store_true', help='Six alternating RC baseline/owner samples per map')
    parser.add_argument('--fx', action='store_true', help='Exercise a live, seeded EFX after the series')
    parser.add_argument('--warmup', type=int, default=80)
    parser.add_argument('--frames', type=int, default=320)
    parser.add_argument('--repeats', type=int, help='Timing repeats for a single profile (default 3, mounted-off 1)')
    parser.add_argument('--timeout', type=int, default=7200)
    args = parser.parse_args()
    if args.repeats is None:
        args.repeats = 1 if args.profile == 'mounted-off' else 3
    if args.repeats < 1 or args.frames < 1 or args.warmup < 1:
        parser.error('repeats, frames, and warmup must be positive')
    if args.paired and (args.mode, args.profile) != ('perf', 'rc'):
        parser.error('--paired requires --mode perf --profile rc')
    run(args)


if __name__ == '__main__':
    main()
