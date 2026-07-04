"""Node functions for the ACSRF LangGraph orchestrator.

Each function receives the full ``ACSRFState`` and returns a *partial*
dict update that LangGraph merges back into the state.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from neo4j import GraphDatabase
from dotenv import load_dotenv

from acsrf.cli.neo4j_helpers import validate_label

from acsrf.llm import is_gemini_backend

from acsrf.orchestrator.state import ACSRFState

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _ts() -> str:
    """ISO-8601 UTC timestamp."""
    return datetime.now(timezone.utc).isoformat()


def _neo4j_driver():
    """Build a Neo4j driver from env vars."""
    load_dotenv()
    return GraphDatabase.driver(
        os.environ["NEO4J_URI"],
        auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"]),
    )


def _check_cancel(state: ACSRFState) -> dict | None:
    """Return an audit entry if cancellation was requested, else None."""
    from acsrf.orchestrator.state import CANCEL_FLAGS
    thread_id = state.get("thread_id")
    is_cancelled = state.get("cancel_requested") or (thread_id and thread_id in CANCEL_FLAGS)

    if is_cancelled:
        return {
            "audit_log": [{"timestamp": _ts(), "node": "cancel_check",
                           "action": "CANCELLED", "detail": "Human requested stop"}],
            "current_phase": "cancelled",
            "cancel_requested": True,
        }
    return None


# ---------------------------------------------------------------------------
# Node: Enumerate
# ---------------------------------------------------------------------------
def enumerate_node(state: ACSRFState) -> dict:
    """Run the AWS enumeration agent and store raw data in state."""
    cancel = _check_cancel(state)
    if cancel:
        return cancel

    from acsrf.agents.enum_agent import run_real_enum_and_save

    audit_entry = {"timestamp": _ts(), "node": "enumerate", "action": "Starting AWS enumeration"}

    try:
        enum_data = run_real_enum_and_save(artifacts_dir="artifacts")
        audit_entry["output_summary"] = f"Enumerated account: {enum_data.get('enum_summary', {})}"
        return {
            "enum_data": enum_data,
            "current_phase": "enumerate_done",
            "audit_log": [audit_entry],
        }
    except Exception as exc:
        audit_entry["action"] = "Enumeration FAILED"
        audit_entry["output_summary"] = str(exc)
        return {
            "current_phase": "enumerate_error",
            "errors": [f"Enumerate: {exc}"],
            "audit_log": [audit_entry],
        }

# ---------------------------------------------------------------------------
# Node: Ingest
# ---------------------------------------------------------------------------
def ingest_node(state: ACSRFState) -> dict:
    """Ingest enumerated data into Neo4j."""
    cancel = _check_cancel(state)
    if cancel:
        return cancel

    from acsrf.graph.ingest_real import ingest_real_enum
    from acsrf.graph.schema_init import init_constraints

    audit_entry = {"timestamp": _ts(), "node": "ingest", "action": "Ingesting into Neo4j"}

    try:
        driver = _neo4j_driver()
        init_constraints(driver)

        enum_data = state.get("enum_data", {})
        if not enum_data.get("account"):
            audit_entry["action"] = "Ingestion SKIPPED"
            audit_entry["output_summary"] = "No account data found. Ensure AWS enumeration is working."
            return {
                "current_phase": "ingest_error",
                "errors": ["Ingest: Missing account data."],
                "audit_log": [audit_entry],
            }

        ingest_real_enum(driver, enum_data)

        # Collect node counts
        with driver.session() as session:
            labels = ["Account", "IAMUser", "IAMRole", "IAMPolicy",
                      "EC2Instance", "SecurityGroup", "Internet", "S3Bucket"]
            counts = {}
            for label in labels:
                validate_label(label)
                res = session.run(f"MATCH (n:{label}) RETURN count(n) AS c")
                counts[label] = res.single()["c"] if res.peek() else 0

        audit_entry["output_summary"] = f"Node counts: {counts}"
        return {
            "node_counts": counts,
            "current_phase": "ingest_done",
            "audit_log": [audit_entry],
        }
    except Exception as exc:
        audit_entry["action"] = "Ingestion FAILED"
        audit_entry["output_summary"] = str(exc)
        return {
            "current_phase": "ingest_error",
            "errors": [f"Ingest: {exc}"],
            "audit_log": [audit_entry],
        }


# ---------------------------------------------------------------------------
# Node: Graph Summary
# ---------------------------------------------------------------------------
def graph_summary_node(state: ACSRFState) -> dict:
    """Generate a bird's-eye view of the graph for the Correlation Agent."""
    cancel = _check_cancel(state)
    if cancel:
        return cancel

    audit_entry = {
        "timestamp": _ts(),
        "node": "graph_summary",
        "action": "Computing graph totals and deep analysis readiness",
    }

    try:
        driver = _neo4j_driver()
        summary = {}
        with driver.session() as session:
            # Basic counts
            res1 = session.run("MATCH (n) RETURN labels(n)[0] AS label, count(n) AS count")
            summary["node_types"] = {row["label"]: row["count"] for row in res1}
            
            res2 = session.run("MATCH ()-[r]->() RETURN type(r) AS rel, count(r) AS count")
            summary["relationship_types"] = {row["rel"]: row["count"] for row in res2}
            
            # Key security stats
            res3 = session.run("MATCH (r:IAMRole {isPrivileged: true}) RETURN count(r) AS c")
            summary["privileged_roles"] = res3.single()["c"]
            
            res4 = session.run("MATCH (:Internet)-[:CAN_REACH]->(sg:SecurityGroup) RETURN count(sg) AS c")
            summary["internet_exposed_sgs"] = res4.single()["c"]

            res5 = session.run("MATCH (b:S3Bucket) RETURN count(b) AS c")
            summary["s3_buckets"] = res5.single()["c"]

            res6 = session.run("MATCH (:Internet)-[:CAN_ACCESS_BUCKET]->(b:S3Bucket) RETURN count(b) AS c")
            summary["public_s3_buckets"] = res6.single()["c"] if res6.peek() else 0

        # Rough token estimation for deep analysis warning (<100K is safe for one-shot)
        # Assuming ~50 tokens per node/relationship on average
        total_entities = sum(summary["node_types"].values()) + sum(summary["relationship_types"].values())
        estimated_tokens = total_entities * 50
        
        # Deeper analysis readiy available at token count < 100K
        safe_for_deep_analysis = estimated_tokens < 100000 and is_gemini_backend()

        backend_note = "Gemini active" if is_gemini_backend() else "Local LLM (deep analysis disabled)"
        audit_entry["output_summary"] = f"Tokens: ~{estimated_tokens} | {backend_note} | Deep analysis: {safe_for_deep_analysis}"

        return {
            "graph_summary": summary,
            "deep_analysis_available": safe_for_deep_analysis,
            "current_phase": "summary_done",
            "audit_log": [audit_entry],
        }

    except Exception as exc:
        audit_entry["action"] = "Graph Summary FAILED"
        audit_entry["output_summary"] = str(exc)
        return {
            "current_phase": "summary_error",
            "errors": [f"Summary: {exc}"],
            "audit_log": [audit_entry],
        }


