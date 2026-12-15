import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import build_update
import make_release


class MobilePackagingTests(unittest.TestCase):
    def test_release_requires_bundled_python_runtime(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaisesRegex(FileNotFoundError, "python\\\\python.exe"):
                make_release.require_bundled_python(root)
            runtime = root / "python"
            runtime.mkdir()
            executable = runtime / "python.exe"
            executable.write_bytes(b"test-runtime")
            self.assertEqual(make_release.require_bundled_python(root), executable)

    def test_mobile_assets_are_in_signed_update_allowlist(self):
        self.assertTrue(build_update.allowed("webui/mobile/index.html"))
        self.assertTrue(build_update.allowed("webui/mobile/app.js"))
        self.assertTrue(build_update.allowed("webui/mobile/style.css"))
        self.assertTrue(build_update.allowed("webui/start_mobile_studio.ps1"))
        self.assertTrue(build_update.allowed("webui/mobile_server.py"))

    def test_full_release_copies_mobile_page_and_launcher(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder) / "webui"
            make_release.copy_mobile_assets(ROOT / "webui", destination)
            self.assertTrue((destination / "start_mobile_studio.ps1").is_file())
            self.assertTrue((destination / "mobile_server.py").is_file())
            self.assertTrue((destination / "mobile" / "index.html").is_file())
            self.assertTrue((destination / "mobile" / "app.js").is_file())
            self.assertTrue((destination / "mobile" / "style.css").is_file())
            self.assertTrue((destination / "mobile" / "manifest.webmanifest").is_file())
            self.assertTrue((destination / "mobile" / "sw.js").is_file())
            self.assertTrue((destination / "mobile" / "icon.svg").is_file())

    def test_packaged_readme_describes_lan_http_only_setup(self):
        readme = make_release.README
        self.assertIn("局域网 IPv4", readme)
        self.assertIn("只提供 HTTP", readme)
        self.assertIn("反向代理终止 TLS", readme)
        self.assertNotIn("WireGuard", readme)
        self.assertNotIn("以管理员身份", readme)
        self.assertNotIn("TLS 证书和私钥", readme)

    def test_repository_readme_has_no_obsolete_vpn_or_certificate_setup(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("局域网 IPv4", readme)
        self.assertIn("只提供 HTTP", readme)
        self.assertIn("反向代理终止 TLS", readme)
        self.assertNotIn("WireGuard", readme)
        self.assertNotIn("以管理员身份", readme)
        self.assertNotIn("PEM 证书", readme)

    def test_launcher_is_network_product_agnostic(self):
        launcher = (ROOT / "webui" / "start_mobile_studio.ps1").read_text(encoding="utf-8").lower()
        self.assertIn("get-nettcpconnection -localport 8788 -state listen", launcher)
        self.assertIn("read-host \"请输入本机 ipv4 地址\"", launcher)
        self.assertNotIn("new-netfirewallrule", launcher)
        self.assertNotIn("remove-netfirewallrule", launcher)
        self.assertNotIn("wireguard", launcher)
        self.assertNotIn("wg easy", launcher)
        self.assertNotIn("remoteaddress", launcher)
        self.assertNotIn("windowsprincipal", launcher)
        self.assertNotIn("administrator", launcher)
        self.assertNotIn("tls-cert", launcher)
        self.assertNotIn("tls-key", launcher)
        self.assertNotIn("https://", launcher)

    def test_mobile_allowlist_does_not_open_arbitrary_webui_files(self):
        self.assertFalse(build_update.allowed("webui/private.env"))
        self.assertFalse(build_update.allowed("webui/mobile/secret.log"))


if __name__ == "__main__":
    unittest.main()
