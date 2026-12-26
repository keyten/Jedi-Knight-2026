"""python -m unittest projects.relighting.test_spot_cookies

Set OPENJK_COOKIE_BASE to a campaign base directory for the package test.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

import numpy as np
from PIL import Image

from .spot_cookies import cookie_up, generate, masks


class SpotCookies(unittest.TestCase):
    def test_transmission_and_orientation(self):
        patterns = masks()
        self.assertEqual(len(patterns), 8)
        for name, mask in patterns.items():
            with self.subTest(name=name):
                self.assertEqual(mask.shape, (256, 256))
                self.assertTrue(np.all((0 <= mask) & (mask <= 1)))
                self.assertGreater(mask[128, 128], .98)
                self.assertLess(mask.min(), .8)
                np.testing.assert_allclose(mask, mask[:, ::-1])
                if name in ('hood', 'wall'):
                    # CookieUV projects +up to smaller V. A hood shades the
                    # top of the beam, preserving the pool on the ground.
                    self.assertLess(mask[48, 128], mask[207, 128] - .3)
                else:
                    np.testing.assert_allclose(mask, mask[::-1, :])

    def test_frame(self):
        for d in ([0., 0., 1.], [0., 0., -1.], [0., 0.0001, -1.],
                  [.64, 0., -.77], [-.66, -.66, -.34], [1., 0., 0.]):
            up = cookie_up(d)
            self.assertAlmostEqual(np.linalg.norm(up), 1., places=6)
            self.assertAlmostEqual(np.dot(d, up), 0., places=6)
            self.assertGreater(up[1] if abs(d[2]) == 1 else up[2], 0.)

    def test_installed_campaign(self):
        base = Path(os.environ.get('OPENJK_COOKIE_BASE', '../OpenJK/build-rend2/base'))
        source = base / 'improv_20_lightscene.pk3'
        if not source.exists() and 'OPENJK_COOKIE_BASE' not in os.environ:
            self.skipTest('Provide OPENJK_COOKIE_BASE for campaign data')
        expected = dict(academy6=12, hoth2=8, hoth3=14, t3_bounty=14,
                        t3_stamp=52, taspir1=12, vjun1=3, vjun3=4)
        package = 'improv_21_spot_masks.pk3'
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / 'a', Path(tmp) / 'b'
            report = generate(base, a)
            self.assertEqual(report, generate(base, b))
            self.assertEqual(len(report['maps']), 34)
            self.assertEqual(report['spotFx'], [])
            self.assertFalse((a / 'zz_improv_cookies01_preview.pk3').exists())
            self.assertEqual(report['maps']['t3_stamp']['layers'], 3)
            for output in (package, 'audit.json'):
                self.assertEqual((a / output).read_bytes(), (b / output).read_bytes(), output)
            with ZipFile(a / package) as pk, ZipFile(source) as original:
                self.assertIsNone(pk.testzip())
                used = set()
                found = {}
                for n in original.namelist():
                    if not n.endswith('.lightscene.json'):
                        continue
                    raw = original.read(n)
                    scene = json.loads(raw)
                    m = scene['map']
                    spots = {s['id']: s['emitter'] for s in scene['sources']
                             if s['emitter']['kind'] == 'spot'}
                    if not spots:
                        continue
                    found[m] = len(spots)
                    name = f'lighting/spot-masks/{m}.json'
                    used.add(name)
                    doc = json.loads(pk.read(name))
                    self.assertEqual(doc['version'], 1)
                    self.assertEqual(doc['map'], m)
                    self.assertEqual(doc['sceneSha256'], hashlib.sha256(raw).hexdigest())
                    self.assertEqual(set(doc['bindings']), set(spots))
                    for id_, binding in doc['bindings'].items():
                        self.assertEqual(binding['mode'], 'mask')
                        up = binding['up']
                        self.assertAlmostEqual(np.linalg.norm(up), 1., places=6)
                        self.assertAlmostEqual(np.dot(up, spots[id_]['direction']), 0., places=6)
                        used.add(binding['path'])
                self.assertEqual(found, expected)
                for k, mask in masks().items():
                    path = f'lighting/cookies/{k}.png'
                    self.assertIn(path, used)
                    with Image.open(io.BytesIO(pk.read(path))) as img:
                        self.assertEqual(img.mode, 'RGB')
                        np.testing.assert_array_equal(np.asarray(img)[:, :, 0],
                                                      np.rint(mask * 255).astype('uint8'))
                # Exact file set ensures this package cannot replace scenes or SH.
                self.assertCountEqual(pk.namelist(), used)


if __name__ == '__main__':
    unittest.main()
