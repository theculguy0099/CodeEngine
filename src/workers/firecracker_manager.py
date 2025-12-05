"""
Firecracker VM Manager
======================
Production-ready Firecracker micro-VM lifecycle management.
Integrates the proven simple_test.py logic into a reusable class.
"""

import os
import socket
import json
import subprocess
import time
import tempfile
import shutil
from typing import Optional, Dict, Any
from pathlib import Path
from dataclasses import dataclass

from ..common.config import settings
from ..common.logger import vm_logger
from ..common.utils import generate_vm_id


@dataclass
class VMConfig:
    """VM configuration"""
    vm_id: str
    vcpu_count: int = 1
    mem_size_mb: int = 128
    timeout_seconds: int = 10


class FirecrackerVM:
    """
    Manages a single Firecracker micro-VM instance.
    
    Lifecycle: __init__ -> configure() -> start() -> execute() -> cleanup()
    """
    
    def __init__(self, config: VMConfig):
        self.config = config
        self.vm_id = config.vm_id
        
        # Create temporary directory for VM artifacts
        self.temp_dir = Path(tempfile.mkdtemp(prefix=f"fc_{self.vm_id}_"))
        self.socket_path = self.temp_dir / "firecracker.sock"
        
        # Process handle
        self.process: Optional[subprocess.Popen] = None
        
        vm_logger.info(f"VM {self.vm_id} initialized with temp_dir={self.temp_dir}")
    
    def _api_request(self, method: str, endpoint: str, data: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Send HTTP request to Firecracker API over Unix socket.
        
        Args:
            method: HTTP method (GET, PUT, POST, PATCH)
            endpoint: API endpoint path
            data: Optional JSON payload
            
        Returns:
            Response as dictionary
            
        Raises:
            RuntimeError: If request fails
        """
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.connect(str(self.socket_path))
            
            # Build HTTP request
            body = ""
            if data:
                body = json.dumps(data)
            
            request = f"{method} {endpoint} HTTP/1.1\r\n"
            request += "Host: localhost\r\n"
            if body:
                request += f"Content-Length: {len(body)}\r\n"
                request += "Content-Type: application/json\r\n"
            request += "\r\n"
            if body:
                request += body
            
            sock.sendall(request.encode())
            
            # Read response
            response = b""
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                response += chunk
                if b"\r\n\r\n" in response:
                    # Check if we have full response
                    parts = response.split(b"\r\n\r\n", 1)
                    if len(parts) == 2:
                        headers, body = parts
                        # For simple responses, we may have everything
                        if b"Content-Length: 0" in headers or method == "PUT":
                            break
                        # Check if body is complete
                        try:
                            json.loads(body.decode())
                            break
                        except json.JSONDecodeError:
                            continue
            
            sock.close()
            
            # Parse response
            response_text = response.decode()
            if "\r\n\r\n" in response_text:
                header_part, body_part = response_text.split("\r\n\r\n", 1)
                status_line = header_part.split("\r\n")[0]
                status_code = int(status_line.split()[1])
                
                if status_code not in [200, 204]:
                    vm_logger.error(f"VM {self.vm_id} API error: {status_code} - {body_part}")
                    raise RuntimeError(f"API request failed with status {status_code}: {body_part}")
                
                if body_part:
                    return json.loads(body_part)
                return {}
            
            raise RuntimeError("Invalid HTTP response")
            
        except Exception as e:
            vm_logger.error(f"VM {self.vm_id} API request failed: {e}")
            raise RuntimeError(f"API request failed: {e}")
    
    def start_vmm(self) -> None:
        """Start Firecracker VMM process"""
        try:
            # Create log file beforehand (Firecracker can't create parent dirs)
            log_path = self.temp_dir / "firecracker.log"
            log_path.touch()
            
            cmd = [
                str(settings.FIRECRACKER_BINARY),
                "--api-sock", str(self.socket_path),
                "--log-path", str(log_path),
                "--level", "Error",
                "--show-level",
                "--show-log-origin"
            ]
            
            vm_logger.debug(f"VM {self.vm_id} starting VMM: {' '.join(cmd)}")
            
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL
            )
            
            # Wait for socket to be ready
            max_wait = 5
            for _ in range(max_wait * 10):
                # Check if process died
                if self.process.poll() is not None:
                    stdout, stderr = self.process.communicate()
                    raise RuntimeError(f"Firecracker process died: {stderr.decode()}")
                
                if self.socket_path.exists():
                    break
                time.sleep(0.1)
            else:
                # Process still running but no socket - check what happened
                stdout, stderr = self.process.communicate(timeout=1) if self.process.poll() is not None else (b"", b"")
                raise RuntimeError(f"Socket not created after {max_wait}s. stderr: {stderr.decode() if stderr else 'none'}")
            
            vm_logger.info(f"VM {self.vm_id} VMM started (PID: {self.process.pid})")
            
        except Exception as e:
            vm_logger.error(f"VM {self.vm_id} failed to start VMM: {e}")
            self.cleanup()
            raise
    
    def configure(self) -> None:
        """Configure VM with kernel, rootfs, and resources"""
        try:
            # Verify assets exist
            kernel_path = Path(settings.KERNEL_PATH).resolve()
            rootfs_path = Path(settings.ROOTFS_PATH).resolve()
            
            if not kernel_path.exists():
                raise FileNotFoundError(f"Kernel not found: {kernel_path}")
            if not rootfs_path.exists():
                raise FileNotFoundError(f"Rootfs not found: {rootfs_path}")
            
            # Configure boot source
            vm_logger.debug(f"VM {self.vm_id} configuring boot source")
            self._api_request("PUT", "/boot-source", {
                "kernel_image_path": str(kernel_path),
                "boot_args": "console=ttyS0 reboot=k panic=1 pci=off"
            })
            
            # Configure rootfs drive
            vm_logger.debug(f"VM {self.vm_id} configuring rootfs")
            self._api_request("PUT", "/drives/rootfs", {
                "drive_id": "rootfs",
                "path_on_host": str(rootfs_path),
                "is_root_device": True,
                "is_read_only": True
            })
            
            # Configure machine resources
            vm_logger.debug(f"VM {self.vm_id} configuring resources")
            self._api_request("PUT", "/machine-config", {
                "vcpu_count": self.config.vcpu_count,
                "mem_size_mib": self.config.mem_size_mb
            })
            
            vm_logger.info(f"VM {self.vm_id} configured successfully")
            
        except Exception as e:
            vm_logger.error(f"VM {self.vm_id} configuration failed: {e}")
            self.cleanup()
            raise
    
    def start(self) -> float:
        """
        Start the VM and boot guest.
        
        Returns:
            Boot time in milliseconds
        """
        try:
            vm_logger.debug(f"VM {self.vm_id} starting instance")
            start_time = time.time()
            
            self._api_request("PUT", "/actions", {
                "action_type": "InstanceStart"
            })
            
            boot_time_ms = (time.time() - start_time) * 1000
            vm_logger.info(f"VM {self.vm_id} booted in {boot_time_ms:.2f}ms")
            
            return boot_time_ms
            
        except Exception as e:
            vm_logger.error(f"VM {self.vm_id} failed to start: {e}")
            self.cleanup()
            raise
    
    def cleanup(self) -> None:
        """Clean up VM resources"""
        try:
            # Kill VMM process
            if self.process:
                vm_logger.debug(f"VM {self.vm_id} terminating VMM process")
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
                vm_logger.debug(f"VM {self.vm_id} VMM process terminated")
            
            # Remove temp directory
            if self.temp_dir.exists():
                vm_logger.debug(f"VM {self.vm_id} removing temp directory")
                shutil.rmtree(self.temp_dir, ignore_errors=True)
            
            vm_logger.info(f"VM {self.vm_id} cleaned up successfully")
            
        except Exception as e:
            vm_logger.error(f"VM {self.vm_id} cleanup error: {e}")


class FirecrackerManager:
    """
    Manages multiple Firecracker VMs with pooling.
    """
    
    def __init__(self, max_concurrent: int = 10):
        self.max_concurrent = max_concurrent
        self.active_vms: Dict[str, FirecrackerVM] = {}
        vm_logger.info(f"FirecrackerManager initialized (max_concurrent={max_concurrent})")
    
    def create_vm(
        self,
        vcpu_count: Optional[int] = None,
        mem_size_mb: Optional[int] = None
    ) -> FirecrackerVM:
        """
        Create and configure a new VM.
        
        Args:
            vcpu_count: Number of vCPUs (defaults to config)
            mem_size_mb: Memory size in MB (defaults to config)
            
        Returns:
            Configured and started VM instance
        """
        if len(self.active_vms) >= self.max_concurrent:
            raise RuntimeError(f"Maximum concurrent VMs reached ({self.max_concurrent})")
        
        vm_id = generate_vm_id()
        config = VMConfig(
            vm_id=vm_id,
            vcpu_count=vcpu_count or settings.VM_VCPU_COUNT,
            mem_size_mb=mem_size_mb or settings.VM_MEM_SIZE_MB,
            timeout_seconds=settings.VM_BOOT_TIMEOUT
        )
        
        vm = FirecrackerVM(config)
        
        try:
            vm.start_vmm()
            vm.configure()
            boot_time_ms = vm.start()
            
            # Store boot time for metrics
            vm.boot_time_ms = boot_time_ms
            
            self.active_vms[vm_id] = vm
            vm_logger.info(f"VM {vm_id} created and started ({len(self.active_vms)}/{self.max_concurrent} active)")
            
            return vm
            
        except Exception as e:
            vm_logger.error(f"Failed to create VM {vm_id}: {e}")
            vm.cleanup()
            raise
    
    def destroy_vm(self, vm_id: str) -> None:
        """Destroy a VM and clean up resources"""
        if vm_id in self.active_vms:
            vm = self.active_vms[vm_id]
            vm.cleanup()
            del self.active_vms[vm_id]
            vm_logger.info(f"VM {vm_id} destroyed ({len(self.active_vms)}/{self.max_concurrent} active)")
        else:
            vm_logger.warning(f"Attempted to destroy non-existent VM {vm_id}")
    
    def cleanup_all(self) -> None:
        """Clean up all active VMs"""
        vm_logger.info(f"Cleaning up {len(self.active_vms)} active VMs")
        for vm_id in list(self.active_vms.keys()):
            self.destroy_vm(vm_id)
