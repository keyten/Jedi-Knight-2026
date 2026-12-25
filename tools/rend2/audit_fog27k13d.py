"""Author the 27K13D test archive and replay it in isolated hidden SP."""

import argparse
from collections import Counter
from copy import deepcopy
import csv
import itertools
import json
import math
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile, ZIP_DEFLATED

import audit_fog27a as runner
import audit_fog27k10 as a
import audit_fog27k13 as binding

MAIN_MAPS = ("t2_rancor", "t1_fatal")
STOCK_SHELL_MAP = "taspir1"
RANCOR_MODEL = "models/map_objects/rocky_ruins/light_rancor.md3"
RANCOR_HASH = "ec721f4ae28fdfefd58465ccde9706d1001aa9c7bb770cbcfad81cfd6a1805f7"
RANCOR_MATERIAL = "models/map_objects/rocky_ruins/light_rancor_bulb"
PREFIX = binding.PREFIX
AIR15 = "build/air15/air-27z-v14.pk3"


def path_segments(emitter, row):
    center, right, up, forward = binding.frame(emitter, a)

    def point(distance, x, y):
        flare = distance * row["spread"] * .5
        p = binding.add(center, forward, distance)
        p = binding.add(p, right, x * (emitter["size"][0] * .29 + flare))
        return binding.add(p, up, y * (emitter["size"][1] * .29 + flare))

    yield center, point(row["startWorld"], 0, 0)
    for x, y in itertools.product((-1, 0, 1), repeat=2):
        yield point(row["startWorld"], x, y), point(row["reachWorld"], x, y)


def segment_hits(start, end, triangle):
    ray, u, v = a.sub(end, start), a.sub(triangle[1], triangle[0]), a.sub(triangle[2], triangle[0])
    p = a.cross(ray, v)
    det = a.dot(u, p)
    if abs(det) < .0001:
        return False
    delta = a.sub(start, triangle[0])
    x = a.dot(delta, p) / det
    q = a.cross(delta, u)
    y, t = a.dot(ray, q) / det, a.dot(v, q) / det
    return x >= 0 and y >= 0 and x + y <= 1 and 0 <= t <= 1


def stock_bsp_shells(raw, additive):
    for face in a.read_bsp(raw):
        if face["vertices"] and a.shell(face["material"], additive):
            columns = tuple(zip(*(v["p"] for v in face["vertices"])))
            yield tuple(map(min, columns)), tuple(map(max, columns))


def check_bulb(meshes, digest, pose, emitter, row, world, shells, additive):
    if digest != RANCOR_HASH or len(meshes) != 2:
        raise ValueError("unreviewed compact bulb asset")
    cage, bulb = meshes
    if (cage["renderer_name"] != "cage" or bulb["renderer_name"] != "bulb" or
            len(bulb["positions"]) != 11 or len(bulb["triangles"]) != 10 or
            list(map(a.material_key, bulb["shaders"])) != [RANCOR_MATERIAL] or RANCOR_MATERIAL not in additive):
        raise ValueError("compact bulb material or topology mismatch")
    if any(a.shell(a.material_key(m), additive) for m in cage["shaders"]):
        raise ValueError("existing MD3 shell outside bulb")
    local = a.local_aperture(pose, emitter)
    expected = dict(localCenter=(0, 0, -34), localRightHalf=(0, -8, 0), localUpHalf=(-7, 0, 0))
    if any(math.dist(local[k], v) > .01 for k, v in expected.items()) or emitter["direction"][2] > -.999:
        raise ValueError("compact bulb aperture mismatch")
    if binding.existing_shell(shells, emitter, row, a):
        raise ValueError("nearby stock BSP shell")
    points = [a.transform(v, pose) for v in cage["positions"]]
    triangles = [[points[i] for i in face] for face in cage["triangles"]]
    for index, (start, end) in enumerate(path_segments(emitter, row)):
        if ((index and (not world.clear(start) or not world.visible(start, end, 1))) or
                any(segment_hits(start, end, triangle) for triangle in triangles)):
            raise ValueError("compact bulb path obstructed")
    return dict(version=1, surface=1, name="bulb", material=RANCOR_MATERIAL)


