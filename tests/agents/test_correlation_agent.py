import pytest
from unittest.mock import MagicMock, patch
from acsrf.agents.correlation.agent import (
    _sanitize_llm_action_text,
    _validate_finding_payload,
    _try_synthesize_finding,
    _try_synthesize_from_accumulated,
    run_correlation_cycle
)

def test_sanitize_llm_action_text():
    raw = "```\nFINDING: {}\n```"
    assert _sanitize_llm_action_text(raw) == "FINDING: {}"

    raw_reasoning = "<think>Thoughts</think>\nMISSION: test"
    assert _sanitize_llm_action_text(raw_reasoning) == "MISSION: test"

def test_validate_finding_payload():
    valid = {
        "title": "Test",
        "severity": "HIGH",
        "attack_chain": ["A", "B"],
        "description": "Risk"
    }
    ok, _ = _validate_finding_payload(valid)
    assert ok is True

    invalid = valid.copy()
    invalid["severity"] = "LOW"
    ok, err = _validate_finding_payload(invalid)
    assert ok is False
    assert "HIGH or CRITICAL" in err

def test_try_synthesize_finding():
    mock_llm = MagicMock()
    mock_llm.generate.return_value = 'FINDING: {"title": "T", "severity": "HIGH", "attack_chain": ["A", "B"], "description": "D"}'
    
    res = _try_synthesize_finding(mock_llm, "summary", [{"node": "test"}])
    assert res is not None
    assert res["title"] == "T"
    assert res["auto_promoted"] is True

def test_try_synthesize_finding_no_finding():
    mock_llm = MagicMock()
    mock_llm.generate.return_value = 'NO_FINDING'
    
    res = _try_synthesize_finding(mock_llm, "summary", [{"node": "test"}])
    assert res is None

def test_try_synthesize_from_accumulated():
    mock_llm = MagicMock()
    mock_llm.generate.return_value = 'FINDING: {"title": "Chain", "severity": "CRITICAL", "attack_chain": ["A", "B", "C"], "description": "D"}'
    
    log = [
        {"cycle": 1, "action": "CYPHER", "result": "Found entry point A"},
        {"cycle": 2, "action": "CYPHER", "result": "Found lateral movement B->C"}
    ]
    res = _try_synthesize_from_accumulated(mock_llm, log)
    assert res is not None
    assert res["title"] == "Chain"
    assert res["chain_synthesis"] is True

@patch("acsrf.agents.correlation.agent.get_llm_backend")
@patch("acsrf.agents.correlation.agent.run_nl2cypher")
def test_run_correlation_cycle_mission(mock_run_nl2cypher, mock_get_llm_backend):
    mock_planner = MagicMock()
    mock_planner.generate.return_value = "MISSION: Find all EC2 instances"
    mock_get_llm_backend.return_value = mock_planner

    mock_nl2cypher_res = MagicMock()
    mock_nl2cypher_res.cypher = "MATCH (n:EC2) RETURN n"
    mock_nl2cypher_res.summary = "2 EC2s found"
    mock_nl2cypher_res.rows = [{"n": "i-123"}, {"n": "i-456"}]
    mock_run_nl2cypher.return_value = mock_nl2cypher_res

    # Mock synthesize to None to prevent auto-promotion in this test
    mock_planner.generate.side_effect = [
        "MISSION: Find all EC2 instances",
        "NO_FINDING" # For auto-synthesis
    ]

    state = {"graph_summary": {}, "investigation_log": []}
    mock_driver = MagicMock()

    res = run_correlation_cycle(state, mock_planner, mock_driver, cycle_num=1)
    
    assert res["action"] == "CYPHER"
    assert res["query"] == "MATCH (n:EC2) RETURN n"
    assert res["result"] == "2 EC2s found"

@patch("acsrf.agents.correlation.agent.get_llm_backend")
def test_run_correlation_cycle_finding(mock_get_llm_backend):
    mock_planner = MagicMock()
    mock_planner.generate.return_value = 'FINDING: {"title": "T", "severity": "HIGH", "attack_chain": ["A", "B"], "description": "D"}'
    mock_get_llm_backend.return_value = mock_planner

    state = {"graph_summary": {}, "investigation_log": []}
    mock_driver = MagicMock()

    res = run_correlation_cycle(state, mock_planner, mock_driver, cycle_num=1)
    
    assert res["action"] == "FINDING"
    assert res["finding"]["title"] == "T"
