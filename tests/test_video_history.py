import importlib
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT.parents[1]))
package = types.ModuleType('director_history_test')
package.__path__ = [str(ROOT)]
sys.modules[package.__name__] = package
storage = importlib.import_module(package.__name__+'.storage')
history = importlib.import_module(package.__name__+'.video_history')
runtime = importlib.import_module(package.__name__+'.runtime')


class ShotHistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT/'tests')
        self.addCleanup(tmp.cleanup)
        self.store = storage.Storage(Path(tmp.name)/'data')
        self.output = Path(tmp.name)/'output'
        self.output.mkdir()

    def video(self,version):
        import av
        path = self.output/('S7D-20261119-151000-shot001-'+str(version)+'.mp4')
        with av.open(str(path),'w') as output:
            stream = output.add_stream('libx264',rate=24)
            stream.width = stream.height = 32
            stream.pix_fmt = 'yuv420p'
            for frame in (av.VideoFrame(32,32,'yuv420p'),None):
                for packet in stream.encode(frame):
                    output.mux(packet)
        return path

    def test_repeated_fingerprint_remains_restorable_and_new_generation_takes_over(self):
        first, second, third = [self.video(i) for i in (1,2,3)]
        for path,version in ((first,'first'),(second,'second')):
            self.store.record_output('project','shot_001','same',str(path),1,post={'hd':False},base_version=version)
        choices = {info['version']:info for info,_ in history.versions(self.store,self.output,'project','shot_001')}
        self.assertTrue(choices[2]['active'])
        self.assertFalse(choices[1]['active'])
        restored=history.restore(self.store,self.output,'project','shot_001',choices[1]['id'])
        self.assertEqual((restored['width'],restored['fps']),(32,24))
        reopened=storage.Storage(self.store.root)
        self.assertEqual(reopened.latest_output('project','shot_001')['base_version'],'first')
        self.assertTrue(reopened.latest_output('project','shot_001')['restored'])
        reopened.record_output('project','shot_001','same',str(third),1)
        self.assertEqual(reopened.latest_output('project','shot_001')['path'],str(third))
        self.assertEqual(len(history.versions(reopened,self.output,'project','shot_001')),3)

    def test_versions_are_scoped_to_the_shot_and_removed_files_are_hidden(self):
        first,second=self.video(1),self.video(2)
        self.store.record_output('other','shot_001','other',str(first),1)
        self.assertEqual(history.versions(self.store,self.output,'project','shot_001'),[])
        self.store.record_output('project','shot_001','first',str(first),1)
        self.store.record_output('project','shot_002','second',str(second),1)
        entry,= [info for info,_ in history.versions(self.store,self.output,'project','shot_001')]
        self.assertEqual(entry['version'],1)
        with self.assertRaises(FileNotFoundError):
            history.restore(self.store,self.output,'project','shot_002',entry['id'])
        first.unlink()
        self.assertEqual(history.versions(self.store,self.output,'project','shot_001'),[])

    def test_restore_is_blocked_during_project_jobs_and_pins_exact_cache(self):
        first,second=self.video(1),self.video(2)
        for path,version in ((first,'first'),(second,'second')):
            self.store.record_output('project','shot_001',version,str(path),1,base_version=version)
            artifact=self.store.root/(version+'.safetensors')
            artifact.touch()
            with self.store.db('project') as db:
                db.execute("INSERT INTO stages VALUES ('project','shot_001','base',?,'same',?)",(version,artifact.name))
        entry=next(info for info,_ in history.versions(self.store,self.output,'project','shot_001') if info['version']==1)
        running=importlib.import_module(package.__name__+'.execution_state')
        with running.lease({'id':'project'}),self.assertRaisesRegex(ValueError,'任务'):
            history.restore(self.store,self.output,'project','shot_001',entry['id'])
        history.restore(self.store,self.output,'project','shot_001',entry['id'])
        plan={'id':'project','shots':[{'id':'shot_001'}]}
        with patch.object(runtime,'data_root',return_value=self.store.root),patch.object(runtime,'run_fingerprint',return_value='same'):
            cache=runtime.Star7DirectorBaseCache()
            self.assertEqual(cache.find(plan,'shot_001',{})[0]['version'],'second')
            self.assertEqual(cache.find_for_process(plan,'shot_001',{})[0]['version'],'first')
