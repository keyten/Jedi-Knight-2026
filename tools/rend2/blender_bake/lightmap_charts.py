"""RBSP UV coverage and chart isolation, independent of Blender's image editor."""
import json
import struct
from collections import defaultdict
import numpy as np


def charts_from_bsp(data,excluded_models=()):
    lumps=[data[o:o+n] for o,n in [struct.unpack_from('<ii',data,8+i*8) for i in range(18)]]
    vertices=np.frombuffer(lumps[10],'<f4').reshape(-1,20)
    indices=np.frombuffer(lumps[11],'<i4')
    excluded=set()
    for model in excluded_models:
        first,count=struct.unpack_from('<ii',lumps[7],int(model)*40+24)
        excluded.update(range(first,first+count))
    shaders=[lumps[1][p:p+64].split(b'\0')[0].decode('latin1') for p in range(0,len(lumps[1]),72)]
    parent={};records={};edge_owner={}
    def root(a):
        while parent[a]!=a:parent[a]=parent[parent[a]];a=parent[a]
        return a
    def union(a,b):
        a,b=root(a),root(b)
        if a!=b:parent[b]=a
    for sid in range(len(lumps[13])//148):
        if sid in excluded:continue
        p=sid*148;shader,_,kind,fv,nv,fi,ni=struct.unpack_from('<7i',lumps[13],p)
        page,=struct.unpack_from('<i',lumps[13],p+36)
        if page<0 or page>=24 or kind not in (1,2,3):continue
        parent[sid]=sid
        if ni:
            tr=vertices[fv+indices[fi:fi+ni].reshape(-1,3)]
            uv=tr[:,:,5:7].copy();uv[:,:,1]=1-uv[:,:,1]
            triangles=uv
            for xyz,t in zip(tr[:,:,:3],uv):
                for a,b in ((0,1),(1,2),(2,0)):
                    endpoints=sorted((tuple(np.round(xyz[k],3))+tuple(np.round(t[k],6)) for k in (a,b)))
                    key=(page,shader,tuple(endpoints))
                    if key in edge_owner:union(sid,edge_owner[key])
                    else:edge_owner[key]=sid
        else:
            uv=vertices[fv:fv+nv,5:7].copy();uv[:,1]=1-uv[:,1]
            lo,hi=uv.min(axis=0),uv.max(axis=0)
            a=np.array([lo,[hi[0],lo[1]],hi,[lo[0],hi[1]]],np.float32)
            triangles=a[np.array([[0,1,2],[0,2,3]])]
        records[sid]=(page,shader,triangles)
    groups=defaultdict(list)
    for sid,record in records.items():groups[root(sid)].append((sid,*record))
    result=defaultdict(list)
    for values in groups.values():
        page=values[0][1];shader=values[0][2]
        result[page].append(dict(surfaces=[v[0] for v in values],shader=shaders[shader],
            triangles=np.concatenate([v[3] for v in values])))
    return result


def raster_chart(chart,tile,padding=0):
    triangles=chart['triangles']*tile
    lo=np.maximum(np.floor(triangles.min(axis=(0,1))).astype(int)-padding,0)
    hi=np.minimum(np.ceil(triangles.max(axis=(0,1))).astype(int)+padding,tile)
    x0,y0=lo;x1,y1=hi
    mask=np.zeros((max(y1-y0,0),max(x1-x0,0)),bool)
    for a,b,c in triangles:
        low=np.maximum(np.floor(np.minimum.reduce((a,b,c))).astype(int),lo)
        high=np.minimum(np.ceil(np.maximum.reduce((a,b,c))).astype(int),hi)
        if np.any(high<=low):continue
        xs,ys=np.meshgrid(np.arange(low[0],high[0])+.5,np.arange(low[1],high[1])+.5)
        den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
        if abs(den)<1e-9:continue
        wa=((b[1]-c[1])*(xs-c[0])+(c[0]-b[0])*(ys-c[1]))/den
        wb=((c[1]-a[1])*(xs-c[0])+(a[0]-c[0])*(ys-c[1]))/den
        mask[low[1]-y0:high[1]-y0,low[0]-x0:high[0]-x0]|=(wa>=-1e-5)&(wb>=-1e-5)&(wa+wb<=1.00001)
    return (slice(y0,y1),slice(x0,x1)),mask


def fill_chart(rgb,mask):
    """Extend this chart's own pixels; never read a neighbouring chart."""
    if not mask.any():return rgb.copy()
    out=rgb.copy();height,width=mask.shape
    xs=np.broadcast_to(np.arange(width),(height,width))
    left=np.maximum.accumulate(np.where(mask,xs,-width),axis=1)
    right=np.minimum.accumulate(np.where(mask,xs,2*width)[:,::-1],axis=1)[:,::-1]
    nearest=np.where(xs-left<=right-xs,left,right).clip(0,width-1)
    rows=np.arange(height)[:,None]
    out[~mask]=out[rows,nearest][~mask]
    populated=mask.any(axis=1);ys=np.arange(height)
    previous=np.maximum.accumulate(np.where(populated,ys,-height))
    following=np.minimum.accumulate(np.where(populated,ys,2*height)[::-1])[::-1]
    near=np.where(ys-previous<=following-ys,previous,following).clip(0,height-1)
    out[~populated]=out[near[~populated]]
    return out


def merge_uv_fragments(parts,tile):
    """BSP splits a continuous UV island into many surfaces/T-junctions.

    Join their raster-connected coverage before denoising. Packed islands have
    empty texel gutters; those gutters are deliberately not dilated here.
    """
    owner=np.full((tile,tile),-1,np.int32);parent=list(range(len(parts)))
    def root(a):
        while parent[a]!=a:parent[a]=parent[parent[a]];a=parent[a]
        return a
    def union(a,b):
        a,b=root(a),root(b)
        if a!=b:parent[b]=a
    for i,(_,bounds,mask) in enumerate(parts):
        patch=owner[bounds]
        for other in np.unique(patch[mask]):
            if other>=0:union(i,int(other))
        patch[mask]=i
    for a,b in ((owner[:,:-1],owner[:,1:]),(owner[:-1,:],owner[1:,:])):
        valid=(a>=0)&(b>=0)&(a!=b)
        pairs=np.unique(np.stack((a[valid],b[valid]),axis=1),axis=0)
        for x,y in pairs:union(int(x),int(y))
    groups=defaultdict(list)
    for i,part in enumerate(parts):groups[root(i)].append(part)
    result=[]
    for group in groups.values():
        y0=min(b[0].start for _,b,_ in group);y1=max(b[0].stop for _,b,_ in group)
        x0=min(b[1].start for _,b,_ in group);x1=max(b[1].stop for _,b,_ in group)
        mask=np.zeros((y1-y0,x1-x0),bool)
        for _,bounds,part in group:
            mask[bounds[0].start-y0:bounds[0].stop-y0,bounds[1].start-x0:bounds[1].stop-x0]|=part
        result.append(({'shaders':{p[0]['shader'] for p in group}},(slice(y0,y1),slice(x0,x1)),mask))
    return result


def dilate_padding(rgb,mask,steps):
    out=rgb.copy();filled=mask.copy()
    for _ in range(steps):
        pad=np.pad(filled,1);colors=np.pad(out,((1,1),(1,1),(0,0)))
        new=filled.copy()
        for dy,dx in ((0,1),(2,1),(1,0),(1,2)):
            neighbor=pad[dy:dy+mask.shape[0],dx:dx+mask.shape[1]]
            take=~new&neighbor
            out[take]=colors[dy:dy+mask.shape[0],dx:dx+mask.shape[1]][take];new|=take
        filled=new
    return out,filled
