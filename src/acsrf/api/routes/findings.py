"""Findings routes — list, detail, approve, reject, explain, verify, business-context."""
from __future__ import annotations

import json
import os
import time

from fastapi import APIRouter, HTTPException, Depends
from starlette.concurrency import run_in_threadpool

from neo4j import GraphDatabase

from acsrf.api.security import get_current_api_key, get_user_id_from_api_key, user_owns_thread

from acsrf.api.schemas import (
    FindingOut,
    BusinessContextRequest,
    ExplainResponse,
    NL2CypherRequest,
    NL2CypherResponse,
)
from acsrf.agents.correlation.prompts import EXPLAIN_PROMPT
from acsrf.findings.explanation_context import build_explanation_context

router = APIRouter(prefix="/api", tags=["findings"])


def _get_latest_state(thread_id: str | None = None):
    """Retrieve the latest state from the LangGraph checkpointer.

    If no thread_id is given, uses the most recent one from the audit log.
    """
    from acsrf.orchestrator.graph import build_orchestrator_graph

    compiled, _cp = build_orchestrator_graph()

    if not thread_id:
        # Read the latest thread_id from the SQLite checkpointer
        from pathlib import Path
        import sqlite3
        db_path = Path("artifacts/orchestrator.db")
        if db_path.exists():
            try:
                conn = sqlite3.connect(db_path)
                cur = conn.cursor()
                cur.execute("SELECT thread_id FROM checkpoints ORDER BY checkpoint_id DESC LIMIT 1")
                row = cur.fetchone()
                if row:
                    thread_id = row[0]
                conn.close()
            except Exception:
                pass

    if not thread_id:
        return None, None

    config = {"configurable": {"thread_id": thread_id}}
    snapshot = compiled.get_state(config)
    if snapshot is None or snapshot.values is None:
        return None, None

    return snapshot.values, compiled


def _findings_from_state(state: dict | None) -> list[dict]:
    """Extract findings from state, adding an index-based id and deriving status."""
    if not state:
        return []
    raw = state.get("findings", [])
    
    approved = state.get("approved_for_remediation", [])
    rejected = state.get("false_positives", [])
    
    latest_action = {}
    
    for f in approved:
        title = f.get("title")
        if title:
            ts = f.get("action_ts", 0)
            if title not in latest_action or ts >= latest_action[title]["ts"]:
                b_ctx = f.get("business_context") or latest_action.get(title, {}).get("business_context")
                latest_action[title] = {"status": "approved", "ts": ts, "business_context": b_ctx}

    for f in rejected:
        title = f.get("title")
        if title:
            ts = f.get("action_ts", 0)
            if title not in latest_action or ts >= latest_action[title]["ts"]:
                b_ctx = f.get("business_context") or latest_action.get(title, {}).get("business_context")
                latest_action[title] = {"status": "rejected", "ts": ts, "business_context": b_ctx}

    out = []
    for idx, f in enumerate(raw):
        title = f.get("title")
        status = "pending"
        b_ctx = f.get("business_context")

        if title in latest_action:
            status = latest_action[title]["status"]
            b_ctx = latest_action[title]["business_context"] or b_ctx

        out.append({
            **f,
            "id": idx,
            "status": status,
            "business_context": b_ctx
        })
    return out


@router.get("/findings", response_model=list[FindingOut])
def list_findings(thread_id: str | None = None, api_key: str = Depends(get_current_api_key)):
    """List all findings from the latest (or specified) pipeline run."""
    state, _ = _get_latest_state(thread_id)
    if not state:
        return []
    # Enforce BOLA if thread_id is discovered or provided
    actual_thread_id = state.get("thread_id", thread_id)
    if actual_thread_id:
        user_id = get_user_id_from_api_key(api_key)
        if not user_owns_thread(user_id, actual_thread_id):
            raise HTTPException(status_code=403, detail="Access denied")
    
    findings = _findings_from_state(state)
    return [FindingOut(**f) for f in findings]