# ---------------------------------------------------------------------------
# Node: Deterministic Graph Scan
# ---------------------------------------------------------------------------
def graph_scan_node(state: ACSRFState) -> dict:
    """Run deterministic BFS / shortest-path traversal algorithms.

    Executes parameterized Cypher queries to find structural
    vulnerabilities (attack paths, lateral movement, exposure vectors)
    before the LLM-driven correlation agent runs.

    Findings are compressed into one-line summaries and seeded into
    the investigation_log at cycle 0 so the correlation planner
    can use them as starting points.
    """
    cancel = _check_cancel(state)
    if cancel:
        return cancel

    from acsrf.agents.graph_traversal.engine import run_graph_scan

    audit_entry = {
        "timestamp": _ts(),
        "node": "graph_scan",
        "action": "Running deterministic graph traversal",
    }

    try:
        driver = _neo4j_driver()
        result = run_graph_scan(driver)
        findings = result.get("findings", [])

        # Seed compressed summaries into investigation_log so the
        # correlation planner sees them at cycle 0.
        seed_entries = []
        for f in findings:
            seed_entries.append({
                "cycle": 0,
                "action": "GRAPH_SCAN",
                "result": (
                    f"[{f['severity']}] {f['title']}: {f['summary']}"
                ),
                "finding_title": f["title"],
            })

        audit_entry["output_summary"] = result.get("scan_summary", "No findings.")

        # Promote graph scan findings into the main findings list
        # so they appear in HITL review and can be approved for remediation.
        promoted = []
        for f in findings:
            promoted_finding = dict(f)
            promoted_finding["source_node"] = "graph_scan"
            promoted.append(promoted_finding)

        return {
            "graph_scan_results": findings,
            "findings": promoted,
            "investigation_log": seed_entries,
            "current_phase": "graph_scan_done",
            "audit_log": [audit_entry],
        }

    except Exception as exc:
        audit_entry["action"] = "Graph Scan FAILED"
        audit_entry["output_summary"] = str(exc)
        return {
            "current_phase": "graph_scan_error",
            "errors": [f"GraphScan: {exc}"],
            "audit_log": [audit_entry],
        }


