"""Generate the SP runtime mask library. Only --preview replaces authored scenes."""
import argparse, hashlib, io, json, re, zipfile
from collections import Counter
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from .export_lightscene import check

def sha(data):
    return hashlib.sha256(data).hexdigest()

def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',',':'), allow_nan=False).encode()

def masks():
    y,x = np.mgrid[-127.5:128,-127.5:128]/128
    # CookieUV maps the lamp's up vector to decreasing image rows.
    above = -y
    r = np.hypot(x,y)
    def band(t,w):
        return np.exp(-(t/w)**2)
    def rim(t,a,w):
        u = np.clip((t-a)/w,0,1)
        return u*u*(3-2*u)
    def box(w,h):
        return ((x/w)**6+(y/h)**6)**(1/6)
    return {
        'floor':1-.28*rim(box(.94,.70),.75,.46)-.18*band(abs(y)-.36,.052),
        'snow':1-.22*rim(r,.60,.38)-.16*band(r-.51,.060)-.09*band(abs(x)-.45,.04),
        'hood':1-.43*rim(above,.17,.53)-.20*rim(r,.62,.36),
        'wall':1-.35*rim(above,.18,.52)-.27*band(abs(y)-.28,.058)-.16*rim(abs(x),.61,.32),
        'ore':1-.36*rim(r,.67,.30)-.24*band(r-.47,.048)-.11*band(abs(x)-.43,.036),
        'gate':1-.45*rim(box(.94,.62),.76,.42)-.29*band(abs(x)-.30,.056),
        'lintel':1-.40*rim(box(.90,.64),.65,.46)-.17*band(abs(y)-.24,.05),
        'lift':1-.31*rim(box(.79,.79),.70,.42)-.18*band(r-.39,.056),
    }

def family(src):
    model=src['origin'].get('model','')
    if not model:
        return {'gate':'gate','lift':'lift','lintel':'lintel'}[src['id'].split('-')[0]]
    return {'imperial/floorlight.md3':'floor','cairn/floorlight.md3':'snow',
            'imperial/light.md3':'wall','bounty/light_wall.md3':'wall',
            'bounty/light.md3':'hood','bounty/light_base.md3':'hood',
            'taspir/lamp2_double.md3':'ore'}[model.split('map_objects/')[1]]

def cookie_up(direction):
    d=np.array(direction,float)
    d/=np.linalg.norm(d)
    ref=np.array([0.,0.,1.]) if abs(d[2])<.9999 else np.array([0.,1.,0.])
    up=ref-d*np.dot(ref,d)
    return np.round(up/np.linalg.norm(up),7)+0.

def generate(base, out, *, preview=False):
    out.mkdir(parents=True,exist_ok=True)
    overlay=out/'zz_improv_cookies01_preview.pk3'
    data={}
    atlas=Image.new('RGB',(800,456))
    pen=ImageDraw.Draw(atlas)
    for i,(k,v) in enumerate(masks().items()):
        img=Image.fromarray(np.rint(v.clip(0,1)*255).astype('uint8')).convert('RGB')
        buf=io.BytesIO()
        img.save(buf,'PNG')
        data['lighting/cookies/'+k+'.png']=buf.getvalue()
        x,y=i%4*200,i//4*228
        atlas.paste(img.resize((200,200)),(x,y))
        pen.text((x+8,y+205),k)
    atlas.save(out/'masks.png')
    effects={}
    for p in sorted(base.glob('*.pk3')):
        with zipfile.ZipFile(p) as a:
            for n in a.namelist():
                if n.lower().endswith('.efx'):
                    effects[n.lower()]=a.read(n)
    report=dict(efx=len(effects),spotFx=[n for n,x in effects.items() if re.search(rb'\b(?:spot|spotlight|cookie)\b',x,re.I)],maps={})
    counts=Counter()
    with zipfile.ZipFile(base/'improv_20_lightscene.pk3') as z:
        for n in sorted(z.namelist()):
            if not n.endswith('.lightscene.json'): continue
            original=z.read(n)
            scene=json.loads(original)
            m=scene['map']
            layers=set()
            info=report['maps'][m]=dict(kinds=dict(Counter(s['emitter']['kind'] for s in scene['sources'])),bindings={})
            for s in scene['sources']:
                e=s['emitter']
                if e['kind']!='spot':continue
                assert 'cookie' not in e and not s.get('bounceProxy')
                k=family(s)
                up=cookie_up(e['direction'])
                path='lighting/cookies/'+k+'.png'
                e['cookie']=dict(path=path,up=up.tolist(),mode='mask')
                # The SP renderer stores roll per light and shares the image.
                layers.add(path)
                info['bindings'][s['id']]=e['cookie']
                counts[k]+=1
            if not layers:continue
            assert len(layers)<=16
            info['layers']=len(layers)
            check(scene)
            data[n]=encode(scene)
            for group in ('fixture-beams','rain','accents','atmosphere'):
                key=f'lighting/{group}/{m}.json'
                if key not in z.namelist(): continue
                payload=z.read(key)
                doc=json.loads(payload)
                if group=='fixture-beams':
                    assert not any(encode(id_) in payload for id_ in info['bindings'])
                if 'sceneSha256' in doc:
                    assert doc['sceneSha256']==sha(original)
                    data[key]=payload.replace(sha(original).encode(),sha(data[n]).encode())
                    assert json.loads(data[key])['sceneSha256']==sha(data[n])
            info.update(original=sha(original))
            if preview:
                info.update(preview=sha(data[n]))
    report['families']=dict(counts)
    # Passive input for an optional, runtime-only renderer feature. No scene overrides.
    with zipfile.ZipFile(out/'improv_21_spot_masks.pk3','w') as z:
        for n,b in sorted(data.items()):
            if n.endswith('.png'):
                z.writestr(zipfile.ZipInfo(n),b,compress_type=zipfile.ZIP_DEFLATED)
        for m,d in report['maps'].items():
            if d['bindings']:
                doc=dict(version=1,map=m,sceneSha256=d['original'],bindings=d['bindings'])
                z.writestr(zipfile.ZipInfo(f'lighting/spot-masks/{m}.json'),encode(doc),compress_type=zipfile.ZIP_DEFLATED)
    assert len(report['maps'])==34 and sum(counts.values())==119
    (out/'audit.json').write_text(json.dumps(report,indent=2))
    if not preview:
        return report
    with zipfile.ZipFile(overlay,'w') as z:
        for n,b in sorted(data.items()):
            z.writestr(zipfile.ZipInfo(n),b,compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(overlay) as z:
        assert z.testzip() is None
        for n in z.namelist():
            if n.endswith('.lightscene.json'):check(json.loads(z.read(n)))
    return report

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base',nargs='?',type=Path,default=Path('../OpenJK/build-rend2/base'))
    parser.add_argument('--preview',action='store_true',help='Also write a legacy test overlay that invalidates SH')
    args=parser.parse_args()
    report=generate(args.base, Path('build/cookies01'),preview=args.preview)
    print(Counter(report['families']),report['efx'],report['spotFx'],{m:d['layers'] for m,d in report['maps'].items() if 'layers' in d})
if __name__=='__main__':
    main()
