"""Validate and time the Rend2 ribbon draw path in a hidden, silent SP game."""
import argparse
import json
from pathlib import Path
import re
import shutil
import statistics
import sys
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rend2"))
from capture_smoke_volume import image_difference, run_hidden


RUNS = (("off", 0), ("on", 1), ("off_repeat", 0), ("on_repeat", 1))


def fixture(home):
    def trail(index, shader):
        x = 8 * (index % 3)
        y = -65 + 18 * (index % 8)
        z = -21 + 24 * (index // 8)
        return f"""Particle
{{
    flags useAlpha
    spawnFlags cheapOrgCalc cheapVelCalc
    life 5000
    shader {shader}
    origin {x} {y} {z}
    velocity {18 - 18*(index%3)} {60 + 23*(index%5)} {46 + 20*(index%4)}
    acceleration 0 0 -235
    trailHistory 3.5 400
    size
    {{
        start 1.45
    }}
    rgb
    {{
        start {0.35 + 0.13*(index%5):.2f} {0.40 + 0.12*(index%4):.2f} 1
    }}
}}
"""
    additive = "gfx/rend2/modern_fx/trail"
    alpha = "gfx/rend2/modern_fx/benchmark_alpha"
    with ZipFile(home / "zzzz_trail_batch_fixture.pk3", "w", ZIP_DEFLATED) as pack:
        pack.writestr("effects/rend2/trail_batch_front.efx", "".join(trail(i, additive) for i in range(12)))
        pack.writestr("effects/rend2/trail_batch_back.efx", "".join(trail(i, additive) for i in range(12, 24)))
        pack.writestr("effects/rend2/trail_batch_alpha.efx", "".join(trail(i, alpha) for i in range(5)))
        pack.writestr("shaders/rend2_trail_batch_fixture.shader", f"""{alpha}
{{
    cull none
    {{
        map gfx/rend2/modern_fx/trail.tga
        blendFunc GL_SRC_ALPHA GL_ONE_MINUS_SRC_ALPHA
        rgbGen vertex
        alphaGen vertex
    }}
}}
""")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--native", type=Path)
    cli.add_argument("--base", type=Path, help="Directory with only stock PK3s")
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--gl32", action="store_true")
    cli.add_argument("--reuse-captures", action="store_true", help="Analyze an existing capture directory")
    cli.add_argument("--ordered", type=int, choices=(0, 1), default=1,
                     help="Enable per-surface transparency sorting")
    args = cli.parse_args()
    run = args.out.resolve()
    if not args.reuse_captures:
        if not args.native or not args.base:
            cli.error("--native and --base are required for a new capture")
        capture(args, run)
    analyze(run, args.ordered)


def capture(args, run):
    game = Path(__file__).resolve().parents[2]
    home = run / "home" / "OpenJK"
    home.mkdir(parents=True, exist_ok=True)
    pack = game / "tools/fx/zz_modern_vfx_sample.pk3"
    shutil.copyfile(pack, home / pack.name)
    fixture(home)
    for name in ("openjk_sp.x86_64.exe", "jagamex86_64.dll", "rdsp-rend2_x86_64.dll", "rend2_glslc.exe"):
        shutil.copyfile(args.native / name, (home if name.startswith("jagame") else run) / name)
    shutil.copyfile(game / "lib/SDL2/bin/x64/SDL2.dll", run / "SDL2.dll")
    assert args.base.name == "base"
    assert sorted(p.name for p in args.base.glob("*.pk3")) == [f"assets{i}.pk3" for i in range(4)]
    early = dict(cl_renderer="rdsp-rend2", r_hiddenWindow=1, s_initsound=0, s_musicvolume=0,
                 in_mouse=0, in_nograb=1, r_fullscreen=0, r_offscreenPresent=1, r_swapInterval=0,
                 r_mode=-1, r_customwidth=960, r_customheight=540, r_gl43=int(not args.gl32),
                 fs_basepath=args.base.resolve().parent, fs_homepath=home.parent, fs_game="OpenJK",
                 r_volumetricFog=0, r_particleLighting=0, r_fxGpuParticles=0, r_hdr=1,
                 r_transparencySort=args.ordered, r_shaderProgramCache=1, r_shaderProgramLazy=1,
                 r_shaderCompileProcesses=0)
    settings = dict(developer=0, helpUsObi=1, sv_cheats=1, com_bootlogo=0, logfile=2,
                    com_maxfps=120, com_maxfpsUnfocused=120, com_maxfpsMinimized=120,
                    r_autoExposure=0, r_toneMap=1, r_ssr=0, r_ssgi=0, r_smaa=0,
                    r_captureShaderTime=1440, con_notifytime=-1, fixedtime=16,
                    fx_modernTrails=1, r_fxTrailBatching=0, fx_modernMotion=0, r_bloom=0)
    commands = ["wait 45", "devmap hoth3", "wait 110", "exitview", "cam_disable",
                "god 1", "notarget", "d_npcfreeze 1", "cg_draw2D 0", "cg_drawGun 0",
                "cg_thirdPerson 0", "cg_fov 75", "noclip", "setviewpos 3464 700 60 90",
                "wait 80", "developer 1"]

    def sample(label, enabled, waits):
        commands.extend([f"r_fxTrailBatching {enabled}", "wait 45",
                         f"screenshot_tga {label}", "wait 5", f"echo TRAIL_PROFILE_BEGIN {label}",
                         "r_particleTest profile-reset", "r_particleProfile 2", "r_speeds 100",
                         f"wait {waits}", "r_speeds 0", "r_particleTest profile-dump",
                         "r_particleProfile 0", f"echo TRAIL_PROFILE_END {label}"])

    sample("empty", 0, 140)
    commands += ["fxplay rend2/trail_batch_front 165 123", "fxplay rend2/trail_batch_back 165 124",
                 "wait 31", "fx_freeze 1", "wait 12"]
    for label, enabled in RUNS:
        sample(label, enabled, 260)
    commands += ["fx_freeze 0", "wait 720", "fxplay rend2/trail_batch_alpha 165 72",
                 "wait 31", "fx_freeze 1", "wait 12"]
    sample("alpha_off", 0, 140)
    sample("alpha_on", 1, 140)
    commands += ["echo TRAIL_CAPTURE_COMPLETE", "quit"]
    (home / "autoexec_sp.cfg").write_text("\n".join(
        [*(f'set {k} "{v}"' for k, v in settings.items()), *commands]) + "\n", encoding="ascii")
    command = [str(run / "openjk_sp.x86_64.exe")]
    for key, value in early.items():
        command.extend(("+set", key, str(value)))
    run_hidden(command, run, timeout=240)


def analyze(run, ordered):
    home = run / "home" / "OpenJK"
    log = (home / "qconsole.log").read_text(errors="replace")
    assert "TRAIL_CAPTURE_COMPLETE" in log, log[-4000:]
    assert "PARTICLE_PROFILE_BUFFER_OVERFLOW" not in log
    timing = re.compile(
        r"PARTICLE_PROFILE\|record=([\d.]+)\|submit=([\d.]+)\|sort=([\d.]+)"
        r"\|items=(\d+)\|particles=(\d+)\|depthCopies=\d+"
        r"\|polys=(\d+)\|trailMeshes=(\d+)\|trailSegments=(\d+)")
    profile = {}
    images = {}
    for label in ("empty", *(label for label, _ in RUNS), "alpha_off", "alpha_on"):
        window = log.split(f"TRAIL_PROFILE_BEGIN {label}\n", 1)[1].split(f"TRAIL_PROFILE_END {label}", 1)[0]
        records = [tuple(map(float, record)) for record in timing.findall(window)][12:]
        gpu = [float(n) for n in re.findall(r"Main View 0: ([\d.]+)ms", window)][12:]
        assert len(records) > 40 and len(gpu) > 40, (label, len(records), len(gpu))
        profile[label] = dict(frames=len(records),
                              record_us=statistics.median(r[0] for r in records),
                              sort_us=statistics.median(r[2] for r in records),
                              main_cpu_us=statistics.median(r[0]+r[1] for r in records),
                              main_gpu_ms=statistics.median(gpu),
                              draw_items=statistics.median(r[3] for r in records),
                              scene_polys=statistics.median(r[5] for r in records),
                              ribbon_meshes=statistics.median(r[6] for r in records),
                              ribbon_segments=statistics.median(r[7] for r in records))
        with Image.open(home / "screenshots" / f"{label}.tga") as image:
            images[label] = image.convert("RGB")

    assert profile["on"]["ribbon_meshes"] >= 12, profile
    assert profile["on"]["ribbon_segments"] >= 120, profile
    assert all(profile[k]["ribbon_meshes"] == 0 for k in ("off", "off_repeat", "alpha_off", "alpha_on")), profile
    assert profile["on"]["scene_polys"] < profile["off"]["scene_polys"] / 2, profile
    expected = profile["on"]["ribbon_segments"] - profile["on"]["ribbon_meshes"]
    if ordered:
        assert profile["off"]["draw_items"] - profile["on"]["draw_items"] == expected, profile

    # The fixture camera places the ribbons above Jaden's idle animation.
    # Keep full screenshots for visual review and compare only this fixed window.
    window = (360, 0, 620, 355)
    cropped = {key: img.crop(window) for key, img in images.items()}
    figures = dict(region=window,
                   off_on=image_difference(cropped["off"], cropped["on"]),
                   controls=image_difference(cropped["off"], cropped["off_repeat"]),
                   on_controls=image_difference(cropped["on"], cropped["on_repeat"]),
                   alpha=image_difference(cropped["alpha_off"], cropped["alpha_on"]),
                   visibility=image_difference(cropped["empty"], cropped["off"]))
    assert figures["visibility"]["changed_by_12"] > 500, figures
    # A different order of additive fragments can round to an adjacent code.
    for key in ("off_on", "controls", "on_controls", "alpha"):
        assert figures[key]["max_delta"] <= 1, (key, figures)
    assert profile["alpha_on"]["draw_items"] == profile["alpha_off"]["draw_items"], profile

    board = Image.new("RGB", (960, 290))
    labels = ImageDraw.Draw(board)
    for i, label in enumerate(("off", "on")):
        board.paste(images[label].resize((480, 270), Image.Resampling.LANCZOS), (i*480, 0))
        labels.text((i*480 + 9, 275), f"Ribbon batching {label}", fill="white")
    board.save(run / "review.png")
    report = dict(profile=profile, comparison=figures)
    (run / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
