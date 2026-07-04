"""Core NL-to-Cypher agent: translate → validate → execute → visualize → summarize."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from neo4j import Driver, graph as neo4j_graph

from acsrf.llm.backend import LLMBackend
from acsrf.agents.nl2cypher.schema_context import get_schema_context
from acsrf.agents.nl2cypher.prompts import build_cypher_prompt, build_summarize_prompt
from acsrf.llm.extraction import extract_cypher, strip_reasoning
from acsrf.llm.guardrails import detect_prompt_injection, sanitize_user_input


# Security constants
MAX_USER_INPUT_LENGTH = 10000
MAX_CYPHER_LENGTH = 5000


class UnsafeCypherError(Exception):
    """Raised when the LLM produces a Cypher query containing write operations."""


class UnsupportedQueryError(Exception):
    """Raised when the LLM signals the question cannot be answered."""

class PromptInjectionError(Exception):
    """Raised when prompt injection is detected in user input."""


# Safety validation patterns (Remove all unsafe Cypher commands)
_WRITE_PATTERN = re.compile(
    r"\b(CREATE|MERGE|SET|DELETE|DETACH|REMOVE|DROP|CALL|LOAD\s+CSV|FOREACH)\b",
    re.IGNORECASE,
)

_UNSUPPORTED_MARKER = "// UNSUPPORTED"


def _validate_cypher(query: str) -> str:
    """Strip whitespace, check for unsupported queries, and reject write operations."""
    cleaned = extract_cypher(query)

    if _UNSUPPORTED_MARKER in cleaned:
        raise UnsupportedQueryError(
            "The model indicated this question cannot be answered with the current graph schema."
        )

    if len(cleaned) > MAX_CYPHER_LENGTH:
        raise UnsafeCypherError(f"Generated Cypher is too long and was blocked. Length: {len(cleaned)}")

    # Allow a single trailing semicolon but reject likely multi-statement output.
    normalized = cleaned.rstrip()
    if normalized.endswith(";"):
        normalized = normalized[:-1]
    if ";" in normalized:
        raise UnsafeCypherError("Generated Cypher contains multiple statements and was blocked.")

    if _WRITE_PATTERN.search(cleaned):
        raise UnsafeCypherError(
            f"Generated Cypher contains write operations and was blocked:\n{cleaned}"
        )

    return cleaned


# ---------------------------------------------------------------------------
# Graph data extraction (for visualization)
# ---------------------------------------------------------------------------
def _extract_graph_elements(records: list) -> Dict[str, Any]:
    """Walk Neo4j result records and pull out unique nodes & relationships. 
    Returns a dict with ``nodes`` and ``edges`` lists suitable for front-end graph rendering."""
    
    nodes_map: Dict[int, Dict[str, Any]] = {}  # element_id -> node dict
    edges_list: List[Dict[str, Any]] = []
    seen_edge_ids: set = set()

    def _process_node(node: neo4j_graph.Node) -> None:
        eid = node.element_id
        if eid in nodes_map:
            return
        labels = list(node.labels)
        props = dict(node)
        # Build a human-friendly display label
        display = props.get("userName") or props.get("roleName") or props.get(
            "policyName") or props.get("name") or props.get(
            "instanceId") or props.get("groupName") or props.get(
            "bucketName") or props.get("cidr") or props.get(
            "accountId") or labels[0] if labels else "?"
        nodes_map[eid] = {
            "id": eid,
            "labels": labels,
            "display": display,
            "properties": _safe_props(props),
        }

    def _process_relationship(rel: neo4j_graph.Relationship) -> None:
        eid = rel.element_id
        if eid in seen_edge_ids:
            return
        seen_edge_ids.add(eid)
        edges_list.append({
            "id": eid,
            "type": rel.type,
            "startNode": rel.start_node.element_id,
            "endNode": rel.end_node.element_id,
            "properties": _safe_props(dict(rel)),
        })
        # Ensure both endpoint nodes are captured
        _process_node(rel.start_node)
        _process_node(rel.end_node)

    def _process_path(path: neo4j_graph.Path) -> None:
        for node in path.nodes:
            _process_node(node)
        for rel in path.relationships:
            _process_relationship(rel)

    for record in records:
        for value in record.values():
            if isinstance(value, neo4j_graph.Path):
                _process_path(value)
            elif isinstance(value, neo4j_graph.Node):
                _process_node(value)
            elif isinstance(value, neo4j_graph.Relationship):
                _process_relationship(value)

    return {
        "nodes": list(nodes_map.values()),
        "edges": edges_list,
    }


def _safe_props(props: dict) -> dict:
    """Make property values JSON-serializable."""
    out = {}
    for k, v in props.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            out[k] = v
        elif isinstance(v, list):
            out[k] = v
        else:
            out[k] = str(v)
    return out


# ---------------------------------------------------------------------------
# Tabular result flattening (for non-path queries)
# ---------------------------------------------------------------------------
def _flatten_records(records: list) -> List[Dict[str, Any]]:
    """Convert Neo4j records to a list of plain dicts for JSON output."""
    rows = []
    for record in records:
        row = {}
        for key in record.keys():
            val = record[key]
            if isinstance(val, neo4j_graph.Node):
                row[key] = {**dict(val), "_labels": list(val.labels)}
            elif isinstance(val, neo4j_graph.Relationship):
                row[key] = {**dict(val), "_type": val.type}
            elif isinstance(val, neo4j_graph.Path):
                row[key] = f"Path(length={len(val)})"
            else:
                row[key] = val
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Main agent entry-point
# ---------------------------------------------------------------------------
class NL2CypherResult:
    """Structured result bundle from a NL2Cypher query."""

    def __init__(
        self,
        question: str,
        cypher: str,
        rows: List[Dict[str, Any]],
        graph_data: Dict[str, Any],
        summary: str,
    ):
        self.question = question
        self.cypher = cypher
        self.rows = rows
        self.graph_data = graph_data  # {nodes: [...], edges: [...]}
        self.summary = summary

    @property
    def has_graph(self) -> bool:
        return bool(self.graph_data.get("nodes"))

    def to_dict(self) -> dict:
        return {
            "question": self.question,
            "cypher": self.cypher,
            "rows": self.rows,
            "graph_data": self.graph_data,
            "summary": self.summary,
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, default=str)


# Maximum LLM retry attempts for Cypher generation
MAX_RETRIES = 5

# Regex to detect obviously non-Cypher responses (prose that starts with common LLM preambles)
_PROSE_PATTERN = re.compile(
    r"^\s*(Here|Sure|The|I |This|Based|Let me|Unfortunately|It |Note|To| Of course )",
    re.IGNORECASE,
)

# Minimal syntax check: valid Cypher should contain at least one of these keywords
_CYPHER_KEYWORDS = re.compile(
    r"\b(MATCH|RETURN|WITH|UNWIND|CALL|UNION)\b",
    re.IGNORECASE,
)


def _validate_summary(summary: str) -> str:
    """Force concise bullet-list summary output."""
    clean = strip_reasoning(summary or "")
    if not clean:
        return ""

    if clean.startswith("```"):
        lines = clean.splitlines()
        if len(lines) >= 3:
            clean = "\n".join(lines[1:-1]).strip()

    bullet_lines = []
    for line in clean.splitlines():
        ln = line.strip()
        if ln.startswith("- "):
            bullet_lines.append(ln)

    if not bullet_lines:
        # Fallback to a single bullet to preserve consumer format expectations.
        fallback = re.sub(r"\s+", " ", clean)[:280]
        return f"- {fallback}"

    return "\n".join(bullet_lines[:5])


def _looks_like_cypher(text: str) -> bool:
    """Quick heuristic: does this text look like a Cypher query?"""
    if _PROSE_PATTERN.match(text):
        return False
    if not _CYPHER_KEYWORDS.search(text):
        return False
    # Reject obviously multi-statement output (except trailing semicolon).
    if text.count(";") > 1:
        return False
    return True


def run_nl2cypher(
    question: str,
    driver: Driver,
    llm: LLMBackend,
    *,
    summarize: bool = True,
) -> NL2CypherResult:
    """Full NL → Cypher → Execute → Visualize → Summarize pipeline.

    Includes retry-with-feedback: if the LLM produces invalid Cypher,
    the error is fed back and the LLM gets up to MAX_RETRIES additional
    attempts to correct itself.

    Security features:
    - Prompt injection detection
    - Input length limits
    - Cypher write-operation blocking

    Parameters
    ----------
    question : str
        Natural-language security question from the user.
    driver : neo4j.Driver
        Active Neo4j driver.
    llm : LLMBackend
        The LLM backend to use for generation and summarization.
    summarize : bool
        Whether to ask the LLM to summarize the raw results.

    Returns
    -------
    NL2CypherResult
        Bundle containing generated Cypher, raw rows, graph data, and summary.
    """
    # Sanitize input
    question = sanitize_user_input(question)
    
    if not question:
        raise ValueError("Question cannot be empty.")
    
    # Check for prompt injection
    is_injection, injection_patterns = detect_prompt_injection(question)
    if is_injection:
        raise PromptInjectionError(
            f"Potential prompt injection detected. Patterns matched: {injection_patterns}"
        )
    
    if len(question) > MAX_USER_INPUT_LENGTH:
        raise ValueError(f"Question exceeds maximum length of {MAX_USER_INPUT_LENGTH} characters.")

    # 1. Build prompt and generate Cypher (with retries)
    schema_ctx = get_schema_context()
    system, user_prompt = build_cypher_prompt(question, schema_ctx)

    cypher = None
    records = None
    last_error = None

    for attempt in range(1 + MAX_RETRIES):
        if attempt == 0:
            prompt = user_prompt
        else:
            # Retry with error feedback
            prompt = (
                f"{user_prompt}\n\n"
                f"YOUR PREVIOUS RESPONSE WAS REJECTED.\n"
                f"Error: {last_error}\n"
                f"Generate ONLY a corrected Cypher query. Nothing else."
            )

        raw_cypher = llm.generate(prompt, system=system)

        try:
            # Validate (strips fences, rejects writes)
            cypher = _validate_cypher(raw_cypher)

            # Quick heuristic: does it look like Cypher at all?
            if not _looks_like_cypher(cypher) and _UNSUPPORTED_MARKER not in cypher:
                raise ValueError(
                    f"Response does not look like a valid Cypher query. "
                    f"Got: '{cypher[:100]}...'"
                )

            # Execute (read-only transaction) to confirm it's valid
            def _run_ro(tx, q):
                return list(tx.run(q))

            with driver.session() as session:
                records = session.execute_read(_run_ro, cypher)

            # Success — break out of retry loop
            break

        except (UnsafeCypherError, UnsupportedQueryError):
            # These are intentional rejections, not retry-worthy
            raise
        except Exception as exc:
            last_error = str(exc)
            if attempt == MAX_RETRIES:
                raise RuntimeError(
                    f"Cypher generation failed after {1 + MAX_RETRIES} attempts. "
                    f"Last error: {last_error}"
                ) from exc
            # Otherwise loop and retry

    # 4. Extract graph elements for visualization
    graph_data = _extract_graph_elements(records)

    # 5. Flatten for tabular / JSON output
    rows = _flatten_records(records)

    # 6. Summarize (optional)
    summary = ""
    if summarize and rows:
        # Feed at most 20 rows to avoid blowing the context window
        truncated = rows[:20]
        sum_system, sum_user = build_summarize_prompt(cypher, json.dumps(truncated, default=str))
        summary = _validate_summary(llm.generate(sum_user, system=sum_system))

    return NL2CypherResult(
        question=question,
        cypher=cypher,
        rows=rows,
        graph_data=graph_data,
        summary=summary,
    )