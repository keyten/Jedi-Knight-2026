"""Replay one frame of OC01 rays with moving receivers in the native fixture."""
import argparse
from pathlib import Path
import re
import subprocess

from .rect_crowd import POINTS
from .rect_crowd_report import actors, require


def run(log,mesh,fixture):
    section = log.read_text(errors="replace").split("TRACE_BEGIN")[1].split("TRACE_END")[0]
    expected = actors(section,True)
    first = None
    rays = []
    seen = set()
    for row in section.split("GridStart ")[1:]:
        head,body = row.split("\n",1)
        frame,key,model,*xyz = head.split()
        if key not in expected:
            continue
        first = first or frame
        if frame!=first:
            break
        seen.add(key)
        for hit in re.finditer(r"(?:RefineRay \S+|GridRay) \S+ (\S+ \S+ \S+) ",body):
            rays.append(" ".join(xyz+[hit[1]]))
    require(len(seen)==len(POINTS) and rays,"incomplete frame")
    bsp = mesh.read_bytes()[68:132].decode()
    subprocess.run([fixture,"--occlusion-bench",mesh,bsp],input="\n".join(rays),text=True,check=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("log","mesh","fixture"):
        parser.add_argument(k,type=Path)
    run(**vars(parser.parse_args()))
