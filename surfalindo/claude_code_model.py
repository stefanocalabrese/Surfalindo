"""A Strands Model that shells out to the Claude Code CLI.

claude -p is blocking and returns the whole response at once, so this
synthesises the StreamEvent sequence Strands expects and runs the
subprocess in a thread to avoid blocking the event loop.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import tempfile
from collections.abc import AsyncGenerator, AsyncIterable
from typing import Any, TypeVar

from strands.models import Model

logger = logging.getLogger(__name__)

T = TypeVar("T")
DEFAULT_TIMEOUT_S = 60


class ClaudeCodeError(Exception):
    """Raised when the claude CLI fails, is missing, or times out."""


class ClaudeCodeModel(Model):
    """Strands model provider backed by `claude -p`."""

    def __init__(
        self,
        binary: str | None = None,
        model_id: str = "haiku",
        timeout_s: int = DEFAULT_TIMEOUT_S,
    ) -> None:
        self.config: dict[str, Any] = {
            "binary": binary or os.environ.get("SURFALINDO_CLAUDE_BINARY", "claude"),
            "model_id": model_id,
            "timeout_s": timeout_s,
        }

    def get_config(self) -> dict[str, Any]:
        return self.config

    def update_config(self, **model_config: Any) -> None:
        self.config.update(model_config)

    @staticmethod
    def _flatten(messages: list[dict[str, Any]], system_prompt: str | None) -> str:
        parts: list[str] = []
        if system_prompt:
            parts.append(system_prompt)
        for m in messages:
            for block in m.get("content", []):
                text = block.get("text") if isinstance(block, dict) else None
                if text:
                    parts.append(text)
        return "\n\n".join(parts)

    def _invoke(self, prompt: str) -> str:
        # NOTE: prompt is passed as an argv element, not via stdin. That
        # means it is visible to other local users via `ps`, and Claude
        # Code itself persists it to ~/.claude/projects/*.jsonl on the
        # machine running `claude -p`. Neither is fixed here - the prompt
        # is generated numbers plus operator-authored notes today, so this
        # is a known, accepted exposure rather than an active leak.
        cmd = [
            self.config["binary"],
            "-p",
            "--model",
            self.config["model_id"],
            "--output-format",
            "text",
            # Isolate from the operator's global/project CLAUDE.md and
            # settings: without this, claude's default system prompt loads
            # ~/.claude/CLAUDE.md and its instructions bleed into the
            # rewritten email body (confirmed by hand: stray persona/rule
            # text appeared in output even with an explicit system prompt).
            # --setting-sources "" achieves this without disabling
            # keychain/OAuth auth the way --bare does.
            "--setting-sources",
            "",
            # No file or shell tools available to the child at all. This is
            # the load-bearing sandbox control: with an empty --allowedTools
            # and a cwd/env stripped of secrets below, the subprocess has
            # no path to read .env or spots.yaml even if it wanted to.
            "--allowedTools",
            "",
            prompt,
        ]

        # Run with cwd pointed at a fresh empty directory instead of the
        # crontab's `$HOME/surfalindo` (which contains .env and
        # spots.yaml), and with the Gmail app password stripped from the
        # child's environment, so a compromised or misbehaving `claude -p`
        # has nothing local to read or exfiltrate via env var.
        scratch_dir = tempfile.mkdtemp(prefix="surfalindo-claude-")
        child_env = dict(os.environ)
        child_env.pop("SURFALINDO_GMAIL_APP_PASSWORD", None)
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self.config["timeout_s"],
                cwd=scratch_dir,
                env=child_env,
            )
        except FileNotFoundError as e:
            raise ClaudeCodeError(f"claude binary not found: {cmd[0]}") from e
        except subprocess.TimeoutExpired as e:
            raise ClaudeCodeError(f"claude timed out after {self.config['timeout_s']}s") from e
        finally:
            shutil.rmtree(scratch_dir, ignore_errors=True)

        if proc.returncode != 0:
            raise ClaudeCodeError(
                f"claude exited {proc.returncode}: {proc.stderr.strip()[:300]}"
            )
        return proc.stdout.strip()

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tool_specs: list[Any] | None = None,
        system_prompt: str | None = None,
        **kwargs: Any,
    ) -> AsyncIterable[dict[str, Any]]:
        prompt = self._flatten(messages, system_prompt)
        text = await asyncio.to_thread(self._invoke, prompt)

        yield {"messageStart": {"role": "assistant"}}
        yield {"contentBlockDelta": {"delta": {"text": text}}}
        yield {"contentBlockStop": {}}
        yield {"messageStop": {"stopReason": "end_turn"}}

    async def structured_output(
        self, output_model: type[T], prompt: list[dict[str, Any]], system_prompt: str | None = None, **kwargs: Any
    ) -> AsyncGenerator[dict[str, Any], None]:
        raise NotImplementedError(
            "ClaudeCodeModel does not support structured output; Surfalindo does not use it."
        )
        yield {}  # unreachable, satisfies the async-generator signature
