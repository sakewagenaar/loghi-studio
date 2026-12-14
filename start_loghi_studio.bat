@echo off
rem Start Loghi-studio (when it is not running yet) and open it in the browser. Stop it with stop_loghi_studio.bat.
rem Another port: start_loghi_studio.bat 8772
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PY=
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set PY=python
if not defined PY py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set PY=py -3
if not defined PY goto nopython
%PY% launch.py start %*
if errorlevel 1 pause
exit /b
:nopython
echo Loghi-studio needs Python 3.10 or newer, and it was not found on this computer.
echo Loghi-studio heeft Python 3.10 of nieuwer nodig, en dat is niet gevonden op deze computer.
echo.
echo Install Python from https://www.python.org/downloads/ and tick "Add python.exe to PATH". Then try again.
echo Installeer Python via https://www.python.org/downloads/ en vink "Add python.exe to PATH" aan. Probeer het dan opnieuw.
pause
exit /b 1
