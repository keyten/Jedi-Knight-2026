"""Pair the diagnostic SP runs by receiver, lighting origin and frame, not wall time."""
import argparse
import hashlib
import json
import re

import numpy as np

from grid_walk_report import ROOT, parse, write

CASES = {
    "isolate": "base skin axes pose field both flat flatPose cloth clothPose stills",
    "viewtest": "eye eyeBoth near nearBoth eyeFlat eyePose",
    "matchedView": "match matchPose matchBoth matchField",
}


def read(path):
    log = path.read_text(errors="replace")
    assert "MOTION_DONE" in log, path
    zones = list(parse(log))
    assert len(zones) == 4, path
    case = path.stem[:-2]
    for (rows, stats), section in zip(zones, log.split("WALK_")[1:]):
        body = section.split("STOP_", 1)[0]
        assert stats["keys"] == 1 and stats["switch"] == 0
        positions = {}
        for line in re.findall(r"Isolate view (.*)", body):
            frame, *coords = line.split()
            eye, origin = np.array(coords, float).reshape(2, 3)
            positions[int(frame)] = eye - origin
        if case.startswith(("match", "near", "eye")):
            assert positions, (path, "missing camera log")
        if positions:
            assert len(positions) == len(rows)
            for r in rows:
                offset = positions[r["frame"]]
                r["distance"] = np.linalg.norm(offset[:2])
                r["height"] = offset[2]
        # A reset in the middle would invalidate the fixed-pose comparison.
        for name in ("skin", "axes", "SH"):
            marks = re.findall(r"Isolate "+name+r" (\d+)", body)
            pose = case in ("pose", "both", "clothPose", "flatPose", "eyePose", "eyeBoth",
                            "nearBoth", "eyeFlat", "matchBoth", "matchPose")
            expected = {"skin": pose or case == "skin", "axes": pose or case == "axes",
                        "SH": rows[0]["choice"] and case in
                        ("field", "both", "eyeBoth", "nearBoth", "matchBoth", "matchField")}
            assert marks == ([str(rows[0]["frame"])] if expected[name] else []), (path, name, marks)
    return zones


def angular_bounds(rows):
    """Upper bound on linear irradiance Y change for ANY unchanged unit normal.

    The nine real orthonormal SH functions have squared norm 9/(4*pi).
    Clamping RGB at zero is non-expansive per channel. This is a bound on
    the light input, not on the material, view-dependent terms or screen EV.
    """
    if not rows[0]["choice"]:
        return [None]*(len(rows)-1)
    folder = ROOT/"maps"/rows[0]["zone"][:-1]/"lighting"
    meta = json.loads((folder/"grid.json").read_bytes())
    for ext, key in (("bin","arraySha256"), ("pos","placementSha256")):
        assert hashlib.sha256((folder/("grid."+ext)).read_bytes()).hexdigest() == meta[key]
    nodes = np.fromfile(folder/"grid.bin", [("id", "<u4"), ("sh", "<f4", (9, 3))])
    delta = np.fromfile(folder/"grid.pos", [("xyz", "<f4", 3), ("why", "<u4")])
    xyz = np.array(np.unravel_index(nodes["id"], meta["dimensions"][::-1]))[::-1].T
    xyz = meta["origin"] + xyz*meta["step"] + delta["xyz"]
    coeff = []
    for row in rows:
        sh = np.zeros((9,3))
        for ray in json.loads(row["rays"]):
            if ray[-1] == 0:
                continue
            ix, = np.flatnonzero((abs(xyz-ray[1:4]) < .01).all(axis=1))
            sh += nodes["sh"][ix].astype(float)*ray[-1]*1e-4
        assert abs(sh[0] @ [.2126,.7152,.0722]*.282094792-row["L2"]) < 1e-6
        coeff.append(sh)
    return np.linalg.norm(np.diff(coeff,axis=0),axis=1) @ [.2126,.7152,.0722]*np.sqrt(9/(4*np.pi))


def check_camera_brush():
    """Independent swept camera box against the static solid brushes."""
    from tools.rend2.relight_probe import bspdata as bsp
    from projects.relighting.grid_positions import Space, open_segment

    files = bsp.archive_view()
    world = bsp.Bsp("t3_hevil", files)
    lumps = bsp.bsp_lumps(bsp.read_member(files, "maps/t3_hevil.bsp"))
    space = Space(lumps, world.shader_cflags)
    for x, clear in ((484.94754, False), (481.027405, True)):
        target = np.array([x, -704., -719.875])
        # CAMERA_SIZE = 4, expanded brush planes. Keep the engine's
        # 1/8 unit trace epsilon separate from the geometric contact.
        brushes = [(n, d - abs(n) @ np.full(3, 4.)) for n,d in space.nearby(target, 90)]
        assert open_segment(brushes, np.array([0, 59.875, 0]))
        assert open_segment(brushes, np.array([0, 60.001, 0])) == clear
        assert open_segment(brushes, np.array([0, 80., 0])) == clear


def main():
    reference = read(ROOT/"walk20.log")
    runs = {name: read(ROOT/group/(name+"20.log"))
            for group,names in CASES.items() for name in names.split()}
    summary, samples = [], []
    for i,(baseline,_) in enumerate(reference):
        zone = baseline[0]["zone"]
        y = np.array([r["Y"] for r in baseline])
        peak = np.argmax(abs(np.diff(np.log2(y))))
        frames = []
        bound = angular_bounds(baseline)
        for j,r in enumerate(baseline):
            frames.append(dict(zone=zone, frame=r["frame"], x=r["x"], y=r["y"], z=r["z"],
                               L2=r["L2"], legacy=r["legacy"], choice=r["choice"],
                               maxFixedNormalDelta=bound[j-1] if j else None))
        for name,series in runs.items():
            rows, stats = series[i]
            assert len(rows) == len(baseline)
            values = np.array([r["Y"] for r in rows])
            assert np.all(np.isfinite(values) & (values > 0))
            if name in ("base", "eye", "stills"):
                assert np.array_equal(y,values)
            for j,(a,b) in enumerate(zip(baseline,rows)):
                for k in ("zone","frame","x","y","z","choice","support","L2","legacy","confidence"):
                    assert a[k] == b[k], (zone,name,j,k,a[k],b[k])
                frames[j][name] = values[j]
                if name in ("eye","match","near"):
                    frames[j][name+"Distance"] = b["distance"]
                    frames[j][name+"Height"] = b["height"]
            summary.append(dict(zone=zone, case=name, n=len(rows), first=rows[peak]["frame"],
                                second=rows[peak+1]["frame"], start=values[peak], end=values[peak+1],
                                signedEV=np.log2(values[peak+1]/values[peak]),
                                p95=stats["p95"], maxEV=stats["peak"]))
        samples.extend(frames)
    assert len(samples) == 602
    lower = {r["frame"]:r for r in samples if r["zone"] == "t3_hevil0"}
    a, b = lower[302], lower[303]
    assert np.allclose([a["eyeDistance"], b["eyeDistance"]], [59.875, 80.])
    assert np.allclose([a["matchDistance"], b["matchDistance"]], 59.875)
    assert abs(np.log2(b["field"]/a["field"])) > 2.5
    assert abs(np.log2(b["match"]/a["match"])) < .05
    assert abs(np.log2(b["matchPose"]/a["matchPose"])) < .002
    assert b["maxFixedNormalDelta"] < .002
    write("isolation.csv",summary)
    write("isolation_frames.csv",samples)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bsp-check",action="store_true")
    if parser.parse_args().bsp_check:
        check_camera_brush()
    main()
