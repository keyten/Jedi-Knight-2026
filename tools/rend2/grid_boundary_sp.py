"""Replay the SH lower boundary in hidden SP and an isolated home."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile


TARGETS = {
    "t1_inter": ((-192, -696, 120), (-64, -96, 120), (-164, -376, 108),
                 (108, -476, 88), (-192, -696, 92.92)),
    "hoth3": ((9619.25, -620.75, -160),),
}
TOP = {"t1_inter": 128, "hoth3": -128}
CONTROLS = {
    "t1_inter": ((-512, -1216, 127.5), (-512.5, -1216, 127.5),
                 (-192, -696, 63.5), (-192, -696, 260), (-192, -696, 75),
                 (-185, -695, 107), (-193, -696, 127.5)),
    "hoth3": ((-2112, -3456, -128.5), (9619.25, -620.75, -193),
              (9619.25, -620.75, -188), (9619.25, -620.75, 64)),
}


def probes(name, route):
    top = TOP[name]
    for x, y, z in TARGETS[name]:
        for h in (z, top - 1, top, top + 1):
            yield x, y, h
    yield from CONTROLS[name]
    if route:
        x, y, _ = TARGETS[name][0]
        heights = range((top - 40) * 2, (top + 4) * 2 + 1)
        yield from ((x, y, z / 2) for z in heights)
        yield from ((x, y, z / 2) for z in reversed(heights))


def config(name, actors, route):
    cmd = [f"echo MAP_{name}", "set helpUsObi 1", "fixedtime 16", "cg_thirdPerson 1",
           f"r_lightSceneGridTrace {int(actors)}", f"devmap {name}", "wait 540" if actors else "wait 60",
           "echo CUT_END", "cam_disable", "lock_disable", "exitview"]
    if actors:
        cmd += ["+forward", "wait 120", "-forward"]
    if name == "hoth3":
        cmd += ["echo HOTH_PLACEMENT", "noclip", "setviewpos 9619.25 -620.75 -104 0 0",
                "wait 4", "noclip", "wait 60", "viewpos"]
    cmd += ["echo WALK_END", "r_lightSceneGridTrace 0"]
    for enabled in (0, 1):
        cmd += [f"r_lightSceneGridLowerBoundary {enabled}", "r_lightSceneReload", "wait 4"]
        if actors:
            cmd += [f"echo ACTORS_{enabled}", "r_lightSceneGridTrace 1", "wait 4", "r_lightSceneGridTrace 0"]
        cmd += [f"echo PROBES_{enabled}", "r_lightSceneInfo", "r_lightSceneGridTrace 1"]
        cmd.extend("r_lightSceneInfo " + " ".join(map(str, p)) for p in probes(name, route and enabled))
        cmd += ["r_lightSceneGridTrace 0", "echo PROFILE_BEGIN", "r_lightSceneGridProfile 2",
                "wait 64", "r_lightSceneInfo", "r_lightSceneGridProfile 0", "echo PROFILE_END"]
    return cmd + ["echo MAP_END"]


def mount(release, home, maps, without_od):
    target = home / "zzzzzz_sh12.pk3"
    if not without_od:
        os.link(release, target)
        return
    with ZipFile(release) as src, ZipFile(target, "x", ZIP_DEFLATED) as dst:
        for name in maps:
            prefix = f"maps/{name}/lighting/"
            for item in src.namelist():
                if item == f"maps/{name}.lightscene.json" or (item.startswith(prefix) and not item.endswith(".od2")):
                    with src.open(item) as inp, dst.open(item, "w") as out:
                        shutil.copyfileobj(inp, out)


def run(args):
    out = args.output.resolve()
    out.mkdir(parents=True)
    home = out / "home"
    base = home / "base"
    base.mkdir(parents=True)
    mount(args.release.resolve(), base, args.maps, args.without_od)
    if args.overlay:
        os.link(args.overlay.resolve(), base / "zzzzzzz_lower.pk3")
    for name in ("openjk_sp.x86_64.exe", "rend2_glslc.exe"):
        os.link(args.binary_dir.resolve() / name, out / name)
    os.link(args.renderer.resolve(), out / "rdsp-rend2_x86_64.dll")
    os.link(args.binary_dir.resolve() / "jagamex86_64.dll", base / "jagamex86_64.dll")
    os.link(args.sdl.resolve(), out / "SDL2.dll")
    settings = dict(
        r_mode=-1, r_customwidth=320, r_customheight=180, r_swapInterval=0,
        com_maxfps=90, com_maxfpsMinimized=90, com_maxfpsUnfocused=90, in_mouse=0, in_nograb=1,
        r_hdr=1, r_linearLighting=1, r_pbrPhysical=1, r_lightScene=2, r_lightSceneGrid=1,
        r_lightSceneGridGuard=0, r_lightSceneGridRefine=1, r_lightSceneGridVisibilityFirst=1,
        r_lightSceneGridRecovery=1, r_lightSceneGridOcclusion=1, r_lightSceneGridDetail=1,
        r_lightSceneGridHalf=1, r_lightSceneObjectDirect=1, r_lightSceneObjectDirectAdaptive=1,
        r_lightSceneObjectDirectCampaign=1, r_entityLightGrid=2, r_entityLightProbes=1,
        r_ltcAreaLights=0, r_sunlightMode=0, r_forceSun=0, r_picmip=2, r_shaderProgramLazy=1,
        r_shaderProgramCache=0, r_shaderCompileProcesses=0,
    )
    (base / "openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k, v in settings.items()))
    intro = ["wait 10"]
    for name in args.maps:
        (base / f"{name}.cfg").write_text("\n".join(config(name, args.actors, args.route)) + "\n")
        intro += [f"exec {name}.cfg", "wait 8"]
    (base / "autoexec_sp.cfg").write_text("\n".join(intro + ["echo SH12_DONE", "quit"]) + "\n")
    argv = [str(out / "openjk_sp.x86_64.exe")]
    for k, v in dict(r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0, cl_renderer="rdsp-rend2",
                     fs_basepath=args.assets.resolve(), fs_homepath=home, s_initsound=0, com_bootlogo=0,
                     logfile=2).items():
        argv += ["+set", k, str(v)]
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    with (out / "stdout.log").open("w") as stream:
        subprocess.run(argv, cwd=out, startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW,
                       stdout=stream, stderr=subprocess.STDOUT, timeout=420, check=True)
    log = base / "qconsole.log"
    if "SH12_DONE" not in log.read_text(errors="replace"):
        raise RuntimeError("incomplete hidden SP run")
    print(log)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("release", "output", "binary-dir", "renderer", "sdl", "assets"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--overlay", type=Path)
    parser.add_argument("--without-od", action="store_true")
    parser.add_argument("--actors", action="store_true")
    parser.add_argument("--route", action="store_true")
    parser.add_argument("--maps", nargs="+", choices=tuple(TARGETS), default=list(TARGETS))
    run(parser.parse_args())


if __name__ == "__main__":
    main()
