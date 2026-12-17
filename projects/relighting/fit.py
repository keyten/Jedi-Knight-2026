"""Bounded group calibration on visible, non-emissive BSP faces. No automatic edits."""
import argparse

import numpy as np
from PIL import Image

from tools.rend2.relight_probe.bspdata import Bsp
from tools.rend2.relight_probe.fixtures import nnls_cd
from .pipeline import PILOT, WORK, load, save, digest


def reference(b, frame):
    # World planar faces have an affine lightmap. Use only faces with verified UV fit.
    ids = frame["ids"]
    value = np.full(ids.shape+(3,),np.nan)
    for i in np.unique(ids[frame["valid"]]):
        if i<0:
            continue
        s = b.surfs[i]
        page = s["lmnum"][0]
        if s["type"]!=1 or not 0<=page<len(b.pages) or s["lmstyles"][0]!=0 or b.shader_glow(s["shader"]):
            continue
        v = b.verts[s["fv"]:s["fv"]+s["nv"]]
        xyz = v["xyz"].astype(float)
        uv = v["lm"][:,0]*128
        offset = xyz.mean(0)
        mat = np.linalg.lstsq(xyz-offset,uv-uv.mean(0),rcond=1.e-5)[0]
        if np.max(np.abs((xyz-offset)@mat+uv.mean(0)-uv))>.15:
            continue
        pixels = ((frame["xyz"][ids==i]-offset)@mat+uv.mean(0)).astype(int).clip(0,127)
        value[ids==i] = b.pages[page,pixels[:,1],pixels[:,0]]/255
    return value


def bounded(A,y):
    # Prior at 1 for unsupported groups. Preserve a modest envelope around the authored ratios.
    reg = np.sqrt(len(y)*.002)*np.eye(A.shape[1])
    x = nnls_cd(np.vstack([A,reg]),np.r_[y,reg.diagonal()])
    return x.clip(.4,3.)


def fit(name):
    folder = WORK/name
    b = Bsp(name)
    labels = ["model","shader","manual"]
    inputs,errors,targets = [],[],[]
    key = digest((folder/f"{name}.lighting.json").read_bytes())
    for i in range(len(load(folder/"cameras.json",PILOT[name]))):
        with np.load(folder/f"view-{i}.npz") as archive:
            frame = dict(archive)
        if str(frame["lightingHash"])!=key:
            raise ValueError("rerun review after editing")
        base = frame["sky"]+frame["bounce_sky"]
        cols = np.stack([frame[k]+frame["bounce_"+k] for k in labels],-1)
        target = reference(b,frame)
        valid = np.isfinite(target).all(2)&(target.max(2)<.98)
        errors.append((target,base,cols,valid))
        inputs.append(cols[valid].reshape(-1,len(labels)))
        targets.append((target-base)[valid].ravel())
    if len(inputs)<2 or min(len(i) for i in inputs)==0:
        raise ValueError("need at least two views with unsaturated planar lightmap samples")
    gain = bounded(np.vstack(inputs[:-1]),np.concatenate(targets[:-1]))
    report = dict(gains=dict(zip(labels,gain)),lightingHash=key,views=[])
    pics = []
    for i,(t,base,cols,valid) in enumerate(errors):
        pair = []
        metrics = dict(index=i,heldOut=i==len(errors)-1,pixels=int(valid.sum()))
        for label,x in [("before",np.ones(3)),("after",gain)]:
            delta = (base+cols@x-t).mean(2)
            metrics[label] = float(np.abs(delta[valid]).mean())
            rgb = np.zeros_like(t)
            rgb[valid,0] = np.clip(delta[valid]*2,0,1)
            rgb[valid,2] = np.clip(-delta[valid]*2,0,1)
            pair.append(rgb)
        pics.append(np.hstack(pair))
        report["views"].append(metrics)
    save(folder/"fit.json",report)
    Image.fromarray((np.vstack(pics)*255).astype("uint8")).save(folder/"residual.png")
    print(name,report)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("map",choices=list(PILOT))
    fit(parser.parse_args().map)
