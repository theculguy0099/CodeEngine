# Scalable Code Execution Engine - Design Document

## 1. Architecture Overview

This document describes a production-grade, scalable code execution engine built using **Firecracker micro-VMs** for secure, isolated code execution at scale.

### System Architecture

```mermaid
graph TB
    subgraph "Client Layer"
        A[Monaco Code Editor] -->|WebSocket/HTTP| B[Web Browser]
    end
    
    subgraph "API Layer"
        B -->|HTTPS| C[FastAPI Server]
        C -->|Authentication| D[JWT Auth Middleware]
        C -->|Rate Limiting| E[Redis Cache]
    end
    
    subgraph "Message Queue Layer"
        C -->|Publish Job| F[RabbitMQ Exchange]
        F -->|Route by Priority| G[High Priority Queue]
        F -->|Route by Priority| H[Normal Priority Queue]
        F -->|Route by Priority| I[Low Priority Queue]
    end
    
    subgraph "Worker Fleet"
        G -->|Consume| J[Worker Pool 1]
        H -->|Consume| K[Worker Pool 2]
        I -->|Consume| L[Worker Pool 3]
        
        J -->|Spawn| M[Firecracker Manager]
        K -->|Spawn| N[Firecracker Manager]
        L -->|Spawn| O[Firecracker Manager]
    end
    
    subgraph "Execution Layer"
        M -->|Create/Destroy| P[micro-VM 1]
        M -->|Create/Destroy| Q[micro-VM 2]
        N -->|Create/Destroy| R[micro-VM 3]
        N -->|Create/Destroy| S[micro-VM 4]
        O -->|Create/Destroy| T[micro-VM 5]
        O -->|Create/Destroy| U[micro-VM 6]
        
        P -->|KVM Isolation| V[(Linux Kernel + Alpine RootFS)]
        Q -->|KVM Isolation| V
        R -->|KVM Isolation| V
        S -->|KVM Isolation| V
        T -->|KVM Isolation| V
        U -->|KVM Isolation| V
    end
    
    subgraph "Storage & Results"
        M -->|Store Result| W[(PostgreSQL)]
        N -->|Store Result| W
        O -->|Store Result| W
        
        C -->|Query Status| W
        C -->|Fetch Results| X[Redis Result Cache]
    end
    
    subgraph "Monitoring"
        Y[Prometheus] -->|Scrape Metrics| C
        Y -->|Scrape Metrics| J
        Y -->|Scrape Metrics| K
        Y -->|Scrape Metrics| L
        Z[Grafana] -->|Visualize| Y
    end

    style P fill:#ff6b6b
    style Q fill:#ff6b6b
    style R fill:#ff6b6b
    style S fill:#ff6b6b
    style T fill:#ff6b6b
    style U fill:#ff6b6b
    style V fill:#4ecdc4
```

### Data Flow

1. **Submission**: User writes code in Monaco Editor → Sends to FastAPI endpoint
2. **Validation**: API validates request, checks auth, applies rate limiting
3. **Queuing**: Job published to RabbitMQ with priority (contest problems = high, practice = normal)
4. **Distribution**: Workers consume jobs from queues based on available capacity
5. **Execution**: Worker spawns isolated Firecracker micro-VM, injects code, runs test cases
6. **Result Collection**: Output captured, VM destroyed, results stored in PostgreSQL + cached in Redis
7. **Notification**: Client receives real-time updates via WebSocket or polling

## 2. Core Technical Choices

### Why Firecracker over Docker?

| Aspect | Firecracker | Docker | Rationale |
|--------|-------------|---------|-----------|
| **Isolation Level** | Hardware-level (KVM) | Kernel-level (cgroups + namespaces) | Firecracker provides true VM isolation via hardware virtualization, preventing container escape attacks |
| **Attack Surface** | Minimal (~50MB VMM) | Large (full container runtime) | Firecracker's minimalist design reduces vulnerability exposure by 90%+ |
| **Boot Time** | <125ms | ~1-2s | Sub-second startup enables rapid job processing at scale |
| **Multi-tenancy** | Native (used by AWS Lambda) | Requires additional security layers | Battle-tested in AWS Lambda processing billions of requests |
| **Resource Overhead** | 5MB RAM per VM | 10-50MB per container | Allows 10x more concurrent executions per host |
| **Security Model** | Per-VM kernel | Shared kernel | Eliminates kernel-level attacks between tenants |
| **Jail Breaking** | Virtually impossible | Known escapes exist | No documented Firecracker escapes in production |

### Technology Stack Selection

- **FastAPI (Python)**: Async/await support, automatic OpenAPI docs, type safety via Pydantic
- **RabbitMQ**: Robust message queuing with dead-letter exchanges, priority queues, and persistence
- **PostgreSQL**: ACID compliance for submission tracking, strong JSON support for test results
- **Redis**: Sub-millisecond result caching, pub/sub for WebSocket notifications
- **Prometheus + Grafana**: Industry-standard monitoring, rich ecosystem

