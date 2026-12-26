"""Regression of unselected sources and named fixtures in the original rooms archives."""
from .rooms8_audit import AUDIT, BASE, MAPS, ROOT, bg, load, np, reflectance, samples, table
from .tube_surface import bind

WATCH = {"t3_rift": ["model-151-0"], "hoth3": ["store-9658", "store-9664"],
         "t2_rancor": ["fixture-17830", "fixture-17834", "fixture-17841"]}


def main():
    files = bg.bsp.archive_view()
    summary, details = [], []
    for name in MAPS:
        doc = load(name, ROOT)
        if bg.sha(bg.bsp.read_member(files, "maps/"+name+".bsp")) != doc["bspSha256"]:
            raise ValueError(name)
        w = bg.bsp.Bsp(name, files)
        g = bg.Geometry(w, reflectance())
        tubes = [s for s in doc["sources"] if s["emitter"]["kind"] == "tube"]
        possible = sum(bind(g, s) is not None for s in tubes)
        pool = np.load(AUDIT/(name+".npz"))["p"]
        p = pool[np.linspace(0, len(pool)-1, 32, dtype=int)]
        cookies = {}
        for s in doc["sources"]:
            if "cookie" in s["emitter"]:
                path = s["emitter"]["cookie"]["path"]
                raw = bg.bsp.read_member(files, path.lower())
                cookies[path] = np.asarray(bg.Image.open(bg.io.BytesIO(raw)).convert("RGB"))/255
        before = bg.bake(g, doc, cookies, p)
        # The migration is explicitly scoped to t1_fatal. Even there the
        # disabled originals in rooms8 must have no effect on the old archive.
        g.walls = {s["id"]: bind(g, s) for s in tubes
                   if name == "t1_fatal" and not s["channels"]["direct"] and bind(g, s)}
        after = bg.bake(g, doc, cookies, p)
        np.testing.assert_array_equal(before, after)
        summary.append(dict(map=name, tubes=len(tubes), geometry=possible, probes=len(p),
                            maxError=float(abs(before-after).max())))
        for key in WATCH.get(name, []):
            for folder in (BASE, ROOT):
                s = next(s for s in load(name, folder)["sources"] if s["id"] == key)
                q = samples(s["emitter"])
                d = bg.sphere(64)
                hit, t = g.trace(np.repeat(q, len(d), 0), np.tile(d, (len(q), 1)))
                ids = np.full(len(g.tri)+1, -1)
                for face, (a, b, _) in g.faces.items():
                    ids[a:b] = face
                near = ids[hit[t < 15]]
                face = int(np.bincount(near).argmax()) if len(near) else -1
                probes = pool[np.argsort(np.linalg.norm(pool-q.mean(0), axis=1))[:64]]
                isolated = dict(doc, sources=[s], environment=dict(directional=None, dome=None))
                v = bg.illuminate(g, isolated, {}, probes)
                details.append(dict(map=name, source=key, archive=folder.name, face=face,
                                    near=len(near), web26=int(sum(near == 26)),
                                    active=s["channels"]["direct"], lit=int(sum(v[:, 0, :].any(1)))))
        print(summary[-1], flush=True)
    table(ROOT.parent/"tube11"/"campaign.csv", summary)
    table(ROOT.parent/"tube11"/"watch.csv", details)


if __name__ == "__main__":
    main()
