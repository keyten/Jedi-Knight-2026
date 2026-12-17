"""Check authored FX package precedence with small synthetic archives."""

import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import build_authored_fx_pk3 as authored


def write_archive(path, entries):
    with ZipFile(path, 'w') as archive:
        for name, data in entries.items():
            archive.writestr(name, data)


class AuthoredPackageTests(unittest.TestCase):
    def test_rebuild_preserves_active_light_and_keeps_other_layers(self):
        fx = 'effects/test/example.efx'
        original = b'Particle\n{\n life 50\n}\n'
        upgraded = original + b'Light\n{\n life 200\n}\n'
        fill = authored.light(85, '1 0.5 0.25', 100, '0 0 0', fill=True)
        haze = authored.field('Haze', 30, 0.25, 200)
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            for index in range(4):
                write_archive(base / f'assets{index}.pk3', {fx: original} if index == 1 else {})
            write_archive(base / 'gg_upgrade.pk3', {fx: upgraded})
            destination = base / authored.DEFAULT_NAME
            write_archive(destination, {fx: b'previous generated pack'})
            with patch.object(authored, 'RECIPES', {'test/example': (fill, haze)}):
                self.assertEqual(authored.build(base, destination), 1)
                built = destination.read_bytes()
                authored.build(base, destination)
                self.assertEqual(destination.read_bytes(), built)
            with ZipFile(destination) as archive:
                self.assertEqual(archive.read(fx), upgraded + authored.APPEND_MARKER + haze.encode() + b'\n')

    def test_only_the_baked_flame_is_redirected(self):
        fixture = b'{\n"origin" "%d 0 0"\n"classname" "fx_runner"\n"fxFile" "env/small_fire"\n}\n'
        entities = (fixture % 10) + (fixture % 100)
        bsp = struct.pack('<4siii', b'RBSP', 1, 16, len(entities) + 1) + entities + b'\0'
        sources = {'schema': 'org.openjk.cycles-sources/1', 'metres_per_game_unit': 0.0254,
                   'sources': [{'position_metres': [0.26, 0, 0], 'source_role': 'flame_volume_proxy',
                                'direct_in_compatibility_bake': True}]}
        with tempfile.TemporaryDirectory() as temporary:
            package = Path(temporary) / 'baked.pk3'
            write_archive(package, {authored.KOR1_BSP: bsp, 'maps/kor1/lm_0000.hdr': b'HDR',
                                    'maps/kor1/lighting/sources.json': json.dumps(sources)})
            corpus = authored.Corpus([package])
            try:
                redirected = (fixture % 10).replace(b'env/small_fire', authored.KOR1_FIRE.encode())
                self.assertEqual(authored.kor1_baked_entities(corpus), redirected + (fixture % 100))
            finally:
                corpus.close()
