"""Capture independent visual tuning variants from fixed SP camera positions."""
import argparse
from pathlib import Path
import shutil

from build_campaign_look import FOG, MAPS, PACK_NAME, RAIN, WATER, profile
from capture_smoke_volume import run_hidden

ROOT = Path(__file__).resolve().parents[2]
# Each entry is label, commands, and the baseline values of changed cvars.
GENERAL = [
    ("sun", ("r_forceSun 1",), ("r_forceSun 0",)),
    ("sun-soft", ("r_forceSun 1", "r_forceSunAmbientScale 0.72"),
     ("r_forceSun 0", "r_forceSunAmbientScale 0.5")),
    ("sun-hard", ("r_forceSun 1", "r_forceSunAmbientScale 0.30"),
     ("r_forceSun 0", "r_forceSunAmbientScale 0.5")),
    ("ev-up", ("r_exposureCompensation 0.45",), ("r_exposureCompensation 0",)),
    ("ev-down", ("r_exposureCompensation -0.45",), ("r_exposureCompensation 0",)),
    ("aces", ("r_toneMapMode 1",), ("r_toneMapMode 0",)),
    ("agx", ("r_toneMapMode 2",), ("r_toneMapMode 0",)),
    ("bloom-low", ("r_bloomIntensity 0.07",), ("r_bloomIntensity 0.15",)),
    ("bloom-high", ("r_bloomIntensity 0.28", "r_bloomThreshold 1.5"),
     ("r_bloomIntensity 0.15", "r_bloomThreshold 2")),
    ("atmosphere", ("r_forceSun 1", "r_atmosphere 1", "r_atmosphereCompare 0", "r_atmosphereAerialScale 12"),
     ("r_forceSun 0", "r_atmosphere 0", "r_atmosphereCompare 0", "r_atmosphereAerialScale 1")),
]
COMPARES = [
    ("ao-legacy", "r_aoCompare"), ("ssr-toggle", "r_ssrCompare"),
    ("pbr-legacy", "r_autoPBRCompare"), ("pom-silhouette-off", "r_pomSilhouetteCompare"),
    ("contact-off", "r_contactShadowsCompare"),
]
FOG_COMPARE = [("fog-legacy", "r_volumetricFogCompare")]
WATER_COMPARE = [("water-stock", "r_waterSurfaceCompare"), ("water-flat", "r_waterWavesCompare")]
RAIN_COMPARE = [("rain-no-mist", "r_rainVolumeCompare"), ("rain-dry", "r_weatherWetnessCompare"),
                ("rain-no-puddles", "r_weatherPuddlesCompare"), ("rain-no-splash", "r_rainSplashesCompare")]
POSES = {
    "hoth3": "3808 -400 60 270 -10", "t3_hevil": "384 200 -60 180 13",
    "yavin1b": "690 -4303 188 349 0", "vjun1": "-7000 6500 880 270 -7",
    "t1_rail": "-1500 0 552 180 12",
}


