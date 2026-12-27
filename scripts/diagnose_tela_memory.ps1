param(
    [int]$IntervalSeconds = 1,
    [string]$ProcessName = "tela",
    [string]$OutputPath = ""
)

# Read-only sampler for Windows 10/11. Does not change process priority,
# pagefile settings, GPU settings, or Tela configuration.
$ErrorActionPreference = "SilentlyContinue"

if ($IntervalSeconds -lt 1) { throw "IntervalSeconds must be >= 1." }
if ([string]::IsNullOrWhiteSpace($OutputPath)) {
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $OutputPath = Join-Path (Get-Location) "tela-memory-$stamp.csv"
}

Write-Host "Tela memory capture started."
Write-Host "Process name : $ProcessName"
Write-Host "Interval     : $IntervalSeconds second(s)"
Write-Host "CSV          : $OutputPath"
Write-Host "Start Tela generation now; press Ctrl+C after the run to stop."
Write-Host ""

$headerWritten = Test-Path -LiteralPath $OutputPath
$gpuCounterWarningShown = $false

while ($true) {
    $now = (Get-Date).ToUniversalTime().ToString("o")
    $os = Get-CimInstance Win32_OperatingSystem
    $mem = Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory
    $pageFiles = @(Get-CimInstance Win32_PageFileUsage)

    $pageAllocatedMB = 0
    $pageUsedMB = 0
    foreach ($pf in $pageFiles) {
        $pageAllocatedMB += [double]$pf.AllocatedBaseSize
        $pageUsedMB += [double]$pf.CurrentUsage
    }

    # These GPU counters are system-wide totals across GPU processes, not Tela-only.
    $gpuDedicatedAllProcesses = $null
    $gpuSharedAllProcesses = $null
    try {
        $gpu = Get-Counter -Counter '\GPU Process Memory(*)\Dedicated Usage',
                                    '\GPU Process Memory(*)\Shared Usage' -ErrorAction Stop
        $ded = @($gpu.CounterSamples | Where-Object { $_.Path -match 'dedicated usage' })
        $shr = @($gpu.CounterSamples | Where-Object { $_.Path -match 'shared usage' })
        if ($ded.Count -gt 0) { $gpuDedicatedAllProcesses = [math]::Round((($ded | Measure-Object -Property CookedValue -Sum).Sum) / 1MB, 1) }
        if ($shr.Count -gt 0) { $gpuSharedAllProcesses = [math]::Round((($shr | Measure-Object -Property CookedValue -Sum).Sum) / 1MB, 1) }
    } catch {
        if (-not $gpuCounterWarningShown) {
            Write-Warning "GPU Process Memory counters are unavailable on this Windows installation; GPU columns will be blank."
            $gpuCounterWarningShown = $true
        }
    }

    $procs = @(Get-Process -Name $ProcessName)
    if ($procs.Count -eq 0) {
        $procs = @($null)
    }

    foreach ($p in $procs) {
        $row = [pscustomobject]@{
            TimestampUtc                = $now
            ProcessName                 = if ($p) { $p.ProcessName } else { $ProcessName }
            PID                         = if ($p) { $p.Id } else { $null }
            WorkingSetMB                = if ($p) { [math]::Round($p.WorkingSet64 / 1MB, 1) } else { $null }
            PrivateBytesMB              = if ($p) { [math]::Round($p.PrivateMemorySize64 / 1MB, 1) } else { $null }
            PagedMemoryMB               = if ($p) { [math]::Round($p.PagedMemorySize64 / 1MB, 1) } else { $null }
            VirtualMemoryMB             = if ($p) { [math]::Round($p.VirtualMemorySize64 / 1MB, 1) } else { $null }
            SystemTotalRAMMB            = if ($os) { [math]::Round($os.TotalVisibleMemorySize / 1024, 1) } else { $null }
            SystemFreeRAMMB             = if ($os) { [math]::Round($os.FreePhysicalMemory / 1024, 1) } else { $null }
            SystemAvailableMB           = if ($mem) { [math]::Round($mem.AvailableBytes / 1MB, 1) } else { $null }
            SystemCommitMB              = if ($mem) { [math]::Round($mem.CommittedBytes / 1MB, 1) } else { $null }
            CommitLimitMB               = if ($mem) { [math]::Round($mem.CommitLimit / 1MB, 1) } else { $null }
            PagefileAllocatedMB         = [math]::Round($pageAllocatedMB, 1)
            PagefileInUseMB             = [math]::Round($pageUsedMB, 1)
            GPU_DedicatedAllProcessesMB = $gpuDedicatedAllProcesses
            GPU_SharedAllProcessesMB    = $gpuSharedAllProcesses
        }

        if ($headerWritten) {
            $row | Export-Csv -LiteralPath $OutputPath -NoTypeInformation -Append -Encoding UTF8
        } else {
            $row | Export-Csv -LiteralPath $OutputPath -NoTypeInformation -Encoding UTF8
            $headerWritten = $true
        }
    }

    $free = if ($os) { [math]::Round($os.FreePhysicalMemory / 1024, 0) } else { -1 }
    $ws = if ($procs.Count -gt 0 -and $procs[0]) { [math]::Round(($procs | Measure-Object -Property WorkingSet64 -Sum).Sum / 1GB, 2) } else { 0 }
    Write-Host ("{0} | Tela WS={1} GB | Available RAM={2} MB | Pagefile used={3} MB" -f (Get-Date -Format "HH:mm:ss"), $ws, $free, [math]::Round($pageUsedMB, 0))
    Start-Sleep -Seconds $IntervalSeconds
}
