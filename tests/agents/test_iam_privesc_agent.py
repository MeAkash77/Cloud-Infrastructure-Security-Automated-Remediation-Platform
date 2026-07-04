import pytest
import json
from unittest.mock import MagicMock
from acsrf.agents.iam_privesc.agent import run_iam_privesc, _parse_iam_response

def test_parse_iam_response_valid():
    raw = '{"can_escalate": true, "explanation": "It allows it.", "relevant_statements": []}'
    parsed = _parse_iam_response(raw)
    assert parsed["can_escalate"] is True
    assert parsed["explanation"] == "It allows it."

def test_parse_iam_response_invalid():
    with pytest.raises(ValueError):
        _parse_iam_response('{"can_escalate": true}')  # Missing explanation

def test_run_iam_privesc_no_target_arn():
    res = run_iam_privesc("Can it escalate?", '{"Statement": []}', "", None)
    assert res["can_escalate"] is False
    assert "ERROR" in res["explanation"]

def test_run_iam_privesc_deterministic_yes():
    # If question mentions UpdateAssumeRolePolicy and target is specified, rule engine might catch it
    policy = {
        "Statement": [
            {
                "Effect": "Allow",
                "Action": "iam:UpdateAssumeRolePolicy",
                "Resource": "arn:aws:iam::123:role/target"
            }
        ]
    }
    res = run_iam_privesc(
        question="Can this role escalate privileges by updating trust policy?",
        policy_doc=json.dumps(policy),
        target_arn="arn:aws:iam::123:role/target",
        llm=MagicMock()
    )
    # The rule engine should catch this deterministic match
    assert res["can_escalate"] is True
    assert res["engine"] == "rule_engine"

def test_run_iam_privesc_llm_fallback():
    mock_llm = MagicMock()
    mock_llm.generate.return_value = '```json\n{"can_escalate": false, "explanation": "Not enough permissions.", "relevant_statements": []}\n```'

    policy = {
        "Statement": [
            {
                "Effect": "Allow",
                "Action": "s3:ListBucket",
                "Resource": "*"
            }
        ]
    }
    
    res = run_iam_privesc(
        question="Can this role escalate?",
        policy_doc=json.dumps(policy),
        target_arn="arn:aws:iam::123:role/target",
        llm=mock_llm
    )
    assert res["can_escalate"] is False
    assert res["engine"] == "llm_fallback"
    assert res["explanation"] == "Not enough permissions."

def test_run_iam_privesc_llm_fallback_retry_failure():
    mock_llm = MagicMock()
    # Always return invalid JSON
    mock_llm.generate.return_value = 'Not JSON'

    policy = '{"Statement": []}'
    
    res = run_iam_privesc(
        question="Can this role escalate?",
        policy_doc=policy,
        target_arn="arn:aws:iam::123:role/target",
        llm=mock_llm
    )
    # Should fallback to safe dead end
    assert res["can_escalate"] is False
    assert res["error"] == "parsing_failed"
    assert "failed to parse policy" in res["explanation"]
