"""Helpers for building grounded explanation context for HITL findings."""
from __future__ import annotations

import json
import re
from typing import Any


_PATH_SPLIT_RE = re.compile(r"\s*(?:\u2192|->)\s*")


def normalize_attack_chain(chain: Any) -> list[str]:
    """Return the finding attack chain as a flat list of readable strings."""
    if chain is None:
        return []
    if isinstance(chain, str):
        return [chain]
    if isinstance(chain, list):
        return [str(item) for item in chain if str(item).strip()]
    return [str(chain)]


def collect_attack_chain_terms(chain: Any) -> list[str]:
    """Extract searchable entity terms from attack-chain strings."""
    terms: list[str] = []
    seen: set[str] = set()

    for raw_item in normalize_attack_chain(chain):
        for part in _PATH_SPLIT_RE.split(raw_item):
            token = part.strip()
            if not token:
                continue

            # Graph scan path samples look like "IAMRole:AdminRole".
            if ":" in token and not token.startswith("arn:"):
                token = token.split(":", 1)[1].strip()

            lowered = token.lower()
            if lowered not in seen:
                seen.add(lowered)
                terms.append(token)

    return terms


def summarize_statement_permissions(statements: list[dict[str, Any]] | None) -> list[dict[str, list[str]]]:
    """Extract compact action/resource summaries from IAM statements."""
    summaries: list[dict[str, list[str]]] = []
    seen: set[tuple[tuple[str, ...], tuple[str, ...]]] = set()

    for stmt in statements or []:
        if not isinstance(stmt, dict):
            continue

        effect = str(stmt.get("Effect", "")).lower()
        if effect and effect != "allow":
            continue

        actions = stmt.get("Action", [])
        resources = stmt.get("Resource", [])

        if not isinstance(actions, list):
            actions = [actions] if actions else []
        if not isinstance(resources, list):
            resources = [resources] if resources else []

        action_list = [str(a) for a in actions if str(a).strip()][:8]
        resource_list = [str(r) for r in resources if str(r).strip()][:8]
        if not action_list and not resource_list:
            continue

        key = (tuple(action_list), tuple(resource_list))
        if key in seen:
            continue
        seen.add(key)
        summaries.append({
            "actions": action_list,
            "resources": resource_list,
        })

    return summaries


def _extract_policy_permission_summary(document: Any) -> list[dict[str, list[str]]]:
    if not document:
        return []

    if isinstance(document, str):
        try:
            document = json.loads(document)
        except json.JSONDecodeError:
            return []

    if not isinstance(document, dict):
        return []

    statements = document.get("Statement", [])
    if isinstance(statements, dict):
        statements = [statements]
    if not isinstance(statements, list):
        return []

    return summarize_statement_permissions(statements)


def _resolve_entities_from_graph(driver: Any, terms: list[str]) -> list[dict[str, Any]]:
    if driver is None or not terms:
        return []

    entities: list[dict[str, Any]] = []
    seen_arns: set[str] = set()

    with driver.session() as session:
        for term in terms[:10]:
            records = session.run(
                """
                MATCH (n)
                WHERE any(value IN [
                    coalesce(n.arn, ""),
                    coalesce(n.roleName, ""),
                    coalesce(n.userName, ""),
                    coalesce(n.policyName, ""),
                    coalesce(n.instanceId, ""),
                    coalesce(n.groupId, ""),
                    coalesce(n.bucketName, ""),
                    coalesce(n.name, ""),
                    coalesce(n.cidr, "")
                ] WHERE toLower(value) CONTAINS toLower($term))
                RETURN labels(n)[0] AS label,
                       coalesce(n.roleName, n.userName, n.policyName, n.instanceId, n.groupId, n.bucketName, n.name, n.cidr, n.arn) AS display_name,
                       n.arn AS arn
                LIMIT 5
                """,
                term=term,
            )

            for record in records:
                arn = record.get("arn")
                dedupe_key = arn or f"{record.get('label')}::{record.get('display_name')}"
                if dedupe_key in seen_arns:
                    continue
                seen_arns.add(dedupe_key)

                entity = {
                    "label": record.get("label"),
                    "display_name": record.get("display_name"),
                    "arn": arn,
                    "policies": [],
                }

                if record.get("label") in {"IAMRole", "IAMUser"} and arn:
                    policy_records = session.run(
                        """
                        MATCH (e {arn: $arn})-[:HAS_POLICY]->(p:IAMPolicy)
                        RETURN p.policyName AS policy_name, p.arn AS policy_arn, p.document AS document
                        """,
                        arn=arn,
                    )
                    for policy in policy_records:
                        entity["policies"].append({
                            "policy_name": policy.get("policy_name"),
                            "policy_arn": policy.get("policy_arn"),
                            "allowed_permissions": _extract_policy_permission_summary(policy.get("document")),
                        })

                entities.append(entity)

    return entities


def build_explanation_context(finding: dict[str, Any], driver: Any | None = None) -> dict[str, Any]:
    """Build grounded context so the explainer can cite concrete evidence."""
    attack_chain = normalize_attack_chain(finding.get("attack_chain"))
    terms = collect_attack_chain_terms(attack_chain)

    return {
        "attack_chain": attack_chain,
        "entity_terms": terms,
        "resolved_entities": _resolve_entities_from_graph(driver, terms),
        "iam_analysis": {
            "verified": finding.get("iam_verified"),
            "verification_text": finding.get("iam_verification"),
            "vector": finding.get("iam_vector"),
            "relevant_permissions": summarize_statement_permissions(
                finding.get("iam_relevant_statements")
            ),
        },
        "representative_paths": finding.get("representative_paths", []),
        "representative_rows": finding.get("representative_rows", []),
    }
