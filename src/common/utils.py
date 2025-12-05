"""
Utility Functions
=================
Helper functions used across the application.
"""

import uuid
import hashlib
import asyncio
from typing import Optional
from datetime import datetime
from pathlib import Path


def generate_job_id() -> str:
    """Generate unique job ID"""
    return f"job_{uuid.uuid4().hex[:12]}"


def generate_vm_id() -> str:
    """Generate unique VM ID"""
    return f"vm_{uuid.uuid4().hex[:8]}"


def hash_code(code: str) -> str:
    """Generate SHA256 hash of code"""
    return hashlib.sha256(code.encode()).hexdigest()


async def run_with_timeout(coro, timeout: float):
    """Run coroutine with timeout"""
    try:
        return await asyncio.wait_for(coro, timeout=timeout)
    except asyncio.TimeoutError:
        raise TimeoutError(f"Operation timed out after {timeout}s")


def ensure_directory(path: str) -> Path:
    """Ensure directory exists, create if not"""
    directory = Path(path)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def get_timestamp() -> str:
    """Get current ISO timestamp"""
    return datetime.utcnow().isoformat() + "Z"


def format_bytes(bytes_count: int) -> str:
    """Format bytes to human readable string"""
    for unit in ['B', 'KB', 'MB', 'GB']:
        if bytes_count < 1024.0:
            return f"{bytes_count:.2f} {unit}"
        bytes_count /= 1024.0
    return f"{bytes_count:.2f} TB"


def format_duration(milliseconds: int) -> str:
    """Format duration in ms to human readable string"""
    if milliseconds < 1000:
        return f"{milliseconds}ms"
    seconds = milliseconds / 1000
    if seconds < 60:
        return f"{seconds:.2f}s"
    minutes = seconds / 60
    return f"{minutes:.2f}m"
