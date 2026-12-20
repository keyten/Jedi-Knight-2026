"""Independent direct-disk reference for hidden motion replays."""
import argparse
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from .sun_report import dense_disk
from projects.relighting.campaign_points import ag, bg, digest


def reference(root, probes, output, name, manifest):
    path = root/"maps"/(name+".lightscene.json")
    if digest(path) != manifest[name]["sha256"]:
        raise ValueError(name)
    scene = bg.load_scene(path.read_bytes())
    sun = scene["environment"]["directional"]
    data = np.load(probes/name/"probes.npz")
    ids = np.flatnonzero(data["hit"] | (data["labels"][:, 0] == 5))
    dc = data["truth"][ids, 0].copy()
    if sun:
        world = bg.bsp.Bsp(name, bg.bsp.archive_view())
        obj = SimpleNamespace(scene=scene, g=bg.Geometry(world, np.ones((32, 3))))
        energy = .2820947918**2*np.dot(sun["colorY1"], ag.Y)*sun["directNormalLux"]*1e-4
        cosine = 1/np.sqrt(1+np.tan(np.radians(sun["diameterDegrees"]*.5))**2/2)
        for start in range(0, len(ids), 64):
            chunk = ids[start:start+64]
            _, weighted = dense_disk(obj, data["p"][chunk], 4096)
            dc[start:start+len(chunk)] += energy*(weighted-data["truth"][chunk, 10:].mean(1)/cosine)
    np.savez(output/(name+".npz"), ids=ids, dc=dc)
    print(name, len(ids), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("root", "probes", "output"):
        parser.add_argument(k, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    manifest = ag.verify(args.root, bg.bsp.archive_view())
    for name in sorted(manifest):
        reference(args.root, args.probes, args.output, name, manifest)
