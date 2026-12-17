"""Run from the authoring checkout after python -m projects.relighting.export_lightscene."""
import collections
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path.cwd()))
from projects.relighting.export_lightscene import OUT, check
from tools.rend2.relight_probe.bspdata import archive_view, read_member, bsp_lumps, entities


def run(exe):
    files = archive_view()
    manifest = json.loads((OUT / "manifest.json").read_bytes())
    totals = collections.Counter()
    assert len(manifest) == 34
    for name, record in manifest.items():
        path = OUT / "maps" / (name + ".lightscene.json")
        data = path.read_bytes()
        scene = json.loads(data)
        check(scene)
        bsp = read_member(files, "maps/" + name + ".bsp")
        lumps = bsp_lumps(bsp)
        digest = hashlib.sha256(bsp).hexdigest()
        assert digest == record["bspSha256"]
        with tempfile.TemporaryDirectory() as temp:
            lump = Path(temp) / "entities.bin"
            lump.write_bytes(bytes(lumps[0]))
            rows = subprocess.check_output(
                [exe, name, digest, str(len(entities(bytes(lumps[0])))), str(len(lumps[13]) // 148),
                 str(path), str(lump)], text=True).splitlines()
        sha, period, dhi, dni = rows.pop(0).split()
        assert sha == record["sha256"] == hashlib.sha256(data).hexdigest()
        assert len(data) == record["bytes"]
        env = scene["environment"]
        assert period == env["period"]
        assert math.isclose(float(dhi), (env["dome"] or {}).get("diffuseHorizontalLux", 0), rel_tol=1e-5)
        assert math.isclose(float(dni), (env["directional"] or {}).get("directNormalLux", 0), rel_tol=1e-5)
        assert len(rows) == len(scene["sources"])
        counts = collections.Counter()
        for row, src in zip(rows, scene["sources"]):
            key, kind, reach, value = row.split()
            emitter = src["emitter"]
            assert key == src["id"] and kind == emitter["kind"]
            assert math.isclose(float(reach), src["rangeWorld"], rel_tol=1e-5)
            assert math.isclose(float(value), emitter.get("peakCandela", emitter.get("luminanceNits")), rel_tol=1e-5)
            counts[kind] += 1
        assert counts == record["shapes"]
        totals.update(counts)
    assert totals == {"rect": 9110, "tube": 769, "spot": 41}
    print(len(manifest), sum(totals.values()), totals)


if __name__ == "__main__":
    run(sys.argv[1])
