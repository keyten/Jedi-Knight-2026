"""Analyse matched opaque linear buffers and display captures, without adding LDR."""
from pathlib import Path
import sys
import numpy as np
from PIL import Image

def read(home, key):
    raw, = (home/'ltc').glob(f'{key}-*.rgba')
    w,h = map(int,raw.stem.split('-')[1].split('x'))
    rgb = np.fromfile(raw,'<f4').reshape(h,w,4)[::-1,:,:3]
    assert np.isfinite(rgb).all()
    y = rgb @ np.array([.2126,.7152,.0722])
    final = np.array(Image.open(home/'screenshots'/f'b{key}.tga').convert('RGB'),float)
    header,*rows = (home/'ltc'/f'{key}.txt').read_text().splitlines()
    ids = {r.split(' ',5)[5] for r in rows if int(r.split()[2])}
    assert len(ids) == int(header.split('selected=')[1].split()[0])
    return y,final,ids

def analyse(home,i):
    pairs = [[read(home,i*1000+j*10+n) for n in range(2)] for j in range(9)]
    aa,ab = pairs[:2]
    print(i,'AA',*[round(np.abs(a-b).mean(),7) for a,b in zip(aa[0][:2],ab[0][:2])],
          len(aa[0][2]-ab[0][2]))
    prev = None
    for j,((a,l,ids),(b,m,full)) in enumerate(pairs):
        diff = np.abs(l-m).max(2)
        residual = l-m
        print(j,len(ids),len(full),len(ids-full),
              *[round(x,6) for x in (b.mean(),np.maximum(b-a,0).sum()/max(b.sum(),1e-12),
                                      np.abs(b-a).mean(),diff.mean(),diff.max())],
              (diff>=8).sum(),len(prev[0]-ids) if prev else 0,
              (np.abs(prev[1]-residual).max(2)>=8).sum() if prev else 0)
        prev = ids,residual

def matched(labels):
    """Compare independent runs at equal fixed ticks (reference last)."""
    for i in range(1,6):
        groups = []
        for label in labels:
            h = Path('build/ltc07d',label,'home/OpenJK')
            bias = int(label == labels[-1])
            rows = [read(h,i*1000+j*10+bias) for j in range(9)]
            groups.append(rows)
        for label,rows in zip(labels[:-1],groups[:-1]):
            changes = []
            prev = None
            for (y,l,ids),(z,m,full) in zip(rows,groups[-1]):
                diff = np.abs(l-m).max(2)
                residual = l-m
                changes.append([np.maximum(z-y,0).sum()/max(z.sum(),1.e-10)*100,
                                np.abs(z-y).mean(),diff.mean(),diff.max(),(diff>=8).sum(),
                                len(prev[0]-ids) if prev else 0,
                                (np.abs(prev[1]-residual).max(2)>=8).sum() if prev else 0])
                prev = ids,residual
            print(label,i,'max',*np.max(changes,0).round(7),'total',
                  *np.sum(changes,0).round(7),'return',len(rows[0][2]-rows[-1][2]))

def gallery(labels, output):
    """Make a diagnostic contact sheet from linear luminance and displayed RGB."""
    from PIL import ImageDraw
    sheet = Image.new('RGB',(3*320,2*400),(22,24,30))
    draw = ImageDraw.Draw(sheet)
    for row,(key,name) in enumerate([(3060,'taspir1   x +64'),(4030,'t2_rogue   yaw +30')]):
        for col,label in enumerate(labels):
            h = Path('build/ltc07d',label,'home/OpenJK')
            y,ldr,_ = read(h,key+int(col==2))
            # One fixed scale across all three columns, black -16 EV, white 0 EV.
            log_y = np.clip((np.log2(np.maximum(y,2.**-16))+16)*255/16,0,255)
            left,top = col*320,row*400
            title = ('64 legacy','64 receivers','256 requested')[col]
            draw.text((left+6,top+3),name+'   /   '+title,fill='white')
            sheet.paste(Image.fromarray(log_y.astype('uint8')), (left,top+20))
            draw.text((left+6,top+203),'RGB8   /   '+title,fill='white')
            sheet.paste(Image.fromarray(ldr.astype('uint8')), (left,top+220))
    sheet.save(output)