def variants(map_name):
    reset = dict(line.split(maxsplit=1) for line in profile(map_name).splitlines())
    if map_name in RAIN:
        reset.update(r_volumetricFogScale="0.055", r_volumetricFogStaticScale="0.47")
    tests = []
    for label, changes, restore in GENERAL:
        values = []
        for command in restore:
            key, value = command.split(maxsplit=1)
            values.append(f"{key} {reset.get(key, value)}")
        tests.append((label, changes, tuple(values)))
    compares = list(COMPARES)
    settings = []
    if map_name in FOG or map_name in RAIN:
        compares += FOG_COMPARE
        reset.update(r_volumetricFogAnisotropy="0.2", r_volumetricFogNoise="0")
        settings += [
            ("fog-soft", {"r_volumetricFogScale": "0.35", "r_volumetricFogStaticScale": "0.65"}),
            ("fog-dense", {"r_volumetricFogScale": "0.75", "r_volumetricFogStaticScale": "0.65"}),
            ("fog-forward", {"r_volumetricFogAnisotropy": "0.65"}),
            ("fog-noise", {"r_volumetricFogNoise": "3"}),
        ]
    if map_name.startswith("yavin"):
        reset.update(r_volumetricFogHeightFalloff="256",
                     r_volumetricFogHeightColor='"0.70 0.76 0.72"')
        settings += [
            ("haze-warm", {"r_volumetricFogHeightColor": '"0.85 0.74 0.60"'}),
            ("haze-cool", {"r_volumetricFogHeightColor": '"0.62 0.75 0.88"'}),
            ("haze-opaque-near", {"r_volumetricFogHeightOpaqueDistance": "2400"}),
            ("haze-opaque-far", {"r_volumetricFogHeightOpaqueDistance": "11000"}),
            ("haze-tall", {"r_volumetricFogHeightFalloff": "640"}),
        ]
    if map_name in WATER:
        compares += WATER_COMPARE
        reset.update(r_waterSurfaceAbsorption="1", r_waterSurfaceRoughness="0.06", r_waterSurfaceSSR="1")
        settings += [
            ("water-clear", {"r_waterSurfaceAbsorption": "0.45", "r_waterSurfaceRoughness": "0.04"}),
            ("water-dark", {"r_waterSurfaceAbsorption": "1.8", "r_waterSurfaceRoughness": "0.12"}),
            ("water-no-ssr", {"r_waterSurfaceSSR": "0"}),
            ("water-choppy", {"r_waterWaveAmplitude": "3"}),
        ]
    if map_name in RAIN:
        compares += RAIN_COMPARE
    for label, key in compares:
        original = reset.get(key, "0")
        tests.append((label, (f"{key} {'0' if original == '2' else '2'}",), (f"{key} {original}",)))
    for label, changes in settings:
        tests.append((label, tuple(f"{key} {value}" for key, value in changes.items()),
                      tuple(f"{key} {reset[key]}" for key in changes)))
    for label, opaque, color in [
        ("smoke-neutral", 250, "0.5 0.5 0.5"),
        ("smoke-warm", 250, "0.72 0.42 0.22"),
        ("smoke-cool", 250, "0.34 0.52 0.72"),
        ("smoke-opaque-near", 120, "0.5 0.5 0.5"),
        ("smoke-opaque-far", 600, "0.5 0.5 0.5"),
    ]:
        tests.append((label, ("r_volumetricFogCompare 0",
                              f"r_fogvol add sphere radius 64 opaque {opaque} color {color} soft 0.65 at view"),
                      ("r_fogvol clear", f"r_volumetricFogCompare {reset['r_volumetricFogCompare']}")))
    return tests


SMOKE_EFX = {
    "neutral": ("0.50 0.50 0.50", "0.03"),
    "warm": ("0.72 0.42 0.22", "0.03"),
    "cool": ("0.34 0.52 0.72", "0.03"),
    "light": ("0.50 0.50 0.50", "0.012"),
    "dense": ("0.50 0.50 0.50", "0.065"),
}


def write_smoke_effects(base):
    folder = base / "effects/campaign-review"
    folder.mkdir(parents=True, exist_ok=True)
    for label, (color, extinction) in SMOKE_EFX.items():
        (folder / f"smoke-{label}.efx").write_text(f"""
Particle
{{
    count 1
    life 2000
    flags useAlpha
    size {{ start 56 end 56 }}
    alpha {{ start 0.16 end 0.16 }}
    volumetricMedia
    {{
        extinction {extinction}
        albedo {color}
        radiusScale 1.25
        softness 0.65
    }}
    shader [ gfx/misc/black_smoke ]
}}
""", encoding="ascii")


