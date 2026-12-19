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
set ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
for /f %%v in ('.venv\Scripts\python.exe -c "import ikapu; print(ikapu.__version__)"') do set VERSION=%%v
if exist "%ISCC%" "%ISCC%" /Qp /DVersion=%VERSION% tools\installer.iss || exit /b 1
echo.
echo Done: dist\iKapu\iKapu.exe
pause
