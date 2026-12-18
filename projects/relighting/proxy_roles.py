"""Use the same annotated LightScene v1 files for editing, baking and rendering."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

REGISTRY=Path(__file__).parent/'lightscene/proxy_roles.json'
FLAGS=('bounceProxy','transmissionProxy','environmentFill')

def validate(flags):
    if set(flags)-set(FLAGS) or any(type(v) is not bool for v in flags.values()) or sum(flags.values())>1:
        raise ValueError(f'Invalid light roles {flags!r}')

def annotated(scene,roles):
    pending=set(roles)
    for s in scene['sources']:
        if s['id'] in roles:
            flag=roles[s['id']]
            if any(k in s and s[k]!=v for k,v in flag.items()):raise ValueError(s['id'])
            validate(flag)
            s.update(flag)
            pending.remove(s['id'])
    if pending:raise ValueError(f"Stale roles on {scene['map']}: {pending}")
    return scene

def compile_scene(scene,without_bounce=False):
    ids=set()
    keep=[]
    for s in scene['sources']:
        if s['id'] in ids:raise ValueError('Duplicate source ID')
        ids.add(s['id'])
        flags={k:s[k] for k in FLAGS if k in s}
        validate(flags)
        if not (without_bounce and flags.get('bounceProxy',False)):keep.append(s)
    scene['sources']=keep
    return scene

def tag_package(folder,extra):
    registry=json.loads(REGISTRY.read_bytes())
    manifest=json.loads((folder/'manifest.json').read_bytes())
    records=[]
    pending={}
    for f in sorted((folder/'maps').glob('*.lightscene.json')):
        raw=f.read_bytes()
        doc=json.loads(raw)
        m=doc['map']
        if f.name!=m+'.lightscene.json' or manifest[m]['sha256']!=hashlib.sha256(raw).hexdigest():
            raise ValueError(f'Unexpected scene: {m}')
        roles=dict(registry.get(m,{}))
        for key,flags in extra.get(m,{}).items():
            if key in roles and roles[key]!=flags:raise ValueError((m,key))
            roles[key]=flags
        compile_scene(annotated(doc,roles))
        data=raw if json.loads(raw)==doc else json.dumps(doc,separators=(',',':'),sort_keys=True,allow_nan=False).encode()
        pending[f]=data
        manifest[m].update(sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))
        for s in doc['sources']:
            for flag in FLAGS:
                if s.get(flag):records.append(dict(map=m,id=s['id'],flag=flag,specular=s['channels']['specular']))
    if not pending or len(pending)!=len(manifest) or extra.keys()-manifest.keys():
        raise ValueError('Incomplete package')
    for f,data in pending.items():
        if f.read_bytes()!=data:f.write_bytes(data)
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2))
    with (folder/'roles.csv').open('w',newline='') as h:
        writer=csv.DictWriter(h,fieldnames=['map','id','flag','specular'])
        writer.writeheader()
        writer.writerows(records)

def export(src,dest,without_bounce):
    files=sorted((src/'maps').glob('*.lightscene.json'))
    manifest=json.loads((src/'manifest.json').read_bytes())
    if {p.name.split('.')[0] for p in files}!=set(manifest) or not files:raise ValueError('Incomplete input')
    maps=dest/'maps'
    maps.mkdir(parents=True,exist_ok=False)
    result={}
    for f in files:
        m=f.name.split('.')[0]
        prev=f.read_bytes()
        scene=json.loads(prev)
        if scene['map']!=m:raise ValueError(m)
        name=m+'.lightscene.json'
        if f.name!=name:raise ValueError(f)
        parent=hashlib.sha256(prev).hexdigest()
        if parent!=manifest[m]['sha256']:raise ValueError(f'Base scene changed: {m}')
        removed=[s['id'] for s in scene['sources'] if without_bounce and s.get('bounceProxy')]
        doc=compile_scene(scene,without_bounce)
        data=prev if not removed else json.dumps(doc,separators=(',',':'),sort_keys=True,allow_nan=False).encode()
        (maps/name).write_bytes(data)
        result[m]=dict(base=parent,bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),removed=removed,sources=len(doc['sources']))
    (dest/'manifest.json').write_text(json.dumps(result,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--without-bounce',action='store_true')
    parser.add_argument('--tag',action='store_true',help='Migrate a pre-flag package using the reviewed registry')
    args=parser.parse_args()
    if args.tag and args.without_bounce:parser.error('Tag before filtering')
    export(args.package,args.output,args.without_bounce)
    if args.tag:tag_package(args.output,{})
