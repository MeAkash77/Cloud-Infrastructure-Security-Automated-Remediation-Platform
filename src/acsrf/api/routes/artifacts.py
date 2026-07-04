"""Artifact serving routes with path traversal protection."""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(prefix="/api/artifacts", tags=["artifacts"])

# Allowed artifact directories (resolved to absolute paths)
_ARTIFACTS_DIR = Path("artifacts").resolve()
_ALLOWED_REMEDIATION_SUFFIXES = {".tf", ".md"}


def _safe_path(base: Path, filename: str) -> Path:
    """Resolve a filename against a base directory and reject traversal attempts."""
    resolved = (base / filename).resolve()
    if not str(resolved).startswith(str(base)):
        raise HTTPException(status_code=403, detail="Path traversal denied")
    if not resolved.exists():
        raise HTTPException(status_code=404, detail="File not found")
    return resolved


def _sanitize_remediation_filename(filename: str) -> str:
    """Return a safe remediation filename or raise HTTP errors.

    Accept only basename access and strict extension allowlist.
    """
    if not filename:
        raise HTTPException(status_code=400, detail="Filename is required")

    if ".." in filename:
        raise HTTPException(status_code=403, detail="Path traversal denied")

    candidate = Path(filename).name
    if candidate != filename or candidate in {"", ".", ".."}:
        raise HTTPException(status_code=403, detail="Only direct remediation filenames are allowed")

    suffix = Path(candidate).suffix.lower()
    if suffix not in _ALLOWED_REMEDIATION_SUFFIXES:
        raise HTTPException(status_code=403, detail="Only .tf and .md files are served")

    return candidate


@router.get("/audit-log")
def get_audit_log():
    """Return the latest orchestrator audit log."""
    path = _safe_path(_ARTIFACTS_DIR, "orchestrator_audit.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data
    except json.JSONDecodeError:
        raise HTTPException(status_code=500, detail="Malformed audit log")


@router.get("/enum-data")
def get_enum_data(variant: str = "normalized"):
    """Return raw or normalized AWS enumeration data.

    Query param ``variant`` can be 'raw' or 'normalized' (default).
    """
    allowed = {"raw": "aws_enum_raw.json", "normalized": "aws_enum_normalized.json"}
    filename = allowed.get(variant)
    if not filename:
        raise HTTPException(status_code=400, detail="variant must be 'raw' or 'normalized'")

    path = _safe_path(_ARTIFACTS_DIR, filename)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data
    except json.JSONDecodeError:
        raise HTTPException(status_code=500, detail="Malformed enum data")


@router.get("/remediation")
def list_remediation_files():
    """List all generated Terraform remediation patches."""
    remediation_dir = _ARTIFACTS_DIR / "remediation"
    if not remediation_dir.exists():
        return {"files": []}

    files = []
    for artifact in remediation_dir.iterdir():
        if not artifact.is_file():
            continue
        if artifact.suffix.lower() not in _ALLOWED_REMEDIATION_SUFFIXES:
            continue
        files.append({
            "name": artifact.name,
            "size_bytes": artifact.stat().st_size,
        })
    files.sort(key=lambda item: item["name"])
    return {"files": files}


@router.get("/remediation/{filename}")
def get_remediation_file(filename: str):
    """Download a specific Terraform remediation patch.

    Uses strict path validation to prevent directory traversal.
    """
    remediation_dir = _ARTIFACTS_DIR / "remediation"
    safe_filename = _sanitize_remediation_filename(filename)
    path = _safe_path(remediation_dir, safe_filename)

    return FileResponse(
        path=str(path),
        media_type="text/plain",
        filename=safe_filename,
    )


# ── Operational endpoints (separate prefix) ──────────────────────────

ops_router = APIRouter(prefix="/api", tags=["operations"])


@ops_router.post("/enum/run")
def run_enumeration():
    """Trigger AWS enumeration and ingest into Neo4j.

    This is a synchronous endpoint — FastAPI auto-dispatches sync def
    to a threadpool so it won't block the event loop.
    """
    try:
        from acsrf.agents.enum_agent import run_real_enum_and_save
        from acsrf.graph.ingest_real import ingest_real_enum
        from acsrf.graph.schema_init import init_constraints
        from neo4j import GraphDatabase

        # Run enumeration
        enum_data = run_real_enum_and_save(artifacts_dir="artifacts")

        # Ingest into Neo4j
        uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        user = os.environ.get("NEO4J_USER", "neo4j")
        password = os.environ.get("NEO4J_PASSWORD", "")
        driver = GraphDatabase.driver(uri, auth=(user, password))

        try:
            init_constraints(driver)
            ingest_real_enum(driver, enum_data)
        finally:
            driver.close()

        return {
            "status": "ok",
            "enum_summary": enum_data.get("enum_summary"),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@ops_router.post("/db/init")
def init_database():
    """Initialize Neo4j constraints."""
    try:
        from acsrf.graph.schema_init import init_constraints
        from neo4j import GraphDatabase

        uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        user = os.environ.get("NEO4J_USER", "neo4j")
        password = os.environ.get("NEO4J_PASSWORD", "")
        driver = GraphDatabase.driver(uri, auth=(user, password))

        try:
            init_constraints(driver)
        finally:
            driver.close()

        return {"status": "constraints_initialized"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@ops_router.post("/db/wipe")
def wipe_database():
    """Wipe all nodes and relationships from the Neo4j database."""
    try:
        from neo4j import GraphDatabase

        uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        user = os.environ.get("NEO4J_USER", "neo4j")
        password = os.environ.get("NEO4J_PASSWORD", "")
        driver = GraphDatabase.driver(uri, auth=(user, password))

        try:
            with driver.session() as session:
                session.run("MATCH (n) DETACH DELETE n")
        finally:
            driver.close()

        return {"status": "database_wiped"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

