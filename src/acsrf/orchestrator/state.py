"""Shared state schema for the ACSRF LangGraph orchestrator.

Uses LangGraph's Annotated reducers so list fields accumulate (append)
rather than overwrite across node transitions.
"""
from __future__ import annotations

import operator
from typing import Annotated, TypedDict

# Maximum number of agent-loop iterations before forcing human escalation.
MAX_LOOP_COUNT = 15

# Maximum in-flight findings before older ones are archived to SQLite.
MAX_INFLIGHT_FINDINGS = 100


class ACSRFState(TypedDict, total=False):
    """Shared state passed between every node in the orchestrator graph.

    Fields marked ``Annotated[list, operator.add]`` are **accumulative**:
    each node appends to them rather than replacing them.  All other
    fields follow last-writer-wins semantics.
    """

    # ── Accumulative fields (append-only) ─────────────────────────
    audit_log: Annotated[list[dict], operator.add]
    errors: Annotated[list[str], operator.add]
    findings: Annotated[list[dict], operator.add]
    investigation_log: Annotated[list[dict], operator.add]  # Correlation Agent's memory to keep track of previous action in multi-turn investigations.
    approved_for_remediation: Annotated[list[dict], operator.add]
    false_positives: Annotated[list[dict], operator.add]
    graph_scan_results: Annotated[list[dict], operator.add]  # Deterministic traversal findings

    # ── Overwrite fields (latest value wins) ──────────────────────
    # Enum / Summary stage
    enum_data: dict
    node_counts: dict
    graph_summary: dict
    deep_analysis_available: bool

    # Analysis stage (Correlation & IAM Agents)
    nl_question: str
    # Expected shape (when present):
    # {target_arn, question, policy_doc, policy_docs, trust_doc}
    pending_iam_request: dict
    iam_response: dict
    investigation_complete: bool

    # HITL
    human_approved: bool
    human_feedback: str

    # Remediation stage
    remediation_plan: str

    # ── Control flow ──────────────────────────────────────────────
    current_phase: str
    loop_count: int
    cancel_requested: bool
    thread_id: str

# A simple global set to track cancel flags for actively running thread IDs
CANCEL_FLAGS = set()
