@echo off
cd /d "%~dp0"
.venv\Scripts\python.exe -m dips_audit.panel
if errorlevel 1 pause
