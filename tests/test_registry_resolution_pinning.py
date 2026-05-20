import asyncio

import pytest

from src.agent.registry import (
    AgentRegistry,
    AgentStatus,
    RegistryResolutionError,
)
from src.orchestrator.engine import OrchestrationEngine


def test_registry_rejects_deleted_pinned_resolution_without_leaking_config():
    registry = AgentRegistry()
    agent_id = registry.register(
        "worker",
        "worker.processor",
        {"api_token": "secret-token"},
    )
    resolution = registry.resolve_for_attempt(agent_id)

    assert registry.delete(agent_id)

    with pytest.raises(RegistryResolutionError, match="agent_removed"):
        registry.validate_attempt_resolution(resolution)

    audit = registry.resolution_audit_events()
    assert audit[-1]["reason"] == "agent_removed"
    assert "secret-token" not in str(audit)


def test_registry_rejects_handler_update_after_resolution():
    registry = AgentRegistry()
    agent_id = registry.register("worker", "worker.processor")
    resolution = registry.resolve_for_attempt(agent_id)

    assert registry.update_handler(agent_id, agent_type="worker.replacement")

    with pytest.raises(
        RegistryResolutionError,
        match="handler_generation_changed",
    ):
        registry.validate_attempt_resolution(resolution)


def test_registry_get_returns_copy_for_attempt_safety():
    registry = AgentRegistry()
    agent_id = registry.register(
        "worker",
        "worker.processor",
        {"nested": {"key": "safe"}},
    )

    agent = registry.get(agent_id)
    agent["config"]["nested"]["key"] = "mutated"

    resolution = registry.resolve_for_attempt(agent_id)
    assert resolution.config["nested"]["key"] == "safe"


def test_registry_list_returns_copies_for_attempt_safety():
    registry = AgentRegistry()
    agent_id = registry.register("worker", "worker.processor")

    listed_agent = registry.list()[0]
    listed_agent["type"] = "worker.replacement"

    resolution = registry.resolve_for_attempt(agent_id)
    assert resolution.agent_type == "worker.processor"


def test_engine_commits_when_pinned_handler_is_unchanged():
    engine = OrchestrationEngine()
    agent_id = engine.registry.register("worker", "worker.processor")
    errors = []
    post_execute_calls = []

    async def on_error(task, exc):
        errors.append(exc)

    async def post_execute(task, result):
        post_execute_calls.append(result)

    engine.register_hook("on_error", on_error)
    engine.register_hook("post_execute", post_execute)

    asyncio.run(
        engine._execute_task({"id": "task-0", "target_agent": agent_id})
    )

    assert errors == []
    assert post_execute_calls[0]["status"] == "completed"
    assert engine.registry.get(agent_id)["status"] == AgentStatus.PAUSED.value


def test_engine_rejects_mid_run_handler_update_before_commit():
    engine = OrchestrationEngine()
    agent_id = engine.registry.register("worker", "worker.processor")
    errors = []
    post_execute_calls = []

    async def run_and_mutate(agent, task):
        assert engine.registry.update_handler(
            agent.agent_id,
            agent_type="worker.replacement",
        )
        return {"ok": True}

    async def on_error(task, exc):
        errors.append(exc)

    async def post_execute(task, result):
        post_execute_calls.append(result)

    engine._run_agent_task = run_and_mutate
    engine.register_hook("on_error", on_error)
    engine.register_hook("post_execute", post_execute)

    asyncio.run(
        engine._execute_task({"id": "task-1", "target_agent": agent_id})
    )

    assert len(errors) == 1
    assert "handler_generation_changed" in str(errors[0])
    assert post_execute_calls == []
    assert engine.registry.get(agent_id)["status"] == AgentStatus.RUNNING.value


def test_engine_rejects_mid_run_deletion_before_commit():
    engine = OrchestrationEngine()
    agent_id = engine.registry.register("worker", "worker.processor")
    errors = []

    async def run_and_delete(agent, task):
        assert engine.registry.delete(agent.agent_id)
        return {"ok": True}

    async def on_error(task, exc):
        errors.append(exc)

    engine._run_agent_task = run_and_delete
    engine.register_hook("on_error", on_error)

    asyncio.run(
        engine._execute_task({"id": "task-2", "target_agent": agent_id})
    )

    assert len(errors) == 1
    assert "agent_removed" in str(errors[0])
    assert engine.registry.get(agent_id) is None
