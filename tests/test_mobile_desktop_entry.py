from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class MobileDesktopEntryTests(unittest.TestCase):
    def test_mobile_control_is_in_bottom_action_bar_not_header(self):
        index = (ROOT / "webui" / "static" / "index.html").read_text(encoding="utf-8")
        app = (ROOT / "webui" / "static" / "app.js").read_text(encoding="utf-8")
        header = index.split("</header>", 1)[0]
        self.assertIn('id="bMobile"', header)
        self.assertIn("$('#bMobile').innerHTML = ic('smartphone'); $('#bMobile').onclick = openMobileAccess;", app)
        self.assertNotIn("if (b.id === 'bMobile')", app)

    def test_phone_icon_is_defined_and_styled_for_bottom_bar(self):
        app = (ROOT / "webui" / "static" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "webui" / "static" / "style.css").read_text(encoding="utf-8")
        self.assertRegex(app, r"smartphone:\s*'<rect")
        self.assertIn("#bMobile", css) if "#bMobile" in css else self.assertIn(".ibtn", css)
        self.assertIn("title=\"手机控制\"", app)


if __name__ == "__main__":
    unittest.main()
