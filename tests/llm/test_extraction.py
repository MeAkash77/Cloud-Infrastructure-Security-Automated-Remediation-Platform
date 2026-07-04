import pytest
from acsrf.llm.extraction import strip_reasoning, extract_code_block, extract_json, extract_cypher

def test_strip_reasoning_xml():
    text = "<think>Thinking deeply...</think> Here is the answer."
    assert strip_reasoning(text) == "Here is the answer."

def test_strip_reasoning_brackets():
    text = "[REASONING]Some reason[/REASONING]Answer"
    assert strip_reasoning(text) == "Answer"

def test_strip_reasoning_text():
    text = "Thought: Blah\nFinal Answer: Real answer"
    assert strip_reasoning(text) == "Real answer"

def test_strip_reasoning_none():
    text = "Just an answer"
    assert strip_reasoning(text) == "Just an answer"

def test_extract_code_block_with_language():
    text = "Here is code:\n```python\nprint('hello')\n```\nDone."
    assert extract_code_block(text, "python") == "print('hello')"

def test_extract_code_block_without_language_fallback():
    text = "Here is code:\n```\nprint('hello')\n```\nDone."
    assert extract_code_block(text, "python") == "print('hello')"

def test_extract_code_block_no_fences():
    text = "print('hello')"
    assert extract_code_block(text, "python") == "print('hello')"

def test_extract_code_block_backticks():
    text = "`print('hello')`"
    assert extract_code_block(text, "python") == "print('hello')"

def test_extract_json_valid_code_block():
    text = "```json\n{\"key\": \"value\"}\n```"
    assert extract_json(text) == {"key": "value"}

def test_extract_json_no_fences():
    text = "Here is the data: {\"k\": 1}"
    assert extract_json(text) == {"k": 1}

def test_extract_json_list():
    text = "```json\n[1, 2, 3]\n```"
    assert extract_json(text) == [1, 2, 3]

def test_extract_json_invalid():
    text = "```json\n{invalid_json}\n```"
    with pytest.raises(ValueError):
        extract_json(text)

def test_extract_cypher_valid():
    text = "```cypher\nMATCH (n) RETURN n\n```"
    assert extract_cypher(text) == "MATCH (n) RETURN n"

def test_extract_cypher_no_fences():
    text = "MATCH (n) RETURN n;"
    assert extract_cypher(text) == "MATCH (n) RETURN n;"
