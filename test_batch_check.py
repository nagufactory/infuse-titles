from pathlib import Path
import unittest
from unittest.mock import patch
import infuse_title as app

class BatchCheckTest(unittest.TestCase):
    def test_batch_mismatch(self):
        paths = [Path('1.mp4'), Path('2.mp4')]
        ref = [('aac', 2, 'jpn'), ('aac', 6, 'eng')]
        for other, reason in [(ref, ''), (ref[:1], '音声1本'),
                              ([('ac3', 2, 'jpn'), ref[1]], 'コーデック'),
                              (ref[::-1], 'チャンネル数'),
                              ([('aac', 2, 'eng'), ref[1]], '言語'),
                              ([], '確認できません')]:
            with self.subTest(other=other), patch.object(app, 'audio_signature', side_effect=[ref,other]):
                warning = app.batch_warning(paths)
                if reason:
                    self.assertIn(reason,warning)
                    self.assertIn('2.mp4',warning)
                else:
                    self.assertEqual(warning,'')
