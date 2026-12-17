"""Collect the inputs for the single-map Cycles experiment (stdlib only).

SPDX-License-Identifier: GPL-2.0-or-later
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.rend2.stock_lights.extract import bsp_lumps, entities, shader_definitions

IMPORTER_COMMIT = "0243a0d1d07413ddfc976c00ed319c9786eb4d3b"
BASE = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Jedi Academy\GameData\base")
OUT = ROOT / "build/blender-kor1"
SOURCE = ROOT / "build/relight-probe/map-sources/base/maps/kor1_sample.map"


def map_entities(path):
    result, depth, current = [], 0, None
    for line in path.read_text(encoding="latin1").splitlines():
        s = line.strip()
        if s == "{":
            depth += 1
            if depth == 1:
                current = {}
        elif s == "}":
            if depth == 1:
                result.append(current)
            depth -= 1
        elif depth == 1:
            m = re.match(r'"([^\"]*)"\s+"([^\"]*)"', s)
            if m:
                current.setdefault(*m.groups())
    if depth or not result or result[0].get("classname") != "worldspawn":
        raise ValueError("Invalid source map")
    return result


class StockVFS:
    def __init__(self, base):
        self.index, self.archives = {}, []
        for p in sorted(base.glob("assets[0-3].pk3")):
            z = zipfile.ZipFile(p)
            self.archives.append(z)
            for name in z.namelist():
                self.index[name.replace("\\", "/").lower()] = (z, name)
        if not self.archives:
            raise FileNotFoundError("No stock PK3s in " + str(base))

    def get(self, name):
        rec = self.index.get(name.replace("\\", "/").lower())
        return rec[0].read(rec[1]) if rec else None


def md3_materials(data):
    if data is None or data[:4] != b"IDP3":
        return []
    count, = struct.unpack_from("<i", data, 84)
    offset, = struct.unpack_from("<i", data, 100)
    result = []
    for _ in range(count):
        ns, = struct.unpack_from("<i", data, offset + 76)
        so, = struct.unpack_from("<i", data, offset + 92)
        end, = struct.unpack_from("<i", data, offset + 104)
        for i in range(ns):
            name = data[offset + so + i * 68:offset + so + i * 68 + 64]
            name = name.split(b"\0")[0].decode("latin1").lower()
            result.append(re.sub(r"\.(tga|jpg|png)$", "", name))
        offset += end
    return sorted(set(result))


def fx_groups(text):
    """Return named brace groups with nesting, without mistaking comments for data."""
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
    tokens = list(re.finditer(r'"[^\"]*"|[{}]|[^\s{}]+', text))
    stack, result = [], []
    for i, m in enumerate(tokens):
        t = m.group()
        if t == "{":
            stack.append((tokens[i - 1].group().strip('"') if i else "", m.end()))
        elif t == "}" and stack:
            name, start = stack.pop()
            result.append((name.lower(), text[start:m.start()]))
    return result


def run(base=BASE, source=SOURCE, out=OUT):
    out.mkdir(parents=True, exist_ok=True)
    vfs = StockVFS(base)
    data = vfs.get("maps/kor1.bsp")
    lumps = bsp_lumps(data)
    stock = [e["keys"] for e in entities(bytes(lumps[0]))]
    authored = map_entities(source)
    (out / "inputs/maps").mkdir(parents=True, exist_ok=True)
    (out / "inputs/maps/kor1.bsp").write_bytes(data)
    shaders = {}
    for name in (n for n in vfs.index if n.startswith("shaders/") and n.endswith(".shader")):
        for material, rec in shader_definitions(vfs.get(name).decode("latin1")):
            # Same first-definition priority as the importer for the same VFS.
            shaders.setdefault(material, dict(rec, file=name))
    models = []
    for i, e in enumerate(authored):
        for key in ("model", "model2"):
            name = e.get(key, "")
            if name.lower().endswith(".md3"):
                materials = md3_materials(vfs.get(name))
                models.append(dict(entity_index=i, key=key, path=name, keys=e,
                                   materials=materials, available=vfs.get(name) is not None,
                                   compiled_into_bsp=e.get("classname") == "misc_model"))
    used = {bytes(lumps[1][p:p + 64]).split(b"\0")[0].decode("latin1").lower()
            for p in range(0, len(lumps[1]), 72)}
    used.update(m for model in models for m in model["materials"])
    used_shaders = {k: v for k, v in shaders.items() if k in used}
    fx = []
    for i, e in enumerate(authored):
        if "fxFile" not in e:
            continue
        name = "effects/" + re.sub(r"\.efx$", "", e["fxFile"].lower()) + ".efx"
        raw = vfs.get(name)
        groups = fx_groups(raw.decode("latin1")) if raw else []
        fx.append(dict(entity_index=i, keys=e, file=name, available=raw is not None,
                       lights=[body for kind, body in groups if kind in ("light", "dynamiclight", "dlight")],
                       nested_effects=[body for kind, body in groups if kind == "fxrunner"],
                       text=raw.decode("latin1") if raw else None))
    report = dict(map="kor1", importer_commit=IMPORTER_COMMIT,
        source=str(source), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        bsp_sha256=hashlib.sha256(data).hexdigest(), stock_archives=[z.filename for z in vfs.archives],
        authored_entities=authored, bsp_entities=stock, models=models, shaders=used_shaders, effects=fx,
        summary=dict(source_entities=len(authored), bsp_entities=len(stock),
            source_classes=dict(Counter(e.get("classname", "") for e in authored)),
            bsp_classes=dict(Counter(e.get("classname", "") for e in stock)),
            lightmaps=len(lumps[14]) // (128 * 128 * 3), bsp_surfaces=len(lumps[13]) // 148,
            source_lights=sum(e.get("classname") == "light" for e in authored),
            md3_instances=len(models), compiled_md3=sum(m["compiled_into_bsp"] for m in models),
            missing_models=[m["path"] for m in models if not m["available"]],
            glow_shaders=[k for k, v in used_shaders.items() if v["glow"]],
            fx_instances=len(fx), fx_with_lights=sum(bool(f["lights"]) for f in fx)))
    (out / "inventory.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    for f in {f["file"]:f for f in fx}.values():
        print("FX", f["file"], "light blocks", len(f["lights"]))
        for block in f["lights"]:
            print(block)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=Path, default=BASE)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--out", type=Path, default=OUT)
    a = parser.parse_args()
    run(a.base, a.source, a.out)
