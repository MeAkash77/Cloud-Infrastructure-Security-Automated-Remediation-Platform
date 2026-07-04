import pytest
from unittest.mock import MagicMock
from acsrf.agents.remediation.agent import run_remediation_agent, _select_system_prompt
from acsrf.agents.remediation.prompts import SYSTEM_PROMPT_IAM, SYSTEM_PROMPT_NETWORK, SYSTEM_PROMPT_S3

def test_select_system_prompt():
    assert _select_system_prompt("internet_exposure", {"s3_buckets": [{"name": "test"}]}) == SYSTEM_PROMPT_S3
    assert _select_system_prompt("internet_exposure", {"security_groups": [{"id": "sg-123"}]}) == SYSTEM_PROMPT_NETWORK
    assert _select_system_prompt("lateral_movement", {}) == SYSTEM_PROMPT_NETWORK
    assert _select_system_prompt("privilege_escalation", {}) == SYSTEM_PROMPT_IAM
    assert _select_system_prompt("unknown_cat", {}) == SYSTEM_PROMPT_IAM

def test_run_remediation_agent_xml_fallback():
    mock_llm = MagicMock()
    # Provide LLM output in JSON format instead of XML tags to test fallback extraction
    mock_llm.generate.return_value = '''
    ```json
    {
        "executive_summary": "Fixed wildcard.",
        "terraform_hcl": "resource \\"aws_iam_policy\\" \\"test\\" {}",
        "target_resource": "arn:aws:iam::123:policy/test",
        "risk_reduction": "High"
    }
    ```
    '''

    finding = {"title": "Test Finding", "business_context": "Test context"}
    patch = run_remediation_agent(
        finding=finding,
        policy_documents=[{"Statement": []}],
        neighbor_dependencies=["arn:aws:iam::123:role/neighbor"],
        is_shared_policy=False,
        is_managed_policy=False,
        policy_arn="arn:aws:iam::123:policy/test",
        entity_arn="arn:aws:iam::123:role/test-role",
        llm=mock_llm,
        category="privilege_escalation"
    )

    assert patch["executive_summary"] == "Fixed wildcard."
    assert "resource" in patch["terraform_hcl"]
    assert patch["target_resource"] == "arn:aws:iam::123:policy/test"

def test_run_remediation_agent_xml_extraction():
    mock_llm = MagicMock()
    mock_llm.generate.return_value = '''
    <executive_summary>XML summary</executive_summary>
    <terraform_hcl>resource "aws_s3_bucket" "b" {}</terraform_hcl>
    <target_resource>arn:aws:s3:::test-bucket</target_resource>
    <risk_reduction>Moderate</risk_reduction>
    '''

    finding = {"title": "Test Finding"}
    patch = run_remediation_agent(
        finding=finding,
        policy_documents=[],
        neighbor_dependencies=[],
        is_shared_policy=False,
        is_managed_policy=False,
        policy_arn="unknown",
        entity_arn="unknown",
        llm=mock_llm,
        category="internet_exposure",
        resource_context={"s3_buckets": [{"arn": "arn:aws:s3:::test-bucket"}]}
    )

    assert patch["executive_summary"] == "XML summary"
    assert "resource" in patch["terraform_hcl"]
    assert patch["target_resource"] == "arn:aws:s3:::test-bucket"
    assert patch["risk_reduction"] == "Moderate"

def test_run_remediation_agent_total_failure():
    mock_llm = MagicMock()
    mock_llm.generate.return_value = "Just random text that is neither XML nor JSON."

    finding = {"title": "Test"}
    patch = run_remediation_agent(
        finding=finding,
        policy_documents=[],
        neighbor_dependencies=[],
        is_shared_policy=False,
        is_managed_policy=False,
        policy_arn="arn:test",
        entity_arn="arn:test",
        llm=mock_llm,
        category="privilege_escalation"
    )

    assert patch["target_resource"] == "arn:test"
    assert "Just random text" in patch["terraform_hcl"]
    assert "LLM output could not be parsed" in patch["executive_summary"]
