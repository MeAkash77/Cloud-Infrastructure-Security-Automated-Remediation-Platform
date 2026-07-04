import json
import re
from typing import Any, Dict, List, Union

# Matches <think>...</think>, <thought>...</thought>, [REASONING]...[/REASONING] etc.
_REASONING_TAGS_RE = re.compile(
    r"<(?:think|thought|reasoning)>.*?</(?:think|thought|reasoning)>|"
    r"\[REASONING\].*?\[/REASONING\]",
    re.IGNORECASE | re.DOTALL,
)

# Matches explicit text-based chain of thought preambles
_TEXT_REASONING_RE = re.compile(
    r"(?:Thought|Reasoning|Thinking Process):\s*.*?Final Answer:",
    re.IGNORECASE | re.DOTALL,
)


def strip_reasoning(text: str) -> str:
    """Strip various forms of Chain-of-Thought reasoning from the LLM output."""
    if not text:
        return ""
    
    cleaned = text
    
    # 1. Strip explicit XML-style or bracket-style tags
    cleaned = _REASONING_TAGS_RE.sub("", cleaned)
    
    # 2. Strip text-based "Thought: ... Final Answer:" patterns
    cleaned = _TEXT_REASONING_RE.sub("", cleaned)
    
    return cleaned.strip()


def extract_code_block(text: str, language: str = "") -> str:
    """Extract content from a markdown code block.
    
    If the specified language block is not found, it falls back to finding ANY 
    markdown block. If no fences exist, it assumes the raw text IS the code block.
    """
    cleaned = strip_reasoning(text)
    
    # Try to match the specific language fence first (e.g., ```json ... ```)
    if language:
        lang_re = re.compile(rf"```(?:{language})?\s*\n?(.*?)\n?```", re.IGNORECASE | re.DOTALL)
        match = lang_re.search(cleaned)
        if match:
            return match.group(1).strip()
            
    # Fallback 1: Try to match ANY generic markdown fence (e.g., ``` ... ```)
    generic_re = re.compile(r"```\w*\s*\n?(.*?)\n?```", re.DOTALL)
    match = generic_re.search(cleaned)
    if match:
        return match.group(1).strip()
        
    # Fallback 2: No fences found. Assume the LLM just dumped the raw code down.
    # (Optional: If the output is wrapped in single backticks, strip them)
    if cleaned.startswith("`") and cleaned.endswith("`"):
         # Ensure it's not actually a multi-line string that just happened to start/end with a backtick safely
         if not cleaned.startswith("```"):
             cleaned = cleaned[1:-1].strip()
             
    return cleaned


def extract_json(text: str) -> Union[Dict[str, Any], List[Any]]:
    """Extract and parse a JSON object or array from the LLM output."""
    # First attempt to extract as a formal code block
    extracted = extract_code_block(text, language="json")
    
    # If the extract_code_block fallback didn't isolate it perfectly and it still has conversational text
    # e.g., "Here is the json: { ... }" without backticks, find the first '{' or '['
    
    # Look for the outermost JSON structure
    json_re = re.compile(r"(\{.*\}|\[.*\])", re.DOTALL)
    match = json_re.search(extracted)
    
    if match:
        json_str = match.group(1).strip()
    else:
        # If regex fails, just try parsing the raw extracted text as a last resort
        json_str = extracted.strip()
        
    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        raise ValueError(f"Failed to parse extracted JSON. Extracted string: {json_str[:150]}...") from e


def extract_cypher(text: str) -> str:
    """Extract a Cypher query from the LLM output."""
    extracted = extract_code_block(text, language="cypher")
    
    # Fallback: Sometimes LLMs prefix queries with conversational text but don't fence it.
    # While dangerous to guess, if we have stripped reasoning and fences, we take the whole block.
    # Typical validation in the NL2Cypher agent (rejecting multiple statements, etc) acts as the safety net here.
    return extracted.strip()
