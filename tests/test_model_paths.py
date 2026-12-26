import sys
import unittest
from pathlib import Path, PureWindowsPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "webui"))
from model_paths import compatibility_link_path


class CompatibilityLinkPathTests(unittest.TestCase):
    def test_multi_root_uses_source_volume(self):
        result = compatibility_link_path(
            r"E:\models\text_encoders\custom.safetensors",
            [r"C:\Comfy\models", r"E:\models", r"F:\models"],
            "text_encoders",
            "qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
            supports_multiple_roots=True,
        )
        self.assertEqual(
            PureWindowsPath(str(result)),
            PureWindowsPath(r"E:\models\text_encoders\qwen3vl_32b_minimax_h3_int8_convrot.safetensors"),
        )

    def test_legacy_engine_keeps_primary_root(self):
        result = compatibility_link_path(
            r"E:\models\vae\custom.safetensors",
            [r"C:\Comfy\models", r"E:\models"],
            "vae",
            "minimax_h3_video_vae_int8_convrot.safetensors",
            supports_multiple_roots=False,
        )
        self.assertEqual(
            PureWindowsPath(str(result)),
            PureWindowsPath(r"C:\Comfy\models\vae\minimax_h3_video_vae_int8_convrot.safetensors"),
        )

    def test_unknown_source_falls_back_to_primary_root(self):
        result = compatibility_link_path(
            r"G:\external\custom.safetensors",
            [r"C:\Comfy\models", r"E:\models"],
            "vae",
            "minimax_h3_video_vae_int8_convrot.safetensors",
            supports_multiple_roots=True,
        )
        self.assertEqual(
            PureWindowsPath(str(result)),
            PureWindowsPath(r"C:\Comfy\models\vae\minimax_h3_video_vae_int8_convrot.safetensors"),
        )


if __name__ == "__main__":
    unittest.main()
