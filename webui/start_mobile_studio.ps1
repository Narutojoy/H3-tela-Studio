# 小肥猴 Mobile Studio 启动器（Windows PowerShell 5.1+）
# 只启动独立移动网关；不配置 VPN、路由器或 Windows 防火墙。
$ErrorActionPreference = "Stop"
$webuiDir = $PSScriptRoot
$programDir = Split-Path -Parent $webuiDir
$python = Join-Path $programDir "python\python.exe"
$gateway = Join-Path $webuiDir "mobile_server.py"
$upstreamPort = 8770
$settingsFile = Join-Path $webuiDir "data\settings.json"

if (Test-Path -LiteralPath $settingsFile -PathType Leaf) {
    try {
        $settings = Get-Content -LiteralPath $settingsFile -Raw -Encoding UTF8 | ConvertFrom-Json
        $configuredPort = [int]$settings.webui_port
        if ($configuredPort -ge 1 -and $configuredPort -le 65535) { $upstreamPort = $configuredPort }
    } catch {
        Write-Host "无法读取 settings.json 的 webui_port，继续使用默认端口 8770。" -ForegroundColor Yellow
    }
}

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    Write-Host "找不到小肥猴自带 Python：" -ForegroundColor Red
    Write-Host $python
    Write-Host "请确认本脚本位于程序目录的 webui 文件夹内。"
    exit 1
}
if (-not (Test-Path -LiteralPath $gateway -PathType Leaf)) {
    Write-Host "找不到移动端网关：" $gateway -ForegroundColor Red
    exit 1
}

try {
    $health = Invoke-WebRequest -Uri ("http://127.0.0.1:{0}/api/status" -f $upstreamPort) -UseBasicParsing -TimeoutSec 4
    $status = $health.Content | ConvertFrom-Json
    if ($health.StatusCode -ne 200 -or -not $status.ok) { throw "后台状态接口未返回 ok" }
} catch {
    Write-Host ("无法连接 http://127.0.0.1:{0}/api/status。" -f $upstreamPort) -ForegroundColor Red
    Write-Host "请先正常启动小肥猴 H3-tela Studio，再运行本脚本。"
    Write-Host $_.Exception.Message
    exit 1
}

Write-Host ""
Write-Host "本机可用 IPv4 地址：" -ForegroundColor Cyan
$addresses = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -ne "127.0.0.1" -and $_.AddressState -eq "Preferred" } |
    Sort-Object InterfaceAlias, IPAddress)
if ($addresses.Count -eq 0) {
    Write-Host "没有找到可用的本机 IPv4 地址。" -ForegroundColor Red
    exit 1
}
$addresses | ForEach-Object { Write-Host ("  {0,-22} {1}" -f $_.IPAddress, $_.InterfaceAlias) }
Write-Host "请选择手机能够访问到的这台电脑的地址（通常是局域网 IPv4）。" -ForegroundColor Cyan

$bindIp = (Read-Host "请输入本机 IPv4 地址").Trim()
$parsed = $null
if (-not [System.Net.IPAddress]::TryParse($bindIp, [ref]$parsed) -or
    $parsed.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork -or
    $parsed.Equals([System.Net.IPAddress]::Any) -or
    [System.Net.IPAddress]::IsLoopback($parsed)) {
    Write-Host "地址无效；必须是本机明确的 IPv4 地址，不能是 0.0.0.0 或 127.0.0.1。" -ForegroundColor Red
    exit 1
}
$localMatch = $addresses | Where-Object { $_.IPAddress -eq $bindIp } | Select-Object -First 1
if (-not $localMatch) {
    Write-Host "该地址没有分配给本机网络接口，已停止。" -ForegroundColor Red
    exit 1
}

$tlsCert = (Read-Host "TLS 证书 PEM 路径（没有证书请直接回车，使用 HTTP）").Trim().Trim('"')
$tlsKey = ""
if ($tlsCert) {
    $tlsKey = (Read-Host "TLS 私钥 PEM 路径").Trim().Trim('"')
    if (-not $tlsKey -or -not (Test-Path -LiteralPath $tlsCert -PathType Leaf) -or
        -not (Test-Path -LiteralPath $tlsKey -PathType Leaf)) {
        Write-Host "TLS 证书和私钥必须同时存在，已停止。" -ForegroundColor Red
        exit 1
    }
}

$bytes = New-Object byte[] 32
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
$token = [Convert]::ToBase64String($bytes)
$env:MOBILE_STUDIO_TOKEN = $token
$env:MOBILE_STUDIO_HOST = $bindIp
Write-Host ""
Write-Host "访问令牌（只显示这一次，请勿截图或转发）：" -ForegroundColor Yellow
Write-Host $token
$scheme = if ($tlsCert) { "https" } else { "http" }
Write-Host "在可访问这台电脑的网络中，使用浏览器打开：" -ForegroundColor Green
Write-Host ("{0}://{1}:8788/mobile/" -f $scheme, $bindIp)
if ($tlsCert) {
    Write-Host "TLS 已启用。客户端必须信任该证书，且证书 SAN 必须包含上述访问 IP。" -ForegroundColor Yellow
}
Write-Host "请在页面中输入上面的令牌。按 Ctrl+C 可停止移动端网关。"
Write-Host "本启动器不会修改 Windows 防火墙；请按自己的网络安全策略限制 TCP 8788 的入站访问。"
Write-Host ""

$gatewayArgs = @("--host", $bindIp, "--port", "8788", "--upstream-port", [string]$upstreamPort)
if ($tlsCert) {
    $gatewayArgs += @("--tls-cert", $tlsCert, "--tls-key", $tlsKey)
}

try {
    $existingListener = Get-NetTCPConnection -LocalPort 8788 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($existingListener) { throw "TCP 8788 已有程序监听；请先确认旧的 Mobile Studio 网关是否仍在运行。" }
    & $python $gateway @gatewayArgs
    exit $LASTEXITCODE
} catch {
    Write-Host "移动网关启动失败：" -ForegroundColor Red
    Write-Host $_.Exception.Message
    exit 1
} finally {
    Remove-Item Env:\MOBILE_STUDIO_TOKEN -ErrorAction SilentlyContinue
    Remove-Item Env:\MOBILE_STUDIO_HOST -ErrorAction SilentlyContinue
}
