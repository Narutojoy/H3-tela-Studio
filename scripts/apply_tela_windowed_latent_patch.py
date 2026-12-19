from pathlib import Path
import sys

ROOT = Path(sys.argv[1]).resolve()

def replace_once(rel, old, new):
    path = ROOT / rel
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{rel}: expected one patch target, found {count}: {old[:100]!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")

# Windowed validation must permit the stage-1 early stop used by latent split mode.
replace_once(
    "native/src/models/h3/pack.cpp",
    '  if (c.stop_after_step > 0)\n'
    '    fail("sampler: render_windowed does not support --stop-after-step; pass --window-frames 0");\n',
    ""
)

replace_once(
    "native/src/models/h3/pipeline/encode.cpp",
    '  if (s.wplan.is_windowed() && opts.latent_upscaler.active() &&\n'
    '      opts.latent_upscaler.mode == model::LatentUpscaleMode::split)\n'
    '    throw engine::ValidationError(\n'
    '        "latent-upscaler: split mode (:<S1>+<S2>) holds stage 1 at step S1 via --stop-after-step and cannot run with "\n'
    '        "context windowing; use --window-frames 0, or :denoise=<d> / upscale-only with windows",\n'
    '        "latent-upscaler");\n',
    ""
)

# Windowed rendering uses the same truncated sigma schedule as single-pass early-stop.
# Use spans so large latent buffers are never copied just to shorten the schedule.
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "Request build_window_request(const Request& base, const ContextWindow& win, bool with_pins, bool full_buffers) {",
    'std::span<const float> effective_sigmas(const Request& base) {\n'
    '  if (base.stop_after_step <= 0)\n'
    '    return {base.sigmas.data(), base.sigmas.size()};\n'
    '  const int total_steps = int(base.sigmas.size()) - 1;\n'
    '  if (base.stop_after_step >= total_steps)\n'
    '    throw std::runtime_error("sampler: stop_after_step must be in [1, steps - 1]");\n'
    '  return {base.sigmas.data(), std::size_t(base.stop_after_step) + 1};\n'
    '}\n\n'
    'Request build_window_request(const Request& base, const ContextWindow& win, bool with_pins, bool full_buffers) {'
)

replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "  r.sigmas = base.sigmas;\n",
    "  const std::span<const float> sigmas = effective_sigmas(base);\n"
    "  r.sigmas.assign(sigmas.begin(), sigmas.end());\n"
)

replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "  ctx.steps = int(base.sigmas.size()) - 1;\n"
    "  ctx.seq_steps = seq_steps;\n"
    "  ctx.evals = eval_schedule(base.sampler, base.sigmas);\n",
    "  const std::span<const float> sigmas = effective_sigmas(base);\n"
    "  ctx.steps = int(sigmas.size()) - 1;\n"
    "  ctx.seq_steps = seq_steps;\n"
    "  ctx.evals = eval_schedule(base.sampler, sigmas);\n"
)

replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "  const bool need_step_noise = noise_count(base.sampler, base.sigmas) > 0;\n",
    "  const std::span<const float> sigmas = effective_sigmas(base);\n"
    "  const bool need_step_noise = noise_count(base.sampler, sigmas) > 0;\n"
)

replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    '  if (base.stop_after_step > 0)\n'
    '    throw std::runtime_error("sampler: render_windowed does not support --stop-after-step; pass --window-frames 0");\n',
    ""
)

replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "  const int steps = int(base.sigmas.size()) - 1;\n"
    '  if (steps < 1) throw std::runtime_error("sampler: render_windowed needs at least 2 sigmas");\n\n'
    "  const int eval_count = nfe_count(base.sampler, base.sigmas);\n",
    "  const std::span<const float> sigmas = effective_sigmas(base);\n"
    "  const int steps = int(sigmas.size()) - 1;\n"
    '  if (steps < 1) throw std::runtime_error("sampler: render_windowed needs at least 2 sigmas");\n\n'
    "  const int eval_count = nfe_count(base.sampler, sigmas);\n"
)

# The old fail-fast test asserted that windowed early-stop was forbidden.
replace_once(
    "native/tests/cpu/engine_failfast_guards.cpp",
    '{"windowed + stop-after-step", &g_t2v, &win, {.audio_mode = AM::generate, .stop_after_step = 6}, "pass --window-frames 0"},',
    '{"windowed + stop-after-step", &g_t2v, &win, {.audio_mode = AM::generate, .stop_after_step = 6}, ""},'
)

print("Applied windowed latent split patch to Tela 0.5.24 source.")
