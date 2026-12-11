@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" (
  echo Usage: deploy.bat 1.0.1 ["notes de version"]
  echo Exemple: deploy.bat 1.0.1 "Fix sync tray"
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy.ps1" %*
endlocal