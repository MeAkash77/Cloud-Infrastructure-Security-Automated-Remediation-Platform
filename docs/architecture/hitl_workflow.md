# Human in the Loop (HITL) — Workflow

The Human-in-the-Loop (HITL) checkpoint is an interactive session (CLI or Web Dashboard) that launches when the orchestrator pauses at the `hitl_gate` or `human_escalation` interrupt points. It gives operators full control over what gets remediated.

```mermaid
flowchart TD
    START(["🛰️ HITL Checkpoint Activated"]) --> LIST

    subgraph REVIEW["Finding Review Loop"]
        LIST["list - View all findings <br> with severity & status"]
        EXPLAIN["explain <id> - AI-generated <br> risk explanation"]
        VERIFY["verify <id> [query] - Run NL2Cypher <br> against Neo4j to validate"]
        APPROVE["approve <id|all> - Mark <br> for remediation"]
        REJECT["reject <id> - Mark as <br> false positive"]

        LIST --> EXPLAIN
        LIST --> VERIFY
        LIST --> APPROVE
        LIST --> REJECT
        EXPLAIN --> LIST
        VERIFY --> LIST
        APPROVE --> LIST
        REJECT --> LIST
    end

    LIST --> FIX["fix - Proceed to remediation"]
    LIST --> EXIT["exit - Abort without remediation"]
    EXIT --> DONE(["Session Ended"])

    subgraph INTERVIEW["📋 Business Context Interview (Mandatory)"]
        direction TB
        Q["Interviewer Agent generates <br> targeted question per finding"]
        A["Operator provides business <br> context (unskippable)"]
        Q --> A
        A -->|"Next finding"| Q
    end

    FIX --> INTERVIEW
    INTERVIEW --> REMEDIATE["Remediation Agent <br> generates Terraform patches"]
    REMEDIATE --> DONE
```

## Command Reference

| Command | Description |
|---------|-------------|
| `list` | Display all findings with ID, severity, and approval status |
| `explain <id>` | AI-powered explanation of the risk, using the investigation log for context |
| `verify <id> [question]` | Run a live NL2Cypher query against Neo4j to independently validate a finding |
| `approve <id\|all>` | Mark finding(s) for remediation |
| `reject <id>` | Mark a finding as a false positive |
| `fix` | Exit review and proceed to the mandatory business context interview, then remediation |
| `exit` | Abort session without generating any remediation |

## Business Context Interview

Before remediation can begin, the **Interviewer Agent** generates a targeted question for each approved finding. The operator **must** answer - this context is injected into the Remediation Agent's prompt so it generates fixes that preserve legitimate business access.
