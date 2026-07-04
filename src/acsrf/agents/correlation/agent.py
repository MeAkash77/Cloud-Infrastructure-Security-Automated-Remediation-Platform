import json
import re

from acsrf.llm.backend import LLMBackend, get_llm_backend
from acsrf.agents.correlation.planner_prompts import PLANNER_SYSTEM_PROMPT, PLANNER_USER_PROMPT
from acsrf.agents.nl2cypher.agent import run_nl2cypher
from acsrf.agents.nl2cypher.schema_context import get_schema_context
from acsrf.llm.extraction import strip_reasoning, extract_json


def _sanitize_llm_action_text(text: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        return ""

    from acsrf.llm.extraction import strip_reasoning
    cleaned = strip_reasoning(cleaned)

    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3:
            cleaned = "\n".join(lines[1:-1]).strip()

    if cleaned.startswith("`") and cleaned.endswith("`"):
        cleaned = cleaned[1:-1].strip()

    return cleaned[:12000]


def _validate_finding_payload(payload: dict) -> tuple[bool, str]:
    required = {"title", "severity", "attack_chain", "description"}
    missing = required - set(payload.keys())
    if missing:
        return False, f"Missing required finding fields: {sorted(missing)}"

    if not isinstance(payload.get("title"), str) or not payload["title"].strip():
        return False, "FINDING.title must be a non-empty string"

    if str(payload.get("severity", "")).upper() not in {"HIGH", "CRITICAL"}:
        return False, "FINDING.severity must be HIGH or CRITICAL"

    chain = payload.get("attack_chain")
    if not isinstance(chain, list) or not chain:
        return False, "FINDING.attack_chain must be a non-empty list"

    if not isinstance(payload.get("description"), str) or not payload["description"].strip():
        return False, "FINDING.description must be a non-empty string"

    return True, ""


# ---------------------------------------------------------------------------
# Finding auto-synthesis: converts promising CYPHER results into findings
# ---------------------------------------------------------------------------
_FINDING_SYNTHESIS_SYSTEM = """\
You are a security finding extractor for an AWS cloud environment. \
Given evidence from a Neo4j graph query, determine if it reveals a \
reportable security vulnerability.

A reportable finding must be one of:
(a) A CRITICAL STANDALONE RISK with direct security impact — for example: \
internet-exposed services on dangerous ports (SSH/RDP), public S3 buckets \
with sensitive data, wildcard IAM permissions on critical resources.
(b) A COMPLETE ATTACK PATH showing how an attacker could move from an entry \
point to a high-value target — for example: Internet -> SecurityGroup -> EC2 \
-> IAMRole -> S3Bucket.

Do NOT report:
- Partial observations that need more context (e.g., "these IAM users exist" or \
"this policy is attached to N entities" without showing actual exploitable risk).
- Single-hop facts that are merely building blocks for a larger chain.
- Normal infrastructure configurations that aren't security risks.

Rules:
- severity must be "HIGH" or "CRITICAL".
- attack_chain must list the specific AWS entities involved (ARNs, names, IDs from the data).
- description must explain the risk and business impact concisely.

If the evidence shows a complete, exploitable vulnerability, output EXACTLY:
FINDING: {"title": "<concise title>", "severity": "<HIGH or CRITICAL>", "description": "<risk explanation>", "attack_chain": ["<entity1>", "<entity2>"]}

If the evidence is partial, unclear, or not a security risk, output EXACTLY:
NO_FINDING

Output ONLY one of the above. No preamble, no explanation."""

_FINDING_SYNTHESIS_USER = """\
### QUERY EVIDENCE SUMMARY
{summary}

### RAW DATA (sample rows)
{raw_data}

Is this a reportable security finding? Output FINDING or NO_FINDING."""


def _try_synthesize_finding(llm, summary: str, rows: list) -> dict | None:
    """Ask the LLM to evaluate whether CYPHER results constitute a finding.

    Called after a MISSION returns non-empty, security-relevant results.
    Returns a validated finding dict or None.
    """
    if not rows or not summary or "0 rows" in summary.lower():
        return None

    raw_sample = json.dumps(rows[:10], default=str, indent=2)
    prompt = _FINDING_SYNTHESIS_USER.format(
        summary=summary,
        raw_data=raw_sample,
    )

    try:
        response = llm.generate(prompt, system=_FINDING_SYNTHESIS_SYSTEM, temperature=0.0)
        response = _sanitize_llm_action_text(response)

        if "NO_FINDING" in response.upper():
            return None

        finding_match = re.search(r"FINDING:\s*(.*)", response, re.IGNORECASE | re.DOTALL)
        if not finding_match:
            return None

        finding_data = extract_json(finding_match.group(1).strip())
        ok, reason = _validate_finding_payload(finding_data)
        if not ok:
            return None

        finding_data["auto_promoted"] = True
        return finding_data
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Chain synthesis: connects evidence across multiple cycles into attack chains
# ---------------------------------------------------------------------------
_CHAIN_SYNTHESIS_SYSTEM = """\
You are a security analyst specializing in AWS cloud attack chain analysis. \
Given evidence accumulated across multiple investigation cycles, determine if \
the combined evidence reveals a multi-step compromise chain.

A compromise chain connects:
1. An ENTRY POINT (how an attacker gets initial access — e.g., internet-exposed EC2)
2. LATERAL MOVEMENT or PRIVILEGE ESCALATION (how they expand access — e.g., assume IAM role)
3. An IMPACT TARGET (what sensitive resources they can reach — e.g., S3 secrets, admin access)

Rules:
- Only report chains where the evidence from different cycles connects logically.
- The chain must show a realistic attack progression, not just a list of isolated issues.
- severity must be "HIGH" or "CRITICAL".
- attack_chain must list entities IN ORDER of the attack progression.
- description must narrate the full attack story from entry to impact.
- Each finding should represent ONE distinct compromise chain.

If the evidence connects into a complete attack chain, output EXACTLY:
FINDING: {"title": "<chain title>", "severity": "<HIGH or CRITICAL>", "description": "<full attack narrative>", "attack_chain": ["<entry_point>", "<hop1>", "<hop2>", "<target>"]}

If no coherent chain can be assembled from the evidence, output EXACTLY:
NO_FINDING

Output ONLY one of the above. No preamble, no explanation."""

_CHAIN_SYNTHESIS_USER = """\
### ACCUMULATED INVESTIGATION EVIDENCE
The following evidence was gathered across multiple investigation cycles:

{evidence}

Can these pieces of evidence be connected into a complete multi-step attack chain?
Output FINDING or NO_FINDING."""


def _try_synthesize_from_accumulated(llm, investigation_log: list[dict]) -> dict | None:
    """Try to synthesize a finding from ALL accumulated investigation evidence.

    Looks across multiple cycles of CYPHER results to detect multi-hop
    attack chains that no single query captured completely.
    """
    # Collect all non-empty, non-error results (skip already-reported findings)
    evidence_parts = []
    for entry in investigation_log:
        result = entry.get("result", "")
        action = entry.get("action", "")
        if action == "FINDING":
            continue  # Skip already-reported findings
        if result and "0 rows" not in result.lower() and "ERROR" not in result.upper():
            cycle = entry.get("cycle", "?")
            evidence_parts.append(f"[Cycle {cycle}] {result}")

    if len(evidence_parts) < 2:
        return None  # Need at least 2 pieces of evidence for chain building

    combined_evidence = "\n\n".join(evidence_parts)

    prompt = _CHAIN_SYNTHESIS_USER.format(evidence=combined_evidence)

    try:
        response = llm.generate(prompt, system=_CHAIN_SYNTHESIS_SYSTEM, temperature=0.0)
        response = _sanitize_llm_action_text(response)

        if "NO_FINDING" in response.upper():
            return None

        finding_match = re.search(r"FINDING:\s*(.*)", response, re.IGNORECASE | re.DOTALL)
        if not finding_match:
            return None

        finding_data = extract_json(finding_match.group(1).strip())
        ok, reason = _validate_finding_payload(finding_data)
        if not ok:
            return None

        finding_data["auto_promoted"] = True
        finding_data["chain_synthesis"] = True
        return finding_data
    except Exception:
        return None


def _format_investigation_log(log: list[dict]) -> str:
    if not log:
        return "No prior investigation."
    out = []
    confirmed_findings = []
    for entry in log:
        cycle = entry.get("cycle", "?")
        command = entry.get("planner_command", entry.get("action", ""))
        result = entry.get("result", "")
        action = entry.get("action", "")
        if action in ("FINDING", "GRAPH_SCAN"):
            title = entry.get("finding_title", "Unknown")
            confirmed_findings.append(f"  - [{cycle}] {title}")
        out.append(f"Cycle {cycle} | Strategy: {command}\nResult: {result}\n")
    
    history = "\n".join(out)
    if confirmed_findings:
        findings_str = "\n".join(confirmed_findings)
        history = f"=== ALREADY CONFIRMED FINDINGS (do NOT repeat these) ===\n{findings_str}\n\n=== CYCLE HISTORY ===\n{history}"
    return history


def _format_iam_response(resp: dict) -> str:
    if not resp:
        return "None."
    return (
        f"Allowed: {resp.get('can_escalate')}\n"
        f"Explanation: {resp.get('explanation')}"
    )


def run_correlation_cycle(
    state: dict,
    llm: LLMBackend,
    driver,
    cycle_num: int,
) -> dict:
    """Run one iteration of the autonomous correlation agent (Phase 6 MoA).

    Stage 1: Use a 'planner' model to decide on a Strategic Command.
    Stage 2: Use a 'coder' model (NL2Cypher) to execute the command.
    """
    # ── Stage 1: Strategic Planning ─────────────────────────────
    # We fetch specialized backends for the MoA logic.
    planner_llm = get_llm_backend(intent="planner")
    
    summary = state.get("graph_summary", {})
    inv_log = state.get("investigation_log", [])

    # ── Pre-planner: Accumulated chain synthesis ──────────────────
    # Periodically try to connect accumulated evidence into multi-hop
    # attack chains that individual queries may not have captured.
    if cycle_num >= 3:
        non_empty_since_finding = 0
        for entry in reversed(inv_log):
            if entry.get("action") == "FINDING":
                break
            result = entry.get("result", "")
            if result and "0 rows" not in result.lower() and "ERROR" not in result.upper():
                non_empty_since_finding += 1

        if non_empty_since_finding >= 2:
            chain_finding = _try_synthesize_from_accumulated(planner_llm, inv_log)
            if chain_finding:
                return {
                    "action": "FINDING",
                    "planner_command": "CHAIN_SYNTHESIS (accumulated evidence)",
                    "finding": chain_finding,
                    "result": f"Chain finding: {chain_finding.get('title', 'Unknown')}",
                }

    iam_resp = state.get("iam_response", {})
    human_feedback = state.get("human_feedback", "No specific feedback provided yet.")
    schema_ctx = get_schema_context()

    planner_prompt = PLANNER_USER_PROMPT.format(
        graph_summary=json.dumps(summary, indent=2),
        investigation_log=_format_investigation_log(inv_log),
        human_feedback=human_feedback,
        schema_context=schema_ctx,
    )

    try:
        strategy_text = planner_llm.generate(
            prompt=planner_prompt,
            system=PLANNER_SYSTEM_PROMPT,
            temperature=0.0,
        )
        strategy_text = _sanitize_llm_action_text(strategy_text)
    except Exception as e:
        return {"action": "ERROR", "result": f"Planner failed: {str(e)}", "error": True}

    if not strategy_text:
        return {"action": "ERROR", "result": "Planner returned empty response", "error": True}

    # ── Stage 2: Action Execution ──────────────────────────────

    # ── Priority-based action extraction ──
    # Prefer FINDING (with valid JSON) over other actions if the model
    # buries a finding after preamble or emits both MISSION and FINDING.
    action_type = None
    payload = None

    finding_match = re.search(r"FINDING:\s*(\{[\s\S]*\})", strategy_text, re.IGNORECASE)
    if finding_match:
        try:
            test_data = extract_json(finding_match.group(1).strip())
            ok, _ = _validate_finding_payload(test_data)
            if ok:
                action_type = "FINDING"
                payload = finding_match.group(1).strip()
        except Exception:
            pass  # Fall through to standard matching

    if action_type is None:
        match = re.search(
            r"(MISSION|FINDING|DONE|INVESTIGATION_COMPLETE|DEAD_END|IAM_CHECK):\s*(.*)",
            strategy_text, re.IGNORECASE | re.DOTALL,
        )
        if not match:
            return {"action": "ERROR", "result": f"Invalid strategy format: {strategy_text[:200]}", "error": True}
        action_type = match.group(1).upper()
        payload = match.group(2).strip()

    # 1. MISSION (Cypher Generation via NL2Cypher)
    if action_type == "MISSION":
        mission_q = payload
        if not mission_q:
            return {"action": "ERROR", "result": "MISSION action provided an empty command", "error": True}
        
        # Use specialized coder model for NL2Cypher
        coder_llm = get_llm_backend(intent="coder")
        
        try:
            # We reuse the NL2Cypher agent for Stage 2
            # It handles schema context, constraints, and retries (now 5).
            nl2c_result = run_nl2cypher(
                question=mission_q,
                driver=driver,
                llm=coder_llm,
                summarize=True
            )

            # ── Auto-synthesize finding from non-empty results ──
            # If the query returned rows with a security-relevant summary,
            # ask the LLM to evaluate and auto-promote to a finding.
            if nl2c_result.rows and nl2c_result.summary:
                synth_finding = _try_synthesize_finding(
                    planner_llm, nl2c_result.summary, nl2c_result.rows,
                )
                if synth_finding:
                    return {
                        "action": "FINDING",
                        "planner_command": strategy_text,
                        "query": nl2c_result.cypher,
                        "finding": synth_finding,
                        "result": f"Confirmed finding: {synth_finding.get('title', 'Unknown')}",
                    }

            return {
                "action": "CYPHER",
                "planner_command": strategy_text,
                "query": nl2c_result.cypher,
                "result": nl2c_result.summary or f"{len(nl2c_result.rows)} rows returned.",
                "raw_rows": nl2c_result.rows
            }
        except Exception as e:
            return {
                "action": "CYPHER",
                "planner_command": strategy_text,
                "result": f"ERROR executing mission: {str(e)}",
                "error": True
            }

    # 2. FINDING
    elif action_type == "FINDING":
        try:
            finding_data = extract_json(payload)
            ok, reason = _validate_finding_payload(finding_data)
            if not ok:
                return {"action": "ERROR", "result": f"Malformed FINDING JSON: {reason}", "error": True}
            return {
                "action": "FINDING",
                "planner_command": strategy_text,
                "finding": finding_data,
                "result": f"Confirmed finding: {finding_data.get('title', 'Unknown')}"
            }
        except Exception as e:
            return {"action": "ERROR", "result": f"Malformed FINDING JSON: {str(e)}", "error": True}

    # 3. DONE / INVESTIGATION_COMPLETE
    elif action_type in ("DONE", "INVESTIGATION_COMPLETE"):
        return {"action": "DONE", "result": "Investigation complete."}

    # 4. DEAD_END
    elif action_type == "DEAD_END":
        reason = payload
        return {"action": "DEAD_END", "result": f"Dead end reached: {reason}"}

    # 5. IAM_CHECK
    elif action_type == "IAM_CHECK":
        parts = payload.split("|", 1)
        if len(parts) != 2:
            return {"action": "IAM_CHECK", "result": "ERROR: Malformed IAM_CHECK request. Need ROLE_ARN | QUESTION format.", "error": True}
        
        role_arn = parts[0].strip()
        iam_q = parts[1].strip()
        
        param_query = """
        MATCH (r:IAMRole {arn: $arn})
        OPTIONAL MATCH (r)-[:HAS_POLICY]->(p:IAMPolicy)
        WITH r, collect(p.document) AS docs
        RETURN docs AS docs, COALESCE(r.trustDoc, "") AS trust_doc
        """
        try:
            with driver.session() as session:
                res = session.run(param_query, arn=role_arn)
                record = res.single()
            if record:
                docs = [doc for doc in (record.get("docs") or []) if doc]
                return {
                    "action": "IAM_CHECK",
                    "planner_command": strategy_text,
                    "role_arn": role_arn,
                    "question": iam_q,
                    "policy_docs": [str(d) for d in docs],
                    "trust_doc": str(record.get("trust_doc", "")),
                    "result": "Pending IAM verification."
                }
            else:
                return {"action": "ERROR", "result": f"Could not find IAM Role {role_arn}", "error": True}
        except Exception as e:
            return {"action": "ERROR", "result": f"IAM context fetch failed: {str(e)}", "error": True}

    else:
        return {"action": "ERROR", "result": f"Invalid strategy format: {strategy_text[:100]}", "error": True}
