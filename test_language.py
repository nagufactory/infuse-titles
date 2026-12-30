import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest

CLI = Path(__file__).with_name('infuse_title.py').resolve()

def tags(path):
    return [s['tags'] for s in json.loads(sp.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'a', '-show_entries',
        'stream_tags', '-of', 'json', path]))['streams']]

class LanguageTest(unittest.TestCase):
    def test_language(self):
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / 'sample.mp4'
            sp.run(['ffmpeg','-v','error','-f','lavfi','-i','anullsrc=d=0.1',
                    '-map','0:a','-map','0:a','-metadata:s:a','language=eng',
                    '-movflags','+faststart',src], check=True)
            cmd = [sys.executable, CLI]
            sp.check_output(cmd + ['--track','2','--title','副音声',src])
            before = src.with_suffix('.infuse.mp4')
            for key in ('name', 'handler_name', 'title'):
                self.assertEqual(tags(before)[1][key], '副音声')
            self.assertEqual(tags(before)[0], tags(src)[0])
            sp.check_output(cmd + ['--track','2','--language','jpn',before])
            after = before.with_suffix('.infuse.mp4')
            expected = tags(before)
            expected[1]['language'] = 'jpn'
            self.assertEqual(tags(after), expected)
            self.assertEqual(tags(after)[1]['title'],'副音声')
            self.assertEqual(before.read_bytes().split(b'mdat',1)[1],after.read_bytes().split(b'mdat',1)[1])
            second = src.with_name('second.mp4')
            second.write_bytes(src.read_bytes())
            sp.check_output(cmd + ['--summary','--set-title=本編','--set-language=fin',
                                   '--set-title=', '--set-language=',src,second])
            for path in [src.with_suffix('.infuse-2.mp4'),second.with_suffix('.infuse.mp4')]:
                info = tags(path)
                self.assertEqual(info[0]['language'],'fin')
                for key in ('name', 'handler_name', 'title'):
                    self.assertEqual(info[0][key], '本編')
                self.assertEqual(info[1],tags(src)[1])
