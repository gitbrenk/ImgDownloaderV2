@echo off
setlocal

where uv >nul 2>nul
if errorlevel 1 (
  choice /C YN /N /M "uv is required. Install uv now?"
  if errorlevel 2 exit /b 1
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
  where uv >nul 2>nul
  if errorlevel 1 (
    echo uv could not be found after installation. Open a new terminal and try again.
    pause
    exit /b 1
  )
)

if not exist ".venv" (
  choice /C YN /N /M "Create the project Python environment now?"
  if errorlevel 2 exit /b 1
)

uv sync
if errorlevel 1 (
  echo Failed to set up the project environment.
  pause
  exit /b 1
)

uv run python app.py
