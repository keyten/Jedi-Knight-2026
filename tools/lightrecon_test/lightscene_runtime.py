"""Isolated hidden, silent Windows SP check. Run from the repository root."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time


def capture(args, mode, physical, restart=False):
    run = Path(tempfile.mkdtemp(dir=args.output, prefix=f"sp-{physical}-{mode}-"))
    home = run / "home/OpenJK"
    (home / "maps").mkdir(parents=True)
    (home / "ui").mkdir()
    (home / "ui/ingame.txt").write_text("loadmenu { \"ui/hold.menu\" }\n")
    (home / "ui/hold.menu").write_text(
        'menuDef { name "hold" rect 0 0 0 0 fullScreen 0 visible 1 '
        'onOpen { setcvar "cl_paused" "1"; } }\n')
    for name in ("rdsp-rend2_x86_64.dll", "jagamex86_64.dll", "rend2_glslc.exe"):
        shutil.copy2(args.bin / name, run / name)
    engine = run / "openjk_sp.x86_64.exe"
    shutil.copy2(args.engine or args.bin / engine.name, engine)
    shutil.copy2(run / "jagamex86_64.dll", home)
    shutil.copy2("lib/SDL2/bin/x64/SDL2.dll", run)
    scene = home / "maps/t2_rogue.lightscene.json"
    shutil.copy2(args.maps / scene.name, scene)
    digest = hashlib.sha256(scene.read_bytes()).hexdigest()
    settings = dict(r_hiddenWindow=1, s_initsound=0, cl_renderer="rdsp-rend2", r_lightScene=mode,
                    r_pbrPhysical=physical, r_mode=-1, r_customwidth=640, r_customheight=360,
                    r_fullscreen=0, r_swapInterval=0, com_maxfps=60, com_maxfpsMinimized=60,
                    com_maxfpsUnfocused=60, com_bootlogo=0, in_mouse=0, logfile=2,
                    r_offscreenPresent=1, cg_thirdPerson=0, cg_draw2D=0, cg_drawGun=0,
                    r_hdr=1, r_picmip=2, r_shaderProgramLazy=1, r_shaderCompileProcesses=0,
                    r_captureShaderTime=0, r_autoExposure=0, con_notifytime=-1,
                    cg_bobup=0, cg_bobpitch=0, cg_bobroll=0, cg_runpitch=0, cg_runroll=0)
    commands = ["set helpUsObi 1", "fixedtime 40", "wait 60", "devmap t2_rogue", "wait 120",
                "set helpUsObi 1", "fixedtime 40", "exitview", "cam_disable", "lock_disable",
                "god", "notarget", "noclip", "cg_thirdPerson 0", "cg_thirdPersonCameraDamp 1",
                "cg_thirdPersonTargetDamp 1", "setviewpos 1872 -2064 -499 90", "r_captureShaderTime 0",
                "wait 60", "fx_freeze 2", "setviewpos 1872 -2064 -499 90", "wait 10",
                "uimenu hold", "wait 30", "viewpos", "r_lightSceneInfo",
                "screenshot_tga before", "wait 10", "r_lightSceneReload", "wait 10",
                "screenshot_tga after", "wait 10"]
    if restart:
        commands += ["cl_paused 0", "echo LS_ENABLE", "set r_lightScene 2", "vid_restart", "wait 120",
                     "r_lightSceneInfo", "echo LS_DISABLE", "set r_lightScene 0", "vid_restart",
                     "wait 120", "r_lightSceneInfo"]
    if mode == 2:
        commands += ["echo LS_COOKIE", "wait 90", "r_lightSceneReload", "wait 20",
                     "r_lightSceneInfo", "echo LS_BREAK", "wait 90", "r_lightSceneReload", "wait 20", "r_lightSceneInfo",
                     "screenshot_tga failed", "wait 10", "cl_paused 0", "devmap hoth3", "wait 100",
                     "r_lightSceneInfo"]
    commands += ["echo LS_DONE", "wait 10", "quit"]
    (home / "autoexec_sp.cfg").write_text(
        "\n".join([f'set {k} "{v}"' for k, v in settings.items()] + commands) + "\n")
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    cmd = [str(engine), "+set", "r_hiddenWindow", "1", "+set", "s_initsound", "0",
           "+set", "fs_basepath", str(args.install.resolve()), "+set", "fs_homepath",
           str(run / "home"), "+set", "fs_game", "OpenJK"]
    log = home / "qconsole.log"
    with (run / "console.txt").open("w") as out:
        with subprocess.Popen(cmd, cwd=run, startupinfo=startup, stdout=out, stderr=out) as process:
            deadline = time.monotonic() + 180
            broken = missing = False
            try:
                while process.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError(run)
                    events = log.read_bytes() if mode == 2 and log.exists() else b""
                    if not missing and b"LS_COOKIE" in events:
                        doc = json.loads(scene.read_bytes())
                        doc["sources"][0]["emitter"] = dict(
                            kind="spot", center=[0, 0, 0], radius=1, peakCandela=1,
                            direction=[1, 0, 0], cosInner=1, cosOuter=.8, falloff="linearCosine",
                            cookie=dict(path="textures/" + "ls_missing_" * 7 + ".png",
                                        mode="mask", up=[0, 1, 0]))
                        scene.write_text(json.dumps(doc), encoding="utf8")
                        missing = True
                    if not broken and b"LS_BREAK" in events:
                        scene.write_text("{")
                        broken = True
                    time.sleep(.2)
            finally:
                if process.poll() is None:
                    process.kill()
    text = log.read_text(errors="replace")
    assert process.returncode == 0 and "LS_DONE" in text, run
    if restart:
        initial, enabled = text.split("LS_ENABLE", 1)
        enabled, disabled = enabled.split("LS_DISABLE", 1)
        for off in (initial, disabled):
            assert "LightScene mode=0" in off and "status=inactive" in off and digest not in off, run
        assert "LightScene mode=2" in enabled and "status=ready" in enabled and digest in enabled, run
    elif mode:
        assert "status=ready" in text and f"scene={digest}" in text and "generation=2 " in text, run
    else:
        assert "status=inactive" in text and digest not in text, run
    if mode == 2:
        assert re.search(r"status=unavailable .*ls_missing_.*VFS open/length error active=yes.*\n"
                         rf".*generation=2 .*scene={digest}", text), run
        assert re.search(r"status=error .*active=yes.*\n.*generation=2 ", text), run
        assert re.search(r"map=hoth3 status=missing .*active=no", text), run

    def pixels(name):
        data = (home / "screenshots" / (name + ".tga")).read_bytes()
        assert data[2] == 2 and data[16] == 24 and len(data) == 18 + 640 * 360 * 3
        return data[18:]

    before = pixels("before")
    assert before == pixels("after"), run
    if mode == 2:
        assert before == pixels("failed"), run
    print(run, "reload MAE", difference(before, pixels("after")),
          "failed reload MAE", difference(before, pixels("failed")) if mode == 2 else "-", flush=True)
    return before


def difference(a, b):
    return sum(abs(x-y) for x, y in zip(a, b)) / len(a)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("bin", "install", "maps", "output"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--engine", type=Path, help="Optional fixed-seed SP test executable")
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    for physical in (0, 1):
        base = capture(args, 0, physical, restart=True)
        repeat = capture(args, 0, physical)
        noise = difference(base, repeat)
        # Bound the control itself so a broken baseline cannot mask regressions.
        assert noise <= .25, (physical, "unstable control", noise)
        limit = min(.25, max(.05, 2 * noise))
        for mode in (1, 2):
            sample = capture(args, mode, physical)
            error = difference(base, sample)
            print("physical", physical, "mode", mode, "MAE vs 0", error,
                  "repeat MAE", noise, "limit", limit, flush=True)
            assert error <= limit, (physical, mode, error, limit)
