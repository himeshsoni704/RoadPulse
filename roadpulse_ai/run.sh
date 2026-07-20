#!/bin/bash
# RoadPulse AI Quick-Start Script

set -e

echo "🚗 RoadPulse AI — Initializing..."

# Check Python
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 not found. Please install Python 3.8+"
    exit 1
fi

echo "✓ Python found"

# Create venv if it doesn't exist
if [ ! -d "venv" ]; then
    echo "📦 Creating virtual environment..."
    python3 -m venv venv
fi

# Activate venv
source venv/bin/activate 2>/dev/null || . venv/Scripts/activate 2>/dev/null

echo "✓ Virtual environment activated"

# Install requirements
echo "📚 Installing dependencies..."
pip install -q -r requirements.txt

echo "✓ Dependencies installed"

# Check .env
if [ ! -f ".env" ]; then
    echo "⚙️  Creating .env from template..."
    cp .env.example .env
    echo "⚠️  Please edit .env and add your GEMINI_API_KEY"
    echo ""
    echo "Get a free key at: https://aistudio.google.com/app/apikey"
    echo ""
    read -p "Press enter when you've filled in .env..."
fi

# Check GEMINI_API_KEY
if ! grep -q "^GEMINI_API_KEY=" .env || grep "^GEMINI_API_KEY=$" .env > /dev/null 2>&1; then
    echo "❌ GEMINI_API_KEY not set in .env"
    echo "Please edit .env and add your API key, then run this script again."
    exit 1
fi

echo "✓ Configuration ready"

# Create uploads folder
mkdir -p uploads instance

echo "✓ Directories created"

# Initialize database and run
echo ""
echo "🚀 Starting RoadPulse AI..."
echo ""
echo "📍 Map: http://localhost:5000"
echo "📊 Admin: http://localhost:5000/admin"
echo ""
echo "Press Ctrl+C to stop"
echo ""

python app.py
