"""Check that only reflected light changed on the two room sets."""
from .rooms18 import BASE, GAME, OUT, COUNTS
from . import rooms17_layers as layers
from .sh17 import ag, bg, Resources
from contextlib import ExitStack
import json
import numpy as np
from zipfile import ZipFile


def main():
    with ExitStack() as stack:
        files = Resources(GAME, stack)
        root = OUT / "after"
        manifest = ag.verify(root, files)
        archive = stack.enter_context(ZipFile(OUT / "zz_rooms18_korriban.pk3"))
        assert archive.testzip() is None
        assert {n.split("/")[1].split(".")[0] for n in archive.namelist() if n.startswith("maps/")} == set(COUNTS)
        for name, count in COUNTS.items():
            path = "maps/" + name + ".lightscene.json"
            old = json.loads((BASE / path).read_bytes())
            new = json.loads(archive.read(path))
            assert bg.sha(archive.read(path)) == manifest[name]["sha256"]
            extra = new["sources"][-count:]
            assert dict(new, sources=new["sources"][:-count]) == old
            sources = {s["id"]: s for s in old["sources"]}
            for light in extra:
                src = sources[light["id"][3:]]
                assert src["origin"]["fxEntity"] == light["efxBounce"]["entities"][0]
                assert src["emitter"] == light["emitter"]
                assert {k for k,v in light["channels"].items() if v} == {"objects","indirect"}
            stage = OUT / "campaign" / name
            receipt = json.loads(archive.read(f"receipts/{name}.json"))
            for fn, digest in receipt["files"].items():
                assert bg.sha(archive.read(f"maps/{name}/lighting/{fn}")) == digest
            layers.check_stage(root, stage, files, manifest)
            before = OUT.parents[1] / "campaign19/rooms17/strip-v1/campaign" / name
            def data(d, ext):
                return (d / "maps" / name / "lighting" / ("grid." + ext)).read_bytes()
            def read(d):
                return np.frombuffer(data(d,"bin"), [("id","<u4"),("sh","<f4",27)])
            a, b = read(before), read(stage)
            assert np.array_equal(a["id"], b["id"])
            assert data(before,"pos") == data(stage,"pos")
            def direct(d):
                return np.frombuffer(data(d,"od2"),"<f4",offset=272).reshape(-1,2,27)[:len(a),1]
            assert np.array_equal(direct(before),direct(stage))
            dc = (b["sh"][:,:3]-a["sh"][:,:3]) @ [.2126,.7152,.0722] * .28209479e-4
            print(name, "base",len(dc), "changed",sum(dc > 1e-8), "changed DC percentiles 50/95/99/100",
                  np.percentile(dc[dc > 1e-8],[50,95,99,100]), "minimum",dc.min())
            assert dc.min() >= -1e-6 and dc.max()>0
            print("PASS", name, flush=True)


if __name__ == "__main__":
    main()
