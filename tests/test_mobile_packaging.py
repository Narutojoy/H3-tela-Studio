import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import build_update


class MobilePackagingTests(unittest.TestCase):
    def test_mobile_assets_are_in_signed_update_allowlist(self):
        self.assertTrue(build_update.allowed("webui/mobile/index.html"))
        self.assertTrue(build_update.allowed("webui/mobile/app.js"))
        self.assertTrue(build_update.allowed("webui/mobile/style.css"))
        self.assertTrue(build_update.allowed("webui/start_mobile_studio.ps1"))

    def test_mobile_allowlist_does_not_open_arbitrary_webui_files(self):
        self.assertFalse(build_update.allowed("webui/private.env"))
        self.assertFalse(build_update.allowed("webui/mobile/secret.log"))


if __name__ == "__main__":
    unittest.main()
