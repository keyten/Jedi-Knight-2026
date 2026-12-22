"""Inspect the four supporting rooms17 nodes and retrace the spawn receiver."""
import json
import struct
import zipfile
from contextlib import ExitStack
from pathlib import Path

import numpy as np
from projects.relighting.rooms17_layers import ag, bg, sh17

root = Path("build/campaign19/rooms17/strip-v1")
base = Path("build/campaign19/sp/install/base")
point = np.array([[3240., 3032., -2527.875]])
with zipfile.ZipFile(base / "assets0.pk3") as assets:
    bsp = assets.read("maps/kor2.bsp")

def lump(number):
    offset, size = struct.unpack_from("<II", bsp, 8 + 8 * number)
    return bsp[offset:offset+size]

def decode(values):
    c = values / 255.
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)

with zipfile.ZipFile(base / "zz_rooms17.pk3") as pack:
    prefix = "maps/kor2/lighting/"
    meta = json.loads(pack.read(prefix + "grid.json"))
    assert bg.sha(bsp) == meta["bspSha256"]
    grid = np.frombuffer(pack.read(prefix + "grid.bin"), [("id", "<u4"), ("rgb", "<f4", 27)])
    packet = pack.read(prefix + "grid.od2")
    source, count, extra = struct.unpack_from("<iII", packet, 196)
    split = np.frombuffer(packet, "<f4", offset=272).reshape(-1, 2, 27)
    assert source == 7 and count == len(grid) and count + extra == len(split)
    rows = dict(zip(grid["id"], range(len(grid))))
    cells = np.frombuffer(lump(17), "<u2")
    styles = np.frombuffer(lump(15), "u1").reshape(-1, 30)
    coord = (point[0] - meta["origin"]) / meta["step"]
    dx = coord - np.floor(coord)
    dc = np.zeros(3)
    support = 0.
    for mask in range(8):
        upper = np.array([(mask >> axis) & 1 for axis in range(3)])
        idx = np.ravel_multi_index((coord.astype(int) + upper)[::-1], meta["dimensions"][::-1])
        w = np.prod(np.where(upper, dx, 1 - dx))
        cell = styles[cells[idx]]
        assert list(cell[24:28]) == [0, 255, 255, 255]
        c0 = .6 * decode(cell[:3]) + .25 * decode(cell[12:15])
        dc += w * c0.astype("float16").astype(float)
        row = rows.get(idx)
        if row is not None:
            support += w
        print(mask, "weight", w, "row", row, "maxabs(full,residual,OD02)",
              None if row is None else [abs(x).max() for x in (grid["rgb"][row], *split[row])])
    print("legacy GPU-format DC RGB", dc, "Y", dc @ [.2126,.7152,.0722], "L2 support", support)

with ExitStack() as stack:
    files = sh17.Resources(Path("../OpenJK/build-rend2/base").resolve(), stack)
    manifest = json.loads((root / "input/manifest.json").read_bytes())
    scene = ag.Scene("kor2", root / "input", root / "campaign/kor2/maps", files, None, manifest)
    print("full retrace", bg.bake(scene.g, scene.scene, scene.cookies, point)[0,:9])
    for i, light in enumerate(scene.scene["sources"]):
        if i != source and light["id"] not in {f"fire-{j}" for j in range(472, 482)}:
            continue
        single = dict(scene.scene, sources=[light], environment=dict(directional=None, dome=None))
        emitter = light["emitter"]
        center = emitter["center"] if "center" in emitter else (np.array(emitter["start"])+emitter["end"])*.5
        print(light["id"], center, "direct SH0", bg.illuminate(scene.g, single, scene.cookies, point)[0,0])
