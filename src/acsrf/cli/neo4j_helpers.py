"""Neo4j connection helpers shared across all CLI commands."""
from __future__ import annotations

import os

from neo4j import GraphDatabase

# Valid labels extracted from schema_context.py to prevent Cypher injection
VALID_LABELS = {
    "Account", "IAMUser", "IAMRole", "IAMPolicy",
    "EC2Instance", "SecurityGroup", "S3Bucket", "Secret", "Internet"
}

def validate_label(label: str):
    """Ensure the label is a known node label to prevent Cypher injection."""
    if label not in VALID_LABELS:
        raise ValueError(f"Invalid or unauthorized Neo4j label: {label}")


def get_driver(uri: str, user: str, password: str):
    """Create a Neo4j driver instance."""
    return GraphDatabase.driver(uri, auth=(user, password))


def resolve_neo4j_config(args):
    """Resolve Neo4j connection details from args or environment variables.

    Returns
    -------
    tuple[str, str, str]
        (uri, user, password)

    Raises
    ------
    ValueError
        If any required config is missing.
    """
    uri = args.uri or os.environ.get("NEO4J_URI")
    user = args.user or os.environ.get("NEO4J_USER")
    password = args.password or os.environ.get("NEO4J_PASSWORD")

    missing = [
        name
        for name, value in (
            ("NEO4J_URI", uri),
            ("NEO4J_USER", user),
            ("NEO4J_PASSWORD", password),
        )
        if not value
    ]
    if missing:
        names = ", ".join(missing)
        raise ValueError(f"Missing Neo4j configuration: {names}. Set them in .env or pass --uri/--user/--password.")
    return uri, user, password


def driver_from_args(args):
    """Convenience: resolve config and return a Neo4j driver."""
    uri, user, password = resolve_neo4j_config(args)
    return get_driver(uri, user, password)


def count_label(session, label: str) -> int:
    """Count nodes with a given label."""
    validate_label(label)
    res = session.run(f"MATCH (n:{label}) RETURN count(n) AS c")
    return res.single()["c"]
