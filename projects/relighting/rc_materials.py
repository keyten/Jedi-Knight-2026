"""Count overlapping material evidence for RC. No change to lights or bake."""
import csv,json,re
from pathlib import Path
from zipfile import ZipFile
from contextlib import ExitStack
from collections import Counter
from projects.relighting.sh17 import Resources,bg

out=Path('build/lighting-rc')
rows=[]
coverage=[]
with ExitStack() as stack:
 files=Resources(Path('build/campaign19/sp/install/base'),stack)
 defs=bg.bsp.shaders(files)
 overrides={line.split()[0].lower() for n in files if n.endswith('.emissive')
            for line in files.read(n).decode('utf-8-sig',errors='replace').splitlines()
            if len(line.split())==4 and not line.startswith(('#','//'))}
 archive=stack.enter_context(ZipFile(out/'improv_20_lightscene.pk3'))
 def flags(name):
  records=defs.get(name,[])
  txt='\n'.join(re.sub(r'//[^\n]*|/\*.*?\*/','',r['text'],flags=re.S).lower() for r in records)
  stages=re.findall(r'\{([^{}]*)\}',txt)
  def marked(stage):return re.search(r'\b(glow|emissive(?:map|color|nits|luminance)?)\b',stage)
  def unmarked_add(stage):
   return not marked(stage) and re.search(r'\bblendfunc\s+(add\b|(?:gl_)?(?:one|src_alpha)\s+(?:gl_)?one\b)',stage) and not re.search(r'tcgen\s+environment|\$lightmap|lightingdiffuse|lightingspecular',stage)
  return dict(defs=len(records),glow=any(r['glow'] for r in records),
   surface=any(float(v)>0 for v in re.findall(r'\b(?:q3map_)?surfacelight\s+([0-9]+(?:\.[0-9]+)?)',txt)),
   explicit=bool(re.search(r'\bemissive(?:map|color|nits|luminance)\b',txt)),
   override=name in overrides,
   multiple=sum(bool(marked(st)) for st in stages)>1,
   additive=any(unmarked_add(st) for st in stages),
   animation=bool(re.search(r'\b(?:animmap|oneshotanimmap|tcmod|deformvertexes)\b|(?:rgbgen|alphagen)\s+(?:wave|vertex|entity)',txt)))
 for n in archive.namelist():
  if not n.endswith('.lightscene.json'):continue
  m=n.split('/')[1].split('.')[0]
  w=bg.bsp.Bsp(m,files)
  group=Counter()
  for s in json.loads(archive.read(n))['sources']:
   o=s['origin']
   if o['kind']!='shader':continue
   name=o['shader'].lower()
   faces=[o['surface']] if 'surface' in o else o.get('surfaces',[])
   patch=any(w.surfs[i]['type']==2 for i in faces)
   brush=any(not w.world_first<=i<w.world_first+w.world_surface_count for i in faces)
   group[name,patch,brush,bool(faces),s['channels']['fog']]+=1
  names=Counter(w.shader_names[int(k)] for k in w.surfs['shader'][w.world_first:w.world_first+w.world_surface_count])
  for name,nfaces in sorted(names.items()):
   f=flags(name)
   if f['glow'] or f['surface'] or f['explicit'] or f['override'] or f['additive']:
    count=sum(c for key,c in group.items() if key[0]==name)
    coverage.append(dict(map=m,shader=name,faces=nfaces,shaderSources=count,**f))
  for (name,patch,brush,linked,fog),count in sorted(group.items()):
   rows.append(dict(map=m,shader=name,count=count,linked=linked,patch=patch,brush=brush,fog=fog,**flags(name)))
assert sum(r['count'] for r in rows)==7587
with (out/'shader-audit.csv').open('w',newline='',encoding='utf-8-sig') as f:
 w=csv.DictWriter(f,fieldnames=rows[0])
 w.writeheader()
 w.writerows(rows)
print('names',len({r['shader'] for r in rows}))
for k in list(rows[0])[3:]:
 print(k,sum(r['count'] for r in rows if r[k]), len({r['shader'] for r in rows if r[k]}))
print('ambiguous',sum(r['count'] for r in rows if r['defs']>1))
for g in (True,False):
 for s in (True,False):
  subset=[r for r in rows if (r['glow'],r['surface'])==(g,s)]
  print(g,s,sum(r['count'] for r in subset),len(set(r['shader'] for r in subset)),[r['shader'] for r in subset[:2]])

with (out/'shader-coverage.csv').open('w',newline='',encoding='utf-8-sig') as f:
 w=csv.DictWriter(f,fieldnames=coverage[0])
 w.writeheader()
 w.writerows(coverage)
for k in ('glow','surface','override','additive','explicit'):
 pool=[r for r in coverage if r[k]]
 print(k,len(pool),sum(r['shaderSources']>0 for r in pool),[r['shader'] for r in pool if r['shaderSources']==0][:3])
