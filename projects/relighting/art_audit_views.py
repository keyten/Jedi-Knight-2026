"""Small fixed-exposure BSP contact sheets for artist review."""
from .art_audit import *
from .grid_lightmap import attributes,base_image,bilinear
from PIL import Image,ImageDraw
from contextlib import ExitStack
from unittest.mock import patch
from zipfile import ZipFile

def render(m, historical=False):
    W,H=(144,76) if historical else (218,111)
    group=[x for x in rows(OUT/'review.csv') if x['map']==m]
    old=[x for x in rows(OUT/'previous.csv') if x['map']==m]
    doc,_=scene(m)
    files=bg.bsp.archive_view()
    w=bg.bsp.Bsp(m,files)
    g=bg.Geometry(w,reflectance())
    ids,coords=attributes(w,g)
    cache={}
    image=Image.new('RGB',((len(old) if historical else 4)*W,H+20))
    draw=ImageDraw.Draw(image)
    poses=[]
    with ExitStack() as stack:
        archives={p:stack.enter_context(ZipFile(p)) for p in {p for p,_ in files.values()}}
        def read(index,key):
            path,name=index[key]
            return archives[path].read(name)
        stack.enter_context(patch.object(bg.bsp,'read_member',read))
        source=[x for x in old if x['kind']=='source']
        for j,k in enumerate(old if historical else ['hot','fakeSpec','grid','dark']):
            order=[k,'proxy','bright','edge','dark']
            if k=='grid':order=[k,'edge','bright']
            x=k if historical else source[0] if k=='dark' and source else next((x for tag in order for x in group if x['kind']==tag),None)
            if not x:continue
            p=np.fromstring(x['xyz'],sep=' ')
            if x['id'] and (x['kind']=='design' if historical else j<3):
                c=center(next(s for s in doc['sources'] if s['id']==x['id'])['emitter'])
                f=bg.unit(c-p)
                _,t=g.trace(p[None],-f[None])
                p=p-f*min(max(0,t[0]-6),max(0,145-np.linalg.norm(c-p)))
            else:
                a=np.arange(16)*np.pi/8
                v=np.stack((np.cos(a),np.sin(a),np.zeros_like(a)),1)
                _,t=g.trace(np.broadcast_to(p,v.shape),v)
                f=v[np.argmax(np.minimum(t,1200)+np.roll(np.minimum(t,600),1)+np.roll(np.minimum(t,600),-1))]
            r=bg.unit(np.cross(f,[0,0,1] if abs(f[2])<.97 else [0,1,0]))
            up=np.cross(r,f)
            y,z=np.indices((H,W)).reshape(2,-1)
            d=bg.unit((62 if historical else 95)*f+(z-W/2)[:,None]*r+(H/2-y)[:,None]*up)
            hit,dist=g.trace(np.broadcast_to(p,d.shape),d)
            valid=(hit>=0)&~g.sky[hit]&(dist>0)
            h=hit[valid]
            q=p+d[valid]*dist[valid,None]
            n=g.normal[h].astype(float)
            n[bg.dot(n,d[valid])>0]*=-1
            a,b,c=g.tri[h].astype(float).transpose(1,0,2)
            cross=np.cross(b-a,c-a)
            cross/=np.maximum(bg.dot(cross,cross)[:,None],1e-25)
            u=bg.dot(np.cross(q-a,c-a),cross)
            v=bg.dot(np.cross(b-a,q-a),cross)
            uv=np.einsum('ij,ijk->ik',np.column_stack((1-u-v,u,v)),coords[h])[:,2:]
            shader=w.surfs[ids[h]]['shader']
            albedo=np.full_like(q,.22)
            for s in np.unique(shader):
                if s not in cache:cache[s]=base_image(w,s)
                mask=shader==s
                if cache[s] is not None:albedo[mask]=bilinear(cache[s],uv[mask],True)
            rgb=np.zeros_like(d)
            rgb[valid]=albedo*(.19+bg.illuminate(g,doc,{},q+.4*n,n)*.001)
            display=(255*np.power(rgb/(rgb+.7),1/2.2)).astype('u1')
            image.paste(Image.fromarray(display.reshape(H,W,3)),(W*j,20))
            draw.text((W*j,2),m+' '+(x['kind'][0]+' '+x['zone'] if historical else x['kind']+' '+x['id'][:15]))
            poses.append(dict(map=m,column=j+1,index=x['index'],kind=x['kind'],camera=' '.join(map(str,p)),direction=' '.join(map(str,f))))
    image.save(OUT/(m+('-old.jpg' if historical else '.jpg')),quality=90)
    return poses

if __name__=='__main__':
    W,H=218,111
    maps=sorted(json.loads((ROOT/'manifest.json').read_bytes()))
    with ProcessPoolExecutor(3) as pool:
        table(OUT/'poses.csv',[p for group in pool.map(render,maps) for p in group])
    for i in range(0,len(maps),9):
        sheet=Image.new('RGB',(4*W,(H+20)*len(maps[i:i+9])))
        for j,m in enumerate(maps[i:i+9]):sheet.paste(Image.open(OUT/(m+'.jpg')),(0,(H+20)*j))
        sheet.save(OUT/f'sheet{i//9}.jpg',quality=89)
