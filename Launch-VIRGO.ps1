param([switch]$NoReload, [switch]$AutoReload)

$ErrorActionPreference = 'Stop'
$frontend = Join-Path $PSScriptRoot 'VIRGO AI1\Frontend'
$entry = Join-Path $frontend 'launch.py'
if (-not (Test-Path -LiteralPath $entry -PathType Leaf)) {
    throw "Virgo entry point was not found: $entry"
}
$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (Test-Path -LiteralPath $venvPython -PathType Leaf) {
    $pythonPath = $venvPython
} else {
    $python = Get-Command python -ErrorAction SilentlyContinue
    $pythonPath = if ($null -eq $python) { $null } else { $python.Source }
}
if ($null -eq $pythonPath) {
    throw 'Python 3.14 x64 is required. Install it and the dependencies in VIRGO AI1\Backend\requirements.txt.'
}
$runtime = & $pythonPath -c 'import sys,struct; print(f"{sys.version_info.major}.{sys.version_info.minor}:{struct.calcsize(chr(80)) * 8}")'
if ($runtime -ne '3.14:64') {
    throw "This package requires Python 3.14 x64 for its native extension; found $runtime."
}
Set-Location -LiteralPath $frontend
$env:PYTHONUTF8 = '1'
if ($NoReload -or -not $AutoReload) {
    & $pythonPath $entry
    exit $LASTEXITCODE
}
do {
    & $pythonPath $entry --auto-reload
    $virgoExitCode = $LASTEXITCODE
} while ($virgoExitCode -eq 75)
exit $virgoExitCode
