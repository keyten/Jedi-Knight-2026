"""Render the original shortlist with current sources."""
from .art_audit_views import render
from .art_audit import ROOT, OUT, table
from concurrent.futures import ProcessPoolExecutor
from PIL import Image
import json

def render_old(m):
    return render(m, historical=True)

W,H=144,76
if __name__=='__main__':
    maps=sorted(json.loads((ROOT/'manifest.json').read_bytes()))
    with ProcessPoolExecutor(3) as pool:
        table(OUT/'old-poses.csv',[p for group in pool.map(render_old,maps) for p in group])
    for i in range(0,len(maps),10):
        names=maps[i:i+10]
        tiles=[]
        for m in names:
            strip=Image.open(OUT/(m+'-old.jpg'))
            tiles.extend(strip.crop((j,0,j+W,H+20)) for j in range(0,strip.width,W))
        sheet=Image.new('RGB',(6*W,(H+20)*((len(tiles)+5)//6)))
        for j,tile in enumerate(tiles):sheet.paste(tile,((j%6)*W,(H+20)*(j//6)))
        sheet.save(OUT/f'old{i//10}.jpg',quality=89)
