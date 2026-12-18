import unittest
import hashlib
import json
import tempfile
from pathlib import Path
from .proxy_roles import annotated,compile_scene,export,tag_package

class Roles(unittest.TestCase):
    def test_one_file_for_all_consumers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'maps').mkdir()
            name='test.lightscene.json'
            scene={'map':'test','sources':[
                {'id':'a','channels':{'specular':False}},
                {'id':'b','future':{'v':42},'channels':{'specular':True}}]}
            raw=json.dumps(scene).encode()
            (root/'maps'/name).write_bytes(raw)
            (root/'manifest.json').write_text(json.dumps({'test':{'sha256':hashlib.sha256(raw).hexdigest()}}))
            roles={'test':{'a':{'bounceProxy':True},'b':{'transmissionProxy':True}}}
            tag_package(root,roles)
            tagged=(root/'maps'/name).read_bytes()
            self.assertTrue(json.loads(tagged)['sources'][0]['bounceProxy'])
            export(root,root/'copy',False)
            self.assertEqual((root/'copy/maps'/name).read_bytes(),tagged)
            export(root,root/'gi',True)
            self.assertEqual(json.loads((root/'gi/maps'/name).read_bytes())['sources'],
                             [dict(scene['sources'][1],transmissionProxy=True)])

    def test_roles(self):
        src={'map':'test','sources':[{'id':k} for k in 'abcd']}
        annotated(src,{'a':{'bounceProxy':True},'b':{'transmissionProxy':True},
                       'c':{'environmentFill':True}})
        self.assertEqual(compile_scene(src,True)['sources'],[{'id':'b','transmissionProxy':True},{'id':'c','environmentFill':True},{'id':'d'}])

    def test_reject_stale(self):
        with self.assertRaises(ValueError):
            annotated({'map':'test','sources':[]},{'missing':{'bounceProxy':True}})

    def test_reject_conflicts(self):
        for flags in [{'bounceProxy':'false'},{'bounceProxy':True,'transmissionProxy':True}]:
            with self.assertRaises(ValueError):
                compile_scene({'sources':[dict(id='a',**flags)]},True)

    def test_untagged_survives(self):
        src={'sources':[{'id':'return-not-a-proxy','channels':{'specular':False}}]}
        self.assertEqual(len(compile_scene(src,True)['sources']),1)
