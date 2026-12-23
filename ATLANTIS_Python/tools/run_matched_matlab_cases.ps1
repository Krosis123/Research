param(
    [Parameter(Mandatory)] [string] $Results,
    [string] $Python = 'python',
    [string] $StartAfter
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
    foreach ($size in @(4,16,64,128)) {
        $repeats = if ($size -le 16) { 3 } else { 1 }
        foreach ($case in @(3,4)) {
            $condition = if ($case -eq 3) { 4 } else { 3 }
            $inputPath = Join-Path $Results "input-matlab-case$case-$size.mat"
            if (!(Test-Path -LiteralPath $inputPath)) {
                & $Python tools/replicate_atlantis_cases.py $case $condition matlab-input $inputPath --starts $size --replicate 2
                if ($LASTEXITCODE) { throw 'Could not prepare the original MATLAB cohort' }
            }
            for ($repeat = 1; $repeat -le $repeats; $repeat++) {
                $stem = Join-Path $Results "matlab-case$case-$size-$repeat"
                if (!(Test-Path -LiteralPath "$stem.run.json")) {
                    & "$PSScriptRoot/run_atlantis_matlab_replication.ps1" $inputPath $stem -Mode paired -TimeoutSeconds 165
                }
            }
        }
    }
    Set-Content -LiteralPath (Join-Path $Results 'matlab.done') -Value 'completed'
} finally {
    Pop-Location
}
