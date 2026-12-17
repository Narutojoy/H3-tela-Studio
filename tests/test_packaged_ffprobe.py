import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    app = Path(sys.argv[1]).resolve()
    ffmpeg_dir = app / "ffmpeg"
    ffmpeg = ffmpeg_dir / "ffmpeg.exe"
    ffprobe = ffmpeg_dir / "ffprobe.exe"
    python = app / "python" / "python.exe"
    for required in (ffmpeg, ffprobe, python):
        if not required.is_file():
            raise SystemExit(f"Missing packaged runtime: {required}")

    system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    path_entries = [str(ffmpeg_dir), str(app / "bin"), str(system_root / "System32")]
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(path_entries)

    with tempfile.TemporaryDirectory(prefix="h3-ffprobe-smoke-") as temp:
        sample = Path(temp) / "probe-smoke.mp4"
        subprocess.run([
            str(ffmpeg), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=black:s=320x240:r=24",
            "-t", "2.5", "-an", "-c:v", "mpeg4", str(sample)
        ], check=True, env=env, capture_output=True, text=True)
        raw = subprocess.run([
            str(ffprobe), "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(sample)
        ], check=True, env=env, capture_output=True, text=True).stdout.strip()
        duration = float(raw)
        if not 2.0 <= duration <= 3.0:
            raise SystemExit(f"Packaged ffprobe returned unexpected duration: {duration}")

        code = (
            "import sys; "
            f"sys.path.insert(0, {str(app / 'webui')!r}); "
            "import server; "
            f"m=server.probe({str(sample)!r}); "
            "print(m); "
            "assert 2.0 <= float(m.get('duration') or 0) <= 3.0, m"
        )
        result = subprocess.run(
            [str(python), "-c", code], cwd=app, env=env,
            capture_output=True, text=True
        )
        if result.returncode:
            raise SystemExit(
                "Packaged server.probe failed.\n"
                + result.stdout + "\n" + result.stderr
            )
        print("Packaged ffmpeg generated sample:", sample.stat().st_size, "bytes")
        print("Packaged ffprobe duration:", duration)
        print("Packaged Python server.probe:", result.stdout.strip())
        print("Packaged FFmpeg/FFprobe runtime smoke test passed.")


if __name__ == "__main__":
    main()
