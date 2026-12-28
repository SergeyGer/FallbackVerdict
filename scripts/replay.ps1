# One-command offline replay for Windows PowerShell.
# Creates the local virtualenv on first use. Exit code 1 means the expected
# BLOCK was reproduced; it is a policy result, not a tool failure.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Python = if ($env:PYTHON) { $env:PYTHON } else { "python" }

if (-not (Test-Path ".venv\Scripts\fv.exe")) {
    Write-Host "Bootstrapping the local Python environment (first run only)..." -ForegroundColor Yellow
    & $Python -m venv .venv
    & .venv\Scripts\python.exe -m pip install --quiet --upgrade pip
    & .venv\Scripts\python.exe -m pip install --quiet -e .
}

& .venv\Scripts\fv.exe replay --bundle examples/four-cases @args
exit $LASTEXITCODE
