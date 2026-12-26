"""Match the alcove, shaft, service lights and floor returns to the surveyed geometry."""
from copy import deepcopy
import numpy as np
from .rooms16_views import OUT,BASE,TARGETS,bg
from .rooms16_floor import panels
from .rooms9 import publish
from .rooms10 import prepare

# Four side panels are visible in the glossy pipe bends despite zero direct SH.
CUT=['panel-13069-'+str(i) for i in range(3)]
MATTE={('t3_rift','rift-'+str(i)) for i in (-1930,-550,-700,3300,6000)}
MOVES={('t3_bounty','fixture-'+str(old)+suffix):(old,new)
       for old,new in [(14476,278),(14477,290)] for suffix in ('','-r161','-r162')}

def arc(world,s):
    # Use the BSP quadratic patch itself. The old 8-wide end cap faces into masonry.
    face=MOVES['t3_bounty',s['id']][1]
    f=world.surfs[face]
    assert world.shader_names[f['shader']]==s['origin']['shader'] and (f['pw'],f['ph'])==(3,3)
    a,b,c=world.verts['xyz'][f['fv']+3:f['fv']+6].astype(float)
    curve=lambda t:(1-t)**2*a+2*t*(1-t)*b+t*t*c
    for j in range(3):
        lo,hi=curve(j/3),curve((j+1)/3)
        q=deepcopy(s)
        if j:q['id']+='-r16'+str(j)
        n=bg.unit(np.cross(hi-lo,[0.,1.,0.]))*-1
        assert n[0]<0 and n[2]<0
        q['origin']['surface']=face
        q['emitter'].update(center=((lo+hi)/2+2*n).tolist(),direction=n.tolist(),right=[0,1,0],
                             size=[21,np.linalg.norm(hi-lo)*.97],luminanceNits=9600)
        yield q

def edit(doc):
    m=doc['map']
    if m=='t3_bounty':world=bg.bsp.Bsp(m,bg.bsp.archive_view())
    out=[]
    for s in doc['sources']:
        k=s['id'];e=s['emitter']
        if m=='t2_rancor' and k=='east-9590':
            out.extend(panels(s))
            continue
        if m=='vjun2' and k in CUT:continue
        if m=='t3_rift':
            if (m,k) in MATTE:s['channels']['specular']=False
            # Keep shaft-6864. Its indirect term is the only light at several sites.
        if m=='t3_bounty' and k in ('fixture-14476','fixture-14477'):
            out.extend(arc(world,s))
            continue
        if m=='vjun3' and k in TARGETS[m].split():
            # Only the narrow ends of the grille clear the central brace.
            for i in (-1,1):
                q=deepcopy(s)
                if i>0:q['id']+='-r161'
                q['emitter'].update(center=(e['center']+np.array(e['direction'])*14+i*26*np.array(e['right'])).tolist(),
                                    size=[10,12],luminanceNits=5200)
                out.append(q)
            continue
        out.append(s)
    doc['sources']=out

if __name__=='__main__':publish(BASE,OUT,TARGETS,edit,'rooms16',prepare,{'vjun2':CUT},MATTE,MOVES)
