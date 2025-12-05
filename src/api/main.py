"""
FastAPI Application
===================
Main API server for code submission and status checking.
"""

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
import os

from ..models.schemas import (
    CodeSubmissionRequest,
    CodeSubmissionResponse,
    SubmissionResult,
    HealthCheck,
    SubmissionStatus
)
from ..common.config import settings
from ..common.logger import api_logger
from ..common.queue import QueueConnection
from ..common.redis_client import redis_client
from ..common.utils import generate_job_id, get_timestamp


# Queue connection (global)
queue_conn = QueueConnection()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for startup/shutdown"""
    # Startup
    api_logger.info("Starting API server...")
    try:
        queue_conn.connect()
        redis_client.connect()
        api_logger.info("Connected to RabbitMQ and Redis")
    except Exception as e:
        api_logger.error(f"Failed to connect to services: {e}")
        raise
    
    yield
    
    # Shutdown
    api_logger.info("Shutting down API server...")
    queue_conn.disconnect()
    redis_client.disconnect()


# Create FastAPI app
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure properly in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files
frontend_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "frontend")
if os.path.exists(frontend_path):
    app.mount("/static", StaticFiles(directory=frontend_path), name="static")


@app.get("/health", response_model=HealthCheck)
async def health_check():
    """Health check endpoint"""
    try:
        # Check Redis
        redis_client.client.ping()
        
        # Check RabbitMQ
        rabbitmq_status = "healthy"
        if not queue_conn.channel or not queue_conn.channel.is_open:
            rabbitmq_status = "unhealthy"
        
        return HealthCheck(
            status="healthy",
            timestamp=get_timestamp(),
            version=settings.APP_VERSION,
            components={
                "redis": "healthy",
                "rabbitmq": rabbitmq_status
            }
        )
    except Exception as e:
        api_logger.error(f"Health check failed: {e}")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "unhealthy",
                "timestamp": get_timestamp(),
                "error": str(e)
            }
        )


@app.post("/submit", response_model=CodeSubmissionResponse, status_code=status.HTTP_202_ACCEPTED)
async def submit_code(request: CodeSubmissionRequest):
    """
    Submit code for execution.
    
    Returns job ID for status tracking.
    """
    try:
        # Generate job ID
        job_id = generate_job_id()
        
        api_logger.info(f"Received submission {job_id} ({request.language.value})")
        
        # Create job message
        job_message = {
            "job_id": job_id,
            "language": request.language.value,
            "code": request.code,
            "problem_id": request.problem_id,
            "test_cases": [tc.model_dump() for tc in request.test_cases],
            "time_limit_ms": request.time_limit_ms,
            "memory_limit_mb": request.memory_limit_mb,
            "submitted_at": get_timestamp()
        }
        
        # Publish to queue
        queue_conn.publish(job_message, priority=5)
        
        # Set initial status in Redis
        redis_client.set_status(job_id, SubmissionStatus.QUEUED.value)
        
        # Increment metrics
        redis_client.increment_metric("submissions_total")
        redis_client.increment_metric(f"submissions_{request.language.value}")
        
        api_logger.info(f"Job {job_id} queued successfully")
        
        return CodeSubmissionResponse(
            submission_id=job_id,
            status=SubmissionStatus.QUEUED,
            queued_at=get_timestamp()
        )
        
    except Exception as e:
        api_logger.error(f"Failed to submit code: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to submit code: {str(e)}"
        )


@app.get("/status/{job_id}", response_model=SubmissionResult)
async def get_status(job_id: str):
    """
    Get execution status and results.
    
    Args:
        job_id: Job ID from submission
    """
    try:
        # Check status
        job_status = redis_client.get_status(job_id)
        if not job_status:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Job {job_id} not found"
            )
        
        # Get result if completed
        result = redis_client.get_result(job_id)
        
        if result:
            return SubmissionResult(**result)
        else:
            # Still processing
            return SubmissionResult(
                job_id=job_id,
                status=SubmissionStatus(job_status),
                execution_details=None
            )
        
    except HTTPException:
        raise
    except Exception as e:
        api_logger.error(f"Failed to get status for {job_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get status: {str(e)}"
        )


@app.get("/metrics")
async def get_metrics():
    """Get system metrics"""
    try:
        total = redis_client.get_metric("submissions_total")
        completed = redis_client.get_metric("jobs_completed")
        failed = redis_client.get_metric("jobs_failed")
        active_vms = redis_client.get_metric("active_vms")
        queue_length = redis_client.get_queue_length()
        avg_exec_time = redis_client.get_avg_execution_time()
        
        # Calculate success rate
        success_rate = 0.0
        if completed + failed > 0:
            success_rate = (completed / (completed + failed)) * 100
        
        return {
            "submissions_total": total,
            "jobs_completed": completed,
            "jobs_failed": failed,
            "active_vms": active_vms,
            "queue_length": queue_length,
            "success_rate": round(success_rate, 2),
            "avg_execution_time_ms": round(avg_exec_time, 2),
            "by_language": {
                "python": {
                    "submitted": redis_client.get_metric("submissions_python"),
                    "completed": redis_client.get_metric("jobs_completed_python")
                },
                "cpp": {
                    "submitted": redis_client.get_metric("submissions_cpp"),
                    "completed": redis_client.get_metric("jobs_completed_cpp")
                }
            },
            "timestamp": get_timestamp()
        }
    except Exception as e:
        api_logger.error(f"Failed to get metrics: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get metrics: {str(e)}"
        )


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard():
    """System monitoring dashboard"""
    try:
        dashboard_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "frontend",
            "dashboard.html"
        )
        with open(dashboard_path, "r") as f:
            return HTMLResponse(content=f.read())
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dashboard not found"
        )


if __name__ == "__main__":
    import uvicorn
    
    uvicorn.run(
        "src.api.main:app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=settings.DEBUG,
        log_level="info"
    )
