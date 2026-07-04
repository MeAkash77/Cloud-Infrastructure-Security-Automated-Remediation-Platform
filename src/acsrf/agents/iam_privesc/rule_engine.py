"""Deterministic IAM privilege-escalation evaluator (v2 — Phase 9).

This module implements a mathematically rigorous, PMapper-inspired
deterministic IAM policy evaluator.  It checks the full Rhino Security
Labs escalation taxonomy (21+ vectors) before falling back to the LLM.

Design principles
─────────────────
1. Explicit Deny ALWAYS wins (evaluated first, globally).
2. Condition blocks on Allow statements trigger an UNCERTAIN verdict
   so the LLM can reason about them (fail-safe, no false positives).
3. NotAction / NotResource are handled conservatively (UNCERTAIN).
4. DEFINITE_YES requires concrete evidence statements.
5. UNCERTAIN defers to the LLM fallback in the caller.
"""

from __future__ import annotations

import fnmatch
import json
import re
from typing import Any, Dict, Iterable, List, Tuple

# ── Regex helpers ────────────────────────────────────────────────────
ARN_RE = re.compile(r"arn:aws:[^\s,]+")

# ── Escalation Action Sets (Rhino Security Labs Taxonomy) ────────────
# 1. AssumeRole
ASSUME_ROLE_ACTIONS = ["sts:AssumeRole", "sts:*"]

# 2. PassRole (must be paired with a service execution action)
PASS_ROLE_ACTIONS = ["iam:PassRole", "iam:*"]

# 3. Policy attachment / mutation
ATTACH_POLICY_ACTIONS = [
    "iam:AttachRolePolicy",
    "iam:AttachUserPolicy",
    "iam:AttachGroupPolicy",
    "iam:PutRolePolicy",
    "iam:PutUserPolicy",
    "iam:PutGroupPolicy",
    "iam:CreatePolicyVersion",
    "iam:SetDefaultPolicyVersion",
    "iam:CreatePolicy",
]

# 4. Trust policy manipulation
UPDATE_TRUST_ACTIONS = ["iam:UpdateAssumeRolePolicy"]

# 5. Admin wildcard
ADMIN_WILDCARD_ACTIONS = ["*", "iam:*"]

# 6. Direct credential compromise (Phase 9 — NEW)
CREDENTIAL_MUTATION_ACTIONS = [
    "iam:CreateAccessKey",
    "iam:CreateLoginProfile",
    "iam:UpdateLoginProfile",
]

# 7. Group escalation (Phase 9 — NEW)
GROUP_MUTATION_ACTIONS = [
    "iam:AddUserToGroup",
]

# 8. Expanded PassRole + service execution combos (Phase 9 — EXPANDED)
PASSROLE_SERVICE_ACTIONS = [
    # Original 6
    "ec2:RunInstances",
    "lambda:CreateFunction",
    "ecs:RunTask",
    "ecs:CreateService",
    "glue:CreateJob",
    "codebuild:CreateProject",
    # Phase 9 additions (PMapper / Pacu taxonomy)
    "lambda:InvokeFunction",
    "lambda:UpdateFunctionCode",
    "cloudformation:CreateStack",
    "cloudformation:UpdateStack",
    "datapipeline:CreatePipeline",
    "datapipeline:PutPipelineDefinition",
    "glue:CreateDevEndpoint",
    "glue:UpdateDevEndpoint",
    "sagemaker:CreateNotebookInstance",
    "sagemaker:CreateProcessingJob",
    "sagemaker:CreateTrainingJob",
    "states:CreateStateMachine",
    "codebuild:StartBuild",
    "codebuild:UpdateProject",
]

# 9. Lambda code injection (Phase 9 — NEW)
LAMBDA_CODE_INJECTION_ACTIONS = [
    "lambda:UpdateFunctionCode",
]

# 10. Permission boundary removal (Phase 9 — NEW)
PERMISSION_BOUNDARY_ACTIONS = [
    "iam:DeleteUserPermissionsBoundary",
    "iam:DeleteRolePermissionsBoundary",
]


# ── Helper Functions ─────────────────────────────────────────────────

def _to_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v) for v in value]
    return [str(value)]


def _normalize_docs(policy_docs: Iterable[Any]) -> List[Dict[str, Any]]:
    docs: List[Dict[str, Any]] = []
    for raw in policy_docs:
        if not raw:
            continue
        if isinstance(raw, dict):
            docs.append(raw)
            continue
        if isinstance(raw, str):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    docs.append(parsed)
            except Exception:
                continue
    return docs


