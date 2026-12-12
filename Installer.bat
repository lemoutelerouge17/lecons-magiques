@echo off
chcp 65001 >nul
title Lecons Magiques - Installation
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installeur\installer.ps1"
