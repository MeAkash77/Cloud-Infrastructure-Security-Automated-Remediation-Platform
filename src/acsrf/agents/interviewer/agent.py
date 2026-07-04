"""Interviewer Agent — generates targeted business-context questions.

This agent processes ONE finding at a time via a single-shot LLM call.
It reads the finding's description and attack_chain to produce a concise
question that asks the human commander about the legitimate business
requirements of the misconfigured resource.
"""
from __future__ import annotations

import json

from acsrf.agents.interviewer.prompts import SYSTEM_PROMPT, USER_PROMPT_TEMPLATE
from acsrf.llm.extraction import strip_reasoning


def run_interviewer_agent(finding: dict, llm) -> str:
    """Generate a targeted business-context question for a single finding.

    Parameters
    ----------
    finding : dict
        A single finding dict containing at minimum ``title``,
        ``description``, and ``attack_chain``.
    llm : LLMBackend
        The configured LLM backend instance.

    Returns
    -------
    str
        A plain-text question string to present to the human commander.
    """
    prompt = USER_PROMPT_TEMPLATE.format(
        finding_json=json.dumps(finding, indent=2, default=str),
    )

    question = llm.generate(
        prompt=prompt,
        system=SYSTEM_PROMPT,
        temperature=0.3,
    )

    # Strip reasoning tags and any accidental markdown wrappers
    question = strip_reasoning(question)
    question = question.strip().strip('"').strip("'")
    return question
