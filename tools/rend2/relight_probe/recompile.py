"""Recompile a Raven sample .map with q3map2 and compare its lightmap with the stock BSP.

The netradiant q3map2 build loads JA shaders only through shaders/shaderlist.txt, and
does not read the stock PK3s, so the needed shaders, textures and models are copied as
loose files into a private game directory first.
"""
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from tools.rend2.relight_probe.bspdata import archive_view, ROOT
from tools.rend2.relight_probe.compare import compare

Q3MAP2 = ROOT / "build/toolchain/netradiant-20220628/portable/netradiant_1.5.0-20220628-windows-amd64/q3map2.exe"
WORK = ROOT / "build/relight-probe/compile"
SRC = ROOT / "build/relight-probe/map-sources/base/maps"


def extract_assets(mapsrc, gd, shaders=(), entity_models=()):
    """Shaders and images the light stage needs, from the .map text and from `shaders`, the shader names of
    the BSP. A blind light list has no brushes, so without the BSP's shaders no texture would be extracted
    and q3map2 would light every q3map_surfacelight / q3map_lightimage shader white (mp/duel5: red lava
    came out white, 2026-11-14).

    entity_models: model files named by the BSP's entities. Without them q3map2 cannot load a misc_model_static
    and it casts no shadow, while the solver's model lets it cast (t2_dpred: light through cell door
    frames lit a wall at 130 where the stock has 31-217, 2026-11-14)."""
    files = {k: v for k, v in archive_view().items() if not k.endswith("/")}
    want = {n for n in files if n.startswith("shaders/") and n.endswith(".shader")}
    tex = set(re.findall(r"\)\s+([A-Za-z0-9_/\-]+)\s+[-\d.]+\s+[-\d.]+", mapsrc))
    tex |= set(re.findall(r"^\s*([A-Za-z0-9_\-]+/[A-Za-z0-9_/\-]+)\s*$", mapsrc, re.M))   # patch shaders
    tex |= {s.lower()[len("textures/"):] for s in shaders if s.lower().startswith("textures/")}
    models = {m.lower().replace("\\", "/") for m in re.findall(r'"model2?"\s+"([^"*][^"]*)"', mapsrc)}
    models |= {m.lower().replace("\\", "/") for m in entity_models if m and not m.startswith("*")}
    stems = {("textures/" + t).lower() for t in tex} | {s.lower() for s in shaders}
    mdirs = {m.rsplit("/", 1)[0] + "/" for m in models}
    used = {s.lower() for s in shaders}
    for n in files:
        if n.rsplit(".", 1)[0] in stems or n in models or any(n.startswith(d) for d in mdirs):
            want.add(n)
    shtext = "\n".join(zipfile.ZipFile(files[n][0]).read(files[n][1]).decode("latin1")
                       for n in want if n.endswith(".shader"))
    # whole texture directories used by the map, plus every image named by a shader in those
    # directories or in the model directories (light images often live elsewhere)
    # With the BSP's shader list only the images those shaders name are needed (whole directories ran to
    # 200 MB per map); without it, as before.
    tdirs = set() if used else {"textures/" + t.lower().split("/")[0] + "/" for t in tex if "/" in t}
    for n in files:
        if any(n.startswith(d) for d in tdirs) and n.rsplit(".", 1)[-1] in ("jpg", "tga", "png"):
            want.add(n)
    prefixes = tuple(tdirs | mdirs)
    imgs = set()
    for m in re.finditer(r"(?m)^\s*([^\s{}/][^\s{}]*)[ \t]*\r?\n\s*\{(.*?)^\}", shtext, re.S):
        if m.group(1).lower() in used or (prefixes and m.group(1).lower().startswith(prefixes)):
            imgs |= {i.lower().rsplit(".", 1)[0] for i in
                     re.findall(r"(?i)(?:\bmap|clampmap|q3map_lightimage|qer_editorimage|animmap\s+[\d.]+)\s+([^\s$][^\s]*)", m.group(2))}
    for n in files:
        if n.rsplit(".", 1)[0] in imgs:
            want.add(n)
    by_archive = {}
    for n in want:
        by_archive.setdefault(files[n][0], []).append(n)
    for path, names in by_archive.items():
        with zipfile.ZipFile(path) as z:
            for n in names:
                dst = gd / "base" / n
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(z.read(files[n][1]))
    # A light image Raven compiled with but did not ship (textures/taspir/lava00 of every lava shader) makes
    # q3map2 light the surface white. Stand in the shader's first stage image, which shows its colour.
    stems = {n.rsplit(".", 1)[0].lower(): n for n in files if n.rsplit(".", 1)[-1].lower() in ("jpg", "tga", "png")}
    used = {s.lower() for s in shaders}
    for m in re.finditer(r"(?m)^\s*([^\s{}/][^\s{}]*)[ \t]*\r?\n\s*\{(.*?)^\}", shtext, re.S):
        body = m.group(2)
        if m.group(1).lower() not in used or not re.search(r"(?i)q3map_surfacelight\s+[1-9]", body):
            continue
        img = re.search(r"(?i)q3map_lightimage\s+(\S+)", body) or re.search(r"(?i)qer_editorimage\s+(\S+)", body)
        stage = re.search(r"(?i)\{\s*map\s+([^\s$]\S*)", body)
        if not img or not stage:
            continue
        miss, src = img.group(1).lower().rsplit(".", 1)[0], stems.get(stage.group(1).lower().rsplit(".", 1)[0])
        if miss in stems or src is None:
            continue
        dst = gd / "base" / (miss + "." + src.rsplit(".", 1)[-1])
        dst.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(files[src][0]) as z:
            dst.write_bytes(z.read(files[src][1]))
    sh = sorted(p.stem for p in (gd / "base/shaders").glob("*.shader"))
    (gd / "base/shaders/shaderlist.txt").write_text("\n".join(sh) + "\n")
    return len(want)


