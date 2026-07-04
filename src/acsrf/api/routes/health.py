"""Health check route — verifies Neo4j, LLM, and AWS connectivity."""
from __future__ import annotations

import os
try:
    import requests
except ImportError:
    requests = None

from fastapi import APIRouter

from acsrf.api.schemas import HealthResponse, ServiceStatus

router = APIRouter(prefix="/api", tags=["health"])


def _check_neo4j() -> ServiceStatus:
    """Ping the Neo4j instance."""
    try:
        from neo4j import GraphDatabase
        uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        user = os.environ.get("NEO4J_USER", "neo4j")
        password = os.environ.get("NEO4J_PASSWORD", "")
        driver = GraphDatabase.driver(uri, auth=(user, password))
        driver.verify_connectivity()
        driver.close()
        return ServiceStatus(status="ok")
    except Exception as exc:
        err_name = type(exc).__name__
        if err_name == "AuthError":
            return ServiceStatus(status="error", detail="Authentication failed. Check NEO4J_USER and NEO4J_PASSWORD.")
        if err_name == "ServiceUnavailable":
            return ServiceStatus(status="error", detail="Connection refused. Is Neo4j running?")
        if err_name == "ModuleNotFoundError" and "neo4j" in str(exc):
            return ServiceStatus(status="error", detail="neo4j python package not installed.")
        return ServiceStatus(status="error", detail=f"Neo4j Error: {err_name}")


def _check_llm() -> ServiceStatus:
    """Verify the LLM backend is reachable."""
    try:
        backend = os.environ.get("LLM_BACKEND", "gemini").lower()
        if backend == "ollama":
            if requests is None:
                return ServiceStatus(status="error", detail="requests library not installed")
            base = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
            resp = requests.get(f"{base}/api/tags", timeout=15)
            resp.raise_for_status()
            return ServiceStatus(status="ok", detail=f"ollama @ {base}")
        else:
            api_key = os.environ.get("GEMINI_API_KEY", "")
            vertex_project = os.environ.get("VERTEX_PROJECT_ID", "")
            if api_key:
                return ServiceStatus(status="ok", detail="gemini (API key present)")
            if vertex_project:
                return ServiceStatus(status="ok", detail=f"gemini (Vertex AI: {vertex_project})")
            return ServiceStatus(status="error", detail="GEMINI_API_KEY or VERTEX_PROJECT_ID not set")
    except Exception as exc:
        if requests is not None:
            if isinstance(exc, requests.exceptions.ConnectionError):
                return ServiceStatus(status="error", detail="Connection refused. Is Ollama running?")
            if isinstance(exc, requests.exceptions.Timeout):
                return ServiceStatus(status="error", detail="Connection timeout. Is Ollama running?")
        return ServiceStatus(status="error", detail=f"LLM Error: {type(exc).__name__}")


def _check_aws() -> ServiceStatus:
    """Verify AWS credentials are configured."""
    try:
        import boto3
        sts = boto3.client("sts")
        identity = sts.get_caller_identity()
        account = identity.get("Account", "unknown")
        return ServiceStatus(status="ok", detail=f"account {account}")
    except Exception as exc:
        err_name = type(exc).__name__
        if err_name == "NoCredentialsError":
            return ServiceStatus(status="error", detail="No AWS credentials found. Run 'aws configure' or set AWS env vars.")
        if err_name == "ClientError":
            if getattr(exc, "response", {}).get("Error", {}).get("Code") == "InvalidClientTokenId":
                return ServiceStatus(status="error", detail="AWS credentials invalid or expired.")
            return ServiceStatus(status="error", detail=f"AWS Error: {getattr(exc, 'response', {}).get('Error', {}).get('Code', 'Unknown')}")
        if err_name == "ModuleNotFoundError" and "boto3" in str(exc):
            return ServiceStatus(status="error", detail="boto3 python package not installed.")
        return ServiceStatus(status="error", detail=f"AWS Config Error: {err_name}")


@router.get("/health", response_model=HealthResponse)
def health_check():
    """Return the health status of all backend services."""
    return HealthResponse(
        neo4j=_check_neo4j(),
        llm=_check_llm(),
        aws=_check_aws(),
    )
