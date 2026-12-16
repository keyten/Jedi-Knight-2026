"""Import verified relighting sky metadata and capture a muted hidden SP A/B."""

import argparse
import hashlib
import json
import shutil
import struct
import subprocess
import zipfile
from pathlib import Path


VIEWS = {"t1_rail": (17, 32, 100), "t3_rift": (133, 119, 149), "hoth3": (17,)}
VIEWS_BY_POSE = {
    ("t1_rail", 17): (8232, -80, 696, 0, 12),
    ("t1_rail", 32): (10224, -94, 288, 45, -12),
    ("t1_rail", 100): (5792, 0, 200, 0, -12),
    ("t3_rift", 133): (2272, 7464, 4006, 270, 12),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def masked_bsp(data):
    if data[:4] != b"RBSP" or struct.unpack_from("<I", data, 4)[0] != 1:
        raise ValueError("Expected a Jedi Academy RBSP version 1")
    result = bytearray(data)
    for index, stride, spans in (
        (10, 80, [(64 + 4 * slot, 3) for slot in range(4)]),
        (14, 1, []),
        (15, 30, [(0, 24)]),
    ):
        start, size = struct.unpack_from("<II", data, 8 + index * 8)
        if start + size > len(data) or size % stride:
            raise ValueError(f"Invalid BSP lump {index}")
        if not spans:
            result[start:start + size] = bytes(size)
        else:
            for row in range(start, start + size, stride):
                for offset, length in spans:
                    result[row + offset:row + offset + length] = bytes(length)
    return result


def read_bsp(base, member):
    for filename in sorted(base.glob("assets[0-3].pk3"), reverse=True):
        with zipfile.ZipFile(filename) as archive:
            try:
                return archive.read(member), filename.name
            except KeyError:
                continue
    raise FileNotFoundError(member)


def prepare_map(args, home, pack, name):
    member = f"maps/{name}.bsp"
    original, stock_archive = read_bsp(args.base, member)
    document = json.loads((args.workbench / f"projects/relighting/maps/{name}.lighting.json").read_text("utf8"))
    if document["map"] != name or document["bspHash"] != sha(original):
        raise ValueError(f"{name}: lighting JSON does not identify {stock_archive}/{member}")
    if document["colorSpace"] != "linearRGB":
        raise ValueError(f"{name}: expected relative linear RGB")
    diagnostic = masked_bsp(original)
    profile = {key: document[key] for key in ("map", "bspHash", "sky")}
    profile.update(loadedBspHash=sha(diagnostic), unbakedPreview=True)
    pack.writestr(member, diagnostic)
    pack.writestr(f"maps/{name}.skydiffuse.json", json.dumps(profile))
    work = args.workbench / "build/relighting" / name
    for folder in (work / "route", work):
        lamps = folder / f"{name}.arealights.json"
        if lamps.is_file():
            shutil.copyfile(lamps, home / "maps" / lamps.name)
            break
    else:
        raise FileNotFoundError(f"{name}: existing LTC preview missing")
    survey = json.loads((work / "survey/index.json").read_text("utf8"))["views"]
    poses = {index: VIEWS_BY_POSE.get((name, index), tuple(survey[index - 1]["pose"])) for index in VIEWS[name]}
    return dict(source=f"{stock_archive}/{member}", profile=profile, poses=poses, lampsHash=sha(lamps.read_bytes()))


def capture(args):
    home = args.output / "home/base"
    (home / "maps").mkdir(parents=True, exist_ok=False)
    if args.shader_cache:
        shutil.copytree(args.shader_cache, home / "glslcache")
    for name in ("openjk_sp.x86_64.exe", "rdsp-rend2_x86_64.dll", "jagamex86_64.dll", "SDL2.dll", "rend2_glslc.exe"):
        src = args.bin / name
        if not src.exists() and name == "SDL2.dll":
            src = args.workbench / "lib/SDL2/bin/x64" / name
        if not src.exists():
            src = args.support_bin / name
        shutil.copy2(src, (home if name.startswith("jagame") else args.output) / name)
    records = {}
    with zipfile.ZipFile(home / "zz_skydiffuse_diagnostic.pk3", "w", compression=zipfile.ZIP_DEFLATED) as pack:
        for name in args.maps:
            records[name] = prepare_map(args, home, pack, name)

    cfg = ["wait 20"]
    for name, record in records.items():
        cfg += ["developer 0", "fixedtime 16", f"devmap {name}", "wait 180", "developer 1", "cam_disable", "lock_disable",
                "exitview", "god", "notarget", "noclip", "cg_draw2D 0", "cg_drawGun 0",
                "cg_thirdPerson 0", "con_notifytime -1", "fx_freeze 2", "wait 20", "r_skyDiffuseInfo",
                "r_ltcList"]
        for index, position in record["poses"].items():
            pose = " ".join(map(str, position))
            cfg += ["cam_disable", f"setviewpos {pose}", "wait 12"]
            modes = [(0, "off"), (1, "on"), (2, "visibility"), (3, "dome"), (1, "again")]
            if not args.enabled:
                modes = [(0, "default")]
            for mode, label in modes:
                stem = f"{name}-{index:03}-{label}"
                cfg += [f"r_skyDiffuseMode {mode}", f'echo "SKY_CAPTURE {stem}"',
                        f"fxcam {pose}", f"wait {args.settle}"]
                if args.timing and label in ("off", "on", "again", "default"):
                    cfg += ["com_speeds 1", "r_speeds 100", "wait 32", "r_speeds 0", "com_speeds 0"]
                cfg += [f"fxcam {pose}", "wait 2", "viewpos", f"screenshot_tga {stem}", "wait 6"]
            if args.sun and name == "t3_rift" and index == 133:
                cfg += ["r_skyDiffuseSun 1", "r_skyDiffuseMode 0", f"fxcam {pose}", "wait 20",
                        "viewpos", "screenshot_tga t3_rift-133-sun", "wait 6", "r_skyDiffuseSun 0"]
        if args.enabled and args.probes:
            for xyz_normal in args.probes.get(name, []):
                cfg += ["r_skyDiffuseProbe " + " ".join(map(str, xyz_normal))]
        # Let asynchronous PBO readbacks finish before changing the map.
        cfg += ["wait 24"]
    cfg += ["echo SKY_DIFFUSE_CAPTURE_DONE", "quit"]
    (home / "autoexec_sp.cfg").write_text("\n".join(cfg) + "\n", encoding="ascii")
    settings = dict(fs_basepath=args.base.parent, fs_homepath=home.parent, cl_renderer="rdsp-rend2",
                    r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0, in_mouse=0, in_nograb=1,
                    s_initsound=0, com_bootlogo=0, r_swapInterval=0, logfile=2, developer=0,
                    com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0,
                    r_mode=-1, r_customwidth=args.width, r_customheight=args.width * 9 // 16,
                    cg_fov=80, cg_fovAspectAdjust=0, r_forwardPlus=1, r_ltcAreaLights=1,
                    r_ltcAutoAreaLights=0, r_hdr=1, r_toneMap=1, r_linearLighting=1,
                    r_pbrPhysical=0, r_cameraMode=0, r_autoExposure=0, r_forceAutoExposure=0,
                    r_exposureCompensation=0, r_sunlightMode=0, r_forceSun=0, r_atmosphere=0,
                    r_diffuseIBL=0, r_ssgi=0, r_skyDiffuse=int(args.enabled),
                    r_skyDiffuseSamples=args.samples, r_shaderProgramLazy=1, r_shaderProgramCache=1,
                    r_motionBlur=0, r_rainLens=0)
    command = [str(args.output / "openjk_sp.x86_64.exe")]
    # SP accepts only 32 +commands. Use the isolated config for renderer setup;
    # keep the path and hidden/silent startup controls on the command line.
    startup_keys = ("fs_basepath", "fs_homepath", "cl_renderer", "r_hiddenWindow", "r_offscreenPresent",
                    "r_fullscreen", "s_initsound", "com_bootlogo", "logfile")
    for key in startup_keys:
        command += ["+set", key, str(settings[key])]
    config = [f'seta {key} "{value}"' for key, value in settings.items() if key not in startup_keys]
    (home / "openjk_sp.cfg").write_text("\n".join(config) + "\n", encoding="ascii")
    metadata = dict(maps=records, command=command, settings={key: str(value) for key, value in settings.items()})
    (args.output / "capture.json").write_text(json.dumps(metadata, indent=2))
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
    with (args.output / "process.log").open("w") as log:
        subprocess.run(command, cwd=args.output, stdout=log, stderr=subprocess.STDOUT,
                       startupinfo=startup, timeout=1200, check=True)
    log = home / "qconsole.log"
    text = log.read_text(encoding="utf8", errors="replace")
    for line in text.splitlines():
        if any(tag in line for tag in ("sky diffuse:", "sky diffuse BVH:", "SKY_DIFFUSE_PROBE|", "SKY_CAPTURE", "FX_CAMERA|")):
            print(line)
    if "SKY_DIFFUSE_CAPTURE_DONE" not in text or "DROPPED" in text:
        raise RuntimeError(f"Incomplete capture. See {log}")
    frames = home / "screenshots"
    labels = ("off", "on", "visibility", "dome", "again") if args.enabled else ("default",)
    for name, record in records.items():
        state = record["profile"]["sky"]["state"]
        expected = ("ready" if state in ("overcast", "sunny") else "profile declares no sky") if args.enabled else "r_skyDiffuse 0"
        if f"sky diffuse: {expected}; {state if args.enabled else 'unknown'};" not in text:
            raise RuntimeError(f"{name}: missing sky profile state in {log}")
        for index in record["poses"]:
            for label in labels:
                frame = frames / f"{name}-{index:03}-{label}.tga"
                if not frame.is_file():
                    raise FileNotFoundError(frame)
    print(f"Frames: {frames}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for path in ("bin", "support-bin", "base", "workbench", "output"):
        parser.add_argument(f"--{path}", required=True, type=lambda value: Path(value).resolve())
    parser.add_argument("--maps", nargs="+", choices=VIEWS, default=list(VIEWS))
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--settle", type=int, default=12)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--disabled", action="store_false", dest="enabled")
    parser.add_argument("--sun", action="store_true")
    parser.add_argument("--timing", action="store_true")
    parser.add_argument("--shader-cache", type=Path)
    parser.add_argument("--probes", type=lambda path: json.loads(Path(path).read_text("utf8")))
    capture(parser.parse_args())


if __name__ == "__main__":
    main()
