import asyncio

from src.orchestrator.engine import OrchestrationEngine


def test_task_lock_is_released_after_execution_exception():
    asyncio.run(_assert_task_lock_is_released_after_execution_exception())


async def _assert_task_lock_is_released_after_execution_exception():
    engine = OrchestrationEngine()
    agent_id = engine.registry.register("worker", "worker.processor")
    task = {"id": "task-1", "target_agent": agent_id}

    async def failing_runner(agent, task):
        raise RuntimeError("boom")

    engine._run_agent_task = failing_runner

    await engine._execute_task(task)

    assert not engine.locks.is_locked("task:task-1")
    assert engine.locks.acquire("task:task-1", "retry")


def test_task_lock_blocks_duplicate_active_execution():
    asyncio.run(_assert_task_lock_blocks_duplicate_active_execution())


async def _assert_task_lock_blocks_duplicate_active_execution():
    engine = OrchestrationEngine()
    agent_id = engine.registry.register("worker", "worker.processor")
    task = {"id": "task-1", "target_agent": agent_id}
    started = asyncio.Event()
    release = asyncio.Event()
    calls = 0

    async def slow_runner(agent, task):
        nonlocal calls
        calls += 1
        started.set()
        await release.wait()
        return {"ok": True}

    engine._run_agent_task = slow_runner

    first = asyncio.create_task(engine._execute_task(task))
    await started.wait()
    await engine._execute_task(task)
    release.set()
    await first

    assert calls == 1
    assert not engine.locks.is_locked("task:task-1")
