@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (
  echo Instalando por primera vez, espera unos minutos...
  python -m venv .venv || (echo Instala Python 3.10+ desde python.org y marca "Add to PATH" & pause & exit /b)
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\pip install -r requirements.txt
)
where ffmpeg >nul 2>nul || echo AVISO: no se encontro FFmpeg en el sistema. Se usara el incluido; para subtitulos instala: winget install Gyan.FFmpeg
.venv\Scripts\python app.py
pause
