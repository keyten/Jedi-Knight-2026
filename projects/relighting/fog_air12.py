"""AIR12. Complete AIR11 with validated 27K8 data and remaining world shafts."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from .fog_coverage_pack import (records, read_geometry, brush_zone, connected_brushes,
                                hull_corners, dot, patch_zone, DUST)

COLORS = {'tan_gradient': [1, .76, .46], 'blue_gradient': [.36, .68, 1],
          'neonblue_gradient': [.22, .55, 1], 'nightbeam': [.52, .72, 1]}
EXTRA = ('hoth2', 'vjun1', 'vjun2', 'vjun3', 't1_fatal', 't3_bounty')


def extend(doc, bsp):
    name = doc['map']
    assert sha256(bsp).hexdigest() == doc['bspSha256']
    groups = doc['BspShaftGroups']
    used = {i for g in groups for i in g['surfaces']}
    materials, brushes = read_geometry(bsp)
    additions = []
    buckets = defaultdict(list)
    for sides, planes in brushes:
        ids = {i for _, _, i in sides if materials.get(i) == DUST}
        if not ids or ids <= used:
            continue
        assert ids.isdisjoint(used)
        original = [planes[p] for p, _, _ in sides]
        # Axial bounds are first. Drop only bevels redundant to BSP precision.
        design = [p for j,p in enumerate(original) if j < 6 or sides[j][2] in ids]
        if name == 'vjun1' and ids <= set(range(13366,13383)):
            # The four tilted fixtures have three independent pairs of opposing
            # faces. Start with that closed box, then restore any clipping caps.
            design = original[6:12]
            assert all(dot(design[a][:3], design[b][:3]) < -.99999
                       for a, b in ((0,2), (1,3), (4,5)))
            assert all(j in range(6,12) for j,side in enumerate(sides) if side[2] in ids)
        while len(design) < 12:
            corners = hull_corners(design)
            error, plane = max((dot(p, q)-p[3], p) for q in corners for p in original)
            if error <= .05 or plane in design:
                break
            design.append(plane)
        if len(design) > 12 or any(dot(p, q) > p[3] + .05 for q in hull_corners(design) for p in original):
            print(name, 'retain stock', sorted(ids))
            continue
        zone = brush_zone(ids, design)
        if name == 't1_fatal':
            zone.update(profile='coldbeam', EmissiveDensity=.00017)
        elif min(zone['Size']) < 8:
            zone.update(EmissiveDensity=.00032)
        buckets[DUST].append((ids, zone))
    for mat, items in buckets.items():
        for component in connected_brushes(items):
            ids = sorted({i for surfaces, _ in component for i in surfaces})
            gid = f'fill-{ids[0]}'
            groups.append(dict(id=gid, material=mat, surfaces=ids))
            for k, (_, z) in enumerate(component):
                additions.append(dict(z, id=f'{gid}-{k}', shaftGroup=gid))
    shaders = [s.split(bytes(1))[0].decode('ascii') for s, *_ in records(bsp, 1, '<64sii')]
    faces = records(bsp, 13, '<23i12f2i')
    points = records(bsp, 10, '<3f68x')
    world = records(bsp, 7, '<6f4i')[0]
    for i in range(world[6], world[6]+world[7]):
        face = faces[i]
        mat = shaders[face[0]]
        profile = mat.split('/')[-1]
        if i in used or face[2] != 2 or mat not in [DUST, *('textures/common/'+s for s in COLORS)]:
            continue
        controls = points[face[3]:face[3]+face[4]]
        if face[-2:] != (9, 3) or len(controls) != 27 or any(
                sum((a-b)**2 for a,b in zip(controls[j], controls[j+8])) > .125**2 for j in (0,9,18)):
            print(name, 'open', i)
            continue
        if not any(p['id'] == profile for p in doc['profiles']):
            doc['profiles'].append(dict(id=profile, Opaque=0, Noise=0, Softness=.46,
                                        Emissive=COLORS.get(profile, [1,.87,.68]), EmissiveDensity=.00038))
        z = patch_zone(i, controls, profile)
        # A long path through a cylinder otherwise obscures its aperture.
        z['EmissiveDensity'] = min(.00048, .042/max(z['Size']))
        groups.append(dict(id=z['shaftGroup'], material=mat, surfaceType='grid', surfaces=[i]))
        additions.append(z)
    doc['zones'].extend(additions)
    return additions


def grade_patches(doc):
    # FroxelShaftWeight uses 0 at the bright mouth. 27K8 generated 1
    # at the smaller ring. Correct only its quadratic tubes, never BSP brushes.
    grids = {g['id'] for g in doc.get('BspShaftGroups', []) if g.get('surfaceType') == 'grid'}
    for z in doc['zones']:
        if z.get('shaftGroup') not in grids:
            continue
        shaft = z['Shaft']
        x, y, a, b = shaft['gradient']
        shaft['gradient'] = [-x, -y, -a, 1-b]
        if doc['map'] == 'vjun1':
            if z['profile'] == 'neonblue_gradient':
                z.update(Emissive=[.23,.36,1], EmissiveDensity=.0068)
            elif z['profile'] == 'blue_gradient':
                z.update(Emissive=[.32,.76,1], EmissiveDensity=.0026)
            elif z['profile'] == 'tan_gradient':
                z.update(EmissiveDensity=.00145)
        elif doc['map'] == 't3_bounty' and z['id'] == 'patch-566':
            z.update(Emissive=[.21,.28,1], EmissiveDensity=.0048)
        elif doc['map'] == 't3_bounty' and z['profile'] == 'upper-bluegrad':
            z.update(Emissive=[.29,.78,1], EmissiveDensity=.009)


def build(out, stock, base, overlay, fixtures):
    with ZipFile(base) as old, ZipFile(overlay) as checked, ZipFile(stock) as assets, ZipFile(out, 'w') as pack:
        assert sha256(Path(base).read_bytes()).hexdigest() == '586d039847b8c82026f032372cf57f1b62ecf7579c3e6b4da4bf27a8a9470dd3'
        assert sha256(Path(overlay).read_bytes()).hexdigest() == '496051bf902573299d589f7765549c0df713b37239922dbfaaa95d5ba8573713'
        assert set(checked.namelist()) <= set(old.namelist())
        for path in sorted(old.namelist()):
            doc = json.loads((checked if path in checked.namelist() else old).read(path))
            m = doc['map']
            if m in EXTRA:
                extend(doc, assets.read('maps/'+m+'.bsp'))
            if path in checked.namelist():
                grade_patches(doc)
            groups = doc.get('BspShaftGroups', [])
            ids = [i for g in groups for i in g['surfaces']]
            assert len(set(ids)) == len(ids)
            assert len({z['id'] for z in doc['zones']}) == len(doc['zones']) <= 256
            assert {g['id'] for g in groups} == {z['shaftGroup'] for z in doc['zones'] if 'shaftGroup' in z}
            data = json.dumps(doc, separators=(',',':'), allow_nan=False)+'\n'
            pack.writestr(ZipInfo(path), data, compress_type=ZIP_DEFLATED)
        file = Path(fixtures) / 't1_rail.json'
        data = file.read_text(encoding='utf8').replace('\n', '\r\n').encode()
        fixture_doc = json.loads(data)
        assert fixture_doc['map'] == 't1_rail'
        assert fixture_doc['bspSha256'] == sha256(assets.read('maps/t1_rail.bsp')).hexdigest()
        assert len({item['id'] for item in fixture_doc['fixtures']}) == len(fixture_doc['fixtures']) == 39
        pack.writestr(ZipInfo('lighting/fixture-beams/'+file.name), data, compress_type=ZIP_DEFLATED)


if __name__ == '__main__':
    from tempfile import TemporaryDirectory
    from .fog_coverage_pack import build as make_overlay
    stock = 'build/campaign19/sp/install/base/assets0.pk3'
    base = 'build/air11/air-27z-v10.pk3'
    folder = Path('build/air12')
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as temp:
        overlay = Path(temp) / 'overlay.pk3'
        make_overlay(stock, base, overlay, 'all')
        candidate = Path(temp) / 'air-27z-v11.pk3'
        build(candidate, stock, base, overlay, Path(__file__).parent / 'lightscene/fixtures12')
        candidate.replace(folder / candidate.name)
