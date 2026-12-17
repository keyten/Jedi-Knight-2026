from pathlib import Path
from collections import defaultdict, Counter
from io import BytesIO
from zipfile import ZipFile
import os, re, sys, json
from PIL import Image, ImageDraw
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'output/pbr-overhaul-2'))
from audit import images, members, shader_uses, normalized, read, open_archives, comments, stage_refs, one, EXPLICIT, SCALARS
sys.path.insert(0, str(ROOT/'tools'))
from rend2_pbr_inventory import classify, skin_eligibility, skin_layering
DEST = Path(__file__).parent
BASE = Path(os.environ.get('JEDI_ACADEMY_ASSET_BASE', ROOT/'build/pbr-overhaul-2-final/base')).resolve()
stock = [BASE/f'assets{i}.pk3' for i in range(4)]
base = [BASE/f'assets8_pbr{i}.pk3' for i in range(1,4)] + [ROOT/'output/pbr-overhaul-2/assets9_pbr_overhaul_2.pk3']
base += [ROOT/'output'/relative for relative in ('stock-relief/assetsA_stock_relief.pk3', 'stock-emissive/zzzz_stock_emissive.pk3', 'stock-rock-silhouettes/zzzz_stock_rock_silhouettes.pk3')]
stock_z = open_archives(stock)
base_z = open_archives(base)
stock_files = members(stock_z)
files = members(stock_z + base_z)
im = images(files)
rx = re.compile(r'(?s)/\*.*?\*/|(?m://[^\n]*)|(?m:^\s*\#[^\n]*)')
def uncomment(s):
    return rx.sub(lambda m: re.sub(r'[^\n]', ' ', m[0]),s)
def shaders(text):
    clean=uncomment(text)
    tokens=re.finditer(r'"[^"\n]*"|[^\s{}]+|[{}]',clean)
    for name in tokens:
        opening=next(tokens)
        if opening[0]!='{':
            raise ValueError((name[0],opening[0]))
        stages=[]
        stage=None
        depth=1
        for tok in tokens:
            if tok[0]=='{':
                if depth==1: stage=tok.start()
                depth+=1
            if tok[0]=='}':
                depth-=1
                if depth==1:
                    d = {}
                    for line in clean[stage+1:tok.start()].lower().splitlines():
                        row=line.split()
                        if row: d[row[0]]=row[1:]
                    stages.append((stage,tok.start(),d))
                if depth==0:
                    yield name[0].lower().strip('"'),(name.start(),tok.end(),stages)
                    break
        else: raise ValueError(name[0])
def definitions(archives, f):
    scripts={}
    defs={}
    for archive in reversed(archives):
        for name in archive.namelist():
            name=name.lower()
            if name.startswith('shaders/') and name.endswith('.shader') and name not in scripts:
                path=name[:-7]+'.mtr'
                if path not in f: path=name
                raw=read(f[path]).decode('latin1')
                try: scripts[name]=(path, raw, list(shaders(raw)))
                except (StopIteration,ValueError) as e:
                    print('IGNORED', name,e,file=sys.stderr)
                    scripts[name]=(path,raw,[])
    # Shader text concatenates in reverse filesystem enumeration order. First definition wins.
    for path,raw,parsed in reversed(list(scripts.values())):
        for name,defn in parsed:
            defs.setdefault(name,(path,defn))
    return scripts,defs
scripts,defs=definitions(stock_z+base_z,files)
def texture(key):
    entry = min(im[key],key=lambda e: ('.png','.tga','.jpg','.jpeg','.dds').index(Path(e[1]).suffix.lower()))
    with Image.open(BytesIO(read(entry))) as img:
        return img.convert('RGBA')
def companions(key):
    return [key+s for s in ('_specgloss','_rmo','_orm') if key+s in im and len(key+s)<64]
def pbr(d,key):
    return ([one(d,k) for k in sorted(EXPLICIT) if one(d,k) and (normalized(one(d,k)) in im or one(d,k).startswith('$'))]
            or sorted(SCALARS & d.keys()) or companions(key))
def groups(n):
    m=re.match(r'models/(players|characters|map_objects/(?:[^/]+))/([^/]+)',n)
    return m[2] if m and m[1] in ('players','characters') else n.split('/')[2] if n.startswith('models/') and n.count('/')>2 else ''
def inventory():
    refs=shader_uses({n:e for n,e in stock_files.items() if n.endswith(('.skin','.glm','.md3')) and n.startswith(('models/players/','models/characters/'))})
    for k in list(refs):
        if k.endswith(('/','*off')) or k in ('*off','none','nodraw','null') or re.fullmatch(r'[0-9]+',k):
            refs.pop(k)
    variants=defaultdict(set)
    for ref in refs:
        if ref in defs:
            path,(_,_,stages)=defs[ref]
            for index,(_,_,d) in enumerate(stages):
                for t in stage_refs(d):
                    layer = 'base' if not (
                        'glow' in d or one(d,'tcgen').startswith('environment') or
                        one(d,'alphagen').startswith('lightingspecular') or one(d,'blendfunc') in ('add','gl_one','filter','gl_dst_color') and
                        one(d,'rgbgen') not in ('lightingdiffuse','lightingdiffuseentity') or
                        one(d,'rgbgen') not in ('lightingdiffuse','lightingdiffuseentity') and index>0) else 'overlay'
                    variants[t].add((ref,index,layer))
        else:
            variants[ref].add((ref,-1,'base'))
    return refs, variants
refs,variants=inventory()
if __name__=='__main__':
    orig=images(stock_files)
    npc_paths = [n for n in stock_files if n.endswith('.npc')]
    print('Stock NPC scripts',len(npc_paths),'models',Counter(n.split('/')[1] for n in stock_files if n.startswith('models/') and n.endswith('.glm')))
    for group in sorted({groups(n) for n in refs}):
        refs_group=[n for n in refs if groups(n)==group]
        txts=[t for t,v in variants.items() if t in im and any(ref in refs_group and l=='base' for ref,i,l in v)]
        missing=[t for t in txts if not any(pbr(defs[ref][1][2][i][2] if i>=0 else {},t) for ref,i,l in variants[t] if l=='base')]
        stock_unreferenced=[t for t in orig if t.startswith(('models/players/'+group+'/','models/characters/'+group+'/')) and t not in variants]
        print(group,len(refs_group),len(txts),'missing',len(missing),'extra',len(stock_unreferenced), ' '.join(t.split('/')[-1] for t in missing if group!=''))
    for t,v in sorted(variants.items()):
        if t not in im and any(l=='base' for r,i,l in v): print('UNRESOLVED', t, ' '.join(sorted({r for r,i,l in v})))
    for name,(_,(_,_,stages)) in defs.items():
        if 'skinmask' in {k for _,_,d in stages for k in d}: print('AUTHORED MASK',name)
    print('PBR stack:', [p.name for p in base])
    print('Refs',len(refs),'textures',len(variants))
    (DEST/'refs.json').write_text(json.dumps({k:sorted(v) for k,v in sorted(refs.items())},indent=2))
    (DEST/'textures.json').write_text(json.dumps({k:sorted(v) for k,v in sorted(variants.items())},indent=2))
