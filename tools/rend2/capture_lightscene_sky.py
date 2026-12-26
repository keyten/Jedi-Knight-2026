"""Hidden SP LightScene diagnostic. Workbench contains exported scenes and survey poses."""
import argparse
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

from capture_sky_diffuse import masked_bsp, read_bsp, sha

MAPS = "yavin1 hoth2 t2_rogue t3_bounty t3_byss t3_stamp".split()


def pack_scene(z, root, base, name, study, bad, blend=0.0):
    member = f"maps/{name}.bsp"
    original, archive = read_bsp(base, member)
    doc = json.loads((root / f"build/relighting/lightscene/maps/{name}.lightscene.json").read_bytes())
    if doc["map"] != name or doc["bspSha256"] != sha(original):
        raise ValueError(f"{archive}/{member} provenance mismatch")
    masked = masked_bsp(original)
    if study or blend:
        policy = json.loads((root / "projects/relighting/sky_review.json").read_bytes())[name]
        if policy["period"] != "night":
            raise ValueError("Study pack is restricted to night maps")
        env = doc["environment"]
        for part, key, target in (("dome", "diffuseHorizontalLux", "studyDhiLux"),
                                  ("directional", "directNormalLux", "studyDniLux")):
            env[part][key] = policy[target] * (1 - blend) + env[part][key] * blend
    print(name, sha(original), sha(masked), flush=True)
    if not bad:
        doc["bspSha256"] = sha(masked)
    z.writestr(member, masked)
    z.writestr(f"maps/{name}.lightscene.json", json.dumps(doc, separators=(",", ":")))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "base", "bin", "out"):
        p.add_argument("--" + key, type=lambda s: Path(s).resolve(), required=True)
    p.add_argument("--maps", nargs="+", choices=MAPS, default=MAPS)
    p.add_argument("--mode", type=int, choices=(0, 1, 2), default=2)
    p.add_argument("--physical", type=int, choices=(0, 1), default=1)
    p.add_argument("--parts", choices=("both", "disk", "dome"), default="both")
    p.add_argument("--samples", type=int, default=12)
    p.add_argument("--views", type=int, nargs="+", default=None)
    variants = p.add_mutually_exclusive_group()
    variants.add_argument("--study", action="store_true")
    variants.add_argument("--blend", type=float, help="night study towards preview, fraction in (0,1)")
    for key in ("bad", "stock", "timing", "survey", "local"):
        p.add_argument("--"+key, action="store_true")
    a = p.parse_args()
    if a.blend is not None and not 0 < a.blend < 1:
        p.error("Use a blend strictly between 0 and 1")
    if (a.study or a.blend) and (a.stock or a.bad):
        p.error("Night variants require a valid masked scene")
    home = a.out / "home/base"
    home.mkdir(parents=True)
    for name in ("openjk_sp.x86_64.exe", "rdsp-rend2_x86_64.dll", "jagamex86_64.dll", "SDL2.dll", "rend2_glslc.exe"):
        src = next(x / name for x in (a.bin, a.root / "build/msvc/Release", a.root / "lib/SDL2/bin/x64")
                   if (x / name).exists())
        shutil.copy2(src, home if name.startswith("jagame") else a.out)
    cfg = ["wait 10"]
    with zipfile.ZipFile(home / "zz_sky_test.pk3", "x", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for name in a.maps:
            if not a.stock:
                pack_scene(z, a.root, a.base, name, a.study, a.bad, a.blend or 0.0)
            else:
                scene = f"maps/{name}.lightscene.json"
                z.write(a.root / "build/relighting/lightscene" / scene, scene)
            views = json.loads((a.root / f"build/relighting/{name}/survey/index.json").read_bytes())["views"]
            cfg += ["set helpUsObi 1", "fixedtime 16", "developer 0", f"devmap {name}", "wait 160",
                    "set helpUsObi 1", "fixedtime 16", "developer 1", "r_captureShaderTime 0" if a.timing else "r_captureShaderTime -1",
                    "cam_disable", "lock_disable", "exitview", "god", "notarget", "noclip",
                    "cg_draw2D 0", "cg_drawGun 0", "cg_thirdPerson 0", "con_notifytime -1",
                    "fx_freeze 2", "wait 10", "r_forceSun", "r_atmosphere",
                    "set r_forceSun 0", "set r_atmosphere 0", "wait 2", "r_lightSceneInfo"]
            if a.survey:
                points = dict.fromkeys(tuple(v["pose"][:3]) for v in views)
                for j, xyz in enumerate(points):
                    cfg.append("r_skyDiffuseProbe " + " ".join(map(str, xyz)) + " 0 0 1")
                    if j % 10 == 9:
                        cfg.append("wait 1")
            route = a.views or {"t2_rogue": [55, 45, 55], "t3_bounty": [95, 1, 95]}.get(name, [1, 5, 1])
            for i, index in enumerate(route):
                pose = views[(index-1) % len(views)]["pose"]
                pos = " ".join(map(str, pose))
                stem = f"{name}-{i}-{index}"
                cfg += [f"echo SKY_TEST_{stem}", "cam_disable", "wait 4",
                        f"fxcam {pos}", "wait 8"]
                if a.timing:
                    cfg += ["wait 24", "com_speeds 1", "r_speeds 100", "wait 64", "r_speeds 0", "com_speeds 0"]
                else:
                    cfg += ["r_skyDiffuseProbe "+" ".join(map(str, pose[:3]))+" 0 0 1",
                            "r_cameraDebug 3"]
                    # Map scripts can reclaim the cutscene camera during a shot.
                    for _ in range(10):
                        cfg += [f"fxcam {pos}", "wait 10"]
                    cfg += [f"fxcam {pos}", "wait 2", "r_cameraDebug 0"]
                if a.local:
                    cfg.append("r_lightSceneInfo")
                cfg += [f"screenshot_tga {stem}", "wait 8"]
            cfg += ["wait 12"]
    (home / "autoexec_sp.cfg").write_text("\n".join(cfg+["echo SKY_TEST_DONE", "quit"])+"\n")
    settings = dict(in_mouse=0, in_nograb=1, r_swapInterval=0, com_maxfps=0, com_maxfpsUnfocused=0,
                    com_maxfpsMinimized=0, r_mode=-1, r_customwidth=384, r_customheight=216, cg_fov=80,
                    r_hdr=1, r_toneMap=1, r_linearLighting=1, r_pbrPhysical=a.physical, r_cameraMode=2,
                    r_sunlightMode=0, r_forceSun=0, r_atmosphere=0, r_diffuseIBL=0, r_ssgi=0,
                    r_ltcAreaLights=0, r_ltcAutoAreaLights=0, r_skyDiffuse=0, r_skyDiffuseSamples=a.samples,
                    r_lightScene=a.mode, r_lightSceneDome=int(a.parts!="disk"),
                    r_lightSceneDirectional=int(a.parts!="dome"), r_shaderProgramLazy=1,
                    r_shaderProgramCache=1, r_motionBlur=0, r_gameplayAutoExposure=1, r_picmip=2)
    if a.local:
        settings.update(r_lightSceneLocal=1, r_lightSceneCookies=1, r_dynamiclight=1,
                        r_ltcAreaLights=1, r_ltcMaxLights=64, r_forwardPlus=1, r_vertexLight=0,
                        r_specularMapping=1, r_spotLights=1, r_spotLightCookies=2,
                        r_lightReconUse=0, r_fullbright=0, r_shaderCompileProcesses=0)
    (home / "openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k,v in settings.items()))
    cmd = [str(a.out / "openjk_sp.x86_64.exe")]
    for k,v in dict(fs_basepath=a.base.parent, fs_homepath=home.parent, cl_renderer="rdsp-rend2",
                    r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0, s_initsound=0,
                    com_bootlogo=0, logfile=2).items():
        cmd += ["+set", k, str(v)]
    with (a.out / "process.log").open("w") as log:
        subprocess.run(cmd, cwd=a.out, stdout=log, stderr=subprocess.STDOUT, timeout=1200, check=True,
                       startupinfo=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0))
    data = (home / "qconsole.log").read_text(errors="replace")
    if a.mode:
        for name in a.maps:
            marker = f"LightScene mode={a.mode} map={name} status="
            if marker not in data:
                raise AssertionError(f"Missing scene diagnostics for {name}")
            section = data.rsplit(marker, 1)[1].split("LightScene mode=", 1)[0]
            if a.bad:
                expected = "BSP hash mismatch"
            elif a.mode == 1:
                expected = "ownership=legacy"
            elif a.stock:
                expected = "full bake:"
            elif name == "t3_stamp" or (a.parts == "disk" and name in ("hoth2", "t3_byss")):
                expected = "requested emitters absent or zero"
            else:
                expected = "LightScene sky: ready"
            if expected not in section:
                raise AssertionError(f"Missing {expected} for {name} in {home}")
    if (a.mode != 2 or a.stock or a.bad) and "sky diffuse BVH:" in data:
        raise AssertionError("inactive path created a BVH")
    # TGA header followed by RGB8.
    count = sum(f.stat().st_size == 18 + 384 * 216 * 3 for f in (home / "screenshots").glob("*.tga"))
    if "SKY_TEST_DONE" not in data or count != len(a.maps) * (len(a.views) if a.views else 3):
        raise RuntimeError(home / "qconsole.log")


if __name__ == "__main__":
    main()
