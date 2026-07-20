@echo off
REM RoadPulse AI Quick-Start Script for Windows

echo 🚗 RoadPulse AI — Initializing...

REM Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ Python not found. Please install Python 3.8+
    exit /b 1
)

echo ✓ Python found

REM Create venv if it doesn't exist
if not exist "venv" (
    echo 📦 Creating virtual environment...
    python -m venv venv
)

echo ✓ Virtual environment activated

REM Activate venv
call venv\Scripts\activate.bat

REM Install requirements
echo 📚 Installing dependencies...
pip install -q -r requirements.txt

echo ✓ Dependencies installed

REM Check .env
if not exist ".env" (
    echo ⚙️  Creating .env from template...
    copy .env.example .env
    echo ⚠️  Please edit .env and add your GEMINI_API_KEY
    echo.
    echo Get a free key at: https://aistudio.google.com/app/apikey
    echo.
    pause
)

REM Create directories
if not exist "uploads" mkdir uploads
if not exist "instance" mkdir instance

echo ✓ Directories created

REM Initialize database and run
echo.
echo 🚀 Starting RoadPulse AI...
echo.
echo 📍 Map: http://localhost:5000
echo 📊 Admin: http://localhost:5000/admin
echo.
echo Press Ctrl+C to stop
echo.

python app.py

pause
