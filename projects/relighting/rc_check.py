from pathlib import Path
import re,hashlib,csv,json,zipfile
from PIL import Image,ImageDraw,ImageStat
r=Path('build/lighting-rc')
p=r/'campaign/home/base'
log=(p/'qconsole.log').read_text(errors='replace')
out=[]
def check(name,part,z):
 sc=z.read('maps/'+name+'.lightscene.json')
 sha=hashlib.sha256(sc).hexdigest()
 s=json.loads(sc)
 im=Image.open(p/'screenshots'/(name+'.tga')).convert('RGB')
 ready=f'LightScene mode=2 map={name} status=ready' in part and 'active=yes' in part
 n=re.search('reason=experimental valid=(\\d+)',part)
 ar=re.search('GridRefine ready nodes=(\\d+)',part)
 od=re.search('ObjectDirect split loaded: source .*? (\\d+) nodes, OD02',part)
 filepaths=sum(1 for line in part.splitlines() if 'found in' in line and 'improv_20_lightscene.pk3' in line)
 ok=bool(ready and n and ar and od and filepaths>=2 and 'scene='+sha in part and 'bsp='+s['bspSha256'] in part)
 row=dict(map=name,ok=ok,scene=ready,hash='scene='+sha in part,bsp='bsp='+s['bspSha256'] in part,files=filepaths,sources=len(s['sources']),nodes=int(n[1]) if n else 0,refined=int(ar[1]) if ar else 0,OD02=int(od[1]) if od else 0,mean=round(ImageStat.Stat(im.convert('L')).mean[0],2))
 inactive=sum(not s0['channels']['specular'] and not (s0['channels']['fog'] and s0.get('fogScale',1)>0) for s0 in s['sources'])
 local=re.findall(r'Local (\w+) total=(\d+) eligible=(\d+) submitted=(\d+) culled=(\d+) dropped=(\d+) unsupported=(\d+)',part)[-4:]
 row['inactiveByChannels']=inactive
 row['localUnsupported']=sum(int(x[6]) for x in local)
 row['localDropped']=sum(int(x[5]) for x in local)
 row['localSubmitted']=sum(int(x[3]) for x in local)
 row['fogOwner']=re.findall(r'Static fog owner=(.*?) configuredGridScale=',part)[-1]
 row['ok']=ok and int(n[1])+int(ar[1])==int(od[1]) and len(local)==4 and inactive==row['localUnsupported']
 if not row['ok']:print(row)
 out.append(row)
 return im
with zipfile.ZipFile(r/'improv_20_lightscene.pk3') as z:
 for i,part in enumerate(log.split(' START_RC_')[1:]):
  name=part.splitlines()[0].strip()
  if 'END_RC_'+name not in part:break
  im=check(name,part,z)
  if i%12==0:sheet=Image.new('RGB',(960,804),(18,21,27))
  x=i%3*320;y=i%12//3*201
  ImageDraw.Draw(sheet).text((x+5,y+3),name,fill='white')
  sheet.paste(im.resize((319,180)),(x,y+20))
  sheet.save(r/f'campaign-{1+i//12}.jpg',quality=92)
if out:
 with (r/'campaign.csv').open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=out[0])
  w.writeheader()
  w.writerows(out)
print(len(out),sum(row['ok'] for row in out),{k:sum(row[k] for row in out) for k in ('sources','nodes','refined','OD02')})
assert 'COMPLETE_RC' in log and len(out)==len(set(row['map'] for row in out))==34 and all(row['ok'] for row in out)
