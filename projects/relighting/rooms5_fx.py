"""Read campaign FX with the supplied PK3 stack, including .ent substitutions."""
import argparse
import csv
import json
from contextlib import ExitStack
from pathlib import Path
import re
from zipfile import ZipFile
from tools.rend2.stock_lights.extract import entities, bsp_lumps

ROOT = Path('build/relighting/rooms5')
SOURCE = ROOT.parent/'rooms4'
BASE = Path('../OpenJK/build-rend2/base')
# Policy applies to luminous events, not to non-luminous smoke/dust or the whole beam.
PROPOSALS = {
    'env/small_fire_kor1': ('P0','warm flame, match small_fire, no extra permanent dlight'),
    'env/lava_flow2': ('P0','warm short-range spill along molten stream'),
    'env/lava_splurt': ('P1','brief orange spill on eruption'),
    'misc/genrings': ('P1','blue pulse on emitter, retain separate panel'),
    'env/tractor_beam': ('P1','blue source and contact, not full beam'),
    'cinematics/tiny_tractor_beam': ('P2','short blue contact accent'),
    'force/lightning': ('P1','one blue flash at contact, check gameplay dlight first'),
    'cinematics/takeoff': ('P2','engine wash on nearby ground only'),
    **{k:('P1','short arc flash, one owner per discharge, check env/btend')
       for k in ('env/hevil_bolt','env/lbolt1','env/vbolt','env/tasbolt','env/tasbolt1')},
    **{k:('P2','very short local burst for dense sparks only')
       for k in ('sparks/bluesparks','sparks/bluesparks_w_sound','sparks/spark','sparks/spark_nosnd')},
}


def norm(name):
    return name.strip('" ').lower().replace('\\','/').removeprefix('effects/').removesuffix('.efx')


def table(path, rows):
    with path.open('w',newline='',encoding='utf8') as h:
        w=csv.DictWriter(h,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)


def audit(base=BASE, out=ROOT):
    out.mkdir(parents=True,exist_ok=True)
    with ExitStack() as stack:
        index={}
        for path in sorted(base.glob('*.pk3'),key=lambda x:x.name.upper()):
            z=stack.enter_context(ZipFile(path))
            for file in z.namelist():
                k=file.lower().replace('\\','/')
                if k.endswith(('.efx','.ent','.bsp')):
                    index[k]=(z,file)
        def read(key):
            z,file=index[key]
            return z.read(file)
        effects={}
        for key,(z,file) in sorted(index.items()):
            if not key.startswith('effects/') or not key.endswith('.efx'):continue
            t=re.sub(r'//[^\n\r]*|/\*.*?\*/','',read(key).decode('latin1'),flags=re.S)
            light=re.findall(r'(?im)^\s*(filllight|light)\s*\{',t)
            deps=set()
            for match in re.finditer(r'(?im)^\s*(?:emitfx|playfx|impactfx|deathfx)\s*(?:\[([^]]*)\]|([^\s{}]+))',t):
                deps.update(norm(s) for s in (match[1] or match[2]).split())
            effects[norm(key)]=(Path(z.filename).name,sorted(set(light)),deps)
        def closure(name,seen):
            if name in seen:return
            seen.add(name)
            for dep in effects.get(name,('',[],set()))[2]:closure(dep,seen)
        instances=[]
        for m in sorted(json.loads((SOURCE/'manifest.json').read_bytes())):
            bsp=read(f'maps/{m}.bsp')
            ent=f'maps/{m}.ent'
            data=read(ent) if ent in index else bytes(bsp_lumps(bsp)[0])
            records=entities(data)
            for e in records:
                k={a.lower():v for a,v in e['keys'].items()}
                name=k.get('fxfile') or k.get('effect')
                if not name:continue
                instances.append(dict(map=m,entity=e['index'],origin=k.get('origin',''),effect=norm(name),
                                      file=ent if ent in index else f'maps/{m}.bsp',flags=k.get('spawnflags','0')))
        inventory=[]
        for name in sorted(set(effects)|{r['effect'] for r in instances}):
            refs=[r for r in instances if r['effect']==name]
            pak,lights,deps=effects.get(name,('missing',[],set()))
            chain=set()
            closure(name,chain)
            nested=sorted(d for d in chain-{name} if d in effects and effects[d][1])
            priority,plan=('','') if lights or nested or not refs else PROPOSALS.get(name,('',''))
            inventory.append(dict(effect=name,pk3=pak,instances=len(refs),maps=' '.join(sorted({r['map'] for r in refs})),
                                  direct=' '.join(lights),nested=' '.join(nested),dependencies=' '.join(sorted(deps)),
                                  unresolved=' '.join(sorted(chain-effects.keys())),priority=priority,proposal=plan))
    # 08C expects the original BSP inventory by entity, not a resource table.
    (out/'effects.csv').write_bytes((SOURCE/'effects.csv').read_bytes())
    table(out/'catalog.csv',inventory)
    table(out/'instances.csv',instances)
    table(out/'proposed.csv',sorted([x for x in inventory if x['priority']],key=lambda x:x['priority']))
    print(len(inventory),len(instances),sum(bool(i['instances']) for i in inventory),'effects, uses, used paths')
    return instances


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--base',type=Path,default=BASE)
    audit(parser.parse_args().base)
