"""Reproducible silent, hidden Yavin1b high-quality GPU/RAM survey (Windows)."""
import argparse
import ctypes as C
import hashlib
import json
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import time

from capture_smoke_volume import run_hidden


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--binaries', type=Path, required=True)
    ap.add_argument('--installation', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--override', action='append', default=[])
    ap.add_argument('--views', nargs='+')
    ap.add_argument('--controls', action='store_true')
    ap.add_argument('--cache-from', type=Path)
    args = ap.parse_args()
    root = args.output.resolve()
    home = root / 'home/OpenJK'
    home.mkdir(parents=True, exist_ok=True)
    if args.cache_from and (args.cache_from / 'glslcache').exists():
        shutil.copytree(args.cache_from / 'glslcache', home / 'glslcache', dirs_exist_ok=True)
    for name in ('openjk_sp.x86_64.exe', 'rdsp-rend2_x86_64.dll', 'rend2_glslc.exe', 'jagamex86_64.dll'):
        shutil.copy2(args.binaries / name, root / name)
    shutil.copy2(args.binaries / 'jagamex86_64.dll', home / 'jagamex86_64.dll')
    repo = Path(__file__).resolve().parents[2]
    shutil.copy2(repo / 'lib/SDL2/bin/x64/SDL2.dll', root / 'SDL2.dll')
    settings = dict(cl_renderer='rdsp-rend2', r_hiddenWindow=1, r_offscreenPresent=1,
        s_initsound=0, in_mouse=0, in_nograb=1, r_fullscreen=0, r_mode=-1,
        r_customwidth=1920, r_customheight=1080, r_gl43=1, r_swapInterval=0,
        com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0, com_bootlogo=0,
        logfile=2, developer=0, r_ignoreGLErrors=0, r_shaderProgramCache=1, r_shaderProgramLazy=1, r_shaderCompileProcesses=0,
        r_picmip=0, r_lodbias=0, r_subdivisions=4, r_ext_texture_filter_anisotropic=16,
        r_hdr=1, r_autoExposure=0, r_toneMap=1, r_smaa=1, r_smaaQuality=3,
        r_bloom=1, r_aoMode=2, r_gtaoQuality=3, r_ssr=1, r_ssrQuality=3,
        r_ssgi=1, r_autoPBR=2, r_autoPBRConvert=1, r_specularAA=1,
        r_volumetricFog=2, r_volumetricWater=1, r_waterSurface=1,
        r_waterfall=1, r_waterfallQuality=2, r_waterfallGeometry=1,
        r_waterGeometry=1, r_waterTessellation=1, r_waterWaves=1,
        r_waterInteraction=1, r_waterFoamField=1, r_waterfallImpact=1,
        r_waterfallMist=1, r_waterShoreline=1, r_waterWhitewater=1,
        r_captureShaderTime=1300, cg_draw2D=0, cg_drawGun=0, cg_thirdPerson=0,
        cg_bobup=0, cg_bobpitch=0, cg_bobroll=0, con_notifytime=-1)
    for item in args.override:
        k, v = item.split('=', 1)
        settings[k] = v
    commands = ['wait 60', 'devmap yavin1b', 'wait 240', 'exitview', 'cam_disable',
        'lock_disable', 'god', 'notarget', 'noclip', 'cg_thirdPerson 0',
        'wait 60', 'viewpos']
    # Absolute yaw rotations preserve the real spawn origin for the first four views.
    views = [(f'spawn_{yaw}', f'setviewpos 296 -4848 482 {yaw}') for yaw in (0, 90, 180, 270)]
    views += [('lower_fall', 'setviewpos -80 -4240 620 205'),
        ('lower_away', 'setviewpos -80 -4240 620 25'),
        ('upper_fall', 'setviewpos -1050 2650 850 108'),
        ('upper_away', 'setviewpos -1050 2650 850 288'),
        ('river', 'setviewpos 160 -4400 220 180 15'),
        ('river_reverse', 'setviewpos 160 -4400 220 0 15'),
        ('upper_pool', 'setviewpos -1200 2200 430 90 15')]
    for name, camera in views:
        if args.views and name not in args.views:
            continue
        commands += [camera, 'wait 180', 'viewpos', f'screenshot_tga {name}', 'wait 10',
            f'echo YAVIN_BEGIN_{name}', 'r_speeds 100', 'wait 160', 'r_speeds 0',
            'r_waterGeometryInfo', 'r_waterInfo', 'r_waterInteractionInfo',
            'gfxmeminfo', f'echo YAVIN_END_{name}']
        if args.controls:
            for label, toggles, restore in [
                ('no_mist', ['r_waterfallMist 0'], ['r_waterfallMist 1']),
                ('legacy_sheets', ['r_waterfallCompare 2'], ['r_waterfallCompare 0']),
                ('legacy_water', ['r_waterSurfaceCompare 2'], ['r_waterSurfaceCompare 0'])]:
                case = name + '_' + label
                commands += toggles + ['wait 180', f'echo YAVIN_BEGIN_{case}',
                    'r_speeds 100', 'wait 160', 'r_speeds 0',
                    f'echo YAVIN_END_{case}'] + restore + ['wait 30']
    commands += ['r_waterBodies', 'r_waterfalls', 'imagelist', 'vbolist',
        'gfxinfo', 'echo YAVIN_DONE', 'wait 10', 'quit']
    (home / 'autoexec_sp.cfg').write_text('\n'.join(f'set {k} "{v}"' for k,v in settings.items()) + '\n' + '\n'.join(commands) + '\n')
    launch = [str(root / 'openjk_sp.x86_64.exe'), '+set', 'fs_basepath', str(args.installation.resolve()),
        '+set', 'fs_homepath', str(root / 'home'), '+set', 'fs_game', 'OpenJK']
    for k in ('cl_renderer','r_hiddenWindow','r_offscreenPresent','s_initsound','in_mouse','in_nograb',
              'r_fullscreen','r_mode','r_customwidth','r_customheight','r_gl43','r_hdr'):
        launch += ['+set',k,str(settings[k])]
    def games():
        result = subprocess.run(['powershell', '-NoProfile', '-Command',
            'Get-Process openjk* -ErrorAction SilentlyContinue | Select-Object Id,Path,CPU | ConvertTo-Json -Compress'],
            capture_output=True, text=True)
        return json.loads(result.stdout) if result.stdout.strip() else []
    metadata = dict(settings=settings, commands=commands, foreign_games_before=games(),
        binaries={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in root.glob('*.dll')})
    (root / 'manifest.json').write_text(json.dumps(metadata, indent=2))
    class MemoryCounters(C.Structure):
        _fields_ = [('cb', C.c_ulong), ('PageFaultCount', C.c_ulong)] + [
            (k, C.c_size_t) for k in ('PeakWorkingSetSize', 'WorkingSetSize',
            'QuotaPeakPagedPoolUsage', 'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage',
            'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage', 'PrivateUsage')]
    memory = []
    memory_api = C.WinDLL('psapi').GetProcessMemoryInfo
    memory_api.argtypes = [C.c_void_p, C.POINTER(MemoryCounters), C.c_ulong]
    def sample(child):
        counters = MemoryCounters()
        counters.cb = C.sizeof(counters)
        if memory_api(int(child._handle), C.byref(counters), counters.cb):
            memory.append(dict(time=time.time(), working_set=counters.WorkingSetSize,
                private_bytes=counters.PrivateUsage, peak_working_set=counters.PeakWorkingSetSize))
    try:
        run_hidden(launch, root, timeout=1200, sample=sample)
    finally:
        (root / 'process-memory.json').write_text(json.dumps(memory))
        metadata['foreign_games_after'] = games()
        (root / 'manifest.json').write_text(json.dumps(metadata, indent=2))
    log = (home / 'qconsole.log').read_text(errors='replace')
    assert 'YAVIN_DONE' in log, log[-3000:]
    assert not re.search(r'GL_OUT_OF_MEMORY|GL_INVALID|GLSL shader (?:compile|link) error',log)
    result = {}
    for name, body in re.findall(r'YAVIN_BEGIN_(\w+)(.*?)YAVIN_END_\1', log, re.S):
        timers = {}
        for key, value in re.findall(r'([A-Za-z][A-Za-z0-9 /_-]*): ([0-9.]+)ms', body):
            timers.setdefault(key.strip(), []).append(float(value))
        result[name] = {k: dict(median_ms=statistics.median(v[20:]), samples=len(v[20:])) for k,v in timers.items() if len(v)>20}
    (root / 'results.json').write_text(json.dumps(result, indent=2))
    totals = re.findall(r'approx (\d+) bytes .*texture storage', log)
    buffers = re.findall(r'CPU interaction buffers: (\d+) bytes \(CPU stencil (\d+), bathymetry (\d+)\)', log)
    (root / 'memory-summary.json').write_text(json.dumps(dict(
        texture_storage_bytes=int(totals[-1]) if totals else None,
        interaction_cpu_bytes=int(buffers[-1][0]) if buffers else None,
        peak_working_set_bytes=max((m['working_set'] for m in memory), default=0),
        peak_private_bytes=max((m['private_bytes'] for m in memory), default=0),
        actual_mode=re.findall(r'MODE: [^\r\n]+', log)[-1:]), indent=2))
    print(json.dumps(result, indent=2), flush=True)


if __name__ == '__main__':
    main()