## 3. Security & Sandboxing Model

### Defense in Depth Strategy

```
Layer 1: Network Isolation
├── No network access inside micro-VMs (default)
├── Optional: Whitelist-only egress via CNI plugins
└── Zero trust - every VM isolated from others

Layer 2: Filesystem Isolation
├── Read-only root filesystem (Alpine base)
├── Ephemeral /tmp with size limits
├── No host filesystem mounts
└── Copy-on-write disk images

Layer 3: Resource Limits
├── CPU: 1 vCPU per VM (configurable)
├── Memory: 128MB-512MB per VM
├── Execution timeout: 10s default (configurable)
└── Disk I/O rate limiting via Firecracker API

Layer 4: Process Isolation
├── Each VM runs in separate KVM virtual address space
├── No shared memory between VMs
├── Seccomp filters in VMM process
└── Jailer process for additional namespace isolation

Layer 5: Code Analysis
├── Pre-execution: Static analysis for malicious patterns
├── Runtime: System call monitoring (future enhancement)
└── Post-execution: Output sanitization
```

### Threat Mitigation

| Threat | Mitigation |
|--------|-----------|
| Fork bombs | `ulimit` enforced in guest kernel, VM destroyed after timeout |
| Infinite loops | Hard wall-clock timeout (10s), VM forcefully terminated |
| Memory exhaustion | Fixed RAM allocation, OOM killer in guest, VM destroyed |
| Disk filling | Read-only rootfs, limited /tmp with quota |
| Network attacks | No network access by default, firewalled if enabled |
| Kernel exploits | Isolated per-VM kernel, host kernel protected by KVM |
| Side-channel attacks | VM-level isolation prevents cross-tenant leaks |

## 4. Scalability & Trade-offs

### Horizontal Scaling Model

```
                    ┌─────────────────┐
                    │   Load Balancer │
                    └────────┬────────┘
                             │
              ┌──────────────┼──────────────┐
              ▼              ▼              ▼
         [FastAPI 1]    [FastAPI 2]    [FastAPI 3]
              │              │              │
              └──────────────┼──────────────┘
                             ▼
                       [RabbitMQ Cluster]
                             │
              ┌──────────────┼──────────────┐
              ▼              ▼              ▼
        [Worker Node 1] [Worker Node 2] [Worker Node 3]
         8 VMs/node      8 VMs/node      8 VMs/node
```

**Scaling Characteristics:**
- **API Tier**: Stateless, scale horizontally with any load balancer
- **Queue Tier**: RabbitMQ clustering for HA, partitioned queues for throughput
- **Worker Tier**: Auto-scaling based on queue depth (Kubernetes HPA or EC2 Auto Scaling)
- **Database**: PostgreSQL read replicas, connection pooling via PgBouncer

### Performance Metrics

| Metric | Target | Measurement Method |
|--------|--------|-------------------|
| VM Boot Time | <125ms | P99 latency from `InstanceStart` to guest ready |
| Job Latency | <2s | Submission to result for "Hello World" program |
| Throughput | 1000+ jobs/min per node | Sustained load testing with realistic workloads |
| VM Density | 50+ concurrent VMs per host | 8GB RAM host with 128MB VMs |
| Queue Processing | <10ms per message | RabbitMQ consumer latency |

### Trade-offs & Design Decisions

#### Decision 1: Synchronous vs Asynchronous Execution
- **Chosen**: Asynchronous (queue-based)
- **Trade-off**: Adds complexity (message queue, workers) but enables elastic scaling
- **Rationale**: Handles load spikes (contest start times), prevents API server overload

#### Decision 2: VM Pooling vs On-Demand Creation
- **Chosen**: On-demand creation (with future pooling optimization)
- **Trade-off**: Slight latency penalty (~125ms) but simpler implementation
- **Future**: Pre-warmed VM pools for <50ms latency

#### Decision 3: Single Language vs Multi-Language Support
- **Chosen**: Multi-language (Python, C++, Java, JavaScript, Go)
- **Trade-off**: Complex rootfs management, language-specific runtimes
- **Solution**: Layered rootfs images, language detection in API

#### Decision 4: Result Storage Duration
- **Chosen**: 30 days in PostgreSQL, 1 hour in Redis cache
- **Trade-off**: Storage costs vs user experience
- **Optimization**: Archive to S3 after 7 days, purge after 30 days

#### Decision 5: Real-time vs Polling for Results
- **Chosen**: Hybrid (WebSocket for active clients, polling fallback)
- **Trade-off**: WebSocket connection overhead but better UX
- **Implementation**: Redis pub/sub for fan-out to WebSocket servers

### Bottleneck Analysis

1. **VM Creation Latency** (125ms)
   - Mitigation: VM pooling, pre-boot optimization
   
2. **Disk I/O** (rootfs loading)
   - Mitigation: SSD/NVMe storage, rootfs caching in memory
   
3. **Database Writes** (result storage)
   - Mitigation: Async batch writes, write-through cache
   
