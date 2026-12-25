"""Author and replay the small 27K10 static fixture pilot in hidden SP."""
import argparse
from collections import Counter
from copy import deepcopy
import json
import math
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

WORK = Path(__file__).resolve().parents[2]
ROOT = WORK.parents[1] if WORK.parent.name == "build" else WORK
sys.path.append(str(ROOT / "tools/rend2"))
from audit_fog27k9 import fog
from bsp_fixtures.catalogue import Assets, cross, definitions, digest, dot, mul, read_bsp, sub
from model_instances.instances import bsp_entities, decode_md3, material_key, placement, transform

OUT = ROOT / "build/fixture27k10"
SOURCE = WORK / "projects/relighting/lightscene/27k10-experimental"
PACKAGE = "zz-27k10-static-fixtures.pk3"
CONTENT = tuple(f"assets{i}.pk3" for i in range(4)) + tuple(
    f"improv_{i}_materials.pk3" for i in range(10, 14))
INSTALL = ROOT / "build/campaign19/sp/install/base"
SCENE = ROOT / "build/lighting-rc/improv_20_lightscene.pk3"
# Explicit entries reviewed against the stock fixtures. No family-wide opt-in.
PILOT = {
    "t3_stamp": ("s_light_b.md3", 0, (673, 680), 145, .33, 8),
    "t2_dpred": ("imp_light.md3", 0, (1013, 1015, 1247, 1250, 1255), 76, .65, 7),
    "hoth3": ("light_wall.md3", 2, (540, 541, 542, 1181), 84, .85, 7),
}
VIEWS = {
    "t3_stamp": {"pair": [-6250, -2190, 680, 8, -34]},
    "t2_dpred": {"scaled": [1973, -1869, 142, 153, -25],
                 "reverse": [1958, -1914, 159, -43, -45],
                 "row": [3270, -900, 295, 106, -22],
                 "row-end": [3280, -940, 318, -123, -34]},
    "hoth3": {"hall": [-24, 367, 69, 91, -29],
              "behind": [-24, 658, 69, -90, -29]},
    "t1_rail": {"air12": [6801, 0, 327.09, 180, -12.953]},
    "taspir1": {"md3": [-2936.787, -1718.999, 829.918, -15.683, -20.022]},
}


def shell_materials(assets):
    names = {name for index in assets.indices for name in index
             if name.startswith("shaders/") and name.endswith(".shader")}
    result = set()
    for name in names:
        data, _ = assets.read(name)
        for material, body in definitions(data.decode("latin1")):
            stages = re.findall(r"\{([^{}]+)\}", body)
            if stages and all(re.search(r"\bblendfunc\s+(?:add\b|gl_one\s+gl_one\b)", stage, re.I)
                              and not re.search(r"\bdepthwrite\b", stage, re.I) for stage in stages):
                result.add(material)
    return result


def shell(material, additive):
    return material and (
        material in additive or
        any(word in material for word in ("lightbeam", "shaft", "minelamp_on", "bluegrad"))
    )


def local_aperture(pose, emitter):
    center, right, forward = (emitter[k] for k in ("center", "right", "direction"))
    up = cross(forward, right)
    width, height = emitter["size"]

    def local(vector):
        return [round(dot(vector, col) / scale**2, 6)
                for col, scale in zip(pose["columns"], pose["scale"])]
    return dict(localCenter=local(sub(center, pose["origin"])),
                localRightHalf=local(mul(right, width / 2)),
                localUpHalf=local(mul(up, height / 2)))


