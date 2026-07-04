"""Deterministic graph traversal engine (Phase 10).

Runs parameterized BFS / shortest-path Cypher queries against Neo4j
and produces aggregated findings with fingerprinting for dedup.

Design constraints:
- All queries use typed relationships (no generic [*..N])
- Hard LIMIT on every query to prevent path explosion
- 10-second transaction timeout per query
- Findings are aggregated summaries, never raw path dumps
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Dict, List

from neo4j import Driver, graph as neo4j_graph

from acsrf.agents.graph_traversal.queries import TRAVERSAL_QUERIES

logger = logging.getLogger(__name__)

# Maximum representative paths to keep per query result.
MAX_REPRESENTATIVE_PATHS = 3

# Transaction timeout in milliseconds.
QUERY_TIMEOUT_MS = 10_000


# ── Path Helpers ─────────────────────────────────────────────────

def _node_display(node: neo4j_graph.Node) -> str:
    """Build a short human-readable label for a graph node."""
    props = dict(node)
    name = (
        props.get("roleName")
        or props.get("userName")
        or props.get("policyName")
        or props.get("name")
        or props.get("groupName")
        or props.get("bucketName")
        or props.get("instanceId")
        or props.get("cidr")
        or props.get("accountId")
        or "?"
    )
    labels = list(node.labels) if node.labels else ["?"]
    return f"{labels[0]}:{name}"


def _path_to_chain(path: neo4j_graph.Path) -> str:
    """Convert a Neo4j Path into a readable chain string.

    e.g. 'Internet:0.0.0.0/0 → SecurityGroup:sg-abc → EC2Instance:i-xyz'
    """
    parts = []
    for node in path.nodes:
        parts.append(_node_display(node))
    return " → ".join(parts)


def _extract_path_arns(path: neo4j_graph.Path) -> List[str]:
    """Extract all ARNs / unique IDs from nodes in a path (for fingerprinting)."""
    arns = []
    for node in path.nodes:
        props = dict(node)
        arn = (
            props.get("arn")
            or props.get("instanceId")
            or props.get("groupId")
            or props.get("bucketName")
            or props.get("cidr")
            or props.get("accountId")
        )
        if arn:
            arns.append(str(arn))
    return arns


def _fingerprint(category: str, arns: List[str]) -> str:
    """Create a stable fingerprint hash for dedup.

    Based on category + sorted ARNs so identical paths
    from different queries produce the same fingerprint.
    """
    payload = category + "|" + ",".join(sorted(set(arns)))
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


# ── Aggregation ──────────────────────────────────────────────────

def _aggregate_paths(
    records: list,
    max_representative: int = MAX_REPRESENTATIVE_PATHS,
) -> Dict[str, Any]:
    """Collapse N path records into a count + representative samples.

    This prevents path explosion from reaching the LLM context window.
    """
    # Collect path objects from all records
    paths: List[neo4j_graph.Path] = []
    for record in records:
        for value in record.values():
            if isinstance(value, neo4j_graph.Path):
                paths.append(value)

    total = len(paths)
    samples = paths[:max_representative]
    chains = [_path_to_chain(p) for p in samples]

    # Collect all ARNs across ALL paths for a comprehensive fingerprint
    all_arns: List[str] = []
    for p in paths:
        all_arns.extend(_extract_path_arns(p))

    return {
        "total_paths_found": total,
        "representative_paths": chains,
        "all_arns": all_arns,
        "summary": (
            f"Found {total} path(s). "
            + (f"Top {len(chains)}: [{', '.join(chains)}]" if chains else "No paths.")
        ),
    }


def _aggregate_tabular(records: list) -> Dict[str, Any]:
    """Aggregate tabular (non-path) query results."""
    rows = []
    for record in records:
        row = {}
        for key in record.keys():
            val = record[key]
            if isinstance(val, (str, int, float, bool)) or val is None:
                row[key] = val
            elif isinstance(val, list):
                row[key] = val
            else:
                row[key] = str(val)
        rows.append(row)

    return {
        "total_rows_found": len(rows),
        "representative_rows": rows[:5],
        "all_arns": [
            str(r.get("arn") or r.get("user_arn") or r.get("policy_arn", ""))
            for r in rows
            if r.get("arn") or r.get("user_arn") or r.get("policy_arn")
        ],
        "summary": f"Found {len(rows)} result(s).",
    }


# ── Query Execution ─────────────────────────────────────────────

def _run_single_query(
    session,
    query_def: Dict[str, Any],
) -> Dict[str, Any] | None:
    """Execute one traversal query with timeout and return a finding dict.

    Returns None if the query returns no results or fails.
    """
    query_id = query_def["id"]
    cypher = query_def["cypher"]

    try:
        result = session.run(cypher, timeout=QUERY_TIMEOUT_MS)
        records = list(result)
    except Exception as exc:
        logger.warning("Graph scan query '%s' failed: %s", query_id, exc)
        return None

    if not records:
        return None

    # Determine if results contain paths or tabular data
    has_paths = any(
        isinstance(v, neo4j_graph.Path)
        for record in records
        for v in record.values()
    )

    if has_paths:
        agg = _aggregate_paths(records)
    else:
        agg = _aggregate_tabular(records)

    if agg["total_paths_found" if has_paths else "total_rows_found"] == 0:
        return None

    fp = _fingerprint(query_def["category"], agg["all_arns"])

    return {
        "id": f"GS-{query_id}",
        "title": query_def["name"],
        "category": query_def["category"],
        "severity": query_def["severity"],
        "description": query_def["description"],
        "source_engine": "graph_scan",
        "fingerprint": fp,
        "total_count": agg.get("total_paths_found", agg.get("total_rows_found", 0)),
        "representative_paths": agg.get("representative_paths", []),
        "representative_rows": agg.get("representative_rows", []),
        "summary": agg["summary"],
        "attack_chain": agg.get("representative_paths", []),
    }


# ── Main Entry Point ────────────────────────────────────────────

def run_graph_scan(driver: Driver) -> Dict[str, Any]:
    """Execute all deterministic traversal queries and return findings.

    Returns
    -------
    dict
        {
            "findings": [<finding_dict>, ...],
            "scan_summary": str
        }
    """
    findings: List[Dict[str, Any]] = []
    seen_fingerprints: set = set()

    with driver.session() as session:
        for query_def in TRAVERSAL_QUERIES:
            finding = _run_single_query(session, query_def)
            if finding is None:
                logger.debug("Query '%s' returned no results.", query_def["id"])
                continue

            # Deduplicate within this scan
            if finding["fingerprint"] in seen_fingerprints:
                logger.debug("Skipping duplicate finding: %s", finding["id"])
                continue

            seen_fingerprints.add(finding["fingerprint"])
            findings.append(finding)

    scan_summary = (
        f"Deterministic graph scan complete. "
        f"Ran {len(TRAVERSAL_QUERIES)} queries, "
        f"found {len(findings)} finding(s)."
    )
    logger.info(scan_summary)

    return {
        "findings": findings,
        "scan_summary": scan_summary,
    }
