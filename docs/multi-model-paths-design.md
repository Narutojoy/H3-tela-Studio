# Multi-model-root engine integration

## Proposed Tela engine extension

The Studio must not concatenate paths with `;` or `:`: Windows drive letters make that ambiguous. The engine patch in `engine-patches/tela-multi-model-paths.patch` adds an optional `TELA_MODEL_PATHS` environment variable with **one absolute or home-relative model root per line**.

Example (Windows):

```powershell
$env:TELA_MODEL_PATHS = @(
  'D:\AI\ComfyUI\models'
  'E:\VideoModels\models'
  'F:\SharedModels'
) -join "`n"
```

Resolution precedence remains deterministic:

1. Tela's writable root (`TELA_MODELS` / default).
2. Each `TELA_MODEL_PATHS` entry, in configured order.
3. The existing ComfyUI fallback (`COMFYUI_MODELS` or auto-discovered locations).

Duplicate roots are removed using filesystem equivalence. Missing/non-directory roots are ignored, matching existing root handling. Existing `--models` behavior is intentionally unchanged: an explicit `--models` directory remains strict single-root isolation.

## Studio integration contract

- Persist a list of model roots; migrate the legacy `models_dir` value as the first configured root without deleting it.
- Scan every root by model category and retain both the display-relative path and the absolute source path.
- A model choice must carry its absolute path, not just its basename or category-relative path.
- Disambiguate same-name files with their source root in the selector.
- Pass `TELA_MODEL_PATHS` to the Tela child process. Do not pass `--models` when multi-root mode is enabled, because that flag intentionally disables fallback roots.
- Keep the selected root list read-only: never copy, move, rename, or delete user model files.
- Keep the old single-directory mode available for backward compatibility.

## Important limitation

The engine patch is source-level only. It must be applied to a Tela checkout and built into the matching Windows/CUDA engine before Studio can rely on `TELA_MODEL_PATHS`. The Studio must detect an engine without this extension and show a clear compatibility error rather than silently claiming that all roots are active.
