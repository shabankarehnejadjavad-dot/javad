
@echo off
chcp 65001 > nul
setlocal
cd /d "%~dp0"

title Gam Style - Bale Store Bot

echo ========================================
echo       GAM STYLE - BALE STORE BOT
echo ========================================
echo.

REM بررسی نصب بودن Python
py -3 --version > nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3 is not installed or unavailable.
    pause
    exit /b 1
)

REM ساخت محیط مجازی در صورت نیاز
if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating virtual environment...
    py -3 -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Could not create virtual environment.
        pause
        exit /b 1
    )
) else (
    echo [1/4] Virtual environment already exists.
)

REM فعال‌سازی محیط مجازی
echo [2/4] Activating virtual environment...
call ".venv\Scripts\activate.bat"
if errorlevel 1 (
    echo [ERROR] Could not activate virtual environment.
    pause
    exit /b 1
)

REM نصب وابستگی‌ها
echo [3/4] Installing dependencies...
python -m pip install --upgrade pip
if errorlevel 1 (
    echo [ERROR] Could not upgrade pip.
    pause
    exit /b 1
)

python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Dependency installation failed.
    pause
    exit /b 1
)

REM بررسی فایل تنظیمات
if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env" > nul
        echo [INFO] .env created from .env.example.
        echo [INFO] Configure it before starting the bot.
        pause
        exit /b 0
    ) else (
        echo [ERROR] Neither .env nor .env.example exists.
        pause
        exit /b 1
    )
)

REM اجرای ربات
echo [4/4] Starting bot...
echo.
python app.py

if errorlevel 1 (
    echo.
    echo [ERROR] Bot stopped with an error.
)

echo.
echo Bot process finished.
pause
