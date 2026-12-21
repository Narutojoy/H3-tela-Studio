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

# Remove the upstream rejection only after restoring the 2.0 stage-one window sampler and stage-two full-step handoff.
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

# Keep the cross-translation-unit declaration in sync with the definition.
replace_once(
    "native/src/models/h3/pipeline/internal.h",
    "                               const engine::GazeSet* gazes, double gaze_ms, std::size_t eff_budget_bytes,\n"
    "                               cudaStream_t stream, RenderState& s, engine::RenderResult& out);",
    "                               const engine::GazeSet* gazes, double gaze_ms, std::size_t eff_budget_bytes,\n"
    "                               int stop_after_step, cudaStream_t stream, RenderState& s, engine::RenderResult& out);"
)

# Pass the stage-specific stop step explicitly. The stage-two handoff must pass 0;
# s.two_stage.active remains true during stage two and cannot identify the stage.
replace_once(
    "native/src/models/h3/pipeline/encode.cpp",
    "                               const engine::GazeSet* gazes, double gaze_ms, std::size_t eff_budget_bytes,\n"
    "                               cudaStream_t stream, RenderState& s, engine::RenderResult& out) {",
    "                               const engine::GazeSet* gazes, double gaze_ms, std::size_t eff_budget_bytes,\n"
    "                               int stop_after_step, cudaStream_t stream, RenderState& s, engine::RenderResult& out) {"
)
replace_once(
    "native/src/models/h3/pipeline/encode.cpp",
    "  const int steps = std::max(1, int(s.wpacked.base_request.sigmas.size()) - 1);\n"
    "  s.window_schedule = engine::resolve_window_schedule(opts.window_blend, steps, has_guide);\n",
    "  const int steps = std::max(1, int(s.wpacked.base_request.sigmas.size()) - 1);\n"
    "  const int window_steps = stop_after_step > 0 ? std::min(steps, stop_after_step) : steps;\n"
    "  s.window_schedule = engine::resolve_window_schedule(opts.window_blend, window_steps, has_guide);\n"
)
replace_once(
    "native/src/models/h3/pipeline/encode.cpp",
    "                  s.window_schedule.seq_steps, steps, carry_tok, carry_f));\n",
    "                  s.window_schedule.seq_steps, window_steps, carry_tok, carry_f));\n"
)
replace_once(
    "native/src/models/h3/pipeline/encode.cpp",
    "  pack_request_from_encoded(opts, model, codecs, cond.source(), cond.has_guide, cond.is_pcrg,\n"
    "                            cond.gazes ? &*cond.gazes : nullptr, cond.gaze_ms, eff_budget_bytes, stream, s, out);\n"
    "  const bool stage1_two = s.two_stage.active;\n"
    "  const int stop_step = stage1_two ? s.two_stage.stage1_stop_after_step : opts.stop_after_step;\n",
    "  const bool stage1_two = s.two_stage.active;\n"
    "  const int stop_step = stage1_two ? s.two_stage.stage1_stop_after_step : opts.stop_after_step;\n"
    "  pack_request_from_encoded(opts, model, codecs, cond.source(), cond.has_guide, cond.is_pcrg,\n"
    "                            cond.gazes ? &*cond.gazes : nullptr, cond.gaze_ms, eff_budget_bytes, stop_step, stream, s, out);\n"
)
replace_once(
    "native/src/models/h3/pipeline/upscale.cpp",
    "                            s.stage2_gazes ? &*s.stage2_gazes : nullptr, s.stage2_gaze_ms, eff_budget, stream, s, out);",
    "                            s.stage2_gazes ? &*s.stage2_gazes : nullptr, s.stage2_gaze_ms, eff_budget, 0, stream, s, out);"
)

