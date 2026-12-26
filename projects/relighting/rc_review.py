from pathlib import Path
import re, statistics, csv
from PIL import Image,ImageDraw,ImageChops,ImageStat
root=Path('build/lighting-rc')
p=root/'fog_lighting/home/base'
log=(p/'qconsole.log').read_text(errors='replace')
out=[]
maps=re.findall(r'START_RC_(\w+)',log)
maps+=[name for name in ('force-t3_stamp','force-kor2','force-vjun3') if (p/'screenshots'/(name+'-repeat.tga')).exists()]
sheet=Image.new('RGB',(4*292,190*len(maps)),(18,21,27))
for j,m in enumerate(maps):
 if (p/'screenshots'/('retry-'+m+'-repeat.tga')).exists():m='retry-'+m
 def frame(label):return Image.open(p/'screenshots'/(m+'-'+label+'.tga')).convert('RGB')
 def delta(a,b):return round(statistics.mean(ImageStat.Stat(ImageChops.difference(frame(a),frame(b))).mean),4)
 if not (p/'screenshots'/(m+'-repeat.tga')).exists():continue
 row=dict(map=m,lit=delta('base','author'),aa=delta('author','repeat'),local=delta('base4','author4'),sun=delta('base3','author3'),baseline=delta('base5','author5'))
 for i,label in enumerate(('base','author','base4','author4')):
  x=i*292;y=j*190
  if label.endswith('4') and 'Fog upload: no current froxel light list' in log.split(f'RC_{m}_{label[:-1]}\n')[-1].split('Wrote screenshots/')[0]:
   ImageDraw.Draw(sheet).text((x+8,y+91),'No active froxel list',fill='gray')
   continue
  pic=frame(label)
  if label.endswith('4'):pic=pic.point(lambda x: min(255,8*x))
  sheet.paste(pic.resize((290,163)),(x,y+22))
  ImageDraw.Draw(sheet).text((x+5,y+3),m+' / '+label+(' x8' if label.endswith('4') else ''),fill='white')
 for label in ('base','author'):
  block=log.split(f'RC_{m}_{label}\n')[-1].split('screenshot')[0].split('TIMER_')[0]
  mo=re.search('Static fog owner=(.*?) configuredGridScale=([^ ]+)',block)
  row[label+'_owner']=mo[1] if mo else 'unknown'
  blockers=re.search(r'Fog blockers=([^\n]+)',block)
  row[label+'_blockers']=blockers[1] if blockers else ''
  for shape in ('rect','spot','tube','point'):
   found=re.search('Fog upload frame=\\d+ '+shape+' .*?records=(\\d+)',block)
   row[label+'_'+shape]=found[1] if found else ''
  tt=log.split(f'TIMER_{m}_{label}\n')[-1].split('TIMER_END')[0]
  for key,pat in [('lists','Froxel fog light lists'),('inject','Froxel fog inject'),('integrate','Froxel fog integrate'),('composite','Froxel fog composite'),('main','Main View [0-9]+')]:
   nums=[float(f) for f in re.findall(pat+r': ([0-9.]+)ms',tt)]
   row[label+'_'+key]=round(statistics.median(nums),4) if nums else ''
   row[label+'_'+key+'_n']=len(nums)
 print(row)
 out.append(row)
if out:
 sheet.save(root/'fog.jpg',quality=94)
 with (root/'fog.csv').open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=out[0])
  w.writeheader()
  w.writerows(out)

# Compact visual comparison of the two stable views with the largest effect.
result=Image.new('RGB',(980,602),(19,23,29))
for j,key in enumerate(('hoth2','taspir1')):
 for i,label in enumerate(('base','author')):
  tag='retry-'+key if (p/'screenshots'/('retry-'+key+'-repeat.tga')).exists() else key
  src=Image.open(p/'screenshots'/(tag+'-'+label+'.tga')).convert('RGB')
  x,y=i*490,j*301
  ImageDraw.Draw(result).text((x+9,y+5),key+'   /   '+('BSP + material emitters' if not i else 'LightScene'),fill='white')
  result.paste(src.resize((488,275)),(x,y+23))
result.save(root/'fog-compare.jpg',quality=96,subsampling=0)
