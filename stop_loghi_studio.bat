@echo off
rem Stop Loghi-studio. While Loghi is reading a book, it asks first.
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PY=
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set PY=python
if not defined PY py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set PY=py -3
if not defined PY goto nopython
%PY% launch.py stop %*
if errorlevel 1 (pause) else ("%SystemRoot%\System32\timeout.exe" /t 5 >nul)
exit /b
:nopython
echo Loghi-studio needs Python 3.10 or newer, and it was not found on this computer.
echo Loghi-studio heeft Python 3.10 of nieuwer nodig, en dat is niet gevonden op deze computer.
echo.
echo Install Python from https://www.python.org/downloads/ and tick "Add python.exe to PATH". Then try again.
echo Installeer Python via https://www.python.org/downloads/ en vink "Add python.exe to PATH" aan. Probeer het dan opnieuw.
pause
exit /b 1
