import pytest
from unittest.mock import patch, MagicMock

from acsrf.orchestrator.nodes import (
    enumerate_node,
    ingest_node,
    graph_summary_node,
    graph_scan_node,
    correlate_node,
    iam_agent_node,
    human_escalation_node,
    hitl_gate_node,
    remediate_node
)

@patch('acsrf.agents.enum_agent.run_real_enum_and_save')
def test_enumerate_node(mock_run_enum):
    mock_run_enum.return_value = {"account": "123", "enum_summary": "test"}
    state = {}
    result = enumerate_node(state)
    assert result["current_phase"] == "enumerate_done"
    assert "enum_data" in result
    assert result["enum_data"]["account"] == "123"

@patch('acsrf.agents.enum_agent.run_real_enum_and_save')
def test_enumerate_node_error(mock_run_enum):
    mock_run_enum.side_effect = Exception("error")
    state = {}
    result = enumerate_node(state)
    assert result["current_phase"] == "enumerate_error"
    assert "errors" in result

@patch('acsrf.graph.ingest_real.ingest_real_enum')
@patch('acsrf.graph.schema_init.init_constraints')
@patch('acsrf.orchestrator.nodes._neo4j_driver')
def test_ingest_node(mock_driver, mock_init, mock_ingest):
    mock_session = MagicMock()
    mock_driver.return_value.session.return_value.__enter__.return_value = mock_session
    mock_record = MagicMock()
    mock_record.single.return_value = {"c": 5}
    mock_record.peek.return_value = True
    mock_session.run.return_value = mock_record

    state = {"enum_data": {"account": "123"}}
    result = ingest_node(state)
    assert result["current_phase"] == "ingest_done"
    assert "node_counts" in result
    assert result["node_counts"]["Account"] == 5

@patch('acsrf.orchestrator.nodes._neo4j_driver')
@patch('acsrf.orchestrator.nodes.is_gemini_backend')
def test_graph_summary_node(mock_is_gemini, mock_driver):
    mock_is_gemini.return_value = True
    mock_session = MagicMock()
    mock_driver.return_value.session.return_value.__enter__.return_value = mock_session
    
    # We need to mock returns for 6 session.run calls
    def mock_run(query, **kwargs):
        m = MagicMock()
        if "labels(n)" in query:
            m.__iter__.return_value = [{"label": "Account", "count": 1}]
        elif "type(r)" in query:
            m.__iter__.return_value = [{"rel": "HAS", "count": 1}]
        else:
            m.single.return_value = {"c": 0}
            m.peek.return_value = False
        return m
    
    mock_session.run.side_effect = mock_run
    
    state = {}
    result = graph_summary_node(state)
    assert result["current_phase"] == "summary_done"
    assert "graph_summary" in result
    assert result["deep_analysis_available"] is True

@patch('acsrf.agents.graph_traversal.engine.run_graph_scan')
@patch('acsrf.orchestrator.nodes._neo4j_driver')
def test_graph_scan_node(mock_driver, mock_run_scan):
    mock_run_scan.return_value = {
        "findings": [{"title": "F1", "severity": "HIGH", "summary": "Sum1"}],
        "scan_summary": "Done"
    }
    state = {}
    result = graph_scan_node(state)
    assert result["current_phase"] == "graph_scan_done"
    assert "graph_scan_results" in result
    assert len(result["findings"]) == 1
    assert result["findings"][0]["source_node"] == "graph_scan"

@patch('acsrf.agents.correlation.agent.run_correlation_cycle')
@patch('acsrf.orchestrator.nodes._neo4j_driver')
@patch('acsrf.llm.backend.get_llm_backend')
def test_correlate_node(mock_get_llm, mock_driver, mock_run_corr):
    mock_run_corr.return_value = {"action": "DONE", "result": "Finished"}
    state = {"loop_count": 0}
    result = correlate_node(state)
    assert result["current_phase"] == "correlate_done"
    assert result["investigation_complete"] is True
    assert result["loop_count"] == 1

@patch('acsrf.agents.iam_privesc.agent.run_iam_privesc')
@patch('acsrf.llm.backend.get_llm_backend')
def test_iam_agent_node(mock_get_llm, mock_run_iam):
    mock_run_iam.return_value = {"can_escalate": True, "explanation": "Yes"}
    state = {"pending_iam_request": {"target_arn": "arn"}}
    result = iam_agent_node(state)
    assert result["current_phase"] == "iam_check_done"
    assert "iam_response" in result
    assert result["iam_response"]["can_escalate"] is True
    assert result["pending_iam_request"] == {}

def test_human_escalation_node():
    state = {"loop_count": 5}
    result = human_escalation_node(state)
    assert result["current_phase"] == "human_escalation"

def test_hitl_gate_node():
    state = {"findings": []}
    result = hitl_gate_node(state)
    assert result["current_phase"] == "hitl_gate"

@patch('acsrf.agents.remediation.agent.run_remediation_agent')
@patch('acsrf.orchestrator.nodes._neo4j_driver')
@patch('acsrf.llm.backend.get_llm_backend')
def test_remediate_node(mock_get_llm, mock_driver, mock_run_rem, tmp_path):
    mock_run_rem.return_value = {"terraform_hcl": "resource {}", "executive_summary": "Fixed"}
    mock_session = MagicMock()
    mock_driver.return_value.session.return_value.__enter__.return_value = mock_session
    mock_session.run.return_value = []
    
    with patch('acsrf.orchestrator.nodes.Path') as mock_path:
        mock_dir = MagicMock()
        mock_file = MagicMock()
        mock_path.return_value.__truediv__.return_value = mock_dir
        mock_dir.__truediv__.return_value = mock_file
        
        state = {"approved_for_remediation": [{"id": "1", "title": "Test"}]}
        result = remediate_node(state)
        assert result["current_phase"] == "remediate_done"
        assert "remediation_plan" in result
