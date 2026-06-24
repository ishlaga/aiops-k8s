# K8s AIOps Agent 🤖

> Autonomous Kubernetes remediation platform. Detects pod failures, diagnoses root causes using Claude Sonnet 4.6 + Tavily web search, applies surgical fixes, and retries with a new strategy if the first fix fails — all without human intervention.

Built at **Buildathon Dallas 2026** · Track 2: Agent Orchestration · Track 9: Deployment & MLOps

---

## The Problem

When a Kubernetes pod fails in production, an engineer gets paged. They SSH into the cluster, manually read logs, search Stack Overflow, try a fix, check if it worked, and repeat — sometimes at 3am. This takes 20–45 minutes every time.

## Our Solution

Point K8s AIOps Agent at any Kubernetes cluster with one environment variable. It:

1. **Watches** for pod failures in real time (CrashLoopBackOff, OOMKill, ImagePullBackOff)
2. **Diagnoses** root cause using Claude Sonnet 4.6 + Tavily web search
3. **Applies** a surgical patch — only changes what's broken
4. **Retries** with a different strategy if the fix doesn't work
5. **Escalates** to the on-call engineer via GiraffyReach + CallFort after 3 failed attempts

```
Pod crashes → Agent detects → Tavily searches → Claude diagnoses → 
Patch applied → Still failing? → Re-diagnose → New strategy → Fixed ✅
```

---

## Demo

```
🔴 INCIDENT: payment-service → CrashLoopBackOff

Attempt 1:
  Claude: "Memory limit 10Mi too low → bumping to 256Mi" (97% confidence)
  Result: Still crashing ❌

Attempt 2:
  Claude: "Also missing DATABASE_URL env var" (94% confidence)
  Result: Pod Running ✅

Fixed in 2 attempts, 47 seconds. No human involved.
```

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                  Lovable Dashboard                  │
│     Incident feed · Cluster health · Chat · Diffs   │
└─────────────────────┬───────────────────────────────┘
                      │ HTTP / WebSocket
┌─────────────────────▼───────────────────────────────┐
│                  FastAPI Backend                     │
│         REST API + real-time progress streaming      │
└────┬──────────────┬──────────────┬──────────────────┘
     │              │              │
┌────▼────┐  ┌──────▼──────┐  ┌───▼──────────┐
│ Watcher │  │  Diagnosis  │  │ Remediation  │
│  Agent  │  │    Agent    │  │    Agent     │
│detects  │  │Claude+Tavily│  │ patch+watch  │
└────┬────┘  └──────┬──────┘  └───┬──────────┘
     │              │              │
     └──────────────▼──────────────┘
              ┌─────────────┐
              │ Orchestrator│
              │ Retry Loop  │
              │ max 3 tries │
              └──────┬──────┘
                     │
        ┌────────────▼────────────┐
        │       Supabase          │
        │ incidents · attempts    │
        │ reports · clusters      │
        └─────────────────────────┘
                     │
        ┌────────────▼────────────┐
        │    Kubernetes Cluster   │
        │  Civo · GKE · EKS · any│
        └─────────────────────────┘
                     │ escalate after 3 fails
        ┌────────────▼────────────┐
        │  GiraffyReach + CallFort│
        │  message → phone call   │
        └─────────────────────────┘
