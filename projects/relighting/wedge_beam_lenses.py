"""Proposed 27K bindings. No changes to the scene or baked lighting."""
from hashlib import sha256
from json import loads, dumps
from math import dist
from pathlib import Path
from struct import unpack_from
from zipfile import ZipFile

from tools.rend2.stock_lights.extract import bsp_lumps


def center(points):
    return [sum(axis) / len(points) for axis in zip(*points)]


def main():
    with ZipFile("build/campaign19/sp/install/base/assets0.pk3") as z:
        bsp = z.read("maps/t2_wedge.bsp")
    with ZipFile("build/fog-families/beam-shapes.pk3") as z:
        shapes = loads(z.read("lighting/beam-shapes.json"))["assets"]["maps/t2_wedge.bsp"]
    if sha256(bsp).hexdigest() != shapes["sha256"]:
        raise ValueError("BSP mismatch")
    lumps = bsp_lumps(bsp)

    def surface(index):
        shader, _, _, start, count = unpack_from("<5i", lumps[13], index * 148)
        path = bytes(lumps[1][shader*72:shader*72+64]).split(b"\0")[0].decode("ascii")
        return path, [unpack_from("<3f", lumps[10], i*80) for i in range(start, start+count)]

    rows = []
    for item in shapes["beams"]:
        i = item["surface"]
        if i not in range(94, 128, 3):
            continue
        lens, points = surface(i-1)
        if (surface(i-2)[0] != "models/map_objects/taspir/lamp"
                or lens != "models/map_objects/taspir/lamp_bulb"
                or surface(i)[0] != item["shader"] or len(points) != 8):
            raise ValueError(i)
        near, far = [center([item["vertices"][k] for k in item[key]]) for key in ("near", "far")]
        planes = [center(points[:4]), center(points[4:])]
        if max(dist(c, near) for c in planes) > 10:
            raise ValueError(i)
        rows.append(dict(id=f"wedge-corner-{i}", housing=i-2, lens=i-1, shell=i,
                         lensShader=lens, shellShader=item["shader"], mouth=near, end=far,
                         lensCenters=planes, lensDistances=[round(dist(c, near), 4) for c in planes]))
    if len(rows) != 12:
        raise ValueError(len(rows))
    doc = dict(map="t2_wedge", bspSha256=shapes["sha256"], bindings=rows)
    target = Path(__file__).with_name("lightscene") / "wedge-corner-lenses.json"
    target.write_text(dumps(doc, indent=1) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
