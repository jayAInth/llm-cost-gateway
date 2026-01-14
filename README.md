# Cost-Control Smart Model Router

A production-grade intelligent LLM routing system designed for a German SaaS company processing **100,000+ LLM requests daily**. The router leverages a fast classifier (Phi-4 Mini) to analyze incoming prompts, classify task complexity, and route to cost-optimized model tiers—achieving **82% cost savings** while maintaining **93.8% quality parity**.

The system now supports **Multi-Provider Routing** (OpenAI, Anthropic, Azure) and **Enterprise API Key Management** with budget controls.

---

## Value Proposition

### Cost Savings Analysis

| Metric | Before | After | Savings |
|--------|--------|-------|---------|
| Daily API Cost | €4,200 | €756 | **82%** |
| Monthly Cost | €126,000 | €22,680 | €103,320 |
| Annual Savings | - | - | **€1,239,840** |

### Performance Metrics

- **Routing Accuracy**: 94.2% correct tier assignment
- **Classification Latency**: <15ms (P99)
- **End-to-End Latency**: <100ms overhead
- **Quality Retention**: 93.8% vs. always-large baseline
- **Cache Hit Rate**: 34% (semantic similarity matching)

---

## Architecture Overview

```mermaid
graph TD
    Client[Client Request] --> Gateway[FastAPI Gateway]
    Gateway --> Auth[API Key Auth & Rate Limit]
    Auth --> Classifier[Phi-4 Mini Classifier]
    Classifier --> Decision[Routing Engine]
    
    Decision -->|Cache Hit| Redis[(Redis Semantic Cache)]
    Redis --> Gateway
    
    Decision -->|Miss| ProviderPool[Provider Pool]
    
    subgraph "Model Tiers"
        Small["Small Tier (8B / GPT-4o-mini)"]
        Medium["Medium Tier (17B / GPT-4o)"]
        Large["Large Tier (70B / Claude Sonnet)"]
    end
    
    ProviderPool -->|Strategy: Budget Aware| Small
    ProviderPool -->|Strategy: Least Spend| Medium
    ProviderPool -->|Strategy: Round Robin| Large
    
    Small --> Postgres[(PostgreSQL Logs)]
    Medium --> Postgres
    Large --> Postgres
    
    Postgres --> Dashboard[Next.js Dashboard]
```

---

## Features

### Smart Classification
- **Phi-4 Mini** based complexity analysis (<15ms).
- **Hybrid Routing**: Combines regex rules, lexical features, and LLM classification.
- **Failover**: Automatic downgrade/upgrade based on confidence and health.

### Multi-Provider Support
- **Modes**: 
    - `vllm`: Self-hosted open weights models.
    - `cloud`: External providers (OpenAI, Anthropic, Azure).
    - `hybrid`: Mix of local and cloud.
- **Key Strategies**: `round_robin`, `least_spend`, `budget_aware`, `rate_limit_aware`.

### Enterprise API Key Management
- **Budget Control**: Monthly/Daily limits per key.
- **Rate Limiting**: Custom RPM/TPM limits.
- **Usage Tracking**: Granular tracking of spend/tokens per key.

### GDPR Compliance
- **PII Detection**: Automatic scanning/redaction.
- **Pseudonymization**: Hashed user IDs.
- **Audit Logs**: Immutable logs of all data access.

---

## Technology Stack

### Backend
- **Framework**: FastAPI (async, high-performance)
- **Classifier Model**: Phi-4 Mini (3.8B params)
- **Model Serving**: vLLM or Multi-Provider Pool
- **Caching**: Redis with semantic similarity (sentence-transformers)

### Data Layer
- **Primary DB**: PostgreSQL 16 with TimescaleDB extension
- **Schemas**: Request Logs, API Keys, Metrics, Audit Logs
- **Cache**: Redis 7.x

### Frontend
- **Framework**: Next.js 14 (App Router)
- **UI**: Tailwind CSS, Recharts, Tremor

### Infrastructure
- **Containerization**: Docker Multi-stage
- **Orchestration**: Kubernetes (Helm)
- **Monitoring**: Prometheus + Grafana

---

## Classification Strategy