def check_fatal(mesh, pose, source, siblings, row, world, shells):
    if len(siblings) != 2:
        raise ValueError("ambiguous ceiling-light emitter count")
    points = [a.transform(v, pose) for v in mesh["positions"]]
    normals = [binding.unit(tuple(sum(n[k] * pose["columns"][k][d] / pose["scale"][k] ** 2
                                      for k in range(3)) for d in range(3))) for n in mesh["normals"]]
    triangles = [([points[i] for i in tri], binding.unit(tuple(map(sum, zip(*(normals[i] for i in tri))))))
                 for tri in mesh["triangles"]]
    e = source["emitter"]
    valid, anchor, used = binding.hits(triangles, e, 3, a)
    other = next(s["emitter"] for s in siblings if s is not source)
    if not valid or used & binding.hits(triangles, other, 3, a)[2]:
        raise ValueError("ambiguous ceiling-light aperture")
    if binding.existing_shell(shells, e, row, a):
        raise ValueError("nearby stock BSP shell")
    # The factory lamp has a recessed opening. Preserve AIR15's trimmed
    # start and verify each side independently beyond that start.
    segments = iter(path_segments(e, row))
    next(segments)
    if any(not world.clear(start) or not world.visible(start, end, 1) for start, end in segments):
        raise ValueError("ceiling-light aperture obstructed")
    return dict(surface=mesh["ordinal"], name=mesh["renderer_name"],
                material=a.material_key(mesh["shaders"][0]), triangle=anchor)


def write_variant(path, base, documents):
    with ZipFile(base) as original, ZipFile(path, "w", ZIP_DEFLATED) as result:
        replacements = {PREFIX + level + ".json": doc for level, doc in documents.items()}
        for name in original.namelist():
            if name not in replacements:
                result.writestr(name, original.read(name))
        for name, doc in replacements.items():
            result.writestr(name, json.dumps(doc, separators=(",", ":"), allow_nan=False))