# ---------------------------------------------------------------------------
# Node: Correlation Agent (Multi-turn investigation)
# ---------------------------------------------------------------------------
def correlate_node(state: ACSRFState) -> dict:

    cancel = _check_cancel(state)
    if cancel:
        return cancel

    from acsrf.agents.correlation.agent import run_correlation_cycle, PLANNER_SYSTEM_PROMPT
    from acsrf.llm.backend import get_llm_backend

    loop = state.get("loop_count", 0) + 1
    llm = get_llm_backend()
    driver = _neo4j_driver()

    audit_entry = {
        "timestamp": _ts(),
        "node": "correlate",
        "action": f"Correlation cycle {loop}",
        "loop_count": loop,
    }

    try:
        # Run one cycle
        result = run_correlation_cycle(state, llm, driver, loop)
        action = result.get("action", "ERROR")
        
        # Build the log entry — include planner_command so the Planner
        # has accurate recall of its prior strategic decisions next cycle.
        log_entry = {
            "cycle": loop,
            "action": action,
            "result": result.get("result", ""),
        }
        
        # Preserve the Planner's original strategy command in the log
        if "planner_command" in result:
            log_entry["planner_command"] = result["planner_command"]

        if "query" in result:
            log_entry["cypher"] = result["query"]

        audit_entry["output_summary"] = f"Action: {action} | Result: {log_entry['result'][:100]}..."

        # State updates based on action
        update = {
            "loop_count": loop,
            "investigation_log": [log_entry],
            "audit_log": [audit_entry],
        }

        if action == "IAM_CHECK":
            update["current_phase"] = "correlate_iam_pending"
            update["pending_iam_request"] = {
                "target_arn": result.get("role_arn"),
                "question": result.get("question"),
                "policy_doc": result.get("policy_doc"),
                "policy_docs": result.get("policy_docs", []),
                "trust_doc": result.get("trust_doc", ""),
            }
        
        elif action == "FINDING":
            update["current_phase"] = "correlate_looping"
            finding = result.get("finding", {})
            finding["id"] = f"F-{loop:03d}"
            finding["source_node"] = "correlate"
            
            # Record the finding title in the log so the Planner knows
            # it already confirmed this finding and won't duplicate it.
            log_entry["finding_title"] = finding.get("title", "")

            # If we just came back from IAM Agent, include the explanation
            if state.get("iam_response"):
                finding["iam_verification"] = state["iam_response"].get("explanation", "")
                finding["iam_verified"] = state["iam_response"].get("can_escalate")
                finding["iam_vector"] = state["iam_response"].get("vector")
                finding["iam_relevant_statements"] = state["iam_response"].get("relevant_statements", [])
                update["iam_response"] = {} # clear it
                
            update["findings"] = [finding]
            
        elif action == "DONE":
            update["investigation_complete"] = True
            update["current_phase"] = "correlate_done"
        else:
            update["current_phase"] = "correlate_looping"

        return update

    except Exception as exc:
        audit_entry["action"] = "Correlation FAILED"
        audit_entry["output_summary"] = str(exc)
        return {
            "loop_count": loop,
            "current_phase": "correlate_error",
            "errors": [f"Correlate: {exc}"],
            "audit_log": [audit_entry],
        }



