"""Small independent lighting samples at stock grid positions, no map bake."""
import json
from pathlib import Path
import numpy as np
from .bake_grid import Geometry, ROOT, bsp, bake, sha
from .audit_grid import decode

OUT = ROOT.parents[1]/'spec-review'/'reference'


def measure(name, files, retry=False):
    scene = json.loads((ROOT/(name+'.lightscene.json')).read_bytes())
    raw = bsp.read_member(files, 'maps/'+name+'.bsp')
    if scene['bspSha256'] != sha(raw) or any('cookie' in x['emitter'] for x in scene['sources']):
        raise ValueError(name)
    world = bsp.Bsp(name,files)
    data = bsp.bsp_lumps(raw)
    step = np.array(world.worldspawn.get('gridsize','64 64 128').split(), float)
    start = np.ceil(world.models[0]['mins']/step)*step
    dims = (np.floor(world.models[0]['maxs']/step)-start/step+1).astype(int)
    old = np.frombuffer(data[15], 'u1').reshape(-1,30)[np.frombuffer(data[17],'<u2')]
    if len(old)!=np.prod(dims):
        raise ValueError(name)
    views = json.loads((ROOT.parents[1]/name/'survey/index.json').read_bytes())['views']
    eyes = np.unique([v['pose'][:3] for v in views],axis=0)
    cells = np.rint((eyes-start)/step).astype(int)
    cells = cells[((cells>=0)&(cells<dims)).all(axis=1)]
    idx = np.unique(np.ravel_multi_index(cells[:,::-1].T,dims[::-1]))
    idx = idx[(old[idx,24:28]==[0,255,255,255]).all(1)&old[idx,:24].any(1)]
    if len(idx)>128:
        idx = np.random.default_rng(42).choice(idx,128,replace=False)
    if retry:
        rows = json.loads((OUT/(name+'.json')).read_bytes())
        idx = np.array([r['cell'] for r in rows if r['local']==r['sky']==0 and r['legacy']>0],dtype=int)
    pos = np.array(np.unravel_index(idx,dims[::-1]))[::-1].T*step+start
    # Raw style-0 reference before engine overbright, minlight and map scale.
    y = np.array([.2126,.7152,.0722])
    legacy = (decode(old[idx,:3])+.25*decode(old[idx,12:15]))@y
    g = Geometry(world,np.full((32,3),.25))
    def dc(s):
        if not len(idx):
            return np.array([])
        return bake(g,s,{},pos)[:,0]@y*.282094792*.0001
    locals_only = dc(dict(scene,environment=dict(dome=None,directional=None)))
    sky = dc(dict(scene,sources=[])) if scene['environment']['dome'] else np.zeros(len(idx))
    rows = [dict(cell=int(i),legacy=a,local=b,sky=c) for i,a,b,c in zip(idx,legacy,locals_only,sky)]
    dest = OUT.parent/'retry' if retry else OUT
    dest.mkdir(exist_ok=True)
    (dest/(name+'.json')).write_text(json.dumps(rows,allow_nan=False))
    print(name,len(rows),flush=True)


if __name__=='__main__':
    import argparse
    from . import bake_grid
    parser = argparse.ArgumentParser()
    parser.add_argument('--retry',action='store_true')
    retry = parser.parse_args().retry
    if retry:
        bake_grid.RAYS = 256
    OUT.mkdir(exist_ok=True,parents=True)
    files = bsp.archive_view()
    for path in sorted(ROOT.glob('*.lightscene.json')):
        measure(path.name.split('.')[0],files,retry)
