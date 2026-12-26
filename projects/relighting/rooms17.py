"""Build shape variants independently of rooms16 (no game installation)."""
import json, math, sys
from .rooms17_views import BASE, OUT, FILTERS
from .shape_review16 import variant, LIB
from .rooms9 import publish

# Full opening angles and peak relative to the old on-axis intensity.
PROFILES = {
    "academy6": {"imperial/floorlight": (94, 1.18)},
    "t3_stamp": {"imperial/light": (112, 1.10)},
    "t2_rogue": {"roof_top/lamp_ground": (96, 1.22), "roof_top/lamp": (106, 1.12)},
    "t3_bounty": {"bounty/light_base": (100, 1.20), "bounty/light": (110, 1.12)},
}


def change(doc):
    m = doc['map']
    for s in doc['sources']:
        if not any(s['channels'].values()) or s.get('efx'): continue
        model = s['origin'].get('model','')
        family = model.removeprefix('models/map_objects/').removesuffix('.md3')
        if m=='t1_surprise' and family=='desert/cave_lamp':
            template = {}
            scale = math.pi/4
        elif family in PROFILES.get(m,{}):
            angle, scale = PROFILES[m][family]
            template = dict(LIB[model]['lights'][0], coneDegrees=angle)
        else:
            continue
        e = variant(s, template, doc['worldUnitsPerMeter'])['emitter']
        e['peakCandela'] *= scale
        s['emitter'] = e


def pilot():
    dest = OUT/'pilot/maps'
    dest.mkdir(parents=True,exist_ok=True)
    for m in FILTERS:
        path = m+'.lightscene.json'
        doc = json.loads((BASE/'maps'/path).read_bytes())
        change(doc)
        (dest/path).write_text(json.dumps(doc,sort_keys=True,separators=(',',':')),encoding='utf8')


if __name__=='__main__':
    if sys.argv[1:] == ['pilot']: pilot()
    elif not sys.argv[1:]:
        # Keep the wider wall spill in Rogue and panel highlights on Stamp.
        publish(BASE,OUT,{'t1_surprise','academy6','t3_bounty'},change,'rooms17')
    else:
        raise SystemExit("Expected no argument for release, or pilot")
