import pytest
from unittest.mock import MagicMock
from acsrf.agents.nl2cypher.agent import run_nl2cypher, UnsafeCypherError

def test_nl2cypher_uses_execute_read():
    """Verify that nl2cypher uses execute_read instead of run to prevent injection."""
    # Arrange
    driver_mock = MagicMock()
    session_mock = MagicMock()
    
    # Setup context manager for session
    driver_mock.session.return_value.__enter__.return_value = session_mock
    
    # Mock LLM
    llm_mock = MagicMock()
    llm_mock.generate.return_value = "MATCH (n) RETURN n;"
    
    question = "Find all instances"
    
    # Act
    run_nl2cypher(question, driver_mock, llm_mock, summarize=False)
    
    # Assert
    assert driver_mock.session.called
    assert session_mock.execute_read.called
    assert not session_mock.run.called

def test_nl2cypher_blocks_write_operations():
    """Verify that nl2cypher blocks Cypher injection that modifies data."""
    # Arrange
    driver_mock = MagicMock()
    llm_mock = MagicMock()
    llm_mock.generate.return_value = "MATCH (n) DETACH DELETE n;"
    
    question = "Delete everything"
    
    # Act & Assert
    with pytest.raises(UnsafeCypherError, match="Generated Cypher contains write operations and was blocked"):
        run_nl2cypher(question, driver_mock, llm_mock, summarize=False)
