"""Apply the same interior test to the verified rooms5 campaign and rebuild OD02."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from . import detail_grid, object_campaign, campaign_points as cp


def build(payload):
    name,args,manifest = payload
    source, = [path for path in args.sources if (path/name/"full.json").is_file() and
               json.loads((path/name/"full.json").read_bytes())["layer"]==args.layers[name]]
    bake = SimpleNamespace(root=args.root,source=source,output=args.output,fixture=args.fixture,
                           children=args.children,link_base=args.children,interiors=5,half=False,extend=False,coverage=False)
    detail_grid.build((name,bake,manifest))
    split = SimpleNamespace(root=args.root,source=args.output,output=args.split)
    result = object_campaign.build((name,split,manifest))
    return result


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root","output","split","fixture"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--sources",nargs="+",type=Path,required=True)
    parser.add_argument("--receipts",nargs="+",type=Path,required=True)
    parser.add_argument("--workers",type=int,default=3)
    parser.add_argument("--maps",nargs="+")
    parser.add_argument("--children",action="store_true",help="refine verified four-unit cores using immutable parent files")
    args = parser.parse_args()
    for folder in (args.output,args.split):
        cp.cpu.require(Path("build").resolve() in folder.resolve().parents)
    args.split.mkdir(parents=True,exist_ok=True)
    args.layers = {}
    for receipt in args.receipts:
        for name,row in json.loads(receipt.read_bytes())["maps"].items():
            args.layers[name] = row["layer"]
    cp.cpu.require(len(args.layers)==34)
    cp.dispatch(build,args)
