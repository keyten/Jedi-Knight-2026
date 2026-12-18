"""Hidden SP regression. Arguments are a reference checkout, fresh output directory and seeded SP game DLL."""
import json
import re
from pathlib import Path
import shutil
import subprocess
import argparse
import zipfile


def door_sequence():
    # Unlock the existing Hall_Entrance pair, enter the trigger and back out.
    # The physical player moves independently of the fixed render camera.
    camera = "fxcam 6352 -2550 663 -90 1"
    far = "setviewpos 6352 -2510 680 -90"
    near = "setviewpos 6390 -2698 674 -90"
    cfg = ["set helpUsObi 1", "developer 0", "devmap hoth2", "wait 330", "set helpUsObi 1",
           "fixedtime 16", "developer 1", "r_captureShaderTime 1000", "cam_disable", "lock_disable",
           "exitview", "god", "notarget", "cg_draw2D 0", "cg_drawGun 0", "cg_thirdPerson 0",
           "con_notifytime -1", "fx_freeze 2", "use Hall_Entrance", far, "wait 30", camera, "wait 100",
           camera, "wait 50", "r_lightSceneInfo", "r_ltcShadowStats", "screenshot_tga closed-scene",
           "wait 8", "cam_disable", near, "wait 26", far, "wait 4", camera, "wait 30",
           "r_lightSceneInfo", "r_ltcShadowStats", "screenshot_tga open-scene", "wait 65"]
    for i in range(42):
        cfg += [camera, "wait 4", f"screenshot_tga cycle-{i:02d}", "wait 4"]
    return cfg + ["r_lightSceneInfo", "r_ltcShadowStats", "screenshot_tga return-scene",
                  "wait 80", "screenshot_tga settled-scene", "wait 8"]


def check_door(home, log):
    assert "map=hoth2 status=ready" in log and "fog local=scene" in log
    assert len(re.findall(r"id=panel-5891-0 .*shadow=resident \+ dynamic", log)) >= 3

    def read(name):
        data = (home / "screenshots" / (name + ".tga")).read_bytes()
        assert len(data) == 18 + 640*360*3
        # Bottom-up BGR. Locate the green indicators separately from the
        # region used to measure fog, so timing can vary across machines.
        def crop(x, y, w, h):
            return b"".join(data[18+((359-j)*640+x)*3:18+((359-j)*640+x+w)*3] for j in range(y, y+h))
        center = max(crop(298, 79, 44, 39)[1::3])
        side = max(crop(193, 79, 28, 39)[1::3])
        return center, side, crop(248, 135, 144, 110)

    center, side, initial = read("closed-scene")
    assert center > 160 and side < 100
    def error(region):
        return sum(abs(x-y) for x, y in zip(region, initial)) / len(initial)

    center, side, opened = read("open-scene")
    assert center < 160 and side > 100 and error(opened) > 10
    errors = []
    for i in range(42):
        center, side, region = read(f"cycle-{i:02d}")
        if center > 160 and side < 100:
            errors.append(error(region))
    assert errors and max(errors) < 5, errors
    for name in ("return-scene", "settled-scene"):
        center, side, region = read(name)
        assert center > 160 and side < 100 and error(region) < 1
    print("Door ROI RGB8 MAE, open / worst closed / settled", error(opened), max(errors), error(region))


