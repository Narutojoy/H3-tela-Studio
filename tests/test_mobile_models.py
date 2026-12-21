import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "webui"))
from mobile_server import mobile_checkpoint_id, upstream_headers
from types import SimpleNamespace


class MobileCheckpointIdTests(unittest.TestCase):
    def test_same_relative_name_on_different_drives_has_distinct_id(self):
        first = {"path": r"C:\Comfy\models\diffusion_models\minimax_h3_ref2va_pruned_int8.safetensors",
                 "rel": "minimax_h3_ref2va_pruned_int8.safetensors"}
        second = {"path": r"E:\models\diffusion_models\minimax_h3_ref2va_pruned_int8.safetensors",
                  "rel": "minimax_h3_ref2va_pruned_int8.safetensors"}
        self.assertNotEqual(mobile_checkpoint_id(first), mobile_checkpoint_id(second))

    def test_id_is_stable_for_same_path(self):
        model = {"path": r"F:\models\diffusion_models\minimax_h3_ref2va_pruned_int8.safetensors"}
        self.assertEqual(mobile_checkpoint_id(model), mobile_checkpoint_id(dict(model)))


class UpstreamAuthHeaderTests(unittest.TestCase):
    def test_passes_local_auth_cookie_when_password_is_configured(self):
        server = SimpleNamespace(upstream_auth="abc123")
        headers = upstream_headers(server, {"Accept": "application/json"})
        self.assertEqual(headers["Cookie"], "h3tela_auth=abc123")
        self.assertEqual(headers["Accept"], "application/json")

    def test_does_not_add_empty_auth_cookie(self):
        server = SimpleNamespace(upstream_auth="")
        headers = upstream_headers(server, {"Accept": "application/json"})
        self.assertNotIn("Cookie", headers)


if __name__ == "__main__":
    unittest.main()
