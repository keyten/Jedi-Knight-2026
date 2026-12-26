"""AIR12 regression checks for the direction and scope of the artistic pass."""
import unittest

from .fog_air12 import grade_patches


class TestPatchGrade(unittest.TestCase):
    def test_aperture_is_bright_and_brush_is_unchanged(self):
        # The renderer maps gradient zero to full power. Here z=5 is the lens.
        gradient = [0, 0, .25, -.25]
        patch = dict(id='patch-1', shaftGroup='a', Shaft=dict(gradient=gradient))
        brush = dict(id='shaft-2', shaftGroup='b', Shaft=dict(gradient=gradient))
        doc = dict(map='hoth2', zones=[brush, patch, {}],
                   BspShaftGroups=[dict(id='a', surfaceType='grid'), dict(id='b')])
        grade_patches(doc)
        self.assertEqual(brush['Shaft']['gradient'], [0, 0, .25, -.25])
        _, _, scale, offset = patch['Shaft']['gradient']
        self.assertEqual(5 * scale + offset, 0)
        self.assertEqual(scale + offset, 1)

    def test_scripted_light_and_projector_have_separate_settings(self):
        zones = [dict(id=name, shaftGroup=name, profile=profile,
                      Shaft=dict(gradient=[0,0,1,0]))
                 for name, profile in [('patch-566','nightbeam'),
                                       ('model-patch-18278','upper-bluegrad')]]
        doc = dict(map='t3_bounty', zones=zones,
                   BspShaftGroups=[dict(id=z['id'], surfaceType='grid') for z in zones])
        grade_patches(doc)
        self.assertGreater(zones[0]['Emissive'][2], zones[0]['Emissive'][1])
        self.assertGreater(zones[1]['EmissiveDensity'], zones[0]['EmissiveDensity'])
