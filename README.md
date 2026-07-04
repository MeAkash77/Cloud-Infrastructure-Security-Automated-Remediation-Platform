# ACSRF — Agentic Cloud Security & Remediation Framework

![GitHub Stars](https://img.shields.io/github/stars/Ojasveer955/Agentic-Cloud-Security-and-Remediation-Framework?style=social)
![GitHub Forks](https://img.shields.io/github/forks/Ojasveer955/Agentic-Cloud-Security-and-Remediation-Framework?style=social)
![GitHub Watchers](https://img.shields.io/github/watchers/Ojasveer955/Agentic-Cloud-Security-and-Remediation-Framework?style=social)
![License](https://img.shields.io/github/license/Ojasveer955/Agentic-Cloud-Security-and-Remediation-Framework)
![Python](https://img.shields.io/badge/python-3.10+-blue)
![Neo4j](https://img.shields.io/badge/graph-Neo4j-green)
![LangGraph](https://img.shields.io/badge/orchestration-LangGraph-purple)

**A multi-agent AI framework that autonomously maps AWS attack paths using graph reasoning and generates Terraform remediation code — powered by LangGraph, Neo4j, and pluggable LLMs (Gemini / Ollama).**

![Dashboard Preview](docs/images/dashboard_preview.png)

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    subgraph SRC["Data Source"]
        AWS["AWS Account<br/>IAM · EC2 · SG · S3"]
    end

    subgraph PIPE["Data Pipeline"]
        direction TB
        ENUM["Enumerate<br/>Boto3 Agent"]
        INGEST["Ingest<br/>MERGE into Neo4j"]
        SUMMARY["Graph Summary<br/>Token Gate"]
        ENUM --> INGEST --> SUMMARY
    end

    subgraph LOOP["🔍 Investigation Loop<br/>(max 15 cycles)"]
        direction TB
        CORR["Correlation Agent<br/>Planner + Executor<br/>Multi-turn Cypher"]
        IAMA["IAM PrivEsc Agent<br/>Rule Engine + LLM"]
        CORR -- "IAM_CHECK" --> IAMA
        IAMA -- "Result" --> CORR
    end

    subgraph DASH["🖥️ Web Dashboard (React/Vite)"]
        direction TB
        API["FastAPI Backend<br/>(REST & SSE)"]
        UI["React UI<br/>(Visualizations & Analytics)"]
        API <--> UI
    end

    subgraph DECISION["Decision & Remediation"]
        direction TB
        HITL["Human in the Loop<br/>HITL checkpoint"]
        INTERVIEW["Interviewer Agent<br/>Business Context"]
        REM["Remediation Agent<br/>Terraform HCL"]
        ESC["Human Escalation<br/>Loop Limit / Cancel"]
        HITL --> INTERVIEW --> REM
    end

    subgraph EXT["External Services"]
        direction TB
        NEO4J[("Neo4j<br/>Graph DB")]
        LLMB["LLM Backend<br/>Gemini / Ollama"]
    end

    subgraph OUT["Outputs"]
        direction TB
        AUDIT["Audit Log<br/>orchestrator_audit.json"]
        VIZ["Graph Viz<br/>graph_viz.html"]
        TF["Terraform Patches<br/>artifacts/remediation/*.tf"]
        CKPT[("Checkpointer<br/>orchestrator.db")]
    end

    AWS --> ENUM
    SUMMARY --> CORR
    CORR -- "QUERY" --> NEO4J
    NEO4J -- "Rows" --> CORR
    INGEST --> NEO4J
    CORR --> LLMB
    IAMA --> LLMB
    CORR -- "DONE" --> HITL
    CORR -- "Limit" --> ESC
    HITL -- "Denied" --> AUDIT
    ESC --> AUDIT
    REM --> TF
    REM --> AUDIT
    CORR -.-> VIZ
    NEO4J <--> API
    CKPT <--> API
    AUDIT -.-> API
```

---

## 💡 Vision

ACSRF doesn't fit neatly into any existing industry category. It is not a CSPM tool — those operate on static checklists, not reasoning. It is not a CIEM tool — those analyze entitlements in isolation, not how they chain together. It is not a traditional CNAPP — those are vendor platforms, not autonomous agents.

ACSRF is something different: a **reasoning system** that treats a cloud environment as a graph and asks — *given everything that is misconfigured, what is the worst thing an attacker could do, and how do we stop it?*

There is a well-known phrase in offensive security: *"Defenders think in lists, attackers think in graphs."* ACSRF is built on that exact premise. The closest reference point in the security tooling landscape is **BloodHound** — but where BloodHound maps Active Directory attack paths in an on-premises environment, ACSRF does the same for the **cloud**, with an AI layer that doesn't just visualize the graph but actively **reasons** across it and **writes the fix**.

It operates as a **Blue Team** tool first. Its core mission is to find attack paths *before* they are fully exploited. Operating under an "assumed breach" model, it doesn't ask *how did the attacker get in?* — it asks *given they are already in, what could they reach, and how far could they go?* It runs this investigation autonomously, so a single security engineer can surface the blast radius a red team engagement would take days or weeks to map.

### 🕸️ Attack Path Visualization

ACSRF provides an interactive, BloodHound-style visualizer natively in the browser. It maps out identities, privileges, and network rules, illuminating exactly how seemingly isolated misconfigurations connect to form critical attack paths.

![Attack Graph Visualization](docs/images/Graph.png)

As is true of most things in cybersecurity, this is inherently dual-use. The same reasoning engine that surfaces a blast radius for a defender can just as easily be used to map an environment offensively — making ACSRF a capable **automated Red Team reconnaissance tool**.

> [!CAUTION]
> **DISCLAIMER & WARNING**
> - This tool is for **educational and defensive purposes** only.
> - Always use **read-only** AWS credentials when running the enumeration agents.
> - Do not run automated tools against environments you do not own or have explicit permission to test.
> - The remediation agent generates executable Terraform (HCL) code. **Never** apply AI-generated infrastructure changes to production without thorough human review.

---

## How It Works

ACSRF is built as a **LangGraph multi-agent state machine**, backed by a **Neo4j** graph database, capable of running entirely locally using open-source models (via **Ollama**) to avoid API costs, compliance, and data privacy concerns.

### The Agents

| # | Agent | Role | Key Details |
|---|-------|------|-------------|
| 1 | **Enumeration Agent** | Extracts live AWS configurations (EC2, IAM, S3, Security Groups) using read-only Boto3 calls | Outputs raw + normalized JSON artifacts |
| 2 | **Graph Ingestion** | Maps enumerated data into Neo4j using a robust `MERGE`-only Cypher protocol | Idempotent — safe to re-run without duplicates |
| 3 | **Graph Summary** | Computes a bird's-eye view of the graph (node counts, relationship stats, security indicators) | Token-gates deep analysis based on graph size and backend capability |
| 4 | **Deterministic Graph Scan** | **IAM Engine / Path Finder**: Executes structural BFS/shortest-path queries to find vulnerabilities before the LLM runs | Seeds the investigation with deterministic structural evidence |
| 5 | **Correlation Agent** | Multi-turn reasoning AI that acts as an automated security analyst, hunting for complex multi-hop attack paths | Planner/Executor architecture; up to 15 investigation cycles; dynamic Cypher generation and pivot based on DB responses |
| 6 | **IAM PrivEsc Agent** | Evaluates whether IAM policies permit specific privilege escalation vectors | **Deterministic rule engine first** (21+ escalation vectors) → LLM fallback only when uncertain |
| 7 | **NL2Cypher Agent** | Translates plain English security questions into read-only Neo4j Cypher queries | Schema-aware prompting with context caching; safety layer blocks write operations |
| 8 | **Interviewer Agent** | Generates targeted business-context questions for the human operator before remediation | Ensures Terraform fixes preserve legitimate access patterns |
| 9 | **Remediation Agent** | Generates Terraform (HCL) patches for approved findings | Receives hydrated policy documents, neighbor dependencies, shared/managed policy detection, and human business context |

### The Orchestrator

The **LangGraph Orchestrator** manages the entire pipeline as a compiled state graph:

- **9 node functions** wired with conditional routing edges
- **Shared state** with accumulative fields (`findings`, `audit_log`, `investigation_log`) using `operator.add` reducers
- **HITL interrupt points** — execution pauses before `hitl_gate` and `human_escalation` nodes
- **SQLite checkpointing** — full pipeline state is persisted, enabling `--resume` across sessions
- **Cancel propagation** — every node checks `cancel_requested` for clean shutdown

> See [Orchestrator Flow Diagram](docs/architecture/orchestrator_flow.md) for the full state machine visualization.

### Deterministic Analysis (The IAM Engine)

ACSRF does not solely rely on LLMs for analysis. To add determinism to its analysis, the system runs two high-confidence engines to identify structural and permission-based risks.

#### 🔍 Deterministic Path Finder
The **Deterministic Graph Scan** executes a suite of high-performance Cypher queries to identify structural "low-hanging fruit" vulnerabilities:
- **Structural Attack Paths**: Finds direct paths from the `Internet` to critical resources through Security Group and IAM relationship chains.
- **Exposure Vectors**: Identifies all resources with `isPublic: true` or `CAN_REACH` relationships from `0.0.0.0/0`.
- **Lateral Movement**: Maps shared IAM roles or Security Groups that allow an attacker to pivot between environments.
- **Interactive Path Finding**: The **Web Dashboard** includes a Bloodhound-style interactive explorer that allows users to manually discover and visualize attack paths between any two nodes in the cloud environment.
- **Performance Controls**: All queries use typed relationships, hard depth limits (BFS style), and a strict 10-second transaction timeout.

#### 🛡️ Deterministic IAM Rule Engine
The **IAM PrivEsc Agent** uses a mathematically rigorous evaluator (inspired by PMapper) that implements the full **Rhino Security Labs** privilege escalation taxonomy:
- **Explicit Deny First**: Always checks for global `Deny` statements which override any `Allow`.
- **21+ Escalation Vectors**: Deterministically evaluates vectors such as `sts:AssumeRole`, `iam:PassRole`, `UpdateAssumeRolePolicy`, and `CreateAccessKey`.
- **Safety Fallback**: If a statement uses complex `Conditions`, `NotAction`, or `NotResource` constructs, the engine returns `UNCERTAIN` and only then does it defers to the LLM for deep reasoning.

| Category | Examples |
|----------|----------|
| **Trust Manipulation** | `UpdateAssumeRolePolicy` |
| **Credential Mutation** | `CreateAccessKey`, `CreateLoginProfile`, `UpdateLoginProfile` |
| **Policy Attachment** | `AttachRolePolicy`, `PutUserPolicy`, `CreatePolicyVersion` |
| **Service Escalation** | `iam:PassRole` + `ec2:RunInstances` or `lambda:CreateFunction` |
| **Code Injection** | `lambda:UpdateFunctionCode` |
| **Security Bypass** | `DeletePermissionsBoundary` |
| **Resource Takeover** | `iam:AddUserToGroup` |

---

## 🛰️ Human in the Loop (HITL)

When the investigation completes (or hits the cycle limit), the pipeline pauses and hits a **HITL checkpoint** — an interactive CLI (or Web Dashboard) where the human operator reviews, verifies, and triages findings before any remediation code is generated.

**Commands:**
- `list` — View all findings with severity and approval status
- `explain <id>` — AI-generated risk explanation using the investigation log
- `verify <id> [question]` — Live NL2Cypher query against Neo4j to independently validate a finding
- `approve <id|all>` / `reject <id>` — Triage findings
- `fix` — Proceed to the mandatory business context interview, then Terraform generation
- `exit` — Abort without remediation

The `fix` command triggers the **Interviewer Agent**, which generates one targeted question per approved finding. The operator's answers are injected as business context into the **Remediation Agent** so it generates fixes that don't break legitimate access.

> See [HITL Workflow Diagram](docs/architecture/hitl_workflow.md) for the full command flow.

---

## Project Status

### Completed
- [x] **Graph Data Pipeline** — Reliable AWS-to-Neo4j ingestion with MERGE-only Cypher
- [x] **LangGraph Orchestration** — 8-node state machine with conditional routing, HITL interrupts, and SQLite checkpointing
- [x] **Multi-Turn Correlation Engine** — Planner/Executor architecture with 15-cycle investigation loops
- [x] **IAM Evaluation Engine** — Deterministic rule engine (21+ escalation vectors, Rhino Security Labs taxonomy) with LLM fallback
- [x] **Remediation Agent** — Terraform HCL generation with policy hydration, shared policy detection, and neighbor dependency discovery
- [x] **HITL Checkpoint** — Interactive interface for finding review, AI explanation, NL2Cypher verification, and remediation approval
- [x] **Business Context Interview** — Mandatory human context collection before remediation via the Interviewer Agent
- [x] **Local AI Support** — Ollama integration with intent-based model routing
- [x] **Natural Language Querying** — NL2Cypher with schema-aware prompting and context caching
- [x] **Interactive Visualization** — Automated `vis.js` HTML attack path maps
- [x] **LLM Failover** — Automatic Gemini model failover chain with exponential backoff
- [x] **Web Dashboard** — React/Vite frontend and FastAPI backend for pipeline visualizations, artifacts, and interactive graphs
- [x] **System Self-Security & Hardening** — API Authentication, BOLA prevention, and LLM guardrails (prompt injection & Cypher write-operation blocking)

> **Scope:** Currently supports **AWS only**, with enumeration and graph modelling for **IAM entities** (Users, Roles, Policies), **EC2 instances**, **Security Groups**, and **S3 Buckets**. Additional resource coverage is on the roadmap.
>
> **S3 authorization note:** Bucket-level S3 access analysis is best-effort and account-local for this phase. AWS Organizations Service Control Policies (SCPs) are intentionally out of scope and are not evaluated in effective-access decisions.

### Roadmap
- [ ] **Expanded AWS Resource Coverage** — Ingest and model Lambda, VPCs, RDS, CloudFront, etc.
- [ ] **Role-Based Access Control (RBAC)** — Granular permissions for pipeline management and execution

---

## ⚙️ Quickstart

### Prerequisites
- **Python 3.10+**
- **Node.js 18+ & npm** (for the Web Dashboard)
- **Neo4j** — recommended: Docker `neo4j:5` running on `localhost:7687`
- **LLM Backend** — either a [Gemini API key](https://aistudio.google.com/apikey) or [Ollama](https://ollama.ai) running locally
- **AWS Credentials** — read-only IAM keys for the target account

### Installation

**Option A — Editable Install (Recommended)**

Registers the `acsrf` CLI command globally inside the virtualenv. No `PYTHONPATH` needed.

```powershell
git clone https://github.com/Ojasveer955/Agentic-Cloud-Security-and-Remediation-Framework.git
cd Agentic-Cloud-Security-and-Remediation-Framework
python -m venv .venv
./.venv/Scripts/activate   # On Linux/macOS: source .venv/bin/activate
pip install -e .
```

**Option B — The (plain old) Pip install**

Uses `requirements.txt`. You must set `PYTHONPATH` to `src` before every session.

```powershell
python -m venv .venv
./.venv/Scripts/activate
pip install -r requirements.txt

# Set PYTHONPATH (required every new terminal session)
$env:PYTHONPATH = "src"          # PowerShell
# export PYTHONPATH=src          # Bash
```

### Environment Setup

Copy the example environment file and edit it with your credentials:

```powershell
cp .env.example .env
```

Generate a secure API key for the backend:

```powershell
python scripts/generate_api_key.py
```

Edit `.env` to configure your LLM backend, AWS credentials, API key, and Neo4j connection. See the [Configuration Reference](#-configuration-reference) below.

### First Run

```powershell
# 1. Initialize Neo4j constraints (one-time setup)
acsrf init-db

# 2. Run the full pipeline
acsrf
```

---

## Usage Guide

### Default — Full Pipeline

```powershell
acsrf
```

Runs the complete orchestration pipeline: enumerates the AWS environment, builds the Neo4j graph, and launches the Correlation + IAM agents to autonomously hunt for attack paths. When findings are discovered, the HITL Control Tower activates for human review.

```powershell
acsrf --question "What EC2 instances can assume a privileged role?"
```

Override the starting question/hypothesis for the **Correlation Agent's investigation**. By default, it looks for paths from the internet to admin privileges, but you can point the multi-agent AI at a specific hypothesis.

> **Note on `--question` vs `query-nl`:** The `--question` flag kicks off the full 15-cycle reasoning loop where the agent acts like an analyst. The `query-nl` subcommand (below) is just a single-shot translator that turns English into a Cypher DB query.

```powershell
acsrf --resume <thread-id>
```

Resume a previously paused pipeline run by its thread ID (printed at the start of each run).

### Subcommands

| Command | Description |
|---------|-------------|
| `acsrf init-db` | Initialize Neo4j uniqueness constraints. Run once before first use. |
| `acsrf enum-real` | Run the AWS enumeration agent only (no reasoning). Fetches IAM, EC2, Security Group, and S3 data and ingests into the graph. |
| `acsrf run-queries` | Execute the predefined Cypher query pack against the graph and print results. |
| `acsrf query-nl "<question>"` | Ask a natural-language security question via the NL2Cypher agent (single-shot query, no reasoning loop). |
| `acsrf query-nl "<question>" --no-summary` | Same as above, but skip the LLM summarization step and return raw query results. |
| `acsrf serve --port 8000` | Launch the FastAPI dashboard API server natively. |

### Example NL2Cypher Queries

```powershell
acsrf query-nl "Show me all publicly exposed EC2 instances"
acsrf query-nl "Which roles can escalate privileges?"
acsrf query-nl "What is the blast radius from the internet to admin roles?" --no-summary
```

### Web Dashboard

The new interactive Web Dashboard runs a React/Vite frontend powered by a FastAPI backend. You must start both servers.

**1. Start the FastAPI Backend**
```powershell
acsrf serve --port 8000
```

**2. Start the Frontend Dev Server**
```powershell
cd frontend
npm install
npm run dev
```

The frontend will be available at `http://localhost:5173`.

> [!NOTE]
> **Web Dashboard Quirks**: The web version currently has some interactive quirks (SSE reconnection delays, UI state sync) that are being actively fixed. For the most stable experience, use the CLI-based HITL checkpoint.

---

## Configuration Reference

All configuration is done via environment variables in your `.env` file.

### Core

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_BACKEND` | `gemini` | LLM backend: `gemini` or `ollama` |

### Security

| Variable | Default | Description |
|----------|---------|-------------|
| `ACSRF_API_KEY` | — | API key for authentication. Generate using `python scripts/generate_api_key.py` |
| `RATE_LIMIT_WINDOW_MINUTES` | `1` | Rate limit window in minutes |
| `RATE_LIMIT_MAX_REQUESTS` | `100` | Max requests per rate limit window |

### Neo4j

| Variable | Default | Description |
|----------|---------|-------------|
| `NEO4J_URI` | `bolt://localhost:7687` | Neo4j connection URI |
| `NEO4J_USER` | `neo4j` | Neo4j username |
| `NEO4J_PASSWORD` | `password` | Neo4j password |

### AWS

| Variable | Default | Description |
|----------|---------|-------------|
| `AWS_ACCESS_KEY_ID` | — | AWS access key (read-only recommended) |
| `AWS_SECRET_ACCESS_KEY` | — | AWS secret key |
| `AWS_DEFAULT_REGION` | `us-east-1` | AWS region to enumerate |

### Gemini

| Variable | Default | Description |
|----------|---------|-------------|
| `GEMINI_API_KEY` | — | Google Gemini API key |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Default Gemini model |

### Ollama (Local AI)

| Variable | Default | Description |
|----------|---------|-------------|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server endpoint |
| `OLLAMA_MODEL` | `deepseek-r1:32b` | Global default model |
| `OLLAMA_PLANNER_MODEL` | *(falls back to OLLAMA_MODEL)* | Specialized model for the Correlation Agent's strategic planner |
| `OLLAMA_CODER_MODEL` | *(falls back to OLLAMA_MODEL)* | Specialized model for code generation tasks |

> See [LLM Routing Diagram](docs/architecture/llm_routing.md) for details on failover chains and intent-based model selection.

---

## Project Structure

```
src/acsrf/
├── main.py                     # CLI entrypoint & argparse dispatcher
├── cli/
│   ├── commands.py             # Standalone subcommands (init-db, enum-real, etc.)
│   ├── control_tower.py        # HITL checkpoint interactive CLI
│   ├── orchestrate.py          # Full pipeline runner with resume support
│   └── neo4j_helpers.py        # Neo4j driver factory
├── agents/
│   ├── enum_agent.py           # AWS enumeration (Boto3)
│   ├── s3_access_analyzer.py   # S3 public/policy access analyzer
│   ├── correlation/            # Multi-turn attack path investigation
│   │   ├── agent.py            # Planner/Executor cycle logic
│   │   ├── planner_prompts.py  # Strategic planner system prompts
│   │   └── prompts.py          # Executor & explanation prompts
│   ├── iam_privesc/            # IAM privilege escalation analysis
│   │   ├── agent.py            # LLM-based policy evaluation
│   │   ├── rule_engine.py      # Deterministic escalation evaluator
│   │   └── prompts.py          # IAM analysis prompts
│   ├── nl2cypher/              # Natural language → Cypher translation
│   │   ├── agent.py            # Query generation & safety layer
│   │   ├── schema_context.py   # Graph schema for prompt injection
│   │   └── prompts.py          # NL2Cypher system prompts
│   ├── interviewer/            # Business context question generation
│   │   ├── agent.py            # Single-shot question generator
│   │   └── prompts.py          # Interviewer prompts
│   └── remediation/            # Terraform patch generation
│       ├── agent.py            # Remediation code generator
│       └── prompts.py          # Remediation system prompts
├── orchestrator/
│   ├── graph.py                # LangGraph state graph builder
│   ├── state.py                # Shared state schema (ACSRFState)
│   └── nodes.py                # All 9 node functions
├── api/                        # FastAPI Backend
│   ├── app.py                  # API Factory and CORS configuration
│   ├── schemas.py              # Pydantic data schemas
│   ├── events.py               # SSE pipeline event streaming
│   └── routes/                 # Pipeline, findings, graph endpoints
├── graph/
│   ├── ingest_real.py          # AWS → Neo4j MERGE ingestion
│   ├── schema_init.py          # Uniqueness constraint initializer
│   └── viz.py                  # vis.js HTML visualization generator
├── llm/
│   ├── backend.py              # LLMBackend protocol + Gemini implementation
│   └── ollama_backend.py       # Ollama HTTP backend
└── queries/
    └── query_pack.py           # Predefined Cypher security queries

frontend/                       # React / Vite Web Dashboard
├── src/
│   ├── components/             # Reusable UI components
│   ├── store/                  # Client-side state management (Zustand)
│   └── App.jsx                 # Dashboard root application
├── package.json                # Frontend dependencies
└── vite.config.js              # Vite frontend configuration

docs/
├── schema.md                   # Neo4j graph schema reference
├── demo_queries.cypher         # Example Cypher queries
└── architecture/               # Supplementary architecture diagrams
    ├── orchestrator_flow.md    # LangGraph state machine diagram
    ├── hitl_workflow.md        # Human in the Loop (HITL) workflow
    ├── graph_schema.md         # Neo4j node/relationship diagram
    └── llm_routing.md          # LLM backend routing architecture
```

---

## Outputs

All artifacts are written to the `artifacts/` directory:

| File | Description |
|------|-------------|
| `aws_enum_raw.json` | Unprocessed Boto3 API responses |
| `aws_enum_normalized.json` | Cleaned and structured data for graph ingestion |
| `graph_viz.html` | Interactive `vis.js` attack path map (auto-generated when paths are identified) |
| `orchestrator_audit.json` | Full transparent trace of every agent node, routing decision, and LLM state transition |
| `orchestrator.db` | SQLite persistence for LangGraph state (enables `--resume` across sessions) |
| `nl2cypher_last_result.json` | Last NL2Cypher query result |
| `remediation/*.tf` | Generated Terraform remediation patches (one per approved finding) |

---

## Architecture Deep-Dives

For detailed diagrams and design rationale, see:

- **[Orchestrator Flow](docs/architecture/orchestrator_flow.md)** — LangGraph state machine with all nodes, conditional edges, and interrupt points
- **[HITL Workflow](docs/architecture/hitl_workflow.md)** — Human in the Loop (HITL) workflow, business context interview, and remediation trigger
- **[Graph Schema](docs/architecture/graph_schema.md)** — Neo4j node types, relationships, and uniqueness constraints
- **[LLM Routing](docs/architecture/llm_routing.md)** — Backend selection, Gemini failover chains, Ollama support, and intent-based model routing
- **[Security Hardening](docs/security.md)** — API Authentication, BOLA Prevention, Prompt Injection Guardrails, and Write Blocking

---

## License

MIT License. See [LICENSE](LICENSE) for more details.
