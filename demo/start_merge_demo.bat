@echo off
rem Double-click to start the "merge duplicates" demo for filming. Opens http://127.0.0.1:5001/expenses
cd /d "%~dp0.."
.venv\Scripts\python.exe demo\run_demo.py merge
pause
