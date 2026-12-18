"""Isolated Windows SP regression. Run from repo root with exported LightScenes."""
import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

ROOMS = {'hoth3': (7752, -1076, 308), 't2_rogue': (-68, 196, -520),
         'vjun3': (-9348, 252, 3776), 'taspir1': (-768, -704, 696),
         'kor2': (3240, 3032, -2490), 'vjun1': (-7000, 6500, 880)}
BASE = """set r_mode -1
set r_customwidth 480
set r_customheight 270
set r_swapInterval 0
set com_maxfps 0
set com_maxfpsMinimized 0
set com_maxfpsUnfocused 0
set in_mouse 0
set in_nograb 1
set r_hdr 1
set r_linearLighting 1
set r_pbrPhysical 1
set r_cameraMode 1
set r_cameraAperture 12
set r_cameraISO 100
set r_cameraShutterSeconds 0.016
set r_autoExposure 0
set r_gameplayAutoExposure 0
set r_specularMapping 1
set r_deluxeSpecular 1
set r_cubeMapping 1
set r_ssr 0
set r_lightScene 2
set r_lightSceneLocal 1
set r_lightSceneCookies 1
set r_ltcAreaLights 1
set r_ltcAutoAreaLights 1
set r_ltcMaxLights 64
set r_forwardPlus 1
set r_spotLights 1
set r_spotLightCookies 2
set r_volumetricFog 0
set r_ssgi 0
set r_diffuseIBL 0
set r_motionBlur 0
set r_picmip 1
set r_shaderProgramLazy 1
set r_shaderCompileProcesses 0
set r_captureShaderTime 1000
set con_notifytime -1
set cg_fov 80
set helpUsObi 1
fixedtime 16
wait 30
developer 0
devmap {map}
wait 160
com_maxfps 60
wait 70
com_maxfps 0
set helpUsObi 1
fixedtime 16
developer 1
cam_disable
lock_disable
exitview
god
notarget
noclip
cg_draw2D 0
cg_drawGun 0
cg_thirdPerson 0
fx_freeze 2
r_drawentities 0
wait 10
r_forceSun 0
r_atmosphere 0
r_pbrInfo
r_ssr
r_cubeMapping
r_deluxeSpecular
r_cameraMode"""


