"""Count translucent intersections on the actual vjun2 transport rays without changing any result."""
import argparse
from collections import Counter
from contextlib import ExitStack
import copy
import csv
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np

from projects.relighting.sh17 import Resources, ag, bg, cpu


def audit(root, measured, base):
    key = "vjun2"
    with ExitStack() as stack:
        files = Resources(base,stack)
        manifest = ag.verify(root,files)
        scene = ag.Scene(key,root,measured/"opaque/maps",files,None,manifest)
        w = copy.copy(scene.g.world)
        w.shader_sflags = [f if c & bg.bsp.CONTENTS_TRANSLUCENT and not f & bg.bsp.SURF_SKY else 0x200000
                           for f,c in zip(w.shader_sflags,w.shader_cflags)]
        w.shader_cflags = [0]*len(w.shader_cflags)
        extra = bg.Geometry(w,np.ones((32,3)))
        shaders = np.empty(len(extra.tri),object)
        for lo,hi,name in extra.faces.values():
            shaders[lo:hi] = name
        with (measured/"opaque.csv").open() as f:
            rows = list(csv.DictReader(f))
        points = np.array([[float(row[k]) for k in "xyz"] for row in rows])
        original = bg.visibility
        stats = Counter()
        crossings = Counter()
        clear = Counter()

        def count(g,p,d,end=np.inf):
            hit, stop = original(g,p,d,end)
            ids,t = extra.trace(p,d)
            before = (ids>=0) & (t<stop) & (t<end)
            finite = np.isfinite(end)
            exposed = np.where(finite,stop>=end,(hit<0) | g.sky[hit])
            stats["rays"] += len(ids)
            crossings.update(shaders[ids[before]])
            clear.update(shaders[ids[before & exposed]])
            return hit,stop

        with patch.object(bg,"visibility",count):
            dc = scene.trace(points)[:,0:3]@ag.Y*.2820947918
        np.testing.assert_allclose(dc,[float(row["DC"]) for row in rows],rtol=1e-9)
        cpu.require(stats["rays"]==json.loads((measured/"opaque.json").read_bytes())["segments"])
        print(json.dumps(dict(stats=stats,crossings=crossings,clear=clear),indent=2))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("root","measured","base"):
        parser.add_argument(k,type=Path)
    args = parser.parse_args()
    audit(args.root,args.measured,args.base)
