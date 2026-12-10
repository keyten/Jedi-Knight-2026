"""Compile an owned SSDM scene and run an isolated, offscreen SP smoke test.

Installed assets and binaries are read only. Outputs stay under build/ssdm-runtime.
Pass --run to launch; there is no installation or publishing step.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import zipfile
from make_spom_test import make_maps, height_blocks, shader_text

ROOT = Path(__file__).resolve().parents[2]

def prepare(args, height=height_blocks):
    runtime = ROOT / 'build/ssdm-runtime' / args.label
    base = runtime / 'authoring/base'
    home = runtime / 'home/ssdm_test'
    for directory in [base/'maps', base/'shaders', base/'textures/ssdm_test', home]:
        directory.mkdir(parents=True, exist_ok=True)
    make_maps(str(base), 'blocks', height, 24)
    shutil.copy2(base/'textures/spom_test/blocks.tga', base/'textures/ssdm_test/plain.tga')
    shader = shader_text('textures/ssdm_test/relief', 'textures/spom_test/blocks', 'blocks', .10, .5, 0, 0)
    shader = shader.replace('\tpomSilhouette\n', '')
    shader += 'textures/ssdm_test/room\n{\n { map textures/ssdm_test/plain rgbGen identity }\n { map $lightmap blendFunc GL_DST_COLOR GL_ZERO rgbGen identity }\n}\n'
    (base/'shaders/ssdm_test.shader').write_text(shader)
    (base/'shaders/shaderlist.txt').write_text('ssdm_test\n')
    (home/'ui').mkdir(exist_ok=True)
    (home/'ui/ingame.txt').write_text('loadmenu { "ui/ssdm-freeze.menu" }\n')
    (home/'ui/ssdm-freeze.menu').write_text('menuDef { name "ssdm_freeze" rect 0 0 0 0 fullScreen 0 visible 1 onOpen { setcvar "cl_paused" "1"; } }\n')
    source = base/'maps/ssdm_test.map'
    shutil.copy2(ROOT/'tools/rend2/ssdm_fixture.map', source)
    with (runtime/'compiler.log').open('w') as log:
        for options in [['-meta'], ['-vis'], ['-light', '-fast', '-samples', '2']]:
            command = [str(args.compiler.resolve()), '-game', 'ja', '-fs_basepath', str(base.parent),
                       '-fs_game', 'base', '-threads', '2'] + options + [str(source)]
            subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
    with zipfile.ZipFile(home/'ssdm_test.pk3', 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in base.rglob('*'):
            if path.is_file() and path.suffix not in ['.map', '.prt', '.srf', '.lin']:
                archive.write(path, path.relative_to(base))
    for name in ['openjk_sp.x86_64.exe', 'jagamex86_64.dll']:
        shutil.copy2(args.engine_binaries/name, runtime/name)
    shutil.copy2(args.engine_binaries/'jagamex86_64.dll', home/'jagamex86_64.dll')
    for name in ['rdsp-rend2_x86_64.dll', 'rend2_glslc.exe']:
        shutil.copy2(args.renderer_binaries/name, runtime/name)
    shutil.copy2(ROOT/'lib/SDL2/bin/x64/SDL2.dll', runtime/'SDL2.dll')
    settings = dict(cl_renderer='rdsp-rend2', r_reliefMapping=args.mode, r_ssdmSilhouette=1,
        r_normalMapping=1, r_ext_framebuffer_multisample=0, r_mode=-1, r_customwidth=640,
        r_customheight=360, r_fullscreen=0, r_offscreenPresent=1, r_swapInterval=0,
        com_maxfps=60, com_maxfpsUnfocused=60, com_maxfpsMinimized=60, com_bootlogo=0,
        in_mouse=0, s_initsound=0, logfile=2, developer=0, r_hdr=1, r_picmip=0,
        r_shaderProgramLazy=1, r_shaderCompileProcesses=0, r_depthPrepass=1,
        r_motionBlur=1, r_motionBlurShutterAngle=0, r_volumetricFog=0, r_volumetricWater=0,
        r_waterSurface=0, r_atmosphere=0, r_clouds=0, r_autoGrass=0, r_ssao=0,
        r_aoMode=2, r_contactShadows=1, r_ssr=1, r_ssgi=1, r_bloom=0, r_skinSSS=0,
        r_sunlightMode=2, r_sunShadows=1, r_sunShadowMode=1, r_forceSun=1,
        r_phongTessellation=0, r_pomSilhouette=0, r_autoExposure=0, r_dynamicGlow=0,
        cg_draw2D=0, cg_drawGun=0, cg_thirdPerson=0, r_drawentities=0, con_notifytime=-1)
    commands = ['wait 40', 'devmap ssdm_test', 'wait 120', 'exitview', 'cam_disable',
        'lock_disable', 'god', 'notarget', 'noclip', 'cg_draw2D 0', 'cg_drawGun 0',
        'cg_thirdPerson 0', 'r_drawentities 0', 'con_notifytime 0', 'clear',
        'setviewpos 180 -280 180 125',
        'wait 60', 'uimenu ssdm_freeze', 'wait 10', 'r_reliefMapping', 'screenshot_tga ssdm_on', 'r_ssdmDebug 3',
        'wait 10', 'screenshot_tga ssdm_coverage', 'r_ssdmDebug 1', 'wait 10',
        'screenshot_tga ssdm_uv', 'r_ssdmDebug 0', 'r_ssdmSilhouette 0', 'wait 15',
        'screenshot_tga ssdm_no_silhouette', 'r_ssdmStrength 0', 'wait 15',
        'screenshot_tga ssdm_flat', 'echo SSDM_RUNTIME_DONE', 'wait 10', 'quit']
    (home/'autoexec_sp.cfg').write_text('\n'.join(commands)+'\n')
    launch = [str(runtime/'openjk_sp.x86_64.exe'), '+set', 'fs_basepath', str(args.installation.resolve()),
              '+set', 'fs_homepath', str(runtime/'home'), '+set', 'fs_game', 'ssdm_test']
    for key, value in settings.items():
        launch += ['+set', key, str(value)]
    (runtime/'launch.json').write_text(json.dumps(launch, indent=2))
    return runtime, home, launch

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['installation', 'engine-binaries', 'renderer-binaries', 'compiler']:
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--label', required=True)
    parser.add_argument('--mode', type=int, choices=[0, 1, 2], default=2)
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    assert re.fullmatch('[A-Za-z0-9_-]+', args.label)
    runtime, home, launch = prepare(args)
    print('Prepared', runtime, flush=True)
    if not args.run:
        return
    with (runtime/'process.log').open('w') as log:
        process = subprocess.Popen(launch, cwd=runtime, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=0x08000000)
        try:
            code = process.wait(timeout=300)
        except subprocess.TimeoutExpired:
            process.terminate(); process.wait(timeout=20)
            raise RuntimeError('Own isolated smoke test timed out')
    text = (home/'qconsole.log').read_text(errors='replace')
    assert code == 0 and 'SSDM_RUNTIME_DONE' in text, 'smoke did not complete'
    assert not re.search(r'ERROR:|GL_INVALID|GLSL.*(?:failed|error)|incomplete', text, re.I), 'renderer error'
    captures = sorted((home/'screenshots').glob('ssdm_*.tga'))
    assert len(captures) == 5, 'missing captures'
    if args.mode == 2:
        coverage = (home/'screenshots/ssdm_coverage.tga').read_bytes()[18:]
        assert sum(coverage[i+1] > 180 and coverage[i] < 100 and coverage[i+2] < 100
                   for i in range(0, len(coverage)-2, 3)) > 100, 'no accepted SSDM pixels'
        on = (home/'screenshots/ssdm_on.tga').read_bytes()
        flat = (home/'screenshots/ssdm_flat.tga').read_bytes()
        assert on != flat, 'height maps had no effect'
    result = dict(mode=args.mode, exit_code=code, captures=[str(p) for p in captures],
                  screen_effects=['GTAO', 'contact shadows', 'SSR', 'SSGI'], timing_claim=False)
    (runtime/'results.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))

if __name__ == '__main__':
    main()