def run(args):
    target = args.output.resolve()
    target.mkdir(parents=True, exist_ok=False)
    home = target / 'home/OpenJK'
    (home / 'maps').mkdir(parents=True)
    for file in ('openjk_sp.x86_64.exe', 'rdsp-rend2_x86_64.dll', 'SDL2.dll',
                 'rend2_glslc.exe', 'jagamex86_64.dll'):
        shutil.copy2(args.bin / file, target)
    shutil.copy2(target / 'jagamex86_64.dll', home)
    if args.shader_dir:
        shaders = list(args.shader_dir.glob('*.glsl'))
        if not shaders:
            raise ValueError('Expected GLSL sources in '+str(args.shader_dir))
        (home / 'glsl').mkdir()
        for shader in shaders:
            shutil.copy2(shader, home / 'glsl')
    commands, shots = [], []
    if args.external_glsl is not None:
        commands.append('set r_externalGLSL '+str(args.external_glsl))
    if args.materials:
        commands.extend(['set r_autoPBR 2', 'set r_autoPBRConvert 1'])
    if args.wet:
        commands.extend(['set r_weatherWetness 1', 'set r_weatherWetnessFilm 1', 'set r_ssrMaxRoughness 1'])
    for m in args.maps:
        if not args.missing:
            source = Path('build/relighting/lightscene/maps') / (m+'.lightscene.json')
            if args.empty:
                doc = json.loads(source.read_bytes())
                doc['sources'] = []
                (home/'maps'/source.name).write_text(json.dumps(doc))
            else:
                shutil.copy2(source, home / 'maps')
        cfg = BASE.format(map=m).replace('set r_ssr 0', 'set r_ssr '+str(args.ssr))
        cfg = cfg.replace('set r_cubeMapping 1', 'set r_cubeMapping '+str(args.cube))
        cfg = cfg.replace('set r_lightScene 2', 'set r_lightScene '+str(args.scene))
        cfg = cfg.replace('set r_lightSceneLocal 1', 'set r_lightSceneLocal '+str(args.local))
        commands.extend(['set r_lightSceneReflections '+str(args.room), cfg])
        if args.survey:
            views = json.loads((Path('build/relighting')/m/'survey/index.json').read_bytes())['views']
            x, y, z, angle, tilt = views[0]['pose']
        else:
            x, y, z = ROOMS[m]
        if args.actor:
            commands += ['r_drawentities 1', 'cg_thirdPerson 1', 'cg_thirdPersonRange 84',
                         'playermodel stormtrooper', 'wait 60']
        def shot(tag, yaw=0, pitch=47, dx=0, debug=0, energy=0):
            stem = m+'-'+tag
            shots.append(stem)
            pos = f'fxcam {x+dx} {y} {z} {yaw} {pitch}'
            if args.actor:
                pos = f'setviewpos {x+dx} {y} {z-26} {yaw}'
            commands.extend(['echo TEST_'+stem, 'r_ssrDebug '+str(debug),
                             'r_pbrEnergyDebug '+str(energy), 'cam_disable', 'wait 2',
                             pos, 'wait 12', pos, 'wait 8', pos, 'wait 2', 'r_lightSceneInfo',
                             'r_cameraDebug 3', 'wait 2', 'screenshot_tga '+stem,
                             'wait 3', 'r_cameraDebug 0'])
        if args.survey:
            # Both debug passes preserve unrelated non-receiver pixels.
            shot('cube', angle, tilt, debug=8)
            shot('emitters', angle, tilt, debug=11)
            commands.extend(['r_ssrDebug 0', 'r_drawentities 1', 'fx_freeze 0'])
            continue
        shot('final')
        if args.benchmark:
            commands.extend(['wait 90', 'r_sunShadowBenchmark 480', 'wait 1060'])
        shot('repeat')
        if args.energy:
            shot('diffuse', energy=1)
            shot('specular', energy=2)
        if args.ssr:
            for tag, debug in [('cube',8), ('ssr',7), ('hybrid',9), ('rough',2),
                               ('confidence',6), ('delta',10)]:
                shot(tag, debug=debug)
        if args.wet:
            commands.extend(['r_weatherSurfaceDebug 2'])
            shot('wetmask', 270, 22)
            commands.extend(['r_weatherSurfaceDebug 0'])
            shot('grazing', 270, 22)
            if args.ssr:
                shot('grazingraw', 270, 22, debug=7)
                shot('grazingconfidence', 270, 22, debug=6)
                shot('grazingcube', 270, 22, debug=8)
                shot('grazinghybrid', 270, 22, debug=9)
                shot('grazingrough', 270, 22, debug=2)
                if not args.cube:
                    shot('grazingbackground', 270, 22, debug=11)
        if args.lamp:
            shot('lamp', 51, -77)
            shot('mirror', 51, 84)
            if args.ssr:
                shot('mirrorcube', 51, 84, debug=8)
                shot('mirrorraw', 51, 84, debug=7)
                shot('mirrorconfidence', 51, 84, debug=6)
                shot('mirrorrough', 51, 84, debug=2)
            shot('mirrorspec', 51, 84, energy=2)
        if args.wall:
            # +Y intersects textures/hoth/h_wall_01 at 180 units,
            # outside the local influence but inside the room.
            shot('wall', 90, 0)
            shot('wallcube', 90, 0, debug=8)
            shot('wallrough', 90, 0, debug=2)
            shot('wallconfidence', 90, 0, debug=6)
        if args.motion:
            for i in range(6):
                shot('move'+str(i), yaw=i*12, dx=i*16)
            # Look across the 32-unit lateral transition without moving the eye through a wall.
            for i, pitch in enumerate((40, 34, 30, 26, 22, 18, 14)):
                shot('edge'+str(i), pitch=pitch)
            if m == 'hoth3':
                x, y, z = 10218, -2904, -126
                shot('otherroom', 225, 12)
                shot('othercube', 225, 12, debug=8)
                x, y, z = ROOMS[m]
        if args.reload:
            commands.extend(['r_lightSceneReload','wait 20'])
            shot('reload')
        commands.extend(['r_drawentities 1','fx_freeze 0','r_pbrEnergyDebug 0','r_ssrDebug 0'])
    (home/'autoexec_sp.cfg').write_text('\n'.join(commands+['echo ROOM_DONE','wait 15','quit'])+'\n')
    cmd = [str(target/'openjk_sp.x86_64.exe')]
    for k, v in dict(r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0,
                     cl_renderer='rdsp-rend2', fs_basepath=args.install.resolve(),
                     fs_homepath=home.parent, fs_game='OpenJK', s_initsound=0,
                     com_bootlogo=0, logfile=2).items():
        cmd.extend(['+set', k, str(v)])
    si = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    with (target/'console.txt').open('w') as log:
        subprocess.run(cmd, cwd=target, startupinfo=si, stdout=log, stderr=log, timeout=900, check=True)
    log = (home/'qconsole.log').read_text(errors='replace')
    assert 'ROOM_DONE' in log and all((home/'screenshots'/(s+'.tga')).exists() for s in shots)
    expected = args.scene == 2 and args.room and args.cube and not args.missing
    assert log.count('room probe ready=1') == (sum(m in ROOMS and m not in ('kor2', 'vjun1') for m in args.maps) if expected else 0)
    if args.benchmark:
        assert 'sunShadowBenchmark: 480 frames' in log
    if not args.survey and not args.actor and not args.wet:
        for m in args.maps:
            def pixels(tag):
                return (home/'screenshots'/(m+'-'+tag+'.tga')).read_bytes()
            if m in ('hoth3', 't2_rogue', 'vjun3', 'taspir1'):
                assert pixels('final') == pixels('repeat'), m+' A/A mismatch'
                if args.reload:
                    assert pixels('final') == pixels('reload'), m+' reload mismatch'
    if args.scene == 2 and args.local and not args.missing:
        for block in log.split('TEST_')[1:]:
            assert 'Local owner=LightScene' in block and 'localDirect=legacy' in block
    if args.reload:
        for m in args.maps:
            def generation(tag):
                block = log.split('TEST_'+m+'-'+tag, 1)[1].split('TEST_', 1)[0]
                return int(re.search(r'generation=(\d+)', block).group(1))
            assert generation('reload') == generation('final') + 1
    print(target, len(shots), 'OK', flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('output', type=Path)
    p.add_argument('--bin', type=Path, required=True)
    p.add_argument('--install', type=Path, default=Path('C:/Program Files (x86)/Steam/steamapps/common/Jedi Academy/GameData'))
    p.add_argument('--external-glsl', type=int, choices=[0, 1],
                   help='Test built-in or external loading independently of file presence')
    p.add_argument('--shader-dir', type=Path,
                   help='Copy *.glsl overrides into the isolated profile')
    p.add_argument('--maps', nargs='+', default=['hoth3'])
    for flag in ('room', 'cube', 'ssr', 'local'):
        p.add_argument('--'+flag, type=int, choices=[0,1], default=1)
    p.add_argument('--scene', type=int, choices=[0,1,2], default=2)
    for flag in ('reload', 'actor', 'motion', 'missing', 'energy', 'wet', 'benchmark', 'survey', 'materials', 'lamp', 'wall', 'empty'):
        p.add_argument('--'+flag, action='store_true')
    args = p.parse_args()
    if args.wall and (args.maps != ['hoth3'] or not args.ssr or args.actor or args.survey):
        p.error('Wall route requires hoth3 with SSR and a fixed camera')
    if args.missing and args.empty:
        p.error('Choose either missing or empty')
    if args.reload and (args.survey or args.missing or not args.scene):
        p.error('Reload check requires a published scene and a regular route')
    if args.survey:
        if not args.ssr or not args.cube:
            p.error('Survey requires both cube and SSR')
        allowed = {f.name.split('.')[0] for f in Path('build/relighting/lightscene/maps').glob('*.lightscene.json')}
    else:
        allowed = set(ROOMS)
    if not set(args.maps) <= allowed:
        p.error('Map outside survey')
    run(args)
