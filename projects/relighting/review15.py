"""Read-only campaign inventory. Keep effect ownership separate from static proxies."""
import csv,hashlib,json,zipfile
from pathlib import Path
from collections import Counter
import numpy as np
from scipy.spatial import cKDTree
from .rooms5_fx import audit,table,norm
from .export_lightscene import check
from .proxy_roles import compile_scene,FLAGS
from .adaptive_grid import Y
from .review15_geometry import BASE,OUT

def rows(file):
    with (OUT/file).open() as f:return list(csv.DictReader(f))

def overlaps(m,ls):
    rect=[s for s in ls if s['emitter']['kind']=='rect' and any(s['channels'].values())]
    if not rect:return
    centres=np.array([s['emitter']['center'] for s in rect])
    half=np.array([s['emitter']['size'] for s in rect])/2
    normals=np.array([s['emitter']['direction'] for s in rect])
    right=np.array([s['emitter']['right'] for s in rect])
    axes=np.stack([right,np.cross(normals,right)],axis=1)
    tree=cKDTree(centres)
    for i,s in enumerate(rect):
        # Aligned, almost coplanar rectangles with substantial shared footprint.
        for j in tree.query_ball_point(centres[i],2*np.linalg.norm(half[i])+3):
            if (np.prod(half[i]),i)<=(np.prod(half[j]),j):continue
            delta=centres[j]-centres[i]
            if normals[i]@normals[j]<.9999 or abs(delta@normals[i])>2.1:continue
            rot=abs(axes[i]@axes[j].T)
            if rot.max()<.9999:continue
            h=rot@half[j]
            width=np.minimum(2*np.minimum(half[i],h),half[i]+h-abs(axes[i]@delta))
            if min(width)<=0:continue
            frac=np.prod(width)/(4*np.prod(h))
            if frac>.6:
                yield dict(map=m,a=s['id'],b=rect[j]['id'],fraction=round(frac,4),
                           ratio=round(np.prod(h)/np.prod(half[i]),4),offset=round(abs(delta@normals[i]),3))

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    instances={(r['map'],int(r['entity'])):r for r in audit(out=OUT)}
    cats={r['effect']:r for r in rows('catalog.csv')}
    fx=[];pairs=[];summary=[];records=[]
    man=json.loads((BASE/'manifest.json').read_bytes())
    assert len(man)==34
    with zipfile.ZipFile(BASE.parent/'rooms15-lightscene.zip') as z:
        assert z.testzip() is None and json.loads(z.read('manifest.json'))==man
        for m,row in sorted(man.items()):
            path='maps/'+m+'.lightscene.json'
            raw=(BASE/path).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==row['sha256'] and raw==z.read(path)
            doc=json.loads(raw)
            check(doc)
            compile_scene(doc)
            ss=doc['sources']
            assert m==doc['map'] and len(ss)==row['sources']
            pairs.extend(overlaps(m,ss))
            sky=doc['environment']
            sun=sky['directional'] or {}
            counts=Counter()
            for s in ss:
                e=s['emitter'];o=s['origin'];ch=s['channels'];k=s['id']
                role=next((k for k in FLAGS if s.get(k)),None)
                active=any(ch.values())
                assert abs(np.dot(s['colorY1'],Y)-1)<.001
                if s.get('bounceProxy'):assert not ch['specular'] and not ch['fog']
                if s.get('efx'):
                    assert not active
                    deps=[o['fxEntity']]
                    name=norm(o['effect'])
                elif s.get('efxBounce'):
                    deps=s['efxBounce']['entities']
                    name=norm(s['efxBounce']['effect'])
                else:deps=[]
                for ent in deps:
                    current=instances.get((m,ent),{}).get('effect','')
                    cat=cats.get(current,{})
                    fx.append(dict(map=m,id=k,entity=ent,owner=name,current=current,
                                   match=int(name==current),pk3=cat.get('pk3',''),light=cat.get('direct') or cat.get('nested','')))
                counts[e['kind']]+=1
                counts['active']+=int(active)
                for q in (*FLAGS,'efx','efxBounce'):counts[q]+=int(bool(s.get(q)))
                records.append(dict(map=m,id=k,role=role or ('efx' if s.get('efx') else o['kind']),
                    material=o.get('shader',o.get('model','')),kind=e['kind'],active=int(active),
                    nits=e.get('luminanceNits',''),cd=e.get('peakCandela',''),range=s['rangeWorld'],
                    specular=int(ch['specular']),fog=int(ch['fog']),fogScale=s.get('fogScale',1)))
            summary.append(dict(map=m,total=len(ss),period=sky['period'],sun=sun.get('kind',''),
                DNI=sun.get('directNormalLux',0),DHI=(sky['dome'] or {}).get('diffuseHorizontalLux',0),
                **{k:counts[k] for k in ('active','rect','tube','spot',*FLAGS,'efx','efxBounce')}))
    for name,data in [('links',fx),('overlaps',pairs),('campaign',summary),('lights',records)]:
        print(name,len(data))
        if data:table(OUT/(name+'.csv'),data)
if __name__=='__main__':main()
