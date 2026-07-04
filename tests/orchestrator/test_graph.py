import pytest
from langgraph.graph import END
from acsrf.orchestrator.graph import (
    _after_correlate,
    _after_iam,
    _after_hitl,
    _after_escalation,
    build_orchestrator_graph
)
from acsrf.orchestrator.state import ACSRFState, MAX_LOOP_COUNT

def test_after_correlate():
    # Test cancel requested
    state = {"cancel_requested": True}
    assert _after_correlate(state) == "human_escalation"

    # Test loop limit
    state = {"loop_count": MAX_LOOP_COUNT}
    assert _after_correlate(state) == "human_escalation"

    # Test pending IAM
    state = {"loop_count": 1, "pending_iam_request": {"target_arn": "foo"}}
    assert _after_correlate(state) == "iam_agent"

    # Test investigation complete
    state = {"loop_count": 1, "investigation_complete": True}
    assert _after_correlate(state) == "hitl_gate"

    # Default
    state = {"loop_count": 1}
    assert _after_correlate(state) == "correlate"

def test_after_iam():
    state = {"cancel_requested": True}
    assert _after_iam(state) == "human_escalation"

    state = {"cancel_requested": False}
    assert _after_iam(state) == "correlate"

def test_after_hitl():
    state = {"human_feedback": "Check something else", "human_approved": False}
    assert _after_hitl(state) == "correlate"

    state = {"human_approved": True, "approved_for_remediation": [{"id": "1"}]}
    assert _after_hitl(state) == "remediate"

    state = {"human_approved": True}
    assert _after_hitl(state) == END

def test_after_escalation():
    state = {"current_phase": "resume_requested"}
    assert _after_escalation(state) == "correlate"

    state = {"human_feedback": "Go check", "human_approved": False}
    assert _after_escalation(state) == "correlate"

    state = {"human_approved": True, "approved_for_remediation": [{"id": "1"}]}
    assert _after_escalation(state) == "remediate"

    state = {"human_approved": True}
    assert _after_escalation(state) == END

    state = {"investigation_complete": True}
    assert _after_escalation(state) == "hitl_gate"

    state = {"loop_count": MAX_LOOP_COUNT - 1}
    assert _after_escalation(state) == "correlate"

    state = {"loop_count": MAX_LOOP_COUNT}
    assert _after_escalation(state) == END

def test_build_orchestrator_graph(tmp_path):
    db_path = tmp_path / "test.db"
    compiled, checkpointer = build_orchestrator_graph(str(db_path))
    assert compiled is not None
    assert checkpointer is not None
