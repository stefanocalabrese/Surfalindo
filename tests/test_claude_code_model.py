import asyncio
import os
import subprocess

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


def _fake_completed_process(cmd):
    return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="ok", stderr="")


def test_invoke_argv_includes_empty_allowed_tools(monkeypatch):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return _fake_completed_process(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    m = ClaudeCodeModel(binary="/bin/echo")
    m._invoke("hi")

    cmd = captured["cmd"]
    assert "--allowedTools" in cmd
    idx = cmd.index("--allowedTools")
    assert cmd[idx + 1] == ""


def test_invoke_argv_still_includes_empty_setting_sources(monkeypatch):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return _fake_completed_process(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    m = ClaudeCodeModel(binary="/bin/echo")
    m._invoke("hi")

    cmd = captured["cmd"]
    assert "--setting-sources" in cmd
    idx = cmd.index("--setting-sources")
    assert cmd[idx + 1] == ""


def test_invoke_cwd_is_empty_tempdir_without_secrets(monkeypatch, tmp_path):
    # Simulate the real deployment layout: a cwd containing .env and
    # spots.yaml, sitting next to (but not equal to) the subprocess cwd.
    (tmp_path / ".env").write_text("SURFALINDO_GMAIL_APP_PASSWORD=decoy\n")
    (tmp_path / "spots.yaml").write_text("recipient: me@example.com\n")
    monkeypatch.chdir(tmp_path)

    captured = {}

    def fake_run(cmd, **kwargs):
        # Assert while the "subprocess" is "running" - _invoke cleans the
        # scratch dir up in a finally before returning, so checking after
        # the call would always see it gone regardless of correctness.
        cwd = kwargs.get("cwd")
        captured["cwd"] = cwd
        assert cwd is not None
        assert os.path.isdir(cwd)
        assert not os.path.exists(os.path.join(cwd, ".env"))
        assert not os.path.exists(os.path.join(cwd, "spots.yaml"))
        return _fake_completed_process(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    m = ClaudeCodeModel(binary="/bin/echo")
    m._invoke("hi")

    assert "cwd" in captured


def test_invoke_env_excludes_gmail_password(monkeypatch):
    monkeypatch.setenv("SURFALINDO_GMAIL_APP_PASSWORD", "hunter2")

    captured = {}

    def fake_run(cmd, **kwargs):
        captured["kwargs"] = kwargs
        return _fake_completed_process(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    m = ClaudeCodeModel(binary="/bin/echo")
    m._invoke("hi")

    env = captured["kwargs"].get("env")
    assert env is not None
    assert "SURFALINDO_GMAIL_APP_PASSWORD" not in env


def test_invoke_removes_tempdir_after_success(monkeypatch):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["kwargs"] = kwargs
        return _fake_completed_process(cmd)

    monkeypatch.setattr(subprocess, "run", fake_run)
    m = ClaudeCodeModel(binary="/bin/echo")
    m._invoke("hi")

    cwd = captured["kwargs"]["cwd"]
    assert not os.path.exists(cwd)


def test_invoke_removes_tempdir_when_subprocess_raises(monkeypatch):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["kwargs"] = kwargs
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=1)

    monkeypatch.setattr(subprocess, "run", fake_run)
    m = ClaudeCodeModel(binary="/bin/echo")
    with pytest.raises(ClaudeCodeError):
        m._invoke("hi")

    cwd = captured["kwargs"]["cwd"]
    assert not os.path.exists(cwd)
