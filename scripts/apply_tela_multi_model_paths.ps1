param(
    [Parameter(Mandatory = $true)]
    [string]$TelaSource
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$patch = Join-Path $repoRoot "engine-patches\tela-multi-model-paths.patch"

if (-not (Test-Path (Join-Path $TelaSource "native\src\core\parse.h"))) {
    throw "Tela source directory is invalid: $TelaSource"
}
if (-not (Test-Path $patch)) {
    throw "Multi-model patch not found: $patch"
}

git -C $TelaSource apply --check $patch
if ($LASTEXITCODE -ne 0) {
    throw "Patch does not apply cleanly. Check the pinned Tela revision before building."
}

git -C $TelaSource apply $patch
if ($LASTEXITCODE -ne 0) {
    throw "Failed to apply the multi-model-root patch."
}

Write-Host "Applied TELA_MODEL_PATHS support to $TelaSource"
