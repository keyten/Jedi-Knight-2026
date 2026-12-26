"""Independent higher sample count check for the two 05c pilots."""
from functools import partial
from unittest.mock import patch
import json

import numpy as np

from .grid_lightmap import bg, transfer, Y, OUT, POINTS


def check(name, files):
    world = bg.bsp.Bsp(name, files)
    scene = json.loads((bg.ROOT/(name+".lightscene.json")).read_bytes())
    assert scene["bspSha256"] == bg.sha(bg.bsp.read_member(files, "maps/"+name+".bsp"))
    g = bg.Geometry(world, np.full((32, 3), .25))
    saved = np.load(OUT/(name+".npz"))
    p = saved["points"]
    indices = [np.flatnonzero((p[:int(saved["receivers"])] == pos).all(1))[0]
               for pos in POINTS[name][:2]]
    weights = saved["weights"][indices]
    lookup = saved["lookup"][indices]+int(saved["receivers"])
    selected, inverse = np.unique(np.r_[indices, lookup.ravel()], return_inverse=True)
    pts = p[selected]

    def report(v):
        dc = v[:, 0]@Y*.282094792
        interp = (weights*dc[inverse[2:].reshape(-1, 8)]).sum(1)
        return np.column_stack([dc[inverse[:2]], interp])

    lm, _, _ = transfer(world, g, pts, 4096)
    print(name, "point/grid bounce 4096", report(lm), flush=True)
    def direct(s):
        return bg.illuminate(g, s, {}, pts)*1e-4

    with patch.object(bg, "samples", partial(bg.samples, rect_steps=8)):
        all_lights = report(direct(scene))
        print("point/grid direct 8x8", all_lights, flush=True)
        no_sky = dict(scene, environment=dict(directional=None, dome=None))
        local = report(direct(no_sky))
        print("sky", all_lights-local, flush=True)
        if name == "t3_stamp":
            manifest = json.loads((OUT.parent/"pass2/review/manifest.json").read_bytes())[name]
            proxies = set(manifest["muted"])
            assert len(proxies) == 17 and proxies <= {s["id"] for s in scene["sources"]}
            real = dict(scene, sources=[s for s in scene["sources"] if s["id"] not in proxies])
            print("without return proxies, direct + bounce", report(direct(real))+report(lm), flush=True)
        else:
            for channel in ("dome", "directional"):
                env = dict(no_sky["environment"])
                env[channel] = scene["environment"][channel]
                print(channel, report(direct(dict(scene, sources=[], environment=env))), flush=True)
        contributions = []
        for s in scene["sources"]:
            a = report(direct(dict(no_sky, sources=[s])))
            contributions.append((a.max(), s["id"], a))
        for _, key, values in sorted(contributions, reverse=True)[:6]:
            print(key, values, flush=True)


if __name__ == "__main__":
    files = bg.bsp.archive_view()
    for name in POINTS:
        check(name, files)
