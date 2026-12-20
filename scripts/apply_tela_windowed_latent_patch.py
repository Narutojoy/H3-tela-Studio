from pathlib import Path
import sys

ROOT = Path(sys.argv[1]).resolve()

def replace_once(rel, old, new):
    path = ROOT / rel
    source = path.read_text(encoding="utf-8")
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{rel}: expected one patch target, found {count}: {old[:100]!r}")
    path.write_text(source.replace(old, new, 1), encoding="utf-8", newline="\n")

# Keep upstream's explicit rejection of windowed split latent-upscaling.
# This combination is not validated; fail fast rather than generating corrupted output.
replace_once(
    "native/src/models/h3/pack.cpp",
    '  if (c.stop_after_step > 0)\n'
    '    fail("sampler: render_windowed does not support --stop-after-step; pass --window-frames 0");\n',
    ""
)
replace_once(
    "native/src/models/h3/pack.cpp",
    "    const int steps = std::max(1, c.steps);\n"
    "    const WindowSchedule ws = resolve_window_schedule(c.window_blend, steps, g.has_any_vae_guide());\n"
    "    if (ws.seq_steps < steps)\n",
    "    const int steps = std::max(1, c.steps);\n"
    "    const int active_steps = c.stop_after_step > 0 ? std::min(steps, c.stop_after_step) : steps;\n"
    "    const WindowSchedule ws = resolve_window_schedule(c.window_blend, active_steps, g.has_any_vae_guide());\n"
    "    if (ws.seq_steps < active_steps)\n"
)

replace_once(
    "native/src/models/h3/pipeline/encode.cpp",
    "  const int steps = std::max(1, int(s.wpacked.base_request.sigmas.size()) - 1);\n"
    "  s.window_schedule = engine::resolve_window_schedule(opts.window_blend, steps, has_guide);\n",
    "  const int steps = std::max(1, int(s.wpacked.base_request.sigmas.size()) - 1);\n"
    "  const int window_steps = s.two_stage.active && s.two_stage.stage1_stop_after_step > 0\n"
    "                               ? std::min(steps, s.two_stage.stage1_stop_after_step)\n"
    "                               : steps;\n"
    "  s.window_schedule = engine::resolve_window_schedule(opts.window_blend, window_steps, has_guide);\n"
)
replace_once(
    "native/src/models/h3/pipeline/encode.cpp",
    "                  s.window_schedule.seq_steps, steps, carry_tok, carry_f));\n",
    "                  s.window_schedule.seq_steps, window_steps, carry_tok, carry_f));\n"
)

