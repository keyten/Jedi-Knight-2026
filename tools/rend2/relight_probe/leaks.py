"""Find .map text leaked into binary BSP lumps (uninitialized compiler memory), in every stock BSP version.

Each pk3 is scanned on its own, so maps replaced by a later pk3 are checked in both versions.
Searches for exact entity-key byte strings, then decodes key/value pairs around each hit.
Output: build/relight-probe/leaks.json.
"""
import json
import re
import struct
import zipfile
from collections import Counter

from tools.rend2.relight_probe.bspdata import BASE, ROOT

LUMPS = ["entities", "shaders", "planes", "nodes", "leafs", "leafsurfaces", "leafbrushes", "models", "brushes",
         "brushsides", "drawverts", "drawindexes", "fogs", "surfaces", "lightmaps", "lightgrid", "visibility",
         "lightarray"]
VERT_FIELDS = [(0, 12, "xyz"), (12, 20, "st"), (20, 28, "lm0"), (28, 52, "lm1-3"), (52, 64, "normal"),
               (64, 68, "color0"), (68, 80, "color1-3")]
KEYS = [b'"classname"', b'"origin"', b'"light"', b'"_color"', b'"target"', b'"targetname"', b'"radius"',
        b'"spawnflags"', b'"_flare', b'"_sun"', b'"model"', b'"angle"']
KV = re.compile(rb'"([A-Za-z_0-9]{1,24})"[ \t]+"([^"\r\n]{0,64})"')
ORIGIN_TAIL = re.compile(rb'(-?\d+ -?\d+ -?\d+)"\r?\n"(\w+)"')


def lumps(data):
    return [struct.unpack_from("<ii", data, 8 + i * 8) for i in range(18)]


def vert_field(rel):
    o = rel % 80
    return next(n for a, b, n in VERT_FIELDS if a <= o < b)


def scan(data):
    hits, kvs, frags = Counter(), [], []
    fields = Counter()
    for i, (off, ln) in enumerate(lumps(data)):
        if i == 0 or not ln:
            continue
        body = data[off:off + ln]
        for k in KEYS:
            for m in re.finditer(re.escape(k), body):
                hits[(LUMPS[i], k.decode())] += 1
                if i == 10:
                    fields[vert_field(m.start())] += 1
        for m in KV.finditer(body):
            kvs.append(dict(lump=LUMPS[i], off=hex(off + m.start()), field=vert_field(m.start()) if i == 10 else None,
                            key=m.group(1).decode("latin1"), value=m.group(2).decode("latin1")))
        for m in ORIGIN_TAIL.finditer(body):
            frags.append(dict(lump=LUMPS[i], off=hex(off + m.start()), origin=m.group(1).decode(), next_key=m.group(2).decode()))
    return dict(hits={"%s:%s" % k: v for k, v in hits.items()}, vertex_fields=dict(fields), kv=kvs, origin_fragments=frags)


if __name__ == "__main__":
    out = []
    for pk in sorted(BASE.glob("assets*.pk3"), key=lambda p: p.name.lower()):
        with zipfile.ZipFile(pk) as z:
            for info in z.infolist():
                n = info.filename.replace("\\", "/").lower()
                if n.startswith("maps/") and n.endswith(".bsp"):
                    r = scan(z.read(info.filename))
                    r.update(pk3=pk.name, map=n[5:-4])
                    out.append(r)
                    if r["hits"] or r["kv"] or r["origin_fragments"]:
                        print(pk.name, n[5:-4], "hits", r["hits"], "kv", len(r["kv"]), "origin frags",
                              len(r["origin_fragments"]), "fields", r["vertex_fields"], flush=True)
    print("bsp files scanned:", len(out))
    (ROOT / "build/relight-probe/leaks.json").write_text(json.dumps(out, indent=1))
