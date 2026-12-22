from pathlib import Path
import shutil, subprocess, sys

root = Path.cwd()
output = root / "build/direct23" / sys.argv[1]
home = output / "home/base"
home.mkdir(parents=True)
campaign = root / "build/campaign19/sp"
install = output / "private"
base = install / "base"
base.mkdir(parents=True)
for pack in (campaign/"install/base").glob("*.pk3"):
    (base/pack.name).hardlink_to(pack)
for filename in ("openjk_sp.x86_64.exe", "SDL2.dll", "rend2_glslc.exe"):
    shutil.copyfile(campaign/"main"/filename, output/filename)
shutil.copyfile(root/"build/direct23/cmake/Release/rdsp-rend2_x86_64.dll", output/"rdsp-rend2_x86_64.dll")
shutil.copyfile(campaign/"main/home/base/jagamex86_64.dll", home/"jagamex86_64.dll")
cache = campaign/"main/home/base/glslcache"
if cache.is_dir():
    shutil.copytree(cache, home/"glslcache")
cfg = dict(r_mode=-1,r_customwidth=640,r_customheight=360,r_swapInterval=0,com_maxfps=90,com_maxfpsUnfocused=90,com_maxfpsMinimized=90,
     in_mouse=0,in_nograb=1,r_hdr=1,r_toneMap=1,r_linearLighting=1,r_overBrightBits=0,r_pbrPhysical=1,r_cameraMode=0,
     r_autoExposure=1,r_gameplayAutoExposure=1,r_specularMapping=1,r_lightScene=2,r_lightSceneLocal=1,r_lightSceneCookies=1,
     r_lightSceneGrid=1,r_lightSceneGridGuard=0,r_lightSceneGridRefine=1,r_lightSceneGridSparseLevels=1,
     r_lightSceneGridRecovery=1,r_lightSceneGridSunEdge=1,r_lightSceneGridSunArea=1,r_lightSceneGridOcclusion=1,
     r_lightSceneGridDetail=1,r_lightSceneGridHalf=1,r_lightSceneGridLowerBoundary=1,r_lightSceneGridEmptyStyles=1,
     r_lightSceneGridRect=1,r_lightSceneObjectDirect=1,r_lightSceneObjectDirectAdaptive=1,r_lightSceneObjectDirectCampaign=1,
     r_lightSceneObjectSpotPair=1,r_lightSceneObjectShadowStabilize=1,r_lightSceneObjectSunDisk=1,r_lightSceneObjectSpotPCSS=1,
     r_lightSceneFogOwner=0,r_lightSceneFog=1,r_lightSceneFogScaleEnable=1,r_lightSceneShadows=1,r_ltcStaticShadows=0,
     r_entityLightGrid=2,r_entityLightProbes=1,r_ltcAreaLights=1,r_ltcMaxLights=64,r_forwardPlus=1,r_dynamiclight=1,r_dlightMode=2,
     r_spotLights=1,r_motionBlur=0,r_picmip=3,r_shaderProgramLazy=1,r_shaderProgramCache=1,r_shaderCompileProcesses=0,
     con_notifytime=-1,cg_fov=80,r_depthPrepass=1,r_volumetricFog=0,r_volumetricAreaLights=1)

cfg.update(r_lightSceneGridLowerBoundary=2,r_lightSceneDirectional=1,r_forwardPlusMaxShadowLights=8,
           r_sunlightMode=2,r_sunShadowMode=1,r_sunShadowCache=0,r_forceSun=1,r_shadows=2,r_spotLightShadows=1,r_spotLightCookies=2,
           r_shadowCascadeZFar=480,r_shadowCascadeZBias=-2,r_shadowCascadeBlend=.25,r_lightReconUse=0,
           r_autoExposure=0,r_gameplayAutoExposure=0,com_maxfps=0,com_maxfpsMinimized=0,com_maxfpsUnfocused=0)
(home/"openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k,v in cfg.items()))
intro=["wait 12"]
for m, poses in dict(t3_hevil=["512 448 1826 90 0"],t3_stamp=["-4836 1088 584 0 0","1820 144 580 180 0"],
                     t3_rift=["-320 -1958 -2059 0 0"],hoth3=["9619.25 -620.75 -136 0 0"]).items():
    if len(sys.argv)>2 and m not in sys.argv[2:]:
        continue
    commands=["set helpUsObi 1","fixedtime 16","devmap "+m,"wait 130","set helpUsObi 1","fixedtime 16",
              "cam_disable","lock_disable","exitview","god","notarget","cg_draw2D 0","cg_thirdPerson 1",
              "cg_thirdPersonRange 100","cg_thirdPersonVertOffset -18","cg_thirdPersonCameraDamp 1","cg_thirdPersonTargetDamp 1",
              "noclip","fx_freeze 2","r_captureShaderTime 1000","d_npcfreeze 1","r_lightSceneInfo",
              "r_forceSun 1","r_cameraMode 0","r_cameraExposure -1","r_lightSceneIsolate 3",
              "r_lightSceneDirectLayers 1","wait 12","r_forceSun","r_lightSceneDirectLayers"]
    for i, pose in enumerate(poses):
        tag=f"{m}_{i}"
        commands+=["setviewpos "+pose,"wait 65","echo ACTOR_"+tag,"r_lightSceneGridTrace 1","wait 3","r_lightSceneGridTrace 0"]
        for mode in (0,4,3,2,1,5):
            commands += [f"r_lightSceneDirectLayers {mode}","wait 5",f"screenshot_tga {tag}_{mode}","wait 4"]
        if i==0:
            for j, mode in enumerate((4,1,1,4)):
                commands += [f"r_lightSceneDirectLayers {mode}","wait 8",f"echo START_{tag}_{j}_{mode}",
                             "com_speeds 1","r_speeds 100","wait 42","r_speeds 0","com_speeds 0","echo END23"]
        if m=="t3_hevil":
            commands += ["r_lightSceneDirectLayers 5"]
            for dist in (420, 455, 465, 475, 485, 500):
                commands += [f"cg_thirdPersonRange {dist}", "wait 6", f"screenshot_tga edge_{dist}", "wait 4"]
            commands+=["cg_thirdPersonRange 100"]
        if m=="t3_stamp" and not i:
            commands+=["r_forwardPlusMaxShadowLights 0","r_lightSceneDirectLayers 5","wait 20",
                       "screenshot_tga noslot","wait 5","r_forwardPlusMaxShadowLights 8","wait 20","screenshot_tga restored","wait 5"]
    for n in range(0,len(commands),25):
        script=f"direct_{m}_{n}.cfg"
        (home/script).write_text("\n".join(commands[n:n+25])+"\n")
        intro+=["exec "+script,"wait 1"]
(home/"autoexec_sp.cfg").write_text("\n".join(intro+["echo DONE23","quit"])+"\n")
exe=output/"openjk_sp.x86_64.exe"
argv=[str(exe)]
for k,v in dict(r_hiddenWindow=1,r_offscreenPresent=1,r_fullscreen=0,cl_renderer="rdsp-rend2",fs_basepath=install,fs_homepath=home.parent,s_initsound=0,com_bootlogo=0,logfile=2).items():
    argv+=["+set",k,str(v)]
startup=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,wShowWindow=subprocess.SW_HIDE)
with (output/"stdout.log").open("w") as log:
    subprocess.run(argv,cwd=output,startupinfo=startup,creationflags=subprocess.CREATE_NO_WINDOW,stdout=log,stderr=subprocess.STDOUT,timeout=1800,check=True)

assert "DONE23" in (home/"qconsole.log").read_text(errors="replace")
