"""Build optional Jedi Academy SP mapcfg overrides for the wind-rain pack."""
import argparse
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from campaign_art import CHOICE, cube, selected

PACK_NAME = "zz_campaign_look.pk3"
START_CONFIG = "demo-cfg/campaign/start.cfg"

# RBSP shaders with CONTENTS_WATER, including caulk_water and wfall.
WATER = set("t2_rancor t2_trip t3_bounty t3_hevil taspir2 vjun1 vjun2 yavin1 yavin1b yavin2".split())
FALLS = {"t3_hevil", "yavin1", "yavin1b"}
RAIN = {"vjun1", "t1_rail"}
GRASS = {"yavin1", "yavin1b", "yavin2"}
KEEP_SKY = {name for name in CHOICE if selected(name)["atmosphereCompare"] == 2}
# Keep local lava / black fog on the original surface path unless the
# level also needs atmospheric scattering. Values are density multipliers.
FOG = {
    # Underwater scattering shares the fog grid, even with no aerial haze.
    **{name: 1 for name in WATER - RAIN},
    "hoth2": 0.25, "hoth3": 0.5, "t2_trip": 0.35, "t3_rift": 1, "taspir1": 0.25, "vjun3": 1,
    "yavin1": 0.5, "yavin1b": 0.5, "yavin2": 0.35,
}
STATIC = {"hoth2": 1, "hoth3": 0.75, "t2_trip": 0.75, "taspir1": 1,
          "t3_hevil": 0.45, "yavin1b": 0.45}
FOG_SELF_SHADOW = {"hoth2"}
LIT_STEAM = {"vjun3"}
# Use a lighter hand with bloom on the Hoth 3 storage-room lights.
BLOOM = {"hoth3": 0.07}
HAZE_OPAQUE = {"yavin1b": 11000}
WAVES = {
    "t2_rancor": 0.75, "t2_trip": 1, "t3_bounty": 0, "t3_hevil": 2,
    "taspir2": 0.75, "vjun1": 1.5, "vjun2": 0.75,
    "yavin1": 1.5, "yavin1b": 1.5, "yavin2": 1,
}
MAPS = """
academy1 academy2 academy3 academy4 academy5 academy6 hoth2 hoth3 kor1 kor2
t1_danger t1_fatal t1_inter t1_rail t1_sour t1_surprise t2_dpred t2_rancor
t2_rogue t2_trip t2_wedge t3_bounty t3_byss t3_hevil t3_rift t3_stamp
taspir1 taspir2 vjun1 vjun2 vjun3 yavin1 yavin1b yavin2
""".split()


def profile(name):
    def compare(feature, enabled):
        return f"r_{feature}Compare {0 if enabled else 2}"

    art = selected(name)
    lines = [compare("ssr", True),
             compare("waterSurface", name in WATER),
             compare("volumetricWater", name in WATER),
             compare("waterfall", name in FALLS),
             compare("waterWaves", bool(WAVES.get(name))),
             compare("waterGeometry", bool(WAVES.get(name))),
             compare("waterFlow", name in WATER and name != "t3_bounty"),
             f"r_waterWaveAmplitude {WAVES.get(name) or 1}",
             f"r_bloomIntensity {BLOOM.get(name, 0.15)}",
             f"r_volumetricFogHeightOpaqueDistance {HAZE_OPAQUE.get(name, 6000)}",
             compare("grassCard", name in GRASS),
             compare("volumetricSelfShadow", name in FOG_SELF_SHADOW),
             compare("volumetricMultiScatter", False),
             compare("particleLighting", name in LIT_STEAM),
             compare("volumetricParticles", name in LIT_STEAM),
             compare("volumetricFogHeight", name in GRASS)]
    for feature in ("weatherWetness", "weatherPuddles", "weatherPuddleRipples",
                    "weatherRunoff", "rainVolume", "rainSplashes"):
        lines.append(compare(feature, name in RAIN))
    if name in RAIN:
        lines += [compare("volumetricFog", True), f"exec demo-cfg/wind-rain/{name}.cfg"]
    else:
        lines += [compare("volumetricFog", name in FOG),
                  f"r_volumetricFogScale {FOG.get(name, 1)}", "r_volumetricFogFar 0",
                  "r_volumetricFogDlightScale 1", "r_volumetricFogSunScale 1",
                  f"r_volumetricFogStaticScale {STATIC.get(name, 0.1)}"]
    # The external rain profile supplies its own density and light. Run it
    # before any deliberate art overrides, without replaying its weather.
    lines = [line for line in lines if line.split()[0][2:] not in art]
    lines.extend(f"r_{key} {value}" for key, value in art.items())
    return "\n".join(lines) + "\n"


def luts():
    return {selected(name)["colorGradingLUT"] for name in MAPS if selected(name)["colorGrading"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    folder = parser.parse_args().directory
    folder.mkdir(parents=True, exist_ok=True)
    with ZipFile(folder / PACK_NAME, "w", ZIP_DEFLATED) as archive:
        archive.writestr(START_CONFIG, """// Execute from autoexec_sp.cfg before renderer initialization.
set r_depthPrepass 1
set r_sunlightMode 1
set r_hdr 1
set r_toneMap 1
set r_autoExposure 0
set r_aoMode 2
set r_bloom 1
set r_atmosphere 1
set r_drawfog 1
set r_volumetricFog 2
set r_volumetricSelfShadow 2
set r_particleLighting 1
set r_volumetricParticles 1
set fx_physicalization 2
set fx_physicalizationOptIn "volumetric/pressurized_steam"
set r_volumetricFogHeight 1
set r_volumetricFogHeightBase auto
set r_volumetricFogHeightFalloff 256
set r_volumetricFogHeightOpaqueDistance 6000
set r_volumetricFogHeightColor "0.70 0.76 0.72"
set r_weatherWetness 1
set r_ssr 1
set r_waterSurface 1
set r_volumetricWater 1
set r_waterGeometry 1
set r_waterWaves 1
set r_waterFlow 1
set r_waterInteraction 1
set r_waterfall 1
""")
        for path in sorted(luts()):
            archive.writestr(path, cube(Path(path).stem))
        for name in MAPS:
            archive.writestr(f"mapcfg/{name}.cfg", profile(name))
