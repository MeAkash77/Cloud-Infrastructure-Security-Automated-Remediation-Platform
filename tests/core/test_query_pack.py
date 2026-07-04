import pytest
from acsrf.queries.query_pack import QUERY_PACK

def test_query_pack():
    assert isinstance(QUERY_PACK, dict)
    assert len(QUERY_PACK) > 0
    
    for key, value in QUERY_PACK.items():
        assert "description" in value
        assert "cypher" in value
        assert isinstance(value["description"], str)
        assert isinstance(value["cypher"], str)
        assert "MATCH" in value["cypher"]
