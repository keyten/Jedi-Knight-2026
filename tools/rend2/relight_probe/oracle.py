"""Bake a light list onto the stock BSP with q3map2 -light, without the map source.

q3map2's light stage loads the compiled .bsp and reads only the light entities from the
.map next to it. So a stock BSP plus a .map that holds nothing but lights is a faithful
forward bake on the exact stock geometry. Here the lights come from the Raven sources,
which checks the oracle against the stock lightmap.
"""
import json
import re
import shutil
import struct
import sys
import time

import numpy as np

from tools.rend2.relight_probe.bspdata import Bsp, archive_view, read_member, ROOT
from tools.rend2.relight_probe.compare import compare
from tools.rend2.relight_probe.recompile import WORK, SRC, q3, extract_assets
from tools.rend2.relight_probe.sources import parse_map

PAIRS = {"mp/duel8": "mp/duel8_sample.map", "kor1": "kor1_sample.map", "t3_rift": "t3_rift_sample.map",
         "mp/ctf4": "mp/ctf4_sample.map", "mp/ffa5": "mp/ffa5_sample.map", "t1_rail": "t1_rail_sample.map",
         "t2_rancor": "t2_rancor_sample.map", "mp/siege_hoth": "mp/siege_hoth_sample.map"}
# How Raven compiled, measured by baking the true lights of 8 maps under several option sets (ceiling.py):
# patches cast shadows and the lightmap is filtered; no bounced light, no soft suns.
RAVEN_OPTS = ["-patchshadows", "-filter"]
# Version of the game dir a bake runs on (gd_<map>); an older dir is filled again before the next bake.
# 2: images of every shader the BSP uses, not only of the textures named in the .map text (blind lists).
# 3: a missing light image of a surface light is stood in by the shader's first stage image.
# 4: only the images the BSP's shaders name (whole texture directories took up to 200 MB per map);
#    an older dir is deleted and extracted again.
# 5: model files of the BSP's entities (misc_model_static casts shadows only when q3map2 can load it).
ASSETS_VERSION = "5"
# Per-map extras known only from comparing with the sources; a blind solver does not have them.
OPTS = {"kor1": ["-scale", "1.5"], "mp/siege_hoth": ["-bounce", "2"]}


def stock_opts(stock):
    return RAVEN_OPTS + OPTS.get(stock, [])


_LONGEST = {}      # per map: longest successful bake in this process, seconds


def lights_only_map(ents):
    out = ['// lights only\n{\n"classname" "worldspawn"\n}\n']
    n = 0
    for e in ents:
        if e.get("classname", "").lower().startswith("light"):
            out.append("{\n" + "".join('"%s" "%s"\n' % kv for kv in e.items()) + "}\n")
            n += 1
    return "".join(out), n


