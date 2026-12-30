import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).with_name("infuse_title.py").resolve()

class TitleTest(unittest.TestCase):
    def test_batch(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            src = root / "日本語 sample.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "anullsrc=r=48000:cl=stereo:d=0.2", "-map", "0:a", "-map", "0:a",
                            "-c:a", "aac", "-metadata:s:a:0", "title=Stereo",
                            "-metadata:s:a:1", "title=副音声", "-movflags", "+faststart", src], check=True)
            other = root / "second.mp4"
            original = src.read_bytes()
            other.write_bytes(original)
            cmd = [sys.executable, CLI, "--summary", "--set-title=本編", "--set-title=解説", src, other]
            subprocess.run(cmd + ["--preview"], check=True)
            self.assertEqual(len(list(root.glob("*.infuse.mp4"))), 0)
            subprocess.run(cmd, check=True)
            for path in (src, other):
                self.assertEqual(path.read_bytes(), original)
                output = path.with_suffix(".infuse.mp4")
                tags = subprocess.check_output(["ffprobe", "-v", "error", "-of", "json",
                        "-show_entries", "stream_tags=title", output])
                self.assertEqual([a["tags"]["title"] for a in json.loads(tags)["streams"]], ["本編","解説"])
                self.assertEqual(original.split(b"mdat",1)[1], output.read_bytes().split(b"mdat",1)[1])

if __name__ == "__main__":
    unittest.main()
