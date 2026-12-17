@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name iKapu ^
  --icon ikapu\icon.ico ^
  --add-data "ikapu\icon.ico;ikapu" ^
  --collect-all pymobiledevice3 ^
  --collect-all customtkinter ^
  --collect-all pillow_heif ^
  --collect-binaries imageio_ffmpeg ^
  run.py
echo.
echo Done: dist\iKapu\iKapu.exe
pause
