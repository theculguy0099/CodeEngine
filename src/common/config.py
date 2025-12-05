"""
Configuration Management
========================
Centralized configuration using environment variables with sensible defaults.
"""

import os
from typing import Optional
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """Application settings"""
    
    # Application
    APP_NAME: str = "Firecracker Code Executor"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    
    # API Server
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000
    API_WORKERS: int = 4
    
    # RabbitMQ
    RABBITMQ_HOST: str = "localhost"
    RABBITMQ_PORT: int = 5672
    RABBITMQ_USER: str = "guest"
    RABBITMQ_PASSWORD: str = "guest"
    RABBITMQ_VHOST: str = "/"
    RABBITMQ_QUEUE_NAME: str = "code_execution"
    RABBITMQ_EXCHANGE_NAME: str = "code_executor"
    
    # Redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: Optional[str] = None
    REDIS_RESULTS_TTL: int = 3600  # 1 hour
    
    # PostgreSQL (optional - for persistent storage)
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    POSTGRES_DB: str = "code_executor"
    
    # Firecracker
    FIRECRACKER_BINARY: str = "/usr/local/bin/firecracker"
    KERNEL_PATH: str = "./assets/vmlinux-5.10.223"
    ROOTFS_PATH: str = "./assets/ubuntu-22.04.ext4"
    VM_VCPU_COUNT: int = 1
    VM_MEM_SIZE_MB: int = 128
    VM_BOOT_TIMEOUT: int = 10  # seconds
    
    # Execution Limits
    MAX_CODE_SIZE: int = 50000  # bytes
    MAX_TEST_CASES: int = 100
    MAX_TIME_LIMIT_MS: int = 30000
    MAX_MEMORY_LIMIT_MB: int = 512
    DEFAULT_TIME_LIMIT_MS: int = 5000
    DEFAULT_MEMORY_LIMIT_MB: int = 128
    
    # Worker
    WORKER_CONCURRENT_VMS: int = 10
    WORKER_PREFETCH_COUNT: int = 1
    WORKER_HEARTBEAT_INTERVAL: int = 30
    
    # Monitoring
    ENABLE_METRICS: bool = True
    METRICS_PORT: int = 9090
    
    # Security
    ENABLE_RATE_LIMITING: bool = True
    RATE_LIMIT_PER_MINUTE: int = 100
    REQUIRE_AUTH: bool = False
    JWT_SECRET: str = "change-this-secret-in-production"
    
    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance"""
    return Settings()


# Convenience accessors
settings = get_settings()
