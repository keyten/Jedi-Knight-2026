"""Prime NVIDIA's local OpenGL cache with hidden OpenJK SP loads on Windows.

Use a separate SP build directory with its runtime DLLs. --basepath contains
the game data, --profile contains improv/glslcache and improv/cache, and
--config is the matching openjk_sp.cfg. Only the new output directory is
used as fs_homepath. Driver entries stay local to this machine and driver.
"""
import argparse
import csv
from pathlib import Path
import re
import os
import shutil
import subprocess

CAMPAIGN = """yavin1b academy1 academy2 academy3 academy4 academy5 academy6
hoth2 hoth3 kor1 kor2 t1_danger t1_fatal t1_inter t1_rail t1_sour t1_surprise
t2_CoT t2_dpred t2_Port t2_rancor t2_rogue t2_trip t2_wedge t3_bounty
t3_byss t3_hevil t3_rift t3_stamp taspir1 taspir2 vjun1 vjun2 vjun3 yavin1 yavin2""".split()


def measure(log, maps):
    sections = log.split("DRIVER_BEGIN ")[1:]
    if [s.splitlines()[0].strip() for s in sections] != maps:
        raise ValueError("Unexpected map sequence")
    if re.search(r"ERROR:|GLSL shader (compile|link) error", log):
        raise ValueError("Engine errors in qconsole.log")
    for name, section in zip(maps, sections):
        part, end, _ = section.partition("DRIVER_DONE " + name)
        warm = re.findall(r"driver warmup submitted (\d+) surfaces in (\d+) views \((\d+) ms\)", part)
        total = re.findall(r"local map total\s+(\d+) ms", part)
        if not end or len(warm) != 1 or len(total) != 1:
            raise ValueError(f"Incomplete warmup for {name}")
        surfaces, views, elapsed = map(int, warm[0])
        # The first com_speeds record after registration includes loading.
        frames = [int(x) for x in re.findall(r"fr:\d+ all:\s*(\d+)", part.split("local map total")[1])][1:]
        if not surfaces or not views or len(frames) < 2:
            raise ValueError(f"Missing draws or early frames for {name}")
        yield dict(map=name, surfaces=surfaces, views=views, warm_ms=elapsed,
                   load_ms=int(total[0]), first_ms=frames[0], second_ms=frames[1],
                   samples=len(frames), worst_ms=max(frames))


def ensure_idle(exe):
    # Overlapping SP instances can get different NVIDIA cache files.
    tasklist = Path(os.environ["SystemRoot"]) / "System32/tasklist.exe"
    data = subprocess.check_output(
        [str(tasklist), "/FO", "CSV", "/NH"],
        encoding="mbcs", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
    )
    for row in csv.reader(data.splitlines()):
        if row and (row[0].lower().startswith("openjk_sp.") or row[0].lower() == exe.name.lower()):
            raise RuntimeError(f"Another SP process is active ({row[0]}). Retry after it exits.")


def run(args, label):
    ensure_idle(args.exe)
    if label == 'prime':
        args.output.mkdir(parents=True)
    home = args.output / label
    mod = home / "improv"
    mod.mkdir(parents=True)
    shutil.copyfile(args.config, mod / "openjk_sp.cfg")
    # tr_bevel reads the native home path. Other caches use the engine's
    # search path so the large prepared textures need no extra disk copy.
    bevel = mod / "cache/bevel"
    bevel.mkdir(parents=True)
    for name in args.maps:
        source = args.profile / "improv/cache/bevel" / (name + ".bnc")
        if source.is_file():
            shutil.copyfile(source, bevel / source.name)
    commands = ["fixedtime 16"]
    for name in args.maps:
        commands.extend([f"echo DRIVER_BEGIN {name}", f"devmap {name}",
                         "com_speeds 1", "wait 48", "com_speeds 0",
                         f"echo DRIVER_DONE {name}"])
    (mod / "driver-pass.cfg").write_text("\n".join(commands + ["quit", ""]), encoding="ascii")
    settings = dict(fs_basepath=args.basepath, fs_cdpath=args.profile,
                    fs_homepath=home, fs_game="improv", cl_renderer="rdsp-rend2",
                    r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0,
                    in_mouse=0, s_initsound=0, logfile=2, r_loadProfile=1,
                    com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0,
                    r_swapInterval=0, r_preparedMaterials=1, r_shaderDrawPrewarm=1)
    cmd = [str(args.exe)]
    for key, value in settings.items():
        cmd.extend(["+set", key, str(value)])
    cmd.extend(["+exec", "driver-pass.cfg"])
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    print(f"{label}  {home}", flush=True)
    with (home / "stdout.log").open("wb") as out:
        subprocess.run(cmd, cwd=home, startupinfo=startup, stdout=out,
                       stderr=subprocess.STDOUT, check=True, timeout=5400)
    log = (mod / "qconsole.log").read_text(errors="replace")
    rows = list(measure(log, args.maps))
    with (home / "timings.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("map warm_ms load_ms worst_ms", flush=True)
    for row in rows:
        print(row["map"], row["warm_ms"], row["load_ms"], row["worst_ms"], flush=True)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("exe", "basepath", "profile", "config", "output"):
        parser.add_argument("--" + key, type=lambda s: Path(s).resolve(), required=True)
    parser.add_argument("--maps", nargs="+", choices=CAMPAIGN, default=CAMPAIGN)
    parser.add_argument("--verify", action="store_true", help="Repeat in another fresh home and process")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("This SP launcher requires Windows")
    for item in (args.exe, args.config, args.basepath / "base",
                 args.profile / "improv/glslcache", args.profile / "improv/cache/r2prepared"):
        if not item.exists():
            parser.error(f"Missing {item}")
    if not args.exe.is_file() or not args.config.is_file():
        parser.error("Expected an SP executable and a config file")
    for path in (args.output, args.exe):
        if args.basepath == path or args.basepath in path.parents:
            parser.error("Keep the build and output outside the game installation")
    if args.profile in args.output.parents:
        parser.error("Keep output outside the source profile")
    if args.output.exists():
        parser.error("Choose a new output directory for each experiment")
    first = run(args, "prime")
    if args.verify:
        second = run(args, "verify")
        for a, b in zip(first, second):
            if (a["surfaces"], a["views"]) != (b["surfaces"], b["views"]):
                raise ValueError(f"Warmup coverage changed for {a['map']}")


if __name__ == "__main__":
    main()
