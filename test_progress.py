import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, mock
import infuse_title as app


class ProgressTests(TestCase):
    def test_phases_and_byte_counts(self):
        with TemporaryDirectory() as root, mock.patch.object(app, 'progress', app.Progress()) as ui, \
                mock.patch.object(app, 'network_mount', return_value=('share', 'test')):
            ui.folder = Path(root)
            ui.file = '2 / 3　テスト.mp4'
            snapshots = []
            advance = ui.advance
            def record(n):
                advance(n)
                snapshots.append(json.loads((ui.folder / 'state').read_text()))
            ui.advance = record
            handler = app.pack(b'hdlr', bytes(8) + b'soun' + bytes(12))
            src = ui.folder / 'test.mp4'
            src.write_bytes(app.pack(b'moov', app.pack(b'trak', app.pack(b'mdia', handler))) +
                            app.pack(b'mdat', bytes(2**21)))
            args = SimpleNamespace(fields=False, set_title=None, title='音声', track=1,
                                   list=False, preview=False)
            self.assertEqual(app.process_file(src, args), '保存')
            out = app.output_path(src, False)
            counts = {s['phase']:s['done'] for s in snapshots if s['total'] and s['done']==s['total']}
            self.assertEqual(counts['NASからMacにコピー中'], src.stat().st_size)
            for stage in ['タイトルと言語を編集中・Macに保存中', 'NASへ転送中', 'NASの保存内容を照合中']:
                self.assertEqual(counts[stage],out.stat().st_size)
            self.assertTrue(all(s['file']==ui.file and s['done']<=s['total'] for s in snapshots))

    def test_stop(self):
        with TemporaryDirectory() as root:
            ui = app.Progress()
            ui.folder = Path(root)
            ui.begin('転送', 100)
            (ui.folder / 'stop').touch()
            with self.assertRaises(SystemExit):
                ui.advance(100)

    def test_completed_phase_survives_next_tick(self):
        with TemporaryDirectory() as root:
            ui = app.Progress()
            ui.folder = Path(root)
            ui.begin('NASへ転送中', 100)
            ui.advance(99)
            self.assertFalse((ui.folder/'completed').exists())
            ui.advance(1)
            ui.begin('NASへの書き込みを確定中')
            end = json.loads((ui.folder/'completed').read_text())
            self.assertEqual((end['phase'],end['done'],end['total']),('NASへ転送中',100,100))
            self.assertFalse((ui.folder/'saved').exists())
            ui.saved()
            self.assertTrue((ui.folder/'saved').exists())