def check_aperture(mesh, pose, emitter):
    center, right, forward = (emitter[k] for k in ("center", "right", "direction"))
    up = cross(forward, right)
    half = [n / 2 for n in emitter["size"]]
    projections = [
        [dot(sub(transform(v, pose), center), axis) for axis in (right, up, forward)]
        for v in mesh["positions"]
    ]
    # The extractor fits a rectangle to the emissive region. The factory
    # bulbs are faceted and the imperial lens shares its mesh with the mount.
    for i, extent in enumerate(half):
        values = [p[i] for p in projections]
        if min(values) > -.9 * extent or max(values) < .9 * extent:
            raise ValueError("Aperture extends beyond its emitting MD3 mesh")
    if min(p[2] for p in projections) > 1 or max(p[2] for p in projections) < -1:
        raise ValueError("Aperture detached from the emitting mesh")
    return local_aperture(pose, emitter)


def author():
    SOURCE.mkdir(parents=True, exist_ok=True)
    # The assets view mirrors the replay whitelist and reads original archives
    # by hardlink, including no loose overrides or installed mod packs.
    base = OUT / "authoring-assets"
    base.mkdir(exist_ok=True)
    for name in CONTENT:
        if not (base / name).exists():
            os.link(INSTALL / name, base / name)
    if {p.name for p in base.iterdir()} != set(CONTENT):
        raise ValueError("Unexpected authoring asset")
    assets = Assets(base)
    evidence = []
    try:
        additive = shell_materials(assets)
        with ZipFile(SCENE) as scene_pack:
            for map_name, (family, mesh_index, ids, reach, strength, start) in PILOT.items():
                scene_data = scene_pack.read(f"maps/{map_name}.lightscene.json")
                scene = json.loads(scene_data)
                bsp, _ = assets.read(f"maps/{map_name}.bsp")
                if digest(bsp) != scene["bspSha256"]:
                    raise ValueError("BSP differs from LightScene")
                entities = bsp_entities(bsp)
                surfaces = read_bsp(bsp)
                existing = [surface for surface in surfaces if surface["vertices"]
                            and shell(surface["material"], additive)]
                sources = {src["id"]: src for src in scene["sources"]}
                model_sources = Counter(src["origin"].get("entity") for src in sources.values()
                                        if src["origin"]["kind"] == "model")
                rows = []
                for entity in ids:
                    source_id = f"model-{entity}-0"
                    source = sources[source_id]
                    model = source["origin"]["model"]
                    fields = entities[entity]["fields"]
                    if (model != fields["model"].lower() or not model.endswith("/" + family)
                            or fields["classname"] != "misc_model_static"
                            or model_sources[entity] != 1):
                        raise ValueError(f"Ambiguous instance {map_name}/{source_id}")
                    pose, issues = placement(entities[entity], "sp")
                    if issues:
                        raise ValueError(issues)
                    if any(e["ordinal"] != entity and e["fields"].get("model") == model
                           and math.dist(placement(e, "sp")[0]["origin"], pose["origin"]) < .1
                           for e in entities):
                        raise ValueError(f"Overlapping instance {source_id}")
                    md3, _ = assets.read(model)
                    meshes = decode_md3(md3)["surfaces"]
                    if any(shell(material_key(mat), additive) for mesh in meshes for mat in mesh["shaders"]):
                        raise ValueError(f"Existing MD3 shell {source_id}")
                    g = source["emitter"]
                    center, right, forward = (g[k] for k in ("center", "right", "direction"))
                    axes = (right, cross(forward, right), forward)
                    limits = [(-(extent / 2 + reach * .14), extent / 2 + reach * .14)
                              for extent in g["size"]] + [(0, reach)]
                    for surface in existing:
                        offsets = [sub(v["p"], center) for v in surface["vertices"]]
                        ranges = [[dot(offset, axis) for offset in offsets] for axis in axes]
                        if all(min(points) <= hi and max(points) >= lo
                               for points, (lo, hi) in zip(ranges, limits)):
                            raise ValueError(f"Nearby BSP shell {source_id}/{surface['ordinal']}")
                    binding = check_aperture(meshes[mesh_index], pose, source["emitter"])
                    binding.update(path=model, entity=entity, sha256=digest(md3), shellFree=True)
                    rows.append(dict(id=source_id, family=family, approved=True,
                                     shape="curtain" if map_name == "t3_stamp" else "panel",
                                     startWorld=start, reachWorld=reach, edgeWorld=8,
                                     strength=strength, density=.00003, spread=.14, modelBinding=binding))
                    evidence.append(dict(map=map_name, id=source_id, fields=fields,
                                         mesh=meshes[mesh_index]["name"],
                                         material=meshes[mesh_index]["shaders"],
                                         emitter=source["emitter"]))
                doc = dict(version=1, map=map_name, bspSha256=digest(bsp),
                           sceneSha256=digest(scene_data), fixtures=rows)
                (SOURCE / f"{map_name}.json").write_text(json.dumps(doc, indent=2) + "\n")
    finally:
        assets.close()
    (OUT / "geometry.json").write_text(json.dumps(evidence, indent=2) + "\n")


