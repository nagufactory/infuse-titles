import io
import unittest
from pathlib import Path
from contextlib import redirect_stdout
from unittest.mock import patch
import infuse_title as app


class NamePreviewTest(unittest.TestCase):
    def test_original_name_and_missing_name(self):
        output = io.StringIO()
        tags = [{b'name': '副音声', app.TITLE: '変更後'}, {app.TITLE: 'タイトル'}]
        with patch.object(app, 'labels', side_effect=tags), \
                patch.object(app, 'audio_info', return_value=[]), redirect_stdout(output):
            app.show_fields(Path('第1話.mp4'), b'', [(1, 'AAA'), (2, 'BBB')], True)
        self.assertEqual(output.getvalue().splitlines(), [
            '第1話.mp4', '音声 1　副音声', '音声 2　（未設定）'])
