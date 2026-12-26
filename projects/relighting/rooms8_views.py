"""Compare fixed BSP views under the two sets of authored diffuse lights."""
from .rooms8_audit import *
from .grid_lightmap import bilinear,base_image
from PIL import Image,ImageDraw
from contextlib import ExitStack
from zipfile import ZipFile
from unittest.mock import patch

VIEWS={'hoth2':[352,355,107],'hoth3':[9658,9664],'t1_fatal':[109,124,197],'t1_sour':[1297,1303],
       't1_rail':[7837,6882],'kor2':[4779,566],'t2_dpred':[10373,147],'t2_wedge':[99,626,8822],
       't2_rancor':[11375,11377,17841,11437],'t2_rogue':[5004,44,4273],
       't3_hevil':[933,975,439],'t3_byss':[713,156],'t3_rift':[26,8414],
       'taspir1':[236,251],'taspir2':[2766,2771],'vjun1':[4038,311],
       'vjun2':[12421,12430,13095],'vjun3':[8649,8651],'yavin1b':[890]}
W,H=186,104
def camera(m,i,faces,points,g):
    name,lo,hi,n=faces[str(i)]
    c=np.mean([lo,hi],0)
    if m=='t3_rift' and i==26:c=np.array([2338.,6680.,3002.])
    delta=points-c
    dist=np.linalg.norm(delta,axis=1)
    idx=np.argsort(dist)[:384]
    _,t=g.trace(points[idx],bg.unit(-delta[idx]))
    score=abs(dist[idx]-165)+np.maximum(0,dist[idx]-t-10)*10+150*(1-bg.unit(delta[idx])@bg.unit(np.array(n)))
    p=points[idx[np.argmin(score)]]
    if m=='hoth3':p=np.array([5215.5,-800.5,376.])
    if m=='t3_rift' and i==26:p=np.array([2271.5,6751.5,2963.])
    if m=='t1_fatal' and i==124:
        p=np.array([-160.5,223.5,4807.5])
        i=30
        c=np.array([-160.,164.,4768.])
        name='coolant_test_red'
    f=bg.unit(c-p)
    return i,name,p,f

def render(job):
    m,after,targets=job
    faces=json.loads((SCAN/'atlas'/m/'faces.json').read_bytes())
    files=bg.bsp.archive_view()
    w=bg.bsp.Bsp(m,files)
    g=bg.Geometry(w,reflectance())
    ids,coords=attributes(w,g)
    cache={}
    docs=[load(m)]+([load(m,ROOT)] if after else [])
    points=np.load(AUDIT/(m+'.npz'))['p']
    image=Image.new('RGB',(W*len(targets),H*len(docs)+20))
    draw=ImageDraw.Draw(image)
    with ExitStack() as stack:
        archives={p:stack.enter_context(ZipFile(p)) for p in {p for p,_ in files.values()}}
        def read(index,key):
            path,name=index[key]
            return archives[path].read(name)
        stack.enter_context(patch.object(bg.bsp,'read_member',read))
        for j,i in enumerate(targets):
            i,name,p,f=camera(m,i,faces,points,g)
            r=bg.unit(np.cross(f,[0,0,1] if abs(f[2])<.97 else [0,1,0]))
            up=np.cross(r,f)
            y,z=np.indices((H,W)).reshape(2,-1)
            d=bg.unit(91*f+(z-W/2)[:,None]*r+(H/2-y)[:,None]*up)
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
            for level,doc in enumerate(docs):
                rgb=np.zeros_like(d)
                rgb[valid]=albedo*(.20+bg.illuminate(g,doc,{},q+.4*n,n)*.001)
                display=(255*np.power(rgb/(rgb+.7),1/2.2)).astype('u1')
                image.paste(Image.fromarray(display.reshape(H,W,3)),(W*j,20+level*H))
            draw.text((W*j,2),m+' '+str(i)+' '+name.split('/')[-1][:11])
    return image

if __name__=='__main__':
    import sys
    after='--after' in sys.argv
    if '--watch' in sys.argv:
        groups={}
        scenes={m:load(m,ROOT) for m in MAPS}
        for x in rows(ROOT/'watch.csv'):
            m=x['map']
            o=next(s for s in scenes[m]['sources'] if s['id']==x['id'])['origin']
            groups.setdefault(m,[]).append(o['surface'] if 'surface' in o else o['surfaces'][0])
        tiles=[]
        with ProcessPoolExecutor(3) as pool:
            for strip in pool.map(render,[(m,False,targets) for m,targets in groups.items()]):
                tiles.extend(strip.crop((x,0,x+W,strip.height)) for x in range(0,strip.width,W))
        sheet=Image.new('RGB',(W*5,(H+20)*((len(tiles)+4)//5)))
        for j,tile in enumerate(tiles):sheet.paste(tile,((j%5)*W,(j//5)*(H+20)))
        sheet.save(ROOT/'watch.jpg',quality=92)
        sys.exit()
    names=list(VIEWS)
    if after:names=[m for m in names if load(m)!=load(m,ROOT)]
    with ProcessPoolExecutor(3) as pool:
        panels=list(pool.map(render,[(m,after,VIEWS[m]) for m in names]))
    for start in range(0,len(names),8):
        batch=panels[start:start+8]
        sheet=Image.new('RGB',(W*4,sum(im.height for im in batch)))
        y=0
        for img in batch:
            sheet.paste(img,(0,y));y+=img.height
        sheet.save(ROOT/(('compare' if after else 'survey')+str(start//8)+'.jpg'),quality=93)
