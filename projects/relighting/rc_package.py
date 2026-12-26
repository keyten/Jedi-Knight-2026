"""Create runtime-only LightScene RC, and keep provenance outside the VFS."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo
from collections import Counter
import struct, copy
import csv, json, hashlib, shutil, os
root=Path('build/lighting-rc')
root.mkdir(parents=True,exist_ok=True)
base=Path('build/campaign19/sp/install/base')
orig=base/'zz_rooms17.pk3'
target=root/'improv_20_lightscene.pk3'
def digest(path):
 with path.open('rb') as fp:return hashlib.file_digest(fp,'sha256').hexdigest()
assert digest(orig)=='c114f5909be58048c4ae813ade121f686b6935a726ca5f778428a8d79e8d4e40'
allowed={'grid.bin','grid.json','grid.sh1','grid.od2','grid.od3','grid.lb1','grid.rx1','grid.oc1','grid.pos','grid.rho','grid.transport.json','grid.alpha.json'}
refs=[]
def keys(z):return {n.lower().replace(chr(92),'/') for n in z.namelist()}
with ZipFile(orig) as z:
 names=sorted(n for n in z.namelist() if n.startswith('maps/'))
 assert len(names)==len(set(n.lower() for n in names))
 maps=[n.split('/')[1].split('.')[0] for n in names if n.endswith('.lightscene.json')]
 assert len(maps)==34
 from projects.relighting import sh17
 from contextlib import ExitStack
 stack=ExitStack()
 resources=sh17.Resources(base,stack)
 for m in maps:
  world=None
  ls=json.loads(z.read('maps/'+m+'.lightscene.json'))
  for s in ls['sources']:
   o=s['origin']
   assert o['kind']!='shader' or o.get('shader')
   assert o['kind']!='model' or o.get('model')
   shader=o.get('shader','')
   if not shader and 'surface' in o:
    if world is None:world=sh17.bg.bsp.Bsp(m,resources)
    face=o['surface']
    assert 0<=face<len(world.surfs)
    shader=world.shader_names[world.surfs[face]['shader']]
   role=next((key for key in ('bounceProxy','transmissionProxy','environmentFill') if s.get(key)), 'emitter')
   link='surface material only' if shader and not o.get('shader') else 'authored'
   if len(o)==1:
    assert role!='emitter'
    link='no physical fixture'
   refs.append([m,s['id'],s['emitter']['kind'],o['kind'],shader,o.get('model',''),o.get('surface',o.get('surfaces','')),o.get('entity',''),o.get('effect',''),o.get('fxEntity',''),int(s['channels']['fog']),s.get('fogScale',1),role,link,json.dumps(o,ensure_ascii=False)])
 stack.close()
 print(Counter(r[3] for r in refs))
 assert len(refs)==10566
 with (root/'sources.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.writer(f)
  w.writerow('map id shape origin shader model surface entity effect fxEntity fog fogScale role link originJSON'.split())
  w.writerows(refs)
 for f in base.glob('*.pk3'):
  if f==orig:continue
  with ZipFile(f) as other:
   overlap=set(n.lower() for n in names)&keys(other)
   assert not overlap,(f,overlap)
 for n in names:
  parts=n.split('/')
  assert (len(parts)==2 and n.endswith('.lightscene.json')) or (len(parts)==4 and parts[1] in maps and parts[2]=='lighting' and parts[3] in allowed),n
 if not target.exists():
  import time
  for _ in range(360):
   if shutil.disk_usage(root).free>1280_000_000:break
   time.sleep(5)
  else:raise RuntimeError('Need free space for RC')
  tmp=target.with_suffix('.part')
  assert not tmp.exists()
  with ZipFile(tmp,'x',compression=ZIP_DEFLATED,compresslevel=6) as out:
   for n in names:
    # Copy intact local records from the pinned ZIP without recompression.
    entry=copy.copy(z.getinfo(n))
    z.fp.seek(entry.header_offset)
    head=z.fp.read(30)
    assert head[:4]==b'PK\x03\x04' and not entry.flag_bits&9
    size=sum(struct.unpack_from('<HH',head,26))+entry.compress_size
    entry.header_offset=out.fp.tell()
    out.fp.write(head)
    data=z.fp.read(size)
    assert len(data)==size
    out.fp.write(data)
    out.filelist.append(entry)
    out.NameToInfo[n]=entry
    out.start_dir=out.fp.tell()
    out._didModify=True
  tmp.rename(target)
 with ZipFile(target) as out:
  assert sorted(out.namelist())==names and out.testzip() is None
  assert all((out.getinfo(n).CRC,out.getinfo(n).file_size)==(z.getinfo(n).CRC,z.getinfo(n).file_size) for n in names)
  print(len(names),target.stat().st_size)
(root/'sha256.txt').write_text(digest(target)+'  '+target.name+'\n')
