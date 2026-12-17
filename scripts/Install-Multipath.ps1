[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$StudioPath)
$ErrorActionPreference = "Stop"
$packageRoot = Split-Path -Parent $PSScriptRoot
$studio = (Resolve-Path -LiteralPath $StudioPath).Path
$server = Join-Path $studio "webui\server.py"
$app = Join-Path $studio "webui\static\app.js"
$index = Join-Path $studio "webui\static\index.html"
$mobileServer = Join-Path $studio "webui\mobile_server.py"
$mobileManifest = Join-Path $studio "webui\mobile\manifest.webmanifest"
$mobileWorker = Join-Path $studio "webui\mobile\sw.js"
$engine = Join-Path $studio "bin\tela.exe"
$telaDll = Join-Path $studio "bin\tela.dll"
$w4a4Dll = Join-Path $studio "bin\tela_w4a4.dll"
$settingsPath = Join-Path $studio "webui\data\settings.json"
$versionPath = Join-Path $studio "webui\version.json"
$newEngine = Join-Path $packageRoot "bin\tela.exe"
$depsPath = Join-Path $packageRoot "engine-dependencies.txt"
$sumPath = Join-Path $packageRoot "SHA256SUMS.txt"
foreach ($p in @($server,$app,$index,$mobileServer,$mobileManifest,$mobileWorker,$engine,$telaDll,$w4a4Dll,$versionPath,$newEngine,$depsPath,$sumPath)) {
  if (-not (Test-Path -LiteralPath $p -PathType Leaf)) { throw "Required file missing: $p" }
}
$expectedBase = @(
  @{ Path = $server; Hash = "4BDF78CD9F16EF7537989686AD11A1D397620416A168F23C206A442CDA364617"; Name = "webui\server.py" },
  @{ Path = $app; Hash = "D9AB62DB4B9853324BE6305E4A5F9915B03AD28AAC42994BEC2F4FEE693F329E"; Name = "webui\static\app.js" },
  @{ Path = $index; Hash = "2A3DECFC016A53871FC6220104EE505F142D0721819629AFA9ED7329934BBE6F"; Name = "webui\static\index.html" }
)
foreach ($item in $expectedBase) {
  $actual = (Get-FileHash -LiteralPath $item.Path -Algorithm SHA256).Hash
  if ($actual -ne $item.Hash) { throw "Unexpected local base file $($item.Name). Expected the verified mobile-studio-mvp build; no files were changed." }
}
$originalServer = Get-Content -LiteralPath $server -Raw
$originalApp = Get-Content -LiteralPath $app -Raw
if ($originalServer -notmatch "start_mobile_gateway" -or $originalServer -notmatch "MOBILE_ACCESS") { throw "The expected desktop mobile gateway source was not found." }
if ($originalApp -notmatch "openMobileAccess" -or $originalApp -notmatch "mobileAccessUrl") { throw "The expected mobile control UI was not found." }
$version = Get-Content $versionPath -Raw | ConvertFrom-Json
if ($version.version -ne "2.0.0") { throw "Only Studio 2.0.0 is supported." }
$git = Get-Command git.exe -ErrorAction Stop
$oldVersion = (& $engine --version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $oldVersion -notmatch "0\.5\.20") { throw "Bundled engine is not Tela 0.5.20: $oldVersion" }
$newVersion = (& $newEngine --version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $newVersion -notmatch "0\.5\.20") { throw "Patched engine is not Tela 0.5.20: $newVersion" }
$sumLines = Get-Content $sumPath
$expectedLine = $sumLines | Where-Object { $_.EndsWith("bin" + [IO.Path]::DirectorySeparatorChar + "tela.exe") -or $_.EndsWith("bin/tela.exe") } | Select-Object -First 1
if (-not $expectedLine) { throw "SHA256 manifest does not include bin/tela.exe." }
$expectedHash = ($expectedLine -split " ")[0]
$actualHash = (Get-FileHash $newEngine -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualHash -ne $expectedHash.ToLowerInvariant()) { throw "Patched tela.exe SHA256 mismatch." }
$settings = if (Test-Path $settingsPath) { Get-Content $settingsPath -Raw | ConvertFrom-Json } else { [pscustomobject]@{} }
if ([string]$settings.tela_exe) {
  $custom = [IO.Path]::GetFullPath(([string]$settings.tela_exe).Trim().Trim('"'))
  if (-not $custom.Equals([IO.Path]::GetFullPath($engine),[StringComparison]::OrdinalIgnoreCase)) {
    throw "A custom Tela executable is configured. Installer stopped without changing files: $custom"
  }
}
$stage = Join-Path $env:TEMP ("H3Tela-Multipath-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path (Join-Path $stage "webui\static") | Out-Null
Copy-Item $server (Join-Path $stage "webui\server.py")
Copy-Item $app (Join-Path $stage "webui\static\app.js")
try {
  foreach ($relative in @("patches\server-multipath.patch","patches\app-multipath.patch")) {
    $patch = Join-Path $packageRoot $relative
    & $git.Source -C $stage apply --ignore-whitespace --check $patch
    if ($LASTEXITCODE -ne 0) { throw "Patch preflight failed: $relative. Local source differs; no installed files were changed." }
    & $git.Source -C $stage apply --ignore-whitespace $patch
    if ($LASTEXITCODE -ne 0) { throw "Patch failed: $relative" }
  }
  $stagedServer = Join-Path $stage "webui\server.py"
  $stagedApp = Join-Path $stage "webui\static\app.js"
  foreach ($path in @($stagedServer,$stagedApp)) {
    $text = [IO.File]::ReadAllText($path)
    $text = $text.Replace([string][char]13,"")
    $text = $text.Replace([string][char]10,([string][char]13 + [string][char]10))
    [IO.File]::WriteAllText($path,$text,[Text.UTF8Encoding]::new($false))
  }
  $serverText = Get-Content (Join-Path $stage "webui\server.py") -Raw
  $appText = Get-Content (Join-Path $stage "webui\static\app.js") -Raw
  if ($serverText -notmatch "def model_roots\(\)" -or $serverText -notmatch "TELA_MODEL_PATHS") { throw "Backend multi-root verification failed." }
  if ($appText -notmatch 'id="s_models"' -or $appText -notmatch "model_dirs") { throw "Frontend multi-root verification failed." }
  $missing = @()
  foreach ($dll in (Get-Content $depsPath | Where-Object { $_ -match '^[A-Za-z0-9_.-]+\.dll$' })) {
    if ($dll -match '^(api-ms-win-|ext-ms-win-)') { continue }
    $found = Test-Path (Join-Path (Split-Path -Parent $engine) $dll)
    if (-not $found) {
      foreach ($dir in ($env:PATH -split ";")) { if ($dir -and (Test-Path (Join-Path $dir $dll))) { $found = $true; break } }
    }
    if (-not $found) { $missing += $dll }
  }
  if ($missing.Count) { throw "Missing runtime dependencies in current install: $($missing -join ', ')" }
  $backupRoot = Join-Path $studio ".multipath-backups"
  $backup = Join-Path $backupRoot (Get-Date -Format "yyyyMMdd-HHmmss")
  New-Item -ItemType Directory -Force -Path $backup | Out-Null
  Copy-Item $server (Join-Path $backup "server.py")
  Copy-Item $app (Join-Path $backup "app.js")
  Copy-Item $engine (Join-Path $backup "tela.exe")
  if (Test-Path $settingsPath) {
    Copy-Item $settingsPath (Join-Path $backup "settings.json")
    Set-Content (Join-Path $backup "settings-existed.txt") "true" -Encoding ascii
  } else { Set-Content (Join-Path $backup "settings-existed.txt") "false" -Encoding ascii }
  try {
    Copy-Item (Join-Path $stage "webui\server.py") $server -Force
    Copy-Item (Join-Path $stage "webui\static\app.js") $app -Force
    $tmpEngine = "$engine.new"
    Copy-Item $newEngine $tmpEngine -Force
    Move-Item $tmpEngine $engine -Force
    $roots = @()
    if ($settings.model_dirs -is [array] -and $settings.model_dirs.Count) { $roots += @($settings.model_dirs) }
    elseif ([string]$settings.models_dir) { $roots += [string]$settings.models_dir }
    else { $roots += (Join-Path $studio "models") }
    $roots += @("C:\Users\joyna\AppData\Local\Comfy-Desktop\ComfyUI-Shared\models","E:\0programs\comfort_ui_model","F:\models")
    $clean = [System.Collections.Generic.List[string]]::new()
    $seen = @{}
    foreach ($root in $roots) {
      $v = ([string]$root).Trim().Trim('"')
      if (-not $v) { continue }
      if (-not [IO.Path]::IsPathRooted($v)) { $v = Join-Path $studio $v }
      $full = [IO.Path]::GetFullPath($v)
      $key = $full.ToLowerInvariant()
      if (-not $seen.ContainsKey($key)) { $seen[$key]=$true; $clean.Add($full) }
    }
    $settings | Add-Member -NotePropertyName "model_dirs" -NotePropertyValue @($clean.ToArray()) -Force
    $settings | Add-Member -NotePropertyName "models_dir" -NotePropertyValue $clean[0] -Force
    $json = ConvertTo-Json -InputObject $settings -Depth 100
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $settingsPath) | Out-Null
    $tmpSettings = "$settingsPath.new"
    [IO.File]::WriteAllText($tmpSettings,$json + [Environment]::NewLine,[Text.UTF8Encoding]::new($false))
    Move-Item $tmpSettings $settingsPath -Force
    Write-Host "Multi-model paths installed. Backup: $backup" -ForegroundColor Green
    Write-Host "Restart Studio to load the patched backend and engine."
  } catch {
    Copy-Item (Join-Path $backup "server.py") $server -Force
    Copy-Item (Join-Path $backup "app.js") $app -Force
    Copy-Item (Join-Path $backup "tela.exe") $engine -Force
    if ((Get-Content (Join-Path $backup "settings-existed.txt") -Raw).Trim() -eq "true") { Copy-Item (Join-Path $backup "settings.json") $settingsPath -Force }
    elseif (Test-Path $settingsPath) { Remove-Item $settingsPath -Force }
    throw
  }
} finally {
  if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
} } | Select-Object -First 1
if (-not $sumLine) { throw "SHA256 manifest does not include bin\tela.exe." }
$expectedHash = ($sumLine -split '\\s+')[0]
$actualHash = (Get-FileHash $newEngine -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualHash -ne $expectedHash.ToLowerInvariant()) { throw "Patched tela.exe SHA256 mismatch." }
$settings = if (Test-Path $settingsPath) { Get-Content $settingsPath -Raw | ConvertFrom-Json } else { [pscustomobject]@{} }
if ([string]$settings.tela_exe) {
  $custom = [IO.Path]::GetFullPath(([string]$settings.tela_exe).Trim().Trim('"'))
  if (-not $custom.Equals([IO.Path]::GetFullPath($engine),[StringComparison]::OrdinalIgnoreCase)) {
    throw "A custom Tela executable is configured. Installer stopped without changing files: $custom"
  }
}
$stage = Join-Path $env:TEMP ("H3Tela-Multipath-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path (Join-Path $stage "webui\static") | Out-Null
Copy-Item $server (Join-Path $stage "webui\server.py")
Copy-Item $app (Join-Path $stage "webui\static\app.js")
try {
  foreach ($relative in @("patches\server-multipath.patch","patches\app-multipath.patch","patches\app-source-labels.patch","patches\app-path-normalization.patch","patches\app-controlnet-source.patch")) {
    $patch = Join-Path $packageRoot $relative
    & $git.Source -C $stage apply --check $patch
    if ($LASTEXITCODE -ne 0) { throw "Patch preflight failed: $relative. Local source differs; no installed files were changed." }
    & $git.Source -C $stage apply $patch
    if ($LASTEXITCODE -ne 0) { throw "Patch failed: $relative" }
  }
  $serverText = Get-Content (Join-Path $stage "webui\server.py") -Raw
  $appText = Get-Content (Join-Path $stage "webui\static\app.js") -Raw
  if ($serverText -notmatch "def model_roots\(\)" -or $serverText -notmatch "TELA_MODEL_PATHS") { throw "Backend multi-root verification failed." }
  if ($appText -notmatch 'id="s_models"' -or $appText -notmatch "model_dirs") { throw "Frontend multi-root verification failed." }
  $missing = @()
  foreach ($dll in (Get-Content $depsPath | Where-Object { $_ -match '^[A-Za-z0-9_.-]+\.dll$' })) {
    if ($dll -match '^(api-ms-win-|ext-ms-win-)') { continue }
    $found = Test-Path (Join-Path (Split-Path -Parent $engine) $dll)
    if (-not $found) {
      foreach ($dir in ($env:PATH -split ";")) { if ($dir -and (Test-Path (Join-Path $dir $dll))) { $found = $true; break } }
    }
    if (-not $found) { $missing += $dll }
  }
  if ($missing.Count) { throw "Missing runtime dependencies in current install: $($missing -join ', ')" }
  $backupRoot = Join-Path $studio ".multipath-backups"
  $backup = Join-Path $backupRoot (Get-Date -Format "yyyyMMdd-HHmmss")
  New-Item -ItemType Directory -Force -Path $backup | Out-Null
  Copy-Item $server (Join-Path $backup "server.py")
  Copy-Item $app (Join-Path $backup "app.js")
  Copy-Item $engine (Join-Path $backup "tela.exe")
  if (Test-Path $settingsPath) {
    Copy-Item $settingsPath (Join-Path $backup "settings.json")
    Set-Content (Join-Path $backup "settings-existed.txt") "true" -Encoding ascii
  } else { Set-Content (Join-Path $backup "settings-existed.txt") "false" -Encoding ascii }
  try {
    Copy-Item (Join-Path $stage "webui\server.py") $server -Force
    Copy-Item (Join-Path $stage "webui\static\app.js") $app -Force
    $tmpEngine = "$engine.new"
    Copy-Item $newEngine $tmpEngine -Force
    Move-Item $tmpEngine $engine -Force
    $roots = @()
    if ($settings.model_dirs -is [array] -and $settings.model_dirs.Count) { $roots += @($settings.model_dirs) }
    elseif ([string]$settings.models_dir) { $roots += [string]$settings.models_dir }
    else { $roots += (Join-Path $studio "models") }
    $roots += @("C:\Users\joyna\AppData\Local\Comfy-Desktop\ComfyUI-Shared\models","E:\0programs\comfort_ui_model","F:\models")
    $clean = [System.Collections.Generic.List[string]]::new()
    $seen = @{}
    foreach ($root in $roots) {
      $v = ([string]$root).Trim().Trim('"')
      if (-not $v) { continue }
      if (-not [IO.Path]::IsPathRooted($v)) { $v = Join-Path $studio $v }
      $full = [IO.Path]::GetFullPath($v)
      $key = $full.ToLowerInvariant()
      if (-not $seen.ContainsKey($key)) { $seen[$key]=$true; $clean.Add($full) }
    }
    $settings | Add-Member -NotePropertyName "model_dirs" -NotePropertyValue @($clean.ToArray()) -Force
    $settings | Add-Member -NotePropertyName "models_dir" -NotePropertyValue $clean[0] -Force
    $json = ConvertTo-Json -InputObject $settings -Depth 100
    $tmpSettings = "$settingsPath.new"
    [IO.File]::WriteAllText($tmpSettings,$json + [Environment]::NewLine,[Text.UTF8Encoding]::new($false))
    Move-Item $tmpSettings $settingsPath -Force
    Write-Host "Multi-model paths installed. Backup: $backup" -ForegroundColor Green
    Write-Host "Restart Studio to load the patched backend and engine."
  } catch {
    Copy-Item (Join-Path $backup "server.py") $server -Force
    Copy-Item (Join-Path $backup "app.js") $app -Force
    Copy-Item (Join-Path $backup "tela.exe") $engine -Force
    if ((Get-Content (Join-Path $backup "settings-existed.txt") -Raw).Trim() -eq "true") { Copy-Item (Join-Path $backup "settings.json") $settingsPath -Force }
    elseif (Test-Path $settingsPath) { Remove-Item $settingsPath -Force }
    throw
  }
} finally {
  if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
}