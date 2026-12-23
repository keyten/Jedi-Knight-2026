"""Audit the 34-map RC package with isolated, hidden Windows single player."""
import argparse
from collections import Counter
from contextlib import ExitStack
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
from statistics import median
import time
from zipfile import ZipFile

from audit_fog27a import CONTENT, LOCKED, POSES, RC, digest, digest_bytes, settings, verify_cfg

EFFECTS = ('row', 'pair', 'hall', 'vault')
SETTLED_POSES = {
    'academy4': (-1570, -1005, 760, -66, 10),
    't1_inter': (-34, -290, 199, -143, 22),
    't1_surprise': (6864, -5120, 560, 247, 0),
    't2_dpred': (-319, 1267, 97, 205, 5),
    't2_wedge': (7835, -3051, 877, 154, 0),
}
CAPS = 'maps/t1_fatal.ent'
CAP_MODEL = b'models/map_objects/factory/coolant_cap_rotated.md3'
# Close views from the original tube_caps replay, one view at each end of each bay.
CAP_VIEWS = ((404, -576, 4232, 0, -8), (300, -576, 4232, 180, -8),
             (-3756, 3008, 4616, 0, -8), (-3860, 3008, 4616, 180, -8))
CAP_ORIGINS = [(x + dx, y + dy, z + 24)
               for x, y, z in ((192, -624, 4224), (-3968, 2960, 4608))
               for dx in (16, 304) for dy in (24, 72)]
SAFE_SEED = re.compile(r'[A-Za-z]\w*', re.ASCII)
NUMBER = re.compile(r'[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?', re.I)
SHADER_ERROR = re.compile(
    r"(?:GLSL|shader).*(?:compile failed|link failed|compilation failed|"
    r"failed to (?:compile|link)|error:|\bfatal\b)"
    r"|(?:could not|couldn't|failed to) (?:compile|link).*\bshader\b"
    r"|compute program .*?failed to (?:compile|link)"
    r"|(?:error|failed).*(?:compiling|linking).*(?:GLSL|shader)|(?:^|\s)ERROR:\s+\d+:\d+:",
    re.I)


def archive_paths(root):
    build = root / 'build'
    content = build / 'campaign19/sp/install/base'
    rc = build / 'lighting-rc' / RC
    rooms = build / 'relighting/rooms19/zz_rooms19_korriban_fx.pk3'
    return [content / name for name in CONTENT], rc, rooms


@lru_cache(maxsize=None)
def input_digest(path, _size, _mtime_ns):
    return digest(path)


def fingerprint(path):
    stat = path.stat()
    return input_digest(path, stat.st_size, stat.st_mtime_ns)


def zip_entries(pack):
    return {entry.filename.lower(): entry for entry in pack.infolist() if not entry.is_dir()}


