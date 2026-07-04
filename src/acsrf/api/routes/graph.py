"""Graph data routes — Neo4j node/relationship queries."""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException

from acsrf.api.schemas import GraphSummaryResponse, GraphQueryRequest
from acsrf.cli.neo4j_helpers import VALID_LABELS

router = APIRouter(prefix="/api/graph", tags=["graph"])


def _get_driver():
    """Create a Neo4j driver from environment variables."""
    from neo4j import GraphDatabase
    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    user = os.environ.get("NEO4J_USER", "neo4j")
    password = os.environ.get("NEO4J_PASSWORD", "")
    return GraphDatabase.driver(uri, auth=(user, password))


@router.get("/summary", response_model=GraphSummaryResponse)
def graph_summary():
    """Return aggregate counts and security-relevant stats from the graph."""
    driver = _get_driver()
    try:
        with driver.session() as session:
            # Node counts per label
            node_counts = {}
            for label in VALID_LABELS:
                result = session.run(f"MATCH (n:{label}) RETURN count(n) AS c")
                node_counts[label] = result.single()["c"]

            # Relationship type counts
            rel_result = session.run(
                "MATCH ()-[r]->() RETURN type(r) AS t, count(r) AS c"
            )
            relationship_counts = {row["t"]: row["c"] for row in rel_result}

            # Privileged roles
            priv_result = session.run(
                "MATCH (r:IAMRole {isPrivileged: true}) RETURN r.roleName AS name"
            )
            privileged_roles = [row["name"] for row in priv_result]

            # Internet-exposed security groups
            inet_result = session.run(
                "MATCH (i:Internet)-[:CAN_REACH]->(sg:SecurityGroup) "
                "RETURN DISTINCT sg.groupName AS name"
            )
            internet_exposed_sgs = [row["name"] for row in inet_result]

            # Public S3 buckets
            pub_s3_result = session.run(
                "MATCH (:Internet)-[r:CAN_ACCESS_BUCKET]->(b:S3Bucket) RETURN b.bucketName AS name"
            )
            public_s3_buckets = [row["name"] for row in pub_s3_result]

            s3_total_result = session.run("MATCH (b:S3Bucket) RETURN count(b) AS c")
            s3_total_buckets = s3_total_result.single()["c"]

            s3_readable_result = session.run(
                "MATCH (:Internet)-[r:CAN_ACCESS_BUCKET]->(:S3Bucket) WHERE 'READ' IN r.permissions RETURN count(*) AS c"
            )
            s3_publicly_readable = s3_readable_result.single()["c"]

            s3_writable_result = session.run(
                "MATCH (:Internet)-[r:CAN_ACCESS_BUCKET]->(:S3Bucket) WHERE 'WRITE' IN r.permissions RETURN count(*) AS c"
            )
            s3_publicly_writable = s3_writable_result.single()["c"]

            s3_encryption_result = session.run(
                "MATCH (b:S3Bucket) WHERE b.encryptionEnabled = true RETURN count(b) AS c"
            )
            s3_encryption_enabled = s3_encryption_result.single()["c"]

            s3_versioning_result = session.run(
                "MATCH (b:S3Bucket) WHERE b.versioningEnabled = true RETURN count(b) AS c"
            )
            s3_versioning_enabled = s3_versioning_result.single()["c"]

        return GraphSummaryResponse(
            node_counts=node_counts,
            relationship_counts=relationship_counts,
            privileged_roles=privileged_roles,
            internet_exposed_sgs=internet_exposed_sgs,
            public_s3_buckets=public_s3_buckets,
            s3_total_buckets=s3_total_buckets,
            s3_publicly_readable=s3_publicly_readable,
            s3_publicly_writable=s3_publicly_writable,
            s3_encryption_enabled=s3_encryption_enabled,
            s3_versioning_enabled=s3_versioning_enabled,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        driver.close()


@router.post("/query")
def run_graph_query(req: GraphQueryRequest):
    """Run a raw Cypher query and return the results for the frontend graph."""
    driver = _get_driver()
    try:
        def _run_ro(tx, cypher):
            return list(tx.run(cypher))
            
        with driver.session() as session:
            result = session.execute_read(_run_ro, req.cypher)
            
            # Format rows similar to NL2Cypher so Graph.jsx can parse them
            rows = []
            for record in result:
                # convert dict-like Neo4j records into python dicts
                row_dict = {}
                for key, value in record.items():
                    if hasattr(value, "nodes") and hasattr(value, "relationships"):
                        # Path object (common for MATCH p=... RETURN p)
                        path_nodes = []
                        for node in value.nodes:
                            path_nodes.append({
                                "id": node.element_id,
                                "labels": list(node.labels),
                                "properties": dict(node),
                            })

                        path_edges = []
                        for rel in value.relationships:
                            path_edges.append({
                                "id": rel.element_id,
                                "type": rel.type,
                                "startNode": rel.start_node.element_id,
                                "endNode": rel.end_node.element_id,
                                "properties": dict(rel),
                            })

                        row_dict[key] = {
                            "_path": {
                                "nodes": path_nodes,
                                "edges": path_edges,
                            }
                        }
                        continue

                    if hasattr(value, "labels") and hasattr(value, "element_id"):
                        row_dict[key] = {
                            "labels": list(value.labels),
                            "properties": dict(value)
                        }
                    elif hasattr(value, "type") and hasattr(value, "element_id"):
                        # Relationship
                        row_dict[key] = {
                            "type": value.type,
                            "properties": dict(value)
                        }
                    else:
                        row_dict[key] = value
                rows.append(row_dict)
                
            return {
                "question": "Predefined Query",
                "cypher": req.cypher,
                "rows": rows
            }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        driver.close()


@router.get("/nodes")
def graph_nodes():
    """Return all nodes with their labels and properties for graph visualization."""
    driver = _get_driver()
    try:
        with driver.session() as session:
            result = session.run(
                "MATCH (n) RETURN labels(n) AS labels, properties(n) AS props "
                "LIMIT 5000"
            )
            nodes = []
            for record in result:
                props = dict(record["props"])
                nodes.append({
                    "labels": list(record["labels"]),
                    "properties": props,
                })

            # Edges
            edge_result = session.run(
                "MATCH (a)-[r]->(b) "
                "RETURN id(a) AS src, id(b) AS tgt, type(r) AS rel, "
                "       labels(a) AS src_labels, labels(b) AS tgt_labels, "
                "       properties(a) AS src_props, properties(b) AS tgt_props "
                "LIMIT 10000"
            )
            edges = []
            for record in edge_result:
                edges.append({
                    "source": dict(record["src_props"]),
                    "source_labels": list(record["src_labels"]),
                    "target": dict(record["tgt_props"]),
                    "target_labels": list(record["tgt_labels"]),
                    "relationship": record["rel"],
                })

        return {"nodes": nodes, "edges": edges}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        driver.close()


@router.get("/schema")
def graph_schema():
    """Return the graph schema definition."""
    return {
        "node_labels": list(VALID_LABELS),
        "relationship_types": [
            "IN_ACCOUNT",
            "HAS_POLICY",
            "CAN_ASSUME",
            "ATTACHED_TO",
            "CAN_REACH",
            "CAN_ACCESS_BUCKET",
            "CAN_READ_BUCKET",
            "CAN_WRITE_BUCKET",
            "CAN_ADMIN_BUCKET",
        ],
    }


@router.get("/nodes/search")
def search_nodes(q: str = ""):
    """Search nodes by name/ARN/ID substring. Returns top 15 matches for autocomplete."""
    if not q or len(q) < 2:
        return []

    driver = _get_driver()
    try:
        cypher = (
            "MATCH (n) "
            "WHERE any(prop IN ['arn','userName','roleName','policyName','name',"
            "  'groupName','bucketName','instanceId','cidr','accountId'] "
            "  WHERE n[prop] IS NOT NULL AND toLower(toString(n[prop])) CONTAINS toLower($q)) "
            "RETURN labels(n)[0] AS label, "
            "  coalesce(n.arn, n.instanceId, n.groupId, n.bucketName, n.cidr, n.accountId, n.userName, n.roleName, n.policyName, n.name) AS id, "
            "  coalesce(n.roleName, n.userName, n.policyName, n.name, n.groupName, "
            "    n.bucketName, n.instanceId, n.cidr, n.accountId) AS display "
            "LIMIT 15"
        )
        with driver.session() as session:
            result = session.run(cypher, q=q)
            return [
                {"label": r["label"], "id": r["id"], "display": r["display"]}
                for r in result
            ]
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        driver.close()


@router.post("/pathfind")
def find_shortest_path(req: dict):
    """Find shortest path between two nodes. BloodHound-style path finder."""
    from acsrf.api.schemas import PathFindRequest
    parsed = PathFindRequest(**req)

    source_id = parsed.source_id.strip()
    target_id = parsed.target_id.strip()
    depth = min(parsed.max_depth, 6)

    if not source_id or not target_id:
        raise HTTPException(status_code=400, detail="Both source_id and target_id are required.")

    if source_id == target_id:
        raise HTTPException(status_code=400, detail="Source and target must be different nodes.")

    driver = _get_driver()
    try:
        # Build parameterized shortest-path query.
        # We match source and target by any unique identifier property.
        cypher = (
            "MATCH (src) WHERE src.arn = $src OR src.instanceId = $src OR "
            "src.groupId = $src OR src.cidr = $src OR src.accountId = $src "
            "OR src.bucketName = $src OR src.userName = $src OR src.roleName = $src "
            "OR src.policyName = $src OR src.name = $src "
            "WITH src LIMIT 1 "
            "MATCH (dst) WHERE dst.arn = $dst OR dst.instanceId = $dst OR "
            "dst.groupId = $dst OR dst.cidr = $dst OR dst.accountId = $dst "
            "OR dst.bucketName = $dst OR dst.userName = $dst OR dst.roleName = $dst "
            "OR dst.policyName = $dst OR dst.name = $dst "
            "WITH src, dst LIMIT 1 "
            f"MATCH p = shortestPath((src)-[*..{depth}]->(dst)) "
            "RETURN p LIMIT 10"
        )

        with driver.session() as session:
            result = session.run(cypher, src=source_id, dst=target_id, timeout=10000)
            records = list(result)

        if not records:
            return {
                "found": False,
                "path_count": 0,
                "message": "No path exists between these nodes.",
                "cypher": cypher,
                "rows": [],
            }

        path_nodes = {}
        path_edges = []
        seen_edges = set()

        for record in records:
            p = record["p"]
            for n in p.nodes:
                nid = n.element_id
                if nid not in path_nodes:
                    path_nodes[nid] = {
                        "labels": list(n.labels),
                        "properties": dict(n),
                    }
            for r in p.relationships:
                eid = r.element_id
                if eid not in seen_edges:
                    seen_edges.add(eid)
                    path_edges.append({
                        "source": dict(r.start_node),
                        "source_labels": list(r.start_node.labels),
                        "target": dict(r.end_node),
                        "target_labels": list(r.end_node.labels),
                        "relationship": r.type,
                    })

        return {
            "found": True,
            "path_count": len(records),
            "cypher": cypher,
            "nodes": list(path_nodes.values()),
            "edges": path_edges,
            "message": f"Found {len(records)} path(s).",
            "question": f"Shortest path: {source_id} -> {target_id}",
        }

    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        driver.close()
