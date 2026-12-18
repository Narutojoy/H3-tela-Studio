# Tela engine patch

The patch currently targets Tela upstream commit:

- Repository: https://github.com/sfumato-ai/tela
- Revision: `bc60a04d2f93edfbf2989fe5175d3806eab4d3e1`
- Source file: `native/src/core/parse.h`

The patch adds newline-separated `TELA_MODEL_PATHS` roots. It does not change explicit `--models` isolation semantics.

To apply it to a matching Tela checkout from PowerShell:

```powershell
git clone https://github.com/sfumato-ai/tela.git
git -C .\tela checkout bc60a04d2f93edfbf2989fe5175d3806eab4d3e1
.\scripts\apply_tela_multi_model_paths.ps1 -TelaSource .\tela
```

The build is not considered usable until the Windows CUDA engine compiles and its tests pass. Do not distribute the upstream unmodified engine with multi-root Studio settings enabled.
