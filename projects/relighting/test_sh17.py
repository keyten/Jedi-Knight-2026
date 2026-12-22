"""Run fixture tests, or pass the built local folder for destructive-copy tests."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from contextlib import ExitStack
from zipfile import ZipFile

from . import sh17
from . import test_alpha_visibility


class ProfileTests(unittest.TestCase):
    def test_winner_and_exclusions(self):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            base = Path(tmp)
            for stem in [f"assets{i}" for i in range(4)]+[f"improv_1{i}_materials" for i in range(4)]+[
                    "improv_30_content","improv_20_lightscene","zz_t1_fatal_caps"]:
                with ZipFile(base/(stem+".pk3"),"w") as z:
                    if stem in ("assets0","assets3","improv_10_materials","improv_20_lightscene","zz_t1_fatal_caps"):
                        z.writestr("Textures/M.png",stem)
                    z.writestr("maps/test.lightscene.json","stale")
                    z.writestr("maps/test/lighting/grid.sh1","stale")
            files = sh17.Resources(base,stack)
            self.assertEqual(set(files),{"textures/m.png"})
            self.assertEqual(files.read("textures/m.png"),b"improv_10_materials")

    def test_identical_image_different_winner(self):
        case = test_alpha_visibility.AlphaTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        g = case.world()
        signature = g.masks.signature
        second = case.folder/"override.pk3"
        shutil.copyfile(case.path,second)
        case.files["grate.png"] = second,"grate.png"
        self.assertNotEqual(signature,sh17.alpha_visibility.Masks(g,case.files,"point").signature)


def audit(root):
    with tempfile.TemporaryDirectory() as tmp:
        checked = set()
        for stage in sorted(root.iterdir()):
            name = stage.name
            receipt = json.loads((stage/"receipt.json").read_bytes())
            inputs = receipt["inputs"]
            sh17.verify(stage,name,inputs)
            dest = Path(tmp)/name
            shutil.copytree(stage,dest)
            files = dest/"maps"/name/"lighting"
            def rejected():
                try:
                    sh17.verify(dest,name,inputs)
                except (ValueError,FileNotFoundError):
                    return
                raise AssertionError("accepted broken set "+name)
            for f in [dest/"receipt.json", *sorted(files.rglob("grid.*"))]:
                key = f.relative_to(dest).as_posix().replace(name,"MAP")
                if key in checked:
                    continue
                raw = f.read_bytes()
                f.unlink()
                rejected()
                f.write_bytes(raw[:-1])
                rejected()
                f.write_bytes(raw)
                checked.add(key)
            for pilot in ("support","field"):
                side = files/pilot/"grid.od2"
                if side.exists():
                    # Recalculate the outer receipt, leaving the wrong inner SH1 hash.
                    shutil.copyfile(files/"grid.od2",side)
                    receipt["files"] = sh17.inventory(files)
                    (dest/"receipt.json").write_bytes(sh17.cpu.encode(receipt))
                    rejected()
            sh17.verify(stage,name,inputs)
        print("missing and truncated",len(checked),sorted(checked))


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
