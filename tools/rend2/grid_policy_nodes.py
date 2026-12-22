"""Offline census for the rooms17 policy probes, without editing BSP or scene files."""
import argparse
from collections import defaultdict
from contextlib import ExitStack
import csv
import json
from pathlib import Path

import numpy as np

from projects.relighting import adaptive_grid as ag, bake_grid as bg, sh17
from projects.relighting.grid_positions import Space, open_segment, place
from projects.relighting.sh8_styles import channels, corners, indexed_grid, xyz_of

POINTS = {"kor1": (0, 1), "kor2": (0, 1), "t2_dpred": (0,), "t3_bounty": (3, 4)}
NODE = np.dtype([("index", "<u4"), ("sh", "<f4", (9, 3))])


def inspect(root, game, rebaked, output):
    report = []
    with ExitStack() as stack, output.open("w", newline="", encoding="utf-8") as stream:
        files = sh17.Resources(game, stack)
        manifest = ag.verify(root/"input", files)
        writer = csv.writer(stream)
        writer.writerow(("map", "probe", "node", "x", "y", "z", "weight", "styleSlots", "liveStyles",
                         "oldPublished", "canPlace", "placementReason", "endpointVisible", "newPublished"))
        for name, ids in POINTS.items():
            stage = root/"campaign"/name
            folder = stage/"maps"/name/"lighting"
            layout = json.loads((folder/"grid.json").read_bytes())
            old = set(np.fromfile(folder/"grid.bin", NODE)["index"])
            newfile = rebaked/name/"maps"/name/"lighting/grid.bin"
            new = set(np.fromfile(newfile, NODE)["index"]) if newfile.exists() else None
            probes = json.loads((stage/"receipt.json").read_bytes())["queries"]
            bsp = files.read(f"maps/{name}.bsp")
            records, lookup, ents = indexed_grid(bsp)
            world = bg.bsp.Bsp(name, files)
            space = Space(bg.bsp.bsp_lumps(bsp), world.shader_cflags)
            geometry = bg.Geometry(world, np.fromfile(folder/"grid.rho", "<f4").reshape(32, 3))
            scene_data = bg.load_scene((root/"input/maps"/f"{name}.lightscene.json").read_bytes())
            selected = [probes[i] for i in ids]
            if new is not None:
                scene = ag.Scene(name, root/"input", rebaked/name/"maps", files, None, manifest,
                                 include_empty_styles=True)
                dc = ag.metrics(scene.trace(selected))[:,0]
            else:
                dc = [None] * len(ids)
            for i, point, traced in zip(ids, selected, dc):
                # Include zero-weight corners in the node census.
                p = (np.array(point)-layout["origin"])/layout["step"]
                low = np.minimum(p.astype(int), np.array(layout["dimensions"])-2)
                indices = np.ravel_multi_index((low+ag.cpu.CORNERS)[:, ::-1].T, layout["dimensions"][::-1])
                weights = dict(corners(point, layout))
                positions = np.array([xyz_of(j, layout) for j in indices])
                keep, placements = place(space, geometry, positions)
                weighted_styles = defaultdict(float)
                for j, index in enumerate(indices):
                    record = records[lookup[index]]
                    weight = weights.get(index, 0.)
                    live = [style for style, a, d in channels(record) if any(a+d)]
                    for style in live:
                        weighted_styles[style] += weight
                    end = positions[j]+placements[j]["delta"]
                    ray = end-point
                    length = np.linalg.norm(ray)
                    brushes = space.nearby(np.asarray(point), length+1)
                    visible = keep[j] and open_segment(brushes, ray)
                    if visible and length > 1e-7:
                        visible = geometry.trace(np.array([point]), (ray/length)[None])[1][0] >= length
                    writer.writerow((name, i, index, *positions[j], weight, " ".join(map(str, record[24:28])),
                                     " ".join(map(str, live)), int(index in old), int(keep[j]),
                                     placements[j]["reason"], int(visible),
                                     "" if new is None else int(index in new)))
                active = {s:w for s,w in weighted_styles.items() if w > 0}
                switches = [(j,e) for j,e in enumerate(ents)
                            if e.get("classname") == "light" and e.get("style", "").isdigit()
                            and int(e["style"]) in active]
                p0 = np.array(point)
                lamps = []
                for src in scene_data["sources"]:
                    e = src["emitter"]
                    center = e.get("center")
                    if center is None and "start" in e:
                        center = (np.array(e["start"])+e["end"])*.5
                    if center is not None:
                        distance = float(np.linalg.norm(p0-center))
                        lamps.append((distance, src["id"], src["origin"], src["channels"]))
                report.append(dict(map=name, probe=i, point=point, rebakeTraceDC=traced, styles=active,
                                   switches=switches, nearest=sorted(lamps, key=lambda x:x[0])[:4]))
    output.with_suffix(".json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("game", type=Path)
    parser.add_argument("rebaked", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    inspect(args.root, args.game, args.rebaked, args.output)


if __name__ == "__main__":
    main()
