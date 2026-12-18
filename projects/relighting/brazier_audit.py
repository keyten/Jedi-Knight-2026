"""Audit Stage 07 brazier ownership in disposable, hidden Windows SP profiles."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

from tools.rend2.stock_lights.extract import bsp_lumps, entities, sha


EFFECT = "effects/env/small_fire.efx"
BRAZIERS = {"kor1": (292, 235), "kor2": (30, 143), "yavin2": (30, 312)}
LIGHT = b"""
Light
{
    name stage07_negative_control
    count 1
    life 470
    cullrange 125
    rgb
    {
        start 0 1 0
    }
    size
    {
        start 96
    }
}
"""
WINDOW = re.compile(r"BEGIN_(\w+)\n(.*?)END_\1\n", re.S)
FRAME = re.compile(r"charFX t=(\d+) points=(\d+) rgb=([\d./]+) areas=(\d+)")


def inventory(game, scenes):
    points, results = {}, {}
    with zipfile.ZipFile(game / "base/assets0.pk3") as pak:
        for map_name, (count, selected) in BRAZIERS.items():
            bsp = pak.read(f"maps/{map_name}.bsp")
            raw_scene = (scenes / f"{map_name}.lightscene.json").read_bytes()
            scene = json.loads(raw_scene)
            if scene["bspSha256"] != sha(bsp):
                raise ValueError(f"{map_name} BSP digest mismatch")
            lump = entities(bytes(bsp_lumps(bsp)[0]))
            fire = {e["index"]: e["keys"] for e in lump
                    if e["keys"].get("fxFile") == "env/small_fire"}
            sources = [s for s in scene["sources"]
                       if "fxEntity" in s["origin"] and s["channels"]["objects"]]
            ids = {s["origin"]["fxEntity"] for s in sources}
            if (len(sources) != count or ids != fire.keys()
                    or any(s["origin"].get("effect") != "env/small_fire" for s in sources)
                    or any(k.get("classname") != "fx_runner" or k.get("spawnflags") != "4"
                           or {"target2", "targetname", "light", "_color", "delay", "random"} & k.keys()
                           for k in fire.values())):
                raise ValueError(f"{map_name} unexpected brazier ownership")
            positions = {i: tuple(map(int, k["origin"].split())) for i, k in fire.items()}
            x, y, z = positions[selected]
            near = (x + 80, y, z + 16)
            if [i for i, pos in positions.items() if math.dist(near, pos) <= 125] != [selected]:
                raise ValueError(f"{map_name} control range includes another brazier")
            far = (x, y - 160, z + 16)
            if any(math.dist(far, pos) <= 125 for pos in positions.values()):
                raise ValueError(f"{map_name} far control range includes a brazier")
            points[map_name] = near, far
            results[map_name] = dict(
                records=count, bspSha256=sha(bsp), sceneSha256=sha(raw_scene),
                bspEntity=selected, origin=positions[selected], near=near, far=points[map_name][1])
    with zipfile.ZipFile(game / "base/assets1.pk3") as pak:
        stock = pak.read(EFFECT)
    return stock, points, results


def camera(point):
    return "fxcam " + " ".join(map(str, point)) + " 180 0"


def map_commands(map_name, near, far):
    cmds = ["developer 0", "set helpUsObi 1", "fixedtime 16", "set fx_freeze 2",
            "devmap " + map_name, "wait 90", "cam_disable", "lock_disable", "exitview", "god",
            "notarget", "noclip", "cg_draw2D 0", "cg_drawGun 0", "cg_thirdPerson 0",
            "setviewpos " + " ".join(map(str, (*near, 180, 0))), "wait 12", "developer 1",
            camera(near), "wait 12", "viewpos", "r_lightSceneInfo", f"which {EFFECT}",
            "fxaudit env/small_fire", "cg_debugEvents 1", "r_characterLightProfile 2"]
    for name, setup in (("disabled", []), ("near", ["set fx_freeze 0", camera(near), "wait 45", camera(near), "wait 2"]),
                        ("far", [camera(far), "wait 100", camera(far), "wait 2"])):
        cmds += [*setup, f"echo BEGIN_{map_name}_{name}", "viewpos", "wait 120", "viewpos", f"echo END_{map_name}_{name}"]
    return cmds + ["r_characterLightProfile 0", "cg_debugEvents 0", "cam_disable", "developer 0"]


def run_profile(root, label, mode, override, args, points):
    path = root / label
    home = path / "home/OpenJK"
    home.mkdir(parents=True)
    shutil.copyfile(args.binaries / "jagamex86_64.dll", home / "jagamex86_64.dll")
    with zipfile.ZipFile(home / "zz_brazier_audit.pk3", "x", zipfile.ZIP_DEFLATED) as pak:
        for name in BRAZIERS:
            member = f"{name}.lightscene.json"
            pak.write(args.scenes / member, "maps/" + member)
        if override is not None:
            pak.writestr(EFFECT, override)
    cfg = dict(r_mode=-1, r_customwidth=416, r_customheight=234, r_swapInterval=0,
               com_maxfps=125, com_maxfpsMinimized=125, com_maxfpsUnfocused=125, in_mouse=0,
               in_nograb=1, r_hdr=1, r_toneMap=1, r_linearLighting=1, r_lightScene=mode,
               r_lightSceneGrid=1, r_entityLightGrid=2, r_lightSceneLocal=1, r_dynamiclight=1,
               r_dlightMode=2, r_forwardPlus=1, r_spotLights=1, r_shaderProgramLazy=1,
               r_shaderProgramCache=1, r_shaderCompileProcesses=0, r_characterLightProfile=0,
               r_volumetricFog=0, fx_freeze=2)
    (home / "openjk_sp.cfg").write_text("".join(f'set {key} "{value}"\n' for key, value in cfg.items()))
    launch = ["wait 15"]
    for name, (near, far) in points.items():
        (home / f"{name}.cfg").write_text("\n".join(map_commands(name, near, far)) + "\n")
        launch += ["exec " + name + ".cfg", "wait 6"]
    (home / "autoexec_sp.cfg").write_text("\n".join(launch + ["echo BRAZIER_AUDIT_DONE", "quit"]) + "\n")
    command = [str(args.binaries / "openjk_sp.x86_64.exe")]
    startup = dict(r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0, cl_renderer="rdsp-rend2",
                   fs_basepath=args.game, fs_homepath=home.parent, fs_game="OpenJK", s_initsound=0,
                   com_bootlogo=0, logfile=2)
    for key, value in startup.items():
        command += ["+set", key, str(value)]
    hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    with (path / "stdout.txt").open("wb") as out:
        subprocess.run(command, cwd=args.binaries, startupinfo=hidden, stdout=out,
                       stderr=subprocess.STDOUT, timeout=300, check=True)
    log = (home / "qconsole.log").read_text(errors="replace")
    samples = {}
    for name, lines in WINDOW.findall(log):
        frames = FRAME.findall(lines)
        if not frames:
            raise ValueError(f"{label} {name} has no frame telemetry")
        events = Counter(map(int, re.findall(r"ent:\s*(\d+)\s+event:\s*\d+ EV_PLAY_EFFECT", lines)))
        samples[name] = dict(
            frames=len(frames), timeMs=[int(frames[0][0]), int(frames[-1][0])],
            pointFrames=sum(int(row[1]) > 0 for row in frames),
            greenFrames=sum(row[2].startswith("0.000/") and row[2].endswith("/0.000")
                            and float(row[2].split("/")[1]) > 0 for row in frames),
            maxPoints=max(int(row[1]) for row in frames), maxAreas=max(int(row[3]) for row in frames),
            fxEvents=sum(events.values()), eventIds=dict(sorted(events.items())),
            views=re.findall(r"maps/\w+\.bsp \(([^)]+)\)", lines))
    if "BRAZIER_AUDIT_DONE" not in log or len(samples) != 3 * len(BRAZIERS):
        raise ValueError(f"incomplete {label} audit")
    return dict(windows=samples, receipts=[
        re.sub(r"^\S+ \S+ ", "", line) for line in log.splitlines()
        if "FXAUDIT" in line or "reason=grid:" in line or "ownership=legacy" in line
        or ("small_fire.efx" in line and ".pk3" in line)
        or any(f"maps/{name}.bsp (" in line for name in BRAZIERS)
    ])


def validate_profile(label, profile, points):
    receipts = profile["receipts"]
    override = label == "override"
    archive = "zz_brazier_audit.pk3" if override else "assets1.pk3"
    primitives = 5 if override else 4
    if sum("found in" in row and row.endswith(archive + '"') for row in receipts) != len(points):
        raise ValueError(f"{label} unexpected effect archive")
    if receipts.count(f"FXAUDIT_END|{EFFECT}|{primitives}") != len(points):
        raise ValueError(f"{label} unexpected parsed primitive count")
    expected = "ownership=legacy (no adapters)" if label == "legacy" else "unresolved FX overlap"
    if sum(expected in row for row in receipts) < len(points):
        raise ValueError(f"{label} expected grid/legacy decision missing")

    for map_name, (near, far) in points.items():
        for phase, position in (("disabled", None), ("near", near), ("far", far)):
            sample = profile["windows"][f"{map_name}_{phase}"]
            if position is not None:
                coords = " ".join(map(str, position))
                if sample["views"] != [coords, coords]:
                    raise ValueError(f"{label} {map_name} {phase} camera moved")
                if not sample["fxEvents"]:
                    raise ValueError(f"{label} {map_name} {phase} missing FX events")
            expected_green = override and phase == "near"
            if bool(sample["greenFrames"]) != expected_green:
                raise ValueError(f"{label} {map_name} {phase} unexpected control light")
            if phase == "near" and not override and sample["pointFrames"]:
                raise ValueError(f"{label} {map_name} unexpected stock point light")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("game", "scenes", "binaries", "output"):
        parser.add_argument("--" + arg, type=lambda path: Path(path).resolve(), required=True)
    args = parser.parse_args()
    stock, points, results = inventory(args.game, args.scenes)
    args.output.mkdir(parents=True)
    report = dict(inventory=results, effect=EFFECT, stockSha256=sha(stock),
                  overrideSha256=sha(stock + LIGHT), binarySha256={
                      name: sha((args.binaries / name).read_bytes())
                      for name in ("openjk_sp.x86_64.exe", "rdsp-rend2_x86_64.dll", "jagamex86_64.dll")})
    for label, mode, override in (("legacy", 0, None), ("scene", 2, None),
                                  ("override", 2, stock + LIGHT)):
        report[label] = run_profile(args.output, label, mode, override, args, points)
        (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
        validate_profile(label, report[label], points)
        print(f"Completed {label}", flush=True)


if __name__ == "__main__":
    main()
