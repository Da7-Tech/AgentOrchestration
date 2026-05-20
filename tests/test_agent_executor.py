import asyncio

from src.agent.executor import AgentExecutor


def test_cancel_active_execution_stores_terminal_result():
    async def run_scenario():
        executor = AgentExecutor()
        started = asyncio.Event()

        async def handler(agent_id, task):
            started.set()
            await asyncio.Event().wait()

        execute_task = asyncio.create_task(
            executor.execute("agent-1", {"id": "task-1"}, handler)
        )
        await asyncio.wait_for(started.wait(), timeout=1)

        execution_id = next(iter(executor._active_tasks))
        assert executor.cancel(execution_id)

        returned_execution_id = await asyncio.wait_for(execute_task, timeout=1)
        assert returned_execution_id == execution_id

        result = executor.get_result(execution_id)
        assert result["execution_id"] == execution_id
        assert result["agent_id"] == "agent-1"
        assert result["task_id"] == "task-1"
        assert result["status"] == "cancelled"
        assert result["error"] == "Execution cancelled"
        assert result["duration"] >= 0

    asyncio.run(run_scenario())
