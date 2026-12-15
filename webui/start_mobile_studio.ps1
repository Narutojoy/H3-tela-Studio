# 小肥猴 Mobile Studio 启动器（Windows PowerShell 5.1+）
# 只启动独立只读网关，不修改原桌面后台或 Windows 防火墙。
$ErrorActionPreference = "Stop"
$webuiDir = $PSScriptRoot
$programDir = Split-Path -Parent $webuiDir
$python = Join-Path $programDir "python\python.exe"
$gateway = Join-Path $webuiDir "mobile_server.py"
$upstreamPort = 8770
$settingsFile = Join-Path $webuiDir "data\settings.json"
$firewallRuleName = "H3-tela-Mobile-Studio-WireGuard-8788"
$firewallRuleCreated = $false

# The gateway creates a narrowly scoped temporary firewall rule, so require elevation.
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "请以管理员身份打开 PowerShell，再运行本脚本，以便临时创建受限防火墙规则。" -ForegroundColor Red
    exit 1
}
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
Write-Host "本机 IPv4 地址：" -ForegroundColor Cyan
$addresses = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -ne "127.0.0.1" -and $_.AddressState -eq "Preferred" } |
    Sort-Object InterfaceAlias, IPAddress)
if ($addresses.Count -eq 0) {
    Write-Host "没有找到可用的本机 IPv4 地址。" -ForegroundColor Red
    exit 1
}
$addresses | ForEach-Object { Write-Host ("  {0,-22} {1}" -f $_.IPAddress, $_.InterfaceAlias) }
Write-Host "如果 WireGuard 运行在 ASUS 路由器上，请选择这台电脑的 LAN IPv4（例如 192.168.2.x），不是路由器的 VPN 地址。" -ForegroundColor Cyan
Write-Host "如果 WireGuard 客户端直接运行在这台电脑上，则选择电脑的 WireGuard 虚拟网卡 IPv4。" -ForegroundColor Cyan
$bindIp = (Read-Host "请输入手机经 WireGuard 回家后要访问的这台电脑 IPv4 地址").Trim()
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
$remoteSpec = (Read-Host "请输入 WireGuard 远端来源 IPv4 或 CIDR（单个手机地址可用 /32）").Trim()
$ipv4Pattern = '^(?<ip>(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?:\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3})(?:/(?<prefix>[0-9]|[12][0-9]|3[0-2]))?$tlsCert = (Read-Host "TLS 证书 PEM 路径（没有证书请直接回车，使用 HTTP）").Trim().Trim('"')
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
Write-Host "手机连接 WireGuard 后访问：" -ForegroundColor Green
Write-Host ("{0}://{1}:8788/mobile/" -f $scheme, $bindIp)
if ($tlsCert) {
    Write-Host "TLS 已启用。手机必须信任该证书，且证书 SAN 必须包含上述访问 IP。" -ForegroundColor Yellow
}
Write-Host "在页面中输入上面的令牌。按 Ctrl+C 可停止移动端网关。"
Write-Host "已创建临时防火墙规则：仅允许上述远端来源通过所选本机接口访问 TCP 8788。"
Write-Host "网关退出后会自动删除该规则；若进程被强制终止，下一次启动会先清理旧规则。"
Write-Host ""
$gatewayArgs = @("--host", $bindIp, "--port", "8788", "--upstream-port", [string]$upstreamPort)
if ($tlsCert) {
    $gatewayArgs += @("--tls-cert", $tlsCert, "--tls-key", $tlsKey)
}
$exitCode = 1
try {
    # Remove a stale rule left by an interrupted previous run, then create a
    # temporary allow rule scoped to this local IP, interface, port and VPN source.
    Get-NetFirewallRule -DisplayName $firewallRuleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue
    New-NetFirewallRule -DisplayName $firewallRuleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8788 -LocalAddress $bindIp -RemoteAddress $remoteSpec -InterfaceAlias $localMatch.InterfaceAlias -Profile Any -ErrorAction Stop | Out-Null
    $firewallRuleCreated = $true
    Write-Host "已创建临时防火墙规则：仅允许上述远端来源通过所选本机接口访问 TCP 8788。"
    Write-Host "网关退出后会自动删除该规则；若进程被强制终止，下一次启动会先清理旧规则。"
    & $python $gateway @gatewayArgs
    $exitCode = $LASTEXITCODE
} catch {
    Write-Host "移动网关启动失败：" -ForegroundColor Red
    Write-Host $_.Exception.Message
    $exitCode = 1
} finally {
    if ($firewallRuleCreated) {
        Get-NetFirewallRule -DisplayName $firewallRuleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue
    }
    Remove-Item Env:\MOBILE_STUDIO_TOKEN -ErrorAction SilentlyContinue
    Remove-Item Env:\MOBILE_STUDIO_HOST -ErrorAction SilentlyContinue
}
exit $exitCode

if ($remoteSpec -notmatch $ipv4Pattern) {
    Write-Host "来源地址格式无效。请输入 IPv4 或 IPv4/CIDR，例如 10.6.0.2/32。" -ForegroundColor Red
    exit 1
}
$remotePrefix = if ($Matches.prefix) { [int]$Matches.prefix } else { 32 }
if ($remotePrefix -lt 8) {
    Write-Host "为避免过宽的访问范围，防火墙来源网段不能大于 /8。" -ForegroundColor Red
    exit 1
}
if (-not $remoteSpec.Contains("/")) { $remoteSpec = "$remoteSpec/32" }
Write-Host ("本机绑定地址：{0}（{1}）" -f $bindIp, $localMatch.InterfaceAlias) -ForegroundColor Yellow
Write-Host ("允许访问的远端来源：{0}" -f $remoteSpec) -ForegroundColor Yellow
Write-Host "如果 ASUS 路由器对 WireGuard 到 LAN 的流量做了源地址转换，请填写电脑实际看到的来源地址（可能是路由器 LAN IP/32）。" -ForegroundColor Yellow
$confirm = Read-Host "确认仅允许上述 WireGuard 来源访问 TCP 8788？输入 YES 继续"
if ($confirm -cne "YES") {
    Write-Host "已取消。"
    exit 0
}
# Firewall rule creation is delayed until all TLS inputs have been validated.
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
Write-Host "手机连接 WireGuard 后访问：" -ForegroundColor Green
Write-Host ("{0}://{1}:8788/mobile/" -f $scheme, $bindIp)
if ($tlsCert) {
    Write-Host "TLS 已启用。手机必须信任该证书，且证书 SAN 必须包含上述 WireGuard IP。" -ForegroundColor Yellow
}
Write-Host "在页面中输入上面的令牌。按 Ctrl+C 可停止移动端网关。"
Write-Host "本脚本不会自动开放 Windows 防火墙；请只允许 WireGuard 接口访问 TCP 8788。"
Write-Host ""
$gatewayArgs = @("--host", $bindIp, "--port", "8788", "--upstream-port", [string]$upstreamPort)
if ($tlsCert) {
    $gatewayArgs += @("--tls-cert", $tlsCert, "--tls-key", $tlsKey)
}
& $python $gateway @gatewayArgs
$exitCode = $LASTEXITCODE
Remove-Item Env:\MOBILE_STUDIO_TOKEN -ErrorAction SilentlyContinue
Remove-Item Env:\MOBILE_STUDIO_HOST -ErrorAction SilentlyContinue
exit $exitCode
