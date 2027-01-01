from pathlib import Path
import sys

ROOT = Path(sys.argv[1]).resolve()


def replace_once(rel, old, new):
    path = ROOT / rel
    source = path.read_text(encoding="utf-8")
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{rel}: expected one patch target, found {count}: {old[:120]!r}")
    path.write_text(source.replace(old, new, 1), encoding="utf-8", newline="\n")


# pack.cpp: allow a bounded stage-1 schedule when rendering windows.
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

# Keep the cross-translation-unit signature in sync with the stage-specific stop.
replace_once(
    "native/src/models/h3/pipeline/internal.h",
    "                               const engine::GazeSet* gazes, double gaze_ms, std::size_t eff_budget_bytes,\n"
    "                               cudaStream_t stream, RenderState& s, engine::RenderResult& out,\n",
    "                               const engine::GazeSet* gazes, double gaze_ms, std::size_t eff_budget_bytes,\n"
    "                               int stop_after_step, cudaStream_t stream, RenderState& s, engine::RenderResult& out,\n"
)
replace_once(
    "native/src/models/h3/pipeline/encode.cpp",
    "                               const engine::GazeSet* gazes, double gaze_ms, std::size_t eff_budget_bytes,\n"
    "                               cudaStream_t stream, RenderState& s, engine::RenderResult& out,\n"
    "                               const std::function<void()>* on_prompt_miss) {",
    "                               const engine::GazeSet* gazes, double gaze_ms, std::size_t eff_budget_bytes,\n"
    "                               int stop_after_step, cudaStream_t stream, RenderState& s, engine::RenderResult& out,\n"
    "                               const std::function<void()>* on_prompt_miss) {"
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
    "void pack_request(const model::Options& opts, model::Model& model, engine::Codecs& codecs,\n"
    "                  const ConditioningResult& cond, std::size_t eff_budget_bytes, cudaStream_t stream, RenderState& s,\n"
    "                  engine::RenderResult& out, const std::function<void()>* on_prompt_miss) {\n"
    "  pack_request_from_encoded(opts, model, codecs, cond.source(), cond.has_guide, cond.is_pcrg,\n"
    "                            cond.gazes ? &*cond.gazes : nullptr, cond.gaze_ms, eff_budget_bytes, stream, s, out,\n"
    "                            on_prompt_miss);\n"
    "  const bool stage1_two = s.two_stage.active;\n"
    "  const int stop_step = stage1_two ? s.two_stage.stage1_stop_after_step : opts.stop_after_step;\n",
    "void pack_request(const model::Options& opts, model::Model& model, engine::Codecs& codecs,\n"
    "                  const ConditioningResult& cond, std::size_t eff_budget_bytes, cudaStream_t stream, RenderState& s,\n"
    "                  engine::RenderResult& out, const std::function<void()>* on_prompt_miss) {\n"
    "  const bool stage1_two = s.two_stage.active;\n"
    "  const int stop_step = stage1_two ? s.two_stage.stage1_stop_after_step : opts.stop_after_step;\n"
    "  pack_request_from_encoded(opts, model, codecs, cond.source(), cond.has_guide, cond.is_pcrg,\n"
    "                            cond.gazes ? &*cond.gazes : nullptr, cond.gaze_ms, eff_budget_bytes, stop_step, stream, s, out,\n"
    "                            on_prompt_miss);\n"
)
replace_once(
    "native/src/models/h3/pipeline/upscale.cpp",
    "                            s.stage2_gazes ? &*s.stage2_gazes : nullptr, s.stage2_gaze_ms, eff_budget, stream, s, out);",
    "                            s.stage2_gazes ? &*s.stage2_gazes : nullptr, s.stage2_gaze_ms, eff_budget, 0, stream, s, out);"
)

# The split latent mode is now safe with windows because the window sampler
# retains the final stage-1 denoised latent for the stage-2 handoff.
replace_once(
    "native/src/models/h3/pipeline/encode.cpp",
    '  if (s.wplan.is_windowed() && opts.latent_upscaler.active() &&\n'
    '      opts.latent_upscaler.mode == model::LatentUpscaleMode::split)\n'
    '    throw engine::ValidationError(\n'
    '        "latent-upscaler: split mode (:<S1>+<S2>) holds stage 1 at step S1 via --stop-after-step and cannot run with "\n'
    '        "context windowing; use --window-frames 0, or :denoise=<d> / upscale-only with windows",\n'
    '        "latent-upscaler");',
    "  // H3_WINDOWED_LATENT_SPLIT_GUARD_REMOVED: stage-1 stop_after_step is handled by render_windowed."
)