# Restore the 2.0 split-stage terminal-state invariant. At the final stage-1
# step the denoised prediction is the handoff latent; do not advance it through
# the ordinary sampler update to the next sigma.
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "      eval_stage(eval_idx + 1, ctx.evals[std::size_t(eval_idx + 1)], b.denoised);\\n"
    "      steps::linear(b.x, b.denoised, b.res_prev, nullptr, nullptr, ctx.win_floats, coeffs, stream);",
    "      eval_stage(eval_idx + 1, ctx.evals[std::size_t(eval_idx + 1)], b.denoised);\\n"
    "      const bool stop_here = base.stop_after_step > 0 && step + 1 == ctx.steps;\\n"
    "      if (!stop_here)\\n"
    "        steps::linear(b.x, b.denoised, b.res_prev, nullptr, nullptr, ctx.win_floats, coeffs, stream);\\n"
    "      else\\n"
    "        CUDA_CHECK(cudaMemcpyAsync(b.x, b.denoised, ctx.win_floats * sizeof(float), cudaMemcpyDeviceToDevice, stream));"
)
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "    } else {\\n"
    "      if (coeffs.c_eps != 0.f) stage_phase1_step_noise(b, base, ctx, win, step, st, stream);\\n"
    "      steps::linear(b.x, b.denoised, hist.d1(step), hist.d2(step), coeffs.c_eps != 0.f ? b.latents.step_noise : nullptr,\\n"
    "                    ctx.win_floats, coeffs, stream);",
    "    } else {\\n"
    "      const bool stop_here = base.stop_after_step > 0 && step + 1 == ctx.steps;\\n"
    "      if (!stop_here) {\\n"
    "        if (coeffs.c_eps != 0.f) stage_phase1_step_noise(b, base, ctx, win, step, st, stream);\\n"
    "        steps::linear(b.x, b.denoised, hist.d1(step), hist.d2(step), coeffs.c_eps != 0.f ? b.latents.step_noise : nullptr,\\n"
    "                      ctx.win_floats, coeffs, stream);\\n"
    "      } else {\\n"
    "        CUDA_CHECK(cudaMemcpyAsync(b.x, b.denoised, ctx.win_floats * sizeof(float), cudaMemcpyDeviceToDevice, stream));\\n"
    "      }"
)
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "    if (sub) {\\n"
    "      d1_video = acc_video;\\n"
    "      d1_audio = acc_audio;\\n"
    "      const StepCoeffs sc = substep_coeffs(base.sampler, base.sigmas, step);\\n"
    "      for (std::size_t i = 0; i < ctx.total_v_floats; ++i) x_mid_video[i] = sc.c_x * x_video[i] + sc.w0 * d1_video[i];\\n"
    "      for (std::size_t i = 0; i < ctx.total_a_floats; ++i) x_mid_audio[i] = sc.c_x * x_audio[i] + sc.w0 * d1_audio[i];\\n"
    "      eval_joint_stage(eval_idx + 1, ctx.evals[std::size_t(eval_idx + 1)], x_mid_video, x_mid_audio, seam_sum, seam_max, seam_pairs);\\n"
    "      apply_host_step(base, ctx, step, step_coeffs(base.sampler, base.sigmas, step, base.shift_video),\\n"
    "                      acc_video, acc_audio, &d1_video, &d1_audio, x_video, x_audio);\\n"
    "    } else {\\n"
    "      apply_host_step(base, ctx, step, step_coeffs(base.sampler, base.sigmas, step, base.shift_video),\\n"
    "                      acc_video, acc_audio, nullptr, nullptr, x_video, x_audio);\\n"
    "    }",
    "    const bool stop_here = base.stop_after_step > 0 && step + 1 == ctx.steps;\\n"
    "    if (stop_here) {\\n"
    "      x_video = acc_video;\\n"
    "      x_audio = acc_audio;\\n"
    "    } else if (sub) {\\n"
    "      d1_video = acc_video;\\n"
    "      d1_audio = acc_audio;\\n"
    "      const StepCoeffs sc = substep_coeffs(base.sampler, base.sigmas, step);\\n"
    "      for (std::size_t i = 0; i < ctx.total_v_floats; ++i) x_mid_video[i] = sc.c_x * x_video[i] + sc.w0 * d1_video[i];\\n"
    "      for (std::size_t i = 0; i < ctx.total_a_floats; ++i) x_mid_audio[i] = sc.c_x * x_audio[i] + sc.w0 * d1_audio[i];\\n"
    "      eval_joint_stage(eval_idx + 1, ctx.evals[std::size_t(eval_idx + 1)], x_mid_video, x_mid_audio, seam_sum, seam_max, seam_pairs);\\n"
    "      apply_host_step(base, ctx, step, step_coeffs(base.sampler, base.sigmas, step, base.shift_video),\\n"
    "                      acc_video, acc_audio, &d1_video, &d1_audio, x_video, x_audio);\\n"
    "    } else {\\n"
    "      apply_host_step(base, ctx, step, step_coeffs(base.sampler, base.sigmas, step, base.shift_video),\\n"
    "                      acc_video, acc_audio, nullptr, nullptr, x_video, x_audio);\\n"
    "    }"
)
# Match the proven 2.0 window sampler: preserve full sigma arrays in the
# per-window requests, while bounding WindowContext steps/evals and progress
# to stage 1. The stage-two handoff uses a full schedule and stop_after_step=0.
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
    '  if (base.stop_after_step > 0)\n'
    '    throw std::runtime_error("sampler: render_windowed does not support --stop-after-step; pass --window-frames 0");\n',
    ""
)
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "  const int steps = int(base.sigmas.size()) - 1;\n"
    '  if (steps < 1) throw std::runtime_error("sampler: render_windowed needs at least 2 sigmas");\n\n'
    "  const int eval_count = nfe_count(base.sampler, base.sigmas);\n",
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
    "    s.request.stop_after_step = 0;\n  } else {\n    s.wpacked.base_request.dwd_adapter = opts.dwd_adapter;\n    s.wpacked.base_request.stop_after_step = 0;\n",
    "    s.request.stop_after_step = 0; // H3_20_STAGE2_FULL_STEPS\n  } else {\n    s.wpacked.base_request.dwd_adapter = opts.dwd_adapter;\n    s.wpacked.base_request.stop_after_step = 0; // H3_20_STAGE2_FULL_STEPS\n"
)


