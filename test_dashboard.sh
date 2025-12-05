#!/bin/bash

echo "======================================"
echo "Testing Dashboard with Live Metrics"
echo "======================================"

# Check if API is running
echo ""
echo "1. Checking API server..."
if curl -s http://localhost:8000/health > /dev/null 2>&1; then
    echo "✓ API server is running on port 8000"
else
    echo "✗ API server is NOT running"
    echo "  Start it with: uvicorn src.api.main:app --host 0.0.0.0 --port 8000"
    exit 1
fi

# Test metrics endpoint
echo ""
echo "2. Testing /metrics endpoint..."
METRICS=$(curl -s http://localhost:8000/metrics)
echo "$METRICS" | jq '.' 2>/dev/null || echo "$METRICS"

# Test dashboard endpoint
echo ""
echo "3. Testing /dashboard endpoint..."
if curl -s http://localhost:8000/dashboard | head -n 5 | grep -q "System Monitoring Dashboard"; then
    echo "✓ Dashboard HTML is accessible"
else
    echo "✗ Dashboard HTML not found"
    exit 1
fi

# Submit a test job
echo ""
echo "4. Submitting a test job..."
SUBMIT=$(curl -s -X POST http://localhost:8000/submit \
  -H "Content-Type: application/json" \
  -d '{
    "language": "python",
    "code": "print(42)",
    "test_cases": [{"input": "", "expected_output": "42", "timeout_ms": 5000}],
    "time_limit_ms": 5000,
    "memory_limit_mb": 128
  }')

JOB_ID=$(echo "$SUBMIT" | jq -r '.submission_id')
echo "   Job ID: $JOB_ID"

# Wait for job to complete
echo ""
echo "5. Waiting for job to complete..."
sleep 3

# Check metrics again
echo ""
echo "6. Checking updated metrics..."
curl -s http://localhost:8000/metrics | jq '.'

echo ""
echo "======================================"
echo "✓ All checks passed!"
echo "======================================"
echo ""
echo "🌐 Access the dashboard at:"
echo "   http://localhost:8000/dashboard"
echo ""
echo "💡 The dashboard auto-refreshes every 2 seconds"
echo ""
