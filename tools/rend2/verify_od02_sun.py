"""Verify OD02 captures from the post-mapcfg hidden SP matrix (see docs/rendering-features/od02-sun)."""
import argparse
import re
from pathlib import Path

import numpy as np
from PIL import Image


def frame(root, run, name):
    path = root / run / "home/base/screenshots" / (name + ".png")
    with Image.open(path) as picture:
        return np.array(picture.convert("RGB"))


def log(root, run):
    text = (root / run / "home/base/qconsole.log").read_text(errors="replace")
    if "FINISHED25" not in text:
        raise ValueError(f"Incomplete SP run: {run}")
    return re.sub(r"\^[0-9]", "", text)


def require(test, message):
    if not test:
        raise ValueError(message)


def verify(root):
    maps = {"academy2": (-1530, -996, 696), "yavin1b": (-1128, 2248, 384)}
    aligned = log(root, "finalOn")
    body = log(root, "finalbody")
    for name, pos in maps.items():
        coords = " ".join(map(str, pos))
        require(re.search(r"GridStart \d+ [\da-fA-F]+ 0 " + coords + r"\s", aligned), name + " receiver position")
        require(not np.array_equal(frame(root, "finalOn", name + "-0-beauty"),
                                   frame(root, "finalOff", name + "-0-beauty")), name + " missing change")
        # Covered model pixels have unit R/G. B is filtered disk visibility.
        # Restrict to the body camera and cross-check the cascade output to
        # exclude white sky and bright scenery.
        status = frame(root, "finalbody", name + "-0-d1")[100:360, 200:440]
        cascade = frame(root, "finalbody", name + "-0-d4")[100:360, 200:440]
        on_model = (cascade[:, :, 0] > 220) & (cascade[:, :, 1:].max(axis=2) < 60)
        covered = on_model & (status[:, :, :2].min(axis=2) > 245)
        require((covered & (status[:, :, 2] < 64)).sum() > 40, name + " missing shadow pixels")
        require((covered & (status[:, :, 2] > 195)).sum() > 40, name + " missing lit pixels")
        for tag in ("stock0", "stock1", "stock00", "stock10", "directoff", "forced", "forcedoff"):
            case = log(root, tag)
            require("END25_" + name in case, tag + " missing map")
        require("dedicated primary" in body and "explicit sun override" in body, "rotating sun ownership")

    for run in ("finalOn", "finalOff"):
        require(np.array_equal(frame(root, run, "t3_stamp-0-beauty"),
                               frame(root, "parent", "t3_stamp-0-beauty")), run + " spot regression")
    reference = root / "parent/home/base/screenshots"
    frames = sorted(reference.glob("*-beauty.png"))
    require(len(frames) == 16, "incomplete baseline")
    for path in frames:
        require(np.array_equal(frame(root, "parent", path.stem), frame(root, "finalOff", path.stem)),
                path.stem + " legacy regression")
    require("shared sun primary 0.321394 -0.556670 0.766044" in log(root, "reuse"), "shared owner")
    require("disk=moon" in aligned and "object 0.329018 -0.809044 0.487027" in aligned, "moon owner")
    require("Sunshadow Cascade" not in log(root, "directoff"), "object-direct off built depth")
    # A native map sun with matching direction still uses the existing pass.
    shared = frame(root, "reuse", "t3_hevil-0-d1")
    require(((shared[:, :, :2].min(axis=2) > 245) & (shared[:, :, 2] < 64)).sum() > 100,
            "matching native sun did not project on the model")
    print("OD02 pixel, owner, native-cascade reuse and reference-frame checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Directory containing completed capture runs")
    verify(parser.parse_args().root)