def fog_light_variants(name):
    state = dict(line.split(maxsplit=1) for line in profile(name).splitlines())
    static = state.get("r_volumetricFogStaticScale", "0.47")
    sun = state.get("r_volumetricFogSunScale", "0.52")
    dynamic = state.get("r_volumetricFogDlightScale", "0.006")
    tests = [("baseline", (), ())]
    for label, value in [("static-010", "0.1"), ("static-045", "0.45"), ("static-075", "0.75"),
                         ("static-100", "1"), ("static-145", "1.45")]:
        tests.append((label, (f"r_volumetricFogStaticScale {value}",),
                      (f"r_volumetricFogStaticScale {static}",)))
    tests += [
        ("fog-light-sun", ("r_forceSun 1", f"r_volumetricFogSunScale {float(sun) * 1.6:g}"),
         ("r_forceSun 0", f"r_volumetricFogSunScale {sun}")),
        ("fog-light-dynamic", (f"r_volumetricFogDlightScale {float(dynamic) * 2.5:g}",),
         (f"r_volumetricFogDlightScale {dynamic}",)),
        ("fog-shadow-off", ("r_forceSun 1", "r_volumetricSelfShadowCompare 2"),
         ("r_forceSun 0", "r_volumetricSelfShadowCompare 2")),
        ("fog-shadow-on", ("r_forceSun 1", "r_volumetricSelfShadowCompare 0", "r_volumetricMultiScatterCompare 2"),
         ("r_forceSun 0", "r_volumetricSelfShadowCompare 2")),
        ("fog-shadow-bounce", ("r_forceSun 1", "r_volumetricSelfShadowCompare 0", "r_volumetricMultiScatterCompare 0"),
         ("r_forceSun 0", "r_volumetricSelfShadowCompare 2", "r_volumetricMultiScatterCompare 2")),
        ("fog-shadow-native", ("r_volumetricSelfShadowCompare 0", "r_volumetricMultiScatterCompare 2"),
         ("r_volumetricSelfShadowCompare 2",)),
        ("repeat", (), ()),
    ]
    return tests


def write_scripts(base, maps, extended=False, smoke=False, fog_light=False, verify=False):
    sequence = ["wait 12"]
    for name in maps:
        commands = ["timescale 1", "fixedtime 16", f"devmap {name}", "wait 100", "set sv_cheats 1",
                    "exitview", "cam_disable", "lock_disable", "notarget", "god",
                    "cg_draw2D 0", "cg_drawGun 0", "cg_thirdPerson 0", "d_npcfreeze 1", "wait 32"]
        if name in POSES:
            pose = "3464 700 40 90" if smoke and name == "hoth3" else POSES[name]
            commands += ["noclip", f"setviewpos {pose}", "wait 40"]
        commands += ["timescale 0.001", "fixedtime 0", "r_captureShaderTime 1300", "wait 25", "viewpos"]
        tests = [("baseline", (), ())] + variants(name)
        if extended:
            tests += [
                ("ssgi-off", ("r_ssgiCompare 2",), ("r_ssgiCompare 0",)),
                ("clouds-off", ("r_forceSun 1", "r_cloudsCompare 2"), ("r_forceSun 0", "r_cloudsCompare 0")),
                ("clouds-on", ("r_forceSun 1", "r_cloudsCompare 0"), ("r_forceSun 0", "r_cloudsCompare 0")),
                ("relief-off", ("r_reliefMappingCompare 2",), ("r_reliefMappingCompare 0",)),
                ("skin-off", ("r_skinSSSCompare 2",), ("r_skinSSSCompare 0",)),
                ("ao-contact-off", ("r_forceSun 1", "r_contactShadowsCompare 2"),
                 ("r_forceSun 0", "r_contactShadowsCompare 0")),
                ("ao-contact-on", ("r_forceSun 1", "r_contactShadowsCompare 0"),
                 ("r_forceSun 0", "r_contactShadowsCompare 0")),
            ]
        tests += [("repeat", (), ())]
        if smoke:
            tests = [("baseline", (), ())]
        if fog_light:
            commands += ["r_volumetricSelfShadowCompare 2", "r_volumetricMultiScatterCompare 2"]
            tests = fog_light_variants(name)
        if verify:
            commands += ["r_volumetricFogScale", "r_volumetricFogStaticScale",
                         "r_volumetricFogHeightOpaqueDistance", "r_volumetricSelfShadow",
                         "r_volumetricSelfShadowCompare", "r_bloomIntensity",
                         "r_particleLightingCompare", "r_volumetricParticlesCompare"]
            tests = [("baseline", (), ()), ("repeat", (), ())]
        for label, changes, reset in tests:
            commands += list(changes) + ["wait 18", f"screenshot {name}--{label}", "wait 8"]
            if fog_light and label.startswith("fog-shadow"):
                commands += [f"echo FOG_TIMING {name} {label}", "r_speeds 100", "wait 24",
                             "r_speeds 0", "echo FOG_TIMING_END"]
            commands += list(reset)
        if smoke:
            commands += ["r_volumetricFogCompare 0", "r_volumetricParticlesCompare 2",
                         "r_particleLightingCompare 2", "fx_freeze 1", "wait 24",
                         f"screenshot {name}--steam-sprite", "wait 18",
                         "r_volumetricParticlesCompare 0", "wait 24",
                         f"screenshot {name}--steam-volume", "wait 18",
                         "r_particleLightingCompare 0", "wait 24",
                         f"screenshot {name}--steam-lit", "wait 18", "developer 1"]
            for label in SMOKE_EFX:
                commands += ["fx_freeze 0", "timescale 1", "fixedtime 40", "wait 62",
                             f"fxplay campaign-review/smoke-{label} 120", "wait 6",
                             "fx_freeze 1", "fixedtime 0", "timescale 0.001", "wait 15",
                             f"screenshot {name}--efx-{label}", "wait 12"]
            commands += ["fx_freeze 0", "developer 0"]
        commands += ["wait 24", "r_captureShaderTime 0", "timescale 1", "fixedtime 16"]
        (base / f"tuning-{name}.cfg").write_text("\n".join(commands) + "\n", encoding="ascii")
        sequence.append(f"exec tuning-{name}.cfg")
    (base / "tuning.cfg").write_text("\n".join(sequence + ["echo CAMPAIGN_TUNING_DONE", "quit", ""]),
                                    encoding="ascii")


