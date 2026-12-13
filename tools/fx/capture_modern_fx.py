"""Run stock Jedi Academy SP with the original VFX sample pack and capture it."""
import argparse
import json
from pathlib import Path
import re
import shutil
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rend2"))
from capture_smoke_volume import image_difference, run_hidden
from PIL import Image, ImageDraw

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--native", type=Path, required=True)
parser.add_argument("--base", type=Path, required=True)
parser.add_argument("--pack", type=Path, required=True)
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--gl32", action="store_true", help="Use the OpenGL 3.2 renderer policy")
parser.add_argument("--stage", choices=("motion", "atlas", "light", "world", "trail", "gpu", "preview"), required=True)
args = parser.parse_args()
root = args.out.resolve()
run = root / args.stage
home = run / "home" / "OpenJK"
home.mkdir(parents=True, exist_ok=True)
# Named screenshots can be replaced during repeat runs.
stock = args.base.resolve().parent
assert args.base.name == 'base' and sorted(p.name for p in args.base.glob('*.pk3')) == [f'assets{i}.pk3' for i in range(4)]
shutil.copyfile(args.pack, home / "zzzz_rend2_modern_fx.pk3")
for name in ("openjk_sp.x86_64.exe", "jagamex86_64.dll", "rdsp-rend2_x86_64.dll", "rend2_glslc.exe"):
    shutil.copyfile(args.native / name, (home if name.startswith("jagame") else run) / name)
shutil.copyfile(Path(__file__).resolve().parents[2] / "lib/SDL2/bin/x64/SDL2.dll", run / "SDL2.dll")

early = dict(cl_renderer="rdsp-rend2", r_hiddenWindow=1, s_initsound=0, s_musicvolume=0,
             in_mouse=0, in_nograb=1, r_fullscreen=0, r_offscreenPresent=1, r_swapInterval=0,
             r_mode=-1, r_customwidth=960, r_customheight=540, r_gl43=int(not args.gl32),
             fs_basepath=stock, fs_homepath=home.parent, fs_game="OpenJK",
             r_fog=0, r_volumetricFog=2 if args.stage == "light" else 0, r_particleLighting=int(args.stage == "light"), r_fxGpuParticles=1,
             r_shaderProgramCache=1, r_shaderProgramLazy=1, r_shaderCompileProcesses=0)
switches = {
    "motion": ("fx_modernMotion", "1", "rend2/modern_smoke"),
    "atlas": ("r_fxFlipbook", "1", "rend2/modern_smoke"),
    "light": ("r_fxSixWay", "1", "rend2/modern_light"),
    "world": ("fx_modernWorld", "1", "rend2/modern_smoke"),
    "trail": ("fx_modernTrails", "1", "rend2/modern_trail"),
    "gpu": ("r_fxGpuParticleRange", "1", "rend2/modern_impact_metal"),
    "preview": ("fx_modernMotion", "1", "rend2/modern_smoke"),
}
switch, enabled, effect = switches[args.stage]
disabled = "0"
settings = dict(developer=0, helpUsObi=1, sv_cheats=1, com_bootlogo=0, logfile=2,
                com_maxfps=60, com_maxfpsUnfocused=60, com_maxfpsMinimized=60,
                r_hdr=1, r_autoExposure=0, r_toneMap=1, r_ssr=0, r_ssgi=0,
                r_smaa=0, con_notifytime=-1, fixedtime=16, r_captureShaderTime=1440, r_particleVolume=0, r_particleCulling=1,
                r_bloom=0, r_fxLayering=0, r_fxLights=0, r_fxDistortion=0,
                r_particleLightingScale=.32, r_fxGpuParticlesCompare=int(args.stage != "gpu") * 2, r_fxGpuParticleRange=0, r_fxSixWay=0, fx_modernTrails=0,
                fx_modernWorld=0, fx_modernMotion=0,
                r_fxFlipbook=int(args.stage in ("light", "world")), fx_modernWind="14 0 0")