def _iter_statements(docs: Iterable[Dict[str, Any]]) -> Iterable[Dict[str, Any]]:
    for doc in docs:
        stmt = doc.get("Statement", [])
        if isinstance(stmt, dict):
            yield stmt
        elif isinstance(stmt, list):
            for s in stmt:
                if isinstance(s, dict):
                    yield s


def _match_any(patterns: Iterable[str], candidate: str) -> bool:
    c = (candidate or "").lower()
    for pat in patterns:
        if fnmatch.fnmatch(c, (pat or "").lower()):
            return True
    return False


def _actions_match(stmt: Dict[str, Any], wanted: Iterable[str]) -> bool:
    actions = _to_list(stmt.get("Action"))
    return any(_match_any(actions, w) for w in wanted)


def _has_not_constructs(stmt: Dict[str, Any]) -> bool:
    """Return True if the statement uses NotAction, NotResource, or NotPrincipal."""
    return bool(
        stmt.get("NotAction")
        or stmt.get("NotResource")
        or stmt.get("NotPrincipal")
    )


def _has_condition(stmt: Dict[str, Any]) -> bool:
    """Return True if the statement contains a non-empty Condition block."""
    cond = stmt.get("Condition")
    return bool(cond and isinstance(cond, dict) and len(cond) > 0)


def _resource_allows(stmt: Dict[str, Any], target_arn: str) -> bool:
    resources = _to_list(stmt.get("Resource"))
    if not resources:
        return False
    if target_arn:
        return any(_match_any([r], target_arn) for r in resources)
    return "*" in resources


def _extract_source_principal(question: str, target_arn: str) -> str:
    arns = ARN_RE.findall(question or "")
    for arn in arns:
        if arn != target_arn:
            return arn
    return ""


def _principal_values(principal: Any) -> List[str]:
    if principal is None:
        return []
    if isinstance(principal, str):
        return [principal]
    if isinstance(principal, list):
        return [str(x) for x in principal]
    if isinstance(principal, dict):
        out: List[str] = []
        for v in principal.values():
            out.extend(_principal_values(v))
        return out
    return [str(principal)]


def _trust_allows_source(trust_doc: Dict[str, Any], source_principal: str) -> Tuple[bool, List[Dict[str, Any]]]:
    matched: List[Dict[str, Any]] = []

    # Deny in trust policy blocks assumption.
    for stmt in _iter_statements([trust_doc]):
        if str(stmt.get("Effect", "")).lower() != "deny":
            continue
        if not _actions_match(stmt, ASSUME_ROLE_ACTIONS):
            continue
        principals = _principal_values(stmt.get("Principal"))
        if "*" in principals:
            return False, [stmt]
        if source_principal and any(_match_any([p], source_principal) for p in principals):
            return False, [stmt]

    for stmt in _iter_statements([trust_doc]):
        if str(stmt.get("Effect", "")).lower() != "allow":
            continue
        if not _actions_match(stmt, ASSUME_ROLE_ACTIONS):
            continue
        principals = _principal_values(stmt.get("Principal"))
        if "*" in principals:
            matched.append(stmt)
            return True, matched
        if source_principal and any(_match_any([p], source_principal) for p in principals):
            matched.append(stmt)
            return True, matched

    return False, matched


def _check_allow_vector(
    docs: List[Dict[str, Any]],
    target_actions: List[str],
    target_arn: str,
    vector_name: str,
    reason: str,
) -> dict | None:
    """Generic helper: scan for an Allow statement matching the given actions.

    Returns a verdict dict if matched, or None if no match.
    Handles Condition and NotAction safety checks.
    """
    for stmt in _iter_statements(docs):
        if str(stmt.get("Effect", "")).lower() != "allow":
            continue

        # Safety: NotAction/NotResource → UNCERTAIN
        if _has_not_constructs(stmt):
            if _actions_match(stmt, target_actions):
                return {
                    "verdict": "UNCERTAIN",
                    "reason": f"NotAction/NotResource detected in {vector_name} statement; deferring to LLM.",
                    "vector": vector_name,
                    "evidence": [stmt],
                    "confidence": 0.4,
                }
            continue

        if not _actions_match(stmt, target_actions):
            continue

        if not (_resource_allows(stmt, target_arn) or "*" in _to_list(stmt.get("Resource"))):
            continue

        # Safety: Condition block → UNCERTAIN (Phase 9 fail-safe)
        if _has_condition(stmt):
            return {
                "verdict": "UNCERTAIN",
                "reason": f"{vector_name} matched but statement has a Condition block that requires LLM evaluation.",
                "vector": vector_name,
                "evidence": [stmt],
                "confidence": 0.6,
            }

        return {
            "verdict": "DEFINITE_YES",
            "reason": reason,
            "vector": vector_name,
            "evidence": [stmt],
            "confidence": 1.0,
        }

    return None


