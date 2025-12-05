#!/bin/bash
# Run Worker Process

set -e

echo "Starting Firecracker Code Executor Worker..."

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo "Virtual environment not found. Creating..."
    python3 -m venv venv
fi

# Activate virtual environment
source venv/bin/activate

# Install dependencies if needed
if ! python -c "import pika" 2>/dev/null; then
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

# Check prerequisites
echo "Checking prerequisites..."

# Check KVM
if [ ! -c /dev/kvm ]; then
    echo "ERROR: /dev/kvm not found. KVM virtualization is required."
    exit 1
fi

# Check Firecracker
if [ ! -f "/usr/local/bin/firecracker" ]; then
    echo "ERROR: Firecracker binary not found at /usr/local/bin/firecracker"
    exit 1
fi

# Check assets
if [ ! -f "assets/vmlinux-5.10.223" ]; then
    echo "ERROR: Kernel not found at assets/vmlinux-5.10.223"
    exit 1
fi

if [ ! -f "assets/ubuntu-22.04.ext4" ]; then
    echo "ERROR: Rootfs not found at assets/ubuntu-22.04.ext4"
    exit 1
fi

echo "All prerequisites OK"

# Run worker
echo "Starting worker process..."
sudo -E python -m src.workers.worker_main
