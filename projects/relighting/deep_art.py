"""Hand-selected stock fixtures for the pass after 07. Never touch installed data."""
import json
import math
import numpy as np
from .deep_scan import ROOT,SOURCE
from .export_lightscene import check

EDITED=['t3_stamp','t2_wedge','t3_hevil','vjun3','hoth3']


def unit(v):
    return np.array(v)/np.linalg.norm(v)


def revise(m,polish=False,bounce=False):
    filename=m+'.lightscene.json'
    scene=json.loads((SOURCE/filename).read_bytes())
    faces={f['i']:f for f in json.loads((ROOT/(m+'.json')).read_bytes())}

    def add(i,role,rgb,e,reach,*,glint=False):
        y=np.dot(rgb,[.2126,.7152,.0722])
        scene['sources'].append(dict(id=f'{role}-{i}',emitter=e,rangeWorld=reach,
            origin=dict(kind='manual',surface=i,shader=faces[i]['k']),
            colorY1=(np.array(rgb)/y).tolist(),
            channels=dict(direct=not glint,indirect=not glint,objects=True,
                          specular=True,shadows=not glint,fog=False)))

    def rect(i,role,rgb,center,n,right,size,nits,reach,glint=False):
        add(i,role,rgb,dict(kind='rect',center=list(center),direction=unit(n).tolist(),
            right=unit(right).tolist(),size=size,luminanceNits=nits),reach,glint=glint)

    if m=='t3_stamp':
        # Small cool door lights. The normals of bevelled housings point away
        # from the jamb. Let the outer cone wash the adjacent wall as well.
        doors=set(range(2895,2904))|{2928,2929,2930,2939,2940,2956,2957,2958,2959,
                                    2961,2962,2963,2964,2967,2968,2969,2970,2973,2974,2975}
        # Pairs in the yellow shafts point toward one another across the lift.
        shafts=set(range(2931,2939))|set(range(2944,2956))
        for i in sorted(doors|shafts|{2960}):
            f=faces[i]
            n=unit(f['n'])
            c=np.array(f['c'])+n*10
            if i in shafts:
                rgb=[1,.86,.56]
                axis=n
                cd=350000
                reach=400
            elif i==2960:
                rgb=[1,.86,.61]
                axis=n
                cd=54000
                reach=220
            else:
                rgb=[.78,.89,1]
                axis=unit(n+[0,0,-.78])
                cd=620000 if i not in (2939,2940,2961,2962,2967,2974) else 435000
                reach=420
            if polish:
                if i in (2948,2950,2952,2954): cd=244000
                if i in range(2931,2939): cd=429000
                if i==2897: cd=472000
                if i==2974: cd=145000
            add(i,'lift' if i in shafts else 'lintel',rgb,
                dict(kind='spot',center=c.tolist(),direction=axis.tolist(),radius=9,
                     cosInner=math.cos(math.radians(26)),cosOuter=math.cos(math.radians(52)),
                     falloff='smoothstep',peakCandela=cd),reach)
        rect(6679,'entry-field',[.08,.24,1],[-7632,524,304],[0,-1,0],[1,0,0],
             [316,396],3100,380)
    if m=='t2_wedge':
        # The glow shader is a fake shaft. Put the glint at its neck, not
        # halfway down the beam. The sky already lights receivers adequately.
        for i in range(60,92,2):
            c=np.array(faces[i]['c'])
            offset=np.array(faces[i+1]['c'])-c
            n=unit([offset[0],offset[1],-64])
            rect(i,'tank-neck',[.48,.77,1],c+10*n+[0,0,-9],n,np.cross(n,[0,0,1]),
                 [49,13],26500,320,glint=True)
    if m=='t3_hevil':
        # Only the tall vertical banks of three violet slots in the shafts.
        for i in [*range(922,927),*range(936,941),*range(951,956),*range(957,962)]:
            f=faces[i]
            n=unit(f['n'])
            rect(i,'shaft-slot',[.68,.67,1],np.array(f['c'])+2*n,n,[0,1,0],
                 [24,48],80500 if polish else 47000,250)
    if m=='vjun3':
        for i in range(567,574):
            f=faces[i]
            n=unit(f['n'])
            paired=i in (567,568,572,573)
            size=[50,22] if paired else [44,118] if i==569 else [40,62]
            rect(i,'recess',[.68,.79,1],np.array(f['c'])+3*n,n,
                 [0,1,0] if paired else [1,0,0],size,45000 if paired or i!=569 else 23500,365)
    if m=='hoth3' and not bounce:
        for i in (11178,11179,11180,11190,11193):
            f=faces[i]
            for s in scene['sources']:
                e=s['emitter']
                if (s['origin'].get('shader')==f['k'] and e['kind']=='rect'
                    and math.dist(e['center'],f['c'])<85):
                    e['luminanceNits']*=2.1
    # The return patches represent existing light reflected by the floor.
    # They feed object diffuse only. Never emit a glint or a second bounce.
    if bounce:
        patches={
            'hoth3':[(10287,[3910,-975,6],[348,448],6500,[.70,.84,1]),
                     (10308,[770,846,7],[356,360],7400,[.71,.85,1])],
            'vjun3':[(915,[-9528,1076,1414],[124,218],4300,[1,.24,.21]),
                     (920,[-9528,-1668,1414],[124,218],4300,[1,.24,.21])]}
        for face,c,size,nits,color in patches[m]:
            scene['sources'].append(dict(id=f'floor-return-{face}',origin=dict(kind='manual',surface=face),
                rangeWorld=345,colorY1=(np.array(color)/np.dot(color,[.2126,.7152,.0722])).tolist(),
                channels=dict(direct=True,indirect=False,objects=True,specular=False,shadows=False,fog=False),
                emitter=dict(kind='rect',center=c,direction=[0,0,1],right=[1,0,0],size=size,luminanceNits=nits)))
    check(scene)
    return scene


if __name__=='__main__':
    import sys
    label=sys.argv[1]
    assert label.isalnum()
    dst=ROOT/label/'sources'
    dst.mkdir(parents=True,exist_ok=True)
    for m in sys.argv[2:] or EDITED:
        result=revise(m,polish=label in ('final','floor'),bounce=label=='floor')
        (dst/(m+'.lightscene.json')).write_text(json.dumps(result,sort_keys=True,
            separators=(',',':'),allow_nan=False),encoding='ascii')
