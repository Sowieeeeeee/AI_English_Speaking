# One-command dev server (Windows PowerShell)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment..."
    python -m venv .venv
}

& ".\.venv\Scripts\Activate.ps1"

Write-Host "Installing dependencies..."
pip install -q -r requirements.txt

if (-not (Test-Path ".env")) {
    Write-Host "Copying .env.example -> .env (MOCK_MODE=true)"
    Copy-Item ".env.example" ".env"
}

Write-Host "Starting server at http://127.0.0.1:8000"
python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
