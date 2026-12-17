@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" main.py
    goto done
)
where py >nul 2>nul
if not errorlevel 1 (
    py -3 main.py
    goto done
)
python main.py
:done
if errorlevel 1 pause
