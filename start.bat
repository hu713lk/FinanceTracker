@echo off
cd /d "%~dp0"
set "PY=py -3"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1 && goto run
set "PY=python"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1 && goto run
echo Python 3 is required: https://www.python.org/downloads/
echo Install version 3.9 or newer, tick "Add python.exe to PATH", then try again.
pause
exit /b 1

:run
%PY% server.py --open
pause
