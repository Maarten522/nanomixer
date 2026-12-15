@echo off
cd /d "%~dp0"
echo 1) Lijst van apps, audio-apparaten en MIDI-poorten
echo 2) MIDI-monitor (zie welke knop wat stuurt)
set /p k=Keuze: 
if "%k%"=="1" .venv\Scripts\python nanomixer.py --list
if "%k%"=="2" .venv\Scripts\python nanomixer.py --monitor
pause
