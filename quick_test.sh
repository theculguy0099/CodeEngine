#!/bin/bash
# Quick Test Script - Tests the entire system

set -e

echo "=================================="
echo "Firecracker Code Executor - Quick Test"
echo "=================================="
echo ""

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Test results
TESTS_PASSED=0
TESTS_FAILED=0

test_step() {
    echo -e "${YELLOW}Testing: $1${NC}"
}

test_success() {
    echo -e "${GREEN}✓ $1${NC}"
    TESTS_PASSED=$((TESTS_PASSED + 1))
}

test_failure() {
    echo -e "${RED}✗ $1${NC}"
    TESTS_FAILED=$((TESTS_FAILED + 1))
}

# Test 1: Check services
test_step "Docker services (RabbitMQ, Redis, PostgreSQL)"
if docker-compose ps | grep -q "Up"; then
    test_success "Docker services are running"
else
    test_failure "Docker services are not running. Run: docker-compose up -d"
fi

# Test 2: Check API server
test_step "API server health check"
if curl -s http://localhost:8000/health | grep -q "healthy"; then
    test_success "API server is healthy"
else
    test_failure "API server is not responding. Check if it's running: ./run_api.sh"
fi

# Test 3: Submit a test job
test_step "Submitting test job"
RESPONSE=$(curl -s -X POST http://localhost:8000/submit \
  -H "Content-Type: application/json" \
  -d '{
    "language": "python",
    "code": "print(42)",
    "problem_id": "test",
    "test_cases": [
      {
        "input": "",
        "expected_output": "42",
        "timeout_ms": 5000
      }
    ],
    "time_limit_ms": 5000,
    "memory_limit_mb": 128
  }')

JOB_ID=$(echo $RESPONSE | grep -o '"submission_id":"[^"]*"' | cut -d'"' -f4)

if [ -n "$JOB_ID" ]; then
    test_success "Job submitted successfully (Job ID: $JOB_ID)"
else
    test_failure "Failed to submit job"
fi

# Test 4: Check job status
if [ -n "$JOB_ID" ]; then
    test_step "Checking job status"
    sleep 2  # Wait for processing
    
    STATUS_RESPONSE=$(curl -s http://localhost:8000/status/$JOB_ID)
    
    if echo $STATUS_RESPONSE | grep -qi "completed\|processing\|running\|queued"; then
        test_success "Job status retrieved successfully"
        echo "Status: $(echo $STATUS_RESPONSE | grep -o '"status":"[^"]*"' | cut -d'"' -f4)"
    else
        test_failure "Failed to get job status"
    fi
fi

# Test 5: Check metrics
test_step "Checking system metrics"
METRICS=$(curl -s http://localhost:8000/metrics)

if echo $METRICS | grep -q "submissions_total"; then
    test_success "Metrics endpoint is working"
    echo "Total submissions: $(echo $METRICS | grep -o '"submissions_total":[0-9]*' | cut -d':' -f2)"
else
    test_failure "Metrics endpoint is not responding"
fi

# Test 6: Check RabbitMQ
test_step "RabbitMQ connection"
if curl -s -u guest:guest http://localhost:15672/api/overview > /dev/null 2>&1; then
    test_success "RabbitMQ management UI is accessible"
else
    test_failure "RabbitMQ management UI is not accessible"
fi

# Test 7: Check Redis
test_step "Redis connection"
if echo "PING" | redis-cli > /dev/null 2>&1; then
    test_success "Redis is responding"
else
    test_failure "Redis is not responding"
fi

# Test 8: Check worker (look for process)
test_step "Worker process"
if pgrep -f "src.workers.worker_main" > /dev/null; then
    test_success "Worker process is running"
else
    test_failure "Worker process is not running. Start with: ./run_worker.sh"
fi

# Summary
echo ""
echo "=================================="
echo "Test Summary"
echo "=================================="
echo -e "${GREEN}Passed: $TESTS_PASSED${NC}"
echo -e "${RED}Failed: $TESTS_FAILED${NC}"
echo ""

if [ $TESTS_FAILED -eq 0 ]; then
    echo -e "${GREEN}✓ All tests passed! System is fully operational.${NC}"
    echo ""
    echo "Next steps:"
    echo "  1. Open frontend: xdg-open frontend/index.html"
    echo "  2. Or serve it: cd frontend && python3 -m http.server 8080"
    echo "  3. RabbitMQ UI: http://localhost:15672 (guest/guest)"
    echo "  4. API Docs: http://localhost:8000/docs"
    exit 0
else
    echo -e "${RED}✗ Some tests failed. Please check the errors above.${NC}"
    echo ""
    echo "Troubleshooting:"
    echo "  1. Start services: docker-compose up -d"
    echo "  2. Start API: ./run_api.sh"
    echo "  3. Start worker: ./run_worker.sh"
    echo "  4. Check logs: ls -lh logs/"
    exit 1
fi
