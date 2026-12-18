param([ValidateRange(1,150)][int]$Epochs = 32, [switch]$Cpu)

$ErrorActionPreference = 'Stop'
$python = (Get-Command python.exe).Source
$venv = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (Test-Path -LiteralPath $venv -PathType Leaf) { $python = $venv }
$cuda = Join-Path $PSScriptRoot '_test_tmp\virgo_cuda\Scripts\python.exe'
if (-not $Cpu -and (Test-Path -LiteralPath $cuda -PathType Leaf)) {
    $python = $cuda
}
$previousDevices = $env:CUDA_VISIBLE_DEVICES
Push-Location -LiteralPath (Join-Path $PSScriptRoot 'VIRGO AI1\Backend')
try {
    if ($Cpu) { $env:CUDA_VISIBLE_DEVICES = '-1' }
    & $python -u -m virgo.slm.train_native --data ../Database --epochs $Epochs
    if ($LASTEXITCODE -ne 0) {
        throw "Training or verification failed. The previous active checkpoint is unchanged."
    }
} finally {
    $env:CUDA_VISIBLE_DEVICES = $previousDevices
    Pop-Location
}
