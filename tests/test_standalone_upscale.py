import ast
import unittest
from pathlib import Path


SERVER = Path(__file__).resolve().parents[1] / "webui" / "server.py"
SOURCE = SERVER.read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def function_node(name):
    return next(
        node for node in TREE.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    )


def class_method(class_name, method_name):
    cls = next(node for node in TREE.body if isinstance(node, ast.ClassDef) and node.name == class_name)
    return next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == method_name)


class StandaloneUpscaleTests(unittest.TestCase):
    def test_history_and_uploaded_video_jobs_are_marked_standalone(self):
        source = ast.get_source_segment(SOURCE, function_node("make_ups_job"))
        self.assertIn('"standalone_upscale": True', source)

    def test_standalone_cli_stops_serve_and_uses_render_without_h3_checkpoint(self):
        source = ast.get_source_segment(SOURCE, class_method("TelaServe", "render_upscale_cli"))
        self.assertIn("self.stop()", source)
        self.assertIn('"render"', source)
        self.assertIn('"--upscaler"', source)
        self.assertIn('"-i"', source)
        self.assertIn('"-o"', source)
        self.assertNotIn('"--checkpoint"', source)
        self.assertNotIn('"--prompt"', source)

    def test_uploaded_video_path_is_accepted_by_upscale_endpoint(self):
        source = ast.get_source_segment(SOURCE, class_method("Handler", "post_api_upscale"))
        self.assertIn('body.get("path")', source)
        self.assertIn("safe_file", source)
        self.assertIn("make_ups_job", source)


if __name__ == "__main__":
    unittest.main()