def make_srf(b):
    """Rebuild the surface-extra file q3map2's light stage needs, from the BSP alone.

    Per surface: shader, owning entity, lightmap sample size measured from the stock
    lightmap UV density, the lightmap axis of non-planar surfaces, patch curve length.
    """
    ent_of_model = {}
    for i, e in enumerate(b.entities):
        m = e["keys"].get("model", "")
        if m.startswith("*"):
            ent_of_model[int(m[1:])] = i
    models = b.models
    owner = np.zeros(len(b.surfs), int)
    for k in range(1, len(models)):
        owner[models[k]["fs"]:models[k]["fs"] + models[k]["ns"]] = ent_of_model.get(k, 0)
    out = ["default\n{\n\tcastShadows 1\n\treceiveShadows 1\n\tsampleSize 16\n\tlongestCurve 0.000000\n}\n"]
    for s, surf in enumerate(b.surfs):
        lines = ["\tshader %s" % b.shader_names[surf["shader"]]]
        if owner[s]:
            lines.append("\tentity %d" % owner[s])
        t = int(surf["type"])
        nv, fv = int(surf["nv"]), int(surf["fv"])
        v = b.verts[fv:fv + nv]
        if t in (1, 2, 3) and nv >= 3 and surf["lmnum"][0] >= 0:
            if t == 2:
                w, h = int(surf["pw"]), int(surf["ph"])
                g = np.arange(w * h).reshape(h, w)
                tri = np.concatenate([np.stack([g[:-1, :-1], g[:-1, 1:], g[1:, 1:]], -1).reshape(-1, 3),
                                      np.stack([g[:-1, :-1], g[1:, 1:], g[1:, :-1]], -1).reshape(-1, 3)])
            else:
                tri = b.indexes[surf["fi"]:surf["fi"] + surf["ni"]].reshape(-1, 3)
            p = v["xyz"][tri].astype(float)
            uv = v["lm"][:, 0, :][tri].astype(float) * 128.0
            wa = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1).sum()
            d1, d2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
            la = np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]).sum()
            if la > 1e-6 and wa > 1e-6:
                ss = float(np.sqrt(wa / la))
                ss = min((1, 2, 4, 8, 16, 32, 64, 128, 256), key=lambda c: abs(np.log(ss / c)))
                if ss != 16:
                    lines.append("\tsampleSize %d" % ss)
        if t == 2:
            w, h = int(surf["pw"]), int(surf["ph"])
            p = v["xyz"][:w * h].reshape(h, w, 3).astype(float)
            longest = max(np.linalg.norm(np.diff(p, axis=1), axis=2).sum(1).max(),
                          np.linalg.norm(np.diff(p, axis=0), axis=2).sum(0).max())
            lines.append("\tlongestCurve %f" % longest)
        if t in (1, 2, 3) and nv:
            # q3map2 CalcLightmapAxis: z wins ties, then x
            n = surf["lmvecs"][2].astype(float) if t == 1 and np.abs(surf["lmvecs"][2]).sum() > 0 else v["n"].astype(float).mean(0)
            a = np.abs(n)
            k = 2 if (a[2] > a[0] - 1e-4 and a[2] > a[1] - 1e-4) else (0 if a[0] > a[1] - 1e-4 else 1)
            ax = np.zeros(3)
            ax[k] = 1.0 if n[k] >= 0 else -1.0
            if a.sum() > 0:
                lines.append("\tlightmapAxis ( %f %f %f )" % tuple(ax))
        out.append("%d // surface\n{\n%s\n}\n" % (s, "\n".join(lines)))
    return "\n".join(out)


def with_entities(data, extra):
    """Append entity text to the BSP entity lump (the lump moves to the end of the file)."""
    off, ln = struct.unpack_from("<ii", data, 8)
    ents = bytes(data[off:off + ln]).rstrip(b"\x00") + extra.encode("latin1") + b"\x00"
    out = bytearray(data) + ents
    struct.pack_into("<ii", out, 8, len(data), len(ents))
    return bytes(out)


def strip_minlight(data):
    """Remove the worldspawn floor and ambient keys, so the bake holds only what light sources add."""
    off, ln = struct.unpack_from("<ii", data, 8)
    text = bytes(data[off:off + ln]).rstrip(b"\x00").decode("latin1")
    end = text.index("}")
    head = "\n".join(l for l in text[:end].split("\n")
                     if not re.match(r'\s*"(_minlight|_minvertexlight|_mingridlight|ambient|_ambient)"', l))
    ents = (head + text[end:]).encode("latin1") + b"\x00"
    out = bytearray(data) + ents
    struct.pack_into("<ii", out, 8, len(data), len(ents))
    return bytes(out)


def _blocks(text):
    """Entities of a brush-less .map or of a BSP entity lump: list of (dict, raw block text)."""
    out = []
    for m in re.finditer(r"\{([^{}]*)\}", text):
        out.append((dict(re.findall(r'"([^"]*)"\s+"([^"]*)"', m.group(1))), m.group(0)))
    return out


