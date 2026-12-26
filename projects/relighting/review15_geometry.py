"""Recheck emitter quadrature against each stock BSP, optionally with stage 16 masks."""
from pathlib import Path
import json,sys,importlib.util
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch
import numpy as np
from .rooms8_audit import bg,escape,attributes,Space,load,table
OUT=Path('build/relighting/review15')
BASE=OUT.parent/'rooms15/after'

def scan(args):
    m,module=args
    doc=load(m,BASE)
    files=bg.bsp.archive_view()
    raw=bg.bsp.read_member(files,'maps/'+m+'.bsp')
    assert bg.sha(raw)==doc['bspSha256']
    world=bg.bsp.Bsp(m,files)
    g=bg.Geometry(world,np.ones((32,3)))
    space=Space(bg.bsp.bsp_lumps(raw),world.shader_cflags)
    ids,_=attributes(world,g)
    def test():return escape(m,doc['sources'],g,world,ids,space)
    a=test()
    if module:
        spec=importlib.util.spec_from_file_location('projects.relighting.alpha_visibility',module)
        mod=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        masks=mod.Masks(g,files,'point')
        rawTrace=g.trace
        class Raw:
            trace=staticmethod(rawTrace)
            tri=g.tri
        with patch.object(g,'trace',lambda p,d:masks.trace(Raw,p,d,np.inf)):
            b=test() if masks.groups else a
        (OUT/(m+'.mask.json')).write_text(json.dumps(dict(inputs=masks.inputs,stats=masks.stats)))
        for x,y in zip(a,b):
            for k in ('blocked','closed','free64'):x['point_'+k]=y[k]
    print(m,len(a),flush=True)
    return a

if __name__=='__main__':
    OUT.mkdir(exist_ok=True,parents=True)
    maps=sorted(json.loads((BASE/'manifest.json').read_bytes()))
    mod=sys.argv[1] if len(sys.argv)>1 else None
    with ProcessPoolExecutor(3) as pool:
        data=[x for batch in pool.map(scan,[(m,mod) for m in maps]) for x in batch]
    table(OUT/'geometry.csv',data)
