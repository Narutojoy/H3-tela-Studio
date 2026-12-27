#!/usr/bin/env python3
"""Fix Tela 0.6.0 standalone upscaler source streaming selection.

RelayVSR advertises streaming support on active_upscaler_spec(), but the CLI
and HTTP render paths previously checked only active_model_spec(). In a
standalone-upscaler render that could force read_clip() to buffer the entire
video in host RAM instead of using VideoReader.
"""
from pathlib import Path
import sys

root = Path(sys.argv[1] if len(sys.argv) > 1 else "tela-src")
targets = {
    root / "native/apps/tela/render.cpp": (
        "const bool can_stream_source =\n"
        "      live_spec.supports_streaming_source && !is_image_out && !is_latent_out && has_single_video_guide;",
        "const bool can_stream_source =\n"
        "      (live_up_spec ? live_up_spec->supports_streaming_source : live_spec.supports_streaming_source) &&\n"
        "      !is_image_out && !is_latent_out && has_single_video_guide;",
    ),
    root / "native/apps/tela/serve/http.cpp": (
        "const bool can_stream_source =\n"
        "        live_spec.supports_streaming_source && !is_image_out && has_single_video_guide;",
        "const bool can_stream_source =\n"
        "        (live_up_spec ? live_up_spec->supports_streaming_source : live_spec.supports_streaming_source) &&\n"
        "        !is_image_out && has_single_video_guide;",
    ),
}

for path, (old, new) in targets.items():
    if not path.is_file():
        raise SystemExit(f"Missing expected Tela source file: {path}")
    source = path.read_text(encoding="utf-8")
    if new in source:
        print(f"Already patched: {path.relative_to(root)}")
        continue
    count = source.count(old)
    if count != 1:
        raise SystemExit(
            f"Expected exactly one streaming-source condition in {path.relative_to(root)}, found {count}; "
            "Tela source may have changed. Refusing an unsafe patch."
        )
    path.write_text(source.replace(old, new, 1), encoding="utf-8", newline="\n")
    print(f"Patched: {path.relative_to(root)}")

# Verify both paths now prefer the upscaler's streaming capability.
for rel in ("native/apps/tela/render.cpp", "native/apps/tela/serve/http.cpp"):
    source = (root / rel).read_text(encoding="utf-8")
    if "live_up_spec ? live_up_spec->supports_streaming_source : live_spec.supports_streaming_source" not in source:
        raise SystemExit(f"Streaming upscaler verification failed: {rel}")

print("Standalone upscaler streaming-source selection verified.")
