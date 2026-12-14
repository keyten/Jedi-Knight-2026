import argparse
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

parser = argparse.ArgumentParser(description='Build the compact rock silhouette add-on for stock Jedi Academy.')
parser.add_argument('output', type=Path, help='Path for zzzzz_rock_silhouette_compact.pk3')
out = parser.parse_args().output
out.parent.mkdir(parents=True, exist_ok=True)
contents = {
    'render/rock_models.txt': '''// Static natural rock models from the tested campaign locations
models/map_objects/desert/rock.md3
models/map_objects/desert/t_swall_50.md3
models/map_objects/desert/t_swall_new_50.md3
models/map_objects/vjun/vcurve.md3
models/map_objects/vjun/vrock.md3
models/map_objects/vjun/vrock2.md3
models/map_objects/vjun/vrock3.md3
models/map_objects/vjun/vrock_tall.md3
models/map_objects/yavin/rock_b.md3
''',
    'render/rock_geometry_compact.txt': '''// Natural ice and canyon aliases used in the stock BSPs
textures/hoth/ice_phong
textures/hoth/grey_snow_phong
textures/vjun/vj4vertexphong
''',
    'rock-compact.cfg': 'set r_rockGeometry 2\nset r_reliefMapping 0\nvid_restart\n',
}
with ZipFile(out, 'w') as pack:
    for path, data in contents.items():
        pack.writestr(ZipInfo(path), data.encode('ascii'), compress_type=ZIP_DEFLATED)
with ZipFile(out) as pack:
    assert pack.testzip() is None and set(pack.namelist()) == set(contents)
print(out)
