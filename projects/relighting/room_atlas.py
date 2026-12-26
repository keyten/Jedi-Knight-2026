"""Compact cylindrical stock diffuse views with a BSP surface picker for triage."""
from collections import Counter
from .room_scan import *
from .grid_lightmap import base_image

WIDTH,HEIGHT=192,64


def render(m,files):
    data=np.load(ROOT/(m+'.npz'))
    out=ROOT/'atlas'/m
    out.mkdir(exist_ok=True,parents=True)
    pts=data['p'][data['clusters']]
    if not len(pts):return
    w=bg.bsp.Bsp(m,files)
    g=bg.Geometry(w,np.zeros((32,3)))
    ids,coords=attributes(w,g)
    yy,xx=np.indices((HEIGHT,WIDTH))+.5
    yaw=(.5-xx/WIDTH)*2*np.pi
    up=np.radians(78-yy*120/HEIGHT)
    rays=bg.unit(np.stack([np.cos(yaw),np.sin(yaw),np.tan(up)],axis=2).reshape(-1,3))
    cache={}
    pages={}
    for start in range(0,len(pts),12):
        sub=pts[start:start+12]
        d=np.tile(rays,(len(sub),1))
        o=np.repeat(sub,len(rays),axis=0)
        hit,t=g.trace(o,d)
        ok=(hit>=0)&~g.sky[hit]&np.isfinite(t)
        h=hit[ok]
        a,b,c=g.tri[h].astype(float).transpose(1,0,2)
        q=o[ok]+t[ok,None]*d[ok]-a
        n=np.cross(b-a,c-a)
        n/=np.maximum(bg.dot(n,n)[:,None],1e-25)
        u=bg.dot(np.cross(q,c-a),n)
        v=bg.dot(np.cross(b-a,q),n)
        uv=np.einsum('ij,ijk->ik',np.column_stack((1-u-v,u,v)),coords[h])
        surf=w.surfs[ids[h]]
        page=surf['lmnum'][:,0]
        lm=np.full((len(h),3),.32)
        for k in np.unique(page[page>=0]):
            if k not in pages:pages[k]=linear_page(w.pages[k]).astype('f')
            mask=page==k
            lm[mask]=bilinear(pages[k],uv[mask,:2],False)
        shader=surf['shader']
        for k in np.unique(shader):
            if k not in cache:
                img=base_image(w,k)
                cache[k]=img.astype('f') if img is not None else None
            img=cache[k]
            mask=shader==k
            if img is not None:
                lm[mask]*=bilinear(img,uv[mask,2:],True)
            else:
                lm[mask]*=.22
        rgb=np.zeros_like(o)
        rgb[ok]=lm
        rgb[g.sky[hit]]=[.38,.55,.8]
        surface=np.where(ok,ids[hit],-1).reshape(len(sub),HEIGHT,WIDTH)
        for i,pixels in enumerate(rgb.reshape(len(sub),HEIGHT,WIDTH,3),start+1):
            exposure=np.clip(.15/max(.004,np.percentile(pixels@Y,65)),.75,12)
            pixels*=exposure
            display=(255*np.power(pixels/(pixels+.7),1/2.2)).astype('u1')
            Image.fromarray(display).save(out/f'{i}.jpg',quality=88)
            idx=surface[i-start-1]
            np.savez_compressed(out/f'{i}.npz',faces=idx.astype('i4'))
    meta={}
    for i,s in enumerate(w.surfs[:w.world_surface_count]):
        v=w.verts[s['fv']:s['fv']+s['nv']]
        if not len(v):continue
        meta[i]=[w.shader_names[s['shader']],*np.round(np.stack([v['xyz'].min(0),v['xyz'].max(0),v['n'].mean(0)]),3).tolist()]
    (out/'faces.json').write_text(json.dumps(meta,separators=(',',':')))
    print(m,len(pts),flush=True)


if __name__=='__main__':
    import zipfile
    from contextlib import ExitStack
    with ExitStack() as stack:
        files=bg.bsp.archive_view()
        archives={}
        for path in {p for p,_ in files.values()}:
            archives[path]=stack.enter_context(zipfile.ZipFile(path))
        def read(index,key):
            path,name=index[key]
            return archives[path].read(name)
        bg.bsp.read_member=read
        for m in sys.argv[1:] or MAPS:
            render(m,files)