def inventory(root):
    content, rc, rooms = archive_paths(root)
    with ExitStack() as stack:
        packs = {path.name: stack.enter_context(ZipFile(path)) for path in [*content, rc, rooms]}
        entries = {name: zip_entries(pack) for name, pack in packs.items()}
        rc_entries = entries[RC]
        # The lighting archive may own lighting resources and its cookies only.
        unexpected = sorted(name for name in rc_entries if not (
            re.fullmatch(r'maps/\w+\.lightscene\.json', name)
            or re.fullmatch(r'maps/\w+/lighting/grid\.[\w.]+', name)
            or name.startswith('gfx/')))
        if unexpected or len(rc_entries) != sum(not x.is_dir() for x in packs[RC].infolist()):
            raise ValueError(f'Unexpected or duplicated RC entries: {unexpected}')
        maps = sorted(name[5:-16] for name in rc_entries if name.endswith('.lightscene.json'))
        if len(maps) != 34:
            raise ValueError(f'Expected 34 RC maps, got {len(maps)}')
        stock = [path.name for path in content[:4]]
        project = [path.name for path in content] + [RC]
        result = {}
        for map_name in maps:
            bsp = f'maps/{map_name}.bsp'
            scene = f'maps/{map_name}.lightscene.json'
            files = [bsp, scene, f'maps/{map_name}.ent', f'mapcfg/{map_name}.cfg']
            files += sorted(name for name in rc_entries if name.startswith(f'maps/{map_name}/lighting/grid.'))
            providers = {
                profile: {name: next((p for p in reversed(order) if name in entries[p]), None)
                          for name in files}
                for profile, order in (('stock', stock), ('rc', project))
            }
            scene_data = json.loads(packs[RC].read(rc_entries[scene]))
            bsp_pak = providers['rc'][bsp]
            bsp_hash = digest_bytes(packs[bsp_pak].read(entries[bsp_pak][bsp]))
            if bsp_hash != scene_data['bspSha256']:
                raise ValueError(f'{map_name}: RC scene targets a different BSP')
            result[map_name] = dict(providers=providers, bsp_sha256=bsp_hash,
                                    scene_sha256=digest_bytes(packs[RC].read(rc_entries[scene])))
        effects = {}
        room = packs[rooms.name]
        for name in EFFECTS:
            path = f'effects/env/kor_fire_{name}.efx'
            data = room.read(path).decode('ascii')
            if len(re.findall(r'(?im)^\s*FillLight\s*(?:\{|$)', data)) != 1:
                raise ValueError(f'Expected a single FillLight in {path}')
            effects[name] = data
        rooms_check = {}
        for map_name in ('kor1', 'kor2'):
            ent = room.read(f'maps/{map_name}.ent').decode('latin1')
            cfg = room.read(f'mapcfg/{map_name}.cfg').decode('latin1')
            active_filter = re.search(r'(?im)^set r_removeLightsFromFx "([^"]+)"', cfg)[1]
            targets = Counter(re.findall(r'(?im)"(?:fxFile|effect)"\s+"(env/kor_fire_\w+)"', ent))
            used = {name for name in targets}
            if used != {name for name in active_filter.split(',') if name.startswith('env/kor_fire_')}:
                raise ValueError(f'{map_name}: variant assignments and filter disagree')
            rooms_check[map_name] = dict(assignments=targets, filter=active_filter)
        if set(effects) != {name.rsplit('_', 1)[1] for check in rooms_check.values()
                            for name in check['assignments']}:
            raise ValueError('Expected all four variants across rooms19')
        return dict(maps=result, rooms=rooms_check, effects=effects,
                    content_bsps=sorted(n for n in entries[CONTENT[-1]] if n.endswith('.bsp')),
                    content_ents=sorted(n for n in entries[CONTENT[-1]] if n.endswith('.ent')))


def caps_ent(original, experiment):
    entity = re.compile(rb'(?ms)^\{[ \t]*\r?\n.*?^\}')
    old, new = list(entity.finditer(original)), list(entity.finditer(experiment))
    if len(old) != len(new):
        raise ValueError('The caps patch targets a different ENT')
    changes = []
    for before, after in zip(old, new):
        if before[0] == after[0]:
            continue
        without_offset = re.sub(rb'(?m)^"zoffset" "23"\r?\n', b'', after[0], count=1)
        if without_offset != before[0] or CAP_MODEL not in before[0]:
            raise ValueError('Unexpected change in the caps patch')
        changes.append((before.start(), before.end(), after[0]))
    if len(changes) != 8:
        raise ValueError(f'Expected 8 coolant caps, got {len(changes)}')
    for start, end, replacement in reversed(changes):
        original = original[:start] + replacement + original[end:]
    return original


def cameras(pose):
    return ['developer 1', 'fxcam ' + ' '.join(map(str, pose)), 'developer 0'] if pose else []


def view(map_name, mode, settled):
    if mode.startswith('caps-'):
        return CAP_VIEWS[0]
    if settled and map_name in SETTLED_POSES:
        return SETTLED_POSES[map_name]
    return POSES.get(map_name)


def shot(label, pose=None):
    return [*cameras(pose), 'wait 8', 'viewpos', f'screenshot {label}', 'wait 16']


def camera_commands(pose):
    if not pose:
        return []
    return ['cam_disable', 'lock_disable', 'exitview', 'noclip', 'fx_freeze 2',
            *cameras(pose)]


