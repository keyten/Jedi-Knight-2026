"""Silent, hidden stock yavin1b river comparison; installation stays read-only."""
import argparse
import json
from pathlib import Path
import re
import shutil
import statistics
from capture_smoke_volume import run_hidden


VIEWS = {
    'river': '160 -4400 340 180 28',
    'rock': '550 -4100 360 0 35',
    'downstream': '1550 -3650 420 180 38',
    'middle_bend': '960 -3900 350 25 45',
    'middle_reverse': '960 -3900 350 205 45',
    'outlet': '300 -2700 300 180 45',
    'rapids': '190 -2680 260 170 49',
    'upper_stream': '-1200 2200 500 270 40',
    'waterline': '550 -4220 200 15 15',
    'overview': '1450 -3650 1600 0 90',
}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--binaries', type=Path, required=True)
    ap.add_argument('--installation', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--variant', choices=['off', 'on', 'legacy', 'baked'], required=True)
    ap.add_argument('--flow-arrows', action='store_true', help='Also capture the cached local velocity arrows')
    ap.add_argument('--movement', action='store_true', help='Capture a wading path without the interaction solver')
    ap.add_argument('--paired', action='store_true', help='Measure off/on/on/off at each camera within one baked run')
    ap.add_argument('--views', nargs='+', choices=tuple(VIEWS), default=['river', 'rock', 'downstream'])
    args = ap.parse_args()
    if args.paired and args.variant != 'baked':
        ap.error('--paired requires --variant baked')
    root = args.output.resolve() / args.variant
    home = root / 'home/OpenJK'
    home.mkdir(parents=True, exist_ok=True)
    for warm_variant in ('off', 'on'):
        cached = args.output.resolve()/warm_variant/'home/OpenJK/glslcache'
        if args.variant != warm_variant and cached.exists():
            shutil.copytree(cached, home/'glslcache', dirs_exist_ok=True)
            break
    for name in ['openjk_sp.x86_64.exe', 'rdsp-rend2_x86_64.dll', 'rend2_glslc.exe']:
        shutil.copy2(args.binaries / name, root / name)
    shutil.copy2(args.binaries / 'jagamex86_64.dll', home / 'jagamex86_64.dll')
    repo = Path(__file__).resolve().parents[2]
    shutil.copy2(repo / 'lib/SDL2/bin/x64/SDL2.dll', root / 'SDL2.dll')
    settings = dict(fs_basepath=str(args.installation.resolve()), fs_homepath=str(root/'home'), fs_game='OpenJK',
        cl_renderer='rdsp-rend2', r_hiddenWindow=1, r_offscreenPresent=1, s_initsound=0,
        in_mouse=0, in_nograb=1, r_fullscreen=0, r_mode=-1, r_customwidth=1280, r_customheight=720,
        r_gl43=1, r_swapInterval=0, com_maxfps=60, com_maxfpsUnfocused=60, com_maxfpsMinimized=60,
        com_bootlogo=0, logfile=2, developer=0, r_debugContext=0, r_ignoreGLErrors=0, r_shaderCompileProcesses=0,
        r_shaderProgramCache=1, r_shaderProgramLazy=1, r_waterSurface=int(args.variant!='legacy'),
        r_waterfall=int(args.variant!='legacy'), r_waterFlow=1, r_waterRiverFoam=int(args.variant=='on'),
        r_waterYavinFoam=int(args.variant=='baked'), r_waterFoamCompare=0,
        r_waterFoamField=1, r_waterWhitewater=0, r_waterfallImpact=0, r_waterFlowField=0,
        r_waterInteraction=0, r_waterIntersectionFoam=0, r_surfaceSpritesCompute=2, r_depthPrepass=1, r_waterGeometry=1, r_waterWaves=1, r_ssr=1, r_ssrQuality=1,
        r_volumetricFog=2, r_volumetricWater=1, r_cubeMapping=0, r_diffuseIBL=0,
        r_hdr=1, r_toneMap=1, r_autoExposure=0, r_bloom=0, r_aoMode=2,
        cg_draw2D=0, cg_drawGun=0, cg_thirdPerson=0, con_notifytime=-1)
    commands = ['wait 30', 'devmap yavin1b', 'wait 180', 'exitview', 'cam_disable', 'lock_disable',
                'god', 'notarget', 'noclip', 'cg_thirdPerson 0', 'r_drawentities 0', 'cg_draw2D 0', 'cg_drawGun 0', 'wait 30']
    modes = ('off', 'baked', 'baked', 'off') if args.paired else (args.variant,)
    for label in args.views:
        camera = VIEWS[label]
        commands += [f'setviewpos {camera}', 'wait 180']
        for index, mode in enumerate(modes):
            marker = f'{label}_{index}'
            if args.paired:
                commands += [f'r_waterFoamCompare {2 if mode == "off" else 0}', 'wait 30']
            if index == 0 and args.paired:
                commands += [f'screenshot_tga {label}-off']
            if not args.paired or index == 1:
                commands += [f'screenshot_tga {label}']
            commands += [f'echo RIVER_BEGIN_{marker}', 'r_speeds 100', 'wait 120', 'r_speeds 0',
                         f'echo RIVER_END_{marker}']
            if not args.paired or index == 2:
                commands += [f'screenshot_tga {label}-later', 'wait 2', 'r_waterFoamDebug 1', 'wait 2',
                             f'screenshot_tga {label}-foam', 'r_waterFoamDebug 0']
        if args.paired:
            commands += ['r_waterFoamCompare 0']
        if args.flow_arrows:
            commands += ['r_waterFlowDebug 8', 'wait 2', f'screenshot_tga {label}-flow', 'r_waterFlowDebug 0']
    if args.movement:
        commands += ['setviewpos 160 -4400 160 30', 'noclip', 'wait 20', '+forward', 'wait 45',
                     '-forward', 'noclip', 'setviewpos 160 -4400 300 30 60', 'wait 2',
                     'screenshot_tga wake', 'r_waterFoamDebug 1', 'wait 2', 'screenshot_tga wake-foam',
                     'r_waterFoamDebug 0', 'wait 120', 'screenshot_tga wake-decay']
    commands += ['wait 30', 'r_waterBodies', 'r_waterfalls', 'r_waterInteractionInfo', 'echo RIVER_DONE', 'wait 30', 'quit']
    (home/'openjk_sp.cfg').write_text(''.join(f'set {k} \"{v}\"\n' for k,v in settings.items()))
    (home/'autoexec_sp.cfg').write_text(''.join(f'set {k} \"{v}\"\n' for k,v in settings.items()) + '\n'.join(commands)+'\n')
    command = [str(root/'openjk_sp.x86_64.exe')]
    # SP's startup command parser has a short command buffer. Keep detailed
    # settings in the private configs; long +set lists corrupt cvar values.
    for key in ('fs_basepath', 'fs_homepath', 'fs_game', 'cl_renderer', 'r_hiddenWindow',
                'r_offscreenPresent', 's_initsound', 'r_fullscreen', 'r_mode',
                'r_customwidth', 'r_customheight', 'r_gl43', 'r_hdr'):
        command += ['+set', key, str(settings[key])]
    run_hidden(command, root, timeout=360)
    log = (home/'qconsole.log').read_text(errors='replace')
    assert 'RIVER_DONE' in log
    assert not re.search(r'needs a number|out of range|kept \"', log), 'runtime cvar settings rejected'
    assert not re.search(r'GL_INVALID|GLSL shader compile error|Shader compile failed|Could not load watersurface',log)
    result = {}
    from PIL import Image
    for label in args.views:
        sections = {}
        for index, mode in enumerate(modes):
            marker = f'{label}_{index}'
            section = log.split('RIVER_BEGIN_'+marker)[1].split('RIVER_END_'+marker)[0]
            sections.setdefault(mode, []).append(section)
        result[label] = {}
        for mode, windows in sections.items():
            timings = result[label].setdefault(mode, {}) if args.paired else result[label]
            for timer in ['Main View', 'Water surface', 'Water SSR prepass', 'Water shading', 'Water foam fields']:
                pattern = (r'Main View \d+' if timer == 'Main View' else re.escape(timer)) + r': ([0-9.]+)ms'
                samples = [float(v) for window in windows for v in re.findall(pattern, window)[10:]]
                if samples:
                    timings[timer] = dict(median_ms=statistics.median(samples), samples=len(samples))
        Image.open(home/'screenshots'/f'{label}.tga').save(root/f'{label}.png')
        Image.open(home/'screenshots'/f'{label}-later.tga').save(root/f'{label}-later.png')
        Image.open(home/'screenshots'/f'{label}-foam.tga').save(root/f'{label}-foam.png')
        if args.paired:
            Image.open(home/'screenshots'/f'{label}-off.tga').save(root/f'{label}-off.png')
        if args.flow_arrows:
            Image.open(home/'screenshots'/f'{label}-flow.tga').save(root/f'{label}-flow.png')
    (root/'results.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))


if __name__ == '__main__':
    main()
