"""Full t1_fatal A/B. Use a fresh pair of isolated SP profiles per run."""
import argparse
import json
from pathlib import Path
import re
import shutil
from zipfile import ZipFile

from . import adaptive_grid as ag, object_direct_adaptive as od, stage07_capture as sp
from .tube_migrate import FILE, NAME, ROOT, bg

OUT = ROOT/"tube11"
BIN = Path.home()/".codex/worktrees/sh-half/OpenJK-rend2/build/msvc/Release"
CAMERAS = {
    "control": [-768,128,4848,34,-32],
    "collar-280": [-704,104,4900,34.5,27],
    "blue-281": [-714.8,140.54,4958.57,148.87,-18.56],
    "pair-109": [440.87,-2583.42,4978.37,19.03,-23.36],
    "clamp-109": [607.5,-2464.5,4776,-130.79,-64.655],
    "glass-171": [-1756.03,-2848.64,4759.16,-73.62,-18.8],
    "pair-171": [-1696.5,-2976.5,4568,110,-72],
    "glass-225": [-3036.03,-2047.64,4946.16,-73.62,-18.8],
    "pair-225": [-3040.5,-2016.5,4828.19,-75.59,-39],
    "clamp-197": [-3680.5,2975.5,4728,-116.2,-77.92],
    "recess-124": [268.74,-538.56,4230.16,-36.42,-9.78],
    "recess-189": [-3891.26,3045.44,4614.16,-36.42,-9.78],
    "actor-30": [-160.5,223.5,4807.5,270,5,"actor"],
    "actor-280": [-768,128,4848,25,5,"actor"],
    "actor-225": [-3040.5,-2016.5,4828.19,-76,5,"actor"],
    "actor-171": [-1696.5,-2976.5,4568,90,5,"actor"],
    "actor-197": [-3712,3072,4864,-90,5,"actor"],
    "actor-231": [-3456,-1151,4864,165,5,"actor"],
}
WALK = {
    "walk-197": [-3744.5,3039.5,4728,-60,3,"actor"],
    "walk-231": [-3552.5,-1120.5,4748,90,4,"actor"],
    "walk-225": [-2976.5,-2080.5,4805.8864,-116,0,"actor"],
    "walk-171": [-1760.5,-2912.5,4568,10,0,"actor"],
    "walk-109": [543.5,-2528.5,4760,-85,0,"actor"],
    "walk-281": [-704,104,4848,135,3,"actor"],
}
EXPOSURE = dict(r_cameraMode=1, r_autoExposure=0, r_gameplayAutoExposure=0,
                r_cameraAperture=8, r_cameraISO=100, r_cameraShutterSeconds=.016)


def campaign():
    target = OUT/"campaign"
    (target/"maps").mkdir(parents=True, exist_ok=True)
    manifest = json.loads((ROOT/"rooms8/manifest.json").read_bytes())
    manifest[NAME] = json.loads((OUT/"input/manifest.json").read_bytes())[NAME]
    for name in manifest:
        folder = OUT/"input" if name == NAME else ROOT/"rooms8"
        path = folder/"maps"/(name+".lightscene.json")
        shutil.copyfile(path, target/"maps"/path.name)
    (target/"manifest.json").write_text(json.dumps(manifest, indent=2))


def prepare(variant):
    src = OUT/variant
    root = ROOT/"rooms8" if variant == "rooms8" else OUT/"campaign"
    files = bg.bsp.archive_view()
    manifest = json.loads((root/"manifest.json").read_bytes())
    folder = src/"maps"/NAME/"lighting"
    receipt = json.loads((src/NAME/"full.json").read_bytes())
    if receipt["layer"] != bg.sha((folder/"grid.sh1").read_bytes()) or not receipt["native"]["checked"]:
        raise ValueError("unverified full layer")
    sc = ag.Scene(NAME, root, src/"maps", files, None, manifest)
    data = json.loads((folder/"grid.sh1").read_bytes())
    layer = ag.cpu.load(folder/"grid.sh1", sc.identity, sc.layout, sc.coarse,
                        ag.cpu.sha(ag.cpu.encode(data["settings"])))
    if layer is None or not layer[1]:
        raise ValueError("missing adaptive nodes")
    index, pairs, stats = od.bake_pairs(sc, layer, "sun")
    blob = od.encode_adaptive(sc.identity["base"], data["sha256"], "sun", index, len(sc.coarse), pairs)
    (folder/"grid.od2").write_bytes(blob)
    stats.update(base=len(sc.coarse), extra=len(layer[1]), sha256=bg.sha(blob))
    (src/NAME/"sun.json").write_bytes(ag.cpu.encode(stats))
    print(variant, stats, flush=True)


