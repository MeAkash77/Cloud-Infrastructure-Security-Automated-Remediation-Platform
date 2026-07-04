"""Remediation Agent — generates Terraform HCL patches for approved findings.

This agent processes ONE finding at a time via a single-shot LLM call.
It receives hydrated policy documents, neighbor dependencies, and the
human's business context to generate a precise, safe Terraform fix.

Category-aware: selects the correct system prompt based on the finding's
category (IAM, network, S3) so the LLM receives relevant remediation rules.
"""
from __future__ import annotations

import json
import re

from acsrf.agents.remediation.prompts import (
    SYSTEM_PROMPT_IAM,
    SYSTEM_PROMPT_NETWORK,
    SYSTEM_PROMPT_S3,
    USER_PROMPT_TEMPLATE,
)
from acsrf.llm.extraction import extract_json


def _select_system_prompt(category: str, resource_context: dict) -> str:
    """Pick the right system prompt based on finding category.

    For ``internet_exposure`` we further distinguish between SG-based
    findings (use NETWORK prompt) and S3-based findings (use S3 prompt)
    by inspecting which keys are populated in resource_context.
    """
    cat = (category or "").lower()

    if cat == "internet_exposure":
        # S3 findings will have bucket data; SG findings will have sg data
        has_s3 = bool(resource_context.get("s3_buckets"))
        return SYSTEM_PROMPT_S3 if has_s3 else SYSTEM_PROMPT_NETWORK

    if cat == "lateral_movement":
        return SYSTEM_PROMPT_NETWORK

    # privilege_escalation, misconfiguration, and any unknown category
    return SYSTEM_PROMPT_IAM


def run_remediation_agent(
    finding: dict,
    policy_documents: list[dict],
    neighbor_dependencies: list[str],
    is_shared_policy: bool,
    is_managed_policy: bool,
    policy_arn: str,
    entity_arn: str,
    llm,
    *,
    category: str = "",
    resource_context: dict | None = None,
) -> dict:
    """Generate a Terraform remediation patch for a single finding.

    Parameters
    ----------
    finding : dict
        The approved finding dict (title, description, attack_chain, etc.).
    policy_documents : list[dict]
        The raw IAM policy JSON documents fetched from Neo4j.
    neighbor_dependencies : list[str]
        Names/ARNs of resources the entity legitimately connects to.
    is_shared_policy : bool
        Whether the policy is attached to more than one entity.
    is_managed_policy : bool
        Whether the policy is an AWS Managed policy.
    policy_arn : str
        The ARN of the policy being remediated.
    entity_arn : str
        The ARN of the entity (User/Role) attached to the policy.
    llm : LLMBackend
        The configured LLM backend instance.
    category : str
        Finding category (internet_exposure, privilege_escalation, etc.).
    resource_context : dict | None
        Category-specific resource data (SG rules, S3 policies, EC2 metadata).

    Returns
    -------
    dict
        A dict with keys: executive_summary, terraform_hcl,
        target_resource, risk_reduction.
    """
    if resource_context is None:
        resource_context = {}

    business_context = finding.get("business_context", "No business context provided.")

    # Format resource_context for the prompt
    if resource_context:
        resource_context_str = json.dumps(resource_context, indent=2, default=str)
    else:
        resource_context_str = "No additional resource context available."

    prompt = USER_PROMPT_TEMPLATE.format(
        finding_json=json.dumps(finding, indent=2, default=str),
        business_context=business_context,
        policy_documents=json.dumps(policy_documents, indent=2, default=str),
        neighbor_dependencies=json.dumps(neighbor_dependencies, indent=2, default=str),
        is_shared_policy=str(is_shared_policy),
        is_managed_policy=str(is_managed_policy),
        policy_arn=policy_arn,
        entity_arn=entity_arn,
        resource_context=resource_context_str,
    )

    system_prompt = _select_system_prompt(category, resource_context)

    raw = llm.generate(
        prompt=prompt,
        system=system_prompt,
        temperature=0.2,
    )

    # Helper to extract XML tags
    def _extract_tag(text: str, tag: str) -> str:
        match = re.search(rf"<{tag}>(.*?)</{tag}>", text, re.IGNORECASE | re.DOTALL)
        return match.group(1).strip() if match else ""

    patch = {
        "executive_summary": _extract_tag(raw, "executive_summary"),
        "terraform_hcl": _extract_tag(raw, "terraform_hcl"),
        "target_resource": _extract_tag(raw, "target_resource"),
        "risk_reduction": _extract_tag(raw, "risk_reduction"),
    }

    # If the XML tags weren't found, fall back to JSON extraction just in case
    # the LLM ignored the prompt and generated JSON anyway.
    if not patch["terraform_hcl"]:
        try:
            patch = extract_json(raw)
        except Exception:
            # Use most relevant identifier for the target resource
            target = policy_arn
            if target == "unknown" and resource_context:
                # Try to find a more relevant target from resource context
                for key in ("s3_buckets", "security_groups", "ec2_instances"):
                    items = resource_context.get(key, [])
                    if items and isinstance(items[0], dict):
                        target = items[0].get("arn") or items[0].get("id") or target
                        break
            patch = {
                "executive_summary": "LLM output could not be parsed as XML or JSON.",
                "terraform_hcl": raw.strip(),
                "target_resource": target,
                "risk_reduction": "Manual review required.",
            }

    return patch
