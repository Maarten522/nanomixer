@echo off
cd /d "%~dp0"
rem python-rtmidi heeft kant-en-klare builds tot Python 3.12, dus die versie heeft de voorkeur.
py -3.12 -m venv .venv 2>nul || python -m venv .venv
if errorlevel 1 (
  echo Python niet gevonden. Installeer Python 3.12 via https://www.python.org/downloads/
  pause
  exit /b 1
)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\pip install -r requirements.txt
if errorlevel 1 (
  echo Installatie mislukt. Gebruik Python 3.12 als python-rtmidi niet wil installeren.
  pause
  exit /b 1
)
echo.
echo Klaar! Dit vond ik op je pc:
.venv\Scripts\python nanomixer.py --list
echo.
echo Start nanoMixer met start.bat
pause