def map_script(name, mode, record, resume, perf, settled):
    label = f'{mode}-{name}'
    pose = view(name, mode, settled)
    paths = record['providers']['rc']
    receive = ['wait 530' if settled else 'wait 144', 'helpUsObi 1', f'echo RC32_READY {name}', 'mapname',
               *LOCKED, 'r_lightScene', 'r_lightSceneLocal', 'r_lightSceneGrid',
               'r_lightSceneGridRefine', 'r_removeLightsFromFx', 'r_fxLights', 'r_forwardPlus',
               'r_autoExposure', 'r_gameplayAutoExposure', 'r_cameraMode',
               *[f'which {path}' for path in paths], 'r_lightSceneInfo']
    commands = [f'echo RC32_LOAD {name}', f'{resume or "devmap"} {name}', *receive,
                'cg_draw2D 0', 'cg_drawGun 0', 'cg_thirdPerson 0',
                *camera_commands(pose), 'r_captureShaderTime 1000',
                *shot(label, pose)]
    if mode.startswith('caps-'):
        for i, other in enumerate(CAP_VIEWS[1:], 2):
            commands += shot(f'{label}-view-{i}', other)
        z_step = 24 if mode == 'caps-test' else 1  # CGame samples at z + zoffset + 1.
        commands += ['r_lightSceneGridTrace 1']
        commands += [f'r_lightSceneInfo {x} {y} {z + z_step}' for x, y, z in CAP_ORIGINS]
        commands += ['r_lightSceneGridTrace 0']
    if mode == 'rooms':
        for effect in EFFECTS:
            path = f'effects/env/kor_fire_{effect}.efx'
            commands += [f'which {path}', f'echo RC32_FX {name} {effect}',
                         'fx_freeze 0', *cameras(pose), 'developer 1',
                         f'fxplay env/kor_fire_{effect} 96 0', 'wait 4',
                         'r_forwardPlusStats', *shot(f'{label}-{effect}', pose),
                         'developer 0', 'wait 200']
    if perf:
        commands += [*settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0)),
                     'r_swapInterval', 'com_maxfps', 'com_maxfpsMinimized', 'com_maxfpsUnfocused',
                     'fixedtime 1', 'wait 56']
        for tag, cvar, value in (('CPU', 'com_speeds', 1), ('GPU', 'r_speeds', 100)):
            commands += [*cameras(pose), f'{cvar} {value}', 'wait 10',
                         f'echo RC32_{tag}_BEGIN', 'wait 640', f'{cvar} 0',
                         f'echo RC32_{tag}_END', 'viewpos']
        commands += ['fixedtime 16', *settings(dict(com_maxfps=125, com_maxfpsUnfocused=125,
                                                   com_maxfpsMinimized=125))]
    if mode == 'transition' and not resume:
        commands = commands[:commands.index('cg_draw2D 0')]
        commands += ['cam_disable', 'lock_disable', 'exitview', 'wait 180',
                     'echo RC32_SAVE', 'save rc32', 'wait 40',
                     'echo RC32_RESTORE', 'load rc32', *receive, *shot(label)]
    return commands + ['fx_freeze 0', 'r_captureShaderTime 0', f'echo RC32_END {name}']


def quantiles(samples):
    if not samples:
        return None
    samples.sort()
    return dict(n=len(samples), median=median(samples),
                p95=samples[math.ceil(len(samples) * .95) - 1],
                p99=samples[math.ceil(len(samples) * .99) - 1])


def timings(block):
    cpu = block.partition('RC32_CPU_BEGIN')[2].partition('RC32_CPU_END')[0]
    gpu = block.partition('RC32_GPU_BEGIN')[2].partition('RC32_GPU_END')[0]
    if not cpu and not gpu:
        return {}
    stages = ('Main View \\d+', 'Froxel fog light lists', 'Froxel fog inject',
              'Froxel fog integrate', 'Froxel fog composite', 'Forward\\+ cluster build',
              'Post processing')
    return dict(cpu_ms=quantiles([int(v) for v in re.findall(r'\bfr:\s*\d+ all:\s*(\d+)', cpu)]),
                gpu_ms={stage.replace('\\+', '+').replace(' \\d+', ''):
                        quantiles([float(v) for v in re.findall(stage + r': ([\d.]+)ms', gpu)])
                        for stage in stages})


