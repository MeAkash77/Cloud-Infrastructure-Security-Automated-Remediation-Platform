import pytest
from unittest.mock import MagicMock, patch
import os
from argparse import Namespace

from acsrf.cli.neo4j_helpers import validate_label, resolve_neo4j_config, count_label

def test_validate_label():
    # Valid labels should not raise
    validate_label("Account")
    validate_label("IAMUser")
    
    # Invalid label should raise
    with pytest.raises(ValueError, match="Invalid or unauthorized Neo4j label"):
        validate_label("DropTable")

def test_resolve_neo4j_config_from_args():
    args = Namespace(uri="bolt://localhost:7687", user="neo4j", password="password")
    uri, user, password = resolve_neo4j_config(args)
    assert uri == "bolt://localhost:7687"
    assert user == "neo4j"
    assert password == "password"

@patch.dict(os.environ, {"NEO4J_URI": "bolt://env", "NEO4J_USER": "envuser", "NEO4J_PASSWORD": "envpassword"}, clear=True)
def test_resolve_neo4j_config_from_env():
    args = Namespace(uri=None, user=None, password=None)
    uri, user, password = resolve_neo4j_config(args)
    assert uri == "bolt://env"
    assert user == "envuser"
    assert password == "envpassword"

def test_resolve_neo4j_config_missing():
    args = Namespace(uri=None, user=None, password=None)
    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(ValueError, match="Missing Neo4j configuration"):
            resolve_neo4j_config(args)

def test_count_label():
    mock_session = MagicMock()
    mock_record = MagicMock()
    mock_record.single.return_value = {"c": 10}
    mock_session.run.return_value = mock_record

    count = count_label(mock_session, "Account")
    assert count == 10
    mock_session.run.assert_called_with("MATCH (n:Account) RETURN count(n) AS c")
