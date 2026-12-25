"""Author and replay the isolated 27K13 fixture libraries in hidden SP."""

import argparse
from collections import Counter, defaultdict
import shutil
from copy import deepcopy
import csv
import itertools
import json
import math
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile


HOTH = "hoth3"
ARCH = "t2_dpred"
LARGE = "vjun3"
MAPS = (HOTH, ARCH, LARGE)
ARCH_MODEL = "models/map_objects/imperial/archway.md3"
ARCH_MATERIAL = "models/map_objects/imperial/archway_lights"
PREFIX = "lighting/fixture-beams/"
PACKAGE = "zz-27k13-fixtures.pk3"
HOTH_FAMILIES = ("textures/hoth/light_ceiling", "textures/hoth/lights_tube")
SAMPLES = ((0, 0), (-.35, -.35), (-.35, .35), (.35, -.35), (.35, .35))


def add(a, b, scale=1):
    return tuple(x + y * scale for x, y in zip(a, b))


def unit(v):
    return tuple(x / max(1e-12, math.sqrt(sum(y * y for y in v))) for x in v)


def frame(e, a):
    return e["center"], e["right"], a.cross(e["direction"], e["right"]), e["direction"]


def coverage(points, normal, emitter, tolerance, a):
    center, right, up, forward = frame(emitter, a)
    if a.dot(normal, forward) < .96:
        return 0
    p, q, r = [[a.dot(a.sub(point, center), axis) for axis in (right, up, forward)]
               for point in points]
    if max(abs(v[2]) for v in (p, q, r)) > tolerance:
        return 0
    b, c = a.sub(q, p), a.sub(r, p)
    det = b[0] * c[1] - c[0] * b[1]
    if abs(det) < .001:
        return 0
    mask = 0
    for i, (x, y) in enumerate(SAMPLES):
        x, y = x * emitter["size"][0] - p[0], y * emitter["size"][1] - p[1]
        u = (x * c[1] - y * c[0]) / det
        v = (y * b[0] - x * b[1]) / det
        if u >= -.0001 and v >= -.0001 and u + v <= 1.0001:
            mask |= 1 << i
    return mask


def hits(triangles, emitter, tolerance, a):
    combined, anchor, used = 0, None, set()
    for index, (points, normal) in enumerate(triangles):
        hit = coverage(points, normal, emitter, tolerance, a)
        combined |= hit
        if hit:
            used.add(index)
        if hit & 1 and anchor is None:
            anchor = index
    return combined == 31, anchor, used


def fixture(source, family, world, a, approved=True):
    emitter = source["emitter"]
    center, right, up, forward = frame(emitter, a)
    width, height = emitter["size"]
    spread = .12
    shape = "curtain" if width / height > 2.7 else "panel"

    def clear(distance):
        middle = add(center, forward, distance)
        return all(world.clear(add(add(middle, right, x * (width * .29 + distance * spread * .5)),
                                  up, y * (height * .29 + distance * spread * .5)), False, .3)
                   for x, y in itertools.product((-1, 0, 1), repeat=2))

    start = next((distance for distance in (6, 9, 12, 16, 22, 28) if clear(distance)), None)
    if start is None:
        return None
    reach = start
    for distance in range(start + 4, min(122, int(source["rangeWorld"])) + 1, 4):
        if not clear(distance):
            break
        reach = distance
    if reach - start < 28:
        return None
    return dict(id=source["id"], family=family, approved=approved, shape=shape,
                startWorld=start, reachWorld=reach, edgeWorld=min(8, max(3, min(width, height) * .25)),
                strength=1.2, density=.000042, spread=spread)


def source_allowed(source):
    return (source["emitter"]["kind"] == "rect" and source["channels"]["fog"] and source["channels"]["shadows"]
            and source.get("fogScale", 1) > 0 and not source.get("fogProxy"))


def existing_shell(shells, emitter, item, a):
    center, right, up, forward = frame(emitter, a)
    flare = item["reachWorld"] * item["spread"]
    for bounds in shells:
        middle = [sum(ends) / 2 for ends in zip(*bounds)]
        half = [(hi - lo) / 2 for lo, hi in zip(*bounds)]
        delta = a.sub(middle, add(center, forward, item["reachWorld"] / 2))
        limits = [emitter["size"][0] / 2 + flare, emitter["size"][1] / 2 + flare, item["reachWorld"] / 2]
        if all(abs(a.dot(delta, axis)) <= extent + a.dot(half, tuple(map(abs, axis)))
               for axis, extent in zip((right, up, forward), limits)):
            return True
    return False


