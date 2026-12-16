import io
import json
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "webui"))

import mobile_server


class MobileGatewayTests(unittest.TestCase):
    def test_gateway_is_http_only_and_leaves_tls_to_reverse_proxy(self):
        source = (ROOT / "webui" / "mobile_server.py").read_text(encoding="utf-8")
        self.assertNotIn("import ssl", source)
        self.assertNotIn("--tls-cert", source)
        self.assertNotIn("--tls-key", source)
        self.assertNotIn("MOBILE_STUDIO_TLS_CERT", source)
        self.assertNotIn("MOBILE_STUDIO_TLS_KEY", source)
        self.assertIn("反向代理终止 TLS", source)

    def test_pwa_manifest_and_service_worker_are_static_only(self):
        manifest_path = ROOT / "webui" / "mobile" / "manifest.webmanifest"
        worker_path = ROOT / "webui" / "mobile" / "sw.js"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        worker = worker_path.read_text(encoding="utf-8")
        self.assertEqual(manifest["start_url"], "/mobile/")
        self.assertEqual(manifest["scope"], "/mobile/")
        self.assertIn("/mobile/manifest.webmanifest", mobile_server.STATIC_FILES)
        self.assertIn("/mobile/ux-refine.js", mobile_server.STATIC_FILES)
        self.assertIn("/mobile/sw.js", mobile_server.STATIC_FILES)
        self.assertIn("/mobile/icon.svg", mobile_server.STATIC_FILES)
        self.assertIn('if (!STATIC_URLS.includes(url.pathname)) return;', worker)
        self.assertNotIn('"/m/api/', worker)
        self.assertNotIn('"/m/api/history/', worker)

    def test_mobile_history_star_proxies_only_existing_history_id(self):
        from unittest.mock import patch

        history_id = "0123456789abcdef0123456789abcdef"
        body = json.dumps({"id": history_id, "star": True}).encode()

        class FakeResponse:
            status = 200
            def read(self, _limit):
                return b'{"ok":true,"cleared":1}'

        captured = {}
        class FakeConnection:
            def __init__(self, host, port, timeout=15):
                captured["host"], captured["port"] = host, port
            def request(self, method, path, body, headers):
                captured.update(method=method, path=path, payload=json.loads(body.decode()))
            def getresponse(self):
                return FakeResponse()
            def close(self):
                pass

        handler = types.SimpleNamespace(
            headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
            rfile=io.BytesIO(body),
            server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
            upstream_json=lambda key: {"items": [{"id": history_id}]},
            send_json=lambda value, status=200, extra_headers=(): (status, value),
        )
        with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
            status, result = mobile_server.MobileHandler.mobile_history_action(handler, "star")
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])
        self.assertEqual(captured["path"], "/api/history/star")
        self.assertEqual(captured["payload"], {"id": history_id, "star": True})

    def test_mobile_history_delete_never_requests_output_file_deletion(self):
        from unittest.mock import patch

        history_id = "0123456789abcdef0123456789abcdef"
        body = json.dumps({"id": history_id}).encode()

        class FakeResponse:
            status = 200
            def read(self, _limit):
                return b'{"ok":true}'

        captured = {}
        class FakeConnection:
            def __init__(self, host, port, timeout=15):
                pass
            def request(self, method, path, body, headers):
                captured.update(method=method, path=path, payload=json.loads(body.decode()))
            def getresponse(self):
                return FakeResponse()
            def close(self):
                pass

        handler = types.SimpleNamespace(
            headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
            rfile=io.BytesIO(body),
            server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
            upstream_json=lambda key: {"items": [{"id": history_id, "out": "C:/private/video.mp4"}]},
            send_json=lambda value, status=200, extra_headers=(): (status, value),
        )
        with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
            status, result = mobile_server.MobileHandler.mobile_history_action(handler, "delete")
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])
        self.assertEqual(captured["path"], "/api/history/delete")
        self.assertEqual(captured["payload"], {"id": history_id})
        self.assertNotIn("file", captured["payload"])


    def test_mobile_asset_delete_uses_only_exact_indexed_file_and_recycles_it(self):
        from unittest.mock import patch
        import tempfile

        with tempfile.NamedTemporaryFile() as source:
            asset_id = Path(source.name).name
            body = json.dumps({"asset_id": asset_id}).encode()
            captured = {}

            class FakeResponse:
                status = 200
                def read(self, _limit):
                    return b'{"ok":true,"cleared":1}'

            class FakeConnection:
                def __init__(self, host, port, timeout=20):
                    captured["host"], captured["port"] = host, port
                def request(self, method, path, body, headers):
                    captured.update(method=method, path=path, payload=json.loads(body.decode()))
                def getresponse(self):
                    return FakeResponse()
                def close(self):
                    pass

            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: {"items": [{"path": source.name, "kind": "image"}]},
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
                status, result = mobile_server.MobileHandler.mobile_asset_delete(handler)
            self.assertEqual(status, 200)
            self.assertTrue(result["ok"])
            self.assertEqual(captured["path"], "/api/inputs/clear")
            self.assertEqual(captured["payload"], {"paths": [asset_id]})

    def test_mobile_trash_restore_uses_verified_item_and_desktop_restore_api(self):
        from unittest.mock import patch
        import tempfile

        body = json.dumps({"asset_id": "restore.png"}).encode()
        captured = {}

        class FakeResponse:
            status = 200
            def read(self, _limit):
                return b'{"ok":true,"restored":1}'

        class FakeConnection:
            def __init__(self, host, port, timeout=20):
                captured["host"], captured["port"] = host, port
            def request(self, method, path, body, headers):
                captured.update(method=method, path=path, payload=json.loads(body.decode()))
            def getresponse(self):
                return FakeResponse()
            def close(self):
                pass

        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "restore.png"
            target.write_bytes(b"test")
            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: {"items": [{"path": str(target), "kind": "image"}]},
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
                status, result = mobile_server.MobileHandler.mobile_trash_action(handler, "restore")
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])
        self.assertEqual(captured["path"], "/api/inputs/restore")
        self.assertEqual(captured["payload"], {"paths": ["restore.png"]})

    def test_mobile_asset_delete_rejects_ambiguous_index_match(self):
        body = json.dumps({"asset_id": "same.png"}).encode()
        handler = types.SimpleNamespace(
            headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
            rfile=io.BytesIO(body),
            upstream_json=lambda key: {"items": [
                {"path": "C:/inputs/same.png", "kind": "image"},
                {"path": "D:/inputs/same.png", "kind": "image"},
            ]},
            send_json=lambda value, status=200, extra_headers=(): (status, value),
        )
        status, result = mobile_server.MobileHandler.mobile_asset_delete(handler)
        self.assertEqual(status, 404)
        self.assertFalse(result["ok"])

    def test_mobile_error_summary_redacts_absolute_paths_and_bounds_length(self):
        self.assertEqual(
            mobile_server.mobile_error_summary(r"无法读取 C:\\Users\\joy\\secret.mp4"),
            "无法读取 [本机路径]",
        )
        self.assertEqual(
            mobile_server.mobile_error_summary("failed at /home/user/private/output.mp4"),
            "failed at [本机路径]",
        )
        self.assertLessEqual(len(mobile_server.mobile_error_summary("x" * 500)), 240)

    def test_primitive_map_drops_nested_values(self):
        result = mobile_server.primitive_map({
            "cpu": 23.5,
            "ram_used": 4096,
            "nested": {"secret": "value"},
            "items": [1, 2, 3],
        })
        self.assertEqual(result, {"cpu": 23.5, "ram_used": 4096})

    def test_overview_returns_only_mobile_safe_fields(self):
        payloads = {
            "status": {
                "ok": True,
                "tela": {"state": "ready", "checkpoint": "h3.safetensors"},
                "gpu": {"name": "RTX 4060", "mem_used": 6000, "private": {"x": 1}},
                "sys": {"cpu": 17.0, "ram_used": 12000, "ram_total": 64000},
                "current": None,
                "queue": [{"id": "job-1", "status": "queued", "prompt": "test", "path": "C:\\secret"}],
            },
            "config": {
                "checkpoints": [{"name": "h3.safetensors", "rel": "H3/h3.safetensors",
                                 "gb": 12.3, "bad": False, "path": "C:\\models\\h3.safetensors"}],
                "loras": [{"name": "style", "file": "H3/style.safetensors", "mb": 20,
                           "path": "C:\\models\\style.safetensors"}],
                "loras_more": [],
            },
            "inputs": {
                "items": [{"name": "reference.png", "kind": "image", "created": 123,
                           "path": "C:\\private\\reference.png"}]
            },
            "history": {
                "items": [{"id": "history-1", "tab": "video", "status": "done",
                           "created_at": 123, "finished_at": 124, "star": False,
                           "out": "/private/output.mp4"}]
            },
            "refmods": {"refmods": []},
        }

        handler = object.__new__(mobile_server.MobileHandler)

        def fake_upstream(self, key):
            return payloads[key]

        handler.upstream_json = types.MethodType(fake_upstream, handler)
        result = handler.overview()

        self.assertEqual(result["system"]["ram_total"], 64000)
        self.assertIsNone(result["current"]["id"])
        self.assertEqual(result["queue"][0]["id"], "job-1")
        self.assertEqual(result["models"]["checkpoints"][0]["name"], "h3.safetensors")
        self.assertNotIn("path", result["models"]["checkpoints"][0])
        self.assertNotIn("path", result["inputs"][0])
        self.assertEqual(result["inputs"][0]["asset_id"], "reference.png")
        self.assertEqual(result["history"][0]["output_name"], "output.mp4")
        self.assertTrue(result["history"][0]["has_video"])
        serialized = json.dumps(result, ensure_ascii=False)
        self.assertNotIn("C:\\\\secret", serialized)
        self.assertNotIn("C:\\\\models", serialized)
        self.assertNotIn("/private/output.mp4", serialized)

    def test_mobile_cancel_only_accepts_active_or_queued_job_ids(self):
        current_id = "a" * 32
        queued_id = "b" * 32
        status = {"current": {"id": current_id}, "queue": [{"id": queued_id}]}
        self.assertTrue(mobile_server.mobile_job_is_active(status, current_id))
        self.assertTrue(mobile_server.mobile_job_is_active(status, queued_id))
        self.assertFalse(mobile_server.mobile_job_is_active(status, "c" * 32))

    def test_mobile_generation_allowlist_is_bounded(self):
        self.assertIn("640x1152", mobile_server.MOBILE_SIZES)
        self.assertIn("1152x640", mobile_server.MOBILE_SIZES)
        self.assertNotIn("4096x4096", mobile_server.MOBILE_SIZES)
    def test_mobile_checkpoint_family_matches_desktop_tab_rules(self):
        fl_model = {"name": "fl2va_pruned_int8.safetensors"}
        ref_model = {"name": "ref2va_pruned_int8.safetensors"}
        self.assertTrue(mobile_server.mobile_checkpoint_matches_mode("t2v", fl_model))
        self.assertTrue(mobile_server.mobile_checkpoint_matches_mode("fl", fl_model))
        self.assertTrue(mobile_server.mobile_checkpoint_matches_mode("ref", ref_model))
        self.assertFalse(mobile_server.mobile_checkpoint_matches_mode("ref", fl_model))
        self.assertFalse(mobile_server.mobile_checkpoint_matches_mode("fl", ref_model))
        self.assertFalse(mobile_server.mobile_checkpoint_matches_mode("t2v", ref_model))
        # Prefer the actual server-side checkpoint filename when the UI label is generic.
        self.assertTrue(mobile_server.mobile_checkpoint_matches_mode(
            "ref", {"name": "主模型", "rel": "H3/ref2va_pruned_int8.safetensors"}))
        self.assertTrue(mobile_server.mobile_checkpoint_matches_mode(
            "t2v", {"name": "主模型", "path": r"E:\\models\\fl2va_pruned_int8.safetensors"}))

    def test_mobile_checkpoint_allows_viggle_remake_family_only_for_remake_preset(self):
        model = {"name": "viggle_remake_h3.safetensors"}
        self.assertFalse(mobile_server.mobile_checkpoint_matches_mode("ref", model))
        self.assertTrue(mobile_server.mobile_checkpoint_matches_mode("ref", model, remake=True))

    def test_mobile_remake_preset_uses_desktop_sigma_and_video_first_refs(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            names = ["model.safetensors", "person.png", "main.mp4", "extra.mp4", "voice.wav", "control.png"]
            paths = {}
            for name in names:
                path = Path(folder) / name
                path.write_bytes(b"test")
                paths[name] = str(path)
            body = json.dumps({
                "mode": "ref", "preset": "remake", "prompt": "replace the person",
                "model_id": "H3/ref2va_pruned_int8.safetensors",
                "seconds": 4, "size": "640x1152", "steps": 12, "seed": 7,
                "reference_video_id": "main.mp4", "clip_start": 0, "clip_end": 4,
                "person_image_ids": ["person.png"], "reference_image_size": "max",
                "person_prompt_only_ids": ["person.png"],
                "additional_video_ids": ["extra.mp4"],
                "audio_reference_ids": ["voice.wav"], "audio_mode": "forced",
                "sampler": "piflow", "cfg": 2.5, "expand_prompt": False,
                "controlnet": {"model_id": "model_patches/fun_cn.safetensors", "media_mode": "asset", "media_id": "control.png", "strength": 1.0, "start": 0.0, "end": 0.75},
                "ups": {"name": "relayvsr", "detail": 0.8, "interval": 8},
                "dials": [{"id": "dials/cinematic.safetensors", "strength": 0.7, "hold": True}],
                "audio_window": {"start": 0.5, "end": 2.5},
                "autofix": True, "blur": "auto",
            }).encode()
            payloads = {
                "config": {"checkpoints": [{
                    "rel": "H3/ref2va_pruned_int8.safetensors",
                    "name": "ref2va_pruned_int8.safetensors",
                    "bad": False, "path": paths["model.safetensors"],
                }], "loras": [], "loras_more": [],
                    "controlnets": [{"file": "model_patches/fun_cn.safetensors"}],
                    "upscalers": {"relayvsr-x2": True},
                    "dials": [{"file": "dials/cinematic.safetensors"}]},
                "status": {"tela": {"state": "ready", "new": True, "multi_audio": True,
                                    "caps": {"refsz": True, "cn": True, "ups": True, "dial": True, "audio_win": True}}},
                "inputs": {"items": [
                    {"kind": "image", "path": paths["person.png"]},
                    {"kind": "video", "path": paths["main.mp4"], "meta": {"duration": 8}},
                    {"kind": "video", "path": paths["extra.mp4"], "meta": {"duration": 8}},
                    {"kind": "audio", "path": paths["voice.wav"]},
                    {"kind": "image", "path": paths["control.png"]},
                ]},
            }
            captured = {}

            class FakeResponse:
                status = 200
                def read(self, _limit):
                    return b'{"ok":true,"id":"0123456789abcdef0123456789abcdef"}'

            class FakeConnection:
                def __init__(self, host, port, timeout=15):
                    self.host, self.port, self.timeout = host, port, timeout
                def request(self, method, path, body, headers):
                    captured["payload"] = json.loads(body.decode("utf-8"))
                def getresponse(self):
                    return FakeResponse()
                def close(self):
                    pass

            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
                status, result = mobile_server.MobileHandler.submit_text_video(handler)

            self.assertEqual(status, 200)
            self.assertTrue(result["ok"])
            request = captured["payload"]["request"]
            self.assertEqual(request["refs"], [
                paths["main.mp4"], paths["extra.mp4"], paths["person.png"] + ":max",
                paths["voice.wav"],
            ])
            self.assertEqual(request["sampler"], "euler")
            self.assertEqual(request["steps"], 6)
            self.assertEqual(request["cfg"], 1)
            self.assertIn("knots=1.0,0.990476,0.965243,0.923077,0.8,0.631579,0.0", request["options"])
            self.assertIn("remake=on", request["options"])
            self.assertIn("keyframe-until=0.9", request["options"])
            self.assertEqual(request["audio"], "forced:0.50s-2.50s")
            extras = captured["payload"]["extras"]
            self.assertEqual(extras["cn"]["file"], "model_patches/fun_cn.safetensors")
            self.assertEqual(extras["cn"]["media"], paths["control.png"])
            self.assertEqual(extras["ups"], {"name": "relayvsr", "detail": 0.8, "interval": 8})
            self.assertEqual(extras["dials"], [{"file": "dials/cinematic.safetensors", "strength": 0.7, "hold": True}])
            self.assertTrue(captured["payload"]["autofix"])
            self.assertEqual(captured["payload"]["blur"], "auto")

    def test_mobile_remake_requires_new_tela_engine(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            model_path = Path(folder) / "ref2va_pruned_int8.safetensors"
            model_path.write_bytes(b"model")
            body = json.dumps({
                "mode": "ref", "preset": "remake", "prompt": "replace the person",
                "model_id": "H3/ref2va_pruned_int8.safetensors",
                "seconds": 4, "size": "640x1152", "steps": 6, "seed": 7,
            }).encode()
            payloads = {
                "config": {"checkpoints": [{
                    "rel": "H3/ref2va_pruned_int8.safetensors",
                    "name": "ref2va_pruned_int8.safetensors",
                    "bad": False, "path": str(model_path),
                }], "loras": [], "loras_more": []},
                "status": {"tela": {"state": "ready", "new": False}},
            }
            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            status, result = mobile_server.MobileHandler.submit_text_video(handler)
            self.assertEqual(status, 400)
            self.assertIn("新版 Tela", result["error"])

    def test_mobile_job_rejects_client_supplied_paths(self):
        body = json.dumps({"prompt": "test", "model_id": "H3/model.safetensors",
                           "seconds": 5, "size": "640x1152", "checkpoint": "C:\\secret\\model.safetensors"}).encode()
        handler = types.SimpleNamespace(
            headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
            rfile=io.BytesIO(body),
            send_json=lambda value, status=200, extra_headers=(): (status, value),
        )
        status, result = mobile_server.MobileHandler.submit_text_video(handler)
        self.assertEqual(status, 400)
        self.assertIn("不支持的字段", result["error"])

    def test_mobile_job_rejects_non_string_resolution(self):
        body = json.dumps({"prompt": "test", "model_id": "H3/model.safetensors",
                           "seconds": 5, "size": ["640x1152"]}).encode()
        handler = types.SimpleNamespace(
            headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
            rfile=io.BytesIO(body),
            send_json=lambda value, status=200, extra_headers=(): (status, value),
        )
        status, result = mobile_server.MobileHandler.submit_text_video(handler)
        self.assertEqual(status, 400)
        self.assertIn("分辨率", result["error"])

    def test_mobile_i2v_asset_id_resolves_only_unique_image(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".png") as handle:
            inputs = {"items": [
                {"kind": "image", "path": handle.name},
                {"kind": "video", "path": handle.name},
            ]}
            asset_id = Path(handle.name).name
            self.assertEqual(mobile_server.resolve_image_asset(inputs, asset_id), handle.name)
            self.assertIsNone(mobile_server.resolve_image_asset(inputs, "../" + asset_id))
            self.assertIsNone(mobile_server.resolve_image_asset(inputs, "missing.png"))
            inputs["items"].append({"kind": "image", "path": handle.name})
            self.assertIsNone(mobile_server.resolve_image_asset(inputs, asset_id))

    def test_mobile_mask_asset_resolves_image_or_video_only(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".png") as image, tempfile.NamedTemporaryFile(suffix=".mp4") as video:
            inputs = {"items": [
                {"kind": "image", "path": image.name},
                {"kind": "video", "path": video.name},
                {"kind": "audio", "path": image.name},
            ]}
            self.assertEqual(mobile_server.resolve_mask_asset(inputs, Path(image.name).name), image.name)
            self.assertEqual(mobile_server.resolve_mask_asset(inputs, Path(video.name).name), video.name)
            self.assertIsNone(mobile_server.resolve_mask_asset(inputs, "../" + Path(image.name).name))
            inputs["items"].append({"kind": "image", "path": image.name})
            self.assertIsNone(mobile_server.resolve_mask_asset(inputs, Path(image.name).name))

    def test_mobile_audio_asset_id_resolves_only_unique_audio(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".wav") as handle:
            inputs = {"items": [
                {"kind": "audio", "path": handle.name},
                {"kind": "video", "path": handle.name},
            ]}
            asset_id = Path(handle.name).name
            self.assertEqual(mobile_server.resolve_audio_asset(inputs, asset_id), handle.name)
            self.assertIsNone(mobile_server.resolve_audio_asset(inputs, "../" + asset_id))
            inputs["items"].append({"kind": "audio", "path": handle.name})
            self.assertIsNone(mobile_server.resolve_audio_asset(inputs, asset_id))

    def test_mobile_resolve_asset_ids_enforces_limits_and_uniqueness(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".png") as first, tempfile.NamedTemporaryFile(suffix=".png") as second:
            inputs = {"items": [{"kind": "image", "path": first.name},
                                {"kind": "image", "path": second.name}]}
            ids = [Path(first.name).name, Path(second.name).name]
            self.assertEqual(mobile_server.resolve_asset_ids(inputs, ids, mobile_server.resolve_image_asset, 2, "人物图"),
                             [first.name, second.name])
            with self.assertRaises(ValueError):
                mobile_server.resolve_asset_ids(inputs, ids + ids, mobile_server.resolve_image_asset, 4, "人物图")
            with self.assertRaises(ValueError):
                mobile_server.resolve_asset_ids(inputs, ids, mobile_server.resolve_image_asset, 1, "人物图")

    def test_mobile_reference_video_asset_id_resolves_only_unique_video(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".mp4") as handle:
            inputs = {"items": [
                {"kind": "video", "path": handle.name},
                {"kind": "image", "path": handle.name},
            ]}
            asset_id = Path(handle.name).name
            self.assertEqual(mobile_server.resolve_video_asset(inputs, asset_id), handle.name)
            self.assertIsNone(mobile_server.resolve_video_asset(inputs, "../" + asset_id))
            self.assertIsNone(mobile_server.resolve_video_asset(inputs, "missing.mp4"))
            inputs["items"].append({"kind": "video", "path": handle.name})
            self.assertIsNone(mobile_server.resolve_video_asset(inputs, asset_id))

    def test_mobile_i2v_requires_a_first_frame(self):
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".safetensors") as model:
            body = json.dumps({"mode": "fl", "prompt": "test", "model_id": "H3/fl2va_pruned_int8.safetensors",
                               "seconds": 5, "size": "640x1152"}).encode()
            payloads = {
                "config": {"checkpoints": [{"rel": "H3/fl2va_pruned_int8.safetensors", "bad": False,
                                            "path": model.name, "name": "fl2va_pruned_int8.safetensors"}]},
                "status": {"tela": {"state": "ready"}},
            }
            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            status, result = mobile_server.MobileHandler.submit_text_video(handler)
            self.assertEqual(status, 400)
            self.assertIn("首帧", result["error"])

    def test_mobile_options_exposes_lora_ids_without_paths(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            video_path = Path(folder) / "motion.mp4"
            video_path.write_bytes(b"video")
            payloads = {
                "config": {"checkpoints": [], "loras": [
                    {"file": "h3/style.safetensors", "name": "style", "mb": 42}
                ], "loras_more": [], "controlnets": [
                    {"file": "model_patches/fun_cn.safetensors", "name": "Fun ControlNet", "mb": 2048}
                ], "latent_upscalers": [
                    {"file": "latent_upscale_models/minimax_h3_latent_upscaler_3d_bf16.safetensors",
                     "name": "H3 Latent Upscaler", "mb": 1800}
                ], "upscalers": {"relayvsr-x2": True, "relayvsr-x4": False, "seedvr2": False},
                    "dials": [{"file": "dials/cinematic.safetensors", "name": "cinematic", "mb": 12}]},
                "status": {"tela": {"state": "ready", "caps": {"cn": True, "lup": True, "ups": True, "dial": True, "audio_win": True}, "new": True}},
                "inputs": {"items": [{"kind": "video", "path": str(video_path), "name": "motion.mp4",
                                      "meta": {"duration": 12.5}}]},
                "refmods": {"refmods": [{"name": "hero", "kb": 512}]},
            }
            handler = types.SimpleNamespace(
                path="/m/api/options",
                headers={"Authorization": "Bearer " + "b" * 32},
                server=types.SimpleNamespace(mobile_token="b" * 32),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            handler.authorized = types.MethodType(mobile_server.MobileHandler.authorized, handler)
            status, result = mobile_server.MobileHandler.do_GET(handler)
            self.assertEqual(status, 200)
            self.assertEqual(result["loras"][0]["id"], "h3/style.safetensors")
            self.assertNotIn("path", result["loras"][0])
            self.assertEqual(result["videos"][0]["id"], video_path.name)
            self.assertEqual(result["videos"][0]["duration"], 12.5)
            self.assertNotIn("path", result["videos"][0])
            self.assertTrue(result["supports_inpaint"])
            self.assertTrue(result["supports_remake"])
            self.assertTrue(result["supports_controlnet"])
            self.assertEqual(result["controlnets"][0]["id"], "model_patches/fun_cn.safetensors")
            self.assertNotIn("path", result["controlnets"][0])
            self.assertTrue(result["supports_latent_upscale"])
            self.assertEqual(result["latent_upscalers"][0]["id"],
                             "latent_upscale_models/minimax_h3_latent_upscaler_3d_bf16.safetensors")
            self.assertTrue(result["supports_pixel_upscale"])
            self.assertEqual([x["id"] for x in result["upscalers"]], ["relayvsr"])
            self.assertTrue(result["supports_dial"])
            self.assertTrue(result["supports_audio_window"])
            self.assertTrue(result["supports_refmods"])
            self.assertEqual(result["refmods"][0]["name"], "hero")
            self.assertNotIn("dir", result)
            self.assertEqual(result["dials"][0]["id"], "dials/cinematic.safetensors")

    def test_mobile_t2v_job_sends_allowlisted_latent_split_second_pass(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "fl2va_pruned_int8.safetensors"
            model.write_bytes(b"model")
            body = json.dumps({
                "mode": "t2v", "prompt": "a cinematic scene",
                "model_id": "H3/fl2va_pruned_int8.safetensors",
                "seconds": 6, "size": "640x1152", "steps": 6, "seed": 42,
                "cfg": 2.5, "window_frames": 141,
                "latent": {
                    "model_id": "latent_upscale_models/minimax_h3_latent_upscaler_3d_bf16.safetensors",
                    "scale": 1.5, "mode": "split", "s1": 5, "s2": 1,
                },
                "ups": {"name": "relayvsr", "detail": 0.8, "interval": 8},
            }).encode()
            payloads = {
                "config": {"checkpoints": [{
                    "rel": "H3/fl2va_pruned_int8.safetensors", "name": model.name,
                    "bad": False, "path": str(model),
                }], "loras": [], "loras_more": [], "latent_upscalers": [{
                    "file": "latent_upscale_models/minimax_h3_latent_upscaler_3d_bf16.safetensors",
                    "name": "H3 Latent Upscaler", "mb": 1800,
                }], "upscalers": {"relayvsr-x2": True}},
                "status": {"tela": {"state": "ready", "caps": {"lup": True, "ups": True}}},
            }
            captured = {}
            class FakeResponse:
                status = 200
                def read(self, _limit):
                    return b'{"ok":true,"id":"0123456789abcdef0123456789abcdef"}'
            class FakeConnection:
                def __init__(self, host, port, timeout=15): pass
                def request(self, method, path, body, headers):
                    captured["payload"] = json.loads(body.decode("utf-8"))
                def getresponse(self): return FakeResponse()
                def close(self): pass
            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
                status, result = mobile_server.MobileHandler.submit_text_video(handler)
            self.assertEqual(status, 200)
            self.assertEqual(captured["payload"]["request"]["cfg"], 1)
            self.assertEqual(captured["payload"]["request"]["window_frames"], 141)
            self.assertEqual(captured["payload"]["extras"]["lup"], {
                "file": "latent_upscale_models/minimax_h3_latent_upscaler_3d_bf16.safetensors",
                "scale": 1.5, "mode": "split", "s1": 5, "s2": 1,
            })
            self.assertEqual(captured["payload"]["extras"]["ups"], {
                "name": "relayvsr", "detail": 0.8, "interval": 8, "after": True,
            })

    def test_mobile_t2v_job_sends_available_relayvsr_pixel_upscale(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "fl2va_pruned_int8.safetensors"
            model.write_bytes(b"model")
            body = json.dumps({
                "mode": "t2v", "prompt": "a cinematic scene",
                "model_id": "H3/fl2va_pruned_int8.safetensors",
                "seconds": 6, "size": "640x1152", "steps": 6, "seed": 42,
                "ups": {"name": "relayvsr", "detail": 0.8, "interval": 8},
            }).encode()
            payloads = {
                "config": {"checkpoints": [{
                    "rel": "H3/fl2va_pruned_int8.safetensors", "name": model.name,
                    "bad": False, "path": str(model),
                }], "loras": [], "loras_more": [], "upscalers": {"relayvsr-x2": True}},
                "status": {"tela": {"state": "ready", "caps": {"ups": True}}},
            }
            captured = {}
            class FakeResponse:
                status = 200
                def read(self, _limit):
                    return b'{"ok":true,"id":"0123456789abcdef0123456789abcdef"}'
            class FakeConnection:
                def __init__(self, host, port, timeout=15): pass
                def request(self, method, path, body, headers):
                    captured["payload"] = json.loads(body.decode("utf-8"))
                def getresponse(self): return FakeResponse()
                def close(self): pass
            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
                status, result = mobile_server.MobileHandler.submit_text_video(handler)
            self.assertEqual(status, 200)
            self.assertEqual(captured["payload"]["extras"]["ups"], {
                "name": "relayvsr", "detail": 0.8, "interval": 8,
            })

    def test_mobile_t2v_job_sends_allowlisted_dial_strength_and_hold(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "fl2va_pruned_int8.safetensors"
            model.write_bytes(b"model")
            body = json.dumps({
                "mode": "t2v", "prompt": "a cinematic scene",
                "model_id": "H3/fl2va_pruned_int8.safetensors",
                "seconds": 6, "size": "640x1152", "steps": 6, "seed": 42,
                "dials": [{"id": "dials/cinematic.safetensors", "strength": -0.5, "hold": True}],
            }).encode()
            payloads = {
                "config": {"checkpoints": [{
                    "rel": "H3/fl2va_pruned_int8.safetensors", "name": model.name,
                    "bad": False, "path": str(model),
                }], "loras": [], "loras_more": [],
                    "dials": [{"file": "dials/cinematic.safetensors", "name": "cinematic"}]},
                "status": {"tela": {"state": "ready", "caps": {"dial": True}}},
            }
            captured = {}
            class FakeResponse:
                status = 200
                def read(self, _limit):
                    return b'{"ok":true,"id":"0123456789abcdef0123456789abcdef"}'
            class FakeConnection:
                def __init__(self, host, port, timeout=15): pass
                def request(self, method, path, body, headers):
                    captured["payload"] = json.loads(body.decode("utf-8"))
                def getresponse(self): return FakeResponse()
                def close(self): pass
            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
                status, result = mobile_server.MobileHandler.submit_text_video(handler)
            self.assertEqual(status, 200)
            self.assertEqual(captured["payload"]["extras"]["dials"], [
                {"file": "dials/cinematic.safetensors", "strength": -0.5, "hold": True}
            ])

    def test_mobile_refmod_build_resolves_image_ids_and_never_accepts_paths(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "character.png"
            image.write_bytes(b"image")
            body = json.dumps({
                "name": "hero_character", "image_ids": [image.name],
                "concept": "character", "description": "main character",
            }).encode()
            payloads = {
                "status": {"tela": {"new": True}},
                "inputs": {"items": [{"kind": "image", "path": str(image)}]},
                "refmods": {"refmods": []},
            }
            captured = {}
            class FakeResponse:
                status = 200
                def read(self, _limit):
                    return b'{"ok":true,"refmod":{"name":"hero_character","kb":512},"dir":"C:\\\\private"}'
            class FakeConnection:
                def __init__(self, host, port, timeout=15): pass
                def request(self, method, path, body, headers):
                    captured["path"] = path
                    captured["payload"] = json.loads(body.decode("utf-8"))
                def getresponse(self): return FakeResponse()
                def close(self): pass
            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
                status, result = mobile_server.MobileHandler.build_mobile_refmod(handler)
            self.assertEqual(status, 200)
            self.assertEqual(captured["path"], "/api/refmods/build")
            self.assertEqual(captured["payload"]["refs"], [str(image)])
            self.assertNotIn("dir", result)
            self.assertEqual(result["refmod"]["name"], "hero_character")

    def test_mobile_refmod_build_rejects_client_supplied_filesystem_paths(self):
        body = json.dumps({
            "name": "hero_character", "image_ids": ["C:\\\\private\\\\character.png"],
            "concept": "character",
        }).encode()
        handler = types.SimpleNamespace(
            headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
            rfile=io.BytesIO(body),
            send_json=lambda value, status=200, extra_headers=(): (status, value),
        )
        status, result = mobile_server.MobileHandler.build_mobile_refmod(handler)
        self.assertEqual(status, 400)
        self.assertIn("素材 ID", result["error"])

    def test_mobile_reference_video_job_sends_existing_refmod(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "ref2va_pruned_int8.safetensors"
            video = Path(folder) / "guide.mp4"
            model.write_bytes(b"model")
            video.write_bytes(b"video")
            body = json.dumps({
                "mode": "ref", "prompt": "replace the actor",
                "model_id": "H3/ref2va_pruned_int8.safetensors",
                "seconds": 4, "size": "640x1152", "steps": 6, "seed": 42,
                "reference_video_id": video.name, "clip_start": 0, "clip_end": 4,
                "audio_mode": "generate",
                "autofix": True, "blur": "auto",
                "refmods": [{"name": "hero", "strength": 0.8, "copies": 2}],
            }).encode()
            payloads = {
                "config": {"checkpoints": [{
                    "rel": "H3/ref2va_pruned_int8.safetensors", "name": model.name,
                    "bad": False, "path": str(model),
                }], "loras": [], "loras_more": []},
                "status": {"tela": {"state": "ready", "new": True}},
                "inputs": {"items": [{"kind": "video", "path": str(video),
                                      "meta": {"duration": 6}}]},
                "refmods": {"refmods": [{"name": "hero", "kb": 512}]},
            }
            captured = {}
            class FakeResponse:
                status = 200
                def read(self, _limit):
                    return b'{"ok":true,"id":"0123456789abcdef0123456789abcdef"}'
            class FakeConnection:
                def __init__(self, host, port, timeout=15): pass
                def request(self, method, path, body, headers):
                    captured["payload"] = json.loads(body.decode("utf-8"))
                def getresponse(self): return FakeResponse()
                def close(self): pass
            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
                status, result = mobile_server.MobileHandler.submit_text_video(handler)
            self.assertEqual(status, 200)
            self.assertEqual(captured["payload"]["refmods"], [
                {"name": "hero", "strength": 0.8, "copies": 2}
            ])
            self.assertTrue(captured["payload"]["autofix"])
            self.assertEqual(captured["payload"]["blur"], "auto")

    def test_mobile_reference_video_job_sends_original_audio_window(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "ref2va_pruned_int8.safetensors"
            video = Path(folder) / "guide.mp4"
            model.write_bytes(b"model")
            video.write_bytes(b"video")
            body = json.dumps({
                "mode": "ref", "prompt": "follow the reference video",
                "model_id": "H3/ref2va_pruned_int8.safetensors",
                "seconds": 4, "size": "640x1152", "steps": 6, "seed": 42,
                "reference_video_id": video.name, "clip_start": 1, "clip_end": 5,
                "audio_mode": "forced", "audio_window": {"start": 0.5, "end": 2.5},
            }).encode()
            payloads = {
                "config": {"checkpoints": [{
                    "rel": "H3/ref2va_pruned_int8.safetensors", "name": model.name,
                    "bad": False, "path": str(model),
                }], "loras": [], "loras_more": []},
                "status": {"tela": {"state": "ready", "caps": {"audio_win": True}}},
                "inputs": {"items": [{"kind": "video", "path": str(video),
                                      "meta": {"duration": 8}}]},
            }
            captured = {}
            class FakeResponse:
                status = 200
                def read(self, _limit):
                    return b'{"ok":true,"id":"0123456789abcdef0123456789abcdef"}'
            class FakeConnection:
                def __init__(self, host, port, timeout=15): pass
                def request(self, method, path, body, headers):
                    captured["payload"] = json.loads(body.decode("utf-8"))
                def getresponse(self): return FakeResponse()
                def close(self): pass
            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
                status, result = mobile_server.MobileHandler.submit_text_video(handler)
            self.assertEqual(status, 200)
            self.assertEqual(captured["payload"]["request"]["audio"], "forced:0.50s-2.50s")

    def test_mobile_reference_video_job_sends_face_inpaint_without_video_ref(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "ref2va_pruned_int8.safetensors"
            video = Path(folder) / "guide.mp4"
            model.write_bytes(b"model")
            video.write_bytes(b"video")
            body = json.dumps({
                "mode": "ref", "prompt": "replace the face",
                "model_id": "H3/ref2va_pruned_int8.safetensors",
                "seconds": 4, "size": "640x1152", "steps": 6, "seed": 42,
                "reference_video_id": video.name, "clip_start": 1, "clip_end": 5,
                "audio_mode": "forced",
                "inpaint": {"mode": "face", "denoise": 0.65, "grow": 8,
                            "feather": 12, "invert": False, "facefix": True},
            }).encode()
            payloads = {
                "config": {"checkpoints": [{
                    "rel": "H3/ref2va_pruned_int8.safetensors", "name": model.name,
                    "bad": False, "path": str(model),
                }], "loras": [], "loras_more": []},
                "status": {"tela": {"state": "ready", "new": True, "multi_audio": False,
                                    "caps": {"new": True, "cn": True}}},
                "inputs": {"items": [{"kind": "video", "path": str(video),
                                      "meta": {"duration": 8}}]},
            }
            captured = {}
            class FakeResponse:
                status = 200
                def read(self, _limit):
                    return b'{"ok":true,"id":"0123456789abcdef0123456789abcdef"}'
            class FakeConnection:
                def __init__(self, host, port, timeout=15): pass
                def request(self, method, path, body, headers):
                    captured["payload"] = json.loads(body.decode("utf-8"))
                def getresponse(self): return FakeResponse()
                def close(self): pass
            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
                status, result = mobile_server.MobileHandler.submit_text_video(handler)
            self.assertEqual(status, 200)
            self.assertEqual(captured["payload"]["inpaint"]["mode"], "face")
            self.assertEqual(captured["payload"]["inpaint"]["canvas"], str(video))
            self.assertEqual(captured["payload"]["inpaint"]["denoise"], 0.65)
            self.assertTrue(captured["payload"]["inpaint"]["facefix"])
            self.assertEqual(captured["payload"]["request"].get("refs"), [])

    def test_mobile_reference_video_job_sends_allowlisted_controlnet_edges(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "ref2va_pruned_int8.safetensors"
            video = Path(folder) / "guide.mp4"
            model.write_bytes(b"model")
            video.write_bytes(b"video")
            body = json.dumps({
                "mode": "ref", "prompt": "follow the reference pose",
                "model_id": "H3/ref2va_pruned_int8.safetensors",
                "seconds": 4, "size": "640x1152", "steps": 6, "seed": 42,
                "reference_video_id": video.name, "clip_start": 1, "clip_end": 5,
                "audio_mode": "generate",
                "controlnet": {"model_id": "model_patches/minimax_h3_fun_controlnet_union_2.0_pruned_int8.safetensors",
                               "media_mode": "edges", "strength": 1.5, "start": 0, "end": 0.75},
            }).encode()
            payloads = {
                "config": {"checkpoints": [{
                    "rel": "H3/ref2va_pruned_int8.safetensors", "name": model.name,
                    "bad": False, "path": str(model),
                }], "loras": [], "loras_more": [],
                    "controlnets": [{"file": "model_patches/minimax_h3_fun_controlnet_union_2.0_pruned_int8.safetensors",
                                     "name": "Fun ControlNet Union", "mb": 2400}]},
                "status": {"tela": {"state": "ready", "new": True,
                                    "caps": {"new": True, "cn": True}}},
                "inputs": {"items": [{"kind": "video", "path": str(video),
                                      "meta": {"duration": 8}}]},
            }
            captured = {}
            class FakeResponse:
                status = 200
                def read(self, _limit):
                    return b'{"ok":true,"id":"0123456789abcdef0123456789abcdef"}'
            class FakeConnection:
                def __init__(self, host, port, timeout=15): pass
                def request(self, method, path, body, headers):
                    captured["payload"] = json.loads(body.decode("utf-8"))
                def getresponse(self): return FakeResponse()
                def close(self): pass
            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
                status, result = mobile_server.MobileHandler.submit_text_video(handler)
            self.assertEqual(status, 200)
            self.assertEqual(captured["payload"]["extras"]["cn"]["file"],
                             "model_patches/minimax_h3_fun_controlnet_union_2.0_pruned_int8.safetensors")
            self.assertEqual(captured["payload"]["extras"]["cn"]["media"], "edges")
            self.assertEqual(captured["payload"]["extras"]["cn"]["strength"], 1.5)

    def test_reference_video_job_builds_safe_trimmed_ref_payload(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.NamedTemporaryFile(suffix=".safetensors") as model, tempfile.NamedTemporaryFile(suffix=".mp4") as video:
            body = json.dumps({
                "mode": "ref", "prompt": "follow the reference motion",
                "model_id": "H3/ref2va_pruned_int8.safetensors",
                "seconds": 2, "size": "640x1152", "steps": 6, "seed": 123,
                "reference_video_id": Path(video.name).name,
                "clip_start": 2.0, "clip_end": 12.0, "audio_mode": "forced",
                "loras": [
                    {"id": "h3/motion.safetensors", "strength": 0.8},
                    {"id": "h3/style.safetensors", "strength": 1.1},
                ],
                "sampler": "euler", "cfg": 1.5,
                "prompt_neg": "blurry, distorted",
                "shift_video": 8.5, "shift_audio": 2.5,
                "window_frames": 141,
            }).encode()
            payloads = {
                "config": {"checkpoints": [{
                    "rel": "H3/ref2va_pruned_int8.safetensors",
                    "name": "ref2va_pruned_int8.safetensors",
                    "bad": False, "path": model.name,
                }], "loras": [
                    {"file": "h3/motion.safetensors", "name": "motion"},
                    {"file": "h3/style.safetensors", "name": "style"},
                ], "loras_more": []},
                "status": {"tela": {"state": "ready", "new": True}},
                "inputs": {"items": [{
                    "kind": "video", "path": video.name,
                    "meta": {"duration": 12.0},
                }]},
            }
            captured = {}

            class FakeResponse:
                status = 200
                def read(self, _limit):
                    return b'{"ok":true,"id":"0123456789abcdef0123456789abcdef"}'

            class FakeConnection:
                def __init__(self, host, port, timeout=15):
                    self.host, self.port, self.timeout = host, port, timeout
                def request(self, method, path, body, headers):
                    captured["method"] = method
                    captured["path"] = path
                    captured["payload"] = json.loads(body.decode("utf-8"))
                def getresponse(self):
                    return FakeResponse()
                def close(self):
                    pass

            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
                status, result = mobile_server.MobileHandler.submit_text_video(handler)

            self.assertEqual(status, 200)
            self.assertTrue(result["ok"])
            self.assertEqual(captured["method"], "POST")
            self.assertEqual(captured["path"], "/api/jobs")
            payload = captured["payload"]
            self.assertEqual(payload["tab"], "ref")
            self.assertTrue(payload["expand"])
            self.assertEqual(payload["request"]["refs"], [video.name])
            self.assertEqual(payload["request"]["audio"], "forced")
            self.assertEqual(payload["profile"]["loras"], [
                {"file": "h3/motion.safetensors", "strength": 0.8},
                {"file": "h3/style.safetensors", "strength": 1.1},
            ])
            self.assertEqual(payload["request"]["sampler"], "euler")
            self.assertEqual(payload["request"]["options"], ["shift=8.5/2.5"])
            self.assertEqual(payload["request"]["cfg"], 1)  # actual ref clip is 10s / 243 frames, despite seconds=2
            self.assertEqual(payload["request"]["prompt_neg"], "blurry, distorted")
            self.assertEqual(payload["request"]["window_frames"], 141)
            self.assertEqual(payload["request"]["window_overlap"], 39)
            self.assertEqual(payload["trim"]["path"], video.name)
            self.assertEqual(payload["trim"]["start"], 2.0)
            self.assertEqual(payload["trim"]["end"], 12.0)
            self.assertEqual(payload["cut"], 10.0)
            self.assertEqual(payload["request"]["frames"], 243)

    def test_reference_video_job_preserves_desktop_multi_asset_order(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            names = ["model.safetensors", "person-a.png", "person-b.png",
                     "main.mp4", "extra-a.mp4", "extra-b.mp4", "voice-a.wav", "voice-b.wav"]
            paths = {}
            for name in names:
                path = Path(folder) / name
                path.write_bytes(b"test")
                paths[name] = str(path)
            body = json.dumps({
                "mode": "ref", "prompt": "replace the performer",
                "model_id": "H3/ref2va_pruned_int8.safetensors",
                "seconds": 4, "size": "640x1152", "steps": 6, "seed": 42,
                "reference_video_id": "main.mp4", "clip_start": 1.0, "clip_end": 5.0,
                "person_image_ids": ["person-a.png", "person-b.png"],
                "reference_image_size": "max",
                "person_prompt_only_ids": ["person-b.png"],
                "looks": [
                    {"other": "银白色长发，红白制服", "envOther": "", "scene": False},
                    {"other": "", "envOther": "黄昏的林间小屋", "scene": True},
                ],
                "additional_video_ids": ["extra-a.mp4", "extra-b.mp4"],
                "audio_reference_ids": ["voice-a.wav", "voice-b.wav"],
                "audio_mode": "forced",
                "window_frames": 141,
                "video_options": [
                    {"asset_id": "main.mp4", "size": "0.5mp", "windows": "0"},
                    {"asset_id": "extra-a.mp4", "size": "0.23mp", "windows": "0"},
                    {"asset_id": "extra-b.mp4", "size": "", "windows": ""},
                ],
            }).encode()
            payloads = {
                "config": {"checkpoints": [{
                    "rel": "H3/ref2va_pruned_int8.safetensors",
                    "name": "ref2va_pruned_int8.safetensors",
                    "bad": False, "path": paths["model.safetensors"],
                }], "loras": [], "loras_more": []},
                "status": {"tela": {"state": "ready", "new": True, "multi_audio": True, "caps": {"refsz": True}}},
                "inputs": {"items": [
                    {"kind": "image", "path": paths["person-a.png"]},
                    {"kind": "image", "path": paths["person-b.png"]},
                    {"kind": "video", "path": paths["main.mp4"], "meta": {"duration": 8}},
                    {"kind": "video", "path": paths["extra-a.mp4"], "meta": {"duration": 8}},
                    {"kind": "video", "path": paths["extra-b.mp4"], "meta": {"duration": 8}},
                    {"kind": "audio", "path": paths["voice-a.wav"]},
                    {"kind": "audio", "path": paths["voice-b.wav"]},
                ]},
            }
            captured = {}

            class FakeResponse:
                status = 200
                def read(self, _limit):
                    return b'{"ok":true,"id":"0123456789abcdef0123456789abcdef"}'

            class FakeConnection:
                def __init__(self, host, port, timeout=15):
                    self.host, self.port, self.timeout = host, port, timeout
                def request(self, method, path, body, headers):
                    captured["payload"] = json.loads(body.decode("utf-8"))
                def getresponse(self):
                    return FakeResponse()
                def close(self):
                    pass

            handler = types.SimpleNamespace(
                headers={"Content-Length": str(len(body)), "Content-Type": "application/json"},
                rfile=io.BytesIO(body),
                server=types.SimpleNamespace(upstream="http://127.0.0.1:8770"),
                upstream_json=lambda key: payloads[key],
                send_json=lambda value, status=200, extra_headers=(): (status, value),
            )
            with patch.object(mobile_server.http.client, "HTTPConnection", FakeConnection):
                status, result = mobile_server.MobileHandler.submit_text_video(handler)

            self.assertEqual(status, 200)
            request = captured["payload"]["request"]
            self.assertEqual(request["refs"], [
                paths["person-a.png"] + ":max", paths["person-b.png"] + ":max:prompt",
                paths["main.mp4"] + ":0.5mp:w0",
                paths["extra-a.mp4"] + ":0.23mp:w0",
                paths["extra-b.mp4"],
                paths["voice-a.wav"], paths["voice-b.wav"],
            ])
            # Desktop switches away from copying original video audio when multiple
            # independent audio references are present.
            self.assertEqual(request["audio"], "generate")
            self.assertEqual(captured["payload"]["looks"], [
                {"other": "银白色长发，红白制服", "envOther": "", "scene": False},
                {"other": "", "envOther": "黄昏的林间小屋", "scene": True},
            ])

            # Reference-image modifiers must be rejected when the installed
            # Tela engine does not advertise the refsz capability.
            payloads["status"]["tela"]["caps"] = {}
            handler.rfile = io.BytesIO(body)
            status, rejected = mobile_server.MobileHandler.submit_text_video(handler)
            self.assertEqual(status, 400)
            self.assertIn("不支持参考图片尺寸", rejected["error"])

    def test_mobile_history_reuse_returns_only_allowlisted_basic_parameters(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            checkpoint = Path(folder) / "fl2va_pruned_int8.safetensors"
            checkpoint.write_bytes(b"model")
            history_item = {
                "id": "history123", "tab": "t2v", "status": "done",
                "request": {"prompt": "a cinematic scene", "size": "640x1152",
                            "frames": 141, "steps": 8, "seed": 123},
                "profile": {"checkpoint": str(checkpoint),
                            "loras": [{"file": "h3/style.safetensors", "strength": 0.75}]},
                "cut": 5.9, "out": "C:\\private\\secret.mp4",
                "extras": {"private_path": "C:\\private\\model.safetensors"},
            }
            payloads = {
                "history": {"items": [history_item]},
                "config": {
                    "checkpoints": [{"path": str(checkpoint), "rel": "H3/fl2va_pruned_int8.safetensors",
                                     "bad": False}],
                    "loras": [{"file": "h3/style.safetensors"}], "loras_more": [],
                },
            }
            handler = object.__new__(mobile_server.MobileHandler)
            handler.upstream_json = lambda key: payloads[key]
            handler.send_json = lambda value, status=200, extra_headers=(): (status, value)
            status, result = handler.mobile_history_reuse("history123")
            self.assertEqual(status, 200)
            self.assertEqual(result["reuse"]["mode"], "t2v")
            self.assertEqual(result["reuse"]["model_id"], "H3/fl2va_pruned_int8.safetensors")
            self.assertEqual(result["reuse"]["loras"], [{"id": "h3/style.safetensors", "strength": 0.75}])
            self.assertEqual(result["reuse"]["seed"], 123)
            self.assertNotIn("out", result["reuse"])
            self.assertNotIn("extras", result["reuse"])
            self.assertNotIn("private_path", json.dumps(result))

    def test_mobile_history_reuse_never_matches_lora_by_ambiguous_basename(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            checkpoint = Path(folder) / "fl2va_pruned_int8.safetensors"
            checkpoint.write_bytes(b"model")
            history_item = {
                "id": "history-lora", "tab": "t2v", "status": "done",
                "request": {"prompt": "test", "frames": 125},
                "profile": {"checkpoint": str(checkpoint),
                            "loras": [
                                {"file": "old_folder/style.safetensors", "strength": 0.8},
                                {"file": "new_folder/duplicate.safetensors", "strength": 1.2},
                            ]},
            }
            config = {
                "checkpoints": [{"path": str(checkpoint), "rel": "H3/fl2va_pruned_int8.safetensors",
                                 "bad": False}],
                # Same basename in another folder must not be selected.
                "loras": [{"file": "different_folder/style.safetensors"}],
                # Even an exact identifier duplicated in config is ambiguous.
                "loras_more": [{"file": "new_folder/duplicate.safetensors"},
                               {"file": "new_folder/duplicate.safetensors"}],
            }
            handler = object.__new__(mobile_server.MobileHandler)
            handler.upstream_json = lambda key: {"history": {"items": [history_item]},
                                                  "config": config}[key]
            handler.send_json = lambda value, status=200, extra_headers=(): (status, value)
            status, result = handler.mobile_history_reuse("history-lora")
            self.assertEqual(status, 200)
            self.assertEqual(result["reuse"]["loras"], [])
            self.assertTrue(any("2 个原 LoRA" in warning
                                for warning in result["reuse"]["warnings"]))

    def test_mobile_history_reuse_restores_only_unique_exact_lora_identifier(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            checkpoint = Path(folder) / "fl2va_pruned_int8.safetensors"
            checkpoint.write_bytes(b"model")
            history_item = {
                "id": "history-exact-lora", "tab": "t2v", "status": "done",
                "request": {"prompt": "test", "frames": 125},
                "profile": {"checkpoint": str(checkpoint),
                            "loras": [{"file": "style/style.safetensors", "strength": 0.65}]},
            }
            config = {
                "checkpoints": [{"path": str(checkpoint), "rel": "H3/fl2va_pruned_int8.safetensors",
                                 "bad": False}],
                "loras": [{"file": "style/style.safetensors"}],
                "loras_more": [],
            }
            handler = object.__new__(mobile_server.MobileHandler)
            handler.upstream_json = lambda key: {"history": {"items": [history_item]},
                                                  "config": config}[key]
            handler.send_json = lambda value, status=200, extra_headers=(): (status, value)
            status, result = handler.mobile_history_reuse("history-exact-lora")
            self.assertEqual(status, 200)
            self.assertEqual(result["reuse"]["loras"],
                             [{"id": "style/style.safetensors", "strength": 0.65}])

    def test_mobile_history_reuse_rejects_missing_model_and_unsupported_record(self):
        handler = object.__new__(mobile_server.MobileHandler)
        handler.upstream_json = lambda key: {
            "history": {"items": [{"id": "history123", "tab": "img", "status": "done",
                                   "request": {"prompt": "test"}}]},
            "config": {"checkpoints": []},
        }[key]
        handler.send_json = lambda value, status=200, extra_headers=(): (status, value)
        status, result = handler.mobile_history_reuse("history123")
        self.assertEqual(status, 409)
        self.assertIn("不是可复用", result["error"])
        status, result = handler.mobile_history_reuse("missing")
        self.assertEqual(status, 404)

    def test_upload_signature_checks_extension_and_content(self):
        self.assertTrue(mobile_server.valid_upload_signature(".png", b"\x89PNG\r\n\x1a\nrest"))
        self.assertTrue(mobile_server.valid_upload_signature(".mp4", b"0000ftypisom"))
        self.assertTrue(mobile_server.valid_upload_signature(".webm", b"\x1a\x45\xdf\xa3rest"))
        self.assertFalse(mobile_server.valid_upload_signature(".png", b"MZ" + b"\x00" * 30))
        self.assertFalse(mobile_server.valid_upload_signature(".exe", b"MZ"))

    def test_bearer_authorization_requires_exact_token(self):
        token = "a" * 32
        handler = object.__new__(mobile_server.MobileHandler)
        handler.server = types.SimpleNamespace(mobile_token=token)
        handler.headers = {"Authorization": "Bearer " + token}
        self.assertTrue(handler.authorized())
        handler.headers = {"Authorization": "Bearer " + token + " "}
        self.assertFalse(handler.authorized())
        handler.headers = {}
        self.assertFalse(handler.authorized())
        handler.headers = {"Cookie": "MOBILE_STUDIO_SESSION=" + token}
        self.assertTrue(handler.authorized())
        handler.headers = {"Cookie": "MOBILE_STUDIO_SESSION=" + token + "x"}
        self.assertFalse(handler.authorized())


if __name__ == "__main__":
    unittest.main()
