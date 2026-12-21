"""Verify physical layers on new crossings, retaining only receipts and hashes."""
import argparse
import shutil

from .field_blocks_bake import run
from .field_tail_cache import OUT, MAPS


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method",choices=("tail","planes"),default="tail")
    parser.add_argument("maps",nargs="*")
    args = parser.parse_args()
    output = OUT if args.method=="tail" else OUT/args.method
    output.mkdir(exist_ok=True)
    for name in args.maps or MAPS:
        if name not in MAPS:
            raise ValueError(name)
        if output!=OUT:
            for ext in (".routes.npz",".plan"):
                shutil.copyfile(OUT/(name+ext),output/(name+ext))
        run(name,output=output,method=args.method,verify_routes=True,retain=False)
