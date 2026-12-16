"""Run the relighting exposure matrix with an explicitly selected SP build."""
import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw
import numpy as np


VIEWS = {
    't1_rail': (17, 32, 49, 100, 9, 76),
    't3_rift': (26, 73, 119, 133, 149, 165),
    'hoth3': (1, 2, 3),
}
MODES = {
    'fixed': (0, 0, 0, 0, 1),
    'auto': (0, 1, 0, 0, 1),
    'extended': (0, 1, 1, 0, 1),
    'gameplay0': (0, 1, 0, 1, 0),
    'gameplay': (0, 1, 0, 1, 1),
    'gameplay2': (0, 1, 0, 1, 2),
    'physical': (2, 1, 0, 0, 1),
    'physicalgameplay': (2, 1, 0, 1, 1),
}

# Coordinates from the lower left, as used by the renderer statistics.
REGIONS = {
    ('t1_rail', 17): (0.24, 0.64, 0.75, 0.94),
    ('t1_rail', 49): (0.43, 0.03, 0.57, 0.32),
    ('t1_rail', 100): (0.46, 0.24, 0.54, 0.44),
    ('t3_rift', 119): (0.35, 0.08, 0.65, 0.28),
    ('t3_rift', 149): (0.34, 0.08, 0.66, 0.28),
}
DEFAULT_REGION = (0.4, 0.4, 0.6, 0.6)


def json_read(path):
    return json.loads(path.read_text(encoding='utf8'))


def fxcam(pose):
    return 'fxcam ' + ' '.join(map(str, pose))


def camera_test(config, map_name, mode, poses, settle, metrics):
    for number, pose in poses.items():
        stem = f'{map_name}-{mode}-{number:03}'
        config.extend(('cam_disable', 'setviewpos ' + ' '.join(map(str, pose)), 'wait 12'))
        # Hold the same view through map camera scripts. SP services the command
        # buffer twice per rendered frame.
        remaining = settle
        while remaining > 0:
            frames = min(remaining, 16)
            config.extend((fxcam(pose), f'wait {2 * frames}'))
            remaining -= frames
        config.extend((fxcam(pose), f'echo EXPOSURE_MARK {stem}'))
        if metrics:
            region = ' '.join(map(str, REGIONS.get((map_name, number), DEFAULT_REGION)))
            config.extend((f'r_cameraDebugRegion "{region}"', 'r_cameraDebug 3',
                           'wait 2', 'r_cameraDebug 0'))
        config.extend((f'screenshot_tga {stem}', 'wait 3'))


def transition(config, poses, mode):
    roof, wagon = poses[17], poses[100]
    config.extend((fxcam(roof), 'wait 130', f'echo EXPOSURE_MOTION {mode} cut',
                   'r_cameraDebug 2', 'wait 8', fxcam(wagon), 'wait 90',
                   fxcam(roof), 'wait 35', 'r_cameraDebug 0'))

    # Drop from the nearer roof through the end of the car and turn toward the
    # aisle. The individual poses are logged by the renderer. This is a
    # sampled fly-through, so it can also be inspected for geometry crossings.
    path = ((5808, -4, 560, 180, 12), (5660, -4, 460, 180, 12),
            (5500, -4, 350, 180, 12), (5490, -4, 220, 180, 0),
            (5664, -4, 200, 360, -12), (5792, 0, 200, 360, -12))
    config.extend((fxcam(path[0]), 'wait 120', f'echo EXPOSURE_MOTION {mode} traverse',
                   'r_cameraDebug 2'))
    for index, (a, b) in enumerate(zip(path, path[1:])):
        for step in range(1, 13):
            pose = [round(start + (end - start) * step / 12, 3) for start, end in zip(a, b)]
            config.extend((fxcam(pose), 'wait 2'))
        config.extend((f'screenshot_tga t1_rail-{mode}-move-{index}', 'wait 2'))
    config.extend(('wait 90', 'r_cameraDebug 0'))
    if mode == 'gameplay':
        config.extend(('echo EXPOSURE_MOTION gameplay toggle', 'r_cameraDebug 2',
                       'r_gameplayAutoExposure 0', fxcam(roof), 'wait 15',
                       'r_gameplayAutoExposure 1', 'wait 10', 'r_cameraDebug 0'))


