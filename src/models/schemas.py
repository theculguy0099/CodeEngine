"""
Data Models for Code Execution Engine
======================================
Pydantic models for request/response validation and data structures.
"""

from enum import Enum
from typing import Optional, List, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field, validator


class Language(str, Enum):
    """Supported programming languages"""
    PYTHON = "python"
    CPP = "cpp"
    JAVA = "java"
    JAVASCRIPT = "javascript"
    GO = "go"


class SubmissionStatus(str, Enum):
    """Execution status states"""
    QUEUED = "queued"
    PROCESSING = "processing"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMEOUT = "timeout"
    ERROR = "error"


class ExecutionResult(str, Enum):
    """Test case result"""
    PASSED = "passed"
    FAILED = "failed"
    WRONG_ANSWER = "wrong_answer"
    RUNTIME_ERROR = "runtime_error"
    TIME_LIMIT_EXCEEDED = "time_limit_exceeded"
    MEMORY_LIMIT_EXCEEDED = "memory_limit_exceeded"
    TIMEOUT = "timeout"
    COMPILATION_ERROR = "compilation_error"


class TestCase(BaseModel):
    """Individual test case"""
    input: str = Field(default="", description="Input to the program")
    expected_output: str = Field(..., description="Expected output")
    timeout_ms: int = Field(default=5000, description="Timeout in milliseconds")
    
    class Config:
        json_schema_extra = {
            "example": {
                "input": "5\n",
                "expected_output": "120\n",
                "timeout_ms": 5000
            }
        }


class TestCaseResult(BaseModel):
    """Result of a single test case execution"""
    test_case_id: int
    status: ExecutionResult
    actual_output: Optional[str] = None
    error_message: Optional[str] = None
    execution_time_ms: Optional[int] = None
    memory_used_mb: Optional[float] = None


class CodeSubmissionRequest(BaseModel):
    """Request to submit code for execution"""
    language: Language
    code: str = Field(..., min_length=1, max_length=50000, description="Source code")
    problem_id: Optional[str] = Field(default="default", description="Problem identifier")
    test_cases: List[TestCase] = Field(..., min_items=1, max_items=100)
    time_limit_ms: int = Field(default=5000, ge=100, le=30000, description="Overall time limit")
    memory_limit_mb: int = Field(default=128, ge=32, le=512, description="Memory limit")
    
    @validator('code')
    def validate_code(cls, v):
        """Validate code content"""
        if not v.strip():
            raise ValueError("Code cannot be empty")
        return v
    
    class Config:
        json_schema_extra = {
            "example": {
                "language": "python",
                "code": "n = int(input())\nprint(n * n)",
                "test_cases": [
                    {"input": "5\n", "expected_output": "25\n"}
                ],
                "time_limit_ms": 5000,
                "memory_limit_mb": 128
            }
        }


class CodeSubmissionResponse(BaseModel):
    """Response after submitting code"""
    submission_id: str
    status: SubmissionStatus
    queued_at: datetime
    estimated_completion_seconds: Optional[int] = None
    
    class Config:
        json_schema_extra = {
            "example": {
                "submission_id": "abc123def456",
                "status": "queued",
                "queued_at": "2025-11-17T10:30:00Z",
                "estimated_completion_seconds": 3
            }
        }


class ExecutionDetails(BaseModel):
    """Detailed execution information"""
    vm_boot_time_ms: Optional[int] = None
    compilation_time_ms: Optional[int] = None
    total_execution_time_ms: Optional[int] = None
    peak_memory_mb: Optional[float] = None
    vm_id: Optional[str] = None
    test_results: Optional[List['TestCaseResult']] = None


class SubmissionResult(BaseModel):
    """Complete submission result"""
    job_id: str
    status: SubmissionStatus
    execution_details: Optional[ExecutionDetails] = None
    error_message: Optional[str] = None
    
    class Config:
        json_schema_extra = {
            "example": {
                "submission_id": "abc123def456",
                "status": "completed",
                "language": "python",
                "test_results": [
                    {
                        "test_case_id": 0,
                        "status": "passed",
                        "actual_output": "25\n",
                        "execution_time_ms": 45,
                        "memory_used_mb": 12.5
                    }
                ],
                "passed_count": 1,
                "failed_count": 0,
                "total_count": 1,
                "execution_details": {
                    "vm_boot_time_ms": 13,
                    "total_execution_time_ms": 58
                },
                "completed_at": "2025-11-17T10:30:03Z"
            }
        }


class JobMessage(BaseModel):
    """Message format for RabbitMQ queue"""
    submission_id: str
    language: Language
    code: str
    test_cases: List[TestCase]
    time_limit_ms: int
    memory_limit_mb: int
    priority: int = Field(default=5, ge=1, le=10, description="1=highest, 10=lowest")
    created_at: datetime
    
    class Config:
        json_schema_extra = {
            "example": {
                "submission_id": "abc123",
                "language": "python",
                "code": "print('Hello')",
                "test_cases": [{"input": "", "expected_output": "Hello\n"}],
                "time_limit_ms": 5000,
                "memory_limit_mb": 128,
                "priority": 5,
                "created_at": "2025-11-17T10:30:00Z"
            }
        }


class HealthCheck(BaseModel):
    """Health check response"""
    status: str
    timestamp: datetime
    version: str
    components: Dict[str, str]
    
    class Config:
        json_schema_extra = {
            "example": {
                "status": "healthy",
                "timestamp": "2025-11-17T10:30:00Z",
                "version": "1.0.0",
                "components": {
                    "api": "healthy",
                    "queue": "healthy",
                    "database": "healthy"
                }
            }
        }


class SystemStats(BaseModel):
    """System statistics"""
    total_submissions: int
    queued_submissions: int
    active_workers: int
    active_vms: int
    average_execution_time_ms: float
    success_rate: float
    
    class Config:
        json_schema_extra = {
            "example": {
                "total_submissions": 1523,
                "queued_submissions": 12,
                "active_workers": 3,
                "active_vms": 8,
                "average_execution_time_ms": 847.3,
                "success_rate": 0.956
            }
        }
