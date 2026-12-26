param(
    [Parameter(Mandatory)] [string] $InputFile,
    [Parameter(Mandatory)] [string] $Output,
    [ValidateSet('deterministic','prune','full','archived','paired')] [string] $Mode = 'deterministic',
    [int] $TimeoutSeconds = 125,
    [int] $MaxRssMiB = 0,
    [string] $Matlab = 'C:/Program Files/MATLAB/R2016a/bin/matlab.exe'
)
$ErrorActionPreference = 'Stop'
if ($TimeoutSeconds -lt 1 -or $TimeoutSeconds -gt 300) { throw 'Use a bounded worker deadline' }
$inputPath = (Resolve-Path -LiteralPath $InputFile).Path.Replace('\','/')
$sourcePath = (Resolve-Path -LiteralPath $PSScriptRoot).Path.Replace('\','/')
$destination = [IO.Path]::GetFullPath($Output).Replace('\','/')
foreach($part in @($sourcePath,$destination,$inputPath)) {
    if ($part.Contains([char]34) -or $part.Contains([char]39)) { throw 'The MATLAB paths must not contain quote characters' }
}
if ((Test-Path -LiteralPath "$destination.mat") -or (Test-Path -LiteralPath "$destination.run.json")) {
    throw 'The output stem already exists'
}
$known = @(Get-Process -Name matlab -ErrorAction SilentlyContinue | ForEach-Object Id)
$runInfo = [ordered]@{mode=$Mode; timeout_s=$TimeoutSeconds; status='running'; max_rss_mib=0; wrapper_rss_mib=0}
$timer = [Diagnostics.Stopwatch]::StartNew()
if ($Mode -eq 'paired') {
    $call = "benchmark_matlab_cases('$inputPath','$destination.mat',200)"
} else {
    $call = "replicate_atlantis_matlab('$inputPath','$destination.mat','$Mode',200)"
}
$expr = "addpath('$sourcePath'); try, $call; catch e, disp(getReport(e)); end, exit"
$child = Start-Process -FilePath $Matlab -ArgumentList ('-wait -nosplash -nodesktop -logfile "'+$destination+'.log" -r "'+$expr+'"') -WindowStyle Hidden -PassThru
try {
    while (!$child.WaitForExit(200) -and $timer.Elapsed.TotalSeconds -lt $TimeoutSeconds) {
        foreach ($observed in (Get-Process -Name matlab -ErrorAction SilentlyContinue)) {
            if ($observed.Id -eq $child.Id) {
                $runInfo.wrapper_rss_mib = [Math]::Max($runInfo.wrapper_rss_mib,$observed.WorkingSet64 / 1MB)
            } elseif ($observed.Id -notin $known) {
                $runInfo.max_rss_mib = [Math]::Max($runInfo.max_rss_mib,$observed.WorkingSet64 / 1MB)
            }
        }
        if ($MaxRssMiB -gt 0 -and $runInfo.max_rss_mib -gt $MaxRssMiB) {
            $child.Kill($true)
            $child.WaitForExit()
            $runInfo.status = 'out_of_memory'
            break
        }
    }
    if (!$child.HasExited) {
        $child.Kill($true)
        $child.WaitForExit()
        $runInfo.status = 'worker_timeout'
    } elseif ($runInfo.status -eq 'out_of_memory') {
        $runInfo.memory_cap_mib = $MaxRssMiB
    } elseif (Test-Path -LiteralPath "$destination.mat") {
        $runInfo.status = 'matlab_returned'
    } else {
        $runInfo.status = 'worker_failed'
    }
} finally {
    $runInfo.process_wall_s = $timer.Elapsed.TotalSeconds
    $runInfo | ConvertTo-Json | Set-Content -Encoding utf8 -LiteralPath "$destination.run.json"
}
