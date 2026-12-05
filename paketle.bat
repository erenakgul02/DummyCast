@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo DummyCast tasinabilir EXE paketi hazirlaniyor...
python -m pip show pyinstaller >nul 2>&1
if %errorlevel% neq 0 (
    echo PyInstaller kuruluyor...
    python -m pip install pyinstaller
)

python -m PyInstaller --noconfirm --clean --windowed --onedir ^
    --name DummyCast ^
    --icon assets\dummycast.ico ^
    --add-data "assets\dummycast.ico;assets" ^
    --collect-binaries imageio_ffmpeg ^
    --collect-data imageio_ffmpeg ^
    --copy-metadata imageio_ffmpeg ^
    --collect-binaries pyaudiowpatch ^
    --hidden-import win32job ^
    --hidden-import win32api ^
    --hidden-import win32con ^
    --exclude-module tkinter ^
    --exclude-module unittest ^
    main.py

if %errorlevel% neq 0 (
    echo.
    echo Paketleme sirasinda hata olustu.
    pause
    exit /b 1
)

powershell -NoProfile -Command "Compress-Archive -Path 'dist\DummyCast' -DestinationPath 'dist\DummyCast-Windows-x64.zip' -Force"
echo.
echo Hazir! Calistirilabilir uygulama: dist\DummyCast\DummyCast.exe
echo Paylasilabilir ZIP arsivi:       dist\DummyCast-Windows-x64.zip
pause
