"""Industrial interiors, imperial galleries and ice tunnels."""
from . import rooms2

BASE=rooms2.BASE
SOURCE=rooms2.ROOT/'review/maps'
ROOT=BASE.parent/'rooms3'
VIEWS={
    'taspir1':[(1,-50),(2,10),(3,45),(4,-70),(5,-52),(8,-52)],
    'taspir2':[(2,-90),(4,0),(5,90),(6,180),(9,110),(10,90)],
    'vjun1':[(4,-65),(5,-30),(6,0),(8,105),(9,110),(11,0)],
    't2_dpred':[(4,80),(5,-80),(7,35),(8,90),(10,145),(11,100),(12,90)],
    'hoth3':[(3,65),(4,-94),(7,65),(8,62),(9,0),(11,33),(12,214)]
}

def series(m):
    return rooms2.series(m,VIEWS)

if __name__=='__main__':
    rooms2.run(ROOT,SOURCE,VIEWS,series)
