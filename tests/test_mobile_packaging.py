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

    def test_release_requires_verified_yunet_face_model(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaisesRegex(FileNotFoundError, "YuNet"):
                make_release.require_face_model(root)
            model = root / make_release.FACE_MODEL_RELATIVE
            model.parent.mkdir(parents=True)
            model.write_bytes(b"not-the-yunet-model")
            with self.assertRaisesRegex(ValueError, "校验失败"):
                make_release.require_face_model(root)

    def test_mobile_assets_are_in_signed_update_allowlist(self):
        self.assertTrue(build_update.allowed("webui/mobile/index.html"))
        self.assertTrue(build_update.allowed("webui/mobile/app.js"))
        self.assertTrue(build_update.allowed("webui/mobile/style.css"))
        self.assertTrue(build_update.allowed("webui/mobile/ux-refine.js"))
        self.assertTrue(build_update.allowed("webui/mobile_server.py"))
        self.assertTrue(build_update.allowed("webui/server.py"))
        self.assertTrue(build_update.allowed("webui/static/qrcode.js"))
        self.assertTrue(build_update.allowed("webui/static/qrcode-LICENSE.txt"))

    def test_full_release_copies_mobile_page_and_local_qr_generator(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder) / "webui"
            make_release.copy_mobile_assets(ROOT / "webui", destination)
            self.assertTrue((destination / "mobile_server.py").is_file())
            self.assertTrue((destination / "mobile" / "index.html").is_file())
            self.assertTrue((destination / "mobile" / "app.js").is_file())
            self.assertTrue((destination / "mobile" / "style.css").is_file())
            self.assertTrue((destination / "mobile" / "ux-refine.js").is_file())
            self.assertTrue((destination / "mobile" / "manifest.webmanifest").is_file())
            self.assertTrue((destination / "mobile" / "sw.js").is_file())
            self.assertIn("h3tela-mobile-static-v17", (destination / "mobile" / "sw.js").read_text(encoding="utf-8"))
            self.assertTrue((destination / "mobile" / "icon.svg").is_file())
            self.assertFalse((destination / "start_mobile_studio.ps1").exists())

    def test_ffmpeg_shared_runtime_dlls_are_copied_with_executables(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            ffbin = root / "ffmpeg" / "bin"
            ffbin.mkdir(parents=True)
            (ffbin / "ffmpeg.exe").write_bytes(b"ffmpeg")
            (ffbin / "ffprobe.exe").write_bytes(b"ffprobe")
            (ffbin / "avcodec-63.dll").write_bytes(b"codec")
            (root / "ffmpeg" / "LICENSE").write_text("license", encoding="utf-8")
            destination = root / "package" / "ffmpeg"
            make_release.copy_ffmpeg_assets(ffbin, destination)
            self.assertEqual((destination / "ffmpeg.exe").read_bytes(), b"ffmpeg")
            self.assertEqual((destination / "ffprobe.exe").read_bytes(), b"ffprobe")
            self.assertEqual((destination / "avcodec-63.dll").read_bytes(), b"codec")
            self.assertEqual((destination / "LICENSE.txt").read_text(encoding="utf-8"), "license")

    def test_packaged_readme_describes_integrated_qr_pairing(self):
        readme = make_release.README
        self.assertIn("扫描二维码", readme)
        self.assertIn("本机生成", readme)
        self.assertIn("只提供 HTTP", readme)
        self.assertIn("反向代理终止 TLS", readme)
        self.assertNotIn("PowerShell", readme)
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

    def test_mobile_generation_ui_has_mode_cards_and_diagnostic_hints(self):
        html = (ROOT / "webui" / "mobile" / "index.html").read_text(encoding="utf-8")
        app = (ROOT / "webui" / "mobile" / "app.js").read_text(encoding="utf-8")
        ux = (ROOT / "webui" / "mobile" / "ux-refine.js").read_text(encoding="utf-8")
        css = (ROOT / "webui" / "mobile" / "style.css").read_text(encoding="utf-8")
        sw = (ROOT / "webui" / "mobile" / "sw.js").read_text(encoding="utf-8")
        gateway = (ROOT / "webui" / "mobile_server.py").read_text(encoding="utf-8")
        self.assertIn('data-mode="ref"', html)
        self.assertIn('id="job-video-status"', html)
        self.assertIn('id="job-latent-status"', html)
        self.assertIn('asset_counts', gateway)
        self.assertIn('video_missing', gateway)
        self.assertIn('已找到 ', app)
        self.assertIn('latent-upscaler', app)
        self.assertIn('const latentChecks = {', app)
        self.assertIn('Latent 二采：', app)
        self.assertIn('const jobBlockers = [];', app)
        self.assertNotIn('if (!jobEngineReady) jobBlockers.push', app)
        self.assertIn('提交任务后，小肥猴桌面端会自动启动 Tela 并加载所选模型。', app)
        self.assertIn('提交任务后，小肥猴桌面端会自动启动 Tela 并加载模型。', app)
        self.assertIn('The desktop worker starts Tela and loads the selected profile', gateway)
        self.assertNotIn('Tela 引擎尚未就绪，暂不能提交生成任务', gateway)
        self.assertIn('暂不能运行：', app)
        self.assertIn('text($("job-status"), "");', app)
        self.assertIn('Revalidate after switching between Enhance and Parameters', app)
        self.assertIn("if (hasMeta) wrapper.append(label);", app)
        self.assertIn('data-tab-panel="create"', html)
        self.assertIn('data-tab-panel="assets"', html)
        self.assertIn('data-tab-panel="enhance"', html)
        self.assertIn('data-tab-panel="params"', html)
        self.assertIn('data-tab-panel="tasks"', html)
        self.assertEqual(html.count('data-tab="'), 5)
        self.assertIn('class="mobile-tabbar"', html)
        self.assertIn('id="theme-toggle"', html)
        self.assertIn('id="job-reference-video-grid"', html)
        self.assertIn('id="job-person-images"', html)
        self.assertIn('id="job-template"', html)
        self.assertIn('id="job-ratio"', html)
        self.assertIn('id="job-side"', html)
        self.assertIn('id="job-width"', html)
        self.assertIn('id="job-height"', html)
        self.assertIn('id="job-size-preview"', html)
        self.assertIn('id="job-seconds" type="range" min="1" max="60"', html)
        self.assertIn('id="job-video-trim-all"', html)
        self.assertIn('id="job-video-trim-track"', html)
        self.assertIn('id="job-video-preview"', html)
        self.assertIn('id="job-video-seek"', html)
        self.assertIn('id="job-video-mark-start"', html)
        self.assertIn('id="job-video-mark-end"', html)
        self.assertIn('id="job-video-preview-expand"', html)
        self.assertIn('function loadReferenceVideoPreview()', app)
        self.assertIn('nudgePreviewFrame', app)
        self.assertIn('video-preview-stage.expanded', css)
        self.assertIn('function updateVideoTrimDisplay()', app)
        self.assertIn('videoTrimTrack.addEventListener("pointerdown"', app)
        self.assertIn('mode = time >= start && time <= end', app)
        self.assertIn('成片时长（1–60 秒）', html)
        self.assertIn('end - start <= 60', app)
        self.assertIn('or clip_end - clip_start > 60', gateway)
        self.assertIn('function mobileFramesForSeconds(seconds)', app)
        self.assertIn('def valid_mobile_size(value)', gateway)
        self.assertIn('max_seconds = 60', gateway)
        self.assertNotIn("renderPromptTemplates();", app[app.index("function updateJobButton()"):app.index("async function loadJobOptions()")])
        self.assertIn('$("job-mode").addEventListener("change", () => { renderPromptTemplates(); updateJobButton(); });', app)
        self.assertIn("renderPromptTemplates();\n      updateJobButton();", app)
        self.assertIn('id="job-prompt-preview"', html)
        self.assertIn('id="asset-search"', html)
        self.assertIn('data-asset-filter="video"', html)
        self.assertIn('id="asset-sort"', html)
        self.assertIn('mobile-assets-updated', app)
        self.assertIn('await loadJobOptions();', app[app.index('window.addEventListener("mobile-overview-refresh"'):])
        self.assertIn('/m/api/assets/delete', gateway)
        self.assertIn('移入回收站', ux)
        self.assertGreaterEqual(ux.count('window.dispatchEvent(new Event("mobile-overview-refresh"))'), 3)
        self.assertIn('mobileStudioApi', app)
        self.assertIn('stream_asset_media', gateway)
        self.assertIn('item.get("kind") in ("image", "video", "audio")', gateway)
        self.assertIn('Accept\": \"image/*,video/*,audio/*,application/octet-stream', gateway)
        self.assertIn('/m/api/trash/restore', gateway)
        self.assertIn('/m/api/trash/purge', gateway)
        self.assertIn('/m/api/trash/empty', gateway)
        self.assertIn('mobile_trash_empty', gateway)
        self.assertIn('trash-empty', html)
        self.assertIn('清空回收站', ux)
        self.assertIn('永久删除', ux)
        self.assertIn('audio', ux)
        self.assertIn('controlnets', gateway)
        self.assertIn('latent_upscalers', gateway)
        self.assertIn('dials', gateway)
        self.assertIn('loras_more', gateway)
        self.assertIn('job-reference-video-count', ux)
        self.assertNotIn('参考视频（必选）</label>', html)
        self.assertIn('参考视频素材（必选）', ux)
        self.assertIn('videoSelect.addEventListener("change",update)', ux)
        self.assertIn('mobile-open-asset-image', app)
        self.assertIn('preview.addEventListener("dblclick"', app)
        self.assertIn('preview.addEventListener("touchend"', app)
        self.assertIn('now - lastTouchAt < 350', app)
        self.assertIn('person-asset-label', app)
        self.assertIn('.person-asset-option > .person-asset-label input[data-asset-group="person"] { display: none !important; }', css)
        self.assertNotIn('.person-asset-option > .person-asset-label { display: none !important; }', css)
        self.assertIn('h3tela-mobile-job-preferences-v1', app)
        self.assertIn('function saveJobPreferences()', app)
        self.assertIn('function restoreJobPreferences()', app)
        self.assertIn('restoreJobPreferences();', app)
        self.assertIn('localStorage.setItem(JOB_PREFERENCES_KEY', app)
        self.assertIn('标准 · 6 秒（141/39 帧）', html)
        self.assertIn('中 · 10 秒（243/39 帧）', html)
        self.assertIn('大 · 15 秒（362/39 帧）', html)
        self.assertIn('特大 · 20 秒（481/39 帧）', html)
        self.assertIn('job-person-image-count', html)
        self.assertIn('updateReferenceSelectionCounts', app)
        self.assertIn('tab-icon-svg', html)
        self.assertIn('tab-icon-svg', css)
        self.assertIn('h3tela-mobile-static-v17', sw)
        self.assertIn('model-category', app)
        self.assertIn('id="job-longvideo-settings"', html)
        self.assertIn('id="job-refmod-settings"', html)
        self.assertIn('id="job-dial-settings"', html)
        self.assertIn('job-longvideo-settings', ux)
        self.assertIn('insertAdjacentElement("afterend",refmod)', ux)
        self.assertIn('insertAdjacentElement("afterend",dial)', ux)
        self.assertIn('modelCategoryOpenState', app)
        self.assertIn('h3tela-mobile-model-category-open-v1', app)
        self.assertIn('function saveModelCategoryOpenState()', app)
        self.assertIn('saveModelCategoryOpenState();', app)
        self.assertIn('h3tela-mobile-static-v17', (ROOT / "webui" / "mobile" / "sw.js").read_text(encoding="utf-8"))
        self.assertIn('lastAssetSignature', app)
        self.assertNotIn('new MutationObserver(init).observe(document.documentElement', ux)
        self.assertIn('id="prompt-preview-modal"', html)
        self.assertIn('prefers-color-scheme', (ROOT / "webui" / "mobile" / "style.css").read_text(encoding="utf-8"))
        self.assertIn('LOOK_GROUPS', app)
        self.assertIn('currentLookForRow', app)
        self.assertIn('/m/api/prompt-preview', app)
        self.assertIn('/api/expand', gateway)
        self.assertIn('/m/api/assets/', gateway)
        self.assertIn('stream_asset_poster', gateway)

    def test_mobile_allowlist_does_not_open_arbitrary_webui_files(self):
        self.assertFalse(build_update.allowed("webui/private.env"))
        self.assertFalse(build_update.allowed("webui/mobile/secret.log"))


if __name__ == "__main__":
    unittest.main()
