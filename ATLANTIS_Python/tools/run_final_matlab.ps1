param(
    [Parameter(Mandatory)] [string] $Results,
    [ValidateSet('original','scale','controls','principal')] [string] $Stage = 'original',
    [string] $Models,
    [int] $Repeats = 3
)
$ErrorActionPreference = 'Stop'
$Results = [IO.Path]::GetFullPath($Results)
New-Item -Path $Results -ItemType Directory -Force | Out-Null
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:PYTHONPATH = '.'

function Run-Matlab([string] $Key, [string] $InputFile, [int] $Trials) {
    for ($replicate = 1; $replicate -le $Trials; $replicate++) {
        $stem = Join-Path $Results "matlab-$Key-$replicate"
        if (!(Test-Path -LiteralPath "$stem.run.json")) {
            & "$PSScriptRoot/run_atlantis_matlab_replication.ps1" $InputFile $stem -Mode paired `
                -TimeoutSeconds 290 -MaxRssMiB 4096
        }
        $outcome = Get-Content -Raw -LiteralPath "$stem.run.json" | ConvertFrom-Json
        Write-Output "$Key trial $replicate $($outcome.status)"
        if ($outcome.status -ne 'matlab_returned') { break }
    }
}

if ($Stage -eq 'scale') {
    if (!$Models) { throw 'Provide the directory of fingerprinted source cohorts' }
    $admitted = @{}
    foreach ($name in 'cancer183','epi300','metabolism355','imc720','skin760','ra1076','ecoli1087') {
        $admitted[$name] = $true
    }
    foreach ($size in 8,128,1024,10000) {
        foreach ($name in 'cancer183','epi300','metabolism355','imc720','skin760','ra1076','ecoli1087') {
            if (!$admitted[$name]) { continue }
            $key = "$name-$size"
            $payload = Join-Path $Results "input-$key.mat"
            if (!(Test-Path -LiteralPath $payload)) {
                $log = Join-Path $Results "input-$key.log"
                python -m tools.prepare_final_benchmarks matlab (Join-Path $Models "$key.json") $payload 2>&1 |
                    Set-Content -LiteralPath $log
                if ($LASTEXITCODE) {
                    $admitted[$name] = $false
                    Write-Output "$key truth-table adapter did not admit the model"
                    continue
                }
            }
            Run-Matlab $key $payload 1
            $record = Get-Content -Raw -LiteralPath (Join-Path $Results "matlab-$key-1.run.json") | ConvertFrom-Json
            if ($record.status -ne 'matlab_returned') { $admitted[$name] = $false }
        }
    }
} else {
    if ($Stage -eq 'original') {
        $work = @('1:0')+@(0..7 | ForEach-Object { "2:$_" })
    } elseif ($Stage -eq 'principal') {
        $work = @('1:0','2:0')
    } else {
        $work = @('3:4','4:3')
    }
    foreach ($case in $work) {
        $number,$condition = $case -split ':'
        $key = 'case{0}-{1:d2}-r2' -f [int]$number,[int]$condition
        $payload = Join-Path $Results "input-$key.mat"
        if (!(Test-Path -LiteralPath $payload)) {
            python tools/replicate_atlantis_cases.py $number $condition matlab-input $payload --replicate 2
            if ($LASTEXITCODE) { throw "Could not reproduce the original input for $key" }
        }
        Run-Matlab $key $payload $Repeats
    }
}
Set-Content -LiteralPath (Join-Path $Results "matlab-$Stage.done") -Value 'finished'
