"""31B / 27P. Isolated Windows SP replay, independent of the installed profile.

Use --run only with an idle GPU. The default action records the preflight,
generates cfg files, and does not launch the game. A run never kills another SP.
"""
import argparse
from collections import defaultdict
import csv
import ctypes as ct
from datetime import datetime
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
from statistics import median
import subprocess as sp
import time

from audit_fog27a import POSES, relock
from audit_fog27v import build_field

MAPS = ('hoth2', 't3_stamp', 'vjun3', 'taspir1', 'kor2')
# A/D/D/A then D/A/A/D; reverse adjacent pairs also for each other mode.
# A and D share the same BSP + sun + FX, D adds authored accents.
# Keep atmospheric regions, beam geometry and independent weather controls fixed.
MODES = dict(A=(1, 0, 0, 0, 1), B=(0, 1, 0, 0, 1), C=(0, 0, 1, 0, 1),
             D=(1, 0, 0, 1, 1), K=(1, 0, 0, 1, 0))
GAINS = ('r_vfogBsp', 'r_vfogSh', 'r_vfogScene', 'r_vfogAccent', 'r_lightSceneSpotMasks')
GPU = 'timestamp,name,driver_version,pstate,temperature.gpu,clocks.gr,clocks.mem,utilization.gpu,memory.used,memory.total'
THERMAL = ',clocks_event_reasons.sw_thermal_slowdown,clocks_event_reasons.hw_thermal_slowdown'
STAGES = ('Main View', 'Froxel fog light lists', 'Froxel fog blocks', 'Froxel fog media', 'Froxel fog inject',
          'Froxel fog integrate', 'Froxel fog history', 'Froxel fog composite',
          'Forward+ cluster build', 'Post processing')
FLAGS = getattr(sp, 'CREATE_NO_WINDOW', 0)
PROFILES = {
    'release': {},
    'no-live-fx': {'r_lightSceneLiveFxGrid':0},
    'no-grid-fx': {'r_lightSceneLiveFxGrid':0, 'r_lightSceneFxGrid':0},
    'legacy': {'r_lightScene':0,'r_lightSceneLocal':0,'r_lightSceneGrid':0,
               'r_entityLightGrid':0, 'r_lightSceneFxGrid':0, 'r_lightSceneLiveFxGrid':0,
               'r_ltcAreaLights':1,'r_ltcAutoAreaLights':1,'r_vfogMix':0},
}


def capture(argv):
    return sp.check_output(argv, creationflags=FLAGS, timeout=20).decode('utf-8', 'replace')


