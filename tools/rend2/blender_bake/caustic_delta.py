"""Keep local static refracted diffuse separate from the ordinary direct layer."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from quality_images import png

p=argparse.ArgumentParser();p.add_argument('--baseline',required=True,type=Path)
p.add_argument('--refracted',required=True,type=Path);p.add_argument('--out',required=True,type=Path)
a=p.parse_args();a.out.mkdir(exist_ok=True)
base=json.loads((a.baseline/'bake-report.json').read_text());on=json.loads((a.refracted/'bake-report.json').read_text())
assert base['tile_size']==on['tile_size'] and base['pages']==on['pages'] and base['seed']==on['seed']
records=[];tile=base['tile_size']
for page in range(24):
    result=np.ones((tile,tile,4),np.float32);result[:,:,:3]=0
    if page in base['pages']:
        b=np.load(a.baseline/('direct_%04d.npy'%page))[:,:,:3]+np.load(a.baseline/('indirect_%04d.npy'%page))[:,:,:3]
        r=np.load(a.refracted/('direct_%04d.npy'%page))[:,:,:3]+np.load(a.refracted/('indirect_%04d.npy'%page))[:,:,:3]
        difference=r-b
        # Denoise both estimates before subtraction; never denoise only the
        # positive half of a noisy difference (that would introduce a light bias).
        result[:,:,:3]=np.maximum(difference,0)
        records.append(dict(page=page,maximum=float(result[:,:,:3].max()),
            positive_sum=float(np.maximum(difference,0).sum()),negative_sum=float(np.maximum(-difference,0).sum())))
        png(a.out/('caustic_%04d.png'%page),result[:,:,:3])
    np.save(a.out/('caustic_%04d.npy'%page),result)
report=dict(method='Difference of separately denoised static ROI transport estimates; positive refracted contribution',
    receiver_selection='Faces whose world AABB intersects the 8m neighbourhood of the closed BSP crystal',
    tile_size=tile,samples=on['samples'],pages=records,
    limitations='Finite ROI, Monte Carlo residual, MNEE approximation; no moving or reflective caustics')
(a.out/'caustic-report.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2),flush=True)
