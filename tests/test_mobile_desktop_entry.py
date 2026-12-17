from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class MobileDesktopEntryTests(unittest.TestCase):
    def test_mobile_control_is_between_status_and_library_buttons_in_top_toolbar(self):
        index = (ROOT / "webui" / "static" / "index.html").read_text(encoding="utf-8")
        app = (ROOT / "webui" / "static" / "app.js").read_text(encoding="utf-8")
        header = index.split("</header>", 1)[0]
        self.assertIn('<button class="ibtn" id="bMobile" title="手机控制" aria-label="手机控制"></button>', header)
        self.assertLess(header.index('id="status"'), header.index('id="bMobile"'))
        self.assertLess(header.index('id="bMobile"'), header.index('id="bLib"'))
        self.assertNotIn("mobile-access", app)
        self.assertIn("$('#bMobile').innerHTML = ic('smartphone'); $('#bMobile').onclick = openMobileAccess;", app)

    def test_phone_icon_is_defined(self):
        app = (ROOT / "webui" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("smartphone:", app)
        self.assertIn("<rect x=\"5\" y=\"2\" width=\"14\" height=\"20\"", app)


if __name__ == "__main__":
    unittest.main()
