"""Check campaign-wide SH calibration and blind validation gates."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from .adaptive_reader import require
from .grid_calibration import positions


def paired(a, b):
    valid = np.isfinite(a[:, 0])
    require(np.array_equal(valid, np.isfinite(b[:, 0])))
    return np.stack((a[valid], b[valid]), axis=1)


def delta(pairs):
    diff = pairs[:, 1, 0]-pairs[:, 0, 0]
    return dict(n=len(diff), better=int((diff < -1e-6).sum()), worse=int((diff > 1e-6).sum()),
                largest=float(diff.max(initial=0)))


def check(root, reference, output):
    sets = {k: [] for k in ("anchors","jitter","development","blind")}
    rows = []
    for record in sorted(root.glob("*/full.json")):
        name = record.parent.name
        stats = json.loads(record.read_bytes())["calibration"]
        require(all(stats[k] == 0 for k in ("left","lost","jitter","peaks","worse")))
        data = np.load(record.parent/"validation.npz")
        prior = np.load(reference/name/"validation.npz")
        for tag in ("hold","independent"):
            np.testing.assert_array_equal(data[tag], prior[tag])
        past = delta(paired(prior["testBefore"], prior["testAfter"]))
        require(stats["explained"] == past["worse"])
        anchors = paired(data["before"], data["after"])
        jitter = paired(data["testBefore"], data["testAfter"])

        require(not delta(anchors)["worse"] and not delta(jitter)["worse"])
        probes = np.load(record.parent/"probes.npz")
        training = positions(probes)
        first = set(map(tuple, training+np.random.default_rng(8573).uniform(-6,6,training.shape)))
        selection = np.array([tuple(q) in first for q in data["blind"]], bool)
        development, blind = [paired(data["blindBefore"][keep], data["blindAfter"][keep])
                              for keep in (selection, ~selection)]
        used = set(map(tuple,np.vstack((probes["p"],data["hold"],data["independent"]))))
        require(not used.intersection(map(tuple,data["blind"])))
        row = dict(map=name, explained=stats["explained"], changed=stats["changed"])
        for key, a in zip(sets,(anchors,jitter,development,blind)):
            sets[key].append(a)
            row.update({key+"_"+k:v for k,v in delta(a).items()})
        rows.append(row)
    require(len(rows)==34 and sum(r["explained"] for r in rows)==76)
    for key, values in sets.items():
        a = np.concatenate(values)
        print(key,delta(a), "total increases", np.maximum(0, a[:,1,0]-a[:,0,0]).sum())
        for col in (0,1):
            dc = a[:,col,0]
            print("MAE, p50/p95/max",dc.mean(),np.percentile(dc,[50,95,100]),
                  "RGB",a[:,col,1:4].max(axis=1).mean(),"axes",a[:,col,4:].max(axis=1).mean())
    require(Path("build").resolve() in output.resolve().parents)
    with output.open("x",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("root","reference","output"):
        parser.add_argument(k,type=Path)
    check(**vars(parser.parse_args()))
