from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class MobileDesktopEntryTests(unittest.TestCase):
    def test_mobile_control_is_in_bottom_action_bar_not_header(self):
        index = (ROOT / "webui" / "static" / "index.html").read_text(encoding="utf-8")
        app = (ROOT / "webui" / "static" / "app.js").read_text(encoding="utf-8")
        header = index.split("</header>", 1)[0]
        self.assertNotIn('id="bMobile"', header)
        self.assertIn('class="ibtn mobile-access" id="bMobile"', app)
        self.assertIn("if (b.id === 'bMobile') return openMobileAccess();", app)

    def test_phone_icon_is_defined_and_styled_for_bottom_bar(self):
        app = (ROOT / "webui" / "static" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "webui" / "static" / "style.css").read_text(encoding="utf-8")
        self.assertRegex(app, r"smartphone:\s*'<rect")
        self.assertIn("mobile-access svg.i", css)
        self.assertIn("title=\"手机控制\"", app)


if __name__ == "__main__":
    unittest.main()
