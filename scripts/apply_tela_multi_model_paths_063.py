from pathlib import Path
import sys

ROOT = Path(sys.argv[1]).resolve()
TARGET = ROOT / "native" / "src" / "core" / "parse.h"
if not TARGET.is_file():
    raise SystemExit(f"Tela source file not found: {TARGET}")
source = TARGET.read_text(encoding="utf-8")
if 'os::env_var("TELA_MODEL_PATHS")' in source:
    print("TELA_MODEL_PATHS support already present.")
    raise SystemExit(0)
old = '''  std::vector<ModelRoot> candidates = {{writable_models_dir(), "tela"}};
  const std::string comfy_raw = os::env_var("COMFYUI_MODELS");'''
new = '''  std::vector<ModelRoot> candidates = {{writable_models_dir(), "tela"}};

  // Additional read-only roots supplied by H3-tela Studio.
  // One path per line: PATH separators are ambiguous on Windows drive letters.
  const std::string extra_raw = os::env_var("TELA_MODEL_PATHS");
  for (std::size_t start = 0; start < extra_raw.size();) {
    const std::size_t end = extra_raw.find('\\n', start);
    const std::string_view line = trim_env_value(
        std::string_view(extra_raw).substr(start, end == std::string::npos ? end : end - start));
    if (!line.empty()) {
      const std::string low = ascii_lower(line);
      if (low != "off" && low != "none")
        candidates.push_back({normalize_comfy_models(expand_trimmed_env_path(line)), "extra"});
    }
    if (end == std::string::npos) break;
    start = end + 1;
  }

  const std::string comfy_raw = os::env_var("COMFYUI_MODELS");'''
if source.count(old) != 1:
    raise SystemExit(f"parse.h patch anchor expected once, found {source.count(old)}")
TARGET.write_text(source.replace(old, new, 1), encoding="utf-8", newline="\n")
print("Applied Tela 0.6.3 multi-model-path patch.")
