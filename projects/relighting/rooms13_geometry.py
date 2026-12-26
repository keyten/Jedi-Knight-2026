"""Check the footprints and identify collision-only enclosures."""
import json
from collections import Counter
import numpy as np
from scipy.spatial import ConvexHull
from .rooms13_views import bg,OUT,TARGETS
from .rooms8_audit import Space,samples

def test():
    files=bg.bsp.archive_view()
    changes=json.loads((OUT/'edits.json').read_bytes())
    for m in TARGETS:
        w=bg.bsp.Bsp(m,files)
        lumps=bg.bsp.bsp_lumps(bg.bsp.read_member(files,'maps/'+m+'.bsp'))
        space=Space(lumps,w.shader_cflags)
        brushes=np.frombuffer(lumps[8],'<i4').reshape(-1,3)
        names={b.ctypes.data:w.shader_names[r[2]] for b,r in zip(space.brushes,brushes) if b is not None}
        collisions=Counter()
        dist=[]
        for row in changes:
            if row['map']!=m or not (s:=row['after']):continue
            e=s['emitter']
            hit=set()
            for p in samples(e):
                for planes,v in space.nearby(p,.125):
                    if max(v)<=0:hit.add(names[planes.ctypes.data])
            collisions.update(hit)
            if s.get('bounceProxy') or e['kind']!='rect' or 'surface' not in s['origin']:continue
            v=w.verts[w.surface_triangles(s['origin']['surface'])].reshape(-1)['xyz']
            basis=np.array([e['right'],np.cross(e['direction'],e['right'])])
            hull=ConvexHull((v-e['center'])@basis.T).equations
            q=np.array([[-1,-1],[-1,1],[1,-1],[1,1]])*e['size']/2
            d=(q@hull[:,:2].T+hull[:,2]).max()
            dist.append((round(float(d),3),s['id']))
        assert all(d<=0 for d,key in dist),max(dist)
        assert not set(collisions)-{'textures/system/physics_clip'},collisions

        print(m,collisions,len(dist),max(dist,default=None))
if __name__=='__main__':test()
