"""Compare matched hidden-SP guard captures. All image metrics are post-tonemap."""
from pathlib import Path
import re
import sys

import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation


def report(root, reference):
    guarded = root/"scene2-grid1-pbr0-missing0/home/base"
    original = root/"scene2-grid1-pbr0-missing0-unguarded/home/base"
    legacy = reference/"scene2-grid0-pbr0-missing0/home/base"
    for folder in (original, guarded):
        log = (folder/"qconsole.log").read_text(errors="replace")
        gpu = np.array(re.findall(r"Main View 0: ([\d.]+)ms", log), float)
        cpu = np.array(re.findall(r"meanUs=([\d.]+)", log), float)
        if len(gpu):
            print(folder, "main view ms count/p50/p95/max", len(gpu), np.percentile(gpu, [50, 95, 100]),
                  "CPU us last interval", cpu[cpu > 0][-1])
        decisions = re.findall(r"Grid probe .*?weight=(\d) status=([\w/]+)", log)
        if decisions:
            print("decisions", np.unique([s for w, s in decisions], return_counts=True),
                  "changes", np.count_nonzero(np.diff([int(w) for w, s in decisions])))
    for file in sorted((legacy/"screenshots").glob("*.tga")):
        rgb = np.stack([np.asarray(Image.open(d/"screenshots"/file.name).convert("RGB"))
                        for d in (legacy, original, guarded)])
        mask = (rgb[1] != rgb[0]).any(-1)
        if not mask.any():
            continue
        ring = binary_dilation(mask, iterations=10) & ~mask
        y = rgb @ [.2126, .7152, .0722]
        print(file.name, "changed pixels", mask.sum(), "legacy/L2/guard", y[:, mask].mean(1),
              "10px ring", y[:, ring].mean(1), "guard vs legacy", (rgb[2] != rgb[0]).any(-1).sum())


if __name__ == "__main__":
    report(Path(sys.argv[1]), Path(sys.argv[-1]))
