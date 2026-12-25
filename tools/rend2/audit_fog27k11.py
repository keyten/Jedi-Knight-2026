"""Check the 27K11 fixture mix in an isolated, hidden Windows SP session."""

import argparse
import json
from pathlib import Path
import re
import shutil
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

from audit_fog27k7 import ROOT, fog


MAP = "t1_rail"
CAMERAS = ("new122", "new182", "new4638", "new4641", "new4671", "new75")
INPUTS = ("Bsp", "Sh", "Scene", "Accent", "Sun", "Fx", "Gameplay", "Placed", "AutoLtc",
          "Map", "Glow", "Emissive", "SurfaceLight", "Additive", "ModelBeams")


def prepare(home, air, missing):
    ui = home / "ui"
    ui.mkdir()
    (ui / "ingame.txt").write_text('loadmenu { "ui/fixture-pause.menu" }\n', encoding="ascii")
    (ui / "fixture-pause.menu").write_text(
        'menuDef { name "fixture_pause" rect 0 0 0 0 fullScreen 0 visible 1 '
        'onOpen { setcvar "cl_paused" "1"; } }\n', encoding="ascii")
    for name in ("hoth3-atmos/fog-accents-v2.pk3", "fog-families/beam-shapes.pk3"):
        shutil.copyfile(ROOT / "build" / name, home / Path(name).name)
    if missing:
        with ZipFile(air) as src, ZipFile(home / "air12.pk3", "w", ZIP_DEFLATED) as dst:
            for name in src.namelist():
                if not name.startswith("lighting/fixture-beams/"):
                    dst.writestr(name, src.read(name))
    else:
        shutil.copyfile(air, home / "air12.pk3")
    for path in home.glob("*.pk3"):
        with ZipFile(path) as pack:
            if any(name.lower().endswith((".cfg", ".ent", ".bsp")) for name in pack.namelist()):
                raise ValueError(f"Unexpected game or launch content in {path}")


def settings(scene, accent, beams, mix=1, scale=1):
    return [f"r_vfogScene {scene}", f"r_vfogAccent {accent}", f"r_vfogFixtureBeams {beams}",
            f"r_vfogFixtureBeamMix {mix}", f"r_vfogFixtureBeamScale {scale}"]


def pose_command(pose):
    return "fxcam " + " ".join(map(str, pose))