```

---

## Tech Stack

| Layer | Tool | Credits |
|-------|------|---------|
| LLM Brain | Claude Sonnet 4.6 | Own key |
| Web Search | Tavily | $2,000 sponsor |
| Frontend | Lovable | $100 sponsor |
| Backend | FastAPI + Python | Free |
| Database | Supabase | Free tier |
| Kubernetes | Civo | Free $250 |
| Pipeline | Pipecode | $500 sponsor |
| Observability | Langfuse | Free |
| Alerting | GiraffyReach | $80 sponsor |
| Escalation | CallFort | $20 sponsor |
| Demo Video | Just Videos | Unlimited |

---

## Project Structure

```
aiops-k8s/
├── agents/
│   ├── diagnosis.py       # Claude + Tavily root cause analysis
│   ├── remediation.py     # applies kubectl patches, watches recovery
│   └── watcher.py         # streams k8s events, auto-triggers pipeline
├── core/
│   └── orchestrator.py    # retry loop — coordinates all agents
├── tools/
│   ├── mock_k8s.py        # fake cluster for testing (3 scenarios)
│   ├── k8s_client.py      # real Kubernetes Python client wrapper
│   ├── tavily_search.py   # Tavily web search wrapper
│   └── escalation.py      # GiraffyReach + CallFort integration
├── db/
│   └── database.py        # Supabase client — incidents, attempts, reports
├── api/
│   └── main.py            # FastAPI — REST + WebSocket endpoints
├── demo/
│   ├── broken-oom.yaml    # OOMKill scenario
│   ├── broken-image.yaml  # ImagePullBackOff scenario
│   └── broken-envvar.yaml # missing env var scenario
├── main.py                # entry point
├── requirements.txt
└── .env.example
```

---

## Supported Failure Types

| Failure | Root Cause | Agent Fix |
|---------|-----------|-----------|
| CrashLoopBackOff | Missing env var, bad config | Patch env vars |
| OOMKilled | Memory limit too low | Bump memory limit |
| ImagePullBackOff | Invalid image tag | Fix image tag |
| Pending Pods | Insufficient resources | Adjust resource requests |
| Readiness Probe Fail | Wrong port/path | Fix probe config |
| Service Selector Mismatch | Labels don't match | Patch selector |

---

## Quick Start

### Prerequisites

- Python 3.10+
- kubectl configured
- Anthropic API key
- Tavily API key
- Supabase account (free)

### Install

```bash
git clone https://github.com/your-team/aiops-k8s
cd aiops-k8s
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Configure

```bash
cp .env.example .env
# Fill in your API keys
```

```env
ANTHROPIC_API_KEY=sk-ant-...
TAVILY_API_KEY=tvly-...
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_SECRET_KEY=sb_secret_...
KUBECONFIG=~/.kube/config
GIRAFFYREACH_API_KEY=...
CALLFORT_API_KEY=...
```

### Test with mock cluster

```bash
# Test all 3 failure scenarios
python main.py oom          # OOMKill scenario
python main.py image_pull   # ImagePullBackOff scenario
python main.py missing_env  # missing env var scenario
```

### Connect to real cluster

```bash
# Point at any Kubernetes cluster
export KUBECONFIG=~/.kube/your-cluster-config

# Start the watcher agent
python -m agents.watcher

# Or trigger manually via API
curl -X POST http://localhost:8000/diagnose/payment-service
```

---

## Supabase Schema

```sql
create table clusters (
  id uuid default gen_random_uuid() primary key,
  name text not null,
  kubeconfig_path text,
  connected_at timestamp default now()
);

create table incidents (
  id uuid default gen_random_uuid() primary key,
  cluster_id text,
  pod_name text not null,
  namespace text default 'default',
  error_type text,
  trigger text default 'auto',
  status text default 'investigating',
  detected_at timestamp default now(),
  resolved_at timestamp,
  final_root_cause text,
  attempts_needed int
);

create table attempts (
  id uuid default gen_random_uuid() primary key,
  incident_id uuid references incidents(id),
  attempt_number int,
  root_cause text,
  confidence int,
  patch jsonb,
  result text,
  timestamp timestamp default now()
);

create table reports (
  id uuid default gen_random_uuid() primary key,
  incident_id uuid references incidents(id),
  summary text,
  prevention text,
  generated_at timestamp default now()
);
```

---

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/cluster/health` | Cluster overview — nodes, pods, status |
| GET | `/incidents` | All incidents with status |
| POST | `/diagnose/{pod}` | Manually trigger diagnosis |
| POST | `/checks/security` | Run security scan |
| GET | `/incidents/{id}/report` | Get incident report |
| WS | `/ws/live` | WebSocket — real-time agent progress |

---

## Key Differentiators

| Feature | Other Tools | K8s AIOps Agent |
|---------|-------------|-----------------|
| Auto-remediation | ❌ Suggests only | ✅ Actually applies fix |
| Retry loop | ❌ None | ✅ Up to 3 attempts, new strategy each time |
| Auto-trigger | ❌ Manual only | ✅ Watcher fires on pod failure |
| Any cluster | ❌ Fixed setup | ✅ One env var, any cluster |
| Escalation | ❌ None | ✅ Message + phone call |
| Audit trail | Sometimes | ✅ Full history in Supabase |

---

## Team

Built at Buildathon Dallas 2026 in 24 hours.

---

## License

MIT
