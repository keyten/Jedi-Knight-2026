"""Inventory SP beam candidates from stock RBSP faces and referenced MD3s."""
from pathlib import Path
import csv, json, re, struct, zipfile
from collections import defaultdict, Counter

OUT = Path('build/air7')
BASE = Path('build/campaign19/sp/install/base')
PK3 = [BASE / f'assets{i}.pk3' for i in range(4)]
KEY = re.compile(r'dust|gradient|beam|shaft|cone|ray[s_0-9]|volum|godray|flare|halo|lightglow|fog|mist|spotlight|lightshaft|minelamp|lightstream|lightcolumn')
def getstr(buf):
    return buf.split(b'\0')[0].decode('latin1').lower().replace('\\','/')

def audit():
    OUT.mkdir(exist_ok=True,parents=True)
    with zipfile.ZipFile('build/lighting-rc/improv_20_lightscene.pk3') as rc:
        maps=sorted(Path(k).name.split('.')[0] for k in rc.namelist() if k.endswith('.lightscene.json'))
    assert len(maps)==34
    files={}
    for path in PK3:
        a=zipfile.ZipFile(path)
        for k in a.namelist():
            files[k.lower()]=(a,k)
    def read(name):
        a,k=files[name]
        return a.read(k)
    shaders={}
    for k in sorted(files):
        if not k.startswith('shaders/') or not k.endswith('.shader'):continue
        t=re.sub(r'/\*.*?\*/|//[^\n]*','',read(k).decode('latin1').lower().replace('\r','\n'),flags=re.S)
        for match in re.finditer(r'([^\s{}]+)\s*\{((?:[^{}]|\{[^{}]*\})*)\}',t):
            shaders[match[1]]=(k,match[2])
    faces=defaultdict(list)
    totals=Counter()
    missing=set()
    for m in maps:
        raw=read('maps/'+m+'.bsp')
        assert raw[:4]==b'RBSP'
        def lump(i):
            start,size=struct.unpack_from('<ii',raw,8+8*i)
            return memoryview(raw)[start:start+size]
        names=[getstr(bytes(lump(1)[i:i+64])) for i in range(0,len(lump(1)),72)]
        surf=lump(13)
        assert len(surf)%148==0
        totals[m]=len(surf)//148
        for i in range(totals[m]):
            idx=struct.unpack_from('<i',surf,i*148)[0]
            faces[names[idx],m,'bsp'].append(i)
        for i,ent in enumerate(re.findall(rb'\{([^{}]*)\}',bytes(lump(0)))):
            for model in set(re.findall(r'"(models/[^"]+\.md3)"',ent.decode('latin1').lower().replace('\\','/'))):
                if model not in files:
                    missing.add(model)
                    continue
                buf=read(model)
                if buf[:4]!=b'IDP3':continue
                pos=struct.unpack_from('<i',buf,100)[0]
                for j in range(struct.unpack_from('<i',buf,84)[0]):
                    ns,_,_,_,s,_,_,end=struct.unpack_from('<8i',buf,pos+76)
                    for h in range(ns):
                        start=pos+s+h*68
                        name=re.sub(r'\.(jpg|tga|png)$','',getstr(buf[start:start+64]))
                        faces[name,m,model].append(f'{i}:{j}')
                    pos+=end
    counts=Counter()
    for (name,m,model),ids in faces.items():counts[name]+=len(ids)
    candidates={}
    for name,n in sorted(counts.items()):
        k,body=shaders.get(name,('',''))
        textures=re.findall(r'\b(?:map|clampmap|animmap)\s+([^\n{}]*)',body)
        if KEY.search(' '.join([name]+textures)) or ('blendfunc' in body and ('q3map_nolightmap' in body or 'surfaceparm trans' in body)):
            candidates[name]=dict(count=n,file=k,textures=textures,shader=' '.join(body.split()))
    (OUT/'candidates.json').write_text(json.dumps(candidates,indent=1))
    (OUT/'faces.json').write_text(json.dumps([[name,m,model,ids] for (name,m,model),ids in sorted(faces.items()) if name in candidates]))
    print(len(maps),sum(totals.values()),len(counts),len(candidates),len(missing))
    print('Missing MD3',sorted(missing))
    inventory(candidates,faces,totals)
    geometry(read,faces)
    for a in {a for a,_ in files.values()}:
        a.close()


