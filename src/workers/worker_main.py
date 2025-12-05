"""
Worker Process
==============
Consumes jobs from RabbitMQ and executes code in Firecracker VMs.
"""

import json
import signal
import sys
from typing import Optional

import pika

from ..models.schemas import (
    Language,
    TestCase,
    SubmissionStatus,
    SubmissionResult,
    ExecutionDetails
)
from ..common.config import settings
from ..common.logger import worker_logger
from ..common.queue import QueueConnection
from ..common.redis_client import RedisClient
from ..common.utils import get_timestamp
from .firecracker_manager import FirecrackerManager
from .executor import CodeExecutor, ExecutionContext


class CodeExecutionWorker:
    """
    Worker that processes code execution jobs.
    """
    
    def __init__(self):
        self.queue_conn = QueueConnection()
        self.redis_client = RedisClient()
        self.vm_manager = FirecrackerManager(
            max_concurrent=settings.WORKER_CONCURRENT_VMS
        )
        self.running = True
        
        # Setup signal handlers
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        worker_logger.info("Worker initialized")
    
    def _signal_handler(self, signum, frame):
        """Handle shutdown signals"""
        worker_logger.info(f"Received signal {signum}, shutting down...")
        self.running = False
        self.queue_conn.channel.stop_consuming()
    
    def start(self):
        """Start the worker"""
        try:
            worker_logger.info("Starting worker...")
            
            # Connect to services
            self.queue_conn.connect()
            self.redis_client.connect()
            
            worker_logger.info("Worker started, waiting for jobs...")
            
            # Start consuming
            self.queue_conn.consume(
                callback=self._process_job,
                prefetch_count=settings.WORKER_PREFETCH_COUNT
            )
            
        except KeyboardInterrupt:
            worker_logger.info("Worker interrupted by user")
        except Exception as e:
            worker_logger.error(f"Worker error: {e}", exc_info=True)
        finally:
            self._cleanup()
    
    def _process_job(
        self,
        ch: pika.channel.Channel,
        method: pika.spec.Basic.Deliver,
        properties: pika.spec.BasicProperties,
        body: bytes
    ):
        """
        Process a single job from the queue.
        
        Args:
            ch: Channel
            method: Delivery method
            properties: Message properties
            body: Message body
        """
        job_id = None
        
        try:
            # Parse message
            message = json.loads(body.decode())
            job_id = message.get("job_id")
            
            worker_logger.info(f"Processing job {job_id}")
            
            # Update status
            self.redis_client.set_status(job_id, SubmissionStatus.PROCESSING.value)
            
            # Extract job details
            language = Language(message["language"])
            code = message["code"]
            test_cases = [TestCase(**tc) for tc in message["test_cases"]]
            time_limit_ms = message["time_limit_ms"]
            memory_limit_mb = message["memory_limit_mb"]
            
            # Create VM
            worker_logger.info(f"Job {job_id}: Creating VM")
            self.redis_client.increment_metric("active_vms")
            vm = self.vm_manager.create_vm(
                vcpu_count=settings.VM_VCPU_COUNT,
                mem_size_mb=settings.VM_MEM_SIZE_MB
            )
            
            try:
                # Update status
                self.redis_client.set_status(job_id, SubmissionStatus.RUNNING.value)
                
                # Execute code
                worker_logger.info(f"Job {job_id}: Executing code")
                executor = CodeExecutor(vm)
                
                context = ExecutionContext(
                    language=language,
                    code=code,
                    test_cases=test_cases,
                    time_limit_ms=time_limit_ms,
                    memory_limit_mb=memory_limit_mb
                )
                
                exec_result = executor.execute(context)
                
                # Check if there was a compilation or execution error
                if exec_result.get("error_message"):
                    # Compilation or other error
                    execution_details = ExecutionDetails(
                        vm_boot_time_ms=int(vm.boot_time_ms) if hasattr(vm, 'boot_time_ms') else None,
                        total_execution_time_ms=0,
                        peak_memory_mb=0.0,
                        vm_id=vm.vm_id,
                        test_results=[]
                    )
                    result = SubmissionResult(
                        job_id=job_id,
                        status=SubmissionStatus.COMPLETED,
                        execution_details=execution_details,
                        error_message=exec_result["error_message"]
                    )
                else:
                    # Build ExecutionDetails from executor result
                    execution_details = ExecutionDetails(
                        vm_boot_time_ms=int(vm.boot_time_ms) if hasattr(vm, 'boot_time_ms') else None,
                        total_execution_time_ms=exec_result["total_time_ms"],
                        peak_memory_mb=exec_result["peak_memory_mb"],
                        vm_id=vm.vm_id,
                        test_results=exec_result["test_results"]
                    )
                    
                    # Create result
                    result = SubmissionResult(
                        job_id=job_id,
                        status=SubmissionStatus.COMPLETED,
                        execution_details=execution_details
                    )
                
                # Store result
                self.redis_client.set_result(job_id, result.model_dump())
                self.redis_client.set_status(job_id, SubmissionStatus.COMPLETED.value)
                
                # Update metrics
                self.redis_client.increment_metric("jobs_completed")
                self.redis_client.increment_metric(f"jobs_completed_{language.value}")
                
                # Track execution time
                if execution_details.total_execution_time_ms:
                    self.redis_client.add_execution_time(execution_details.total_execution_time_ms)
                
                worker_logger.info(f"Job {job_id} completed successfully")
                
            finally:
                # Cleanup VM
                worker_logger.info(f"Job {job_id}: Destroying VM")
                self.vm_manager.destroy_vm(vm.vm_id)
                self.redis_client.decrement_metric("active_vms")
            
            # Acknowledge message
            ch.basic_ack(delivery_tag=method.delivery_tag)
            
        except Exception as e:
            worker_logger.error(f"Job {job_id} failed: {e}", exc_info=True)
            
            # Store error result
            if job_id:
                error_result = SubmissionResult(
                    job_id=job_id,
                    status=SubmissionStatus.ERROR,
                    execution_details=ExecutionDetails(
                        execution_result="ERROR",
                        total_time_ms=0,
                        total_memory_kb=0,
                        test_results=[],
                        error_message=str(e)
                    )
                )
                
                self.redis_client.set_result(job_id, error_result.model_dump())
                self.redis_client.set_status(job_id, SubmissionStatus.ERROR.value)
                self.redis_client.increment_metric("jobs_failed")
            
            # Reject message (don't requeue to avoid infinite loops)
            ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
    
    def _cleanup(self):
        """Cleanup resources"""
        worker_logger.info("Cleaning up worker resources...")
        
        try:
            self.vm_manager.cleanup_all()
            self.queue_conn.disconnect()
            self.redis_client.disconnect()
        except Exception as e:
            worker_logger.error(f"Cleanup error: {e}")
        
        worker_logger.info("Worker shutdown complete")


def main():
    """Worker entry point"""
    worker_logger.info("=" * 60)
    worker_logger.info(f"Starting {settings.APP_NAME} Worker")
    worker_logger.info(f"Version: {settings.APP_VERSION}")
    worker_logger.info("=" * 60)
    
    worker = CodeExecutionWorker()
    worker.start()
    
    sys.exit(0)


if __name__ == "__main__":
    main()