# ---------------------------------------------------------------------------
# Node: IAM PrivEsc Agent
# ---------------------------------------------------------------------------
def iam_agent_node(state: ACSRFState) -> dict:
    """Evaluate whether an IAM policy allows a specific target escalation."""
    cancel = _check_cancel(state)
    if cancel:
        return cancel

    from acsrf.agents.iam_privesc.agent import run_iam_privesc
    from acsrf.llm.backend import get_llm_backend

    req = state.get("pending_iam_request", {})
    if not req:
        # Failsafe if routed here without a request
        return {
            "current_phase": "iam_agent_error",
            "audit_log": [{"timestamp": _ts(), "node": "iam_agent", "action": "Error: missing pending_iam_request"}],
        }

    question = req.get("question", "No question provided.")
    policy_doc = req.get("policy_doc", "{}")
    policy_docs = req.get("policy_docs", [])
    trust_doc = req.get("trust_doc", "")
    target_arn = req.get("target_arn", "unknown")

    audit_entry = {
        "timestamp": _ts(),
        "node": "iam_agent",
        "action": f"Verifying PrivEsc potential for {target_arn}",
        "input_summary": f"Question: {question}",
        "loop_count": state.get("loop_count", 0),
    }

    try:
        llm = get_llm_backend()
        result = run_iam_privesc(
            question=question,
            policy_doc=policy_doc,
            policy_docs=policy_docs,
            target_arn=target_arn,
            trust_doc=trust_doc,
            llm=llm
        )

        audit_entry["output_summary"] = (
            f"Engine: {result.get('engine', 'unknown')} | "
            f"Escalation possible: {result['can_escalate']} | "
            f"Reason: {result['explanation'][:100]}..."
        )

        return {
            "iam_response": result,
            "pending_iam_request": {},  # clear the request
            "current_phase": "iam_check_done",
            "audit_log": [audit_entry],
        }

    except Exception as exc:
        audit_entry["action"] = "IAM verification FAILED"
        audit_entry["output_summary"] = str(exc)
        return {
            "iam_response": {
                "can_escalate": False,
                "explanation": f"Node execution failed: {exc}",
                "relevant_statements": []
            },
            "pending_iam_request": {},
            "current_phase": "iam_check_error",
            "audit_log": [audit_entry],
        }


# ---------------------------------------------------------------------------
# Node: Human Escalation (loop limit reached or cancel)
# ---------------------------------------------------------------------------
def human_escalation_node(state: ACSRFState) -> dict:
    """Paused for human intervention due to loop limit or cancellation."""
    reason = "cancel requested" if state.get("cancel_requested") else f"loop limit ({state.get('loop_count', '?')}) reached"
    audit_entry = {
        "timestamp": _ts(), "node": "human_escalation",
        "action": f"Human escalation: {reason}",
        "detail": f"Total findings so far: {len(state.get('findings', []))}",
    }
    return {
        "current_phase": "human_escalation",
        "audit_log": [audit_entry],
    }


# ---------------------------------------------------------------------------
# Node: HITL Gate
# ---------------------------------------------------------------------------
def hitl_gate_node(state: ACSRFState) -> dict:
    """Human reviews findings and decides whether to proceed to remediation.

    This node is used with ``interrupt_before`` so execution pauses
    *before* entering it, giving the human time to review.
    """
    findings = state.get("findings", [])
    audit_entry = {
        "timestamp": _ts(), "node": "hitl_gate",
        "action": f"HITL gate entered — {len(findings)} finding(s) for review",
    }
    return {
        "current_phase": "hitl_gate",
        "audit_log": [audit_entry],
    }


