import asyncio
import pytest

# The LLM layer is optional: Surfalindo is fully functional without it.
# Skip rather than error when the `llm` extra is not installed.
pytest.importorskip("strands", reason="requires the optional 'llm' extra")

from surfalindo.claude_code_model import ClaudeCodeModel, ClaudeCodeError


def collect(model, messages):
    async def run():
        return [e async for e in model.stream(messages)]
    return asyncio.run(run())


def test_config_roundtrips():
    m = ClaudeCodeModel(binary="/bin/true", model_id="haiku")
    assert m.get_config()["model_id"] == "haiku"
    m.update_config(model_id="sonnet")
    assert m.get_config()["model_id"] == "sonnet"


def test_stream_emits_the_full_event_sequence(monkeypatch):
    m = ClaudeCodeModel(binary="/bin/echo")
    monkeypatch.setattr(m, "_invoke", lambda prompt: "hello there")
    events = collect(m, [{"role": "user", "content": [{"text": "hi"}]}])
    assert events[0] == {"messageStart": {"role": "assistant"}}
    assert {"contentBlockDelta": {"delta": {"text": "hello there"}}} in events
    assert {"contentBlockStop": {}} in events
    assert events[-1] == {"messageStop": {"stopReason": "end_turn"}}


def test_subprocess_failure_raises(monkeypatch):
    m = ClaudeCodeModel(binary="/nonexistent-binary-xyz")
    with pytest.raises(ClaudeCodeError):
        collect(m, [{"role": "user", "content": [{"text": "hi"}]}])


def test_structured_output_is_explicitly_unsupported():
    m = ClaudeCodeModel(binary="/bin/true")
    async def run():
        async for _ in m.structured_output(dict, []):
            pass
    with pytest.raises(NotImplementedError):
        asyncio.run(run())