def verify(labels):
    """Exact A/A plus the per-view rank and global budget invariants."""
    import hashlib
    from ltc_budget import POSES
    for i,m in enumerate(POSES,1):
        scene = Path('build/relighting/rooms4/maps',m+'.lightscene.json')
        sha = hashlib.sha256(scene.read_bytes()).hexdigest()
        for j in range(9):
            key = i*1000+j*10
            ref = None
            for label in labels:
                home = Path('build/ltc07d',label,'home/OpenJK')
                data = read(home,key)
                if ref is not None:
                    assert np.array_equal(ref[0],data[0]) and np.array_equal(ref[1],data[1])
                    assert ref[2] == data[2]
                ref = data
                header,*lines = (home/'ltc'/f'{key}.txt').read_text().splitlines()
                assert header.startswith(sha)
                stats = dict(kv.split('=') for kv in header.split()[1:])
                assert len(data[2]) <= int(stats['budget']) <= min(64,256-int(stats['occupied']))
                for v in range(int(stats['views'])):
                    rows = [line.split(' ',5) for line in lines if line.startswith(str(v)+' ')]
                    ranked = [r for r in rows if int(r[1])]
                    assert [int(r[1]) for r in ranked] == list(range(1,len(ranked)+1))
                    assert all(float(a[3]) >= float(b[3]) for a,b in zip(ranked,ranked[1:]))
                    assert len(set(r[5] for r in rows)) == len(rows)
                    assert sorted(int(r[2]) for r in rows if int(r[2])) == list(range(1,len(data[2])+1))
        print(m,sha,'ok')

def pulse(label):
    """Replay the first transition frame from settled, unbiased mode 1 ranks."""
    root = Path('build/ltc07d',label,'home/OpenJK/ltc')
    for i in range(1,6):
        last = {}
        changes = held = 0
        for j in range(9):
            header,*lines = (root/f'{i}0{j}0.txt').read_text().splitlines()
            stats = dict(kv.split('=') for kv in header.split()[1:])
            assert stats['mode'] == '1'
            k = int(stats['budget'])
            groups = [[r.split(' ',5) for r in lines if r.startswith(str(v)+' ') and int(r.split()[1])]
                      for v in range(int(stats['views']))]
            def replay(weight):
                merged = {}
                for v,rows in enumerate(groups):
                    scores = sorted((-float(r[3])*(weight if r[5] in last.get(v,set()) else 1),r[5])
                                    for r in rows)
                    for rank,(score,name) in enumerate(scores[:k]):
                        merged[name] = min(merged.get(name,(k,0)),(rank,score))
                return set(sorted(merged,key=lambda n:(merged[n],n))[:k])
            plain = replay(1)
            assert plain == {r.split(' ',5)[5] for r in lines if int(r.split()[2])}
            if j:
                changes += len(prev-plain)
                held += len(prev-replay(1.08))
            prev = plain
            last = {v:{r[5] for r in rows[:k]} for v,rows in enumerate(groups)}
        print(i,changes,held)

if __name__ == '__main__':
    if sys.argv[1] == 'matched':
        matched(sys.argv[2:])
    elif sys.argv[1] == 'verify':
        verify(sys.argv[2:])
    elif sys.argv[1] == 'pulse':
        pulse(sys.argv[2])
    elif sys.argv[1] == 'gallery':
        gallery(sys.argv[2:5],sys.argv[5])
    else:
        for i in range(1,int(sys.argv[2])+1):
            analyse(Path('build/ltc07d',sys.argv[1],'home/OpenJK'),i)
