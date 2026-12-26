from pathlib import Path
import csv,re
from PIL import Image, ImageDraw, ImageStat, ImageChops
r=Path('build/lighting-rc')
a,b=[r/m/'home/base' for m in ['fire_base','fire_test']]
for p in a,b:
 log=(p/'qconsole.log').read_text(errors='replace')
 assert 'COMPLETE_RC' in log
 for m in ['kor1','kor2']:
  assert 'map='+m+' status=ready' in log
  assert re.search(r'File "maps/'+m+r'\.lightscene\.json" found in ".*improv_20_lightscene.pk3"',log)
  if p==b:assert re.search('File "maps/'+m+'.ent" found in ".*zz_rooms19_korriban_fx.pk3"',log)
tags=['kor2-late','kor2-0-face','kor2-1-face','kor2-2-face','kor1-0-back']
sheet=Image.new('RGB',(800,len(tags)*248),(18,21,27))
with (r/'fire.csv').open('w',newline='') as f:
 w=csv.writer(f)
 w.writerow(['view','centerBase','centerFire','wholeRGB_MAE','brightBase','brightFire'])
 for path in sorted((a/'screenshots').glob('kor*.tga')):
  pair=[Image.open(p/'screenshots'/path.name).convert('RGB') for p in [a,b]]
  assert pair[0].size==pair[1].size==(640,360)
  w.writerow([path.stem,*[ImageStat.Stat(im.convert('L').crop((304,260,337,344))).median[0] for im in pair],round(sum(ImageStat.Stat(ImageChops.difference(*pair)).mean)/3,4),*[sum(im.convert('L').histogram()[250:]) for im in pair]])
  if path.stem in tags:
   for j,im in enumerate(pair):
    x=j*400;y=tags.index(path.stem)*248
    ImageDraw.Draw(sheet).text((x+8,y+4),path.stem+' / '+('RC' if not j else 'RC + rooms19'),fill='white')
    sheet.paste(im.resize((399,225)),(x,y+22))
sheet.save(r/'fire.jpg',quality=96,subsampling=0)