def capture(reference, out, enabled, seeded, mode=2, door=False):
    root = Path(__file__).resolve().parents[2]
    home = out / "home/base"
    home.mkdir(parents=True)
    for name in ("openjk_sp.x86_64.exe", "rdsp-rend2_x86_64.dll", "jagamex86_64.dll", "SDL2.dll", "rend2_glslc.exe"):
        src = seeded if name.startswith("jagame") else next(d / name for d in (root / "build/msvc/Release", reference / "build/msvc/Release",
                                      root / "lib/SDL2/bin/x64") if (d / name).exists())
        shutil.copy2(src, home if name.startswith("jagame") else out)
    settings = dict(r_lightScene=mode, r_lightSceneLocal=1, r_lightSceneFog=enabled, r_lightSceneShadows=enabled,
                    r_ltcStaticShadows=2, r_dlightMode=2, r_forwardPlus=1, r_ltcAreaLights=1, r_ltcMaxLights=96,
                    r_volumetricFog=2, r_volumetricAreaLights=1, r_volumetricFogStaticScale=0,
                    r_volumetricFogHeight=1, r_volumetricFogHeightBase=1024, r_depthPrepass=1,
                    r_hdr=1, r_linearLighting=1, r_pbrPhysical=int(mode == 2), r_cameraMode=1, r_cameraISO=100, r_cameraAperture=8, r_cameraShutterSeconds=.016, r_gameplayAutoExposure=0,
                    r_autoExposure=0, r_cameraExposure=0, r_picmip=2, r_shaderProgramLazy=1, r_shaderProgramCache=0,
                    r_mode=-1, r_customwidth=384, r_customheight=216, r_swapInterval=0, com_maxfps=90,
                    com_maxfpsUnfocused=90, com_maxfpsMinimized=90, r_motionBlur=0, r_toneMap=1, in_mouse=0, in_nograb=1)
    if door:
        settings.update(r_customwidth=640, r_customheight=360, r_cameraAperture=5.6,
                        r_volumetricFogHeightOpaqueDistance=850, r_volumetricFogHeightBase=700,
                        r_volumetricFogFar=800, r_volumetricFogQuality=2, r_volumetricFogDlightScale=1,
                        r_sunlightMode=0, r_atmosphere=0, r_volumetricFogHistoryWeight=.85,
                        r_volumetricFogJitter=0, r_ltcAutoAreaLights=0, r_ltcMaxLights=32)
    (home / "openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k, v in settings.items()))
    cfg = ["wait 10"]
    maps = ["hoth2", "t3_stamp", "hoth3"] if enabled and mode == 2 else ["hoth2"]
    with zipfile.ZipFile(home / "zz_visibility.pk3", "x", zipfile.ZIP_DEFLATED) as z:
        for name in maps:
            member = f"maps/{name}.lightscene.json"
            if door:
                z.write(root / "build/relighting/lightscene" / member, member)
                cfg += door_sequence()
                break
            doc = json.loads((root / "build/relighting/lightscene" / member).read_bytes())
            if name == "hoth3":
                doc["bspSha256"] = "0" * 64
            pose = json.loads((reference / f"build/relighting/{name}/survey/index.json").read_bytes())["views"][0]["pose"]
            if name == "hoth2":
                # Synthetic fog-only test. Same geometry, 65 distinct IDs,
                # reversed input order. No surface channel can select them.
                panels = [s for s in doc["sources"] if s["emitter"]["kind"] == "rect"][:65]
                for i, panel in enumerate(panels):
                    panel["id"] = f"fog-{i:02d}"
                    panel["channels"] = {k: k in ("fog", "shadows") for k in panel["channels"]}
                    panel["rangeWorld"] = 320
                    panel["emitter"].update(center=[pose[0]+60, pose[1]+60, pose[2]+40],
                                            direction=[0, 0, -1], right=[1, 0, 0], size=[16, 16],
                                            luminanceNits=18000)
                doc["sources"] = panels[::-1]
            z.writestr(member, json.dumps(doc))
            camera = "fxcam " + " ".join(map(str, pose))
            cfg += ["set helpUsObi 1", "developer 0", f"devmap {name}", "wait 350", "set helpUsObi 1",
                    "fixedtime 16", "developer 1", "r_captureShaderTime 0", "cam_disable", "lock_disable",
                    "exitview", "god", "notarget", "noclip", "cg_draw2D 0", "cg_drawGun 0", "cg_thirdPerson 0",
                    "con_notifytime -1", "fx_freeze 2", "wait 8"] + [camera, "wait 10"] * 12
            for state in ([1, 0, 1] if name == "hoth2" else [1]):
                cfg += [f"r_volumetricAreaLights {state}"] + [camera, "wait 5"] * 10
                cfg += ["r_lightSceneInfo", "r_ltcShadowStats", "r_vfogLightStats", camera, "wait 2", "viewpos",
                        f"screenshot_tga vis-{name}-{len(cfg)}", "wait 5"]
    (home / "autoexec_sp.cfg").write_text("\n".join(cfg + ["wait 100", "echo VIS_DONE", "quit"]) + "\n")
    cmd = [str(out / "openjk_sp.x86_64.exe")]
    for k, v in dict(fs_basepath=reference / "build/rain-evidence/stock", fs_homepath=home.parent,
                     cl_renderer="rdsp-rend2", r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0,
                     s_initsound=0, com_bootlogo=0, logfile=2).items():
        cmd += ["+set", k, str(v)]
    with (out / "process.log").open("w") as log:
        subprocess.run(cmd, cwd=out, stdout=log, stderr=subprocess.STDOUT, timeout=600, check=True,
                       startupinfo=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0))
    log = (home / "qconsole.log").read_text(errors="replace")
    assert "VIS_DONE" in log
    if door:
        return check_door(home, log)
    if mode == 0:
        assert "LightScene BSP source=" not in log and "LightScene fog local=" not in log
        assert "LightScene fog history key changes" not in log
        return sorted((home / "screenshots").glob("vis-hoth2-*.tga"))
    assert ("fog local=scene" if enabled else "fog local=disabled") in log
    if enabled:
        assert "map=hoth3 status=error reason=BSP hash mismatch active=no" in log
        assert "map=t3_stamp status=ready" in log and "period=interior" in log
        cuts = list(map(int, re.findall(r"fog history key changes=(\d+)", log)))
        assert cuts[0] < cuts[1] < cuts[2], cuts
        assert "lights: 64 in the volume" in log and "no lights binned yet" in log
        assert "id=fog-00" in log and "id=fog-64" in log
        assert "atlas or build budget" in log and "64/64 resident" in log
    else:
        assert "0 builds (" in log
    frames = sorted((home / "screenshots").glob("vis-hoth2-*.tga"), key=lambda p: int(p.stem.split("-")[-1]))
    a, b, c = [p.read_bytes()[18:] for p in frames]
    assert len(a) == len(b) == len(c) == 384 * 216 * 3
    deltas = [sum(abs(x-y) for x, y in zip(a, f))/len(a) for f in (b, c)]
    print(out, "mean absolute RGB8 deltas", deltas, flush=True)
    if enabled:
        assert deltas[0] > 1 and deltas[1] < 1, deltas
    else:
        assert max(deltas) < 1, deltas


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("reference", "out", "seeded"):
        parser.add_argument(key, type=lambda p: Path(p).resolve())
    parser.add_argument("--legacy", action="store_true", help="compare child flags with r_lightScene 0, ordinary PBR")
    parser.add_argument("--door", action="store_true", help="Hoth2 moving door with all exported lights")
    args = parser.parse_args()
    if args.door:
        if args.legacy:
            parser.error("--door uses the active scene")
        capture(args.reference, args.out, 1, args.seeded, door=True)
        raise SystemExit
    runs = [capture(args.reference, args.out / str(flag), flag, args.seeded, 0 if args.legacy else 2)
            for flag in (1, 0)]
    if args.legacy:
        assert len(runs[0]) == len(runs[1]) == 3
        for first, second in zip(*runs):
            x, y = first.read_bytes()[18:], second.read_bytes()[18:]
            assert len(x) == len(y) == 384 * 216 * 3
            error = sum(abs(a-b) for a, b in zip(x, y)) / len(x)
            print(first.name, "legacy child flags RGB8 MAE", error)
            assert error < 1, error
