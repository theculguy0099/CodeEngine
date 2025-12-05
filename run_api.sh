#!/bin/bash
# Run API Server

set -e

echo "Starting Firecracker Code Executor API Server..."

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo "Virtual environment not found. Creating..."
    python3 -m venv venv
fi

# Activate virtual environment
source venv/bin/activate

# Install dependencies if needed
if ! python -c "import fastapi" 2>/dev/null; then
    echo "Installing dependencies..."
    pip install -r requirements.txt
fi

# Check if .env exists
if [ ! -f ".env" ]; then
    echo "Creating .env from .env.example..."
    cp .env.example .env
fi

# Create logs directory
mkdir -p logs

# Run API server
echo "Starting API server on http://0.0.0.0:8000"
python -m src.api.main
