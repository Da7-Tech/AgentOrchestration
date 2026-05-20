"""Task Scheduler — Priority-based task queuing and dispatch."""

import heapq
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from uuid import uuid4


class PriorityQueue:
    def __init__(self):
        self._queue = []
        self._counter = 0

    def push(self, item: Any, priority: int = 0) -> None:
        heapq.heappush(self._queue, (-priority, self._counter, item))
        self._counter += 1

    def pop(self) -> Optional[Any]:
        if self._queue:
            return heapq.heappop(self._queue)[2]
        return None

    def peek(self) -> Optional[Any]:
        if self._queue:
            return self._queue[0][2]
        return None

    def __len__(self) -> int:
        return len(self._queue)


class TaskScheduler:
    def __init__(self, time_provider: Callable[[], float] = time.time):
        self._queues: Dict[str, PriorityQueue] = {}
        self._scheduled: Dict[str, Dict[str, Any]] = {}
        self._in_flight: Dict[str, Dict] = {}
        self._max_retries = 3
        self._time_provider = time_provider
        self._policy_decision_limit = 1000
        self.policy_decisions: List[Dict[str, Any]] = []

    def enqueue(
        self,
        task: Dict,
        queue: str = "default",
        priority: int = 0,
    ) -> str:
        task_id = str(uuid4())
        task["id"] = task_id
        task["enqueued_at"] = self._time_provider()
        task["retries"] = 0
        task["priority"] = priority

        if queue not in self._queues:
            self._queues[queue] = PriorityQueue()
        self._queues[queue].push(task, priority)
        return task_id

    def schedule(
        self,
        task: Dict,
        delay: float,
        queue: str = "default",
        priority: int = 0,
    ) -> str:
        task_id = str(uuid4())
        task["id"] = task_id
        task["scheduled_at"] = self._time_provider()
        task["retries"] = task.get("retries", 0)
        task["priority"] = priority
        self._schedule_existing(
            task,
            self._time_provider() + delay,
            queue,
            priority,
        )
        return task_id

    async def dequeue(
        self,
        queue: str = "default",
        timeout: float = 1.0,
    ) -> Optional[Dict]:
        now = self._time_provider()
        expired = [
            tid
            for tid, entry in self._scheduled.items()
            if entry["ready_at"] <= now
        ]
        for tid in expired:
            entry = self._scheduled.pop(tid)
            task = entry["task"]
            if task:
                blackout_until = self._blackout_until(task, now)
                if blackout_until is not None:
                    self._record_policy_decision(
                        task,
                        "deferred",
                        blackout_until,
                    )
                    self._schedule_existing(
                        task,
                        blackout_until,
                        entry["queue"],
                        entry["priority"],
                    )
                    continue
                self._push_existing(task, entry["queue"], entry["priority"])

        if queue in self._queues and len(self._queues[queue]) > 0:
            task = self._queues[queue].pop()
            if task:
                blackout_until = self._blackout_until(task, now)
                if blackout_until is not None:
                    self._record_policy_decision(
                        task,
                        "deferred",
                        blackout_until,
                    )
                    self._schedule_existing(
                        task,
                        blackout_until,
                        queue,
                        task.get("priority", 0),
                    )
                    return None
                self._in_flight[task["id"]] = task
                return task
        return None

    def complete(self, task_id: str) -> bool:
        return self._in_flight.pop(task_id, None) is not None

    def fail(self, task_id: str, queue: str = "default") -> bool:
        task = self._in_flight.pop(task_id, None)
        if task:
            task["retries"] += 1
            if task["retries"] < self._max_retries:
                self.enqueue(task, queue, priority=task.get("priority", 0))
                return True
        return False

    def _push_existing(self, task: Dict, queue: str, priority: int) -> None:
        if queue not in self._queues:
            self._queues[queue] = PriorityQueue()
        self._queues[queue].push(task, priority)

    def _schedule_existing(
        self,
        task: Dict,
        ready_at: float,
        queue: str,
        priority: int,
    ) -> None:
        self._scheduled[task["id"]] = {
            "task": task,
            "ready_at": ready_at,
            "queue": queue,
            "priority": priority,
        }

    def _workflow_policy(self, task: Dict) -> Dict[str, Any]:
        workflow = task.get("workflow")
        if (
            isinstance(workflow, dict)
            and isinstance(workflow.get("policy"), dict)
        ):
            return workflow["policy"]
        policy = task.get("workflow_policy") or task.get("policy")
        return policy if isinstance(policy, dict) else {}

    def _blackout_until(self, task: Dict, now: float) -> Optional[float]:
        policy = self._workflow_policy(task)
        windows = (
            task.get("blackout_windows")
            or policy.get("blackout_windows")
            or []
        )
        for window in windows:
            parsed = self._parse_blackout_window(window, now)
            if parsed is None:
                continue
            start, end = parsed
            if start <= now < end:
                return end
        return None

    def _parse_blackout_window(
        self,
        window: Any,
        now: float,
    ) -> Optional[Tuple[float, float]]:
        if isinstance(window, dict):
            start = window.get("start")
            end = window.get("end")
        elif isinstance(window, (list, tuple)) and len(window) == 2:
            start, end = window
        else:
            return None

        if isinstance(start, (int, float)) and isinstance(end, (int, float)):
            if end <= start:
                return None
            return float(start), float(end)

        start_seconds = self._parse_time_of_day(start)
        end_seconds = self._parse_time_of_day(end)
        if start_seconds is None or end_seconds is None:
            return None

        current = time.localtime(now)
        day_start = now - (
            current.tm_hour * 3600
            + current.tm_min * 60
            + current.tm_sec
        )
        current_seconds = (
            current.tm_hour * 3600
            + current.tm_min * 60
            + current.tm_sec
        )
        if start_seconds <= end_seconds:
            return day_start + start_seconds, day_start + end_seconds
        if current_seconds >= start_seconds:
            return day_start + start_seconds, day_start + 86400 + end_seconds
        return day_start - 86400 + start_seconds, day_start + end_seconds

    def _parse_time_of_day(self, value: Any) -> Optional[int]:
        if not isinstance(value, str):
            return None
        parts = value.split(":")
        if len(parts) not in (2, 3):
            return None
        try:
            hour = int(parts[0])
            minute = int(parts[1])
            second = int(parts[2]) if len(parts) == 3 else 0
        except ValueError:
            return None
        if not (0 <= hour < 24 and 0 <= minute < 60 and 0 <= second < 60):
            return None
        return hour * 3600 + minute * 60 + second

    def _record_policy_decision(
        self,
        task: Dict,
        action: str,
        defer_until: float,
    ) -> None:
        self.policy_decisions.append({
            "task_id": task.get("id"),
            "workflow_id": task.get("workflow_id"),
            "action": action,
            "reason": "workflow_blackout_window",
            "defer_until": defer_until,
        })
        if len(self.policy_decisions) > self._policy_decision_limit:
            self.policy_decisions.pop(0)

