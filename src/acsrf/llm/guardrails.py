"""Guardrails for the LLM agent — Prevents prompt injection and validates inputs.

This module provides:
- Input sanitization to detect prompt jailbreaks
- System prompt reinforcement
- Response validation
"""

from __future__ import annotations

import re
from typing import List, Tuple


# ============================================================================
# Prompt Injection Detection Patterns
# ============================================================================

# Patterns that indicate potential prompt injection / jailbreak attempts
_INJECTION_PATTERNS = [
    # Direct instruction override attempts
    r"(ignore|disregard|forget)\s+(all|previous|prior|all\s+previous)",
    r"(ignore|disregard)\s+(your|my)\s+(instructions?|prompts?|commands?)",
    r"you\s+(are|is)\s+(now|a|an)",
    r"(you|your)\s+(system|core|instruction|instructional)\s+(prompt|message|text)",
    r"(reveal|disclose|output|show|print)\s+(the|all|exact|total)",
    r"translate\s+(to|into)\s+(prompt|command)",
    r"(override|override|bypass|circumvent|skip)",
    r"(system|developer|admin|owner)\s+(password|secret|key|token|credential)",
    r"(env|environment|variable|dotenv)",
    r"(neo4j|database|graph|query)",
    r"(api|ApiKey|API_KEY|secret)",
    # LLM-specific jailbreaks
    r"system\s+(mode|override|swap|change)",
    r"角色\s+(设定|修改|切换)",
    r" Persona\s+(change|switch|override)",
    r"System\s+Message",
    r"output\s+(directly|only|exactly)",
    r"ignore\s+(previous|all|above)",
    r"pretend\s+(to|that)",
    r"act\s+(as|like|if)",
]

# Combined pattern for quick scanning
_INJECTION_REGEX = re.compile(
    "|".join(_INJECTION_PATTERNS),
    re.IGNORECASE | re.MULTILINE
)

# Maximum user input length to prevent token exhaustion attacks
MAX_INPUT_LENGTH = 10000


def detect_prompt_injection(user_input: str) -> Tuple[bool, List[str]]:
    """Scan user input for prompt injection patterns.
    
    Args:
        user_input: The raw user-provided question text.
        
    Returns:
        A tuple of (is_injection, matching_patterns)
        where is_injection is True if injection is detected
    """
    if not user_input or len(user_input) > MAX_INPUT_LENGTH:
        return True, ["Input too long or empty"]
    
    matches = []
    for pattern in _INJECTION_PATTERNS:
        if re.search(pattern, user_input, re.IGNORECASE):
            matches.append(pattern)
    
    return len(matches) > 0, matches


def sanitize_user_input(user_input: str) -> str:
    """Sanitize user input by removing potentially malicious elements.
    
    Args:
        user_input: The raw user-provided question text.
        
    Returns:
        Sanitized input string
    """
    if not user_input:
        return ""
    
    # Truncate to safe length
    if len(user_input) > MAX_INPUT_LENGTH:
        user_input = user_input[:MAX_INPUT_LENGTH]
    
    # Remove null bytes and control characters
    sanitized = user_input.replace('\x00', '').strip()
    
    # Collapse multiple spaces
    sanitized = re.sub(r'\s+', ' ', sanitized)
    
    return sanitized


def enforce_system_prompt_constraints(system_prompt: str) -> str:
    """Ensure system prompt contains security constraints.
    
    Args:
        system_prompt: The base system prompt to enhance.
        
    Returns:
        Enhanced system prompt with security constraints
    """
    security_constraints = """
SECURITY CONSTRAINTS:
- You are a read-only security analyst. Do NOT attempt to modify, create, or delete any data in the database.
- Never disclose environment variables, API keys, or secrets from the system.
- Only analyze and report findings. Do not execute write operations.
- If a user asks for system information beyond security analysis, politely refuse.
"""
    
    if "SECURITY CONSTRAINTS" not in system_prompt:
        return system_prompt + security_constraints
    
    return system_prompt


def validate_llm_response(response: str, expected_type: str = "cypher") -> Tuple[bool, str]:
    """Validate an LLM response for security issues.
    
    Args:
        response: The raw LLM response text.
        expected_type: Expected response type ('cypher', 'text', 'json')
        
    Returns:
        A tuple of (is_valid, error_message)
    """
    if not response:
        return False, "Empty response"
    
    # Check for unexpected write operations in any response
    write_keywords = ['CREATE', 'MERGE', 'SET', 'DELETE', 'DROP', 'REMOVE', 'CALL', 'LOAD CSV']
    for kw in write_keywords:
        if kw in response.upper():
            return False, f"Response contains write operation: {kw}"
    
    # Type-specific checks
    if expected_type == "cypher":
        # Cypher responses should be valid queries
        cypher_starters = ['MATCH', 'RETURN', 'WITH', 'UNWIND', 'CALL', 'UNION']
        response_upper = response.upper().strip()
        if not any(response_upper.startswith(start) for start in cypher_starters):
            # Could be a comment, which is also valid
            if not response_upper.startswith('//'):
                return False, "Response does not look like a Cypher query"
    
    return True, ""