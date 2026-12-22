"""Resolve actual PK3 members in low-to-high priority order and audit SP pairs."""
from pathlib import Path
import json
import sys
import zipfile

import numpy as np
from PIL import Image

from . import bake_grid as bg
from .alpha_visibility import definitions, texture, parse


def packages(base, out):
    name = "textures/rocky_ruins/grate2"
    stock = sorted(bg.bsp.BASE.glob("assets[0-3].pk3"))
    release = sorted(base.glob("*.pk3"),key=lambda p:p.name.lower())
    result = {}
    for key, order in [("stock",stock),("stockReverse",stock[::-1]),
                       ("sp",sorted(bg.bsp.BASE.glob("*.pk3"),key=lambda p:p.name.lower())),
                       ("release",release),("releaseReverse",release[::-1])]:
        files = {}
        for pack in order:
            with zipfile.ZipFile(pack) as archive:
                for member in archive.namelist():
                    path = member.lower().replace(chr(92),"/")
                    if path.startswith(name+".") or (path.startswith("shaders/") and path.endswith(".shader")
                            and name.encode() in archive.read(member).lower()):
                        files[path] = pack,member
                    elif path in files:
                        del files[path]
        (path,rec), = definitions(files,[name])[name]
        image,clamp,func = parse(rec["text"])
        a,info = texture(files,image)
        result[key] = dict(info,order=[p.name for p in order],shader=path,shaderPack=files[path][0].name,
                           shaderSha256=rec["sha256"],func=func,clamp=clamp,shape=a.shape,
                           alphaSha256=bg.sha(a.tobytes()),below128=float(np.mean(a<128)))
    (out/"packages.json").write_text(json.dumps(result,indent=2))


def pairs(out, prefix):
    target = out/("frames" if prefix=="sp" else "actors")
    target.mkdir(exist_ok=True)
    metrics = {}
    for shot in (out/(prefix+"opaque")/"home/AlphaSixteen/screenshots").glob("*.tga"):
        frames = []
        for variant in ("opaque","point"):
            home = out/(prefix+variant)/"home/AlphaSixteen"
            log = (home/"qconsole.log").read_text(errors="replace")
            scene = (out/variant/"maps"/(shot.stem.split("-")[0]+".lightscene.json")).read_bytes()
            assert "STAGE07_DONE" in log and bg.sha(scene) in log and "offscreen present buffer: on" in log
            im = Image.open(home/"screenshots"/shot.name).convert("RGB")
            im.save(target/(shot.stem+"-"+variant+".png"))
            frames.append(np.asarray(im,dtype=int))
        diff = abs(frames[1]-frames[0])
        metrics[shot.stem] = dict(changed=int(np.any(diff,axis=2).sum()),mae=diff.mean(),max=int(diff.max()))
    assert len(metrics)==(5 if prefix=="sp" else 3)
    (target/"metrics.json").write_text(json.dumps(metrics,indent=2))


if __name__ == "__main__":
    base, out = map(Path,sys.argv[1:])
    packages(base,out)
    pairs(out,"sp")
    pairs(out,"actor")