# 2019-04-25T08:37:12 update

# 2019-06-04T16:40:00 update

# 2019-07-11T12:01:28 update

# 2019-08-02T12:20:21 update

# 2019-08-23T10:38:50 update

# 2019-10-31T13:55:52 update

# 2019-11-04T20:12:32 update

# 2019-12-13T12:22:36 update

# 2020-02-01T10:32:37 update

# 2020-02-26T09:44:38 update

# 2020-03-09T19:00:55 update

# 2020-05-01T18:40:34 update

# 2020-05-12T15:10:31 update

# 2020-06-30T13:24:19 update

# 2020-09-22T16:00:45 update

# 2020-10-20T10:52:48 update

# 2020-10-21T12:18:08 update

# 2020-11-06T12:35:01 update

# 2020-12-09T08:09:33 update

# 2021-01-07T08:20:36 update

# 2021-10-02T15:23:16 update

# 2021-10-06T16:14:57 update

# 2021-10-06T09:27:41 update

# 2021-11-19T08:37:40 update

# 2022-03-01T16:39:54 update

# 2022-05-26T13:43:07 update

# 2022-06-02T10:50:58 update

# 2022-06-14T10:46:48 update

# 2022-07-31T16:44:34 update

# 2022-08-30T18:20:12 update

# 2022-11-04T14:47:03 update

# 2022-12-06T10:36:49 update

# 2022-12-22T13:21:12 update

# 2022-12-26T12:24:50 update

# 2023-03-09T08:09:55 update

# 2023-05-01T10:07:37 update

# 2023-06-08T14:32:15 update

# 2023-07-14T17:24:18 update

# 2023-12-14T08:38:31 update

# 2024-02-20T13:43:58 update

# 2024-03-24T08:52:42 update

# 2024-03-28T15:27:17 update

# 2024-03-29T18:10:33 update

# 2024-04-15T20:18:31 update

# 2024-05-27T13:11:52 update

# 2024-05-27T16:42:56 update

# 2024-06-20T13:03:45 update

# 2024-06-28T12:32:58 update

# 2024-07-10T14:10:16 update

# 2024-07-26T14:18:59 update

# 2024-08-12T08:21:05 update

# 2024-08-21T16:58:40 update

# 2024-09-27T19:54:30 update

# 2024-10-21T13:47:42 update

# 2024-11-11T09:19:27 update

# 2024-12-24T08:23:41 update

# 2025-02-14T10:35:15 update

# 2025-03-31T18:09:40 update

# 2025-06-21T17:32:49 update

# 2025-07-21T16:52:28 update

# 2025-08-20T19:45:16 update

# 2025-11-04T18:54:24 update

# 2025-12-09T20:17:36 update

# 2026-01-12T15:42:32 update

# 2026-01-23T14:41:20 update

# 2026-03-18T14:43:07 update

# 2026-04-13T11:43:19 update