def capture(tag, pose, config, probes=False):
    name = f"{MAP}-{tag}"
    cmds = [*config, pose_command(pose), "r_volumetricFogReset 1", "wait 12",
            f"echo 27K11_BEGIN {tag}", "viewpos", "r_vfogStatus", "r_vfogBeamStatus",
            f"screenshot_png {name}", "wait 4"]
    if probes:
        for x, y in ((50, 50), (50, 67), (26, 48)):
            cmds += [f"echo 27K11_PROBE {x} {y}", f"r_vfogProbe {x} {y}", "wait 6"]
    return cmds + ["echo 27K11_END"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("renderer", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--case", choices=("matrix", "missing", "perf", "head"), default="matrix")
    args = parser.parse_args()
    air = ROOT / "build/air12"
    views = json.loads((air / "final-views.json").read_bytes())[MAP]
    runner = fog.runner
    perf = args.case == "perf"
    runner.CONTENT = tuple(f"assets{i}.pk3" for i in range(4)) + tuple(
        f"improv_{i}_materials.pk3" for i in range(10, 14))
    runner.POSES[MAP] = views["new182"]

    def commands(_, level, _exposure):
        cmds = ["developer 1", "r_we outsideshake 0", "fixedtime 100", "exitview", "wait 75", "fixedtime 1",
                "r_volumetricFogTemporal 0", "r_volumetricFogHybrid 0", "r_volumetricFogL2 0",
                "r_vfogMix 1", "r_vfogAccentLibrary 1", "r_vfogAccentBudget 4", "r_vfogBsp 1",
                "r_vfogMapMode 1", "r_vfogArtDensity 1", "r_vfogArtScatter 1",
                "r_vfogModelBeams 1", "r_vfogModelBeamDust 0.0005", "r_vfogModelBeamHideOnly 0",
                "r_vfogReplaceBspBeams 1", "r_vfogShaftIntegration 1", "r_vfogShaftClusterCull 1",
                "d_npcfreeze 1", "fx_freeze 2", "uimenu fixture_pause", "wait 24", "cl_paused", "sv_paused"]
        pose = views["new182"]
        if perf:
            cmds += runner.settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
            for scene in (0, 1):
                for index, enabled in enumerate((0, 1, 1, 0)):
                    label = f"s{scene}-mix{enabled}-{index}"
                    cmds += [*settings(scene, 1, 1, mix=enabled), pose_command(pose), "wait 60",
                             f"echo 27K11_PERF {label}"]
                    cmds += runner.timing_windows(level, label, 48)
                    cmds += [cmd for _ in range(8) for cmd in ("wait 4", "r_vfogStatus")]
            return [cmd for cmd in cmds if cmd != "developer 0"]
        if args.case == "head":
            for scene in (0, 1):
                cmds += capture(f"head-s{scene}", pose, settings(scene, 1, 1, mix=0)[:3])
            return cmds
        if args.case == "missing":
            for enabled in (0, 1):
                cmds += capture(f"missing-{enabled}", pose, settings(0, 1, enabled))
            return cmds
        for tag in CAMERAS:
            for scene, accent in ((0, 1), (1, 0), (1, 1), (0, 0)):
                for enabled in (0, 1):
                    cmds += capture(f"{tag}-s{scene}a{accent}f{enabled}", views[tag],
                                    settings(scene, accent, enabled), tag == "new182" and scene == 0)
        for tag, config in (
            ("repeat", settings(0, 1, 0)), ("scale0", settings(0, 1, 1, scale=0)),
            ("legacy", settings(1, 1, 1, mix=0)),
            ("no-shadow", [*settings(0, 1, 1), "r_volumetricFogDlightShadows 0"]),
            ("bsp-0", [*settings(0, 1, 0), "r_vfogReplaceBspBeams 0"]),
            ("bsp-1", [*settings(0, 1, 1), "r_vfogReplaceBspBeams 0"]),
        ):
            cmds += capture(tag, views["new4638"] if tag.startswith("bsp-") else pose, config)
            cmds += ["r_volumetricFogDlightShadows 1", "r_vfogReplaceBspBeams 1"]
        for yaw in (-30, -10, 0, 10, 30, 0):
            rotated = [*pose[:3], pose[3] + yaw, pose[4]]
            cmds += capture(f"yaw-{yaw}-{len(cmds)}", rotated, settings(0, 1, 1))
        for far in (320, 240, 160, 128, 96, 3500):
            cmds += capture(f"far{far}", pose, [*settings(0, 1, 1), f"r_volumetricFogFar {far}"])
        cmds += ["r_vfogLightVerify", "wait 8"]
        for enabled in (0, 1):
            cmds += capture(f"all-off-{enabled}", pose, [*settings(0, 0, enabled),
                            *(f"r_vfog{name} 0" for name in INPUTS)])
        return cmds

    options = SimpleNamespace(main=ROOT, output=args.output, maps=[MAP], renderer=args.renderer,
                              cache=args.cache, seed=ROOT / "build/od25/finalbody/profile.json",
                              size=(1920, 1080) if perf else (640, 360), timeout=1800,
                              commit="27K11" if args.case != "head" else "27K9 HEAD", mode="perf" if perf else "visual",
                              profile="rc", force_height=False, force_sun=False, warmup=30,
                              frames=48, paired=True, fx=False, repeats=1)
    marker = b"r_vfogFixtureBeams" if args.case == "head" else b"r_vfogFixtureBeamMix"
    runner.run(options, commands, (marker,), minimum_free=20 * 1024**2,
               prepare_home=lambda home: prepare(home, air / "air-27z-v11.pk3", args.case == "missing"),
               seed_overrides=dict(r_vfogMix=1, r_lightSceneFog=1, r_lightSceneFogScaleEnable=1,
                                   r_volumetricFogDlightShadows=1, r_bloom=1, r_depthPrepass=1,
                                   r_volumetricFog=2, r_mergeLeafSurfaces=1, r_volumetricFogFar=6400))
    home = args.output / "home/base"
    log = re.sub(r"\^[0-9]", "", (home / "qconsole.log").read_text(errors="replace"))
    if not all(f'Cvar {name} = "1"' in log for name in ("cl_paused", "sv_paused")):
        raise RuntimeError("SP pause was not confirmed")
    if not perf:
        cfg = (home / f"fog27a_0_{MAP}.cfg").read_text(encoding="ascii")
        for tag in re.findall(r"^echo 27K11_BEGIN (\S+)$", cfg, re.MULTILINE):
            if f"27K11_BEGIN {tag}" not in log or not (home / "screenshots" / f"{MAP}-{tag}.png").is_file():
                raise RuntimeError(f"Missing capture {tag}")


if __name__ == "__main__":
    main()
