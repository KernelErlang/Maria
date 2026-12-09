@echo off
rem Double-click to install (or update) Maria from this folder, then open her. No administrator rights needed.
rem The policy flag applies to this one installer run only; it changes nothing on your system.
title Installing Maria
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" -Launch %*
echo.
pause