def suns_to_shader(stock, map_text, stock_bytes, gd, slot, deviance=None):
    """Move "_sun" light entities into the map's sky shader.

    q3map2 leaves sun.filterRadius uninitialised for an entity sun (CreateEntityLights), so the sun is
    blurred by a random radius: it may vanish, the result may drift, or the filter may loop for hours.
    A sun declared in a shader (q3map_sun) goes through the same CreateSunLight with the field set.
    The sky shader is rewritten in a per-slot copy of the shader directory; textures and models are
    reached through junctions. Returns (map text without suns, game dir, BSP bytes).
    """
    ents = _blocks(map_text)
    suns = [(k, raw) for k, raw in ents if k.get("_sun") == "1" and k.get("classname", "").lower().startswith("light")]
    if not suns:
        return map_text, gd, stock_bytes
    off, ln = struct.unpack_from("<ii", stock_bytes, 8)
    lump = bytes(stock_bytes[off:off + ln]).rstrip(b"\x00").decode("latin1")
    bsp_ents = [k for k, _ in _blocks(lump)]
    targets = {k["targetname"]: k["origin"] for k in bsp_ents if "targetname" in k and "origin" in k}
    b = Bsp(stock)
    sky = []
    for si in np.unique(b.surfs["shader"][b.world_first:b.world_first + b.world_surface_count]):
        if b.shader_sflags[si] & 0x2000 and b.shader_names[si] not in sky:
            sky.append(b.shader_names[si])
    lines = []
    for k, raw in suns:
        if k.get("target") not in targets:
            continue                                    # no target: q3map2 keeps it as a point light
        map_text = map_text.replace(raw, "", 1)
        d = np.array([float(x) for x in k["origin"].split()[:3]]) - np.array([float(x) for x in targets[k["target"]].split()[:3]])
        d = d / max(np.linalg.norm(d), 1e-9)
        inten = float(k.get("_light") or k.get("light") or 300) * (float(k.get("scale", 1)) if float(k.get("scale", 1)) > 0 else 1.0)
        col = [float(x) for x in k.get("_color", "1 1 1").split()[:3]]
        line = "%.6f %.6f %.6f %.4f %.4f %.4f" % (*col, inten, np.degrees(np.arctan2(d[1], d[0])) % 360.0,
                                                  np.degrees(np.arcsin(np.clip(d[2], -1, 1))))
        # deviance = (degrees, samples): a soft sun, q3map_sunExt
        lines.append("\tq3map_sunExt %s %g %d" % (line, deviance[0], deviance[1]) if deviance else "\tq3map_sun " + line)
    if not lines or not sky:
        return map_text, gd, stock_bytes                # no sky surface: a sun could light nothing
    noshadersun = bsp_ents and bsp_ents[0].get("_noshadersun") == "1"
    new = WORK / ("gdsun_" + stock.replace("/", "_") + slot)
    sdir = new / "base" / "shaders"
    if sdir.exists():
        shutil.rmtree(sdir)
    sdir.mkdir(parents=True)
    import _winapi
    for sub in (gd / "base").iterdir():
        if sub.name != "shaders" and sub.is_dir() and not (new / "base" / sub.name).exists():
            _winapi.CreateJunction(str(sub), str(new / "base" / sub.name))
    done = False
    for f in (gd / "base" / "shaders").iterdir():
        text = f.read_bytes().decode("latin1")
        if f.suffix.lower() == ".shader":
            for name in sky:
                m = re.search(r"(?im)^[ \t]*" + re.escape(name) + r"[ \t]*\r?\n[ \t]*\{", text)
                if not m:
                    continue
                depth, i = 1, m.end()
                while depth and i < len(text):
                    depth += (text[i] == "{") - (text[i] == "}")
                    i += 1
                body = text[m.end():i]
                if noshadersun:                         # the map switched its shader suns off: keep them off
                    body = re.sub(r"(?im)^[ \t]*(q3map_sunext|q3map_sun|sun)\b[^\r\n]*\r?\n", "", body)
                if not done:
                    body = "\r\n" + "\r\n".join(lines) + body
                    done = True
                text = text[:m.end()] + body + text[i:]
        (sdir / f.name).write_bytes(text.encode("latin1"))
    if not done:
        raise RuntimeError("sky shader %s not found in %s" % (sky, gd))
    if noshadersun:
        end = lump.index("}")
        head = "\n".join(l for l in lump[:end].split("\n") if not re.match(r'\s*"_noshadersun"', l))
        data = (head + lump[end:]).encode("latin1") + b"\x00"
        outb = bytearray(stock_bytes) + data
        struct.pack_into("<ii", outb, 8, len(stock_bytes), len(data))
        stock_bytes = bytes(outb)
    return map_text, new, stock_bytes


