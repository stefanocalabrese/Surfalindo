"""Optional prose layer.

The alert decision is already made before this runs. If anything here
fails, the caller keeps the template body and the email still goes out.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

SYSTEM = """You rewrite a surf forecast summary as a short email body.

Rules:
- Keep every number exactly as given. Never invent or round them.
- Two sentences of judgement at the top, then the original lines unchanged.
- If a spot is marked low confidence, say so plainly.
- No greeting, no sign-off, no emoji.
"""


def enhance(template_body: str, timeout_s: int = 60) -> str:
    """Return an LLM-written body, or the template unchanged on any failure."""
    try:
        from strands import Agent

        from .claude_code_model import ClaudeCodeModel

        agent = Agent(model=ClaudeCodeModel(timeout_s=timeout_s), system_prompt=SYSTEM)
        result = agent(template_body)
        text = str(result).strip()
        if not text:
            raise ValueError("empty response")
        return text
    except Exception as e:  # deliberately broad: prose must never block the alert
        logger.warning("LLM enhancement failed, sending template: %s", e)
        return template_body
