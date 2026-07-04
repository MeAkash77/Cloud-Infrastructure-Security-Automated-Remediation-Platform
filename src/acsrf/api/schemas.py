"""Pydantic models for API request/response validation."""
from __future__ import annotations

from typing import Any, Optional
from pydantic import BaseModel, Field


# ── Health ───────────────────────────────────────────────────────────

class ServiceStatus(BaseModel):
    status: str = Field(..., description="'ok' or 'error'")
    detail: Optional[str] = None


class HealthResponse(BaseModel):
    neo4j: ServiceStatus
    llm: ServiceStatus
    aws: ServiceStatus


# ── Pipeline ─────────────────────────────────────────────────────────

class PipelineStartRequest(BaseModel):
    question: str = Field(
        default="What are the attack paths from the internet to privileged resources?",
        description="Security question for the analysis agent",
    )
    deep_analysis: bool = Field(default=False, description="Enable holistic cross-correlation")


class PipelineStartResponse(BaseModel):
    thread_id: str
    status: str = "started"


class PipelineStatusResponse(BaseModel):
    thread_id: str
    current_phase: Optional[str] = None
    loop_count: int = 0
    next_nodes: list[str] = []
    findings_count: int = 0
    errors_count: int = 0
    is_complete: bool = False


class PipelineResumeRequest(BaseModel):
    """Optional body when resuming — can inject state overrides."""
    human_approved: Optional[bool] = None
    human_feedback: Optional[str] = None
    reset_loop_count: Optional[bool] = None


# ── Findings ─────────────────────────────────────────────────────────

class FindingOut(BaseModel):
    id: int
    severity: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    attack_chain: Optional[list[Any] | str] = None
    iam_verified: Optional[bool] = None
    status: str = "pending"
    business_context: Optional[str] = None


class BusinessContextRequest(BaseModel):
    context: str = Field(..., description="Human-provided business context")


class ExplainResponse(BaseModel):
    finding_id: int
    explanation: str


# ── NL2Cypher ────────────────────────────────────────────────────────

class NL2CypherRequest(BaseModel):
    question: str = Field(..., description="Natural language security question")
    summarize: bool = Field(default=True, description="Include LLM summary of results")


class NL2CypherResponse(BaseModel):
    question: str
    cypher: str
    rows: list[dict[str, Any]] = []
    graph_data: Optional[dict[str, Any]] = None
    summary: Optional[str] = None
    has_graph: bool = False


# ── Enum ─────────────────────────────────────────────────────────────

class EnumResponse(BaseModel):
    status: str
    enum_summary: Optional[dict[str, Any]] = None
    detail: Optional[str] = None


# ── Graph ────────────────────────────────────────────────────────────

class GraphQueryRequest(BaseModel):
    cypher: str = Field(..., description="Raw Cypher query to run")

class GraphSummaryResponse(BaseModel):
    node_counts: dict[str, int] = {}
    relationship_counts: dict[str, int] = {}
    privileged_roles: list[str] = []
    internet_exposed_sgs: list[str] = []
    public_s3_buckets: list[str] = []
    s3_total_buckets: int = 0
    s3_publicly_readable: int = 0
    s3_publicly_writable: int = 0
    s3_encryption_enabled: int = 0
    s3_versioning_enabled: int = 0


class PathFindRequest(BaseModel):
    source_id: str = Field(..., description="Unique identifier for the source node (ARN, instanceId, etc.)")
    target_id: str = Field(..., description="Unique identifier for the target node")
    max_depth: int = Field(default=5, ge=2, le=6, description="Maximum path depth (2-6)")
