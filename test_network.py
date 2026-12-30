import errno
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, mock
import infuse_title as app


class NetworkTest(TestCase):
    def test_return_and_failure(self):
        args = SimpleNamespace(fields=False, set_title=None, title='解説',
                               track=1, list=False, preview=False)
        pack = app.pack
        handler = pack(b'hdlr', bytes(8) + b'soun' + bytes(12))
        data = pack(b'moov', pack(b'trak', pack(b'mdia', handler))) + pack(b'mdat', b'media')
        with TemporaryDirectory() as root, mock.patch.object(app.time, 'sleep'), \
                mock.patch.object(app, 'network_mount', return_value=('share','nas')):
            parent = Path(root)
            source = parent / 'test.mp4'
            source.write_bytes(data)
            dest = app.output_path(source, False)
            real = app.checksum
            error = OSError(errno.EBADF, 'disconnect')
            with mock.patch.object(app, 'checksum', side_effect=[error, b'bad', error]), \
                    mock.patch.object(app.tempfile, 'mkdtemp', return_value=str(parent / 'local')):
                (parent / 'local').mkdir()
                with self.assertRaisesRegex(ValueError, 'Macの一時保存先'):
                    app.process_file(source, args)
            self.assertFalse(dest.exists())
            saved = (parent / 'local' / dest.name).read_bytes()
            self.assertIn('解説'.encode(), saved)
            with mock.patch.object(app, 'checksum', side_effect=[error, real(parent / 'local' / dest.name)]):
                self.assertEqual(app.process_file(source, args), '保存')
            self.assertEqual(dest.read_bytes(), saved)
            self.assertEqual(source.read_bytes(), data)