def inspect_log(log, out, names, mode, data):
    records = data['maps']
    log = re.sub(r'\^[0-9]', '', log)
    problems = []
    if 'RC32_COMPLETE' not in log or 'offscreen present buffer: on' not in log:
        problems.append('Missing completion or offscreen-present confirmation')
    if re.search(r'offscreen present buffer: failed|Unknown command "fxplay"|fxplay: cannot register', log):
        problems.append('Offscreen buffer or FX replay failed')
    rows = []
    chunks = re.split(r'\bRC32_LOAD (\w+)\r?\n', log)
    blocks = dict(zip(chunks[1::2], chunks[2::2]))
    for name in names:
        block = blocks.get(name, '')
        record = records[name]
        archive_mode = 'stock' if mode == 'stock' else 'rc'
        expected = record['providers'][archive_mode].copy()
        if mode == 'no-pack':
            expected = {path: None if provider == RC else provider for path, provider in expected.items()}
        if mode in ('caps-test', 'user-ent', 'rooms'):
            expected[f'maps/{name}.ent'] = 'home/base' if mode != 'rooms' else 'zz_rooms19_korriban_fx.pk3'
        if mode == 'rooms':
            expected[f'mapcfg/{name}.cfg'] = 'zz_rooms19_korriban_fx.pk3'
        if mode == 'replacement':
            expected[f'maps/{name}.bsp'] = 'home/base'
        providers = {}
        provider_paths = {}
        for resource, provider in expected.items():
            match = re.search(r'File "' + re.escape(resource) + r'" found (in|at) "([^"]+)"', block)
            absent = f'File not found: "{resource}"' in block
            found = None
            if match:
                path = Path(match[2])
                provider_paths[resource] = match[2]
                if match[1] == 'at' and path == out / 'home/base':
                    found = 'home/base'
                elif match[1] == 'in' and path.parent == out / 'data/base':
                    found = path.name
                else:
                    problems.append(f'{name}: {resource} resolved outside the isolated run: {path}')
            providers[resource] = found
            if found != provider or (not found and not absent):
                problems.append(f'{name}: {resource}: expected {provider}, saw {found}')
        statuses = re.findall(r'LightScene mode=\d+ map=(\w*) status=(\S+) reason=(.*?) active=(\w+)', block)
        expected_active = mode not in ('stock', 'no-pack', 'replacement', 'mounted-off')
        if not statuses or any(s[3] != ('yes' if expected_active else 'no') for s in statuses):
            problems.append(f'{name}: unexpected LightScene status {statuses}')
        if expected_active and f'bsp={record["bsp_sha256"]} scene={record["scene_sha256"]}' not in block:
            problems.append(f'{name}: RC hashes not confirmed')
        if mode == 'replacement' and not any('BSP hash mismatch' in s[2] for s in statuses):
            problems.append(f'{name}: replacement BSP was not explicitly rejected')
        if mode in ('rooms', 'caps-test', 'user-ent') and f'Loaded entities from maps/{name}.ent' not in block:
            problems.append(f'{name}: external entities were not loaded')
        if f'RC32_END {name}' not in block or f'Server: {name}' not in block:
            problems.append(f'{name}: map did not reach the end of its replay')
        active = int(mode not in ('stock', 'mounted-off'))
        expected_cvars = dict(LOCKED, r_lightScene=2 * active, r_lightSceneLocal=active,
                              r_lightSceneGrid=active, r_lightSceneGridRefine=active)
        values = re.findall(r'\bCvar (\w+) = "([^"]*)"([^\n]*)', block)
        for var, value in expected_cvars.items():
            actual = [(v, details) for key, v, details in values if key == var]
            if not actual or any(v != str(value) or 'latched' in details.lower() for v, details in actual):
                problems.append(f'{name}: expected active {var}={value}, saw {actual}')
        if expected_active and not re.search(r'GridRefine ready nodes=[1-9]\d*', block):
            problems.append(f'{name}: adaptive grid did not publish')
        if f'mapcfg/{name}.cfg' in expected and expected[f'mapcfg/{name}.cfg'] and f'IMPROV_{name}' not in block:
            problems.append(f'{name}: mapcfg execution not confirmed')
        if mode == 'rooms':
            if not {'r_fxLights', 'r_forwardPlus'} <= {key for key, value, _ in values if value == '1'}:
                problems.append(f'{name}: FX lighting or Forward+ was disabled')
            filters = [value for key, value, _ in values if key == 'r_removeLightsFromFx']
            for effect in EFFECTS:
                if f'fxplay: env/kor_fire_{effect} at distance 96' not in block:
                    problems.append(f'{name}: scripted {effect} playback not confirmed')
                if not (out / 'home/base/screenshots' / f'rooms-{name}-{effect}.jpg').is_file():
                    problems.append(f'{name}: scripted {effect} screenshot missing')
            if filters != [data['rooms'][name]['filter']]:
                problems.append(f'{name}: unexpected active r_removeLightsFromFx: {filters}')
        if mode == 'transition' and name == names[0]:
            save = out / 'home/base/saves/rc32.sav'
            restored = block.partition('RC32_RESTORE')[2]
            if (not save.is_file() or not re.search(r'Loading(?: game "rc32"|\.\.\. rc32)', restored)
                    or f'Server: {name}' not in restored):
                problems.append(f'{name}: save and reload were not confirmed')
        picture = out / 'home/base/screenshots' / f'{mode}-{name}.jpg'
        if not picture.is_file():
            problems.append(f'{name}: screenshot missing')
        rows.append(dict(map=name, providers=providers, provider_paths=provider_paths, statuses=statuses,
                         channels=re.findall(r'sources=\d+ rect=.*', block),
                         grids=re.findall(r'(?:GridRefine |LightScene grid world=).*', block),
                         map_load=re.findall(r'\[map load\] (.*?\d+ ms)', block),
                         cvars=values,
                         shader_errors=[line for line in block.splitlines() if SHADER_ERROR.search(line)],
                         probes=re.findall(r'Grid probe .*', block), timing=timings(block),
                         screenshot=str(picture) if picture.is_file() else None))
    return dict(maps=rows, problems=problems,
                shader_errors=[line for line in log.splitlines() if SHADER_ERROR.search(line)])


