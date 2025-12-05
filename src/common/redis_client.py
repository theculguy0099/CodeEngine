"""
Redis Client
============
Redis connection for result caching and real-time updates.
"""

import redis
import json
from typing import Optional, Any
from datetime import timedelta

from ..common.config import settings
from ..common.logger import api_logger


class RedisClient:
    """Redis client for caching and pub/sub"""
    
    def __init__(self):
        self.client: Optional[redis.Redis] = None
    
    def connect(self) -> None:
        """Connect to Redis"""
        try:
            self.client = redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB,
                password=settings.REDIS_PASSWORD,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5
            )
            
            # Test connection
            self.client.ping()
            api_logger.info(f"Connected to Redis at {settings.REDIS_HOST}:{settings.REDIS_PORT}")
            
        except Exception as e:
            api_logger.error(f"Failed to connect to Redis: {e}")
            raise
    
    def disconnect(self) -> None:
        """Close connection"""
        if self.client:
            self.client.close()
            api_logger.info("Disconnected from Redis")
    
    def set_result(self, job_id: str, result: dict, ttl: Optional[int] = None) -> None:
        """
        Store execution result.
        
        Args:
            job_id: Job ID
            result: Result dictionary
            ttl: Time to live in seconds (defaults to config)
        """
        try:
            key = f"result:{job_id}"
            value = json.dumps(result)
            ttl = ttl or settings.REDIS_RESULTS_TTL
            
            self.client.setex(key, ttl, value)
            api_logger.debug(f"Stored result for {job_id} (TTL: {ttl}s)")
            
        except Exception as e:
            api_logger.error(f"Failed to store result for {job_id}: {e}")
            raise
    
    def get_result(self, job_id: str) -> Optional[dict]:
        """
        Retrieve execution result.
        
        Args:
            job_id: Job ID
            
        Returns:
            Result dictionary or None if not found
        """
        try:
            key = f"result:{job_id}"
            value = self.client.get(key)
            
            if value:
                return json.loads(value)
            return None
            
        except Exception as e:
            api_logger.error(f"Failed to get result for {job_id}: {e}")
            return None
    
    def set_status(self, job_id: str, status: str) -> None:
        """Update job status"""
        try:
            key = f"status:{job_id}"
            self.client.setex(key, settings.REDIS_RESULTS_TTL, status)
            
            # Publish status update
            self.client.publish(f"status:{job_id}", status)
            
        except Exception as e:
            api_logger.error(f"Failed to set status for {job_id}: {e}")
    
    def get_status(self, job_id: str) -> Optional[str]:
        """Get job status"""
        try:
            key = f"status:{job_id}"
            return self.client.get(key)
        except Exception as e:
            api_logger.error(f"Failed to get status for {job_id}: {e}")
            return None
    
    def increment_metric(self, metric: str, value: int = 1) -> None:
        """Increment a metric counter"""
        try:
            key = f"metric:{metric}"
            self.client.incrby(key, value)
        except Exception as e:
            api_logger.error(f"Failed to increment metric {metric}: {e}")
    
    def get_metric(self, metric: str) -> int:
        """Get metric value"""
        try:
            key = f"metric:{metric}"
            value = self.client.get(key)
            return int(value) if value else 0
        except Exception as e:
            api_logger.error(f"Failed to get metric {metric}: {e}")
            return 0
    
    def decrement_metric(self, metric: str, value: int = 1) -> None:
        """Decrement a metric counter"""
        try:
            key = f"metric:{metric}"
            self.client.decrby(key, value)
        except Exception as e:
            api_logger.error(f"Failed to decrement metric {metric}: {e}")
    
    def add_execution_time(self, time_ms: int) -> None:
        """Add execution time to running average"""
        try:
            # Store in a list (keep last 1000 executions)
            self.client.lpush("execution_times", time_ms)
            self.client.ltrim("execution_times", 0, 999)
        except Exception as e:
            api_logger.error(f"Failed to add execution time: {e}")
    
    def get_avg_execution_time(self) -> float:
        """Get average execution time from recent executions"""
        try:
            times = self.client.lrange("execution_times", 0, -1)
            if times:
                times_int = [int(t) for t in times]
                return sum(times_int) / len(times_int)
            return 0.0
        except Exception as e:
            api_logger.error(f"Failed to get avg execution time: {e}")
            return 0.0
    
    def get_queue_length(self) -> int:
        """Get approximate queue length from RabbitMQ (via metrics)"""
        try:
            # This is tracked separately or can be queried from RabbitMQ API
            queued = self.get_metric("submissions_total")
            completed = self.get_metric("jobs_completed")
            failed = self.get_metric("jobs_failed")
            return max(0, queued - completed - failed)
        except Exception as e:
            api_logger.error(f"Failed to calculate queue length: {e}")
            return 0


# Global Redis client instance
redis_client = RedisClient()
