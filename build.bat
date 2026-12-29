@echo off
rem Bouwt dist\nanoMixer\nanoMixer.exe en dist\nanoMixer-Setup.exe
cd /d "%~dp0"
if not exist .venv-build\Scripts\python.exe (
  py -3.11 -m venv .venv-build 2>nul || python -m venv .venv-build
  if errorlevel 1 exit /b 1
)
.venv-build\Scripts\python -m pip install -q -r requirements.txt pyinstaller==6.22.3
if errorlevel 1 exit /b 1
.venv-build\Scripts\python -m PyInstaller --noconfirm --distpath dist --workpath build packaging\nanomixer.spec
if errorlevel 1 exit /b 1

if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC (
  echo De exe staat in dist\nanoMixer, maar voor de installer is Inno Setup 6 nodig:
  echo   winget install JRSoftware.InnoSetup
  exit /b 1
)
"%ISCC%" /Qp packaging\installer.iss
if errorlevel 1 exit /b 1
echo Klaar: dist\nanoMixer-Setup.exe
