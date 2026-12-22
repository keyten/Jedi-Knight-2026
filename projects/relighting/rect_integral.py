"""Opt-in direct rectangle experiment. No changes to bounce or scene emitters."""
import numpy as np

from . import bake_grid as bg

SETTINGS = dict(version=1, aperture=.20, depth=8, fade=[1.,2.], cutoff=.01,
                bias=.25, bounce="area4", rule="solid-angle-tiles")


def configure(g,meta,layer):
    """Reject mixed offline rules before baking a split, including rectangle OD02."""
    from . import adaptive_reader as cpu
    fingerprint = cpu.sha(cpu.encode(SETTINGS))
    cpu.require(meta["generator"]=="offline-rect-"+fingerprint
                and layer["settings"].get("rectIntegral")==fingerprint)
    g.rect_correction = correction


def omega(x, y, w, h, z):
    """Solid angle of a planar rectangle in its orthonormal frame."""
    def primitive(a,b):
        return np.arctan2(a*b,z*np.sqrt(a*a+b*b+z*z))
    return np.maximum(0,primitive(x+w,y+h)-primitive(x-w,y+h)
                      -primitive(x+w,y-h)+primitive(x-w,y-h))


def tiles(x,y,z,w,h,aperture,depth):
    # Split long and short axes independently. Keep only terminal midpoints.
    i = np.arange(len(z))
    a,b = np.full_like(z,w),np.full_like(z,h)
    for level in range(depth+1):
        near = np.sqrt(z[i]**2+np.maximum(abs(x)-a,0)**2+np.maximum(abs(y)-b,0)**2)
        sx = (2*a > aperture*near) & (level<depth)
        sy = (2*b > aperture*near) & (level<depth)
        stop = ~(sx|sy)
        if stop.any():
            yield tuple(v[stop] for v in (i,x,y,a,b))
        if stop.all():
            break
        a,b = np.where(sx,a/2,a),np.where(sy,b/2,b)
        blocks = []
        for dx in (-1,1):
            for dy in (-1,1):
                keep = ~stop & (sx|(dx<0)) & (sy|(dy<0))
                blocks.append(np.column_stack((i[keep],(x+dx*a*sx)[keep],
                                               (y+dy*b*sy)[keep],a[keep],b[keep])))
        ids,x,y,a,b = np.concatenate(blocks).T
        i = ids.astype(int)


def integrate(g,s,p,method="adaptive",*,cap=True,phase=.5,stats=None,rotate=False):
    """Return nine SH coefficients and six cosine integrals in baker units."""
    e = s["emitter"]
    n,r = np.asarray(e["direction"]),np.asarray(e["right"])
    u = np.cross(n,r)
    w,h = np.asarray(e["size"])/2
    v = np.asarray(p,float)-e["center"]
    x,y,z = -v@r,-v@u,v@n
    near = np.sqrt(z*z+np.maximum(abs(x)-w,0)**2+np.maximum(abs(y)-h,0)**2)
    scale = e["luminanceNits"]*np.maximum(0,1-(near/s["rangeWorld"])**4)**2
    out = np.zeros((len(p),15))
    ids = np.flatnonzero((z>0)&(scale>0))
    total = np.zeros(len(p))
    rays = 0
    if len(ids):
        if method=="adaptive":
            groups = tiles(x[ids],y[ids],z[ids],w,h,SETTINGS["aperture"],SETTINGS["depth"])
        else:
            k = 8 if method=="fraction" else int(method)
            t = 1-2*(np.arange(k)+phase)/k
            i = np.repeat(np.arange(len(ids)),k*k)
            tx,ty = np.tile(t,len(ids)*k),np.tile(np.repeat(t,k),len(ids))
            if rotate:
                if k!=2 or phase!=.5:
                    raise ValueError("rotation test requires centered 2x2")
                tx,ty = (tx-ty)/np.sqrt(2),(tx+ty)/np.sqrt(2)
            groups = [(i,x[ids[i]]+tx*w,y[ids[i]]+ty*h,w/k,h/k)]
        for local,a,b,hw,hh in groups:
            j = ids[local]
            d = a[:,None]*r+b[:,None]*u-z[j,None]*n
            length = np.linalg.norm(d,axis=1)
            direction = bg.unit(d)
            if method=="adaptive":
                weight = omega(a,b,hw,hh,z[j])
            else:
                weight = 4*hw*hh*z[j]/np.maximum(length,SETTINGS["cutoff"])**3
                if cap:
                    weight = np.minimum(weight,np.pi/2)
            weight *= length>SETTINGS["cutoff"]
            total += np.bincount(j,weight,minlength=len(p))
            _,dist = bg.visibility(g,p[j],direction,length-SETTINGS["bias"])
            rays += len(j)
            weight *= dist>=length-SETTINGS["bias"]
            np.add.at(out,j,bg.kernel(direction)*weight[:,None])
    exact = omega(x,y,w,h,np.maximum(z,0))*(z>0)
    if method=="fraction":
        # Normalize a projected-area estimate of the visible fraction.
        out *= np.divide(exact,total,out=np.zeros_like(total),where=total>0)[:,None]
        total = exact
    if stats is not None:
        stats.update(rays=rays,open=total*scale,exact=exact*scale)
    return (out*scale[:,None])[:,:,None]*s["colorY1"]


def blend(s,p):
    e = s["emitter"]
    a,b = SETTINGS["fade"]
    d = np.linalg.norm(p-e["center"],axis=1)/max(e["size"])
    t = np.clip((b-d)/(b-a),0,1)
    return t*t*(3-2*t)


def correction(g,s,p):
    """Change only near-field direct light. Keep distant area4 exactly."""
    f = blend(s,p)
    out = np.zeros((len(p),15,3))
    ids = np.flatnonzero(f>0)
    for start in range(0,len(ids),64):
        j = ids[start:start+64]
        out[j] = f[j,None,None]*(integrate(g,s,p[j])-integrate(g,s,p[j],2))
    return out

