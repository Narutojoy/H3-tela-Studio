import sys
import unittest
from pathlib import PureWindowsPath

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "webui"))
from model_paths import compatibility_link_path


class MultiRootCompatibilityLinkTests(unittest.TestCase):
    def setUp(self):
        self.roots = [PureWindowsPath(r"C:\\Comfy\\models"),
                      PureWindowsPath(r"E:\\Comfy\\models")]
        self.source = PureWindowsPath(r"E:\\Comfy\\models\\vae\\custom_video_vae.safetensors")

    def test_new_engine_places_cross_drive_compatibility_link_beside_source(self):
        result = compatibility_link_path(self.source, self.roots, "vae",
                                          "minimax_h3_video_vae_int8_convrot.safetensors", True)
        self.assertEqual(PureWindowsPath(str(result)), self.roots[1] / "vae" / "minimax_h3_video_vae_int8_convrot.safetensors")
        self.assertEqual(PureWindowsPath(str(result)).drive, "E:")

    def test_legacy_engine_keeps_primary_root_and_rejects_cross_drive_link(self):
        result = compatibility_link_path(self.source, self.roots, "vae",
                                          "minimax_h3_video_vae_int8_convrot.safetensors", False)
        self.assertEqual(PureWindowsPath(str(result)), self.roots[0] / "vae" / "minimax_h3_video_vae_int8_convrot.safetensors")
        self.assertEqual(PureWindowsPath(str(result)).drive, "C:")

    def test_same_drive_source_keeps_primary_root(self):
        source = PureWindowsPath(r"C:\\Comfy\\models\\vae\\custom_video_vae.safetensors")
        result = compatibility_link_path(source, self.roots, "vae", "standard.safetensors", True)
        self.assertEqual(PureWindowsPath(str(result)), self.roots[0] / "vae" / "standard.safetensors")


if __name__ == "__main__":
    unittest.main()
