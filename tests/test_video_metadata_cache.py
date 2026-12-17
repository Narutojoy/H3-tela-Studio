import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "webui"))
import server


class VideoMetadataCacheTests(unittest.TestCase):
    def test_duplicate_video_with_zero_cached_duration_is_reprobed(self):
        data = b"same-video-content"
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            existing = folder / "11.mp4"
            existing.write_bytes(data)
            stale = {
                "name": "11.mp4",
                "kind": "video",
                "path": str(existing),
                "meta": {"duration": 0, "audio": False},
                "sha": hashlib.sha256(data).hexdigest(),
                "origin": "upload",
            }
            refreshed = {
                **stale,
                "meta": {"duration": 76.0, "width": 720, "height": 1280, "fps": 30, "audio": True},
            }
            with patch.object(server, "INPUTS", folder), \
                 patch.object(server, "INDEX", {"11.mp4": stale}), \
                 patch.object(server, "register_input", return_value=refreshed) as register, \
                 patch.object(server, "save_index") as save:
                result = server.find_same_input(data, "video")
            register.assert_called_once_with(existing, "11.mp4", "video", origin="upload")
            save.assert_called_once()
            self.assertEqual(result["meta"]["duration"], 76.0)


if __name__ == "__main__":
    unittest.main()
