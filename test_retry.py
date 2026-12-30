import errno
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import infuse_title as app


class RetryTest(unittest.TestCase):
    def test_disconnect(self):
        args = SimpleNamespace(fields=False, set_title=None, title='本編',
                               track=1, list=False, preview=False)
        pack = app.pack
        handler = pack(b'hdlr', bytes(8) + b'soun' + bytes(12))
        data = pack(b'moov', pack(b'trak', pack(b'mdia', handler))) + pack(b'mdat', b'media')
        with tempfile.TemporaryDirectory() as root, patch.object(app.time, 'sleep') as sleep:
            path = Path(root) / 'sample.mp4'
            path.write_bytes(data)
            out = path.with_suffix('.infuse.mp4')
            failure = OSError(errno.EBADF, 'Bad file descriptor')
            with patch.object(app.os, 'fsync', side_effect=failure):
                with self.assertRaises(OSError):
                    app.process_file(path, args)
            self.assertEqual(sleep.call_count, 2)
            self.assertEqual(list(path.parent.iterdir()), [path])
            with patch.object(app.os, 'fsync', side_effect=[failure, None]):
                self.assertEqual(app.process_file(path, args), '保存')
            self.assertEqual(path.read_bytes(), data)
            self.assertTrue(out.read_bytes().endswith(b'media'))
            self.assertIn('本編'.encode(), out.read_bytes())
            self.assertEqual(app.process_file(path, args), '出力済み')
            self.assertFalse(list(path.parent.glob('*.part')))