def package(path, case):
    with TemporaryDirectory(dir=path.parent) as temp:
        staged = Path(temp) / path.name
        write_package(staged, case)
        staged.replace(path)


def write_package(path, case):
    with ZipFile(path, "w") as pack:
        for name in PILOT:
            if case == "negative" and name == "t3_stamp":
                continue
            doc = json.loads((SOURCE / f"{name}.json").read_bytes())
            if case == "negative" and name == "hoth3":
                a, b, c, d = doc["fixtures"]
                a["modelBinding"]["entity"] = b["modelBinding"]["entity"]
                b["id"] = "missing-source"
                c["modelBinding"]["sha256"] = "0" * 64
                d["modelBinding"]["localCenter"][0] += 16
                multi = deepcopy(a)
                multi.update(id="model-576-0", family="light_wallbeam.md3")
                multi["modelBinding"].update(entity=576, path="models/map_objects/hoth/light_wallbeam.md3")
                doc["fixtures"].append(multi)
            pack.writestr(ZipInfo(f"lighting/fixture-beams/{name}.json"),
                          json.dumps(doc, allow_nan=False) + "\n", ZIP_DEFLATED)
        if case == "negative":
            with ZipFile(SCENE) as src:
                raw = src.read("maps/taspir1.lightscene.json")
            scene = json.loads(raw)
            source = next(src for src in scene["sources"] if src["id"] == "model-168-0")
            model = source["origin"]["model"]
            assets = Assets(OUT / "authoring-assets")
            try:
                bsp, _ = assets.read("maps/taspir1.bsp")
                md3, _ = assets.read(model)
            finally:
                assets.close()
            pose, _ = placement(bsp_entities(bsp)[168], "sp")
            shell_control = deepcopy(a)
            shell_control.update(id=source["id"], family="lamp_rotated.md3",
                                 modelBinding=dict(entity=168, path=model, sha256=digest(md3), shellFree=True,
                                                   **local_aperture(pose, source["emitter"])))
            doc = dict(version=1, map="taspir1", bspSha256=digest(bsp),
                       sceneSha256=digest(raw), fixtures=[shell_control])
            pack.writestr(ZipInfo("lighting/fixture-beams/taspir1.json"),
                          json.dumps(doc, allow_nan=False) + "\n", ZIP_DEFLATED)