def camera_samples(log):
    samples, marker = {}, None
    for line in log.splitlines():
        match = re.search(r'EXPOSURE_MARK (\S+)', line)
        if match:
            marker = match[1]
        elif marker and 'EXPOSURE|' in line and 'origin=' in line:
            fields = dict(field.split('=', 1) for field in line.split('EXPOSURE|', 1)[1].split()
                          if '=' in field)
            samples.setdefault(marker, fields)
        elif 'EXPOSURE_MOTION' in line:
            marker = None
    return samples


def summarize(out, maps, modes, poses, samples):
    def linear(rgb):
        return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)

    rows = []
    for name in maps:
        sheet = Image.new('RGB', (320 * len(modes), 204 * len(poses[name])), '#151c27')
        draw = ImageDraw.Draw(sheet)
        for row, view in enumerate(poses[name]):
            for col, mode in enumerate(modes):
                stem = f'{name}-{mode}-{view:03}'
                image = out / 'home/base/screenshots' / (stem + '.tga')
                with Image.open(image) as raw:
                    frame = raw.convert('RGB')
                    sheet.paste(frame.resize((320, 180)), (col * 320, row * 204 + 24))
                    draw.text((col * 320 + 6, row * 204 + 4), stem, fill='white')
                    rgb = np.asarray(frame)
                    h, w = rgb.shape[:2]
                    x0, y0, x1, y1 = REGIONS.get((name, view), DEFAULT_REGION)
                    roi = rgb[int(h * (1 - y1)):int(h * (1 - y0)), int(w * x0):int(w * x1)]
                    pose = poses[name][view]
                    sample = samples.get(stem)
                    actual = {}
                    if sample:
                        origin = list(map(float, sample['origin'].split(',')))
                        forward = list(map(float, sample['forward'].split(',')))
                        yaw, pitch = map(math.radians, pose[3:])
                        expected = [math.cos(pitch) * math.cos(yaw),
                                    math.cos(pitch) * math.sin(yaw), -math.sin(pitch)]
                        distance = math.dist(origin, pose[:3])
                        alignment = sum(a * b for a, b in zip(forward, expected))
                        actual = dict(origin=origin, forward=forward, position_error=distance,
                                      forward_dot=alignment, matches=distance < 3 and alignment > .9995)
                    rows.append(dict(map=name, mode=mode, view=view, pose=pose, camera=actual,
                                     ldr_clip=float((rgb.max(axis=2) >= 254).mean()),
                                     display_linear_roi_y=float(
                                         (linear(roi / 255.0) @ [0.2126, 0.7152, 0.0722]).mean()
                                     )))
        sheet.save(out / f'{name}.jpg', quality=94)
    (out / 'screenshots.json').write_text(json.dumps(rows, indent=2), encoding='utf8')


