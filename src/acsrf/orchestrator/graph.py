"""Build and compile the ACSRF LangGraph StateGraph.

Wires all node functions, conditional edges, HITL interrupts, and the SqliteSaver checkpointer.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from langgraph.graph import END, START, StateGraph
from langgraph.checkpoint.sqlite import SqliteSaver

from acsrf.orchestrator.state import ACSRFState, MAX_LOOP_COUNT
from acsrf.orchestrator.nodes import (
    enumerate_node,
    ingest_node,
    graph_summary_node,
    graph_scan_node,
    correlate_node,
    iam_agent_node,
    human_escalation_node,
    hitl_gate_node,
    remediate_node,
)

# Conditional-edge routers

def _after_correlate(state: ACSRFState) -> str:
    #Decide what happens after the Correlation Agent cycle.
    from acsrf.orchestrator.state import CANCEL_FLAGS
    if state.get("cancel_requested") or state.get("thread_id") in CANCEL_FLAGS:
        return "human_escalation"
        
    if state.get("loop_count", 0) >= MAX_LOOP_COUNT:
        return "human_escalation"

    if state.get("pending_iam_request"):
        return "iam_agent"
        
    if state.get("investigation_complete"):
        return "hitl_gate"
        
    # Default: keep cycling
    return "correlate"


def _after_iam(state: ACSRFState) -> str:
    # return to the Correlation Agent after IAM check.
    from acsrf.orchestrator.state import CANCEL_FLAGS
    if state.get("cancel_requested") or state.get("thread_id") in CANCEL_FLAGS:
        return "human_escalation"
    return "correlate"


def _after_hitl(state: ACSRFState) -> str:
    """Route based on human decision at the HITL gate."""
    # If the human provided feedback, they likely want the agent to re-investigate.
    if state.get("human_feedback") and not state.get("human_approved"):
        return "correlate"
        
    if state.get("human_approved") and state.get("approved_for_remediation"):
        return "remediate"
        
    return END


# Graph builder

def _after_escalation(state: ACSRFState) -> str:
    """Route from human escalation. If resumed after cancel, go back to correlate. 
    If approved after loop limit, proceed to remediation or end."""
    # Resume from cancel: the resume endpoint sets current_phase to
    # 'resume_requested' and clears cancel_requested.  Always go back
    # to investigation so the pipeline continues from its checkpoint.
    if state.get("current_phase") == "resume_requested":
        return "correlate"

    if state.get("human_feedback") and not state.get("human_approved"):
        return "correlate"
        
    if state.get("human_approved"):
        if state.get("approved_for_remediation"):
            return "remediate"
        return END

    if state.get("investigation_complete"):
        return "hitl_gate"

    from acsrf.orchestrator.state import MAX_LOOP_COUNT
    if state.get("loop_count", 0) < MAX_LOOP_COUNT:
        return "correlate"

    return END

def build_orchestrator_graph(db_path: str = "artifacts/orchestrator.db") -> tuple:
    """Construct and compile the ACSRF orchestrator.

    Returns
    -------
    (compiled_graph, checkpointer)
        The compiled LangGraph app and its SqliteSaver so both can
        be used by the CLI runner.
    """
    graph = StateGraph(ACSRFState) #initiate graph instance

    # Register nodes
    graph.add_node("enumerate", enumerate_node)
    graph.add_node("ingest", ingest_node)
    graph.add_node("graph_summary", graph_summary_node)
    graph.add_node("graph_scan", graph_scan_node)
    graph.add_node("correlate", correlate_node)
    graph.add_node("iam_agent", iam_agent_node)
    graph.add_node("human_escalation", human_escalation_node)
    graph.add_node("hitl_gate", hitl_gate_node)
    graph.add_node("remediate", remediate_node)

    # Linear edges
    graph.add_edge(START, "enumerate")
    graph.add_edge("enumerate", "ingest")
    graph.add_edge("ingest", "graph_summary")
    graph.add_edge("graph_summary", "graph_scan")
    graph.add_edge("graph_scan", "correlate")

    # Conditional: correlate → hitl_gate | iam_agent | correlate | human_escalation
    graph.add_conditional_edges("correlate", _after_correlate, {
        "iam_agent": "iam_agent",
        "hitl_gate": "hitl_gate",
        "human_escalation": "human_escalation",
        "correlate": "correlate",
    })

    # Conditional: iam_agent → correlate | human_escalation
    graph.add_conditional_edges("iam_agent", _after_iam, {
        "correlate": "correlate",
        "human_escalation": "human_escalation",
    })

    # Conditional: human_escalation → correlate | remediate | hitl_gate | END (after interrupt)
    graph.add_conditional_edges("human_escalation", _after_escalation, {
        "correlate": "correlate",
        "remediate": "remediate",
        "hitl_gate": "hitl_gate",
        END: END,
    })

    # Conditional: hitl_gate → remediate | END
    graph.add_conditional_edges("hitl_gate", _after_hitl, {
        "remediate": "remediate",
        END: END,
    })

    # remediate → END
    graph.add_edge("remediate", END)

    # Compile with HITL interrupts and SQLite persistence
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    checkpointer = SqliteSaver(conn)

    compiled = graph.compile(
        checkpointer=checkpointer,
        interrupt_before=["hitl_gate", "human_escalation"],
    )

    return compiled, checkpointer


def save_audit_log(state: ACSRFState, output_path: str = "artifacts/orchestrator_audit.json") -> None:
    """Dump the accumulated audit log to a JSON file."""
    audit = state.get("audit_log", [])
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text(
        json.dumps(audit, indent=2, default=str),
        encoding="utf-8",
    )
