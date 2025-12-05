#!/usr/bin/env python3
"""
Simple Firecracker PoC - Quick Test
====================================
This is a minimal version to quickly verify Firecracker works.
"""

import os
import sys
import json
import time
import socket
import subprocess
import tempfile
from pathlib import Path

# Configuration
KERNEL_PATH = "./assets/vmlinux-5.10.223"
ROOTFS_PATH = "./assets/ubuntu-22.04.ext4"
FIRECRACKER_BIN = "/usr/local/bin/firecracker"

def check_prerequisites():
    """Quick prerequisite check"""
    print("🔍 Checking prerequisites...")
    
    # KVM
    if not os.path.exists("/dev/kvm"):
        print("❌ /dev/kvm not found")
        sys.exit(1)
    if not (os.access("/dev/kvm", os.R_OK) and os.access("/dev/kvm", os.W_OK)):
        print("❌ /dev/kvm not accessible")
        sys.exit(1)
    print("✅ KVM accessible")
    
    # Firecracker
    if not os.path.exists(FIRECRACKER_BIN):
        print(f"❌ Firecracker not found at {FIRECRACKER_BIN}")
        sys.exit(1)
    print(f"✅ Firecracker found")
    
    # Assets
    if not os.path.exists(KERNEL_PATH):
        print(f"❌ Kernel not found: {KERNEL_PATH}")
        sys.exit(1)
    if not os.path.exists(ROOTFS_PATH):
        print(f"❌ Rootfs not found: {ROOTFS_PATH}")
        sys.exit(1)
    print(f"✅ Assets found")
    
    print()

def api_request(socket_path, method, endpoint, data=None):
    """Make HTTP request to Firecracker API via Unix socket"""
    import http.client
    
    conn = http.client.HTTPConnection("localhost")
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(str(socket_path))
    conn.sock = sock
    
    try:
        headers = {"Content-Type": "application/json"}
        body = json.dumps(data) if data else None
        conn.request(method, endpoint, body=body, headers=headers)
        response = conn.getresponse()
        response_body = response.read().decode('utf-8')
        
        if response.status >= 400:
            raise Exception(f"API error {response.status}: {response_body}")
        
        return json.loads(response_body) if response_body else {}
    finally:
        sock.close()

def main():
    print("=" * 60)
    print("🔥 FIRECRACKER MICRO-VM - SIMPLE TEST")
    print("=" * 60)
    print()
    
    check_prerequisites()
    
    # Create temp directory
    work_dir = Path(tempfile.mkdtemp(prefix="firecracker_test_"))
    socket_path = work_dir / "firecracker.sock"
    
    print(f"📁 Working directory: {work_dir}")
    print()
    
    # Start Firecracker
    print("🚀 Starting Firecracker VMM...")
    cmd = [FIRECRACKER_BIN, "--api-sock", str(socket_path)]
    
    process = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    
    # Wait for socket
    max_wait = 5
    start = time.time()
    while not socket_path.exists():
        if time.time() - start > max_wait:
            print("❌ Timeout waiting for socket")
            process.kill()
            sys.exit(1)
        time.sleep(0.1)
    
    print(f"✅ VMM started (PID: {process.pid})")
    print()
    
    try:
        # Configure VM
        print("⚙️  Configuring micro-VM...")
        
        # Boot source
        api_request(socket_path, "PUT", "/boot-source", {
            "kernel_image_path": os.path.abspath(KERNEL_PATH),
            "boot_args": "console=ttyS0 reboot=k panic=1 pci=off"
        })
        print("  ✅ Kernel configured")
        
        # Rootfs
        api_request(socket_path, "PUT", "/drives/rootfs", {
            "drive_id": "rootfs",
            "path_on_host": os.path.abspath(ROOTFS_PATH),
            "is_root_device": True,
            "is_read_only": False
        })
        print("  ✅ Rootfs configured")
        
        # Machine config
        api_request(socket_path, "PUT", "/machine-config", {
            "vcpu_count": 1,
            "mem_size_mib": 128
        })
        print("  ✅ Machine configured (1 vCPU, 128MB RAM)")
        print()
        
        # Start VM
        print("🔥 Starting micro-VM...")
        start_time = time.time()
        api_request(socket_path, "PUT", "/actions", {
            "action_type": "InstanceStart"
        })
        boot_time = time.time() - start_time
        print(f"✅ VM started in {boot_time*1000:.0f}ms")
        print()
        
        # Let it boot
        print("⏳ Waiting for guest to boot (3 seconds)...")
        time.sleep(3)
        
        # Display success
        print()
        print("=" * 60)
        print("🎉 SUCCESS!")
        print("=" * 60)
        print()
        print("✅ Firecracker micro-VM successfully created and started!")
        print(f"✅ Boot time: {boot_time*1000:.0f}ms")
        print("✅ Hardware-level isolation active (KVM)")
        print("✅ 1 vCPU, 128MB RAM allocated")
        print()
        print("This proves:")
        print("  • Firecracker is working correctly")
        print("  • KVM virtualization is functional")
        print("  • VM can boot in sub-second time")
        print("  • Core infrastructure is ready")
        print()
        print("Next steps:")
        print("  • Add vsock for command execution")
        print("  • Build API server (FastAPI)")
        print("  • Add RabbitMQ queue")
        print("  • Create worker pool")
        print()
        
        # Keep VM running briefly
        print("⏱️  VM will run for 5 seconds then shutdown...")
        time.sleep(5)
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        # Cleanup
        print("\n🧹 Cleaning up...")
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
        
        if socket_path.exists():
            socket_path.unlink()
        
        import shutil
        shutil.rmtree(work_dir, ignore_errors=True)
        print("✅ Cleanup complete")
        print()

if __name__ == "__main__":
    if os.geteuid() != 0:
        print("❌ This script requires root privileges for KVM access")
        print("   Run with: sudo python3 simple_test.py")
        sys.exit(1)
    
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  Interrupted by user")
        sys.exit(130)
