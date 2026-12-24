"""Build the 27Z demo PK3 and replay the atmosphere checks in hidden Windows SP."""
import argparse
import json
from math import ceil
from pathlib import Path
import zipfile

from audit_fog27a import POSES, relock, run, settings, timing_windows
from audit_fog27v import A, build_field, mix, sample


DEMO = Path(__file__).resolve().parents[2] / 'docs/lightscene-fog27z'
POINTS = {
    'hoth2': ('airlock-steam', (6206, -2910, 1528)),
    'taspir1': ('lava-gallery', (-1450, 1740, 1368)),
}
# World-space coordinates from the stock BSP and the 27H pilot cameras.
ROUTES = {
    'hoth2': [(6206, -2638, 1512, 270, 0), (6206, -2716, 1512, 270, 0),
              (6206, -2731, 1512, 270, 0), (6206, -2755, 1512, 270, 0),
              (6206, -2800, 1512, 270, 0), (6206, -2910, 1512, 270, 0)],
    'taspir1': [(-1456, 1960, 1336, 270, -12), (-1456, 1910, 1336, 270, -8),
                (-1456, 1880, 1336, 270, -8), (-1456, 1840, 1336, 270, -8),
                (-1456, 1790, 1336, 270, -8), (-1456, 1740, 1336, 270, -8)],
}
CONTROLS = {
    'hoth2': (6228, -2650, 1512, 90, 0),
    'taspir1': (-1460, 2090, 1338, 90, 0),
}


def pack(path):
    with zipfile.ZipFile(path, 'w') as archive:
        for name in sorted(POINTS):
            member = zipfile.ZipInfo(f'lighting/atmosphere/{name}.json')
            source = (DEMO / f'demo/{name}.json').read_text(encoding='ascii')
            archive.writestr(member, source, zipfile.ZIP_DEFLATED)


def camera(pose):
    return ['developer 1', 'fxcam ' + ' '.join(map(str, pose))]


def move_camera(start, end):
    steps = ceil(max(abs(b - a) for a, b in zip(start[:3], end[:3])) / 12)
    commands = []
    for i in range(1, steps):
        pose = [round(a + (b - a) * i / steps, 3) for a, b in zip(start, end)]
        commands += [*camera(pose), 'wait 2']
    return commands


def capture(name, label, pose=None, shot=True):
    cmds = camera(pose) if pose else relock(name)
    return [*cmds, 'wait 10', *sample(name, label, shot=shot)]


def legacy_fixture(home, challenge):
    name = 'academy2'
    env = home / f'cubemaps/{name}/env.json'
    env.parent.mkdir(parents=True)
    env.write_text(json.dumps({
        'HeightFog': {'base': 400, 'opaqueDistance': 800, 'falloff': 2400, 'top': 0},
        'FogVolumes': [{'Shape': 'sphere', 'Origin': [-1408, -1540, 810], 'Radius': 80,
                        'Color': [.5, .8, 1], 'Opaque': 130, 'Softness': .55}],
    }), encoding='ascii')
    if challenge:
        # Exercise the exact-BSP check on a different map without disturbing the two pilots.
        bad = home / f'lighting/atmosphere/{name}.json'
        bad.parent.mkdir(parents=True)
        bad.write_text(json.dumps({'version': 1, 'map': name, 'bspSha256': '0' * 64, 'zones': []}),
                       encoding='ascii')


