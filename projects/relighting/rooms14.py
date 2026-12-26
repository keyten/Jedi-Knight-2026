"""Common Academy stone returns. Retain the two private sets unchanged."""
from copy import deepcopy
from .rooms9 import publish,tint
from .rooms10 import prepare
from .rooms14_views import BASE,OUT,MAPS

def edit(doc):
    by={s['id']:s for s in doc['sources']}
    def stone(key,c,n,size,nits,rgb):
        s=by['return-'+key]
        assert s['bounceProxy'] and not s['channels']['specular']
        s['emitter'].update(center=c,direction=n,size=size,luminanceNits=nits)
        tint(s,rgb)
        return s
    # Four adjoining tiles keep the near-field 2x2 emitter samples local.
    slab=stone('dais',[-1588,-1416,724],[0,0,1],[120,184],390,[1,.88,.64])
    for i in range(1,4):
        tile=deepcopy(slab)
        tile['id']+='-r14'+str(i)
        tile['emitter']['center'][0]+=i*120
        doc['sources'].append(tile)
    stone('high-north',[-1408,292,1512],[0,-1,0],[510,864],4200,[1,.94,.74])
    stone('high-south',[-1408,-1532,1760],[0,1,0],[510,460],10800,[.87,.96,1])

if __name__=='__main__':publish(BASE,OUT,MAPS,edit,'rooms14',prepare)
