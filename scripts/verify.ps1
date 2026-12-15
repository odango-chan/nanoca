$ErrorActionPreference = "Stop"

# Cross-platform verification gate wrapper for Windows.
# All orchestration and logging live in verify.py so Windows and Linux run the
# same logic; pass arguments straight through.

$repoRoot = Split-Path -Parent $PSScriptRoot
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    Write-Host "Python 3.11+ is required but 'python' was not found on PATH." -ForegroundColor Red
    exit 2
}

$verify = Join-Path $PSScriptRoot "verify.py"
& $python.Source $verify @args
exit $LASTEXITCODE
