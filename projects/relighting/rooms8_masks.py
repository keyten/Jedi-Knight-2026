"""Catalog the visible texture and glow/override of each campaign material."""
from .rooms8_audit import *
from .rooms7_materials import GAME
from tools.rend2.stock_lights.extract import shader_definitions
from contextlib import ExitStack
from zipfile import ZipFile
from PIL import Image, ImageDraw
import io,re

def run():
    files=bg.bsp.archive_view()
    defs={}
    with ExitStack() as ctx:
        z={}
        for p in {p for p,_ in files.values()}:z[p]=ctx.enter_context(ZipFile(p))
        def read(key):
            p,name=files[key]
            return z[p].read(name)
        for key in sorted(files):
            if not key.endswith('.shader'):continue
            try:
                for k,v in shader_definitions(read(key).decode('latin1')):defs[k]=v['text'].lower()
            except ValueError:continue
        for path in sorted(GAME.glob('*.pk3'),key=lambda p:p.name.upper()):
            pak=ctx.enter_context(ZipFile(path))
            z[path]=pak
            for f in pak.namelist():
                if f.lower().endswith(('.png','.jpg','.tga')):files[f.lower()]=(path,f)
        names={x['shader']:x['override'] for x in rows(BASE/'coverage.csv')}
        index=[]
        for i,k in enumerate(sorted(names)):
            if i%80==0:sheet=Image.new('RGB',(1000,8*82),'#151922');draw=ImageDraw.Draw(sheet)
            x=i%10*100;y=i%80//10*82
            text=re.sub(r'//[^\n]*','',defs.get(k,''))
            paths=re.findall(r'\b(?:map|clampmap)\s+"?((?:textures|models)/[^\s"}]+)',text)
            glow=[p for p in paths if 'glow' in p or 'glw' in p]
            used=[]
            for j,opts in enumerate(([k]+paths,[names[k]]+glow+paths[::-1])):
                for name in opts:
                    stem=re.sub(r'\.(jpg|png|tga)$','',name)
                    key=next((stem+ext for ext in ('.tga','.jpg','.png') if stem+ext in files),None)
                    if key and key not in used:
                        im=Image.open(io.BytesIO(read(key))).convert('RGB')
                        im.thumbnail((49,52))
                        sheet.paste(im,(x+j*50,y));used.append(key);break
            draw.text((x,y+52),str(i)+' '+k.split('/')[-1][:11])
            draw.text((x,y+65),k.split('/')[-2][:14],fill='#86bfd8')
            index.append(dict(index=i,shader=k,images=' '.join(used)))
            if i%80==79 or i==len(names)-1:sheet.save(ROOT/f'masks{i//80}.jpg',quality=94)
        table(ROOT/'mask-index.csv',index)
if __name__=='__main__':run()
