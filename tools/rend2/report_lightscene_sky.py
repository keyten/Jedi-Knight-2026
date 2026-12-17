"""Summarize isolated LightScene runs from qconsole.log, including camera motion."""
import argparse
from pathlib import Path
import re
from statistics import median


def fields(line):
    return dict(re.findall(r"(\w+)=([^ ]+)", line))


def summarize(folder):
    log = (folder / "home/base/qconsole.log").read_text(errors="replace")
    if "SKY_TEST_DONE" not in log:
        raise ValueError(f"Incomplete run in {folder}")
    for block in log.split("SKY_TEST_")[1:-1]:
        name = block.splitlines()[0].strip()
        main = re.findall(r"Main View \d+: ([0-9.]+)ms Depth prepass: ([0-9.]+)ms", block)
        if main:
            print(folder.name, name, len(main), "median main ms", median(float(t) for t, _ in main),
                  "median main minus depth ms", median(float(t)-float(d) for t,d in main))
            continue
        samples = [fields(s) for s in block.splitlines() if "EXPOSURE|" in s]
        pixels = [fields(s) for s in block.splitlines() if "EXPOSURE_PIXELS|" in s]
        pose = block.split("FX_CAMERA|")[1].split("|")[0].split()
        if not samples or not pixels or samples[-1]["origin"].split(",") != pose:
            raise ValueError(f"Missing telemetry or camera drift in {folder}/{name}")
        last, frame = samples[-1], pixels[-1]
        visibility = re.search(r"visibility [0-9.]+ ([0-9.]+)", block)
        # First sample after which the camera stays within a quarter stop.
        unsettled = [i for i,s in enumerate(samples) if abs(float(s["target"])-float(s["applied"])) > .25]
        i = max(unsettled, default=-1)+1
        elapsed = sum(float(s["dtMs"]) for s in samples[:i])
        print(folder.name, name, "visibility", visibility[1] if visibility else "-",
              "meter", last["raw"], "EV target/applied", last["target"], last["applied"],
              "limits", last["low"], last["high"], "settle ms", ">" if i == len(samples) else "", round(elapsed),
              "HDR Y", frame["hdrY"], "clip HDR/LDR", frame["hdrClip"], frame["ldrClip"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    for run in parser.parse_args().runs:
        summarize(run)
