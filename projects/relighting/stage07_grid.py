"""Build sparse v2 grids around test poses, never install in a player profile."""
import sys
import json
from pathlib import Path
from .pass2_tour import route

ROOT = Path("build/relighting/stage07")
SOURCE = ROOT.parent/"pass2/review/maps"
SPECIAL = {
    't3_stamp': [[-7628,-48,136,180,-12], [-4836,1088,560,315,-12], [-4836,1088,560,155,9]],
    't3_hevil': [[512,-704,-758,270,0], [512,448,1802,90,0], [512,-1408,-758,90,0]],
    't3_bounty': [[-664,264,516,0,12], [-7328,-200,-248,225,-12]],
}
MAPS = list(SPECIAL)+sorted(set(json.loads((SOURCE.parent/'manifest.json').read_bytes()))-set(SPECIAL))


def poses(m):
    return SPECIAL.get(m) or [p for i,p in route(m)]


if __name__ == '__main__':
    from . import bake_grid as bg
    label = sys.argv[1]
    assert label.isalnum()
    bg.ROOT = SOURCE if label == 'pass2' else ROOT/label/'sources'
    files = bg.bsp.archive_view()
    for m in sys.argv[2:] or MAPS:
        assert m in MAPS
        points = [[x,y,z+dz] for x,y,z,*_ in poses(m) for dz in (0,-24,-48,24)]
        if m=='t3_stamp':
            points.extend([[x,y,560] for x in (-4836,-4780,-4608,-4436,-4380)
                           for y in (960,1024,1088,1120)])
        try:
            bg.generate(m, files, True, pilot_points=points, output=ROOT/label/'maps')
        except ValueError as error:
            print(m, error, flush=True)
