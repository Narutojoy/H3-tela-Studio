#!/usr/bin/env python3
"""Add opt-in Tela H3 codec-retention diagnostics before building the engine.

Usage:
  python scripts/patch_codec_memory_diagnostics.py <tela-source-root>

The patch is deliberately diagnostic-only: it does not change retention decisions,
memory budgets, codec loading, sampling, or eviction behavior.
"""
from __future__ import annotations

import argparse
from pathlib import Path

MARKER = "retention_probe retain="


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count == 0 and label in source:
        return source
    if count != 1:
        raise SystemExit(f"{label}: expected one source anchor, found {count}; no file written")
    return source.replace(old, new, 1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("tela_source_root", type=Path)
    root = parser.parse_args().tela_source_root.resolve()
    target = root / "native/src/models/h3/codecs.cpp"
    if not target.is_file():
        raise SystemExit(f"Tela source file not found: {target}")

    source = target.read_text(encoding="utf-8")
    if MARKER in source and "preload_codecs skipped (reason=host_ram_insufficient" in source:
        print("Already patched; no changes.")
        return

    old_preload = '''    if (!reversible_preload_fits(paths, need, peer)) {
      degraded_reason.store("host_ram_insufficient", std::memory_order_release);
      return;
    }'''
    new_preload = '''    if (!reversible_preload_fits(paths, need, peer)) {
      degraded_reason.store("host_ram_insufficient", std::memory_order_release);
      const os::HostBudget b = cuda::probe_host_budget(paths.device);
      log("codecs",
          std::format("preload_codecs skipped (reason=host_ram_insufficient need_gib={:.2f} avail_gib={:.2f} "
                      "total_gib={:.2f} peer_gib={:.2f})",
                      double(need) / double(std::size_t(1) << 30),
                      double(b.avail_bytes) / double(std::size_t(1) << 30),
                      double(b.total_bytes) / double(std::size_t(1) << 30),
                      double(peer) / double(std::size_t(1) << 30)));
      return;
    }'''
    source = replace_once(source, old_preload, new_preload, "preload_all diagnostic")

    old_eval = '''    commit_retention_status(ev, preload);
    return ev.retain;
  }

  bool can_preload() const noexcept {'''
    new_eval = '''    commit_retention_status(ev, preload);
    const char* retain_label = "unknown";
    switch (ev.retain) {
      case vram::CodecRetain::keep: retain_label = "keep"; break;
      case vram::CodecRetain::host_ram_insufficient: retain_label = "host_ram_insufficient"; break;
      case vram::CodecRetain::vram_tight: retain_label = "vram_tight"; break;
      case vram::CodecRetain::oneshot: retain_label = "oneshot"; break;
    }
    log("codecs",
        std::format("retention_probe retain={} preload={} need_gib={:.2f} avail_gib={:.2f} "
                    "total_gib={:.2f} pin_free_gib={:.2f} budget_cap_gib={:.2f}",
                    retain_label, preload ? 1 : 0,
                    double(ev.extra_ram) / double(std::size_t(1) << 30),
                    double(ev.budget.avail_bytes) / double(std::size_t(1) << 30),
                    double(ev.budget.total_bytes) / double(std::size_t(1) << 30),
                    double(ev.budget.pin_free_bytes) / double(std::size_t(1) << 30),
                    double(ev.budget.budget_cap_bytes) / double(std::size_t(1) << 30)));
    return ev.retain;
  }

  bool can_preload() const noexcept {'''
    source = replace_once(source, old_eval, new_eval, "retention_probe diagnostic")

    old_finish = '''  const vram::CodecRetain retain = impl_->eval_retention();
  if (retain != vram::CodecRetain::keep) {'''
    new_finish = '''  const vram::CodecRetain retain = impl_->eval_retention();
  const os::HostBudget host = cuda::probe_host_budget(impl_->device);
  log("codecs",
      std::format("finish_encode_state retain={} text_resident={} host_avail_gib={:.2f} "
                  "host_total_gib={:.2f} text_est_gib={:.2f}",
                  static_cast<int>(retain), impl_->has_resident_text() ? 1 : 0,
                  double(host.avail_bytes) / double(std::size_t(1) << 30),
                  double(host.total_bytes) / double(std::size_t(1) << 30),
                  double(impl_->text_est_bytes) / double(std::size_t(1) << 30)));
  if (retain != vram::CodecRetain::keep) {'''
    source = replace_once(source, old_finish, new_finish, "finish_encode diagnostic")

    target.write_text(source, encoding="utf-8", newline="\n")
    print(f"Patched diagnostic-only logs: {target}")


if __name__ == "__main__":
    main()
