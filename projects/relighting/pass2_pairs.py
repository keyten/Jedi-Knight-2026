"""Capture both lists within one map load and verify the actual scene SHA for every image."""
from pathlib import Path
import argparse
import subprocess
import time
import json
import re
import numpy as np
from .spec_capture import capture, ROOT
from .pass2_tour import route

OUT=ROOT/'pass2'


def sequence(cmds,shots,m,poses,changed):
    # SP dissolves use real time, independent of fixedtime.
    def limit(fps):
        cmds.extend([f'{k} {fps}' for k in ['com_maxfps','com_maxfpsUnfocused','com_maxfpsMinimized']])
    limit(60)
    cmds.extend(['wait 90','cam_disable','exitview','lock_disable'])
    limit(0)
    for version in ('before','after') if m in changed else ('before',):
        if version=='after':
            limit(60)
            cmds.extend(['echo REPLACE_'+m,'wait 48','r_lightSceneReload','wait 12'])
            limit(0)
        for i,p in poses:
            name=f'{m}-{i}-{version}'
            pos='fxcam '+' '.join(map(str,p))
            cmds.extend(['echo POSE_'+name,pos,'wait 10',pos,'wait 10',pos,'wait 3',
                         'r_lightSceneInfo','screenshot_tga '+name,'wait 7'])
            shots.append(name)


def monitor(cmd,run,si,out,home,changed):
    start=time.monotonic()
    todo=set(changed)
    path=home/'qconsole.log'
    with subprocess.Popen(cmd,cwd=run,startupinfo=si,stdout=out,stderr=out) as proc:
        try:
            tail=''
            while proc.poll() is None:
                if time.monotonic()-start>1500:
                    raise TimeoutError(run)
                if todo and path.exists():
                    with path.open('rb') as log:
                        log.seek(max(0,path.stat().st_size-8192))
                        tail=log.read().decode(errors='replace')
                    for m in list(todo):
                        if 'REPLACE_'+m+'\n' not in tail.replace('\r',''):
                            continue
                        dst=home/'maps'/(m+'.lightscene.json')
                        tmp=dst.with_suffix('.new')
                        tmp.write_bytes((OUT/'maps'/dst.name).read_bytes())
                        tmp.replace(dst)
                        todo.remove(m)
                        print(m,flush=True)
                time.sleep(.04)
        finally:
            if proc.poll() is None:proc.kill()
        if proc.returncode or todo:raise ValueError((proc.returncode,todo))
    manifest=json.loads((OUT/'manifest.json').read_bytes())
    for block in path.read_text(errors='replace').split('POSE_')[1:]:
        name=block.splitlines()[0].strip()
        m,_,v=name.split('-')
        digest=manifest[m]['original' if v=='before' else 'sha256']
        if 'scene='+digest not in block.split('Wrote screenshots/')[0]:
            raise ValueError(name)


def targets(m,count):
    poses=route(m)
    if not count:return poses
    src=json.loads((OUT/'maps'/(m+'.lightscene.json')).read_bytes())['sources'][-count:]
    eyes=np.array([v['pose'][:3] for v in json.loads((ROOT/m/'survey/index.json').read_bytes())['views']])
    for k,l in enumerate(src[:4]):
        e=l['emitter']
        c=np.array(e['center'])
        delta=c-eyes
        d=np.linalg.norm(delta,axis=1)
        score=np.where(((delta@e['direction'])<-5)&(d>28),d,np.inf)
        if not np.isfinite(score.min()):continue
        i=score.argmin()
        x,y,z=delta[i]
        angles=[float(np.degrees(np.arctan2(y,x))),float(np.clip(-np.degrees(np.arctan2(z,np.hypot(x,y)))+9,-80,80))]
        poses.append([950+k,[*eyes[i],*angles]])
    return poses


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('label')
    p.add_argument('maps',nargs='*')
    args=p.parse_args()
    manifest=json.loads((OUT/'manifest.json').read_bytes())
    if not args.label.isalnum() or not set(args.maps)<=set(manifest):p.error('group')
    args.maps=args.maps or sorted(manifest,key=lambda m:(not manifest[m]['added'],m))
    args.changed={m for m in args.maps if manifest[m]['sha256']!=manifest[m]['original']}
    args.tour={m:targets(m,manifest[m]['added']) for m in args.maps}
    args.bin=Path('build/ls-local-isolated2')
    args.install=Path('C:/Program Files (x86)/Steam/steamapps/common/Jedi Academy/GameData')
    args.suffix='-tour'+args.label
    args.actor=False
    args.settle=0
    args.paired=True
    capture(args,'paired')
