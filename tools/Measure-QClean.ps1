# Non-destructive local diagnostics. Starts the built executable, does not scan or clean.
param(
    [string]$Exe = (Join-Path $PSScriptRoot '..\dist\Q-Clean.exe'),
    [ValidateRange(5, 60)][int]$Seconds = 10
)
$ErrorActionPreference = 'Stop'
$path = (Resolve-Path -LiteralPath $Exe).Path
Write-Host "Close other Q-Clean windows before starting. Don't scan or clean during this measurement."
$clock = [Diagnostics.Stopwatch]::StartNew()
$process = Start-Process -FilePath $path -PassThru
Read-Host 'Press Enter here when the Q-Clean window is fully ready' | Out-Null
$ready = $clock.Elapsed.TotalMilliseconds
function Get-TreeSnapshot([int]$RootId) {
    $all = @(Get-CimInstance Win32_Process | Select-Object ProcessId, ParentProcessId)
    $ids = [Collections.Generic.HashSet[int]]::new()
    [void]$ids.Add($RootId)
    do {
        $count = $ids.Count
        foreach ($p in $all) {
            if ($ids.Contains([int]$p.ParentProcessId)) { [void]$ids.Add([int]$p.ProcessId) }
        }
    } until ($ids.Count -eq $count)
    $result = @{}
    foreach ($id in $ids) {
        $p = Get-Process -Id $id -ErrorAction SilentlyContinue
        if ($p) {
            try {
                $key = "$($p.Id):$($p.StartTime.Ticks)"
                $result[$key] = @{ CPU = [double]$p.CPU; Private = [double]$p.PrivateMemorySize64; Working = [double]$p.WorkingSet64 }
            } catch { }
        }
    }
    return $result
}
$start = Get-TreeSnapshot $process.Id
$sampleClock = [Diagnostics.Stopwatch]::StartNew()
Start-Sleep -Seconds $Seconds
$end = Get-TreeSnapshot $process.Id
$elapsed = $sampleClock.Elapsed.TotalSeconds
if ($end.Count -eq 0) { throw 'No Q-Clean process tree remained available.' }
$cpu = 0.0; $private = 0.0; $working = 0.0
foreach ($key in $end.Keys) {
    if ($start.ContainsKey($key)) { $cpu += [Math]::Max(0, $end[$key].CPU - $start[$key].CPU) }
    $private += $end[$key].Private
    $working += $end[$key].Working
}
$record = [ordered]@{
    version = '1.0.0'
    approximate_interactive_startup_ms = [Math]::Round($ready)
    sample_seconds = [Math]::Round($elapsed, 2)
    processes_in_tree = $end.Count
    private_memory_mib = [Math]::Round($private / 1MB, 1)
    summed_working_set_mib = [Math]::Round($working / 1MB, 1)
    estimated_cpu_percent_of_machine = [Math]::Round(100 * $cpu / $elapsed / [Environment]::ProcessorCount, 2)
    notes = 'Interactive startup includes reaction time. CPU includes surviving observed processes only. Working-set sum may double-count shared pages. This is a local idle sample, not a benchmark of scanning or cleaning.'
}
$record | ConvertTo-Json
Write-Host 'Q-Clean stays open. Close it normally when finished.'
