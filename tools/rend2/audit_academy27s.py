"""Replay Academy window comparisons in a new hidden SP data and output directory."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import audit_fog27a as runner
from audit_fog27e import mode

MAPS = tuple(f'academy{i}' for i in range(1, 7))
ENTRY = (-1408, 272, 752, 270, 0)
SIDE = (-1576, 160, 752, 281, 0)
EXTRA = {
    'academy1': {'cabin': (-350, -448, 804, 90, 0)},
    'academy6': {'bay': (2159, -655, -475, 185, -6),
                 'deck': (1912, -818, -454, 90, -12),
                 'far': (992, 1096, -314, 270, 18)},
}
STOCK = tuple(f'assets{i}.pk3' for i in range(4))
MATERIALS = tuple(f'improv_{i}_materials.pk3' for i in range(10, 14))


def capture(name, label, pose, hdr=None):
    camera = 'fxcam ' + ' '.join(map(str, pose))
    return [camera, 'wait 12', camera, 'wait 5', 'viewpos',
            *([f'r_cameraCaptureHDR {hdr}', 'wait 4'] if hdr else []),
            f'echo FOG27_SHOT {name} {label}', f'screenshot_tga {name}-{label}', 'wait 8']


def sequence(args, name, _):
    commands = ['developer 1', 'r_fastsky 0', 'r_sunlightMode 0', 'r_vfogMapMode 0',
                'r_vfogModelBeams 0', 'r_volumetricFogTemporal 0', 'r_volumetricFogHybrid 0',
                'r_volumetricFogL2 0', 'r_volumetricFogCompare 0']
    if args.profile == 'rc':
        commands += [*mode(), 'r_vfogMix 1', 'r_vfogScene 0', 'r_volumetricFogReset 1']
    if args.diagnostics:
        commands += capture(name, 'before-exitview', ENTRY)
    commands += ['fixedtime 100', 'exitview', 'wait 210', 'fixedtime 1', 'timescale 1',
                 'r_fastsky', 'r_drawfog', 'r_depthPrepass', 'r_skyPortal', 'r_linearLighting',
                 'r_cameraMode', 'r_cameraISO', 'r_cameraAperture', 'r_cameraShutterSeconds',
                 'which shaders/skies.shader', 'which textures/skies/yavin_ft.jpg',
                 'which textures/skies/yavin_ft.tga']
    if args.probe:
        commands += ['r_skyWeatherIsolation 0']
    if args.probe or args.perf:
        commands += ['r_skyWeatherIsolation']
    if args.perf:
        commands += runner.settings(dict(com_maxfps=0, com_maxfpsMinimized=0,
                                         com_maxfpsUnfocused=0))
        for index, isolation in enumerate(args.perf_order):
            commands += [f'r_skyWeatherIsolation {isolation}', *runner.relock(name), 'wait 30',
                         *runner.timing_windows(name, f'isolation{isolation}-{index}', 128)]
        return commands
    for label, pose in {'entry': ENTRY, 'side': SIDE, **EXTRA.get(name, {})}.items():
        commands += capture(name, label, pose, int(name[-1]) if label == 'entry' and args.hdr else None)
    if args.probe:
        commands += ['r_skyWeatherIsolation 0', *capture(name, 'legacy', ENTRY, 80 + int(name[-1])),
                     'r_skyWeatherIsolation 1', *capture(name, 'isolated', ENTRY, 90 + int(name[-1])),
                     'r_skyWeatherIsolation 0']
    if args.diagnostics:
        cases = (
            ('no-volumetrics', ['r_volumetricFog 0']),
            ('no-fog', ['r_drawfog 0']),
            ('no-pvs', ['r_novis 1']),
            ('no-cull', ['r_nocull 1']),
            ('no-prepass', ['r_depthPrepass 0']),
            ('sky-only', ['r_debugSort 2', 'r_clear 1']),
            ('sky-disabled', ['r_fastsky 1', 'r_debugSort 0', 'r_depthPrepass 1']),
        )
        for index, (label, settings) in enumerate(cases, 1):
            hdr = index * 10 + int(name[-1]) if args.hdr else None
            commands += settings + capture(name, label, ENTRY, hdr)
    return commands + ['r_fastsky 0', 'r_drawfog 2', 'r_novis 0', 'r_nocull 0',
                       'r_depthPrepass 1', 'r_debugSort 0', 'r_clear 0',
                       'r_volumetricFog ' + ('2' if args.profile == 'rc' else '0')]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Repository containing the existing build fixtures')
    parser.add_argument('output', type=Path)
    parser.add_argument('--renderer', type=Path)
    parser.add_argument('--profile', choices=('rc', 'stock'), default='rc')
    parser.add_argument('--maps', nargs='+', choices=MAPS, default=MAPS)
    parser.add_argument('--reverse', action='store_true')
    parser.add_argument('--diagnostics', action='store_true')
    parser.add_argument('--perf', action='store_true')
    parser.add_argument('--probe', action='store_true')
    parser.add_argument('--vanilla', action='store_true',
                        help='Use a vanilla DLL with the hidden offscreen reference patch')
    parser.add_argument('--linear', action='store_true', help='Use linear HDR for the stock probe')
    parser.add_argument('--no-cache', action='store_true')
    parser.add_argument('--sky-isolation', choices=(0, 1), type=int)
    options = parser.parse_args()
    if options.vanilla and (options.profile != 'stock' or not options.renderer or
                            options.perf or options.probe or options.diagnostics):
        parser.error('--vanilla requires --profile stock and a vanilla --renderer')
    if options.probe and options.profile == 'stock' and not options.linear:
        parser.error('--probe requires linear HDR; use --linear with --profile stock')
    root = options.root.resolve()
    reference = root / 'build/air6/final/sp'
    if options.profile == 'rc':
        seed = json.loads((reference / 'manifest.json').read_bytes())['seed']
        seed = {key: value for key, value in seed.items() if key not in runner.LOCKED}
    else:
        seed = dict(r_volumetricFog=0, r_vfogMapMode=0, r_bloom=0, r_hdr=1, r_drawfog=2)
    seed.update(r_fastsky=0, r_sunlightMode=0)
    if options.linear:
        seed['r_linearLighting'] = 1
    if options.sky_isolation is not None or options.probe:
        seed['r_skyWeatherIsolation'] = 0 if options.probe else options.sky_isolation
    if options.vanilla:
        seed['r_DynamicGlow'] = 0
    runner.CONTENT = STOCK + (MATERIALS if options.profile == 'rc' else ())
    runner.POSES.update(dict.fromkeys(MAPS, ENTRY))
    maps = list(reversed(options.maps)) if options.reverse else list(options.maps)
    with TemporaryDirectory(dir=options.output.resolve().parent) as temp:
        seed_path = Path(temp) / 'seed.json'
        seed_path.write_text(json.dumps(seed), encoding='ascii')
        args = SimpleNamespace(
            main=root, output=options.output, maps=maps, seed=seed_path,
            renderer=options.renderer or reference / 'rdsp-rend2_x86_64.dll',
            cache=None if options.vanilla or options.no_cache else reference / 'home/base/glslcache',
            profile=options.profile,
            mode='perf' if options.perf else 'visual', force_height=False, force_sun=False,
            warmup=40, frames=128, paired=False, fx=False, repeats=1, size=(768, 432),
            timeout=1200, commit='27S', diagnostics=options.diagnostics, perf=options.perf,
            perf_order=(1, 0, 0, 1) if options.reverse else (0, 1, 1, 0),
            probe=options.probe, hdr=not options.vanilla and (options.profile == 'rc' or options.linear))
        renderer_name = 'rdsp-vanilla' if options.vanilla else 'rdsp-rend2'
        markers = (b'27S vanilla reference',) if options.vanilla else (b'r_cameraCaptureHDR',)
        if options.probe or options.perf or options.sky_isolation is not None:
            markers += (b'r_skyWeatherIsolation',)
        runner.run(args, sequence, markers, renderer_name=renderer_name,
                   shader_cache=not options.no_cache)


if __name__ == '__main__':
    main()