commands = ["wait 40", "devmap hoth3", "wait 100", "exitview", "cam_disable",
            "god 1", "notarget", "d_npcfreeze 1", "cg_draw2D 0", "cg_drawGun 0",
            "cg_thirdPerson 0", "cg_fov 75", "noclip", "setviewpos 3464 700 60 90", "wait 80", "developer 1"]

for label, value in (("off", disabled), ("on", enabled), ("off_repeat", disabled)):
    commands += [f'{switch} {value}', 'wait 310', f'fxplay {effect} 126 93']
    if args.stage == "preview":
        curve = "reset" if label != "on" else '"0 1 .1 1.8 1 1"'
        commands += [f"fxcurve size {curve}", "fxstep 96", "wait 18"]
    else:
        commands += ["wait 5" if args.stage == "gpu" else "wait 22"]
    if args.stage == "world":
        commands += ["fxpulse 88 240 720", "wait 12"]
    commands += [f"screenshot_tga {args.stage}-{label}", "fx_freeze 0", "wait 105",
                 f"echo VFX_PROFILE_START {label}", "r_speeds 100", "r_particleProfile 1"]
    for i in range(7):
        commands += [f'fxplay {effect} 126 {i + 93}', 'wait 16']
        if args.stage == "world":
            commands += ["fxpulse 88 240 720"]
    commands += ["r_speeds 0", "r_particleProfile 0", f"echo VFX_PROFILE_END {label}"]
commands += ["echo MODERN_VFX_CAPTURE_COMPLETE", "quit"]
(home / "autoexec_sp.cfg").write_text("\n".join(
    [*(f'set {k} "{v}"' for k, v in settings.items()), *commands]) + "\n", encoding="ascii")
command = [str(run / "openjk_sp.x86_64.exe")]
for key, value in early.items():
    command.extend(("+set", key, str(value)))
run_hidden(command, run, timeout=260)
log = (home / "qconsole.log").read_text(errors="replace")
assert "MODERN_VFX_CAPTURE_COMPLETE" in log, log[-4000:]
def median(window, pattern):
    samples = [float(value) for value in re.findall(pattern, window)]
    return statistics.median(samples) if samples else None

profile = {}
for label in ("off", "on", "off_repeat"):
    window = log.split(f"VFX_PROFILE_START {label}\n", 1)[1].split(f"VFX_PROFILE_END {label}", 1)[0]
    records = re.findall(r"PARTICLE_PROFILE\|record=([\d.]+)\|submit=([\d.]+)\|sort=([\d.]+)\|items=(\d+)\|particles=(\d+)", window)
    assert records, window[-2000:]
    profile[label] = {
        "frames": len(records),
        "renderer_cpu_main_us_median": statistics.median(float(r[0]) + float(r[1]) for r in records),
        "particle_draws_median": statistics.median(int(r[4]) for r in records),
        "gpu_main_ms_median": median(window, r"Main View 0: ([\d.]+)ms"),
        "gpu_fx_ms_median": median(window, r"FX upgrades: ([\d.]+)ms"),
    }
(run / "profile.json").write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
images = []
for label in ("off", "on", "off_repeat"):
    filename = home / "screenshots" / f"{args.stage}-{label}.tga"
    with Image.open(filename) as capture:
        images.append(capture.convert("RGB"))
board = Image.new("RGB", (960, 288))
labels = ImageDraw.Draw(board)
for i, (label, frame) in enumerate(zip(("off", "on"), images)):
    board.paste(frame.resize((480, 270), Image.Resampling.LANCZOS), (480*i, 0))
    labels.text((480*i + 8, 273), label, fill="white")
board.save(run / "review.png")
comparison = dict(off_on=image_difference(images[0], images[1]),
                  off_repeat=image_difference(images[0], images[2]))
(run / "comparison.json").write_text(json.dumps(comparison, indent=2) + "\n", encoding="utf-8")
print(json.dumps(profile))
