"""Run as a file with the stage 16 checkout on PYTHONPATH (python -P)."""
from pathlib import Path
import json,zipfile
import numpy as np
from projects.relighting import adaptive_grid as ag,tube_surface as tube
from projects.relighting.alpha_visibility import Masks
from projects.relighting.alpha_review import points,evaluate,Space
bg=ag.bg
ROOT=Path('build/relighting')
OUT=ROOT/'review15'
BASE=ROOT/'rooms15/after'
PK3=Path('../OpenJK/build-rend2/base')

def run():
    files=bg.bsp.archive_view()
    manifest=ag.verify(BASE,files)
    dest=OUT/'alpha16-input'
    (dest/'maps').mkdir(parents=True,exist_ok=True)
    for m,row in manifest.items():
        path='maps/'+m+'.lightscene.json'
        raw=(BASE/path).read_bytes()
        assert bg.sha(raw)==row['sha256']
        if t:=row.get('tubeTransport'):
            settings=tube.settings(t['ids'],t['glass'])
            assert dict(t,code=settings['code'],baker=settings['baker'])==settings
            g=bg.Geometry(bg.bsp.Bsp(m,files),np.ones((32,3)))
            tube.configure(g,bg.load_scene(raw),settings)
            assert len(g.walls)==len(t['ids'])
            print(m,len(g.walls),'verified',t==settings,flush=True)
            row['tubeTransport']=settings
        (dest/path).write_bytes(raw)
    (dest/'manifest.json').write_text(json.dumps(manifest,indent=2))
    assert ag.verify(dest,files)==manifest
    archive=OUT/'rooms15-alpha16-input.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        z.write(dest/'manifest.json','manifest.json')
        for m in manifest:
            path='maps/'+m+'.lightscene.json'
            z.write(dest/path,path)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None and len(z.namelist())==35
    archive.with_suffix('.sha256').write_text(bg.sha(archive.read_bytes())+'  '+archive.name+'\n')
    release={}
    for pak in sorted(PK3.glob('*.pk3'),key=lambda p:p.name.lower()):
        with zipfile.ZipFile(pak) as z:
            for name in z.namelist():release[name.lower().replace(chr(92),'/')]=(pak,name)
    report={}
    for m in manifest:
        key='maps/'+m+'.bsp'
        doc=bg.load_scene((dest/(key[:-4]+'.lightscene.json')).read_bytes())
        assert bg.sha(bg.bsp.read_member(release,key))==doc['bspSha256'],m
        if not json.loads((OUT/(m+'.mask.json')).read_bytes())['inputs']['materials']:continue
        w=bg.bsp.Bsp(m,release)
        rho=np.fromfile(ROOT/'sh8/interiors/layers/maps'/m/'lighting/grid.rho','<f4').reshape(32,3).astype(float)
        g=bg.Geometry(w,rho)
        report[m]={}
        for label,resources in [('stock',files),('installed',release)]:
            g.masks=Masks(g,resources,'point')
            print(m,label,[(k,v['imagePack']) for k,v in g.masks.inputs['materials'].items()],flush=True)
            report[m][label]=dict(materials=g.masks.inputs['materials'])
            if m=='t2_rancor':
                space=Space(bg.bsp.bsp_lumps(bg.bsp.read_member(files,key)),w.shader_cflags)
                p=np.array([r[1:] for r in points(w,g,space,doc)])
                values,info=evaluate(g,doc,{},p,label)
                report[m][label].update(mean=values.mean(0).tolist(),stats=info['stats'])
    (OUT/'installed.json').write_text(json.dumps(report,indent=2))

if __name__=='__main__':run()
