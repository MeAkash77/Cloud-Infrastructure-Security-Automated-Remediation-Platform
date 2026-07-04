import pytest
from unittest.mock import MagicMock
from acsrf.agents.interviewer.agent import run_interviewer_agent

def test_run_interviewer_agent():
    mock_llm = MagicMock()
    # Mock LLM generation output with markdown formatting or tags to ensure stripping works
    mock_llm.generate.return_value = '<think>Some reasoning</think>\n"Is this S3 bucket meant to be public?"'

    finding = {
        "title": "Public S3 Bucket",
        "description": "A public S3 bucket allows unauthenticated access.",
        "attack_chain": ["Internet", "S3 Bucket"]
    }

    question = run_interviewer_agent(finding, mock_llm)
    
    assert mock_llm.generate.called
    args, kwargs = mock_llm.generate.call_args
    assert "finding_json" not in kwargs.get("prompt", "")
    assert "Public S3 Bucket" in kwargs.get("prompt", "")
    
    # Check that reasoning, ticks, and quotes are stripped
    assert question == "Is this S3 bucket meant to be public?"

def test_run_interviewer_agent_clean_output():
    mock_llm = MagicMock()
    mock_llm.generate.return_value = "Why is port 22 open?"

    finding = {
        "title": "Open SSH Port",
        "description": "Port 22 is open to the internet.",
        "attack_chain": ["Internet", "Security Group"]
    }

    question = run_interviewer_agent(finding, mock_llm)
    assert question == "Why is port 22 open?"