def capture(variant, label, walk=False, *, views=None, points=None, stage=None):
    sp.GAME = Path("../OpenJK/build-rend2").resolve()
    sp.BIN = BIN
    if (b"r_hiddenWindow" not in (BIN/"openjk_sp.x86_64.exe").read_bytes() or
            b"r_lightSceneGridRefine" not in (BIN/"rdsp-rend2_x86_64.dll").read_bytes()):
        raise ValueError("requires hidden SP and adaptive reader")
    settings = dict(EXPOSURE, r_lightSceneGridGuard=0, r_lightSceneGridRefine=1,
                    r_lightSceneGridSparseLevels=1, r_lightSceneGridSunEdge=1,
                    r_lightSceneGridSunArea=0, r_lightSceneObjectDirect=0,
                    r_lightSceneFogScaleEnable=1, r_volumetricFogStaticScale=0,
                    r_customwidth=960, r_customheight=540, r_picmip=1,
                    com_maxfps=150, com_maxfpsUnfocused=150, com_maxfpsMinimized=150)
    package = None if walk else f"zz_t1_fatal_{variant}.pk3"
    sp.capture(label, variant, [NAME], inspect=True,
               tour={NAME:views if views is not None else list((WALK if walk else CAMERAS).values())},
               points={NAME:points} if points else None, paired=stage,
               shader_cache=OUT/"scout/home/TubeReview/glslcache", package=package,
               root=OUT, settings=settings, mod="TubeReview", settle=90,
               after_load=[*(f"{k} {v}" for k,v in EXPOSURE.items()),
                           "r_lightSceneGridGuard 0","r_volumetricFogStaticScale 0",
                           "cg_thirdPersonVertOffset -12","wait 70",*EXPOSURE,
                           "r_lightSceneGridRefine","r_lightSceneGridSparseLevels"])
    home = OUT/label/"home/TubeReview"
    log = re.sub(r"\^[0-9]", "", (home/"qconsole.log").read_text(errors="replace"))
    src = OUT/variant/"maps"
    n = (src/NAME/"lighting/grid.bin").stat().st_size//112
    extra = len(json.loads((src/NAME/"lighting/grid.sh1").read_bytes())["nodes"])
    for key, value in EXPOSURE.items():
        if not any(float(v) == value for v in re.findall(r'Cvar '+key+r' = "([\d.]+)"', log)):
            raise ValueError(key)
    for marker in ("map=t1_fatal status=ready reason=- active=yes", f"valid={n} ",
                   f"GridRefine ready nodes={extra} ", "scene="+bg.sha((src/FILE).read_bytes())):
        if marker not in log:
            raise ValueError(marker)
    if walk:
        return
    pk3 = home/package
    with ZipFile(pk3) as z:
        if z.testzip() or any(z.read(k) != (src.parent/k).read_bytes() for k in z.namelist()):
            raise ValueError("package mismatch")
    print(variant, n, extra, bg.sha(pk3.read_bytes()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["campaign", "prepare", "capture", "walk"])
    p.add_argument("variant", nargs="?", choices=["rooms8", "surface"])
    p.add_argument("--label")
    args = p.parse_args()
    if args.action == "campaign":
        campaign()
    elif args.action == "prepare":
        prepare(args.variant)
    else:
        walk = args.action == "walk"
        capture(args.variant, args.label or ("walk" if walk else "sp")+args.variant, walk)