def geometry(read,faces):
    """Export exact BSP coordinates and UVs. Submodel coordinates need an entity transform."""
    dest=Path('projects/relighting/lightscene')
    rows=list(csv.DictReader((dest/'air-materials.csv').open(encoding='utf8')))
    with (OUT/'surfaces.jsonl').open('w',encoding='utf8') as out:
        for m in sorted({r['map'] for r in rows}):
            raw=read('maps/'+m+'.bsp')
            def lump(i):
                start,size=struct.unpack_from('<ii',raw,8+8*i)
                return memoryview(raw)[start:start+size]
            models,verts,indexes,surfs=map(lump,(7,10,11,13))
            owner={}
            for j in range(0,len(models),40):
                start,n=struct.unpack_from('<ii',models,j+24)
                for i in range(start,start+n):owner[i]=j//40
            for row in rows:
                if row['map']!=m or row['source']!='bsp':continue
                name=row['shader']
                for i in faces[name,m,'bsp']:
                    kind,v,n,f,count=struct.unpack_from('<5i',surfs,i*148+8)
                    pts=[struct.unpack_from('<5f',verts,80*j) for j in range(v,v+n)]
                    idx=struct.unpack_from(f'<{count}i',indexes,f*4)
                    assert all(0<=x<n for x in idx)
                    item=dict(map=m,surface=i,model=owner[i],shader=name,kind=kind,
                              xyzst=pts,indices=idx)
                    if kind==2:
                        item['patchSize']=struct.unpack_from('<2i',surfs,148*i+140)
                        assert item['patchSize'][0]*item['patchSize'][1]==n
                    out.write(json.dumps(item,separators=(',',':'))+'\n')


def inventory(candidates,faces,totals):
    """Keep raw evidence separate from the manually curated material shortlist."""
    dest=Path('projects/relighting/lightscene')
    counts={m:Counter() for m in totals}
    with (dest/'air-materials.csv').open('w',newline='',encoding='utf8') as out:
        w=csv.writer(out,lineterminator='\n')
        w.writerow(['map','group','shader','definition','texture','source','count','surface_or_entity:surface'])
        for (name,m,model),ids in sorted(faces.items(),key=lambda kv:(kv[0][1],kv[0][0],kv[0][2])):
            if name not in candidates:continue
            d=candidates[name]
            tex=d['textures']
            if name=='textures/common/dark_dust':group='dark_dust'
            elif 'textures/common/gradient' in tex:group='gradient'
            elif name in ('models/map_objects/imp_mine/minelamp_on','models/map_objects/wedge/minelamp_on2'):
                group='cone_bsp' if model=='bsp' else 'cone_md3'
            elif name in ('textures/common/dust_animated','textures/common/gradient2','textures/common/neon_blue','textures/common/neon_purple'):
                group='review'
            else:continue
            counts[m][group]+=len(ids)
            w.writerow([m,group,name,d['file'],' '.join(tex),model,len(ids),' '.join(map(str,ids))])
    keys=['dark_dust','gradient','cone_bsp','cone_md3','review']
    with (dest/'air-campaign.csv').open('w',newline='',encoding='utf8') as out:
        w=csv.writer(out,lineterminator='\n')
        w.writerow(['map','bsp_surfaces']+keys)
        for m,c in sorted(counts.items()):w.writerow([m,totals[m]]+[c[k] for k in keys])
    for k in keys:print(k,sum(c[k] for c in counts.values()),sum(c[k]>0 for c in counts.values()))

if __name__=='__main__':
    audit()
