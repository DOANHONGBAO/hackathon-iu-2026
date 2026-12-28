@echo off
setlocal
cd /d "%~dp0"
set PORT=8000

if not exist "frontend\dist\index.html" (
  echo [start_server] Building frontend...
  pushd frontend
  if not exist "node_modules" call npm install
  call npm run build
  popd
)

echo ==================================================================
echo  SPaDe Cutting Plan Studio - IT Hackathon 2026 Final Round
echo  Local URL : http://127.0.0.1:%PORT%
echo  Public URL: cloudflared tunnel --url http://localhost:%PORT%
echo ==================================================================

if exist ".venv\Scripts\uvicorn.exe" (
  .venv\Scripts\uvicorn.exe backend.main:app --host 0.0.0.0 --port %PORT% --workers 1
) else (
  uvicorn backend.main:app --host 0.0.0.0 --port %PORT% --workers 1
)
