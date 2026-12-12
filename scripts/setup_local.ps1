# AutoInfra - Windows PowerShell setup (equivalent of scripts/setup_local.sh)
#
#   .\scripts\setup_local.ps1                 # venv + requirements + migrations + ingest + RAG index
#   .\scripts\setup_local.ps1 -CreateDb       # also create the role/database named in .env
#   .\scripts\setup_local.ps1 -SkipPip        # reuse an existing .venv
#
# -CreateDb connects as the PostgreSQL superuser (default "postgres"); it prompts for the password
# unless $env:PG_SUPERPASSWORD is set. If script execution is blocked, run once:
#   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
param(
    [switch]$CreateDb,
    [switch]$SkipPip,
    [switch]$SkipRag,
    [string]$Python = "python"
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$VenvPy = Join-Path $Root ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPy)) {
    Write-Host "[setup] Creating virtualenv at .venv" -ForegroundColor Cyan
    & $Python -m venv .venv
}
if (-not $SkipPip) {
    Write-Host "[setup] Installing requirements (CPU torch preferred)" -ForegroundColor Cyan
    & $VenvPy -m pip install -q --upgrade pip
    & $VenvPy -m pip install -q -r requirements.txt
    # Fail fast if the CPU wheel index is unreachable instead of retrying for minutes
    & $VenvPy -m pip install -q --retries 0 --timeout 10 --extra-index-url https://download.pytorch.org/whl/cpu -r requirements/ml.txt
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[setup] CPU wheel index unavailable; installing PyPI torch instead" -ForegroundColor Yellow
        Get-Content requirements/ml.txt | Where-Object { $_ -notmatch '^torch' } | Set-Content .ml_requirements_notorch.txt
        & $VenvPy -m pip install -q torch -r .ml_requirements_notorch.txt
        Remove-Item .ml_requirements_notorch.txt
    }
}
if (-not (Test-Path ".env")) {
    Copy-Item .env.example .env
    Write-Host "[setup] Created .env from .env.example - set DB_PASSWORD before continuing if needed" -ForegroundColor Yellow
}
$argsList = @("scripts/setup_local.py")
if ($CreateDb) { $argsList += "--create-db" }
if ($SkipRag) { $argsList += "--skip-rag" }
& $VenvPy @argsList
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "[setup] Done. Run tests with: .venv\Scripts\python.exe -m pytest -q" -ForegroundColor Green