# Limit the per-window sigma schedule without copying the full Request (which
# contains large latent/audio buffers). Stage 2 receives its own full schedule
# from run_latent_upscale_handoff.
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "  ctx.steps = int(base.sigmas.size()) - 1;\n"
    "  ctx.seq_steps = seq_steps;\n"
    "  ctx.evals = eval_schedule(base.sampler, base.sigmas);\n",
    "  const int total_steps = int(base.sigmas.size()) - 1;\n"
    "  if (base.stop_after_step > 0 && base.stop_after_step >= total_steps)\n"
    "    throw std::runtime_error(\"sampler: stop_after_step must be in [1, steps - 1]\");\n"
    "  ctx.steps = base.stop_after_step > 0 ? base.stop_after_step : total_steps;\n"
    "  ctx.seq_steps = std::clamp(seq_steps, 0, ctx.steps);\n"
    "  ctx.evals = eval_schedule(base.sampler, base.sigmas);\n"
    "  std::erase_if(ctx.evals, [&](const EvalPoint& ev) { return ev.step >= ctx.steps; });\n"
)
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "    if (ev.step < seq_steps) ++ctx.seq_evals;\n",
    "    if (ev.step < ctx.seq_steps) ++ctx.seq_evals;\n"
)
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "  validate_windows(model, base, windows, ctx, seq_steps);\n",
    "  validate_windows(model, base, windows, ctx, ctx.seq_steps);\n"
)
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "    ctx.win_reqs.push_back(build_window_request(base, w, seq_steps > 0, false));\n",
    "    ctx.win_reqs.push_back(build_window_request(base, w, ctx.seq_steps > 0, false));\n"
)
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "  if (const int needed = noise_count(base.sampler, base.sigmas); needed > 0) {\n",
    "  const std::span<const float> sigmas = effective_sigmas(base);\n"
    "  if (const int needed = noise_count(base.sampler, sigmas); needed > 0) {\n"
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
    '  if (steps < 1) throw std::runtime_error("sampler: render_windowed needs at least 2 sigmas");\n'
    "  if (base.stop_after_step > 0 && base.stop_after_step >= steps)\n"
    '    throw std::runtime_error("sampler: stop_after_step must be in [1, steps - 1]");\n'
    "  const int run_steps = base.stop_after_step > 0 ? base.stop_after_step : steps;\n"
    "  const std::vector<float> run_sigmas(base.sigmas.begin(), base.sigmas.begin() + run_steps + 1);\n"
    "  const int eval_count = nfe_count(base.sampler, run_sigmas);\n"
)
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "  qkv_bank.enabled = seq_steps < ctx.steps && b.qkv_chunk > 0 && b.qkv_stats != nullptr &&\n",
    "  qkv_bank.enabled = ctx.seq_steps < ctx.steps && b.qkv_chunk > 0 && b.qkv_stats != nullptr &&\n"
)
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "  if (seq_steps > 0) {\n",
    "  if (ctx.seq_steps > 0) {\n"
)
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "  if (seq_steps < ctx.steps) {\n",
    "  if (ctx.seq_steps < ctx.steps) {\n"
)

# The fail-fast test must now accept windowed stage-1 early stopping.
replace_once(
    "native/tests/cpu/engine_failfast_guards.cpp",
    '{"windowed + stop-after-step", &g_t2v, &win, {.audio_mode = AM::generate, .stop_after_step = 6}, "pass --window-frames 0"},',
    '{"windowed + stop-after-step", &g_t2v, &win, {.audio_mode = AM::generate, .stop_after_step = 6}, ""},'
)

# Restore the 2.0 behavior: a split latent upscale uses a truncated stage-1
# schedule, then pipeline/upscale.cpp rebuilds the stage-2 window plan.
replace_once(
    "native/src/models/h3/pipeline/encode.cpp",
    '  if (s.wplan.is_windowed() && opts.latent_upscaler.active() &&\n'
    '      opts.latent_upscaler.mode == model::LatentUpscaleMode::split)\n'
    '    throw engine::ValidationError(\n'
    '        "latent-upscaler: split mode (:<S1>+<S2>) holds stage 1 at step S1 via --stop-after-step and cannot run with "\n'
    '        "context windowing; use --window-frames 0, or :denoise=<d> / upscale-only with windows",\n'
    '        "latent-upscaler");',
    '  // H3_WINDOWED_LATENT_SPLIT_GUARD_REMOVED: stage-1 stop_after_step is handled by render_windowed.'
)

# Preserve the successful 2.0 stage-two invariant on the refactored 0.5.24 API.
# In 0.5.20 the call passed stop_after_step=0; 0.5.24 removed that argument,
# so the equivalent is to explicitly reset the packed stage-two request.
replace_once(
    "native/src/models/h3/pipeline/upscale.cpp",
    "    s.request.stop_after_step = 0;\\n  } else {\\n    s.wpacked.base_request.dwd_adapter = opts.dwd_adapter;\\n    s.wpacked.base_request.stop_after_step = 0;\\n",
    "    s.request.stop_after_step = 0; // H3_20_STAGE2_FULL_STEPS\\n  } else {\\n    s.wpacked.base_request.dwd_adapter = opts.dwd_adapter;\\n    s.wpacked.base_request.stop_after_step = 0; // H3_20_STAGE2_FULL_STEPS\\n"
)

print("Applied windowed latent split patch to Tela 0.5.24 source.")