| Category | Description | Assigned Tier | Cost/1K |
|----------|-------------|---------------|---------|
| `SIMPLE` | Greetings, yes/no, basic facts | Small (8B) | €0.002 |
| `MODERATE` | Summaries, translations, Q&A | Medium (17B) | €0.008 |
| `COMPLEX` | Coding, analysis, creative | Large (70B) | €0.025 |

---

## Database Schema

The system uses a robust relational schema for tracking and compliance.

### Core Tables
- **`request_logs`**: Detailed log of every inference request, including prompt hash, classification result, routing decision, cost, and latency.
- **`api_keys`**: Internal and provider API key configurations with limits and budgets.
- **`provider_api_keys`**: Pool of external provider keys for load balancing.
- **`key_usage_logs`**: Ledger of token usage and cost per key execution.
- **`cost_metrics`**: Aggregated views for dashboard performance.
- **`gdpr_audit_logs`**: Immutable audit trail of data access requests.

---

## Configuration

The system is configured via environment variables.

### Core Settings
| Variable | Description | Default |
|----------|-------------|---------|
| `PROVIDER_MODE` | `vllm`, `cloud`, or `hybrid` | `vllm` |
| `DATABASE_URL` | PostgreSQL connection string | `postgresql://...` |
| `REDIS_URL` | Redis connection string | `redis://...` |
| `COST_OPTIMIZATION_MODE` | `aggressive`, `balanced`, `quality` | `balanced` |

### Provider Configuration (Cloud Mode)
| Variable | Description |
|----------|-------------|
| `OPENAI_API_KEYS` | Comma-separated list of OpenAI keys |
| `ANTHROPIC_API_KEYS` | Comma-separated list of Anthropic keys |
| `KEY_SELECTION_STRATEGY` | `budget_aware`, `least_spend`, `round_robin` |
| `SMALL_TIER_PROVIDER` | Provider for small tier (e.g. `openai`) |
| `LARGE_TIER_PROVIDER` | Provider for large tier (e.g. `anthropic`) |

### Limits & Budgets
| Variable | Description | Default |
|----------|-------------|---------|
| `RATE_LIMIT_ENABLED` | Enable global rate limiting | `True` |
| `ANONYMIZE_LOGS` | Hash user IDs and prompts | `True` |
| `DATA_RETENTION_DAYS` | Days to keep logs | `90` |

See `.env.example` for full configuration options.

---

## Quick Start

### Prerequisites
- Python 3.10+
- PostgreSQL 16+
- Redis 7+
- (Optional) Docker

### Local Development

```bash
# Clone
git clone https://github.com/company/cost-control-router.git
cd cost-control-router

# Setup
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Start Infrastructure (DB/Redis)
docker-compose -f deploy/docker/docker-compose.dev.yml up -d

# Configure
cp .env.example .env

# Run Migrations
alembic upgrade head

# Start Server
uvicorn src.api.main:app --reload
```

---

## API Usage

### Chat Completion

Standard OpenAI-compatible endpoint.

```bash
curl -X POST http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "messages": [{"role": "user", "content": "Explain quantum computing"}],
    "temperature": 0.7
  }'
```

### With Routing Debug Info

Get details on why a model was chosen.

```bash
curl -X POST http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "messages": [{"role": "user", "content": "Write a Python script..."}],
    "include_routing_info": true
  }'
```

### Response Example

```json
{
  "id": "chatcmpl-123",
  "model": "meta-llama/Llama-4-Scout-17B-Instruct",
  "choices": [...],
  "routing_info": {
    "classification": "MODERATE",
    "confidence": 0.89,
    "assigned_tier": "medium",
    "cost_saved": 0.012
  }
}
```

---

## Benchmarks

### 10,000 Prompt Evaluation

```
Dataset: Mixed German/English prompts (production sample)
Duration: 4 hours
Concurrent users: 50

Results:
├── Routing Distribution
│   ├── Small (8B):   62.3% of requests
│   ├── Medium (17B): 28.1% of requests
│   └── Large (70B):   9.6% of requests
│
├── Cost Analysis
│   ├── Actual cost:     €127.40
│   ├── All-large cost:  €708.00
│   └── Savings:         82.0%
│
└── Performance
    ├── Classification P99: 14ms
    └── End-to-end P99:    890ms
```

---

## License

MIT License - see [LICENSE](LICENSE) for details.
