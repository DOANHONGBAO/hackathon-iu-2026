$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

$Port = if ($env:PORT) { $env:PORT } else { "8000" }
$Uvicorn = if (Test-Path ".venv\Scripts\uvicorn.exe") { ".venv\Scripts\uvicorn.exe" } else { "uvicorn" }

if (-not (Test-Path "frontend\dist\index.html")) {
    Write-Host "[start_server] Building frontend..."
    Push-Location frontend
    if (-not (Test-Path "node_modules")) { npm install }
    npm run build
    Pop-Location
}

Write-Host "=================================================================="
Write-Host " SPaDe Cutting Plan Studio - IT Hackathon 2026 Final Round"
Write-Host " Local URL : http://127.0.0.1:$Port"
Write-Host " Public URL: cloudflared tunnel --url http://localhost:$Port"
Write-Host "=================================================================="

& $Uvicorn backend.main:app --host 0.0.0.0 --port $Port --workers 1