def hoth_entries(sources, faces, world, shell_bounds, candidate_csv, a):
    by_material = defaultdict(list)
    for face in faces:
        if face["model"] == 0 and face["kind"] in (1, 3) and face["material"] in HOTH_FAMILIES:
            by_material[face["material"]].append(face)
    entries, evidence = [], []
    for row in csv.DictReader(candidate_csv):
        source = sources[row["id"]]
        emitter, origin = source["emitter"], source["origin"]
        center, right, up, forward = frame(emitter, a)
        found = []
        for face in by_material[origin["shader"]]:
            offsets = [a.sub(v["p"], center) for v in face["vertices"]]
            columns = [[a.dot(p, axis) for p in offsets] for axis in (right, up, forward)]
            if (columns[0] and all(min(col) <= 1 and max(col) >= -1 for col in columns[:2])
                    and max(map(abs, columns[2])) <= 12 and a.dot(forward, face["vertices"][0]["normal"]) >= .96):
                found.append(face)
        candidate = " ".join(str(f["ordinal"]) for f in found)
        if len(found) != 1 or candidate != row["possibleFaces"]:
            evidence.append((source["id"], candidate, "candidate changed"))
            continue
        face = found[0]
        vertices = face["vertices"]
        triangles = []
        for i in range(0, len(face["indices"]), 3):
            verts = [vertices[index] for index in face["indices"][i:i + 3]]
            normal = unit(tuple(map(sum, zip(*(v["normal"] for v in verts)))))
            triangles.append(([v["p"] for v in verts], normal))
        complete, _, _ = hits(triangles, emitter, 2, a)
        item = fixture(source, origin["shader"], world, a) if source_allowed(source) else None
        reason = ("missing triangle coverage" if not complete else "blocked or ineligible" if not item else
                  "nearby stock shell" if existing_shell(shell_bounds, emitter, item, a) else "authored")
        evidence.append((source["id"], candidate, reason))
        if reason == "authored":
            entries.append(dict(item, surfaceBinding={"surface": face["ordinal"]}))
    return entries, evidence


def arch_entries(sources, raw, world, shell_bounds, assets, additive, a):
    blob, _ = assets.read(ARCH_MODEL)
    meshes = a.decode_md3(blob)
    mesh = next(m for m in meshes["surfaces"] if m["renderer_name"] == "light")
    if (meshes["frames"] != 1 or list(map(a.material_key, mesh["shaders"])) != [ARCH_MATERIAL]
            or any(a.shell(a.material_key(m), additive) for s in meshes["surfaces"] for m in s["shaders"])):
        raise ValueError("Stock archway mesh or shell changed")
    entities = a.bsp_entities(raw)
    entries, evidence, views = [], [], {}
    for entity in (993, 998, 999):
        pose, issues = a.placement(entities[entity], "sp")
        if set(issues) - {"scalar_trailing_tokens_ignored_by_loader"} or entities[entity]["fields"]["model"].lower() != ARCH_MODEL:
            raise ValueError(f"Invalid static archway {entity}")
        pair = [sources[f"model-{entity}-{side}"] for side in range(2)]
        points = [a.transform(v, pose) for v in mesh["positions"]]
        normals = [unit(tuple(sum(n[k] * pose["columns"][k][d] / pose["scale"][k]**2
                                  for k in range(3)) for d in range(3))) for n in mesh["normals"]]
        triangles = [([points[i] for i in tri], unit(tuple(map(sum, zip(*(normals[i] for i in tri))))))
                     for tri in mesh["triangles"]]
        results = [hits(triangles, s["emitter"], 3, a) for s in pair]
        for source, (complete, anchor, used) in zip(pair, results):
            emitter = source["emitter"]
            item = fixture(source, "archway.md3", world, a) if source_allowed(source) else None
            reason = ("ambiguous lit mesh" if not all(result[0] for result in results) or results[0][2] & results[1][2]
                      else "blocked or ineligible" if not item else
                      "nearby stock shell" if existing_shell(shell_bounds, emitter, item, a) else "authored")
            evidence.append((source["id"], str(anchor), reason))
            if reason != "authored":
                continue
            binding = dict(a.local_aperture(pose, emitter), path=ARCH_MODEL, entity=entity,
                           sha256=a.digest(blob), shellFree=True,
                           aperture=dict(surface=mesh["ordinal"], name="light", material=ARCH_MATERIAL, triangle=anchor))
            entries.append(dict(item, modelBinding=binding))
        if entity == 993:
            first, right, up, forward = frame(pair[0]["emitter"], a)
            second = pair[1]["emitter"]["center"]
            middle = add(first, a.sub(second, first), .5)
            for index, aim in enumerate((first, middle, second)):
                target = add(aim, forward, 34)
                camera = next((p for distance in (210, 150, 100)
                               for lateral in (0, 40, -40, 80, -80)
                               for p in [add(add(aim, forward, distance), right, lateral)]
                               if world.clear(p, True, 8) and world.visible(p, target, 4)), None)
                if camera:
                    views[("left", "center", "right")[index]] = look(camera, target, a)
    return entries, evidence, views