def q3(args, log, timeout=None):
    """Run q3map2. Returns its exit code, or -9 when it ran past the timeout and was killed (it sometimes hangs)."""
    with open(log, "w") as f:
        try:
            return subprocess.run([str(Q3MAP2)] + args, stdout=f, stderr=subprocess.STDOUT, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            return -9


def build(sample, stock, tag, light_opts=(), bsp_opts=()):
    name = stock.replace("/", "_")
    gd = WORK / ("gd_" + name)
    mdir = WORK / ("maps_" + name) / "maps"
    mdir.mkdir(parents=True, exist_ok=True)
    mapfile = mdir / (Path(stock).name + ".map")
    shutil.copy(SRC / sample, mapfile)
    if not (gd / "base/shaders/shaderlist.txt").exists():
        n = extract_assets(mapfile.read_text(encoding="latin1"), gd)
        keep = WORK / ("keep_" + name) / "heightmaps"
        if keep.exists():
            shutil.copytree(keep, gd / "base" / "heightmaps", dirs_exist_ok=True)
        print(stock, "extracted", n, "asset files", flush=True)
    common = ["-v", "-game", "ja", "-fs_basepath", str(gd), "-fs_game", "base", "-threads", "8"]
    logs = WORK / ("logs_" + name)
    logs.mkdir(exist_ok=True)
    rc = q3(common + ["-meta"] + list(bsp_opts) + [str(mapfile)], logs / ("bsp_%s.log" % tag))
    rc |= q3(common + ["-vis"] + [str(mapfile)], logs / ("vis_%s.log" % tag))
    rc |= q3(common + ["-light"] + list(light_opts) + [str(mapfile)], logs / ("light_%s.log" % tag))
    out = WORK / ("%s_%s.bsp" % (name, tag))
    shutil.copy(mapfile.with_suffix(".bsp"), out)
    text = (logs / ("light_%s.log" % tag)).read_text(errors="replace")
    counts = dict(re.findall(r"^\s*(\d+)\s+(point lights|spotlights|diffuse \(area\) lights|sun/sky lights|shaderInfo)", text, re.M)[::-1])
    return out, rc, {v: int(k) for k, v in re.findall(r"^\s*(\d+)\s+(point lights|spotlights|diffuse \(area\) lights|sun/sky lights|shaderInfo)", text, re.M)}


if __name__ == "__main__":
    pairs = {"mp/duel8": "mp/duel8_sample.map", "kor1": "kor1_sample.map", "t3_rift": "t3_rift_sample.map",
             "mp/ctf4": "mp/ctf4_sample.map", "mp/ffa5": "mp/ffa5_sample.map", "t1_rail": "t1_rail_sample.map",
             "t2_rancor": "t2_rancor_sample.map", "mp/siege_hoth": "mp/siege_hoth_sample.map"}
    results = []
    for stock in sys.argv[1:]:
        out, rc, counts = build(pairs[stock], stock, "default", light_opts=["-fast"])
        r = compare(stock, out, n=12000)
        r.update(compile_rc=rc, light_counts=counts)
        print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()}), flush=True)
        results.append(r)
    p = ROOT / "build/relight-probe/recompile.json"
    old = json.loads(p.read_text()) if p.exists() else []
    old = [o for o in old if o["stock"] not in sys.argv[1:]] + results
    p.write_text(json.dumps(old, indent=1))