# ---------------------------------------------------------------------------
# Node: Remediate (Phase 5B — Terraform Generation)
# ---------------------------------------------------------------------------
def remediate_node(state: ACSRFState) -> dict:
    """Generate Terraform remediation patches for approved findings.

    For each approved finding this node:
    1. Hydrates the finding with real policy JSON from Neo4j.
    2. Discovers neighbor dependencies (linked resources).
    3. Detects shared/managed policies.
    4. Calls the Remediation Agent to generate Terraform HCL.
    5. Saves each patch as a .tf file in artifacts/remediation/.
    """
    approved = state.get("approved_for_remediation", [])

    if not approved:
        audit_entry = {
            "timestamp": _ts(), "node": "remediate",
            "action": "No approved findings found. Skipping remediation.",
        }
        return {
            "remediation_plan": "No remediation required (no approved findings)",
            "current_phase": "remediate_done",
            "audit_log": [audit_entry],
        }

    from acsrf.agents.remediation.agent import run_remediation_agent
    from acsrf.llm.backend import get_llm_backend

    llm = get_llm_backend()
    driver = _neo4j_driver()

    # Ensure output directory exists
    remediation_dir = Path("artifacts") / "remediation"
    remediation_dir.mkdir(parents=True, exist_ok=True)

    patches = []
    audit_entries = []

    for idx, finding in enumerate(approved):
        finding_id = finding.get("id", f"F-{idx + 1:03d}")
        attack_chain = finding.get("attack_chain", [])
        business_context = finding.get("business_context", "No context provided.")

        # --- Stage A: Policy Document Hydration ---
        policy_documents = []
        policy_arn = "unknown"
        entity_arn = "unknown"
        is_shared_policy = False
        is_managed_policy = False

        with driver.session() as session:
            # Find IAMPolicy nodes in the attack chain by matching names/ARNs
            for node_name in attack_chain:
                # Try to find policies connected to entities in the chain
                res = session.run(
                    "MATCH (p:IAMPolicy) "
                    "WHERE p.policyName CONTAINS $name OR p.arn CONTAINS $name "
                    "RETURN p.arn AS arn, p.policyName AS name, p.document AS doc",
                    name=str(node_name),
                )
                for record in res:
                    doc = record["doc"]
                    arn = record["arn"] or "unknown"
                    if doc:
                        try:
                            parsed = json.loads(doc) if isinstance(doc, str) else doc
                        except (json.JSONDecodeError, TypeError):
                            parsed = {"raw": str(doc)}
                        policy_documents.append({
                            "arn": arn,
                            "name": record["name"],
                            "document": parsed,
                        })
                        policy_arn = arn
                        is_managed_policy = arn.startswith("arn:aws:iam::aws:policy/")

            # Find the entity (Role/User) in the attack chain
            for node_name in attack_chain:
                res = session.run(
                    "MATCH (e) WHERE (e:IAMRole OR e:IAMUser) "
                    "AND (e.roleName CONTAINS $name OR e.userName CONTAINS $name OR e.arn CONTAINS $name) "
                    "RETURN e.arn AS arn LIMIT 1",
                    name=str(node_name),
                )
                record = res.single()
                if record:
                    entity_arn = record["arn"] or "unknown"
                    break

            # --- Shared Policy Detection ---
            if policy_arn != "unknown":
                res = session.run(
                    "MATCH (e)-[:HAS_POLICY]->(p:IAMPolicy {arn: $arn}) "
                    "RETURN count(e) AS attachment_count",
                    arn=policy_arn,
                )
                record = res.single()
                if record and record["attachment_count"] > 1:
                    is_shared_policy = True

            # --- Stage B: Neighbor Dependency Discovery ---
            neighbor_dependencies = []
            if entity_arn != "unknown":
                res = session.run(
                    "MATCH (e {arn: $arn})-[r]->(neighbor) "
                    "WHERE NOT neighbor:Account "
                    "RETURN labels(neighbor)[0] AS label, "
                    "coalesce(neighbor.bucketName, neighbor.name, neighbor.arn, "
                    "neighbor.roleName, neighbor.userName, neighbor.policyName) AS name, "
                    "type(r) AS rel_type",
                    arn=entity_arn,
                )
                for record in res:
                    dep = f"[{record['label']}] {record['name']} (via {record['rel_type']})"
                    neighbor_dependencies.append(dep)

        # --- Stage C: Category-Specific Context Enrichment ---
        # IAM context (Stage A/B) is the baseline for ALL categories.
        # Stage C layers additional resource data on top for non-IAM findings.
        category = finding.get("category", "").lower()
        resource_context = {}

        with driver.session() as session:
            if category in ("internet_exposure", "lateral_movement"):
                # Hydrate SecurityGroup details + ingress rules from attack chain.
                # SG nodes store groupId, groupName, description, vpcId.
                # Ingress rules are on (:Internet)-[:CAN_REACH {fromPort, toPort, proto}]->(:SecurityGroup) edges.
                sg_details = []
                for node_name in attack_chain:
                    res = session.run(
                        "MATCH (sg:SecurityGroup) "
                        "WHERE sg.groupId CONTAINS $name OR sg.groupName CONTAINS $name "
                        "OPTIONAL MATCH (inet:Internet)-[r:CAN_REACH]->(sg) "
                        "RETURN sg.groupId AS id, sg.groupName AS name, "
                        "sg.description AS description, sg.vpcId AS vpc, "
                        "collect({cidr: inet.cidr, fromPort: r.fromPort, "
                        "toPort: r.toPort, proto: r.proto}) AS ingress_rules "
                        "LIMIT 5",
                        name=str(node_name),
                    )
                    for record in res:
                        # Filter out null entries from OPTIONAL MATCH
                        ingress = [
                            rule for rule in (record["ingress_rules"] or [])
                            if rule.get("cidr") is not None
                        ]
                        sg_details.append({
                            "id": record["id"],
                            "name": record["name"],
                            "description": record["description"],
                            "vpc_id": record["vpc"],
                            "ingress_rules": ingress,
                        })
                if sg_details:
                    resource_context["security_groups"] = sg_details

                # Hydrate EC2 instance details from attack chain.
                # EC2 nodes store instanceId, name, publicIp, criticality, ssmEnabled.
                ec2_details = []
                for node_name in attack_chain:
                    res = session.run(
                        "MATCH (ec2:EC2Instance) "
                        "WHERE ec2.instanceId CONTAINS $name OR ec2.name CONTAINS $name "
                        "OPTIONAL MATCH (ec2)-[:ASSUMES_ROLE]->(role:IAMRole) "
                        "OPTIONAL MATCH (sg:SecurityGroup)-[:ATTACHED_TO]->(ec2) "
                        "RETURN ec2.instanceId AS id, ec2.name AS name, "
                        "ec2.publicIp AS publicIp, ec2.criticality AS criticality, "
                        "ec2.ssmEnabled AS ssmEnabled, "
                        "role.arn AS profileRoleArn, role.roleName AS profileRoleName, "
                        "collect(DISTINCT sg.groupId) AS securityGroups LIMIT 5",
                        name=str(node_name),
                    )
                    for record in res:
                        ec2_details.append({
                            "instance_id": record["id"],
                            "name": record["name"],
                            "public_ip": record["publicIp"],
                            "criticality": record["criticality"],
                            "ssm_enabled": record["ssmEnabled"],
                            "profile_role_arn": record["profileRoleArn"],
                            "profile_role_name": record["profileRoleName"],
                            "security_groups": record["securityGroups"],
                        })
                if ec2_details:
                    resource_context["ec2_instances"] = ec2_details

            if category == "internet_exposure":
                # Hydrate S3 bucket details from attack chain.
                # S3 nodes store bucketName, arn, region, isPublic, publicRead,
                # publicWrite, blockPublicAcls, blockPublicPolicy, etc.
                s3_details = []
                for node_name in attack_chain:
                    res = session.run(
                        "MATCH (b:S3Bucket) "
                        "WHERE b.bucketName CONTAINS $name OR b.arn CONTAINS $name "
                        "RETURN b.arn AS arn, b.bucketName AS name, "
                        "b.isPublic AS isPublic, b.publicRead AS publicRead, "
                        "b.publicWrite AS publicWrite, "
                        "b.blockPublicAcls AS blockPublicAcls, "
                        "b.blockPublicPolicy AS blockPublicPolicy, "
                        "b.ignorePublicAcls AS ignorePublicAcls, "
                        "b.restrictPublicBuckets AS restrictPublicBuckets, "
                        "b.blockPublicAccessJson AS blockPublicAccessJson, "
                        "b.encryptionEnabled AS encryptionEnabled, "
                        "b.versioningEnabled AS versioningEnabled LIMIT 5",
                        name=str(node_name),
                    )
                    for record in res:
                        s3_details.append({
                            "arn": record["arn"],
                            "name": record["name"],
                            "is_public": record["isPublic"],
                            "public_read": record["publicRead"],
                            "public_write": record["publicWrite"],
                            "block_public_acls": record["blockPublicAcls"],
                            "block_public_policy": record["blockPublicPolicy"],
                            "ignore_public_acls": record["ignorePublicAcls"],
                            "restrict_public_buckets": record["restrictPublicBuckets"],
                            "encryption_enabled": record["encryptionEnabled"],
                            "versioning_enabled": record["versioningEnabled"],
                        })
                if s3_details:
                    resource_context["s3_buckets"] = s3_details

        # --- Call the Remediation Agent ---
        try:
            patch = run_remediation_agent(
                finding=finding,
                policy_documents=policy_documents,
                neighbor_dependencies=neighbor_dependencies,
                is_shared_policy=is_shared_policy,
                is_managed_policy=is_managed_policy,
                policy_arn=policy_arn,
                entity_arn=entity_arn,
                llm=llm,
                category=category,
                resource_context=resource_context,
            )
        except Exception as exc:
            patch = {
                "executive_summary": f"Remediation Agent failed: {exc}",
                "terraform_hcl": f"# ERROR: Agent failed for {finding_id}\n# {exc}",
                "target_resource": policy_arn,
                "risk_reduction": "Manual remediation required.",
            }

        # --- Save .tf artifact ---
        tf_filename = f"finding_{finding_id.replace('-', '_').lower()}_remediation.tf"
        tf_path = remediation_dir / tf_filename
        header = (
            f"# ============================================================\n"
            f"# ACSRF Remediation Patch — {finding_id}\n"
            f"# Finding: {finding.get('title', 'N/A')}\n"
            f"# Target:  {patch.get('target_resource', 'N/A')}\n"
            f"# Summary: {patch.get('executive_summary', 'N/A')}\n"
            f"# Generated: {_ts()}\n"
            f"# ============================================================\n\n"
        )
        tf_path.write_text(header + patch.get("terraform_hcl", ""), encoding="utf-8")

        patch["file_path"] = str(tf_path)
        patch["finding_id"] = finding_id
        patches.append(patch)

        audit_entries.append({
            "timestamp": _ts(), "node": "remediate",
            "action": f"Generated patch for {finding_id}",
            "output_summary": (
                f"Category: {category or 'unknown'} | "
                f"Summary: {patch.get('executive_summary', 'N/A')} | "
                f"Saved to: {tf_path} | "
                f"Shared: {is_shared_policy} | Managed: {is_managed_policy} | "
                f"Resource context: {list(resource_context.keys()) or 'IAM-only'}"
            ),
        })

    driver.close()

    # --- Print Final Report ---
    print("\n" + "=" * 60)
    print("  ACSRF REMEDIATION REPORT")
    print("=" * 60)
    for p in patches:
        print(f"\n  [{p['finding_id']}] {p.get('executive_summary', 'N/A')}")
        print(f"  Target:    {p.get('target_resource', 'N/A')}")
        print(f"  Risk Fix:  {p.get('risk_reduction', 'N/A')}")
        print(f"  Saved to:  {p.get('file_path', 'N/A')}")
        print("-" * 60)
    print(f"\n  Total patches: {len(patches)}")
    print(f"  Output dir:    {remediation_dir.resolve()}")
    print("=" * 60 + "\n")

    return {
        "remediation_plan": json.dumps(patches, indent=2, default=str),
        "current_phase": "remediate_done",
        "audit_log": audit_entries,
    }
