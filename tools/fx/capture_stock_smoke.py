"""Capture and time the replacement PK3 against its unmodified source EFX in hidden SP."""
import argparse
import json
from pathlib import Path
import re
import shutil
import statistics
import sys

from PIL import Image, ImageDraw

from build_stock_smoke_pk3 import PACK, RECIPES, STOCK

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rend2"))
from capture_smoke_volume import image_difference, run_hidden


BLOWS = {"rocket": "rocket/explosion", "thermal": "thermal/explosion"}
CAMERA = "fxcam 3464 700 60 90"
STEAM_NOZZLE = "fxcam 3338 860 63 0"
PHOTOS = ("rocket_flash", "rocket_smoke", "rocket_late", "thermal_flash", "thermal_smoke",
          "thermal_late", "steam_start", "steam_cloud", "steam_flat", "steam_lit", "steam_static", "map_steam")
LOADS = ("idle", "blast_bank", "steam_bank", "blast_bank_repeat", "steam_bank_repeat")
WINDOWS = (*LOADS, "steam_bank_flat", "steam_bank_static")
TIMING = re.compile(r"PARTICLE_PROFILE\|record=([\d.]+)\|submit=([\d.]+)\|sort=([\d.]+)"
                    r"\|items=(\d+)\|particles=(\d+)")


def screenshot(label):
    return [f"screenshot_tga {label}", "wait 4"]


def visual_commands():
    commands = ["fxcam 3464 700 64 147 -12", "wait 72", *screenshot("map_steam"), CAMERA, "wait 24"]
    for label, effect in BLOWS.items():
        commands += [f"fxplay {effect} 164 93", "wait 18", *screenshot(f"{label}_flash"),
                     "wait 65", *screenshot(f"{label}_smoke"), "wait 73", *screenshot(f"{label}_late"),
                     "wait 405"]
    commands += [STEAM_NOZZLE, "wait 4", "fxplay volumetric/steam 72 93", CAMERA, "wait 35",
                 *screenshot("steam_start"), "wait 45", *screenshot("steam_cloud"), "fx_freeze 1",
                 "r_fxSixWay 0", "wait 8", *screenshot("steam_flat"), "r_fxSixWay 1", "wait 8",
                 *screenshot("steam_lit"), "r_fxFlipbook 0", "wait 8", *screenshot("steam_static"),
                 "r_fxFlipbook 1", "fx_freeze 0", "wait 240"]
    return commands