def bake(stock, map_text, tag, light_opts=(), slot="", extra_ents="", edit=None, shader_suns=True, sun_deviance=None):
    """Copy the stock BSP, put map_text beside it and run the light stage. Returns the output path."""
    name = stock.replace("/", "_")
    gd = WORK / ("gd_" + name)
    mark = gd / "base" / "assets_version.txt"
    if not (gd / "base/shaders/shaderlist.txt").exists() or not mark.exists() or mark.read_text().strip() != ASSETS_VERSION:
        if gd.exists():
            from tools.rend2.relight_probe.crop import safe_rmtree      # junction-safe
            safe_rmtree(gd)
        b_ = Bsp(stock)
        extract_assets(map_text, gd, shaders=b_.shader_names,
                       entity_models=[e["keys"].get(k, "") for e in b_.entities for k in ("model", "model2")])
        mark.write_text(ASSETS_VERSION)
    mdir = WORK / ("oracle_" + name + slot) / "maps"   # slot keeps parallel bakes of one map apart
    mdir.mkdir(parents=True, exist_ok=True)
    base = stock.split("/")[-1]
    files = archive_view()
    (mdir / (base + ".bsp")).write_bytes(read_member(files, "maps/%s.bsp" % stock))
    # the light stage refuses to run without the surface-extra file
    (mdir / (base + ".srf")).write_text(make_srf(Bsp(stock, files)))
    logs = WORK / ("logs_" + name)
    logs.mkdir(exist_ok=True)
    t = time.time()
    out = WORK / ("%s_oracle_%s.bsp" % (name, tag))
    stock_bytes = read_member(files, "maps/%s.bsp" % stock)
    if extra_ents:
        stock_bytes = with_entities(stock_bytes, extra_ents)   # e.g. info_null targets for recovered suns
    if edit is not None:
        stock_bytes = edit(stock_bytes)
    if shader_suns:
        map_text, gd, stock_bytes = suns_to_shader(stock, map_text, stock_bytes, gd, slot, sun_deviance)
    (mdir / (base + ".map")).write_text(map_text, encoding="latin1")
    common = ["-v", "-game", "ja", "-fs_basepath", str(gd), "-fs_game", "base", "-threads", "8"]
    # An entity "_sun" light is unreliable in q3map2 (see suns_to_shader), so suns normally go into the
    # sky shader. If one is still in the list, bake up to three times and keep the brightest lightmap.
    # A run is killed after 10x the longest good bake of this map (at least 5 minutes) and repeated.
    best, want, tries = None, (3 if '"_sun"' in map_text else 1), 0
    while want > 0 and tries < 6:
        tries += 1
        (mdir / (base + ".bsp")).write_bytes(stock_bytes)
        t1 = time.time()
        rc = q3(common + ["-light", "-fast"] + list(light_opts) + [str(mdir / (base + ".map"))], logs / ("oracle_%s.log" % tag),
                timeout=max(300.0, 10.0 * _LONGEST.get(stock, 0.0)))
        if rc != 0:        # killed or crashed: the copy still holds the stock lightmap, never score it
            continue
        _LONGEST[stock] = max(_LONGEST.get(stock, 0.0), time.time() - t1)
        want -= 1
        data = (mdir / (base + ".bsp")).read_bytes()
        off, ln = struct.unpack_from("<ii", data, 8 + 14 * 8)
        mean = float(np.frombuffer(data, np.uint8, ln, off).mean()) if ln else 0.0
        if best is None or mean > best[0] * 1.002:
            best = (mean, data, rc)
    if best is None:
        raise RuntimeError("q3map2 failed on every attempt: %s %s" % (stock, tag))
    out.write_bytes(best[1])
    return out, best[2], time.time() - t


if __name__ == "__main__":
    res = []
    for stock in sys.argv[1:]:
        ents = parse_map(SRC / PAIRS[stock])
        text, n = lights_only_map(ents)
        out, rc, dt = bake(stock, text, "truth", stock_opts(stock))
        r = compare(stock, out, n=12000)
        r.update(lights=n, rc=rc, seconds=round(dt))
        print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()}), flush=True)
        res.append(r)
    p = ROOT / "build/relight-probe/oracle.json"
    old = json.loads(p.read_text()) if p.exists() else []
    p.write_text(json.dumps([o for o in old if o["stock"] not in sys.argv[1:]] + res, indent=1, default=str))
