"""Hidden Windows SP check for a disposable object_direct output."""
import argparse
from pathlib import Path
import shutil
import subprocess


def main():
    p = argparse.ArgumentParser()
    for k in ("run", "inputs", "bin", "game", "sdl", "jagame"):
        p.add_argument("--"+k, type=Path, required=True)
    p.add_argument("--mode", type=int, default=1, choices=(0, 1))
    p.add_argument("--stress", action="store_true")
    p.add_argument("--soft", type=int, choices=(0, 1, 2), default=0)
    p.add_argument("--stable", action="store_true")
    p.add_argument("--disk", action="store_true")
    p.add_argument("--bench", type=int, default=0, help="target frames per case")
    p.add_argument("--width", type=int, default=416)
    p.add_argument("--cross", action="store_true", help="force first cascade transition into camera sweep")
    p.add_argument("--fps", type=int, default=250)
    p.add_argument("--clocks", action="store_true", help="record NVIDIA clocks and temperature during SP")
    args = p.parse_args()
    run = args.run.resolve()
    run.mkdir(parents=True, exist_ok=False)
    home = run/"home/OpenJK"
    shutil.copytree(args.inputs/"base/maps", home/"maps")
    for f in ("openjk_sp.x86_64.exe", "rdsp-rend2_x86_64.dll", "rend2_glslc.exe"):
        shutil.copyfile(args.bin/f, run/f)
    shutil.copyfile(args.sdl, run/"SDL2.dll")
    shutil.copyfile(args.jagame, home/"jagamex86_64.dll")
    cfg = dict(r_mode=-1, r_customwidth=416, r_customheight=234, r_swapInterval=0,
               in_mouse=0, in_nograb=1, r_hdr=1, r_linearLighting=1, r_pbrPhysical=1,
               r_cameraMode=1, r_autoExposure=0, r_gameplayAutoExposure=0, r_picmip=2,
               r_lightScene=2, r_lightSceneLocal=1, r_lightSceneCookies=1, r_lightSceneGrid=1,
               r_lightSceneGridGuard=0, r_lightSceneObjectDirect=args.mode, r_lightSceneGridTrace=1,
               r_entityLightGrid=2, r_lightSceneDirectional=1, r_ltcAreaLights=1,
               r_ltcAutoAreaLights=1, r_forwardPlus=1, r_forwardPlusMaxShadowLights=8,
               r_dynamiclight=1, r_dlightMode=2, r_depthPrepass=1, r_sunlightMode=2,
               r_sunShadowMode=1, r_forceSun=1, r_shadows=2, r_spotLights=1, r_spotLightShadows=1, r_spotLightCookies=2,
               r_specularMapping=1, r_shaderProgramLazy=1, r_shaderProgramCache=1, r_shaderCompileProcesses=0,
               r_motionBlur=0, con_notifytime=-1)
    cfg.update(r_lightSceneObjectSpotPCSS=args.soft, r_lightSceneObjectSunDisk=int(args.disk),
               r_lightSceneObjectShadowStabilize=int(args.stable), r_lightSceneGridRefine=0,
               r_customwidth=args.width, r_customheight=args.width*9//16,
               com_maxfps=args.fps, com_maxfpsMinimized=args.fps, com_maxfpsUnfocused=args.fps)
    if args.cross:
        cfg.update(r_shadowCascadeZFar=480, r_shadowCascadeZBias=-2,
                   r_shadowCascadeBlend=.25, r_shadowSunAngularDiameter=1.2)
    (home/"openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k, v in cfg.items()))

    def profile(label):
        if not args.bench:
            return []
        return ["r_lightSceneGridTrace 0", "wait 36", "echo OD_BEGIN_"+label,
                "developer 1", "r_particleProfile 2", "r_particleTest profile-reset", "developer 0",
                "r_speeds 100", "r_lightSceneGridProfile 1", "wait "+str(2*args.bench),
                "r_speeds 0", "r_lightSceneInfo", "r_lightSceneGridProfile 0",
                "developer 1", "r_particleTest profile-dump", "developer 0", "r_particleProfile 0",
                "echo OD_END_"+label, "r_lightSceneGridTrace 1"]

    intro = ["wait 15"]
    for name, pos in [("t3_hevil", "512 448 1826 0 0"), ("t3_stamp", "-4836 1088 584 0 0")]:
        commands = ["d_npcfreeze 0"]
        commands.extend(["set helpUsObi 1", "devmap "+name, "wait 100", "fixedtime 16", "cam_disable",
                         "lock_disable", "exitview", "god", "notarget", "noclip", "cg_draw2D 0",
                         "cg_thirdPerson 1", "cg_thirdPersonVertOffset 0", "cg_thirdPersonRange 96", "setviewpos "+pos,
                         "wait 110", "setviewpos "+pos, "wait 35", "r_lightSceneGridGuard", "r_lightSceneObjectDirect",
                         "r_lightSceneInfo", "screenshot_tga "+name, "wait 6"])
        commands += profile(name+"_solo")
        if args.cross and name == "t3_hevil":
            for distance in (68, 78, 86, 94, 104, 114):
                commands.extend([f"cg_thirdPersonRange {distance}", "wait 55",
                                 f"screenshot_tga cross{distance}", "wait 4"])
            for distance in (68, 86, 114):
                commands.extend(["r_shadowDebug 1", f"cg_thirdPersonRange {distance}",
                                 "wait 56", f"screenshot_tga cascade{distance}", "wait 4"])
            commands.extend(["r_shadowDebug 0", "cg_thirdPersonRange 96", "wait 48"])
        if args.stress:
            if name == "t3_stamp":
                commands.extend(["r_forwardPlusMaxShadowLights 0", "wait 30",
                                 "screenshot_tga evicted", "wait 4", "r_forwardPlusMaxShadowLights 8"])
            # Aim at two nearby points from opposite sides of the same pilot.
            x, y, z = map(int, pos.split()[:3])
            for offset in (-22, 22):
                commands.extend([f"setviewpos {x-64} {y+offset} {z} 0 0", "wait 6",
                                 "npc spawn stormtrooper", "wait 14"])
            commands.extend(["d_npcfreeze 1", "setviewpos "+pos, "wait 60", "r_lightSceneInfo",
                             "screenshot_tga "+name+"-actors", "wait 8"])
            commands += profile(name+"_actors")
            commands += ["cg_thirdPersonRange 68", "cg_thirdPersonVertOffset -14", "wait 55",
                         "screenshot_tga "+name+"-near", "wait 4"]
            commands += profile(name+"_near")
        (home/(name+".cfg")).write_text("\n".join(commands+[""]))
        intro.extend(["exec "+name+".cfg", "wait 5"])
    (home/"autoexec_sp.cfg").write_text("\n".join(intro+["echo OD_DONE", "quit", ""]))
    cmd = [str(run/"openjk_sp.x86_64.exe")]
    for k, v in dict(r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0,
                     cl_renderer="rdsp-rend2", fs_basepath=args.game.resolve(),
                     fs_homepath=home.parent, fs_game="OpenJK", s_initsound=0,
                     com_bootlogo=0, logfile=2).items():
        cmd += ["+set", k, str(v)]
    si = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    with (run/"console.txt").open("w") as log:
        if args.clocks:
            import time
            with (run/"clocks.csv").open("w") as samples, subprocess.Popen(
                    cmd, cwd=run, startupinfo=si, stdout=log, stderr=subprocess.STDOUT) as sp:
                deadline = time.monotonic()+780
                try:
                    while sp.poll() is None:
                        subprocess.run(["nvidia-smi", "--format=csv,noheader,nounits",
                                        "--query-gpu=timestamp,clocks.gr,clocks.mem,temperature.gpu,power.draw"],
                                       cwd=run, startupinfo=si, stdout=samples, check=True, timeout=10)
                        if time.monotonic() > deadline:
                            raise subprocess.TimeoutExpired(cmd, 780)
                        time.sleep(.25)
                    if sp.returncode:
                        raise subprocess.CalledProcessError(sp.returncode, cmd)
                finally:
                    if sp.poll() is None:
                        sp.kill()
        else:
            subprocess.run(cmd, cwd=run, startupinfo=si, stdout=log, stderr=subprocess.STDOUT,
                           timeout=780, check=True)
    text = (home/"qconsole.log").read_text(errors="replace")
    if args.stress and args.mode and not all(t in text for t in ("source 150 slot -1", "source 150 slot 0")):
        raise RuntimeError("missing spot budget transition")
    if not args.mode and "ObjectDirect split loaded" in text:
        raise RuntimeError("unexpected direct layer in control")
    if "OD_DONE" not in text or (args.mode and text.count("ObjectDirect split loaded") < 2):
        raise RuntimeError("check qconsole.log")


if __name__ == "__main__":
    main()
