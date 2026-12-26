"""Stock BSP SP-only specular tour in a fresh isolated profile."""
import argparse
from pathlib import Path
import json
from .spec_capture import ROOT, capture

PICKS={'t2_rogue':[23,45,122],'vjun2':[15,16,9],'vjun3':[122,55,76],
       't1_surprise':[68,7,263],'hoth3':[122,95,136],'taspir1':[23,136,45],
       'kor2':[99,110,97],'t1_rail':[17,32,100]}
def route(m):
    views=json.loads((ROOT/m/'survey/index.json').read_bytes())['views']
    ids=PICKS.get(m,[max(1,round(len(views)*x)) for x in (.2,.5,.85)])
    poses=[[i,views[i-1]['pose']] for i in dict.fromkeys(ids)]
    if m=='t3_stamp':
        poses=[[901,[-7628,-48,136,0,8]],[902,[-4836,1088,560,5,10]],[903,[-4836,1088,560,155,9]]]
    return poses

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('mode',choices=['base','art'])
    p.add_argument('label')
    p.add_argument('maps',nargs='*')
    a=p.parse_args()
    names=sorted(f.name.split('.')[0] for f in (ROOT/'lightscene/maps').glob('*.lightscene.json'))
    if not a.label.isalnum() or not set(a.maps)<=set(names):
        p.error('invalid group')
    a.maps=a.maps or names
    a.bin=Path('build/ls-local-isolated2')
    a.install=Path('C:/Program Files (x86)/Steam/steamapps/common/Jedi Academy/GameData')
    a.tour={m:route(m) for m in a.maps}
    a.actor=False
    a.settle=110
    a.suffix='-tour'+a.label
    capture(a,a.mode)