4. **Queue Throughput** (RabbitMQ)
   - Mitigation: Partitioned queues, multiple consumers per queue

## 5. Implementation Roadmap

### Phase 1: Core PoC (Current)
- ✅ Basic Firecracker VM creation/destruction
- ✅ Single-language support (Python)
- ✅ Synchronous execution via API
- ✅ Basic error handling

### Phase 2: Production Readiness
- ⏳ RabbitMQ integration
- ⏳ Worker fleet with auto-scaling
- ⏳ Multi-language support (C++, Java)
- ⏳ WebSocket real-time updates
- ⏳ Comprehensive error handling & logging

### Phase 3: Advanced Features
- 🔲 VM pooling for <50ms latency
- 🔲 Interactive debugger support
- 🔲 Code diff & replay features
- 🔲 Advanced monitoring & alerting
- 🔲 Cost optimization (spot instances)

### Phase 4: Enterprise Features
- 🔲 Multi-region deployment
- 🔲 Custom test case management
- 🔲 Plagiarism detection
- 🔲 Analytics dashboard
- 🔲 Admin panel for contest management

## 6. Deployment Architecture

### Kubernetes Deployment (Recommended)

```yaml
# API Deployment: 3 replicas for HA
apiVersion: apps/v1
kind: Deployment
metadata:
  name: code-executor-api
spec:
  replicas: 3
  template:
    spec:
      containers:
      - name: fastapi
        image: code-executor-api:latest
        resources:
          requests:
            cpu: 500m
            memory: 512Mi
          limits:
            cpu: 1000m
            memory: 1Gi

---
# Worker Deployment: Auto-scaling 2-10 replicas
apiVersion: apps/v1
kind: Deployment
metadata:
  name: code-executor-worker
spec:
  replicas: 2
  template:
    spec:
      containers:
      - name: worker
        image: code-executor-worker:latest
        securityContext:
          privileged: true  # Required for KVM
        volumeMounts:
        - name: dev-kvm
          mountPath: /dev/kvm
        resources:
          requests:
            cpu: 4000m
            memory: 8Gi
          limits:
            cpu: 8000m
            memory: 16Gi
      volumes:
      - name: dev-kvm
        hostPath:
          path: /dev/kvm

---
# HPA: Scale based on RabbitMQ queue depth
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: worker-hpa
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: code-executor-worker
  minReplicas: 2
  maxReplicas: 10
  metrics:
  - type: External
    external:
      metric:
        name: rabbitmq_queue_messages
      target:
        type: AverageValue
        averageValue: "100"
```

### AWS EC2 Deployment (Alternative)

- **API Tier**: ECS Fargate or EC2 Auto Scaling Group behind ALB
- **Worker Tier**: EC2 `.metal` instances (c5.metal, c6i.metal) for KVM access
- **Database**: RDS PostgreSQL Multi-AZ
- **Cache**: ElastiCache Redis Cluster
- **Queue**: Amazon MQ for RabbitMQ

## 7. Monitoring & Observability

### Key Metrics to Track

```python
# Prometheus metrics (examples)
code_execution_duration_seconds: Histogram  # P50, P95, P99
code_execution_total: Counter              # Success/failure counts
vm_creation_duration_seconds: Histogram    # VM boot time
vm_active_count: Gauge                     # Current running VMs
queue_depth: Gauge                         # Jobs waiting in queue
api_request_duration_seconds: Histogram    # API latency
```

### Alerting Rules

- Queue depth > 1000 for 5 minutes → Scale workers
- VM boot time P99 > 500ms → Investigate host performance
- API error rate > 5% → Page on-call engineer
- Worker node KVM unavailable → Auto-replace node

## 8. Cost Analysis

### Per-Job Cost Breakdown (AWS Example)

| Component | Cost | Notes |
|-----------|------|-------|
| Compute (c5.metal) | $0.0001 | Amortized per 10s execution |
| Storage (EBS) | $0.00002 | Rootfs + temporary storage |
| Database (RDS) | $0.00003 | Result storage |
| Network | $0.00001 | Minimal (local execution) |
| **Total** | **~$0.00016** | **~$0.16 per 1000 executions** |

**Optimization**: Use EC2 Spot for workers → 70% cost reduction

## 9. Future Enhancements

1. **GPU Support**: Firecracker + GPU passthrough for ML model evaluation
2. **Multi-file Projects**: Support for file trees, not just single files
3. **Collaborative Editing**: Real-time code sharing with peers
4. **AI-Powered Hints**: LLM integration for debugging assistance
5. **Contest Simulation**: Load testing infrastructure for contests

---

## References

- [Firecracker Design Document](https://github.com/firecracker-microvm/firecracker/blob/main/docs/design.md)
- [AWS Lambda Isolation with Firecracker](https://aws.amazon.com/blogs/aws/firecracker-lightweight-virtualization-for-serverless-computing/)
- [Kata Containers Architecture](https://github.com/kata-containers/kata-containers/tree/main/docs/design)
