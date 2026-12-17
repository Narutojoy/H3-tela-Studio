import copy
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "webui"))
import server


class MultiModelPathTests(unittest.TestCase):
    def setUp(self):
        self.settings = copy.deepcopy(server.SETTINGS)

    def tearDown(self):
        server.SETTINGS.clear()
        server.SETTINGS.update(self.settings)

    def test_roots_are_ordered_deduplicated_and_legacy_compatible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root_a = Path(tmp) / "C" / "models"
            root_b = Path(tmp) / "E" / "models"
            root_a.mkdir(parents=True)
            root_b.mkdir(parents=True)

            server.SETTINGS["model_dirs"] = [str(root_a), str(root_b), str(root_a)]
            server.SETTINGS["models_dir"] = str(root_a)
            self.assertEqual(server.model_roots(), [root_a, root_b])

            server.SETTINGS["model_dirs"] = []
            server.SETTINGS["models_dir"] = str(root_b)
            self.assertEqual(server.model_roots(), [root_b])

    def test_scan_finds_models_in_each_root_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root_a = Path(tmp) / "C" / "models"
            root_b = Path(tmp) / "E" / "models"
            files = [
                root_a / "diffusion_models" / "minimax_h3_a.safetensors",
                root_b / "diffusion_models" / "minimax_h3_b.safetensors",
                root_a / "loras" / "minimax_h3_a.safetensors",
                root_b / "loras" / "minimax_h3_b.safetensors",
                root_a / "latent_upscale_models" / "latent_upscaler.safetensors",
                root_b / "latent_upscale_models" / "latent_upscaler.safetensors",
            ]
            for file in files:
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(b"")

            server.SETTINGS["model_dirs"] = [str(root_a), str(root_b)]
            server.SETTINGS["models_dir"] = str(root_a)
            result = server.scan_models()

            self.assertEqual({Path(x["path"]).parent.parent for x in result["checkpoints"]}, {root_a, root_b})
            self.assertEqual({Path(x["file"]).parent for x in result["loras"]}, {root_a / "loras", root_b / "loras"})
            self.assertEqual({x["source"] for x in result["checkpoints"]}, {str(root_a), str(root_b)})
            self.assertEqual(
                Path(server.extra_path("latent_upscale_models/latent_upscaler.safetensors")).resolve(),
                (root_a / "latent_upscale_models" / "latent_upscaler.safetensors").resolve(),
            )


if __name__ == "__main__":
    unittest.main()