def replay(args):
    runner = fog.runner
    runner.CONTENT = CONTENT
    maps = args.maps or list(PILOT)
    runner.POSES.update({name: next(iter(VIEWS[name].values())) for name in maps})
    test_pack = OUT / PACKAGE
    if args.case == "negative":
        test_pack = OUT / "negative.pk3"
        package(test_pack, "negative")

    def prepare(home):
        ui = home / "ui"
        ui.mkdir()
        (ui / "ingame.txt").write_text('loadmenu { "ui/fixture-pause.menu" }\n', encoding="ascii")
        (ui / "fixture-pause.menu").write_text(
            'menuDef { name "fixture_pause" rect 0 0 0 0 fullScreen 0 visible 1 '
            'onOpen { setcvar "cl_paused" "1"; } }\n', encoding="ascii")
        sources = [ROOT / "build/hoth3-atmos/fog-accents-v2.pk3",
                   ROOT / "build/fog-families/beam-shapes.pk3",
                   ROOT / "build/air11/air-27z-v10.pk3"]
        if "t1_rail" in maps:
            sources.append(ROOT / "build/air12/air-27z-v11.pk3")
        if args.case != "missing":
            sources.append(test_pack)
        for path in sources:
            os.link(path, home / path.name)

    def commands(_, name, _exposure):
        pose = "fxcam " + " ".join(map(str, runner.POSES[name]))
        seq = ["developer 1", "r_we outsideshake 0", "fixedtime 100", "exitview",
               "wait 210", pose, "wait 30", "exitview", "cam_disable", "lock_disable",
               "wait 80", pose, "wait 30", "fixedtime 1",
               "r_volumetricFogTemporal 0", "r_volumetricFogHybrid 0", "r_volumetricFogL2 0",
               "r_vfogAccentLibrary 1", "r_vfogAccent 0", "r_vfogScene 1", "r_vfogMapMode 1", "r_vfogModelBeams 1",
               "r_vfogShaftIntegration 1", "r_vfogReplaceBspBeams 1", "d_npcfreeze 1",
               "r_vfogFixtureBeamScale 1", f"r_vfogFixtureBeamMix {args.mix}",
               "fx_freeze 2", "cam_disable", "wait 8", "uimenu fixture_pause",
               "wait 24", "cl_paused", "sv_paused", pose]
        if args.verify_blocks:
            seq += ["r_volumetricFogBlocks 1"]
        if args.case == "perf":
            seq += runner.settings(dict(com_maxfps=0, com_maxfpsUnfocused=0, com_maxfpsMinimized=0))
            for i, mode in enumerate((0, 1, 1, 0)):
                seq += [f"r_vfogFixtureBeams {mode}", "wait 36", "r_vfogStatus"]
                seq += runner.timing_windows(name, f"fixture{mode}-{i}", 32)
                for _ in range(5):
                    seq += ["wait 4", "r_vfogStatus"]
            if args.verify_blocks:
                shot_pose = runner.POSES[name]
                for mode in (0, 1):
                    seq += capture(name, f"blocks-f{mode}", shot_pose, [f"r_vfogFixtureBeams {mode}"])
                seq += ["r_vfogBlockVerify", "wait 12", "r_vfogBlockVerify", "wait 12"]
            return seq
        if name == "taspir1" and args.case == "visual":
            for label, replacement, fixtures in (("stock", 0, 0), ("md3-replaced", 1, 0),
                                                  ("md3-replaced-with-fixtures", 1, 1)):
                seq += capture(name, label, VIEWS[name]["md3"], [
                    "r_vfogModelBeamDust 0.0005", f"r_vfogModelBeams {replacement}",
                    f"r_vfogFixtureBeams {fixtures}"])
            return seq
        for tag, pose in VIEWS[name].items():
            if args.case == "missing" or (args.case == "negative" and name == "t3_stamp"):
                modes = [(0, 0, 1), (0, 1, 1)]
            elif args.case == "negative" and name != "t1_rail":
                modes = [(0, 1, 1)]
            elif tag == "behind":
                modes = [(0, 0, 1), (0, 1, 1)]
            else:
                modes = [(0, 0, 1), (0, 1, 0), (0, 1, 1), (1, 0, 1), (1, 1, 1)]
            for accent, mode, scale in modes:
                label = f"{tag}-a{accent}-f{mode}-s{scale}"
                if args.case == "negative" and name == "taspir1":
                    seq += capture(name, "stock-shell", pose, ["r_vfogModelBeams 0", "r_vfogFixtureBeams 1"])
                    seq += ["r_vfogModelBeams 1"]
                seq += capture(name, label, pose, [f"r_vfogAccent {accent}", f"r_vfogFixtureBeams {mode}",
                                                  f"r_vfogFixtureBeamScale {scale}"])
            if args.case == "visual" and tag == "hall":
                seq += capture(name, "hall-no-shadow", pose, [
                    "r_vfogFixtureBeamScale 1", "r_vfogFixtureBeams 1", "r_volumetricFogDlightShadows 0"])
                seq += ["r_volumetricFogDlightShadows 1"]
        return seq

    opts = SimpleNamespace(main=ROOT, output=OUT / args.label, maps=maps, renderer=args.renderer,
                           cache=None, seed=ROOT / "build/od25/finalbody/profile.json",
                           size=tuple(args.size), timeout=2100, commit="27K10", mode=args.case,
                           profile="rc", force_height=False, force_sun=False, warmup=80,
                           frames=32, paired=True, fx=False, repeats=1)
    opts.cache = args.cache
    runner.run(opts, commands, (b"Fixture model",), minimum_free=12 * 1024**2,
               prepare_home=prepare, shader_cache=bool(args.cache),
               seed_overrides=dict(r_vfogMix=1, r_lightSceneFog=1, r_lightSceneFogScaleEnable=1,
                                   r_volumetricFogDlightShadows=1, r_bloom=1, r_depthPrepass=1,
                                   r_volumetricFog=2, r_mergeLeafSurfaces=1, r_volumetricFogFar=6400))
    if args.case != "perf" or args.verify_blocks:
        home = opts.output / "home/base"
        log = (home / "qconsole.log").read_text(errors="replace")
        labels = re.findall(r"27K10_SHOT (\w+) ([\w-]+)", log)
        expected = [line.split()[-2:] for name in maps for line in commands(opts, name, None)
                    if line.startswith("echo 27K10_SHOT")]
        if [list(row) for row in labels] != expected or any(
                not (home / "screenshots" / f"{name}-{label}.png").is_file() for name, label in labels):
            raise RuntimeError("Incomplete screenshot sequence")
        if args.verify_blocks:
            checks = re.findall(r"FOGBLOCKS source compared=(\d+) different=(\d+)", log)
            if len(checks) != 2 * len(maps) or any(int(count) == 0 or int(diff) for count, diff in checks):
                raise RuntimeError("Froxel source verification failed")
        if args.case == "negative" and "hoth3" in maps:
            rejections = ["source binding mismatch", "unknown source ID", "MD3 SHA-256 mismatch",
                          "aperture mismatch", "multiple emitters"]
            if any(f"record={reason} candidate=" not in log for reason in rejections):
                raise RuntimeError("Missing expected model rejection")
        if args.case == "negative" and "taspir1" in maps:
            if "record=existing or unverified shell" not in log:
                raise RuntimeError("Missing model shell rejection")


def capture(name, label, pose, settings):
    camera = "fxcam " + " ".join(map(str, pose))
    return [*settings, camera, "r_volumetricFogReset 1", "wait 36", camera, "wait 8",
            f"echo 27K10_SHOT {name} {label}", "viewpos", "r_vfogStatus", "r_vfogBeamStatus",
            f"screenshot_png {name}-{label}", "wait 12"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label", nargs="?", default="visual")
    parser.add_argument("--renderer", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--verify-blocks", action="store_true",
                        help="capture and verify the froxel block optimization after timing")
    parser.add_argument("--mix", type=int, choices=(0, 1), default=0)
    parser.add_argument("--author", action="store_true")
    parser.add_argument("--case", choices=("visual", "perf", "missing", "negative"), default="visual")
    parser.add_argument("--maps", nargs="+", choices=tuple(VIEWS))
    parser.add_argument("--size", nargs=2, type=int, default=(416, 234))
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.verify_blocks and (args.case != "perf" or not args.renderer):
        parser.error("--verify-blocks requires --case perf and a renderer")
    if args.author:
        author()
    package(OUT / PACKAGE, "visual")
    if args.renderer:
        replay(args)


if __name__ == "__main__":
    main()