def run(options):
    # The prepared diagnostic BSPs and maps live in the relighting workbench.
    sys.path.insert(0, str(options.workbench))
    from projects.relighting.capture import masked_bsp
    from tools.rend2.relight_probe import bspdata

    fixtures = options.workbench / 'build/relighting'
    output = options.output
    basehome = output / 'home/base'
    maps_dir = basehome / 'maps'
    maps_dir.mkdir(parents=True, exist_ok=False)
    binary_names = ('openjk_sp.x86_64.exe', 'rdsp-rend2_x86_64.dll',
                    'jagamex86_64.dll', 'rend2_glslc.exe', 'SDL2.dll')
    hashes = {}
    for name in binary_names:
        src = options.binaries / name
        if name == 'SDL2.dll' and not src.exists():
            src = options.workbench / 'lib/SDL2/bin/x64/SDL2.dll'
        dst = (basehome if name.startswith('jagame') else output) / name
        shutil.copy2(src, dst)
        hashes[name] = {'source': str(src), 'sha256': hashlib.sha256(dst.read_bytes()).hexdigest()}
    if options.cache:
        shutil.copytree(options.cache, basehome / 'glslcache')
    sky_profiles = {}
    if options.sky_preview:
        from capture_sky_diffuse import prepare_map
        source = SimpleNamespace(base=options.stock / 'base', workbench=options.workbench)
        with zipfile.ZipFile(basehome / 'zz_skydiffuse_diagnostic.pk3', 'w', zipfile.ZIP_DEFLATED) as pack:
            for name in options.maps:
                sky_profiles[name] = prepare_map(source, basehome, pack, name)
    elif options.masked:
        removed = ('lightmap', 'grid', 'vertex')
        bspdata.BASE = options.stock / 'base'
        files = bspdata.archive_view()
        with zipfile.ZipFile(basehome / 'zz_exposure_fixture.pk3', 'w', zipfile.ZIP_DEFLATED) as pack:
            for name in options.maps:
                key = f'maps/{name}.bsp'
                pack.writestr(key, masked_bsp(bspdata.read_member(files, key), removed))
                route = fixtures / name / 'route'
                authored = json_read(route / f'{name}.lighting.json')
                sources = {light['id']: light['source'] for light in authored['lights']}
                area = json_read(route / f'{name}.arealights.json')
                area['lights'] = [light for light in area['lights'] if sources[light['name']] not in removed]
                (maps_dir / f'{name}.arealights.json').write_text(json.dumps(area), encoding='utf8')

    poses = {}
    variants = [(mode, mode, None) for mode in options.modes]
    if options.sky_preview:
        variants = [(f'{mode}-{label}', mode, sky_mode)
                    for mode in options.modes
                    for sky_mode, label in ((0, 'skyoff'), (1, 'skyon'))]
    config = ['wait 20', 'developer 1']
    for name in options.maps:
        survey = json_read(fixtures / name / 'survey/index.json')['views']
        ids = options.views or VIEWS[name]
        poses[name] = {i: list(map(int, survey[i - 1]['pose'])) for i in ids}
        if options.cinematic:
            config.extend(('r_cameraMode 0', 'r_autoExposure 1', 'r_gameplayAutoExposure 1',
                           f'devmap {name}', 'fixedtime 16', 'r_cameraDebug 2', 'wait 150',
                           f'screenshot_tga {name}-intro', 'wait 30', 'r_cameraDebug 0'))
        else:
            config.extend((f'devmap {name}', 'wait 180'))
        config.extend(('fixedtime 16', 'cam_disable', 'lock_disable',
                       'exitview', 'god', 'notarget', 'noclip',
                       'cg_draw2D 0', 'cg_drawGun 0', 'cg_thirdPerson 0', 'con_notifytime -1', 'wait 20'))
        if options.sky_preview:
            config.append('r_skyDiffuseInfo')
        for label, mode, sky_mode in variants:
            camera, automatic, override, gameplay, boost = MODES[mode]
            if sky_mode is not None:
                config.append(f'r_skyDiffuseMode {sky_mode}')
            config.extend((f'r_cameraMode {camera}', f'r_autoExposure {automatic}',
                           'r_forceAutoExposureMin -3', 'r_forceAutoExposureMax 3',
                           f'r_forceAutoExposure {override}', f'r_gameplayAutoExposure {gameplay}',
                           f'r_gameplayAutoExposureBoost {boost}'))
            camera_test(config, name, label, poses[name], options.settle, options.metrics)
            if options.motion and sky_mode is None and name == 't1_rail' and mode in ('auto', 'gameplay'):
                transition(config, {i: list(map(int, survey[i - 1]['pose'])) for i in (17, 100)}, mode)
        if options.timers:
            config.extend(('r_cameraMode 0', 'r_autoExposure 1', 'r_forceAutoExposure 0',
                           'r_gameplayAutoExposure 1', 'r_speeds 100', 'wait 60', 'r_speeds 0'))

    config.extend(('wait 24', 'echo EXPOSURE_DONE', 'quit'))
    (basehome / 'autoexec_sp.cfg').write_text('\n'.join(config) + '\n', encoding='ascii')
    settings = dict(item.split('=', 1) for item in options.set)
    settings.update(fs_basepath=options.stock, fs_homepath=basehome.parent, cl_renderer='rdsp-rend2',
                    r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0, s_initsound=0,
                    in_mouse=0, in_nograb=1, com_bootlogo=0, logfile=2, developer=0,
                    r_swapInterval=0, com_maxfps=240, com_maxfpsUnfocused=240, com_maxfpsMinimized=240,
                    r_mode=-1, r_customwidth=960, r_customheight=540, cg_fov=80, cg_fovAspectAdjust=0,
                    r_hdr=1, r_toneMap=1, r_forwardPlus=1, r_ltcAreaLights=1, r_ltcAutoAreaLights=1,
                    r_dynamiclight=1, r_exposureCompensation=0)
    if options.sky_preview:
        settings.update(r_skyDiffuse=1, r_linearLighting=1, r_pbrPhysical=0,
                        r_diffuseIBL=0, r_lightReconUse=0, r_ltcAutoAreaLights=0,
                        r_sunlightMode=0, r_forceSun=0, r_atmosphere=0, r_ssgi=0)
    # SP limits the number of startup commands. Put renderer options in
    # the isolated profile and reserve the command line for startup controls.
    startup_keys = ('fs_basepath', 'fs_homepath', 'cl_renderer', 'r_hiddenWindow',
                    'r_offscreenPresent', 'r_fullscreen', 's_initsound', 'com_bootlogo', 'logfile')
    args = [str(output / binary_names[0])]
    for key in startup_keys:
        args.extend(('+set', key, str(settings[key])))
    config_text = '\n'.join(f'seta {key} "{value}"' for key, value in settings.items()
                            if key not in startup_keys)
    (basehome / 'openjk_sp.cfg').write_text(config_text + '\n', encoding='ascii')
    launch = dict(args=args, settings={k: str(v) for k, v in settings.items()},
                  binaries=hashes, sky_profiles=sky_profiles)
    (output / 'launch.json').write_text(json.dumps(launch, indent=2), encoding='utf8')
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
    with (output / 'process.log').open('w') as log:
        subprocess.run(args, cwd=output, stdout=log, stderr=subprocess.STDOUT,
                       startupinfo=startup, timeout=options.timeout, check=True)
    engine_log = (basehome / 'qconsole.log').read_text(encoding='utf8', errors='replace')
    if 'EXPOSURE_DONE' not in engine_log or 'DROPPED' in engine_log:
        raise RuntimeError('SP did not complete. See ' + str(basehome / 'qconsole.log'))
    (output / 'telemetry.log').write_text(
        '\n'.join(line for line in engine_log.splitlines()
                  if any(tag in line for tag in ('EXPOSURE_', 'EXPOSURE|', 'FX_CAMERA|', 'Gameplay exposure'))),
        encoding='utf8'
    )
    for name, record in sky_profiles.items():
        state = record['profile']['sky']['state']
        status = 'ready' if state in ('overcast', 'sunny') else 'profile declares no sky'
        if f'sky diffuse: {status}; {state};' not in engine_log:
            raise RuntimeError(f'{name}: verified sky profile did not reach {status}')
    samples = camera_samples(engine_log) if options.metrics else {}
    summarize(output, options.maps, [label for label, _, _ in variants], poses, samples)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('workbench', 'stock', 'binaries', 'output'):
        parser.add_argument('--' + arg, type=lambda x: Path(x).resolve(), required=True)
    parser.add_argument('--cache', type=lambda x: Path(x).resolve())
    parser.add_argument('--maps', choices=VIEWS, nargs='+', default=['t1_rail', 't3_rift'])
    parser.add_argument('--views', type=int, nargs='+')
    parser.add_argument('--modes', choices=MODES, nargs='+', default=list(MODES))
    parser.add_argument('--masked', action='store_true')
    parser.add_argument('--sky-preview', action='store_true',
                        help='compare dome off and on with verified unbaked maps')
    parser.add_argument('--metrics', action='store_true')
    parser.add_argument('--motion', action='store_true')
    parser.add_argument('--timers', action='store_true')
    parser.add_argument('--cinematic', action='store_true')
    parser.add_argument('--settle', type=int, default=260, help='rendered frames after each camera change')
    parser.add_argument('--timeout', type=int, default=1800)
    parser.add_argument('--set', action='append', default=[], metavar='CVAR=VALUE')
    run(parser.parse_args())