def others(own=None):
    class Process(ct.Structure):
        _fields_ = [('size',ct.c_uint32),('refs',ct.c_uint32),('pid',ct.c_uint32),
                    ('heap',ct.c_void_p),('rest',ct.c_uint32*5),('name',ct.c_wchar*260)]
    kernel=ct.WinDLL('kernel32',use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype=ct.c_void_p
    snap=ct.c_void_p(kernel.CreateToolhelp32Snapshot(2,0))
    if snap.value==ct.c_void_p(-1).value:
        raise ct.WinError(ct.get_last_error())
    p=Process()
    p.size=ct.sizeof(p)
    pids=[]
    try:
        ok=kernel.Process32FirstW(snap,ct.byref(p))
        while ok:
            if p.name.lower()=='openjk_sp.x86_64.exe' and p.pid!=own:
                pids.append(p.pid)
            ok=kernel.Process32NextW(snap,ct.byref(p))
        if ct.get_last_error()!=18:  # ERROR_NO_MORE_FILES
            raise ct.WinError(ct.get_last_error())
    finally:
        kernel.CloseHandle(snap)
    return pids


def nvargs(thermal=False):
    return ['nvidia-smi', '--query-gpu=' + GPU + (THERMAL if thermal else ''), '--format=csv,noheader,nounits']


def preflight(thermal=False):
    pids = others()
    readings = capture(nvargs(thermal))
    row = next(csv.reader(readings.splitlines(), skipinitialspace=True))
    reasons = []
    if pids:
        reasons.append('unrelated SP active')
    if int(row[7]) > 15:
        reasons.append('GPU busy (>15%)')
    if int(row[9]) - int(row[8]) < 2000:
        reasons.append('less than 2000 MiB available')
    if int(row[4]) >= 85:
        reasons.append('GPU not cooled (<85 C required)')
    if thermal and 'Active' in row[10:]:
        reasons.append('already thermally limited')
    columns=GPU+(THERMAL if thermal else '')
    return dict(time=datetime.now().isoformat(), pids=pids, gpu=dict(zip(columns.split(','), row)), reasons=reasons)


def prepare(args, home):
    for i, name in enumerate(args.maps):
        lines = [f'echo PERF_LOAD {name}', f'devmap {name}', 'wait 90', 'helpUsObi 1',
                 'cg_draw2D 0', 'cg_drawGun 0', 'cg_thirdPerson 0', 'god', 'notarget',
                 'cam_disable', 'lock_disable', 'exitview', 'noclip', 'fx_freeze 2',
                 'r_captureShaderTime 1000', 'fixedtime 1', *relock(name), 'wait 40',
                 'r_swapInterval', 'com_maxfps', 'com_maxfpsUnfocused', 'com_maxfpsMinimized',
                 'r_lightScene', 'r_lightSceneGrid', 'r_lightSceneFxGrid', 'r_lightSceneLiveFxGrid',
                 'r_forceSun', 'r_lightSceneWorldSun', 'r_volumetricFog', 'r_volumetricFogCompare',
                 'r_shaderCompileProcesses', 'r_hiddenWindow', 'r_offscreenPresent', 'r_fullscreen',
                 'r_volumetricFogBlocks', 'r_volumetricFogLightField', 'r_volumetricFogLampLOD',
                 'r_shadowPointCull', 'r_modelSpecularFit', 'r_sunlightMode',
                 'r_vfogMapMode', 'r_vfogMix', 'r_vfogLocalLights', 'r_ltcMaxLights',
                 'r_vfogAccentLibrary', 'r_lightSceneInfo', 'r_atmosphereInfo']
        if 'B' in args.modes:
            lines += build_field(name)
        # One short untimed activation of all variants before sampling.
        seq = args.modes
        sweeps = (seq, seq[::-1], seq[::-1], seq)
        for sweep, order in enumerate((seq, *sweeps)):
            for case in order:
                label = f'{name}_{sweep}_{case}'
                lines += [f'echo PERF_CASE {label}', *relock(name)]
                lines += [f'{key} {v}' for key, v in zip(GAINS, MODES[case])]
                lines += ['r_volumetricFogReset 1', 'wait 32']
                if not sweep:
                    lines += ['r_lightSceneInfo', 'r_vfogStatus', 'viewpos']
                    continue
                lines += ['r_lightSceneSpotMasks', 'r_vfogStatus', 'r_vfogLightStats', 'viewpos']
                if case in ('D','K'):
                    lines += ['r_lightSceneInfo']
                for timer, value in [('com_speeds', 1), ('r_speeds', 100)]:
                    lines += [*relock(name), 'wait 4', f'{timer} {value}', 'wait 10',
                              f'echo PERF_BEGIN {timer}', f'wait {2*args.frames}',
                              f'{timer} 0', f'echo PERF_END {timer}', 'viewpos']
        lines += ['fx_freeze 0', 'r_captureShaderTime 0', 'fixedtime 0', f'echo PERF_DONE {name}']
        lines += [f'exec p31_{i+1}.cfg'] if i+1 < len(args.maps) else ['echo PERF_COMPLETE', 'quit']
        (home/f'p31_{i}.cfg').write_text('\n'.join(lines)+'\n', encoding='ascii')


def quantiles(vals):
    vals = sorted(vals)
    return (len(vals), median(vals), vals[math.ceil(.95*len(vals))-1],
            vals[math.ceil(.99*len(vals))-1]) if vals else (0, '', '', '')


def summarize(out, args, result):
    src = out/'home/improv/qconsole.log'
    if not src.is_file():
        result['reasons'].append('missing qconsole.log')
        return
    log = re.sub(r'\^[0-9]', '', src.read_text(encoding='utf8', errors='replace'))
    if 'offscreen present buffer: on' not in log:
        result['reasons'].append('missing offscreen receipt')
    if 'PERF_COMPLETE' not in log:
        result['reasons'].append('incomplete run')
    result['completed_maps']=re.findall(r'PERF_DONE (\w+)',log)
    with gzip.open(out/'qconsole.log.gz', 'wt', encoding='utf8') as gz:
        gz.write(log)
    samples = list(csv.reader((out/'gpu.csv').read_text().splitlines(), skipinitialspace=True))
    records = []
    for row in samples:
        if len(row) in (10,12):
            try:
                records.append((datetime.strptime(row[0][:19].replace('/','-'), '%Y-%m-%d %H:%M:%S'),
                                row[3], int(row[5]), int(row[4]), row[10:]))
            except ValueError:
                pass
    with (out/'timings.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(('map','sweep','case','timer','samples','median_ms','p95_ms','p99_ms',
                         'actual_Bsp_Sh_Scene_Accent','uploaded_Bsp_Sh_Scene_Accent','spot_masks_submitted',
                         'min_MHz','max_MHz','peak_C','thermal_sw_samples','reject'))
        cases = re.split(r'PERF_CASE (\w+)\r?\n', log)
        for key, block in zip(cases[1::2], cases[2::2]):
            m, sweep, case = key.rsplit('_', 2)
            if sweep == '0':
                continue
            inputs = {k:(float(a),int(n)) for k,a,n in re.findall(
                r'Fog input (\w+) requested=\S+ actual=(\S+) candidates=\d+ uploaded=(\d+)', block)}
            expected = ('Bsp','Sh','Scene','Accent')
            actual = [inputs.get(k, (0,0))[0] for k in expected]
            # An explicit end marker makes an earlier complete map usable even
            # if our own run subsequently exceeded the time budget. Never keep
            # a timed section with a missing window or an offscreen failure.
            reasons = [r for r in result['reasons'] if r not in
                       ('timeout','incomplete run','nonzero SP exit') or m not in result['completed_maps']]
            legacy=args.profile=='legacy'
            xyz,yaw,pitch=POSES[m][:3],POSES[m][3],POSES[m][4]
            pose='FX_CAMERA|'+' '.join(f'{v:.3f}' for v in xyz)+f'|yaw={yaw:.3f}|pitch={pitch:.3f}'
            if block.count(pose)<3:
                reasons.append('missing camera receipt')
            if not legacy and any(bool(x) != bool(y) for x,y in zip(actual, MODES[case])):
                reasons.append('inactive or unexpected fog source')
            active='0' if legacy else '1'
            if not re.search(r'Fog mix='+active+r' live='+active+r' map='+re.escape(m)+r'\b', block):
                reasons.append('fog receipt missing')
            if not re.search(r'r_lightSceneSpotMasks = "'+str(MODES[case][-1])+'"', block):
                reasons.append('mask switch mismatch')
            submitted = re.search(r'Spot masks status=\S+ .*?submitted=(\d+)',block)
            if case=='K' and submitted and int(submitted.group(1)):
                reasons.append('unexpected active mask')
            if 'PERF_DONE '+m not in log:
                reasons.append('incomplete map')
            for timer in ('com_speeds','r_speeds'):
                window = re.search(r'(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) PERF_BEGIN '+timer+
                                   r'\s+(.*?)(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) PERF_END '+timer, block, re.S)
                issues = list(reasons)
                values = {}
                telemetry = []
                if window:
                    begin, raw, end = window.groups()
                    telemetry = [r for r in records if datetime.fromisoformat(begin) <= r[0] <= datetime.fromisoformat(end)]
                    if re.search(r'linking GPU program|compiling GPU program|GLSL: .*linked', raw, re.I):
                        issues.append('compilation')
                    if timer == 'com_speeds':
                        values['CPU all'] = [int(v) for v in re.findall(r'\bfr:\s*\d+ all:\s*(\d+)',raw)]
                    else:
                        for stage in STAGES:
                            values[stage] = [float(v) for v in re.findall(re.escape(stage)+r'(?: \d+)?: ([\d.]+)ms',raw)]
                else:
                    issues.append('window missing')
                clocks = [r[2] for r in telemetry]
                if not clocks or any(r[1] not in ('P0','P2') for r in telemetry):
                    issues.append('telemetry missing or low power')
                elif max(clocks) > min(clocks)*1.15:
                    issues.append('clock variation above 15%')
                if any(r[4] and r[4][1]=='Active' for r in telemetry):
                    issues.append('hardware thermal throttle')
                thermal_sw=sum(bool(r[4]) and r[4][0]=='Active' for r in telemetry)
                for stage, vals in (values or {timer: []}).items():
                    skip = [] if len(vals)>=args.frames*.9 else ['insufficient samples']
                    writer.writerow([m,sweep,case,stage,*quantiles(vals),'/'.join(map(str,actual)),
                                     '/'.join(str(inputs.get(k,(0,0))[1]) for k in expected),
                                     submitted.group(1) if submitted else '',
                                     min(clocks,default=''),max(clocks,default=''),
                                     max((r[3] for r in telemetry),default=''),
                                     thermal_sw if telemetry and telemetry[0][4] else '', '; '.join(issues+skip)])
    with (out/'timings.csv').open() as f:
        rows=list(csv.DictReader(f))
    pairs=defaultdict(dict)
    for row in rows:
        if not row['reject']:
            pairs[(row['map'],row['timer'],row['sweep'])][row['case']]=row
    with (out/'paired.csv').open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow(('map','timer','comparison','matched_sweeps','median_delta_ms','low_delta_ms','high_delta_ms','reject'))
        for name in args.maps:
            for stage in ('CPU all',*STAGES):
                for case,base in [('B','A'),('C','A'),('D','A'),('D','K')]:
                    if case not in args.modes or base not in args.modes:
                        continue
                    diffs=[]
                    for i in range(1,5):
                        pair=pairs[(name,stage,str(i))]
                        if not (case in pair and base in pair):
                            continue
                        if base=='K' and int(pair[case]['spot_masks_submitted'] or 0)==0:
                            continue
                        if max(float(pair[k]['max_MHz']) for k in (case,base)) > 1.15*min(
                                float(pair[k]['min_MHz']) for k in (case,base)):
                            continue
                        diffs.append(float(pair[case]['median_ms'])-float(pair[base]['median_ms']))
                    w.writerow([name,stage,case+'-'+base,len(diffs),
                                *([round(fn(diffs),4) for fn in (median,min,max)] if diffs else ['','','']),
                                '' if len(diffs)==4 else 'incomplete ABBA/BAAB'])
    result['valid_rows']=sum(not r['reject'] for r in rows)
    result['total_rows']=len(rows)
    if not result['valid_rows']:
        result['reasons'].append('no valid timing rows')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stage', type=Path, default=Path('build/cookies02'))
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--maps', nargs='+', default=MAPS, choices=MAPS)
    p.add_argument('--modes', default='ABCDK')
    p.add_argument('--profile',choices=PROFILES,default='release')
    p.add_argument('--frames', type=int, default=80)
    p.add_argument('--width',type=int,default=640)
    p.add_argument('--height',type=int,default=360)
    p.add_argument('--seconds',type=int,default=870)
    p.add_argument('--cache',type=Path)
    p.add_argument('--run',action='store_true')
    p.add_argument('--thermal',action='store_true',help='require NVIDIA thermal protection telemetry')
    args = p.parse_args()
    if not args.modes or set(args.modes)-MODES.keys() or args.frames<1:
        p.error('unknown modes or invalid frames')
    if args.profile=='legacy' and args.modes!='A':
        p.error('use --modes A for the independent legacy run')
    stage = args.stage.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    home = out/'home/improv'
    home.mkdir(parents=True)
    # Preserve the exact staged SP settings. The personal profile is never mounted.
    # Force inline GLSL linking even when a disk cache entry is missing.
    (home/'autoexec_sp.cfg').write_bytes((stage/'base/autoexec_sp.cfg').read_bytes().rstrip()+
                                        b'\nset r_shaderCompileProcesses 0\nset r_hiddenWindow 1\n'
                                        b'set r_offscreenPresent 1\nset r_fullscreen 0\n'+
                                        ''.join(f'set {k} {v}\n' for k,v in PROFILES[args.profile].items()).encode())
    prepare(args,home)
    result = dict(settings=vars(args),poses={m:POSES[m] for m in args.maps},preflight=preflight(args.thermal))
    result['reasons'] = list(result['preflight']['reasons'])
    def save():
        (out/'receipt.json').write_text(json.dumps(result,indent=2,default=str))
    save()
    print(result, flush=True)
    if not args.run or result['reasons']:
        return 2 if args.run else 0
    runtime=stage/'Improv-SP-Air17'
    exe=runtime/'openjk_sp.x86_64.exe'
    if args.cache:
        shutil.copytree(args.cache, home/'glslcache')
    result['sha256']={}
    for source in [exe,runtime/'rdsp-rend2_x86_64.dll',home/'autoexec_sp.cfg',
                   *sorted((stage/'base').glob('improv_[23]*.pk3'))]:
        h=hashlib.sha256()
        with source.open('rb') as f:
            for chunk in iter(lambda:f.read(1024**2), b''):
                h.update(chunk)
        result['sha256'][source.name]=h.hexdigest()
    result['launch']=preflight(args.thermal)
    result['reasons'] += result['launch']['reasons']
    save()
    if result['reasons']:
        return 2
    settings = dict(fs_basepath=stage,fs_homepath=home.parent,fs_game='improv',cl_renderer='rdsp-rend2',
                    r_hiddenWindow=1,r_offscreenPresent=1,r_fullscreen=0,logfile=1,s_initsound=0,
                    com_bootlogo=0,r_mode=-1,r_customwidth=args.width,r_customheight=args.height,
                    in_mouse=0,in_nograb=1,com_maxfps=0,com_maxfpsUnfocused=0,com_maxfpsMinimized=0,
                    r_swapInterval=0,r_shaderCompileProcesses=0,developer=0)
    cmd=[str(exe)]
    for k,v in settings.items():
        cmd += ['+set',k,str(v)]
    cmd += ['+exec','p31_0.cfg']
    si=sp.STARTUPINFO()
    si.dwFlags=sp.STARTF_USESHOWWINDOW
    si.wShowWindow=sp.SW_HIDE
    start=time.monotonic()
    with (out/'gpu.csv').open('w') as gpu:
        watcher=sp.Popen(nvargs(args.thermal)+['-lms','500'],stdout=gpu,creationflags=FLAGS,startupinfo=si)
        try:
            with (out/'stdout.txt').open('w') as log:
                game=sp.Popen(cmd,cwd=runtime,stdout=log,stderr=sp.STDOUT,creationflags=FLAGS,startupinfo=si)
                try:
                    while game.poll() is None:
                        time.sleep(3)
                        busy=others(game.pid)
                        if time.monotonic()-start>args.seconds or busy:
                            result['reasons'].append('concurrent SP: '+str(busy) if busy else 'timeout')
                            break
                        if args.thermal:
                            last=list(csv.reader((out/'gpu.csv').read_text().splitlines()[-16:], skipinitialspace=True))
                            if any(len(r)==12 and r[11]=='Active' for r in last):
                                result['reasons'].append('hardware thermal throttle')
                                break
                            if len(last)==16 and all(len(r)==12 and r[10]=='Active' and
                                                     r[5].isdigit() and int(r[5])<1000 for r in last):
                                result['reasons'].append('sustained severe thermal slowdown')
                                break
                finally:
                    if game.poll() is None:
                        game.terminate()
                    result['exit']=game.wait()
        finally:
            watcher.terminate()
            watcher.wait()
    result['seconds']=time.monotonic()-start
    if result['exit'] != 0:
        result['reasons'].append('nonzero SP exit')
    save()
    summarize(out,args,result)
    save()
    return 1 if result['reasons'] else 0


if __name__=='__main__':
    raise SystemExit(main())