def sequence(args, name, game_exp):
    initial = ['fixedtime 1', 'r_volumetricFogTemporal 0', 'r_volumetricFogDebug 0',
               'r_volumetricFogHeight 0', 'r_volumetricFogHeightCompare 0',
               'r_volumetricFogCompare 0', 'r_volumetricSelfShadow 0', 'r_screenshotJpegQuality 95',
               'r_volumetricFogRGBExtinction 1', 'r_vfogArtDensity 1', 'r_vfogArtScatter 1',
               'r_vfogMapMode 0', *mix(A)]
    if name in ('taspir1', 'academy2'):
        initial += ['r_vfog uniform 20000', 'r_volumetricFogHeightBase 1350',
                    'r_volumetricFogHeightMaxDensity 1']
    if args.perf:
        return initial + perf(args, name)
    if name not in POINTS:
        result = initial + capture(name, 'legacy')
        result += ['r_vfogMapMode 1', *capture(name, 'mode1'), 'r_vfogMapMode 2', *capture(name, 'cvars')]
        if args.legacy:
            result += ['set sv_cheats 1', 'r_fogvol add sphere radius 64 opaque 180 at view', *capture(name, 'manual'),
                       'r_fogvol clear', *capture(name, 'manual-clear')]
        return result + ['r_vfogMapMode 0', 'fixedtime 16']

    zone, point = POINTS[name]
    point_status = 'r_vfogStatus ' + ' '.join(map(str, point))
    cmds = initial + capture(name, 'legacy')
    cmds += ['r_vfogMapMode 1', *capture(name, 'art'), point_status]
    cmds += [f'r_vfogZone bounds {zone}', *capture(name, 'bounds'), 'r_vfogZone bounds off']
    cmds += [*capture(name, 'corridor-art', CONTROLS[name]), 'r_vfogMapMode 0',
             *capture(name, 'corridor-base', CONTROLS[name])]
    cmds += ['r_vfogMapMode 1', 'r_vfogArtDensity 0', 'r_vfogArtScatter 0',
             *capture(name, 'neutral'), 'r_vfogArtDensity 1', 'r_vfogArtScatter 1']
    if name == 'taspir1':
        cmds += ['r_vfogArtDensity 0', *capture(name, 'scatter-only'),
                 'r_vfogArtScatter 0', *capture(name, 'scatter-neutral'), 'r_vfogArtScatter 1',
                 'r_vfogArtDensity 1', 'r_vfogArtScatter 0',
                 *capture(name, 'density-only'), 'r_vfogArtScatter 1', 'r_vfogZone export']
    cmds += ['r_vfogMapMode 2', *capture(name, 'cvars'), 'r_vfogMapMode 1']
    if args.quick:
        return cmds + ['r_vfogMapMode 0', 'fixedtime 16']

    cmds += [f'r_vfogZone set {zone} Softness 0.8', point_status, *capture(name, 'edited', shot=False),
             f'r_vfogZone set {zone} Softness {0.42 if name == "hoth2" else 0.54}']
    if name == 'taspir1':
        cmds += ['r_volumetricFogFar 384', 'r_vfogMapMode 0', *capture(name, 'tail-base', shot=False),
                 'r_vfogMapMode 1', *capture(name, 'tail-art', shot=False), 'r_volumetricFogFar 0']

    cmds += [*build_field(name), *mix(dict(A, Sh=1, Accent=.25)),
             *capture(name, 'with-sh-accent'), *mix(A)]
    if name == 'hoth2':
        # Move the player into the stock airlock trigger. Keep the camera
        # separate so both comparison shots look through the same open door.
        cmds += ['cam_disable', 'lock_disable', 'exitview', 'noclip', 'fx_freeze 0',
                 'fixedtime 16', 'setviewpos 6206 -2650 1512 270', 'wait 100',
                 'fx_freeze 2', 'fixedtime 1']
    cmds += ['r_vfogMapMode 0', *capture(name, 'doorway-base', ROUTES[name][0]),
             'r_vfogMapMode 1', *capture(name, 'doorway-art', ROUTES[name][0])]
    cmds += ['r_volumetricFogTemporal 1', 'wait 16']
    route = ROUTES[name]
    round_trip = route + route[-2::-1]
    for index, pose in enumerate(round_trip):
        if index:
            cmds += move_camera(round_trip[index - 1], pose)
        cmds += [*camera(pose), 'wait 2', *sample(name, f'route-{index:02}', shot=index in (0, 2, 3, 5, 8, 10))]
    cmds += [*camera((*route[-1][:3], 90, 0)), *sample(name, 'inside-back', shot=True),
             'r_volumetricFogTemporal 0']
    if name == 'hoth2':
        cmds += ['fx_freeze 0', 'fixedtime 16', 'save fog27z', 'wait 48',
                 'load fog27z', 'wait 100', 'developer 1', 'fx_freeze 2', 'fixedtime 1',
                 *capture(name, 'save-reload')]
    return cmds + ['r_vfogMapMode 0', 'fixedtime 16']


def perf(args, name):
    cmds = ['r_volumetricFogTemporal 1', 'com_maxfps 0', 'com_maxfpsUnfocused 0',
            'com_maxfpsMinimized 0', *relock(name), 'wait 36']
    for i, mode in enumerate((0, 1, 1, 0)):
        cmds += [f'r_vfogMapMode {mode}', 'wait 28', 'r_vfogStatus',
                 *timing_windows(name, f'm{mode}-{i}', args.frames)]
    return cmds + ['r_vfogMapMode 0', 'fixedtime 16']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('main', type=Path, nargs='?')
    parser.add_argument('renderer', type=Path, nargs='?')
    parser.add_argument('output', type=Path, nargs='?')
    parser.add_argument('maps', nargs='*')
    parser.add_argument('--pack', type=Path)
    parser.add_argument('--seed', type=Path)
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--raster', action='store_true')
    parser.add_argument('--quick', action='store_true')
    parser.add_argument('--perf', action='store_true')
    parser.add_argument('--legacy', action='store_true')
    parser.add_argument('--bad-hash', action='store_true')
    parser.add_argument('--frames', type=int, default=128)
    args = parser.parse_args()
    if args.pack:
        pack(args.pack)
        return
    if not all((args.main, args.renderer, args.output, args.maps, args.seed)):
        parser.error('provide main renderer output maps --seed, or --pack')
    if any(name not in POSES for name in args.maps):
        parser.error('maps must have a 27H/27Z camera')
    args.mode, args.profile = ('perf' if args.perf else 'visual'), 'rc'
    args.commit, args.size, args.timeout, args.warmup = '', (640, 360), 1800, 48
    args.repeats = 1
    args.force_height = args.force_sun = args.paired = args.fx = False

    def prepare(home):
        pack(home / 'zz_fog27z_demo.pk3')
        if args.legacy:
            legacy_fixture(home, args.bad_hash)

    overrides = {'r_gl43': int(not args.raster), 'r_vfogMapMode': 0}
    run(args, sequence, (b'r_vfogMapMode', b'r_vfogZone'), 64 * 1024**2,
        seed_overrides=overrides, prepare_home=prepare)


if __name__ == '__main__':
    main()