def run(args, data, out):
    root, mode = args.root.resolve(), args.mode
    content, rc, rooms = archive_paths(root)
    source = root / 'build/campaign19/sp/main'
    exe = source / 'openjk_sp.x86_64.exe'
    renderer = args.renderer.resolve()
    game = source / 'home/base/jagamex86_64.dll'
    binaries = [exe, renderer, game, source / 'SDL2.dll', source / 'rend2_glslc.exe']
    renderer_bytes = renderer.read_bytes()
    if os.name != 'nt' or b'r_hiddenWindow' not in exe.read_bytes() or not all(
        marker in renderer_bytes for marker in (b'r_offscreenPresent', b'r_hiddenWindow', b'r_lightSceneGrid')
    ):
        raise RuntimeError('Hidden Windows SP support was not verified')
    packs = content[:4] if mode == 'stock' else list(content)
    if mode not in ('stock', 'no-pack'):
        packs.append(rc)
    if mode == 'rooms':
        packs.append(rooms)
    verify_cfg(packs)
    free = shutil.disk_usage(out.parent).free
    # JPEGs, bounded local GLSL cache, logs and the optional modified BSP.
    if free < 48 * 1024**2:
        raise RuntimeError(f'Insufficient disk space for the isolated {mode} replay: {free} bytes')
    home, base = out / 'home/base', out / 'data/base'
    home.mkdir(parents=True)
    base.mkdir(parents=True)
    for src in packs + binaries:
        dst = base if src in packs else home if src == game else out
        name = 'rdsp-rend2_x86_64.dll' if src == renderer else src.name
        os.link(src, dst / name)
    seed = json.loads(args.seed.read_text(encoding='utf-8-sig'))
    if any(not SAFE_SEED.fullmatch(k) or not NUMBER.fullmatch(str(v)) for k, v in seed.items()):
        raise ValueError('The seed must contain only numeric cvars')
    if any(k.lower().startswith('fs_') or k.lower() in {'cl_renderer', 'vid_restart'} for k in seed):
        raise ValueError('The seed may not modify the filesystem or renderer selection')
    active = mode not in ('stock', 'mounted-off')
    width, height = args.size
    seed.update(LOCKED, r_mode=-1, r_customwidth=width, r_customheight=height,
                r_lightScene=2 if active else 0, r_lightSceneGrid=int(active), r_lightSceneLocal=int(active),
                r_lightSceneGridRefine=int(active), r_lightSceneGridGuard=0, r_lightSceneFogOwner=0,
                r_lightSceneDirectLayers=0, r_lightSceneObjectSpotPair=0,
                r_volumetricFogL2=0, r_volumetricFogHybrid=0, r_ltcAutoAreaLights=1,
                r_cameraMode=1, r_autoExposure=0, r_gameplayAutoExposure=0, r_cameraISO=100,
                r_cameraAperture=8, r_cameraShutterSeconds=.016, r_motionBlur=0,
                r_shaderCompileProcesses=0, r_shaderProgramLazy=1, r_shaderProgramCache=1,
                r_shaderProgramCacheMaxMB=16, r_picmip=2, r_swapInterval=0,
                com_maxfps=125, com_maxfpsUnfocused=125, com_maxfpsMinimized=125,
                developer=0, in_mouse=0, in_nograb=1, r_loadProfile=1, r_screenshotJpegQuality=90)
    fixtures = {}
    if mode in ('caps-test', 'user-ent', 'replacement'):
        with ZipFile(content[-1] if mode == 'caps-test' else content[0]) as pack:
            if mode == 'caps-test':
                with ZipFile(args.caps_archive) as source_pack:
                    payload = caps_ent(pack.read(CAPS), source_pack.read(CAPS))
                path = CAPS
                fixtures['source_ent_sha256'] = digest_bytes(pack.read(CAPS))
                fixtures['patch_ent_sha256'] = digest_bytes(payload)
            elif mode == 'replacement':
                path = f'maps/{args.maps[0]}.bsp'
                payload = pack.read(path) + b'\0RC32'
            else:
                path = CAPS
                # An independently writable loose copy with a different byte identity.
                with ZipFile(content[-1]) as user_source:
                    payload = user_source.read(path) + b'\n'
        patch = home / path
        patch.parent.mkdir(parents=True)
        patch.write_bytes(payload)
        fixtures[path] = digest_bytes(payload)
    if args.cache:
        local_cache = home / 'glslcache'
        local_cache.mkdir()
        shutil.copyfile(args.cache, local_cache / 'rend2_sp.bin')
    (home / 'openjk_sp.cfg').write_text('\n'.join(settings(seed)) + '\n', encoding='ascii')
    script = [*settings(seed), 'helpUsObi 1', 'fixedtime 16', 'wait 12']
    for index, name in enumerate(args.maps):
        cfg = f'rc32_{index:02}_{name}.cfg'
        transition = 'maptransition' if mode == 'transition' and index else None
        commands = map_script(name, mode, data['maps'][name], transition, args.perf, args.settled)
        (home / cfg).write_text('\n'.join(commands) + '\n', encoding='ascii')
        script += [f'exec {cfg}', 'wait 8']
    (home / 'autoexec_sp.cfg').write_text('\n'.join(script + ['echo RC32_COMPLETE', 'quit']) + '\n',
                                          encoding='ascii')
    launch = [str(out / exe.name)]
    flags = dict(LOCKED, cl_renderer='rdsp-rend2', fs_basepath=base.parent, fs_homepath=home.parent,
                 s_initsound=0, com_bootlogo=0, logfile=1 if args.perf else 2,
                 fs_cdpath='', fs_game='', fs_basegame='', fs_dirbeforepak=0,
                 r_mode=-1, r_customwidth=width, r_customheight=height)
    for key, value in flags.items():
        launch += ['+set', key, str(value)]
    si = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    manifest = dict(command=launch, cwd=str(out), commit=args.commit, size=args.size, maps=args.maps,
                    free_bytes=free, mode=mode, perf=args.perf, settled=args.settled, settings=seed, fixtures=fixtures,
                    initial_cache=dict(path=str(args.cache), sha256=fingerprint(args.cache)) if args.cache else None,
                    assets={str(p): fingerprint(p) for p in packs + binaries},
                    SW_HIDE=si.wShowWindow, STARTF_USESHOWWINDOW=si.dwFlags,
                    CREATE_NO_WINDOW=subprocess.CREATE_NO_WINDOW)
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    started = time.perf_counter()
    try:
        proc = subprocess.run(launch, cwd=out, startupinfo=si, creationflags=subprocess.CREATE_NO_WINDOW,
                              stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, timeout=args.timeout)
        returncode = proc.returncode
    except subprocess.TimeoutExpired:
        returncode = None
    console = home / 'qconsole.log'
    log = console.read_text(errors='replace') if console.is_file() else ''
    result = inspect_log(log, out, args.maps, mode, data)
    if args.perf:
        for row in result['maps']:
            cpu_count = (row['timing'].get('cpu_ms') or {}).get('n', 0)
            main_gpu = row['timing'].get('gpu_ms', {}).get('Main View') or {}
            if min(cpu_count, main_gpu.get('n', 0)) < 300:
                result['problems'].append(f'{row["map"]}: fewer than 300 CPU or GPU samples')
    result.update(returncode=returncode, elapsed_seconds=time.perf_counter() - started)
    (out / 'results.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    if args.cache:
        # Only these generated files in the fresh run directory are disposable.
        for name in ('rend2_sp.bin', 'rend2_sp_used.txt'):
            (home / 'glslcache' / name).unlink(missing_ok=True)
    if returncode != 0 or result['problems'] or result['shader_errors']:
        raise RuntimeError(f'Replay checks failed; see {out / "results.json"}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Repository containing the local build inputs')
    parser.add_argument('output', type=Path, help='New isolated run directory')
    parser.add_argument('mode', choices=('inventory', 'stock', 'rc', 'no-pack', 'mounted-off',
                                         'caps-base', 'caps-test', 'user-ent', 'replacement',
                                         'rooms', 'transition', 'campaign', 'controls', 'profile', 'review'))
    parser.add_argument('--renderer', type=Path)
    parser.add_argument('--seed', type=Path)
    parser.add_argument('--commit', default='', help='Build revision or provenance label')
    parser.add_argument('--caps-archive', type=Path)
    parser.add_argument('--maps', nargs='+')
    parser.add_argument('--size', type=int, nargs=2, default=(640, 360))
    parser.add_argument('--perf', action='store_true')
    parser.add_argument('--settled', action='store_true', help='Wait through fades and use fixed retake cameras')
    parser.add_argument('--cache', type=Path, help='Optional pre-existing SP GLSL cache binary to copy')
    parser.add_argument('--timeout', type=int, default=2400)
    args = parser.parse_args()
    data = inventory(args.root.resolve())
    out = args.output.resolve()
    if args.mode == 'review':
        receipt = json.loads((out / 'manifest.json').read_text(encoding='utf-8'))
        log = (out / 'home/base/qconsole.log').read_text(errors='replace')
        result = inspect_log(log, out, receipt['maps'], receipt['mode'], data)
        (out / 'review.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        if result['problems'] or result['shader_errors']:
            raise RuntimeError(f'Replay checks failed; see {out / "review.json"}')
        return
    if out.exists() or not out.parent.is_dir():
        parser.error('output must be a fresh directory under an existing parent')
    if args.mode == 'inventory':
        out.mkdir()
        (out / 'inventory.json').write_text(json.dumps(data, indent=2), encoding='utf-8')
        return
    modes = {'caps-base': ['t1_fatal'], 'caps-test': ['t1_fatal'], 'user-ent': ['t1_fatal'],
             'replacement': ['academy1'], 'rooms': ['kor1', 'kor2'],
             'transition': ['hoth2', 'hoth3'], 'no-pack': ['academy1', 't1_fatal'],
             'mounted-off': ['academy1', 't1_fatal']}
    raw_maps = args.maps
    default_maps = list(SETTLED_POSES) if args.settled else list(data['maps'])
    args.maps = args.maps or modes.get(args.mode, default_maps)
    if not set(args.maps) <= data['maps'].keys() or len(args.maps) != len(set(args.maps)):
        parser.error('use distinct maps from the 34-map RC')
    if not args.renderer or not args.seed or (args.mode in ('caps-test', 'controls') and not args.caps_archive):
        parser.error('provide --renderer and --seed, and --caps-archive for caps-test')
    if args.mode == 'profile':
        if not args.cache:
            parser.error('profile requires one shared warm cache seed')
        args.maps = args.maps if raw_maps else ['hoth2']
        args.perf = True
        out.mkdir()
        for index, args.mode in enumerate(('mounted-off', 'rc', 'rc', 'mounted-off'), 1):
            run(args, data, out / f'{index}-{args.mode}')
    elif args.mode in ('campaign', 'controls'):
        suite = args.mode
        out.mkdir()
        failures = []
        profiles = ('rc', 'stock') if suite == 'campaign' else (
            'rooms', 'caps-base', 'caps-test', 'user-ent', 'no-pack', 'transition', 'replacement')
        for args.mode in profiles:
            if suite == 'controls':
                args.maps = modes[args.mode]
            try:
                run(args, data, out / args.mode)
            except RuntimeError as exc:
                failures.append(str(exc))
        if failures:
            raise RuntimeError('\n'.join(failures))
    else:
        run(args, data, out)


if __name__ == '__main__':
    main()
