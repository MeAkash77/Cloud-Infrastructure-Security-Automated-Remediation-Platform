"""Standalone CLI commands: init-db, enum-real, run-queries, query-nl."""
from __future__ import annotations

import json

from acsrf.cli.neo4j_helpers import driver_from_args, count_label
from acsrf.graph.schema_init import init_constraints
from acsrf.graph.ingest_real import ingest_real_enum
from acsrf.queries.query_pack import QUERY_PACK
from acsrf.agents.enum_agent import run_real_enum_and_save
from acsrf.agents.nl2cypher.agent import (
    run_nl2cypher,
    UnsafeCypherError,
    UnsupportedQueryError,
)
from acsrf.graph.viz import generate_html_visualizer
from acsrf.llm import get_llm_backend


def cmd_init_db(args) -> None:
    """Create Neo4j constraints."""
    driver = driver_from_args(args)
    init_constraints(driver)
    print("Constraints ensured.")


def cmd_enum_real(args) -> None:
    """Enumerate real AWS resources and ingest into Neo4j."""
    print("Running real AWS enumeration agent...")
    enum_data = run_real_enum_and_save(artifacts_dir="artifacts")
    print("Enumeration summary:", enum_data.get("enum_summary", {}))
    print("Artifacts:", enum_data.get("artifacts", {}))

    driver = driver_from_args(args)
    ingest_real_enum(driver, enum_data)

    with driver.session() as session:
        labels = ["Account", "IAMUser", "IAMRole", "IAMPolicy", "EC2Instance", "SecurityGroup", "Internet"]
        counts = {label: count_label(session, label) for label in labels}
        print("Node counts after real enum ingest:", counts)

    print("Real enum ingestion complete.")


def cmd_run_queries(args) -> None:
    """Run the predefined query pack against Neo4j."""
    driver = driver_from_args(args)
    with driver.session() as session:
        for name, meta in QUERY_PACK.items():
            result = session.run(meta["cypher"])
            rows = list(result)
            print(f"[{name}] {meta['description']} -> rows: {len(rows)}")
    print("Queries executed. Inspect Neo4j Browser for graph paths.")


def cmd_query_nl(args) -> None:
    """Ask a natural-language security question via NL2Cypher."""
    question = args.question
    print(f"\n{'='*60}")
    print(f"  NL2Cypher Query Agent")
    print(f"{'='*60}")
    print(f"  Question: {question}")
    print(f"{'='*60}\n")

    driver = driver_from_args(args)
    llm = get_llm_backend()

    try:
        result = run_nl2cypher(question, driver, llm, summarize=not args.no_summary)
    except UnsafeCypherError as exc:
        print(f"[BLOCKED] {exc}")
        return
    except UnsupportedQueryError as exc:
        print(f"[UNSUPPORTED] {exc}")
        return

    # Generated Cypher
    print("Generated Cypher:")
    print(f"  {result.cypher}\n")

    # Row count
    print(f"Results: {len(result.rows)} row(s) returned\n")

    # Graph visualization data
    if result.has_graph:
        g = result.graph_data
        print(f"Graph data: {len(g['nodes'])} nodes, {len(g['edges'])} edges")
        print("  Nodes:")
        for node in g["nodes"][:15]:
            label = node["labels"][0] if node["labels"] else "?"
            print(f"    [{label}] {node['display']}")
        if len(g["nodes"]) > 15:
            print(f"    ... and {len(g['nodes']) - 15} more")
        print("  Edges:")
        for edge in g["edges"][:15]:
            print(f"    -[:{edge['type']}]->")
        if len(g["edges"]) > 15:
            print(f"    ... and {len(g['edges']) - 15} more")
        print()

    # Summary
    if result.summary:
        print("Security Summary:")
        print(result.summary)
        print()

    # Save full result to artifacts
    from pathlib import Path
    out_dir = Path("artifacts")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "nl2cypher_last_result.json"
    out_path.write_text(result.to_json(), encoding="utf-8")
    print(f"Full JSON result saved to: {out_path}")

    # Auto-generate HTML visualizer if we have graph data
    if result.has_graph:
        viz_path = out_dir / "graph_viz.html"
        generate_html_visualizer(question, result.graph_data, result.summary, viz_path)
        print(f"Graph Plotly HTML generated at: file:///{viz_path.absolute().as_posix()}")