# dit_windowed.cpp: truncate the active sampler/evaluation schedule to stage 1.
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "  ctx.steps = int(base.sigmas.size()) - 1;\n"
    "  ctx.seq_steps = seq_steps;\n"
    "  ctx.evals = eval_schedule(base.sampler, base.sigmas);\n"
    "  ctx.eval_count = int(ctx.evals.size());\n"
    "  for (const EvalPoint& ev : ctx.evals)\n"
    "    if (ev.step < seq_steps) ++ctx.seq_evals;\n",
    "  const int total_steps = int(base.sigmas.size()) - 1;\n"
    "  if (base.stop_after_step > 0 && base.stop_after_step >= total_steps)\n"
    "    throw std::runtime_error(\"sampler: stop_after_step must be in [1, steps - 1]\");\n"
    "  ctx.steps = base.stop_after_step > 0 ? base.stop_after_step : total_steps;\n"
    "  ctx.seq_steps = std::clamp(seq_steps, 0, ctx.steps);\n"
    "  ctx.evals = eval_schedule(base.sampler, base.sigmas);\n"
    "  std::erase_if(ctx.evals, [&](const EvalPoint& ev) { return ev.step >= ctx.steps; });\n"
    "  ctx.eval_count = int(ctx.evals.size());\n"
    "  for (const EvalPoint& ev : ctx.evals)\n"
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
    '  if (base.stop_after_step > 0 && base.stop_after_step >= steps)\n'
    '    throw std::runtime_error("sampler: stop_after_step must be in [1, steps - 1]");\n'
    "  const int run_steps = base.stop_after_step > 0 ? base.stop_after_step : steps;\n"
    "  const std::vector<float> run_sigmas(base.sigmas.begin(), base.sigmas.begin() + run_steps + 1);\n"
    "  const int eval_count = nfe_count(base.sampler, run_sigmas);\n"
)

# Do not advance the stage-1 terminal denoised prediction to the next sigma.
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "      eval_stage(eval_idx + 1, ctx.evals[std::size_t(eval_idx + 1)], b.denoised);\n"
    "      steps::linear(b.x, b.denoised, b.res_prev, nullptr, nullptr, ctx.win_floats, coeffs, stream);",
    "      eval_stage(eval_idx + 1, ctx.evals[std::size_t(eval_idx + 1)], b.denoised);\n"
    "      const bool stop_here = base.stop_after_step > 0 && step + 1 == ctx.steps;\n"
    "      if (!stop_here)\n"
    "        steps::linear(b.x, b.denoised, b.res_prev, nullptr, nullptr, ctx.win_floats, coeffs, stream);\n"
    "      else\n"
    "        CUDA_CHECK(cudaMemcpyAsync(b.x, b.denoised, ctx.win_floats * sizeof(float), cudaMemcpyDeviceToDevice, stream));"
)
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "    } else {\n"
    "      if (coeffs.c_eps != 0.f) stage_phase1_step_noise(b, base, ctx, win, step, st, stream);\n"
    "      steps::linear(b.x, b.denoised, hist.d1(step), hist.d2(step), coeffs.c_eps != 0.f ? b.latents.step_noise : nullptr,\n"
    "                    ctx.win_floats, coeffs, stream);",
    "    } else {\n"
    "      const bool stop_here = base.stop_after_step > 0 && step + 1 == ctx.steps;\n"
    "      if (!stop_here) {\n"
    "        if (coeffs.c_eps != 0.f) stage_phase1_step_noise(b, base, ctx, win, step, st, stream);\n"
    "        steps::linear(b.x, b.denoised, hist.d1(step), hist.d2(step), coeffs.c_eps != 0.f ? b.latents.step_noise : nullptr,\n"
    "                      ctx.win_floats, coeffs, stream);\n"
    "      } else {\n"
    "        CUDA_CHECK(cudaMemcpyAsync(b.x, b.denoised, ctx.win_floats * sizeof(float), cudaMemcpyDeviceToDevice, stream));\n"
    "      }"
)
replace_once(
    "native/src/models/h3/dit_windowed.cpp",
    "    eval_joint_stage(eval_idx, ctx.evals[std::size_t(eval_idx)], x_video, x_audio, seam_sum, seam_max, seam_pairs);\n"
    "    if (sub) {",
    "    eval_joint_stage(eval_idx, ctx.evals[std::size_t(eval_idx)], x_video, x_audio, seam_sum, seam_max, seam_pairs);\n"
    "    const bool stop_here = base.stop_after_step > 0 && step + 1 == ctx.steps;\n"
    "    if (stop_here) {\n"
    "      x_video = acc_video;\n"
    "      x_audio = acc_audio;\n"
    "    } else if (sub) {"
)

# Update the CPU fail-fast table: windowed stage-1 early stopping is now supported.
replace_once(
    "native/tests/cpu/cli/engine_failfast_guards.cpp",
    '{"windowed + stop-after-step", &g_t2v, &win, {.audio_mode = AM::generate, .stop_after_step = 6}, "pass --window-frames 0"},',
    '{"windowed + stop-after-step", &g_t2v, &win, {.audio_mode = AM::generate, .stop_after_step = 6}, ""},'
)

print("Applied Tela 0.6.3 windowed latent split adapter.")
