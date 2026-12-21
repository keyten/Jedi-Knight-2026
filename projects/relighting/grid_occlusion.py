"""Static world occluders for adaptive SH queries, in bake order."""
import argparse
from pathlib import Path
import numpy as np

from .campaign_points import ag, bg, cpu


def pack(bsp, triangles):
    tri = np.asarray(triangles, "<f4")
    cpu.require(tri.ndim == 3 and tri.shape[1:] == (3,3) and len(tri) and
                tri.nbytes+132 <= 32<<20 and (abs(tri)<=16777216).all())
    payload = bsp.encode("ascii")+tri.tobytes()
    cpu.require(len(bsp)==64)
    return b"OC01"+cpu.sha(payload).encode()+payload


def generate(files,name):
    world = bg.bsp.Bsp(name,files)
    # Reflectance does not affect the static geometry selection.
    geometry = bg.Geometry(world,np.ones((32,3)))
    return pack(bg.sha(bg.bsp.read_member(files,"maps/"+name+".bsp")),geometry.tri)


def bake(root, name, output):
    cpu.require(Path("build").resolve() in output.resolve().parents)
    files = bg.bsp.archive_view()
    manifest = ag.verify(root,files)
    cpu.require(name in manifest and len(manifest)==34)
    data = generate(files,name)
    output.mkdir(parents=True,exist_ok=True)
    with (output/"grid.oc1").open("xb") as stream:
        stream.write(data)
    print(name,(len(data)-132)//36,len(data),cpu.sha(data))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("name")
    parser.add_argument("output",type=Path)
    bake(**vars(parser.parse_args()))
