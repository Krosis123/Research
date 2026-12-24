param(
    [Parameter(Mandatory)] [string] $Results,
    [string] $Python = 'python',
    [string] $StartAfter,
    [switch] $Extended,
    [switch] $Crossover
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$Results = [IO.Path]::GetFullPath($Results)
New-Item -ItemType Directory -Force -Path $Results | Out-Null
if ($StartAfter) {
    $waitUntil = (Get-Date).AddMinutes(20)
    while (!(Test-Path -LiteralPath $StartAfter)) {
        if ((Get-Date) -ge $waitUntil) { throw 'The CPU/GPU scheduling marker did not arrive' }
        Start-Sleep -Seconds 5
    }
}
Push-Location $root
try {
    $env:PYTHONPATH = $root
    $sizes = if ($Crossover) { @(64) } elseif ($Extended) { @(128,256,512,1024) } else { @(4,16,64,128) }
    foreach ($size in $sizes) {
        $repeats = if ($Crossover -or $size -le 16 -or ($Extended -and $size -eq 128)) { 3 } elseif ($Extended -and $size -le 512) { 2 } else { 1 }
        foreach ($case in @(3,4)) {
            $condition = if ($case -eq 3) { 4 } else { 3 }
            $inputPath = Join-Path $Results "input-matlab-case$case-$size.mat"
            if (!(Test-Path -LiteralPath $inputPath)) {
                & $Python tools/replicate_atlantis_cases.py $case $condition matlab-input $inputPath --starts $size --replicate 2
                if ($LASTEXITCODE) { throw 'Could not prepare the original MATLAB cohort' }
            }
            for ($repeat = 1; $repeat -le $repeats; $repeat++) {
                $stem = Join-Path $Results "matlab-case$case-$size-$repeat"
                $ledger = "$stem.run.json"
                if (!(Test-Path -LiteralPath $ledger)) {
                    $limit = if ($Extended -and $size -gt 128) { 265 } else { 165 }
                    & "$PSScriptRoot/run_atlantis_matlab_replication.ps1" $inputPath $stem -Mode paired -TimeoutSeconds $limit
                }
                if ($Extended -and $size -gt 128) {
                    $status = Get-Content -Raw -LiteralPath $ledger | ConvertFrom-Json
                    if ($status.status -ne 'matlab_returned') { break }
                }
            }
        }
    }
    $marker = if ($Crossover) { 'crossover-matlab.done' } elseif ($Extended) { 'extended-matlab.done' } else { 'matlab.done' }
    Set-Content -LiteralPath (Join-Path $Results $marker) -Value 'completed'
} finally {
    Pop-Location
}
