#!/usr/bin/env python3
"""Avoid double-reserving image/video refs in Tela 0.6.0 HTTP rendering.

read_clip()/read_picture() already perform their own host-memory admission
checks while allocating decoded RGB buffers. Holding an HTTP ref_grant for
those same buffers makes the nested checks count the same memory twice and
can also keep the ledger in a shared reservation scope during the nested
check. Keep the HTTP grant for audio refs, whose PCM reader has no equivalent
internal host-memory admission check.
"""
from pathlib import Path
import sys

root = Path(sys.argv[1] if len(sys.argv) > 1 else "tela-src")
target = root / "native/apps/tela/serve/http.cpp"
if not target.is_file():
    raise SystemExit(f"Missing expected Tela source file: {target}")

source = target.read_text(encoding="utf-8")
start_marker = "std::size_t estimate_refs_host_bytes(const RefBundle& refs, int frames, double clip_target_fps) {"
end_marker = "\n}\n\nRenderResult execute_render("
start = source.find(start_marker)
if start < 0:
    # Idempotent verification path: recognize the intended patched function.
    if ("// Video and image refs are admitted by read_clip()/read_picture()." in source
            and "for (const fs::path& a : refs.audios)" in source):
        print("Already patched: native/apps/tela/serve/http.cpp")
        raise SystemExit(0)
    raise SystemExit("Could not find the expected estimate_refs_host_bytes() function; refusing an unsafe patch.")

end = source.find(end_marker, start)
if end < 0:
    raise SystemExit("Could not find the end of estimate_refs_host_bytes(); refusing an unsafe patch.")
current_fn = source[start:end]
if ("// Video and image refs are admitted by read_clip()/read_picture()." in current_fn
        and "for (const fs::path& a : refs.audios)" in current_fn
        and "refs.guides" not in current_fn and "refs.sheets" not in current_fn):
    print("Already patched: native/apps/tela/serve/http.cpp")
    raise SystemExit(0)

replacement = """std::size_t estimate_refs_host_bytes(const RefBundle& refs, int frames, double clip_target_fps) {\n  (void)frames;\n  (void)clip_target_fps;
  std::size_t total = 0;
  std::error_code ec;
  // Video and image refs are admitted by read_clip()/read_picture() while
  // their decoded RGB buffers are allocated. Reserving them here as well
  // double-counts the same memory in the nested Ledger checks.
  for (const fs::path& a : refs.audios) {
    ec.clear();
    const auto sz = fs::file_size(a, ec);
    if (!ec && sz > 0) total = vram::sat_add(total, std::size_t(sz) * 2u);
  }
  return total;"""

updated = source[:start] + replacement + source[end:]
if updated == source:
    raise SystemExit("Patch produced no source change.")
target.write_text(updated, encoding="utf-8", newline="\n")

verified = target.read_text(encoding="utf-8")
fn_start = verified.find(start_marker)
fn_end = verified.find(end_marker, fn_start)
if fn_start < 0 or fn_end < 0:
    raise SystemExit("Patched estimate_refs_host_bytes() could not be re-read.")
fn = verified[fn_start:fn_end]
if "for (const fs::path& a : refs.audios)" not in fn or "refs.guides" in fn or "refs.sheets" in fn:
    raise SystemExit("Verification failed: HTTP outer reservation still includes non-audio refs.")
if "read_clip()/read_picture()" not in fn:
    raise SystemExit("Verification failed: rationale comment missing.")

print("Patched: native/apps/tela/serve/http.cpp")
print("Verified: HTTP outer reservation now covers audio refs only.")
