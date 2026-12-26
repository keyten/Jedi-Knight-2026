"""Fixed camera diffuse-only comparison, without EFX, legacy lightmaps or adaptation."""
import json
from contextlib import ExitStack
from zipfile import ZipFile
import numpy as np
from PIL import Image,ImageDraw
from .rooms4_art import BASE,ROOT,SCAN,bg,reflectance
from .grid_lightmap import attributes,base_image,bilinear

VIEWS={'t3_bounty':[(1,-90),([-9280,-808,64],180),([-3988,1264,104],-18)],
       'yavin2':[(1,0)],'t1_surprise':[(2,-90)],'t1_sour':[(3,210)],
       't3_hevil':[(1,0),(2,225)]}
W,H=272,130


def run(files):
    sheet=Image.new('RGB',(W*2+6,(H+20)*sum(map(len,VIEWS.values()))+20),'#111821')
    draw=ImageDraw.Draw(sheet)
    draw.text((4,3),'A    STATIC / BEFORE')
    draw.text((W+10,3),'B    STATIC / AFTER')
    y=20
    for m,views in VIEWS.items():
        w=bg.bsp.Bsp(m,files)
        g=bg.Geometry(w,reflectance())
        ids,coords=attributes(w,g)
        data=np.load(SCAN/(m+'.npz'))
        cache={}
        scenes=[]
        for folder in (BASE,ROOT):
            scene=json.loads((folder/'maps'/(m+'.lightscene.json')).read_bytes())
            scene['sources']=[s for s in scene['sources'] if 'effect' not in s['origin']]
            for s in scene['sources']:s['channels']['indirect']=s['channels']['direct']
            scenes.append(scene)
        for view,yaw in views:
            origin=data['p'][data['clusters'][view-1]] if isinstance(view,int) else np.array(view)
            draw.text((4,y+2),m+'     /     '+'   '.join(str(int(x)) for x in origin))
            y+=20
            v,u=np.indices((H,W)).reshape(2,-1)
            a=np.radians(yaw)
            d=bg.unit(np.column_stack([np.cos(a)+(u-W/2)/110*np.sin(a),
                                      np.sin(a)-(u-W/2)/110*np.cos(a),(H*.43-v)/110]))
            hit,dist=g.trace(np.broadcast_to(origin,d.shape),d)
            valid=(hit>=0)&~g.sky[hit]&(dist>0)
            h=hit[valid]
            p=origin+d[valid]*dist[valid,None]
            n=g.normal[h].astype(float)
            n[bg.dot(n,d[valid])>0]*=-1
            a,b,c=g.tri[h].astype(float).transpose(1,0,2)
            cross=np.cross(b-a,c-a)
            cross/=np.maximum(bg.dot(cross,cross)[:,None],1e-25)
            u=bg.dot(np.cross(p-a,c-a),cross)
            v=bg.dot(np.cross(b-a,p-a),cross)
            uv=np.einsum('ij,ijk->ik',np.column_stack((1-u-v,u,v)),coords[h])[:,2:]
            shader=w.surfs[ids[h]]['shader']
            albedo=np.full_like(p,.22)
            for k in np.unique(shader):
                if k not in cache:cache[k]=base_image(w,k)
                mask=shader==k
                if cache[k] is not None:albedo[mask]=bilinear(cache[k],uv[mask],True)
            for j,scene in enumerate(scenes):
                rgb=np.zeros_like(d)
                rgb[valid]=albedo*bg.illuminate(g,scene,{},p+.4*n,n)*.001
                display=(255*np.power(rgb/(rgb+.7),1/2.2)).astype('u1')
                sheet.paste(Image.fromarray(display.reshape(H,W,3)),((W+6)*j,y))
            y+=H
        print(m,flush=True)
    sheet.save(ROOT/'direct.png')


if __name__=='__main__':
    with ExitStack() as stack:
        files=bg.bsp.archive_view()
        archives={p:stack.enter_context(ZipFile(p)) for p in {p for p,_ in files.values()}}
        def read(index,key):
            path,name=index[key]
            return archives[path].read(name)
        bg.bsp.read_member=read
        run(files)
