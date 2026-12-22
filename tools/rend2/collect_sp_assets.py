"""Regenerate sp_assets.txt from a cold, instrumented --full campaign run."""
import argparse
from pathlib import Path
import re

from prime_sp_driver import CAMPAIGN


def collect(output):
    sections = {"common": {}}
    seen = set()
    logs = sorted(output.glob("prepare-*.log"), key=lambda path: int(path.stem.split("-")[1]))
    for log in logs:
        current = "common"
        for line in log.read_text(errors="replace").splitlines():
            if "DRIVER_BEGIN " in line:
                current = line.split()[-1]
                sections.setdefault(current, {})
                seen.clear()
            if " RECIPE " not in line:
                continue
            record = line.split(" RECIPE ", 1)[1].strip()
            if record.startswith("S "):
                _, group, index, light, snow, nomip, asset = record.split(" ", 6)
                variant = (group, index, light, snow, nomip)
                if variant in seen or asset.startswith(("<", "*")):
                    continue
                seen.add(variant)
                record = f"S {light} {snow} {nomip} {asset}"
            sections[current][record] = None

    home = output / "home/improv"
    profile = (home / "glslcache/rend2_sp_used.txt").read_text(encoding="ascii")
    lines = ["[usage]"] + [s for s in profile.splitlines() if re.fullmatch(r"\w+ \d+", s)]
    if list(sections)[1:] != CAMPAIGN or len(lines) == 1:
        raise ValueError("Expected a complete campaign and GLSL usage profile")
    for name, records in sections.items():
        lines.extend([f"[{name}]", *records])
    count = sum(s.startswith("M ") for s in lines)
    if not count or count != len(list((home / "cache/r2prepared").glob("*.r2c"))):
        raise ValueError("Incomplete record set. Use a fresh, instrumented full bake")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Installer output directory")
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    args.manifest.write_text(collect(args.output), encoding="ascii")
