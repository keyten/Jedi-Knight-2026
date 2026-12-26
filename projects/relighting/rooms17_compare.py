"""Verify captured hashes and make matched before, pilot and difference sheets."""
import csv, hashlib, json
import numpy as np
from PIL import Image, ImageDraw
from .rooms17_views import OUT, BASE
from .rooms17 import PROFILES


def compare():
    ids = json.loads((OUT/'ids.json').read_bytes())
    rows = []
    picks = []
    for m in ['t1_surprise', *PROFILES]:
        pairs = []
        for label, root in [('survey',BASE),('trial',OUT/'pilot')]:
            home=OUT/label/'home/RoomsNine'
            log=(home/'qconsole.log').read_text(errors='replace')
            data=(root/'maps'/(m+'.lightscene.json')).read_bytes()
            assert 'scene='+hashlib.sha256(data).hexdigest() in log
            assert 'bsp='+json.loads(data)['bspSha256'] in log
            pairs.append([np.asarray(Image.open(home/'screenshots'/f'{m}-{j}.tga').convert('RGB'),dtype=int) for j in range(8)])
        tiles=Image.new('RGB',(3*352,8*220))
        candidates=[]
        for j,(a,b) in enumerate(zip(*pairs)):
            delta=abs(a-b)
            rows.append(dict(map=m,id=ids[m][j],view=j,mean=delta.mean(),max=delta.max(),
                             pct8=100*(delta.max(axis=2)>=8).mean()))
            for col,im in enumerate((a,b,delta*4)):
                tiles.paste(Image.fromarray(im.clip(0,255).astype('uint8')).resize((352,198)),(col*352,j*220+21))
            ImageDraw.Draw(tiles).text((4,j*220+2),f'{m} #{j} {ids[m][j]}    rooms16 / pilot / abs diff x4')
            candidates.append((rows[-1]['pct8'],j))
        tiles.save(OUT/(m+'-pairs.jpg'),quality=94)
        j=max(candidates)[1]
        picks.append(tiles.crop((0,j*220,1056,j*220+220)))
    summary=Image.new('RGB',(1056,len(picks)*220))
    for i,im in enumerate(picks):summary.paste(im,(0,i*220))
    summary.save(OUT/'compare.jpg',quality=95)
    with (OUT/'frames.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)


if __name__=='__main__':compare()
