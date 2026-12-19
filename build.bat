@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" tools\make_licenses.py build\THIRD_PARTY_LICENSES.txt || exit /b 1
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name iKapu ^
  --icon ikapu\icon.ico ^
  --add-data "ikapu\icon.ico;ikapu" ^
  --add-data "LICENSE;." ^
  --add-data "build\THIRD_PARTY_LICENSES.txt;." ^
  --exclude-module symbolicator_server ^
  --collect-all pymobiledevice3 ^
  --collect-all customtkinter ^
  --collect-all pillow_heif ^
  --collect-binaries imageio_ffmpeg ^
  run.py || exit /b 1
copy /y LICENSE dist\iKapu\LICENSE.txt >nul
copy /y build\THIRD_PARTY_LICENSES.txt dist\iKapu\ >nul
echo.
echo Done: dist\iKapu\iKapu.exe
pause
