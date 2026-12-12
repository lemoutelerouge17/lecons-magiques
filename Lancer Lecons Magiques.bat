@echo off
chcp 65001 >nul
title Lecons Magiques
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Lecons Magiques n'est pas encore installe : lance d'abord Installer.bat
  pause
  exit /b 1
)
set PYTHONIOENCODING=utf-8
".venv\Scripts\python.exe" "app\lancer.py"
echo.
echo Lecons Magiques s'est arrete. Detail dans donnees\journal.log
pause
