@echo off
setlocal
cd /d "%~dp0"
set "STELLARIS_CONFIGURE_AI=1"
call "%~dp0run.bat"
