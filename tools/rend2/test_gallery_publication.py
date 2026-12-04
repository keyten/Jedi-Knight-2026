"""Regression coverage for legacy media overriding reviewed captures."""
import ast
import unittest
from publish_feature_gallery import update_media_source


class GalleryPublicationTests(unittest.TestCase):
    def test_reviewed_capture_replaces_duplicate_multiline_legacy_entry(self):
        source = '''TITLE = "keep this"
MEDIA = {
    'effects/smoke': [{'src': 'reviewed-but-overridden.jpg'}],
    "effects/smoke": [
        {"src": "legacy.jpg"},
    ],
    "force/soar": [{"src": "unrelated.gif"}],
}
FOOTER = "keep this too"
'''
        result = update_media_source(source, {'effects/smoke': [{'src': 'latest.jpg'}]})
        assignment = next(node for node in ast.parse(result).body
                          if isinstance(node, ast.Assign) and node.targets[0].id == 'MEDIA')
        media = ast.literal_eval(assignment.value)
        self.assertEqual(media['effects/smoke'], [{'src': 'latest.jpg'}])
        self.assertEqual(media['force/soar'], [{'src': 'unrelated.gif'}])
        self.assertEqual(len(assignment.value.keys), len(media))
        self.assertTrue(result.startswith('TITLE = "keep this"\n'))
        self.assertTrue(result.endswith('FOOTER = "keep this too"\n'))


if __name__ == '__main__':
    unittest.main()
