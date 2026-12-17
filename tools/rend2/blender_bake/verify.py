"""Verify the real experiment outputs, including RBSP geometry preservation.

SPDX-License-Identifier: GPL-2.0-or-later
"""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from inventory import OUT, bsp_lumps


def verify(out=OUT):
    inventory = json.loads((out / "inventory.json").read_text(encoding="utf-8"))
    scene = json.loads((out / "scene-report.json").read_text(encoding="utf-8"))
    report = json.loads((out / "bake-report.json").read_text(encoding="utf-8"))
    original = (out / "inputs/maps/kor1.bsp").read_bytes()
    patched = (out / "mod/base/maps/kor1.bsp").read_bytes()
    a, b = bsp_lumps(original), bsp_lumps(patched)
    assert hashlib.sha256(original).hexdigest() == inventory["bsp_sha256"]
    assert len(original) == len(patched)
    preserved = []
    for i in range(18):
        if i not in (13, 14):
            assert a[i] == b[i], "Changed non-lighting lump %d" % i
            preserved.append(i)
    # Surface records may differ only in lightstyle flags and secondary LM ids.
    for p in range(0, len(a[13]), 148):
        assert a[13][p:p + 28] == b[13][p:p + 28]
        assert a[13][p + 32:p + 40] == b[13][p + 32:p + 40]
        assert a[13][p + 52:p + 148] == b[13][p + 52:p + 148]
    assert a[14] != b[14], "Original lightmaps were not replaced"
    assert report["count"] == inventory["summary"]["lightmaps"] == 24
    assert len(scene["authored_lights"]) == 356
    assert len(scene["md3_objects"]) == 268
    assert len(scene["fx"]["added"]) == 292
    assert all(p["positive_pixels"] > 0 for p in report["pages"]), "Empty lightmap page"
    for i in range(24):
        hdr = out / "mod/base/maps/kor1" / ("lm_%04d.hdr" % i)
        header = hdr.read_bytes()[:200]
        assert b"#?RADIANCE" in header or b"#?RGBE" in header
        dimensions = ("-Y %d +X %d" % (report["tile_size"], report["tile_size"])).encode()
        assert dimensions in header, (hdr, header)
    with zipfile.ZipFile(out / "zzzz_kor1_cycles_test.pk3") as z:
        assert z.testzip() is None
        names = z.namelist()
        assert len(names) == 49 and set(n for n in names if n.endswith(".bsp")) == {"maps/kor1.bsp"}
        assert z.read("maps/kor1.bsp") == patched
    result = dict(status="passed", map="kor1", byte_identical_lumps=preserved,
        surface_geometry_and_primary_uvs="byte-identical", lightmaps_replaced=24,
        external_hdr_tile=report["tile_size"], pk3_entries=49,
        original_sha256=hashlib.sha256(original).hexdigest(),
        patched_sha256=hashlib.sha256(patched).hexdigest(),
        package_sha256=hashlib.sha256((out / "zzzz_kor1_cycles_test.pk3").read_bytes()).hexdigest(),
        game_runtime="not exercised by this file verifier")
    (out / "verification.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    verify()