def capture(out, maps, extended=False, smoke=False, fog_light=False, verify=False, script_writer=write_scripts):
    base = out / "home/base"
    base.mkdir(parents=True, exist_ok=True)
    binaries = ROOT / "build/msvc/Release"
    shutil.copy2(ROOT / "build/maplook" / PACK_NAME, base)
    for name in ("openjk_sp.x86_64.exe", "rdsp-rend2_x86_64.dll", "rend2_glslc.exe"):
        shutil.copy2(binaries / name, out)
    shutil.copy2(ROOT / "lib/SDL2/bin/x64/SDL2.dll", out)
    shutil.copy2(binaries / "jagamex86_64.dll", base)
    cache = ROOT / "build/mapfinal/base/glslcache"
    if cache.is_dir():
        shutil.copytree(cache, base / "glslcache", dirs_exist_ok=True)
    (base / "autoexec_sp.cfg").write_text("exec demo-cfg/campaign/start.cfg\n", encoding="ascii")
    (base / "openjk_sp.cfg").write_text(
        "set r_specularMapping 1\nset r_gl43 1\nset r_autoPBR 2\n"
        "set con_notifytime -1\nset r_autoExposure 0\nset r_toneMap 1\n", encoding="ascii")
    if smoke:
        write_smoke_effects(base)
    script_writer(base, maps, extended, smoke, fog_light, verify)
    options = dict(fs_basepath=ROOT.parent / "OpenJK/build-rend2", fs_homepath=base.parent,
                   cl_renderer="rdsp-rend2", r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0,
                   in_mouse=0, s_initsound=0, logfile=2, sv_cheats=1, r_swapInterval=0, r_shaderProgramLazy=1,
                   r_shaderProgramCache=1, r_mode=-1, r_customWidth=640, r_customHeight=360,
                   r_bloom=1, r_aoMode=2, r_shaderCompileProcesses=0, r_materialDDCObjects=0)
    if extended:
        options.update(r_ssgi=1, r_clouds=1, r_reliefMapping=2, r_skinSSS=2,
                       r_contactShadows=1, r_particleLighting=1, r_volumetricParticles=1)
    if smoke:
        options.update(r_volumetricParticles=1, r_particleLighting=1, fx_physicalization=1)
    if fog_light:
        options.update(r_volumetricSelfShadow=2, r_volumetricMultiScatter=1)
    command = [str(out / "openjk_sp.x86_64.exe")]
    for name, value in options.items():
        command.extend(("+set", name, str(value)))
    run_hidden(command + ["+exec", "tuning.cfg"], out, timeout=4800)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("maps", nargs="*")
    parser.add_argument("--extended", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--fog-light", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if set(args.maps) - set(MAPS):
        parser.error("Unknown campaign map")
    capture(args.output.resolve(), args.maps or MAPS, args.extended, args.smoke, args.fog_light,
            args.verify)
