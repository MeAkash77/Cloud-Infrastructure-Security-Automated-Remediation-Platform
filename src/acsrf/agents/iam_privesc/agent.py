import json
import re
import time



from acsrf.llm.backend import LLMBackend
from acsrf.agents.iam_privesc.prompts import SYSTEM_PROMPT, USER_PROMPT_TEMPLATE
from acsrf.agents.iam_privesc.rule_engine import evaluate_deterministic_escalation
from acsrf.llm.extraction import extract_json

MAX_RETRIES = 2
RETRY_DELAY = 1.0
_JSON_OBJ_RE = re.compile(r"\{.*\}", re.DOTALL)
MAX_POLICY_DOCS = 50
MAX_POLICY_CHARS = 20000


def _parse_iam_response(raw: str) -> dict:
    """Extract and validate JSON from the LLM response."""
    # Rely on central extraction which strips reasoning and finds JSON blocks
    parsed = extract_json(raw)
    
    if not isinstance(parsed, dict):
        raise ValueError("IAM response must be a JSON object")
    if "can_escalate" not in parsed or "explanation" not in parsed:
        raise ValueError("IAM response missing required keys: can_escalate/explanation")
    if not isinstance(parsed.get("explanation"), str) or not parsed["explanation"].strip():
        raise ValueError("IAM response explanation must be a non-empty string")

    rel = parsed.get("relevant_statements", [])
    if rel is None:
        rel = []
    if not isinstance(rel, list):
        raise ValueError("IAM response relevant_statements must be a list")
    parsed["relevant_statements"] = rel

    return parsed


def run_iam_privesc(
    question: str,
    policy_doc: str,
    target_arn: str,
    llm: LLMBackend,
    trust_doc: str = "",
    policy_docs: list[str] | None = None,
) -> dict:
    """
    Evaluate if a given policy document allows a specific theoretical escalation path.
    Returns: {"can_escalate": bool, "explanation": str, "relevant_statements": list}
    """
    # Backward-compatible normalization: prefer multi-policy payload when available.
    docs = list(policy_docs or [])
    if policy_doc:
        docs = [policy_doc] if not docs else docs

    target_arn = (target_arn or "").strip()
    if not target_arn:
        return {
            "can_escalate": False,
            "explanation": "ERROR: target ARN is required for IAM escalation analysis.",
            "escalation_vector": None,
            "engine": "rule_engine",
            "confidence": 1.0,
        }

    if not docs:
        return {
            "can_escalate": False,
            "explanation": "ERROR: No policy document was provided to the IAM analyzing agent.",
            "escalation_vector": None,
            "engine": "rule_engine",
            "confidence": 1.0,
        }

    # Deterministic-first IAM decision path.
    deterministic = evaluate_deterministic_escalation(
        question=question,
        policy_docs=docs,
        trust_doc=trust_doc,
        target_arn=target_arn,
    )
    if deterministic["verdict"] in {"DEFINITE_YES", "DEFINITE_NO"}:
        return {
            "can_escalate": deterministic["verdict"] == "DEFINITE_YES",
            "explanation": deterministic["reason"],
            "relevant_statements": deterministic.get("evidence", []),
            "engine": "rule_engine",
            "deterministic_verdict": deterministic["verdict"],
            "vector": deterministic.get("vector", "none"),
            "confidence": deterministic.get("confidence", 1.0),
        }

    # Enforce bounded fallback payload size to avoid oversized prompt failures.
    bounded_docs = [str(d)[:MAX_POLICY_CHARS] for d in docs[:MAX_POLICY_DOCS]]

    # Defensive prompt substitution (prevent curly brace collisions in JSON)
    policy_payload = json.dumps(bounded_docs)
    safe_policy = policy_payload.replace("{", "{{").replace("}", "}}")
    safe_trust = trust_doc.replace("{", "{{").replace("}", "}}")

    prompt = USER_PROMPT_TEMPLATE.format(
        question=question,
        policy_doc=safe_policy,
        trust_doc=safe_trust,
    )

    last_err = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            text = llm.generate(
                prompt=prompt,
                system=SYSTEM_PROMPT,
                temperature=0.0,
            )

            result = _parse_iam_response(text)

            # Force boolean type
            if not isinstance(result["can_escalate"], bool):
                # Try to coerce (e.g., if it returned string "true")
                val = str(result["can_escalate"]).lower()
                result["can_escalate"] = val in ("true", "1", "yes")

            return {
                "can_escalate": result["can_escalate"],
                "explanation": result["explanation"],
                "relevant_statements": result.get("relevant_statements", []),
                "engine": "llm_fallback",
                "deterministic_verdict": deterministic.get("verdict", "UNCERTAIN"),
                "vector": deterministic.get("vector", "none"),
                "confidence": 0.5,
            }

        except Exception as e:
            # Dynamically check if it's a Gemini APIError without requiring top-level import
            is_api_error = False
            try:
                from google.genai.errors import APIError
                is_api_error = isinstance(e, APIError)
            except ImportError:
                pass

            last_err = e
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY * (2**attempt))
                # If JSON parsing failed, append a strong reminder
                if isinstance(e, (json.JSONDecodeError, ValueError)):
                    prompt += "\n\nCRITICAL FIX: Your last response was not valid JSON. You MUST output ONLY raw JSON."

    # If all retries fail, return a safe "dead end" default so the pipeline doesn't crash
    return {
        "can_escalate": False,
        "explanation": f"IAM Agent failed to parse policy after {MAX_RETRIES} retries. Error: {last_err}",
        "relevant_statements": [],
        "error": "parsing_failed",
        "engine": "llm_fallback",
        "deterministic_verdict": deterministic.get("verdict", "UNCERTAIN"),
        "vector": deterministic.get("vector", "none"),
        "confidence": 0.0,
    }
