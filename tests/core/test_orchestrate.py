import pytest
from unittest.mock import MagicMock, patch
from argparse import Namespace

from acsrf.cli.orchestrate import cmd_orchestrate

@patch('acsrf.cli.orchestrate.build_orchestrator_graph')
@patch('acsrf.cli.orchestrate.driver_from_args')
@patch('acsrf.cli.orchestrate.init_constraints')
@patch('acsrf.cli.orchestrate.is_gemini_backend')
def test_cmd_orchestrate_no_interrupt(mock_gemini, mock_init, mock_driver_from_args, mock_build):
    mock_gemini.return_value = True
    args = Namespace(question="Test", deep_analysis=False, resume=None, uri="bolt", user="u", password="p")
    
    mock_compiled = MagicMock()
    mock_checkpointer = MagicMock()
    mock_build.return_value = (mock_compiled, mock_checkpointer)
    
    # Mock stream to yield one state
    mock_compiled.stream.return_value = [{"current_phase": "done", "findings": [], "errors": [], "audit_log": []}]
    
    # Mock get_state to have no next (no interrupt)
    mock_snapshot = MagicMock()
    mock_snapshot.next = []
    mock_compiled.get_state.return_value = mock_snapshot
    
    with patch('builtins.print'):
        cmd_orchestrate(args)
        
    mock_build.assert_called_once()
    mock_compiled.stream.assert_called_once()
