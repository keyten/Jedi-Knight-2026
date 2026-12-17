"""Verify stock FX volumes and spotlight transmission in hidden, silent SP."""
import argparse
import json
from pathlib import Path
import re
import shutil
import statistics

from PIL import Image

from capture_stock_smoke import CAMERA, PACK, RECIPES, STOCK, export_board, run_hidden, screenshot


EFFECTS = {"rocket": "rocket/explosion", "thermal": "thermal/explosion", "steam": "volumetric/steam"}
TIMERS = ("Main View 0", "Froxel fog media", "Froxel fog inject", "Froxel fog integrate", "Froxel fog composite")
BEAM = "fxcam 3352 861 93 0"
SAMPLES = ("sprite", "sprite_shadow", "scatter", "shadow")
# Farther along the cone than the spawn point, above the foreground consoles.
BEAM_REGION = (562, 68, 875, 201)


def measurement(label, bench):
    return ["wait 24", f"echo RAYS_BEGIN {label}", "r_volparticles", "r_particleTest profile-reset",
            "r_particleProfile 2", "r_speeds 100", f"wait {180 if bench else 26}", "r_speeds 0",
            "r_particleTest profile-dump", "r_particleProfile 0", f"echo RAYS_END {label}"]


def spawn_test(label, number):
    commands = []
    for index in range(number):
        x = 3464 + (index % 4) * 18 - (18 if number > 1 else 0)
        z = 85 if number == 1 else 60 + (index // 4) * 18
        if label == "rocket" and number == 3:
            x, z = 3498 + 21 * index, 58 + 15 * index
        camera, distance = f"fxcam {x} 700 {z} 90", 164
        if label == "steam":
            camera = "fxcam 3338 860 75 0" if number == 1 else f"fxcam 3338 {850 + 8 * (index % 4)} {z+3} 0"
            distance = 72
        commands += [camera, "wait 4", f"fxplay {EFFECTS[label]} {distance} {93+index}"]
    waits = {"steam": 84, "rocket": 186, "thermal": 151}
    commands += [CAMERA, f"wait {waits[label]}", "fx_freeze 1", "wait 12"]
    return commands


def controls(new, quick, effects):
    commands = [*screenshot("no_beam")] if new else []
    commands += [BEAM, "wait 12", "r_spot add 440 15 8 11 7 3", "r_spot noshadow 0 1", CAMERA, "wait 55"]
    if new:
        commands += ["r_spot list", *screenshot("beam")]
    for label in effects:
        if new:
            commands += spawn_test(label, 3 if label == "rocket" else 1)
            for suffix, enabled, shadow in (("sprite", 0, 2), ("sprite_shadow", 0, 0),
                                            ("scatter", 1, 2), ("shadow", 1, 0)):
                tag = f"{label}_{suffix}"
                commands += [f"r_volumetricParticles {enabled}", f"r_volumetricSelfShadowCompare {shadow}",
                             "wait 20", *screenshot(tag), *measurement(tag, False)]
            commands += ["fx_freeze 0", "wait 440"]
        if not quick:
            for trial in (1, 2):
                commands += spawn_test(label, 8)
                if new:
                    commands += ["r_volumetricParticles 0", "r_volumetricSelfShadowCompare 2",
                                 *measurement(f"{label}_bank_{trial}_off", True), "r_volumetricParticles 1",
                                 "r_volumetricSelfShadowCompare 0"]
                commands += [*measurement(f"{label}_bank_{trial}", True), "fx_freeze 0", "wait 440"]
    return commands


def capture(args, variant, pack):
    new = variant == "volume"
    work = args.out.resolve() / variant
    home = work / "home/OpenJK"
    home.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(pack, home / PACK)
    for name in ("openjk_sp.x86_64.exe", "jagamex86_64.dll", "rdsp-rend2_x86_64.dll", "rend2_glslc.exe"):
        shutil.copyfile(args.native / name, (home if name.startswith("jagame") else work) / name)
    repo = Path(__file__).resolve().parents[2]
    shutil.copyfile(repo / "lib/SDL2/bin/x64/SDL2.dll", work / "SDL2.dll")
    assert args.base.name == "base" and sorted(p.name for p in args.base.glob("*.pk3")) == list(STOCK)
    early = dict(cl_renderer="rdsp-rend2", r_hiddenWindow=1, s_initsound=0, s_musicvolume=0, in_mouse=0,
                 in_nograb=1, r_fullscreen=0, r_offscreenPresent=1, r_swapInterval=0, r_mode=-1,
                 r_customwidth=960, r_customheight=540, r_gl43=1, fs_basepath=args.base.resolve().parent,
                 fs_homepath=home.parent, fs_game="OpenJK", r_volumetricFog=2, r_particleLighting=1,
                 r_volumetricFogTemporal=0, r_volumetricSelfShadow=2 if new else 0, r_spotLights=1,
                 r_fxDistortion=0, r_fxGpuParticles=0,
                 r_hdr=1, r_transparencySort=1, r_shaderProgramCache=1, r_shaderProgramLazy=1,
                 r_shaderCompileProcesses=0)
    settings = dict(developer=0, helpUsObi=1, sv_cheats=1, com_bootlogo=0, logfile=2, com_maxfps=120,
                    com_maxfpsUnfocused=120, com_maxfpsMinimized=120, r_autoExposure=0, r_toneMap=1,
                    r_ssr=0, r_ssgi=0, r_smaa=0, r_bloom=0, r_fxDistortion=0, r_fxGpuParticles=0,
                    con_notifytime=-1, fixedtime=16,
                    fx_modernMotion=1, r_fxFlipbook=1, r_fxSixWay=1, r_volumetricParticles=int(new),
                    fx_physicalization=0, r_volumetricSelfShadowSamples=12, r_volumetricFogHeight=1,
                    r_volumetricFogHeightBase=165, r_volumetricFogHeightOpaqueDistance=3300,
                    r_volumetricFogSunScale=0, r_volumetricFogStaticScale=.35, r_volumetricFogDlightScale=7)
    commands = ["wait 45", "devmap hoth3", "wait 125", "exitview", "cam_disable", "god 1", "notarget",
                "d_npcfreeze 1", "cg_draw2D 0", "cg_drawGun 0", "cg_thirdPerson 0", "cg_fov 75", "noclip",
                "setviewpos 3464 700 60 90", "wait 85", "developer 1", CAMERA, "wait 40",
                *(f"fxaudit {path}" for path in RECIPES), *controls(new, args.quick, args.effects),
                "echo RAYS_COMPLETE", "quit"]
    (home / "autoexec_sp.cfg").write_text("\n".join(
        [*(f'set {key} "{value}"' for key, value in settings.items()), *commands]) + "\n", encoding="ascii")
    command = [str(work / "openjk_sp.x86_64.exe")]
    for key, value in early.items():
        command.extend(("+set", key, str(value)))
    run_hidden(command, work, timeout=230)


def profile(log, label, minimum):
    window = log.split(f"RAYS_BEGIN {label}\n", 1)[1].split(f"RAYS_END {label}", 1)[0]
    stats = re.search(r"volumetric FX particles \(frame \d+\): (\d+) submitted, (\d+) rejected, (\d+) culled, "
                      r"(\d+) capped, (\d+) uploaded", window)
    assert stats, (label, window[:700])
    times = {timer: [float(t) for t in re.findall(rf"{timer}: ([\d.]+)ms", window)][5:] for timer in TIMERS}
    cpu = [(float(record) + float(submit)) / 1000 for record, submit in
           re.findall(r"PARTICLE_PROFILE\|record=([\d.]+)\|submit=([\d.]+)", window)][5:]
    assert len(times[TIMERS[0]]) >= minimum and len(cpu) >= minimum, label
    return dict(frames=len(cpu), submitted=int(stats[1]), capped=int(stats[4]), uploaded=int(stats[5]),
                cpu_main_ms=statistics.median(cpu), gpu_ms={name: round(statistics.median(values), 4)
                                                            for name, values in times.items() if values})


def analyze(args):
    variants = ("volume",) if args.quick else ("before", "volume")
    reports, photos = {}, {}
    for variant in variants:
        work = args.out / variant
        home = work / "home/OpenJK"
        status = json.loads((work / "capture-status.json").read_text())
        log = (home / "qconsole.log").read_text(errors="replace")
        assert status == {"outcome": "clean_exit", "visible_windows": []} and "not initializing." in log
        assert "RAYS_COMPLETE" in log and "FXAUDIT_ERROR" not in log and "PARTICLE_PROFILE_BUFFER_OVERFLOW" not in log
        runs = {}
        reports[variant] = dict(gpu=re.search(r"GL_RENDERER: ([^\n]+)", log)[1], profile=runs)
        for label in args.effects:
            if variant == "volume":
                for sample in SAMPLES:
                    tag = f"{label}_{sample}"
                    runs[tag] = profile(log, tag, 5)
                    with Image.open(home / "screenshots" / f"{tag}.tga") as photo:
                        photos[tag] = photo.convert("RGB")
                assert not runs[f"{label}_sprite"]["uploaded"] and not runs[f"{label}_sprite_shadow"]["uploaded"], label
                for sample in ("scatter", "shadow"):
                    assert runs[f"{label}_{sample}"]["uploaded"] > 0, (label, runs)
            if not args.quick:
                for trial in (1, 2):
                    tag = f"{label}_bank_{trial}"
                    runs[tag] = profile(log, tag, 65)
                    if variant == "volume":
                        runs[tag+"_off"] = profile(log, tag+"_off", 65)
    rows = []
    for label in args.effects:
        sprite, sprite_shadow, scatter, shadow = (photos[f"{label}_{sample}"] for sample in SAMPLES)
        rows += [(f"{label} / lit sprites", sprite_shadow, f"{label} / particle volume", shadow),
                 (f"{label} / volume scattering", scatter, f"{label} / volume + self-shadowing", shadow)]
        raw = [image.crop(BEAM_REGION).convert("L").tobytes() for image in (sprite, sprite_shadow, scatter, shadow)]
        # Subtract the height-fog light attenuation measured with zero FX volumes.
        attenuation = [(c-d) - (a-b) for a, b, c, d in zip(*raw)]
        reports["volume"][label+"_beam"] = dict(region=BEAM_REGION, mean=statistics.mean(attenuation),
                                               darker_by_4=sum(value >= 4 for value in attenuation))
    suffix = f"-{args.effect}" if args.effect else ""
    export_board(args.out / f"comparison{suffix}.png", rows)
    report_name = f"visual-results{suffix}.json" if args.quick else f"results{suffix}.json"
    (args.out / report_name).write_text(
        json.dumps(reports, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(reports))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("native", "base", "before", "pack", "out"):
        parser.add_argument(f"--{name}", type=Path, required=name == "out")
    parser.add_argument("--quick", action="store_true", help="Visual and upload checks only")
    parser.add_argument("--effect", choices=EFFECTS, help="Capture one effect")
    parser.add_argument("--analyze", action="store_true", help="Analyze previously captured footage")
    args = parser.parse_args()
    args.effects = (args.effect,) if args.effect else EFFECTS
    if not args.analyze:
        if not all((args.native, args.base, args.pack, args.quick or args.before)):
            parser.error("capture requires --native, --base, --pack, and --before unless --quick")
        capture(args, "volume", args.pack)
        if not args.quick:
            capture(args, "before", args.before)
    analyze(args)


if __name__ == "__main__":
    main()
