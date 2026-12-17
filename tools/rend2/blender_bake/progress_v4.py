"""Cheap, read-only progress snapshot for a long, resumable quality bake."""
import json
import argparse
import time
from pathlib import Path

root=Path(__file__).resolve().parents[3]/'build/blender-kor1/v4'
folder=root/'bake_1024_512_seed23'
parser=argparse.ArgumentParser();parser.add_argument('--watch',action='store_true');args=parser.parse_args()
while True:
    done=len(list(folder.glob('direct_raw_*.npy')))+len(list(folder.glob('indirect_raw_*.npy')))
    phase='preparing';failed=False;finished=False
    try:
        raw=(root/'full-v4.log').read_bytes()
        encoding='utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8'
        lines=raw.decode(encoding,errors='replace').splitlines()
        markers=[line.strip() for line in lines if any(s in line for s in ('KOR1:','DENOISED','Traceback','Error:','failed'))]
        if markers:phase=markers[-1]
        failed=any('Traceback (most recent call last)' in line for line in lines[-80:])
        finished=all(json.loads((root/name).read_text()).get('status')=='passed'
                     for name in ('verification.json','hdr-readback.json'))
    except (OSError,ValueError):pass
    print(json.dumps(dict(completed_main_passes=done,total_main_passes=48,phase=phase,
        pipeline_finished=finished,pipeline_error=failed),ensure_ascii=True),flush=True)
    if not args.watch or finished or failed:break
    time.sleep(45)
