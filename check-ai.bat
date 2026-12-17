@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" check_ai.py
    goto done
)
where py >nul 2>nul
if not errorlevel 1 (
    py -3 check_ai.py
    goto done
)
python check_ai.py
:done
set "CHECK_RESULT=%errorlevel%"
pause
exit /b %CHECK_RESULT%