@router.get("/findings/{finding_id}", response_model=FindingOut)
def get_finding(finding_id: int, thread_id: str | None = None, api_key: str = Depends(get_current_api_key)):
    """Get a single finding by index."""
    state, _ = _get_latest_state(thread_id)
    if not state:
        raise HTTPException(status_code=404, detail="Thread not found")
        
    actual_thread_id = state.get("thread_id", thread_id)
    if actual_thread_id:
        user_id = get_user_id_from_api_key(api_key)
        if not user_owns_thread(user_id, actual_thread_id):
            raise HTTPException(status_code=403, detail="Access denied")
            
    findings = _findings_from_state(state)
    if finding_id < 0 or finding_id >= len(findings):
        raise HTTPException(status_code=404, detail="Finding not found")
    return FindingOut(**findings[finding_id])


@router.post("/findings/{finding_id}/approve")
def approve_finding(finding_id: int, thread_id: str, api_key: str = Depends(get_current_api_key)):
    """Mark a finding as approved for remediation."""
    user_id = get_user_id_from_api_key(api_key)
    if not user_owns_thread(user_id, thread_id):
        raise HTTPException(status_code=403, detail="Access denied")
        
    state, compiled = _get_latest_state(thread_id)
    if not state:
        raise HTTPException(status_code=404, detail="Thread not found")

    current_findings = _findings_from_state(state)
    if finding_id < 0 or finding_id >= len(current_findings):
        raise HTTPException(status_code=404, detail="Finding not found")

    finding = current_findings[finding_id]
    finding["status"] = "approved"
    finding["action_ts"] = time.time()

    # Add to approved_for_remediation list via update_state
    config = {"configurable": {"thread_id": thread_id}}
    compiled.update_state(config, {
        "approved_for_remediation": [finding],
    })

    return {"status": "approved", "finding_id": finding_id}


@router.post("/findings/{finding_id}/reject")
def reject_finding(finding_id: int, thread_id: str, api_key: str = Depends(get_current_api_key)):
    """Mark a finding as a false positive."""
    user_id = get_user_id_from_api_key(api_key)
    if not user_owns_thread(user_id, thread_id):
        raise HTTPException(status_code=403, detail="Access denied")
        
    state, compiled = _get_latest_state(thread_id)
    if not state:
        raise HTTPException(status_code=404, detail="Thread not found")

    current_findings = _findings_from_state(state)
    if finding_id < 0 or finding_id >= len(current_findings):
        raise HTTPException(status_code=404, detail="Finding not found")

    finding = current_findings[finding_id]
    finding["status"] = "rejected"
    finding["action_ts"] = time.time()

    config = {"configurable": {"thread_id": thread_id}}
    compiled.update_state(config, {
        "false_positives": [finding],
    })

    return {"status": "rejected", "finding_id": finding_id}


@router.post("/findings/{finding_id}/explain", response_model=ExplainResponse)
def explain_finding(finding_id: int, thread_id: str | None = None, api_key: str = Depends(get_current_api_key)):
    """Get an AI-generated explanation of a finding."""
    state, _ = _get_latest_state(thread_id)
    if not state:
        raise HTTPException(status_code=404, detail="Thread not found")
        
    actual_thread_id = state.get("thread_id", thread_id)
    if actual_thread_id:
        user_id = get_user_id_from_api_key(api_key)
        if not user_owns_thread(user_id, actual_thread_id):
            raise HTTPException(status_code=403, detail="Access denied")
            
    findings = _findings_from_state(state)
    if finding_id < 0 or finding_id >= len(findings):
        raise HTTPException(status_code=404, detail="Finding not found")

    finding = findings[finding_id]

    try:
        from acsrf.llm import get_llm_backend
        from acsrf.llm.extraction import strip_reasoning
        llm = get_llm_backend()
        uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        user = os.environ.get("NEO4J_USER", "neo4j")
        password = os.environ.get("NEO4J_PASSWORD", "")
        driver = GraphDatabase.driver(uri, auth=(user, password))

        try:
            evidence = build_explanation_context(finding, driver)
        finally:
            driver.close()

        finding_payload = {
            "title": finding.get("title", "N/A"),
            "severity": finding.get("severity", "N/A"),
            "description": finding.get("description", "N/A"),
            "attack_chain": finding.get("attack_chain", []),
            "iam_verification": finding.get("iam_verification", ""),
        }

        explanation = llm.generate(
            EXPLAIN_PROMPT.format(
                finding_json=json.dumps(finding_payload, indent=2),
                evidence_json=json.dumps(evidence, indent=2),
                investigation_log="API explain request during HITL review.",
            ),
            system="You are an expert security analyst explaining risks to a human operator.",
        )
        explanation = strip_reasoning(explanation)
        return ExplainResponse(finding_id=finding_id, explanation=explanation)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/findings/{finding_id}/verify")
