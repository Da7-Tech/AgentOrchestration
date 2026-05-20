import subprocess

from src.agent.runtime import AgentRuntime, RuntimeState


class FakeProcess:
    pid = 123

    def __init__(self):
        self._returncode = None

    def poll(self):
        return self._returncode


def test_start_rejects_reserved_agent_id_override(monkeypatch):
    runtime = AgentRuntime()
    calls = []

    def fake_popen(*args, **kwargs):
        calls.append((args, kwargs))
        return FakeProcess()

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    started = runtime.start(
        "agent-a",
        ["python", "-c", "print('ok')"],
        env={"AO_AGENT_ID": "spoofed"},
    )

    assert started is False
    assert calls == []
    assert runtime.get_state("agent-a") == RuntimeState.CRASHED


def test_start_rejects_reserved_env_case_insensitively(monkeypatch):
    runtime = AgentRuntime()

    def fake_popen(*args, **kwargs):
        raise AssertionError("reserved env should be rejected before launch")

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    started = runtime.start(
        "agent-a",
        ["python", "-c", "print('ok')"],
        env={"ao_agent_mode": "debug"},
    )

    assert started is False
    assert runtime.get_state("agent-a") == RuntimeState.CRASHED


def test_start_preserves_allowed_env_and_runtime_agent_id(monkeypatch):
    runtime = AgentRuntime()
    captured_env = {}

    def fake_popen(*args, **kwargs):
        captured_env.update(kwargs["env"])
        return FakeProcess()

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    started = runtime.start(
        "agent-a",
        ["python", "-c", "print('ok')"],
        env={"CUSTOM_SETTING": "enabled"},
    )

    assert started is True
    assert captured_env["CUSTOM_SETTING"] == "enabled"
    assert captured_env["AO_AGENT_ID"] == "agent-a"
    assert runtime.get_state("agent-a") == RuntimeState.RUNNING
