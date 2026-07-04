import pytest
from unittest.mock import MagicMock, patch
from argparse import Namespace

from acsrf.cli.commands import cmd_init_db, cmd_enum_real, cmd_run_queries, cmd_query_nl

@patch('acsrf.cli.commands.driver_from_args')
@patch('acsrf.cli.commands.init_constraints')
def test_cmd_init_db(mock_init_constraints, mock_driver_from_args):
    args = Namespace(uri="bolt://localhost", user="user", password="pwd")
    mock_driver = MagicMock()
    mock_driver_from_args.return_value = mock_driver
    
    cmd_init_db(args)
    mock_driver_from_args.assert_called_with(args)
    mock_init_constraints.assert_called_with(mock_driver)

@patch('acsrf.cli.commands.run_real_enum_and_save')
@patch('acsrf.cli.commands.driver_from_args')
@patch('acsrf.cli.commands.ingest_real_enum')
@patch('acsrf.cli.commands.count_label')
def test_cmd_enum_real(mock_count_label, mock_ingest, mock_driver_from_args, mock_run_enum):
    args = Namespace(uri="bolt://localhost", user="user", password="pwd")
    mock_driver = MagicMock()
    mock_driver_from_args.return_value = mock_driver
    mock_session = MagicMock()
    mock_driver.session.return_value.__enter__.return_value = mock_session
    
    mock_run_enum.return_value = {"enum_summary": {"users": 1}}
    mock_count_label.return_value = 1
    
    cmd_enum_real(args)
    mock_run_enum.assert_called_once()
    mock_ingest.assert_called_with(mock_driver, {"enum_summary": {"users": 1}})

@patch('acsrf.cli.commands.driver_from_args')
@patch('acsrf.cli.commands.QUERY_PACK')
def test_cmd_run_queries(mock_query_pack, mock_driver_from_args):
    mock_query_pack.items.return_value = [("test_q", {"description": "test", "cypher": "MATCH (n) RETURN n"})]
    args = Namespace(uri="bolt://localhost", user="user", password="pwd")
    mock_driver = MagicMock()
    mock_driver_from_args.return_value = mock_driver
    mock_session = MagicMock()
    mock_driver.session.return_value.__enter__.return_value = mock_session
    
    mock_result = MagicMock()
    mock_result.__iter__.return_value = [1, 2]
    mock_session.run.return_value = mock_result
    
    cmd_run_queries(args)
    mock_session.run.assert_called_with("MATCH (n) RETURN n")

@patch('acsrf.cli.commands.get_llm_backend')
@patch('acsrf.cli.commands.driver_from_args')
@patch('acsrf.cli.commands.run_nl2cypher')
def test_cmd_query_nl(mock_run_nl2cypher, mock_driver_from_args, mock_get_llm, tmp_path):
    args = Namespace(question="Who is admin?", no_summary=False, uri="bolt", user="user", password="pwd")
    
    mock_driver = MagicMock()
    mock_driver_from_args.return_value = mock_driver
    
    mock_result = MagicMock()
    mock_result.cypher = "MATCH (n) RETURN n"
    mock_result.rows = [1]
    mock_result.has_graph = False
    mock_result.summary = "Summary"
    mock_result.to_json.return_value = "{}"
    mock_run_nl2cypher.return_value = mock_result
    
    # We patch pathlib.Path instead of acsrf.cli.commands.Path because it's imported inside the function
    with patch('pathlib.Path') as mock_path:
        mock_dir = MagicMock()
        mock_file = MagicMock()
        mock_path.return_value = mock_dir
        mock_dir.__truediv__.return_value = mock_file
        
        cmd_query_nl(args)
        
    mock_run_nl2cypher.assert_called_once()