# Emit compact latent statistics at the windowed -> latent-upscaler -> stage-2
# boundaries. This distinguishes bad window aggregation from upscaler/output
# corruption without dumping tensor contents.
replace_once(
    "native/src/models/h3/pipeline/upscale.cpp",
    """  const auto up_t0 = Clock::now();
  std::vector<float> video_up;
""",
    """  const auto up_t0 = Clock::now();
  auto log_latent_stats = [](const char* label, std::span<const float> values) {
    std::size_t nonfinite = 0;
    float lo = 0.f, hi = 0.f;
    double sum_sq = 0.0;
    bool have_finite = false;
    for (float v : values) {
      if (!std::isfinite(v)) { ++nonfinite; continue; }
      if (!have_finite) { lo = hi = v; have_finite = true; }
      else { lo = std::min(lo, v); hi = std::max(hi, v); }
      sum_sq += double(v) * double(v);
    }
    const double rms = have_finite && values.size() > nonfinite
                           ? std::sqrt(sum_sq / double(values.size() - nonfinite)) : 0.0;
    log("latent_handoff", std::format("{} count={} nonfinite={} min={:.6g} max={:.6g} rms={:.6g}",
                                     label, values.size(), nonfinite, lo, hi, rms));
  };
  log_latent_stats("stage1_window_output", lr_video);
  std::vector<float> video_up;
"""
)
replace_once(
    "native/src/models/h3/pipeline/upscale.cpp",
    """    s.upscale_ms = since_ms(up_t0);
""",
    """    s.upscale_ms = since_ms(up_t0);
    log_latent_stats("latent_upscaler_output", video_up);
"""
)
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    """  plan::sync(model.plan);
  if (model.ref_lora) model.ref_lora->sync();
  gpu::sync_download(stream);
""",
    """  plan::sync(model.plan);
  if (model.ref_lora) model.ref_lora->sync();
  gpu::sync_download(stream);
  std::size_t nonfinite = 0;
  float latent_min = 0.f, latent_max = 0.f;
  double latent_sum_sq = 0.0;
  bool have_finite = false;
  for (float v : x_video) {
    if (!std::isfinite(v)) { ++nonfinite; continue; }
    if (!have_finite) { latent_min = latent_max = v; have_finite = true; }
    else { latent_min = std::min(latent_min, v); latent_max = std::max(latent_max, v); }
    latent_sum_sq += double(v) * double(v);
  }
  const double latent_rms = have_finite && x_video.size() > nonfinite
                                ? std::sqrt(latent_sum_sq / double(x_video.size() - nonfinite)) : 0.0;
  log("windowed_output_stats", std::format("count={} nonfinite={} min={:.6g} max={:.6g} rms={:.6g}",
                                           x_video.size(), nonfinite, latent_min, latent_max, latent_rms));
"""
)

print("Applied windowed latent split patch to Tela 0.5.24 source.")