def profile_commands():
    commands = []

    def sample(label):
        commands.extend(["wait 18", f"echo STOCK_SMOKE_BEGIN {label}", "r_particleTest profile-reset",
                         "r_particleProfile 2", "r_speeds 100", "wait 220", "r_speeds 0",
                         "r_particleTest profile-dump", "r_particleProfile 0", f"echo STOCK_SMOKE_END {label}"])

    for label in LOADS:
        if label.startswith("blast"):
            for index in range(12):
                x, z = 3410 + 27 * (index % 5), 32 + 21 * (index // 5)
                effect = tuple(BLOWS.values())[index % 2]
                commands += [f"fxcam {x} 700 {z} 90", "wait 4", f"fxplay {effect} 165 {100+index}"]
            commands += [CAMERA, "wait 154"]
        elif label.startswith("steam"):
            for index in range(12):
                y, z = 800 + 40 * (index % 4), 29 + 24 * (index // 4)
                commands += [f"fxcam 3338 {y} {z} 0", "wait 4", f"fxplay volumetric/steam 72 {200+index}"]
            commands += [CAMERA, "wait 65"]
        commands += ["fx_freeze 1"]
        sample(label)
        if label == "steam_bank_repeat":
            commands += ["r_fxSixWay 0"]
            sample("steam_bank_flat")
            commands += ["r_fxFlipbook 0"]
            sample("steam_bank_static")
            commands += ["r_fxSixWay 1", "r_fxFlipbook 1"]
        commands += ["fx_freeze 0", "wait 410"]
    return commands


def capture(args, variant, pack):
    root = args.out.resolve() / variant
    home = root / "home/OpenJK"
    home.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(pack, home / PACK)
    for name in ("openjk_sp.x86_64.exe", "jagamex86_64.dll", "rdsp-rend2_x86_64.dll", "rend2_glslc.exe"):
        shutil.copyfile(args.native / name, (home if name.startswith("jagame") else root) / name)
    repo = Path(__file__).resolve().parents[2]
    shutil.copyfile(repo / "lib/SDL2/bin/x64/SDL2.dll", root / "SDL2.dll")
    assert args.base.name == "base" and sorted(p.name for p in args.base.glob("*.pk3")) == list(STOCK)
    early = dict(cl_renderer="rdsp-rend2", r_hiddenWindow=1, s_initsound=0, s_musicvolume=0,
                 in_mouse=0, in_nograb=1, r_fullscreen=0, r_offscreenPresent=1, r_swapInterval=0,
                 r_mode=-1, r_customwidth=960, r_customheight=540, r_gl43=1,
                 fs_basepath=args.base.resolve().parent, fs_homepath=home.parent, fs_game="OpenJK",
                 r_volumetricFog=2, r_particleLighting=1, r_volumetricFogTemporal=0, r_hdr=1,
                 r_transparencySort=1, r_shaderProgramCache=1, r_shaderProgramLazy=1, r_shaderCompileProcesses=0)
    settings = dict(developer=0, helpUsObi=1, sv_cheats=1, com_bootlogo=0, logfile=2,
                    com_maxfps=120, com_maxfpsUnfocused=120, com_maxfpsMinimized=120,
                    r_autoExposure=0, r_toneMap=1, r_ssr=0, r_ssgi=0, r_smaa=0, r_bloom=0,
                    con_notifytime=-1, fixedtime=16, fx_modernMotion=1, r_fxFlipbook=1, r_fxSixWay=1)
    commands = ["wait 45", "devmap hoth3", "wait 120", "exitview", "cam_disable", "god 1", "notarget",
                "d_npcfreeze 1", "cg_draw2D 0", "cg_drawGun 0", "cg_thirdPerson 0", "cg_fov 75", "noclip",
                "setviewpos 3464 700 60 90", "wait 80", "developer 1", CAMERA, "wait 40",
                *(f"fxaudit {effect}" for effect in RECIPES), *visual_commands()]
    if not args.visual_only:
        commands += profile_commands()
    commands += ["echo STOCK_SMOKE_CAPTURE_COMPLETE", "quit"]
    (home / "autoexec_sp.cfg").write_text("\n".join(
        [*(f'set {k} "{v}"' for k, v in settings.items()), *commands]) + "\n", encoding="ascii")
    command = [str(root / "openjk_sp.x86_64.exe")]
    for key, value in early.items():
        command.extend(("+set", key, str(value)))
    run_hidden(command, root, timeout=220)


def analyze(args):
    output = args.out.resolve()
    images, report = {}, {}
    for variant in ("original", "updated"):
        home = output / variant / "home/OpenJK"
        log = (home / "qconsole.log").read_text(errors="replace")
        assert "STOCK_SMOKE_CAPTURE_COMPLETE" in log, log[-2000:]
        assert "FXAUDIT_ERROR" not in log and "PARTICLE_PROFILE_BUFFER_OVERFLOW" not in log
        assert "not initializing." in log, "audio must be disabled"
        status = json.loads((home.parents[1] / "capture-status.json").read_text())
        assert status == {"outcome": "clean_exit", "visible_windows": []}, status
        parsed = dict(re.findall(r"FXAUDIT_END\|effects/(.*?)\.efx\|(\d+)", log))
        assert all(name in parsed for name in RECIPES), parsed
        report[variant] = dict(gpu=re.search(r"GL_RENDERER: ([^\n]+)", log).group(1),
                               primitives=parsed, hidden_spawn=status, profile={})
        for label in (() if args.visual_only else WINDOWS):
            window = log.split(f"STOCK_SMOKE_BEGIN {label}\n", 1)[1].split(f"STOCK_SMOKE_END {label}", 1)[0]
            records = [tuple(map(float, row)) for row in TIMING.findall(window)][10:]
            gpu = [float(t) for t in re.findall(r"Main View 0: ([\d.]+)ms", window)][10:]
            assert len(records) >= 40 and len(gpu) >= 40, (variant, label, len(records), len(gpu))
            report[variant]["profile"][label] = dict(frames=len(records),
                main_gpu_ms=statistics.median(gpu), front_record_us=statistics.median(r[0] for r in records),
                main_cpu_us=statistics.median(r[0]+r[1] for r in records), draw_items=statistics.median(r[3] for r in records),
                particles=statistics.median(r[4] for r in records))
        images[variant] = {}
        for label in PHOTOS:
            with Image.open(home / "screenshots" / f"{label}.tga") as shot:
                images[variant][label] = shot.convert("RGB")
    assert report["original"]["primitives"] == report["updated"]["primitives"]
    report["six_way_toggle"] = {variant: image_difference(photos["steam_flat"], photos["steam_lit"])
                                for variant, photos in images.items()}
    report["flipbook_toggle"] = {variant: image_difference(photos["steam_static"], photos["steam_lit"])
                                 for variant, photos in images.items()}
    export_board(output / "comparison.png", [
        (f"{label.replace('_', ' ')} / original", images["original"][label],
         f"{label.replace('_', ' ')} / PK3", images["updated"][label])
        for label in ("rocket_smoke", "rocket_late", "thermal_smoke", "thermal_late", "steam_cloud", "map_steam")])
    export_board(output / "material-controls.png", [
        ("Flipbook", images["updated"]["steam_flat"], "Flipbook + six-way", images["updated"]["steam_lit"]),
        ("Still frame", images["updated"]["steam_static"], "Flipbook + six-way", images["updated"]["steam_lit"])])
    (output / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


def export_board(path, rows):
    width, height = 480, 270
    stride = height + 22
    board = Image.new("RGB", (width * 2, stride * len(rows)), "#20262d")
    draw = ImageDraw.Draw(board)
    for i, row in enumerate(rows):
        for column in range(2):
            label, image = row[column*2:column*2+2]
            x, y = column * width, i * stride
            draw.text((x + 10, y + 5), label, fill="white")
            board.paste(image.resize((width, height), Image.Resampling.LANCZOS), (x, y + 22))
    board.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("native", "base", "baseline", "pack", "out"):
        parser.add_argument(f"--{name}", type=Path, required=name == "out")
    parser.add_argument("--visual-only", action="store_true")
    parser.add_argument("--reuse-captures", action="store_true")
    args = parser.parse_args()
    if not args.reuse_captures:
        if not all((args.native, args.base, args.baseline, args.pack)):
            parser.error("new captures require --native, --base, --baseline and --pack")
        for variant, pack in (("original", args.baseline), ("updated", args.pack)):
            capture(args, variant, pack)
    analyze(args)


if __name__ == "__main__":
    main()
