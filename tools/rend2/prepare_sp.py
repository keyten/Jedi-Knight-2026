"""Build and validate an isolated Improv SP profile on Windows, using only the Python standard library."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import time

from prime_sp_driver import CAMPAIGN, ensure_idle, measure


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)


def identity(args):
    def fingerprint(path):
        stat = path.stat()
        return [str(path), stat.st_size, stat.st_mtime_ns]

    files = [args.exe, args.exe.with_name("rdsp-rend2_x86_64.dll"), args.config]
    for game in ("base", "improv"):
        files.extend(sorted((args.basepath / game).glob("*.pk3")))
    return dict(version=1, maps=args.maps, inputs=[fingerprint(p) for p in files],
                config=hashlib.sha256(args.config.read_bytes()).hexdigest())


def resume_index(names, completed):
    if completed != names[:len(completed)]:
        raise ValueError("Unexpected map sequence in checkpoint")
    return len(completed)


def install_recipes(mod, maps, source):
    # Index-only profile, plus names and image flags. Never copy program
    # binaries, GPU state or derived texture data from a developer machine.
    sections = {}
    for line in source.read_text(encoding="ascii").splitlines():
        if line.startswith("[") and line.endswith("]"):
            key = line[1:-1]
            sections[key] = []
        elif line:
            sections[key].append(line)

    target = mod / "prepare"
    target.mkdir(exist_ok=True)
    (target / "usage.txt").write_text("\n".join(sections["usage"]) + "\n", encoding="ascii")
    # The first campaign level using a generated image owns its record.
    # Include earlier shared images when starting mid-campaign or resuming.
    covered = set()
    expected = 0
    for name in maps:
        records = []
        for owner in ["common"] + CAMPAIGN[:CAMPAIGN.index(name)+1]:
            if owner not in covered:
                records.extend(s for s in sections[owner] if s.startswith("M "))
                covered.add(owner)
        expected += len(records)
        records.extend(s for s in sections[name] if not s.startswith("M "))
        (target / (name + ".txt")).write_text("\n".join(records) + "\n", encoding="ascii")
    return expected


def offline_rows(text, maps):
    if re.search(r"ERROR:|GLSL shader (compile|link) error|Server Initialization|client CG_INIT call", text):
        raise ValueError("Unexpected error or gameplay initialization during offline preparation")
    parts = text.split("DRIVER_BEGIN ")[1:]
    if [s.splitlines()[0].strip() for s in parts] != maps:
        raise ValueError("Incomplete offline level list")
    rows = []
    for name, part in zip(maps, parts):
        ready = re.findall(r"OFFLINE_READY (\w+) (\d+) ms", part)
        work = re.findall(r"OFFLINE_ASSETS (\w+) (\d+) pairs (\d+) batches (\d+) workers (\d+) ms", part)
        warm = re.findall(r"driver warmup submitted (\d+) surfaces in (\d+) views \((\d+) ms\)", part)
        if (len(ready) != 1 or ready[0][0] != name or len(work) != 1 or work[0][0].lower() != name.lower()
                or len(warm) != 1 or not all(map(int, warm[0][:2])) or "DRIVER_DONE " + name not in part):
            raise ValueError("Missing offline renderer data for " + name)
        _, pairs, batches, workers, ms = work[0]
        surfaces, views, warm_ms = warm[0]
        rows.append(dict(map=name, load_ms=int(ready[0][1]), pairs=int(pairs), batches=int(batches),
                         workers=int(workers), assets_ms=int(ms), surfaces=int(surfaces),
                         views=int(views), warm_ms=int(warm_ms)))
    return rows


def command(args, home, bake):
    settings = dict(fs_basepath=args.basepath, fs_homepath=home, fs_game="improv",
                    cl_renderer="rdsp-rend2", r_hiddenWindow=1, r_offscreenPresent=1,
                    r_fullscreen=0, s_initsound=0, in_mouse=0, logfile=2, r_loadProfile=1,
                    com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0,
                    r_swapInterval=0, r_shaderProgramCache=1, r_shaderDrawPrewarm=1,
                    r_genNormalMapsLazy=0, r_preparedMaterials=2 if bake else 1)
    if bake and not getattr(args, "full", False):
        settings["cl_prepareSP"] = 1
    cmd = [str(args.exe)]
    for key, value in settings.items():
        cmd.extend(["+set", key, str(value)])
    return cmd + ["+exec", "prepare-sp.cfg"]


def observations(text, maps):
    rows = list(measure(text, maps))
    for row, section in zip(rows, text.split("DRIVER_BEGIN ")[1:]):
        counters = re.findall(r"material DDC: (\d+) hits, (\d+) misses, (\d+) invalid, (\d+) writes", section)
        for i, field in enumerate(("hits", "misses", "invalid", "writes")):
            row[field] = sum(int(c[i]) for c in counters)
        row["bevel_hit"] = int("bevel: cache hit" in section)
    return rows


def program_keys(path):
    # glslCacheFileHeader_t and glslCacheFileEntry_t in tr_glsl.cpp.
    # Generation and last-used fields change even on a pure cache hit.
    header = struct.Struct("<4sIQII")
    entry = struct.Struct("<QIIIIQ")
    size = path.stat().st_size
    keys = set()
    with path.open("rb") as src:
        def read(layout):
            data = src.read(layout.size)
            if len(data) != layout.size:
                raise ValueError("Truncated GLSL cache")
            return layout.unpack(data)

        magic, version, _, _, count = read(header)
        if magic != b"R2GC" or version != 2 or not count:
            raise ValueError("Unsupported or empty GLSL cache")
        for _ in range(count):
            key, _, length, _, locations, _ = read(entry)
            if not length or src.tell() + length + 4 * locations > size:
                raise ValueError("Invalid GLSL cache entry")
            keys.add(key)
            src.seek(length + 4 * locations, os.SEEK_CUR)
    return keys


def validate(text, rows):
    if any(r["invalid"] or r["writes"] for r in rows) or not sum(r["hits"] for r in rows):
        raise ValueError("Prepared materials failed validation")
    if not re.search(r"GLSL cache: [1-9]\d* from .*?, 0 compiled and stored, 0 rejected", text):
        raise ValueError("Incomplete GLSL startup cache")
    if re.search(r"normal maps: \d+ lookups, [1-9]\d* generated|bevel: generated", text):
        raise ValueError("A level rebuilt cached assets")
    if re.search(r"GLSL: [1-9]\d* of \d+ programs linked in", text):
        raise ValueError("Verification required shader compiler helpers")
    for built, cached in re.findall(r"lightall permutations for this level, (\d+) built \((\d+) from cache", text):
        if built != cached:
            raise ValueError("Uncached lightall variants during verification")


def run(args, state, phase):
    bake = phase == "prepare"
    names = args.maps
    offset = resume_index(names, state["done"]) if bake else 0
    home = args.output / "home"
    mod = home / "improv"
    log = mod / "qconsole.log"
    cfg = mod / "openjk_sp.cfg"
    mod.mkdir(parents=True, exist_ok=True)
    ensure_idle(args.exe)
    cache = mod / "glslcache/rend2_sp.bin"
    if not bake:
        previous_keys = program_keys(cache)
    offline = bake and not args.full
    if offline:
        expected = install_recipes(mod, names[offset:], args.recipe)
    commands = ["fixedtime 16"]
    for name in names[offset:]:
        if offline:
            commands.extend([f"echo DRIVER_BEGIN {name}", f"prepareWorld {name}", f"echo DRIVER_DONE {name}"])
            continue
        commands.extend([f"echo DRIVER_BEGIN {name}", f"devmap {name}", "com_speeds 1",
                         "wait 48", "com_speeds 0", f"echo DRIVER_DONE {name}"])
    (mod / "prepare-sp.cfg").write_text("\n".join(commands + ["quit", ""]), encoding="ascii")
    if cfg.exists() and cfg.read_bytes() != args.config.read_bytes():
        # Preserve any local settings (or config left by an interrupted run).
        backup = args.output / ("previous-%d.cfg" % time.time_ns())
        shutil.copyfile(cfg, backup)
        print("Saved previous configuration:", backup)
    shutil.copyfile(args.config, cfg)
    log.write_bytes(b"")
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    path = args.output / "state.json"
    attempt = args.output / f"{phase}-{len(state['attempts'])+1}"
    state["verified"] = False
    write_json(path, state)
    start = time.monotonic()
    print(phase, "starting SP", flush=True)
    completed = []
    next_notice = 30
    with attempt.with_suffix(".stdout").open("wb") as stdout:
        child = subprocess.Popen(command(args, home, bake), cwd=home, startupinfo=startup,
                                 stdout=stdout, stderr=subprocess.STDOUT)
        try:
            while True:
                code = child.poll()
                text = log.read_text(errors="replace")
                marker = r"OFFLINE_READY (\w+) \d+ ms\r?\n" if offline else r"DRIVER_DONE (\w+)\r?\n"
                found = re.findall(marker, text)
                if len(found) > len(completed):
                    resume_index(names[offset:], found)
                    completed = found
                    n = len(found) + offset
                    print(f"{phase} {n}/{len(names)} {found[-1]} {time.monotonic()-start:.1f}s", flush=True)
                    if bake:
                        # Repeat the last level if shutdown or its cache flush failed.
                        state["done"] = names[:n-1]
                        write_json(path, state)
                seconds = time.monotonic() - start
                if seconds >= next_notice:
                    index = offset + len(found)
                    stage = names[index] if index < len(names) else "shutdown"
                    print(f"{phase} {seconds:.0f}s, waiting for {stage}", flush=True)
                    next_notice += 30
                if code is not None:
                    if code:
                        raise RuntimeError(f"SP exited with {code}, see {attempt}.log")
                    break
                if seconds > 10800:
                    raise RuntimeError("SP exceeded three hours. Check the log before retrying with --resume")
                # Baking can write a 128 MiB pair at once. Verification only
                # needs headroom for logs, saves and program-cache metadata.
                reserve = 384 if bake else 128
                if shutil.disk_usage(home).free < reserve * 1024**2:
                    raise RuntimeError(f"Under {reserve} MiB free. Free space and retry with --resume")
                time.sleep(1)
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait()
            elapsed = round(time.monotonic()-start, 2)
            state["attempts"].append(dict(phase=phase, seconds=elapsed))
            shutil.copyfile(log, attempt.with_suffix(".log"))
            shutil.copyfile(args.config, cfg)
            write_json(path, state)
    rows = (offline_rows if offline else observations)(text, names[offset:])
    with attempt.with_suffix(".csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    if not (mod / "glslcache/rend2_sp.bin").stat().st_size:
        raise ValueError("Empty program cache")
    if not any((mod / "cache/r2prepared").glob("*.r2c")):
        raise ValueError("Missing materials")
    if offline:
        count = sum(1 for _ in (mod / "cache/r2prepared").glob("*.r2c"))
        if count < expected:
            raise ValueError(f"Only {count} of {expected} expected materials. Check assets or run --full in a new output")
    if bake:
        state["done"] = names
    else:
        validate(text, rows)
        added = program_keys(cache) - previous_keys
        if added:
            raise ValueError(f"Gameplay compiled {len(added)} additional GLSL programs")
        state["verified"] = True
    write_json(path, state)
    print(phase, elapsed, "seconds", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("exe", "config", "basepath", "output"):
        parser.add_argument("--"+key, type=lambda s: Path(s).resolve(), required=True)
    parser.add_argument("--maps", nargs="+", choices=CAMPAIGN, default=CAMPAIGN)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--full", action="store_true", help="Use full gameplay loads for unlisted mod assets")
    parser.add_argument("--verify", action="store_true", help="Also benchmark real SP loads after the offline bake")
    args = parser.parse_args()
    if os.name != "nt" or not (args.basepath / "base").is_dir():
        parser.error("Expected Windows and a basepath containing base")
    if any(p == args.basepath or args.basepath in p.parents for p in (args.output, args.exe)):
        parser.error("Keep build and output outside the game installation")
    if len(set(args.maps)) != len(args.maps):
        parser.error("Duplicate maps")
    inputs = identity(args)
    args.recipe = Path(__file__).with_name("sp_assets.txt")
    if not args.full:
        inputs["recipe"] = hashlib.sha256(args.recipe.read_bytes()).hexdigest()
    path = args.output / "state.json"
    if args.resume or args.verify_only:
        state = json.loads(path.read_text(encoding="utf-8"))
        if state["inputs"] != inputs:
            parser.error("Inputs changed. Use a new output directory")
    else:
        args.output.mkdir(parents=True)
        state = dict(inputs=inputs, attempts=[], done=[], verified=False)
        write_json(path, state)
    if state["done"] != args.maps:
        if args.verify_only:
            parser.error("Preparation incomplete")
        run(args, state, "prepare")
    if args.verify or args.verify_only or args.full:
        run(args, state, "verify")
    print("Ready:", args.output / "home")
    print(subprocess.list2cmdline([str(args.exe), "+set", "fs_basepath", str(args.basepath),
                                   "+set", "fs_homepath", str(args.output / "home"),
                                   "+set", "fs_game", "improv", "+set", "cl_renderer", "rdsp-rend2",
                                   "+set", "r_preparedMaterials", "1"]))


if __name__ == "__main__":
    main()
