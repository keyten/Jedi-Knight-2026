"""Run the SP19 kor2 sequence against its original verified installation."""
import argparse
import os
import sys
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("repository", type=Path, help="checkout containing build/campaign19")
parser.add_argument("output", type=Path, help="fresh parent for korold and kornew")
parser.add_argument("variant", choices=["korold", "kornew"])
parser.add_argument("--probe", action="store_true")
parser.add_argument("--no-fill", action="store_true")
args = parser.parse_args()
root = args.repository.resolve()
folder = args.output.resolve() / args.variant
os.chdir(root)
path = root / "build/campaign19/kor19.py"
code = path.read_text()

def replace_once(old, new):
    global code
    if code.count(old) != 1:
        raise ValueError("Unexpected kor19.py near " + old)
    code = code.replace(old, new)

replace_once("folder=out/sys.argv[1]", "folder=profile")
if code.count("'r_lightSceneGridTrace 1'") != 2:
    raise ValueError("Unexpected SP19 trace sequence")
code = code.replace("'r_lightSceneGridTrace 1'", "'r_lightSceneGridTrace 0'")
if args.probe:
    for shot in ("spawn", "spawnlate"):
        cmd = repr("screenshot_tga " + shot)
        replace_once(cmd, "'r_lightSceneGridTrace 1','r_lightSceneInfo 3240 3032 -2527.875','r_lightSceneGridTrace 0'," + cmd)
    replace_once("'echo BEGIN19_'+m", "'r_ambientScale','r_directedScale','r_mapOverBrightBits','r_linearLighting','r_fxLights','r_entityLightGrid','r_entityLightProbes','echo BEGIN19_'+m")
if args.no_fill:
    replace_once("con_notifytime=-1", "r_fxLights=0,con_notifytime=-1")
sys.argv = [str(path), args.variant, "kor2"]
exec(compile(code, str(path), "exec"), {"__name__": "__main__", "profile": folder})