def look(camera, target, a):
    x, y, z = a.sub(target, camera)
    return [*camera, math.degrees(math.atan2(y, x)), -math.degrees(math.atan2(z, math.hypot(x, y)))]


def pack(path, documents):
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for level, doc in documents.items():
            archive.writestr(PREFIX + level + ".json", json.dumps(doc, separators=(",", ":"), allow_nan=False))


def author(root, out, a):
    sys.path.insert(0, str(root / "build/fog27-top-lamps"))
    from rank import World
    from audit_fog27k10 import shell_materials

    out.mkdir(parents=True, exist_ok=True)
    asset_home = out / "assets"
    asset_home.mkdir(exist_ok=True)
    for name in a.CONTENT:
        target = asset_home / name
        if not target.exists():
            os.link(a.INSTALL / name, target)
    if {file.name for file in asset_home.iterdir()} != set(a.CONTENT):
        raise ValueError("Unexpected archives in authoring directory")
    assets = a.Assets(asset_home)
    views = json.loads((root / "build/air13/views.json").read_bytes())
    documents = {}
    evidence = []
    hoth_sources = {}
    try:
        additive = shell_materials(assets)
        with ZipFile(a.SCENE) as scene_pack:
            for level in MAPS:
                raw, _ = assets.read(f"maps/{level}.bsp")
                scene_bytes = scene_pack.read(f"maps/{level}.lightscene.json")
                scene = json.loads(scene_bytes)
                if scene["bspSha256"] != a.digest(raw):
                    raise ValueError(f"BSP differs from LightScene on {level}")
                air = "air14/air-27z-v13.pk3" if level == ARCH else "air13/air-27z-v12.pk3"
                with ZipFile(root / "build" / air) as library:
                    doc = json.loads(library.read(PREFIX + level + ".json"))
                if doc["sceneSha256"] != a.digest(scene_bytes) or doc["bspSha256"] != a.digest(raw):
                    raise ValueError(f"AIR fixture library differs from the stock inputs on {level}")
                doc["version"] = 2
                sources = {s["id"]: s for s in scene["sources"]}
                faces = a.read_bsp(raw)
                world = World(raw)
                shell_bounds = []
                for face in faces:
                    if face["vertices"] and a.shell(face["material"], additive):
                        columns = list(zip(*(v["p"] for v in face["vertices"])))
                        shell_bounds.append((tuple(map(min, columns)), tuple(map(max, columns))))
                if level == HOTH:
                    hoth_sources = sources
                    with (root / "build/air13/hothmatch.csv").open(newline="") as candidate_csv:
                        entries, rows = hoth_entries(sources, faces, world, shell_bounds, candidate_csv, a)
                    admitted = set()
                    added = 0
                    for entry in entries:
                        emitter = sources[entry["id"]]["emitter"]
                        center, right, up, forward = frame(emitter, a)
                        orientation = tuple(round(v, 1) for v in forward)
                        if orientation in admitted and added >= 4:
                            continue
                        target = add(center, forward, 30)
                        camera = next((p for distance in (195, 145, 95) for axis in (right, up)
                                       for side in (-1, 1) for p in [add(add(center, forward, distance * .65),
                                                                      axis, side * distance * .76)]
                                       if world.clear(p, True, 8) and world.visible(p, target, 4)
                                       and world.visible(p, center, 4)), None)
                        if camera:
                            views[level][entry["id"]] = look(camera, target, a)
                            admitted.add(orientation)
                            added += 1
                elif level == ARCH:
                    entries, rows, views[level] = arch_entries(sources, raw, world, shell_bounds, assets, additive, a)
                else:
                    entries, rows = [], []
                    occupied = {item["surface"] for item in doc["fixtures"]}
                    for source in sources.values():
                        if not source_allowed(source):
                            continue
                        origin = source["origin"]
                        index = origin.get("surface", -1)
                        if (origin["kind"] != "shader" or index in occupied or not 0 <= index < len(faces)
                                or faces[index]["model"] != 0 or a.shell(origin["shader"], additive)):
                            continue
                        item = fixture(source, origin["shader"], world, a, approved=False)
                        if item and not existing_shell(shell_bounds, source["emitter"], item, a):
                            entries.append(dict(item, surface=index, shellSurface=-1))
                            occupied.add(index)
                            rows.append((source["id"], index, "authored candidate"))
                doc["fixtures"] += entries
                documents[level] = doc
                evidence.extend((level, *row) for row in rows)
                print(level, len(doc["fixtures"]), Counter(row[2] for row in rows))
    finally:
        assets.close()
    pack(out / PACKAGE, documents)
    for level, doc in documents.items():
        (out / f"{level}.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    with (out / "fixture-ids.csv").open("w", newline="", encoding="utf-8") as result:
        writer = csv.writer(result)
        writer.writerow(("map", "id", "surface_or_triangle", "decision"))
        writer.writerows(evidence)
    (out / "views.json").write_text(json.dumps(views, indent=2) + "\n", encoding="utf-8")

    large = documents[LARGE]
    for count in (255, 256, 257):
        if len(large["fixtures"]) < count:
            raise ValueError("Insufficient real Vjun fixtures for boundary controls")
        pack(out / f"zz-27k13-{count}.pk3", {LARGE: dict(large, fixtures=large["fixtures"][:count])})
    wrong, arch = deepcopy(documents[HOTH]), deepcopy(documents[ARCH])
    panels = [item for item in wrong["fixtures"] if "surfaceBinding" in item]
    panels[0]["family"] = "textures/hoth/not_the_lamp"
    center = hoth_sources[panels[1]["id"]]["emitter"]["center"]
    neighbor = min((item for item in panels[2:] if item["family"] == panels[1]["family"]
                    and item["surfaceBinding"] != panels[1]["surfaceBinding"]),
                   key=lambda item: math.dist(center, hoth_sources[item["id"]]["emitter"]["center"]))
    panels[1]["surfaceBinding"] = neighbor["surfaceBinding"]
    parts = [item for item in arch["fixtures"] if "aperture" in item.get("modelBinding", {})]
    if parts:
        parts[0]["modelBinding"]["aperture"]["triangle"] = parts[1]["modelBinding"]["aperture"]["triangle"]
        arch["fixtures"].append(deepcopy(parts[-1]))
    pack(out / "zz-27k13-negative.pk3", {
        HOTH: wrong, ARCH: arch, LARGE: dict(large, fixtures=large["fixtures"][:255])})
    pair = [item for item in documents[ARCH]["fixtures"] if item["id"] in {"model-993-0", "model-993-1"}]
    pack(out / "zz-27k13-wrong-bsp.pk3", {
        HOTH: dict(wrong, bspSha256="0" * 64),
        ARCH: dict(documents[ARCH], fixtures=[item for item in pair if item["id"] == "model-993-0"]),
        LARGE: dict(large, fixtures=large["fixtures"][:257])})
    if len(pair) == 2:
        pack(out / "zz-27k13-arch-pair.pk3", {ARCH: dict(documents[ARCH], fixtures=pair)})
        for side, item in enumerate(pair):
            pack(out / f"zz-27k13-arch-{side}.pk3", {ARCH: dict(documents[ARCH], fixtures=[item])})

def replay(args, runner):
    root, out = args.root.resolve(), args.output.resolve()
    assets = args.fixtures.resolve()
    maps = args.maps
    views = json.loads((assets / "views.json").read_bytes())
    poses = {HOTH: "hall", ARCH: "center", LARGE: "panel-7957-0"}
    runner.POSES.update({m: views[m][poses[m]] for m in maps})
    runner.CONTENT = tuple(f"assets{i}.pk3" for i in range(4)) + tuple(
        f"improv_{i}_materials.pk3" for i in range(10, 14))
    package = args.package.resolve() if args.package else assets / PACKAGE
    if args.renderer.name.lower() != "rdsp-rend2_x86_64.dll":
        raise ValueError("Use a Release SP DLL named rdsp-rend2_x86_64.dll")
    captures = []

    def prepare(home):
        ui = home / "ui"
        ui.mkdir()
        (ui / "ingame.txt").write_text('loadmenu { "ui/fixture-pause.menu" }\n', encoding="ascii")
        (ui / "fixture-pause.menu").write_text(
            'menuDef { name "fixture_pause" rect 0 0 0 0 fullScreen 0 visible 1 '
            'onOpen { setcvar "cl_paused" "1"; } }\n', encoding="ascii")
        for name in ("hoth3-atmos/fog-accents-v2.pk3", "fog-families/beam-shapes.pk3",
                     "air14/air-27z-v13.pk3" if ARCH in maps else "air13/air-27z-v12.pk3"):
            path = root / "build" / name
            os.link(path, home / path.name)
        with ZipFile(package) as archive:
            if any(name not in {PREFIX + m + ".json" for m in MAPS} for name in archive.namelist()):
                raise ValueError("Unexpected content in fixture-only override")
        os.link(package, home / PACKAGE)

    def sequence(_, level, _exposure):
        controls = dict(Mix=1, LocalLights=1, Scene=0, Accent=0, Bsp=1, Sun=1, Sh=0,
                        MapMode=1, ReplaceBspBeams=1, ModelBeams=1, ShaftIntegration=1,
                        FixtureBeams=1, FixtureBeamMix=2, FixtureBeamScale=1,
                        FixtureBspBindings=1, FixtureModelApertures=1, FixtureBudget=8,
                        **{name: 0 for name in ("Fx", "Gameplay", "Placed", "AutoLtc", "Map",
                                                "Glow", "Emissive", "SurfaceLight", "Additive")})

        def settings(**profile):
            return [f"r_vfog{name} {value}" for name, value in dict(controls, **profile).items()]

        pose = "fxcam " + " ".join(map(str, runner.POSES[level]))
        commands = ["developer 1", "r_we outsideshake 0", "fixedtime 100", "exitview", "wait 145",
                    pose, "exitview", "cam_disable", "lock_disable", "wait 30", pose, "fixedtime 1",
                    "r_we seed 27027", "r_we freeze", "fx_freeze 2", "d_npcfreeze 1",
                    "uimenu fixture_pause", "wait 24", "cl_paused", "sv_paused", pose,
                    "r_volumetricFogTemporal 0", "r_volumetricFogHybrid 0", "r_volumetricFogL2 0",
                    "r_vfogAccentLibrary 1", "r_vfogArtDensity 1", "r_vfogArtScatter 1",
                    "r_vfogModelBeamHideOnly 0", "r_vfogModelBeamDust 0.0005",
                    "r_volumetricFogCompare 0", "r_screenshotJpegQuality 96",
                    f"which {PREFIX}{level}.json"]
        if args.case == "perf":
            commands += ["com_maxfps 0", "com_maxfpsUnfocused 0", "com_maxfpsMinimized 0"]
            for index, profile in enumerate((dict(Scene=1, Accent=1),) * 2):
                commands += settings(**profile) + ["wait 24", f"echo K13_STATUS {level} perf-{index}",
                                                    "r_vfogStatus", "r_vfogLightStats"]
                commands += runner.timing_windows(level, f"perf-{index}", 48)
                for _ in range(5):
                    commands += ["wait 4", "r_vfogStatus"]
            if level == LARGE and package.name == PACKAGE:
                commands += settings(Scene=1, Accent=1, FixtureBeams=2)
                for label, offset in (("initial", 0), ("left", -15), ("right", 15), ("return", 0)):
                    camera = runner.POSES[level].copy()
                    camera[3] += offset
                    commands += ["fxcam " + " ".join(map(str, camera)), "wait 36",
                                 f"echo K13_TURN {level} {label}", "r_vfogStatus"]
            return commands
        if args.case == "audit" or (args.case == "controls" and level != ARCH):
            return commands + settings(Scene=1, Accent=1) + [
                "wait 24", f"echo K13_STATUS {level} audit", "r_vfogStatus"]

        tags = ([poses[level], *[tag for tag in views[level] if tag.startswith("ltc-")][:8]] if level == HOTH
                else [tag for tag in ("left", "center", "right") if tag in views[level]] if level == ARCH
                else [poses[level], "turn-left", "turn-right"])
        if args.case in ("single", "controls"):
            tags = [poses[level]]
        for tag in tags:
            pose = views[level].get(tag, views[level][poses[level]][:]).copy()
            if tag.startswith("turn-"):
                pose[3] += -15 if tag == "turn-left" else 15
            profiles = dict(full=dict(Scene=1, Accent=1), forms0=dict(Scene=1, Accent=1, FixtureBeams=0))
            if tag == poses[level] and args.case not in ("single", "controls"):
                profiles.update(scene=dict(Scene=1), accent=dict(Accent=1), standalone={},
                                old=dict(Scene=1, Accent=1, FixtureBspBindings=0, FixtureModelApertures=0))
            if level == LARGE:
                profiles = {"large": dict(Scene=1, Accent=1, FixtureBeams=2),
                            "approved": dict(Scene=1, Accent=1)}
            for label, profile in profiles.items():
                name = f"{tag}-{label}"
                captures.append(f"{level}-{name}.jpg")
                commands += settings(**profile) + ["fxcam " + " ".join(map(str, pose)), "wait 16",
                                                    f"echo K13_STATUS {level} {name}", "r_vfogStatus",
                                                    f"screenshot {level}-{name}", "wait 5"]
                if level == ARCH and tag == poses[level] and label in ("full", "forms0"):
                    captures.append(f"{level}-{name}-density.jpg")
                    commands += ["r_volumetricFogDebug 1", "wait 12",
                                 f"screenshot {level}-{name}-density", "wait 5", "r_volumetricFogDebug 0"]
        return commands

    opts = SimpleNamespace(main=root, output=out, maps=maps, renderer=args.renderer,
                           cache=args.cache, seed=root / "build/od25/finalbody/profile.json",
                           size=(640, 360), timeout=1800, commit="27K13",
                           mode="perf" if args.case == "perf" else "visual", profile="rc",
                           force_height=False, force_sun=False, warmup=45, frames=48, paired=True, fx=False, repeats=1)
    runner.run(opts, sequence, (b"r_vfogFixtureBspBindings",),
               minimum_free=(12 if args.cache else 4) * 1024**2,
               prepare_home=prepare, shader_cache=bool(args.cache), link_binaries=True, seed_overrides=dict(
                   r_vfogMix=1, r_lightSceneFog=1, r_lightSceneFogScaleEnable=1,
                   r_volumetricFogDlightShadows=1, r_bloom=1, r_depthPrepass=1, r_mergeLeafSurfaces=1,
                   r_volumetricFog=2, r_volumetricFogFar=6400, r_vfogFixtureBeams=1,
                   r_vfogFixtureBeamMix=2, r_vfogFixtureBspBindings=1, r_vfogFixtureModelApertures=1))
    missing = []
    for name in captures:
        path = out / "home/base/screenshots" / name
        data = path.read_bytes() if path.is_file() else b""
        if not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
            missing.append(name)
    if missing:
        raise RuntimeError("Missing or incomplete screenshots: " + ", ".join(missing))
    for name in ("openjk_sp.x86_64.exe", args.renderer.name, "SDL2.dll", "rend2_glslc.exe",
                 "home/base/jagamex86_64.dll"):
        (out / name).unlink()
    if args.cache:
        # Only the private replay copy is disposable. Keep the input cache.
        shutil.rmtree(out / "home/base/glslcache")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--renderer", type=Path, help="Replay with this SP DLL instead of generating libraries")
    parser.add_argument("--fixtures", type=Path, help="Output directory of the authoring run")
    parser.add_argument("--package", type=Path)
    parser.add_argument("--cache", type=Path, help="Optional input shader cache, copied into the replay home")
    parser.add_argument("--maps", nargs="+", default=list(MAPS), choices=MAPS)
    parser.add_argument("--case", choices=("visual", "perf", "audit", "single", "controls"), default="visual")
    args = parser.parse_args()
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(args.root.resolve()), str(args.root.resolve() / "tools/rend2")]
    if args.renderer:
        if not args.fixtures:
            parser.error("--fixtures is required for replay")
        import audit_fog27a
        replay(args, audit_fog27a)
    else:
        import audit_fog27k10
        author(args.root.resolve(), args.output.resolve(), audit_fog27k10)


if __name__ == "__main__":
    main()