def author(root, out):
    sys.path[:0] = [str(root / "build/fog27-top-lamps"), str(root)]
    from rank import World

    out.mkdir(parents=True, exist_ok=True)
    pending = json.loads((root / "projects/relighting/lightscene/air15-pending.json").read_bytes())
    views = json.loads((root / "build/air15/views.json").read_bytes())
    viewsets, reports, documents = {}, [], {}
    stock = a.OUT / "authoring-assets"
    if {p.name for p in stock.iterdir()} != set(a.CONTENT):
        raise ValueError("Unexpected authoring archives")
    assets = a.Assets(stock)
    try:
        additive = a.shell_materials(assets)
        with ZipFile(root / AIR15) as base, ZipFile(a.SCENE) as rc,                 ZipFile(root / "build/fog-families/beam-shapes.pk3") as replacement:
            replaced = json.loads(replacement.read("lighting/beam-shapes.json"))["assets"]
            for level in MAIN_MAPS:
                doc = json.loads(base.read(PREFIX + level + ".json"))
                raw, _ = assets.read("maps/" + level + ".bsp")
                scene_data = rc.read("maps/" + level + ".lightscene.json")
                if doc["sceneSha256"] != a.digest(scene_data) or doc["bspSha256"] != a.digest(raw):
                    raise ValueError(f"AIR15 hash mismatch on {level}")
                scene = json.loads(scene_data)["sources"]
                sources = {s["id"]: s for s in scene}
                entities = a.bsp_entities(raw)
                world = World(raw)
                shells = list(stock_bsp_shells(raw, additive))
                data = pending[level]
                for source_id in data["blocked"]:
                    reports.append((level, source_id, "", "AIR15 geometry blocked"))
                rows = []
                for entry in data["requiresBindingReview"]:
                    row = deepcopy(entry)
                    bind = row["modelBinding"]
                    source = sources[row["id"]]
                    origin = source["origin"]
                    index = bind["entity"]
                    path = bind["path"]
                    entity = entities[index]
                    pose, issues = a.placement(entity, "sp")
                    model, _ = assets.read(path)
                    digest = a.digest(model)
                    md3 = a.decode_md3(model)
                    reason = "accepted"
                    try:
                        if (row["id"] in data["blocked"] or path in replaced or issues or md3["frames"] != 1
                                or origin["kind"] != "model" or origin["entity"] != index or origin["model"] != path
                                or entity["fields"]["classname"] != "misc_model_static"
                                or entity["fields"]["model"].lower() != path or digest != bind["sha256"]
                                or not binding.source_allowed(source)):
                            raise ValueError("unverified fixture source or asset")
                        siblings = [s for s in scene if s["origin"]["kind"] == "model" and s["origin"]["entity"] == index]
                        if level == "t2_rancor":
                            if path != RANCOR_MODEL or len(siblings) != 1:
                                raise ValueError("ambiguous compact bulb attachment")
                            bind["compactBulb"] = check_bulb(md3["surfaces"], digest, pose, source["emitter"],
                                                            row, world, shells, additive)
                        else:
                            mesh, = md3["surfaces"]
                            if any(a.shell(a.material_key(s), additive) for s in mesh["shaders"]):
                                raise ValueError("existing MD3 shell")
                            bind["aperture"] = check_fatal(mesh, pose, source, siblings, row, world, shells)
                        row["approved"] = True
                        rows.append(row)
                    except ValueError as error:
                        reason = str(error)
                    reports.append((level, row["id"], index, reason))
                doc["version"] = 2
                doc["fixtures"] += rows
                documents[level] = doc
                expected = "compactBulb" if level == "t2_rancor" else "aperture"
                authored = {row["id"] for row in rows}
                viewsets[level] = {tag: pose for tag, pose in views[level].items() if tag in authored}
                if not viewsets[level]:
                    raise ValueError(f"No verified cameras for {level}: {Counter(r[3] for r in reports if r[0] == level)}")
                if level == "t1_fatal":
                    # Both sides of the exact same fixture get separate camera views.
                    first = next(tag for tag in viewsets[level] if tag.rsplit("-", 1)[1] == "0"
                                 and tag.rsplit("-", 1)[0] + "-1" in authored)
                    second = first.rsplit("-", 1)[0] + "-1"
                    e = sources[second]["emitter"]
                    c, u, v, n = binding.frame(e, a)
                    target = binding.add(c, n, 40)
                    eye = next(p for dist in (175, 115, 76) for axis in (u, v) for sign in (1, -1)
                               for p in [binding.add(binding.add(target, n, dist * .54), axis, sign * dist * .77)]
                               if world.clear(p, True, 8) and world.visible(p, target, 4))
                    viewsets[level] = {first: viewsets[level][first], second: binding.look(eye, target, a)}
                else:
                    # Find a view above the aperture that can see the side of
                    # the cage. The emitter center itself can be inside solid.
                    for row in rows[5:]:
                        c, u, v, n = binding.frame(sources[row["id"]]["emitter"], a)
                        back = next((eye for height, dist, axis, sign in itertools.product(
                            (20, 12, 5), (80, 125, 175), (u, v), (-1, 1))
                                     for eye in [binding.add(binding.add(c, axis, sign * dist), n, -height)]
                                     if world.clear(eye, True, 8) and
                                     world.visible(eye, binding.add(c, axis, sign * 29), 2)), None)
                        if back:
                            viewsets[level]["behind-" + row["id"]] = binding.look(back, c, a)
                            break
                assert all(expected in row["modelBinding"] for row in rows)
                print(level, len(rows), Counter(r[3] for r in reports if r[0] == level))

            write_variant(out / "air15-27k13d.pk3", root / AIR15, documents)
            negative = deepcopy(documents)
            bulbs = [r for r in negative["t2_rancor"]["fixtures"] if "compactBulb" in r.get("modelBinding", {})]
            for row, key, value in zip(bulbs, ("material", "version", "sha256", "localCenter"),
                                       ("invalid/material", 99, "0" * 64, [0, 0, -38])):
                target = row["modelBinding"]["compactBulb"] if key in ("material", "version") else row["modelBinding"]
                target[key] = value
            # An explicit legacy "shellFree" claim still fails for the additive bulb.
            bulbs[4]["modelBinding"].pop("compactBulb")
            bulbs[4]["modelBinding"]["shellFree"] = True

            # The existing 27K10 negative control has a real stock shell.
            raw, _ = assets.read(f"maps/{STOCK_SHELL_MAP}.bsp")
            scene_data = rc.read(f"maps/{STOCK_SHELL_MAP}.lightscene.json")
            source = next(s for s in json.loads(scene_data)["sources"] if s["id"] == "model-168-0")
            path, entity = (source["origin"][k] for k in ("model", "entity"))
            assert path in replaced and source["emitter"]["kind"] == "rect"
            model, _ = assets.read(path)
            pose, _ = a.placement(a.bsp_entities(raw)[entity], "sp")
            shell = deepcopy(bulbs[-1])
            shell.update(id=source["id"], family=Path(path).name)
            shell["modelBinding"] = dict(a.local_aperture(pose, source["emitter"]),
                                         path=path, entity=entity, sha256=a.digest(model), shellFree=True,
                                         aperture={}, compactBulb=dict(version=1, surface=1, name="bulb",
                                                                      material=RANCOR_MATERIAL))
            name = PREFIX + STOCK_SHELL_MAP + ".json"
            stock = (json.loads(base.read(name)) if name in base.namelist() else
                     dict(map=STOCK_SHELL_MAP, bspSha256=a.digest(raw), sceneSha256=a.digest(scene_data), fixtures=[]))
            stock["version"] = 2
            stock["fixtures"].append(shell)
            negative[STOCK_SHELL_MAP] = stock
            viewsets[STOCK_SHELL_MAP] = a.VIEWS[STOCK_SHELL_MAP]
    finally:
        assets.close()
    write_variant(out / "air15-27k13d-negative.pk3", root / AIR15, negative)
    for level, doc in documents.items():
        (out / f"{level}.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    (out / "views.json").write_text(json.dumps(viewsets, indent=2) + "\n", encoding="utf-8")
    with (out / "fixture-ids.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(("map", "id", "entity", "decision"))
        writer.writerows(reports)


def replay(args):
    root, out = args.root.resolve(), args.output.resolve()
    data = args.fixtures.resolve()
    maps = args.maps or ([MAIN_MAPS[0], STOCK_SHELL_MAP] if args.case == "negative" else
                         ["t2_rancor"] if args.case == "perf" else list(MAIN_MAPS))
    views = json.loads((data / "views.json").read_bytes())
    runner.POSES.update({m: next(iter(views[m].values())) for m in maps})
    runner.CONTENT = a.CONTENT
    captures = []
    archive = data / ("air15-27k13d-negative.pk3" if args.case == "negative" else "air15-27k13d.pk3")

    def prepare(home):
        ui = home / "ui"
        ui.mkdir()
        (ui / "ingame.txt").write_text('loadmenu { "ui/fixture-pause.menu" }\n', encoding="ascii")
        (ui / "fixture-pause.menu").write_text(
            'menuDef { name "fixture_pause" rect 0 0 0 0 fullScreen 0 visible 1 '
            'onOpen { setcvar "cl_paused" "1"; } }\n', encoding="ascii")
        for path in (root / "build/hoth3-atmos/fog-accents-v2.pk3",
                     root / "build/fog-families/beam-shapes.pk3", archive):
            with ZipFile(path) as z:
                if any(n.lower().endswith((".bsp", ".ent", ".cfg")) for n in z.namelist()):
                    raise ValueError(f"Unexpected content in {path}")
            os.link(path, home / path.name)

    def sequence(_, level, _exposure):
        def controls(**overrides):
            default = dict(Mix=1, LocalLights=1, Scene=1, Accent=0, Bsp=1, Sun=1, Sh=0, MapMode=1,
                           ReplaceBspBeams=1, ModelBeams=1, ShaftIntegration=1, FixtureBeams=1,
                           FixtureBeamMix=2, FixtureCompactBulbs=1, FixtureModelApertures=1,
                           **{name: 0 for name in ("Fx", "Gameplay", "Placed", "AutoLtc", "Map",
                                                  "Glow", "Emissive", "SurfaceLight", "Additive")})
            return [f"r_vfog{k} {v}" for k, v in dict(default, **overrides).items()]

        initial = runner.POSES[level]
        pose = "fxcam " + " ".join(map(str, initial))
        commands = ["developer 1", "r_we outsideshake 0", "fixedtime 100", "exitview", "wait 210",
                    pose, "wait 30", "exitview", "cam_disable", "lock_disable", "wait 80", pose,
                    "wait 30", "fixedtime 1", "r_volumetricFogTemporal 0", "r_volumetricFogHybrid 0",
                    "r_volumetricFogL2 0", "r_volumetricFogCompare 0", "r_vfogAccentLibrary 1",
                    "r_vfogArtDensity 1", "r_vfogArtScatter 1", "r_vfogModelBeamHideOnly 0",
                    "r_we seed 27027", "r_we freeze", "fx_freeze 2", "d_npcfreeze 1",
                    "cam_disable", "wait 8", "uimenu fixture_pause", "wait 24", "cl_paused", "sv_paused", pose,
                    "r_screenshotJpegQuality 98", f"which {PREFIX}{level}.json"]
        if args.case == "perf":
            commands += ["com_maxfps 0", "com_maxfpsUnfocused 0", "com_maxfpsMinimized 0"]
            for index, enabled in enumerate((0, 1, 1, 0)):
                label = f"bulbs{enabled}-{index}"
                commands += controls(FixtureCompactBulbs=enabled) + ["wait 64", f"echo K13D_PERF {level} {label}",
                                                                    "r_vfogStatus"]
                commands += runner.timing_windows(level, label, 32)
                for _ in range(3):
                    commands += ["wait 4", "r_vfogStatus"]
            return commands
        if args.case == "negative":
            commands += controls() + ["wait 36", f"echo K13D_STATUS {level} negative", "r_vfogStatus"]
            if level == STOCK_SHELL_MAP:
                for enabled in (0, 1):
                    shot = f"{level}-stock-shell-{enabled}"
                    captures.append(shot)
                    commands += controls(FixtureCompactBulbs=enabled, ModelBeams=0, ReplaceBspBeams=0)
                    commands += [pose, "wait 24", f"screenshot {shot}", "wait 8"]
            else:
                for tag, camera in views[level].items():
                    if not tag.startswith("behind-"):
                        continue
                    move = "fxcam " + " ".join(map(str, camera))
                    for enabled in (0, 1):
                        shot = f"{level}-{tag}-{enabled}"
                        captures.append(shot)
                        commands += controls(FixtureCompactBulbs=enabled)
                        commands += [move, "wait 24", f"echo K13D_STATUS {level} {tag}-{enabled}",
                                     "r_vfogStatus", f"screenshot {shot}", "wait 8"]
            return commands

        for tag, camera in views[level].items():
            move = "fxcam " + " ".join(map(str, camera))
            profiles = {"volume": {}, "bulb-only": dict(FixtureBeams=0)}
            if tag == next(iter(views[level])):
                profiles["legacy"] = dict(FixtureCompactBulbs=0, FixtureModelApertures=0)
                if level == "t2_rancor":
                    profiles["standalone"] = dict(Scene=0, Accent=0)
            for label, overrides in profiles.items():
                shot = f"{level}-{tag}-{label}"
                captures.append(shot)
                commands += controls(**overrides) + [move, "wait 32", f"echo K13D_STATUS {level} {tag}-{label}",
                                                      "r_vfogStatus", f"screenshot {shot}", "wait 8"]
        return commands

    opts = SimpleNamespace(main=root, output=out, maps=maps, renderer=args.renderer,
                           cache=args.cache, seed=root / "build/od25/finalbody/profile.json",
                           size=(640, 360), timeout=1800, commit="27K13D", profile="rc",
                           mode="perf" if args.case == "perf" else "visual", force_height=False,
                           force_sun=False, warmup=45, frames=32, paired=True, fx=False, repeats=1)
    runner.run(opts, sequence, (b"r_vfogFixtureCompactBulbs",), minimum_free=64 * 1024**2, prepare_home=prepare,
               link_binaries=True, shader_cache=bool(args.cache),
               seed_overrides=dict(r_vfogMix=1, r_lightSceneFog=1, r_lightSceneFogScaleEnable=1,
                                   r_volumetricFogDlightShadows=1, r_bloom=1, r_depthPrepass=1,
                                   r_mergeLeafSurfaces=1, r_volumetricFog=2, r_volumetricFogFar=6400,
                                   r_vfogFixtureBeams=1, r_vfogFixtureBeamMix=2, r_vfogFixtureCompactBulbs=0))
    for label in captures:
        path = out / "home/base/screenshots" / (label + ".jpg")
        if not path.is_file() or not path.read_bytes().endswith(b"\xff\xd9"):
            raise RuntimeError(f"Missing or incomplete screenshot: {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--renderer", type=Path)
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--case", choices=("visual", "negative", "perf"), default="visual")
    parser.add_argument("--maps", nargs="+", choices=(*MAIN_MAPS, STOCK_SHELL_MAP))
    args = parser.parse_args()
    if args.renderer:
        if not args.fixtures or args.renderer.name.lower() != "rdsp-rend2_x86_64.dll":
            parser.error("Replay requires --fixtures and a Release rdsp-rend2_x86_64.dll")
        replay(args)
    else:
        author(args.root.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
