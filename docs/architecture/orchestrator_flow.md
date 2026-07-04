# Orchestrator Flow — LangGraph State Machine

This diagram shows the complete LangGraph state graph that powers the ACSRF pipeline. Every box is a **node** (Python function). Runtime routing decisions are shown through the `<<choice>>` states and their labeled outgoing transitions.

```mermaid
stateDiagram-v2
    direction LR

    [*] --> Enumerate

    state "Data Pipeline" as dp {
        Enumerate --> Ingest
        Ingest --> GraphSummary
        GraphSummary --> GraphScan
    }

    state "Investigation Loop (max 15 cycles)" as loop {
        Correlate --> check_correlate : After each cycle
        
        state check_correlate <<choice>>
        check_correlate --> Correlate : More to investigate
        check_correlate --> IAMAgent : IAM_CHECK request
        check_correlate --> HumanInTheLoop : Investigation DONE
        check_correlate --> HumanEscalation : Loop limit / Cancel

        IAMAgent --> check_iam
        state check_iam <<choice>>
        check_iam --> Correlate : Return result
        check_iam --> HumanEscalation : Cancel requested
    }

    state "Decision & Remediation" as decision {
        HumanInTheLoop --> check_hitl
        state check_hitl <<choice>>
        check_hitl --> Correlate : Feedback (re-investigate)
        check_hitl --> Remediate : Approved for fix
        check_hitl --> [*] : Denied / Exit

        HumanEscalation --> [*]
        Remediate --> [*]
    }

    GraphScan --> Correlate
```

## Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| **`interrupt_before` on `hitl_gate` and `human_escalation`** | Pauses execution *before* entering these nodes, giving the human operator time to review findings via the HITL checkpoint |
| **`SqliteSaver` checkpointer** | Enables `--resume` across sessions — the full state graph is persisted to `artifacts/orchestrator.db` |
| **Accumulative state fields** | `findings`, `audit_log`, `investigation_log` use `operator.add` reducers so each node *appends* rather than overwrites |
| **Max 15 investigation cycles** | Prevents infinite loops; configurable via `MAX_LOOP_COUNT` in `state.py` |
| **Cancel propagation** | Every node checks `cancel_requested` before executing, enabling clean shutdown from any point |
