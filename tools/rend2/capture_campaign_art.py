"""Capture only the art variants assigned to each composition."""
import argparse
from pathlib import Path
from functools import partial
from campaign_art import BASE, OMIT, PALETTES, VIEWS, TRIAL, cube, lut_path
from build_campaign_look import BLOOM, FOG, RAIN, STATIC, WAVES
from capture_campaign_tuning import capture


def scripts(base, maps, *args, final=False, normal=False):
    if normal:
        lines = []
        for m in maps:
            lines += ["map "+m, "wait 135", "helpUsObi", "r_forceSun", "r_forceSunAmbientScale",
                      "r_colorGradingLUT", "r_colorGradingIntensity", "r_cloudsCompare", "r_atmosphereCompare",
                      "r_volumetricFogSunScale", "r_waterSurfaceReflection", "r_ssrCompare"]
        (base/"tuning.cfg").write_text("\n".join(lines+["echo VERIFIED_MAPS","quit",""]))
        return
    if not final:
        for palette in PALETTES:
            path = base / lut_path(palette)
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(cube(palette))
        with (base / "autoexec_sp.cfg").open("a") as file:
            file.write("set r_clouds 1\nset r_atmosphere 1\nset r_sunlightMode 1\n")
    sequence = []
    for m in maps:
        initial = dict(BASE, bloomIntensity=BLOOM.get(m,.15), waterWaveAmplitude=WAVES.get(m) or 1,
                       volumetricFogStaticScale=STATIC.get(m,.47 if m in RAIN else .1),
                       volumetricFogScale=FOG.get(m,.055 if m in RAIN else 1), volumetricFogSunScale=.52 if m in RAIN else 1)
        lines = ["timescale 1", "fixedtime 16", "devmap "+m, "wait 85"]
        if m in ("taspir2","t2_dpred"):
            lines += ["+use","wait 8","-use","fixedtime 75","wait 225","fixedtime 16"]
        lines += ["exitview","cam_disable","lock_disable","god","notarget","cg_draw2d 0","cg_drawgun 0",
                  "cg_thirdperson 0","d_npcfreeze 1","cg_thirdPersonCameraDamp 1",
                  "cg_thirdPersonTargetDamp 1","wait 32","noclip","wait 22"]
        for view, pose, tests in sorted(VIEWS[m],key=lambda v:v[1]!="-"):
            if (m, view) in OMIT:
                continue
            lines += ["timescale 1","fixedtime 16"]
            if pose != "-":
                lines += [f"setviewpos {pose}", "wait 55"]
            lines += ["timescale 0.001","fixedtime 0","r_captureShaderTime 1300","wait 18","viewpos"]
            if final:
                lines += ["wait 17",f"screenshot {m}--{view}--final","wait 5"]
                continue
            for key in ["base"] + tests.split():
                state = dict(initial, **TRIAL.get(key,{}))
                lines += [f"r_{k} {v}" for k,v in state.items()]
                lines += ["wait 17",f"screenshot {m}--{view}--{key}","wait 5"]
        lines += ["r_captureShaderTime 0","timescale 1","fixedtime 16"]
        (base/f"art-{m}.cfg").write_text("\n".join(lines)+"\n")
        sequence.append(f"exec art-{m}.cfg")
    (base/"tuning.cfg").write_text("\n".join(sequence+["quit",""]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("maps",nargs="*")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--final", action="store_true")
    mode.add_argument("--normal", action="store_true")
    args = parser.parse_args()
    if set(args.maps) - set(VIEWS):
        parser.error("Unknown map")
    writer = partial(scripts, final=args.final, normal=args.normal)
    capture(args.output.resolve(),args.maps or list(VIEWS),script_writer=writer)
