[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$StudioPath,[string]$BackupPath)
$ErrorActionPreference = "Stop"
$studio = (Resolve-Path -LiteralPath $StudioPath).Path
$backupRoot = Join-Path $studio ".multipath-backups"
if (-not $BackupPath) {
  if (-not (Test-Path $backupRoot)) { throw "No backup folder exists." }
  $latest = Get-ChildItem $backupRoot -Directory | Sort-Object Name -Descending | Select-Object -First 1
  if (-not $latest) { throw "No backup is available." }
  $BackupPath = $latest.FullName
}
$backup = (Resolve-Path -LiteralPath $BackupPath).Path
foreach ($name in @("server.py","app.js","tela.exe","settings-existed.txt")) {
  if (-not (Test-Path (Join-Path $backup $name) -PathType Leaf)) { throw "Backup is incomplete: $name" }
}
$settingsExisted = (Get-Content (Join-Path $backup "settings-existed.txt") -Raw).Trim()
if ($settingsExisted -notin @("true","false")) { throw "Backup settings-existed.txt is invalid." }
if ($settingsExisted -eq "true" -and -not (Test-Path (Join-Path $backup "settings.json") -PathType Leaf)) {
  throw "Backup is incomplete: settings.json"
}
Copy-Item (Join-Path $backup "server.py") (Join-Path $studio "webui\server.py") -Force
Copy-Item (Join-Path $backup "app.js") (Join-Path $studio "webui\static\app.js") -Force
Copy-Item (Join-Path $backup "tela.exe") (Join-Path $studio "bin\tela.exe") -Force
if ($settingsExisted -eq "true") {
  Copy-Item (Join-Path $backup "settings.json") (Join-Path $studio "webui\data\settings.json") -Force
} else {
  $settings = Join-Path $studio "webui\data\settings.json"
  if (Test-Path $settings) { Remove-Item $settings -Force }
}
Write-Host "Multi-path overlay rolled back. Restart Studio." -ForegroundColor Green
