import pytest
from unittest.mock import MagicMock
from acsrf.findings.explanation_context import (
    normalize_attack_chain,
    collect_attack_chain_terms,
    summarize_statement_permissions,
    _extract_policy_permission_summary,
    _resolve_entities_from_graph,
    build_explanation_context
)

def test_normalize_attack_chain():
    assert normalize_attack_chain(None) == []
    assert normalize_attack_chain("A -> B") == ["A -> B"]
    assert normalize_attack_chain(["A", "B"]) == ["A", "B"]

def test_collect_attack_chain_terms():
    terms = collect_attack_chain_terms(["IAMRole:AdminRole -> EC2Instance:WebServer"])
    assert "AdminRole" in terms
    assert "EC2Instance:WebServer" in terms or "WebServer" in terms

def test_summarize_statement_permissions():
    stmts = [
        {"Effect": "Allow", "Action": "s3:*", "Resource": "*"},
        {"Effect": "Deny", "Action": "ec2:*", "Resource": "*"}
    ]
    summary = summarize_statement_permissions(stmts)
    assert len(summary) == 1
    assert summary[0]["actions"] == ["s3:*"]

def test_extract_policy_permission_summary():
    doc = '{"Statement": [{"Effect": "Allow", "Action": "s3:*", "Resource": "*"}]}'
    res = _extract_policy_permission_summary(doc)
    assert len(res) == 1
    assert res[0]["actions"] == ["s3:*"]

def test_resolve_entities_from_graph():
    mock_driver = MagicMock()
    mock_session = MagicMock()
    mock_driver.session.return_value.__enter__.return_value = mock_session
    
    mock_record = {"label": "IAMRole", "display_name": "Admin", "arn": "arn:admin"}
    mock_session.run.side_effect = [[mock_record], []] # First for entity, second for policies
    
    entities = _resolve_entities_from_graph(mock_driver, ["Admin"])
    assert len(entities) == 1
    assert entities[0]["label"] == "IAMRole"
    assert entities[0]["arn"] == "arn:admin"

def test_build_explanation_context():
    finding = {
        "attack_chain": ["A -> B"],
        "iam_verified": True,
        "iam_verification": "Verified",
        "iam_relevant_statements": [{"Effect": "Allow", "Action": "s3:*", "Resource": "*"}]
    }
    context = build_explanation_context(finding)
    assert context["attack_chain"] == ["A -> B"]
    assert context["iam_analysis"]["verified"] is True
    assert len(context["iam_analysis"]["relevant_permissions"]) == 1
