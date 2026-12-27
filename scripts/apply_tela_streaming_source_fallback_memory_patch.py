#!/usr/bin/env python3
"""Release resident codec memory before the non-streaming video-source fallback.

Tela 0.6.0 may defer loading a video guide when the probed model spec advertises
streaming-source support. The live engine can still report that streaming is
unavailable; in that case execute_render() falls back to read_clip() after the
model has already been loaded. Drop codec residency before allocating the full
decoded RGB clip so the clip admission check sees the reclaimed host RAM.
"""
from pathlib import Path
import sys

root = Path(sys.argv[1] if len(sys.argv) > 1 else "tela-src")
target = root / "native/apps/tela/serve/http.cpp"
if not target.is_file():
    raise SystemExit(f"Missing expected Tela source file: {target}")

source = target.read_text(encoding="utf-8")
marker = "video source fallback: runtime model does not support streaming; releasing codec residency before buffered read"
if marker in source:
    print("Already patched: native/apps/tela/serve/http.cpp")
    raise SystemExit(0)

old = """    } else if (pre_stream_source && !refs.guides.empty()) {
      media.clips.push_back(engine::read_clip(refs.guides[0].path, job.frames > 0 ? job.frames + 32 : 0,
                                              standalone_http_upscale ? 0.0 : 24.0));
      media.guide_views = make_guide_views(media.clips, refs.guides);
    }"""
new = """    } else if (pre_stream_source && !refs.guides.empty()) {
      // The pre-probed spec may advertise streaming while the live engine cannot stream this request.
      // This fallback decodes the whole clip after model load, so release resident codecs first.
      log("serve", "video source fallback: runtime model does not support streaming; releasing codec residency before buffered read");
      if (tela_free_vram(st.engine)) throw std::runtime_error(tela_error(st.engine));
      st.vram_resident.store(false, std::memory_order_release);
      media.clips.push_back(engine::read_clip(refs.guides[0].path, job.frames > 0 ? job.frames + 32 : 0,
                                              standalone_http_upscale ? 0.0 : 24.0));
      media.guide_views = make_guide_views(media.clips, refs.guides);
    }"""

count = source.count(old)
if count != 1:
    raise SystemExit(f"Expected exactly one buffered video fallback anchor, found {count}; no file written.")

updated = source.replace(old, new, 1)
target.write_text(updated, encoding="utf-8", newline="\n")

verified = target.read_text(encoding="utf-8")
if verified.count(marker) != 1 or "tela_free_vram(st.engine)" not in verified:
    raise SystemExit("Patch verification failed.")
print("Patched and verified: native/apps/tela/serve/http.cpp")
