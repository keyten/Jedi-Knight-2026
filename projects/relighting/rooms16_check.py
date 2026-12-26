"""Retrace the full local scene, including a bounce, at fixed SH8 sites."""
import sys,json,csv,hashlib
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from .rooms16_views import OUT,BASE,SH,TARGETS,bg
from .rooms8_audit import escape,attributes,Space
from .rooms9_receivers import ball
from .rooms5_fx import table
from .rooms16_floor import dc
from .rect_quadrature_audit import ri,metrics

def check(m):
    files=bg.bsp.archive_view()
    old,new=[json.loads((path/'maps'/(m+'.lightscene.json')).read_bytes()) for path in (BASE,OUT/'after')]
    row=json.loads((OUT/'after/manifest.json').read_bytes())[m]
    keys=set(row['added']+row['removed']+row['tuned'])
    if m=='t3_rift':keys.add('shaft-6864')
    assert old['environment']==new['environment']
    raw=bg.bsp.read_member(files,'maps/'+m+'.bsp')
    assert bg.sha(raw)==old['bspSha256']==new['bspSha256']
    w=bg.bsp.Bsp(m,files)
    g=bg.Geometry(w,np.fromfile(SH/'interiors/layers/maps'/m/'lighting/grid.rho','<f4').reshape(32,3).astype(float))
    space=Space(bg.bsp.bsp_lumps(raw),w.shader_cflags)
    ids,_=attributes(w,g)
    data=np.load(SH/'field'/(m+'.npz'))
    p=data['p'][np.load(SH/'field/near'/(m+'.npz'))['clear']|(data['group']==5)]
    # Include all nearby field points around edited geometry, restrict sky fills to local shaft for diffuse.
    sel=set()
    for doc in (old,new):
        for s in doc['sources']:
            if s['id'] not in keys or s.get('environmentFill'):continue
            e=s['emitter']
            d=np.linalg.norm(p-e['center'],axis=1)
            sel.update(np.flatnonzero(d<s['rangeWorld']+np.linalg.norm(e['size'])/2))
            sel.update(np.argsort(d)[:48])
    p=p[sorted(sel)]
    results=dict(p=p)
    geometry=[]
    for label,doc in [('before',old),('after',new)]:
        lights=[s for s in doc['sources'] if s['id'] in keys and not s.get('environmentFill')]
        geometry.extend(dict(stage=label,**r) for r in escape(m,lights,g,w,ids,space))
        sh=np.concatenate([bg.bake(g,doc,{},p[i:i+768]) for i in range(0,len(p),768)])
        assert np.isfinite(sh).all()
        results[label]=sh
        high=dc(sh)
        for s in lights:
            e=s['emitter']
            ix=np.flatnonzero(np.linalg.norm(p-e['center'],axis=1)<min(380,s['rangeWorld']+np.linalg.norm(e['size'])/2))
            if len(ix):high[ix]+=metrics(ri.integrate(g,s,p[ix],32))[:,0]-metrics(ri.integrate(g,s,p[ix],2))[:,0]
        results[label+'32']=high
    table(OUT/(m+'-geometry.csv'),geometry)
    np.savez_compressed(OUT/(m+'.npz'),**results)
    a,b=dc(results['before']),dc(results['after'])
    print(m,len(a),np.round([min(b-a),max(b-a),max(b),max(results['after32'])],6),sum((a>=.01)&(b<.01)),[(r['id'],r['solid']) for r in geometry if r['stage']=='after' and r['solid']],flush=True)

def sheet():
    data=[]
    canvas=Image.new('RGB',(1000,935),(21,26,34))
    draw=ImageDraw.Draw(canvas)
    font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',16)
    draw.text((14,9),'Свет на объектах   /   В каждой паре слева rooms15, справа rooms16. Одинаковая экспозиция.',font=font)
    for j,title in enumerate(('Наибольшее изменение','Рядом с источником','На границе тени')):
        draw.text((145+j*280,40),title,font=font,fill='#8edad8')
    for row,m in enumerate(TARGETS):
        f=np.load(OUT/(m+'.npz'))
        p=f['p'];a,b=dc(f['before']),dc(f['after'])
        e=next(s['emitter'] for s in json.loads((BASE/'maps'/(m+'.lightscene.json')).read_bytes())['sources'] if s['id']==TARGETS[m].split()[0])
        distance=np.linalg.norm(p-e['center'],axis=1)
        main=[np.argmax(abs(a-b)),np.argmin(distance),np.argmax(np.where(b<=.015,abs(a-b),-1))]
        y=70+row*171
        draw.text((14,y+55),m,font=font)
        for j,i in enumerate(main):
            for k,label in enumerate(('before','after')):
                x=145+j*280+132*k
                canvas.paste(ball(f[label][i]),(x,y))
                draw.text((x+34,y+130),'%.5f'%[a,b][k][i],font=font)
        for i,q in enumerate(p):data.append(dict(map=m,x=q[0],y=q[1],z=q[2],before=a[i],after=b[i],before32=f['before32'][i],after32=f['after32'][i]))
    table(OUT/'receivers.csv',data)
    canvas.save(OUT/'receivers.png')
if __name__=='__main__':
    for m in sys.argv[1:] or TARGETS:check(m)
    if all((OUT/(m+'.npz')).exists() for m in TARGETS):sheet()
