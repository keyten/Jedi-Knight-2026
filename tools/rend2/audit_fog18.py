import argparse
import os
import hashlib
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

conflicts = ['r_volumetric' + n for n in ('ShaderAnimation', 'ShaderStages', 'CompilerLights', 'AdditiveLights', 'PatchLights')]
scale = 'r_volumetricFogStaticScale'
entities = ['r_volumetricModelLights', 'r_volumetricBrushLights']
material_controls = entities + ['r_volumetricCompilerScale', 'r_volumetricEmitterDistance',
                               'r_volumetricEmitterMaxLights', 'r_volumetricFogDlightShadows']
settings = [scale, *conflicts, *material_controls, 'r_lightScene', 'r_lightSceneLocal', 'r_lightSceneFog', 'r_lightSceneFogScaleEnable', 'r_lightSceneGrid', 'r_volumetricFog', 'r_volumetricAreaLights', 'r_depthPrepass', 'r_cameraMode', 'r_autoExposure', 'r_gameplayAutoExposure', 'r_exposureCompensation', 'r_hiddenWindow', 'r_offscreenPresent', 'r_fullscreen']

def digest(data):
    return hashlib.sha256(data).hexdigest()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('main', type=Path)
    ap.add_argument('output', type=Path)
    ap.add_argument('profile', choices=['installed', 'rooms'])
    ap.add_argument('maps', nargs='+')
    ap.add_argument('--renderer', type=Path, help='SP renderer DLL built from the checkout')
    ap.add_argument('--cache', type=Path, help='copy a completed SP glslcache directory')
    ap.add_argument('--no-scale', action='store_true')
    ap.add_argument('--no-local-fog', action='store_true')
    ap.add_argument('--bad-package', action='store_true', help='truncate the private ZIP central directory')
    ap.add_argument('--bad-scene', action='store_true')
    ap.add_argument('--omit-scene', action='append', default=[])
    ap.add_argument('--fx', action='store_true', help='inject a stock effect at the fixed camera')
    ap.add_argument('--legacy', action='store_true', help='use automatic LTC and material world instead of local LightScene')
    ap.add_argument('--stress', action='store_true', help='VID restart, movement, no depth and legacy fog modes')
    ap.add_argument('--paths', action='store_true', help='also isolate each material switch with the existing guards')
    ap.add_argument('--perf', action='store_true', help='profile each map after warm-up')
    ap.add_argument('--control', action='store_true', help='only capture the installed/owner-off configuration')
    args = ap.parse_args()
    repo = args.main.resolve()
    game = repo.parent / 'OpenJK/build-rend2'
    run = args.output.resolve()
    run.mkdir(parents=True, exist_ok=False)
    base = run / 'data/base'
    base.mkdir(parents=True)
    home = run / 'home/improv'
    home.mkdir(parents=True)
    for name in ['openjk_sp.x86_64.exe', 'rdsp-rend2_x86_64.dll', 'SDL2.dll', 'rend2_glslc.exe', 'jagamex86_64.dll']:
        shutil.copy2(game / name, run / name)
    if args.renderer:
        assert args.renderer.name == 'rdsp-rend2_x86_64.dll'
        shutil.copy2(args.renderer, run / args.renderer.name)
    if args.cache:
        shutil.copytree(args.cache, home/'glslcache')
    shutil.copy2(run / 'jagamex86_64.dll', base)
    # Link archives read-only by convention. All engine writes go to a fresh home.
    for p in (game / 'base').glob('*.pk3'):
        if args.profile == 'rooms' and p.name not in {f'assets{i}.pk3' for i in range(4)}:
            continue
        os.link(p, base / p.name)
    auto = (game / 'base/autoexec_sp.cfg').read_text().strip()
    assert auto == 'exec improv.cfg'
    (base / 'autoexec_sp.cfg').write_text(auto + '\n')
    with zipfile.ZipFile(game / 'base/improv_30_content.pk3') as z:
        cfg = z.read('improv.cfg').decode()
        assert not re.search(r'(?im)^.*(?:r_hiddenWindow|r_offscreenPresent|r_fullscreen|fs_homepath|vid_restart).*$', cfg)
    if args.profile == 'rooms':
        (base/'improv.cfg').write_text(cfg)
    exe = run / 'openjk_sp.x86_64.exe'
    assert b'r_hiddenWindow' in exe.read_bytes()
    assert b'r_offscreenPresent' in (run / 'rdsp-rend2_x86_64.dll').read_bytes()
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    assert startup.wShowWindow == 0 and startup.dwFlags & subprocess.STARTF_USESHOWWINDOW
    saved = (Path.home() / 'Documents/My Games/OpenJK/base/openjk_sp.cfg').read_text(errors='replace')
    seed = []
    for key in [scale, *conflicts, *material_controls]:
        v = re.search(r'(?im)^seta '+key+r' "([0-9.]+)"$', saved)
        if v:
            seed.append('set '+key+' '+str(float(v[1])))
    (home / 'openjk_sp.cfg').write_text('\n'.join(seed)+'\n')
    receipt = {}
    if args.profile == 'rooms':
        rooms = repo / 'build/relighting/rooms16/after'
        manifest = json.loads((rooms / 'manifest.json').read_bytes())
        with zipfile.ZipFile(home / 'fog18.pk3', 'x', zipfile.ZIP_DEFLATED) as out, zipfile.ZipFile(base / 'assets0.pk3') as stock:
            for name, entry in manifest.items():
                path = 'maps/'+name+'.lightscene.json'
                data = (rooms / path).read_bytes()
                bsp = digest(stock.read('maps/'+name+'.bsp'))
                assert digest(data) == entry['sha256'] and bsp == json.loads(data)['bspSha256'], name
                receipt[name] = [digest(data), bsp]
                if name not in args.omit_scene:
                    out.writestr(path, b'{' if args.bad_scene and name in args.maps else data)
        if args.bad_package:
            with (home/'fog18.pk3').open('r+b') as damaged:
                damaged.seek(-22, os.SEEK_END)
                damaged.truncate()
        late = ['con_notifytime -1','r_lightSceneGrid 0', 'r_lightSceneLocal '+str(int(not args.legacy)), 'r_cameraMode 1', 'r_cameraAperture 8', 'r_cameraISO 100',
                'r_cameraShutterSeconds .016', 'r_autoExposure 0', 'r_gameplayAutoExposure 0',
                'r_lightSceneFogScaleEnable '+str(int(not args.no_scale)),
                'r_lightSceneFog '+str(int(not args.no_local_fog))]
        (base/'autoexec_sp.cfg').write_text(auto+'\n'+'\n'.join(late)+'\n')
        (run / 'resources.json').write_text(json.dumps(receipt, indent=2))
    commands = ['echo FOG18_POST_EXEC', *settings]
    cameras = {'hoth2': [6096,-3040,1508,0,-12], 'taspir1': [-1456,1960,1336,270,-12],
               't1_rail': [5792,0,200,0,-12], 't3_stamp': [-4836,1088,560,155,9]}
    rooms_tour = json.loads((repo/'build/relighting/rooms16/tour.json').read_bytes())
    for name in args.maps:
        assert re.fullmatch(r'[a-z0-9_]+',name)
        commands += ['devmap '+name,'wait 80','echo FOG18_MAP_'+name,*settings,'r_lightSceneInfo','r_vfog']
        if args.profile == 'rooms':
            pose = cameras.get(name)
            if pose is None:
                pose = rooms_tour[name][0] if name in rooms_tour else None
            if pose is None:
                survey = repo/'build/relighting'/name/'survey/index.json'
                if survey.exists():
                    pose = json.loads(survey.read_bytes())['views'][0]['pose']
            map_commands = ['developer 1','set helpUsObi 1','fixedtime 16','cam_disable','lock_disable','exitview',
                            'cg_draw2D 0','cg_drawGun 0','cg_thirdPerson 0','fx_freeze 2','r_captureShaderTime 1000']
            if pose:
                map_commands += ['fxcam '+' '.join(map(str,pose[:5]))]
            map_commands += ['developer 0','con_notifytime -1','wait 96']
            cases = [('installed', None, None, 0), ('clean',0,None,0), ('grid',1,None,0),
                     ('owner',1,None,1), ('ownerAA',1,None,1)]
            cases.extend((k.replace('r_volumetric',''),0,k,1) for k in conflicts + entities)
            if args.paths:
                cases.extend(('legacy'+k.replace('r_volumetric',''),0,k,0) for k in conflicts+entities)
            if args.control:
                cases = cases[:1] + [('controlAA',None,None,0)]
            # Restore the seed after changing maps so every 'installed' row is independent.
            map_commands = seed + map_commands
            for label, grid, conflict, owner in cases:
                if grid is not None:
                    map_commands += ['set '+scale+' '+str(grid)]
                    map_commands += ['set '+k+' '+str(int(k==conflict)) for k in conflicts + entities]
                map_commands += ['r_lightSceneFogOwner '+str(owner),'r_volumetricFogDebug 4','wait 16',
                                 'echo FOG18_SAMPLE_'+name+'_'+label,'r_lightSceneInfo','r_vfogLightStats',
                                 'screenshot_tga '+name+'-'+label, 'wait 6']
                if args.paths:
                    map_commands += ['r_volumetricEmitterTest scene','wait 8']
                if label in ('installed','clean','owner','ownerAA','controlAA'):
                    for debug, suffix in [(3,'sun'),(5,'baked'),(0,'lit')]:
                        map_commands += ['r_volumetricFogDebug '+str(debug),'wait 16','screenshot_tga '+name+'-'+label+'-'+suffix,'wait 6']
            if args.bad_scene or args.bad_package or name in args.omit_scene or args.legacy:
                map_commands += ['r_lightSceneFogOwner 0',*seed,'wait 48','r_volumetricFogDebug 4','wait 16',
                                 'screenshot_tga '+name+'-fallback0','wait 6','r_lightSceneFogOwner 1','wait 16',
                                 'screenshot_tga '+name+'-fallback1','wait 6','r_vfogLightStats']
            if args.fx:
                map_commands += ['developer 1','con_notifytime -1','r_volumetricEmitterTest','fx_freeze 0','r_volumetricFogDebug 4',
                                 *['set '+k+' 0' for k in conflicts+entities], 'r_lightSceneFogOwner 1',
                                 'wait 64','echo FOG18_FX_OFF','r_lightSceneInfo','r_vfogLightStats',
                                 'screenshot_tga '+name+'-fxOff','wait 6',
                                 'fxplay atst/side_alt_explosion 96 18','wait 3','echo FOG18_FX_ON',
                                 'r_lightSceneInfo','r_vfogLightStats','screenshot_tga '+name+'-fxOn','wait 10']
            if args.stress and name == args.maps[0] and pose:
                map_commands += ['developer 1','con_notifytime -1']
                moved = list(pose[:5])
                moved[0] += 72
                map_commands += [*['set '+k+' 0' for k in conflicts + entities],
                                 'r_lightSceneFogOwner 1','r_ltcMaxLights 1','wait 12','r_lightSceneInfo',
                                 'fxcam '+' '.join(map(str,moved)),'wait 12','r_lightSceneInfo',
                                 'vid_restart','wait 64','r_lightSceneInfo']
                for key in ('r_lightSceneFogScaleEnable','r_lightSceneFog','r_lightSceneLocal'):
                    map_commands += [key+' 0','vid_restart','wait 48','developer 1','fxcam '+' '.join(map(str,pose)),
                                     'r_volumetricFogDebug 4','wait 32','echo FOG18_SWITCH_'+key,key,'r_lightSceneInfo',
                                     'screenshot_tga '+name+'-'+key,'wait 8',key+' 1','vid_restart','wait 48']
                map_commands += ['r_volumetricFogLightCompute 0','r_ltcMaxLights 128','r_vfogLightStats','wait 24','r_vfogLightStats',
                                 'r_volumetricFogLightCompute 1','wait 16','r_vfogLightVerify','wait 16']
                for fog, depth in [(0,1),(1,1),(2,0),(2,1)]:
                    map_commands += ['r_volumetricFog '+str(fog),'r_depthPrepass '+str(depth),
                                     'vid_restart','wait 48','r_volumetricFog','r_depthPrepass','r_lightSceneInfo']
            if args.perf:
                map_commands += [*['set '+k+' 0' for k in conflicts+entities],
                                 'developer 0','r_volumetricFogDebug 0','set '+scale+' 1']
                for owner in (0,1):
                    map_commands += seed + ['set '+scale+' 1']
                    if owner:
                        map_commands += ['set '+k+' 0' for k in entities]
                        map_commands += ['r_lightSceneFogOwner 1','wait 16','r_vfogLightVerify','wait 16']
                    map_commands += ['r_lightSceneFogOwner '+str(owner),'wait 160',
                                     'echo FOG18_CPU_'+str(owner)]
                    for _ in range(64):
                        map_commands += ['wait 2','r_vfogLightStats']
                    map_commands += ['echo FOG18_GPU_'+str(owner),'r_speeds 100','wait 128',
                                     'r_speeds 0','echo FOG18_END_'+str(owner)]
            map_commands += ['r_volumetricFogDebug 0','fx_freeze 0']
            (home/(name+'18.cfg')).write_text('\n'.join(map_commands)+'\n')
            commands += ['exec '+name+'18.cfg']
    commands += ['echo FOG18_DONE','quit']
    (home / 'audit18.cfg').write_text('\n'.join(commands)+'\n')
    flags = dict(fs_basepath=base.parent, fs_homepath=home.parent, fs_game='improv', cl_renderer='rdsp-rend2', r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0, r_mode=-1, r_customwidth=416, r_customheight=234, logfile=2, com_bootlogo=0, s_initsound=0, r_shaderCompileProcesses=0)
    cmd = [str(exe)]
    for key, value in flags.items():
        cmd += ['+set', key, str(value)]
    if args.profile == 'rooms':
        cmd += ['+set','r_lightSceneGrid','0']
        commands.insert(0,'set r_lightSceneGrid 0')
        (home/'audit18.cfg').write_text('\n'.join(commands)+'\n')
    cmd += ['+exec','audit18.cfg']
    with (run/'stdout.log').open('w') as out:
        subprocess.run(cmd, cwd=run, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW, stdout=out, stderr=subprocess.STDOUT, check=True, timeout=3600)
    log = (home/'qconsole.log').read_text(errors='replace')
    if 'FOG18_DONE' not in log or any('FOG18_MAP_'+name not in log for name in args.maps):
        raise RuntimeError('incomplete map sequence')
    if args.profile == 'rooms':
        for name in args.maps:
            if name in receipt and name not in args.omit_scene and not args.bad_scene and not args.bad_package:
                assert 'bsp='+receipt[name][1]+' scene='+receipt[name][0] in log, name
            for label in (['installed'] if args.control else ['installed','clean','grid','owner','ownerAA']):
                assert (home/'screenshots'/(name+'-'+label+'.tga')).is_file(), (name,label)
if __name__ == '__main__':
    main()
