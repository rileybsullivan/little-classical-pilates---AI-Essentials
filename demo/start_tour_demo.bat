@echo off
rem Double-click to start the six-minute tour demo. Opens the start page at http://127.0.0.1:5001/__demo/
cd /d "%~dp0.."
.venv\Scripts\python.exe demo\run_demo.py tour
pause