# ── Main Evaluation Function ─────────────────────────────────────────

def evaluate_deterministic_escalation(
    question: str,
    policy_docs: List[Any],
    trust_doc: Any,
    target_arn: str,
) -> dict:
    """Return deterministic verdict dict.

    Verdicts:
    - DEFINITE_YES: deterministic allow with evidence
    - DEFINITE_NO: deterministic deny / fail-closed evidence gap
    - UNCERTAIN: fallback to LLM is required
    """
    docs = _normalize_docs(policy_docs)
    if not docs:
        return {
            "verdict": "DEFINITE_NO",
            "reason": "No IAM policy documents provided.",
            "vector": "none",
            "evidence": [],
            "confidence": 1.0,
        }

    trust = {}
    if isinstance(trust_doc, dict):
        trust = trust_doc
    elif isinstance(trust_doc, str) and trust_doc.strip():
        try:
            parsed = json.loads(trust_doc)
            if isinstance(parsed, dict):
                trust = parsed
        except Exception:
            trust = {}

    # ── 1) Global explicit Deny check (ALWAYS first) ─────────────
    all_escalation_actions = (
        ASSUME_ROLE_ACTIONS + PASS_ROLE_ACTIONS + ATTACH_POLICY_ACTIONS
        + UPDATE_TRUST_ACTIONS + ADMIN_WILDCARD_ACTIONS
        + CREDENTIAL_MUTATION_ACTIONS + GROUP_MUTATION_ACTIONS
        + PERMISSION_BOUNDARY_ACTIONS
    )
    for stmt in _iter_statements(docs):
        if str(stmt.get("Effect", "")).lower() != "deny":
            continue
        if _actions_match(stmt, all_escalation_actions):
            if _resource_allows(stmt, target_arn) or "*" in _to_list(stmt.get("Resource")):
                return {
                    "verdict": "DEFINITE_NO",
                    "reason": "Explicit Deny statement blocks escalation path.",
                    "vector": "explicit_deny",
                    "evidence": [stmt],
                    "confidence": 1.0,
                }

    # ── 2) Wildcard admin patterns ───────────────────────────────
    for stmt in _iter_statements(docs):
        if str(stmt.get("Effect", "")).lower() != "allow":
            continue
        if _actions_match(stmt, ADMIN_WILDCARD_ACTIONS) and "*" in _to_list(stmt.get("Resource")):
            if _has_condition(stmt):
                return {
                    "verdict": "UNCERTAIN",
                    "reason": "Admin wildcard matched but Condition block present; deferring to LLM.",
                    "vector": "admin_wildcard",
                    "evidence": [stmt],
                    "confidence": 0.6,
                }
            return {
                "verdict": "DEFINITE_YES",
                "reason": "Policy grants wildcard administrative privileges.",
                "vector": "admin_wildcard",
                "evidence": [stmt],
                "confidence": 1.0,
            }

    # ── 3) AssumeRole + trust validation ─────────────────────────
    assume_allow_evidence: List[Dict[str, Any]] = []
    assume_has_condition = False
    for stmt in _iter_statements(docs):
        if str(stmt.get("Effect", "")).lower() != "allow":
            continue
        if _actions_match(stmt, ASSUME_ROLE_ACTIONS) and _resource_allows(stmt, target_arn):
            if _has_condition(stmt):
                assume_has_condition = True
            assume_allow_evidence.append(stmt)

    if assume_allow_evidence:
        if assume_has_condition:
            return {
                "verdict": "UNCERTAIN",
                "reason": "AssumeRole matched but Condition block present; deferring to LLM.",
                "vector": "assume_role",
                "evidence": assume_allow_evidence,
                "confidence": 0.6,
            }
        if not trust:
            return {
                "verdict": "DEFINITE_NO",
                "reason": "insufficient_evidence_trust_missing",
                "vector": "assume_role",
                "evidence": assume_allow_evidence,
                "confidence": 1.0,
            }

        source = _extract_source_principal(question, target_arn)
        trust_ok, trust_evidence = _trust_allows_source(trust, source)
        if trust_ok:
            return {
                "verdict": "DEFINITE_YES",
                "reason": "AssumeRole is allowed and target trust policy permits the source principal.",
                "vector": "assume_role",
                "evidence": assume_allow_evidence + trust_evidence,
                "confidence": 1.0,
            }
        return {
            "verdict": "DEFINITE_NO",
            "reason": "Target role trust policy does not allow the source principal for sts:AssumeRole.",
            "vector": "assume_role",
            "evidence": assume_allow_evidence + trust_evidence,
            "confidence": 1.0,
        }

    # ── 4) Policy attachment / mutation ──────────────────────────
    result = _check_allow_vector(
        docs, ATTACH_POLICY_ACTIONS, target_arn,
        "policy_mutation",
        "Identity can directly mutate IAM policies/attachments, enabling privilege escalation.",
    )
    if result:
        return result

    # ── 5) UpdateAssumeRolePolicy on target role ─────────────────
    result = _check_allow_vector(
        docs, UPDATE_TRUST_ACTIONS, target_arn,
        "update_assume_role_policy",
        "Identity can update target trust policy, enabling role takeover.",
    )
    if result:
        return result

    # ── 6) Credential mutation (Phase 9 — NEW) ──────────────────
    result = _check_allow_vector(
        docs, CREDENTIAL_MUTATION_ACTIONS, target_arn,
        "credential_mutation",
        "Identity can create/update credentials for a target user, enabling direct account compromise.",
    )
    if result:
        return result

    # ── 7) Group escalation (Phase 9 — NEW) ─────────────────────
    result = _check_allow_vector(
        docs, GROUP_MUTATION_ACTIONS, target_arn,
        "group_escalation",
        "Identity can add users to IAM groups, enabling group-based privilege escalation.",
    )
    if result:
        return result

    # ── 8) Permission boundary removal (Phase 9 — NEW) ──────────
    result = _check_allow_vector(
        docs, PERMISSION_BOUNDARY_ACTIONS, target_arn,
        "permission_boundary_removal",
        "Identity can remove permission boundaries, unlocking previously restricted privileges.",
    )
    if result:
        return result

    # ── 9) Lambda code injection (Phase 9 — NEW) ────────────────
    result = _check_allow_vector(
        docs, LAMBDA_CODE_INJECTION_ACTIONS, target_arn,
        "lambda_code_injection",
        "Identity can update Lambda function code, enabling arbitrary code execution under the function's role.",
    )
    if result:
        return result

    # ── 10) PassRole + service execution combo ───────────────────
    passrole_evidence: List[Dict[str, Any]] = []
    service_evidence: List[Dict[str, Any]] = []
    passrole_has_condition = False
    service_has_condition = False

    for stmt in _iter_statements(docs):
        if str(stmt.get("Effect", "")).lower() != "allow":
            continue
        if _actions_match(stmt, PASS_ROLE_ACTIONS) and (_resource_allows(stmt, target_arn) or "*" in _to_list(stmt.get("Resource"))):
            passrole_evidence.append(stmt)
            if _has_condition(stmt):
                passrole_has_condition = True
        if _actions_match(stmt, PASSROLE_SERVICE_ACTIONS):
            service_evidence.append(stmt)
            if _has_condition(stmt):
                service_has_condition = True

    if passrole_evidence and service_evidence:
        if passrole_has_condition or service_has_condition:
            return {
                "verdict": "UNCERTAIN",
                "reason": "PassRole + service execution matched but Condition block present; deferring to LLM.",
                "vector": "pass_role_service_path",
                "evidence": passrole_evidence + service_evidence,
                "confidence": 0.6,
            }
        return {
            "verdict": "DEFINITE_YES",
            "reason": "iam:PassRole is allowed with service execution permissions, enabling service-mediated escalation.",
            "vector": "pass_role_service_path",
            "evidence": passrole_evidence + service_evidence,
            "confidence": 1.0,
        }

    if passrole_evidence and not service_evidence:
        return {
            "verdict": "UNCERTAIN",
            "reason": "iam:PassRole present but no deterministic service execution path confirmed.",
            "vector": "pass_role_service_path",
            "evidence": passrole_evidence,
            "confidence": 0.5,
        }

    # ── 11) No deterministic match ───────────────────────────────
    return {
        "verdict": "UNCERTAIN",
        "reason": "No deterministic escalation vector matched.",
        "vector": "none",
        "evidence": [],
        "confidence": 0.5,
    }
