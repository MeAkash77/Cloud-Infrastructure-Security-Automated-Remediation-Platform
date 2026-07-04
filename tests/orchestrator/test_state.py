import pytest
from acsrf.orchestrator.state import ACSRFState, MAX_LOOP_COUNT, MAX_INFLIGHT_FINDINGS, CANCEL_FLAGS

def test_state_constants():
    assert isinstance(MAX_LOOP_COUNT, int)
    assert isinstance(MAX_INFLIGHT_FINDINGS, int)
    assert isinstance(CANCEL_FLAGS, set)

def test_acsrf_state_typing():
    # Just a simple sanity check that we can create a dict matching the TypedDict
    state: ACSRFState = {
        "loop_count": 0,
        "current_phase": "init",
        "cancel_requested": False
    }
    assert state["loop_count"] == 0
    assert state["current_phase"] == "init"
    assert not state["cancel_requested"]
