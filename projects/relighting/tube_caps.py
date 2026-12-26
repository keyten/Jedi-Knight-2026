"""Correct the lighting origins of the eight recessed cap models. Hidden SP only."""
from pathlib import Path
import hashlib
import re
import shutil
import sys
from zipfile import ZipFile, ZIP_DEFLATED

from .tube_recess import BAYS, VIEWS, probes
from .tube_sp import OUT, capture

BASE = Path("../OpenJK/build-rend2/base")
ENT = "maps/t1_fatal.ent"
ORIGINAL = OUT/"bayafter/home/TubeReview/zz_t1_fatal_recess.pk3"
PACKAGE = "zz_t1_fatal_caps.pk3"
MODEL = b"models/map_objects/factory/coolant_cap_rotated.md3"
CAPS = [(int(x+dx),int(y+dy),int(z+24)) for x,y,z in BAYS for dx in (16,304) for dy in (24,72)]
# SP adds one unit to zoffset for the shared PVS and light query. Sample
# the upper rim outside the 12-unit sleeve, in the original visibility cluster.
OFFSET = 23


def sha(data):
    return hashlib.sha256(data).hexdigest()


def entities():
    with ZipFile(BASE/"improv_30_content.pk3") as pk:
        raw = pk.read(ENT)
    if sha(raw) != "20600ca5ef4c56c05a43fd01dd6a0c3b7aa53f7ae880993d057f2f1b5fc13345":
        raise ValueError("review changed entity source")
    seen = []
    def amend(match):
        block = match.group()
        fields = dict(re.findall(rb'"([^"]+)"\s*"([^"]*)"', block))
        if fields.get(b"model") != MODEL:
            return block
        pos = tuple(map(float,fields[b"origin"].split()))
        if pos not in CAPS:
            return block
        if (fields[b"classname"] != b"misc_model_static" or float(fields[b"modelscale"]) != .5
                or b"zoffset" in fields):
            raise ValueError(pos)
        seen.append(pos)
        return block[:-1]+f'"zoffset" "{OFFSET}"\n}}'.encode()
    edited = re.sub(rb'\{[^{}]*\}', amend, raw)
    if sorted(seen) != sorted(CAPS):
        raise ValueError(seen)
    return edited


def run(after):
    edited = entities()
    def stage(home, maps):
        if sha(ORIGINAL.read_bytes()) != "b98e5196baeb180f0e2a630b9a36f2e5a552cc48c04c7b0aec589b35e05286d3":
            raise ValueError("unexpected input package")
        target = home/(PACKAGE if after else ORIGINAL.name)
        if after:
            shutil.copyfile(ORIGINAL,target)
            with ZipFile(target,"a",ZIP_DEFLATED) as pk:
                if ENT in pk.namelist():
                    raise ValueError("duplicate entity file")
                pk.writestr(ENT,edited)
            with ZipFile(target) as pk, ZipFile(ORIGINAL) as old:
                if pk.testzip() or pk.read(ENT)!=edited or any(pk.read(k)!=old.read(k) for k in old.namelist()):
                    raise ValueError("archive verification")
            print(target,sha(target.read_bytes()),flush=True)
        else:
            target.hardlink_to(ORIGINAL)
    views = list(VIEWS)
    for x,y,z in BAYS.tolist():
        views.extend([[x+212,y+48,z+8,0,-8],[x+108,y+48,z+8,180,-8]])
    pts = [[x,y,z+h] for x,y,z in CAPS for h in (1,1+OFFSET if after else -16)]
    label = "capsfixed" if after else "capsbefore"
    capture("recess",label,walk=True,views=views,points=pts+probes(),stage=stage)
    log = (OUT/label/"home/TubeReview/qconsole.log").read_text(errors="replace")
    if "Loaded entities from "+ENT not in log:
        raise ValueError("external entities not loaded")


if __name__ == "__main__":
    if sys.argv[1:] not in (["before"],["after"]):
        raise SystemExit("use before or after")
    run(sys.argv[1]=="after")