def verify_finding(finding_id: int, thread_id: str | None = None, api_key: str = Depends(get_current_api_key)):
    """Run an NL2Cypher verification query against a finding."""
    state, _ = _get_latest_state(thread_id)
    if not state:
        raise HTTPException(status_code=404, detail="Thread not found")
        
    actual_thread_id = state.get("thread_id", thread_id)
    if actual_thread_id:
        user_id = get_user_id_from_api_key(api_key)
        if not user_owns_thread(user_id, actual_thread_id):
            raise HTTPException(status_code=403, detail="Access denied")
            
    findings = _findings_from_state(state)
    if finding_id < 0 or finding_id >= len(findings):
        raise HTTPException(status_code=404, detail="Finding not found")

    finding = findings[finding_id]
    question = f"Verify: {finding.get('title', '')} - {finding.get('description', '')}"

    try:
        from acsrf.llm import get_llm_backend
        from acsrf.agents.nl2cypher.agent import run_nl2cypher
        from neo4j import GraphDatabase

        llm = get_llm_backend()
        uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        user = os.environ.get("NEO4J_USER", "neo4j")
        password = os.environ.get("NEO4J_PASSWORD", "")
        driver = GraphDatabase.driver(uri, auth=(user, password))

        try:
            result = run_nl2cypher(question, driver, llm, summarize=True)
            return {
                "finding_id": finding_id,
                "cypher": result.cypher,
                "rows": result.rows,
                "graph_data": result.graph_data if result.has_graph else None,
                "summary": result.summary,
                "verified": len(result.rows) > 0,
            }
        finally:
            driver.close()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/findings/{finding_id}/business-context")
def submit_business_context(finding_id: int, thread_id: str, req: BusinessContextRequest, api_key: str = Depends(get_current_api_key)):
    """Submit business context for a finding (required before remediation)."""
    user_id = get_user_id_from_api_key(api_key)
    if not user_owns_thread(user_id, thread_id):
        raise HTTPException(status_code=403, detail="Access denied")
        
    state, compiled = _get_latest_state(thread_id)
    if not state:
        raise HTTPException(status_code=404, detail="Thread not found")

    current_findings = _findings_from_state(state)
    if finding_id < 0 or finding_id >= len(current_findings):
        raise HTTPException(status_code=404, detail="Finding not found")

    finding = current_findings[finding_id]
    finding["business_context"] = req.context
    finding["action_ts"] = time.time()
    
    # Keep its existing status (it could be pending, approved, or rejected)
    if finding.get("status") in ["approved", "pending"]:
        update_key = "approved_for_remediation"
        finding["status"] = "approved"
    else:
        update_key = "false_positives"

    # Inject the human feedback into the LangGraph state
    config = {"configurable": {"thread_id": thread_id}}
    compiled.update_state(config, {
        "human_feedback": req.context,
        update_key: [finding],
    })

    return {"status": "context_saved", "finding_id": finding_id}


# ── NL2Cypher standalone endpoint ────────────────────────────────────

@router.post("/nl2cypher", response_model=NL2CypherResponse)
def run_nl2cypher_query(req: NL2CypherRequest):
    """Run a natural language query through the NL2Cypher agent."""
    try:
        from acsrf.llm import get_llm_backend
        from acsrf.agents.nl2cypher.agent import (
            run_nl2cypher,
            UnsafeCypherError,
            UnsupportedQueryError,
        )
        from neo4j import GraphDatabase

        llm = get_llm_backend()
        uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        user = os.environ.get("NEO4J_USER", "neo4j")
        password = os.environ.get("NEO4J_PASSWORD", "")
        driver = GraphDatabase.driver(uri, auth=(user, password))

        try:
            result = run_nl2cypher(req.question, driver, llm, summarize=req.summarize)
            return NL2CypherResponse(
                question=req.question,
                cypher=result.cypher,
                rows=result.rows,
                graph_data=result.graph_data if result.has_graph else None,
                summary=result.summary,
                has_graph=result.has_graph,
            )
        except UnsafeCypherError as exc:
            raise HTTPException(status_code=400, detail=f"Unsafe query blocked: {exc}")
        except UnsupportedQueryError as exc:
            raise HTTPException(status_code=422, detail=f"Unsupported query: {exc}")
        finally:
            driver.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
